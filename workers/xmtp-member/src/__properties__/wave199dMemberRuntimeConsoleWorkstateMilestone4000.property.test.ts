import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";

import { isDirectIndexEntry } from "../index.ts";
import { completeWithFetch } from "../modelComplete.ts";
import { CONNECT_AUTHORIZE_HTML, OWNER_CONSOLE_HTML } from "../ownerConsoleHtml.ts";
import { buildOwnerNote, buildOwnerNoteStrict } from "../ownerNote.ts";
import {
  allowOwnerNotesOrigin,
  handleOwnerNotes,
  ownerNotesBindAddress,
  readOwnerNotesFile,
} from "../ownerNotesHttp.ts";
import {
  getPersonalAgentSpec,
  PERSONAL_AGENT_SPEC_BY_KEY,
  PERSONAL_AGENT_SPECS,
} from "../personalAgents/specs.ts";
import {
  beaconFromEnvelope,
  buildPointerBeacon,
  decodePointerBeacon,
  encodePointerBeacon,
  POINTER_GLYPHS,
  POINTER_MAX_REACTION_ENTRIES,
  POINTER_MAX_REACTION_MESSAGES,
  POINTER_MAX_TRACKED_SENDERS,
  PointerBeaconReducer,
} from "../pointerBeacon.ts";
import { roomTextForProcessing } from "../roomText.ts";
import { appendOwnerNote, bindGroupToHub, loadConfigFromEnv, normalizeOwnerNotesPort } from "../runtime/config.ts";
import { createConsentRuntime } from "../runtime/consentRuntime.ts";
import { createSeatLease } from "../runtime/lease.ts";
import {
  createConsentLifecycleReconciler,
  createLedgerCheckpointWriter,
  createMaintenanceTimer,
} from "../runtime/maintenance.ts";
import {
  createMemberShutdown,
  installParentDisconnectShutdown,
  startManagedSeatLease,
} from "../runtime/process.ts";
import { buildSeatPeerRoster, replaceSeatPeerRoster } from "../runtime/roomConnection.ts";
import { createRoomEventRuntime, type RoomEventContext } from "../runtime/roomEvents.ts";
import { startMember } from "../runtime/startMember.ts";
import {
  createStreamRestartSupervisor,
  MAX_STREAM_RESTART_FAILURES,
  streamRestartDelayMs,
} from "../runtime/streamRestart.ts";
import { scoreboard, SCOREBOARD_MAX_PEERS } from "../scoreboard.ts";
import { structuredErrorInfo, StructuredOperationError, type StructuredErrorCode } from "../structuredError.ts";
import { MAX_TASK_ROUND_HISTORY, TaskStore } from "../taskStore.ts";
import {
  hasInvisibleUnicodeControlText,
  hasUnicodeControlText,
  HIDDEN_IDENTIFIER_RE,
  isPrintableAsciiText,
  strictIsoTimestampMs,
  stripInvisibleUnicodeControlText,
  stripUnicodeControlText,
  truncateUtf16PreserveSurrogate,
} from "../textBoundary.ts";
import {
  checkTriggerCreation,
  MAX_SEEN_IDS,
  renderTriggerParams,
  TriggerEngine,
  triggerRequestId,
  TriggerStore,
  validateAndCheckTrigger,
  validateTriggerConfig,
} from "../triggers.ts";
import {
  completeWithWorkState,
  emitSeatWorkState,
  encodeSeatWorkStateIpc,
  fallbackWorkstreamEventForState,
  parseSeatWorkStateIpc,
  parseSeatWorkStateIpcStrict,
  parseSeatWorkstreamEventIpc,
  parseSeatWorkstreamEventIpcStrict,
  SEAT_WORK_STATES,
} from "../workState.ts";
import {
  buildWorkstreamHeartbeat,
  buildWorkstreamHeartbeatStrict,
  containsHeartbeatSecretLikeText,
  normalizeHeartbeatText,
  parseWorkstreamEvent,
  parseWorkstreamEventStrict,
  sanitizeWorkstreamArtifactRef,
  sanitizeWorkstreamArtifactRefStrict,
  WORKSTREAM_ARTIFACT_KINDS,
  WORKSTREAM_EVENT_KINDS,
  workstreamHeartbeatFingerprint,
} from "../workstreamHeartbeat.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { RevocationStore } from "../revocations.ts";
import { GroupMemberCache } from "../senderPolicy.ts";
import { RoomInbox } from "../roomInbox.ts";
import { createLocalLoop } from "../localLoop.ts";
import { AsyncLocalStorage } from "node:async_hooks";

const SEED_BASE = 199_000;
const seed = (n: number) => SEED_BASE + n;
const FC_RUNS = 20;

const ADDR_A = "0x1111111111111111111111111111111111111111";
const ADDR_B = "0x2222222222222222222222222222222222222222";
const ADDR_C = "0x3333333333333333333333333333333333333333";
const HEX_ADDR_ARB = fc
  .array(fc.constantFrom(..."0123456789abcdef".split("")), { minLength: 40, maxLength: 40 })
  .map((chars) => `0x${chars.join("")}`);

const SAFE_ID_ARB = fc
  .stringMatching(/^[A-Za-z0-9][A-Za-z0-9._-]{0,24}$/)
  .filter((s) => s.length >= 1);

const HIDDEN_CHARS = ["\u200b", "\u200e", "\u202e", "\u2060", "\u3164", "\ufeff", "\u0000", "\u0007", "\u2028", "\u2029"];
const HIDDEN_CHAR_ARB = fc.constantFrom(...HIDDEN_CHARS);

async function withTempDir<T>(fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "w199d-"));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function makeValidInlineAttachmentFrame(extraText = "hello", overrides: Record<string, unknown> = {}) {
  const ciphertext = Buffer.alloc(4096, 0x42);
  const sha = createHash("sha256").update(ciphertext).digest("hex");
  const base = {
    v: 1,
    kind: "encrypted-attachment",
    text: extraText,
    attachment: {
      id: "att-1",
      fileName: "doc.txt",
      mimeType: "text/plain",
      byteSize: 100,
      key: Buffer.alloc(32, 0x11).toString("base64url"),
      envelope: {
        version: 1,
        ciphertextSizeBucket: 4096,
        ciphertextSha256: sha,
        encryptedMetadata: {
          iv: Buffer.alloc(12, 0x22).toString("base64url"),
          ciphertext: ciphertext.toString("base64url"),
        },
      },
    },
    ...overrides,
  };
  return `MAPRA1|${JSON.stringify(base)}`;
}

// ── 1. runtime/config.ts (14 tests) ──────────────────────────────────────
test("w199d config: normalizeOwnerNotesPort defaults undefined to 8787", () => {
  assert.equal(normalizeOwnerNotesPort(undefined), "8787");
});
test("w199d config: normalizeOwnerNotesPort accepts valid decimal ports", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 65535 }), (p) => {
    assert.equal(normalizeOwnerNotesPort(String(p)), String(p));
  }), { seed: seed(1), numRuns: FC_RUNS });
});
test("w199d config: normalizeOwnerNotesPort rejects out-of-range ports", () => {
  fc.assert(fc.property(fc.oneof(fc.constant("0"), fc.integer({ min: 65536, max: 99999 }).map(String)), (bad) => {
    assert.throws(() => normalizeOwnerNotesPort(bad), /invalid_owner_notes_port/);
  }), { seed: seed(2), numRuns: FC_RUNS });
});
test("w199d config: normalizeOwnerNotesPort rejects non-string coerced objects", () => {
  const spoof = { toString: () => "8787" } as unknown as string;
  assert.throws(() => normalizeOwnerNotesPort(spoof), /invalid_owner_notes_port/);
  assert.throws(() => normalizeOwnerNotesPort(8787 as unknown as string), /invalid_owner_notes_port/);
});
test("w199d config: normalizeOwnerNotesPort rejects non-digit formats", () => {
  for (const bad of ["", " 8787", "8787 ", "0x50", "+80", "1e3", "123456"]) {
    assert.throws(() => normalizeOwnerNotesPort(bad), /invalid_owner_notes_port/);
  }
});
test("w199d config: loadConfigFromEnv rejects hidden chars in XMTP_ROLE", () => {
  fc.assert(fc.property(HIDDEN_CHAR_ARB, (ch) => {
    assert.throws(() => loadConfigFromEnv({ XMTP_ROLE: `member${ch}` }), /invalid_member_role/);
  }), { seed: seed(3), numRuns: FC_RUNS });
});
test("w199d config: loadConfigFromEnv rejects oversized XMTP_ROLE", () => {
  assert.throws(() => loadConfigFromEnv({ XMTP_ROLE: "a".repeat(65) }), /invalid_member_role/);
});
test("w199d config: loadConfigFromEnv rejects hidden chars in XMTP_ENV", () => {
  fc.assert(fc.property(HIDDEN_CHAR_ARB, (ch) => {
    assert.throws(() => loadConfigFromEnv({ XMTP_ENV: `dev${ch}` }), /invalid_xmtp_env/);
  }), { seed: seed(4), numRuns: FC_RUNS });
});
test("w199d config: loadConfigFromEnv rejects oversized XMTP_ENV", () => {
  assert.throws(() => loadConfigFromEnv({ XMTP_ENV: "e".repeat(65) }), /invalid_xmtp_env/);
});
test("w199d config: loadConfigFromEnv rejects hidden chars in selfName and participants", () => {
  fc.assert(fc.property(HIDDEN_CHAR_ARB, (ch) => {
    assert.throws(() => loadConfigFromEnv({ XMTP_SELF_NAME: `bot${ch}` }), /invalid_member_identity/);
    assert.throws(() => loadConfigFromEnv({ XMTP_PARTICIPANTS: `a,b${ch}` }), /invalid_member_identity/);
  }), { seed: seed(5), numRuns: FC_RUNS });
});
test("w199d config: bindGroupToHub rejects non-string groupId/roomId/token", async () => {
  const spoof = { toString: () => "group-1" } as unknown as string;
  await assert.rejects(() => bindGroupToHub("https://hub.example", "r1", "tok", spoof), /invalid_xmtp_group_id/);
  await assert.rejects(() => bindGroupToHub("https://hub.example", spoof, "tok", "g1"), /invalid_hub_room_id/);
  await assert.rejects(() => bindGroupToHub("https://hub.example", "r1", spoof, "g1"), /invalid_hub_token/);
});
test("w199d config: bindGroupToHub rejects dot-segment room ids and control origins", async () => {
  await assert.rejects(() => bindGroupToHub("https://hub.example", ".", "tok", "g1"), /invalid_hub_room_id/);
  await assert.rejects(() => bindGroupToHub("https://hub.example", "..", "tok", "g1"), /invalid_hub_room_id/);
  await assert.rejects(() => bindGroupToHub("https://user:pass@hub.example", "r1", "tok", "g1"), /invalid_hub_base_url/);
});
test("w199d config: bindGroupToHub encodes roomId and posts exact payload", async () => {
  let calledUrl = "";
  let calledBody = "";
  await bindGroupToHub("https://hub.example", "room/a b".replace(" ", ""), "tok-123", "grp_1", {
    fetchImpl: (async (url: string | URL | Request, init?: RequestInit) => {
      calledUrl = String(url);
      calledBody = String(init?.body ?? "");
      return new Response("{}", { status: 200 });
    }) as typeof fetch,
  });
  assert.equal(calledUrl, "https://hub.example/api/v1/rooms/room%2Fab/xmtp-binding");
  assert.deepEqual(JSON.parse(calledBody), { xmtp_group_id: "grp_1" });
});
test("w199d config: appendOwnerNote rejects empty, null-byte path, or non-object note", async () => {
  const validNote = buildOwnerNote({ selfName: "bot", turnsSeen: 1, action: "sent" });
  await assert.rejects(() => appendOwnerNote("", validNote), /unsafe_owner_note_directory/);
  await assert.rejects(() => appendOwnerNote("a\0b/notes.jsonl", validNote), /unsafe_owner_note_directory/);
  await assert.rejects(() => appendOwnerNote("/tmp/x/notes.jsonl", null as unknown as typeof validNote), /invalid_owner_note/);
});

// ── 2. runtime/consentRuntime.ts (14 tests) ──────────────────────────────
function makeConsentDeps(dir: string, queue: ConsentQueue, lease = createSeatLease("")) {
  const states: string[] = [];
  const runtime = createConsentRuntime({
    selfAddress: ADDR_A,
    privateKey: "0x" + "1".repeat(64),
    queue,
    connectors: [],
    calendarPath: path.join(dir, "cal.json"),
    send: async () => {},
    appendLedger: async () => {},
    isRequesterRevoked: () => false,
    lease,
  });
  return { runtime, lease, states };
}
test("w199d consentRuntime: approveWithWorkState rejects non-string id", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    let getCalls = 0;
    const origGet = q.get.bind(q);
    q.get = (id: string) => { getCalls += 1; return origGet(id); };
    const { runtime } = makeConsentDeps(dir, q);
    const res = await runtime.approveWithWorkState({ toString: () => "x" } as unknown as string);
    assert.deepEqual(res, { ok: false, reason: "not_pending" });
    assert.equal(getCalls, 0);
  });
});
test("w199d consentRuntime: approveWithWorkState rejects empty and oversized id", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const { runtime } = makeConsentDeps(dir, q);
    assert.deepEqual(await runtime.approveWithWorkState(""), { ok: false, reason: "not_pending" });
    assert.deepEqual(await runtime.approveWithWorkState("x".repeat(129)), { ok: false, reason: "not_pending" });
  });
});
test("w199d consentRuntime: approveWithWorkState throws when lease aborted", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const lease = createSeatLease("seat-1");
    const { runtime } = makeConsentDeps(dir, q, lease);
    await assert.rejects(() => runtime.approveWithWorkState("req-1"));
  });
});
test("w199d consentRuntime: approveWithWorkState returns approval_busy at concurrency cap", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const lease = createSeatLease("");
    for (let i = 0; i < 8; i++) lease.approvals.add(new Promise(() => {}));
    const { runtime } = makeConsentDeps(dir, q, lease);
    assert.deepEqual(await runtime.approveWithWorkState("req-cap"), { ok: false, reason: "approval_busy" });
  });
});
test("w199d consentRuntime: approveWithWorkState returns not_pending for missing id", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const { runtime } = makeConsentDeps(dir, q);
    assert.deepEqual(await runtime.approveWithWorkState("missing-1"), { ok: false, reason: "not_pending" });
  });
});
test("w199d consentRuntime: denyWithWorkState handles missing id safely", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const { runtime } = makeConsentDeps(dir, q);
    const res = await runtime.denyWithWorkState("no-such-id");
    assert.equal(res.ok, false);
  });
});
test("w199d consentRuntime: consentWorkState returns null on empty queue", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const { runtime } = makeConsentDeps(dir, q);
    assert.equal(runtime.consentWorkState(), null);
  });
});
test("w199d consentRuntime: consentWorkState returns blocked for pending item", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    await q.add({
      request_id: "r1",
      requester: ADDR_B,
      conversation_id: "g1",
      scope: "calendar.free_busy",
      purpose: "check",
      constraints: { date_from: "2026-01-01", date_to: "2026-01-02" },
      created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 60_000).toISOString(),
    });
    const { runtime } = makeConsentDeps(dir, q);
    assert.equal(runtime.consentWorkState(), "blocked");
  });
});
test("w199d consentRuntime: emitInitialConsentState handles NaN and negative counts", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const { runtime } = makeConsentDeps(dir, q);
    assert.doesNotThrow(() => runtime.emitInitialConsentState(Number.NaN));
    assert.doesNotThrow(() => runtime.emitInitialConsentState(-5));
    assert.doesNotThrow(() => runtime.emitInitialConsentState(Number.POSITIVE_INFINITY));
  });
});
test("w199d consentRuntime: emitWorkState tracks needs_review latch cleanly", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const { runtime } = makeConsentDeps(dir, q);
    assert.doesNotThrow(() => runtime.emitWorkState("needs_review", "assistant_finished"));
    assert.doesNotThrow(() => runtime.emitConsentSettledWorkState());
    assert.doesNotThrow(() => runtime.emitWorkState("idle", "idle"));
  });
});
test("w199d consentRuntime: approveWithWorkState cleans up inFlightIds after completion", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const { runtime } = makeConsentDeps(dir, q);
    const first = await runtime.approveWithWorkState("id-retry");
    const second = await runtime.approveWithWorkState("id-retry");
    assert.deepEqual(first, { ok: false, reason: "not_pending" });
    assert.deepEqual(second, { ok: false, reason: "not_pending" });
  });
});
test("w199d consentRuntime: approveWithWorkState rejects duplicate concurrent call on same id", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    let release!: () => void;
    const gate = new Promise<void>((r) => { release = r; });
    const origGet = q.get.bind(q);
    await q.add({
      request_id: "race-1",
      requester: ADDR_B,
      conversation_id: "g1",
      scope: "calendar.free_busy",
      purpose: "p",
      constraints: { date_from: "2026-01-01", date_to: "2026-01-02" },
      created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 60_000).toISOString(),
    });
    const lease = createSeatLease("");
    const runtime = createConsentRuntime({
      selfAddress: ADDR_A,
      privateKey: "0x" + "1".repeat(64),
      queue: q,
      connectors: [{
        scopes: ["calendar.free_busy"],
        fetch: async () => { await gate; return { date_from: "2026-01-01", date_to: "2026-01-02", busy: [] }; },
      } as never],
      calendarPath: path.join(dir, "cal.json"),
      send: async () => {},
      appendLedger: async () => {},
      isRequesterRevoked: () => false,
      lease,
    });
    const p1 = runtime.approveWithWorkState("race-1");
    const p2 = runtime.approveWithWorkState("race-1");
    const r2 = await p2;
    assert.deepEqual(r2, { ok: false, reason: "approval_busy" });
    release();
    await p1.catch(() => {});
    assert.ok(origGet("race-1"));
  });
});
test("w199d consentRuntime: denyWithWorkState denies pending item and settles", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    await q.add({
      request_id: "deny-1",
      requester: ADDR_B,
      conversation_id: "g1",
      scope: "calendar.free_busy",
      purpose: "p",
      constraints: { date_from: "2026-01-01", date_to: "2026-01-02" },
      created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 60_000).toISOString(),
    });
    const { runtime } = makeConsentDeps(dir, q);
    const res = await runtime.denyWithWorkState("deny-1");
    assert.equal(res.ok, true);
    assert.equal(runtime.consentWorkState(), null);
  });
});
test("w199d consentRuntime: approveWithWorkState handles arbitrary malformed ids safely", async () => {
  await withTempDir(async (dir) => {
    const q = new ConsentQueue(path.join(dir, "c.json"));
    const { runtime } = makeConsentDeps(dir, q);
    await fc.assert(fc.asyncProperty(
      fc.oneof(fc.constant(""), fc.string({ minLength: 129, maxLength: 160 }), fc.constant(null as unknown as string)),
      async (badId) => {
        const res = await runtime.approveWithWorkState(badId);
        assert.deepEqual(res, { ok: false, reason: "not_pending" });
      },
    ), { seed: seed(6), numRuns: FC_RUNS });
  });
});

