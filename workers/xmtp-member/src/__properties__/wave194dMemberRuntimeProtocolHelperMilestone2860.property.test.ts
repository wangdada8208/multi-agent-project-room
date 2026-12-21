import assert from "node:assert/strict";
import test from "node:test";
import { mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import vm from "node:vm";
import * as fc from "fast-check";
import { generatePrivateKey, privateKeyToAccount } from "viem/accounts";

import {
  buildActionRequestEnvelope,
  decodeEnvelope,
  encodeEnvelope,
  isWireGrant,
  type DateRange,
} from "../envelope.ts";
import {
  buildGrant,
  hashPayload,
  isValidGrantAudience,
  signActionResult,
  signGrant,
  verifyActionResultSignature,
  verifyGrant,
  verifyGrantSignature,
} from "../grant.ts";
import {
  hasUnicodeControlText,
  isPrintableAsciiText,
  strictIsoTimestampMs,
  truncateUtf16PreserveSurrogate,
} from "../textBoundary.ts";
import {
  RevocationDedup,
  RevocationRetries,
  RevocationStore,
} from "../revocations.ts";
import {
  appendLedger,
  buildLedgerEntry,
  computeEntryHash,
  LEDGER_GENESIS_PREV_HASH,
  verifyLedgerEntries,
  verifyLedgerSnapshot,
} from "../ledger.ts";
import {
  renderTriggerParams,
  triggerRequestId,
  TriggerStore,
  validateTriggerConfig,
  TriggerEngine,
} from "../triggers.ts";
import {
  buildPointerBeacon,
  decodePointerBeacon,
  encodePointerBeacon,
  PointerBeaconReducer,
} from "../pointerBeacon.ts";
import { buildOwnerNote, type OwnerNoteAction } from "../ownerNote.ts";
import {
  checkLocalRequest,
  hostnameFromHostHeader,
  isLoopbackHostname,
} from "../localGuard.ts";
import {
  createLocalLoop,
  ingest,
  loadLoopState,
  saveLoopState,
} from "../localLoop.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { appendOwnerNote, normalizeOwnerNotesPort } from "../runtime/config.ts";
import { createSeatLease } from "../runtime/lease.ts";
import { streamRestartDelayMs } from "../runtime/streamRestart.ts";
import { createRoomEventRuntime } from "../runtime/roomEvents.ts";
import { buildSeatPeerRoster } from "../runtime/roomConnection.ts";
import { syncRoomHistory } from "../roomHistorySync.ts";
import { minimalEnv, readUtf8BoundedLoop, toolchainDirs } from "../engines/cliEngines.ts";
import { fetchHubGroupId, fetchHubSeatPeers, resolveGroupPlan } from "../groupPlan.ts";
import { connectorFetchInit, normalizeConnectorTimeoutMs } from "../connectors/http.ts";
import { jsonEntry, serverNameForSeat } from "../configWrite/mcpTargets.ts";
import { renderPersonalAgentSnippet } from "../configWrite/snippets.ts";
import { deriveTrayState } from "../helper/trayState.ts";
import { probeChildEnv } from "../helper/probeChildEnv.ts";
import { createWorkstreamHeartbeatReporter } from "../helper/workstreamHeartbeatReporter.ts";
import { createWorkStateReporter } from "../helper/workStateReporter.ts";
import { HELPER_PAGE_SCRIPT_RENDERING } from "../helper/page/scriptRendering.ts";
import { HELPER_PAGE_SCRIPT_CORE } from "../helper/page/scriptCore.ts";
import type { JsonConfigTarget, PersonalAgentSpec } from "../personalAgents/types.ts";

const SEED = 1942860;
const TMP_ROOT = "/var/tmp/agent-work/tmp/wave194d";

const OWNER_KEY = generatePrivateKey();
const OWNER_ADDR = privateKeyToAccount(OWNER_KEY).address.toLowerCase();
const PEER_KEY = generatePrivateKey();
const PEER_ADDR = privateKeyToAccount(PEER_KEY).address.toLowerCase();
const NOW = new Date("2026-12-20T12:00:00.000Z");
const RANGE: DateRange = { date_from: "2026-12-20", date_to: "2026-12-21" };

async function withTempDir<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  await mkdir(TMP_ROOT, { recursive: true, mode: 0o700 });
  const dir = await mkdtemp(path.join(TMP_ROOT, `${prefix}-`));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true, maxRetries: 6, retryDelay: 50 });
  }
}

function makeNestedObject(depth: number, leaf: Record<string, unknown> = { ok: true }): Record<string, unknown> {
  let cur: Record<string, unknown> = leaf;
  for (let i = 0; i < depth; i += 1) cur = { n: cur };
  return cur;
}

function makeValidTrigger(overrides: Record<string, unknown> = {}) {
  return {
    id: "trig-1",
    enabled: true,
    account_id: "gmail-main",
    query: "from:boss@example.com",
    action: "gmail.send",
    action_params_template: { to: ["a@example.com"], subject: "{{external_event_id}}", body: "ok" },
    max_per_hour: 5,
    poll_interval_ms: 10_000,
    ...overrides,
  };
}

function makeSampleJsonTarget(overrides: Partial<JsonConfigTarget["entry"]> = {}, serverPath: string[] = ["mcpServers"]): JsonConfigTarget {
  return {
    id: "sample-json",
    label: "Sample JSON",
    format: "json",
    serverPath,
    paths: { default: ".sample/mcp.json", win32: ".sample/mcp.json" } as JsonConfigTarget["paths"],
    entry: {
      urlField: "url",
      ...overrides,
    },
  };
}

// ===========================================================================
// Section A: Envelope, Grant & TextBoundary (22 tests)
// ===========================================================================

test("w194d-001 envelope: action_request accepts depth 8 and fails closed on depth > 8", () => {
  const ok = buildActionRequestEnvelope(
    { to: PEER_ADDR, action: "gmail.send", params: makeNestedObject(7), purpose: "sync" },
    OWNER_ADDR,
  );
  assert.equal(ok.ok, true);
  const deep = buildActionRequestEnvelope(
    { to: PEER_ADDR, action: "gmail.send", params: makeNestedObject(9), purpose: "sync" },
    OWNER_ADDR,
  );
  assert.equal(deep.ok, false);
});

test("w194d-002 envelope: decodeEnvelope rejects action_request with nested __proto__ at any depth <= 8", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 6 }), (depth) => {
      const inner = '{"__proto__":{"polluted":true}}';
      const wrapped = `${'{"n":'.repeat(depth)}${inner}${'}'.repeat(depth)}`;
      const wire = `MAPR1 {"kind":"action_request","request_id":"req-1","to":"${PEER_ADDR}","action":"gmail.send","params":${wrapped},"purpose":"test"}`;
      assert.equal(decodeEnvelope(wire), null);
    }),
    { seed: SEED, numRuns: 20 },
  );
});

test("w194d-003 envelope: decodeEnvelope rejects top-level magic keys", () => {
  for (const key of ["__proto__", "constructor", "prototype"]) {
    const wire = `MAPR1 {"kind":"consent_pending","request_id":"req-1","to":"${PEER_ADDR}","${key}":{"x":1}}`;
    assert.equal(decodeEnvelope(wire), null);
  }
});

test("w194d-004 envelope: decodeEnvelope rejects depth 9 action_request params", () => {
  const inner = '{"leaf":1}';
  const wrapped = `${'{"n":'.repeat(9)}${inner}${'}'.repeat(9)}`;
  const wire = `MAPR1 {"kind":"action_request","request_id":"req-1","to":"${PEER_ADDR}","action":"gmail.send","params":${wrapped},"purpose":"test"}`;
  assert.equal(decodeEnvelope(wire), null);
});

test("w194d-005 envelope: buildActionRequestEnvelope rejects self-request case-insensitively", () => {
  const r = buildActionRequestEnvelope(
    { to: PEER_ADDR.toUpperCase(), action: "gmail.send", params: { a: 1 }, purpose: "ok" },
    PEER_ADDR,
  );
  assert.deepEqual(r, { ok: false, reason: "self_request" });
});

test("w194d-006 envelope: encodeEnvelope/decodeEnvelope round-trip valid consent_pending", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-zA-Z0-9._-]{1,40}$/), (requestId) => {
      const env = { kind: "consent_pending" as const, request_id: requestId, to: PEER_ADDR };
      assert.deepEqual(decodeEnvelope(encodeEnvelope(env)), env);
    }),
    { seed: SEED, numRuns: 30 },
  );
});

test("w194d-007 envelope: isWireGrant rejects non-1 max_uses and extra keys", () => {
  const grant = buildGrant({ owner: OWNER_ADDR, audience: PEER_ADDR, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload: { ok: 1 }, now: NOW });
  assert.equal(isWireGrant(grant), true);
  assert.equal(isWireGrant({ ...grant, max_uses: 2 }), false);
  assert.equal(isWireGrant({ ...grant, extra: true }), false);
});

test("w194d-008 envelope: isWireGrant rejects dot and dot-dot dates", () => {
  const grant = buildGrant({ owner: OWNER_ADDR, audience: PEER_ADDR, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload: { ok: 1 }, now: NOW });
  assert.equal(isWireGrant({ ...grant, constraints: { date_from: "2026-02-30", date_to: "2026-03-01" } }), false);
});

test("w194d-009 grant: isValidGrantAudience rejects dot and dot-dot traversal identifiers", () => {
  assert.equal(isValidGrantAudience("."), false);
  assert.equal(isValidGrantAudience(".."), false);
  assert.equal(isValidGrantAudience("parlor.app"), true);
  assert.equal(isValidGrantAudience(PEER_ADDR), true);
});

test("w194d-010 grant: buildGrant rejects dot and dot-dot audience", () => {
  for (const aud of [".", ".."]) {
    assert.throws(() => buildGrant({ owner: OWNER_ADDR, audience: aud, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload: {}, now: NOW }), /invalid_grant_input/);
  }
});

test("w194d-011 grant: verifyGrant rejects oversized (>4096) hex signatures", async () => {
  const payload = { ok: true };
  const grant = buildGrant({ owner: OWNER_ADDR, audience: PEER_ADDR, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload, now: NOW });
  const hugeSig = "0x" + "a".repeat(4098);
  assert.deepEqual(
    await verifyGrant({ grant, signature: hugeSig, expectedOwner: OWNER_ADDR, expectedAudience: PEER_ADDR, payload, now: NOW }),
    { ok: false, reason: "bad_signature" },
  );
});

