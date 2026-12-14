import assert from "node:assert/strict";
import { chmod, readFile, rename, rm, symlink, writeFile } from "node:fs/promises";
import type { AddressInfo } from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { checkpointFromVerification, signLedgerCheckpoint } from "../activity.ts";
import { ConsentQueue } from "../consentQueue.ts";
import type { ResultEnvelope, TaskEnvelope, VerdictEnvelope } from "../envelope.ts";
import { appendLedger, buildLedgerEntry, verifyLedger } from "../ledger.ts";
import { filterOutbound } from "../outboundFilter.ts";
import { normalizePolicy } from "../policy.ts";
import { admitConversation } from "../roomIngress.ts";
import {
  decide,
  effectiveRules,
  normalizeHubRoomSettings,
  normalizeRules,
  teamConfigPromptBlock,
} from "../rulesEngine.ts";
import { createOwnerConsoleServer } from "../ownerConsole.ts";
import { handleOwnerNotes, readOwnerNotesFile } from "../ownerNotesHttp.ts";
import { buildSeatPeerRoster, connectRoomRuntime, type RoomConnectionDeps } from "../runtime/roomConnection.ts";
import { createStreamRestartSupervisor, streamRestartDelayMs } from "../runtime/streamRestart.ts";
import { TaskStore, type TaskRecord } from "../taskStore.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const SEED = propertySeed(159);
const TIMER_MAX_MS = 2_147_483_647;
const STREAM_FAILURE_CAP = 1_024;
const GROUP_JOIN_GRACE_CAP_MS = 24 * 60 * 60_000;
const OWNER_NOTES_MAX_BYTES = 1024 * 1024;
const OWNER_NOTES_MAX_COUNT = 1_000;
const TASK_STORE_MAX_BYTES = 8 * 1024 * 1024;
const CONTROL_CHARS = ["\u0007", "\u0085", "\u200b", "\u200e", "\u2028", "\u2060", "\uD800"] as const;

const COORDINATOR = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";
const EXECUTOR = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
const OWNER_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80";

function patchClock(wallNow: () => number, monotonicNow: () => number): () => void {
  const originalWallNow = Date.now;
  const originalMonotonicNow = performance.now;
  Date.now = wallNow;
  performance.now = monotonicNow;
  return () => {
    Date.now = originalWallNow;
    performance.now = originalMonotonicNow;
  };
}

async function missingGroupRuntime(dir: string, groupJoinGraceMs: number) {
  let syncs = 0;
  const agent = {
    client: {
      conversations: { sync: async () => { syncs += 1; }, syncAll: async () => {} },
      preferences: { getInboxStates: async () => [] },
      inboxId: "self",
    },
    getConversationContext: async () => null,
    on: () => {},
  } as unknown as RoomConnectionDeps["agent"];
  let activeGroupId: string | null = "group-missing";
  let terminal = false;
  const deps: RoomConnectionDeps = {
    agent,
    config: { xmtpEnv: "dev" } as RoomConnectionDeps["config"],
    access: { mode: "watch", caps: new Set() } as RoomConnectionDeps["access"],
    captureRoom: false,
    managedSeatId: "seat",
    selfAddress: EXECUTOR,
    stateDir: dir,
    currentHubToken: () => "",
    activeGroupId: () => activeGroupId,
    setActiveGroupId: (next) => { activeGroupId = next; },
    activeGroupTerminal: () => terminal,
    markActiveGroupTerminal: () => { terminal = true; },
    groupJoinGraceMs,
    seatUnavailable: () => false,
    seatSignal: () => new AbortController().signal,
    seatPeerAddresses: new Set(),
    seatNamesByAddress: new Map(),
    setSeatPeerNames: () => {},
    messageSource: (sender, roomId, sentAt) => ({ sender, role: "unknown", roomId, sentAt: sentAt.toISOString() }),
    emitWorkState: () => {},
  };
  const runtime = await connectRoomRuntime(deps);
  return { runtime, terminal: () => terminal, syncs: () => syncs };
}

function sampleTask(requestId = "task-1", round = 1): TaskEnvelope {
  return {
    kind: "task",
    request_id: requestId,
    to: EXECUTOR,
    goal: "summarize the room decision",
    acceptance: ["one concise answer"],
    round,
  };
}

