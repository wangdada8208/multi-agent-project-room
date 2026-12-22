import assert from "node:assert/strict";
import { chmod, lstat, mkdir, mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import { checkpointFromVerification, signLedgerCheckpoint } from "../activity.ts";
import { memberAccess } from "../capabilities.ts";
import { ConsentQueue } from "../consentQueue.ts";
import type { TaskEnvelope } from "../envelope.ts";
import { buildResult, buildTaskPrompt } from "../executor.ts";
import { syncSeatActivityToHub, type ActivitySyncProgress } from "../helper/activitySync.ts";
import {
  ASSISTANT_DISCOVERY_SPECS,
  discoverAssistants,
  extractSemanticVersion,
  sanitizeAssistantDiscoveryReport,
} from "../helper/discoverAssistants.ts";
import type { HubClient } from "../helper/hubClient.ts";
import type { DetectDeps } from "../helper/knownAgents.ts";
import { createSeatStore, type SeatStore, type SeatSupervisor } from "../helper/seats.ts";
import type { HelperConfig, SeatRecord } from "../helper/types.ts";
import { createHelperRuntime, parseUpArgs, ROOM_SETTINGS_FILENAME } from "../helper/up.ts";
import {
  appendLedger,
  buildLedgerEntry,
  computeEntryHash,
  LEDGER_GENESIS_PREV_HASH,
  verifyLedger,
  verifyLedgerEntries,
  type LedgerEntry,
} from "../ledger.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { clearRevokedPairing, explicitRevocation, recordPairingKeys, rotatePairingToken } from "../pairingCredentials.ts";
import { RoomInbox } from "../roomInbox.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { bindGroupToHub, loadConfigFromEnv, normalizeOwnerNotesPort } from "../runtime/config.ts";
import {
  createConsentLifecycleReconciler,
  createLedgerCheckpointWriter,
  createMaintenanceTimer,
} from "../runtime/maintenance.ts";
import { signedDisclosureOutbox } from "./propertyTestUtils.ts";

const runs = { seed: 183_004, numRuns: 20 };
const diskRuns = { ...runs, numRuns: 5 };
const OWNER_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
const OWNER_ADDR = privateKeyToAccount(OWNER_KEY).address.toLowerCase();
const PEER_ADDR = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";
const NOW = new Date("2026-12-19T00:00:00.000Z");
const BASE_TASK: TaskEnvelope = {
  kind: "task",
  request_id: "task-183d",
  to: OWNER_ADDR,
  round: 1,
  goal: "Summarize status",
  acceptance: ["Cite sources"],
};
const EMPTY_DETECT: DetectDeps = {
  platform: "linux",
  findOnPath: async () => null,
  readVersion: async () => null,
  exists: async () => false,
  hasBwrap: async () => false,
  hasDarwinSandbox: async () => false,
};

const safeId = fc.stringMatching(/^[a-z][a-z0-9]{0,12}$/);
const safeCapList = fc.subarray(["mcp", "watch", "send", "notify"] as const, { minLength: 0 });
const nonAsciiSpace = fc.constantFrom("\u00a0", "\ufeff", "\u2028", "\u2029", "\u2000", "\u3000");
const defaultIgnorable = fc.constantFrom("\u034f", "\u115f", "\u1160", "\u3164", "\uffa0");

async function withDir<T>(fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "wave183d-"));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

async function writePairedHelperConfig(rootDir: string): Promise<void> {
  await mkdir(rootDir, { recursive: true, mode: 0o700 });
  await chmod(rootDir, 0o700);
  const cfg: HelperConfig = {
    hubOrigin: "https://hub.example",
    helperId: "helper-183d",
    helperToken: "mhp_183d.secret",
    deviceName: "dev-box",
    ownerUserId: "u-183d",
    ownerDisplayName: "Alice",
    manualAgents: [],
  };
  const file = path.join(rootDir, "helper.json");
  await writeFile(file, JSON.stringify(cfg, null, 2), { encoding: "utf8", mode: 0o600 });
  await chmod(file, 0o600);
}

function makeSeatRecord(overrides: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId: "seat-1",
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "Room 1",
    agentUsername: "alice-claude",
    xmtpWalletKey: OWNER_KEY,
    xmtpDbEncryptionKey: "0x" + "11".repeat(32),
    xmtpAddress: OWNER_ADDR,
    xmtpGroupId: "group-1",
    allowedSenders: [PEER_ADDR],
    agentToken: "tok-1",
    consolePort: 8801,
    createdAt: NOW.toISOString(),
    ...overrides,
  };
}

function noopSupervisor(): SeatSupervisor {
  return {
    async start() {},
    async stop() {},
    async stopAll() {},
    async views() { return []; },
  };
}

// ── A. capabilities.ts (4 tests) ─────────────────────────────────────────────

test("capabilities rejects non-ASCII whitespace around valid capability tokens", () => {
  fc.assert(fc.property(fc.constantFrom("mcp", "watch", "send", "notify"), nonAsciiSpace, fc.boolean(), (cap, ws, trailing) => {
    const raw = trailing ? `${cap}${ws}` : `${ws}${cap}`;
    assert.throws(() => memberAccess(raw, "active"), /unknown_capability/);
  }), runs);
});

test("capabilities rejects non-string runtime raw values with unknown_capability", () => {
  fc.assert(fc.property(fc.constantFrom(null, 42, true, {}, ["mcp"]), (bad) => {
    assert.throws(() => memberAccess(bad as unknown as string, "active"), /unknown_capability/);
  }), runs);
});

test("capabilities accepts valid ASCII-space-separated subsets when policy invariants hold", () => {
  fc.assert(fc.property(safeCapList, fc.integer({ min: 0, max: 3 }), (caps, padCount) => {
    const hasSend = caps.includes("send");
    const effective = hasSend && !caps.includes("mcp") ? [...caps, "mcp"] : caps;
    const mode = effective.includes("watch") ? "watch" : "active";
    const pad = " ".repeat(padCount);
    const raw = effective.map((c) => `${pad}${c}${pad}`).join(",");
    const access = memberAccess(raw, mode);
    assert.equal(access.mode, mode);
    assert.equal(access.caps.size, effective.length);
  }), runs);
});

test("capabilities denies watch mode without watch cap and send cap without mcp cap", () => {
  fc.assert(fc.property(safeCapList, (caps) => {
    const withoutWatch = caps.filter((c) => c !== "watch");
    if (!withoutWatch.includes("send") || withoutWatch.includes("mcp")) {
      assert.throws(() => memberAccess(withoutWatch.join(","), "watch"), /capability_denied:watch/);
    }
    const sendWithoutMcp = ["send", ...caps.filter((c) => c !== "mcp" && c !== "send")];
    assert.throws(() => memberAccess(sendWithoutMcp.join(","), "active"), /capability_denied:mcp/);
  }), runs);
});