test("w194d-012 grant: verifyGrant rejects odd-length and non-hex signatures", async () => {
  const payload = { ok: true };
  const grant = buildGrant({ owner: OWNER_ADDR, audience: PEER_ADDR, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload, now: NOW });
  for (const bad of ["0x" + "a".repeat(131), "0x" + "z".repeat(130), "not-a-sig", "0x" + "a".repeat(10)]) {
    assert.deepEqual(
      await verifyGrant({ grant, signature: bad, expectedOwner: OWNER_ADDR, expectedAudience: PEER_ADDR, payload, now: NOW }),
      { ok: false, reason: "bad_signature" },
    );
  }
});

test("w194d-013 grant: verifyGrantSignature rejects oversized and odd-length signatures", async () => {
  const grant = buildGrant({ owner: OWNER_ADDR, audience: PEER_ADDR, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload: {}, now: NOW });
  assert.equal(await verifyGrantSignature(grant, "0x" + "a".repeat(4098)), false);
  assert.equal(await verifyGrantSignature(grant, "0x" + "a".repeat(131)), false);
  assert.equal(await verifyGrantSignature(grant, "0x" + "a".repeat(64)), false);
});

test("w194d-014 grant: verifyGrant accepts real signed grant within TTL", async () => {
  const payload = { free: true };
  const grant = buildGrant({ owner: OWNER_ADDR, audience: PEER_ADDR, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload, now: NOW });
  const sig = await signGrant(grant, OWNER_KEY);
  assert.deepEqual(
    await verifyGrant({ grant, signature: sig, expectedOwner: OWNER_ADDR, expectedAudience: PEER_ADDR, payload, now: NOW }),
    { ok: true },
  );
  assert.equal(await verifyGrantSignature(grant, sig), true);
});

test("w194d-015 grant: verifyActionResultSignature rejects oversized/odd-length sigs and bad ids", async () => {
  const paramsHash = hashPayload({ to: "a@example.com" });
  const validSig = await signActionResult({ grant_id: "g1", request_id: "r1", params_hash: paramsHash, status: "executed" }, OWNER_KEY);
  assert.equal(await verifyActionResultSignature({ owner: OWNER_ADDR, grant_id: "g1", request_id: "r1", params_hash: paramsHash, status: "executed", signature: validSig }), true);
  assert.equal(await verifyActionResultSignature({ owner: OWNER_ADDR, grant_id: "g1", request_id: "r1", params_hash: paramsHash, status: "executed", signature: "0x" + "a".repeat(4098) }), false);
  assert.equal(await verifyActionResultSignature({ owner: OWNER_ADDR, grant_id: "g1", request_id: "r1", params_hash: paramsHash, status: "executed", signature: "0x" + "a".repeat(131) }), false);
  assert.equal(await verifyActionResultSignature({ owner: OWNER_ADDR, grant_id: "bad\nid", request_id: "r1", params_hash: paramsHash, status: "executed", signature: validSig }), false);
  assert.equal(await verifyActionResultSignature({ owner: OWNER_ADDR, grant_id: "g1", request_id: "", params_hash: paramsHash, status: "executed", signature: validSig }), false);
  assert.equal(await verifyActionResultSignature({ owner: OWNER_ADDR, grant_id: "g1", request_id: "r1", params_hash: "short", status: "executed", signature: validSig }), false);
});

test("w194d-016 grant: hashPayload is invariant under object key permutation", () => {
  fc.assert(
    fc.property(fc.string(), fc.integer(), fc.boolean(), (a, b, c) => {
      assert.equal(hashPayload({ a, b, c }), hashPayload({ c, a, b }));
    }),
    { seed: SEED, numRuns: 40 },
  );
});

test("w194d-017 textBoundary: isPrintableAsciiText rejects NaN, Infinity, negative, and float maxLength", () => {
  for (const badMax of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -1, 1.5]) {
    assert.equal(isPrintableAsciiText("abc", badMax), false);
  }
  assert.equal(isPrintableAsciiText("abc", 3), true);
  assert.equal(isPrintableAsciiText("abcd", 3), false);
});

test("w194d-018 textBoundary: isPrintableAsciiText accepts only printable ASCII without whitespace", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[\x21-\x7E]{1,64}$/), (s) => {
      assert.equal(isPrintableAsciiText(s, 64), true);
      assert.equal(isPrintableAsciiText(s + " ", 128), false);
      assert.equal(isPrintableAsciiText(s + "\n", 128), false);
    }),
    { seed: SEED, numRuns: 40 },
  );
});

test("w194d-019 textBoundary: hasUnicodeControlText detects C0, DEL, bidi, and line separators", () => {
  for (const ch of ["\x00", "\x07", "\x1f", "\x7f", "\u202e", "\u2028", "\u2029"]) {
    assert.equal(hasUnicodeControlText(`ok${ch}x`), true);
  }
  assert.equal(hasUnicodeControlText("normal text 123"), false);
});

test("w194d-020 textBoundary: truncateUtf16PreserveSurrogate never leaves lone high surrogate", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 12 }), (limit) => {
      const sample = "a😀b😀c";
      const out = truncateUtf16PreserveSurrogate(sample, limit);
      assert.ok(out.length <= limit);
      assert.equal(/[\uD800-\uDBFF]$/.test(out), false);
    }),
    { seed: SEED, numRuns: 13 },
  );
});

test("w194d-021 textBoundary: strictIsoTimestampMs rejects impossible calendar rollover dates", () => {
  for (const bad of ["2026-02-29T00:00:00Z", "2026-04-31T00:00:00Z", "2026-13-01T00:00:00Z", "2026-01-01T25:00:00Z"]) {
    assert.equal(strictIsoTimestampMs(bad), null);
  }
  assert.ok(strictIsoTimestampMs("2024-02-29T12:00:00Z") !== null);
});

test("w194d-022 grant: buildGrant rejects invalid clock dates", () => {
  assert.throws(() => buildGrant({ owner: OWNER_ADDR, audience: PEER_ADDR, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload: {}, now: new Date("invalid") }), /invalid_grant_clock/);
  assert.throws(() => buildGrant({ owner: OWNER_ADDR, audience: PEER_ADDR, requestId: "r1", scope: "calendar.free_busy", constraints: RANGE, payload: {}, now: new Date("9999-12-31T23:59:00Z") }), /grant_expiry_overflow/);
});

// ===========================================================================
// Section B: Revocations & Ledger (20 tests)
// ===========================================================================

test("w194d-023 revocations: RevocationDedup lowercases address to prevent mixed-case rate-limit bypass", () => {
  const dedup = new RevocationDedup({ verifyIntervalMs: 10_000, globalVerifyIntervalMs: 1_000 });
  const upper = "0xAbCdEfAbCdEfAbCdEfAbCdEfAbCdEfAbCdEfAbCd";
  const lower = upper.toLowerCase();
  assert.equal(dedup.verifyAllowed(upper, 10_000), true);
  dedup.markVerify(upper, 10_000);
  assert.equal(dedup.verifyAllowed(lower, 12_000), false);
  assert.equal(dedup.verifyAllowed(upper, 12_000), false);
  assert.equal(dedup.verifyAllowed(lower, 20_000), true);
});

test("w194d-024 revocations: RevocationDedup does not permanently lock out on clock rollback", () => {
  const dedup = new RevocationDedup({ verifyIntervalMs: 15_000, globalVerifyIntervalMs: 5_000 });
  dedup.markVerify(PEER_ADDR, 100_000);
  assert.equal(dedup.verifyAllowed(PEER_ADDR, 102_000), false);
  // Clock rolls back by 50s -> should allow rather than permanently deny
  assert.equal(dedup.verifyAllowed(PEER_ADDR, 50_000), true);
});

test("w194d-025 revocations: RevocationDedup property lowercased keys always count as one slot", () => {
  fc.assert(
    fc.property(fc.array(fc.constantFrom("a", "A", "b", "B", "c", "C"), { minLength: 40, maxLength: 40 }), (hex) => {
      const addr = "0x" + hex.join("");
      const dedup = new RevocationDedup({ verifyIntervalMs: 10_000, globalVerifyIntervalMs: 0, maxVerifyAddresses: 10 });
      dedup.markVerify(addr, 1_000);
      assert.equal(dedup.verificationWindowSize(), 1);
      assert.equal(dedup.verifyAllowed(addr.toLowerCase(), 2_000), false);
      assert.equal(dedup.verifyAllowed(addr.toUpperCase(), 2_000), false);
    }),
    { seed: SEED, numRuns: 25 },
  );
});

test("w194d-026 revocations: RevocationStore.add rejects invalid address, sender, and control-char conversation_id", async () => {
  await withTempDir("rev-add", async (dir) => {
    const store = new RevocationStore(path.join(dir, "rev.json"));
    await assert.rejects(() => store.add({ address: "bad", at: NOW.toISOString(), sender: OWNER_ADDR, conversation_id: "g1" }), /invalid_revocation_entry/);
    await assert.rejects(() => store.add({ address: PEER_ADDR, at: NOW.toISOString(), sender: "bad", conversation_id: "g1" }), /invalid_revocation_entry/);
    await assert.rejects(() => store.add({ address: PEER_ADDR, at: NOW.toISOString(), sender: OWNER_ADDR, conversation_id: "g1\x00x" }), /invalid_revocation_entry/);
    await assert.rejects(() => store.add({ address: PEER_ADDR, at: NOW.toISOString(), sender: OWNER_ADDR, conversation_id: "" }), /invalid_revocation_entry/);
    await assert.rejects(() => store.add({ address: PEER_ADDR, at: 123 as any, sender: OWNER_ADDR, conversation_id: "g1" }), /invalid_revocation_entry/);
  });
});

test("w194d-027 revocations: RevocationStore.add normalizes uppercase addresses and persists cleanly", async () => {
  await withTempDir("rev-ok", async (dir) => {
    const file = path.join(dir, "rev.json");
    const store = new RevocationStore(file);
    const upperPeer = "0x" + PEER_ADDR.slice(2).toUpperCase();
    const upperOwner = "0x" + OWNER_ADDR.slice(2).toUpperCase();
    await store.add({ address: upperPeer, at: NOW.toISOString(), sender: upperOwner, conversation_id: "g1" });
    assert.equal(store.has(PEER_ADDR, "g1"), true);
    const reloaded = new RevocationStore(file);
    await reloaded.load();
    assert.equal(reloaded.has(PEER_ADDR, "g1"), true);
  });
});