function sampleResult(requestId = "task-1", round = 1): ResultEnvelope {
  return {
    kind: "result",
    request_id: requestId,
    to: COORDINATOR,
    round,
    summary: "summary",
    evidence: ["evidence"],
  };
}

function sampleVerdict(requestId = "task-1", round = 1, accepted = false): VerdictEnvelope {
  return {
    kind: "verdict",
    request_id: requestId,
    to: EXECUTOR,
    round,
    accepted,
    challenge: accepted ? "" : "try again",
  };
}

function durableTaskRecord(requestId: string, over: Record<string, unknown> = {}): TaskRecord {
  const now = "2026-12-01T08:00:00.000Z";
  return {
    request_id: requestId,
    task: sampleTask(requestId),
    results: [],
    verdicts: [],
    status: "pending",
    created_at: now,
    updated_at: now,
    ...over,
  } as TaskRecord;
}

test("wave159d property: stream restart delays stay finite and inside the Node timer range", async () => {
  const extreme = fc.oneof(
    fc.integer({ min: 1, max: 100_000 }),
    fc.constant(1),
    fc.constant(0),
    fc.constant(-1),
    fc.constant(2_147_483_647),
    fc.constant(2 ** 40),
    fc.constant(Number.MAX_SAFE_INTEGER),
    fc.constant(Number.NaN),
    fc.constant(Number.POSITIVE_INFINITY),
    fc.constant(Number.NEGATIVE_INFINITY),
  );
  await fc.assert(
    fc.asyncProperty(
      extreme,
      extreme,
      extreme,
      fc.constantFrom(0, 0.5, 0.999999, 2, Number.NaN),
      async (failure, baseDelayMs, capDelayMs, randomUnit) => {
        const delay = streamRestartDelayMs(failure, () => randomUnit, { baseDelayMs, capDelayMs });
        assert.equal(Number.isFinite(delay), true, `delay must be finite for ${failure}/${baseDelayMs}/${capDelayMs}`);
        assert.ok(delay >= 1, `delay ${delay} must stay positive`);
        assert.ok(delay <= TIMER_MAX_MS, `delay ${delay} exceeds the Node timer ceiling`);
      },
    ),
    { seed: SEED, numRuns: PROPERTY_RUNS, endOnFailure: true },
  );
});

test("wave159d boundary: restart failure count remains capped across repeated start failures", async () => {
  let starts = 0;
  let supervisor!: ReturnType<typeof createStreamRestartSupervisor>;
  supervisor = createStreamRestartSupervisor({
    start: async () => {
      starts += 1;
      if (starts >= STREAM_FAILURE_CAP + 2) supervisor.stop();
      throw new Error("start failed");
    },
    stop: async () => {},
    isStopped: () => false,
    sleep: async () => {},
    baseDelayMs: 1,
    capDelayMs: 1,
    random: () => 0,
  });
  await supervisor.noteStreamError();
  assert.equal(starts, STREAM_FAILURE_CAP + 2);
  assert.equal(supervisor.failures(), STREAM_FAILURE_CAP);
});

test("wave159d boundary: missing-room grace uses the monotonic clock despite wall-clock rollback", async () => {
  await withTmp("wave159d-room-clock-", async (dir) => {
    let wallClock = 10_000_000;
    let monotonicClock = 100_000;
    const restoreClock = patchClock(() => wallClock, () => monotonicClock);
    try {
      const { runtime, terminal } = await missingGroupRuntime(dir, 100);
      try {
        await runtime.restoreInbox();
        wallClock = 0;
        monotonicClock += 101;
        await runtime.restoreInbox();
        assert.equal(terminal(), true, "wall-clock rollback must not stall terminal removal detection");
      } finally {
        clearInterval(runtime.historyTimer);
      }
    } finally {
      restoreClock();
    }
  });
});

