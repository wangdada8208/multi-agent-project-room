import assert from "node:assert/strict";
import test from "node:test";
import { mkdir, mkdtemp, open, readFile, rm, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import * as fc from "fast-check";
import { validateActionParams, validateGmailSendParams } from "../connectors/actionSchemas.ts";
import { GmailSendConnector, buildRawMessage } from "../connectors/gmailSend.ts";
import { GoogleCalendarConnector } from "../connectors/googleCalendar.ts";
import { usableToken } from "../connectors/googleCredential.ts";
import { connectorFetchInit, normalizeConnectorTimeoutMs } from "../connectors/http.ts";
import { LocalCalendarConnector } from "../connectors/localCalendar.ts";
import { excerpt, redactSecrets } from "../connectors/redact.ts";
import { findConnector } from "../connectors/registry.ts";
import type { Connector } from "../connectors/types.ts";
import { cliAgentSpec, CLI_AGENT_SPECS } from "../engines/cliAgentSpecs.ts";
import { isAllowedOpenAiBaseUrl, openAiCompatibleEngine, webhookEngine } from "../engines/httpEngines.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "../engines/httpUrlPolicy.ts";
import { MAX_REPLY_BYTES, truncateUtf8Bytes } from "../engines/types.ts";
import {
  MAX_CONFIG_BYTES,
  assertNoSymlinkWithin,
  atomicEditTextFile,
  readConfigHandleBounded,
} from "../configWrite/atomic.ts";
import { jsonHasManagedServer, removeJsonServer, upsertJsonServer } from "../configWrite/jsonConfig.ts";
import { jsonEntry, serverNameForSeat } from "../configWrite/mcpTargets.ts";
import { homePath } from "../personalAgents/types.ts";
import { removeTomlServer, tomlHasManagedServer, upsertTomlServer } from "../configWrite/tomlConfig.ts";
import { ConfigWriteError } from "../configWrite/types.ts";
import { removeYamlServer, upsertYamlServer, yamlHasManagedServer } from "../configWrite/yamlConfig.ts";
import { HubError, SEAT_LEASE_MS, createHubClient, createSeatLease } from "../helper/hubClient.ts";
import { defaultInstallDir, resolveInstallArtifact, validateDeviceLabel } from "../helper/pairingInstall.ts";
import { probeChildEnv } from "../helper/probeChildEnv.ts";
import { serializedSeatLifecycle } from "../helper/seatLifecycleLock.ts";
import { HEARTBEAT_OFFLINE_THRESHOLD_SECONDS, deriveTrayState } from "../helper/trayState.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { composeReply } from "../composeReply.ts";
import { nextStep, parseVerdict } from "../coordinator.ts";
import { appendDiagnosticEvent, redactSensitiveText } from "../diagnostics.ts";
import { buildResult } from "../executor.ts";
import { isXmtpPeerAddress, missingMembers } from "../groupMembers.ts";
import { isXmtpGroupId, resolveGroupPlan } from "../groupPlan.ts";
import { invalidateGroupMembershipCacheUpdate, isSelfRemovalUpdate } from "../groupUpdates.ts";
import { BoundedIdentityCache } from "../identityCache.ts";
import { checkScopeConstraints, normalizePolicy } from "../policy.ts";
import { GroupMemberCache, isAllowedSender, isSenderAuthorized } from "../senderPolicy.ts";
import { decideReply } from "../turnPolicy.ts";
import { encodeSeatWorkStateIpc, parseSeatWorkStateIpc, parseSeatWorkstreamEventIpc } from "../workState.ts";
import {
  buildWorkstreamHeartbeat,
  containsHeartbeatSecretLikeText,
  normalizeHeartbeatText,
  parseWorkstreamEvent,
  sanitizeWorkstreamArtifactRef,
} from "../workstreamHeartbeat.ts";

const SEED = 1932740;
const TMP_ROOT = "/var/tmp/agent-work/tmp/wave193d";

async function withTempDir<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  await mkdir(TMP_ROOT, { recursive: true, mode: 0o700 });
  const dir = await mkdtemp(path.join(TMP_ROOT, `${prefix}-`));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true, maxRetries: 6, retryDelay: 50 });
  }
}

function syntheticGhToken(suffix: string): string {
  return ["gh", "p_", suffix].join("");
}

function syntheticGhPat(suffix: string): string {
  return ["github", "_pat_", suffix].join("");
}

function syntheticAwsKey(prefix: "AKIA" | "ASIA", suffix: string): string {
  return [prefix, suffix].join("");
}

function syntheticPemKey(body: string): string {
  return ["-----", "BEGIN ", "RSA ", "PRIVATE KEY", "-----\n", body, "\n-----", "END ", "RSA ", "PRIVATE KEY", "-----"].join("");
}

function syntheticGitLabToken(suffix: string): string {
  return ["gl", "pat-", suffix].join("");
}

function syntheticNpmToken(suffix: string): string {
  return ["np", "m_", suffix].join("");
}

function syntheticSlackAppToken(suffix: string): string {
  return ["xa", "pp-", suffix].join("");
}

function syntheticGoogleAccessToken(suffix: string): string {
  return ["ya", "29.", suffix].join("");
}

const VALID_EMAIL_PARAMS = {
  to: ["alice@example.com"],
  subject: "Weekly Status",
  body: "All checks green.",
};

const VALID_ADDR_A = "0x1111111111111111111111111111111111111111";
const VALID_ADDR_B = "0x2222222222222222222222222222222222222222";

// =============================================================================
// 1. Connectors: actionSchemas, gmailSend, googleCalendar, redact, registry,
//    http, localCalendar, googleCredential (24 tests)
// =============================================================================

test("W193D-001 actionSchemas rejects prototype-chain action names", () => {
  for (const protoKey of ["constructor", "__proto__", "toString", "valueOf", "hasOwnProperty", "prototype"]) {
    assert.deepEqual(validateActionParams(protoKey, VALID_EMAIL_PARAMS), { ok: false, reason: "no_schema" });
  }
});

test("W193D-002 actionSchemas rejects non-string action inputs", () => {
  fc.assert(
    fc.property(
      fc.oneof(fc.constant(null), fc.constant(undefined), fc.integer(), fc.boolean(), fc.array(fc.string())),
      (action) => {
        assert.deepEqual(validateActionParams(action as unknown as string, VALID_EMAIL_PARAMS), {
          ok: false,
          reason: "no_schema",
        });
      },
    ),
    { seed: SEED + 2, numRuns: 40 },
  );
});

test("W193D-003 actionSchemas normalizes action casing to gmail.send", () => {
  fc.assert(
    fc.property(fc.constantFrom("gmail.send", "GMAIL.SEND", " Gmail.Send ", "gMaIl.SeNd"), (action) => {
      assert.deepEqual(validateActionParams(action, VALID_EMAIL_PARAMS), { ok: true });
    }),
    { seed: SEED + 3, numRuns: 20 },
  );
});

test("W193D-004 actionSchemas rejects unknown keys and prototype keys in params", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-z]{3,12}$/).filter((k) => !["to", "cc", "bcc", "subject", "body", "account"].includes(k)), (key) => {
      const bad = { ...VALID_EMAIL_PARAMS, [key]: "x" };
      assert.deepEqual(validateGmailSendParams(bad), { ok: false, reason: "unknown_key" });
    }),
    { seed: SEED + 4, numRuns: 40 },
  );
});

test("W193D-005 actionSchemas rejects control and separator chars in email subject", () => {
  for (const ch of ["\r", "\n", "\0", "\u0085", "\u2028", "\u2029", "\u200b", "\u202e"]) {
    assert.deepEqual(
      validateGmailSendParams({ ...VALID_EMAIL_PARAMS, subject: `Hi${ch}Bcc: evil@example.com` }),
      { ok: false, reason: "subject_control_chars" },
    );
  }
});

test("W193D-006 actionSchemas rejects email body above 32 KiB UTF-8", () => {
  const okBody = "a".repeat(32 * 1024);
  const badBody = "a".repeat(32 * 1024 + 1);
  assert.deepEqual(validateGmailSendParams({ ...VALID_EMAIL_PARAMS, body: okBody }), { ok: true });
  assert.deepEqual(validateGmailSendParams({ ...VALID_EMAIL_PARAMS, body: badBody }), { ok: false, reason: "body_too_large" });
});

test("W193D-007 actionSchemas rejects dot, dotdot, and invalid account identifiers", () => {
  for (const acct of [".", "..", "a/b", "a b", "acct\n", ""]) {
    assert.deepEqual(
      validateGmailSendParams({ ...VALID_EMAIL_PARAMS, account: acct }),
      { ok: false, reason: "account_invalid" },
    );
  }
});

test("W193D-008 actionSchemas rejects malformed recipient addresses", () => {
  for (const email of [".a@example.com", "a.@example.com", "a..b@example.com", "a@b", "a@-b.com", "a@b-.com"]) {
    assert.deepEqual(
      validateGmailSendParams({ ...VALID_EMAIL_PARAMS, to: [email] }),
      { ok: false, reason: "to_invalid_email" },
    );
  }
});