// ── B. executor.ts (4 tests) ─────────────────────────────────────────────────

test("buildResult rejects non-string runtime recipients with invalid_result_recipient", () => {
  fc.assert(fc.property(fc.constantFrom(null, undefined, 123, {}, []), (badTo) => {
    assert.throws(() => buildResult(BASE_TASK, "ok", badTo as unknown as string), /invalid_result_recipient/);
  }), runs);
});

test("buildResult treats JSON arrays as plain text rather than structured result objects", () => {
  const original = Object.getOwnPropertyDescriptor(Array.prototype, "summary");
  try {
    Object.defineProperty(Array.prototype, "summary", { value: "polluted", configurable: true });
    fc.assert(fc.property(fc.array(fc.string({ maxLength: 16 }), { maxLength: 4 }), (items) => {
      const modelText = JSON.stringify(items);
      const res = buildResult(BASE_TASK, modelText, OWNER_ADDR);
      assert.equal(res.summary, modelText);
      assert.deepEqual(res.evidence, []);
    }), runs);
  } finally {
    if (original) Object.defineProperty(Array.prototype, "summary", original);
    else delete (Array.prototype as { summary?: unknown }).summary;
  }
});

test("buildResult normalizes recipient case, strips controls, and bounds summary and evidence", () => {
  fc.assert(fc.property(
    fc.string({ maxLength: 2400 }),
    fc.array(fc.string({ maxLength: 600 }), { minLength: 0, maxLength: 15 }),
    (summary, evidence) => {
      const upperTo = OWNER_ADDR.toUpperCase().replace(/^0X/, "0x");
      const res = buildResult(BASE_TASK, JSON.stringify({ summary: `\u202e${summary}\u0000`, evidence }), upperTo);
      assert.equal(res.to, OWNER_ADDR);
      assert.ok(res.summary.length <= 2000);
      assert.ok(!res.summary.includes("\u202e") && !res.summary.includes("\u0000"));
      assert.ok(res.evidence.length <= 10);
      for (const item of res.evidence) assert.ok(item.length <= 500);
    },
  ), runs);
});

test("buildTaskPrompt frames task goal, acceptance criteria, round, and optional team config", () => {
  fc.assert(fc.property(safeId, safeId, fc.integer({ min: 1, max: 10 }), fc.boolean(), (goal, crit, round, withTeam) => {
    const task: TaskEnvelope = { ...BASE_TASK, goal, acceptance: [crit], round };
    const prompt = buildTaskPrompt(task, withTeam ? { teamConfigMarkdown: "team-rule" } : undefined);
    assert.ok(prompt.includes(goal));
    assert.ok(prompt.includes(crit));
    assert.ok(prompt.includes(`第 ${round} 轮`));
    assert.equal(prompt.includes("<team_config>"), withTeam);
  }), runs);
});

// ── C. outboxRetry.ts (4 tests) ──────────────────────────────────────────────

test("OutboxRetryPolicy backoff is monotonic, bounded by capDelayMs, and opens at nextRetryAt", () => {
  fc.assert(fc.property(
    fc.integer({ min: 10, max: 5000 }),
    fc.integer({ min: 1, max: 20 }),
    fc.double({ min: 0, max: 1, noNaN: true }),
    (base, steps, rand) => {
      const cap = base * 8;
      let now = 1000;
      const policy = new OutboxRetryPolicy({ now: () => now, random: () => rand, baseDelayMs: base, capDelayMs: cap });
      let prev = 0;
      for (let i = 0; i < steps; i += 1) {
        policy.failure();
        const next = policy.nextRetryAt();
        assert.ok(next >= prev);
        assert.ok(next - now <= cap);
        assert.equal(policy.canRun(), false);
        now = next;
        assert.equal(policy.canRun(), true);
        prev = next;
      }
    },
  ), runs);
});

test("OutboxRetryPolicy ignores clock regressions and non-finite now readings", () => {
  fc.assert(fc.property(
    fc.integer({ min: 1000, max: 10_000 }),
    fc.constantFrom(NaN, Infinity, -Infinity, -500),
    (start, badNow) => {
      let now = start;
      const policy = new OutboxRetryPolicy({ now: () => now, random: () => 0.5, baseDelayMs: 1000, capDelayMs: 5000 });
      policy.failure();
      const target = policy.nextRetryAt();
      assert.ok(target > start);
      now = badNow;
      assert.equal(policy.canRun(), false);
      now = start - 500;
      assert.equal(policy.canRun(), false);
      now = target;
      assert.equal(policy.canRun(), true);
    },
  ), runs);
});

test("OutboxRetryPolicy resets backoff window after success", () => {
  fc.assert(fc.property(fc.integer({ min: 2, max: 8 }), (failuresBefore) => {
    let now = 500;
    const policy = new OutboxRetryPolicy({ now: () => now, random: () => 0.5, baseDelayMs: 100, capDelayMs: 10_000 });
    for (let i = 0; i < failuresBefore; i += 1) {
      policy.failure();
      now = policy.nextRetryAt();
    }
    policy.success();
    assert.equal(policy.canRun(), true);
    assert.equal(policy.nextRetryAt(), 0);
    policy.failure();
    assert.equal(policy.nextRetryAt() - now, 75);
  }), runs);
});

test("OutboxRetryPolicy stays finite when random throws or returns out-of-range values", () => {
  fc.assert(fc.property(fc.constantFrom(() => { throw new Error("rng"); }, () => -10, () => 99, () => NaN), (rng) => {
    const policy = new OutboxRetryPolicy({ now: () => 0, random: rng, baseDelayMs: 200, capDelayMs: 2000 });
    policy.failure();
    const next = policy.nextRetryAt();
    assert.ok(Number.isFinite(next) && next >= 100 && next <= 200);
  }), runs);
});

// ── D. helper/discoverAssistants.ts (5 tests) ────────────────────────────────

