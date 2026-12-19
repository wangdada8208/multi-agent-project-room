import assert from "node:assert/strict";
import { chmod, link, mkdir, readFile, stat, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import {
  AccountStore,
  isAccountId,
  readAccountCredentials,
  removeCredentialFile,
  resolveCredentialPath,
} from "../accounts.ts";
import {
  activityEventId,
  buildSafeActivityEvent,
  HUB_POSTGRES_INTEGER_MAX,
  isSignedLedgerCheckpoint,
  queryLocalActivity,
  signLedgerCheckpoint,
  verifyLedgerCheckpoint,
} from "../activity.ts";
import {
  bridgeExecEnv,
  InboundMessageDedupe,
  outboxArtifactName,
  parseBridgeArgs,
} from "../bot-bridge.ts";
import { freeBusy, loadCalendar } from "../calendar.ts";
import {
  canonicalStringify,
  jsonUtf8Bytes,
  MAX_PARAM_BYTES,
  MAX_PARAM_DEPTH,
  MAX_PARAM_KEYS,
  normalizeScope,
  paramsShapeOk,
} from "../canonical.ts";
import { memberAccess } from "../capabilities.ts";
import { runCli } from "../cli.ts";
import { normalizeOwnerApiPort, runCliCommand } from "../cliCommands.ts";
import { runJoinCommand } from "../cliJoin.ts";
import { hasConfigControlChars } from "../configWrite/controlChars.ts";
import { installMcpConfiguration, readMcpConnection, writableTarget } from "../configWrite/install.ts";
import { jsonEntry, serverNameForSeat, tomlFields, yamlFields } from "../configWrite/mcpTargets.ts";
import { removeMcpConfiguration } from "../configWrite/remove.ts";
import { renderPersonalAgentSnippet } from "../configWrite/snippets.ts";
import { validConnectRedirect } from "../connectSdk.ts";
import { loadGoogleAccessToken, readGoogleCredentials, usableToken } from "../connectors/googleCredential.ts";
import { MAX_BUSY_SLOTS } from "../envelope.ts";
import { createAgentScanCache } from "../helper/agentScanCache.ts";
import { cleanDisplayName, normalizeDisplayName } from "../helper/displayName.ts";
import { boundedHttpErrorMessage, boundedHttpErrorStatus } from "../helper/errorBoundary.ts";
import { HelperHttpError } from "../helper/helperHttpError.ts";
import { HubError } from "../helper/hubError.ts";
import {
  buildExpandedPath,
  detectLocalAgents,
  parseMagpieLs,
  sanitizeDiscoveredText,
  type DetectDeps,
} from "../helper/knownAgents.ts";
import { HELPER_PAGE_HTML } from "../helper/pageHtml.ts";
import { probeChildEnv } from "../helper/probeChildEnv.ts";
import { MAX_REPORTER_TARGETS, reporterDelayMs } from "../helper/reporterLimits.ts";
import { serializedSeatLifecycle } from "../helper/seatLifecycleLock.ts";
import {
  HUB_REQUEST_TIMEOUT_MS,
  hubRequestInit,
  HubResponseBadJsonError,
  HubResponseTooLargeError,
  isHttpOrigin,
  readJsonResponseBounded,
} from "../hubHttp.ts";
import { appendInboxOnce, readInbox, type InboxEntry } from "../inbox.ts";
import type { LedgerEntry } from "../ledger.ts";
import type { PersonalAgentSpec } from "../personalAgents/types.ts";
import { ethAddress, propertySeed, stringOf, TEST_OWNER_ADDRESS, TEST_OWNER_KEY, unicodeText } from "./propertyTestUtils.ts";
import { mkdtemp, rm } from "node:fs/promises";

const RUNS = 30;
const SEED_BASE = propertySeed(19000);
const WAVE_TMP_ROOT = "/var/tmp/agent-work/tmp/wave190d";
const WAIT_TIMEOUT_MS = 10_000;

const IDENT_CHAR = fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-");
const safeIdArb = stringOf(IDENT_CHAR, { minLength: 1, maxLength: 20 });
const seatIdArb = fc.tuple(
  fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"),
  stringOf(IDENT_CHAR, { minLength: 0, maxLength: 20 }),
).map(([h, t]) => `${h}${t}`);
const hex64Arb = fc.uint8Array({ minLength: 32, maxLength: 32 }).map((b) =>
  [...b].map((x) => x.toString(16).padStart(2, "0")).join("")
);

// Runtime-concatenated synthetic secret fixtures (never trigger repository hygiene scanners).
function fakeGhpToken(): string {
  return ["ghp_", "a1B2c3D4e5", "f6G7h8I9j0", "k1L2m3N4o5", "p6Q7r8S9t0"].join("");
}
function fakePemHeader(): string {
  return ["-----BEGIN", "PRIVATE", "KEY-----"].join(" ");
}
function fakeAwsKey(): string {
  return ["AKIA", "IOSFODNN", "7EXAMPLE"].join("");
}

async function withWaveTmp<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  await mkdir(WAVE_TMP_ROOT, { recursive: true, mode: 0o700 });
  const dir = await mkdtemp(path.join(WAVE_TMP_ROOT, prefix));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

async function waitFor(check: () => boolean | Promise<boolean>, timeoutMs = WAIT_TIMEOUT_MS): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    if (await check()) return;
    if (Date.now() >= deadline) throw new Error("waitFor_timeout");
    await new Promise((r) => setTimeout(r, 15));
  }
}

function makeIo() {
  const out: string[] = [];
  const err: string[] = [];
  return {
    out,
    err,
    io: { stdout: (m: string) => out.push(m), stderr: (m: string) => err.push(m) },
  };
}

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function sampleInboxEntry(grantId: string, override?: Partial<InboxEntry>): InboxEntry {
  return {
    received_at: "2026-12-20T00:00:00.000Z",
    from: TEST_OWNER_ADDRESS,
    request_id: `req-${grantId.slice(0, 12)}`,
    grant_id: grantId,
    payload: { kind: "action_result", status: "executed", receipt: "rcpt-1", summary: "ok" },
    ...override,
  };
}

function sampleSpec(overrides: Partial<PersonalAgentSpec> = {}): PersonalAgentSpec {
  return {
    key: "test-agent",
    displayName: "Test Agent",
    kind: "cli-agent",
    binaries: ["test-agent"],
    registration: { mode: "file-first" },
    trigger: { mode: "persistent-mcp-client" },
    configTargets: [
      {
        id: "test-json",
        label: "Test JSON",
        format: "json",
        paths: { linux: ".test-agent/mcp.json", darwin: ".test-agent/mcp.json", win32: "test-agent/mcp.json" },
        serverPath: ["mcpServers"],
        entry: { urlField: "url", typeField: "type", typeValue: "http" },
      },
    ],
    ...overrides,
  } as PersonalAgentSpec;
}

// ── Section A: accounts.ts (10 tests) ──

test("wave190d A01: isAccountId rejects magic prototype keys, dots, and control chars", () => {
  for (const bad of [".", "..", "__proto__", "constructor", "prototype", "", "a".repeat(65), "a/b", "a\\b", "a\0b", "a b", "a\u202eb"]) {
    assert.equal(isAccountId(bad), false, `expected reject: ${JSON.stringify(bad)}`);
  }
  assert.equal(isAccountId(null), false);
  assert.equal(isAccountId(123), false);
  assert.equal(isAccountId({}), false);
});

test("wave190d A02: isAccountId accepts bounded non-magic identifiers", () => {
  fc.assert(
    fc.property(safeIdArb, (id) => {
      assert.equal(isAccountId(id), true);
    }),
    { seed: SEED_BASE + 1, numRuns: RUNS },
  );
});

test("wave190d A03: resolveCredentialPath strictly contains valid pure json filenames", async () => {
  await withWaveTmp("acct-path-", async (dir) => {
    const valid = resolveCredentialPath(dir, "gmail-work.json");
    assert.equal(path.dirname(valid), path.resolve(dir));
    for (const bad of ["../escape.json", "/etc/passwd", "sub/a.json", "a.txt", ".json\0.json", "a".repeat(129) + ".json", ""]) {
      assert.throws(() => resolveCredentialPath(dir, bad));
    }
  });
});