// ── 3. runtime/lease.ts (14 tests) ───────────────────────────────────────
test("w199d lease: whitespace-only seatId is treated as unmanaged", () => {
  fc.assert(fc.property(fc.stringMatching(/^[ \t\n]{0,16}$/), (ws) => {
    const lease = createSeatLease(ws);
    assert.equal(lease.seatUnavailable(), false);
    assert.equal(lease.seatSignal(), lease.lifetime.signal);
  }), { seed: seed(7), numRuns: FC_RUNS });
});
test("w199d lease: non-string seatId is treated as unmanaged", () => {
  const lease = createSeatLease(null as unknown as string);
  assert.equal(lease.seatUnavailable(), false);
});
test("w199d lease: managed seat without poller starts aborted", () => {
  const lease = createSeatLease("seat-managed");
  assert.equal(lease.seatUnavailable(), true);
  assert.equal(lease.seatSignal().aborted, true);
});
test("w199d lease: managed seat with leading/trailing spaces is still managed", () => {
  const lease = createSeatLease("  seat-123  ");
  assert.equal(lease.seatUnavailable(), true);
});
test("w199d lease: markStopping flips stopping before aborting lifetime", () => {
  const lease = createSeatLease("");
  let observedStopping = false;
  lease.lifetime.signal.addEventListener("abort", () => { observedStopping = lease.stopping(); });
  lease.markStopping();
  assert.equal(observedStopping, true);
  assert.equal(lease.stopping(), true);
  assert.equal(lease.seatUnavailable(), true);
});
test("w199d lease: setPoller after markStopping immediately stops late poller", () => {
  const lease = createSeatLease("seat-1");
  lease.markStopping();
  let stopped = false;
  lease.setPoller({
    signal: () => new AbortController().signal,
    stop: () => { stopped = true; },
    checkNow: async () => {},
  } as never);
  assert.equal(stopped, true);
  assert.equal(lease.poller(), undefined);
});
test("w199d lease: setPoller after markStopping swallows synchronous stop throw", () => {
  const lease = createSeatLease("seat-1");
  lease.markStopping();
  assert.doesNotThrow(() => {
    lease.setPoller({
      signal: () => new AbortController().signal,
      stop: () => { throw new Error("boom"); },
      checkNow: async () => {},
    } as never);
  });
});
test("w199d lease: setPoller before stop activates managed seat signal", () => {
  const lease = createSeatLease("seat-1");
  const ac = new AbortController();
  lease.setPoller({ signal: () => ac.signal, stop: () => {}, checkNow: async () => {} } as never);
  assert.equal(lease.seatUnavailable(), false);
  ac.abort();
  assert.equal(lease.seatUnavailable(), true);
});
test("w199d lease: operationSignal overrides seatSignal inside AsyncLocalStorage", () => {
  const lease = createSeatLease("");
  const local = new AbortController();
  lease.operation.run(local.signal, () => {
    assert.equal(lease.operationSignal(), local.signal);
  });
  assert.equal(lease.operationSignal(), lease.lifetime.signal);
});
test("w199d lease: operationSignal switches to lifetime after markStopping", () => {
  const lease = createSeatLease("");
  const local = new AbortController();
  lease.markStopping();
  lease.operation.run(local.signal, () => {
    assert.equal(lease.operationSignal(), lease.lifetime.signal);
  });
});
test("w199d lease: guardedFetch throws before network when stopping", () => {
  const lease = createSeatLease("");
  lease.markStopping();
  assert.throws(() => lease.guardedFetch("https://example.invalid"));
});
test("w199d lease: guardedFetch throws before network when unverified managed seat", () => {
  const lease = createSeatLease("seat-x");
  assert.throws(() => lease.guardedFetch("https://example.invalid"));
});
test("w199d lease: guardedFetch throws when operation signal aborted", () => {
  const lease = createSeatLease("");
  const op = new AbortController();
  op.abort();
  lease.operation.run(op.signal, () => {
    assert.throws(() => lease.guardedFetch("https://example.invalid"));
  });
});
test("w199d lease: guardedFetch preserves aborted Request.signal", async () => {
  const lease = createSeatLease("");
  const reqCtrl = new AbortController();
  reqCtrl.abort(new DOMException("req_aborted", "AbortError"));
  const req = new Request("https://example.invalid", { signal: reqCtrl.signal });
  await assert.rejects(async () => lease.guardedFetch(req), (err: unknown) =>
    err instanceof Error && err.name === "AbortError",
  );
});

// ── 4. runtime/maintenance.ts (14 tests) ─────────────────────────────────
test("w199d maintenance: consent reconciler skips when authorization aborted", async () => {
  const ac = new AbortController();
  ac.abort();
  let called = false;
  const reconcile = createConsentLifecycleReconciler({
    actionDeps: {} as never,
    consentWorkState: () => { called = true; return null; },
    emitConsentSettledWorkState: () => { called = true; },
    authorizationSignal: () => ac.signal,
  });
  await reconcile();
  assert.equal(called, false);
});
test("w199d maintenance: consent reconciler deduplicates concurrent invocations", async () => {
  let checks = 0;
  const ac = new AbortController();
  const reconcile = createConsentLifecycleReconciler({
    actionDeps: { queue: { list: () => [] } } as never,
    consentWorkState: () => { checks += 1; return null; },
    emitConsentSettledWorkState: () => {},
    authorizationSignal: () => ac.signal,
  });
  await Promise.all([reconcile(), reconcile(), reconcile()]);
  assert.equal(checks, 1);
});
test("w199d maintenance: checkpoint writer skips immediately when lifetime aborted", async () => {
  const ac = new AbortController();
  ac.abort();
  await withTempDir(async (dir) => {
    const ledgerPath = path.join(dir, "ledger.jsonl");
    const cpPath = path.join(dir, "cp.json");
    const { appendLedger, buildLedgerEntry } = await import("../ledger.ts");
    const { privateKeyToAccount } = await import("viem/accounts");
    const key = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
    const addr = privateKeyToAccount(key).address.toLowerCase();
    await appendLedger(ledgerPath, buildLedgerEntry({ now: new Date("2026-01-01T00:00:00Z"), kind: "request_sent", requestId: "1" }));
    const writer = createLedgerCheckpointWriter({
      ledgerPath,
      checkpointPath: cpPath,
      walletKey: key,
      selfAddress: addr,
      activeGroupId: () => null,
      currentHubToken: () => "tok",
      lifetimeSignal: ac.signal,
    });
    await writer();
    await assert.rejects(() => readFile(cpPath));
  });
});
test("w199d maintenance: checkpoint writer skips hub upload when authorization aborted", async () => {
  await withTempDir(async (dir) => {
    const ledgerPath = path.join(dir, "ledger.jsonl");
    const cpPath = path.join(dir, "cp.json");
    const { appendLedger, buildLedgerEntry } = await import("../ledger.ts");
    const { privateKeyToAccount } = await import("viem/accounts");
    const key = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d";
    const addr = privateKeyToAccount(key).address.toLowerCase();
    await appendLedger(ledgerPath, buildLedgerEntry({ now: new Date("2026-01-01T00:00:00Z"), kind: "request_sent", requestId: "1" }));
    const prevSeat = process.env.MAPR_SEAT_ID;
    const origFetch = globalThis.fetch;
    let fetchCalls = 0;
    process.env.MAPR_SEAT_ID = "seat-w199d";
    globalThis.fetch = (async () => { fetchCalls += 1; return new Response("{}", { status: 200 }); }) as typeof fetch;
    try {
      const authCtrl = new AbortController();
      authCtrl.abort();
      const writer = createLedgerCheckpointWriter({
        ledgerPath,
        checkpointPath: cpPath,
        walletKey: key,
        selfAddress: addr,
        hubRoomId: "room-1",
        hubBaseUrl: "https://hub.example",
        activeGroupId: () => "g1",
        currentHubToken: () => "tok-1",
        lifetimeSignal: new AbortController().signal,
        authorizationSignal: () => authCtrl.signal,
      });
      await writer();
      assert.equal(fetchCalls, 0);
    } finally {
      globalThis.fetch = origFetch;
      if (prevSeat === undefined) delete process.env.MAPR_SEAT_ID; else process.env.MAPR_SEAT_ID = prevSeat;
    }
  });
});
test("w199d maintenance: checkpoint writer handles missing ledger cleanly", async () => {
  await withTempDir(async (dir) => {
    const ac = new AbortController();
    const writer = createLedgerCheckpointWriter({
      ledgerPath: path.join(dir, "no-ledger.jsonl"),
      checkpointPath: path.join(dir, "cp.json"),
      walletKey: "0x" + "1".repeat(64),
      selfAddress: ADDR_A,
      activeGroupId: () => "g1",
      currentHubToken: () => "tok",
      lifetimeSignal: ac.signal,
    });
    await assert.doesNotReject(() => writer());
  });
});
test("w199d maintenance: checkpoint writer handles whitespace token without throwing", async () => {
  await withTempDir(async (dir) => {
    const ac = new AbortController();
    const writer = createLedgerCheckpointWriter({
      ledgerPath: path.join(dir, "no-ledger.jsonl"),
      checkpointPath: path.join(dir, "cp.json"),
      walletKey: "0x" + "1".repeat(64),
      selfAddress: ADDR_A,
      hubBaseUrl: "https://hub.example",
      hubRoomId: "r1",
      activeGroupId: () => "g1",
      currentHubToken: () => "   \t  ",
      lifetimeSignal: ac.signal,
    });
    await assert.doesNotReject(() => writer());
  });
});
test("w199d maintenance: maintenance timer clears immediately when lifetime already aborted", () => {
  const ac = new AbortController();
  ac.abort();
  const timer = createMaintenanceTimer({
    accessMode: "active",
    seatUnavailable: () => false,
    reconcileConsentLifecycle: async () => {},
    writeLedgerCheckpoint: async () => {},
    hubRoomSettingsPath: "/nonexistent",
    applyHubRoomSettings: () => {},
    revocationReady: () => false,
    revocationReconciler: { reconcile: async () => {} },
    reportRevocationError: () => {},
    lifetimeSignal: ac.signal,
  });
  assert.ok(timer);
});
test("w199d maintenance: maintenance timer clears on later lifetime abort", () => {
  const ac = new AbortController();
  const timer = createMaintenanceTimer({
    accessMode: "watch",
    seatUnavailable: () => true,
    reconcileConsentLifecycle: async () => {},
    writeLedgerCheckpoint: async () => {},
    hubRoomSettingsPath: "/nonexistent",
    applyHubRoomSettings: () => {},
    revocationReady: () => false,
    revocationReconciler: { reconcile: async () => {} },
    reportRevocationError: () => {},
    lifetimeSignal: ac.signal,
  });
  ac.abort();
  clearInterval(timer);
  assert.equal(ac.signal.aborted, true);
});
test("w199d maintenance: consent reconciler contains expireDue error", async () => {
  const ac = new AbortController();
  const reconcile = createConsentLifecycleReconciler({
    actionDeps: { queue: { expireDue: () => { throw new Error("boom"); }, list: () => [] } } as never,
    consentWorkState: () => null,
    emitConsentSettledWorkState: () => {},
    authorizationSignal: () => ac.signal,
  });
  await assert.doesNotReject(() => reconcile());
});
test("w199d maintenance: consent reconciler skips emit when state unchanged", async () => {
  let emitted = 0;
  const ac = new AbortController();
  const reconcile = createConsentLifecycleReconciler({
    actionDeps: { queue: { list: () => [] } } as never,
    consentWorkState: () => null,
    emitConsentSettledWorkState: () => { emitted += 1; },
    authorizationSignal: () => ac.signal,
  });
  await reconcile();
  assert.equal(emitted, 0);
});
test("w199d maintenance: checkpoint writer tolerates non-string token return", async () => {
  await withTempDir(async (dir) => {
    const writer = createLedgerCheckpointWriter({
      ledgerPath: path.join(dir, "missing.jsonl"),
      checkpointPath: path.join(dir, "cp.json"),
      walletKey: "0x" + "1".repeat(64),
      selfAddress: ADDR_A,
      activeGroupId: () => null,
      currentHubToken: () => (123 as unknown as string),
      lifetimeSignal: new AbortController().signal,
    });
    await assert.doesNotReject(() => writer());
  });
});
test("w199d maintenance: consent reconciler can run again after completion", async () => {
  let runs = 0;
  const ac = new AbortController();
  const reconcile = createConsentLifecycleReconciler({
    actionDeps: { queue: { list: () => [] } } as never,
    consentWorkState: () => { runs += 1; return null; },
    emitConsentSettledWorkState: () => {},
    authorizationSignal: () => ac.signal,
  });
  await reconcile();
  await reconcile();
  assert.equal(runs, 2);
});
test("w199d maintenance: checkpoint writer can run sequentially after settling", async () => {
  await withTempDir(async (dir) => {
    const writer = createLedgerCheckpointWriter({
      ledgerPath: path.join(dir, "missing.jsonl"),
      checkpointPath: path.join(dir, "cp.json"),
      walletKey: "0x" + "1".repeat(64),
      selfAddress: ADDR_A,
      activeGroupId: () => null,
      currentHubToken: () => "tok",
      lifetimeSignal: new AbortController().signal,
    });
    const p1 = writer();
    await p1;
    const p2 = writer();
    assert.notEqual(p1, p2);
    await p2;
  });
});
test("w199d maintenance: maintenance timer tolerates missing lifetimeSignal", () => {
  const timer = createMaintenanceTimer({
    accessMode: "watch",
    seatUnavailable: () => false,
    reconcileConsentLifecycle: async () => {},
    writeLedgerCheckpoint: async () => {},
    hubRoomSettingsPath: "/nonexistent",
    applyHubRoomSettings: () => {},
    revocationReady: () => false,
    revocationReconciler: { reconcile: async () => {} },
    reportRevocationError: () => { throw new Error("observer_crash"); },
  });
  clearInterval(timer);
  assert.ok(timer);
});