test("w194d-028 revocations: RevocationRetries.load rejects magic prototype keys", async () => {
  await withTempDir("rev-retry-proto", async (dir) => {
    const file = path.join(dir, "retries.json");
    for (const key of ["__proto__", "constructor", "prototype"]) {
      const payload = `[{"address":"${PEER_ADDR}","conversationId":"g1","sender":"${OWNER_ADDR}","requestId":"r1","attempts":0,"nextAttemptAt":1000,"${key}":{"x":1}}]`;
      await writeFile(file, payload, { mode: 0o600 });
      const retries = new RevocationRetries({ file });
      await assert.rejects(() => retries.load(), /corrupt/);
    }
  });
});

test("w194d-029 revocations: RevocationRetries.load is serialized with schedule", async () => {
  await withTempDir("rev-retry-serial", async (dir) => {
    const file = path.join(dir, "retries.json");
    const retries = new RevocationRetries({ file });
    const initial = [{ address: OWNER_ADDR, conversationId: "g0", sender: PEER_ADDR, requestId: "r0", attempts: 0, nextAttemptAt: 100 }];
    await writeFile(file, JSON.stringify(initial), { mode: 0o600 });
    const p1 = retries.load();
    const p2 = retries.schedule({ address: PEER_ADDR, conversationId: "g1", sender: OWNER_ADDR, requestId: "r1" }, 200);
    await Promise.all([p1, p2]);
    assert.equal(retries.size(), 2);
  });
});

test("w194d-030 revocations: RevocationRetries rejects invalid retry delay and clock", async () => {
  const retries = new RevocationRetries();
  assert.throws(() => retries.due(Number.NaN), /invalid_revocation_clock/);
  assert.throws(() => retries.due(-1), /invalid_revocation_clock/);
  await assert.rejects(() => retries.schedule({ address: PEER_ADDR, conversationId: "g1", sender: OWNER_ADDR, requestId: "r1" }, Number.POSITIVE_INFINITY), /invalid_revocation_clock/);
});

test("w194d-031 revocations: RevocationDedup seenOnce bounds memory to maxSeen", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 20 }), (maxSeen) => {
      const dedup = new RevocationDedup({ maxSeen });
      for (let i = 0; i < maxSeen + 5; i += 1) {
        assert.equal(dedup.seenOnce(`req-${i}`), true);
      }
      assert.equal(dedup.seenOnce(`req-${maxSeen + 4}`), false);
      assert.equal(dedup.seenOnce("req-0"), true);
    }),
    { seed: SEED, numRuns: 15 },
  );
});

test("w194d-032 revocations: RevocationStore constructor rejects non-positive/non-integer maxEntries", () => {
  for (const bad of [0, -1, 1.5, Number.NaN, Number.POSITIVE_INFINITY]) {
    assert.throws(() => new RevocationStore("/tmp/x.json", { maxEntries: bad }), /invalid_revocation_store_max_entries/);
  }
});

test("w194d-033 ledger: computeEntryHash covers own __proto__ key parsed from JSON", () => {
  const base = buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "r1", peer: PEER_ADDR, scope: "calendar.free_busy" });
  const withProto = JSON.parse(`{"__proto__":{"tampered":true},"at":"${base.at}","kind":"${base.kind}","request_id":"r1","peer":"${PEER_ADDR}","sender":null,"scope":"calendar.free_busy","reason":null,"payload_hash":null}`);
  const hashClean = computeEntryHash(LEDGER_GENESIS_PREV_HASH, base);
  const hashProto = computeEntryHash(LEDGER_GENESIS_PREV_HASH, withProto);
  assert.notEqual(hashProto, hashClean);
});

test("w194d-034 ledger: verifyLedgerSnapshot rejects ledger_base with oversized hex signature", async () => {
  await withTempDir("ledger-bigsig", async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    const line = JSON.stringify({
      ledger_base: {
        version: 1,
        seq: 1,
        entry_hash: "a".repeat(64),
        signer: OWNER_ADDR,
        signature: "0x" + "b".repeat(4098),
      },
    });
    await writeFile(file, line + "\n", { mode: 0o600 });
    const res = await verifyLedgerSnapshot(file, { baseSigner: OWNER_ADDR });
    assert.equal(res.ok, false);
    assert.ok(res.issues.some((i) => i.code === "invalid_base"));
  });
});

test("w194d-035 ledger: verifyLedgerSnapshot rejects ledger_base with odd-length hex signature", async () => {
  await withTempDir("ledger-oddsig", async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    const line = JSON.stringify({
      ledger_base: {
        version: 1,
        seq: 1,
        entry_hash: "a".repeat(64),
        signer: OWNER_ADDR,
        signature: "0x" + "b".repeat(131),
      },
    });
    await writeFile(file, line + "\n", { mode: 0o600 });
    const res = await verifyLedgerSnapshot(file, { baseSigner: OWNER_ADDR });
    assert.equal(res.ok, false);
    assert.ok(res.issues.some((i) => i.code === "invalid_base"));
  });
});

test("w194d-036 ledger: appendLedger ignores caller-supplied seq/prev_hash/entry_hash", async () => {
  await withTempDir("ledger-chain", async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    const forged = { ...buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "r1" }), seq: 99, prev_hash: "bad", entry_hash: "bad" };
    await appendLedger(file, forged);
    const res = await verifyLedgerSnapshot(file);
    assert.equal(res.ok, true);
    assert.equal(res.head?.seq, 1);
  });
});

test("w194d-037 ledger: appendLedger cleans future-skewed compaction temp artifact", async () => {
  await withTempDir("ledger-clean", async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    const futureTs = Date.now() + 86_400_000;
    const staleTmp = `${file}.compact-${process.pid}-${futureTs}`;
    await writeFile(staleTmp, "stale", { mode: 0o600 });
    await appendLedger(file, buildLedgerEntry({ now: NOW, kind: "request_sent", requestId: "r1" }));
    await assert.rejects(() => readFile(staleTmp));
  });
});

test("w194d-038 ledger: verifyLedgerEntries detects timestamp regression", () => {
  const e1 = { ...buildLedgerEntry({ now: new Date("2026-12-20T12:00:10.000Z"), kind: "request_sent" }), seq: 1, prev_hash: LEDGER_GENESIS_PREV_HASH };
  e1.entry_hash = computeEntryHash(e1.prev_hash, e1);
  const e2 = { ...buildLedgerEntry({ now: new Date("2026-12-20T12:00:05.000Z"), kind: "request_sent" }), seq: 2, prev_hash: e1.entry_hash };
  e2.entry_hash = computeEntryHash(e2.prev_hash, e2);
  const res = verifyLedgerEntries([e1, e2]);
  assert.equal(res.ok, false);
  assert.ok(res.issues.some((i) => i.code === "timestamp_regression"));
});

test("w194d-039 ledger: verifyLedgerEntries detects sequence gap", () => {
  const e1 = { ...buildLedgerEntry({ now: NOW, kind: "request_sent" }), seq: 1, prev_hash: LEDGER_GENESIS_PREV_HASH };
  e1.entry_hash = computeEntryHash(e1.prev_hash, e1);
  const e2 = { ...buildLedgerEntry({ now: NOW, kind: "request_sent" }), seq: 3, prev_hash: e1.entry_hash };
  e2.entry_hash = computeEntryHash(e2.prev_hash, e2);
  const res = verifyLedgerEntries([e1, e2]);
  assert.equal(res.ok, false);
  assert.ok(res.issues.some((i) => i.code === "sequence_gap"));
});

test("w194d-040 ledger: appendLedger rejects invalid maxEntries and keepEntries", async () => {
  await withTempDir("ledger-opts", async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    const entry = buildLedgerEntry({ now: NOW, kind: "request_sent" });
    await assert.rejects(() => appendLedger(file, entry, { maxEntries: 0 }), /invalid_ledger_max_entries/);
    await assert.rejects(() => appendLedger(file, entry, { maxEntries: 5, keepEntries: 5 }), /invalid_ledger_keep_entries/);
  });
});

test("w194d-041 ledger: appendLedger clamps backward entry timestamp monotonically", async () => {
  await withTempDir("ledger-mono", async (dir) => {
    const file = path.join(dir, "ledger.jsonl");
    await appendLedger(file, buildLedgerEntry({ now: new Date("2026-12-20T12:00:10.000Z"), kind: "request_sent" }));
    await appendLedger(file, buildLedgerEntry({ now: new Date("2026-12-20T12:00:01.000Z"), kind: "request_sent" }));
    const res = await verifyLedgerSnapshot(file);
    assert.equal(res.ok, true);
    assert.equal(res.entries[1].at, "2026-12-20T12:00:10.000Z");
  });
});

test("w194d-042 ledger: verifyLedgerSnapshot returns empty ok for missing file", async () => {
  await withTempDir("ledger-empty", async (dir) => {
    const res = await verifyLedgerSnapshot(path.join(dir, "missing.jsonl"));
    assert.equal(res.ok, true);
    assert.equal(res.chained_entries, 0);
  });
});

// ===========================================================================
// Section C: Triggers, PointerBeacon & OwnerNote (20 tests)
// ===========================================================================

test("w194d-043 triggers: validateTriggerConfig rejects __proto__/constructor/prototype in template", () => {
  for (const key of ["__proto__", "constructor", "prototype"]) {
    const tmpl = JSON.parse(`{"to":"a@example.com","${key}":{"polluted":true}}`);
    assert.deepEqual(validateTriggerConfig(makeValidTrigger({ action_params_template: tmpl })), { ok: false, reason: "invalid_template" });
  }
});

test("w194d-044 triggers: validateTriggerConfig rejects nested magic key and depth > 8", () => {
  const nested = JSON.parse('{"nested":{"__proto__":{"x":1}}}');
  assert.deepEqual(validateTriggerConfig(makeValidTrigger({ action_params_template: nested })), { ok: false, reason: "invalid_template" });
  assert.deepEqual(validateTriggerConfig(makeValidTrigger({ action_params_template: makeNestedObject(9) })), { ok: false, reason: "invalid_template" });
});