test("discoverAssistants clears probe timer when readVersion rejects before timeout", async (t) => {
  let cleared = 0;
  let scheduled = 0;
  const origSet = globalThis.setTimeout;
  const origClear = globalThis.clearTimeout;
  (globalThis as { setTimeout: typeof globalThis.setTimeout }).setTimeout = ((fn: () => void, ms?: number, ...args: unknown[]) => {
    if (ms !== undefined && ms >= 100 && ms <= 2500) scheduled += 1;
    return origSet(fn, ms, ...args);
  }) as typeof globalThis.setTimeout;
  (globalThis as { clearTimeout: typeof globalThis.clearTimeout }).clearTimeout = ((id: NodeJS.Timeout) => {
    cleared += 1;
    return origClear(id);
  }) as typeof globalThis.clearTimeout;
  t.after(() => {
    (globalThis as { setTimeout: typeof globalThis.setTimeout }).setTimeout = origSet;
    (globalThis as { clearTimeout: typeof globalThis.clearTimeout }).clearTimeout = origClear;
  });
  const report = await discoverAssistants({
    searchDirs: ["/probe"],
    platform: "linux",
    probeTimeoutMs: 500,
    totalTimeoutMs: 1000,
    nowIso: () => NOW.toISOString(),
    isExecutable: async (p) => p.endsWith("/claude"),
    readVersion: async () => {
      throw new Error("immediate_probe_failure");
    },
  });
  const claude = report.assistants.find((a) => a.id === "claude");
  assert.equal(claude?.installed, true);
  assert.equal(claude?.version, undefined);
  assert.ok(scheduled >= 1 && cleared >= scheduled, `expected all probe timers cleared: scheduled=${scheduled} cleared=${cleared}`);
});

test("extractSemanticVersion accepts strict semver and rejects leading zeros or >32 chars", () => {
  fc.assert(fc.property(
    fc.integer({ min: 0, max: 99 }),
    fc.integer({ min: 0, max: 99 }),
    fc.integer({ min: 0, max: 99 }),
    fc.constantFrom("", "v", "V"),
    (maj, min, pat, prefix) => {
      const ver = `${maj}.${min}.${pat}`;
      assert.equal(extractSemanticVersion(`tool ${prefix}${ver}`), ver);
      assert.equal(extractSemanticVersion(`0${maj + 1}.${min}.${pat}`), undefined);
      assert.equal(extractSemanticVersion(`${"9".repeat(30)}.${min}.${pat}`), undefined);
    },
  ), runs);
});

test("sanitizeAssistantDiscoveryReport always preserves exact 5 specs and valid checkedAt", () => {
  fc.assert(fc.property(fc.anything(), fc.string({ maxLength: 40 }), (input, badFallback) => {
    const report = sanitizeAssistantDiscoveryReport(input, badFallback);
    assert.deepEqual(report.assistants.map((a) => a.id), ASSISTANT_DISCOVERY_SPECS.map((s) => s.id));
    assert.match(report.checkedAt, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/);
  }), runs);
});

test("sanitizeAssistantDiscoveryReport strips version from not_installed and invalid versions from ready", () => {
  fc.assert(fc.property(safeId, (garbage) => {
    const report = sanitizeAssistantDiscoveryReport({
      assistants: [
        { id: "claude", installed: false, version: "1.2.3" },
        { id: "codex", installed: true, version: garbage },
      ],
      checkedAt: NOW.toISOString(),
    }, NOW.toISOString());
    const claude = report.assistants.find((a) => a.id === "claude");
    const codex = report.assistants.find((a) => a.id === "codex");
    assert.equal(claude?.installed, false);
    assert.equal(claude && "version" in claude, false);
    assert.equal(codex?.installed, true);
    assert.equal(codex?.version, undefined);
  }), runs);
});

test("discoverAssistants handles non-finite timeouts and never leaks executable paths", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom(0, -10, NaN, Infinity), async (badTimeout) => {
    const secretDir = "/home/secret-user/bin";
    const report = await discoverAssistants({
      searchDirs: [secretDir],
      platform: "linux",
      probeTimeoutMs: badTimeout,
      totalTimeoutMs: badTimeout,
      nowIso: () => NOW.toISOString(),
      isExecutable: async (p) => p === `${secretDir}/codex`,
      readVersion: async () => "codex 1.2.3",
    });
    assert.equal(JSON.stringify(report).includes(secretDir), false);
    assert.equal(report.assistants.find((a) => a.id === "codex")?.version, "1.2.3");
  }), { ...runs, numRuns: 4 });
});

// ── E. helper/activitySync.ts (5 tests) ──────────────────────────────────────

test("syncSeatActivityToHub skips seats whose roomId contains Default_Ignorable_Code_Point fillers", async () => {
  await fc.assert(fc.asyncProperty(defaultIgnorable, safeId, async (ignorable, suffix) => withDir(async (rootDir) => {
    const seat = makeSeatRecord({ roomId: `room${ignorable}${suffix}` });
    const store = { async list() { return [seat]; } } as unknown as SeatStore;
    await appendLedger(path.join(rootDir, "seats", seat.seatId, "state", "ledger.jsonl"), buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "req-1" }));
    let reported = 0;
    const client = {
      async reportActivity() { reported += 1; },
      async reportCheckpoints() { reported += 1; },
    } as unknown as HubClient;
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(rootDir, store, client, progress);
    assert.equal(reported, 0);
  })), diskRuns);
});

test("syncSeatActivityToHub skips dot-segment roomId values", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom(".", ".."), async (roomId) => withDir(async (rootDir) => {
    const seat = makeSeatRecord({ roomId });
    const store = { async list() { return [seat]; } } as unknown as SeatStore;
    await appendLedger(path.join(rootDir, "seats", seat.seatId, "state", "ledger.jsonl"), buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "req-dot" }));
    let reported = 0;
    const client = {
      async reportActivity() { reported += 1; },
      async reportCheckpoints() { reported += 1; },
    } as unknown as HubClient;
    await syncSeatActivityToHub(rootDir, store, client, { checkpointSeq: new Map(), activitySeq: new Map() });
    assert.equal(reported, 0);
  })), { ...diskRuns, numRuns: 2 });
});

test("syncSeatActivityToHub nulls subject_id when request_id contains Default_Ignorable_Code_Point fillers", async () => {
  await fc.assert(fc.asyncProperty(defaultIgnorable, safeId, async (ignorable, suffix) => withDir(async (rootDir) => {
    const seat = makeSeatRecord();
    const store = createSeatStore(rootDir);
    await store.save(seat);
    await appendLedger(
      path.join(rootDir, "seats", seat.seatId, "state", "ledger.jsonl"),
      buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: `req${ignorable}${suffix}` }),
    );
    const batches: unknown[][] = [];
    const client = {
      async reportActivity(events: unknown[]) { batches.push(events); },
      async reportCheckpoints() {},
    } as unknown as HubClient;
    await syncSeatActivityToHub(rootDir, store, client, { checkpointSeq: new Map(), activitySeq: new Map() });
    assert.equal(batches.length, 1);
    const evt = batches[0][0] as { subject_id: string | null };
    assert.equal(evt.subject_id, null);
  })), diskRuns);
});