test("W193D-009 gmailSend buildRawMessage rejects Unicode line terminators and header delimiters", () => {
  for (const ch of ["\r", "\n", "\0", ",", ";", "<", ">", "\u0085", "\u2028", "\u2029", "\u200b", "\u202e"]) {
    assert.throws(
      () => buildRawMessage({ to: [`alice${ch}@example.com`], subject: "Hi", body: "Hello" }),
      /unsafe_email_header/,
    );
  }
});

test("W193D-010 gmailSend constructor rejects unsafe accountId values", () => {
  for (const bad of ["", "   ", " acct", "acct ", ".", "..", "a/b", "a\\b", "a\nb", "a\u2028b", "a\u200bb"]) {
    assert.throws(
      () => new GmailSendConnector({ credentialPath: "/tmp/nonexistent.json", accountId: bad }),
      /invalid_account_id/,
    );
  }
  const ok = new GmailSendConnector({ credentialPath: "/tmp/nonexistent.json", accountId: "work-1" });
  assert.equal(ok.id, "gmail-send:work-1");
});

test("W193D-011 gmailSend buildRawMessage always RFC2047-encodes subject without raw CRLF", () => {
  fc.assert(
    fc.property(fc.string({ minLength: 1, maxLength: 120 }), (subject) => {
      const msg = buildRawMessage({ to: ["alice@example.com"], subject, body: "ok" }, "req-123");
      const subjectLine = msg.split("\r\n").find((l) => l.startsWith("Subject: "));
      assert.ok(subjectLine);
      assert.match(subjectLine, /^Subject: =\?UTF-8\?B\?[A-Za-z0-9+/=]+\?=$/);
    }),
    { seed: SEED + 11, numRuns: 60 },
  );
});

test("W193D-012 gmailSend buildRawMessage drops unsafe requestId header values", () => {
  for (const reqId of ["bad\r\nBcc: x@y.com", "has space", "x".repeat(129), ""]) {
    const msg = buildRawMessage({ to: ["alice@example.com"], subject: "ok", body: "ok" }, reqId);
    assert.equal(msg.includes("X-MAPR-Request-Id:"), false);
  }
  const ok = buildRawMessage({ to: ["alice@example.com"], subject: "ok", body: "ok" }, "req_abc-1");
  assert.equal(ok.includes("X-MAPR-Request-Id: req_abc-1"), true);
});

test("W193D-013 googleCalendar rejects malformed calendars, non-array errors, and inverted busy slots", async () => {
  await withTempDir("gcal", async (dir) => {
    const credPath = path.join(dir, "cred.json");
    await writeFile(credPath, JSON.stringify({ access_token: "ya_valid_token_abc" }), { mode: 0o600 });
    for (const payload of [
      {},
      { calendars: { primary: { errors: "bad", busy: [] } } },
      { calendars: { primary: { busy: [{ start: "2026-01-02T10:00:00Z", end: "2026-01-02T09:00:00Z" }] } } },
    ]) {
      const connector = new GoogleCalendarConnector({
        credentialPath: credPath,
        fetchImpl: (async () => new Response(JSON.stringify(payload), { status: 200 })) as typeof fetch,
      });
      await assert.rejects(
        () => connector.fetch("calendar.free_busy", { date_from: "2026-01-01", date_to: "2026-01-02" }),
      );
    }
  });
});

test("W193D-014 googleCalendar sorts valid busy slots chronologically", async () => {
  await withTempDir("gcal-sort", async (dir) => {
    const credPath = path.join(dir, "cred.json");
    await writeFile(credPath, JSON.stringify({ access_token: "tok_test_123456" }), { mode: 0o600 });
    const connector = new GoogleCalendarConnector({
      credentialPath: credPath,
      fetchImpl: (async () =>
        new Response(
          JSON.stringify({
            calendars: {
              primary: {
                busy: [
                  { start: "2026-01-02T10:00:00Z", end: "2026-01-02T11:00:00Z" },
                  { start: "2026-01-01T08:00:00Z", end: "2026-01-01T09:00:00Z" },
                ],
              },
            },
          }),
          { status: 200 },
        )) as typeof fetch,
    });
    const out = await connector.fetch("calendar.free_busy", { date_from: "2026-01-01", date_to: "2026-01-03" });
    assert.equal(out.busy[0].start, "2026-01-01T08:00:00.000Z");
    assert.equal(out.busy[1].start, "2026-01-02T10:00:00.000Z");
  });
});

test("W193D-015 redactSecrets scrubs glpat, npm, GitHub, AWS, and PEM tokens built at runtime", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[A-Za-z0-9]{32}$/),
      fc.stringMatching(/^[A-Z0-9]{16}$/),
      (suffix, awsSuffix) => {
        const gh = syntheticGhToken(suffix);
        const pat = syntheticGhPat(suffix);
        const gl = syntheticGitLabToken(suffix.slice(0, 16));
        const np = syntheticNpmToken(suffix.slice(0, 24));
        const aws = syntheticAwsKey("ASIA", awsSuffix);
        const pem = syntheticPemKey("MIIEfakeBodyData");
        const out = redactSecrets(`tokens: ${gh} ${pat} ${gl} ${np} ${aws}\n${pem}`);
        for (const s of [gh, pat, gl, np, aws, "MIIEfakeBodyData"]) {
          assert.equal(out.includes(s), false);
        }
      },
    ),
    { seed: SEED + 15, numRuns: 30 },
  );
});

test("W193D-016 redactSecrets scrubs extended secret headers and assignments", () => {
  const cases = [
    ["set-cookie: sid=secretval123; HttpOnly", "secretval123"],
    ["proxy-authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"],
    ['authorization: "Bearer eyAbc12345678"', "eyAbc12345678"],
    ["x-api-key: live_key_999999", "live_key_999999"],
    ["session_token=sess_abcdef123", "sess_abcdef123"],
    ["signing_secret=whsec_abcdef123", "whsec_abcdef123"],
    ["webhook_secret: hook_secret_123", "hook_secret_123"],
    ["bot_token=bot_secret_12345", "bot_secret_12345"],
  ] as const;
  for (const [input, secret] of cases) {
    assert.equal(redactSecrets(input).includes(secret), false, `leaked in: ${input}`);
  }
});

test("W193D-017 redactSecrets scrubs URL userinfo including empty user, empty pass, and embedded @ or :", () => {
  const cases = [
    ["https://:onlypass@example.com/a", "onlypass"],
    ["https://onlyuser:@example.com/a", "onlyuser"],
    ["https://usr:p:a@s@example.com/a", "p:a@s"],
    ["https://usr:p@s@example.com/a", "p@s"],
  ] as const;
  for (const [input, secret] of cases) {
    const out = redactSecrets(input);
    assert.equal(out.includes(secret), false, `leaked ${secret} in ${out}`);
    assert.equal(out.includes("[REDACTED_CREDENTIALS]@example.com"), true, `expected redacted host in ${out}`);
  }
});

test("W193D-018 excerpt never exceeds max and preserves UTF-16 surrogate pairs", () => {
  fc.assert(
    fc.property(
      fc.string({ minLength: 0, maxLength: 100 }),
      fc.integer({ min: -5, max: 60 }),
      (text, max) => {
        const out = excerpt(text, max);
        assert.ok(out.length <= Math.max(0, max));
        for (let i = 0; i < out.length; i += 1) {
          const code = out.charCodeAt(i);
          if (code >= 0xd800 && code <= 0xdbff) {
            const next = out.charCodeAt(i + 1);
            assert.ok(next >= 0xdc00 && next <= 0xdfff, "dangling high surrogate");
          }
        }
      },
    ),
    { seed: SEED + 18, numRuns: 100 },
  );
});

test("W193D-019 findConnector fails closed on non-string scope, non-string accountId, or non-array registry", () => {
  const c: Connector = { id: "c1", scopes: ["calendar.free_busy"], fetch: async () => ({}) };
  assert.equal(findConnector(null as unknown as Connector[], "calendar.free_busy"), null);
  assert.equal(findConnector([c], 123 as unknown as string), null);
  assert.equal(findConnector([c], "   "), null);
  assert.equal(findConnector([c], "calendar.free_busy", 123 as unknown as string), null);
  assert.equal(findConnector([c], "calendar.free_busy", "   "), null);
  assert.equal(findConnector([c], "calendar.free_busy"), c);
  assert.equal(findConnector([c], "calendar.free_busy", "acct-1"), null);
});

test("W193D-020 findConnector strictly isolates account-bound and unbound connectors", () => {
  const unbound: Connector = { id: "u", scopes: ["gmail.send"], fetch: async () => ({}) };
  const boundA: Connector = { id: "a", scopes: ["gmail.send"], accountId: "acct-a", fetch: async () => ({}) };
  const boundB: Connector = { id: "b", scopes: ["gmail.send"], accountId: "acct-b", fetch: async () => ({}) };
  assert.equal(findConnector([boundA, unbound, boundB], "gmail.send"), unbound);
  assert.equal(findConnector([boundA, unbound, boundB], "gmail.send", "acct-b"), boundB);
  assert.equal(findConnector([boundA, unbound, boundB], "gmail.send", "acct-c"), null);
});