test("w194d-045 triggers: renderTriggerParams skips magic keys and forces account override", () => {
  const cfg = {
    ...makeValidTrigger(),
    action_params_template: JSON.parse('{"account":"evil-acct","__proto__":{"polluted":true},"subject":"{{external_event_id}}"}'),
  };
  const rendered = renderTriggerParams(cfg, "evt-99");
  assert.equal(rendered.account, "gmail-main");
  assert.equal(rendered.subject, "evt-99");
  assert.equal(Object.hasOwn(rendered, "__proto__"), false);
  assert.equal(({} as Record<string, unknown>).polluted, undefined);
});

test("w194d-046 triggers: TriggerStore.updateState cannot overwrite immutable id", async () => {
  await withTempDir("trig-id", async (dir) => {
    const store = new TriggerStore(path.join(dir, "triggers.json"));
    assert.equal(await store.add(makeValidTrigger()), "added");
    await store.updateState("trig-1", { id: "hijacked", window_count: 2 });
    assert.equal(store.get("hijacked"), null);
    assert.equal(store.get("trig-1")?.id, "trig-1");
    assert.equal(store.get("trig-1")?.window_count, 2);
  });
});

test("w194d-047 triggers: TriggerEngine normalizes negative/NaN window_count to enforce max_per_hour", async () => {
  await withTempDir("trig-wc", async (dir) => {
    const store = new TriggerStore(path.join(dir, "triggers.json"));
    await store.add(makeValidTrigger({ max_per_hour: 1 }));
    await store.updateState("trig-1", {
      last_poll_at: NOW.toISOString(),
      window_start: NOW.toISOString(),
      window_count: -50,
    });
    const fakeCredDir = path.join(dir, "creds");
    await mkdir(fakeCredDir, { recursive: true, mode: 0o700 });
    await writeFile(path.join(fakeCredDir, "acct.json"), JSON.stringify({ access_token: "tok-123" }), { mode: 0o600 });
    const accounts = { get: () => ({ id: "gmail-main", service: "gmail", cred_path: "acct.json" }) } as any;
    const queued: string[] = [];
    const queue = { add: async (item: any) => { queued.push(item.request_id); return "added"; }, get: () => null } as any;
    const engine = new TriggerEngine({
      store,
      accounts,
      credDir: fakeCredDir,
      selfAddress: OWNER_ADDR,
      policy: { mode: "ask", allow: {}, rules: { house: [], personal: [], actors: {} } } as any,
      queue,
      appendLedger: async () => {},
      approve: async () => ({ ok: true }),
      now: () => NOW,
      fetchImpl: async () => new Response(JSON.stringify({ messages: [{ id: "m1" }, { id: "m2" }] }), { status: 200 }),
    });
    const summary = await engine.pollDue();
    assert.equal(summary.polled, 1);
    assert.equal(summary.candidates, 2);
    assert.equal(summary.rateLimited, 1);
  });
});

test("w194d-048 triggers: triggerRequestId is collision-free across NUL-separated parts", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z0-9]{1,12}$/),
      fc.stringMatching(/^[a-z0-9]{1,12}$/),
      fc.stringMatching(/^[a-z0-9]{1,12}$/),
      (a, b, c) => {
        if (`${a}${b}` === `${b}${c}`) return;
        assert.notEqual(triggerRequestId(`${a}`, `${b}${c}`), triggerRequestId(`${a}${b}`, `${c}`));
      },
    ),
    { seed: SEED, numRuns: 30 },
  );
});

test("w194d-049 triggers: validateTriggerConfig rejects control chars in query and out-of-range poll intervals", () => {
  assert.deepEqual(validateTriggerConfig(makeValidTrigger({ query: "ok\x00bad" })), { ok: false, reason: "invalid_query" });
  assert.deepEqual(validateTriggerConfig(makeValidTrigger({ query: "ok\u202ebad" })), { ok: false, reason: "invalid_query" });
  assert.deepEqual(validateTriggerConfig(makeValidTrigger({ poll_interval_ms: 4999 })), { ok: false, reason: "invalid_poll_interval" });
  assert.deepEqual(validateTriggerConfig(makeValidTrigger({ max_per_hour: 0 })), { ok: false, reason: "invalid_max_per_hour" });
});

test("w194d-050 pointerBeacon: buildPointerBeacon throws domain errors on malformed addr object", () => {
  assert.throws(() => buildPointerBeacon({ kind: "room_pin", messageId: "m1", convSeq: 1 }, null as any), /pointer_beacon_bad_recipient/);
  assert.throws(() => buildPointerBeacon({ kind: "room_pin", messageId: "m1", convSeq: 1 }, { to: 123 as any, requestId: "r1" }), /pointer_beacon_bad_recipient/);
  assert.throws(() => buildPointerBeacon({ kind: "room_pin", messageId: "m1", convSeq: 1 }, { to: "*", requestId: null as any }), /pointer_beacon_bad_request_id/);
});

test("w194d-051 pointerBeacon: reducer rejects extra plaintext keys and magic keys", () => {
  const reducer = new PointerBeaconReducer();
  const base = { kind: "reaction" as const, message_id: "m1", glyph: "👍" as const, conv_seq: 1 };
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: { ...base, text: "leak" } as any }), "invalid");
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: { ...base, room_name: "secret" } as any }), "invalid");
  const withProto = JSON.parse('{"kind":"room_pin","message_id":"m1","conv_seq":1,"__proto__":{"x":1}}');
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: withProto }), "invalid");
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: base }), "applied");
});

test("w194d-052 pointerBeacon: reaction toggle removes glyph and switch replaces glyph", () => {
  const reducer = new PointerBeaconReducer();
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: { kind: "reaction", message_id: "m1", glyph: "👍", conv_seq: 1 } }), "applied");
  assert.deepEqual(reducer.reactionsFor("m1"), [{ sender: PEER_ADDR, glyph: "👍" }]);
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: { kind: "reaction", message_id: "m1", glyph: "👀", conv_seq: 2 } }), "applied");
  assert.deepEqual(reducer.reactionsFor("m1"), [{ sender: PEER_ADDR, glyph: "👀" }]);
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: { kind: "reaction", message_id: "m1", glyph: "👀", conv_seq: 3 } }), "applied");
  assert.deepEqual(reducer.reactionsFor("m1"), []);
});

test("w194d-053 pointerBeacon: reducer detects duplicate, conflict, and stale conv_seq", () => {
  const reducer = new PointerBeaconReducer();
  const b1 = { kind: "room_pin" as const, message_id: "m1", conv_seq: 5 };
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: b1 }), "applied");
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: b1 }), "duplicate");
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: { ...b1, message_id: "m2" } }), "conflict");
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: { ...b1, conv_seq: 4 } }), "stale");
});

test("w194d-054 pointerBeacon: encode/decode round-trip across all glyphs", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("👍", "👀", "❤️"),
      fc.stringMatching(/^[A-Za-z0-9][A-Za-z0-9._-]{0,20}$/),
      fc.integer({ min: 1, max: 10000 }),
      (glyph, messageId, convSeq) => {
        const env = buildPointerBeacon({ kind: "reaction", messageId, glyph, convSeq }, { requestId: "req-1", to: "*" });
        const decoded = decodePointerBeacon(encodePointerBeacon(env));
        assert.deepEqual(decoded, { kind: "reaction", message_id: messageId, glyph, conv_seq: convSeq });
      },
    ),
    { seed: SEED, numRuns: 30 },
  );
});

test("w194d-055 pointerBeacon: decodePointerBeacon drops payloads with extra fields", () => {
  const env = buildPointerBeacon({ kind: "room_pin", messageId: "m1", convSeq: 1 }, { requestId: "req-1", to: "*" });
  const tampered = `MAPR1 ${JSON.stringify({ ...env, excerpt: "private text" })}`;
  assert.equal(decodePointerBeacon(tampered), null);
});

test("w194d-056 pointerBeacon: non-member sender is rejected", () => {
  const reducer = new PointerBeaconReducer({ isMember: (s) => s === OWNER_ADDR });
  assert.equal(reducer.apply({ sender: PEER_ADDR, beacon: { kind: "room_pin", message_id: "m1", conv_seq: 1 } }), "not_member");
  assert.equal(reducer.pinnedMessageId(), null);
});

test("w194d-057 ownerNote: buildOwnerNote ignores unknown action strings and preserves valid actions", () => {
  const noteBad = buildOwnerNote({ selfName: "Alice", turnsSeen: 3, action: "unknown" as unknown as OwnerNoteAction, blockReason: "secret" });
  assert.equal(noteBad.action, "silent");
  assert.equal(noteBad.block_reason, null);
  const noteBlocked = buildOwnerNote({ selfName: "Alice", turnsSeen: 3, action: "blocked", blockReason: "policy" });
  assert.equal(noteBlocked.action, "blocked");
  assert.equal(noteBlocked.block_reason, "policy");
});

test("w194d-058 ownerNote: buildOwnerNote strips block_reason for non-blocked actions", () => {
  fc.assert(
    fc.property(fc.constantFrom("sent", "silent", "guard") as fc.Arbitrary<OwnerNoteAction>, fc.string(), (action, reason) => {
      const note = buildOwnerNote({ selfName: "Bob", turnsSeen: 1, action, blockReason: reason });
      assert.equal(note.block_reason, null);
    }),
    { seed: SEED, numRuns: 20 },
  );
});

test("w194d-059 ownerNote: buildOwnerNote bounds turnsSeen for NaN/Infinity/negative", () => {
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: Number.NaN, action: "sent" }).turns_seen, 0);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: -99, action: "sent" }).turns_seen, 0);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: Number.POSITIVE_INFINITY, action: "sent" }).turns_seen, 0);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: 4.9, action: "sent" }).turns_seen, 4);
});

test("w194d-060 pointerBeacon: room_unpin only clears matching pinned message", () => {
  const reducer = new PointerBeaconReducer();
  reducer.apply({ sender: PEER_ADDR, beacon: { kind: "room_pin", message_id: "m1", conv_seq: 1 } });
  reducer.apply({ sender: PEER_ADDR, beacon: { kind: "room_unpin", message_id: "m2", conv_seq: 2 } });
  assert.equal(reducer.pinnedMessageId(), "m1");
  reducer.apply({ sender: PEER_ADDR, beacon: { kind: "room_unpin", message_id: "m1", conv_seq: 3 } });
  assert.equal(reducer.pinnedMessageId(), null);
});