// ── 5. runtime/process.ts (14 tests) ─────────────────────────────────────
test("w199d process: createMemberShutdown is idempotent and returns same promise", async () => {
  const lease = createSeatLease("");
  let stopCount = 0;
  const stop = createMemberShutdown({
    lease,
    agent: { stop: async () => { stopCount += 1; } },
    inbound: () => undefined,
  });
  const p1 = stop();
  const p2 = stop();
  assert.equal(p1, p2);
  await p1;
  assert.equal(stopCount, 1);
});
test("w199d process: createMemberShutdown marks lease stopping immediately", async () => {
  const lease = createSeatLease("");
  const stop = createMemberShutdown({
    lease,
    agent: { stop: async () => {} },
    inbound: () => undefined,
  });
  const p = stop();
  assert.equal(lease.stopping(), true);
  await p;
});
test("w199d process: createMemberShutdown swallows throwing uninstallParentShutdown", async () => {
  const lease = createSeatLease("");
  const stop = createMemberShutdown({
    lease,
    agent: { stop: async () => {} },
    inbound: () => undefined,
    uninstallParentShutdown: () => { throw new Error("uninstall_boom"); },
  });
  await assert.doesNotReject(() => stop());
});
test("w199d process: createMemberShutdown swallows throwing emitWorkState/trigger/mcp", async () => {
  const lease = createSeatLease("");
  const stop = createMemberShutdown({
    lease,
    emitWorkState: () => { throw new Error("emit_boom"); },
    triggerEngine: { stop: () => { throw new Error("trig_boom"); } },
    streamRestarts: { stop: () => { throw new Error("sr_boom"); } },
    agent: { stop: async () => { throw new Error("agent_boom"); } },
    mcp: { stop: async () => { throw new Error("mcp_boom"); } },
    inbound: async () => { throw new Error("inbound_boom"); },
  });
  await assert.doesNotReject(() => stop());
});
test("w199d process: createMemberShutdown bounds hanging cleanup with timeout", async () => {
  const lease = createSeatLease("");
  const start = Date.now();
  let releaseStop!: () => void;
  const keepAlive = setTimeout(() => {}, 5_000);
  try {
    const stop = createMemberShutdown({
      lease,
      shutdownTimeoutMs: 25,
      agent: { stop: () => new Promise<void>((resolve) => { releaseStop = resolve; }) },
      inbound: () => undefined,
    });
    await stop();
    assert.ok(Date.now() - start < 2000);
  } finally {
    clearTimeout(keepAlive);
    releaseStop?.();
  }
});
test("w199d process: createMemberShutdown handles rejecting approval promise safely", async () => {
  const lease = createSeatLease("");
  lease.approvals.add(Promise.reject(new Error("approval_boom")));
  const stop = createMemberShutdown({
    lease,
    agent: { stop: async () => {} },
    inbound: () => undefined,
  });
  await assert.doesNotReject(() => stop());
});
test("w199d process: createMemberShutdown ignores non-integer/negative timeoutMs", async () => {
  await fc.assert(fc.asyncProperty(
    fc.constantFrom(-1, 0, 1.5, Number.NaN, Number.POSITIVE_INFINITY),
    async (badTimeout) => {
      const lease = createSeatLease("");
      const stop = createMemberShutdown({
        lease,
        shutdownTimeoutMs: badTimeout,
        agent: { stop: async () => {} },
        inbound: () => undefined,
      });
      await stop();
      assert.equal(lease.stopping(), true);
    },
  ), { seed: seed(8), numRuns: 5 });
});
test("w199d process: installParentDisconnectShutdown returns undefined when disconnected", () => {
  if (!process.connected) {
    assert.equal(installParentDisconnectShutdown(async () => {}), undefined);
  } else {
    const off = installParentDisconnectShutdown(async () => {});
    assert.equal(typeof off, "function");
    off?.();
  }
});
test("w199d process: startManagedSeatLease returns undefined if managedSeatId missing", () => {
  assert.equal(startManagedSeatLease({
    managedSeatId: "",
    seatHubOrigin: "https://hub.example",
    currentHubToken: "tok",
    cloudSeatId: "",
    localSeatId: "",
    stateDir: "/tmp",
    connected: () => false,
    accessMode: "watch",
    reconcileConsentLifecycle: async () => {},
    triggerEngine: { refresh: () => {}, stop: () => {} },
    emitWorkState: () => {},
    setCurrentHubToken: () => {},
    stop: async () => {},
  }), undefined);
});
test("w199d process: startManagedSeatLease returns undefined if hubOrigin missing", () => {
  assert.equal(startManagedSeatLease({
    managedSeatId: "seat-1",
    seatHubOrigin: "",
    currentHubToken: "tok",
    cloudSeatId: "seat-1",
    localSeatId: "",
    stateDir: "/tmp",
    connected: () => false,
    accessMode: "watch",
    reconcileConsentLifecycle: async () => {},
    triggerEngine: { refresh: () => {}, stop: () => {} },
    emitWorkState: () => {},
    setCurrentHubToken: () => {},
    stop: async () => {},
  }), undefined);
});
test("w199d process: startManagedSeatLease returns undefined if token missing", () => {
  assert.equal(startManagedSeatLease({
    managedSeatId: "seat-1",
    seatHubOrigin: "https://hub.example",
    currentHubToken: "",
    cloudSeatId: "seat-1",
    localSeatId: "",
    stateDir: "/tmp",
    connected: () => false,
    accessMode: "watch",
    reconcileConsentLifecycle: async () => {},
    triggerEngine: { refresh: () => {}, stop: () => {} },
    emitWorkState: () => {},
    setCurrentHubToken: () => {},
    stop: async () => {},
  }), undefined);
});
test("w199d process: startManagedSeatLease returns poller with stop when configured", () => {
  const poller = startManagedSeatLease({
    managedSeatId: "seat-1",
    seatHubOrigin: "http://127.0.0.1:1",
    currentHubToken: "valid-token",
    cloudSeatId: "",
    localSeatId: "seat-1",
    stateDir: "/tmp",
    connected: () => false,
    accessMode: "watch",
    reconcileConsentLifecycle: async () => { throw new Error("reconcile_boom"); },
    triggerEngine: { refresh: () => {}, stop: () => {} },
    emitWorkState: () => {},
    setCurrentHubToken: () => {},
    stop: async () => { throw new Error("stop_boom"); },
  });
  assert.ok(poller);
  poller.stop();
});
test("w199d process: createMemberShutdown closes consoleServer safely", async () => {
  const lease = createSeatLease("");
  let closed = false;
  let closedAll = false;
  const stop = createMemberShutdown({
    lease,
    consoleServer: {
      close: () => { closed = true; },
      closeAllConnections: () => { closedAll = true; },
    } as never,
    agent: { stop: async () => {} },
    inbound: () => undefined,
  });
  await stop();
  assert.equal(closed, true);
  assert.equal(closedAll, true);
});
test("w199d process: createMemberShutdown skips duplicate stopTimers body", async () => {
  const lease = createSeatLease("");
  let agentStops = 0;
  lease.markStopping();
  const stop = createMemberShutdown({
    lease,
    agent: { stop: async () => { agentStops += 1; } },
    inbound: () => undefined,
  });
  await stop();
  assert.equal(agentStops, 0);
});

// ── 6. runtime/roomConnection.ts (14 tests) ──────────────────────────────
test("w199d roomConnection: buildSeatPeerRoster rejects non-array input", () => {
  assert.throws(() => buildSeatPeerRoster(null as never, ADDR_A), /invalid_seat_peer_entry/);
});
test("w199d roomConnection: buildSeatPeerRoster rejects > 1024 peers", () => {
  const tooMany = Array.from({ length: 1025 }, () => ({ xmtp_address: ADDR_B, agent_display_name: "bot" }));
  assert.throws(() => buildSeatPeerRoster(tooMany, ADDR_A), /invalid_seat_peer_entry/);
});
test("w199d roomConnection: buildSeatPeerRoster rejects invalid addresses", () => {
  fc.assert(fc.property(fc.constantFrom("0x123", "not-hex", " " + ADDR_B, ADDR_B + " "), (addr) => {
    assert.throws(() => buildSeatPeerRoster([{ xmtp_address: addr, agent_display_name: "bot" }], ADDR_A), /invalid_seat_peer_entry/);
  }), { seed: seed(9), numRuns: 4 });
});
test("w199d roomConnection: buildSeatPeerRoster rejects hidden/ignorable display name chars", () => {
  fc.assert(fc.property(HIDDEN_CHAR_ARB, (ch) => {
    assert.throws(() => buildSeatPeerRoster([{ xmtp_address: ADDR_B, agent_display_name: `bot${ch}` }], ADDR_A), /invalid_seat_peer_entry/);
  }), { seed: seed(10), numRuns: FC_RUNS });
});
test("w199d roomConnection: buildSeatPeerRoster rejects Hangul filler U+3164", () => {
  assert.throws(() => buildSeatPeerRoster([{ xmtp_address: ADDR_B, agent_display_name: "a\u3164b" }], ADDR_A), /invalid_seat_peer_entry/);
});
test("w199d roomConnection: buildSeatPeerRoster excludes selfAddress from peer addresses", () => {
  const roster = buildSeatPeerRoster([
    { xmtp_address: ADDR_A.toUpperCase().replace("0X", "0x"), agent_display_name: "Self" },
    { xmtp_address: ADDR_B, agent_display_name: "Peer" },
  ], ADDR_A);
  assert.equal(roster.addresses.has(ADDR_A), false);
  assert.equal(roster.addresses.has(ADDR_B), true);
  assert.equal(roster.namesByAddress.get(ADDR_A), "Self");
});
test("w199d roomConnection: buildSeatPeerRoster caps display name at 128 code points", () => {
  const roster = buildSeatPeerRoster([{ xmtp_address: ADDR_B, agent_display_name: "😀".repeat(200) }], ADDR_A);
  assert.equal([...(roster.namesByAddress.get(ADDR_B) ?? "")].length, 128);
});
test("w199d roomConnection: buildSeatPeerRoster rejects non-string selfAddress", () => {
  assert.throws(() => buildSeatPeerRoster([], 123 as unknown as string), /invalid_seat_peer_entry/);
});
test("w199d roomConnection: buildSeatPeerRoster rejects non-object peer entry", () => {
  assert.throws(() => buildSeatPeerRoster([null as never], ADDR_A), /invalid_seat_peer_entry/);
});
test("w199d roomConnection: buildSeatPeerRoster rejects non-string address or name", () => {
  assert.throws(() => buildSeatPeerRoster([{ xmtp_address: 1, agent_display_name: "ok" }], ADDR_A), /invalid_seat_peer_entry/);
  assert.throws(() => buildSeatPeerRoster([{ xmtp_address: ADDR_B, agent_display_name: 1 }], ADDR_A), /invalid_seat_peer_entry/);
});
test("w199d roomConnection: buildSeatPeerRoster rejects throwing Proxy atomically", () => {
  const poison = new Proxy({}, { get() { throw new Error("proxy_boom"); } });
  assert.throws(() => buildSeatPeerRoster([poison as never], ADDR_A), /proxy_boom/);
});
test("w199d roomConnection: replaceSeatPeerRoster refuses malformed roster without wiping targets", () => {
  const addrs = new Set([ADDR_B]);
  const names = new Map([[ADDR_B, "Keep"]]);
  assert.throws(() => replaceSeatPeerRoster(addrs, names, null as never), /invalid_seat_peer_entry/);
  assert.throws(() => replaceSeatPeerRoster(addrs, names, { addresses: [] as never, namesByAddress: new Map(), displayNames: [] }), /invalid_seat_peer_entry/);
  assert.equal(addrs.has(ADDR_B), true);
  assert.equal(names.get(ADDR_B), "Keep");
});
test("w199d roomConnection: replaceSeatPeerRoster atomically replaces preserving references", () => {
  const addrs = new Set([ADDR_B]);
  const names = new Map([[ADDR_B, "Old"]]);
  const roster = buildSeatPeerRoster([{ xmtp_address: ADDR_C, agent_display_name: "New" }], ADDR_A);
  replaceSeatPeerRoster(addrs, names, roster);
  assert.equal(addrs.has(ADDR_B), false);
  assert.equal(addrs.has(ADDR_C), true);
  assert.equal(names.get(ADDR_C), "New");
});
test("w199d roomConnection: buildSeatPeerRoster round-trips random valid peers", () => {
  fc.assert(fc.property(
    fc.array(fc.tuple(HEX_ADDR_ARB, fc.stringMatching(/^[A-Za-z0-9 ]{1,20}$/)), { maxLength: 10 }),
    (entries) => {
      const roster = buildSeatPeerRoster(
        entries.map(([xmtp_address, agent_display_name]) => ({ xmtp_address, agent_display_name })),
        ADDR_A,
      );
      assert.ok(roster.addresses.size <= entries.length);
      assert.equal(roster.addresses.has(ADDR_A), false);
    },
  ), { seed: seed(11), numRuns: FC_RUNS });
});

// ── 7. runtime/roomEvents.ts (14 tests) ──────────────────────────────────
async function makeRoomEventsRuntime(dir: string, overrides: Record<string, unknown> = {}) {
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  let state = createLocalLoop({ participants: ["Codex"], selfName: "Codex" });
  const rt = createRoomEventRuntime<RoomEventContext>({
    selfAddress: ADDR_A,
    ownerAddress: ADDR_B,
    access: { mode: "active", caps: new Set(["notify"]) } as never,
    captureRoom: false,
    roomSeat: true,
    activeGroupId: () => "g1",
    allowedSenders: [ADDR_B],
    dmHandoffEnabled: false,
    dmHandoffSenders: [],
    allowGroupMembers: false,
    groupMembers: new GroupMemberCache(),
    revokedStore: new RevocationStore(path.join(dir, "rev.json")),
    writeLedger: async () => {},
    config: { selfName: "Codex", hubRoomId: "r1" },
    seatPeerAddresses: new Set(),
    seatPeerNames: () => [],
    roomInbox: () => inbox,
    loopState: () => state,
    setLoopState: (s) => { state = s; },
    statePath: path.join(dir, "loop.json"),
    seatUnavailable: () => false,
    seatSignal: () => new AbortController().signal,
    operation: new AsyncLocalStorage<AbortSignal>(),
    operationSignal: () => new AbortController().signal,
    messageSource: (sender, roomId, sentAt) => ({ sender, role: "human", roomId, sentAt: sentAt.toISOString() }),
    envelopeDeps: {} as never,
    hubRoomSettings: () => null,
    ownerNotesPath: path.join(dir, "notes.jsonl"),
    emitWorkState: () => {},
    ...overrides,
  });
  return rt;
}
function makeCtx(overrides: Partial<RoomEventContext> = {}): RoomEventContext {
  return {
    conversation: { id: "g1", isActive: true, sendText: async () => {} },
    isGroup: () => true,
    getSenderAddress: async () => ADDR_B,
    message: { id: "m1", content: "hello", sentAt: new Date("2026-01-01T00:00:00Z") },
    ...overrides,
  };
}
test("w199d roomEvents: rejects invalid maxPendingEvents bounds", async () => {
  await withTempDir(async (dir) => {
    for (const bad of [0, -1, 1025, 1.5, Number.NaN]) {
      await assert.rejects(() => makeRoomEventsRuntime(dir, { maxPendingEvents: bad }), /invalid_room_event_backlog_limit/);
    }
  });
});
test("w199d roomEvents: enqueue safely ignores null and non-object contexts", async () => {
  await withTempDir(async (dir) => {
    const rt = await makeRoomEventsRuntime(dir);
    assert.doesNotThrow(() => rt.enqueue(null as never));
    assert.doesNotThrow(() => rt.enqueue(undefined as never));
    assert.doesNotThrow(() => rt.enqueue({} as never));
    await rt.inbound();
  });
});
test("w199d roomEvents: drops event with non-string message content without throwing", async () => {
  await withTempDir(async (dir) => {
    let sent = 0;
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue(makeCtx({
      conversation: { id: "g1", isActive: true, sendText: async () => { sent += 1; } },
      message: { id: "m1", content: { evil: 1 } as never, sentAt: new Date() },
    }));
    await rt.inbound();
    assert.equal(sent, 0);
  });
});
test("w199d roomEvents: drops event with empty or non-string message id", async () => {
  await withTempDir(async (dir) => {
    let senderCalled = false;
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue(makeCtx({
      getSenderAddress: async () => { senderCalled = true; return ADDR_B; },
      message: { id: "", content: "hi", sentAt: new Date() },
    }));
    rt.enqueue(makeCtx({
      getSenderAddress: async () => { senderCalled = true; return ADDR_B; },
      message: { id: 42 as never, content: "hi", sentAt: new Date() },
    }));
    await rt.inbound();
    assert.equal(senderCalled, false);
  });
});
test("w199d roomEvents: drops event with invalid Date sentAt", async () => {
  await withTempDir(async (dir) => {
    let senderCalled = false;
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue(makeCtx({
      getSenderAddress: async () => { senderCalled = true; return ADDR_B; },
      message: { id: "m1", content: "hi", sentAt: new Date("not-a-date") },
    }));
    await rt.inbound();
    assert.equal(senderCalled, false);
  });
});
test("w199d roomEvents: drops event with non-Date sentAt", async () => {
  await withTempDir(async (dir) => {
    let senderCalled = false;
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue(makeCtx({
      getSenderAddress: async () => { senderCalled = true; return ADDR_B; },
      message: { id: "m1", content: "hi", sentAt: "2026-01-01T00:00:00Z" as never },
    }));
    await rt.inbound();
    assert.equal(senderCalled, false);
  });
});
test("w199d roomEvents: drops event when isGroup is not a function", async () => {
  await withTempDir(async (dir) => {
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue({ ...makeCtx(), isGroup: true as never });
    await assert.doesNotReject(() => rt.inbound());
  });
});
test("w199d roomEvents: ignores self-sent message without sending reply", async () => {
  await withTempDir(async (dir) => {
    let sent = 0;
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue(makeCtx({
      getSenderAddress: async () => ADDR_A,
      conversation: { id: "g1", isActive: true, sendText: async () => { sent += 1; } },
    }));
    await rt.inbound();
    assert.equal(sent, 0);
  });
});
test("w199d roomEvents: ignores invisible Unicode control text payload", async () => {
  await withTempDir(async (dir) => {
    let sent = 0;
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue(makeCtx({
      message: { id: "m-inv", content: "hi\u202eCodex", sentAt: new Date("2026-01-01T00:00:00Z") },
      conversation: { id: "g1", isActive: true, sendText: async () => { sent += 1; } },
    }));
    await rt.inbound();
    assert.equal(sent, 0);
  });
});
test("w199d roomEvents: drops events on terminal active group", async () => {
  await withTempDir(async (dir) => {
    let senderCalled = false;
    const rt = await makeRoomEventsRuntime(dir, { activeGroupTerminal: () => true });
    rt.enqueue(makeCtx({ getSenderAddress: async () => { senderCalled = true; return ADDR_B; } }));
    await rt.inbound();
    assert.equal(senderCalled, false);
  });
});
test("w199d roomEvents: drops events when backlog full", async () => {
  await withTempDir(async (dir) => {
    let release!: () => void;
    const gate = new Promise<void>((r) => { release = r; });
    let seen = 0;
    const rt = await makeRoomEventsRuntime(dir, { maxPendingEvents: 1 });
    rt.enqueue(makeCtx({ getSenderAddress: async () => { seen += 1; await gate; return ADDR_A; } }));
    rt.enqueue(makeCtx({ message: { id: "m2", content: "a", sentAt: new Date() }, getSenderAddress: async () => { seen += 1; return ADDR_A; } }));
    rt.enqueue(makeCtx({ message: { id: "m3", content: "b", sentAt: new Date() }, getSenderAddress: async () => { seen += 1; return ADDR_A; } }));
    release();
    await rt.inbound();
    assert.equal(seen, 2);
  });
});
test("w199d roomEvents: drops events when getSenderAddress throws", async () => {
  await withTempDir(async (dir) => {
    let sent = 0;
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue(makeCtx({
      getSenderAddress: async () => { throw new Error("lookup_fail"); },
      conversation: { id: "g1", isActive: true, sendText: async () => { sent += 1; } },
    }));
    await rt.inbound();
    assert.equal(sent, 0);
  });
});
test("w199d roomEvents: drops unbound conversation before reading message", async () => {
  await withTempDir(async (dir) => {
    let sent = 0;
    const rt = await makeRoomEventsRuntime(dir);
    rt.enqueue(makeCtx({
      conversation: { id: "other-group", isActive: true, sendText: async () => { sent += 1; } },
    }));
    await rt.inbound();
    assert.equal(sent, 0);
  });
});
test("w199d roomEvents: drops malformed message objects across random fuzz", async () => {
  await withTempDir(async (dir) => {
    const rt = await makeRoomEventsRuntime(dir);
    await fc.assert(fc.asyncProperty(
      fc.constantFrom(null, undefined, 42, "str", [], { conversation: null }, { conversation: {}, message: null }),
      async (bad) => {
        rt.enqueue(bad as never);
        await rt.inbound();
      },
    ), { seed: seed(12), numRuns: 7 });
  });
});