test("syncSeatActivityToHub prunes cursors for removed seats and keeps activitySeq on upload failure", async () => {
  await withDir(async (rootDir) => {
    const seat = makeSeatRecord();
    const store = createSeatStore(rootDir);
    await store.save(seat);
    await appendLedger(path.join(rootDir, "seats", seat.seatId, "state", "ledger.jsonl"), buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "req-1" }));
    const progress: ActivitySyncProgress = {
      checkpointSeq: new Map([["gone-seat", 9]]),
      activitySeq: new Map([["gone-seat", 9]]),
    };
    const client = {
      async reportActivity() { throw new Error("hub_down"); },
      async reportCheckpoints() {},
    } as unknown as HubClient;
    await syncSeatActivityToHub(rootDir, store, client, progress);
    assert.equal(progress.checkpointSeq.has("gone-seat"), false);
    assert.equal(progress.activitySeq.has("gone-seat"), false);
    assert.equal(progress.activitySeq.has(seat.seatId), false);
  });
});

test("syncSeatActivityToHub uploads verified checkpoint and safe events without forbidden fields", async () => {
  await withDir(async (rootDir) => {
    const seat = makeSeatRecord();
    const store = createSeatStore(rootDir);
    await store.save(seat);
    const stateDir = path.join(rootDir, "seats", seat.seatId, "state");
    const ledgerPath = path.join(stateDir, "ledger.jsonl");
    await appendLedger(ledgerPath, buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "req-safe", payloadHash: "secret-hash" }));
    const ver = await verifyLedger(ledgerPath, { baseSigner: OWNER_ADDR });
    const cp = await signLedgerCheckpoint(checkpointFromVerification(ver, { room_id: seat.roomId, stream_id: OWNER_ADDR }), OWNER_KEY);
    await writeFile(path.join(stateDir, "ledger-checkpoint.json"), JSON.stringify(cp), { mode: 0o600 });
    const seenCp: unknown[] = [];
    const seenEvents: Record<string, unknown>[] = [];
    const client = {
      async reportCheckpoints(list: unknown[]) { seenCp.push(...list); },
      async reportActivity(events: Record<string, unknown>[]) { seenEvents.push(...events); },
    } as unknown as HubClient;
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(rootDir, store, client, progress);
    assert.equal(seenCp.length, 1);
    assert.equal(seenEvents.length, 1);
    assert.equal("payload_hash" in seenEvents[0], false);
    assert.equal(progress.checkpointSeq.get(seat.seatId), 1);
    assert.equal(progress.activitySeq.get(seat.seatId), 1);
  });
});

// ── F. ledger.ts (6 tests) ───────────────────────────────────────────────────

test("verifyLedgerEntries reports chain_fields_incomplete for malformed-typed chain fields", () => {
  fc.assert(fc.property(
    fc.constantFrom(
      { seq: "1" },
      { seq: 1.5 },
      { seq: null },
      { prev_hash: 123 },
      { prev_hash: null },
      { entry_hash: {} },
      { entry_hash: null },
    ),
    (badChain) => {
      const entry = { ...buildLedgerEntry({ now: NOW, kind: "request_sent" }), ...badChain } as unknown as LedgerEntry;
      const res = verifyLedgerEntries([entry]);
      assert.equal(res.ok, false);
      assert.ok(res.issues.some((i) => i.code === "chain_fields_incomplete"));
    },
  ), runs);
});

test("verifyLedger and appendLedger reject corrupted files with malformed-typed chain fields", async () => {
  await fc.assert(fc.asyncProperty(
    fc.constantFrom({ seq: "1" }, { seq: 1.5 }, { prev_hash: 99 }, { entry_hash: null }),
    async (badChain) => withDir(async (dir) => {
      const file = path.join(dir, "ledger.jsonl");
      const entry = { ...buildLedgerEntry({ now: NOW, kind: "request_sent" }), ...badChain };
      await writeFile(file, JSON.stringify(entry) + "\n", { mode: 0o600 });
      const res = await verifyLedger(file);
      assert.equal(res.ok, false);
      await assert.rejects(() => appendLedger(file, buildLedgerEntry({ now: NOW, kind: "request_sent" })), /corrupt/);
    }),
  ), diskRuns);
});

test("verifyLedger rejects unsafe integer seq values in entries and signed ledger_base", async () => {
  await withDir(async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    const unsafeSeq = Number.MAX_SAFE_INTEGER + 1;
    const entryHash = "a".repeat(64);
    const payload = { version: 1, seq: unsafeSeq, entry_hash: entryHash, signer: OWNER_ADDR };
    const canonical = JSON.stringify(Object.fromEntries(Object.entries(payload).sort(([a], [b]) => a.localeCompare(b))));
    const signature = await privateKeyToAccount(OWNER_KEY).signMessage({ message: `MAPR1-LEDGER-BASE ${canonical}` });
    const base = { ledger_base: { ...payload, signature } };
    await writeFile(file, JSON.stringify(base) + "\n", { mode: 0o600 });
    const baseRes = await verifyLedger(file, { baseSigner: OWNER_ADDR });
    assert.equal(baseRes.ok, false);
    assert.ok(baseRes.issues.some((i) => i.code === "invalid_base"));
    const entryRes = verifyLedgerEntries([{ ...buildLedgerEntry({ now: NOW, kind: "request_sent" }), seq: unsafeSeq, prev_hash: LEDGER_GENESIS_PREV_HASH, entry_hash: entryHash }]);
    assert.equal(entryRes.ok, false);
    assert.ok(entryRes.issues.some((i) => i.code === "chain_fields_incomplete"));
  });
});

test("appendLedger strips caller-supplied chain fields and produces a valid hash chain", async () => {
  await fc.assert(fc.asyncProperty(fc.array(safeId, { minLength: 1, maxLength: 5 }), async (ids) => withDir(async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    for (const [idx, reqId] of ids.entries()) {
      const forged = {
        ...buildLedgerEntry({ now: new Date(NOW.getTime() + idx * 1000), kind: "request_sent", requestId: reqId }),
        seq: 999,
        prev_hash: "forged",
        entry_hash: "forged",
      };
      await appendLedger(file, forged);
    }
    const res = await verifyLedger(file);
    assert.equal(res.ok, true);
    assert.equal(res.chained_entries, ids.length);
    assert.equal(res.head?.seq, ids.length);
  })), diskRuns);
});