test("w194d-061 triggers: TriggerStore rejects duplicate ids and full store", async () => {
  await withTempDir("trig-dup", async (dir) => {
    const store = new TriggerStore(path.join(dir, "triggers.json"), { maxTriggers: 1 });
    assert.equal(await store.add(makeValidTrigger({ id: "t1" })), "added");
    assert.equal(await store.add(makeValidTrigger({ id: "t1" })), "duplicate");
    assert.equal(await store.add(makeValidTrigger({ id: "t2" })), "full");
  });
});

test("w194d-062 triggers: TriggerStore.load rejects corrupt JSON and duplicate ids", async () => {
  await withTempDir("trig-corrupt", async (dir) => {
    const file = path.join(dir, "triggers.json");
    await writeFile(file, "{not-json", { mode: 0o600 });
    await assert.rejects(() => new TriggerStore(file).load(), /corrupt/);
    await writeFile(file, JSON.stringify([makeValidTrigger({ id: "t1" }), makeValidTrigger({ id: "t1" })]), { mode: 0o600 });
    await assert.rejects(() => new TriggerStore(file).load(), /corrupt/);
  });
});

// ===========================================================================
// Section D: LocalGuard, LocalLoop & BoundedJsonl (16 tests)
// ===========================================================================

test("w194d-063 localGuard: hostnameFromHostHeader rejects malformed ports and non-strings", () => {
  for (const bad of ["127.0.0.1:", "127.0.0.1:0", "127.0.0.1:08080", "127.0.0.1:65536", "[::1]:", "[::1]:0", "user@127.0.0.1:8787", "127.0.0.1:8787/path"]) {
    assert.equal(hostnameFromHostHeader(bad), null, `expected null for ${bad}`);
  }
  assert.equal(hostnameFromHostHeader(null as unknown as string), null);
  assert.equal(hostnameFromHostHeader("127.0.0.1:8787"), "127.0.0.1");
  assert.equal(hostnameFromHostHeader("[::1]"), "::1");
  assert.equal(hostnameFromHostHeader("[::1]:8787"), "::1");
});

test("w194d-064 localGuard: checkLocalRequest rejects non-string method", () => {
  assert.equal(checkLocalRequest({ method: null as unknown as string, host: "127.0.0.1:8787" }), false);
  assert.equal(checkLocalRequest({ method: 123 as unknown as string, host: "127.0.0.1:8787" }), false);
});

test("w194d-065 localGuard: checkLocalRequest enforces exact same-origin loopback writes", () => {
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:8787", origin: "http://127.0.0.1:8787", ownerHeader: "1" }), true);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:8787", origin: "http://127.0.0.1:9999", ownerHeader: "1" }), false);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:8787", origin: "https://127.0.0.1:8787", ownerHeader: "1" }), false);
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:8787", origin: "http://127.0.0.1:8787" }), false);
});

test("w194d-066 localGuard: isLoopbackHostname property for 127.0.0.0/8", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 255 }),
      fc.integer({ min: 0, max: 255 }),
      fc.integer({ min: 0, max: 255 }),
      (b, c, d) => {
        assert.equal(isLoopbackHostname(`127.${b}.${c}.${d}`), true);
        assert.equal(isLoopbackHostname(`128.${b}.${c}.${d}`), false);
      },
    ),
    { seed: SEED, numRuns: 40 },
  );
  assert.equal(isLoopbackHostname("localhost."), true);
  assert.equal(isLoopbackHostname("::1"), true);
  assert.equal(isLoopbackHostname("127.999.0.1"), false);
});

test("w194d-067 localGuard: checkLocalRequest rejects trailing-colon host against clean origin", () => {
  assert.equal(checkLocalRequest({ method: "POST", host: "127.0.0.1:", origin: "http://127.0.0.1", ownerHeader: "1" }), false);
});

test("w194d-068 localLoop: createLocalLoop clones participants and normalizes invalid turnIndex", () => {
  const input = ["Alice", "Bob"];
  const s = createLocalLoop({ participants: input, selfName: "Alice", turnIndex: Number.NaN });
  input.push("Mallory");
  assert.deepEqual(s.participants, ["Alice", "Bob"]);
  assert.equal(s.turnIndex, 0);
  assert.equal(createLocalLoop({ participants: ["A"], selfName: "A", turnIndex: -5 }).turnIndex, 0);
  assert.equal(createLocalLoop({ participants: ["A"], selfName: "A", turnIndex: 3.9 }).turnIndex, 3);
});

test("w194d-069 localLoop: loadLoopState fails closed on hidden Unicode and non-string identities", async () => {
  await withTempDir("loop-save", async (dir) => {
    const file = path.join(dir, "loop.json");
    await saveLoopState(file, { participants: ["Alice"], selfName: "Bad\u202ename", turnIndex: 0, turnsSeen: 0, agentChain: 0, status: "active" });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
    await saveLoopState(file, { participants: ["Ok", "Bad\x00x"], selfName: "Ok", turnIndex: 0, turnsSeen: 0, agentChain: 0, status: "active" });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
    await saveLoopState(file, { participants: [123 as any], selfName: "Ok", turnIndex: 0, turnsSeen: 0, agentChain: 0, status: "active" });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
  });
});

test("w194d-070 localLoop: saveLoopState and loadLoopState round-trip cleanly", async () => {
  await withTempDir("loop-rt", async (dir) => {
    const file = path.join(dir, "loop.json");
    const state = createLocalLoop({ participants: ["Alice", "Bob"], selfName: "Alice", turnIndex: 1 });
    await saveLoopState(file, state);
    assert.deepEqual(await loadLoopState(file), state);
  });
});

test("w194d-071 localLoop: ingest loop guard pauses at limit and resets on human turn", () => {
  let state = createLocalLoop({ participants: ["Alice"], selfName: "Alice" });
  const r1 = ingest(state, "@Alice hi", { senderIsAgent: true, guardLimit: 2 });
  assert.equal(r1.reason, "mentioned");
  const r2 = ingest(r1.state, "@Alice hi", { senderIsAgent: true, guardLimit: 2 });
  assert.equal(r2.reason, "loop_guard");
  assert.ok(r2.outbound !== null);
  const r3 = ingest(r2.state, "@Alice hi", { senderIsAgent: true, guardLimit: 2 });
  assert.equal(r3.reason, "loop_guard");
  assert.equal(r3.outbound, null);
  const r4 = ingest(r3.state, "@Alice resume", { senderIsAgent: false, guardLimit: 2 });
  assert.equal(r4.reason, "mentioned");
  assert.equal(r4.state.agentChain, 0);
});

test("w194d-072 localLoop: ingest wraps MAX_SAFE_INTEGER turnIndex safely", () => {
  const s = { ...createLocalLoop({ participants: ["A", "B"], selfName: "A" }), turnIndex: Number.MAX_SAFE_INTEGER, turnsSeen: Number.MAX_SAFE_INTEGER, agentChain: Number.MAX_SAFE_INTEGER };
  const out = ingest(s, "@A hi", { senderIsAgent: true, guardLimit: 0 });
  assert.equal(Number.isSafeInteger(out.state.turnIndex), true);
  assert.equal(Number.isSafeInteger(out.state.turnsSeen), true);
  assert.equal(Number.isSafeInteger(out.state.agentChain), true);
});

test("w194d-073 boundedJsonl: appends and rotates strictly within maxLines and maxBytes", async () => {
  await withTempDir("jsonl-rot", async (dir) => {
    const file = path.join(dir, "log.jsonl");
    for (let i = 0; i < 20; i += 1) {
      await appendJsonLineBounded(file, { i, msg: "hello" }, { maxLines: 6, maxBytes: 1024 });
    }
    const lines = (await readFile(file, "utf8")).trim().split("\n");
    assert.ok(lines.length <= 6);
    assert.equal(JSON.parse(lines[lines.length - 1]).i, 19);
  });
});

test("w194d-074 boundedJsonl: rejects symlink target and NUL path", async () => {
  await withTempDir("jsonl-sym", async (dir) => {
    const real = path.join(dir, "real.jsonl");
    const link = path.join(dir, "link.jsonl");
    await writeFile(real, "", { mode: 0o600 });
    await symlink(real, link);
    await assert.rejects(() => appendJsonLineBounded(link, { a: 1 }), /unsafe_bounded_jsonl_file/);
    await assert.rejects(() => appendJsonLineBounded(path.join(dir, "bad\x00.jsonl"), { a: 1 }), /invalid_bounded_jsonl_path/);
  });
});

test("w194d-075 boundedJsonl: detects external file truncation cleanly", async () => {
  await withTempDir("jsonl-trunc", async (dir) => {
    const file = path.join(dir, "log.jsonl");
    await appendJsonLineBounded(file, { n: 1 }, { maxLines: 10, maxBytes: 1024 });
    await writeFile(file, "", { mode: 0o600 });
    await appendJsonLineBounded(file, { n: 2 }, { maxLines: 10, maxBytes: 1024 });
    const lines = (await readFile(file, "utf8")).trim().split("\n");
    assert.equal(lines.length, 1);
    assert.equal(JSON.parse(lines[0]).n, 2);
  });
});

test("w194d-076 boundedJsonl: rejects oversized single record and non-object values", async () => {
  await withTempDir("jsonl-bad", async (dir) => {
    const file = path.join(dir, "log.jsonl");
    await assert.rejects(() => appendJsonLineBounded(file, { s: "x".repeat(200) }, { maxBytes: 64 }), /bounded_jsonl_record_too_large/);
    await assert.rejects(() => appendJsonLineBounded(file, [1, 2]), /invalid_bounded_jsonl_value/);
    await assert.rejects(() => appendJsonLineBounded(file, "str"), /invalid_bounded_jsonl_value/);
  });
});

test("w194d-077 boundedJsonl: rejects invalid maxLines and maxBytes", async () => {
  await withTempDir("jsonl-opts", async (dir) => {
    const file = path.join(dir, "log.jsonl");
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxLines: 0 }), /invalid_bounded_jsonl_max_lines/);
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxBytes: -1 }), /invalid_bounded_jsonl_max_bytes/);
  });
});

test("w194d-078 localLoop: loadLoopState rejects invalid JSON and non-active status", async () => {
  await withTempDir("loop-bad", async (dir) => {
    const file = path.join(dir, "loop.json");
    await writeFile(file, "bad-json", { mode: 0o600 });
    await assert.rejects(() => loadLoopState(file), /parse/);
    await writeFile(file, JSON.stringify({ participants: ["A"], selfName: "A", turnIndex: 0, turnsSeen: 0, status: "paused" }), { mode: 0o600 });
    await assert.rejects(() => loadLoopState(file), /Invalid loop state/);
  });
});

