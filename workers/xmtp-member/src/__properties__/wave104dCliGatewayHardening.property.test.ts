import assert from "node:assert/strict";
import { chmod, mkdir, readdir, readFile, symlink, writeFile } from "node:fs/promises";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { atomicEditTextFile } from "../configWrite/atomic.ts";
import { readMcpConnection } from "../configWrite/install.ts";
import { detectLocalAgents, type DetectDeps } from "../helper/knownAgents.ts";
import { createHelperServer, type HelperServerDeps } from "../helper/server.ts";
import type { HelperConfig, LocalAgent } from "../helper/types.ts";
import { parseUpArgs } from "../helper/up.ts";
import { parseInviteInput } from "../inviteRegistration.ts";
import { writeTextSecureExclusive } from "../secureFile.ts";
import { hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const HUB_ORIGIN = "https://hub.example";
const SECRET = "sk-live-wave104d-secret";
const PRIVATE_PATH = "/home/wave104d/private";
const HELPER_CONFIG: HelperConfig = {
  hubOrigin: HUB_ORIGIN,
  helperId: "helper-wave104d",
  helperToken: "helper-token-wave104d",
  deviceName: "wave104d-device",
  ownerUserId: "owner-wave104d",
  ownerDisplayName: "Wave104D",
  manualAgents: [],
};

function emptyDeps(overrides: Partial<HelperServerDeps>): HelperServerDeps {
  return {
    version: "0.0.0-wave104d",
    config: () => HELPER_CONFIG,
    pair: async () => HELPER_CONFIG,
    hub: () => null,
    agents: async () => [],
    rescan: async () => [],
    detectedAssistants: async () => [],
    discoverAssistants: async () => ({ assistants: [], checkedAt: new Date(0).toISOString() }),
    store: {
      async list() { return []; },
      async get() { return null; },
      async save() { throw new Error("save not expected"); },
      async remove() {},
      async nextFreePort() { return 8791; },
    },
    supervisor: {
      async start() {},
      async stop() {},
      async stopAll() {},
      async views() { return []; },
    },
    ...overrides,
  };
}

async function withServer(deps: HelperServerDeps, fn: (port: number) => Promise<void>): Promise<void> {
  const server = createHelperServer(deps);
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      server.off("error", reject);
      resolve();
    });
  });
  try {
    const address = server.address();
    assert.ok(address && typeof address === "object");
    await fn(address.port);
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

function getRaw(port: number, pathname: string): Promise<{ status: number; raw: string; json: unknown }> {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: "127.0.0.1", port, path: pathname, agent: false }, (res) => {
      const chunks: Buffer[] = [];
      res.on("data", (chunk: Buffer) => chunks.push(chunk));
      res.on("end", () => {
        const raw = Buffer.concat(chunks).toString("utf8");
        let json: unknown = null;
        try { json = JSON.parse(raw); } catch {}
        resolve({ status: res.statusCode ?? 0, raw, json });
      });
    });
    req.on("error", reject);
    req.end();
  });
}

const attackNoiseArb = fc.oneof(unicodeText(0, 80), hexText(20));

test("property: /api/agents never exposes executable paths or hostile discovery text", async () => {
  await fc.assert(
    fc.asyncProperty(attackNoiseArb, async (noise) => {
      const binaryPath = `${PRIVATE_PATH}/bin/claude`;
      const hostileVersion = `1.2.3 ${SECRET} ${binaryPath} ${noise}`;
      const detect: DetectDeps = {
        platform: "linux",
        findOnPath: async (name) => name === "claude" ? binaryPath : null,
        readVersion: async () => hostileVersion,
        exists: async () => false,
        hasBwrap: async () => true,
      };
      const agents = await detectLocalAgents(detect, null);
      assert.equal(agents.length > 0, true);
      await withServer(emptyDeps({ agents: async () => agents }), async (port) => {
        const response = await getRaw(port, "/api/agents");
        assert.equal(response.status, 200);
        assert.equal(response.raw.includes("binaryPath"), false);
        assert.equal(response.raw.includes(binaryPath), false);
        assert.equal(response.raw.includes(PRIVATE_PATH), false);
        assert.equal(response.raw.includes(SECRET), false);
        const rows = response.json as LocalAgent[];
        assert.equal(rows.every((row) => !("binaryPath" in row)), true);
      });
    }),
    { seed: propertySeed(1041), numRuns: PROPERTY_RUNS }
  );
});