// ── 8. runtime/startMember.ts (14 tests) ─────────────────────────────────
test("w199d startMember: module exports startMember function", () => {
  assert.equal(typeof startMember, "function");
});
test("w199d startMember: refuses to start when allowedSenders empty and group flag off", async () => {
  const prevSenders = process.env.XMTP_ALLOWED_SENDERS;
  const prevGroup = process.env.XMTP_ALLOW_GROUP_MEMBERS;
  const prevKey = process.env.XMTP_WALLET_KEY;
  try {
    delete process.env.XMTP_ALLOWED_SENDERS;
    delete process.env.XMTP_ALLOW_GROUP_MEMBERS;
    process.env.XMTP_WALLET_KEY = "0x" + "1".repeat(64);
    await assert.rejects(() => startMember(), /XMTP_ALLOWED_SENDERS is empty/);
  } finally {
    if (prevSenders === undefined) delete process.env.XMTP_ALLOWED_SENDERS; else process.env.XMTP_ALLOWED_SENDERS = prevSenders;
    if (prevGroup === undefined) delete process.env.XMTP_ALLOW_GROUP_MEMBERS; else process.env.XMTP_ALLOW_GROUP_MEMBERS = prevGroup;
    if (prevKey === undefined) delete process.env.XMTP_WALLET_KEY; else process.env.XMTP_WALLET_KEY = prevKey;
  }
});
test("w199d startMember: refuses to start when wallet key missing", async () => {
  const prevSenders = process.env.XMTP_ALLOWED_SENDERS;
  const prevKey = process.env.XMTP_WALLET_KEY;
  try {
    process.env.XMTP_ALLOWED_SENDERS = ADDR_B;
    delete process.env.XMTP_WALLET_KEY;
    await assert.rejects(() => startMember(), /XMTP_WALLET_KEY is required/);
  } finally {
    if (prevSenders === undefined) delete process.env.XMTP_ALLOWED_SENDERS; else process.env.XMTP_ALLOWED_SENDERS = prevSenders;
    if (prevKey === undefined) delete process.env.XMTP_WALLET_KEY; else process.env.XMTP_WALLET_KEY = prevKey;
  }
});
test("w199d startMember: refuses invalid XMTP_ROLE env via loadConfigFromEnv", async () => {
  const prevRole = process.env.XMTP_ROLE;
  try {
    process.env.XMTP_ROLE = "member\u202e";
    await assert.rejects(() => startMember(), /invalid_member_role/);
  } finally {
    if (prevRole === undefined) delete process.env.XMTP_ROLE; else process.env.XMTP_ROLE = prevRole;
  }
});
test("w199d startMember: refuses invalid XMTP_ENV env via loadConfigFromEnv", async () => {
  const prevEnv = process.env.XMTP_ENV;
  try {
    process.env.XMTP_ENV = "dev\u200b";
    await assert.rejects(() => startMember(), /invalid_xmtp_env/);
  } finally {
    if (prevEnv === undefined) delete process.env.XMTP_ENV; else process.env.XMTP_ENV = prevEnv;
  }
});
test("w199d startMember: refuses invalid HUB_BASE_URL before Agent startup", async () => {
  const prev = process.env.HUB_BASE_URL;
  try {
    process.env.HUB_BASE_URL = "https://user:pass@hub.example";
    await assert.rejects(() => startMember(), /invalid_hub_base_url/);
  } finally {
    if (prev === undefined) delete process.env.HUB_BASE_URL; else process.env.HUB_BASE_URL = prev;
  }
});
test("w199d startMember: refuses invalid HUB_ROOM_ID before Agent startup", async () => {
  const prev = process.env.HUB_ROOM_ID;
  try {
    process.env.HUB_ROOM_ID = "..";
    await assert.rejects(() => startMember(), /invalid_hub_room_id/);
  } finally {
    if (prev === undefined) delete process.env.HUB_ROOM_ID; else process.env.HUB_ROOM_ID = prev;
  }
});
test("w199d startMember: refuses invalid OWNER_NOTES_PORT before Agent startup", async () => {
  const prev = process.env.OWNER_NOTES_PORT;
  try {
    process.env.OWNER_NOTES_PORT = "70000";
    await assert.rejects(() => startMember(), /invalid_owner_notes_port/);
  } finally {
    if (prev === undefined) delete process.env.OWNER_NOTES_PORT; else process.env.OWNER_NOTES_PORT = prev;
  }
});
test("w199d startMember: refuses invalid MEMBER_MODEL_URL before Agent startup", async () => {
  const prev = process.env.MEMBER_MODEL_URL;
  try {
    process.env.MEMBER_MODEL_URL = "http://evil.example/api";
    await assert.rejects(() => startMember(), /invalid_member_model_url/);
  } finally {
    if (prev === undefined) delete process.env.MEMBER_MODEL_URL; else process.env.MEMBER_MODEL_URL = prev;
  }
});
test("w199d startMember: refuses whitespace in HUB_TOKEN before Agent startup", async () => {
  const prev = process.env.HUB_TOKEN;
  try {
    process.env.HUB_TOKEN = "bad token";
    await assert.rejects(() => startMember(), /invalid_hub_token/);
  } finally {
    if (prev === undefined) delete process.env.HUB_TOKEN; else process.env.HUB_TOKEN = prev;
  }
});
test("w199d startMember: refuses malformed XMTP_GROUP_ID before Agent startup", async () => {
  const prev = process.env.XMTP_GROUP_ID;
  try {
    process.env.XMTP_GROUP_ID = "bad group!";
    await assert.rejects(() => startMember(), /invalid_xmtp_group_id/);
  } finally {
    if (prev === undefined) delete process.env.XMTP_GROUP_ID; else process.env.XMTP_GROUP_ID = prev;
  }
});
test("w199d startMember: source strictly validates task acceptance strings", async () => {
  const src = await readFile(new URL("../runtime/startMember.ts", import.meta.url), "utf8");
  assert.ok(src.includes('if (typeof item !== "string") return { ok: false, reason: "invalid_acceptance" }'));
  assert.ok(src.includes('if (!trimmed || trimmed.length > 200) return { ok: false, reason: "invalid_acceptance" }'));
});
test("w199d startMember: source no longer coerces arbitrary acceptance objects via String(a)", async () => {
  const src = await readFile(new URL("../runtime/startMember.ts", import.meta.url), "utf8");
  assert.equal(src.includes("body.acceptance.map((a: any) => String(a)"), false);
});
test("w199d startMember: refuses hidden chars in XMTP_SELF_NAME", async () => {
  const prev = process.env.XMTP_SELF_NAME;
  try {
    process.env.XMTP_SELF_NAME = "Bot\u200b";
    await assert.rejects(() => startMember(), /invalid_member_identity/);
  } finally {
    if (prev === undefined) delete process.env.XMTP_SELF_NAME; else process.env.XMTP_SELF_NAME = prev;
  }
});

// ── 9. runtime/streamRestart.ts (14 tests) ───────────────────────────────
test("w199d streamRestart: delay is always finite integer within [1, cap]", () => {
  fc.assert(fc.property(
    fc.double({ min: -1e10, max: 1e10, noNaN: false }),
    fc.double({ min: -10, max: 10, noNaN: false }),
    fc.double({ min: -100, max: 1e8, noNaN: false }),
    fc.double({ min: -100, max: 1e8, noNaN: false }),
    (failure, rand, baseDelayMs, capDelayMs) => {
      const d = streamRestartDelayMs(failure, () => rand, { baseDelayMs, capDelayMs });
      assert.ok(Number.isSafeInteger(d) && d >= 1 && d <= 2_147_483_647);
    },
  ), { seed: seed(13), numRuns: FC_RUNS * 2 });
});
test("w199d streamRestart: handles null options object safely", () => {
  const d = streamRestartDelayMs(2, () => 0.5, null as never);
  assert.ok(Number.isSafeInteger(d) && d >= 1 && d <= 30_000);
});
test("w199d streamRestart: handles non-function random safely", () => {
  const d = streamRestartDelayMs(2, "not-fn" as never, { baseDelayMs: 1000, capDelayMs: 5000 });
  assert.ok(d >= 1000 && d <= 2000);
});
test("w199d streamRestart: handles throwing random safely", () => {
  const d = streamRestartDelayMs(1, () => { throw new Error("rng_fail"); }, { baseDelayMs: 1000, capDelayMs: 5000 });
  assert.equal(d, 750);
});
test("w199d streamRestart: jitter clamps below 0 and above 1", () => {
  assert.equal(streamRestartDelayMs(1, () => -99, { baseDelayMs: 1000, capDelayMs: 5000 }), 500);
  assert.equal(streamRestartDelayMs(1, () => 99, { baseDelayMs: 1000, capDelayMs: 5000 }), 999);
});
test("w199d streamRestart: caps exponent overflow at capDelayMs", () => {
  assert.ok(streamRestartDelayMs(10_000, () => 0.999999, { baseDelayMs: 1000, capDelayMs: 30_000 }) <= 30_000);
});
test("w199d streamRestart: caps delay at INT32_MAX when cap exceeds timer limit", () => {
  assert.ok(streamRestartDelayMs(100, () => 0.999999, { baseDelayMs: 1000, capDelayMs: 1e12 }) <= 2_147_483_647);
});
test("w199d streamRestart: supervisor stops cleanly when stop called during onStarted", async () => {
  let sup!: ReturnType<typeof createStreamRestartSupervisor>;
  sup = createStreamRestartSupervisor({
    start: async () => {},
    stop: async () => {},
    isStopped: () => false,
    sleep: async () => {},
    stableMs: 50,
    onStarted: () => { sup.stop(); },
  });
  await sup.noteStreamError();
  assert.equal(sup.failures(), 1);
});
test("w199d streamRestart: supervisor caps failures at MAX_STREAM_RESTART_FAILURES", async () => {
  let starts = 0;
  let sup!: ReturnType<typeof createStreamRestartSupervisor>;
  sup = createStreamRestartSupervisor({
    start: async () => {
      starts += 1;
      if (starts >= 3) sup.stop();
      throw new Error("start_fail");
    },
    stop: async () => {},
    isStopped: () => false,
    sleep: async () => {},
  });
  await sup.noteStreamError();
  assert.ok(sup.failures() <= MAX_STREAM_RESTART_FAILURES);
});
test("w199d streamRestart: supervisor contains throwing onStopFailure callback", async () => {
  let stopCalls = 0;
  let sup!: ReturnType<typeof createStreamRestartSupervisor>;
  sup = createStreamRestartSupervisor({
    start: async () => {},
    stop: async () => {
      stopCalls += 1;
      if (stopCalls === 1) { sup.stop(); throw new Error("stop_boom"); }
    },
    isStopped: () => false,
    sleep: async () => {},
    onStopFailure: () => { throw new Error("obs_boom"); },
  });
  await assert.doesNotReject(() => sup.noteStreamError());
});
test("w199d streamRestart: supervisor contains rejecting sleep without unhandled rejection", async () => {
  const sup = createStreamRestartSupervisor({
    start: async () => {},
    stop: async () => {},
    isStopped: () => false,
    baseDelayMs: 1,
    capDelayMs: 5,
    sleep: async () => { throw new Error("sleep_fail"); },
  });
  await assert.doesNotReject(() => sup.noteStreamError());
  sup.stop();
});
test("w199d streamRestart: supervisor stops restarted instance if stopped mid-start", async () => {
  let stops = 0;
  let sup!: ReturnType<typeof createStreamRestartSupervisor>;
  sup = createStreamRestartSupervisor({
    start: async () => { sup.stop(); },
    stop: async () => { stops += 1; },
    isStopped: () => false,
    sleep: async () => {},
  });
  await sup.noteStreamError();
  assert.equal(stops, 2);
});
test("w199d streamRestart: supervisor ignores errors after stop()", async () => {
  let calls = 0;
  const sup = createStreamRestartSupervisor({
    start: async () => { calls += 1; },
    stop: async () => { calls += 1; },
    isStopped: () => false,
  });
  sup.stop();
  await sup.noteStreamError();
  assert.equal(calls, 0);
});
test("w199d streamRestart: supervisor ignores errors when isStopped returns true", async () => {
  let calls = 0;
  const sup = createStreamRestartSupervisor({
    start: async () => { calls += 1; },
    stop: async () => { calls += 1; },
    isStopped: () => true,
  });
  await sup.noteStreamError();
  assert.equal(calls, 0);
});

// ── 10. index.ts (14 tests) ──────────────────────────────────────────────
test("w199d index: isDirectIndexEntry accepts exact index.ts", () => {
  assert.equal(isDirectIndexEntry("index.ts"), true);
});
test("w199d index: isDirectIndexEntry accepts POSIX path ending in /index.ts", () => {
  assert.equal(isDirectIndexEntry("/opt/mapr/src/index.ts"), true);
});
test("w199d index: isDirectIndexEntry accepts Windows path ending in \\index.ts", () => {
  assert.equal(isDirectIndexEntry("C:\\mapr\\src\\index.ts"), true);
});
test("w199d index: isDirectIndexEntry rejects evilindex.ts suffix spoofing", () => {
  assert.equal(isDirectIndexEntry("/opt/evilindex.ts"), false);
});
test("w199d index: isDirectIndexEntry rejects not-index.ts", () => {
  assert.equal(isDirectIndexEntry("not-index.ts"), false);
});
test("w199d index: isDirectIndexEntry rejects undefined", () => {
  assert.equal(isDirectIndexEntry(undefined), false);
});
test("w199d index: isDirectIndexEntry rejects empty string", () => {
  assert.equal(isDirectIndexEntry(""), false);
});
test("w199d index: isDirectIndexEntry rejects non-string values", () => {
  assert.equal(isDirectIndexEntry(null as unknown as string), false);
  assert.equal(isDirectIndexEntry(123 as unknown as string), false);
  assert.equal(isDirectIndexEntry({} as unknown as string), false);
});
test("w199d index: isDirectIndexEntry rejects index.ts with trailing slash or query", () => {
  assert.equal(isDirectIndexEntry("/a/index.ts/"), false);
  assert.equal(isDirectIndexEntry("/a/index.ts?x=1"), false);
});
test("w199d index: isDirectIndexEntry rejects index.js", () => {
  assert.equal(isDirectIndexEntry("/a/index.js"), false);
});
test("w199d index: isDirectIndexEntry rejects random prefixed index.ts filenames", () => {
  fc.assert(fc.property(fc.stringMatching(/^[a-zA-Z0-9_-]{1,16}$/), (prefix) => {
    assert.equal(isDirectIndexEntry(`/app/${prefix}index.ts`), false);
  }), { seed: seed(14), numRuns: FC_RUNS });
});
test("w199d index: isDirectIndexEntry accepts arbitrary POSIX dir + /index.ts", () => {
  fc.assert(fc.property(fc.stringMatching(/^[a-zA-Z0-9_-]{1,16}$/), (dir) => {
    assert.equal(isDirectIndexEntry(`/${dir}/index.ts`), true);
  }), { seed: seed(15), numRuns: FC_RUNS });
});
test("w199d index: isDirectIndexEntry accepts arbitrary Win dir + \\index.ts", () => {
  fc.assert(fc.property(fc.stringMatching(/^[a-zA-Z0-9_-]{1,16}$/), (dir) => {
    assert.equal(isDirectIndexEntry(`C:\\${dir}\\index.ts`), true);
  }), { seed: seed(16), numRuns: FC_RUNS });
});
test("w199d index: isDirectIndexEntry rejects upper-case INDEX.TS", () => {
  assert.equal(isDirectIndexEntry("/app/INDEX.TS"), false);
});

