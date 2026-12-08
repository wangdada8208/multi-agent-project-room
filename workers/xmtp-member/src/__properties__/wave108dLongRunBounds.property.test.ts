import assert from "node:assert/strict";
import { chmod, readFile, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import {
  appendJsonLineBounded,
  boundedJsonlCacheStats,
  MAX_BOUNDED_JSONL_TRACKED_FILES,
} from "../boundedJsonl.ts";
import { createSeatStore, createSeatSupervisor, type SupervisorDeps } from "../helper/seats.ts";
import { createWorkStateReporter } from "../helper/workStateReporter.ts";
import { createWorkstreamHeartbeatReporter } from "../helper/workstreamHeartbeatReporter.ts";
import type { EngineConfig } from "../engines/types.ts";
import type { HelperConfig, LocalAgent, SeatRecord } from "../helper/types.ts";
import { rotatePairingToken } from "../pairingCredentials.ts";
import { hexText, PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

function seatRecord(seatId: string): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "room",
    agentUsername: "agent",
    xmtpWalletKey: `0x${"11".repeat(32)}`,
    xmtpDbEncryptionKey: `0x${"22".repeat(32)}`,
    xmtpAddress: `0x${"1".repeat(40)}`,
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "token",
    consolePort: 9100,
    createdAt: new Date(0).toISOString(),
  };
}

function supervisorDeps(root: string, memberEntry: string): SupervisorDeps {
  const agent: LocalAgent = {
    key: "claude-code",
    kind: "claude-code",
    displayName: "Claude Code",
    source: "detected",
    binaryPath: "/usr/bin/claude",
    version: "test",
    loginState: "likely-ready",
  };
  return {
    store: createSeatStore(root),
    helper: () => ({ hubOrigin: "https://hub.example" }) as HelperConfig,
    agents: async () => [agent],
    engineFor: async (): Promise<EngineConfig> => ({ kind: "http-model", url: "http://127.0.0.1/x", apiKey: "k", timeoutMs: 1_000 }),
    memberEntry,
    rootDir: root,
    xmtpEnv: "dev",
    restartDelayMs: () => 10,
  };
}

test("property: bounded JSONL file-state cache stays capped while every file remains durable", async () => {
  const inputArb = fc.array(fc.integer({ min: 0, max: 9999 }), { minLength: 4, maxLength: 12 });
  await fc.assert(
    fc.asyncProperty(inputArb, async (values) => {
      await withTmp("mapr-wave108d-jsonl-", async (dir) => {
        const fileCount = MAX_BOUNDED_JSONL_TRACKED_FILES + 8;
        const files = Array.from({ length: fileCount }, (_, index) => path.join(dir, `events-${index}.jsonl`));
        await Promise.all(files.map((file, index) => appendJsonLineBounded(file, { index, value: values[index % values.length] })));
        const stats = boundedJsonlCacheStats();
        assert.ok(stats.trackedFiles <= stats.maxTrackedFiles, `tracked files ${stats.trackedFiles} exceed ${stats.maxTrackedFiles}`);
        await Promise.all(files.map((file, index) => appendJsonLineBounded(file, { index, again: true })));
        for (const [index, file] of files.entries()) {
          const lines = (await readFile(file, "utf8")).trim().split("\n");
          assert.equal(lines.length, 2);
          assert.deepEqual(JSON.parse(lines[0]), { index, value: values[index % values.length] });
          assert.deepEqual(JSON.parse(lines[1]), { index, again: true });
        }
        assert.ok(boundedJsonlCacheStats().trackedFiles <= MAX_BOUNDED_JSONL_TRACKED_FILES);
      });
    }),
    { seed: propertySeed(10801), numRuns: 3 }
  );
});

test("property: forgetting a seat serializes with an in-flight start and permits a clean later start", { timeout: 10_000 }, async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 3 }), async () => {
      await withTmp("mapr-wave108d-seat-forget-", async (root) => {
        const member = path.join(root, "member.mjs");
        await writeFile(member, `import { appendFileSync } from "node:fs";\nappendFileSync(process.env.XMTP_DB_DIRECTORY + "/pid", String(process.pid));\nsetInterval(() => {}, 1000);\n`, "utf8");
        const store = createSeatStore(root);
        await store.save(seatRecord("s-forget"));
        const supervisor = createSeatSupervisor(supervisorDeps(root, member));
        const pidFile = path.join(root, "seats", "s-forget", "xmtp", "dev", "pid");
        const forgetSeat = supervisor.forget;
        assert.ok(forgetSeat);
        const start = supervisor.start("s-forget");
        const forget = forgetSeat("s-forget");
        await Promise.all([start, forget]);
        await new Promise((resolve) => setTimeout(resolve, 80));
        await assert.rejects(readFile(pidFile, "utf8"), /ENOENT/);
        await supervisor.start("s-forget");
        await supervisor.stopAll();
      });
    }),
    { seed: propertySeed(10802), numRuns: 2 }
  );
});

test("reporters globally ignore late reports after stop", async () => {
  const credentials = () => ({ hubOrigin: "https://hub.example", helperToken: "token" });
  const target = { roomId: "room-1", seatId: "seat-1" };
  let workStatePosts = 0;
  const workState = createWorkStateReporter({
    credentials,
    fetchImpl: (async () => {
      workStatePosts += 1;
      return new Response(null, { status: 204 });
    }) as typeof fetch,
    debounceMs: 0,
  });
  await workState.report(target, "working");
  workState.stop();
  await workState.report(target, "idle");
  await workState.flush();
  assert.equal(workStatePosts, 1);

  let heartbeatPosts = 0;
  const heartbeat = createWorkstreamHeartbeatReporter({
    credentials,
    fetchImpl: (async () => {
      heartbeatPosts += 1;
      return new Response(null, { status: 204 });
    }) as typeof fetch,
    debounceMs: 0,
  });
  await heartbeat.report(target, { kind: "assistant_started" });
  heartbeat.stop();
  await heartbeat.report(target, { kind: "assistant_finished" });
  await heartbeat.flush();
  assert.equal(heartbeatPosts, 1);
});

test("property: pairing env reads never follow symlinks", async () => {
  const tokenArb = hexText(16);
  await fc.assert(
    fc.asyncProperty(tokenArb, async (token) => {
      await withTmp("mapr-wave108d-pairing-link-", async (dir) => {
        const target = path.join(dir, "target.env");
        const link = path.join(dir, ".env");
        const original = `MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=${token}\nHUB_TOKEN=${token}\n`;
        await writeFile(target, original, { mode: 0o600 });
        await chmod(target, 0o600);
        await symlink(target, link);
        await assert.rejects(
          rotatePairingToken({ envFile: link, seatId: "seat-1", previousToken: token, nextToken: `${token}-next` }),
        );
        assert.equal(await readFile(target, "utf8"), original);
      });
    }),
    { seed: propertySeed(10803), numRuns: PROPERTY_RUNS }
  );
});