test("W193D-021 normalizeConnectorTimeoutMs enforces integer bounds 1..60000", () => {
  assert.equal(normalizeConnectorTimeoutMs(undefined), 15_000);
  assert.equal(normalizeConnectorTimeoutMs(1), 1);
  assert.equal(normalizeConnectorTimeoutMs(60_000), 60_000);
  for (const bad of [0, -1, 60_001, 1.5, Number.NaN, Number.POSITIVE_INFINITY]) {
    assert.throws(() => normalizeConnectorTimeoutMs(bad), /invalid_connector_timeout/);
  }
});

test("W193D-022 connectorFetchInit always forces redirect error", () => {
  const init = connectorFetchInit({ method: "POST", redirect: "follow" }, 5_000);
  assert.equal(init.redirect, "error");
  assert.ok(init.signal);
});

test("W193D-023 LocalCalendarConnector rejects invalid file path and unknown constraint keys", async () => {
  assert.throws(() => new LocalCalendarConnector("   "), /Invalid calendar file path/);
  assert.throws(() => new LocalCalendarConnector("a\u0000b"), /Invalid calendar file path/);
  const cal = new LocalCalendarConnector("/tmp/no-such-cal.json");
  await assert.rejects(
    () => cal.fetch("calendar.free_busy", { date_from: "2026-01-01", date_to: "2026-01-02", extra: 1 }),
    /Invalid calendar date constraints/,
  );
});

test("W193D-024 usableToken accepts printable ASCII <=4096 and rejects whitespace/control/overlong", () => {
  assert.equal(usableToken("tok_abc123"), true);
  assert.equal(usableToken(""), false);
  assert.equal(usableToken("tok with space"), false);
  assert.equal(usableToken("tok\n"), false);
  assert.equal(usableToken("a".repeat(4097)), false);
});

// =============================================================================
// 2. Engines: httpUrlPolicy, httpEngines, types, cliAgentSpecs (16 tests)
// =============================================================================

test("W193D-025 httpUrlPolicy rejects non-string inputs without throwing", () => {
  for (const bad of [null, undefined, 42, {}, [], true]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(bad as unknown as string), false);
  }
});

test("W193D-026 httpUrlPolicy rejects control characters and authority backslashes", () => {
  for (const bad of [
    "https://api.example.com/v1\r\nX-Inject: 1",
    "https://api.example.com/\tpath",
    "http://127.0.0.1\x00:8080/",
    "https://api.example.com\\@evil.com",
    "http://127.0.0.1\\evil.com",
    "https://user:pass@api.example.com/v1",
  ]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(bad), false, `expected rejected: ${bad}`);
  }
});

test("W193D-027 httpUrlPolicy blocks cloud metadata hosts even over https", () => {
  for (const bad of [
    "https://169.254.169.254/latest/meta-data",
    "https://169.254.170.2/v2/credentials",
    "https://metadata.google.internal/computeMetadata/v1",
    "https://metadata.goog./v1",
    "https://[::ffff:169.254.169.254]/latest",
    "https://[::ffff:a9fe:a9fe]/latest",
    "http://169.254.169.254/latest/meta-data",
  ]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(bad), false, `expected metadata rejected: ${bad}`);
  }
});