test("verifyLedgerEntries detects tampering, sequence gaps, prev_hash breaks, and timestamp regression", () => {
  const e1Base: LedgerEntry = { ...buildLedgerEntry({ now: new Date("2026-12-19T00:00:10.000Z"), kind: "request_sent", requestId: "1" }), seq: 1, prev_hash: LEDGER_GENESIS_PREV_HASH };
  const e1: LedgerEntry = { ...e1Base, entry_hash: computeEntryHash(LEDGER_GENESIS_PREV_HASH, e1Base) };
  const e2Base: LedgerEntry = { ...buildLedgerEntry({ now: new Date("2026-12-19T00:00:05.000Z"), kind: "request_sent", requestId: "2" }), seq: 2, prev_hash: e1.entry_hash };
  const e2: LedgerEntry = { ...e2Base, entry_hash: computeEntryHash(e1.entry_hash!, e2Base) };
  assert.ok(verifyLedgerEntries([e1, e2]).issues.some((i) => i.code === "timestamp_regression"));
  assert.ok(verifyLedgerEntries([{ ...e1, reason: "tampered" }]).issues.some((i) => i.code === "entry_hash_mismatch"));
  assert.ok(verifyLedgerEntries([{ ...e1, seq: 3 }]).issues.some((i) => i.code === "sequence_gap"));
  assert.ok(verifyLedgerEntries([{ ...e1, prev_hash: "wrong" }]).issues.some((i) => i.code === "prev_link_mismatch"));
});

test("verifyLedgerEntries detects truncation and post-anchor hash mismatch", () => {
  const e1Base: LedgerEntry = { ...buildLedgerEntry({ now: NOW, kind: "request_sent" }), seq: 1, prev_hash: LEDGER_GENESIS_PREV_HASH };
  const e1: LedgerEntry = { ...e1Base, entry_hash: computeEntryHash(LEDGER_GENESIS_PREV_HASH, e1Base) };
  assert.ok(verifyLedgerEntries([e1], { anchoredCheckpoint: { head_seq: 2, head_hash: e1.entry_hash! } }).issues.some((i) => i.code === "anchor_truncated"));
  assert.ok(verifyLedgerEntries([e1], { anchoredCheckpoint: { head_seq: 1, head_hash: "b".repeat(64) } }).issues.some((i) => i.code === "anchor_hash_mismatch"));
});

// ── G. pairingCredentials.ts (6 tests) ───────────────────────────────────────

test("rotatePairingToken rejects previousToken containing CR, LF, or NUL", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom("\r", "\n", "\0"), async (bad) => withDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    await assert.rejects(
      () => rotatePairingToken({ envFile, seatId: "seat-1", previousToken: `old${bad}tok`, nextToken: "newtok" }),
      /invalid_pairing_token_rotation/,
    );
  })), diskRuns);
});

test("rotatePairingToken rotates duplicate stale token lines instead of falsely returning already_rotated", async () => {
  await fc.assert(fc.asyncProperty(safeId, safeId, async (oldSuffix, newSuffix) => withDir(async (dir) => {
    const oldTok = `old_${oldSuffix}`;
    const newTok = `new_${newSuffix}_x`;
    const envFile = path.join(dir, ".env");
    await writeFile(envFile, `MAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=${oldTok}\nMAPR_AGENT_TOKEN=${newTok}\n`, { mode: 0o600 });
    const res = await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: oldTok, nextToken: newTok });
    assert.equal(res, "rotated");
    const after = await readFile(envFile, "utf8");
    assert.equal(after.includes(oldTok), false);
    assert.equal(await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: oldTok, nextToken: newTok }), "already_rotated");
  })), diskRuns);
});

test("rotatePairingToken returns not_applicable when duplicate MAPR_SEAT_ID lines exist", async () => {
  await withDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    const original = "MAPR_SEAT_ID=seat-1\nMAPR_SEAT_ID=seat-2\nMAPR_AGENT_TOKEN=oldtok\n";
    await writeFile(envFile, original, { mode: 0o600 });
    const res = await rotatePairingToken({ envFile, seatId: "seat-2", previousToken: "oldtok", nextToken: "newtok" });
    assert.equal(res, "not_applicable");
    assert.equal(await readFile(envFile, "utf8"), original);
  });
});

test("rotatePairingToken is idempotent and preserves unrelated keys and 0600 mode", async () => {
  await fc.assert(fc.asyncProperty(safeId, async (suffix) => withDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    const oldTok = `old_${suffix}`;
    const newTok = `new_${suffix}`;
    await writeFile(envFile, `KEEP=yes\nMAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=${oldTok}\nHUB_TOKEN=${oldTok}\n`, { mode: 0o600 });
    assert.equal(await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: oldTok, nextToken: newTok }), "rotated");
    assert.equal(await rotatePairingToken({ envFile, seatId: "seat-1", previousToken: oldTok, nextToken: newTok }), "already_rotated");
    assert.equal((await stat(envFile)).mode & 0o777, 0o600);
    assert.equal(await readFile(envFile, "utf8"), `KEEP=yes\nMAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=${newTok}\nHUB_TOKEN=${newTok}\n`);
  })), diskRuns);
});

test("explicitRevocation rejects arrays with attached detail property and checks status/code strictly", () => {
  const arr = Object.assign([], { detail: "revoked" });
  assert.equal(explicitRevocation(401, arr), false);
  assert.equal(explicitRevocation(403, arr), false);
  fc.assert(fc.property(fc.constantFrom(401, 403), fc.constantFrom("revoked", "invalidated"), (status, code) => {
    assert.equal(explicitRevocation(status, { detail: code }), true);
    assert.equal(explicitRevocation(status, { detail: { code } }), true);
    assert.equal(explicitRevocation(500, { detail: code }), false);
    assert.equal(explicitRevocation(status, { detail: "temporary_error" }), false);
  }), runs);
});

test("clearRevokedPairing removes only seat credentials, routing keys, and digest-matched generated keys", async () => {
  await withDir(async (dir) => {
    const envFile = path.join(dir, ".env");
    const stateDir = path.join(dir, "state");
    await writeFile(
      envFile,
      "USER_KEEP=1\nXMTP_WALLET_KEY=user-wallet\nXMTP_DB_ENCRYPTION_KEY=gen-db\nMAPR_SEAT_ID=seat-1\nMAPR_AGENT_TOKEN=tok-1\nHUB_ROOM_ID=room-1\nXMTP_GROUP_ID=grp-1\n",
      { mode: 0o600 },
    );
    await recordPairingKeys(stateDir, "seat-1", new Map([["XMTP_DB_ENCRYPTION_KEY", "gen-db"]]), ["XMTP_DB_ENCRYPTION_KEY"]);
    await clearRevokedPairing({ envFile, stateDir, seatId: "seat-1", token: "tok-1" });
    assert.equal(await readFile(envFile, "utf8"), "USER_KEEP=1\nXMTP_WALLET_KEY=user-wallet\n");
  });
});

// ── H. runtime/config.ts (4 tests) ───────────────────────────────────────────

test("loadConfigFromEnv rejects MEMBER_MODEL_URL wrapped with non-ASCII whitespace", () => {
  fc.assert(fc.property(nonAsciiSpace, fc.boolean(), (ws, trailing) => {
    const url = trailing ? `https://model.example/v1${ws}` : `${ws}https://model.example/v1`;
    assert.throws(() => loadConfigFromEnv({ MEMBER_MODEL_URL: url }), /invalid_member_model_url/);
  }), runs);
});

