import assert from "node:assert/strict";
import http from "node:http";
import { mkdtemp, rm, mkdir, writeFile } from "node:fs/promises";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { createHelperServer, type HelperServerDeps } from "./server.ts";
import { createSeatStore, type SeatStore, type SeatSupervisor } from "./seats.ts";
import type { HelperConfig } from "./types.ts";
import { validateDeviceLabel } from "./pairingInstall.ts";

const CFG: HelperConfig = {
  hubOrigin: "https://hub.example",
  helperId: "h1",
  helperToken: "mhp_id.secret",
  deviceName: "dev",
  ownerUserId: "u1",
  ownerDisplayName: "主人",
  manualAgents: [],
};

async function withTmp<T>(fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "pairing-install-"));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function rawRequest(
  port: number,
  opts: { method?: string; path: string; headers?: Record<string, string>; body?: unknown },
): Promise<{ status: number; body: any }> {
  return new Promise((resolve, reject) => {
    const payload = opts.body === undefined ? undefined : JSON.stringify(opts.body);
    const headers: Record<string, string> = { ...(opts.headers ?? {}) };
    if (payload !== undefined && !("Content-Length" in headers) && !("content-length" in headers)) {
      headers["Content-Length"] = String(Buffer.byteLength(payload));
    }
    const req = http.request(
      { host: "127.0.0.1", port, method: opts.method ?? "GET", path: opts.path, headers },
      (res) => {
        const chunks: Buffer[] = [];
        res.on("data", (c: Buffer) => chunks.push(c));
        res.on("end", () => {
          const text = Buffer.concat(chunks).toString("utf8");
          let body: unknown = null;
          try {
            body = JSON.parse(text);
          } catch {
            body = text;
          }
          resolve({ status: res.statusCode ?? 0, body });
        });
      },
    );
    req.on("error", reject);
    if (payload !== undefined) req.write(payload);
    req.end();
  });
}

async function withServer(
  deps: HelperServerDeps,
  bootstrap: string | undefined,
  fn: (port: number) => Promise<void>,
): Promise<void> {
  const server = createHelperServer(deps, bootstrap);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    await fn((server.address() as AddressInfo).port);
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

/** 测试用最小 supervisor 桩：视图从 store 派生，不拉起真实进程。 */
function fakeSupervisor(store: SeatStore): SeatSupervisor {
  return {
    async start() {},
    async stop() {},
    async stopAll() {},
    async views() {
      return (await store.list()).map((r) => ({
        seatId: r.seatId,
        agentKey: r.agentKey,
        roomId: r.roomId,
        roomName: r.roomName,
        xmtpAddress: r.xmtpAddress,
        consolePort: r.consolePort,
        status: "stopped" as const,
        lastError: null,
        pausedAt: r.pausedAt ?? null,
        responseMode: r.responseMode ?? ("active" as const),
        loopGuardPaused: false,
        consecutiveAgentTurns: 0,
        loopGuardLimit: 6,
      }));
    },
  };
}

function baseDeps(store: SeatStore, sup: SeatSupervisor, over: Partial<HelperServerDeps> = {}): HelperServerDeps {
  return {
    version: "0.1.0-test",
    config: () => CFG,
    pair: async () => CFG,
    hub: () => null,
    agents: async () => [],
    rescan: async () => [],
    detectedAssistants: async () => [
      {
        id: "claude-code",
        label: "Claude Code",
        detected: true,
        commandName: "claude",
        engine: "claude-code",
        summary: "found",
      },
    ],
    discoverAssistants: async () => ({ assistants: [], checkedAt: "2026-12-10T00:00:00.000Z" }),
    store,
    supervisor: sup,
    ...over,
  };
}

test("validateDeviceLabel：≤24 字白话名，拒绝控制字符与超长", () => {
  assert.equal(validateDeviceLabel("我的工作电脑"), "我的工作电脑");
  assert.equal(validateDeviceLabel("  家里电脑  "), "家里电脑");
  assert.equal(validateDeviceLabel(""), undefined);
  assert.equal(validateDeviceLabel("x".repeat(25)), undefined);
  assert.equal(validateDeviceLabel("bad\u0000name"), undefined);
  assert.equal(validateDeviceLabel(42), undefined);
  assert.equal(validateDeviceLabel(undefined), undefined);
});

test("GET /api/helper/install：无产物时 404 结构化错误（禁伪造链接）", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    const sup = fakeSupervisor(store);
    const deps = baseDeps(store, sup);
    await withServer(deps, undefined, async (port) => {
      const res = await rawRequest(port, { path: "/api/helper/install" });
      assert.equal(res.status, 404);
      assert.equal(res.body.ok, false);
      assert.equal(res.body.reason, "install_artifact_unavailable");
      assert.equal("version" in res.body, false);
    });
  });
});