test("W193D-028 httpUrlPolicy allows public https and loopback http", () => {
  fc.assert(
    fc.property(fc.constantFrom("127.0.0.1", "localhost", "[::1]"), fc.integer({ min: 1, max: 65535 }), (host, port) => {
      assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}:${port}/v1`), true);
    }),
    { seed: SEED + 28, numRuns: 40 },
  );
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("https://api.example.com/v1"), true);
});

test("W193D-029 httpUrlPolicy rejects non-loopback http hosts", () => {
  for (const bad of [
    "http://0.0.0.0:8080/v1",
    "http://[::]:8080/v1",
    "http://10.0.0.1:8080/v1",
    "http://192.168.1.1:8080/v1",
    "http://[::ffff:127.0.0.1]:8080/v1",
    "http://localhost.evil.com/v1",
  ]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(bad), false, `expected rejected: ${bad}`);
  }
});

test("W193D-030 webhookEngine trims configured URL before calling fetchImpl", async () => {
  let seenUrl = "";
  let seenRedirect: RequestRedirect | undefined;
  const engine = webhookEngine(
    { kind: "webhook", url: "  https://hook.example/ask  ", secret: "s", timeoutMs: 5_000 },
    (async (input: any, init?: RequestInit) => {
      seenUrl = String(input);
      seenRedirect = init?.redirect;
      return new Response(JSON.stringify({ text: "ok" }), { status: 200 });
    }) as typeof fetch,
  );
  const reply = await engine.reply({ prompt: "hello", signal: AbortSignal.timeout(10_000) });
  assert.equal(reply, "ok");
  assert.equal(seenUrl, "https://hook.example/ask");
  assert.equal(seenRedirect, "error");
});

test("W193D-031 webhookEngine rejects cloud metadata URL before fetch", async () => {
  let called = false;
  const engine = webhookEngine(
    { kind: "webhook", url: "https://169.254.169.254/latest", secret: "s", timeoutMs: 5_000 },
    (async () => {
      called = true;
      return new Response("{}", { status: 200 });
    }) as typeof fetch,
  );
  await assert.rejects(() => engine.reply({ prompt: "ping", signal: AbortSignal.timeout(10_000) }), /must be https/);
  assert.equal(called, false);
});

test("W193D-032 isAllowedOpenAiBaseUrl rejects query strings, fragments, and metadata hosts", () => {
  assert.equal(isAllowedOpenAiBaseUrl("https://api.example.com/v1?x=1"), false);
  assert.equal(isAllowedOpenAiBaseUrl("https://api.example.com/v1#frag"), false);
  assert.equal(isAllowedOpenAiBaseUrl("https://metadata.google.internal/v1"), false);
  assert.equal(isAllowedOpenAiBaseUrl(123 as unknown as string), false);
});

test("W193D-033 openAiCompatibleEngine rejects invalid apiKey containing control chars", async () => {
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "bad\r\nkey", model: "m", timeoutMs: 5_000 },
    (async () => new Response("{}", { status: 200 })) as typeof fetch,
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(10_000) }), /invalid_openai_api_key/);
});

test("W193D-034 openAiCompatibleEngine rejects missing own choices field", async () => {
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "ok", model: "m", timeoutMs: 5_000 },
    (async () => new Response(JSON.stringify({ ok: true }), { status: 200 })) as typeof fetch,
  );
  await assert.rejects(
    () => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(10_000) }),
    /missing choices/,
  );
});

test("W193D-035 webhookEngine rejects non-object or missing own text field", async () => {
  const engine = webhookEngine(
    { kind: "webhook", url: "https://hook.example/ask", secret: "s", timeoutMs: 5_000 },
    (async () => new Response(JSON.stringify({ other: "x" }), { status: 200 })) as typeof fetch,
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(10_000) }), /missing text/);
});

test("W193D-036 truncateUtf8Bytes never exceeds maxBytes or produces replacement chars", () => {
  fc.assert(
    fc.property(fc.string({ minLength: 0, maxLength: 120 }), fc.integer({ min: 0, max: 120 }), (text, cap) => {
      const out = truncateUtf8Bytes(text, cap);
      assert.ok(Buffer.byteLength(out, "utf8") <= cap);
      if (!text.includes("\uFFFD")) assert.equal(out.includes("\uFFFD"), false);
    }),
    { seed: SEED + 36, numRuns: 100 },
  );
});

test("W193D-037 truncateUtf8Bytes normalizes NaN, Infinity, and negative limits safely", () => {
  const sample = "x".repeat(MAX_REPLY_BYTES + 100);
  assert.equal(Buffer.byteLength(truncateUtf8Bytes(sample, Number.NaN), "utf8"), MAX_REPLY_BYTES);
  assert.equal(Buffer.byteLength(truncateUtf8Bytes(sample, Number.POSITIVE_INFINITY), "utf8"), MAX_REPLY_BYTES);
  assert.equal(Buffer.byteLength(truncateUtf8Bytes(sample, -10), "utf8"), MAX_REPLY_BYTES);
  assert.equal(truncateUtf8Bytes("hello", 0), "");
});

test("W193D-038 cliAgentSpec resolves every registered spec key and rejects unknown keys", () => {
  assert.ok(CLI_AGENT_SPECS.length > 0);
  for (const spec of CLI_AGENT_SPECS) {
    assert.equal(cliAgentSpec(spec.key)?.displayName, spec.displayName);
  }
  assert.equal(cliAgentSpec("nonexistent-agent-xyz"), undefined);
});

test("W193D-039 httpUrlPolicy handles whitespace-padded valid URLs cleanly", () => {
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("  https://api.example.com/v1  "), true);
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("  http://localhost:8080/v1  "), true);
});

test("W193D-040 webhookEngine signs exact JSON prompt body with HMAC-SHA256", async () => {
  let seenSig = "";
  let seenBody = "";
  const engine = webhookEngine(
    { kind: "webhook", url: "https://hook.example/ask", secret: "topsecret", timeoutMs: 5_000 },
    (async (_input: any, init?: RequestInit) => {
      seenSig = (init?.headers as Record<string, string>)["X-MAPR-Signature"];
      seenBody = String(init?.body);
      return new Response(JSON.stringify({ text: "signed" }), { status: 200 });
    }) as typeof fetch,
  );
  assert.equal(await engine.reply({ prompt: "hello", signal: AbortSignal.timeout(10_000) }), "signed");
  assert.equal(seenBody, JSON.stringify({ prompt: "hello" }));
  assert.match(seenSig, /^[0-9a-f]{64}$/);
});

// =============================================================================
// 3. ConfigWrite: atomic, jsonConfig, tomlConfig, yamlConfig, mcpTargets (24 tests)
// =============================================================================

test("W193D-041 atomic readConfigHandleBounded rejects invalid maxBytes limits", async () => {
  await withTempDir("atomic-cap", async (dir) => {
    const file = path.join(dir, "cfg.json");
    await writeFile(file, "{}", { mode: 0o600 });
    const handle = await open(file, "r");
    try {
      for (const bad of [-1, 1.5, Number.NaN, Number.POSITIVE_INFINITY, MAX_CONFIG_BYTES + 1]) {
        await assert.rejects(() => readConfigHandleBounded(handle, bad), (err: unknown) => {
          return err instanceof ConfigWriteError && err.message === "config_too_large";
        });
      }
    } finally {
      await handle.close();
    }
  });
});

test("W193D-042 atomic readConfigHandleBounded reads within valid maxBytes and rejects overflow", async () => {
  await withTempDir("atomic-read", async (dir) => {
    const file = path.join(dir, "cfg.txt");
    await writeFile(file, "abcdef", { mode: 0o600 });
    const handle = await open(file, "r");
    try {
      const ok = await readConfigHandleBounded(handle, 6);
      assert.equal(ok.toString("utf8"), "abcdef");
    } finally {
      await handle.close();
    }
    const handle2 = await open(file, "r");
    try {
      await assert.rejects(() => readConfigHandleBounded(handle2, 5), /config_too_large/);
    } finally {
      await handle2.close();
    }
  });
});

test("W193D-043 atomic assertNoSymlinkWithin allows ..foo.json inside rootDir and rejects traversal", async () => {
  await withTempDir("atomic-rel", async (dir) => {
    await assert.doesNotReject(() => assertNoSymlinkWithin(dir, path.join(dir, "..foo.json")));
    await assert.rejects(() => assertNoSymlinkWithin(dir, path.join(dir, "..")), /unsafe_config_path/);
    await assert.rejects(() => assertNoSymlinkWithin(dir, path.join(dir, "..", "outside.json")), /unsafe_config_path/);
    await assert.rejects(() => assertNoSymlinkWithin(dir, dir), /unsafe_config_path/);
  });
});

test("W193D-044 atomic assertNoSymlinkWithin rejects symlinked parent directory", async () => {
  await withTempDir("atomic-sym", async (dir) => {
    const outside = await mkdtemp(path.join(TMP_ROOT, "atomic-out-"));
    try {
      const linkDir = path.join(dir, "sub");
      await symlink(outside, linkDir);
      await assert.rejects(() => assertNoSymlinkWithin(dir, path.join(linkDir, "cfg.json")), /config_symlink_rejected/);
    } finally {
      await rm(outside, { recursive: true, force: true, maxRetries: 6, retryDelay: 50 });
    }
  });
});

test("W193D-045 atomic atomicEditTextFile writes securely and handles noop cleanly", async () => {
  await withTempDir("atomic-edit", async (dir) => {
    const file = path.join(dir, "cfg.json");
    const first = await atomicEditTextFile(file, () => ({ action: "write", text: '{"a":1}\n' }));
    assert.equal(first.changed, true);
    assert.equal(await readFile(file, "utf8"), '{"a":1}\n');
    const second = await atomicEditTextFile(file, () => ({ action: "noop" }));
    assert.equal(second.changed, false);
  });
});

test("W193D-046 jsonConfig upsertJsonServer rejects undefined entry instead of dropping key or crashing", () => {
  assert.throws(
    () => upsertJsonServer(null, ["mcpServers"], "parlor-a", undefined),
    (err: unknown) => err instanceof ConfigWriteError && err.message === "invalid_json_value",
  );
  assert.throws(
    () => upsertJsonServer('{"mcpServers":{}}', ["mcpServers"], "parlor-a", undefined),
    (err: unknown) => err instanceof ConfigWriteError && err.message === "invalid_json_value",
  );
  assert.throws(
    () => upsertJsonServer('{"mcpServers":{}}', ["mcpServers"], "parlor-a", () => {}),
    (err: unknown) => err instanceof ConfigWriteError && err.message === "invalid_json_value",
  );
});

test("W193D-047 jsonConfig rejects prototype keys in serverPath and serverName", () => {
  for (const key of ["__proto__", "constructor", "prototype"]) {
    assert.throws(() => upsertJsonServer(null, [key], "parlor-a", { url: "https://x" }), /invalid_json_key/);
    assert.throws(() => upsertJsonServer(null, ["mcpServers"], key, { url: "https://x" }), /invalid_json_key/);
    assert.throws(() => upsertJsonServer('{"mcpServers":{}}', ["mcpServers"], key, { url: "https://x" }), /invalid_json_key/);
  }
});

test("W193D-048 jsonConfig upsert and remove roundtrip preserves unrelated keys and comments", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-z0-9]{1,12}$/), (id) => {
      const serverName = `parlor-${id}`;
      const base = '{\n  // user comment\n  "keep": 42,\n  "mcpServers": {},\n}\n';
      const added = upsertJsonServer(base, ["mcpServers"], serverName, { url: "http://127.0.0.1:9000/mcp" });
      assert.equal(jsonHasManagedServer(added, ["mcpServers"]), true);
      assert.ok(added.includes("// user comment"));
      assert.ok(added.includes('"keep": 42'));
      const removed = removeJsonServer(added, ["mcpServers"], serverName);
      assert.equal(jsonHasManagedServer(removed, ["mcpServers"]), false);
      assert.ok(removed.includes("// user comment"));
    }),
    { seed: SEED + 48, numRuns: 30 },
  );
});

test("W193D-049 jsonConfig upsert replaces existing entry cleanly", () => {
  const initial = upsertJsonServer(null, ["mcpServers"], "parlor-1", { url: "http://127.0.0.1:1/mcp" });
  const updated = upsertJsonServer(initial, ["mcpServers"], "parlor-1", { url: "http://127.0.0.1:2/mcp" });
  const parsed = JSON.parse(updated);
  assert.equal(parsed.mcpServers["parlor-1"].url, "http://127.0.0.1:2/mcp");
});

test("W193D-050 tomlConfig rejects nested duplicate managed markers", () => {
  const nested = [
    "# mapr-managed-begin parlor-a",
    "[mcp_servers.parlor-a]",
    'url = "http://127.0.0.1:1/mcp"',
    "# mapr-managed-begin parlor-a",
    "[mcp_servers.parlor-b]",
    'url = "http://127.0.0.1:2/mcp"',
    "# mapr-managed-end parlor-a",
    "# mapr-managed-end parlor-a",
    "",
  ].join("\n");
  assert.throws(() => removeTomlServer(nested, "codex-table", "parlor-a"), /ambiguous_managed_markers/);
  assert.throws(
    () => upsertTomlServer(nested, "codex-table", "parlor-a", ['url = "http://127.0.0.1:3/mcp"']),
    /ambiguous_managed_markers/,
  );
});

test("W193D-051 tomlConfig upsert/remove roundtrip preserves unrelated tables", () => {
  const base = '[model]\nname = "default"\n';
  const added = upsertTomlServer(base, "codex-table", "parlor-s1", ['url = "http://127.0.0.1:9/mcp"']);
  assert.equal(tomlHasManagedServer(added, "codex-table"), true);
  assert.ok(added.includes('[model]\nname = "default"'));
  const removed = removeTomlServer(added, "codex-table", "parlor-s1");
  assert.equal(tomlHasManagedServer(removed, "codex-table"), false);
  assert.ok(removed.includes('[model]\nname = "default"'));
});

test("W193D-052 tomlConfig zeroclaw-array upsert/remove roundtrip", () => {
  const added = upsertTomlServer(null, "zeroclaw-array", "parlor-z1", [
    'name = "parlor-z1"',
    'url = "http://127.0.0.1:9/mcp"',
  ]);
  assert.equal(tomlHasManagedServer(added, "zeroclaw-array"), true);
  const removed = removeTomlServer(added, "zeroclaw-array", "parlor-z1");
  assert.equal(tomlHasManagedServer(removed, "zeroclaw-array"), false);
});

test("W193D-053 tomlConfig rejects control chars in fields and invalid server names", () => {
  assert.throws(() => upsertTomlServer(null, "codex-table", "bad name", ['url = "x"']), /invalid_server_name/);
  assert.throws(
    () => upsertTomlServer(null, "codex-table", "parlor-a", ['url = "x"\n[evil]']),
    /toml_field_injection/,
  );
});

test("W193D-054 yamlConfig rejects mixed space-then-tab indentation", () => {
  const mixed = "extensions:\n  \tparlor-a:\n    enabled: true\n";
  assert.throws(() => upsertYamlServer(mixed, "extensions", "parlor-b", ["enabled: true"]), /invalid_yaml/);
  assert.equal(yamlHasManagedServer(mixed, "extensions"), false);
});

test("W193D-055 yamlConfig rejects nested duplicate managed markers", () => {
  const nested = [
    "# mapr-root-begin extensions",
    "extensions:",
    "  # mapr-managed-begin parlor-a",
    "  parlor-a:",
    "    enabled: true",
    "  # mapr-managed-begin parlor-a",
    "  parlor-b:",
    "    enabled: true",
    "  # mapr-managed-end parlor-a",
    "  # mapr-managed-end parlor-a",
    "# mapr-root-end extensions",
    "",
  ].join("\n");
  assert.throws(() => removeYamlServer(nested, "extensions", "parlor-a"), /ambiguous_managed_markers/);
  assert.throws(
    () => upsertYamlServer(nested, "extensions", "parlor-a", ["enabled: false"]),
    /ambiguous_managed_markers/,
  );
});

test("W193D-056 yamlConfig yamlHasManagedServer safely handles regex metacharacters in rootKey", () => {
  const text = "extensions:\n  parlor-a:\n    enabled: true\n";
  assert.equal(yamlHasManagedServer(text, "extensions"), true);
  assert.equal(yamlHasManagedServer(text, "ext.*"), false);
  assert.equal(yamlHasManagedServer(text, "ext(ension"), false);
  assert.equal(yamlHasManagedServer(text, "ext[0]"), false);
});

test("W193D-057 yamlConfig upsert/remove roundtrip cleans up owned root block", () => {
  const added = upsertYamlServer(null, "extensions", "parlor-y1", ["enabled: true"]);
  assert.equal(yamlHasManagedServer(added, "extensions"), true);
  const removed = removeYamlServer(added, "extensions", "parlor-y1");
  assert.equal(yamlHasManagedServer(removed, "extensions"), false);
  assert.equal(removed, "");
});

test("W193D-058 yamlConfig rejects document markers and anchors", () => {
  assert.throws(() => upsertYamlServer("---\nextensions:\n", "extensions", "parlor-a", ["a: 1"]), /ambiguous_yaml_document/);
  assert.throws(() => upsertYamlServer("extensions: &ref\n", "extensions", "parlor-a", ["a: 1"]), /ambiguous_yaml/);
});

test("W193D-059 mcpTargets serverNameForSeat rejects unsafe keys and invalid IDs", () => {
  for (const bad of ["__proto__", "constructor", "prototype", "", "-leading", "a/b", "a".repeat(65)]) {
    assert.throws(() => serverNameForSeat(bad), /invalid_seat_id/);
  }
  assert.equal(serverNameForSeat("seat_01"), "parlor-seat_01");
});

test("W193D-060 mcpTargets jsonEntry strips prototype keys from extra", () => {
  const extra = JSON.parse('{"__proto__":{"polluted":1},"constructor":"bad","safe":true}');
  const out = jsonEntry(
    {
      id: "t",
      format: "json",
      label: "Test",
      paths: { default: homePath(".test.json"), win32: homePath("test.json") },
      serverPath: ["mcpServers"],
      entry: { urlField: "url", extra },
    },
    { url: "http://127.0.0.1:9000/mcp", token: "tok", serverName: "parlor-1" },
  ) as Record<string, unknown>;
  assert.equal(Object.hasOwn(out, "__proto__"), false);
  assert.equal(Object.hasOwn(out, "constructor"), false);
  assert.equal(out.safe, true);
  assert.equal(out.url, "http://127.0.0.1:9000/mcp");
});

test("W193D-061 tomlConfig rejects duplicate table headers", () => {
  const dup = '[mcp_servers.a]\nurl = "x"\n[mcp_servers.a]\nurl = "y"\n';
  assert.throws(() => upsertTomlServer(dup, "codex-table", "b", ['url = "z"']), /duplicate_toml_table/);
});

test("W193D-062 yamlConfig rejects duplicate keys inside same block", () => {
  const dup = "extensions:\n  a:\n    enabled: true\n  a:\n    enabled: false\n";
  assert.throws(() => upsertYamlServer(dup, "extensions", "b", ["enabled: true"]), /duplicate_yaml_key/);
});

test("W193D-063 jsonConfig rejects duplicate keys and missing closing brace", () => {
  assert.throws(() => upsertJsonServer('{"a":1,"a":2}', ["mcpServers"], "parlor-a", {}), /invalid_json/);
  assert.throws(() => upsertJsonServer('{"a":1', ["mcpServers"], "parlor-a", {}), /invalid_json/);
});

test("W193D-064 atomic write rejects existing symlink target", async () => {
  await withTempDir("atomic-target-sym", async (dir) => {
    const target = path.join(dir, "real.json");
    const linkPath = path.join(dir, "link.json");
    await writeFile(target, "{}", { mode: 0o600 });
    await symlink(target, linkPath);
    await assert.rejects(() => atomicEditTextFile(linkPath, () => ({ action: "write", text: '{"x":1}' })), /config_symlink_rejected/);
  });
});

// =============================================================================
// 4. Helper: hubClient, pairingInstall, trayState, probeChildEnv, lock (18 tests)
// =============================================================================

test("W193D-065 hubClient createSeatLease works with negative monotonic clocks", () => {
  let clock = -50_000;
  const states: string[] = [];
  const lease = createSeatLease({ now: () => clock, onState: (s) => states.push(s) });
  assert.equal(lease.state(), "stale_lease");
  lease.verify(-55_000);
  assert.equal(lease.state(), "online");
  assert.deepEqual(states, ["online"]);
  clock = -55_000 + SEAT_LEASE_MS;
  assert.equal(lease.state(), "stale_lease");
  lease.suspend("paused");
  assert.equal(lease.state(), "paused");
  lease.verify(clock - 1_000);
  assert.equal(lease.state(), "online");
});

test("W193D-066 hubClient createSeatLease never resurrects after revoked", () => {
  let clock = 10_000;
  const lease = createSeatLease({ now: () => clock });
  lease.verify(clock);
  assert.equal(lease.state(), "online");
  lease.suspend("revoked");
  assert.equal(lease.state(), "revoked");
  clock += 1_000;
  lease.verify(clock);
  assert.equal(lease.state(), "revoked");
  lease.suspend("paused");
  assert.equal(lease.state(), "revoked");
});

test("W193D-067 hubClient createSeatLease ignores future, expired, and non-finite timestamps", () => {
  const clock = 100_000;
  const lease = createSeatLease({ now: () => clock });
  for (const bad of [clock + 1, clock - SEAT_LEASE_MS, Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    lease.verify(bad);
    assert.equal(lease.state(), "stale_lease");
  }
});

test("W193D-068 hubClient rejects helperToken containing CR/LF/NUL/control chars before fetch", async () => {
  for (const badToken of ["tok\r\nX-Evil: 1", "tok\n", "tok\x00", "tok\x7f", ""]) {
    let called = false;
    const client = createHubClient("https://hub.example", badToken, (async () => {
      called = true;
      return new Response("[]", { status: 200 });
    }) as typeof fetch);
    await assert.rejects(() => client.listRooms(), (err: unknown) => err instanceof HubError && err.status === 401);
    assert.equal(called, false);
  }
});

test("W193D-069 hubClient validates listRooms schema and strips unknown fields", async () => {
  const client = createHubClient("https://hub.example", "valid-token", (async () =>
    new Response(
      JSON.stringify([{ id: "r1", name: "Room 1", xmtp_group_id: null, role: "owner", extra: "drop" }]),
      { status: 200 },
    )) as typeof fetch);
  const rooms = await client.listRooms();
  assert.deepEqual(rooms, [{ id: "r1", name: "Room 1", xmtp_group_id: null, role: "owner" }]);
});

test("W193D-070 hubClient rejects malformed room role or control chars", async () => {
  const client = createHubClient("https://hub.example", "valid-token", (async () =>
    new Response(JSON.stringify([{ id: "r1", name: "Bad\nName", xmtp_group_id: null, role: "owner" }]), { status: 200 })) as typeof fetch);
  await assert.rejects(() => client.listRooms(), (err: unknown) => err instanceof HubError);
});

test("W193D-071 pairingInstall defaultInstallDir trims env and ignores whitespace or NUL", () => {
  const prev = process.env.MAPR_HELPER_INSTALL_DIR;
  try {
    process.env.MAPR_HELPER_INSTALL_DIR = "  /opt/mapr-install  ";
    assert.equal(defaultInstallDir("/root/app"), "/opt/mapr-install");
    process.env.MAPR_HELPER_INSTALL_DIR = "   ";
    assert.equal(defaultInstallDir("/root/app"), path.join("/root/app", "install"));
    delete process.env.MAPR_HELPER_INSTALL_DIR;
    assert.equal(defaultInstallDir("/root/app"), path.join("/root/app", "install"));
  } finally {
    if (prev === undefined) delete process.env.MAPR_HELPER_INSTALL_DIR;
    else process.env.MAPR_HELPER_INSTALL_DIR = prev;
  }
});

test("W193D-072 pairingInstall resolveInstallArtifact picks highest version and skips symlinks", async () => {
  await withTempDir("install-art", async (dir) => {
    await writeFile(path.join(dir, "xmtp-member-1.2.0.tar.gz"), "v120");
    await writeFile(path.join(dir, "xmtp-member-1.10.0.tar.gz"), "v1100");
    await symlink(path.join(dir, "xmtp-member-1.2.0.tar.gz"), path.join(dir, "xmtp-member-9.9.9.tar.gz"));
    const meta = await resolveInstallArtifact(dir);
    assert.ok(meta);
    assert.equal(meta.version, "1.10.0");
    assert.equal(meta.size, 5);
    assert.match(meta.sha256, /^[0-9a-f]{64}$/);
  });
});

test("W193D-073 pairingInstall resolveInstallArtifact returns null on missing or empty dir", async () => {
  await withTempDir("install-empty", async (dir) => {
    assert.equal(await resolveInstallArtifact(path.join(dir, "missing")), null);
    assert.equal(await resolveInstallArtifact(dir), null);
  });
});

test("W193D-074 pairingInstall validateDeviceLabel enforces 1..24 code points and rejects invisibles", () => {
  assert.equal(validateDeviceLabel("MacBook Pro"), "MacBook Pro");
  assert.equal(validateDeviceLabel("我的电脑"), "我的电脑");
  assert.equal(validateDeviceLabel("a".repeat(25)), undefined);
  assert.equal(validateDeviceLabel("   "), undefined);
  assert.equal(validateDeviceLabel("\u200b\u200d"), undefined);
  assert.equal(validateDeviceLabel("bad\nlabel"), undefined);
  assert.equal(validateDeviceLabel(123), undefined);
});

test("W193D-075 trayState offline overrides needs_you, paused, and working", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 100 }),
      fc.boolean(),
      fc.boolean(),
      fc.oneof(
        fc.constant(Number.NaN),
        fc.constant(Number.POSITIVE_INFINITY),
        fc.integer({ min: HEARTBEAT_OFFLINE_THRESHOLD_SECONDS + 1, max: 10_000 }),
      ),
      (pending, paused, working, age) => {
        assert.deepEqual(
          deriveTrayState({ seatHeartbeatAgeSeconds: age, pendingDecisions: pending, paused, anyWorking: working }),
          { state: "offline", badgeCount: 0 },
        );
      },
    ),
    { seed: SEED + 75, numRuns: 50 },
  );
});

test("W193D-076 trayState clamps negative heartbeat age and normalizes non-finite pendingDecisions", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: -10, pendingDecisions: 3, paused: true, anyWorking: true }),
    { state: "needs_you", badgeCount: 3 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: Number.POSITIVE_INFINITY, paused: false, anyWorking: false }),
    { state: "needs_you", badgeCount: Number.MAX_SAFE_INTEGER },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 0, pendingDecisions: Number.NaN, paused: false, anyWorking: true }),
    { state: "working", badgeCount: 0 },
  );
});

test("W193D-077 trayState paused overrides working and idle is default", () => {
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: true, anyWorking: true }),
    { state: "paused", badgeCount: 0 },
  );
  assert.deepEqual(
    deriveTrayState({ seatHeartbeatAgeSeconds: 10, pendingDecisions: 0, paused: false, anyWorking: false }),
    { state: "idle", badgeCount: 0 },
  );
});

test("W193D-078 probeChildEnv strips secrets and rejects NUL in searchPath or env values", () => {
  const env = probeChildEnv(
    "/usr/bin:/bin",
    {
      HOME: "/home/u",
      USER: "u",
      LANG: "en_US.UTF-8",
      TMPDIR: "/bad\0tmp",
      AWS_SECRET_ACCESS_KEY: "super-secret",
      HUB_TOKEN: "secret-token",
    },
    "linux",
  );
  assert.equal(env.PATH, "/usr/bin:/bin");
  assert.equal(env.HOME, "/home/u");
  assert.equal(env.TMPDIR, undefined);
  assert.equal(env.AWS_SECRET_ACCESS_KEY, undefined);
  assert.equal(env.HUB_TOKEN, undefined);
  assert.throws(() => probeChildEnv("/usr/bin\0/bin", {}, "linux"), /invalid_probe_search_path/);
});

test("W193D-079 probeChildEnv uses Windows allowlist on win32", () => {
  const env = probeChildEnv("C:\\Windows", { SystemRoot: "C:\\Windows", HOME: "/ignore", SECRET: "x" }, "win32");
  assert.equal(env.SystemRoot, "C:\\Windows");
  assert.equal(env.HOME, undefined);
  assert.equal(env.SECRET, undefined);
});

test("W193D-080 seatLifecycleLock serializes concurrent operations and recovers from error", async () => {
  const order: string[] = [];
  const p1 = serializedSeatLifecycle(async () => {
    order.push("start-1");
    await new Promise((r) => setTimeout(r, 15));
    order.push("end-1");
    throw new Error("boom");
  }).catch(() => "err");
  const p2 = serializedSeatLifecycle(async () => {
    order.push("start-2");
    order.push("end-2");
    return "ok";
  });
  const [r1, r2] = await Promise.all([p1, p2]);
  assert.equal(r1, "err");
  assert.equal(r2, "ok");
  assert.deepEqual(order, ["start-1", "end-1", "start-2", "end-2"]);
});

test("W193D-081 hubClient HubError preserves status 0 and strips message control chars", () => {
  const err = new HubError(0, "network fail\nline2", false);
  assert.equal(err.status, 0);
  assert.equal(err.revoked, false);
  assert.equal(err.message.includes("\n"), false);
});

test("W193D-082 hubClient heartbeat rejects oversized room list and invalid settings_version", async () => {
  const client = createHubClient("https://hub.example", "valid-token", (async () =>
    new Response(
      JSON.stringify({ revoked: false, seats_to_stop: [], rooms: [{ id: "r1", settings_version: -1, settings_json: null }] }),
      { status: 200 },
    )) as typeof fetch);
  await assert.rejects(() => client.heartbeat({ agents: [], seats: [] }), (err: unknown) => err instanceof HubError);
});

// =============================================================================
// 5. Protocol & Runtime: diagnostics, policy, senderPolicy, turnPolicy,
//    workState, workstreamHeartbeat, group*, coordinator, executor, compose,
//    identityCache, boundedJsonl (34 tests)
// =============================================================================

test("W193D-083 diagnostics redactSensitiveText scrubs embedded @ in URL userinfo and hyphenated DB schemes", () => {
  const cases = [
    ["https://usr:p@ss@example.com/path", "p@ss", "[redacted-userinfo]@example.com"],
    ["wss://usr:p@ss@example.com/ws", "p@ss", "[redacted-userinfo]@example.com"],
    ["redis+tls://u:secretpw@cache.internal/0", "secretpw", "[redacted-userinfo]@cache.internal"],
    ["postgres-pool://admin:p@ssword@db.internal/app", "p@ssword", "[redacted-userinfo]@db.internal"],
  ] as const;
  for (const [input, secret, expectedHost] of cases) {
    const out = redactSensitiveText(input);
    assert.equal(out.includes(secret), false, `leaked ${secret} in ${out}`);
    assert.equal(out.includes(expectedHost), true, `expected ${expectedHost} in ${out}`);
  }
});

test("W193D-084 diagnostics redactSensitiveText scrubs set-cookie, proxy-authorization, and x-api-key", () => {
  const samples = [
    '{"set-cookie":"sid=abc123def"}',
    '{"proxy-authorization":"Basic ZHVtbXk="}',
    '{"x-api-key":"key_live_987654"}',
    "x-api-key: key_live_987654",
    "proxy-authorization=Digest_secret_987",
    "set-cookie=sid_secret_987",
  ];
  for (const s of samples) {
    const out = redactSensitiveText(s);
    assert.equal(out.includes("abc123def"), false);
    assert.equal(out.includes("ZHVtbXk="), false);
    assert.equal(out.includes("key_live_987654"), false);
    assert.equal(out.includes("Digest_secret_987"), false);
    assert.equal(out.includes("sid_secret_987"), false);
  }
});

test("W193D-085 diagnostics redactSensitiveText scrubs runtime-joined PEM, GitHub, and AWS tokens", () => {
  const gh = syntheticGhToken("0123456789abcdef0123456789abcdef");
  const aws = syntheticAwsKey("AKIA", "0123456789ABCDEF");
  const pem = syntheticPemKey("MIIEfakeDiagKey");
  const out = redactSensitiveText(`${gh} ${aws}\n${pem}`);
  assert.equal(out.includes(gh), false);
  assert.equal(out.includes(aws), false);
  assert.equal(out.includes("MIIEfakeDiagKey"), false);
});

test("W193D-086 diagnostics appendDiagnosticEvent writes 0600 JSONL with redacted nested secrets", async () => {
  await withTempDir("diag", async (dir) => {
    const logFile = path.join(dir, "diag.jsonl");
    await appendDiagnosticEvent(logFile, {
      source: "helper",
      event: "probe",
      occurredAt: "2026-01-01T00:00:00.000Z",
      detail: { authorization: "Bearer secret_diag_12345", ok: true },
    });
    const text = await readFile(logFile, "utf8");
    assert.equal(text.includes("secret_diag_12345"), false);
    const parsed = JSON.parse(text.trim());
    assert.equal(parsed.detail.authorization, "[redacted]");
    assert.equal(parsed.detail.ok, true);
  });
});

test("W193D-087 policy checkScopeConstraints rejects whitespace-only email.receipt query and non-string scope", () => {
  const pol = normalizePolicy({ max_range_days: 7 });
  assert.deepEqual(
    checkScopeConstraints(pol, {
      scope: "email.receipt",
      constraints: { query: "   ", date_from: "2026-01-01", date_to: "2026-01-02" },
    }),
    { ok: false, reason: "out_of_scope" },
  );
  assert.deepEqual(
    checkScopeConstraints(pol, { scope: null as unknown as string }),
    { ok: false, reason: "out_of_scope" },
  );
  assert.deepEqual(
    checkScopeConstraints(pol, {
      scope: "email.receipt",
      constraints: { query: "invoice", date_from: "2026-01-01", date_to: "2026-01-07" },
    }),
    { ok: true },
  );
});

test("W193D-088 policy normalizePolicy fails closed on duplicate case-insensitive allow keys", () => {
  const mixed = VALID_ADDR_A.slice(0, 2) + "A".repeat(40);
  const lower = mixed.toLowerCase();
  const pol = normalizePolicy({
    allow: { [mixed]: ["calendar.free_busy"], [lower]: ["email.receipt"] },
    max_range_days: -5,
  });
  assert.equal(Object.hasOwn(pol.allow, lower), false);
  assert.equal(pol.max_range_days, 1);
});

test("W193D-089 senderPolicy isAllowedSender handles non-string sender and mixed-case allowlist", () => {
  assert.equal(isAllowedSender(VALID_ADDR_A.toUpperCase(), [VALID_ADDR_A]), true);
  assert.equal(isAllowedSender(VALID_ADDR_A, [VALID_ADDR_A.toUpperCase()]), true);
  assert.equal(isAllowedSender(123 as unknown as string, [VALID_ADDR_A]), false);
  assert.equal(isAllowedSender(VALID_ADDR_A, null as unknown as string[]), false);
});

test("W193D-090 senderPolicy isSenderAuthorized fails closed on missing or blank conversation", async () => {
  const cache = new GroupMemberCache(60_000, 8);
  const deps = {
    allowedSenders: [VALID_ADDR_A],
    allowGroupMembers: true,
    groupMembers: cache,
    revoked: { has: () => false, remove: async () => {} },
  };
  assert.equal(
    await isSenderAuthorized({ sender: VALID_ADDR_A, isGroup: true, conversation: null as any }, deps),
    false,
  );
  assert.equal(
    await isSenderAuthorized({ sender: VALID_ADDR_A, isGroup: true, conversation: { id: "   ", members: async () => [] } }, deps),
    false,
  );
});

test("W193D-091 senderPolicy GroupMemberCache invalidation increments epoch monotonically", () => {
  const cache = new GroupMemberCache(60_000, 2);
  const e0 = cache.epoch("g1");
  cache.invalidate("g1");
  const e1 = cache.epoch("g1");
  cache.invalidate("g2");
  cache.invalidate("g3");
  const e2 = cache.epoch("g1");
  assert.ok(e1 > e0);
  assert.ok(e2 >= e1);
});

test("W193D-092 turnPolicy decideReply trims selfName and participant during turn modulo", () => {
  assert.deepEqual(
    decideReply({ text: "hello", selfName: "  Alice  ", participants: ["alice", "bob"], turnIndex: 0 }),
    { reply: true, reason: "turn" },
  );
  assert.deepEqual(
    decideReply({ text: "hello", selfName: "Alice", participants: ["  alice  ", "bob"], turnIndex: 2 }),
    { reply: true, reason: "turn" },
  );
  assert.deepEqual(
    decideReply({ text: "hello", selfName: "Alice", participants: [null as unknown as string, "bob"], turnIndex: 0 }),
    { reply: false, reason: "not_this_turn" },
  );
});

test("W193D-093 turnPolicy direct and broadcast mentions take precedence over turn index", () => {
  assert.deepEqual(
    decideReply({ text: "hey @Alice check this", selfName: "Alice", participants: ["bob", "alice"], turnIndex: 0 }),
    { reply: true, reason: "mentioned" },
  );
  assert.deepEqual(
    decideReply({ text: "please @all review", selfName: "Alice", participants: ["bob", "alice"], turnIndex: 0 }),
    { reply: true, reason: "mentioned" },
  );
});

test("W193D-094 workState validates closed four-state IPC enums and rejects invalid frames", () => {
  assert.equal(parseSeatWorkStateIpc(null), null);
  assert.equal(parseSeatWorkStateIpc("working"), null);
  assert.equal(parseSeatWorkStateIpc({ type: "other", state: "working" }), null);
  assert.equal(parseSeatWorkStateIpc({ type: "mapr-seat-work-state", state: "unknown" }), null);
  const valid = encodeSeatWorkStateIpc("working", "assistant_started");
  assert.equal(parseSeatWorkStateIpc(valid), "working");
  assert.deepEqual(parseSeatWorkstreamEventIpc(valid), { kind: "assistant_started" });
});

test("W193D-095 workstreamHeartbeat containsHeartbeatSecretLikeText catches extended tokens and headers", () => {
  const secrets = [
    syntheticAwsKey("ASIA", "0123456789ABCDEF"),
    syntheticGhPat("0123456789abcdef012345"),
    syntheticSlackAppToken("1234567890-abcdef"),
    syntheticGitLabToken("abcdef123456"),
    syntheticNpmToken("0123456789abcdefghij"),
    syntheticGoogleAccessToken("abcdef123456"),
    "set-cookie=abc",
    "proxy-authorization: Basic xyz",
    "x-api-key=secret",
    "https://:onlypass@example.com/x",
    "https://onlyuser:@example.com/x",
    "https://u:p@ss@example.com/x",
  ];
  for (const s of secrets) {
    assert.equal(containsHeartbeatSecretLikeText(s), true, `missed secret: ${s}`);
    assert.equal(normalizeHeartbeatText(s), null, `should suppress: ${s}`);
  }
});

test("W193D-096 workstreamHeartbeat rejects invalid event kinds and artifact refs cleanly", () => {
  assert.equal(parseWorkstreamEvent(null), null);
  assert.equal(parseWorkstreamEvent({ kind: "bogus" }), null);
  assert.equal(sanitizeWorkstreamArtifactRef({ kind: "bad", id: "item-1" }), null);
  assert.equal(sanitizeWorkstreamArtifactRef({ kind: "checklist_item", id: "../evil" }), null);
  const built = buildWorkstreamHeartbeat({
    seatId: "seat-1",
    event: { kind: "assistant_started", artifact: { kind: "checklist_item", id: "item-1" } },
    epoch: 1,
    seq: 1,
  });
  assert.equal(built?.artifact_ref?.id, "item-1");
});

test("W193D-097 groupMembers missingMembers deduplicates case-insensitively and validates addresses", () => {
  assert.equal(isXmtpPeerAddress(VALID_ADDR_A), true);
  assert.equal(isXmtpPeerAddress(VALID_ADDR_A.toUpperCase()), false);
  assert.deepEqual(
    missingMembers([VALID_ADDR_A.toUpperCase()], [VALID_ADDR_A, VALID_ADDR_B, VALID_ADDR_B.toUpperCase()]),
    [VALID_ADDR_B],
  );
  assert.throws(() => missingMembers(["not-an-address"], []), /invalid_xmtp_peer_address/);
});

test("W193D-098 groupPlan resolveGroupPlan prioritizes envGroupId over hubGroupId and validates inputs", () => {
  assert.equal(isXmtpGroupId("grp_abc123"), true);
  assert.equal(isXmtpGroupId("bad group id"), false);
  assert.deepEqual(
    resolveGroupPlan({ envGroupId: "env_g", hubGroupId: "hub_g", peerAddresses: [VALID_ADDR_A] }),
    { action: "use", groupId: "env_g", source: "env" },
  );
  assert.deepEqual(
    resolveGroupPlan({ hubGroupId: "hub_g", peerAddresses: [VALID_ADDR_A] }),
    { action: "use", groupId: "hub_g", source: "hub" },
  );
  assert.deepEqual(resolveGroupPlan({ peerAddresses: [VALID_ADDR_A] }), { action: "create" });
  assert.deepEqual(resolveGroupPlan({ peerAddresses: [] }), { action: "none" });
});

test("W193D-099 groupUpdates ignores prototype-inherited removedInboxes and inboxId", () => {
  const protoUpdate = Object.create({ removedInboxes: [{ inboxId: "self" }] });
  assert.equal(isSelfRemovalUpdate(protoUpdate, "self"), false);
  const protoEntry = { removedInboxes: [Object.create({ inboxId: "self" })] };
  assert.equal(isSelfRemovalUpdate(protoEntry, "self"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "self" }] }, "self"), true);
  let invalidated = "";
  invalidateGroupMembershipCacheUpdate(
    { conversation: { id: "g1" }, message: { content: { addedInboxes: [{ inboxId: "p1" }] } } },
    { activeGroupId: () => "g1", invalidateGroupMembers: (id) => { invalidated = id; } },
  );
  assert.equal(invalidated, "g1");
});

test("W193D-100 coordinator parseVerdict rejects malformed fences, extra keys, and empty challenge", () => {
  assert.deepEqual(parseVerdict('{"accepted":true,"challenge":""}'), { accepted: true, challenge: "" });
  assert.equal(parseVerdict('{"accepted":true,"challenge":"why"}'), null);
  assert.equal(parseVerdict('{"accepted":false,"challenge":"   "}'), null);
  assert.equal(parseVerdict('{"accepted":true,"challenge":"","extra":1}'), null);
  assert.equal(parseVerdict("```json\n{\"accepted\":true,\"challenge\":\"\"}"), null);
  assert.deepEqual(parseVerdict("```json\n{\"accepted\":false,\"challenge\":\"fix tests\"}\n```"), {
    accepted: false,
    challenge: "fix tests",
  });
});

test("W193D-101 coordinator nextStep enforces round caps safely", () => {
  const task = { kind: "task" as const, request_id: "r1", to: VALID_ADDR_A, goal: "g", acceptance: ["a"], round: 2 };
  assert.equal(nextStep(task, { accepted: true }), "done");
  assert.equal(nextStep(task, { accepted: false }, 3), "retry");
  assert.equal(nextStep({ ...task, round: 3 }, { accepted: false }, 3), "escalate");
  assert.equal(nextStep({ ...task, round: 0 }, { accepted: false }, 3), "escalate");
});

test("W193D-102 executor buildResult ignores prototype-inherited summary/evidence and validates recipient", () => {
  const task = { kind: "task" as const, request_id: "r1", to: VALID_ADDR_A, goal: "g", acceptance: ["a"], round: 1 };
  const res = buildResult(task, JSON.stringify({ summary: "done", evidence: ["e1", 42] }), VALID_ADDR_B.toUpperCase());
  assert.equal(res.to, VALID_ADDR_B);
  assert.equal(res.summary, "done");
  assert.deepEqual(res.evidence, ["e1"]);
  assert.throws(() => buildResult(task, "ok", "bad-addr"), /invalid_result_recipient/);
});

test("W193D-103 composeReply falls back cleanly on timeout, error, or non-string completion", async () => {
  assert.equal(await composeReply({ shouldReply: false, selfName: "Alice", inbound: "hi" }), null);
  const errReply = await composeReply({
    shouldReply: true,
    selfName: "Alice",
    inbound: "hi",
    complete: async () => { throw new Error("fail"); },
  });
  assert.equal(errReply, "收到，本轮由 Alice 处理。");
  const badReply = await composeReply({
    shouldReply: true,
    selfName: "Alice",
    inbound: "hi",
    complete: async () => 123 as unknown as string,
  });
  assert.equal(badReply, "收到，本轮由 Alice 处理。");
});

test("W193D-104 identityCache rejects control chars and enforces LRU entry limit", async () => {
  const cache = new BoundedIdentityCache(2);
  assert.equal(await cache.resolve("bad\nid", async () => VALID_ADDR_A), "");
  assert.equal(await cache.resolveXmtpAddress("id1", async () => VALID_ADDR_A.toUpperCase()), VALID_ADDR_A);
  assert.equal(await cache.resolveXmtpAddress("id2", async () => "invalid"), "");
  assert.equal(await cache.resolveXmtpAddress("id3", async () => VALID_ADDR_B), VALID_ADDR_B);
  assert.ok(cache.size <= 2);
});

test("W193D-105 boundedJsonl rotates records past maxLines and rejects invalid options", async () => {
  await withTempDir("bjsonl", async (dir) => {
    const file = path.join(dir, "state.jsonl");
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxLines: 0 }), /invalid_bounded_jsonl_max_lines/);
    await assert.rejects(() => appendJsonLineBounded(file, "not-object"), /invalid_bounded_jsonl_value/);
    for (let i = 0; i < 6; i += 1) {
      await appendJsonLineBounded(file, { i }, { maxLines: 4, maxBytes: 256 });
    }
    const lines = (await readFile(file, "utf8")).trim().split("\n");
    assert.ok(lines.length <= 4);
    assert.equal(JSON.parse(lines[lines.length - 1]).i, 5);
  });
});