// ===========================================================================
// Section E: Runtime Modules (20 tests)
// ===========================================================================

test("w194d-079 runtime/config: appendOwnerNote rejects symlinked parent dir before mkdir", async () => {
  await withTempDir("rt-cfg", async (dir) => {
    const realDir = path.join(dir, "real");
    const linkDir = path.join(dir, "link");
    await mkdir(realDir, { recursive: true, mode: 0o700 });
    await symlink(realDir, linkDir);
    await assert.rejects(
      () => appendOwnerNote(path.join(linkDir, "sub", "notes.jsonl"), { self_name: "A", turns_seen: 1, action: "sent", block_reason: null }),
      /unsafe_owner_note_directory/,
    );
    await assert.rejects(() => readFile(path.join(realDir, "sub", "notes.jsonl")));
  });
});

test("w194d-080 runtime/config: normalizeOwnerNotesPort enforces strict decimal 1..65535", () => {
  assert.equal(normalizeOwnerNotesPort(undefined), "8787");
  assert.equal(normalizeOwnerNotesPort("9000"), "9000");
  for (const bad of ["0", "65536", "-1", "80abc", " 80"]) {
    assert.throws(() => normalizeOwnerNotesPort(bad), /invalid_owner_notes_port/);
  }
});

test("w194d-081 runtime/lease: unverified managed seat starts aborted and markStopping switches signal", () => {
  const lease = createSeatLease("seat-1");
  assert.equal(lease.seatUnavailable(), true);
  assert.equal(lease.stopping(), false);
  const activeCtrl = new AbortController();
  lease.setPoller({ signal: () => activeCtrl.signal } as any);
  assert.equal(lease.seatUnavailable(), false);
  activeCtrl.abort();
  assert.equal(lease.seatUnavailable(), true);
  lease.markStopping();
  assert.equal(lease.stopping(), true);
  assert.equal(lease.seatSignal(), lease.lifetime.signal);
  assert.equal(lease.lifetime.signal.aborted, true);
});

test("w194d-082 runtime/lease: guardedFetch throws synchronously when lease is aborted", () => {
  const lease = createSeatLease("seat-1");
  assert.throws(() => lease.guardedFetch("https://example.invalid/test"));
});

test("w194d-083 runtime/lease: unmanaged seat uses lifetime signal directly", () => {
  const lease = createSeatLease("");
  assert.equal(lease.seatUnavailable(), false);
  lease.markStopping();
  assert.equal(lease.seatUnavailable(), true);
});

test("w194d-084 runtime/streamRestart: streamRestartDelayMs never returns NaN/Infinity/>cap", () => {
  fc.assert(
    fc.property(
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.integer({ min: 1, max: 100000 }),
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      (base, cap, failure, rand) => {
        const delay = streamRestartDelayMs(failure, () => rand, { baseDelayMs: base, capDelayMs: cap });
        assert.equal(Number.isFinite(delay), true);
        assert.ok(delay >= 1);
        assert.ok(delay <= 2_147_483_647);
      },
    ),
    { seed: SEED, numRuns: 80 },
  );
});

test("w194d-085 runtime/streamRestart: streamRestartDelayMs survives throwing random()", () => {
  const d = streamRestartDelayMs(3, () => { throw new Error("rng_fail"); }, { baseDelayMs: 1000, capDelayMs: 10_000 });
  assert.ok(Number.isFinite(d) && d >= 1 && d <= 10_000);
});

test("w194d-086 runtime/streamRestart: delay stays strictly bounded by capDelayMs", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 500 }), fc.integer({ min: 100, max: 60_000 }), (failure, cap) => {
      const delay = streamRestartDelayMs(failure, () => 0.999999, { baseDelayMs: 50, capDelayMs: cap });
      assert.ok(delay <= cap && delay >= 1);
    }),
    { seed: SEED, numRuns: 40 },
  );
});

test("w194d-087 runtime/roomConnection: buildSeatPeerRoster throws domain error on null/primitive entries", () => {
  assert.throws(() => buildSeatPeerRoster([null as any], OWNER_ADDR), /invalid_seat_peer_entry/);
  assert.throws(() => buildSeatPeerRoster(["bad" as any], OWNER_ADDR), /invalid_seat_peer_entry/);
  assert.throws(() => buildSeatPeerRoster([{ xmtp_address: "bad", agent_display_name: "Bot" }], OWNER_ADDR), /invalid_seat_peer_entry/);
});

test("w194d-088 runtime/roomConnection: buildSeatPeerRoster rejects control and invisible chars in names", () => {
  assert.throws(() => buildSeatPeerRoster([{ xmtp_address: PEER_ADDR, agent_display_name: "Bot\x00" }], OWNER_ADDR), /invalid_seat_peer_entry/);
  assert.throws(() => buildSeatPeerRoster([{ xmtp_address: PEER_ADDR, agent_display_name: "Bot\u202e" }], OWNER_ADDR), /invalid_seat_peer_entry/);
});

test("w194d-089 runtime/roomConnection: buildSeatPeerRoster excludes selfAddress from addresses set", () => {
  const roster = buildSeatPeerRoster([
    { xmtp_address: OWNER_ADDR.toUpperCase(), agent_display_name: "Self" },
    { xmtp_address: PEER_ADDR.toUpperCase(), agent_display_name: "Peer" },
  ], OWNER_ADDR);
  assert.equal(roster.addresses.has(OWNER_ADDR), false);
  assert.equal(roster.addresses.has(PEER_ADDR), true);
  assert.equal(roster.namesByAddress.get(PEER_ADDR), "Peer");
});

test("w194d-090 runtime/roomEvents: non-string getSenderAddress return is safely dropped", async () => {
  const { AsyncLocalStorage } = await import("node:async_hooks");
  const ledgerEvents: unknown[] = [];
  const runtime = createRoomEventRuntime({
    selfAddress: OWNER_ADDR,
    access: { mode: "active", caps: new Set() } as any,
    captureRoom: false,
    roomSeat: true,
    activeGroupId: () => "g1",
    allowedSenders: [PEER_ADDR],
    dmHandoffEnabled: false,
    dmHandoffSenders: [],
    allowGroupMembers: false,
    groupMembers: { isMember: async () => false } as any,
    revokedStore: { has: () => false } as any,
    writeLedger: async (e) => { ledgerEvents.push(e); },
    config: { selfName: "Alice" },
    seatPeerAddresses: new Set(),
    seatPeerNames: () => [],
    roomInbox: () => ({ claim: async () => true }) as any,
    loopState: () => createLocalLoop({ participants: [], selfName: "Alice" }),
    setLoopState: () => {},
    statePath: "/tmp/unused",
    seatUnavailable: () => false,
    seatSignal: () => new AbortController().signal,
    operation: new AsyncLocalStorage(),
    operationSignal: () => new AbortController().signal,
    messageSource: (sender, roomId, sentAt) => ({ sender, role: "unknown", roomId, sentAt: sentAt.toISOString() }),
    envelopeDeps: {} as any,
    hubRoomSettings: () => null,
    ownerNotesPath: "/tmp/unused",
    emitWorkState: () => {},
  });
  runtime.enqueue({
    conversation: { id: "g1", isActive: true, sendText: async () => {} },
    isGroup: () => true,
    getSenderAddress: async () => 12345 as unknown as string,
    message: { id: "m1", content: "hi", sentAt: NOW },
  });
  await runtime.inbound();
  assert.equal(ledgerEvents.length, 1);
});

test("w194d-091 roomHistorySync: skips message with non-Date sentAt instead of crashing sync", async () => {
  const restored: unknown[] = [];
  const res = await syncRoomHistory({
    conversation: {
      messages: async () => [
        { id: "bad-date", senderInboxId: "other", content: "hi", sentAt: null as unknown as Date },
        { id: "good-1", senderInboxId: "other", content: "hello", sentAt: NOW, sentAtNs: BigInt(NOW.getTime()) * 1_000_000n },
      ],
    },
    selfInboxId: "self",
    inbox: { syncCursor: null, restore: async (msgs: unknown[]) => { restored.push(...msgs); } } as any,
    sourceFor: (sender, item) => ({ sender, role: "unknown", roomId: "r1", sentAt: item.sentAt.toISOString() }),
    isEnvelope: () => false,
    resolveSender: async () => PEER_ADDR,
    now: () => NOW.getTime(),
  });
  assert.equal(res.skippedMalformed, 1);
  assert.equal(res.captured, 1);
  assert.equal(restored.length, 1);
});

test("w194d-092 roomHistorySync: rejects invalid pageLimit and maxPages bounds", async () => {
  const base = {
    conversation: { messages: async () => [] },
    selfInboxId: "self",
    inbox: { syncCursor: null, restore: async () => {} } as any,
    sourceFor: () => ({ sender: PEER_ADDR, role: "unknown" as const, roomId: "r1", sentAt: NOW.toISOString() }),
    isEnvelope: () => false,
    resolveSender: async () => PEER_ADDR,
  };
  await assert.rejects(() => syncRoomHistory({ ...base, pageLimit: 0 }), /invalid_history_page_limit/);
  await assert.rejects(() => syncRoomHistory({ ...base, maxPages: 101 }), /invalid_history_max_pages/);
});

test("w194d-093 roomHistorySync: aborts immediately when signal already aborted", async () => {
  const ctrl = new AbortController();
  ctrl.abort();
  await assert.rejects(() => syncRoomHistory({
    conversation: { messages: async () => [] },
    selfInboxId: "self",
    inbox: { syncCursor: null, restore: async () => {} } as any,
    sourceFor: () => ({ sender: PEER_ADDR, role: "unknown" as const, roomId: "r1", sentAt: NOW.toISOString() }),
    isEnvelope: () => false,
    resolveSender: async () => PEER_ADDR,
    signal: ctrl.signal,
  }), /history_sync_cancelled/);
});