test("wave159d property: nonfinite join grace falls back and finite grace is bounded", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, GROUP_JOIN_GRACE_CAP_MS + 60_000),
      async (configuredGrace) => {
        await withTmp("wave159d-room-grace-", async (dir) => {
          let wallClock = 10_000_000;
          let monotonicClock = 100_000;
          const restoreClock = patchClock(() => wallClock, () => monotonicClock);
          try {
            const { runtime, terminal } = await missingGroupRuntime(dir, configuredGrace);
            try {
              await runtime.restoreInbox();
              monotonicClock += 1;
              await runtime.restoreInbox();
              assert.equal(terminal(), false, `grace ${configuredGrace} must not expire immediately`);
              const boundedMs = Number.isFinite(configuredGrace) ? GROUP_JOIN_GRACE_CAP_MS : 10 * 60_000;
              monotonicClock += boundedMs;
              await runtime.restoreInbox();
              assert.equal(terminal(), true, `grace ${configuredGrace} must expire at its bounded value`);
            } finally {
              clearInterval(runtime.historyTimer);
            }
          } finally {
            restoreClock();
          }
        });
      },
    ),
    { seed: SEED + 1, numRuns: 12, endOnFailure: true },
  );
});

test("wave159d property: Hub seat names with invisible Unicode reject the whole roster", async () => {
  const self = EXECUTOR;
  const peer = COORDINATOR;
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROL_CHARS), unicodeText(0, 8), async (control, noise) => {
      assert.throws(
        () => buildSeatPeerRoster([{ xmtp_address: peer, agent_display_name: `Claude${control}${noise}` }], self),
        /invalid_seat_peer_entry/,
        `control ${JSON.stringify(control)} must reject the roster`,
      );
    }),
    { seed: SEED + 2, numRuns: PROPERTY_RUNS, endOnFailure: true },
  );
  const roster = buildSeatPeerRoster([{ xmtp_address: peer, agent_display_name: "Claude 😀 助手" }], self);
  assert.deepEqual(roster.displayNames, ["Claude 😀 助手"]);
});

test("wave159d property: inactive standalone groups drop while unknown activity keeps legacy standalone behavior", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(false, null, undefined), fc.boolean(), async (active, dmHandoffEnabled) => {
      const admission = admitConversation({
        seatAvailable: true,
        roomSeat: false,
        activeGroupId: null,
        conversationId: "standalone-1",
        conversationActive: active,
        isGroup: true,
        dmHandoffEnabled,
      });
      if (active === false) {
        assert.deepEqual(admission, { kind: "drop", reason: "inactive_group" });
      } else {
        assert.deepEqual(admission, { kind: "admit", channel: "standalone-group" });
      }
    }),
    { seed: SEED + 3, numRuns: PROPERTY_RUNS, endOnFailure: true },
  );
});

test("wave159d property: rule keys with invisible Unicode are dropped or denied", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROL_CHARS), async (control) => {
      const scope = `gmail.${control}send`;
      const actor = `${EXECUTOR.slice(0, 20)}${control}${EXECUTOR.slice(20)}`;
      const normalized = normalizeRules({
        house: { [scope]: "cannot", "gmail.send": "ask" },
        actors: { [actor]: { "gmail.send": "allow" } },
      });
      assert.equal(normalized.house[scope], undefined);
      assert.deepEqual(normalized.house, { "gmail.send": "ask" });
      assert.deepEqual(normalized.actors, {});
      const policy = normalizePolicy({});
      const hit = decide(effectiveRules(policy), policy, { actor: EXECUTOR, kind: "action", scope });
      assert.equal(hit.decision, "cannot");
      assert.ok(hit.rule.startsWith("invalid_rule_key:"), hit.rule);
    }),
    { seed: SEED + 4, numRuns: PROPERTY_RUNS, endOnFailure: true },
  );
});

