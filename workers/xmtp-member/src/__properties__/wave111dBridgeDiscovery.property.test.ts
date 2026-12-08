import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { PassThrough } from "node:stream";
import test, { type TestContext } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import * as fc from "fast-check";
import { signLedgerCheckpoint } from "../activity.ts";
import { parseBridgeArgs, runBridge } from "../bot-bridge.ts";
import { syncSeatActivityToHub } from "../helper/activitySync.ts";
import { createAgentScanCache } from "../helper/agentScanCache.ts";
import { discoverAssistants } from "../helper/discoverAssistants.ts";
import { detectLocalAgents, type DetectDeps } from "../helper/knownAgents.ts";
import { hexText, propertySeed, withTmp } from "./propertyTestUtils.ts";

type BridgeDeps = NonNullable<Parameters<typeof runBridge>[2]>;
type BridgeAgent = Awaited<ReturnType<NonNullable<BridgeDeps["createAgent"]>>>;
type IncomingText = Parameters<BridgeAgent["onText"]>[0];

function shellQuote(value: string): string {
  return `'${value.replace(/'/g, `'"'"'`)}'`;
}

async function until(predicate: () => boolean | Promise<boolean>, timeoutMs = 1_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (!await predicate()) {
    assert.ok(Date.now() < deadline, "等候的桥接行为未发生");
    await sleep(5);
  }
}

async function bridgeFixture(t: TestContext, createAgentOverride?: BridgeDeps["createAgent"]) {
  const root = await mkdtemp(path.join(os.tmpdir(), "mapr-pbt-111d-bridge-"));
  const log: string[] = [];
  const sent: string[] = [];
  const input = new PassThrough();
  let handler: IncomingText | undefined;
  let run: Promise<void> | undefined;
  const createAgent = createAgentOverride ?? (async (): Promise<BridgeAgent> => ({
    start: async () => {},
    stop: async () => {},
    syncGroup: async () => true,
    onText: (listen) => { handler = listen; },
    sendText: async (_group, text) => { sent.push(text); },
  }));
  t.after(async () => {
    if (run) process.emit("SIGTERM");
    await run?.catch(() => {});
    input.destroy();
    await rm(root, { recursive: true, force: true });
  });
  return {
    root,
    log,
    sent,
    input,
    launch(args: string[], deps: BridgeDeps = {}) {
      const options = parseBridgeArgs(["--state-dir", root, "--poll-ms", "20", ...args], {});
      run = runBridge(options, { stdout: (line) => log.push(line), stderr: (line) => log.push(line) }, {
        ...deps,
        createAgent: deps.createAgent ?? createAgent,
        input,
      });
      void run.catch(() => {});
      return run;
    },
    async emitMany(texts: string[]) {
      assert.ok(handler);
      await Promise.all(texts.map((text) => handler!({
        conversation: { id: "group-1" },
        getSenderAddress: async () => "0x1111111111111111111111111111111111111111",
        message: { content: text, sentAt: new Date() },
      })));
    },
  };
}

test("property: bridge exec work is serialized and the pending inbound backlog is bounded", { timeout: 10_000 }, async (t) => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 5, max: 7 }), async (count) => {
      const fixture = await bridgeFixture(t);
      const orderFile = path.join(fixture.root, "exec-order.txt");
      const probe = path.join(fixture.root, "probe.sh");
      await writeFile(probe, `#!/bin/sh\nprintf S >> ${shellQuote(orderFile)}\nsleep 0.08\nprintf E >> ${shellQuote(orderFile)}\n`, { mode: 0o700 });
      await chmod(probe, 0o700);
      const run = fixture.launch(["--group", "group-1", "--exec", shellQuote(probe)], { maxPendingEvents: 2 } as BridgeDeps);
      await until(() => fixture.log.some((line) => line.includes("开始收发")));
      await fixture.emitMany(Array.from({ length: count }, (_, index) => `work-${index}`));
      await until(async () => {
        try {
          const order = await readFile(orderFile, "utf8");
          return (order.match(/E/g) ?? []).length > 0 && !order.endsWith("S");
        } catch {
          return false;
        }
      }, 3_000);
      await sleep(150);
      const order = await readFile(orderFile, "utf8").catch(() => "");
      assert.match(order, /^(?:SE)+$/);
      assert.ok(order.length / 2 <= 3, `active plus bounded pending work must not process every event: ${order}`);
      assert.ok(order.length / 2 < count, `unbounded fan-out still processed all ${count} events: ${order}`);
      process.emit("SIGTERM");
      await run;
    }),
    { seed: propertySeed(11101), numRuns: 2 }
  );
});