test("loadConfigFromEnv normalizes empty HUB_ROOM_ID to undefined and rejects invalid room IDs", () => {
  assert.equal(loadConfigFromEnv({ HUB_ROOM_ID: "" }).hubRoomId, undefined);
  fc.assert(fc.property(fc.constantFrom(".", "..", "a b", "a\u200bb", "x".repeat(129)), (badRoom) => {
    assert.throws(() => loadConfigFromEnv({ HUB_ROOM_ID: badRoom }), /invalid_hub_room_id/);
  }), runs);
});

test("normalizeOwnerNotesPort accepts only canonical 1..65535 integers", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 65_535 }), (port) => {
    assert.equal(normalizeOwnerNotesPort(String(port)), String(port));
  }), runs);
  fc.assert(fc.property(fc.constantFrom("", "0", "65536", "+8787", " 8787", "8787 ", "123456"), (bad) => {
    assert.throws(() => normalizeOwnerNotesPort(bad), /invalid_owner_notes_port/);
  }), runs);
});

test("bindGroupToHub rejects invalid identifiers without calling fetchImpl", async () => {
  let called = 0;
  const fetchImpl = (async () => { called += 1; return new Response("ok"); }) as typeof fetch;
  await assert.rejects(() => bindGroupToHub("https://hub.example", "..", "tok", "grp-1", { fetchImpl }), /invalid_hub_room_id/);
  await assert.rejects(() => bindGroupToHub("https://hub.example", "room-1", "tok", ".bad", { fetchImpl }), /invalid_xmtp_group_id/);
  await assert.rejects(() => bindGroupToHub("https://hub.example", "room-1", "bad tok", "grp-1", { fetchImpl }), /invalid_hub_token/);
  await assert.rejects(() => bindGroupToHub("https://hub.example/path", "room-1", "tok", "grp-1", { fetchImpl }), /invalid_hub_base_url/);
  assert.equal(called, 0);
});

// ── I. runtime/maintenance.ts (4 tests) ──────────────────────────────────────

test("createConsentLifecycleReconciler stops when authorizationSignal swaps to a fresh aborted signal mid-run", async () => {
  await withDir(async (dir) => {
    const queue = new ConsentQueue(path.join(dir, "consents.json"));
    await queue.load();
    await queue.add({
      request_id: "swap-abort",
      requester: PEER_ADDR,
      conversation_id: "room-1",
      scope: "calendar.free_busy",
      purpose: "test",
      constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
      created_at: "2026-10-01T00:00:00.000Z",
    });
    await queue.claim("swap-abort", "approved", new Date("2026-10-01T00:00:01Z"));
    const outbox = await signedDisclosureOutbox({
      requestId: "swap-abort",
      requester: PEER_ADDR,
      constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
      now: new Date("2026-10-01T00:00:02Z"),
    });
    await queue.transition("swap-abort", "awaiting_receipt", new Date("2026-10-01T00:00:02Z"), {
      outbox,
      outbox_at: "2026-10-01T00:00:02.000Z",
      result_status: "executed",
    });
    const first = new AbortController();
    const second = new AbortController();
    let current = first.signal;
    let sends = 0;
    let emitted = 0;
    const reconcile = createConsentLifecycleReconciler({
      actionDeps: {
        selfAddress: OWNER_ADDR,
        privateKey: OWNER_KEY,
        queue,
        send: async () => { sends += 1; },
        appendLedger: async () => {
          // Swap to a fresh aborted controller without aborting the first signal.
          second.abort();
          current = second.signal;
        },
        now: () => new Date("2026-10-01T00:01:00Z"),
      },
      consentWorkState: () => null,
      emitConsentSettledWorkState: () => { emitted += 1; },
      authorizationSignal: () => {
        // On first expireDue call, swap right before resendPendingReceipts.
        return current;
      },
    });
    // Add an expiring local item (empty conversation_id) so expireDue calls appendLedger and swaps the signal without calling send.
    await queue.add({
      request_id: "expiring-1",
      requester: PEER_ADDR,
      conversation_id: "",
      scope: "calendar.free_busy",
      purpose: "test",
      constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
      created_at: "2026-09-01T00:00:00.000Z",
    });
    await reconcile();
    assert.equal(sends, 0);
    assert.equal(emitted, 0);
  });
});

test("createLedgerCheckpointWriter never rolls lastUploadedCheckpointSeq backwards on out-of-order upload completion", async () => {
  await withDir(async (dir) => {
    const ledgerPath = path.join(dir, "ledger.jsonl");
    const checkpointPath = path.join(dir, "checkpoint.json");
    const prevSeatId = process.env.MAPR_SEAT_ID;
    const origFetch = globalThis.fetch;
    process.env.MAPR_SEAT_ID = "seat-183d";
    const uploadedSeqs: number[] = [];
    const resolvers: Array<() => void> = [];
    globalThis.fetch = (async (_url: unknown, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body ?? "{}")) as { checkpoints?: Array<{ head_seq: number }> };
      const seq = body.checkpoints?.[0]?.head_seq ?? -1;
      uploadedSeqs.push(seq);
      if (uploadedSeqs.length <= 2) {
        await new Promise<void>((resolve) => { resolvers.push(resolve); });
      }
      return new Response("{}", { status: 200 });
    }) as typeof fetch;
    try {
      const writer = createLedgerCheckpointWriter({
        ledgerPath,
        checkpointPath,
        walletKey: OWNER_KEY,
        selfAddress: OWNER_ADDR,
        hubRoomId: "room-1",
        activeGroupId: () => "group-1",
        hubBaseUrl: "https://hub.example",
        currentHubToken: () => "tok-1",
        lifetimeSignal: new AbortController().signal,
      });
      await appendLedger(ledgerPath, buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "1" }));
      const p1 = writer();
      while (resolvers.length < 1) await new Promise((r) => setImmediate(r));
      await appendLedger(ledgerPath, buildLedgerEntry({ now: new Date(NOW.getTime() + 1000), kind: "request_sent", requestId: "2" }));
      const p2 = writer();
      while (resolvers.length < 2) await new Promise((r) => setImmediate(r));
      // Finish seq 2 FIRST, then seq 1 late.
      resolvers[1]();
      await p2;
      resolvers[0]();
      await p1;
      // Calling writer again at seq 2 must NOT re-upload seq 2.
      await writer();
      assert.deepEqual(uploadedSeqs, [1, 2]);
    } finally {
      globalThis.fetch = origFetch;
      if (prevSeatId === undefined) delete process.env.MAPR_SEAT_ID;
      else process.env.MAPR_SEAT_ID = prevSeatId;
    }
  });
});