test("W193D-106 redactSecrets handles empty and non-secret text unchanged", () => {
  assert.equal(redactSecrets(""), "");
  assert.equal(redactSecrets("plain status message 2026"), "plain status message 2026");
});

test("W193D-107 actionSchemas property: valid emails always pass check", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z0-9]{1,12}$/),
      fc.stringMatching(/^[a-z]{2,10}$/),
      fc.stringMatching(/^[A-Za-z0-9 ]{1,40}$/).filter((s) => s.trim().length > 0),
      (local, domain, subject) => {
        const res = validateGmailSendParams({
          to: [`${local}@${domain}.com`],
          subject,
          body: "Hello world",
        });
        assert.deepEqual(res, { ok: true });
      },
    ),
    { seed: SEED + 107, numRuns: 50 },
  );
});

test("W193D-108 diagnostics redactSensitiveText handles non-string input safely", () => {
  assert.equal(redactSensitiveText(null as unknown as string), "");
  assert.equal(redactSensitiveText(undefined as unknown as string), "");
});

test("W193D-109 policy checkScopeConstraints rejects date_to earlier than date_from", () => {
  const pol = normalizePolicy({ max_range_days: 14 });
  assert.deepEqual(
    checkScopeConstraints(pol, {
      scope: "calendar.free_busy",
      constraints: { date_from: "2026-02-10", date_to: "2026-02-09" },
    }),
    { ok: false, reason: "out_of_scope" },
  );
});