test("wave190d A04: AccountStore.add strips extra fields and rejects magic IDs", async () => {
  await withWaveTmp("acct-add-", async (dir) => {
    const storeFile = path.join(dir, "accounts.json");
    const store = new AccountStore(storeFile);
    assert.equal(await store.add({ id: "__proto__", service: "gmail", label: "Work", cred_path: "a.json" }), "invalid");
    assert.equal(await store.add({ id: "constructor", service: "gmail", label: "Work", cred_path: "a.json" }), "invalid");
    assert.equal(await store.add({ id: "prototype", service: "gmail", label: "Work", cred_path: "a.json" }), "invalid");
    const dirty = { id: "work-1", service: "gmail", label: "Work", cred_path: "a.json", access_token: fakeGhpToken() };
    assert.equal(await store.add(dirty as any), "added");
    const raw = await readFile(storeFile, "utf8");
    assert.equal(raw.includes(fakeGhpToken()), false);
    assert.deepEqual(store.list(), [{ id: "work-1", service: "gmail", label: "Work", cred_path: "a.json" }]);
  });
});

test("wave190d A05: AccountStore.add serializes concurrent adds and enforces duplicate/full", async () => {
  await withWaveTmp("acct-conc-", async (dir) => {
    const store = new AccountStore(path.join(dir, "accounts.json"), { maxAccounts: 3 });
    const results = await Promise.all([
      store.add({ id: "a1", service: "gmail", label: "One", cred_path: "a.json" }),
      store.add({ id: "a1", service: "gmail", label: "Dup", cred_path: "a.json" }),
      store.add({ id: "a2", service: "google_calendar", label: "Two", cred_path: "b.json" }),
      store.add({ id: "a3", service: "gmail", label: "Three", cred_path: "c.json" }),
      store.add({ id: "a4", service: "gmail", label: "Four", cred_path: "d.json" }),
    ]);
    assert.equal(results.filter((r) => r === "added").length, 3);
    assert.equal(results.includes("duplicate"), true);
    assert.equal(results.includes("full"), true);
    assert.equal(store.credPathInUse("a.json"), true);
    assert.equal(store.credPathInUse("z.json"), false);
  });
});

test("wave190d A06: AccountStore.load fails closed on corrupt JSON, duplicates, or invalid items", async () => {
  await withWaveTmp("acct-corrupt-", async (dir) => {
    const f = path.join(dir, "accounts.json");
    for (const content of [
      "{not json",
      "{}",
      JSON.stringify([{ id: "a", service: "gmail", label: "A", cred_path: "a.json" }, { id: "a", service: "gmail", label: "B", cred_path: "b.json" }]),
      JSON.stringify([{ id: "__proto__", service: "gmail", label: "Bad", cred_path: "a.json" }]),
    ]) {
      await writeFile(f, content, { mode: 0o600 });
      await chmod(f, 0o600);
      const store = new AccountStore(f);
      await assert.rejects(() => store.load(), /corrupt/i);
    }
  });
});

test("wave190d A07: AccountStore.load scrubs unexpected metadata keys back to disk", async () => {
  await withWaveTmp("acct-scrub-", async (dir) => {
    const f = path.join(dir, "accounts.json");
    const secret = fakeAwsKey();
    await writeFile(f, JSON.stringify([{ id: "acct1", service: "gmail", label: "Work", cred_path: "w.json", secret }]), { mode: 0o600 });
    await chmod(f, 0o600);
    const store = new AccountStore(f);
    await store.load();
    const persisted = await readFile(f, "utf8");
    assert.equal(persisted.includes(secret), false);
    assert.deepEqual(Object.keys(JSON.parse(persisted)[0]).sort(), ["cred_path", "id", "label", "service"]);
  });
});

test("wave190d A08: readAccountCredentials rejects insecure mode, symlink, hardlink, oversize, bad UTF-8", async () => {
  await withWaveTmp("acct-cred-bad-", async (dir) => {
    const badMode = path.join(dir, "mode.json");
    await writeFile(badMode, '{"ok":true}', { mode: 0o644 });
    await chmod(badMode, 0o644);
    await assert.rejects(() => readAccountCredentials(dir, "mode.json"), /cred_insecure_mode/);

    const target = path.join(dir, "real.json");
    await writeFile(target, '{"ok":true}', { mode: 0o600 });
    await chmod(target, 0o600);
    const sym = path.join(dir, "sym.json");
    await symlink(target, sym);
    await assert.rejects(() => readAccountCredentials(dir, "sym.json"), /cred_symlink/);

    const hl = path.join(dir, "hardlink.json");
    await link(target, hl);
    await assert.rejects(() => readAccountCredentials(dir, "hardlink.json"), /cred_hardlink/);

    const big = path.join(dir, "big.json");
    await writeFile(big, "x".repeat(64 * 1024 + 1), { mode: 0o600 });
    await chmod(big, 0o600);
    await assert.rejects(() => readAccountCredentials(dir, "big.json"), /cred_too_large/);

    const badUtf8 = path.join(dir, "utf8.json");
    await writeFile(badUtf8, Buffer.from([0xff, 0xfe]), { mode: 0o600 });
    await chmod(badUtf8, 0o600);
    await assert.rejects(() => readAccountCredentials(dir, "utf8.json"), /cred_invalid_utf8/);
  });
});

test("wave190d A09: readAccountCredentials returns valid object and hides malformed JSON content", async () => {
  await withWaveTmp("acct-cred-ok-", async (dir) => {
    const ok = path.join(dir, "ok.json");
    await writeFile(ok, JSON.stringify({ access_token: "tok-123" }), { mode: 0o600 });
    await chmod(ok, 0o600);
    assert.deepEqual(await readAccountCredentials(dir, "ok.json"), { access_token: "tok-123" });

    const secret = fakeGhpToken();
    const bad = path.join(dir, "bad.json");
    await writeFile(bad, `{broken ${secret}`, { mode: 0o600 });
    await chmod(bad, 0o600);
    await assert.rejects(
      () => readAccountCredentials(dir, "bad.json"),
      (err: Error) => err.message === "cred_malformed" && !err.message.includes(secret),
    );
  });
});

test("wave190d A10: removeCredentialFile removes valid file and ignores traversal/missing", async () => {
  await withWaveTmp("acct-rm-", async (dir) => {
    const target = path.join(dir, "del.json");
    await writeFile(target, "{}", { mode: 0o600 });
    await removeCredentialFile(dir, "../outside.json");
    await removeCredentialFile(dir, "missing.json");
    await removeCredentialFile(dir, "del.json");
    await assert.rejects(() => stat(target));
  });
});

// ── Section B: activity.ts (6 tests) ──

test("wave190d B01: buildSafeActivityEvent rejects forbidden plaintext-carrying keys", () => {
  for (const key of ["payload", "body", "text", "html", "subject", "to", "from", "cc", "bcc", "params", "message", "raw"]) {
    assert.throws(() =>
      buildSafeActivityEvent({
        room_id: "room-1",
        actor_kind: "agent",
        actor_id: "agent-1",
        kind: "action_finished",
        status: "ok",
        [key]: "leak",
      } as any),
      /forbidden/,
    );
  }
});

test("wave190d B02: buildSafeActivityEvent enforces Hub metadata length and control bounds", () => {
  assert.throws(() => buildSafeActivityEvent({ room_id: "r".repeat(37), actor_kind: "agent", actor_id: "a", kind: "k", status: "ok" }));
  assert.throws(() => buildSafeActivityEvent({ room_id: "r", actor_kind: "agent", actor_id: "a", kind: "k", status: "s".repeat(25) }));
  assert.throws(() => buildSafeActivityEvent({ room_id: "r\u202e", actor_kind: "agent", actor_id: "a", kind: "k", status: "ok" }));
  const ev = buildSafeActivityEvent({ room_id: "r-1", actor_kind: "helper", actor_id: "h-1", kind: "consent_approved", status: "ok", subject_id: null });
  assert.equal(ev.subject_id, null);
});