// ── 11. modelComplete.ts (14 tests) ──────────────────────────────────────
test("w199d modelComplete: rejects non-object input", async () => {
  await assert.rejects(() => completeWithFetch(null as never), /invalid_model_input/);
});
test("w199d modelComplete: rejects oversized URL > 2048 chars", async () => {
  await assert.rejects(() => completeWithFetch({
    apiKey: "k-123",
    url: "https://example.com/" + "a".repeat(2050),
    prompt: "hi",
  }), /model url must be https or loopback http/);
});
test("w199d modelComplete: rejects URL containing whitespace or backslash", async () => {
  for (const url of ["https://example.com/a b", "https://example.com\\path", "https://example.com/\t"]) {
    await assert.rejects(() => completeWithFetch({ apiKey: "k-123", url, prompt: "hi" }), /model url must be https or loopback http/);
  }
});
test("w199d modelComplete: rejects non-string URL", async () => {
  await assert.rejects(() => completeWithFetch({ apiKey: "k-123", url: { toString: () => "https://a.test" } as never, prompt: "hi" }));
});
test("w199d modelComplete: rejects public http URL", async () => {
  await assert.rejects(() => completeWithFetch({ apiKey: "k-123", url: "http://example.com/v1", prompt: "hi" }));
});
test("w199d modelComplete: rejects cloud metadata URL", async () => {
  await assert.rejects(() => completeWithFetch({ apiKey: "k-123", url: "http://169.254.169.254/latest", prompt: "hi" }));
});
test("w199d modelComplete: rejects invalid apiKey with whitespace", async () => {
  await assert.rejects(() => completeWithFetch({ apiKey: "bad key", url: "https://example.com/v1", prompt: "hi" }), /invalid_model_api_key/);
});
test("w199d modelComplete: rejects empty or invisible-control prompt", async () => {
  await assert.rejects(() => completeWithFetch({ apiKey: "ok", url: "https://example.com/v1", prompt: "" }), /invalid_model_prompt/);
  await assert.rejects(() => completeWithFetch({ apiKey: "ok", url: "https://example.com/v1", prompt: "hi\u202e" }), /invalid_model_prompt/);
});
test("w199d modelComplete: enforces redirect error on fetch init", async () => {
  let seenRedirect = "";
  const out = await completeWithFetch({
    apiKey: "ok",
    url: "https://example.com/v1",
    prompt: "hello",
    fetchImpl: (async (_url: unknown, init?: RequestInit) => {
      seenRedirect = String(init?.redirect);
      return new Response(JSON.stringify({ text: "reply" }), { status: 200 });
    }) as typeof fetch,
  });
  assert.equal(seenRedirect, "error");
  assert.equal(out, "reply");
});
test("w199d modelComplete: strips invisible Unicode control text from reply", async () => {
  const out = await completeWithFetch({
    apiKey: "ok",
    url: "https://example.com/v1",
    prompt: "hello",
    fetchImpl: (async () => new Response(JSON.stringify({ text: "ok\u202ebad\u200b!" }), { status: 200 })) as typeof fetch,
  });
  assert.equal(out, "okbad!");
});
test("w199d modelComplete: rejects prototype-inherited text property", async () => {
  const proto = Object.prototype as Record<string, unknown>;
  proto.text = "polluted";
  try {
    await assert.rejects(() => completeWithFetch({
      apiKey: "ok",
      url: "https://example.com/v1",
      prompt: "hello",
      fetchImpl: (async () => new Response(JSON.stringify({}), { status: 200 })) as typeof fetch,
    }), /missing text field/);
  } finally {
    delete proto.text;
  }
});
test("w199d modelComplete: rejects non-ok HTTP status without leaking body", async () => {
  await assert.rejects(() => completeWithFetch({
    apiKey: "ok",
    url: "https://example.com/v1",
    prompt: "hello",
    fetchImpl: (async () => new Response("secret-stderr-body", { status: 500 })) as typeof fetch,
  }), (err: unknown) => {
    const msg = err instanceof Error ? err.message : "";
    return msg.includes("500") && !msg.includes("secret-stderr-body");
  });
});
test("w199d modelComplete: rejects invalid JSON response body", async () => {
  await assert.rejects(() => completeWithFetch({
    apiKey: "ok",
    url: "https://example.com/v1",
    prompt: "hello",
    fetchImpl: (async () => new Response("{bad", { status: 200 })) as typeof fetch,
  }), /Model response parse failed/);
});
test("w199d modelComplete: allows loopback http URL", async () => {
  const out = await completeWithFetch({
    apiKey: "ok",
    url: "http://127.0.0.1:11434/api/gen",
    prompt: "hi",
    fetchImpl: (async () => new Response(JSON.stringify({ text: "local" }), { status: 200 })) as typeof fetch,
  });
  assert.equal(out, "local");
});

// ── 12. ownerConsoleHtml.ts (14 tests) ───────────────────────────────────
test("w199d ownerConsoleHtml: act guards non-string and oversized id", () => {
  assert.ok(OWNER_CONSOLE_HTML.includes('if (typeof id !== "string" || !id || id.length > 128) return;'));
});
test("w199d ownerConsoleHtml: act handles non-JSON response via catch", () => {
  assert.ok(OWNER_CONSOLE_HTML.includes('const body = await res.json().catch(() => ({ ok: false, reason: "invalid_response" }));'));
  assert.ok(OWNER_CONSOLE_HTML.includes("if (!res.ok || !body.ok)"));
});
test("w199d ownerConsoleHtml: deleteAccount guards id and res.ok", () => {
  assert.match(OWNER_CONSOLE_HTML, /async function deleteAccount\(id\) \{\s*if \(typeof id !== "string"/);
});
test("w199d ownerConsoleHtml: toggleTrigger guards id and res.ok", () => {
  assert.match(OWNER_CONSOLE_HTML, /async function toggleTrigger\(id, enabled\) \{\s*if \(typeof id !== "string"/);
});
test("w199d ownerConsoleHtml: ALLOWED_CONSENT_ACTIONS is closed allowlist", () => {
  assert.ok(OWNER_CONSOLE_HTML.includes('const ALLOWED_CONSENT_ACTIONS = new Set(["approve", "deny", "resend"]);'));
});
test("w199d ownerConsoleHtml: accountsMap and byId use null prototype", () => {
  assert.ok(OWNER_CONSOLE_HTML.includes("accountsMap = Object.create(null);"));
  assert.ok(OWNER_CONSOLE_HTML.includes("const byId = Object.create(null);"));
});
test("w199d ownerConsoleHtml: STATUS_LABEL lookup uses hasOwnProperty", () => {
  assert.ok(OWNER_CONSOLE_HTML.includes("Object.prototype.hasOwnProperty.call(STATUS_LABEL, cv.status)"));
});
test("w199d ownerConsoleHtml: SCOPE_HUMAN lookup uses hasOwnProperty", () => {
  assert.ok(CONNECT_AUTHORIZE_HTML.includes("Object.prototype.hasOwnProperty.call(SCOPE_HUMAN, scope)"));
});
test("w199d ownerConsoleHtml: CONNECT_AUTHORIZE_HTML validates requestedOrigin matches targetOrigin", () => {
  assert.ok(CONNECT_AUTHORIZE_HTML.includes("if (!requestedOrigin || requestedOrigin !== targetOrigin)"));
});
test("w199d ownerConsoleHtml: CONNECT_AUTHORIZE_HTML blocks spoofed data.type before postMessage", () => {
  assert.ok(CONNECT_AUTHORIZE_HTML.includes('Object.hasOwn(data, "type") && data.type !== "MAPR_CONNECT_RESPONSE"'));
});
test("w199d ownerConsoleHtml: CONNECT_AUTHORIZE_HTML rejects non-http(s) redirect protocols", () => {
  assert.ok(CONNECT_AUTHORIZE_HTML.includes('if (redirectProtocol !== "http:" && redirectProtocol !== "https:")'));
});
test("w199d ownerConsoleHtml: CONNECT_AUTHORIZE_HTML rejects null targetOrigin", () => {
  assert.ok(CONNECT_AUTHORIZE_HTML.includes('if (targetOrigin === "null") targetOrigin = "";'));
});
test("w199d ownerConsoleHtml: HTML never emits javascript: URI scheme", () => {
  assert.equal(/javascript:/i.test(OWNER_CONSOLE_HTML), false);
  assert.equal(/javascript:/i.test(CONNECT_AUTHORIZE_HTML), false);
});
test("w199d ownerConsoleHtml: postMessage enforces exact target origin check before call", () => {
  const idxGuard = CONNECT_AUTHORIZE_HTML.indexOf("requestedOrigin !== targetOrigin");
  const idxType = CONNECT_AUTHORIZE_HTML.indexOf('data.type !== "MAPR_CONNECT_RESPONSE"');
  const idxPost = CONNECT_AUTHORIZE_HTML.indexOf("window.opener.postMessage(");
  assert.ok(idxGuard > 0 && idxType > idxGuard && idxPost > idxType);
});

// ── 13. ownerNote.ts (14 tests) ──────────────────────────────────────────
test("w199d ownerNote: buildOwnerNoteStrict handles null/primitive/array safely", () => {
  for (const bad of [null, undefined, 42, "str", []]) {
    assert.deepEqual(buildOwnerNoteStrict(bad), {
      self_name: "member",
      turns_seen: 0,
      action: "silent",
      block_reason: null,
    });
  }
});
test("w199d ownerNote: buildOwnerNoteStrict ignores prototype-inherited action and blockReason", () => {
  const proto = Object.prototype as Record<string, unknown>;
  proto.action = "blocked";
  proto.blockReason = "injected";
  try {
    const note = buildOwnerNoteStrict({});
    assert.equal(note.action, "silent");
    assert.equal(note.block_reason, null);
  } finally {
    delete proto.action;
    delete proto.blockReason;
  }
});
test("w199d ownerNote: buildOwnerNoteStrict rejects object with spoofed toString action", () => {
  const note = buildOwnerNoteStrict({ selfName: "bot", turnsSeen: 2, action: { toString: () => "sent" } });
  assert.equal(note.action, "silent");
});
test("w199d ownerNote: buildOwnerNote drops block_reason for non-blocked actions", () => {
  fc.assert(fc.property(fc.constantFrom("sent" as const, "silent" as const, "guard" as const), fc.string(), (action, reason) => {
    const note = buildOwnerNote({ selfName: "bot", turnsSeen: 1, action, blockReason: reason });
    assert.equal(note.block_reason, null);
  }), { seed: seed(17), numRuns: FC_RUNS });
});
test("w199d ownerNote: buildOwnerNote keeps sanitized block_reason for blocked action", () => {
  const note = buildOwnerNote({ selfName: "bot", turnsSeen: 3, action: "blocked", blockReason: "rate\u202elimit" });
  assert.equal(note.action, "blocked");
  assert.equal(note.block_reason, "rate limit");
});
test("w199d ownerNote: buildOwnerNote caps turns_seen for NaN/Inf/negative", () => {
  for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -100, -0]) {
    assert.equal(buildOwnerNote({ selfName: "bot", turnsSeen: bad, action: "sent" }).turns_seen, 0);
  }
});
test("w199d ownerNote: buildOwnerNote floors fractional turns_seen", () => {
  fc.assert(fc.property(fc.double({ min: 0, max: 1e6, noNaN: true }), (n) => {
    assert.equal(buildOwnerNote({ selfName: "bot", turnsSeen: n, action: "sent" }).turns_seen, Math.floor(n));
  }), { seed: seed(18), numRuns: FC_RUNS });
});
test("w199d ownerNote: buildOwnerNote strips Hangul filler and zero-width chars from selfName", () => {
  const note = buildOwnerNote({ selfName: "\u3164\u200b\ufeff", turnsSeen: 0, action: "silent" });
  assert.equal(note.self_name, "member");
});
test("w199d ownerNote: buildOwnerNote caps selfName at 128 code points", () => {
  const note = buildOwnerNote({ selfName: "😀".repeat(200), turnsSeen: 0, action: "sent" });
  assert.equal([...note.self_name].length, 128);
});
test("w199d ownerNote: buildOwnerNote caps blockReason at 160 code points", () => {
  const note = buildOwnerNote({ selfName: "bot", turnsSeen: 0, action: "blocked", blockReason: "x".repeat(300) });
  assert.equal([...(note.block_reason ?? "")].length, 160);
});
test("w199d ownerNote: buildOwnerNote never retains inbound or modelText fields", () => {
  const note = buildOwnerNote({ selfName: "bot", turnsSeen: 1, action: "sent", inbound: "SECRET", modelText: "SECRET2" });
  assert.deepEqual(Object.keys(note).sort(), ["action", "block_reason", "self_name", "turns_seen"]);
  assert.equal(JSON.stringify(note).includes("SECRET"), false);
});
test("w199d ownerNote: buildOwnerNote coerces unknown action string to silent", () => {
  const note = buildOwnerNote({ selfName: "bot", turnsSeen: 1, action: "delete_all" as never });
  assert.equal(note.action, "silent");
});
test("w199d ownerNote: buildOwnerNoteStrict preserves valid blocked note", () => {
  const note = buildOwnerNoteStrict({ selfName: "Helper", turnsSeen: 5, action: "blocked", blockReason: "policy" });
  assert.deepEqual(note, { self_name: "Helper", turns_seen: 5, action: "blocked", block_reason: "policy" });
});
test("w199d ownerNote: buildOwnerNote never yields unsafe integer turns_seen", () => {
  fc.assert(fc.property(fc.double({ min: -1e20, max: 1e20, noNaN: false }), (n) => {
    const t = buildOwnerNote({ selfName: "b", turnsSeen: n, action: "sent" }).turns_seen;
    assert.ok(Number.isSafeInteger(t) && t >= 0);
  }), { seed: seed(19), numRuns: FC_RUNS });
});

// ── 14. ownerNotesHttp.ts (14 tests) ─────────────────────────────────────
test("w199d ownerNotesHttp: ownerNotesBindAddress is strictly 127.0.0.1", () => {
  assert.equal(ownerNotesBindAddress(), "127.0.0.1");
});
test("w199d ownerNotesHttp: allowOwnerNotesOrigin accepts loopback origins", () => {
  assert.equal(allowOwnerNotesOrigin("http://127.0.0.1:8787"), "http://127.0.0.1:8787");
  assert.equal(allowOwnerNotesOrigin("http://localhost:3000"), "http://localhost:3000");
  assert.equal(allowOwnerNotesOrigin("http://[::1]:8787"), "http://[::1]:8787");
});
test("w199d ownerNotesHttp: allowOwnerNotesOrigin rejects non-string origin without throwing", () => {
  assert.equal(allowOwnerNotesOrigin({ toString: () => "http://127.0.0.1:8787" } as never), null);
  assert.equal(allowOwnerNotesOrigin(12345 as never), null);
});
test("w199d ownerNotesHttp: allowOwnerNotesOrigin rejects oversized origin > 2048 chars", () => {
  assert.equal(allowOwnerNotesOrigin("http://127.0.0.1/" + "a".repeat(2050)), null);
});
test("w199d ownerNotesHttp: allowOwnerNotesOrigin rejects port 0, paths, userinfo, and remote hosts", () => {
  for (const bad of [
    "http://127.0.0.1:0",
    "http://127.0.0.1:8787/path",
    "http://user:pass@127.0.0.1:8787",
    "http://evil.example",
    "https://evil.example:443",
    "http://127.0.0.1:8787?x=1",
    "http://127.0.0.1:8787#h",
    "http://127.0.0.1:8787\u202e",
  ]) {
    assert.equal(allowOwnerNotesOrigin(bad), null);
  }
});
test("w199d ownerNotesHttp: handleOwnerNotes rejects null/non-object/non-string host", async () => {
  assert.equal((await handleOwnerNotes(null as never)).status, 403);
  assert.equal((await handleOwnerNotes({ host: { toString: () => "127.0.0.1" } as never, notes: [] })).status, 403);
});
test("w199d ownerNotesHttp: handleOwnerNotes rejects remote host", async () => {
  const res = await handleOwnerNotes({ host: "evil.example:8787", notes: [] });
  assert.equal(res.status, 403);
  assert.deepEqual(res.body.notes, []);
});
test("w199d ownerNotesHttp: handleOwnerNotes filters blank space-only self_name", async () => {
  const res = await handleOwnerNotes({
    host: "127.0.0.1:8787",
    notes: [
      { self_name: "   ", turns_seen: 1, action: "sent", block_reason: null },
      { self_name: "ok", turns_seen: 1, action: "sent", block_reason: null },
    ],
  });
  assert.equal(res.status, 200);
  assert.equal(res.body.notes.length, 1);
  assert.equal(res.body.notes[0].self_name, "ok");
});
test("w199d ownerNotesHttp: handleOwnerNotes filters blank space-only block_reason", async () => {
  const res = await handleOwnerNotes({
    host: "127.0.0.1:8787",
    notes: [{ self_name: "bot", turns_seen: 1, action: "blocked", block_reason: "   " }],
  });
  assert.equal(res.body.notes.length, 0);
});
test("w199d ownerNotesHttp: handleOwnerNotes strips extra unexpected fields", async () => {
  const res = await handleOwnerNotes({
    host: "127.0.0.1:8787",
    notes: [{ self_name: "bot", turns_seen: 1, action: "sent", block_reason: null, secret: "LEAK" } as never],
  });
  assert.equal(res.body.notes.length, 1);
  assert.equal(JSON.stringify(res.body.notes[0]).includes("LEAK"), false);
});
test("w199d ownerNotesHttp: handleOwnerNotes rejects prototype-inherited keys", async () => {
  const inherited = Object.create({ self_name: "bot", turns_seen: 1, action: "sent", block_reason: null });
  const res = await handleOwnerNotes({ host: "127.0.0.1:8787", notes: [inherited] });
  assert.equal(res.body.notes.length, 0);
});
test("w199d ownerNotesHttp: readOwnerNotesFile returns empty for missing file", async () => {
  assert.deepEqual(await readOwnerNotesFile("/nonexistent/w199d-notes.jsonl"), []);
});
test("w199d ownerNotesHttp: readOwnerNotesFile skips blank-name and malformed JSONL lines", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "notes.jsonl");
    await writeFile(file, [
      "{bad json",
      JSON.stringify({ self_name: "   ", turns_seen: 1, action: "sent", block_reason: null }),
      JSON.stringify({ self_name: "bot", turns_seen: 1, action: "blocked", block_reason: "  " }),
      JSON.stringify({ self_name: "bot", turns_seen: 2, action: "sent", block_reason: null }),
    ].join("\n"), "utf8");
    const notes = await readOwnerNotesFile(file);
    assert.equal(notes.length, 1);
    assert.equal(notes[0].turns_seen, 2);
  });
});
test("w199d ownerNotesHttp: handleOwnerNotes caps output at 1000 newest notes", async () => {
  const notes = Array.from({ length: 1050 }, (_, i) => ({
    self_name: "bot",
    turns_seen: i,
    action: "sent" as const,
    block_reason: null,
  }));
  const res = await handleOwnerNotes({ host: "127.0.0.1:8787", notes });
  assert.equal(res.body.notes.length, 1000);
  assert.equal(res.body.notes[0].turns_seen, 50);
});