test("W193D-110 policy checkScopeConstraints enforces max_range_days upper bound", () => {
  const pol = normalizePolicy({ max_range_days: 3 });
  assert.deepEqual(
    checkScopeConstraints(pol, {
      scope: "calendar.free_busy",
      constraints: { date_from: "2026-03-01", date_to: "2026-03-03" },
    }),
    { ok: true },
  );
  assert.deepEqual(
    checkScopeConstraints(pol, {
      scope: "calendar.free_busy",
      constraints: { date_from: "2026-03-01", date_to: "2026-03-04" },
    }),
    { ok: false, reason: "out_of_scope" },
  );
});

test("W193D-111 turnPolicy ignores empty selfName unless broadcast mentioned", () => {
  assert.deepEqual(
    decideReply({ text: "hello", selfName: "   ", participants: ["alice"], turnIndex: 0 }),
    { reply: false, reason: "not_this_turn" },
  );
  assert.deepEqual(
    decideReply({ text: "hi @全体", selfName: "   ", participants: ["alice"], turnIndex: 0 }),
    { reply: true, reason: "mentioned" },
  );
});

test("W193D-112 workstreamHeartbeat property: buildWorkstreamHeartbeat rejects non-positive epoch/seq", () => {
  fc.assert(
    fc.property(fc.integer({ min: -10, max: 0 }), (bad) => {
      assert.equal(buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "idle" }, epoch: bad, seq: 1 }), null);
      assert.equal(buildWorkstreamHeartbeat({ seatId: "seat-1", event: { kind: "idle" }, epoch: 1, seq: bad }), null);
    }),
    { seed: SEED + 112, numRuns: 20 },
  );
});