test("wave159d property: Hub room settings drop invisible-control text but keep normal markdown", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROL_CHARS), unicodeText(0, 8), async (control, noise) => {
      const settings = normalizeHubRoomSettings({
        settings_version: 1,
        settings_json: {
          template_key: `template${control}`,
          team_config_markdown: `line one\nline two ${noise}${control}`,
          house_rules: {
            scopes: {},
            notes: [`note${control}`, "clean note"],
          },
        },
      });
      assert.ok(settings);
      assert.equal(settings.templateKey, undefined);
      assert.equal(settings.teamConfigMarkdown, undefined, `markdown with ${JSON.stringify(control)} must be dropped`);
      assert.deepEqual(settings.houseRules.notes, ["clean note"]);
    }),
    { seed: SEED + 5, numRuns: PROPERTY_RUNS, endOnFailure: true },
  );
  const clean = normalizeHubRoomSettings({
    settings_version: 1,
    settings_json: {
      template_key: "weekly-sync",
      team_config_markdown: "# 协作\n- 第一行\t保留\nemoji👨‍👩‍👧‍👦",
      house_rules: { scopes: {}, notes: ["ordinary note"] },
    },
  });
  assert.equal(clean?.templateKey, "weekly-sync");
  assert.equal(clean?.teamConfigMarkdown, "# 协作\n- 第一行\t保留\nemoji👨‍👩‍👧‍👦");
  assert.deepEqual(clean?.houseRules.notes, ["ordinary note"]);
});

test("wave159d property: team config prompt blocks control-laden markdown", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROL_CHARS), unicodeText(0, 8), async (control, noise) => {
      assert.equal(teamConfigPromptBlock(`safe prefix ${noise}${control}`), "");
    }),
    { seed: SEED + 6, numRuns: PROPERTY_RUNS, endOnFailure: true },
  );
  const clean = teamConfigPromptBlock("第一行\n第二行 emoji👨‍👩‍👧‍👦");
  assert.ok(clean.includes("<team_config>"));
  assert.ok(clean.includes("第一行\n第二行"));
});

test("wave159d property: outbound invisible Unicode fails closed while normal multiline Unicode survives", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...CONTROL_CHARS), unicodeText(0, 10), async (control, noise) => {
      const result = filterOutbound({ content: `hello${control}${noise}` });
      assert.deepEqual(result, { blocked: true, text: null }, `control ${JSON.stringify(control)} must block outbound text`);
    }),
    { seed: SEED + 7, numRuns: PROPERTY_RUNS, endOnFailure: true },
  );
  const ordinary = "line one\nline two\tindented\r\nemoji👨‍👩‍👧‍👦";
  assert.deepEqual(filterOutbound({ content: ordinary }), { blocked: false, text: ordinary });
  const evasive = filterOutbound({ content: "sec\u200bret", sensitiveKeywords: ["secret"] });
  assert.deepEqual(evasive, { blocked: true, text: null });
});

test("wave159d boundary: owner-notes JSONL keeps valid records and skips malformed shapes", async () => {
  await withTmp("wave159d-owner-notes-", async (dir) => {
    const file = path.join(dir, "owner-notes.jsonl");
    const validFirst = { self_name: "Codex", turns_seen: 1, action: "sent", block_reason: null };
    const validSecond = { self_name: "Claude", turns_seen: 2, action: "blocked", block_reason: "unapproved_day" };
    const malformed = [
      { self_name: 42, turns_seen: 1, action: "sent", block_reason: null },
      { self_name: "Codex", turns_seen: -1, action: "sent", block_reason: null },
      { self_name: "Codex", turns_seen: 1, action: "bogus", block_reason: null },
      { self_name: "bad\u200bname", turns_seen: 1, action: "sent", block_reason: null },
      { self_name: "Codex", turns_seen: 1, action: "blocked", block_reason: 7 },
    ];
    const lines = [
      JSON.stringify(validFirst),
      ...malformed.map((item) => JSON.stringify(item)),
      "{truncated",
      JSON.stringify(validSecond),
    ];
    await writeFile(file, `${lines.join("\n")}\n`, "utf8");
    assert.deepEqual(await readOwnerNotesFile(file), [validFirst, validSecond]);
  });
});

test("wave159d boundary: owner-notes state file is byte-bounded and does not follow symlinks", async () => {
  await withTmp("wave159d-owner-notes-file-", async (dir) => {
    const valid = { self_name: "Codex", turns_seen: 1, action: "sent", block_reason: null };
    const oversized = path.join(dir, "oversized.jsonl");
    await writeFile(oversized, `${JSON.stringify(valid)}\n${" ".repeat(OWNER_NOTES_MAX_BYTES)}`, "utf8");
    assert.deepEqual(await readOwnerNotesFile(oversized), []);

    const target = path.join(dir, "target.jsonl");
    const link = path.join(dir, "linked.jsonl");
    await writeFile(target, `${JSON.stringify(valid)}\n`, "utf8");
    await symlink(target, link);
    assert.deepEqual(await readOwnerNotesFile(link), []);
  });
});