// ── 15. personalAgents/specs.ts (14 tests) ───────────────────────────────
test("w199d specs: PERSONAL_AGENT_SPECS array is frozen", () => {
  assert.equal(Object.isFrozen(PERSONAL_AGENT_SPECS), true);
});
test("w199d specs: every spec object and configTargets array is frozen", () => {
  for (const s of PERSONAL_AGENT_SPECS) {
    assert.equal(Object.isFrozen(s), true);
    assert.equal(Object.isFrozen(s.configTargets), true);
    assert.equal(Object.isFrozen(s.binaries), true);
  }
});
test("w199d specs: mutating PERSONAL_AGENT_SPECS throws in strict mode", () => {
  assert.throws(() => { (PERSONAL_AGENT_SPECS as unknown as unknown[]).push({}); }, TypeError);
});
test("w199d specs: getPersonalAgentSpec returns known spec by key", () => {
  assert.equal(getPersonalAgentSpec("codex")?.displayName, "Codex");
  assert.equal(getPersonalAgentSpec("claude-code")?.displayName, "Claude Code");
});
test("w199d specs: getPersonalAgentSpec rejects non-string keys", () => {
  assert.equal(getPersonalAgentSpec(null), undefined);
  assert.equal(getPersonalAgentSpec({ toString: () => "codex" }), undefined);
  assert.equal(getPersonalAgentSpec(123), undefined);
});
test("w199d specs: getPersonalAgentSpec rejects prototype keys", () => {
  for (const k of ["__proto__", "constructor", "toString", "prototype"]) {
    assert.equal(getPersonalAgentSpec(k), undefined);
  }
});
test("w199d specs: all spec keys are unique non-empty lowercase slugs", () => {
  const keys = PERSONAL_AGENT_SPECS.map((s) => s.key);
  assert.equal(new Set(keys).size, keys.length);
  for (const k of keys) assert.match(k, /^[a-z0-9-]+$/);
});
test("w199d specs: PERSONAL_AGENT_SPEC_BY_KEY size matches array length", () => {
  assert.equal(PERSONAL_AGENT_SPEC_BY_KEY.size, PERSONAL_AGENT_SPECS.length);
});
test("w199d specs: no loginMarker or configTarget path contains traversal segments", () => {
  for (const s of PERSONAL_AGENT_SPECS) {
    for (const m of s.loginMarkers) assert.equal(m.path.split(/[\\/]/).includes(".."), false);
    for (const t of s.configTargets) {
      for (const p of Object.values(t.paths)) {
        if (typeof p === "string") assert.equal(p.split(/[\\/]/).includes(".."), false);
      }
    }
  }
});
test("w199d specs: verificationProbe timeouts are positive bounded integers", () => {
  for (const s of PERSONAL_AGENT_SPECS) {
    if (s.verificationProbe) {
      assert.ok(Number.isSafeInteger(s.verificationProbe.timeoutMs));
      assert.ok(s.verificationProbe.timeoutMs >= 100 && s.verificationProbe.timeoutMs <= 30_000);
    }
  }
});
test("w199d specs: cliRegistration commands use placeholder env var not raw secrets", () => {
  for (const s of PERSONAL_AGENT_SPECS) {
    if (s.cliRegistration) {
      const cmd = s.cliRegistration.argv({ serverName: "parlor", url: "http://127.0.0.1:9999/mcp" }).join(" ");
      assert.ok(cmd.includes("PARLOR_MCP_TOKEN"));
    }
  }
});
test("w199d specs: every spec has non-empty displayName and binaries", () => {
  for (const s of PERSONAL_AGENT_SPECS) {
    assert.ok(s.displayName.trim().length > 0);
    assert.ok(s.binaries.length > 0);
  }
});
test("w199d specs: random unknown keys always yield undefined", () => {
  fc.assert(fc.property(fc.stringMatching(/^unknown-[a-z0-9]{1,12}$/), (k) => {
    assert.equal(getPersonalAgentSpec(k), undefined);
  }), { seed: seed(20), numRuns: FC_RUNS });
});
test("w199d specs: map lookup matches array entry for every spec", () => {
  for (const s of PERSONAL_AGENT_SPECS) {
    assert.equal(getPersonalAgentSpec(s.key), s);
  }
});

// ── 16. pointerBeacon.ts (14 tests) ──────────────────────────────────────
test("w199d pointerBeacon: buildPointerBeacon round-trips encode/decode", () => {
  fc.assert(fc.property(SAFE_ID_ARB, fc.constantFrom(...POINTER_GLYPHS), fc.integer({ min: 1, max: 1000 }), (msgId, glyph, seq) => {
    const env = buildPointerBeacon({ kind: "reaction", messageId: msgId, glyph, convSeq: seq }, { requestId: "req-1", to: "*" });
    const decoded = decodePointerBeacon(encodePointerBeacon(env));
    assert.deepEqual(decoded, { kind: "reaction", message_id: msgId, glyph, conv_seq: seq });
  }), { seed: seed(21), numRuns: FC_RUNS });
});
test("w199d pointerBeacon: beaconFromEnvelope throws on reaction with invalid glyph", () => {
  assert.throws(() => beaconFromEnvelope({
    kind: "pointer_beacon",
    request_id: "r1",
    to: "*",
    beacon_kind: "reaction",
    message_id: "m1",
    glyph: "💀" as never,
    conv_seq: 1,
  }), /pointer_beacon_bad_glyph/);
});
test("w199d pointerBeacon: reducer rejects prototype-inherited glyph on reaction", () => {
  const reducer = new PointerBeaconReducer();
  const proto = Object.prototype as Record<string, unknown>;
  proto.glyph = "👍";
  try {
    const outcome = reducer.apply({
      sender: ADDR_A,
      beacon: { kind: "reaction", message_id: "m1", conv_seq: 1 } as never,
    });
    assert.equal(outcome, "invalid");
  } finally {
    delete proto.glyph;
  }
});
test("w199d pointerBeacon: reducer rejects non-member sender", () => {
  const reducer = new PointerBeaconReducer({ isMember: (s) => s === ADDR_A });
  assert.equal(reducer.apply({ sender: ADDR_B, beacon: { kind: "room_pin", message_id: "m1", conv_seq: 1 } }), "not_member");
  assert.equal(reducer.pinnedMessageId(), null);
});
test("w199d pointerBeacon: reducer deduplicates replay and detects same-seq conflict", () => {
  const reducer = new PointerBeaconReducer();
  const b1 = { kind: "reaction" as const, message_id: "m1", glyph: "👍" as const, conv_seq: 5 };
  assert.equal(reducer.apply({ sender: ADDR_A, beacon: b1 }), "applied");
  assert.equal(reducer.apply({ sender: ADDR_A, beacon: b1 }), "duplicate");
  assert.equal(reducer.apply({ sender: ADDR_A, beacon: { ...b1, glyph: "👀" } }), "conflict");
  assert.equal(reducer.apply({ sender: ADDR_A, beacon: { ...b1, conv_seq: 4 } }), "stale");
});
test("w199d pointerBeacon: same reaction toggles off cleanly", () => {
  const reducer = new PointerBeaconReducer();
  assert.equal(reducer.apply({ sender: ADDR_A, beacon: { kind: "reaction", message_id: "m1", glyph: "❤️", conv_seq: 1 } }), "applied");
  assert.equal(reducer.reactionsFor("m1").length, 1);
  assert.equal(reducer.apply({ sender: ADDR_A, beacon: { kind: "reaction", message_id: "m1", glyph: "❤️", conv_seq: 2 } }), "applied");
  assert.equal(reducer.reactionsFor("m1").length, 0);
});
test("w199d pointerBeacon: room_pin and room_unpin manage single slot", () => {
  const reducer = new PointerBeaconReducer();
  reducer.apply({ sender: ADDR_A, beacon: { kind: "room_pin", message_id: "m1", conv_seq: 1 } });
  assert.equal(reducer.pinnedMessageId(), "m1");
  reducer.apply({ sender: ADDR_A, beacon: { kind: "room_unpin", message_id: "other", conv_seq: 2 } });
  assert.equal(reducer.pinnedMessageId(), "m1");
  reducer.apply({ sender: ADDR_A, beacon: { kind: "room_unpin", message_id: "m1", conv_seq: 3 } });
  assert.equal(reducer.pinnedMessageId(), null);
});
test("w199d pointerBeacon: buildPointerBeacon rejects glyph on room_pin/room_unpin", () => {
  assert.throws(() => buildPointerBeacon({ kind: "room_pin", messageId: "m1", glyph: "👍", convSeq: 1 }, { requestId: "r1", to: "*" }), /glyph_only_for_reaction/);
});
test("w199d pointerBeacon: buildPointerBeacon rejects invalid convSeq", () => {
  for (const seq of [0, -1, 1.5, 2 ** 31, Number.NaN]) {
    assert.throws(() => buildPointerBeacon({ kind: "room_pin", messageId: "m1", convSeq: seq }, { requestId: "r1", to: "*" }), /bad_conv_seq/);
  }
});
test("w199d pointerBeacon: reducer rejects extra unknown keys", () => {
  const reducer = new PointerBeaconReducer();
  assert.equal(reducer.apply({ sender: ADDR_A, beacon: { kind: "room_pin", message_id: "m1", conv_seq: 1, excerpt: "leak" } as never }), "invalid");
});
test("w199d pointerBeacon: decodePointerBeacon returns null for non-string", () => {
  assert.equal(decodePointerBeacon(null as never), null);
  assert.equal(decodePointerBeacon("plain text"), null);
});
test("w199d pointerBeacon: reducer enforces sender cap", () => {
  const reducer = new PointerBeaconReducer();
  for (let i = 0; i < POINTER_MAX_TRACKED_SENDERS; i++) {
    const addr = `0x${i.toString(16).padStart(40, "0")}`;
    assert.equal(reducer.apply({ sender: addr, beacon: { kind: "room_pin", message_id: "m1", conv_seq: 1 } }), "applied");
  }
  const overflow = `0x${POINTER_MAX_TRACKED_SENDERS.toString(16).padStart(40, "0")}`;
  assert.equal(reducer.apply({ sender: overflow, beacon: { kind: "room_pin", message_id: "m1", conv_seq: 1 } }), "invalid");
});
test("w199d pointerBeacon: reducer bounds reaction messages", () => {
  const reducer = new PointerBeaconReducer();
  for (let i = 0; i < POINTER_MAX_REACTION_MESSAGES + 10; i++) {
    reducer.apply({ sender: ADDR_A, beacon: { kind: "reaction", message_id: `m-${i}`, glyph: "👍", conv_seq: i + 1 } });
  }
  assert.ok(reducer.snapshot().reactions.length <= POINTER_MAX_REACTION_ENTRIES);
  assert.ok(new Set(reducer.snapshot().reactions.map((r) => r.message_id)).size <= POINTER_MAX_REACTION_MESSAGES);
});
test("w199d pointerBeacon: buildPointerBeacon rejects invalid recipient and requestId", () => {
  assert.throws(() => buildPointerBeacon({ kind: "room_pin", messageId: "m1", convSeq: 1 }, { requestId: "r1", to: "0x123" }), /bad_recipient/);
  assert.throws(() => buildPointerBeacon({ kind: "room_pin", messageId: "m1", convSeq: 1 }, { requestId: "bad id!", to: "*" }), /bad_request_id/);
});

// ── 17. roomText.ts (14 tests) ───────────────────────────────────────────
test("w199d roomText: non-string input returns empty non-attachment safely", () => {
  assert.deepEqual(roomTextForProcessing(null as never), { text: "", hasAttachment: false });
  assert.deepEqual(roomTextForProcessing({} as never), { text: "", hasAttachment: false });
});
test("w199d roomText: plain text passes through unchanged", () => {
  fc.assert(fc.property(fc.string().filter((s) => !s.startsWith("MAPRA1|") && !s.startsWith("MAPRA1C|")), (text) => {
    assert.deepEqual(roomTextForProcessing(text), { text, hasAttachment: false });
  }), { seed: seed(22), numRuns: FC_RUNS });
});
test("w199d roomText: chunked MAPRA1C frame is stripped completely", () => {
  assert.deepEqual(roomTextForProcessing("MAPRA1C|chunk-data-secret"), { text: "", hasAttachment: true });
});
test("w199d roomText: valid inline MAPRA1 frame preserves companion text only", () => {
  const res = roomTextForProcessing(makeValidInlineAttachmentFrame("caption"));
  assert.deepEqual(res, { text: "caption", hasAttachment: true });
});
test("w199d roomText: rejects malformed MAPRA1 JSON without leaking", () => {
  assert.deepEqual(roomTextForProcessing("MAPRA1|{broken"), { text: "", hasAttachment: true });
});
test("w199d roomText: rejects oversized MAPRA1 frame > 512 KiB", () => {
  assert.deepEqual(roomTextForProcessing("MAPRA1|" + "x".repeat(512 * 1024 + 10)), { text: "", hasAttachment: true });
});
test("w199d roomText: rejects lone surrogate in companion text", () => {
  assert.deepEqual(roomTextForProcessing(makeValidInlineAttachmentFrame("bad\uD800text")), { text: "", hasAttachment: true });
});
test("w199d roomText: rejects tampered ciphertext sha256", () => {
  const frame = JSON.parse(makeValidInlineAttachmentFrame("sneaky").slice("MAPRA1|".length));
  frame.attachment.envelope.ciphertextSha256 = "0".repeat(64);
  assert.deepEqual(roomTextForProcessing(`MAPRA1|${JSON.stringify(frame)}`), { text: "", hasAttachment: true });
});
test("w199d roomText: rejects prototype-inherited attachment fields", () => {
  const frame = JSON.parse(makeValidInlineAttachmentFrame("sneaky").slice("MAPRA1|".length));
  delete frame.attachment.id;
  const proto = Object.prototype as Record<string, unknown>;
  proto.id = "att-polluted";
  try {
    assert.deepEqual(roomTextForProcessing(`MAPRA1|${JSON.stringify(frame)}`), { text: "", hasAttachment: true });
  } finally {
    delete proto.id;
  }
});
test("w199d roomText: rejects prototype-inherited frame v/kind", () => {
  const frame = JSON.parse(makeValidInlineAttachmentFrame("sneaky").slice("MAPRA1|".length));
  delete frame.v;
  const proto = Object.prototype as Record<string, unknown>;
  proto.v = 1;
  try {
    assert.deepEqual(roomTextForProcessing(`MAPRA1|${JSON.stringify(frame)}`), { text: "", hasAttachment: true });
  } finally {
    delete proto.v;
  }
});
test("w199d roomText: rejects hidden characters in fileName/mimeType/id", () => {
  const frame = JSON.parse(makeValidInlineAttachmentFrame("sneaky").slice("MAPRA1|".length));
  frame.attachment.fileName = "doc\u202e.txt";
  assert.deepEqual(roomTextForProcessing(`MAPRA1|${JSON.stringify(frame)}`), { text: "", hasAttachment: true });
});
test("w199d roomText: rejects invalid createdAt calendar rollover", () => {
  const frame = JSON.parse(makeValidInlineAttachmentFrame("sneaky").slice("MAPRA1|".length));
  frame.attachment.createdAt = "2026-02-30T00:00:00Z";
  assert.deepEqual(roomTextForProcessing(`MAPRA1|${JSON.stringify(frame)}`), { text: "", hasAttachment: true });
});
test("w199d roomText: rejects invalid ciphertextSizeBucket", () => {
  const frame = JSON.parse(makeValidInlineAttachmentFrame("sneaky").slice("MAPRA1|".length));
  frame.attachment.envelope.ciphertextSizeBucket = 1234;
  assert.deepEqual(roomTextForProcessing(`MAPRA1|${JSON.stringify(frame)}`), { text: "", hasAttachment: true });
});
test("w199d roomText: rejects wrong version or kind", () => {
  assert.deepEqual(roomTextForProcessing(makeValidInlineAttachmentFrame("x", { v: 2 })), { text: "", hasAttachment: true });
  assert.deepEqual(roomTextForProcessing(makeValidInlineAttachmentFrame("x", { kind: "other" })), { text: "", hasAttachment: true });
});