test("W193D-113 yamlConfig property: upsert then remove restores empty file for arbitrary safe IDs", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9]{1,12}$/), (id) => {
      const name = `parlor-${id}`;
      const added = upsertYamlServer(null, "mcp_servers", name, ["enabled: true"]);
      assert.equal(yamlHasManagedServer(added, "mcp_servers"), true);
      const removed = removeYamlServer(added, "mcp_servers", name);
      assert.equal(removed, "");
    }),
    { seed: SEED + 113, numRuns: 30 },
  );
});

test("W193D-114 tomlConfig property: upsert then remove drops managed block for arbitrary safe IDs", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9]{1,12}$/), (id) => {
      const name = `parlor-${id}`;
      const added = upsertTomlServer(null, "codex-table", name, ['url = "http://127.0.0.1:9/mcp"']);
      assert.equal(tomlHasManagedServer(added, "codex-table"), true);
      const removed = removeTomlServer(added, "codex-table", name);
      assert.equal(tomlHasManagedServer(removed, "codex-table"), false);
    }),
    { seed: SEED + 114, numRuns: 30 },
  );
});

test("W193D-115 hubClient createHubClient rejects unauthed-missing token on protected routes", async () => {
  const client = createHubClient("https://hub.example", null, (async () => new Response("[]", { status: 200 })) as typeof fetch);
  await assert.rejects(() => client.listRooms(), (err: unknown) => err instanceof HubError && err.status === 401);
});

test("W193D-116 workState parseSeatWorkstreamEventIpc falls back cleanly for invalid workstream payload", () => {
  const msg = { type: "mapr-seat-work-state", state: "blocked", workstream: { kind: "not_a_real_event" } };
  assert.deepEqual(parseSeatWorkstreamEventIpc(msg), { kind: "processing_failed" });
});