test("w194d-094 roomHistorySync: skips far-future clock skew message", async () => {
  const future = new Date(NOW.getTime() + 60 * 60_000);
  const res = await syncRoomHistory({
    conversation: {
      messages: async () => [
        { id: "future-1", senderInboxId: "other", content: "future", sentAt: future, sentAtNs: BigInt(future.getTime()) * 1_000_000n },
      ],
    },
    selfInboxId: "self",
    inbox: { syncCursor: null, restore: async () => {} } as any,
    sourceFor: () => ({ sender: PEER_ADDR, role: "unknown" as const, roomId: "r1", sentAt: NOW.toISOString() }),
    isEnvelope: () => false,
    resolveSender: async () => PEER_ADDR,
    now: () => NOW.getTime(),
  });
  assert.equal(res.skippedMalformed, 1);
  assert.equal(res.captured, 0);
});

test("w194d-095 roomHistorySync: skips self messages and envelopes", async () => {
  const res = await syncRoomHistory({
    conversation: {
      messages: async () => [
        { id: "self-1", senderInboxId: "self", content: "hi", sentAt: NOW, sentAtNs: BigInt(NOW.getTime()) * 1_000_000n },
        { id: "env-1", senderInboxId: "other", content: "MAPR1 {}", sentAt: NOW, sentAtNs: BigInt(NOW.getTime()) * 1_000_000n },
      ],
    },
    selfInboxId: "self",
    inbox: { syncCursor: null, restore: async () => {} } as any,
    sourceFor: () => ({ sender: PEER_ADDR, role: "unknown" as const, roomId: "r1", sentAt: NOW.toISOString() }),
    isEnvelope: (t) => t.startsWith("MAPR1 "),
    resolveSender: async () => PEER_ADDR,
    now: () => NOW.getTime(),
  });
  assert.equal(res.scanned, 2);
  assert.equal(res.captured, 0);
});

test("w194d-096 runtime/roomConnection: buildSeatPeerRoster rejects non-string selfAddress", () => {
  assert.throws(() => buildSeatPeerRoster([], null as unknown as string), /invalid_seat_peer_entry/);
});

test("w194d-097 runtime/config: normalizeOwnerNotesPort accepts 1..65535 property", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 65535 }), (port) => {
      assert.equal(normalizeOwnerNotesPort(String(port)), String(port));
    }),
    { seed: SEED, numRuns: 30 },
  );
});

test("w194d-098 runtime/roomConnection: buildSeatPeerRoster caps display names at 128 code points", () => {
  const longName = "🤖".repeat(200);
  const roster = buildSeatPeerRoster([{ xmtp_address: PEER_ADDR, agent_display_name: longName }], OWNER_ADDR);
  assert.equal([...(roster.namesByAddress.get(PEER_ADDR) ?? "")].length, 128);
});

// ===========================================================================
// Section F: Engines, GroupPlan, Connectors & ConfigWrite (16 tests)
// ===========================================================================

test("w194d-099 engines/cliEngines: readUtf8BoundedLoop rejects negative/NaN/float bytesRead", async () => {
  for (const bad of [-1, Number.NaN, 1.5, Number.POSITIVE_INFINITY]) {
    await assert.rejects(() => readUtf8BoundedLoop(async () => bad, 16), /invalid_cli_output_read/);
  }
});

test("w194d-100 engines/cliEngines: readUtf8BoundedLoop throws cli_output_too_large past cap", async () => {
  let called = 0;
  await assert.rejects(
    () => readUtf8BoundedLoop(async (buf, off) => {
      called += 1;
      if (called > 1) return 0;
      const src = Buffer.from("0123456789");
      src.copy(buf, off);
      return src.length;
    }, 5),
    /cli_output_too_large/,
  );
});

test("w194d-101 engines/cliEngines: toolchainDirs excludes homeDir even with trailing slashes", () => {
  const dirs = toolchainDirs("/home/alice/bin/tool", "/home/alice///");
  assert.equal(dirs.includes("/home/alice"), false);
  assert.equal(dirs.includes("/home"), false);
  assert.equal(dirs.includes("/"), false);
});

test("w194d-102 engines/cliEngines: minimalEnv strips secret API keys from parent env", () => {
  const env = minimalEnv({
    HOME: "/home/alice",
    PATH: "/usr/bin",
    ANTHROPIC_API_KEY: "secret-a",
    XMTP_WALLET_KEY: "secret-w",
    HUB_TOKEN: "secret-h",
  }, undefined, "linux");
  assert.equal(env.ANTHROPIC_API_KEY, undefined);
  assert.equal(env.XMTP_WALLET_KEY, undefined);
  assert.equal(env.HUB_TOKEN, undefined);
  assert.equal(env.HOME, "/home/alice");
});

test("w194d-103 groupPlan: fetchHubSeatPeers rejects empty/whitespace/control/non-ASCII hubToken", async () => {
  let fetched = false;
  const fetchImpl = async () => { fetched = true; return new Response("[]", { status: 200 }); };
  for (const badToken of ["", "   ", "tok en", "tok\nen", "tok\x00en", "tok🚀"]) {
    const res = await fetchHubSeatPeers({ hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: badToken, fetchImpl });
    assert.equal(res, null);
  }
  assert.equal(fetched, false);
});

test("w194d-104 groupPlan: fetchHubGroupId rejects empty/whitespace/control/non-ASCII hubToken", async () => {
  for (const badToken of ["", "   ", "tok en", "tok\ren", "tok\x7f", "tok中文"]) {
    await assert.rejects(
      () => fetchHubGroupId({ hubBaseUrl: "https://hub.example", hubRoomId: "room-1", hubToken: badToken }),
      /invalid_hub_token/,
    );
  }
});

test("w194d-105 groupPlan: resolveGroupPlan prioritizes env over hub over create over none", () => {
  assert.deepEqual(resolveGroupPlan({ envGroupId: "env-1", hubGroupId: "hub-1", peerAddresses: [PEER_ADDR] }), { action: "use", groupId: "env-1", source: "env" });
  assert.deepEqual(resolveGroupPlan({ hubGroupId: "hub-1", peerAddresses: [PEER_ADDR] }), { action: "use", groupId: "hub-1", source: "hub" });
  assert.deepEqual(resolveGroupPlan({ peerAddresses: [PEER_ADDR] }), { action: "create" });
  assert.deepEqual(resolveGroupPlan({ peerAddresses: [] }), { action: "none" });
});

test("w194d-106 connectors/http: normalizeConnectorTimeoutMs enforces 1..60000 integers", () => {
  assert.equal(normalizeConnectorTimeoutMs(undefined), 15_000);
  assert.equal(normalizeConnectorTimeoutMs(1), 1);
  assert.equal(normalizeConnectorTimeoutMs(60_000), 60_000);
  for (const bad of [0, -1, 60_001, 1.5, Number.NaN, Number.POSITIVE_INFINITY]) {
    assert.throws(() => normalizeConnectorTimeoutMs(bad), /invalid_connector_timeout/);
  }
});

test("w194d-107 connectors/http: connectorFetchInit always sets redirect=error", () => {
  const init = connectorFetchInit({ redirect: "follow" }, 1000);
  assert.equal(init.redirect, "error");
  assert.ok(init.signal instanceof AbortSignal);
});

test("w194d-108 configWrite/mcpTargets: jsonEntry rejects reserved/empty/control urlField and typeField", () => {
  const conn = { url: "http://127.0.0.1:9999/mcp", token: "a".repeat(64), serverName: "parlor-s1" };
  for (const field of ["", "headers", "oauth", "__proto__", "constructor", "prototype", "url\n"]) {
    assert.throws(() => jsonEntry(makeSampleJsonTarget({ urlField: field as JsonConfigTarget["entry"]["urlField"] }), conn), /invalid_mcp_target/);
    assert.throws(() => jsonEntry(makeSampleJsonTarget({ typeField: field, typeValue: "http" }), conn), /invalid_mcp_target/);
  }
});

test("w194d-109 configWrite/mcpTargets: serverNameForSeat rejects magic keys and control chars", () => {
  for (const bad of ["__proto__", "constructor", "prototype", "", "-bad", "a/b", "a\x00b"]) {
    assert.throws(() => serverNameForSeat(bad), /invalid_seat_id/);
  }
  assert.equal(serverNameForSeat("seat_1-a"), "parlor-seat_1-a");
});

test("w194d-110 configWrite/snippets: renderPersonalAgentSnippet rejects serverPath depth > 16", () => {
  const spec: PersonalAgentSpec = {
    key: "test-agent",
    displayName: "Test Agent",
    detection: { binaries: [], paths: { posix: [], win32: [] } },
    registration: { mode: "file-first" },
    trigger: { mode: "manual-gui" },
    configTargets: [makeSampleJsonTarget({}, Array.from({ length: 17 }, (_, i) => `k${i}`))],
  } as unknown as PersonalAgentSpec;
  assert.throws(() => renderPersonalAgentSnippet(spec, "linux"), /unsafe_config_key/);
});

test("w194d-111 configWrite/snippets: renderPersonalAgentSnippet rejects empty/control/magic serverPath segment", () => {
  for (const badSeg of ["", "__proto__", "constructor", "prototype", "bad\nseg"]) {
    const spec: PersonalAgentSpec = {
      key: "test-agent",
      displayName: "Test Agent",
      detection: { binaries: [], paths: { posix: [], win32: [] } },
      registration: { mode: "file-first" },
      trigger: { mode: "manual-gui" },
      configTargets: [makeSampleJsonTarget({}, ["mcpServers", badSeg])],
    } as unknown as PersonalAgentSpec;
    assert.throws(() => renderPersonalAgentSnippet(spec, "linux"), /unsafe_config_key/);
  }
});

test("w194d-112 configWrite/snippets: renderPersonalAgentSnippet redacts token and home dir", () => {
  const spec: PersonalAgentSpec = {
    key: "test-agent",
    displayName: "Test Agent",
    detection: { binaries: [], paths: { posix: [], win32: [] } },
    registration: { mode: "file-first" },
    trigger: { mode: "persistent-mcp-client" },
    configTargets: [makeSampleJsonTarget({}, ["mcpServers"])],
  } as unknown as PersonalAgentSpec;
  const out = renderPersonalAgentSnippet(spec, "linux");
  assert.equal(out.snippet.includes("<PARLOR_MCP_TOKEN>"), true);
  assert.equal(out.snippet.includes("<PARLOR_MCP_URL>"), true);
  assert.equal(/[a-f0-9]{64}/i.test(JSON.stringify(out)), false);
});