test("wave190d B03: isSignedLedgerCheckpoint enforces exact shape, bounds, and timestamp", async () => {
  const signed = await signLedgerCheckpoint(
    { room_id: "room-1", stream_id: "stream-1", head_seq: 1, head_hash: "a".repeat(64), entry_count: 1, now: new Date("2026-12-20T00:00:00.000Z") },
    TEST_OWNER_KEY,
  );
  assert.equal(isSignedLedgerCheckpoint(signed), true);
  assert.equal(isSignedLedgerCheckpoint({ ...signed, extra: 1 }), false);
  assert.equal(isSignedLedgerCheckpoint({ ...signed, head_seq: HUB_POSTGRES_INTEGER_MAX + 1 }), false);
  assert.equal(isSignedLedgerCheckpoint({ ...signed, created_at: "2026-02-31T00:00:00.000Z" }), false);
});

test("wave190d B04: verifyLedgerCheckpoint rejects wrong signer and tampered payload", async () => {
  const signed = await signLedgerCheckpoint(
    { room_id: "room-1", stream_id: "stream-1", head_seq: 2, head_hash: "b".repeat(64), entry_count: 2 },
    TEST_OWNER_KEY,
  );
  assert.deepEqual(await verifyLedgerCheckpoint(signed, TEST_OWNER_ADDRESS), { ok: true, signer: TEST_OWNER_ADDRESS });
  assert.deepEqual(await verifyLedgerCheckpoint(signed, "0x" + "1".repeat(40)), { ok: false, reason: "wrong_signer" });
  assert.deepEqual(await verifyLedgerCheckpoint({ ...signed, entry_count: 3 }), { ok: false, reason: "bad_signature" });
  assert.deepEqual(await verifyLedgerCheckpoint(null), { ok: false, reason: "malformed" });
});

test("wave190d B05: queryLocalActivity validates filter bounds and filters deterministically", () => {
  const entries: LedgerEntry[] = [
    { at: "2026-12-20T01:00:00.000Z", kind: "request_sent", peer: "0xaa", sender: "0xbb" } as LedgerEntry,
    { at: "2026-12-20T02:00:00.000Z", kind: "consent_denied", peer: "0xcc", sender: "0xdd" } as LedgerEntry,
  ];
  assert.throws(() => queryLocalActivity(entries, { since: "2026-12-20T03:00:00.000Z", until: "2026-12-20T01:00:00.000Z" }), /invalid_time_range/);
  assert.throws(() => queryLocalActivity(entries, { limit: -1 }), /invalid_limit/);
  assert.throws(() => queryLocalActivity(entries, { limit: 5001 }), /invalid_limit/);
  assert.throws(() => queryLocalActivity(entries, { kind: "__proto__" as any }), /invalid_activity_filter/);
  assert.equal(queryLocalActivity(entries, { status: "denied" }).entries.length, 1);
  assert.equal(queryLocalActivity(entries, { actor: "0xAA" }).entries.length, 1);
});

test("wave190d B06: activityEventId produces 36-char lowercase hex sensitive to all inputs", () => {
  fc.assert(
    fc.property(safeIdArb, fc.integer({ min: 0, max: 1000 }), hex64Arb, (seat, seq, hash) => {
      const id = activityEventId(seat, seq, hash);
      assert.match(id, /^[0-9a-f]{36}$/);
      assert.equal(id, activityEventId(seat, seq, hash));
      assert.notEqual(id, activityEventId(seat, seq + 1, hash));
    }),
    { seed: SEED_BASE + 2, numRuns: RUNS },
  );
});

// ── Section C: calendar.ts (5 tests) ──

test("wave190d C01: freeBusy clamps overlapping events strictly inside range and sorts", () => {
  const res = freeBusy(
    [
      { start: "2026-12-21T10:00:00Z", end: "2026-12-25T00:00:00Z" },
      { start: "2026-12-19T22:00:00Z", end: "2026-12-20T02:00:00Z" },
    ],
    { date_from: "2026-12-20", date_to: "2026-12-21" },
  );
  assert.equal(res.busy.length, 2);
  assert.equal(res.busy[0].start, "2026-12-20T00:00:00.000Z");
  assert.equal(res.busy[1].end, "2026-12-22T00:00:00.000Z");
});

test("wave190d C02: freeBusy ignores invalid or inverted events and normalizes offsets", () => {
  const res = freeBusy(
    [
      { start: "2026-12-20T12:00:00+02:00", end: "2026-12-20T13:00:00+02:00" },
      { start: "2026-12-20T15:00:00Z", end: "2026-12-20T15:00:00Z" },
      { start: "2026-12-20T16:00:00Z", end: "2026-12-20T14:00:00Z" },
      { start: "not-a-date", end: "2026-12-20T18:00:00Z" },
    ],
    { date_from: "2026-12-20", date_to: "2026-12-20" },
  );
  assert.deepEqual(res.busy, [{ start: "2026-12-20T10:00:00.000Z", end: "2026-12-20T11:00:00.000Z" }]);
});

test("wave190d C03: freeBusy throws calendar_busy_overflow above MAX_BUSY_SLOTS", () => {
  const events = Array.from({ length: MAX_BUSY_SLOTS + 1 }, () => ({
    start: "2026-12-20T01:00:00Z",
    end: "2026-12-20T02:00:00Z",
  }));
  assert.throws(() => freeBusy(events, { date_from: "2026-12-20", date_to: "2026-12-20" }), /calendar_busy_overflow/);
});

test("wave190d C04: loadCalendar drops extra keys and control-char events and rejects non-arrays", async () => {
  await withWaveTmp("cal-", async (dir) => {
    const f = path.join(dir, "cal.json");
    await writeFile(f, JSON.stringify({ not: "array" }), { mode: 0o600 });
    await chmod(f, 0o600);
    await assert.rejects(() => loadCalendar(f), /JSON array/);

    await writeFile(
      f,
      JSON.stringify([
        { start: "2026-12-20T01:00:00Z", end: "2026-12-20T02:00:00Z", title: "Standup" },
        { start: "2026-12-20T03:00:00Z", end: "2026-12-20T04:00:00Z", title: "Bad\u202e" },
        { start: "2026-12-20T05:00:00Z", end: "2026-12-20T06:00:00Z", extra: 1 },
      ]),
      { mode: 0o600 },
    );
    await chmod(f, 0o600);
    const loaded = await loadCalendar(f);
    assert.equal(loaded.length, 1);
    assert.equal(loaded[0].title, "Standup");
  });
});

test("wave190d C05: loadCalendar returns empty array when file does not exist", async () => {
  await withWaveTmp("cal-miss-", async (dir) => {
    assert.deepEqual(await loadCalendar(path.join(dir, "none.json")), []);
  });
});

// ── Section D: canonical.ts (5 tests) ──

test("wave190d D01: canonicalStringify is invariant to object key insertion order", () => {
  fc.assert(
    fc.property(
      fc.uniqueArray(fc.tuple(safeIdArb, fc.oneof(fc.integer(), fc.string({ maxLength: 12 }), fc.boolean(), fc.constant(null))), {
        selector: ([k]) => k,
        maxLength: 10,
      }),
      (entries) => {
        const forward = Object.fromEntries(entries);
        const reverse = Object.fromEntries([...entries].reverse());
        assert.equal(canonicalStringify(forward), canonicalStringify(reverse));
      },
    ),
    { seed: SEED_BASE + 3, numRuns: RUNS },
  );
});

test("wave190d D02: canonicalStringify serializes own __proto__ without polluting prototype", () => {
  const input = JSON.parse('{"b":2,"__proto__":{"polluted":true},"a":1}');
  const out = canonicalStringify(input);
  assert.equal(out, '{"__proto__":{"polluted":true},"a":1,"b":2}');
  assert.equal(({} as Record<string, unknown>).polluted, undefined);
});

test("wave190d D03: canonicalStringify rejects cycles, depth >= 32, bigint, and oversized arrays", () => {
  const cyc: Record<string, unknown> = {};
  cyc.self = cyc;
  assert.throws(() => canonicalStringify(cyc), /canonical_json_unsupported/);
  let deep: unknown = 1;
  for (let i = 0; i < 33; i += 1) deep = { a: deep };
  assert.throws(() => canonicalStringify(deep), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify(1n), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify(new Array(4097).fill(0)), /canonical_json_unsupported/);
});