test("wave159d boundary: owner-notes HTTP emits only validated closed-shape notes within the response cap", async () => {
  const valid = { self_name: "Codex", turns_seen: 1, action: "sent", block_reason: null };
  const malformed = [
    { self_name: "bad\u2028name", turns_seen: 1, action: "sent", block_reason: null },
    { self_name: "Codex", turns_seen: 1.5, action: "sent", block_reason: null },
    { self_name: "Codex", turns_seen: 1, action: "bogus", block_reason: null },
  ];
  const notes = [...malformed, ...Array.from({ length: OWNER_NOTES_MAX_COUNT + 5 }, () => valid)];
  const response = await handleOwnerNotes({ host: "127.0.0.1", notes: notes as any });
  assert.equal(response.status, 200);
  assert.equal(response.body.notes.length, OWNER_NOTES_MAX_COUNT);
  assert.ok(response.body.notes.every((note) => Object.keys(note).sort().join(",") === "action,block_reason,self_name,turns_seen"));
  assert.ok(response.body.notes.every((note) => note.self_name === "Codex"));
});

test("wave159d boundary: task store rejects duplicate durable request ids", async () => {
  await withTmp("wave159d-task-dupe-", async (dir) => {
    const file = path.join(dir, "tasks.json");
    const original = JSON.stringify([
      durableTaskRecord("task-dup"),
      durableTaskRecord("task-dup", { status: "completed" }),
    ]);
    await writeFile(file, original, "utf8");
    const store = new TaskStore(file);
    await assert.rejects(store.load(), /corrupt/i);
    assert.equal(await readFile(file, "utf8"), original);
  });
});

test("wave159d property: task store rejects malformed nested envelopes and timestamps", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("task_request_mismatch", "result_request_mismatch", "verdict_request_mismatch", "round_overflow", "bad_created_at", "bad_updated_at"),
      async (mutation) => {
        await withTmp("wave159d-task-shape-", async (dir) => {
          const file = path.join(dir, "tasks.json");
          const record = durableTaskRecord("task-1", {
            results: [sampleResult("task-1")],
            verdicts: [sampleVerdict("task-1")],
          });
          const raw = JSON.parse(JSON.stringify(record));
          if (mutation === "task_request_mismatch") raw.task.request_id = "other";
          if (mutation === "result_request_mismatch") raw.results[0].request_id = "other";
          if (mutation === "verdict_request_mismatch") raw.verdicts[0].request_id = "other";
          if (mutation === "round_overflow") raw.results[0].round = 65;
          if (mutation === "bad_created_at") raw.created_at = "2026-02-31T00:00:00.000Z";
          if (mutation === "bad_updated_at") raw.updated_at = `2026-12-01T08:00:00.000Z\u200b`;
          await writeFile(file, JSON.stringify([raw]), "utf8");
          await assert.rejects(new TaskStore(file).load(), /corrupt/i, mutation);
        });
      },
    ),
    { seed: SEED + 8, numRuns: PROPERTY_RUNS, endOnFailure: true },
  );
});

test("wave159d boundary: task store state file has a byte ceiling", async () => {
  await withTmp("wave159d-task-large-", async (dir) => {
    const file = path.join(dir, "tasks.json");
    await writeFile(file, `${JSON.stringify([durableTaskRecord("task-1")])}\n${" ".repeat(TASK_STORE_MAX_BYTES)}`, "utf8");
    await assert.rejects(new TaskStore(file).load(), /too large|corrupt/i);
  });
});