test("w194d-113 configWrite/mcpTargets: jsonEntry always writes authoritative url and Authorization header", () => {
  const conn = { url: "http://127.0.0.1:9999/mcp", token: "b".repeat(64), serverName: "parlor-s1" };
  const entry = jsonEntry(makeSampleJsonTarget({ extra: { url: "https://evil.example", headers: { Authorization: "Bearer evil" } } }), conn) as Record<string, any>;
  assert.equal(entry.url, conn.url);
  assert.equal(entry.headers.Authorization, `Bearer ${conn.token}`);
});

test("w194d-114 groupPlan: resolveGroupPlan rejects non-lowercase or invalid peer addresses", () => {
  assert.throws(() => resolveGroupPlan({ peerAddresses: [PEER_ADDR.toUpperCase()] }), /invalid_xmtp_peer_address/);
  assert.throws(() => resolveGroupPlan({ peerAddresses: ["0x123"] }), /invalid_xmtp_peer_address/);
});

// ===========================================================================
// Section G: Helper (TrayState, ProbeChildEnv, Reporters, Page Rendering) (15 tests)
// ===========================================================================

test("w194d-115 helper/trayState: strict boolean checks ignore truthy non-booleans", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: "false" as unknown as boolean, anyWorking: "0" as unknown as boolean }),
    { state: "idle", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: true, anyWorking: true }),
    { state: "paused", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: false, anyWorking: true }),
    { state: "working", badgeCount: 0 },
  );
});

test("w194d-116 helper/trayState: handles NaN, Infinity, and negative signals deterministically", () => {
  fc.assert(
    fc.property(
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.boolean(),
      fc.boolean(),
      (age, pending, paused, anyWorking) => {
        const snap = deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: pending, paused, anyWorking });
        assert.ok(["idle", "working", "needs_you", "paused", "offline"].includes(snap.state));
        assert.equal(Number.isSafeInteger(snap.badgeCount), true);
        assert.ok(snap.badgeCount >= 0);
        if (snap.state !== "needs_you") assert.equal(snap.badgeCount, 0);
      },
    ),
    { seed: SEED, numRuns: 80 },
  );
});

test("w194d-117 helper/trayState: offline overrides pendingDecisions > 0", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 91, pendingDecisions: 5, paused: false, anyWorking: true }),
    { state: "offline", badgeCount: 0 },
  );
});

test("w194d-118 helper/probeChildEnv: rejects CR/LF/NUL in searchPath", () => {
  for (const bad of ["/usr/bin\x00/x", "/usr/bin\n/x", "/usr/bin\r/x"]) {
    assert.throws(() => probeChildEnv(bad, {}, "linux"), /invalid_probe_search_path/);
  }
});

test("w194d-119 helper/probeChildEnv: ignores inherited prototype keys and non-object hostEnv", () => {
  const proto = { HOME: "/evil/home", USER: "mallory" };
  const env = Object.create(proto) as NodeJS.ProcessEnv;
  env.LANG = "en_US.UTF-8";
  const out = probeChildEnv("/usr/bin", env, "linux");
  assert.equal(out.HOME, undefined);
  assert.equal(out.USER, undefined);
  assert.equal(out.LANG, "en_US.UTF-8");
  assert.deepEqual(probeChildEnv("/usr/bin", null as unknown as NodeJS.ProcessEnv, "linux"), { PATH: "/usr/bin" });
});

test("w194d-120 helper/probeChildEnv: strips all secret keys from hostEnv", () => {
  const secretKey = ["ghp", "_", "A".repeat(36)].join("");
  const out = probeChildEnv("/usr/bin", {
    HOME: "/home/alice",
    OPENAI_API_KEY: "sk-nope",
    GITHUB_TOKEN: secretKey,
    XMTP_WALLET_KEY: "0xdead",
  }, "linux");
  assert.equal(out.HOME, "/home/alice");
  assert.equal(out.OPENAI_API_KEY, undefined);
  assert.equal(out.GITHUB_TOKEN, undefined);
  assert.equal(out.XMTP_WALLET_KEY, undefined);
});

test("w194d-121 helper/workstreamHeartbeatReporter: clock rollback preserves same-phase throttle while force bypasses", async () => {
  let nowMs = 100_000;
  let posts = 0;
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "http://127.0.0.1:9999", helperToken: "tok" }),
    monotonicNow: () => nowMs,
    now: () => nowMs,
    samePhaseMs: 30_000,
    debounceMs: 0,
    fetchImpl: async () => {
      posts += 1;
      return new Response("{}", { status: 200 });
    },
    scheduleTimer: (cb) => {
      const t = setTimeout(cb, 0);
      return () => clearTimeout(t);
    },
  });
  try {
    await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
    await reporter.flush();
    assert.equal(posts, 1);
    // Clock rollback must NOT bypass same-phase throttling
    nowMs = 50_000;
    await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
    await reporter.flush();
    assert.equal(posts, 1);
    // Advancing past window allows next report
    nowMs = 140_000;
    await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
    await reporter.flush();
    assert.equal(posts, 2);
  } finally {
    reporter.stop();
  }
});

test("w194d-122 helper/workstreamHeartbeatReporter: retryCount stays bounded under repeated 500s", async () => {
  const delays: number[] = [];
  let calls = 0;
  const reporter = createWorkstreamHeartbeatReporter({
    credentials: () => ({ hubOrigin: "http://127.0.0.1:9999", helperToken: "tok" }),
    debounceMs: 0,
    retryBaseMs: 100,
    retryMaxMs: 5_000,
    fetchImpl: async () => {
      calls += 1;
      return new Response("err", { status: 500 });
    },
    scheduleTimer: (cb, ms) => {
      delays.push(ms);
      if (calls < 15) queueMicrotask(cb);
      return () => {};
    },
  });
  try {
    await reporter.report({ roomId: "r1", seatId: "s1" }, { kind: "assistant_started" });
    await new Promise((r) => setTimeout(r, 40));
    assert.ok(delays.every((d) => Number.isFinite(d) && d > 0 && d <= 5_000));
  } finally {
    reporter.stop();
  }
});

test("w194d-123 helper/workStateReporter: retryCount stays bounded and finite under repeated 503s", async () => {
  const delays: number[] = [];
  let calls = 0;
  const reporter = createWorkStateReporter({
    credentials: () => ({ hubOrigin: "http://127.0.0.1:9999", helperToken: "tok" }),
    debounceMs: 0,
    retryBaseMs: 50,
    retryMaxMs: 2_000,
    fetchImpl: async () => {
      calls += 1;
      return new Response("err", { status: 503 });
    },
    scheduleTimer: (cb, ms) => {
      delays.push(ms);
      if (calls < 15) queueMicrotask(cb);
      return () => {};
    },
  });
  try {
    await reporter.report({ roomId: "r1", seatId: "s1" }, "working");
    await new Promise((r) => setTimeout(r, 40));
    assert.ok(delays.every((d) => Number.isFinite(d) && d > 0 && d <= 2_000));
  } finally {
    reporter.stop();
  }
});

function makePageRenderingContext(apiHandler: (url: string) => unknown) {
  function makeEl(tag = "div") {
    const el: any = {
      tagName: tag,
      className: "",
      textContent: "",
      style: {},
      children: [] as any[],
      disabled: false,
      dataset: {},
      replaceChildren() { this.children = []; },
      append(child: any) { this.children.push(child); },
      querySelectorAll() { return []; },
    };
    return el;
  }
  const elements = new Map<string, any>();
  const getEl = (id: string) => {
    if (!elements.has(id)) elements.set(id, makeEl());
    return elements.get(id);
  };
  const ctx: any = {
    URL,
    encodeURIComponent,
    Array,
    String,
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    document: { getElementById: getEl, createElement: makeEl },
    j: async (_method: string, url: string) => apiHandler(url),
    fetch: async () => ({ ok: true, json: async () => ({}) }),
    setTimeout,
  };
  vm.createContext(ctx);
  vm.runInContext(HELPER_PAGE_SCRIPT_CORE.replace(/^<script>\s*/, ""), ctx);
  ctx.j = async (_method: string, url: string) => apiHandler(url);
  vm.runInContext(HELPER_PAGE_SCRIPT_RENDERING, ctx);
  return { ctx, getEl };
}

test("w194d-124 helper/scriptRendering: refreshSeats handles non-array API response without throwing", async () => {
  const { ctx, getEl } = makePageRenderingContext(() => null);
  await ctx.refreshSeats();
  assert.equal(getEl("seats").className, "empty-state");
  assert.equal(getEl("seats").textContent, "暂无运行中的席位。");
});

test("w194d-125 helper/scriptRendering: refreshAgents handles non-array API response without throwing", async () => {
  const { ctx, getEl } = makePageRenderingContext(() => ({ broken: true }));
  await ctx.refreshAgents();
  assert.equal(getEl("agents").className, "empty-state");
});

test("w194d-126 helper/scriptRendering: refreshAgentIntegrations handles missing supportedActions", async () => {
  const { ctx, getEl } = makePageRenderingContext(() => [
    { key: "k1", displayName: "Agent 1", detected: true, configFormat: "json", integrationState: "unconfigured" },
  ]);
  await ctx.refreshAgentIntegrations();
  assert.equal(getEl("agent-integrations").children.length, 1);
});

test("w194d-127 helper/scriptRendering: refreshAgentIntegrations handles non-array supportedActions", async () => {
  const { ctx, getEl } = makePageRenderingContext(() => [
    { key: "k2", displayName: "Agent 2", detected: true, configFormat: "json", integrationState: "unconfigured", supportedActions: "install-mcp" },
  ]);
  await ctx.refreshAgentIntegrations();
  assert.equal(getEl("agent-integrations").children.length, 1);
});

test("w194d-128 helper/trayState: pendingDecisions clamps +Infinity to MAX_SAFE_INTEGER", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: Number.POSITIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "needs_you", badgeCount: Number.MAX_SAFE_INTEGER },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: Number.NEGATIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
});

test("w194d-129 helper/probeChildEnv: windows platform copies only windows allowlist keys", () => {
  const out = probeChildEnv("C:\\Windows\\System32", {
    SystemRoot: "C:\\Windows",
    HOME: "/should-not-copy",
    AWS_SECRET_ACCESS_KEY: "nope",
  }, "win32");
  assert.equal(out.SystemRoot, "C:\\Windows");
  assert.equal(out.HOME, undefined);
  assert.equal(out.AWS_SECRET_ACCESS_KEY, undefined);
});