test("createMaintenanceTimer clears interval immediately when lifetimeSignal aborts", async (t) => {
  let cleared = 0;
  let tick: (() => void) | undefined;
  const fakeTimer = { unref() { return this; } } as unknown as NodeJS.Timeout;
  const origSet = globalThis.setInterval;
  const origClear = globalThis.clearInterval;
  (globalThis as { setInterval: typeof globalThis.setInterval }).setInterval = ((cb: () => void) => { tick = cb; return fakeTimer; }) as typeof globalThis.setInterval;
  (globalThis as { clearInterval: typeof globalThis.clearInterval }).clearInterval = ((id: NodeJS.Timeout) => { if (id === fakeTimer) cleared += 1; }) as typeof globalThis.clearInterval;
  t.after(() => {
    (globalThis as { setInterval: typeof globalThis.setInterval }).setInterval = origSet;
    (globalThis as { clearInterval: typeof globalThis.clearInterval }).clearInterval = origClear;
  });
  const lifetime = new AbortController();
  let runsCount = 0;
  createMaintenanceTimer({
    accessMode: "active",
    seatUnavailable: () => false,
    reconcileConsentLifecycle: async () => { runsCount += 1; },
    writeLedgerCheckpoint: async () => { runsCount += 1; },
    hubRoomSettingsPath: "/missing/settings.json",
    applyHubRoomSettings: () => {},
    revocationReady: () => false,
    revocationReconciler: { reconcile: async () => {} },
    reportRevocationError: () => {},
    lifetimeSignal: lifetime.signal,
  });
  lifetime.abort();
  assert.equal(cleared, 1);
  tick?.();
  await new Promise((r) => setImmediate(r));
  assert.equal(runsCount, 0);
});

test("createMaintenanceTimer skips consent lane in watch mode or when seatUnavailable", async (t) => {
  let tick: (() => void) | undefined;
  const fakeTimer = { unref() { return this; } } as unknown as NodeJS.Timeout;
  const origSet = globalThis.setInterval;
  (globalThis as { setInterval: typeof globalThis.setInterval }).setInterval = ((cb: () => void) => { tick = cb; return fakeTimer; }) as typeof globalThis.setInterval;
  t.after(() => { (globalThis as { setInterval: typeof globalThis.setInterval }).setInterval = origSet; });
  let consentRuns = 0;
  let ledgerRuns = 0;
  createMaintenanceTimer({
    accessMode: "watch",
    seatUnavailable: () => false,
    reconcileConsentLifecycle: async () => { consentRuns += 1; },
    writeLedgerCheckpoint: async () => { ledgerRuns += 1; },
    hubRoomSettingsPath: "/missing/settings.json",
    applyHubRoomSettings: () => {},
    revocationReady: () => false,
    revocationReconciler: { reconcile: async () => {} },
    reportRevocationError: () => {},
  });
  tick?.();
  await new Promise((r) => setImmediate(r));
  assert.equal(consentRuns, 0);
  assert.equal(ledgerRuns, 1);
});

// ── J. roomHistorySync.ts (4 tests) ──────────────────────────────────────────

test("syncRoomHistory does not advance syncCursor to far-future poisoned timestamp when now() is NaN", async () => {
  await withDir(async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
    const futureMs = Date.UTC(2999, 0, 1);
    const futureNs = BigInt(futureMs) * 1_000_000n;
    const item: HistoryMessageLike = {
      id: "future-poison",
      senderInboxId: "peer",
      content: "hi",
      sentAt: new Date(futureMs),
      sentAtNs: futureNs,
    };
    const res = await syncRoomHistory({
      conversation: { async messages() { return [item]; } },
      selfInboxId: "self",
      inbox,
      sourceFor: () => ({ roomId: "r", sender: PEER_ADDR, role: "agent", sentAt: item.sentAt.toISOString() }),
      isEnvelope: () => false,
      resolveSender: async () => PEER_ADDR,
      now: () => NaN,
      pageLimit: 10,
      maxPages: 1,
    });
    assert.equal(res.skippedMalformed, 1);
    assert.equal(inbox.syncCursor, null);
  });
});

test("syncRoomHistory aborts cleanly on entry and during fetch", async () => {
  await withDir(async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
    const preAborted = new AbortController();
    preAborted.abort();
    await assert.rejects(
      () => syncRoomHistory({
        conversation: { async messages() { return []; } },
        selfInboxId: "self",
        inbox,
        sourceFor: () => ({ roomId: "r", sender: PEER_ADDR, role: "agent", sentAt: NOW.toISOString() }),
        isEnvelope: () => false,
        resolveSender: async () => PEER_ADDR,
        signal: preAborted.signal,
      }),
      { message: "history_sync_cancelled" },
    );
    const midAbort = new AbortController();
    await assert.rejects(
      () => syncRoomHistory({
        conversation: { async messages() { midAbort.abort(new Error("custom_abort")); return []; } },
        selfInboxId: "self",
        inbox,
        sourceFor: () => ({ roomId: "r", sender: PEER_ADDR, role: "agent", sentAt: NOW.toISOString() }),
        isEnvelope: () => false,
        resolveSender: async () => PEER_ADDR,
        signal: midAbort.signal,
      }),
      { message: "custom_abort" },
    );
  });
});

test("syncRoomHistory rejects non-monotonic page order and oversized batches", async () => {
  await withDir(async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
    const baseMs = NOW.getTime();
    const m = (id: string, ms: number): HistoryMessageLike => ({
      id, senderInboxId: "peer", content: id, sentAt: new Date(ms), sentAtNs: BigInt(ms) * 1_000_000n,
    });
    await assert.rejects(() => syncRoomHistory({
      conversation: { async messages() { return [m("b", baseMs + 2000), m("a", baseMs + 1000)]; } },
      selfInboxId: "self", inbox, now: () => baseMs + 5000,
      sourceFor: () => ({ roomId: "r", sender: PEER_ADDR, role: "agent", sentAt: NOW.toISOString() }),
      isEnvelope: () => false, resolveSender: async () => PEER_ADDR, pageLimit: 10,
    }), /invalid_history_message_order/);
    await assert.rejects(() => syncRoomHistory({
      conversation: { async messages() { return [m("1", baseMs), m("2", baseMs + 1)]; } },
      selfInboxId: "self", inbox, now: () => baseMs + 5000,
      sourceFor: () => ({ roomId: "r", sender: PEER_ADDR, role: "agent", sentAt: NOW.toISOString() }),
      isEnvelope: () => false, resolveSender: async () => PEER_ADDR, pageLimit: 1,
    }), /invalid_history_batch_size/);
  });
});