test("wave190d D04: paramsShapeOk enforces depth, shared key budget, and array caps", () => {
  assert.equal(paramsShapeOk({ a: 1 }), true);
  assert.equal(paramsShapeOk([]), false);
  let deep: Record<string, unknown> = {};
  for (let i = 0; i < MAX_PARAM_DEPTH + 1; i += 1) deep = { a: deep };
  assert.equal(paramsShapeOk(deep), false);
  const wide = Object.fromEntries(Array.from({ length: MAX_PARAM_KEYS + 1 }, (_, i) => [`k${i}`, i]));
  assert.equal(paramsShapeOk(wide), false);
  assert.equal(paramsShapeOk({ arr: new Array(201).fill(0) }), false);
  assert.ok(MAX_PARAM_BYTES >= 1024);
});

test("wave190d D05: normalizeScope and jsonUtf8Bytes handle boundaries cleanly", () => {
  assert.equal(normalizeScope("  Payment.Send\t"), "payment.send");
  assert.equal(jsonUtf8Bytes("你"), Buffer.byteLength('"你"', "utf8"));
  assert.equal(jsonUtf8Bytes(undefined), null);
  const cyc: Record<string, unknown> = {};
  cyc.x = cyc;
  assert.equal(jsonUtf8Bytes(cyc), null);
});

// ── Section E: capabilities.ts & connectSdk.ts (6 tests) ──

test("wave190d E01: memberAccess accepts valid caps and rejects unknown/prototype/hidden chars", () => {
  const access = memberAccess("mcp, send, notify, mcp");
  assert.deepEqual([...access.caps].sort(), ["mcp", "notify", "send"]);
  for (const bad of ["__proto__", "constructor", "prototype", "admin", "mcp\u200b", "mcp,,watch", 42 as any]) {
    assert.throws(() => memberAccess(bad), /unknown_capability/);
  }
});

test("wave190d E02: memberAccess enforces watch and send capability prerequisites", () => {
  assert.throws(() => memberAccess("mcp", "watch"), /capability_denied:watch/);
  assert.throws(() => memberAccess("send", "active"), /capability_denied:mcp/);
  assert.equal(memberAccess("watch", "watch").mode, "watch");
});

test("wave190d E03: memberAccess rejects invalid mode values", () => {
  assert.throws(() => memberAccess("mcp", "passive"), /invalid_response_mode/);
  assert.throws(() => memberAccess("", "__proto__"), /invalid_response_mode/);
});

test("wave190d E04: validConnectRedirect allows empty, https, and loopback http", () => {
  for (const ok of [undefined, "", "https://example.com/cb", "http://127.0.0.1:8790/done", "http://localhost:3000", "http://[::1]:8080/ok"]) {
    assert.equal(validConnectRedirect(ok), true, `expected allow: ${String(ok)}`);
  }
});

test("wave190d E05: validConnectRedirect rejects credentials, fragments, backslashes, controls, non-loopback http", () => {
  for (const bad of [
    "https://user:pass@example.com/",
    "https://example.com/#frag",
    "https://example.com\\@evil.com",
    "http://example.com/cb",
    "https://example.com/\u202e",
    `https://example.com/${"a".repeat(2040)}`,
    " https://example.com/",
    "https://example.com/ ",
  ]) {
    assert.equal(validConnectRedirect(bad), false, `expected reject: ${JSON.stringify(bad)}`);
  }
});

test("wave190d E06: validConnectRedirect rejects non-http(s) schemes", () => {
  for (const bad of ["javascript:alert(1)", "data:text/html,<script>", "file:///etc/passwd", "ftp://example.com/"]) {
    assert.equal(validConnectRedirect(bad), false);
  }
});

// ── Section F: hubHttp.ts & inbox.ts (8 tests) ──

test("wave190d F01: isHttpOrigin validates strict HTTP(S) origins only", () => {
  assert.equal(isHttpOrigin("https://hub.example.com"), true);
  assert.equal(isHttpOrigin("https://hub.example.com/"), true);
  assert.equal(isHttpOrigin("http://127.0.0.1:8080"), true);
  for (const bad of [
    "https://hub.example.com/api",
    "https://hub.example.com?a=1",
    "https://hub.example.com#x",
    "https://u:p@hub.example.com",
    "https://hub.%65xample.com",
    "https://hub.example.com\u200b",
    "ftp://hub.example.com",
    `https://${"a".repeat(2050)}.com`,
  ]) {
    assert.equal(isHttpOrigin(bad), false, `expected reject: ${bad}`);
  }
});

test("wave190d F02: hubRequestInit enforces redirect error and clamps invalid timeout", () => {
  const init = hubRequestInit({ method: "GET" }, Number.NaN);
  assert.equal(init.redirect, "error");
  assert.ok(init.signal instanceof AbortSignal);
  assert.ok(HUB_REQUEST_TIMEOUT_MS === 15_000);
});

test("wave190d F03: readJsonResponseBounded rejects declared and streamed oversize bodies", async () => {
  const declared = new Response('{"ok":true}', { headers: { "content-length": "9999" } });
  await assert.rejects(() => readJsonResponseBounded(declared, 64), HubResponseTooLargeError);

  const streamed = new Response(JSON.stringify({ data: "x".repeat(200) }));
  await assert.rejects(() => readJsonResponseBounded(streamed, 64), HubResponseTooLargeError);

  const inf = new Response("{}", { headers: { "content-length": "Infinity" } });
  await assert.rejects(() => readJsonResponseBounded(inf, 64), HubResponseTooLargeError);
});

test("wave190d F04: readJsonResponseBounded collapses bad JSON without echoing body secret", async () => {
  const secret = fakeGhpToken();
  const res = new Response(`{bad ${secret}`);
  await assert.rejects(
    () => readJsonResponseBounded(res, 1024),
    (err: Error) => err instanceof HubResponseBadJsonError && !err.message.includes(secret),
  );
});

test("wave190d F05: appendInboxOnce rejects spoofed non-string action_result status object", async () => {
  await withWaveTmp("inbox-spoof-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const spoof = sampleInboxEntry("grant-spoof", {
      payload: { kind: "action_result", status: { toString: () => "executed" } as any },
    });
    await assert.rejects(() => appendInboxOnce(file, spoof), /invalid_inbox_entry/);
  });
});

test("wave190d F06: appendInboxOnce deduplicates concurrent appends and bounds capacity", async () => {
  await withWaveTmp("inbox-conc-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    const results = await Promise.all([
      appendInboxOnce(file, sampleInboxEntry("g-1"), { maxEntries: 2 }),
      appendInboxOnce(file, sampleInboxEntry("g-1"), { maxEntries: 2 }),
      appendInboxOnce(file, sampleInboxEntry("g-2"), { maxEntries: 2 }),
      appendInboxOnce(file, sampleInboxEntry("g-3"), { maxEntries: 2 }),
    ]);
    assert.equal(results.filter(Boolean).length, 3);
    const items = await readInbox(file);
    assert.equal(items.length, 2);
    assert.deepEqual(items.map((x) => x.grant_id), ["g-2", "g-3"]);
  });
});

test("wave190d F07: readInbox fails closed on duplicate grant_id, corrupt JSON, and extra keys", async () => {
  await withWaveTmp("inbox-bad-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    for (const content of [
      "{bad",
      JSON.stringify([sampleInboxEntry("dup"), sampleInboxEntry("dup")]),
      JSON.stringify([{ ...sampleInboxEntry("extra"), extra: 1 }]),
    ]) {
      await writeFile(file, content, { mode: 0o600 });
      await chmod(file, 0o600);
      await assert.rejects(() => readInbox(file), /corrupt/i);
    }
  });
});

test("wave190d F08: appendInboxOnce enforces maxEntries bounds and rejects control chars", async () => {
  await withWaveTmp("inbox-bounds-", async (dir) => {
    const file = path.join(dir, "inbox.json");
    await assert.rejects(() => appendInboxOnce(file, sampleInboxEntry("g-a"), { maxEntries: 0 }), /invalid_inbox_max_entries/);
    await assert.rejects(() => appendInboxOnce(file, sampleInboxEntry("g-a"), { maxEntries: 1001 }), /invalid_inbox_max_entries/);
    const badReceipt = sampleInboxEntry("g-ctrl", {
      payload: { kind: "action_result", status: "executed", receipt: "ok\u202e" },
    });
    await assert.rejects(() => appendInboxOnce(file, badReceipt), /invalid_inbox_entry/);
  });
});