test("property: unexpected gateway failures collapse to one closed reason without secret or path echo", async () => {
  await fc.assert(
    fc.asyncProperty(attackNoiseArb, async (noise) => {
      const deps = emptyDeps({
        agents: async () => {
          throw new Error(`${SECRET} ${PRIVATE_PATH} ${noise}`);
        },
      });
      await withServer(deps, async (port) => {
        const response = await getRaw(port, "/api/agents");
        assert.equal(response.status, 500);
        assert.deepEqual(response.json, { ok: false, reason: "internal_error" });
        assert.equal(response.raw.includes(SECRET), false);
        assert.equal(response.raw.includes(PRIVATE_PATH), false);
      });
    }),
    { seed: propertySeed(1042), numRuns: PROPERTY_RUNS }
  );
});

test("atomic config writes force 0600 on both the live file and the newest backup", async () => {
  await withTmp("mapr-wave104d-config-mode-", async (dir) => {
    const file = path.join(dir, "config.json");
    await writeFile(file, "{}\n", { mode: 0o640 });
    await chmod(file, 0o640);
    await atomicEditTextFile(file, () => ({ action: "write", text: '{"mcpServers":{}}\n' }));
    const { stat } = await import("node:fs/promises");
    assert.equal((await stat(file)).mode & 0o777, 0o600);
    assert.equal((await stat(`${file}.mapr-backup.1`)).mode & 0o777, 0o600);
  });
});

test("MCP connection import rejects a symlink instead of following it", async () => {
  await withTmp("mapr-wave104d-mcp-symlink-", async (dir) => {
    const stateDir = path.join(dir, "state");
    await mkdir(stateDir, { recursive: true });
    const target = path.join(dir, "target.json");
    const content = JSON.stringify({
      url: "http://127.0.0.1:43110/mcp",
      token: "a".repeat(64),
    }) + "\n";
    await writeFile(target, content, { mode: 0o600 });
    await chmod(target, 0o600);
    await symlink(target, path.join(stateDir, "mcp.json"));
    await assert.rejects(readMcpConnection(stateDir, "seat-1"), /mcp_connection_unavailable/);
    assert.equal(await readFile(target, "utf8"), content);
  });
});

test("property: hub setup accepts only bare http(s) origins", () => {
  const invalidHubArb = fc.constantFrom(
    "https://user:pass@hub.example",
    "https://hub.example/path",
    "https://hub.example/?x=1",
    "https://hub.example/#fragment",
    "ftp://hub.example",
    "https://hub.example\\evil.example",
    "https://hub.example/%2e%2e"
  );
  fc.assert(
    fc.property(invalidHubArb, (hub) => {
      assert.throws(() => parseUpArgs({ hub }, {}, os.homedir()), /--hub/);
    }),
    { seed: propertySeed(1043), numRuns: PROPERTY_RUNS }
  );
  for (const hub of ["http://127.0.0.1:8787", "https://hub.example"]) {
    assert.equal(parseUpArgs({ hub }, {}, os.homedir()).hubOrigin, hub);
  }
});

test("malformed invite percent-encoding fails with the closed CLI reason", () => {
  assert.throws(() => parseInviteInput("http://127.0.0.1:8790/join/%ZZ"), /^Error: invalid_invite_url$/);
  assert.throws(() => parseInviteInput("https://hub.example/invite/%E0%A4%A"), /^Error: invalid_invite_url$/);
});

test("exclusive secure identity writes create 0600 output and never overwrite an existing file", async () => {
  await withTmp("mapr-wave104d-identity-", async (dir) => {
    const file = path.join(dir, ".env");
    await writeTextSecureExclusive(file, "MAPR_AGENT_PRIVATE_KEY=0xfirst\n");
    const { stat } = await import("node:fs/promises");
    assert.equal((await stat(file)).mode & 0o777, 0o600);
    await assert.rejects(writeTextSecureExclusive(file, "MAPR_AGENT_PRIVATE_KEY=0xsecond\n"), /command_failed/);
    assert.equal(await readFile(file, "utf8"), "MAPR_AGENT_PRIVATE_KEY=0xfirst\n");
    assert.deepEqual((await readdir(dir)).filter((name) => name.endsWith(".tmp")), []);
  });
});