// ── 18. scoreboard.ts (14 tests) ─────────────────────────────────────────
const mkVerdict = (peer: unknown, reason: unknown) => ({
  at: "2026-01-01T00:00:00Z",
  kind: "verdict_sent",
  peer,
  reason,
}) as never;
test("w199d scoreboard: handles non-array input gracefully", () => {
  assert.deepEqual(scoreboard(null as never), []);
});
test("w199d scoreboard: rejects peers with hidden Unicode ignorable chars", () => {
  fc.assert(fc.property(HIDDEN_CHAR_ARB, (ch) => {
    assert.deepEqual(scoreboard([mkVerdict(`bot${ch}`, "accepted")]), []);
  }), { seed: seed(23), numRuns: FC_RUNS });
});
test("w199d scoreboard: rejects prototype-inherited kind/peer/reason", () => {
  const inherited = Object.create({ kind: "verdict_sent", peer: ADDR_A, reason: "accepted" });
  assert.deepEqual(scoreboard([inherited]), []);
});
test("w199d scoreboard: aggregates case-insensitively", () => {
  const res = scoreboard([
    mkVerdict(ADDR_A.toUpperCase().replace("0X", "0x"), "accepted"),
    mkVerdict(ADDR_A, "rejected"),
  ]);
  assert.deepEqual(res, [{ peer: ADDR_A, accepted: 1, rejected: 1 }]);
});
test("w199d scoreboard: sorts accepted desc, rejected asc, peer asc", () => {
  const res = scoreboard([
    mkVerdict("peer-b", "accepted"),
    mkVerdict("peer-a", "accepted"),
    mkVerdict("peer-a", "rejected"),
    mkVerdict("peer-c", "accepted"),
    mkVerdict("peer-c", "accepted"),
  ]);
  assert.deepEqual(res.map((r) => r.peer), ["peer-c", "peer-b", "peer-a"]);
});
test("w199d scoreboard: caps output at SCOREBOARD_MAX_PEERS", () => {
  const entries = Array.from({ length: SCOREBOARD_MAX_PEERS + 30 }, (_, i) => mkVerdict(`p-${i}`, "accepted"));
  assert.equal(scoreboard(entries).length, SCOREBOARD_MAX_PEERS);
});
test("w199d scoreboard: rejects peer exceeding 256 UTF-8 bytes", () => {
  assert.deepEqual(scoreboard([mkVerdict("a".repeat(257), "accepted")]), []);
});
test("w199d scoreboard: rejects peers with whitespace or control chars", () => {
  for (const bad of ["", "a b", "a\tb", "a\nb", "a\u0000b"]) {
    assert.deepEqual(scoreboard([mkVerdict(bad, "accepted")]), []);
  }
});
test("w199d scoreboard: ignores non-verdict_sent entries and unknown reasons", () => {
  assert.deepEqual(scoreboard([
    { at: "t", kind: "request_sent", peer: ADDR_A, reason: "accepted" } as never,
    mkVerdict(ADDR_A, "maybe"),
    mkVerdict(ADDR_A, null),
  ]), []);
});
test("w199d scoreboard: skips null/primitive entries in ledger", () => {
  assert.deepEqual(scoreboard([null as never, 42 as never, "x" as never, mkVerdict(ADDR_A, "accepted")]), [
    { peer: ADDR_A, accepted: 1, rejected: 0 },
  ]);
});
test("w199d scoreboard: deterministic across repeated runs", () => {
  fc.assert(fc.property(
    fc.array(fc.tuple(fc.constantFrom("a", "b", "c", "d"), fc.constantFrom("accepted", "rejected")), { maxLength: 30 }),
    (pairs) => {
      const entries = pairs.map(([p, r]) => mkVerdict(p, r));
      assert.deepEqual(scoreboard(entries), scoreboard(entries));
    },
  ), { seed: seed(24), numRuns: FC_RUNS });
});
test("w199d scoreboard: total accepted+rejected matches valid input count", () => {
  fc.assert(fc.property(
    fc.array(fc.tuple(fc.constantFrom("p1", "p2", "p3"), fc.constantFrom("accepted", "rejected")), { maxLength: 25 }),
    (pairs) => {
      const res = scoreboard(pairs.map(([p, r]) => mkVerdict(p, r)));
      const total = res.reduce((n, x) => n + x.accepted + x.rejected, 0);
      assert.equal(total, pairs.length);
    },
  ), { seed: seed(25), numRuns: FC_RUNS });
});
test("w199d scoreboard: rejects multi-byte UTF-8 peer over 256 bytes", () => {
  assert.deepEqual(scoreboard([mkVerdict("中".repeat(90), "accepted")]), []);
});
test("w199d scoreboard: rejects Hangul filler peer U+3164", () => {
  assert.deepEqual(scoreboard([mkVerdict("a\u3164b", "accepted")]), []);
});

// ── 19. structuredError.ts (14 tests) ────────────────────────────────────
const ALL_ERROR_CODES: StructuredErrorCode[] = [
  "seat_record_missing", "agent_unavailable", "engine_config_invalid", "helper_not_paired",
  "member_spawn_failed", "member_exited", "member_restarts_exhausted", "member_restart_failed",
  "identity_store_corrupt", "cli_exited", "cli_output_missing", "cli_empty_reply",
];
test("w199d structuredError: rejects unknown error codes", () => {
  assert.throws(() => structuredErrorInfo("custom_secret" as never), /unknown_structured_error_code/);
});
test("w199d structuredError: rejects prototype-inherited error code", () => {
  assert.throws(() => structuredErrorInfo("toString" as never), /unknown_structured_error_code/);
});
test("w199d structuredError: handles null options safely", () => {
  const info = structuredErrorInfo("cli_exited", null as never);
  assert.equal(info.errorCode, "cli_exited");
  assert.equal(info.exitCode, null);
  assert.match(info.requestId, /^[0-9a-f-]{36}$/);
});
test("w199d structuredError: replaces malicious/multiline/secret requestId with fresh UUID", () => {
  for (const bad of ["", "req\nleak", "a b", "x".repeat(200), "ghp_" + "a".repeat(32) + " secret"]) {
    const info = structuredErrorInfo("cli_exited", { requestId: bad });
    assert.notEqual(info.requestId, bad);
    assert.match(info.requestId, /^[0-9a-f-]{36}$/);
  }
});
test("w199d structuredError: preserves valid safe requestId", () => {
  fc.assert(fc.property(SAFE_ID_ARB, (reqId) => {
    assert.equal(structuredErrorInfo("cli_exited", { requestId: reqId }).requestId, reqId);
  }), { seed: seed(26), numRuns: FC_RUNS });
});
test("w199d structuredError: sanitizes invalid exitCode to null", () => {
  for (const bad of [Number.NaN, 1.5, Number.POSITIVE_INFINITY, Number.MAX_SAFE_INTEGER + 1, "1" as never]) {
    assert.equal(structuredErrorInfo("member_exited", { exitCode: bad }).exitCode, null);
  }
});
test("w199d structuredError: preserves safe integer exitCode", () => {
  assert.equal(structuredErrorInfo("member_exited", { exitCode: 1 }).exitCode, 1);
  assert.equal(structuredErrorInfo("member_exited", { exitCode: 0 }).exitCode, 0);
});
test("w199d structuredError: replaces invalid Date with valid ISO timestamp", () => {
  const info = structuredErrorInfo("cli_exited", { occurredAt: new Date("invalid") });
  assert.ok(strictIsoTimestampMs(info.occurredAt) !== null);
});
test("w199d structuredError: preserves valid Date occurredAt", () => {
  const d = new Date("2026-06-01T12:00:00.000Z");
  assert.equal(structuredErrorInfo("cli_exited", { occurredAt: d }).occurredAt, d.toISOString());
});
test("w199d structuredError: every known code emits non-empty fixed Chinese message", () => {
  for (const code of ALL_ERROR_CODES) {
    const info = structuredErrorInfo(code);
    assert.ok(info.message.length > 0);
    assert.equal(info.errorCode, code);
  }
});
test("w199d structuredError: StructuredOperationError carries info and safe message", () => {
  const info = structuredErrorInfo("helper_not_paired");
  const err = new StructuredOperationError(info);
  assert.equal(err.name, "StructuredOperationError");
  assert.equal(err.message, info.message);
  assert.equal(err.info, info);
});
test("w199d structuredError: requestId rejects leading dot or slash", () => {
  assert.match(structuredErrorInfo("cli_exited", { requestId: "../secret" }).requestId, /^[0-9a-f-]{36}$/);
  assert.match(structuredErrorInfo("cli_exited", { requestId: ".hidden" }).requestId, /^[0-9a-f-]{36}$/);
});
test("w199d structuredError: requestId rejects control characters", () => {
  fc.assert(fc.property(HIDDEN_CHAR_ARB, (ch) => {
    const info = structuredErrorInfo("cli_exited", { requestId: `req${ch}1` });
    assert.match(info.requestId, /^[0-9a-f-]{36}$/);
  }), { seed: seed(27), numRuns: FC_RUNS });
});
test("w199d structuredError: never includes raw non-string requestId", () => {
  const info = structuredErrorInfo("cli_exited", { requestId: { toString: () => "ok" } as never });
  assert.match(info.requestId, /^[0-9a-f-]{36}$/);
});

// ── 20. taskStore.ts (14 tests) ──────────────────────────────────────────
const makeTask = (id: string, to = ADDR_B) => ({
  kind: "task" as const,
  request_id: id,
  to,
  goal: "Ship feature",
  acceptance: ["passes tests"],
  round: 1,
});
test("w199d taskStore: constructor rejects unsafe/non-positive maxTasks", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "tasks.json");
    for (const bad of [0, -1, 1.5, Number.NaN, Number.MAX_SAFE_INTEGER + 1]) {
      assert.throws(() => new TaskStore(file, { maxTasks: bad }), /invalid_task_store_max_tasks/);
    }
  });
});
test("w199d taskStore: constructor handles null options safely", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"), null as never);
    assert.deepEqual(store.list(), []);
  });
});
test("w199d taskStore: add returns false on null/array/non-object task", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    assert.equal(await store.add(null as never), false);
    assert.equal(await store.add([] as never), false);
    assert.equal(await store.add("bad" as never), false);
  });
});
test("w199d taskStore: get returns null on non-string requestId", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    assert.equal(store.get(null as never), null);
    assert.equal(store.get(123 as never), null);
  });
});
test("w199d taskStore: recordResult returns false on non-string requestId", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    assert.equal(await store.recordResult(null as never, {} as never), false);
  });
});
test("w199d taskStore: recordVerdict returns false on non-string requestId or status", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    assert.equal(await store.recordVerdict(null as never, {} as never, "completed"), false);
    assert.equal(await store.recordVerdict("t1", {} as never, 123 as never), false);
  });
});
test("w199d taskStore: add persists and rejects duplicate request_id", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    assert.equal(await store.add(makeTask("t-dup")), true);
    assert.equal(await store.add(makeTask("t-dup")), false);
  });
});
test("w199d taskStore: list and get return defensive copies", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    await store.add(makeTask("t-copy"));
    const got = store.get("t-copy");
    assert.ok(got);
    got.task.acceptance.push("mutated");
    assert.equal(store.get("t-copy")?.task.acceptance.length, 1);
  });
});
test("w199d taskStore: recordResult enforces sequential round number", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    await store.add(makeTask("t-seq"));
    assert.equal(await store.recordResult("t-seq", {
      kind: "result", request_id: "t-seq", to: ADDR_A, round: 2, summary: "bad", evidence: ["e"],
    }), false);
    assert.equal(await store.recordResult("t-seq", {
      kind: "result", request_id: "t-seq", to: ADDR_A, round: 1, summary: "ok", evidence: ["e"],
    }), true);
  });
});
test("w199d taskStore: recordVerdict transitions task to completed and locks it", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"));
    await store.add(makeTask("t-done"));
    await store.recordResult("t-done", {
      kind: "result", request_id: "t-done", to: ADDR_A, round: 1, summary: "done", evidence: ["ok"],
    });
    assert.equal(await store.recordVerdict("t-done", {
      kind: "verdict", request_id: "t-done", to: ADDR_B, round: 1, accepted: true, challenge: "",
    }, "completed"), true);
    assert.equal(await store.recordResult("t-done", {
      kind: "result", request_id: "t-done", to: ADDR_A, round: 2, summary: "late", evidence: ["e"],
    }), false);
  });
});
test("w199d taskStore: evicts terminal task when full but refuses to evict active", async () => {
  await withTempDir(async (dir) => {
    const store = new TaskStore(path.join(dir, "tasks.json"), { maxTasks: 1 });
    await store.add(makeTask("t-1"));
    assert.equal(await store.add(makeTask("t-2")), false);
    await store.recordResult("t-1", { kind: "result", request_id: "t-1", to: ADDR_A, round: 1, summary: "s", evidence: ["e"] });
    await store.recordVerdict("t-1", { kind: "verdict", request_id: "t-1", to: ADDR_B, round: 1, accepted: true, challenge: "" }, "completed");
    assert.equal(await store.add(makeTask("t-2")), true);
    assert.equal(store.get("t-1"), null);
    assert.ok(store.get("t-2"));
  });
});
test("w199d taskStore: load rejects corrupt JSON", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "tasks.json");
    await writeFile(file, "{bad", "utf8");
    const store = new TaskStore(file);
    await assert.rejects(() => store.load(), /corrupt/);
  });
});
test("w199d taskStore: load rejects rollover timestamp", async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, "tasks.json");
    await writeFile(file, JSON.stringify([{
      request_id: "t-r",
      task: makeTask("t-r"),
      results: [],
      verdicts: [],
      status: "pending",
      created_at: "2026-02-30T00:00:00Z",
      updated_at: "2026-02-30T00:00:00Z",
    }]), "utf8");
    const store = new TaskStore(file);
    await assert.rejects(() => store.load(), /corrupt/);
  });
});
test("w199d taskStore: MAX_TASK_ROUND_HISTORY is positive bounded integer", () => {
  assert.ok(Number.isSafeInteger(MAX_TASK_ROUND_HISTORY) && MAX_TASK_ROUND_HISTORY === 64);
});

// ── 21. textBoundary.ts (14 tests) ───────────────────────────────────────
test("w199d textBoundary: hasUnicodeControlText fails closed on non-string", () => {
  assert.equal(hasUnicodeControlText(null as never), true);
  assert.equal(hasUnicodeControlText({} as never), true);
});
test("w199d textBoundary: hasUnicodeControlText handles null options", () => {
  assert.equal(hasUnicodeControlText("ok", null as never), false);
  assert.equal(hasUnicodeControlText("a\u200db", null as never), true);
});
test("w199d textBoundary: hasInvisibleUnicodeControlText fails closed on non-string", () => {
  assert.equal(hasInvisibleUnicodeControlText(undefined as never), true);
});
test("w199d textBoundary: stripUnicodeControlText returns empty on non-string", () => {
  assert.equal(stripUnicodeControlText(null as never), "");
  assert.equal(stripInvisibleUnicodeControlText(null as never), "");
});
test("w199d textBoundary: stripUnicodeControlText handles null options safely", () => {
  assert.equal(stripUnicodeControlText("a\u200db", null as never), "ab");
  assert.equal(stripUnicodeControlText("a\u200db", { allowJoiners: true }), "a\u200db");
});
test("w199d textBoundary: stripInvisibleUnicodeControlText preserves tab and newline", () => {
  assert.equal(stripInvisibleUnicodeControlText("a\tb\nc\u202ed", null as never), "a\tb\ncd");
});
test("w199d textBoundary: truncateUtf16PreserveSurrogate rejects non-string value", () => {
  assert.throws(() => truncateUtf16PreserveSurrogate(null as never, 10), /invalid_text_truncation_value/);
});
test("w199d textBoundary: truncateUtf16PreserveSurrogate rejects unsafe maxLength", () => {
  for (const bad of [-1, 1.5, Number.NaN, Number.MAX_SAFE_INTEGER + 1]) {
    assert.throws(() => truncateUtf16PreserveSurrogate("hello", bad), /invalid_text_truncation_limit/);
  }
});
test("w199d textBoundary: truncateUtf16PreserveSurrogate never leaves dangling high surrogate", () => {
  fc.assert(fc.property(fc.integer({ min: 0, max: 12 }), (limit) => {
    const out = truncateUtf16PreserveSurrogate("a😀b🚀c", limit);
    assert.ok(out.length <= limit);
    assert.equal(/[\uD800-\uDBFF]$/.test(out), false);
  }), { seed: seed(28), numRuns: FC_RUNS });
});
test("w199d textBoundary: isPrintableAsciiText rejects unsafe maxLength and whitespace", () => {
  assert.equal(isPrintableAsciiText("abc", Number.MAX_SAFE_INTEGER + 1), false);
  assert.equal(isPrintableAsciiText("abc", -1), false);
  assert.equal(isPrintableAsciiText("a b"), false);
  assert.equal(isPrintableAsciiText(""), false);
  assert.equal(isPrintableAsciiText("tok_123!"), true);
});
test("w199d textBoundary: strictIsoTimestampMs rejects impossible calendar dates", () => {
  for (const bad of ["2026-02-29T00:00:00Z", "2026-04-31T00:00:00Z", "2026-13-01T00:00:00Z", "2026-01-01T24:00:00Z"]) {
    assert.equal(strictIsoTimestampMs(bad), null);
  }
});
test("w199d textBoundary: strictIsoTimestampMs accepts leap day and timezone offsets", () => {
  assert.ok(strictIsoTimestampMs("2024-02-29T12:30:45Z") !== null);
  assert.ok(strictIsoTimestampMs("2026-06-01T12:30:45.123+08:00") !== null);
});
test("w199d textBoundary: HIDDEN_IDENTIFIER_RE detects all hostile chars", () => {
  fc.assert(fc.property(HIDDEN_CHAR_ARB, (ch) => {
    assert.equal(HIDDEN_IDENTIFIER_RE.test(`id${ch}1`), true);
  }), { seed: seed(29), numRuns: FC_RUNS });
});
test("w199d textBoundary: stripUnicodeControlText is idempotent", () => {
  fc.assert(fc.property(fc.string(), (s) => {
    const once = stripUnicodeControlText(s);
    assert.equal(stripUnicodeControlText(once), once);
  }), { seed: seed(30), numRuns: FC_RUNS });
});