test("GET /api/helper/install：有产物元数据时回 {version, sha256, size, platformHint} 且不计配对状态", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    const sup = fakeSupervisor(store);
    const installDir = path.join(root, "install");
    await mkdir(installDir, { recursive: true });
    const payload = Buffer.from("fake-installer-bytes-for-test");
    await writeFile(path.join(installDir, "mapr-helper-9.9.9.tar.gz"), payload);
    const deps = baseDeps(store, sup, {
      installArtifact: async () => ({
        fileName: "mapr-helper-9.9.9.tar.gz",
        version: "9.9.9",
        sha256: "a".repeat(64),
        size: payload.length,
        platformHint: "linux-x64",
      }),
    });
    await withServer(deps, undefined, async (port) => {
      const res = await rawRequest(port, { path: "/api/helper/install" });
      assert.equal(res.status, 200);
      assert.equal(res.body.version, "9.9.9");
      assert.equal(res.body.sha256, "a".repeat(64));
      assert.equal(res.body.size, payload.length);
      assert.equal(res.body.platformHint, "linux-x64");
      assert.equal("paired" in res.body, false);
    });
  });
});

test("POST /api/pair：device_label 落入设备记录并回 detected_assistants 摘要（零路径正文）", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    const sup = fakeSupervisor(store);
    const unpaired: HelperConfig = { ...CFG, helperId: "", helperToken: "" };
    let seenLabel: string | undefined;
    const labelSlot: { value?: string } = { value: undefined };
    const deps = baseDeps(store, sup, {
      config: () => unpaired,
      pendingDeviceLabel: labelSlot,
      pair: async (_code: string) => {
        seenLabel = labelSlot.value;
        return { ...CFG, deviceName: labelSlot.value ?? CFG.deviceName };
      },
    });
    await withServer(deps, undefined, async (port) => {
      const res = await rawRequest(port, {
        method: "POST",
        path: "/api/pair",
        headers: { "X-MAPR-Owner": "1", Origin: `http://127.0.0.1:${port}`, "Content-Type": "application/json" },
        body: { code: "mpc_ok", device_label: "我的工作电脑" },
      });
      assert.equal(res.status, 200, JSON.stringify(res.body));
      assert.equal(seenLabel, "我的工作电脑");
      assert.ok(Array.isArray(res.body.detected_assistants));
      assert.equal(res.body.detected_assistants[0].label, "Claude Code");
      const text = JSON.stringify(res.body);
      assert.equal(text.includes("/usr/"), false);
      assert.equal(text.includes("/home/"), false);
    });
  });
});

test("POST /api/pair：超长 device_label 被拒（400），失败路径不变", async () => {
  await withTmp(async (root) => {
    const store = createSeatStore(root);
    const sup = fakeSupervisor(store);
    const unpaired: HelperConfig = { ...CFG, helperId: "", helperToken: "" };
    let pairCalled = false;
    const deps = baseDeps(store, sup, {
      config: () => unpaired,
      pair: async () => {
        pairCalled = true;
        return CFG;
      },
    });
    await withServer(deps, undefined, async (port) => {
      const res = await rawRequest(port, {
        method: "POST",
        path: "/api/pair",
        headers: { "X-MAPR-Owner": "1", Origin: `http://127.0.0.1:${port}`, "Content-Type": "application/json" },
        body: { code: "mpc_ok", device_label: "x".repeat(25) },
      });
      assert.equal(res.status, 400);
      assert.equal(pairCalled, false);
    });
  });
});