test("property: exec replies are capped in UTF-8 bytes without splitting a code point", { timeout: 10_000 }, async (t) => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 22_000, max: 24_000 }), async (repeat) => {
      const fixture = await bridgeFixture(t);
      const command = `${shellQuote(process.execPath)} -e ${shellQuote(`process.stdout.write("字".repeat(${repeat}))`)}`;
      const run = fixture.launch(["--group", "group-1", "--exec", command]);
      await until(() => fixture.log.some((line) => line.includes("开始收发")));
      await fixture.emitMany(["reply-size"]);
      await until(() => fixture.sent.length === 1, 3_000);
      const bytes = Buffer.byteLength(fixture.sent[0] ?? "", "utf8");
      assert.ok(bytes <= 64 * 1024, `exec reply exceeded the byte cap: ${bytes}`);
      assert.ok(bytes > 60_000, "the bounded reply should preserve the available prefix");
      assert.equal((fixture.sent[0] ?? "").includes("�"), false);
      process.emit("SIGTERM");
      await run;
    }),
    { seed: propertySeed(11102), numRuns: 2 }
  );
});

test("property: a hung XMTP send becomes a bounded failure instead of silently pinning the bridge", { timeout: 10_000 }, async (t) => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 10, max: 25 }), async (timeoutMs) => {
      const hangingAgent = async (): Promise<BridgeAgent> => ({
        start: async () => {},
        stop: async () => {},
        syncGroup: async () => true,
        onText: () => {},
        sendText: async () => new Promise<void>(() => {}),
      });
      const fixture = await bridgeFixture(t, hangingAgent);
      const run = fixture.launch(["--group", "group-1"], { xmtpCallTimeoutMs: timeoutMs } as BridgeDeps);
      await until(() => fixture.log.some((line) => line.includes("开始收发")));
      fixture.input.write("offline reply\n");
      await until(() => fixture.log.some((line) => line.includes("发送失败")), 500);
      process.emit("SIGTERM");
      await run;
    }),
    { seed: propertySeed(11103), numRuns: 2 }
  );
});

function seatRecord(seatId: string, roomId: string, xmtpAddress: string) {
  return {
    seatId,
    agentKey: "codex",
    roomId,
    roomName: "Room",
    agentUsername: "agent",
    xmtpWalletKey: `0x${"1".repeat(64)}`,
    xmtpDbEncryptionKey: `0x${"2".repeat(64)}`,
    xmtpAddress,
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "agent-token",
    consolePort: 8791,
    createdAt: new Date(0).toISOString(),
  };
}

test("property: activity sync evicts cursors for seats that no longer exist", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(hexText(8), { minLength: 2, maxLength: 8 }), async (ids) => {
      const progress = {
        checkpointSeq: new Map(ids.map((id, index) => [`seat-${id}-${index}`, index])),
        activitySeq: new Map(ids.map((id, index) => [`seat-${id}-${index}`, index])),
      };
      const client = {
        reportActivity: async () => ({ accepted: 0, duplicates: 0 }),
        reportCheckpoints: async () => ({ accepted: 0, duplicates: 0 }),
      };
      const store = { list: async () => [] };
      await syncSeatActivityToHub("/definitely/missing", store as never, client as never, progress);
      assert.equal(progress.checkpointSeq.size, 0);
      assert.equal(progress.activitySeq.size, 0);
    }),
    { seed: propertySeed(11104), numRuns: 12 }
  );
});