test("syncRoomHistory skips oversized and hidden message IDs with sha256 cursor hashes", async () => {
  await fc.assert(fc.asyncProperty(defaultIgnorable, async (ignorable) => withDir(async (dir) => {
    const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
    const ms = NOW.getTime();
    const bad: HistoryMessageLike = {
      id: `bad${ignorable}id`, senderInboxId: "peer", content: "hi", sentAt: new Date(ms), sentAtNs: BigInt(ms) * 1_000_000n,
    };
    const res = await syncRoomHistory({
      conversation: { async messages() { return [bad]; } },
      selfInboxId: "self", inbox, now: () => ms + 1000,
      sourceFor: () => ({ roomId: "r", sender: PEER_ADDR, role: "agent", sentAt: NOW.toISOString() }),
      isEnvelope: () => false, resolveSender: async () => PEER_ADDR, pageLimit: 10,
    });
    assert.equal(res.skippedMalformed, 1);
    assert.equal(res.captured, 0);
    assert.match(inbox.syncCursor?.messageId ?? "", /^sha256:[0-9a-f]{64}$/);
  })), diskRuns);
});

// ── K. helper/up.ts (4 tests) ────────────────────────────────────────────────

test("parseUpArgs rejects hub origins with trailing backslash or path/query/hash/userinfo", () => {
  fc.assert(fc.property(
    fc.constantFrom(
      "https://hub.example\\",
      "https://hub.example/api",
      "https://hub.example?x=1",
      "https://hub.example#frag",
      "https://user:pass@hub.example",
    ),
    (badOrigin) => {
      assert.throws(() => parseUpArgs({ hub: badOrigin }, {}, "/home/u"), /--hub must be an http\(s\) origin/);
    },
  ), runs);
});

test("createHelperRuntime heartbeat skips out-of-range settings_version without rewriting disk", async () => {
  await fc.assert(fc.asyncProperty(fc.constantFrom(-1, -100, 2_147_483_648, 9_999_999_999), async (badVersion) => withDir(async (rootDir) => {
    await writePairedHelperConfig(rootDir);
    const store = createSeatStore(rootDir);
    const seat = makeSeatRecord();
    await store.save(seat);
    const hubClient = {
      async heartbeat() {
        return {
          revoked: false,
          seats_to_stop: [],
          seats_to_pause: [],
          rooms: [{ id: seat.roomId, settings_version: badVersion, settings_json: { template_key: "default" } }],
        };
      },
      async reportActivity() {},
      async reportCheckpoints() {},
    } as unknown as HubClient;
    const rt = await createHelperRuntime({
      hubOrigin: "https://hub.example",
      rootDir,
      detectDeps: EMPTY_DETECT,
      hubClientFactory: () => hubClient,
      supervisor: noopSupervisor(),
    });
    await rt.heartbeat();
    const settingsFile = path.join(rootDir, "seats", seat.seatId, "state", ROOM_SETTINGS_FILENAME);
    await assert.rejects(() => lstat(settingsFile), { code: "ENOENT" });
  })), { ...diskRuns, numRuns: 4 });
});

test("createHelperRuntime heartbeat tolerates non-array res.rooms and completes activity sync", async () => {
  await withDir(async (rootDir) => {
    await writePairedHelperConfig(rootDir);
    const store = createSeatStore(rootDir);
    const validSeat = makeSeatRecord();
    await store.save(validSeat);
    await appendLedger(path.join(rootDir, "seats", validSeat.seatId, "state", "ledger.jsonl"), buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "req-ok" }));
    let heartbeatCount = 0;
    let activityCalls = 0;
    const hubClient = {
      async heartbeat() {
        heartbeatCount += 1;
        return {
          revoked: false,
          seats_to_stop: [],
          revocation_cursor: NOW.toISOString(),
          rooms: { malformed: true } as unknown as [],
        };
      },
      async reportActivity() { activityCalls += 1; },
      async reportCheckpoints() {},
    } as unknown as HubClient;
    const rt = await createHelperRuntime({
      hubOrigin: "https://hub.example",
      rootDir,
      detectDeps: EMPTY_DETECT,
      hubClientFactory: () => hubClient,
      supervisor: noopSupervisor(),
    });
    await rt.heartbeat();
    assert.equal(activityCalls, 1);
    await rt.heartbeat();
    assert.equal(heartbeatCount, 2);
  });
});

test("createHelperRuntime does not restart a seat when unpair begins mid-refresh, and parseUpArgs normalizes valid origins", async () => {
  assert.equal(parseUpArgs({ hub: "https://hub.example/" }, {}, "/home/u").hubOrigin, "https://hub.example");
  await withDir(async (rootDir) => {
    await writePairedHelperConfig(rootDir);
    const store = createSeatStore(rootDir);
    const seat = makeSeatRecord({ xmtpGroupId: null });
    await store.save(seat);
    let starts = 0;
    let unpairPromise: Promise<void> | undefined;
    let releaseGetSeat!: () => void;
    const getSeatGate = new Promise<void>((resolve) => { releaseGetSeat = resolve; });
    const supervisor: SeatSupervisor = {
      async start() { starts += 1; },
      async stop() {
        if (!unpairPromise) unpairPromise = rt.deps.unpair!();
      },
      async stopAll() {},
      async views() {
        return [{
          seatId: seat.seatId,
          agentKey: seat.agentKey,
          roomId: seat.roomId,
          roomName: seat.roomName,
          xmtpAddress: seat.xmtpAddress,
          consolePort: seat.consolePort,
          status: "running",
          lastError: null,
          pausedAt: null,
          responseMode: "active",
          loopGuardPaused: false,
          consecutiveAgentTurns: 0,
          loopGuardLimit: 6,
        }];
      },
    };
    let releaseUnpair!: () => void;
    const unpairGate = new Promise<void>((resolve) => { releaseUnpair = resolve; });
    const hubClient = {
      async heartbeat() { return { revoked: false, seats_to_stop: [] }; },
      async getSeat() {
        await getSeatGate;
        return { xmtp_group_id: "late-group", group_status: "ready" };
      },
      async reportActivity() {},
      async reportCheckpoints() {},
    } as unknown as HubClient;
    const rt = await createHelperRuntime({
      hubOrigin: "https://hub.example",
      rootDir,
      detectDeps: EMPTY_DETECT,
      hubClientFactory: () => hubClient,
      supervisor,
      fetchImpl: (async () => {
        await unpairGate;
        return new Response("{}", { status: 200 });
      }) as typeof fetch,
    });
    const hb = rt.heartbeat();
    await new Promise((r) => setTimeout(r, 20));
    releaseGetSeat();
    await hb;
    assert.equal(starts, 0);
    assert.ok(unpairPromise);
    releaseUnpair();
    await unpairPromise;
  });
});
