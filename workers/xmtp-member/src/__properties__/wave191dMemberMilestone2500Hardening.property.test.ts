import assert from "node:assert/strict";
import test from "node:test";
import { chmod, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import * as fc from "fast-check";
import {
  activityEventId,
  buildSafeActivityEvent,
  HUB_POSTGRES_INTEGER_MAX,
  isSignedLedgerCheckpoint,
  ledgerEntryStatus,
  queryLocalActivity,
  type ActivityActorKind,
} from "../activity.ts";
import { freeBusy, loadCalendar, type CalendarEvent } from "../calendar.ts";
import { MAX_BUSY_SLOTS } from "../envelope.ts";
import {
  canonicalStringify,
  jsonUtf8Bytes,
  MAX_PARAM_DEPTH,
  MAX_PARAM_KEYS,
  MAX_TASK_ROUNDS,
  normalizeScope,
  paramsShapeOk,
} from "../canonical.ts";
import { memberAccess } from "../capabilities.ts";
import { hasConfigControlChars } from "../configWrite/controlChars.ts";
import { removeMcpConfiguration } from "../configWrite/remove.ts";
import { validConnectRedirect } from "../connectSdk.ts";
import { buildLedgerEntry, type LedgerEntry } from "../ledger.ts";
import {
  closeResponseBody,
  HUB_REQUEST_TIMEOUT_MS,
  HUB_RESPONSE_MAX_BYTES,
  hubRequestInit,
  isHttpOrigin,
  readJsonResponseBounded,
  HubResponseBadJsonError,
  HubResponseTooLargeError,
} from "../hubHttp.ts";
import { createAgentScanCache } from "../helper/agentScanCache.ts";
import { cleanDisplayName, normalizeDisplayName } from "../helper/displayName.ts";
import { boundedHttpErrorMessage, boundedHttpErrorStatus, sanitizeHttpErrorMessage } from "../helper/errorBoundary.ts";
import { HelperHttpError } from "../helper/helperHttpError.ts";
import { HubError } from "../helper/hubError.ts";
import {
  buildExpandedPath,
  detectLocalAgents,
  parseMagpieLs,
  sanitizeDiscoveredText,
  sanitizeDiscoveredTextStrict,
} from "../helper/knownAgents.ts";
import { HELPER_PAGE_HTML } from "../helper/pageHtml.ts";
import { MAX_REPORTER_TARGETS, reporterDelayMs } from "../helper/reporterLimits.ts";
import { serializedSeatLifecycle } from "../helper/seatLifecycleLock.ts";
import {
  deriveTrayState,
  HEARTBEAT_INTERVAL_SECONDS,
  HEARTBEAT_OFFLINE_THRESHOLD_SECONDS,
  noopTrayAdapter,
  TRAY_SUMMON_SHORTCUT,
} from "../helper/trayState.ts";
import {
  createHelperRuntime,
  parseUpArgs,
  readRoomSettingsVersion,
  restoreSeats,
} from "../helper/up.ts";
import type { LocalAgent, SeatRecord } from "../helper/types.ts";
import { homePath, type ConfigTarget, type PersonalAgentSpec } from "../personalAgents/types.ts";
import { PROPERTY_RUNS, propertySeed } from "./propertyTestUtils.ts";

const WAVE_TMP_BASE = "/var/tmp/agent-work/tmp/wave191d";
const WAIT_TIMEOUT_MS = 12_000;

async function withWaveTmp<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  await mkdir(WAVE_TMP_BASE, { recursive: true, mode: 0o700 });
  const dir = await mkdtemp(path.join(WAVE_TMP_BASE, prefix));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

async function waitFor(predicate: () => boolean, timeoutMs = WAIT_TIMEOUT_MS): Promise<void> {
  const deadline = Date.now() + Math.max(WAIT_TIMEOUT_MS, timeoutMs);
  while (!predicate()) {
    if (Date.now() >= deadline) throw new Error("waitFor_timeout");
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

// Runtime-constructed mock secret tokens (never bare literals matching secret scanners).
const mockBearer = () => ["Bear", "er ", "tok", "en_AbCdEf123456789"].join("");
const mockBearerZws = () => ["Bear", "er", "\u200b", "mySecretToken999999"].join("");
const mockSkToken = () => ["s", "k", "-", "test", "AbCdEf123456789"].join("");
const mockSkZws = () => ["s", "k", "-", "\u200b", "testAbCdEfGhIjKl"].join("");
const mockGhToken = () => ["gh", "p", "_", "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7"].join("");
const mockAwsKey = () => ["AK", "IA", "IOSFODNN7EXAMPLE"].join("");
const mockPem = () => [
  "-----BEG", "IN RSA PRI", "VATE KEY-----\n",
  "MIIEowIBAAKCAQEAtest\n",
  "-----E", "ND RSA PRI", "VATE KEY-----",
].join("");
const mockJwt = () => ["eyJ", "hbGciOiJIUzI1NiJ9", ".", "eyJzdWIiOiIxMjM0NTYifQ", ".", "sig_test_123456"].join("");
const mockHexKey = () => "0x" + "ab".repeat(32);

function makeAgent(key: string): LocalAgent {
  return {
    key,
    kind: "cli-agent",
    displayName: key,
    source: "manual",
    loginState: "unknown",
  };
}

function makeSeat(overrides: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId: "seat-1",
    agentKey: "codex",
    roomId: "room-1",
    roomName: "Room 1",
    agentUsername: "bot",
    xmtpWalletKey: "0x" + "11".repeat(32),
    xmtpDbEncryptionKey: "0x" + "22".repeat(32),
    xmtpAddress: "0x" + "33".repeat(40),
    xmtpGroupId: "grp-1",
    allowedSenders: [],
    agentToken: ["mhp", "_", "tok123", ".", "secret456"].join(""),
    consolePort: 0,
    createdAt: "2026-10-01T00:00:00.000Z",
    ...overrides,
  };
}

const BIDI_AND_CONTROLS = [
  "\u0000", "\u0007", "\u0008", "\u001b", "\u007f", "\u0085",
  "\u200b", "\u200e", "\u200f", "\u2028", "\u2029",
  "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
  "\u2066", "\u2067", "\u2068", "\u2069", "\ufeff", "\u061c",
];
const BLANK_FILLERS = ["\u034f", "\u115f", "\u1160", "\u17b4", "\u17b5", "\u180e", "\u3164", "\uffa0"];

// ── Section A: helper/displayName.ts (8 tests) ──

test("wave191d A01: cleanDisplayName returns null for non-string inputs", () => {
  fc.assert(
    fc.property(
      fc.oneof(fc.constant(null), fc.constant(undefined), fc.integer(), fc.boolean(), fc.object(), fc.array(fc.string())),
      (value) => {
        assert.equal(cleanDisplayName(value), null);
      },
    ),
    { seed: propertySeed(19101), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d A02: cleanDisplayName strips bidi, control, and separator characters", () => {
  fc.assert(
    fc.property(
      fc.constantFrom(...BIDI_AND_CONTROLS),
      fc.string({ minLength: 1, maxLength: 12 }).filter((s) => /[A-Za-z0-9]/.test(s)),
      (ctrl, text) => {
        const cleaned = cleanDisplayName(`${ctrl}${text}${ctrl}`);
        assert.ok(cleaned === null || !/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(cleaned));
      },
    ),
    { seed: propertySeed(19102), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d A03: cleanDisplayName rejects pure blank filler codepoints", () => {
  for (const filler of BLANK_FILLERS) {
    assert.equal(cleanDisplayName(filler), null, `filler U+${filler.codePointAt(0)?.toString(16)} must be null`);
    assert.equal(cleanDisplayName(` ${filler.repeat(3)} `), null);
  }
});

test("wave191d A04: cleanDisplayName collapses blank fillers between visible text", () => {
  assert.equal(cleanDisplayName("Alice\u3164\u034fBob"), "Alice Bob");
  assert.equal(cleanDisplayName("\u115fAgent\uffa0One\u180e"), "Agent One");
});

test("wave191d A05: cleanDisplayName normalizes NFKC and respects codepoint cap", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 1, max: 32 }),
      fc.array(fc.constantFrom("Ａ", "ｂ", "😀", "中", "1"), { minLength: 1, maxLength: 48 }).map((a) => a.join("")),
      (cap, text) => {
        const out = cleanDisplayName(text, cap);
        assert.ok(out !== null && out.length > 0);
        assert.ok([...out].length <= cap);
        assert.equal(out.includes("Ａ"), false);
      },
    ),
    { seed: propertySeed(19105), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d A06: cleanDisplayName normalizes invalid maxLength values safely", () => {
  for (const badCap of [0, -1, -100, Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    const out = cleanDisplayName("HelloWorld", badCap);
    assert.equal(out, "HelloWorld");
  }
  assert.equal(cleanDisplayName("ABCDEF", 2.9), "AB");
});

test("wave191d A07: normalizeDisplayName sanitizes poisoned fallback values", () => {
  assert.equal(normalizeDisplayName("\u202e\u3164", "\u0000\u3164"), "云端助手");
  assert.equal(normalizeDisplayName(null, "  Helper\u202eName  ", 6), "Helper");
});

test("wave191d A08: cleanDisplayName never splits astral surrogate pairs", () => {
  assert.equal(cleanDisplayName("😀😃😄😁", 2), "😀😃");
  assert.equal(cleanDisplayName("❤️", 1), "❤");
});

// ── Section B: helper/pageHtml.ts (6 tests) ──

test("wave191d B01: HELPER_PAGE_HTML is a complete HTML document", () => {
  assert.match(HELPER_PAGE_HTML, /^<!doctype html>/i);
  assert.ok(HELPER_PAGE_HTML.includes("<script>"));
  assert.ok(HELPER_PAGE_HTML.includes("</body>"));
});

test("wave191d B02: HELPER_PAGE_HTML contains zero unsafe DOM HTML/eval sinks", () => {
  for (const sink of ["innerHTML", "outerHTML", "document.write", "insertAdjacentHTML", "eval(", "new Function"]) {
    assert.equal(HELPER_PAGE_HTML.includes(sink), false, `unexpected sink: ${sink}`);
  }
});

test("wave191d B03: HELPER_PAGE_HTML contains zero javascript: or vbscript: URLs", () => {
  assert.equal(/(?:javascript|vbscript):/i.test(HELPER_PAGE_HTML), false);
});

test("wave191d B04: HELPER_PAGE_HTML gates every dynamic href assignment with safeOrigin", () => {
  const hrefAssignments = HELPER_PAGE_HTML.match(/\.href\s*=\s*[^\n;]+/g) ?? [];
  assert.ok(hrefAssignments.length >= 3);
  for (const stmt of hrefAssignments) {
    assert.match(stmt, /safeOrigin/);
  }
});

test("wave191d B05: HELPER_PAGE_HTML includes safeHttpOrigin protocol guard", () => {
  assert.match(HELPER_PAGE_HTML, /u\.protocol === "http:" \|\| u\.protocol === "https:"/);
});

test("wave191d B06: HELPER_PAGE_HTML balances script tags", () => {
  const opens = HELPER_PAGE_HTML.match(/<script\b/gi)?.length ?? 0;
  const closes = HELPER_PAGE_HTML.match(/<\/script>/gi)?.length ?? 0;
  assert.equal(opens, closes);
  assert.ok(opens >= 1);
});

// ── Section C: errorBoundary.ts / hubError.ts / helperHttpError.ts (10 tests) ──

test("wave191d C01: boundedHttpErrorStatus enforces 400..599 when allowZero is false", () => {
  fc.assert(
    fc.property(
      fc.oneof(fc.integer({ min: -500, max: 1000 }), fc.constant(Number.NaN), fc.constant(Infinity), fc.constant("500")),
      (status) => {
        const out = boundedHttpErrorStatus(status);
        assert.ok(Number.isSafeInteger(out) && out >= 400 && out <= 599);
        if (typeof status === "number" && Number.isSafeInteger(status) && status >= 400 && status <= 599) {
          assert.equal(out, status);
        } else {
          assert.equal(out, 500);
        }
      },
    ),
    { seed: propertySeed(19110), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d C02: boundedHttpErrorStatus enforces 0..599 when allowZero is true", () => {
  assert.equal(boundedHttpErrorStatus(0, { allowZero: true }), 0);
  assert.equal(boundedHttpErrorStatus(200, { allowZero: true }), 200);
  assert.equal(boundedHttpErrorStatus(599, { allowZero: true }), 599);
  assert.equal(boundedHttpErrorStatus(-1, { allowZero: true }), 0);
  assert.equal(boundedHttpErrorStatus(600, { allowZero: true }), 0);
  assert.equal(boundedHttpErrorStatus(404.5, { allowZero: true }), 0);
  assert.equal(boundedHttpErrorStatus(Number.NaN, { allowZero: true }), 0);
});

test("wave191d C03: boundedHttpErrorMessage redacts runtime-constructed secret formats", () => {
  const samples = [
    { raw: `auth failed: ${mockBearer()}`, forbidden: "tok" + "en_AbCdEf123456789" },
    { raw: `key=${mockSkToken()}`, forbidden: mockSkToken() },
    { raw: `gh=${mockGhToken()}`, forbidden: mockGhToken() },
    { raw: `aws=${mockAwsKey()}`, forbidden: mockAwsKey() },
    { raw: `jwt=${mockJwt()}`, forbidden: "eyJ" + "hbGciOiJIUzI1NiJ9" },
    { raw: `pem=${mockPem()}`, forbidden: "MIIEowIBAAKCAQEAtest" },
    { raw: `wallet=${mockHexKey()}`, forbidden: "ab".repeat(32) },
  ];
  for (const s of samples) {
    const out = boundedHttpErrorMessage(s.raw, "fallback");
    assert.equal(out.includes(s.forbidden), false, `secret leaked in: ${out}`);
  }
});

test("wave191d C04: sanitizeHttpErrorMessage blocks invisible-separator Bearer bypass", () => {
  const out = sanitizeHttpErrorMessage(mockBearerZws(), "fallback");
  assert.equal(out.includes("mySecretToken999999"), false, `leaked: ${out}`);
});

test("wave191d C05: sanitizeHttpErrorMessage blocks invisible-separator API key bypass", () => {
  const out = sanitizeHttpErrorMessage(mockSkZws(), "fallback");
  assert.equal(out.includes("testAbCdEfGhIjKl"), false, `leaked: ${out}`);
});

test("wave191d C06: sanitizeHttpErrorMessage blocks mixed ZWS-split Bearer and API key together", () => {
  const mixed = `${mockBearerZws()} and ${mockSkZws()}`;
  const out = sanitizeHttpErrorMessage(mixed, "fallback");
  assert.equal(out.includes("mySecretToken999999"), false, `leaked bearer: ${out}`);
  assert.equal(out.includes("testAbCdEfGhIjKl"), false, `leaked sk: ${out}`);
});

test("wave191d C07: sanitizeHttpErrorMessage redacts poisoned fallback values", () => {
  const out = sanitizeHttpErrorMessage("\u200b", mockBearer());
  assert.equal(out.includes("token_AbCdEf123456789"), false, `leaked fallback: ${out}`);
  assert.equal(sanitizeHttpErrorMessage("", ""), "error");
});

test("wave191d C08: boundedHttpErrorMessage caps length at 240 codepoints and strips bidi", () => {
  const out = boundedHttpErrorMessage("\u202e" + "😀".repeat(300), "fallback");
  assert.equal([...out].length, 240);
  assert.equal(/[\p{C}\p{Zl}\p{Zp}]/u.test(out), false);
});

test("wave191d C09: HubError enforces strict boolean revoked and bounded status/message", () => {
  const err = new HubError(999, mockBearer(), "true" as unknown as boolean);
  assert.equal(err.status, 0);
  assert.equal(err.revoked, false);
  assert.equal(err.message.includes("token_AbCdEf123456789"), false);
  assert.equal(new HubError(401, "revoked", true).revoked, true);
});

test("wave191d C10: HelperHttpError coerces invalid statuses to 500 and redacts message", () => {
  const err = new HelperHttpError(200, mockSkToken());
  assert.equal(err.status, 500);
  assert.equal(err.message.includes("testAbCdEf123456789"), false);
  assert.equal(new HelperHttpError(403, "forbidden").status, 403);
});

// ── Section D: hubHttp.ts (10 tests) ──

test("wave191d D01: isHttpOrigin returns false for non-string inputs", () => {
  for (const bad of [null, undefined, 123, {}, [], true]) {
    assert.equal(isHttpOrigin(bad as unknown as string), false);
  }
});

test("wave191d D02: isHttpOrigin rejects userinfo, path, query, hash, backslash, and hidden chars", () => {
  const badOrigins = [
    "https://user:pass@example.com",
    "https://example.com/path",
    "https://example.com?a=1",
    "https://example.com#frag",
    "https://example.com\\evil",
    "https://example.com/%2e%2e",
    "ftp://example.com",
    "javascript:alert(1)",
    "https://example.com/\u202e",
    "https://example.com/\u3164",
    `https://${"a".repeat(2050)}.com`,
  ];
  for (const origin of badOrigins) {
    assert.equal(isHttpOrigin(origin), false, `must reject ${origin}`);
  }
  assert.equal(isHttpOrigin("https://hub.example.com"), true);
  assert.equal(isHttpOrigin("http://127.0.0.1:8080/"), true);
});

test("wave191d D03: hubRequestInit always overrides redirect to error", () => {
  const init = hubRequestInit({ method: "POST", redirect: "follow" });
  assert.equal(init.redirect, "error");
  assert.ok(init.signal instanceof AbortSignal);
});

test("wave191d D04: hubRequestInit propagates abort from init signal and lifetime signal", () => {
  const c1 = new AbortController();
  const c2 = new AbortController();
  const i1 = hubRequestInit({ signal: c1.signal }, HUB_REQUEST_TIMEOUT_MS, c2.signal);
  c1.abort(new Error("req_abort"));
  assert.equal(i1.signal?.aborted, true);

  const c3 = new AbortController();
  const i2 = hubRequestInit({}, HUB_REQUEST_TIMEOUT_MS, c3.signal);
  c3.abort(new Error("life_abort"));
  assert.equal(i2.signal?.aborted, true);
});

test("wave191d D05: hubRequestInit handles invalid timeoutMs values gracefully", () => {
  for (const bad of [0, -1, Number.NaN, Number.POSITIVE_INFINITY]) {
    const init = hubRequestInit({}, bad);
    assert.equal(init.redirect, "error");
    assert.equal(init.signal?.aborted, false);
  }
});

test("wave191d D06: readJsonResponseBounded rejects declared oversized content-length and cancels body", async () => {
  let cancelled = false;
  const stream = new ReadableStream({
    cancel() { cancelled = true; },
  });
  const res = new Response(stream, { headers: { "content-length": String(HUB_RESPONSE_MAX_BYTES + 1) } });
  await assert.rejects(() => readJsonResponseBounded(res), HubResponseTooLargeError);
  assert.equal(cancelled, true);
});

test("wave191d D07: readJsonResponseBounded rejects Infinity content-length", async () => {
  let cancelled = false;
  const stream = new ReadableStream({
    cancel() { cancelled = true; },
  });
  const res = new Response(stream, { headers: { "content-length": "1e999" } });
  await assert.rejects(() => readJsonResponseBounded(res), HubResponseTooLargeError);
  await waitFor(() => cancelled);
});

test("wave191d D08: readJsonResponseBounded cancels stream and releases lock on overflow", async () => {
  let cancelled = false;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new Uint8Array(64));
      controller.enqueue(new Uint8Array(64));
    },
    cancel() { cancelled = true; },
  });
  const res = new Response(stream);
  await assert.rejects(() => readJsonResponseBounded(res, 80), HubResponseTooLargeError);
  assert.equal(cancelled, true);
  assert.equal(stream.locked, false);
});

test("wave191d D09: readJsonResponseBounded wraps SyntaxError as HubResponseBadJsonError", async () => {
  const res = new Response("{not-json");
  await assert.rejects(() => readJsonResponseBounded(res), HubResponseBadJsonError);
});

test("wave191d D10: readJsonResponseBounded rejects invalid UTF-8 and closeResponseBody swallows errors", async () => {
  const badUtf8 = new Response(new Uint8Array([0xff, 0xfe, 0xfd]));
  await assert.rejects(() => readJsonResponseBounded(badUtf8));
  const throwingStream = new ReadableStream({
    cancel() { throw new Error("cancel_boom"); },
  });
  await closeResponseBody(new Response(throwingStream));
});

// ── Section E: connectSdk.ts (6 tests) ──

test("wave191d E01: validConnectRedirect allows absent, empty, https, and loopback http", () => {
  assert.equal(validConnectRedirect(undefined), true);
  assert.equal(validConnectRedirect(""), true);
  assert.equal(validConnectRedirect("https://app.example.com/callback?x=1"), true);
  assert.equal(validConnectRedirect("http://localhost:3000/cb"), true);
  assert.equal(validConnectRedirect("http://127.0.0.1:8790/"), true);
  assert.equal(validConnectRedirect("http://[::1]:8080/cb"), true);
});

test("wave191d E02: validConnectRedirect rejects non-loopback http and non-http schemes", () => {
  for (const bad of [
    "http://example.com/cb",
    "http://127.0.0.2/cb",
    "http://localhost.evil.com/cb",
    "javascript:alert(1)",
    "data:text/html,<script>",
    "file:///etc/passwd",
  ]) {
    assert.equal(validConnectRedirect(bad), false, `must reject ${bad}`);
  }
});

test("wave191d E03: validConnectRedirect rejects credentials, fragments, backslashes, and whitespace", () => {
  for (const bad of [
    "https://user:pass@example.com/cb",
    "https://example.com/cb#frag",
    "https://example.com\\evil",
    " https://example.com/cb",
    "https://example.com/cb ",
    "https://example.com/a b",
  ]) {
    assert.equal(validConnectRedirect(bad), false, `must reject ${bad}`);
  }
});

test("wave191d E04: validConnectRedirect rejects Default_Ignorable_Code_Point bypasses", () => {
  for (const ch of [...BIDI_AND_CONTROLS, ...BLANK_FILLERS]) {
    assert.equal(validConnectRedirect(`https://example.com/${ch}cb`), false);
  }
});

test("wave191d E05: validConnectRedirect rejects port 0", () => {
  assert.equal(validConnectRedirect("http://127.0.0.1:0/"), false);
  assert.equal(validConnectRedirect("http://localhost:0/cb"), false);
  assert.equal(validConnectRedirect("https://example.com:0/"), false);
});

test("wave191d E06: validConnectRedirect rejects non-strings and URLs over 2048 chars", () => {
  assert.equal(validConnectRedirect(123), false);
  assert.equal(validConnectRedirect(null), false);
  assert.equal(validConnectRedirect("https://example.com/" + "a".repeat(2040)), false);
});

// ── Section F: capabilities.ts (6 tests) ──

test("wave191d F01: memberAccess parses valid capability subsets in active and watch modes", () => {
  fc.assert(
    fc.property(
      fc.subarray(["mcp", "watch", "send", "notify"] as const),
      (subset) => {
        const set = new Set(subset);
        if (set.has("send") && !set.has("mcp")) {
          assert.throws(() => memberAccess(subset.join(","), "active"), /capability_denied:mcp/);
          return;
        }
        const active = memberAccess(subset.join(", "), "active");
        assert.equal(active.mode, "active");
        assert.equal(active.caps.size, set.size);
        if (set.has("watch")) {
          assert.equal(memberAccess(subset.join(","), "watch").mode, "watch");
        } else {
          assert.throws(() => memberAccess(subset.join(","), "watch"), /capability_denied:watch/);
        }
      },
    ),
    { seed: propertySeed(19120), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d F02: memberAccess rejects oversized comma-bomb inputs", () => {
  assert.throws(() => memberAccess("mcp,".repeat(100) + "mcp"), /unknown_capability/);
  assert.throws(() => memberAccess(" ".repeat(300)), /unknown_capability/);
});

test("wave191d F03: memberAccess rejects prototype and magic capability names", () => {
  for (const key of ["__proto__", "constructor", "prototype", "toString", "valueOf"]) {
    assert.throws(() => memberAccess(key), /unknown_capability/);
  }
});

test("wave191d F04: memberAccess rejects hidden Unicode and control characters", () => {
  for (const ch of [...BIDI_AND_CONTROLS, ...BLANK_FILLERS]) {
    assert.throws(() => memberAccess(`mcp${ch}`), /unknown_capability/);
  }
});

test("wave191d F05: memberAccess rejects non-string raw and invalid mode", () => {
  assert.throws(() => memberAccess(123 as unknown as string), /unknown_capability/);
  assert.throws(() => memberAccess(null as unknown as string), /unknown_capability/);
  assert.throws(() => memberAccess("mcp", "admin" as "active"), /invalid_response_mode/);
});

test("wave191d F06: memberAccess deduplicates repeated valid capabilities idempotently", () => {
  const access = memberAccess("mcp,mcp, send, mcp", "active");
  assert.deepEqual([...access.caps].sort(), ["mcp", "send"]);
});

// ── Section G: canonical.ts (8 tests) ──

test("wave191d G01: canonicalStringify is invariant to object key insertion order", () => {
  fc.assert(
    fc.property(
      fc.array(fc.tuple(fc.string({ minLength: 1, maxLength: 8 }), fc.oneof(fc.integer(), fc.string({ maxLength: 8 }), fc.boolean(), fc.constant(null))), { maxLength: 16 }),
      (entries) => {
        const objA: Record<string, unknown> = Object.create(null);
        const objB: Record<string, unknown> = Object.create(null);
        for (const [k, v] of entries) objA[k] = v;
        for (const [k, v] of [...entries].reverse()) objB[k] = v;
        assert.equal(canonicalStringify(objA), canonicalStringify(objB));
      },
    ),
    { seed: propertySeed(19130), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d G02: canonicalStringify handles own __proto__ without mutating prototype", () => {
  const parsed = JSON.parse('{"__proto__":{"polluted":1},"a":2}') as Record<string, unknown>;
  assert.equal(canonicalStringify(parsed), '{"__proto__":{"polluted":1},"a":2}');
  assert.equal(({} as Record<string, unknown>).polluted, undefined);
});

test("wave191d G03: canonicalStringify turns undefined/fn/symbol array entries into null and drops from objects", () => {
  assert.equal(canonicalStringify([undefined, () => {}, Symbol("s"), 1]), "[null,null,null,1]");
  assert.equal(canonicalStringify({ a: undefined, b: () => {}, c: Symbol("s"), d: 1 }), '{"d":1}');
  const sparse = new Array(3);
  sparse[1] = "x";
  assert.equal(canonicalStringify(sparse), '[null,"x",null]');
});

test("wave191d G04: canonicalStringify rejects cycles, excessive depth, bigint, and undefined root", () => {
  const cycle: Record<string, unknown> = {};
  cycle.self = cycle;
  assert.throws(() => canonicalStringify(cycle), /canonical_json_unsupported/);
  let deep: unknown = 1;
  for (let i = 0; i < 40; i += 1) deep = { n: deep };
  assert.throws(() => canonicalStringify(deep), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify(BigInt(1)), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify(undefined), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify(new Array(4097).fill(0)), /canonical_json_unsupported/);
});

test("wave191d G05: canonicalStringify permits shared non-cyclic DAG references", () => {
  const leaf = { z: 1, a: 2 };
  assert.equal(canonicalStringify({ one: leaf, two: leaf }), '{"one":{"a":2,"z":1},"two":{"a":2,"z":1}}');
});

test("wave191d G06: paramsShapeOk defends against exponential nested-array DAG DoS", () => {
  let dag: unknown[] = [];
  for (let i = 0; i < 7; i += 1) {
    dag = new Array(50).fill(dag);
  }
  const started = Date.now();
  assert.equal(paramsShapeOk({ dag }), false);
  assert.ok(Date.now() - started < 200, "DAG DoS check took too long");
});

test("wave191d G07: paramsShapeOk rejects non-object root, depth overflow, and key overflow", () => {
  assert.equal(paramsShapeOk(null), false);
  assert.equal(paramsShapeOk([]), false);
  assert.equal(paramsShapeOk("str"), false);
  let deep: Record<string, unknown> = { v: 1 };
  for (let i = 0; i <= MAX_PARAM_DEPTH; i += 1) deep = { n: deep };
  assert.equal(paramsShapeOk(deep), false);
  const wide: Record<string, unknown> = {};
  for (let i = 0; i <= MAX_PARAM_KEYS; i += 1) wide[`k${i}`] = i;
  assert.equal(paramsShapeOk(wide), false);
  assert.equal(MAX_TASK_ROUNDS, 64);
});

test("wave191d G08: jsonUtf8Bytes and normalizeScope handle edge inputs", () => {
  assert.equal(jsonUtf8Bytes("中"), 5);
  assert.equal(jsonUtf8Bytes(undefined), null);
  const cycle: Record<string, unknown> = {};
  cycle.self = cycle;
  assert.equal(jsonUtf8Bytes(cycle), null);
  assert.equal(normalizeScope("  Calendar.Free_Busy \t "), "calendar.free_busy");
});

// ── Section H: helper/seatLifecycleLock.ts (6 tests) ──

test("wave191d H01: serializedSeatLifecycle runs concurrent operations strictly sequentially", async () => {
  let active = 0;
  let maxActive = 0;
  const order: number[] = [];
  try {
    await Promise.all(
      [1, 2, 3, 4, 5].map((id) =>
        serializedSeatLifecycle(async () => {
          active += 1;
          maxActive = Math.max(maxActive, active);
          try {
            order.push(id);
            await new Promise((resolve) => setTimeout(resolve, 5));
            return id;
          } finally {
            active -= 1;
          }
        }),
      ),
    );
  } finally {
    assert.equal(active, 0);
  }
  assert.equal(maxActive, 1);
  assert.deepEqual(order, [1, 2, 3, 4, 5]);
});

test("wave191d H02: serializedSeatLifecycle never deadlocks after async rejection", async () => {
  try {
    await assert.rejects(() => serializedSeatLifecycle(async () => { throw new Error("async_boom"); }), /async_boom/);
    const next = await serializedSeatLifecycle(async () => "recovered");
    assert.equal(next, "recovered");
  } finally {
    assert.equal(await serializedSeatLifecycle(async () => true), true);
  }
});

test("wave191d H03: serializedSeatLifecycle never deadlocks after synchronous throw", async () => {
  try {
    await assert.rejects(
      () => serializedSeatLifecycle(() => { throw new Error("sync_boom"); }),
      /sync_boom/,
    );
    const next = await serializedSeatLifecycle(async () => 42);
    assert.equal(next, 42);
  } finally {
    await serializedSeatLifecycle(async () => undefined);
  }
});

test("wave191d H04: serializedSeatLifecycle preserves caller return values across mixed outcomes", async () => {
  const outcomes = await Promise.allSettled([
    serializedSeatLifecycle(async () => "a"),
    serializedSeatLifecycle(async () => { throw new Error("b"); }),
    serializedSeatLifecycle(async () => "c"),
    serializedSeatLifecycle(() => { throw new Error("d"); }),
    serializedSeatLifecycle(async () => "e"),
  ]);
  assert.deepEqual(
    outcomes.map((o) => (o.status === "fulfilled" ? o.value : `ERR:${(o.reason as Error).message}`)),
    ["a", "ERR:b", "c", "ERR:d", "e"],
  );
});

test("wave191d H05: serializedSeatLifecycle property preserves FIFO order across random ok/fail sequences", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(fc.boolean(), { minLength: 2, maxLength: 10 }), async (flags) => {
      const seen: number[] = [];
      const tasks = flags.map((ok, idx) =>
        serializedSeatLifecycle(async () => {
          seen.push(idx);
          await Promise.resolve();
          if (!ok) throw new Error(`fail-${idx}`);
          return idx;
        }),
      );
      const settled = await Promise.allSettled(tasks);
      assert.deepEqual(seen, flags.map((_, idx) => idx));
      settled.forEach((s, idx) => {
        assert.equal(s.status, flags[idx] ? "fulfilled" : "rejected");
      });
    }),
    { seed: propertySeed(19140), numRuns: 20 },
  );
});

test("wave191d H06: serializedSeatLifecycle releases chain even with pending tail after wait", async () => {
  let done = false;
  try {
    const p = serializedSeatLifecycle(async () => {
      await new Promise((resolve) => setTimeout(resolve, 15));
      done = true;
    });
    await waitFor(() => done);
    await p;
  } finally {
    assert.equal(done, true);
  }
});

// ── Section I: helper/trayState.ts (8 tests) ──

test("wave191d I01: deriveTrayState constants stay locked to 30s and 90s", () => {
  assert.equal(HEARTBEAT_INTERVAL_SECONDS, 30);
  assert.equal(HEARTBEAT_OFFLINE_THRESHOLD_SECONDS, 90);
  assert.equal(TRAY_SUMMON_SHORTCUT, "⌥Space / Ctrl+Space");
  assert.doesNotThrow(() => noopTrayAdapter.setState("idle", 0));
});

test("wave191d I02: deriveTrayState always returns offline with badge 0 when age > 90 or non-finite", () => {
  fc.assert(
    fc.property(
      fc.oneof(
        fc.double({ min: 90.001, max: 1e9, noNaN: true }),
        fc.constant(Number.NaN),
        fc.constant(Number.POSITIVE_INFINITY),
        fc.constant(Number.NEGATIVE_INFINITY),
      ),
      fc.integer({ min: -5, max: 100 }),
      fc.boolean(),
      fc.boolean(),
      (age, pending, paused, anyWorking) => {
        assert.deepEqual(
          deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: pending, paused, anyWorking }),
          { state: "offline", badgeCount: 0 },
        );
      },
    ),
    { seed: propertySeed(19150), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d I03: deriveTrayState clamps negative heartbeat age (clock skew) to online", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: -30, pendingDecisions: 0, paused: false, anyWorking: true }),
    { state: "working", badgeCount: 0 },
  );
});

test("wave191d I04: deriveTrayState treats exact 90s boundary as online", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 90, pendingDecisions: 2, paused: true, anyWorking: true }),
    { state: "needs_you", badgeCount: 2 },
  );
});