test("property: a symlinked activity checkpoint is never followed into another file", async (t) => {
  if (process.platform === "win32") {
    t.skip("POSIX symlink semantics are required");
    return;
  }
  await fc.assert(
    fc.asyncProperty(hexText(64), hexText(8), async (keyHex, idHex) => {
      await withTmp("mapr-pbt-111d-activity-", async (root) => {
        const seatId = `seat-${idHex}`;
        const roomId = `room-${idHex}`;
        const stateDir = path.join(root, "seats", seatId, "state");
        await mkdir(stateDir, { recursive: true });
        const outside = path.join(root, "outside-checkpoint.json");
        const checkpoint = await signLedgerCheckpoint({
          room_id: roomId,
          stream_id: "stream-1",
          head_seq: 1,
          head_hash: "0".repeat(64),
          entry_count: 1,
        }, `0x${keyHex === "0".repeat(64) ? `1${keyHex.slice(1)}` : keyHex}`);
        await writeFile(outside, JSON.stringify(checkpoint), "utf8");
        await symlink(outside, path.join(stateDir, "ledger-checkpoint.json"));
        const uploaded: unknown[] = [];
        const client = {
          reportActivity: async () => ({ accepted: 0, duplicates: 0 }),
          reportCheckpoints: async (checkpoints: unknown[]) => {
            uploaded.push(...checkpoints);
            return { accepted: checkpoints.length, duplicates: 0 };
          },
        };
        const store = { list: async () => [seatRecord(seatId, roomId, "0x1111111111111111111111111111111111111111")] };
        const progress = { checkpointSeq: new Map<string, number>(), activitySeq: new Map<string, number>() };
        await syncSeatActivityToHub(root, store as never, client as never, progress);
        assert.deepEqual(uploaded, []);
        assert.equal(progress.checkpointSeq.has(seatId), false);
      });
    }),
    { seed: propertySeed(11105), numRuns: 3 }
  );
});

test("property: invalid agent scan cache TTLs are rejected instead of pinning or churning scans", async () => {
  await fc.assert(
    fc.property(fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -1), (ttlMs) => {
      assert.throws(
        () => createAgentScanCache({ scan: async () => [], ttlMs }),
        /invalid_agent_scan_ttl/,
      );
    }),
    { seed: propertySeed(11106), numRuns: 8 }
  );
  assert.doesNotThrow(() => createAgentScanCache({ scan: async () => [], ttlMs: 0 }));
});

test("property: discovered version text drops absolute paths even after separators", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("at=", "path:", "at(", "at '", "at \""), async (prefix) => {
      const deps: DetectDeps = {
        platform: "linux",
        findOnPath: async (binary) => binary === "claude" ? "/fake/bin/claude" : null,
        readVersion: async () => `2.1.0 ${prefix}/home/alice/private-bin`,
        exists: async () => true,
      };
      const agents = await detectLocalAgents(deps, null);
      const claude = agents.find((agent) => agent.key === "claude-code");
      assert.equal(claude?.version, undefined, `path survived after ${prefix}`);

      const relativeDeps: DetectDeps = {
        ...deps,
        readVersion: async () => "custom group/model 2.1.0",
      };
      const relative = await detectLocalAgents(relativeDeps, null);
      assert.equal(relative.find((agent) => agent.key === "claude-code")?.version, "custom group/model 2.1.0");
    }),
    { seed: propertySeed(11107), numRuns: 10 }
  );
});

test("property: discovery version probes use a monotonic remaining-time budget", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 100, max: 2_000 }), async (backwardsJumpMs) => {
      const realDateNow = Date.now;
      let wallClock = 100_000;
      Date.now = () => wallClock;
      try {
        const versionTimeouts: number[] = [];
        await discoverAssistants({
          searchDirs: ["/probe"],
          platform: "linux",
          probeTimeoutMs: 100,
          totalTimeoutMs: 500,
          nowIso: () => "2026-12-08T00:00:00.000Z",
          isExecutable: async (filePath) => {
            if (!filePath.endsWith("/claude")) return false;
            await sleep(5);
            wallClock -= backwardsJumpMs;
            return true;
          },
          readVersion: async (_path, _args, timeoutMs) => {
            versionTimeouts.push(timeoutMs);
            return null;
          },
        });
        assert.equal(versionTimeouts.length, 1);
        assert.ok(versionTimeouts[0] <= 100, `wall-clock jump expanded the probe budget to ${versionTimeouts[0]}ms`);
      } finally {
        Date.now = realDateNow;
      }
    }),
    { seed: propertySeed(11108), numRuns: 8 }
  );
});