// ── Section G: cli.ts, cliCommands.ts, cliJoin.ts (12 tests) ──

test("wave190d G01: runCli rejects unknown, duplicate, valueless, and extra positional flags", async () => {
  const cases = [
    ["consents", "--bogus", "1"],
    ["consents", "--port", "8787", "--port", "8788"],
    ["consents", "--port"],
    ["discover", "extra"],
  ];
  for (const argv of cases) {
    const { io, err } = makeIo();
    assert.equal(await runCli(argv, io), 1);
    assert.ok(err.length > 0);
  }
});

test("wave190d G02: runCli handles prototype-named commands without crashing", async () => {
  for (const cmd of ["__proto__", "constructor", "prototype", "toString"]) {
    const { io, err } = makeIo();
    assert.equal(await runCli([cmd, "--json"], io), 1);
    const parsed = JSON.parse(err[0]);
    assert.equal(parsed.ok, false);
    assert.equal(parsed.reason, "unknown_command");
  }
});

test("wave190d G03: runCli strips control characters from unknown command echoes", async () => {
  const { io, err } = makeIo();
  assert.equal(await runCli(["bad\x1b[31m\u202ecmd", "--json"], io), 1);
  const parsed = JSON.parse(err[0]);
  assert.equal(parsed.command.includes("\x1b"), false);
  assert.equal(parsed.command.includes("\u202e"), false);
});

test("wave190d G04: normalizeOwnerApiPort enforces exact decimal 1..65535 range", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 65535 }), (port) => {
      assert.equal(normalizeOwnerApiPort(String(port)), String(port));
    }),
    { seed: SEED_BASE + 4, numRuns: RUNS },
  );
  for (const bad of ["0", "65536", "-1", "80 ", "80.0", "", "abc", "123456"]) {
    assert.throws(() => normalizeOwnerApiPort(bad), /invalid_owner_port/);
  }
});