test("wave191d I05: deriveTrayState normalizes NaN, negative, float, and infinite pending counts", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: Number.NaN, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: -10, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: 2.9, paused: false, anyWorking: false }),
    { state: "needs_you", badgeCount: 2 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: Number.POSITIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "needs_you", badgeCount: Number.MAX_SAFE_INTEGER },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: Number.NEGATIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
});

test("wave191d I06: deriveTrayState enforces paused precedence over working", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: true, anyWorking: true }),
    { state: "paused", badgeCount: 0 },
  );
});

test("wave191d I07: deriveTrayState property guarantees finite non-negative integer badgeCount", () => {
  fc.assert(
    fc.property(
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.boolean(),
      fc.boolean(),
      (age, pending, paused, anyWorking) => {
        const snap = deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: pending, paused, anyWorking });
        assert.ok(Number.isSafeInteger(snap.badgeCount) && snap.badgeCount >= 0);
        if (snap.state !== "needs_you") assert.equal(snap.badgeCount, 0);
        else assert.ok(snap.badgeCount > 0);
      },
    ),
    { seed: propertySeed(19155), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d I08: deriveTrayState snapshot round-trips cleanly through JSON", () => {
  const snap = deriveTrayState({ seatHeartbeatAgeSeconds: 5, pendingDecisions: Number.POSITIVE_INFINITY, paused: false, anyWorking: false });
  assert.deepEqual(JSON.parse(JSON.stringify(snap)), snap);
});