// ── 22. triggers.ts (14 tests) ───────────────────────────────────────────
const validTriggerBase = {
  id: "trig-1",
  enabled: true,
  account_id: "acct-1",
  query: "is:unread",
  action: "gmail.send",
  action_params_template: { to: ["a@example.com"], subject: "id={{external_event_id}}", body: "t={{trigger_id}}" },
  max_per_hour: 5,
  poll_interval_ms: 10_000,
};
test("w199d triggers: validateTriggerConfig accepts valid config", () => {
  const res = validateTriggerConfig(validTriggerBase);
  assert.equal(res.ok, true);
});
test("w199d triggers: validateTriggerConfig rejects empty/whitespace/control action", () => {
  for (const bad of ["", "   ", "gmail send", "gmail\u202esend", "a".repeat(129)]) {
    assert.equal(validateTriggerConfig({ ...validTriggerBase, action: bad }).ok, false);
  }
});
test("w199d triggers: validateTriggerConfig rejects prototype pollution keys in template", () => {
  const evil = JSON.parse('{"__proto__":{"polluted":1},"to":["a@b.com"]}');
  assert.equal(validateTriggerConfig({ ...validTriggerBase, action_params_template: evil }).ok, false);
});
test("w199d triggers: renderTriggerParams prevents double-substitution template injection", () => {
  const rendered = renderTriggerParams({
    ...validTriggerBase,
    action_params_template: { subject: "evt={{external_event_id}}", body: "ok" },
  }, "{{trigger_id}}");
  assert.equal(rendered.subject, "evt={{trigger_id}}");
  assert.equal(rendered.account, "acct-1");
});
test("w199d triggers: renderTriggerParams forces params.account to trigger account_id", () => {
  const rendered = renderTriggerParams({
    ...validTriggerBase,
    action_params_template: { account: "attacker-acct", to: ["a@b.com"] },
  }, "e1");
  assert.equal(rendered.account, "acct-1");
});
test("w199d triggers: triggerRequestId is deterministic and bounded", () => {
  fc.assert(fc.property(SAFE_ID_ARB, SAFE_ID_ARB, (t, e) => {
    const id = triggerRequestId(t, e);
    assert.equal(id, triggerRequestId(t, e));
    assert.match(id, /^trig-[0-9a-f]{56}$/);
  }), { seed: seed(31), numRuns: FC_RUNS });
});
test("w199d triggers: TriggerStore constructor rejects unsafe maxTriggers", async () => {
  await withTempDir(async (dir) => {
    assert.throws(() => new TriggerStore(path.join(dir, "tr.json"), { maxTriggers: Number.MAX_SAFE_INTEGER + 1 }), /invalid_trigger_store_limit/);
    assert.throws(() => new TriggerStore(path.join(dir, "tr.json"), { maxTriggers: 0 }), /invalid_trigger_store_limit/);
  });
});
test("w199d triggers: TriggerStore updateState ignores non-object patch and caps seen_ids", async () => {
  await withTempDir(async (dir) => {
    const store = new TriggerStore(path.join(dir, "tr.json"));
    await store.add(validTriggerBase);
    await store.updateState("trig-1", null as never);
    await store.updateState("trig-1", { seen_ids: Array.from({ length: MAX_SEEN_IDS + 50 }, (_, i) => `e-${i}`) });
    assert.equal(store.get("trig-1")?.seen_ids.length, MAX_SEEN_IDS);
  });
});
test("w199d triggers: checkTriggerCreation rejects missing accounts cleanly", () => {
  const res = checkTriggerCreation(validTriggerBase, {
    accounts: { get: () => null } as never,
  });
  assert.deepEqual(res, { ok: false, reason: "unknown_account" });
});
test("w199d triggers: validateAndCheckTrigger rejects bad query control chars", () => {
  const res = validateAndCheckTrigger({ ...validTriggerBase, query: "is:unread\u202e" }, {});
  assert.deepEqual(res, { ok: false, reason: "invalid_query" });
});
test("w199d triggers: TriggerEngine handles non-array history/messages safely", async () => {
  await withTempDir(async (dir) => {
    const store = new TriggerStore(path.join(dir, "tr.json"));
    await store.add(validTriggerBase);
    const credFile = path.join(dir, "gmail.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok" }), { mode: 0o600 });
    const q = new ConsentQueue(path.join(dir, "q.json"));
    const engine = new TriggerEngine({
      store,
      accounts: { get: () => ({ id: "acct-1", service: "gmail", cred_path: "gmail.json" }) } as never,
      credDir: dir,
      selfAddress: ADDR_A,
      policy: { allow: {}, max_range_days: 0 },
      queue: q,
      appendLedger: async () => {},
      approve: async () => ({ ok: false }),
      fetchImpl: (async () => new Response(JSON.stringify({ messages: { not: "array" } }), { status: 200 })) as typeof fetch,
    });
    const summary = await engine.pollDue();
    assert.equal(summary.polled, 1);
    assert.equal(summary.failures, 0);
  });
});
test("w199d triggers: TriggerEngine clamps corrupt negative consecutive_failures and poll_interval_ms", async () => {
  await withTempDir(async (dir) => {
    const store = new TriggerStore(path.join(dir, "tr.json"));
    await store.add(validTriggerBase);
    await store.updateState("trig-1", { consecutive_failures: -999, poll_interval_ms: -100 });
    const q = new ConsentQueue(path.join(dir, "q.json"));
    const engine = new TriggerEngine({
      store,
      accounts: { get: () => null } as never,
      credDir: dir,
      selfAddress: ADDR_A,
      policy: { allow: {}, max_range_days: 0 },
      queue: q,
      appendLedger: async () => {},
      approve: async () => ({ ok: false }),
      now: () => new Date("2026-01-01T00:00:00Z"),
    });
    const summary = await engine.pollDue();
    assert.equal(summary.failures, 1);
    assert.equal(store.get("trig-1")?.consecutive_failures, 1);
  });
});
test("w199d triggers: validateTriggerConfig rejects out-of-range poll interval and max_per_hour", () => {
  assert.equal(validateTriggerConfig({ ...validTriggerBase, poll_interval_ms: 4999 }).ok, false);
  assert.equal(validateTriggerConfig({ ...validTriggerBase, max_per_hour: 0 }).ok, false);
  assert.equal(validateTriggerConfig({ ...validTriggerBase, max_per_hour: 1001 }).ok, false);
});
test("w199d triggers: TriggerStore rejects duplicate id on add", async () => {
  await withTempDir(async (dir) => {
    const store = new TriggerStore(path.join(dir, "tr.json"));
    assert.equal(await store.add(validTriggerBase), "added");
    assert.equal(await store.add(validTriggerBase), "duplicate");
  });
});

// ── 23. workState.ts (14 tests) ──────────────────────────────────────────
test("w199d workState: SEAT_WORK_STATES has exact four states", () => {
  assert.deepEqual([...SEAT_WORK_STATES], ["idle", "working", "blocked", "needs_review"]);
});
test("w199d workState: encode/parse round-trips every valid state", () => {
  for (const st of SEAT_WORK_STATES) {
    const msg = encodeSeatWorkStateIpc(st);
    assert.equal(parseSeatWorkStateIpc(msg), st);
    assert.equal(parseSeatWorkStateIpcStrict(msg), st);
  }
});
test("w199d workState: parseSeatWorkStateIpcStrict rejects arrays with attached props", () => {
  const arr = Object.assign([], { type: "mapr-seat-work-state", state: "working" });
  assert.equal(parseSeatWorkStateIpcStrict(arr), null);
});
test("w199d workState: parseSeatWorkStateIpcStrict rejects prototype-inherited type/state", () => {
  const inherited = Object.create({ type: "mapr-seat-work-state", state: "working" });
  assert.equal(parseSeatWorkStateIpcStrict(inherited), null);
});
test("w199d workState: parseSeatWorkstreamEventIpcStrict rejects prototype-inherited workstream", () => {
  const inherited = Object.create({ workstream: { kind: "assistant_started" } });
  inherited.type = "mapr-seat-work-state";
  inherited.state = "idle";
  assert.deepEqual(parseSeatWorkstreamEventIpcStrict(inherited), { kind: "idle" });
});
test("w199d workState: parseSeatWorkstreamEventIpcStrict projects valid own workstream", () => {
  const msg = {
    type: "mapr-seat-work-state",
    state: "working",
    workstream: { kind: "assistant_started", artifact: { kind: "checklist_item", id: "item-1", label: "DROP" } },
  };
  assert.deepEqual(parseSeatWorkstreamEventIpcStrict(msg), {
    kind: "assistant_started",
    artifact: { kind: "checklist_item", id: "item-1" },
  });
});
test("w199d workState: encodeSeatWorkStateIpc throws on invalid state", () => {
  assert.throws(() => encodeSeatWorkStateIpc("hacked" as never), /invalid_seat_work_state/);
});
test("w199d workState: fallbackWorkstreamEventForState maps all four states", () => {
  assert.equal(fallbackWorkstreamEventForState("working"), "assistant_started");
  assert.equal(fallbackWorkstreamEventForState("needs_review"), "assistant_finished");
  assert.equal(fallbackWorkstreamEventForState("blocked"), "processing_failed");
  assert.equal(fallbackWorkstreamEventForState("idle"), "idle");
});
test("w199d workState: parseSeatWorkstreamEventIpc falls back on invalid event", () => {
  const res = parseSeatWorkstreamEventIpc({ type: "mapr-seat-work-state", state: "blocked", workstream: { kind: "bad" } });
  assert.deepEqual(res, { kind: "processing_failed" });
});
test("w199d workState: emitSeatWorkState swallows sender throw", () => {
  assert.doesNotThrow(() => emitSeatWorkState("working", () => { throw new Error("ipc_closed"); }));
});
test("w199d workState: emitSeatWorkState no-ops without sender", () => {
  assert.doesNotThrow(() => emitSeatWorkState("idle", undefined));
});
test("w199d workState: completeWithWorkState emits working then returns result", async () => {
  const events: string[] = [];
  const wrapped = completeWithWorkState(async (p) => `ok:${p}`, (s) => events.push(s));
  assert.equal(await wrapped("hi"), "ok:hi");
  assert.deepEqual(events, ["working"]);
});
test("w199d workState: completeWithWorkState emits blocked and rethrows error", async () => {
  const events: string[] = [];
  const wrapped = completeWithWorkState(async () => { throw new Error("raw_secret"); }, (s) => events.push(s));
  await assert.rejects(() => wrapped("hi"), /raw_secret/);
  assert.deepEqual(events, ["working", "blocked"]);
});
test("w199d workState: parseSeatWorkStateIpcStrict rejects wrong type tag", () => {
  assert.equal(parseSeatWorkStateIpcStrict({ type: "other", state: "idle" }), null);
});

// ── 24. workstreamHeartbeat.ts (14 tests) ────────────────────────────────
test("w199d heartbeat: containsHeartbeatSecretLikeText fails closed on non-string", () => {
  assert.equal(containsHeartbeatSecretLikeText(null as never), true);
  assert.equal(containsHeartbeatSecretLikeText(123 as never), true);
});
test("w199d heartbeat: containsHeartbeatSecretLikeText detects dynamic secret patterns", () => {
  const ghTok = "ghp_" + "A".repeat(32);
  const awsKey = "AKIA" + "1".repeat(16);
  const pem = "-----BEGIN " + "RSA PRIVATE KEY-----";
  assert.equal(containsHeartbeatSecretLikeText(ghTok), true);
  assert.equal(containsHeartbeatSecretLikeText(awsKey), true);
  assert.equal(containsHeartbeatSecretLikeText(pem), true);
  assert.equal(containsHeartbeatSecretLikeText("Bearer abcdefgh123456"), true);
  assert.equal(containsHeartbeatSecretLikeText("https://user:pass@example.com"), true);
  assert.equal(containsHeartbeatSecretLikeText(ADDR_A), true);
});
test("w199d heartbeat: parseWorkstreamEventStrict rejects arrays and prototype kind", () => {
  const arr = Object.assign([], { kind: "idle" });
  assert.equal(parseWorkstreamEventStrict(arr), null);
  const inherited = Object.create({ kind: "idle" });
  assert.equal(parseWorkstreamEventStrict(inherited), null);
});
test("w199d heartbeat: parseWorkstreamEventStrict strips prototype artifact fields", () => {
  const art = Object.create({ kind: "checklist_item", id: "item-1" });
  const parsed = parseWorkstreamEventStrict({ kind: "assistant_started", artifact: art });
  assert.deepEqual(parsed, { kind: "assistant_started", artifact: {} });
});
test("w199d heartbeat: sanitizeWorkstreamArtifactRefStrict rejects arrays and inherited keys", () => {
  const arr = Object.assign([], { kind: "checklist_item", id: "i1" });
  assert.equal(sanitizeWorkstreamArtifactRefStrict(arr), null);
  const inherited = Object.create({ kind: "checklist_item", id: "i1" });
  assert.equal(sanitizeWorkstreamArtifactRefStrict(inherited), null);
});
test("w199d heartbeat: sanitizeWorkstreamArtifactRefStrict forces fixed Chinese label", () => {
  const ref = sanitizeWorkstreamArtifactRefStrict({ kind: "link_meta", id: "lnk-1", label: "EVIL" });
  assert.deepEqual(ref, { kind: "link_meta", id: "lnk-1", label: "链接信息" });
});
test("w199d heartbeat: buildWorkstreamHeartbeatStrict rejects non-plain or inherited input", () => {
  assert.equal(buildWorkstreamHeartbeatStrict(null), null);
  const inherited = Object.create({ seatId: "seat-1", event: { kind: "idle" }, epoch: 1, seq: 1 });
  assert.equal(buildWorkstreamHeartbeatStrict(inherited), null);
});
test("w199d heartbeat: buildWorkstreamHeartbeatStrict builds valid payload for all event kinds", () => {
  for (const kind of WORKSTREAM_EVENT_KINDS) {
    const p = buildWorkstreamHeartbeatStrict({ seatId: "seat-1", event: { kind }, epoch: 1, seq: 2 });
    assert.ok(p);
    assert.equal(p.seat_id, "seat-1");
    assert.equal(p.epoch, 1);
    assert.equal(p.seq, 2);
  }
});
test("w199d heartbeat: normalizeHeartbeatText rejects secret text and invisible-only text", () => {
  assert.equal(normalizeHeartbeatText("api_key=123456"), null);
  assert.equal(normalizeHeartbeatText("\u200b\u0000\t "), null);
  assert.equal(normalizeHeartbeatText("hello world", 5), "hello");
});
test("w199d heartbeat: normalizeHeartbeatText truncates by code points not UTF-16 units", () => {
  assert.equal(normalizeHeartbeatText("😀😀😀😀", 2), "😀😀");
});
test("w199d heartbeat: buildWorkstreamHeartbeat rejects zero/negative/fractional epoch or seq", () => {
  for (const bad of [0, -1, 1.5, Number.NaN]) {
    assert.equal(buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "idle" }, epoch: bad, seq: 1 }), null);
    assert.equal(buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "idle" }, epoch: 1, seq: bad }), null);
  }
});
test("w199d heartbeat: fingerprint ignores epoch and seq changes", () => {
  const p1 = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "assistant_started" }, epoch: 1, seq: 1 });
  const p2 = buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "assistant_started" }, epoch: 9, seq: 99 });
  assert.ok(p1 && p2);
  assert.equal(workstreamHeartbeatFingerprint(p1), workstreamHeartbeatFingerprint(p2));
});
test("w199d heartbeat: sanitizeWorkstreamArtifactRef rejects unknown artifact kinds", () => {
  assert.equal(sanitizeWorkstreamArtifactRef({ kind: "raw_message", id: "m1" }), null);
  for (const kind of WORKSTREAM_ARTIFACT_KINDS) {
    assert.ok(sanitizeWorkstreamArtifactRef({ kind, id: "ok-1" }));
  }
});
test("w199d heartbeat: parseWorkstreamEvent drops extra unknown keys from artifact", () => {
  const parsed = parseWorkstreamEvent({ kind: "assistant_finished", artifact: { kind: "encrypted_attachment", id: "a1", text: "SECRET" } });
  assert.deepEqual(parsed, { kind: "assistant_finished", artifact: { kind: "encrypted_attachment", id: "a1" } });
});