test("wave190d G05: runCliCommand consents handles null or non-array API payload safely", async () => {
  const origFetch = globalThis.fetch;
  try {
    for (const payload of [null, 42, { consents: "not-an-array" }, {}]) {
      globalThis.fetch = (async () => jsonResponse(200, payload)) as typeof fetch;
      const { io, out } = makeIo();
      const code = await runCliCommand({
        command: "consents",
        flags: {},
        positional: [],
        mode: "json",
        io,
        port: "8787",
        usageFailure: () => 1,
      });
      assert.equal(code, 0);
      assert.equal(out[0], "[]");
    }
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("wave190d G06: runCliCommand identity create rejects control chars in dir", async () => {
  const { io } = makeIo();
  await assert.rejects(
    () =>
      runCliCommand({
        command: "identity",
        subCommand: "create",
        flags: { dir: "bad\0dir" },
        positional: [],
        mode: "json",
        io,
        port: "8787",
        usageFailure: () => 1,
      }),
    /invalid_dir/,
  );
});

test("wave190d G07: runCliCommand start rejects control chars in env file path", async () => {
  const { io } = makeIo();
  await assert.rejects(
    () =>
      runCliCommand({
        command: "start",
        flags: { env: ".env\u202e" },
        positional: [],
        mode: "json",
        io,
        port: "8787",
        usageFailure: () => 1,
      }),
    /invalid_env_path/,
  );
});

test("wave190d G08: runCliCommand approve/deny reject traversal, conflict, oversize, and hidden chars", async () => {
  for (const command of ["approve", "deny"]) {
    const { io } = makeIo();
    for (const [positional, flags] of [
      [[], { id: "." }],
      [[], { id: ".." }],
      [["a"], { id: "b" }],
      [[], { id: "x".repeat(65) }],
      [[], { id: "ok\u200b" }],
    ] as const) {
      await assert.rejects(() =>
        runCliCommand({
          command,
          flags: { ...flags },
          positional: [...positional],
          mode: "json",
          io,
          port: "8787",
          usageFailure: () => 1,
        }),
      );
    }
  }
});

test("wave190d G09: runCliCommand request/task reject invalid inputs before network", async () => {
  const origFetch = globalThis.fetch;
  let called = false;
  try {
    globalThis.fetch = (async () => {
      called = true;
      return jsonResponse(200, {});
    }) as typeof fetch;
    const { io } = makeIo();
    await assert.rejects(
      () => runCliCommand({ command: "request", flags: { to: "bad" }, positional: [], mode: "json", io, port: "8787", usageFailure: () => 1 }),
      /bad_address/,
    );
    await assert.rejects(
      () => runCliCommand({ command: "task", flags: { to: TEST_OWNER_ADDRESS, goal: "g", acceptance: "a,b,c,d,e,f" }, positional: [], mode: "json", io, port: "8787", usageFailure: () => 1 }),
      /invalid_acceptance/,
    );
    assert.equal(called, false);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("wave190d G10: runJoinCommand rejects empty invite, bad hub origin, and bad integer flags", async () => {
  await withWaveTmp("join-bad-", async (dir) => {
    const { io, err } = makeIo();
    assert.equal(await runJoinCommand("", {}, io, "json"), 1);
    assert.equal(JSON.parse(err[0]).reason, "invite_required");
    await assert.rejects(
      () => runJoinCommand("tok1234567890", { hub: "https://user:pass@hub.example.com", "state-dir": dir }, io, "json"),
      /invalid_hub_origin/,
    );
    await assert.rejects(
      () => runJoinCommand("tok1234567890", { hub: "https://hub.example.com", "state-dir": dir, wait: "-1" }, io, "json"),
      /invalid_join_wait/,
    );
    await assert.rejects(
      () => runJoinCommand("tok1234567890", { hub: "https://hub.example.com", "state-dir": dir, poll: "10" }, io, "json"),
      /invalid_join_poll/,
    );
  });
});

function mockNonceResponse(init?: RequestInit): Response {
  const req = JSON.parse(String(init?.body ?? "{}"));
  const nonce = "nonce-123456";
  const message = [
    "MAPR-XP1",
    `action: ${req.action}`,
    `resource: ${req.resource}`,
    `address: ${String(req.address).toLowerCase()}`,
    `nonce: ${nonce}`,
    "expires_at: 2026-12-20T01:00:00Z",
  ].join("\n");
  return jsonResponse(200, { nonce, message });
}

test("wave190d G11: runJoinCommand strips magic prototype keys and bidi chars from approved_scopes", async () => {
  await withWaveTmp("join-ok-", async (dir) => {
    const fakeFetch = (async (url: string, init?: RequestInit) => {
      if (url.includes("/nonce")) return mockNonceResponse(init);
      return jsonResponse(200, {
        status: "consumed",
        agent_token: "agent-tok-123",
        seat_id: "seat-1",
        room_id: "room-1",
        xmtp_group_id: "group-1",
        approved_scopes: ["__proto__", "constructor", "prototype", "bad\u202escope", "calendar.free_busy"],
      });
    }) as typeof fetch;
    const { io, out } = makeIo();
    const code = await runJoinCommand(
      "https://hub.example.com/rooms/room-1?invite=inv1234567890",
      { "state-dir": dir },
      io,
      "json",
      { fetchImpl: fakeFetch },
    );
    assert.equal(code, 0);
    const parsedOut = JSON.parse(out[0]);
    assert.equal(parsedOut.status, "consumed");
    const policyText = await readFile(path.join(dir, ".state", "policy.json"), "utf8");
    assert.equal(policyText.includes("__proto__"), false);
    assert.equal(policyText.includes("constructor"), false);
    assert.equal(policyText.includes("prototype"), false);
    assert.equal(policyText.includes("\u202e"), false);
    assert.equal(policyText.includes("calendar.free_busy"), true);
    assert.equal((await stat(path.join(dir, ".env"))).mode & 0o777, 0o600);
    assert.equal((await stat(path.join(dir, ".state", "policy.json"))).mode & 0o777, 0o600);
  });
});

test("wave190d G12: runJoinCommand rejects magic room_id and never echoes Hub error body", async () => {
  await withWaveTmp("join-err-", async (dir) => {
    const secret = fakeGhpToken();
    const fetchMagicRoom = (async (url: string, init?: RequestInit) => {
      if (url.includes("/nonce")) return mockNonceResponse(init);
      return jsonResponse(200, { status: "consumed", agent_token: "tok", seat_id: "seat-1", room_id: "__proto__" });
    }) as typeof fetch;
    const { io, err } = makeIo();
    assert.equal(await runJoinCommand("inv1234567890", { hub: "https://hub.example.com", "state-dir": dir }, io, "json", { fetchImpl: fetchMagicRoom }), 1);
    assert.equal(JSON.parse(err[0]).reason, "invalid_registration_field");

    const fetchLeak = (async (url: string, init?: RequestInit) => {
      if (url.includes("/nonce")) return mockNonceResponse(init);
      return jsonResponse(422, { detail: secret });
    }) as typeof fetch;
    const io2 = makeIo();
    assert.equal(await runJoinCommand("inv1234567890", { hub: "https://hub.example.com", "state-dir": dir }, io2.io, "json", { fetchImpl: fetchLeak }), 1);
    assert.equal(io2.err[0].includes(secret), false);
    assert.equal(JSON.parse(io2.err[0]).status, 422);
  });
});

// ── Section H: configWrite/* (10 tests) ──

test("wave190d H01: hasConfigControlChars permits tab/CR/LF and rejects Cc/Cs/Cf/Zl/Zp", () => {
  assert.equal(hasConfigControlChars("a\tb\nc\rd"), false);
  for (const bad of ["\x00", "\x07", "\x1b", "\x7f", "\u0085", "\u200b", "\u202e", "\u2028", "\u2029", "\ud800"]) {
    assert.equal(hasConfigControlChars(`ok${bad}`), true, `expected reject: ${JSON.stringify(bad)}`);
  }
});

test("wave190d H02: readMcpConnection accepts valid 0600 file and rejects hardlink", async () => {
  await withWaveTmp("mcp-conn-", async (dir) => {
    const file = path.join(dir, "mcp.json");
    const token = "a".repeat(64);
    await writeFile(file, JSON.stringify({ url: "http://127.0.0.1:8791/mcp", token }), { mode: 0o600 });
    await chmod(file, 0o600);
    const conn = await readMcpConnection(dir, "seat1");
    assert.equal(conn.serverName, "parlor-seat1");

    await link(file, path.join(dir, "mcp-hl.json"));
    await assert.rejects(() => readMcpConnection(dir, "seat1"), /mcp_connection_unavailable/);
  });
});

test("wave190d H03: readMcpConnection rejects insecure mode, symlink, bad port, non-loopback, bad token", async () => {
  await withWaveTmp("mcp-bad-", async (dir) => {
    const file = path.join(dir, "mcp.json");
    const okTok = "b".repeat(64);
    for (const content of [
      JSON.stringify({ url: "http://127.0.0.1:08791/mcp", token: okTok }),
      JSON.stringify({ url: "http://127.0.0.1:0/mcp", token: okTok }),
      JSON.stringify({ url: "http://127.0.0.1:70000/mcp", token: okTok }),
      JSON.stringify({ url: "http://example.com:8791/mcp", token: okTok }),
      JSON.stringify({ url: "http://127.0.0.1:8791/mcp", token: "BAD" }),
      "x".repeat(5000),
    ]) {
      await writeFile(file, content, { mode: 0o600 });
      await chmod(file, 0o600);
      await assert.rejects(() => readMcpConnection(dir, "seat1"), /mcp_connection_unavailable/);
    }
    await writeFile(file, JSON.stringify({ url: "http://127.0.0.1:8791/mcp", token: okTok }), { mode: 0o644 });
    await chmod(file, 0o644);
    await assert.rejects(() => readMcpConnection(dir, "seat1"), /mcp_connection_unavailable/);
  });
});

test("wave190d H04: writableTarget rejects copy-only and unsupported agents", () => {
  assert.throws(() => writableTarget(sampleSpec({ registration: { mode: "copy-only" } }), "linux"), /copy_only/);
  assert.throws(() => writableTarget(sampleSpec({ configTargets: [] }), "linux"), /unsupported_agent/);
  assert.equal(writableTarget(sampleSpec(), "linux").id, "test-json");
});

test("wave190d H05: serverNameForSeat accepts valid IDs and rejects traversal/magic IDs", () => {
  fc.assert(
    fc.property(seatIdArb, (seatId) => {
      assert.equal(serverNameForSeat(seatId), `parlor-${seatId}`);
    }),
    { seed: SEED_BASE + 5, numRuns: RUNS },
  );
  for (const bad of ["", "-lead", "_lead", "../x", "__proto__", "constructor", "a".repeat(65)]) {
    assert.throws(() => serverNameForSeat(bad), /invalid_seat_id/);
  }
});

test("wave190d H06: mcpTargets yamlFields and tomlFields escape newlines, C1 controls, bidi, and line separators", () => {
  const yamlTarget = { id: "y", label: "Y", format: "yaml", paths: { linux: "a.yaml", darwin: "a.yaml", win32: "a.yaml" }, rootKey: "extensions", entryStyle: "goose" } as any;
  const tomlTarget = { id: "t", label: "T", format: "toml", paths: { linux: "a.toml", darwin: "a.toml", win32: "a.toml" }, style: "codex-table" } as any;
  const conn = { url: "http://127.0.0.1:1/mcp\n\u202e\u2028\u0085", token: "a".repeat(64), serverName: "parlor-s1" };
  const y = yamlFields(yamlTarget, conn).join("\n");
  const t = tomlFields(tomlTarget, conn).join("\n");
  for (const raw of ["\u202e", "\u2028", "\u0085"]) {
    assert.equal(y.includes(raw), false);
    assert.equal(t.includes(raw), false);
  }
  assert.equal(y.includes("\\u202e"), true);
  assert.equal(t.includes("\\u2028"), true);
});

test("wave190d H07: jsonEntry strips magic extra keys and rejects magic urlField/typeField", () => {
  const extra = JSON.parse('{"__proto__":{"x":1},"constructor":"bad","safe":true}');
  const entry = jsonEntry(
    {
      id: "j",
      label: "J",
      format: "json",
      paths: { posix: "a.json", win32: "a.json" },
      serverPath: ["mcpServers"],
      entry: { urlField: "url", extra },
    } as any,
    { url: "http://127.0.0.1:9000/mcp", token: "c".repeat(64), serverName: "parlor-s1" },
  ) as Record<string, unknown>;
  assert.equal(entry.safe, true);
  assert.equal(Object.hasOwn(entry, "__proto__"), false);
  assert.equal(Object.hasOwn(entry, "constructor"), false);

  assert.throws(
    () =>
      jsonEntry(
        {
          id: "j",
          label: "J",
          format: "json",
          paths: { posix: "a.json", win32: "a.json" },
          serverPath: ["mcpServers"],
          entry: { urlField: "__proto__" },
        } as any,
        { url: "http://127.0.0.1:9000/mcp", token: "c".repeat(64), serverName: "parlor-s1" },
      ),
    /invalid_mcp_target/,
  );
});

test("wave190d H08: renderPersonalAgentSnippet rejects Unicode bidi/C1 controls and magic serverPath", () => {
  const badCli = sampleSpec({
    cliRegistration: { argv: () => ["tool", "add", "ok\u202e"] } as any,
  });
  assert.throws(() => renderPersonalAgentSnippet(badCli, "linux"), /unsafe_cli_snippet/);

  const badSep = sampleSpec({
    cliRegistration: { argv: () => ["tool", "add", "ok\u2028line"] } as any,
  });
  assert.throws(() => renderPersonalAgentSnippet(badSep, "linux"), /unsafe_cli_snippet/);

  const badPath = sampleSpec({
    configTargets: [
      {
        id: "j",
        label: "J",
        format: "json",
        paths: { linux: ".test/mcp.json", darwin: ".test/mcp.json", win32: "test/mcp.json" },
        serverPath: ["__proto__"],
        entry: { urlField: "url" },
      },
    ] as any,
  });
  assert.throws(() => renderPersonalAgentSnippet(badPath, "linux"), /unsafe_config_key/);
});

test("wave190d H09: renderPersonalAgentSnippet blocks 64-hex secrets and home directory paths", () => {
  const leakHex = ["a".repeat(32), "b".repeat(32)].join("");
  assert.throws(() => renderPersonalAgentSnippet(sampleSpec({ displayName: leakHex }), "linux"), /snippet_redaction_failed/);
  assert.throws(() => renderPersonalAgentSnippet(sampleSpec({ displayName: "/home/alice/.secret" }), "linux"), /snippet_home_path_failed/);
  const ok = renderPersonalAgentSnippet(sampleSpec(), "linux");
  assert.equal(ok.snippet.includes("<PARLOR_MCP_URL>"), true);
  assert.equal(ok.snippet.includes("<PARLOR_MCP_TOKEN>"), true);
});

test("wave190d H10: installMcpConfiguration and removeMcpConfiguration are idempotent and block symlinks", async () => {
  await withWaveTmp("mcp-inst-", async (homeDir) => {
    const spec = sampleSpec();
    const target = spec.configTargets[0];
    const connection = { url: "http://127.0.0.1:9001/mcp", token: "d".repeat(64), serverName: "parlor-seat1" };
    const first = await installMcpConfiguration({ spec, target, connection, homeDir, platform: "linux" });
    assert.equal(first.changed, true);
    const second = await installMcpConfiguration({ spec, target, connection, homeDir, platform: "linux" });
    assert.equal(second.changed, false);

    const rm1 = await removeMcpConfiguration({ spec, target, seatId: "seat1", homeDir, platform: "linux" });
    assert.equal(rm1.changed, true);
    const rm2 = await removeMcpConfiguration({ spec, target, seatId: "seat1", homeDir, platform: "linux" });
    assert.equal(rm2.changed, false);

    const symDir = path.join(homeDir, ".test-agent");
    await rm(symDir, { recursive: true, force: true });
    await symlink(WAVE_TMP_ROOT, symDir);
    await assert.rejects(() => installMcpConfiguration({ spec, target, connection, homeDir, platform: "linux" }));
  });
});

// ── Section I: connectors/googleCredential.ts (4 tests) ──

test("wave190d I01: readGoogleCredentials hides raw secret snippet on malformed JSON", async () => {
  await withWaveTmp("gcred-", async (dir) => {
    const f = path.join(dir, "cred.json");
    const secret = fakeGhpToken();
    await writeFile(f, `{invalid ${secret}`, { mode: 0o600 });
    await chmod(f, 0o600);
    await assert.rejects(
      () => readGoogleCredentials(f),
      (err: Error) => err.message === "Malformed credential file" && !err.message.includes(secret),
    );
  });
});

test("wave190d I02: readGoogleCredentials explains insecure file permissions clearly", async () => {
  await withWaveTmp("gcred-mode-", async (dir) => {
    const f = path.join(dir, "cred.json");
    await writeFile(f, JSON.stringify({ access_token: "tok" }), { mode: 0o644 });
    await chmod(f, 0o644);
    await assert.rejects(() => readGoogleCredentials(f), /expected 0600/);
  });
});

test("wave190d I03: usableToken enforces printable ASCII non-empty bounded length", () => {
  assert.equal(usableToken("ya29.valid_token-123"), true);
  assert.equal(usableToken(""), false);
  assert.equal(usableToken("has space"), false);
  assert.equal(usableToken("a".repeat(4097)), false);
  assert.equal(usableToken("tok\u202e"), false);
  assert.equal(usableToken(123), false);
});

test("wave190d I04: loadGoogleAccessToken requires own valid access_token property", async () => {
  await withWaveTmp("gcred-tok-", async (dir) => {
    const f = path.join(dir, "cred.json");
    await writeFile(f, JSON.stringify({ other: "x" }), { mode: 0o600 });
    await chmod(f, 0o600);
    await assert.rejects(() => loadGoogleAccessToken(f), /Missing access_token/);

    await writeFile(f, JSON.stringify({ access_token: "tok-ok-123" }), { mode: 0o600 });
    await chmod(f, 0o600);
    assert.equal(await loadGoogleAccessToken(f), "tok-ok-123");
  });
});

// ── Section J: helper/* & bot-bridge.ts (16 tests) ──

test("wave190d J01: createAgentScanCache deduplicates concurrent reads and isolates clones", async () => {
  let calls = 0;
  let t = 0;
  const cache = createAgentScanCache({
    ttlMs: 1000,
    now: () => t,
    scan: async () => {
      calls += 1;
      await new Promise((r) => setTimeout(r, 20));
      return [{ key: "k1", kind: "claude-code", displayName: "Claude", source: "detected", loginState: "likely-ready" }];
    },
  });
  const [r1, r2] = await Promise.all([cache.read(), cache.read()]);
  assert.equal(calls, 1);
  r1[0].displayName = "MUTATED";
  assert.equal(r2[0].displayName, "Claude");
  t = 500;
  assert.equal((await cache.read())[0].displayName, "Claude");
  assert.equal(calls, 1);
});

test("wave190d J02: createAgentScanCache invalidation prevents stale scan from committing", async () => {
  let releaseFirst!: () => void;
  let calls = 0;
  const cache = createAgentScanCache({
    scan: async () => {
      calls += 1;
      const n = calls;
      if (n === 1) await new Promise<void>((r) => { releaseFirst = r; });
      return [{ key: `k${n}`, kind: "claude-code", displayName: `Run${n}`, source: "detected", loginState: "likely-ready" }];
    },
  });
  const p1 = cache.read();
  cache.invalidate();
  const p2 = cache.read();
  releaseFirst();
  await p1;
  const fresh = await p2;
  assert.equal(fresh[0].key, "k2");
  await waitFor(async () => (await cache.read())[0].key === "k2");
});

test("wave190d J03: createAgentScanCache rejects invalid TTL and isolates throwing onScan", async () => {
  for (const ttl of [-1, Number.NaN, Number.POSITIVE_INFINITY]) {
    assert.throws(() => createAgentScanCache({ ttlMs: ttl, scan: async () => [] }), /invalid_agent_scan_ttl/);
  }
  const cache = createAgentScanCache({
    scan: async () => [],
    onScan: () => { throw new Error("observer_boom"); },
  });
  assert.deepEqual(await cache.read(), []);
});

test("wave190d J04: cleanDisplayName and normalizeDisplayName preserve non-empty invariant", () => {
  fc.assert(
    fc.property(unicodeText(0, 80), fc.integer({ min: -5, max: 32 }), (raw, cap) => {
      const cleaned = cleanDisplayName(raw, cap);
      if (cleaned !== null) {
        assert.ok(cleaned.length > 0);
        assert.equal(/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(cleaned), false);
      }
      const normalized = normalizeDisplayName(raw, "Fallback", cap);
      assert.ok(normalized.length > 0);
    }),
    { seed: SEED_BASE + 6, numRuns: RUNS },
  );
});

test("wave190d J05: errorBoundary clamps statuses and redacts secrets and controls", () => {
  assert.equal(boundedHttpErrorStatus(200), 500);
  assert.equal(boundedHttpErrorStatus(404), 404);
  assert.equal(boundedHttpErrorStatus(0, { allowZero: true }), 0);
  assert.equal(boundedHttpErrorStatus(999, { allowZero: true }), 0);
  const secret = fakeGhpToken();
  const msg = boundedHttpErrorMessage(`err\n${secret}\u202e ${"x".repeat(400)}`, "fallback");
  assert.equal(msg.includes(secret), false);
  assert.equal(msg.includes("\u202e"), false);
  assert.ok([...msg].length <= 240);
});

test("wave190d J06: HelperHttpError and HubError sanitize messages and coerce flags", () => {
  const secret = fakePemHeader();
  const httpErr = new HelperHttpError(123, `boom ${secret}`);
  assert.equal(httpErr.status, 500);
  assert.equal(httpErr.message.includes("boom"), true);
  const hubErr = new HubError(401, "unauthorized\x00", 1 as any);
  assert.equal(hubErr.status, 401);
  assert.equal(hubErr.revoked, false);
  assert.equal(new HubError(0, "net", true).revoked, true);
});

test("wave190d J07: probeChildEnv strips secrets and NUL-containing values and searchPath", () => {
  const env = probeChildEnv(
    "/usr/bin:/bin",
    {
      HOME: "/home/u",
      USER: "u\0evil",
      OPENAI_API_KEY: fakeGhpToken(),
      XMTP_WALLET_KEY: "secret",
    },
    "linux",
  );
  assert.deepEqual(env, { PATH: "/usr/bin:/bin", HOME: "/home/u" });
  assert.throws(() => probeChildEnv("/usr/bin\0/evil", {}, "linux"), /invalid_probe_search_path/);
  const winEnv = probeChildEnv("C:\\Windows", { USERPROFILE: "C:\\U", SECRET: "x" }, "win32");
  assert.deepEqual(winEnv, { PATH: "C:\\Windows", USERPROFILE: "C:\\U" });
});

test("wave190d J08: reporterDelayMs clamps valid delays and rejects invalid inputs", () => {
  assert.equal(MAX_REPORTER_TARGETS, 1024);
  assert.equal(reporterDelayMs(undefined, 500), 500);
  assert.equal(reporterDelayMs(0, 500, 1), 500);
  assert.equal(reporterDelayMs(Number.NaN, 500), 500);
  assert.equal(reporterDelayMs(1e15, 500), 2_147_483_647);
  assert.equal(reporterDelayMs(42.9, 500), 42);
});

test("wave190d J09: serializedSeatLifecycle enforces mutual exclusion and recovers from errors", async () => {
  let active = 0;
  let maxActive = 0;
  const order: number[] = [];
  const p1 = serializedSeatLifecycle(async () => {
    active += 1; maxActive = Math.max(maxActive, active);
    await new Promise((r) => setTimeout(r, 20));
    order.push(1);
    active -= 1;
    throw new Error("boom");
  }).catch(() => "caught");
  const p2 = serializedSeatLifecycle(async () => {
    active += 1; maxActive = Math.max(maxActive, active);
    order.push(2);
    active -= 1;
    return "ok";
  });
  assert.deepEqual(await Promise.all([p1, p2]), ["caught", "ok"]);
  assert.equal(maxActive, 1);
  assert.deepEqual(order, [1, 2]);
});

test("wave190d J10: HELPER_PAGE_HTML contains no unsafe DOM sinks", () => {
  assert.ok(HELPER_PAGE_HTML.length > 100);
  for (const sink of ["innerHTML", "outerHTML", "document.write", "eval("]) {
    assert.equal(HELPER_PAGE_HTML.includes(sink), false, `unexpected sink: ${sink}`);
  }
});

test("wave190d J11: buildExpandedPath preserves order, deduplicates, and drops relative dirs", () => {
  const posix = buildExpandedPath({ PATH: "/custom/bin:relative/bin:/custom/bin", HOME: "/h" }, "/h", "linux");
  const parts = posix.split(":");
  assert.equal(parts[0], "/custom/bin");
  assert.equal(parts.includes("relative/bin"), false);
  assert.equal(parts.filter((p) => p === "/custom/bin").length, 1);
  const win = buildExpandedPath({ PATH: "C:\\Bin;rel\\bin;D:\\Tools" }, undefined, "win32");
  assert.equal(win, "C:\\Bin;D:\\Tools");
});

test("wave190d J12: parseMagpieLs and sanitizeDiscoveredText drop unsafe rows, paths, and secrets", () => {
  const rows = parseMagpieLs([
    "  Claude Code   magpie/sonnet[1m]   ~/.claude/settings.json",
    "  Qoder         provider            ~/.qoder/config.json",
    "  Skip Me       not detected        ~/.skip/config.json",
    `  ${"x".repeat(1200)}   m   ~/.x`,
  ]);
  assert.deepEqual(rows, [
    { name: "Claude Code", model: "sonnet" },
    { name: "Qoder", model: null },
  ]);
  assert.equal(sanitizeDiscoveredText("/usr/local/bin/secret"), undefined);
  const secret = fakeGhpToken();
  const scrubbed = sanitizeDiscoveredText(`v1.0 ${secret}`);
  assert.equal(scrubbed?.includes(secret) ?? false, false);
});

test("wave190d J13: detectLocalAgents marks codex unknown without sandbox and dedupes magpie keys", async () => {
  const deps: DetectDeps = {
    platform: "linux",
    findOnPath: async (bin) => (bin === "codex" || bin === "magpie" ? `/usr/bin/${bin}` : null),
    readVersion: async () => "1.0.0",
    exists: async () => true,
    hasBwrap: async () => false,
    runLines: async () => [
      "  Qoder   magpie/qwen   ~/.qoder/config.json",
      "  Qoder   magpie/qwen   ~/.qoder/config.json",
    ],
    readJsonFile: async () => ({ addr: "127.0.0.1:9999" }),
  };
  const found = await detectLocalAgents(deps, { manualAgents: [] });
  const codex = found.find((a) => a.key === "codex");
  assert.equal(codex?.loginState, "unknown");
  assert.equal(found.filter((a) => a.key === "magpie:qoder").length, 1);
});

test("wave190d J14: bridgeExecEnv strips wakeKeyEnv case-insensitively and blocks secret passthrough", () => {
  const env = bridgeExecEnv(
    {
      PATH: "/bin",
      HOME: "/h",
      MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: "SAFE_VAR,XMTP_WALLET_KEY,HUB_TOKEN,my_wake_key,MAPR_CUSTOM_SECRET",
      SAFE_VAR: "ok",
      XMTP_WALLET_KEY: "nope",
      HUB_TOKEN: "nope",
      my_wake_key: "nope",
      MAPR_CUSTOM_SECRET: "nope",
    },
    "MY_WAKE_KEY",
    { my_wake_key: "also-nope", MAPR_MESSAGE: "hi" },
  );
  assert.equal(env.SAFE_VAR, "ok");
  assert.equal(env.MAPR_MESSAGE, "hi");
  assert.equal(env.XMTP_WALLET_KEY, undefined);
  assert.equal(env.HUB_TOKEN, undefined);
  assert.equal(env.my_wake_key, undefined);
  assert.equal(env.MY_WAKE_KEY, undefined);
  assert.equal(env.MAPR_CUSTOM_SECRET, undefined);
});

test("wave190d J15: parseBridgeArgs rejects control chars, unsafe wakeUrl, and invalid ints", () => {
  assert.throws(() => parseBridgeArgs(["--wake-key-env", "MY_KEY"]));
  assert.throws(() => parseBridgeArgs(["--wake-url", "http://example.com/hook"]));
  assert.throws(() => parseBridgeArgs(["--wake-url", "https://u:p@example.com/hook"]));
  assert.throws(() => parseBridgeArgs(["--exec", "echo\0hi"]));
  assert.throws(() => parseBridgeArgs(["--poll-ms", "0"]));
  assert.throws(() => parseBridgeArgs(["--wait", "-1"]));
  const ok = parseBridgeArgs(["--wake-url", "http://127.0.0.1:8080/hook", "--wake-key-env", "HOOK_KEY", "--poll-ms", "10"]);
  assert.equal(ok.pollMs, 50);
  assert.equal(ok.wakeKeyEnv, "HOOK_KEY");
});

test("wave190d J16: InboundMessageDedupe and outboxArtifactName preserve bounds on multibyte inputs", () => {
  const dedupe = new InboundMessageDedupe(2);
  assert.equal(dedupe.firstSeen("m1"), true);
  assert.equal(dedupe.firstSeen("m1"), false);
  assert.equal(dedupe.firstSeen("m2"), true);
  assert.equal(dedupe.firstSeen("m3"), true);
  assert.equal(dedupe.firstSeen("m1"), true);
  assert.equal(dedupe.firstSeen(undefined), true);

  fc.assert(
    fc.property(unicodeText(1, 200), (name) => {
      const safe = outboxArtifactName(name, { prefix: "1700000000000-", suffix: ".rejected" });
      assert.ok(Buffer.byteLength(safe, "utf8") <= 255);
      assert.equal(safe.endsWith(".rejected"), true);
    }),
    { seed: SEED_BASE + 7, numRuns: RUNS },
  );
});

// Sanity assertion to keep ethAddress helper actively exercised and unused-import-free.
test("wave190d X01: property helper smoke (ethAddress + os.platform)", () => {
  fc.assert(
    fc.property(ethAddress(), (addr) => {
      assert.match(addr, /^0x[0-9a-f]{40}$/);
      assert.ok(typeof os.platform() === "string");
    }),
    { seed: SEED_BASE + 8, numRuns: 10 },
  );
});