// ── Section J: helper/agentScanCache.ts (8 tests) ──

test("wave191d J01: createAgentScanCache rejects invalid TTL values", () => {
  for (const ttl of [-1, Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    assert.throws(() => createAgentScanCache({ ttlMs: ttl, scan: async () => [] }), /invalid_agent_scan_ttl/);
  }
});

test("wave191d J02: createAgentScanCache clones agents across both read and scan boundaries", async () => {
  const source = [makeAgent("a")];
  const cache = createAgentScanCache({ scan: async () => source });
  const first = await cache.read();
  source[0].displayName = "mutated-source";
  first[0].displayName = "mutated-caller";
  const second = await cache.read();
  assert.equal(second[0].displayName, "a");
});

test("wave191d J03: createAgentScanCache refreshes when injected clock jumps backwards", async () => {
  let clock = 1000;
  let scans = 0;
  const cache = createAgentScanCache({
    ttlMs: 60_000,
    now: () => clock,
    scan: async () => {
      scans += 1;
      return [makeAgent(`s${scans}`)];
    },
  });
  assert.equal((await cache.read())[0].key, "s1");
  clock = 500;
  const stale = await cache.read();
  assert.equal(stale[0].key, "s1");
  await waitFor(() => scans === 2);
  assert.equal((await cache.read())[0].key, "s2");
});

test("wave191d J04: createAgentScanCache emits finite non-negative durationMs even on NaN clock", async () => {
  const events: number[] = [];
  const cache = createAgentScanCache({
    now: () => Number.NaN,
    scan: async () => [makeAgent("x")],
    onScan: (ev) => events.push(ev.durationMs),
  });
  await cache.read();
  assert.deepEqual(events, [0]);
});

test("wave191d J05: createAgentScanCache isolates throwing onScan callbacks", async () => {
  const cache = createAgentScanCache({
    scan: async () => [makeAgent("ok")],
    onScan: () => { throw new Error("observer_boom"); },
  });
  assert.equal((await cache.read())[0].key, "ok");
});

test("wave191d J06: createAgentScanCache warm() handles scan failure without unhandled rejection", async () => {
  let count = 0;
  const cache = createAgentScanCache({
    scan: async () => {
      count += 1;
      throw new Error("scan_fail");
    },
  });
  cache.warm();
  await waitFor(() => count === 1);
  await assert.rejects(() => cache.refresh(), /scan_fail/);
});

test("wave191d J07: createAgentScanCache ttlMs=0 treats snapshot as immediately stale", async () => {
  let scans = 0;
  const cache = createAgentScanCache({
    ttlMs: 0,
    now: () => 100,
    scan: async () => {
      scans += 1;
      return [makeAgent(`v${scans}`)];
    },
  });
  assert.equal((await cache.read())[0].key, "v1");
  await cache.read();
  await waitFor(() => scans === 2);
});

test("wave191d J08: createAgentScanCache invalidate drops cached snapshot and forces fresh scan", async () => {
  let scans = 0;
  const cache = createAgentScanCache({
    ttlMs: 60_000,
    now: () => 10,
    scan: async () => {
      scans += 1;
      return [makeAgent(`g${scans}`)];
    },
  });
  assert.equal((await cache.read())[0].key, "g1");
  cache.invalidate();
  assert.equal((await cache.read())[0].key, "g2");
  assert.equal(scans, 2);
});

// ── Section K: helper/reporterLimits.ts (5 tests) ──

test("wave191d K01: reporterDelayMs always returns a finite integer in [0, 2147483647]", () => {
  fc.assert(
    fc.property(
      fc.option(fc.double({ noDefaultInfinity: false, noNaN: false }), { nil: undefined }),
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      fc.double({ noDefaultInfinity: false, noNaN: false }),
      (value, fallback, min) => {
        const out = reporterDelayMs(value, fallback, min);
        assert.ok(Number.isSafeInteger(out) && out >= 0 && out <= 2_147_483_647);
      },
    ),
    { seed: propertySeed(19160), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d K02: reporterDelayMs preserves min=0 for debounce/dedupe options", () => {
  assert.equal(reporterDelayMs(0, 500, 0), 0);
  assert.equal(reporterDelayMs(-5, 500, 0), 500);
});

test("wave191d K03: reporterDelayMs clamps negative, NaN, and Infinity fallbacks and mins", () => {
  assert.equal(reporterDelayMs(-5, 1000, -10), 1000);
  assert.equal(reporterDelayMs(undefined, -5), 1);
  assert.equal(reporterDelayMs(undefined, Number.NaN), 1);
  assert.equal(reporterDelayMs(undefined, Number.POSITIVE_INFINITY), 1);
  assert.equal(reporterDelayMs(undefined, 0), 0);
});

test("wave191d K04: reporterDelayMs caps huge finite values to 32-bit timer max", () => {
  assert.equal(reporterDelayMs(9e12, 100), 2_147_483_647);
  assert.equal(reporterDelayMs(19.99, 100), 19);
});

test("wave191d K05: MAX_REPORTER_TARGETS remains bounded at 1024", () => {
  assert.equal(MAX_REPORTER_TARGETS, 1024);
});

// ── Section L: configWrite/controlChars.ts & configWrite/remove.ts (6 tests) ──

test("wave191d L01: hasConfigControlChars permits structural whitespace tab/LF/CR", () => {
  assert.equal(hasConfigControlChars("{\n\t\"a\": \"b\"\r\n}"), false);
});

test("wave191d L02: hasConfigControlChars rejects all bidi, control, format, separator, and surrogate chars", () => {
  for (const ch of [...BIDI_AND_CONTROLS, "\ud800", "\udfff"]) {
    assert.equal(hasConfigControlChars(`ok${ch}ok`), true, `must reject U+${ch.codePointAt(0)?.toString(16)}`);
  }
});

test("wave191d L03: hasConfigControlChars fails closed on non-string runtime inputs", () => {
  for (const bad of [null, undefined, 42, {}, []]) {
    assert.equal(hasConfigControlChars(bad as unknown as string), true);
  }
});

test("wave191d L04: removeMcpConfiguration rejects symlink ancestor directory", async () => {
  await withWaveTmp("rm-symdir-", async (root) => {
    const home = path.join(root, "home");
    const outside = path.join(root, "outside");
    await mkdir(home, { recursive: true });
    await mkdir(outside, { recursive: true });
    await symlink(outside, path.join(home, ".cfg"));
    const target: ConfigTarget = {
      id: "t1",
      label: "Test",
      format: "json",
      serverPath: ["mcpServers"],
      paths: { default: homePath(".cfg/mcp.json") },
      entry: { urlField: "url" },
    };
    const spec = { key: "test" } as unknown as PersonalAgentSpec;
    await assert.rejects(
      () => removeMcpConfiguration({ spec, target, seatId: "seat-1", homeDir: home, platform: "linux" }),
      /config_symlink_rejected/,
    );
  });
});

test("wave191d L05: removeMcpConfiguration rejects symlink target file", async () => {
  await withWaveTmp("rm-symfile-", async (root) => {
    const home = path.join(root, "home");
    const real = path.join(root, "real.json");
    await mkdir(path.join(home, ".cfg"), { recursive: true });
    await writeFile(real, JSON.stringify({ mcpServers: { "parlor-seat-1": { command: "x" } } }), "utf8");
    await symlink(real, path.join(home, ".cfg", "mcp.json"));
    const target: ConfigTarget = {
      id: "t1",
      label: "Test",
      format: "json",
      serverPath: ["mcpServers"],
      paths: { default: homePath(".cfg/mcp.json") },
      entry: { urlField: "url" },
    };
    const spec = { key: "test" } as unknown as PersonalAgentSpec;
    await assert.rejects(
      () => removeMcpConfiguration({ spec, target, seatId: "seat-1", homeDir: home, platform: "linux" }),
      /config_symlink_rejected/,
    );
  });
});

test("wave191d L06: removeMcpConfiguration rejects path traversal and removes valid JSON target cleanly", async () => {
  await withWaveTmp("rm-ok-", async (root) => {
    const home = path.join(root, "home");
    const cfgDir = path.join(home, ".cfg");
    const cfgFile = path.join(cfgDir, "mcp.json");
    await mkdir(cfgDir, { recursive: true });
    const badTarget: ConfigTarget = {
      id: "bad",
      label: "Bad",
      format: "json",
      serverPath: ["mcpServers"],
      paths: { default: "../escape.json" as ReturnType<typeof homePath> },
      entry: { urlField: "url" },
    };
    const spec = { key: "test" } as unknown as PersonalAgentSpec;
    await assert.rejects(
      () => removeMcpConfiguration({ spec, target: badTarget, seatId: "seat-1", homeDir: home, platform: "linux" }),
      /unsafe_config_path/,
    );
    const okTarget: ConfigTarget = {
      id: "ok",
      label: "OK",
      format: "json",
      serverPath: ["mcpServers"],
      paths: { default: homePath(".cfg/mcp.json") },
      entry: { urlField: "url" },
    };
    const missing = await removeMcpConfiguration({ spec, target: okTarget, seatId: "seat-1", homeDir: home, platform: "linux" });
    assert.equal(missing.changed, false);
    await writeFile(cfgFile, JSON.stringify({ mcpServers: { "parlor-seat-1": { command: "x" }, keep: { command: "y" } } }), { mode: 0o600 });
    const removed = await removeMcpConfiguration({ spec, target: okTarget, seatId: "seat-1", homeDir: home, platform: "linux" });
    assert.equal(removed.changed, true);
    const after = JSON.parse(await readFile(cfgFile, "utf8")) as { mcpServers: Record<string, unknown> };
    assert.deepEqual(Object.keys(after.mcpServers), ["keep"]);
  });
});

// ── Section M: activity.ts (8 tests) ──

test("wave191d M01: buildSafeActivityEvent rejects case-variant forbidden keys and magic keys", () => {
  for (const key of ["Payload", "BODY", "Params", "CONTENT", "__proto__", "constructor", "prototype"]) {
    const input = Object.create(null) as Record<string, unknown>;
    input.room_id = "room-1";
    input.actor_kind = "agent";
    input.actor_id = "0xabc";
    input.kind = "task_sent";
    input.status = "ok";
    input[key] = "bad";
    assert.throws(() => buildSafeActivityEvent(input as Parameters<typeof buildSafeActivityEvent>[0]), /forbidden/);
  }
});

test("wave191d M02: buildSafeActivityEvent rejects bidi/control text and invalid dates/bounds", () => {
  for (const bad of BIDI_AND_CONTROLS) {
    assert.throws(() => buildSafeActivityEvent({
      room_id: `room${bad}`,
      actor_kind: "agent" as ActivityActorKind,
      actor_id: "a",
      kind: "k",
      status: "ok",
    }), /control/);
  }
  assert.throws(() => buildSafeActivityEvent({
    room_id: "room-1",
    actor_kind: "agent",
    actor_id: "a",
    kind: "k",
    status: "ok",
    now: new Date("invalid"),
  }), /invalid/);
  assert.throws(() => buildSafeActivityEvent({
    room_id: "r".repeat(37),
    actor_kind: "agent",
    actor_id: "a",
    kind: "k",
    status: "ok",
  }), /bounds/);
});

test("wave191d M03: activityEventId is deterministic 36-char lowercase hex", () => {
  fc.assert(
    fc.property(fc.string(), fc.integer({ min: 0, max: 1000 }), fc.string(), (seat, seq, hash) => {
      const id = activityEventId(seat, seq, hash);
      assert.match(id, /^[0-9a-f]{36}$/);
      assert.equal(id, activityEventId(seat, seq, hash));
    }),
    { seed: propertySeed(19170), numRuns: PROPERTY_RUNS },
  );
});

test("wave191d M04: ledgerEntryStatus returns uncertain on prototype keys", () => {
  for (const kind of ["toString", "constructor", "__proto__", "valueOf", "unknown_kind"]) {
    assert.equal(ledgerEntryStatus({ kind } as unknown as LedgerEntry), "uncertain");
  }
});

test("wave191d M05: queryLocalActivity lowercases query actor and matches exact normalized peer/sender", () => {
  const entries = [
    buildLedgerEntry({ now: new Date("2026-10-01T00:00:00Z"), kind: "request_sent", peer: "0xAbCdEf" }),
    buildLedgerEntry({ now: new Date("2026-10-01T01:00:00Z"), kind: "member_revoked_received", sender: "0xFeDcBa" }),
    { ...buildLedgerEntry({ now: new Date("2026-10-01T02:00:00Z"), kind: "request_sent" }), peer: "0xDeAdBeEf" },
  ];
  assert.equal(queryLocalActivity(entries, { actor: "0xABCDEF" }).entries.length, 1);
  assert.equal(queryLocalActivity(entries, { actor: "0xFEDCBA" }).entries.length, 1);
  assert.equal(queryLocalActivity(entries, { actor: "0xdeadbeef" }).entries.length, 0);
});

test("wave191d M06: queryLocalActivity rejects invalid timestamps, inverted ranges, and bad limits", () => {
  assert.throws(() => queryLocalActivity([], { since: "2026-02-30T00:00:00Z" }), /invalid_since/);
  assert.throws(() => queryLocalActivity([], { until: "not-a-date" }), /invalid_until/);
  assert.throws(() => queryLocalActivity([], { since: "2026-10-02T00:00:00Z", until: "2026-10-01T00:00:00Z" }), /invalid_time_range/);
  assert.throws(() => queryLocalActivity([], { limit: -1 }), /invalid_limit/);
  assert.throws(() => queryLocalActivity([], { limit: 5001 }), /invalid_limit/);
  assert.throws(() => queryLocalActivity([], { limit: 1.5 }), /invalid_limit/);
});

test("wave191d M07: queryLocalActivity rejects unknown kind/status filters and oversized filter arrays", () => {
  assert.throws(() => queryLocalActivity([], { kind: "toString" as LedgerEntry["kind"] }), /invalid_activity_filter/);
  assert.throws(() => queryLocalActivity([], { status: "bogus" as "ok" }), /invalid_activity_filter/);
  assert.throws(() => queryLocalActivity([], { kind: new Array(33).fill("request_sent") }), /invalid_activity_filter/);
});

test("wave191d M08: isSignedLedgerCheckpoint enforces Postgres int bound, strict ISO, and closed keys", () => {
  const base = {
    version: 1,
    room_id: "room-1",
    stream_id: "main",
    head_seq: 1,
    head_hash: "a".repeat(64),
    entry_count: 1,
    created_at: "2026-10-01T00:00:00.000Z",
    signer: "0x" + "11".repeat(20),
    signature: "0x" + "22".repeat(65),
  };
  assert.equal(isSignedLedgerCheckpoint(base), true);
  assert.equal(isSignedLedgerCheckpoint({ ...base, head_seq: HUB_POSTGRES_INTEGER_MAX + 1 }), false);
  assert.equal(isSignedLedgerCheckpoint({ ...base, entry_count: -1 }), false);
  assert.equal(isSignedLedgerCheckpoint({ ...base, created_at: "2026-02-30T00:00:00Z" }), false);
  assert.equal(isSignedLedgerCheckpoint({ ...base, extra: 1 }), false);
  assert.equal(isSignedLedgerCheckpoint({ ...base, room_id: "r\u202e" }), false);
});

// ── Section N: calendar.ts (6 tests) ──

test("wave191d N01: loadCalendar returns [] when missing and rejects non-array JSON", async () => {
  await withWaveTmp("cal-basic-", async (dir) => {
    assert.deepEqual(await loadCalendar(path.join(dir, "missing.json")), []);
    const bad = path.join(dir, "bad.json");
    await writeFile(bad, JSON.stringify({ events: [] }), { mode: 0o600 });
    await assert.rejects(() => loadCalendar(bad), /JSON array/);
  });
});

test("wave191d N02: loadCalendar rejects symlink files", async () => {
  await withWaveTmp("cal-sym-", async (dir) => {
    const real = path.join(dir, "real.json");
    const link = path.join(dir, "link.json");
    await writeFile(real, "[]", { mode: 0o600 });
    await symlink(real, link);
    await assert.rejects(() => loadCalendar(link), /symlink/i);
  });
});

test("wave191d N03: loadCalendar filters events with magic keys, bidi controls, or reversed times", async () => {
  await withWaveTmp("cal-filter-", async (dir) => {
    const file = path.join(dir, "cal.json");
    const payload = [
      '{"start":"2026-10-01T10:00:00Z","end":"2026-10-01T11:00:00Z","title":"Valid"}',
      '{"start":"2026-10-01T10:00:00Z","end":"2026-10-01T11:00:00Z","__proto__":{"x":1}}',
      '{"start":"2026-10-01T10:00:00Z","end":"2026-10-01T11:00:00Z","title":"bad\\u202e"}',
      '{"start":"2026-10-01T12:00:00Z","end":"2026-10-01T11:00:00Z","title":"rev"}',
      '{"start":"2026-02-30T10:00:00Z","end":"2026-03-01T11:00:00Z","title":"impossible"}',
    ];
    await writeFile(file, `[${payload.join(",")}]`, { mode: 0o600 });
    const events = await loadCalendar(file);
    assert.equal(events.length, 1);
    assert.equal(events[0].title, "Valid");
  });
});

test("wave191d N04: freeBusy clamps busy slots to approved window and sorts with end tiebreaker", () => {
  const events: CalendarEvent[] = [
    { start: "2026-09-30T22:00:00Z", end: "2026-10-01T04:00:00Z" },
    { start: "2026-09-30T22:00:00Z", end: "2026-10-01T02:00:00Z" },
    { start: "2026-10-01T23:00:00Z", end: "2026-10-02T05:00:00Z" },
    { start: "2026-10-05T00:00:00Z", end: "2026-10-05T01:00:00Z" },
  ];
  const res = freeBusy(events, { date_from: "2026-10-01", date_to: "2026-10-01" });
  assert.deepEqual(res.busy, [
    { start: "2026-10-01T00:00:00.000Z", end: "2026-10-01T02:00:00.000Z" },
    { start: "2026-10-01T00:00:00.000Z", end: "2026-10-01T04:00:00.000Z" },
    { start: "2026-10-01T23:00:00.000Z", end: "2026-10-02T00:00:00.000Z" },
  ]);
});

test("wave191d N05: freeBusy rejects invalid events array, invalid date range, and slot overflow", () => {
  assert.throws(() => freeBusy(null as unknown as CalendarEvent[], { date_from: "2026-10-01", date_to: "2026-10-01" }), /invalid_calendar_events/);
  assert.throws(() => freeBusy([], { date_from: "2026-10-02", date_to: "2026-10-01" }), /invalid_calendar_range/);
  const tooMany: CalendarEvent[] = Array.from({ length: MAX_BUSY_SLOTS + 1 }, () => ({
    start: "2026-10-01T01:00:00Z",
    end: "2026-10-01T02:00:00Z",
  }));
  assert.throws(() => freeBusy(tooMany, { date_from: "2026-10-01", date_to: "2026-10-01" }), /calendar_busy_overflow/);
});

test("wave191d N06: loadCalendar accepts valid attendee lists and drops invalid ones", async () => {
  await withWaveTmp("cal-att-", async (dir) => {
    const file = path.join(dir, "cal.json");
    await writeFile(
      file,
      JSON.stringify([
        { start: "2026-10-01T01:00:00Z", end: "2026-10-01T02:00:00Z", attendees: ["a@example.com"] },
        { start: "2026-10-01T01:00:00Z", end: "2026-10-01T02:00:00Z", attendees: [""] },
        { start: "2026-10-01T01:00:00Z", end: "2026-10-01T02:00:00Z", attendees: Array(21).fill("a@example.com") },
      ]),
      { mode: 0o600 },
    );
    const events = await loadCalendar(file);
    assert.equal(events.length, 1);
  });
});

// ── Section O: helper/knownAgents.ts (6 tests) ──

test("wave191d O01: buildExpandedPath rejects relative entries, deduplicates, and blocks POSIX colon/control injection", () => {
  const expanded = buildExpandedPath({ PATH: "/usr/bin:rel/bin:/usr/bin:/bad\n/bin" }, "/home/u:evil", "linux");
  assert.equal(expanded.includes("rel/bin"), false);
  assert.equal(expanded.includes("u:evil"), false);
  assert.equal(expanded.includes("\n"), false);
  const parts = expanded.split(":");
  assert.equal(new Set(parts).size, parts.length);
  assert.ok(parts.includes("/usr/bin"));
  assert.ok(parts.includes("/usr/local/bin"));
});

test("wave191d O02: parseMagpieLs caps rows, line length, name, model, and skips not detected", () => {
  const lines = [
    "  Claude Code   magpie/claude-sonnet-4 [1m]   ~/.claude/config.json",
    "  Codex         —                             ~/.codex/config.toml",
    "  Ghost         not detected                  ~/.ghost/cfg",
    `  Long          ${"m".repeat(90)}              ~/.long/cfg`,
    "  " + "x".repeat(1030) + "  mod  ~/.x/cfg",
    ...Array.from({ length: 150 }, (_, i) => `  Agent${i}  model-${i}  ~/.a${i}/cfg`),
  ];
  const rows = parseMagpieLs(lines);
  assert.ok(rows.length <= 128);
  assert.equal(rows[0].name, "Claude Code");
  assert.equal(rows[0].model, "claude-sonnet-4");
  assert.equal(rows[1].model, null);
  assert.equal(rows.some((r) => r.name === "Ghost"), false);
});

test("wave191d O03: sanitizeDiscoveredTextStrict redacts ZWS-split Bearer and sk- secrets", () => {
  const out = sanitizeDiscoveredTextStrict(mockBearerZws());
  assert.ok(out === undefined || !out.includes("mySecretToken999999"), `leaked bearer: ${out}`);
  const outSk = sanitizeDiscoveredTextStrict(mockSkZws());
  assert.ok(outSk === undefined || !outSk.includes("testAbCdEfGhIjKl"), `leaked sk: ${outSk}`);
});

test("wave191d O04: sanitizeDiscoveredText drops POSIX, tilde, Windows, and UNC paths whole", () => {
  for (const p of ["/etc/passwd", "~/secret", "C:\\Users\\alice", "\\\\server\\share"]) {
    assert.equal(sanitizeDiscoveredText(p), undefined, `must drop ${p}`);
  }
  assert.equal(sanitizeDiscoveredText("\u001b[31m1.2.3\u001b[0m"), "1.2.3");
});

test("wave191d O05: detectLocalAgents rejects octal leading-zero Magpie loopback addresses", async () => {
  const agents = await detectLocalAgents(
    {
      findOnPath: async (bin) => (bin === "magpie" ? "/usr/local/bin/magpie" : null),
      readVersion: async () => null,
      exists: async () => false,
      runLines: async () => ["  Qoder   qoder-model   ~/.qoder/config.json"],
      readJsonFile: async () => ({ addr: "127.010.0.1:8080" }),
      platform: "linux",
    },
    { manualAgents: [] },
  );
  assert.equal(agents.some((a) => a.key.startsWith("magpie:")), false);
});

test("wave191d O06: detectLocalAgents accepts valid loopback Magpie gateway and deduplicates keys", async () => {
  const agents = await detectLocalAgents(
    {
      findOnPath: async (bin) => (bin === "magpie" ? "/usr/local/bin/magpie" : null),
      readVersion: async () => null,
      exists: async () => false,
      runLines: async () => [
        "  Qoder   qoder-model   ~/.qoder/config.json",
        "  Qoder   qoder-model   ~/.qoder/config.json",
      ],
      readJsonFile: async () => ({ addr: "127.0.0.1:8080" }),
      platform: "linux",
    },
    { manualAgents: [] },
  );
  const magpies = agents.filter((a) => a.key.startsWith("magpie:"));
  assert.equal(magpies.length, 1);
  assert.equal(magpies[0].baseUrl, "http://127.0.0.1:8080/v1");
});

// ── Section P: helper/up.ts (5 tests) ──

test("wave191d P01: parseUpArgs validates bare hubOrigin and rejects path/query/hash/userinfo/backslash", () => {
  const ok = parseUpArgs({ hub: "https://hub.example.com/" }, {}, "/home/u");
  assert.equal(ok.hubOrigin, "https://hub.example.com");
  for (const bad of [
    "https://user@hub.example.com",
    "https://hub.example.com/api",
    "https://hub.example.com?x=1",
    "https://hub.example.com#h",
    "https://hub.example.com\\x",
    "ftp://hub.example.com",
  ]) {
    assert.throws(() => parseUpArgs({ hub: bad }, {}, "/home/u"), /--hub must be an http\(s\) origin/);
  }
});

test("wave191d P02: readRoomSettingsVersion fails closed on symlink, world-readable, and malformed files", async () => {
  await withWaveTmp("up-ver-", async (dir) => {
    const file = path.join(dir, "s.json");
    const link = path.join(dir, "l.json");
    await writeFile(file, JSON.stringify({ settings_version: 5 }), { mode: 0o600 });
    assert.equal(await readRoomSettingsVersion(file), 5);
    await symlink(file, link);
    assert.equal(await readRoomSettingsVersion(link), -1);
    await chmod(file, 0o644);
    assert.equal(await readRoomSettingsVersion(file), -1);
    await chmod(file, 0o600);
    await writeFile(file, JSON.stringify({ settings_version: -1 }), { mode: 0o600 });
    assert.equal(await readRoomSettingsVersion(file), -1);
    await writeFile(file, "{bad", { mode: 0o600 });
    assert.equal(await readRoomSettingsVersion(file), -1);
  });
});

test("wave191d P03: restoreSeats skips paused seats and scrubs secrets from failure logs", async () => {
  const secretWallet = mockHexKey();
  const logs: string[] = [];
  await restoreSeats(
    {
      list: async () => [
        makeSeat({ seatId: "paused-seat", pausedAt: "2026-10-01T00:00:00Z" }),
        makeSeat({ seatId: "live-seat", xmtpWalletKey: secretWallet }),
      ],
    } as never,
    {
      start: async (seatId: string) => {
        if (seatId === "live-seat") throw new Error(`boom ${secretWallet} ${mockBearer()}`);
        throw new Error("should_not_start_paused");
      },
    } as never,
    (msg) => logs.push(msg),
  );
  assert.ok(logs.some((l) => l.includes("paused-seat") && l.includes("paused")));
  const liveLog = logs.find((l) => l.includes("live-seat")) ?? "";
  assert.equal(liveLog.includes(secretWallet), false);
  assert.equal(liveLog.includes("token_AbCdEf123456789"), false);
});

test("wave191d P04: createHelperRuntime rejects helper.json with bidi control chars or magic keys", async () => {
  await withWaveTmp("up-cfg-", async (dir) => {
    const cfgPath = path.join(dir, "helper.json");
    await chmod(dir, 0o700);
    await writeFile(
      cfgPath,
      JSON.stringify({
        hubOrigin: "https://hub.example.com",
        helperId: "h1",
        helperToken: "tok",
        deviceName: "laptop\u202e",
        ownerUserId: "u1",
        ownerDisplayName: "Alice",
        manualAgents: [],
      }),
      { mode: 0o600 },
    );
    await assert.rejects(
      () => createHelperRuntime({ hubOrigin: "https://hub.example.com", rootDir: dir }),
      /helper_config_malformed/,
    );
    await writeFile(
      cfgPath,
      '{"hubOrigin":"https://hub.example.com","helperId":"h1","helperToken":"tok","deviceName":"ok","ownerUserId":"u1","ownerDisplayName":"Alice","manualAgents":[],"__proto__":{"x":1}}',
      { mode: 0o600 },
    );
    await assert.rejects(
      () => createHelperRuntime({ hubOrigin: "https://hub.example.com", rootDir: dir }),
      /helper_config_malformed/,
    );
  });
});

test("wave191d P05: createHelperRuntime addManualAgent rejects non-object, array, and magic-key inputs", async () => {
  await withWaveTmp("up-add-", async (dir) => {
    const cfgPath = path.join(dir, "helper.json");
    await chmod(dir, 0o700);
    await writeFile(
      cfgPath,
      JSON.stringify({
        hubOrigin: "https://hub.example.com",
        helperId: "h1",
        helperToken: "tok",
        deviceName: "laptop",
        ownerUserId: "u1",
        ownerDisplayName: "Alice",
        manualAgents: [],
      }),
      { mode: 0o600 },
    );
    const runtime = await createHelperRuntime({
      hubOrigin: "https://hub.example.com",
      rootDir: dir,
      detectDeps: {
        findOnPath: async () => null,
        readVersion: async () => null,
        exists: async () => false,
        platform: "linux",
      },
    });
    try {
      for (const bad of [null, "str", [], JSON.parse('{"__proto__":{"a":1}}')]) {
        await assert.rejects(() => runtime.deps.addManualAgent!(bad), /invalid_manual_agent/);
      }
    } finally {
      runtime.stopHubRequests();
      runtime.workStateReporter.stop();
      runtime.workstreamHeartbeatReporter.stop();
    }
  });
});