test("wave159d boundary: task store mutations respect round state and terminal immutability", async () => {
  await withTmp("wave159d-task-state-", async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    assert.equal(await store.add(sampleTask("task-1")), true);
    assert.equal(await store.recordVerdict("task-1", sampleVerdict("task-1"), "retrying"), false, "a verdict without the round result must not move state");
    assert.equal(await store.recordResult("task-1", sampleResult("task-1", 2)), false, "a future-round result must not skip the active round");
    assert.equal(await store.recordResult("task-1", sampleResult("task-1", 1)), true);
    assert.equal(await store.recordVerdict("task-1", sampleVerdict("task-1", 1, true), "completed"), true);
    const settled = store.get("task-1");
    assert.equal(settled?.status, "completed");
    assert.equal(await store.recordResult("task-1", sampleResult("task-1", 2)), false, "terminal tasks must not accept late results");
    assert.equal(await store.recordVerdict("task-1", sampleVerdict("task-1", 1), "retrying"), false, "terminal tasks must not reopen");
    assert.deepEqual(store.get("task-1"), settled);
  });
});

async function startCheckpointConsole(dir: string) {
  const queue = new ConsentQueue(path.join(dir, "consents.json"));
  const ledgerFile = path.join(dir, "ledger.jsonl");
  const checkpointFile = path.join(dir, "ledger-checkpoint.json");
  const server = createOwnerConsoleServer({
    selfAddress: COORDINATOR,
    queue,
    readLedger: async () => [],
    readInbox: async () => [],
    readOwnerNotes: async () => [],
    approve: async () => ({ ok: true }),
    deny: async () => ({ ok: true }),
    sendRequest: async () => ({ ok: true }),
    ledgerFile,
    ledgerCheckpointFile: checkpointFile,
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  return {
    server,
    base: `http://127.0.0.1:${(server.address() as AddressInfo).port}`,
    ledgerFile,
    checkpointFile,
  };
}

async function checkpointIgnoreCase(mutation: "symlink" | "oversize") {
  await withTmp(`wave159d-checkpoint-${mutation}-`, async (dir) => {
    const { server, base, ledgerFile, checkpointFile } = await startCheckpointConsole(dir);
    try {
      for (let index = 0; index < 3; index += 1) {
        await appendLedger(ledgerFile, buildLedgerEntry({
          now: new Date(`2026-12-01T08:0${index}:00.000Z`),
          kind: "action_queued",
          requestId: `checkpoint-${index}`,
          peer: EXECUTOR,
          scope: "gmail.send",
        }));
      }
      const verification = await verifyLedger(ledgerFile);
      const checkpoint = await signLedgerCheckpoint(
        checkpointFromVerification(verification, { room_id: "room-1", stream_id: COORDINATOR }),
        OWNER_KEY,
      );
      await writeFile(checkpointFile, JSON.stringify(checkpoint), { encoding: "utf8", mode: 0o600 });
      await chmod(checkpointFile, 0o600);
      const fullLedger = await readFile(ledgerFile, "utf8");
      const truncatedLedger = `${fullLedger.trim().split("\n").slice(0, 2).join("\n")}\n`;

      await writeFile(ledgerFile, truncatedLedger, "utf8");
      const control = await (await fetch(`${base}/api/activity`)).json();
      assert.equal(
        control.integrity.issues.some((issue: { code?: string }) => issue.code === "anchor_truncated"),
        true,
        "test setup must prove a valid regular checkpoint is active",
      );

      await writeFile(ledgerFile, fullLedger, "utf8");
      if (mutation === "symlink") {
        const target = path.join(dir, "checkpoint-target.json");
        await rename(checkpointFile, target);
        await symlink(target, checkpointFile);
      } else {
        await writeFile(checkpointFile, `${JSON.stringify(checkpoint)}\n${" ".repeat(64 * 1024)}`, "utf8");
      }
      await writeFile(ledgerFile, truncatedLedger, "utf8");
      const bounded = await (await fetch(`${base}/api/activity`)).json();
      assert.equal(
        bounded.integrity.issues.some((issue: { code?: string }) => issue.code === "anchor_truncated"),
        false,
        `${mutation} checkpoint must be ignored rather than trusted`,
      );
    } finally {
      server.close();
    }
  });
}

test("wave159d boundary: owner console ignores symlinked or oversized ledger checkpoints", async () => {
  await checkpointIgnoreCase("symlink");
  await checkpointIgnoreCase("oversize");
});
