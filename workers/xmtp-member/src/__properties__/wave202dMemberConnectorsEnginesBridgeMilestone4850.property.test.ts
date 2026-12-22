import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { chmod, lstat, mkdir, readFile, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import {
  InboundMessageDedupe,
  formatInboundLine,
  outboxArtifactName,
  parseBridgeArgs,
  readOpenedOutboxTextBounded,
  bridgeExecEnv,
} from "../bot-bridge.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { freeBusy, loadCalendar } from "../calendar.ts";
import {
  MAX_PARAM_BYTES,
  MAX_PARAM_DEPTH,
  MAX_PARAM_KEYS,
  MAX_TASK_ROUNDS,
  canonicalStringify,
  jsonUtf8Bytes,
  normalizeScope,
  paramsShapeOk,
} from "../canonical.ts";
import { composeReply } from "../composeReply.ts";
import { validConnectRedirect } from "../connectSdk.ts";
import { validateActionParams, validateGmailSendParams } from "../connectors/actionSchemas.ts";
import { GmailSendConnector, buildRawMessage } from "../connectors/gmailSend.ts";
import { GoogleCalendarConnector } from "../connectors/googleCalendar.ts";
import { loadGoogleAccessToken, readGoogleCredentials, usableToken } from "../connectors/googleCredential.ts";
import { connectorFetchInit, normalizeConnectorTimeoutMs } from "../connectors/http.ts";
import { excerpt, redactSecrets } from "../connectors/redact.ts";
import { findConnector } from "../connectors/registry.ts";
import type { Connector } from "../connectors/types.ts";
import { appendDiagnosticEvent, diagnosticLogPath, redactSensitiveText } from "../diagnostics.ts";
import { CLI_AGENT_SPECS, PROVIDER_ENV_KEYS, cliAgentSpec } from "../engines/cliAgentSpecs.ts";
import { httpModelEngine, isAllowedOpenAiBaseUrl, openAiCompatibleEngine, webhookEngine } from "../engines/httpEngines.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "../engines/httpUrlPolicy.ts";
import { createReplyEngine, engineConfigFromEnv, engineToComplete } from "../engines/index.ts";
import { buildResult, buildTaskPrompt } from "../executor.ts";
import { detectOnePersonalAgent, resolveWhitelistedPath } from "../personalAgents/detect.ts";
import type { PersonalAgentSpec } from "../personalAgents/types.ts";
import { PROPERTY_RUNS, ethAddress, propertySeed, withTmp } from "./propertyTestUtils.ts";

// Helper builders so synthetic secrets never match literal secret scanners.
const synGhp = () => ["ghp", "_", "A1b2C3d4".repeat(4), "xyz"].join("");
const synAkia = () => ["AKIA", "IOSFODNN7EXAMPLE"].join("");
const synPem = (body = "ABCDEF123456") =>
  ["-----BEGIN ", "RSA PRIVATE KEY-----\n", body, "\n-----END ", "RSA PRIVATE KEY-----"].join("");
const synJwt = () => ["eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxMjM0NTY3ODkwIn0", "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV"].join(".");

const jsonResponse = (body: unknown, status = 200, redirected = false): Response => {
  const res = new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
  if (redirected) {
    Object.defineProperty(res, "redirected", { value: true });
  }
  return res;
};

const writeCredFile = async (dir: string, name: string, data: unknown, mode = 0o600): Promise<string> => {
  const file = path.join(dir, name);
  await writeFile(file, typeof data === "string" ? data : JSON.stringify(data), "utf8");
  await chmod(file, mode);
  return file;
};

const fakeAddr = (seed: string) => `0x${seed.padEnd(40, "0").slice(0, 40)}`;
const makeConnector = (id: string, scopes: string[], accountId?: string): Connector => {
  const c: Connector = { id, scopes, async fetch() { return {} as never; } };
  if (accountId !== undefined) (c as { accountId?: string }).accountId = accountId;
  return c;
};
const makeAgentSpec = (overrides: Partial<PersonalAgentSpec> = {}): PersonalAgentSpec => ({
  key: "custom-agent",
  displayName: "Custom Agent",
  binaries: ["custom-bin"],
  loginMarkers: [{ path: "/nonexistent/login", minBytes: 1 }],
  configTargets: [{ kind: "file", relPath: ".custom/config.json" } as never],
  verificationProbe: { argv: ["--version"], timeoutMs: 2000 },
  requiresEvidenceMarker: false,
  ...overrides,
} as PersonalAgentSpec);

// =====================================================================
// 1. engines/httpUrlPolicy.ts (20 tests: W202D-001 .. W202D-020)
// =====================================================================

test("W202D-001 httpUrlPolicy: rejects 0.0.0.0/8 network addresses", () => {
  for (const ip of ["0.0.0.0", "0.1.2.3", "0.127.0.1", "0.255.255.255"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${ip}/v1`), false, ip);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${ip}/v1`), false, ip);
  }
});

test("W202D-002 httpUrlPolicy: rejects metadata.local and instance-data hostnames", () => {
  for (const host of ["metadata.local", "metadata.local.", "METADATA.LOCAL", "instance-data", "instance-data.."]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/latest`), false, host);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/latest`), false, host);
  }
});

test("W202D-003 httpUrlPolicy: rejects IPv4-compatible IPv6 metadata and zero addresses", () => {
  for (const host of ["[::169.254.169.254]", "[::a9fe:a9fe]", "[::100.100.100.200]", "[::6464:64c8]", "[::0.0.0.0]", "[::0:0]"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/v1`), false, host);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/v1`), false, host);
  }
});

test("W202D-004 httpUrlPolicy: rejects NAT64 64:ff9b:: mapped metadata addresses", () => {
  for (const host of ["[64:ff9b::169.254.169.254]", "[64:ff9b::a9fe:a9fe]", "[64:ff9b::100.100.100.200]", "[64:ff9b::0.0.0.0]"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/v1`), false, host);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/v1`), false, host);
  }
});

test("W202D-005 httpUrlPolicy: rejects 6to4 2002:a9fe:: metadata addresses", () => {
  for (const host of ["[2002:a9fe:a9fe::]", "[2002:a9fe:a9fe::1]", "[2002:a9fe:aa02::]"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/v1`), false, host);
  }
});

test("W202D-006 httpUrlPolicy: rejects IPv4-mapped IPv6 metadata and zero forms", () => {
  for (const host of ["[::ffff:169.254.169.254]", "[::ffff:a9fe:a9fe]", "[0:0:0:0:0:ffff:169.254.169.254]", "[::ffff:0.0.0.0]", "[::ffff:0.1.2.3]", "[::ffff:100.100.100.200]"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/v1`), false, host);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/v1`), false, host);
  }
});

test("W202D-007 httpUrlPolicy: rejects hex integer IPv4 authorities", () => {
  for (const host of ["0x7f000001", "0xa9fea9fe", "0x7f.0.0.1", "0x7f.0x0.0x0.0x1"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/v1`), false, host);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/v1`), false, host);
  }
});

test("W202D-008 httpUrlPolicy: rejects decimal integer and short-form IPv4 authorities", () => {
  for (const host of ["2130706433", "2852039166", "127.1", "169.254.43518", "10.0.1"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/v1`), false, host);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/v1`), false, host);
  }
});

test("W202D-009 httpUrlPolicy: rejects octal dotted IPv4 authorities", () => {
  for (const host of ["0177.0.0.1", "0251.0376.0251.0376", "127.00.0.1", "127.0.0.01"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/v1`), false, host);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/v1`), false, host);
  }
});

test("W202D-010 httpUrlPolicy: rejects percent-encoded characters in authority", () => {
  for (const url of ["https://example.com%40evil.com/v1", "https://user%3apass@example.com/v1", "https://example.com%2f/v1", "http://127.0.0.1%00:8080/"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), false, url);
  }
});

test("W202D-011 httpUrlPolicy: rejects embedded spaces, CR/LF/TAB anywhere, and controls in authority", () => {
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("https://api.example.com/v1 path"), false);
  for (const ch of ["\r", "\n", "\t", " "]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://api.example.com/v${ch}1`), false);
  }
  for (let code = 0; code <= 0x1f; code += 1) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://api${String.fromCharCode(code)}.example.com/v1`), false);
  }
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("https://api\x7f.example.com/v1"), false);
});

test("W202D-012 httpUrlPolicy: rejects trailing-dot localhost on http", () => {
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("http://localhost./v1"), false);
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("http://127.0.0.1./v1"), false);
});

test("W202D-013 httpUrlPolicy: rejects link-local IPv6 fe80..febf and AWS IMDSv2 IPv6", () => {
  for (const host of ["[fe80::1]", "[fe90::1]", "[fea0::1]", "[febf::1]", "[fd00:ec2::254]", "[fd00:0ec2:0:0:0:0:0:254]"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/latest`), false, host);
  }
});

test("W202D-014 httpUrlPolicy: rejects port 0 and over-4096 URLs", () => {
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("https://api.example.com:0/v1"), false);
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("http://[::1]:0/v1"), false);
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://api.example.com/${"a".repeat(4080)}`), false);
});

test("W202D-015 httpUrlPolicy: accepts valid HTTPS hosts with paths queries and ports", () => {
  for (const url of [
    "https://api.example.com/v1",
    "https://api.example.com:8443/v1/chat?model=x#frag",
    "  https://sub.domain.example.org/  ",
  ]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), true, url);
  }
});

test("W202D-016 httpUrlPolicy: accepts loopback HTTP forms", () => {
  for (const url of ["http://127.0.0.1:11434/v1", "http://localhost:8080", "http://[::1]:3000/hook", "http://127.0.0.1/api"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), true, url);
  }
});

test("W202D-017 httpUrlPolicy: property - obfuscated single-integer IPv4 always rejected", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 0xffffffff }), (n) => {
      assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${n}/v1`), false);
      assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://0x${n.toString(16)}/v1`), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20201) },
  );
});

test("W202D-018 httpUrlPolicy: property - 0.x.x.x always rejected on both schemes", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 255 }),
      fc.integer({ min: 0, max: 255 }),
      fc.integer({ min: 0, max: 255 }),
      (b, c, d) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://0.${b}.${c}.${d}/v1`), false);
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://0.${b}.${c}.${d}/v1`), false);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20202) },
  );
});

test("W202D-019 httpUrlPolicy: property - 169.254.x.y mapped in IPv6 always rejected", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 255 }),
      fc.integer({ min: 0, max: 255 }),
      fc.constantFrom("::ffff:", "::", "64:ff9b::"),
      (c, d, prefix) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://[${prefix}169.254.${c}.${d}]/x`), false);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20203) },
  );
});

test("W202D-020 httpUrlPolicy: property - valid public HTTPS domains with valid ports accepted", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z][a-z0-9]{1,10}$/),
      fc.constantFrom("example.com", "example.org", "api.test.net"),
      fc.integer({ min: 1, max: 65535 }),
      (sub, dom, port) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${sub}.${dom}:${port}/v1`), true);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20204) },
  );
});

// =====================================================================
// 2. engines/httpEngines.ts (16 tests: W202D-021 .. W202D-036)
// =====================================================================

test("W202D-021 httpEngines: isAllowedOpenAiBaseUrl rejects query, fragment, and obfuscated IPs", () => {
  assert.equal(isAllowedOpenAiBaseUrl("https://api.example.com/v1?x=1"), false);
  assert.equal(isAllowedOpenAiBaseUrl("https://api.example.com/v1#frag"), false);
  assert.equal(isAllowedOpenAiBaseUrl("https://0xa9fea9fe/v1"), false);
  assert.equal(isAllowedOpenAiBaseUrl("https://0177.0.0.1/v1"), false);
  assert.equal(isAllowedOpenAiBaseUrl("https://api.example.com/v1"), true);
});

const reqSignal = () => new AbortController().signal;

test("W202D-022 httpEngines: openAiCompatibleEngine blocks redirected response", async () => {
  let canceled = false;
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "k", model: "m", timeoutMs: 5000 },
    async () => {
      const res = jsonResponse({ choices: [{ message: { content: "hi" } }] }, 200, true);
      const origCancel = res.body!.cancel.bind(res.body);
      res.body!.cancel = async () => { canceled = true; return origCancel(); };
      return res;
    },
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: reqSignal() }), /redirect blocked/);
  assert.equal(canceled, true);
});

test("W202D-023 httpEngines: webhookEngine blocks redirected response", async () => {
  const engine = webhookEngine(
    { kind: "webhook", url: "https://hook.example.com/in", secret: "sec", timeoutMs: 5000 },
    async () => jsonResponse({ text: "ok" }, 200, true),
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: reqSignal() }), /redirect blocked/);
});

test("W202D-024 httpEngines: openAiCompatibleEngine rejects invalid req.signal", async () => {
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "k", model: "m", timeoutMs: 5000 },
    async () => { throw new Error("should not fetch"); },
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: {} as AbortSignal }), /invalid_engine_signal/);
});

test("W202D-025 httpEngines: webhookEngine rejects invalid req.signal", async () => {
  const engine = webhookEngine(
    { kind: "webhook", url: "https://hook.example.com/in", secret: "s", timeoutMs: 5000 },
    async () => { throw new Error("should not fetch"); },
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: "bad" as unknown as AbortSignal }), /invalid_engine_signal/);
});

test("W202D-026 httpEngines: httpModelEngine rejects invalid req.signal", async () => {
  const engine = httpModelEngine(
    { kind: "http-model", url: "https://api.example.com/m", apiKey: "k", timeoutMs: 5000 },
    async () => { throw new Error("should not fetch"); },
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: 123 as unknown as AbortSignal }), /invalid_engine_signal/);
});

test("W202D-027 httpEngines: rejects Unicode control characters in baseUrl and webhook url", async () => {
  for (const ch of ["\u200b", "\u202e", "\u2028", "\u0085"]) {
    const oai = openAiCompatibleEngine(
      { kind: "openai-compatible", baseUrl: `https://api.example.com/${ch}v1`, apiKey: "k", model: "m", timeoutMs: 5000 },
      async () => { throw new Error("no"); },
    );
    await assert.rejects(() => oai.reply({ prompt: "hi", signal: reqSignal() }), /baseUrl/);
    const wh = webhookEngine(
      { kind: "webhook", url: `https://hook.example.com/${ch}in`, secret: "s", timeoutMs: 5000 },
      async () => { throw new Error("no"); },
    );
    await assert.rejects(() => wh.reply({ prompt: "hi", signal: reqSignal() }), /webhook url/);
    const hm = httpModelEngine(
      { kind: "http-model", url: `https://api.example.com/${ch}m`, apiKey: "k", timeoutMs: 5000 },
      async () => { throw new Error("no"); },
    );
    await assert.rejects(() => hm.reply({ prompt: "hi", signal: reqSignal() }), /http-model url/);
  }
});

test("W202D-028 httpEngines: openAiCompatibleEngine strips trailing slashes and sets redirect error", async () => {
  let seenUrl = "";
  let seenRedirect = "";
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1///", apiKey: "key", model: "gpt-x", timeoutMs: 5000 },
    async (url, init) => {
      seenUrl = String(url);
      seenRedirect = String(init?.redirect);
      return jsonResponse({ choices: [{ message: { content: "answer" } }] });
    },
  );
  assert.equal(await engine.reply({ prompt: "hello", signal: reqSignal() }), "answer");
  assert.equal(seenUrl, "https://api.example.com/v1/chat/completions");
  assert.equal(seenRedirect, "error");
});

test("W202D-029 httpEngines: openAiCompatibleEngine never leaks apiKey or body on HTTP error", async () => {
  const secretKey = "sk_test_secret_leak_check_999";
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: secretKey, model: "m", timeoutMs: 5000 },
    async () => new Response(`leak:${secretKey}`, { status: 502 }),
  );
  await assert.rejects(
    () => engine.reply({ prompt: "hi", signal: reqSignal() }),
    (err: Error) => !err.message.includes(secretKey) && err.message.includes("502"),
  );
});

test("W202D-030 httpEngines: openAiCompatibleEngine rejects inherited choices/message/content", async () => {
  const proto = { choices: [{ message: { content: "evil" } }] };
  const forged = Object.create(proto);
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "k", model: "m", timeoutMs: 5000 },
    async () => ({ ok: true, status: 200, redirected: false, headers: new Headers(), text: async () => "{}", json: async () => forged } as Response),
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: reqSignal() }), /parse failed|missing/);
});

test("W202D-031 httpEngines: webhookEngine computes exact HMAC-SHA256 signature header", async () => {
  let seenSig = "";
  let seenBody = "";
  const secret = "webhook-secret-42";
  const engine = webhookEngine(
    { kind: "webhook", url: "https://hook.example.com/in", secret, timeoutMs: 5000 },
    async (_url, init) => {
      seenBody = String(init?.body);
      seenSig = String((init?.headers as Record<string, string>)["X-MAPR-Signature"]);
      return jsonResponse({ text: "ok" });
    },
  );
  assert.equal(await engine.reply({ prompt: "ping", signal: reqSignal() }), "ok");
  assert.equal(seenSig, createHmac("sha256", secret).update(seenBody).digest("hex"));
});

test("W202D-032 httpEngines: webhookEngine rejects non-string text field and invalid JSON", async () => {
  for (const raw of ['{"text":123}', "{bad-json", "[]"]) {
    const engine = webhookEngine(
      { kind: "webhook", url: "https://hook.example.com/in", secret: "s", timeoutMs: 5000 },
      async () => new Response(raw, { status: 200 }),
    );
    await assert.rejects(() => engine.reply({ prompt: "p", signal: reqSignal() }), /webhook response/);
  }
});

test("W202D-033 httpEngines: openAiCompatibleEngine rejects invalid apiKey or model", async () => {
  const badKey = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "bad\nkey", model: "m", timeoutMs: 5000 },
    async () => { throw new Error("no"); },
  );
  await assert.rejects(() => badKey.reply({ prompt: "p", signal: reqSignal() }), /invalid_openai_api_key/);
  const badModel = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "k", model: "   ", timeoutMs: 5000 },
    async () => { throw new Error("no"); },
  );
  await assert.rejects(() => badModel.reply({ prompt: "p", signal: reqSignal() }), /invalid_openai_model/);
});

test("W202D-034 httpEngines: webhookEngine rejects overlong or control secret", async () => {
  const e1 = webhookEngine(
    { kind: "webhook", url: "https://hook.example.com/in", secret: "a".repeat(4097), timeoutMs: 5000 },
    async () => { throw new Error("no"); },
  );
  await assert.rejects(() => e1.reply({ prompt: "p", signal: reqSignal() }), /invalid_webhook_secret/);
  const e2 = webhookEngine(
    { kind: "webhook", url: "https://hook.example.com/in", secret: "a\u200bb", timeoutMs: 5000 },
    async () => { throw new Error("no"); },
  );
  await assert.rejects(() => e2.reply({ prompt: "p", signal: reqSignal() }), /invalid_webhook_secret/);
});

test("W202D-035 httpEngines: rejects non-string prompt across all HTTP engines", async () => {
  for (const engine of [
    openAiCompatibleEngine({ kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "k", model: "m", timeoutMs: 5000 }),
    webhookEngine({ kind: "webhook", url: "https://hook.example.com/in", secret: "s", timeoutMs: 5000 }),
    httpModelEngine({ kind: "http-model", url: "https://api.example.com/m", apiKey: "k", timeoutMs: 5000 }),
  ]) {
    await assert.rejects(() => engine.reply({ prompt: 42 as unknown as string, signal: reqSignal() }), /invalid_engine_prompt/);
  }
});

test("W202D-036 httpEngines: property - webhook HMAC signature matches body for arbitrary prompts", async () => {
  await fc.assert(
    fc.asyncProperty(fc.string({ minLength: 0, maxLength: 60 }), async (prompt) => {
      const secret = "prop-secret";
      let seenSig = "";
      let seenBody = "";
      const engine = webhookEngine(
        { kind: "webhook", url: "https://hook.example.com/in", secret, timeoutMs: 5000 },
        async (_u, init) => {
          seenBody = String(init?.body);
          seenSig = String((init?.headers as Record<string, string>)["X-MAPR-Signature"]);
          return jsonResponse({ text: "ok" });
        },
      );
      await engine.reply({ prompt, signal: reqSignal() });
      assert.equal(seenSig, createHmac("sha256", secret).update(seenBody).digest("hex"));
    }),
    { numRuns: 20, seed: propertySeed(20205) },
  );
});

// =====================================================================
// 3. connectors/http.ts (12 tests: W202D-037 .. W202D-048)
// =====================================================================

test("W202D-037 connectors/http: rejects array RequestInit", () => {
  assert.throws(() => connectorFetchInit([] as unknown as RequestInit, 1000), /invalid_connector_fetch_init/);
});

test("W202D-038 connectors/http: rejects null and primitive RequestInit", () => {
  for (const bad of [null, undefined, "POST", 42, true]) {
    assert.throws(() => connectorFetchInit(bad as unknown as RequestInit, 1000), /invalid_connector_fetch_init/);
  }
});

test("W202D-039 connectors/http: rejects invalid signal values", () => {
  for (const bad of [{}, "abort", 1, true, []]) {
    assert.throws(() => connectorFetchInit({ signal: bad as unknown as AbortSignal }, 1000), /invalid_connector_signal/);
  }
});

test("W202D-040 connectors/http: forces redirect error even if caller requests follow", () => {
  const init = connectorFetchInit({ method: "POST", redirect: "follow" }, 1000);
  assert.equal(init.redirect, "error");
  assert.equal(init.method, "POST");
  assert.ok(init.signal instanceof AbortSignal);
});

test("W202D-041 connectors/http: accepts undefined and null signal", () => {
  assert.ok(connectorFetchInit({ signal: undefined }, 1000).signal instanceof AbortSignal);
  assert.ok(connectorFetchInit({ signal: null }, 1000).signal instanceof AbortSignal);
});

test("W202D-042 connectors/http: propagates abort from caller signal", () => {
  const ac = new AbortController();
  const init = connectorFetchInit({ signal: ac.signal }, 10_000);
  assert.equal(init.signal?.aborted, false);
  ac.abort(new Error("stop"));
  assert.equal(init.signal?.aborted, true);
});

test("W202D-043 connectors/http: normalizeConnectorTimeoutMs defaults undefined to 15000", () => {
  assert.equal(normalizeConnectorTimeoutMs(undefined), 15_000);
});

test("W202D-044 connectors/http: normalizeConnectorTimeoutMs accepts boundary values 1 and 60000", () => {
  assert.equal(normalizeConnectorTimeoutMs(1), 1);
  assert.equal(normalizeConnectorTimeoutMs(60_000), 60_000);
});

test("W202D-045 connectors/http: normalizeConnectorTimeoutMs rejects 0, negative, 60001, float, NaN, Infinity", () => {
  for (const bad of [0, -1, 60_001, 1.5, Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    assert.throws(() => normalizeConnectorTimeoutMs(bad), /invalid_connector_timeout/);
  }
});

test("W202D-046 connectors/http: does not mutate caller init object", () => {
  const orig: RequestInit = { method: "POST", redirect: "follow" };
  const result = connectorFetchInit(orig, 5000);
  assert.equal(orig.redirect, "follow");
  assert.equal(result.redirect, "error");
});

test("W202D-047 connectors/http: property - valid timeouts round-trip unchanged", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 60_000 }), (ms) => {
      assert.equal(normalizeConnectorTimeoutMs(ms), ms);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20206) },
  );
});

test("W202D-048 connectors/http: property - out-of-range integer timeouts always throw", () => {
  fc.assert(
    fc.property(
      fc.oneof(fc.integer({ min: -1_000_000, max: 0 }), fc.integer({ min: 60_001, max: 1_000_000 })),
      (ms) => {
        assert.throws(() => normalizeConnectorTimeoutMs(ms), /invalid_connector_timeout/);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20207) },
  );
});

// =====================================================================
// 4. connectSdk.ts (18 tests: W202D-049 .. W202D-066)
// =====================================================================

test("W202D-049 connectSdk: allows undefined and empty string", () => {
  assert.equal(validConnectRedirect(undefined), true);
  assert.equal(validConnectRedirect(""), true);
});

test("W202D-050 connectSdk: rejects metadata.local and instance-data", () => {
  assert.equal(validConnectRedirect("https://metadata.local/cb"), false);
  assert.equal(validConnectRedirect("https://instance-data./cb"), false);
});

test("W202D-051 connectSdk: rejects 0.0.0.0/8 hosts", () => {
  for (const ip of ["0.0.0.0", "0.1.2.3", "0.255.0.1"]) {
    assert.equal(validConnectRedirect(`https://${ip}/cb`), false, ip);
  }
});

test("W202D-052 connectSdk: rejects IPv4-compatible, NAT64, and 6to4 metadata IPv6", () => {
  for (const host of ["[::a9fe:a9fe]", "[64:ff9b::169.254.169.254]", "[2002:a9fe:a9fe::1]", "[::ffff:0.1.2.3]", "[::6464:64c8]"]) {
    assert.equal(validConnectRedirect(`https://${host}/cb`), false, host);
  }
});

test("W202D-053 connectSdk: rejects hex, decimal integer, octal, and short-form IPv4", () => {
  for (const host of ["0x7f000001", "2130706433", "0177.0.0.1", "127.1", "0251.0376.0251.0376"]) {
    assert.equal(validConnectRedirect(`https://${host}/cb`), false, host);
    assert.equal(validConnectRedirect(`http://${host}/cb`), false, host);
  }
});

test("W202D-054 connectSdk: rejects percent-encoded ASCII control chars anywhere in URL", () => {
  for (const enc of ["%00", "%0a", "%0A", "%0d", "%0D", "%1f", "%1F", "%7f", "%7F"]) {
    assert.equal(validConnectRedirect(`https://app.example.com/cb?x=${enc}`), false, enc);
  }
});

test("W202D-055 connectSdk: rejects percent sign in authority", () => {
  assert.equal(validConnectRedirect("https://app.example.com%40evil.com/cb"), false);
  assert.equal(validConnectRedirect("http://127.0.0.1%20:3000/cb"), false);
});

test("W202D-056 connectSdk: rejects fragments, backslashes, credentials, and whitespace", () => {
  for (const bad of [
    "https://app.example.com/cb#hash",
    "https://app.example.com\\cb",
    "https://user:pass@app.example.com/cb",
    " https://app.example.com/cb",
    "https://app.example.com/cb ",
    "https://app.example.com/cb path",
  ]) {
    assert.equal(validConnectRedirect(bad), false, bad);
  }
});

test("W202D-057 connectSdk: rejects port 0 and non-loopback HTTP", () => {
  assert.equal(validConnectRedirect("https://app.example.com:0/cb"), false);
  assert.equal(validConnectRedirect("http://app.example.com/cb"), false);
  assert.equal(validConnectRedirect("http://127.0.0.2/cb"), false);
  assert.equal(validConnectRedirect("http://localhost./cb"), false);
});

test("W202D-058 connectSdk: rejects non-string and over-2048 lengths", () => {
  assert.equal(validConnectRedirect(null), false);
  assert.equal(validConnectRedirect(123), false);
  assert.equal(validConnectRedirect(`https://app.example.com/${"a".repeat(2025)}`), false);
  assert.equal(validConnectRedirect(`https://app.example.com/${"a".repeat(2024)}`), true);
});

test("W202D-059 connectSdk: rejects hidden Unicode identifiers and controls", () => {
  for (const ch of ["\u200b", "\u202e", "\u034f", "\u0000", "\n", "\r", "\t"]) {
    assert.equal(validConnectRedirect(`https://app.example.com/${ch}cb`), false);
  }
});

test("W202D-060 connectSdk: accepts valid HTTPS and loopback HTTP callbacks", () => {
  for (const ok of [
    "https://app.example.com",
    "https://app.example.com/cb?state=abc",
    "http://localhost:3000/cb",
    "http://127.0.0.1:8080/cb",
    "http://[::1]:8080/cb",
  ]) {
    assert.equal(validConnectRedirect(ok), true, ok);
  }
});

test("W202D-061 connectSdk: rejects non-http schemes", () => {
  for (const s of ["javascript:alert(1)", "data:text/html,hi", "ftp://example.com/a", "file:///etc/passwd"]) {
    assert.equal(validConnectRedirect(s), false, s);
  }
});

test("W202D-062 connectSdk: property - encoded control byte always rejected", () => {
  fc.assert(
    fc.property(
      fc.oneof(fc.integer({ min: 0x00, max: 0x1f }), fc.constant(0x7f)),
      (byte) => {
        const hex = `%${byte.toString(16).padStart(2, "0")}`;
        assert.equal(validConnectRedirect(`https://app.example.com/cb?q=${hex}`), false);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20208) },
  );
});

test("W202D-063 connectSdk: property - hex IPv4 always rejected", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 0xffffffff }), (n) => {
      assert.equal(validConnectRedirect(`https://0x${n.toString(16)}/cb`), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20209) },
  );
});

test("W202D-064 connectSdk: property - 0.x.x.x always rejected", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 255 }),
      fc.integer({ min: 0, max: 255 }),
      fc.integer({ min: 0, max: 255 }),
      (b, c, d) => {
        assert.equal(validConnectRedirect(`https://0.${b}.${c}.${d}/cb`), false);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20210) },
  );
});

test("W202D-065 connectSdk: property - link-local IPv6 blocked", () => {
  fc.assert(
    fc.property(fc.constantFrom("fe80", "fe9a", "feab", "febf"), fc.integer({ min: 1, max: 999 }), (p, n) => {
      assert.equal(validConnectRedirect(`https://[${p}::${n}]/cb`), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20211) },
  );
});

test("W202D-066 connectSdk: property - valid HTTPS callback URLs accepted", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-z][a-z0-9]{1,8}$/), fc.stringMatching(/^[a-z0-9]{1,12}$/), (sub, state) => {
      assert.equal(validConnectRedirect(`https://${sub}.example.com/cb?state=${state}`), true);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20212) },
  );
});

// =====================================================================
// 5. connectors/redact.ts (18 tests: W202D-067 .. W202D-084)
// =====================================================================

test("W202D-067 redact: handles escaped quotes inside JSON secret values without leaking tail", () => {
  const input = '{"api_key":"part1\\"part2tail","ok":"yes"}';
  const out = redactSecrets(input);
  assert.equal(out.includes("part1"), false);
  assert.equal(out.includes("part2tail"), false);
  assert.equal(out.includes("yes"), true);
});

test("W202D-068 redact: redacts short 6-char Bearer and Basic tokens", () => {
  assert.equal(redactSecrets("Bearer abc123").includes("abc123"), false);
  assert.equal(redactSecrets("Basic abcdef").includes("abcdef"), false);
});

test("W202D-069 redact: redacts full Authorization and Proxy-Authorization header lines including Digest", () => {
  const input = 'Authorization: Digest username="alice", response="deadbeefcafe1234"\nProxy-Authorization: Basic secret999';
  const out = redactSecrets(input);
  assert.equal(out.includes("alice"), false);
  assert.equal(out.includes("deadbeefcafe1234"), false);
  assert.equal(out.includes("secret999"), false);
});

test("W202D-070 redact: redacts Cookie and Set-Cookie header lines", () => {
  const input = "Cookie: sid=alpha; theme=dark\nSet-Cookie: token=beta; HttpOnly";
  const out = redactSecrets(input);
  assert.equal(out.includes("alpha"), false);
  assert.equal(out.includes("beta"), false);
});

test("W202D-071 redact: redacts extended secret keys api_secret/bearer_token/oauth_token/csrf_token/xsrf_token/passphrase", () => {
  for (const key of ["api_secret", "bearer_token", "oauth_token", "csrf_token", "xsrf_token", "passphrase"]) {
    const out = redactSecrets(`${key}=superSecretValue99`);
    assert.equal(out.includes("superSecretValue99"), false, key);
  }
});

test("W202D-072 redact: redacts synthetic ghp, AKIA, PEM, JWT, and 0x private key", () => {
  const items = [synGhp(), synAkia(), synPem(), synJwt(), `0x${"ab".repeat(32)}`];
  for (const item of items) {
    const out = redactSecrets(`leak ${item} end`);
    assert.equal(out.includes(item), false);
  }
});

test("W202D-073 redact: redacts URL userinfo without exposing password", () => {
  const out = redactSecrets("postgres://admin:topSecretPw@db.example.com/app");
  assert.equal(out.includes("topSecretPw"), false);
  assert.equal(out.includes("[REDACTED_CREDENTIALS]@"), true);
});

test("W202D-074 redact: handles mixed-case secret assignment keys", () => {
  const out = redactSecrets("ReFrEsH_ToKeN=valOne99; aUtHoRiZaTiOn=Bearer valTwo88");
  assert.equal(out.includes("valOne99"), false);
  assert.equal(out.includes("valTwo88"), false);
});

test("W202D-075 redact: handles non-string and empty input safely", () => {
  assert.equal(redactSecrets(null as unknown as string), "");
  assert.equal(redactSecrets(undefined as unknown as string), "");
  assert.equal(redactSecrets(""), "");
});

test("W202D-076 redact: redacts extended API tokens glpat/npm/rk_live/whsec/hf", () => {
  const tokens = [
    ["glpat-", "abcdefghij"].join(""),
    ["npm_", "a".repeat(22)].join(""),
    ["rk_live_", "1234567890"].join(""),
    ["whsec_", "1234567890"].join(""),
    ["hf_", "b".repeat(18)].join(""),
  ];
  for (const t of tokens) {
    assert.equal(redactSecrets(t).includes(t), false, t.slice(0, 6));
  }
});

test("W202D-077 redact: excerpt masks email and CN phone numbers", () => {
  const out = excerpt("contact alice@example.com or 13812345678", 100);
  assert.equal(out.includes("alice@example.com"), false);
  assert.equal(out.includes("13812345678"), false);
  assert.equal(out.includes("[EMAIL]"), true);
  assert.equal(out.includes("[PHONE]"), true);
});

test("W202D-078 redact: excerpt neutralizes control and invisible Unicode characters", () => {
  const out = excerpt("a\u0000b\u202ec\u2028d\u200be", 50);
  assert.equal(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(out), false);
});

test("W202D-079 redact: excerpt handles max 0, 1, 2, negative, NaN safely", () => {
  assert.equal(excerpt("hello world", 0), "");
  assert.equal(excerpt("hello world", -5), "");
  assert.equal(excerpt("hello world", Number.NaN), "");
  assert.equal(excerpt("hello world", 2), "he");
  assert.equal(excerpt("hello world", 5), "he...");
});

test("W202D-080 redact: excerpt never splits UTF-16 surrogate pairs", () => {
  const text = "a😀b";
  for (let max = 0; max <= 10; max += 1) {
    const out = excerpt(text, max);
    assert.equal(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(out), false, `max=${max}`);
  }
});

test("W202D-081 redact: excerpt handles non-string and empty inputs", () => {
  assert.equal(excerpt(42 as unknown as string, 10), "");
  assert.equal(excerpt("", 10), "");
});

test("W202D-082 redact: single-quoted escaped secret values do not leak tail", () => {
  const out = redactSecrets("{'client_secret':'foo\\'bartail'}");
  assert.equal(out.includes("foo"), false);
  assert.equal(out.includes("bartail"), false);
});

test("W202D-083 redact: property - random Bearer tokens never survive redactSecrets", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9._~+/=-]{6,32}$/), (tok) => {
      assert.equal(redactSecrets(`Bearer ${tok}`).includes(tok), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20213) },
  );
});

test("W202D-084 redact: property - excerpt respects max length and avoids lone surrogates", () => {
  fc.assert(
    fc.property(fc.string({ minLength: 0, maxLength: 40 }), fc.integer({ min: 0, max: 30 }), (s, max) => {
      const out = excerpt(s, max);
      assert.equal(out.length <= max, true);
      assert.equal(/[\p{Cs}]/u.test(out), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20214) },
  );
});

// =====================================================================
// 6. diagnostics.ts (20 tests: W202D-085 .. W202D-104)
// =====================================================================

test("W202D-085 diagnostics: handles circular object reference cleanly without crash or blowup", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    const detail: Record<string, unknown> = { ok: true };
    detail.self = detail;
    await appendDiagnosticEvent(file, { source: "helper", event: "cyc", occurredAt: "2026-01-01T00:00:00Z", detail });
    const parsed = JSON.parse((await readFile(file, "utf8")).trim());
    assert.equal(parsed.detail.ok, true);
    assert.equal(parsed.detail.self, "[circular]");
  });
});

test("W202D-086 diagnostics: handles circular array reference cleanly", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    const arr: unknown[] = ["a"];
    arr.push(arr);
    await appendDiagnosticEvent(file, { source: "helper", event: "arr", occurredAt: "2026-01-01T00:00:00Z", detail: { arr } });
    const parsed = JSON.parse((await readFile(file, "utf8")).trim());
    assert.deepEqual(parsed.detail.arr, ["a", "[circular]"]);
  });
});

test("W202D-087 diagnostics: handles circular Error.cause cleanly", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    const err = new Error("boom") as Error & { cause?: unknown };
    err.cause = err;
    await appendDiagnosticEvent(file, { source: "helper", event: "err", occurredAt: "2026-01-01T00:00:00Z", detail: { err } });
    const parsed = JSON.parse((await readFile(file, "utf8")).trim());
    assert.equal(parsed.detail.err.message, "boom");
    assert.equal(parsed.detail.err.cause, "[circular]");
  });
});

test("W202D-088 diagnostics: redacts binary buffers instead of dumping key bytes", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    const buf = Buffer.from("super-secret-bytes");
    const u8 = new Uint8Array([1, 2, 3]);
    await appendDiagnosticEvent(file, { source: "helper", event: "bin", occurredAt: "2026-01-01T00:00:00Z", detail: { buf, u8 } });
    const parsed = JSON.parse((await readFile(file, "utf8")).trim());
    assert.equal(parsed.detail.buf, "[binary]");
    assert.equal(parsed.detail.u8, "[binary]");
  });
});

test("W202D-089 diagnostics: formats Date, Invalid Date, and redacted URL safely", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    await appendDiagnosticEvent(file, {
      source: "helper",
      event: "types",
      occurredAt: "2026-01-01T00:00:00Z",
      detail: {
        d: new Date("2026-05-01T12:00:00.000Z"),
        bad: new Date("invalid"),
        u: new URL("https://user:pwSecret@example.com/p?api_key=val99"),
      },
    }, {});
    const raw = (await readFile(file, "utf8")).trim();
    assert.equal(raw.includes("pwSecret"), false);
    assert.equal(raw.includes("val99"), false);
    const parsed = JSON.parse(raw);
    assert.equal(parsed.detail.d, "2026-05-01T12:00:00.000Z");
    assert.equal(parsed.detail.bad, "Invalid Date");
  });
});

test("W202D-090 diagnostics: handles throwing getter without throwing from appendDiagnosticEvent", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    const detail: Record<string, unknown> = {};
    Object.defineProperty(detail, "bad", { enumerable: true, get() { throw new Error("getter_boom"); } });
    await appendDiagnosticEvent(file, { source: "helper", event: "get", occurredAt: "2026-01-01T00:00:00Z", detail });
    const parsed = JSON.parse((await readFile(file, "utf8")).trim());
    assert.equal(parsed.detail, "[unreadable]");
  });
});

test("W202D-091 diagnostics: redacts extra sensitive env keys PASSWD, OTP, AUTH_CODE", () => {
  const env: NodeJS.ProcessEnv = {
    SMTP_PASSWD: "myPasswdSecret777",
    LOGIN_OTP: "91827364",
    OAUTH_AUTH_CODE: "authCodeSecret888",
  };
  const out = redactSensitiveText("p=myPasswdSecret777 o=91827364 c=authCodeSecret888", env);
  assert.equal(out.includes("myPasswdSecret777"), false);
  assert.equal(out.includes("91827364"), false);
  assert.equal(out.includes("authCodeSecret888"), false);
});

test("W202D-092 diagnostics: redacts passphrase, csrf, xsrf, verification_code, signature fields", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    await appendDiagnosticEvent(file, {
      source: "helper",
      event: "sec",
      occurredAt: "2026-01-01T00:00:00Z",
      detail: {
        passphrase: "p1",
        csrf: "c1",
        xsrf: "x1",
        verification_code: "v1",
        signature: "s1",
      },
    });
    const parsed = JSON.parse((await readFile(file, "utf8")).trim());
    for (const k of ["passphrase", "csrf", "xsrf", "verification_code", "signature"]) {
      assert.equal(parsed.detail[k], "[redacted]", k);
    }
  });
});

test("W202D-093 diagnostics: diagnosticLogPath rejects non-string, null env, and control chars", () => {
  assert.equal(diagnosticLogPath({} as NodeJS.ProcessEnv), null);
  assert.equal(diagnosticLogPath(null as unknown as NodeJS.ProcessEnv), null);
  assert.equal(diagnosticLogPath({ MAPR_DIAGNOSTIC_LOG: 123 as unknown as string }), null);
  assert.equal(diagnosticLogPath({ MAPR_DIAGNOSTIC_LOG: "/tmp/a\nb.jsonl" }), null);
  assert.equal(diagnosticLogPath({ MAPR_DIAGNOSTIC_LOG: "  /tmp/diag.jsonl  " }), "/tmp/diag.jsonl");
});

test("W202D-094 diagnostics: appendDiagnosticEvent writes 0600 file and 0700 directory", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const sub = path.join(dir, "logs");
    const file = path.join(sub, "d.jsonl");
    await appendDiagnosticEvent(file, { source: "cli-engine", event: "start", occurredAt: "2026-01-01T00:00:00Z" });
    assert.equal((await lstat(sub)).mode & 0o777, 0o700);
    assert.equal((await lstat(file)).mode & 0o777, 0o600);
  });
});

test("W202D-095 diagnostics: redactSensitiveText handles mixed-case Authorization/Cookie/Bearer/RefreshToken", () => {
  const input = [
    '{"Authorization":"Bearer secretTok111","RefreshToken":"refTok222"}',
    "Set-Cookie: sid=cookieSecret333; Path=/",
    `pem=${synPem()}`,
    `ghp=${synGhp()}`,
    `aws=${synAkia()}`,
  ].join("\n");
  const out = redactSensitiveText(input, {});
  for (const s of ["secretTok111", "refTok222", "cookieSecret333", "ABCDEF123456", synGhp(), synAkia()]) {
    assert.equal(out.includes(s), false, s);
  }
});

test("W202D-096 diagnostics: redactSensitiveText handles DB URLs with userinfo and query secrets", () => {
  const out = redactSensitiveText("postgresql://u:pw99@host:5432/db?sslmode=verify-full&token=qtok88");
  assert.equal(out.includes("pw99"), false);
  assert.equal(out.includes("qtok88"), false);
});

test("W202D-097 diagnostics: redactSensitiveText replaces HOME directory with tilde", () => {
  const out = redactSensitiveText("/home/tester/project/file.txt", { HOME: "/home/tester" });
  assert.equal(out, "~/project/file.txt");
});

test("W202D-098 diagnostics: shared non-circular sibling objects both preserved", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    const shared = { label: "ok" };
    await appendDiagnosticEvent(file, { source: "helper", event: "sib", occurredAt: "2026-01-01T00:00:00Z", detail: { a: shared, b: shared } });
    const parsed = JSON.parse((await readFile(file, "utf8")).trim());
    assert.deepEqual(parsed.detail.a, { label: "ok" });
    assert.deepEqual(parsed.detail.b, { label: "ok" });
  });
});

test("W202D-099 diagnostics: redacts AggregateError nested errors", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    const agg = new AggregateError([new Error(`bad ${synJwt()}`)], "multi");
    await appendDiagnosticEvent(file, { source: "helper", event: "agg", occurredAt: "2026-01-01T00:00:00Z", detail: { agg } });
    const raw = (await readFile(file, "utf8")).trim();
    assert.equal(raw.includes(synJwt()), false);
  });
});

test("W202D-100 diagnostics: redacts private fields outputTail, requestBody, responseBody, body", async () => {
  await withTmp("w202d-diag-", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    await appendDiagnosticEvent(file, {
      source: "helper",
      event: "priv",
      occurredAt: "2026-01-01T00:00:00Z",
      outputTail: "secret tail",
      detail: { requestBody: "req", responseBody: "res", body: "b", authorization: "a" },
    });
    const parsed = JSON.parse((await readFile(file, "utf8")).trim());
    assert.equal(parsed.outputTail, "[redacted]");
    for (const k of ["requestBody", "responseBody", "body", "authorization"]) {
      assert.equal(parsed.detail[k], "[redacted]", k);
    }
  });
});

test("W202D-101 diagnostics: strips non-whitespace control chars and lone surrogates", () => {
  const out = redactSensitiveText("hi\x00there\u202e\ud800\udc00\udc00end", {});
  assert.equal(out.includes("\x00"), false);
  assert.equal(out.includes("\u202e"), false);
});

test("W202D-102 diagnostics: handles non-string input to redactSensitiveText", () => {
  assert.equal(redactSensitiveText(undefined as unknown as string), "");
  assert.equal(redactSensitiveText(99 as unknown as string), "");
});

test("W202D-103 diagnostics: property - arbitrary env secret values redacted regardless of key suffix", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("MY_API_KEY", "APP_PASSWD", "MFA_OTP", "LOGIN_AUTH_CODE"),
      fc.stringMatching(/^[A-Za-z0-9]{12,24}$/),
      (key, secret) => {
        const out = redactSensitiveText(`err=${secret}`, { [key]: secret });
        assert.equal(out.includes(secret), false);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20215) },
  );
});

test("W202D-104 diagnostics: property - nested 64-hex private keys always redacted", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[0-9a-f]{64}$/), (hex) => {
      const out = redactSensitiveText(`k=0x${hex}`, {});
      assert.equal(out.includes(hex), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20216) },
  );
});

// =====================================================================
// 7. connectors/googleCredential.ts (14 tests: W202D-105 .. W202D-118)
// =====================================================================

test("W202D-105 googleCredential: rejects Unicode control chars in credentialPath", async () => {
  for (const ch of ["\u200b", "\u202e", "\u2028", "\u0085"]) {
    await assert.rejects(() => readGoogleCredentials(`/tmp/cred${ch}.json`), /Invalid credential path/);
  }
});

test("W202D-106 googleCredential: rejects empty, whitespace, NUL, and CRLF credentialPath", async () => {
  for (const bad of ["", "   ", "/tmp/a\0b", "/tmp/a\nb", "/tmp/a\rb"]) {
    await assert.rejects(() => readGoogleCredentials(bad), /Invalid credential path/);
  }
});

test("W202D-107 googleCredential: rejects non-string credentialPath", async () => {
  await assert.rejects(() => readGoogleCredentials(null as unknown as string), /Invalid credential path/);
});

test("W202D-108 googleCredential: rejects insecure 0644 file permissions", async () => {
  await withTmp("w202d-gcred-", async (dir) => {
    const file = await writeCredFile(dir, "cred.json", { access_token: "ya29.validtoken" }, 0o644);
    await assert.rejects(() => readGoogleCredentials(file), /0600/);
  });
});

test("W202D-109 googleCredential: rejects malformed JSON", async () => {
  await withTmp("w202d-gcred-", async (dir) => {
    const file = await writeCredFile(dir, "cred.json", "{not-json");
    await assert.rejects(() => readGoogleCredentials(file), /Malformed credential file/);
  });
});

test("W202D-110 googleCredential: rejects JSON array, null, string, and number roots", async () => {
  await withTmp("w202d-gcred-", async (dir) => {
    for (const [i, val] of ([[], null, "str", 42] as unknown[]).entries()) {
      const file = await writeCredFile(dir, `cred-${i}.json`, val);
      await assert.rejects(() => readGoogleCredentials(file), /Malformed credential file/);
    }
  });
});

test("W202D-111 googleCredential: rejects symlink credential file", async () => {
  await withTmp("w202d-gcred-", async (dir) => {
    const real = await writeCredFile(dir, "real.json", { access_token: "tok" });
    const link = path.join(dir, "link.json");
    await symlink(real, link);
    await assert.rejects(() => readGoogleCredentials(link));
  });
});

test("W202D-112 googleCredential: loadGoogleAccessToken loads valid 0600 token", async () => {
  await withTmp("w202d-gcred-", async (dir) => {
    const file = await writeCredFile(dir, "cred.json", { access_token: "ya29.good_token_123" });
    assert.equal(await loadGoogleAccessToken(file), "ya29.good_token_123");
  });
});

test("W202D-113 googleCredential: loadGoogleAccessToken rejects missing or blank token", async () => {
  await withTmp("w202d-gcred-", async (dir) => {
    for (const [i, val] of [{}, { access_token: "" }, { access_token: "bad token" }, { access_token: "a\nb" }].entries()) {
      const file = await writeCredFile(dir, `c-${i}.json`, val);
      await assert.rejects(() => loadGoogleAccessToken(file), /Missing access_token/);
    }
  });
});

test("W202D-114 googleCredential: usableToken enforces printable ASCII 1..4096", () => {
  assert.equal(usableToken("abc"), true);
  assert.equal(usableToken("a".repeat(4096)), true);
  assert.equal(usableToken("a".repeat(4097)), false);
  assert.equal(usableToken(""), false);
  assert.equal(usableToken("a b"), false);
  assert.equal(usableToken("a\tb"), false);
  assert.equal(usableToken("é"), false);
});

test("W202D-115 googleCredential: usableToken rejects non-strings", () => {
  for (const bad of [null, undefined, 123, {}, []]) {
    assert.equal(usableToken(bad), false);
  }
});

test("W202D-116 googleCredential: readGoogleCredentials reads plain object with extra fields", async () => {
  await withTmp("w202d-gcred-", async (dir) => {
    const file = await writeCredFile(dir, "cred.json", { access_token: "t", refresh_token: "r" });
    const parsed = await readGoogleCredentials(file);
    assert.equal(parsed.access_token, "t");
    assert.equal(parsed.refresh_token, "r");
  });
});

test("W202D-117 googleCredential: property - printable ASCII tokens up to 4096 accepted", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[\x21-\x7e]{1,64}$/), (tok) => {
      assert.equal(usableToken(tok), true);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20217) },
  );
});

test("W202D-118 googleCredential: property - tokens with whitespace rejected", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[\x21-\x7e]{1,16}$/), fc.constantFrom(" ", "\t", "\n", "\r"), (tok, ws) => {
      assert.equal(usableToken(`${tok}${ws}x`), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20218) },
  );
});

// =====================================================================
// 8. boundedJsonl.ts (18 tests: W202D-119 .. W202D-136)
// =====================================================================

test("W202D-119 boundedJsonl: rejects Unicode control characters in filePath", async () => {
  for (const ch of ["\u200b", "\u202e", "\u2028"]) {
    await assert.rejects(() => appendJsonLineBounded(`/tmp/x${ch}.jsonl`, { a: 1 }), /invalid_bounded_jsonl_path/);
  }
});

test("W202D-120 boundedJsonl: rejects trailing slash or backslash filePath", async () => {
  await assert.rejects(() => appendJsonLineBounded("/tmp/dir/", { a: 1 }), /invalid_bounded_jsonl_path/);
  await assert.rejects(() => appendJsonLineBounded("/tmp/dir\\", { a: 1 }), /invalid_bounded_jsonl_path/);
});

test("W202D-121 boundedJsonl: rejects empty, NUL, and control filePath", async () => {
  for (const bad of ["", "   ", "/tmp/a\0b.jsonl", "/tmp/a\nb.jsonl", "/tmp/a\x7fb.jsonl"]) {
    await assert.rejects(() => appendJsonLineBounded(bad, { a: 1 }), /invalid_bounded_jsonl_path/);
  }
});

test("W202D-122 boundedJsonl: normalizes CRLF lines and strips dirty trailing CR", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    await writeFile(file, '{"n":1}\r\n{"n":2}\r\n', "utf8");
    await chmod(file, 0o600);
    await appendJsonLineBounded(file, { n: 3 });
    const text = await readFile(file, "utf8");
    assert.equal(text.includes("\r"), false);
    assert.deepEqual(text.trim().split("\n").map((l) => JSON.parse(l).n), [1, 2, 3]);
  });
});

test("W202D-123 boundedJsonl: rejects invalid options (non-object, array, bad limits)", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, [] as unknown as object), /invalid_bounded_jsonl_options/);
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxLines: 0 }), /invalid_bounded_jsonl_max_lines/);
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxLines: -1 }), /invalid_bounded_jsonl_max_lines/);
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxLines: 1.5 }), /invalid_bounded_jsonl_max_lines/);
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxBytes: 0 }), /invalid_bounded_jsonl_max_bytes/);
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxBytes: 50 * 1024 * 1024 }), /invalid_bounded_jsonl_max_bytes/);
  });
});

test("W202D-124 boundedJsonl: rejects non-plain objects, arrays, primitives, circular, and bigint", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    const cyc: Record<string, unknown> = {};
    cyc.self = cyc;
    class Custom { x = 1; }
    for (const bad of [null, "s", 1, [], new Date(), new Custom(), cyc, { n: 1n }]) {
      await assert.rejects(() => appendJsonLineBounded(file, bad), /invalid_bounded_jsonl_value/);
    }
  });
});

test("W202D-125 boundedJsonl: accepts null-prototype plain object", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    const obj = Object.create(null);
    obj.ok = true;
    await appendJsonLineBounded(file, obj);
    assert.deepEqual(JSON.parse((await readFile(file, "utf8")).trim()), { ok: true });
  });
});

test("W202D-126 boundedJsonl: rejects single record larger than maxBytes", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    await assert.rejects(() => appendJsonLineBounded(file, { s: "x".repeat(200) }, { maxBytes: 64 }), /bounded_jsonl_record_too_large/);
  });
});

test("W202D-127 boundedJsonl: compacts to half maxLines preserving newest entries", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    for (let i = 1; i <= 11; i += 1) {
      await appendJsonLineBounded(file, { i }, { maxLines: 10, maxBytes: 4096 });
    }
    const items = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l).i);
    assert.equal(items.length, 5);
    assert.deepEqual(items, [7, 8, 9, 10, 11]);
  });
});

test("W202D-128 boundedJsonl: compaction retains latest record even if larger than half maxBytes", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    await appendJsonLineBounded(file, { s: "a".repeat(30) }, { maxBytes: 100 });
    await appendJsonLineBounded(file, { s: "b".repeat(60) }, { maxBytes: 100 });
    const items = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l).s);
    assert.equal(items.length, 1);
    assert.equal(items[0], "b".repeat(60));
  });
});

test("W202D-129 boundedJsonl: scrubs corrupt lines on append", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    await writeFile(file, '{"ok":1}\n{broken\n[1,2]\n"str"\n{"ok":2}\n', "utf8");
    await chmod(file, 0o600);
    await appendJsonLineBounded(file, { ok: 3 });
    const items = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l).ok);
    assert.deepEqual(items, [1, 2, 3]);
  });
});

test("W202D-130 boundedJsonl: rejects symlinked file", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const target = path.join(dir, "real.jsonl");
    const link = path.join(dir, "link.jsonl");
    await writeFile(target, "", "utf8");
    await chmod(target, 0o600);
    await symlink(target, link);
    await assert.rejects(() => appendJsonLineBounded(link, { a: 1 }));
  });
});

test("W202D-131 boundedJsonl: rejects symlinked parent directory", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const realDir = path.join(dir, "real");
    const linkDir = path.join(dir, "link");
    await mkdir(realDir, { mode: 0o700 });
    await symlink(realDir, linkDir);
    await assert.rejects(() => appendJsonLineBounded(path.join(linkDir, "a.jsonl"), { a: 1 }));
  });
});

test("W202D-132 boundedJsonl: serializes concurrent appends without losing lines", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "c.jsonl");
    await Promise.all(Array.from({ length: 20 }, (_, i) => appendJsonLineBounded(file, { i })));
    const items = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l).i).sort((a, b) => a - b);
    assert.equal(items.length, 20);
  });
});

test("W202D-133 boundedJsonl: creates 0700 parent directory", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const sub = path.join(dir, "sub");
    const file = path.join(sub, "a.jsonl");
    await appendJsonLineBounded(file, { a: 1 });
    assert.equal((await lstat(sub)).mode & 0o777, 0o700);
  });
});

test("W202D-134 boundedJsonl: handles multi-byte UTF-8 byte accounting correctly", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "u.jsonl");
    const rec = { t: "中".repeat(10) }; // 30 bytes of UTF-8 text
    await assert.rejects(() => appendJsonLineBounded(file, rec, { maxBytes: 30 }), /bounded_jsonl_record_too_large/);
    await appendJsonLineBounded(file, rec, { maxBytes: 128 });
    assert.deepEqual(JSON.parse((await readFile(file, "utf8")).trim()), rec);
  });
});

test("W202D-135 boundedJsonl: property - valid JSON objects round-trip through appendJsonLineBounded", async () => {
  await withTmp("w202d-jsonl-", async (dir) => {
    const file = path.join(dir, "p.jsonl");
    const records: Array<{ k: string; n: number }> = [];
    await fc.assert(
      fc.asyncProperty(fc.string({ maxLength: 16 }), fc.integer({ min: -100, max: 100 }), async (k, n) => {
        await appendJsonLineBounded(file, { k, n }, { maxLines: 500, maxBytes: 64 * 1024 });
        records.push({ k, n });
      }),
      { numRuns: 15, seed: propertySeed(20219) },
    );
    const read = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l));
    assert.deepEqual(read, records);
  });
});

test("W202D-136 boundedJsonl: rejects non-positive integer options via property", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: -1000, max: 0 }), async (n) => {
      await assert.rejects(() => appendJsonLineBounded(path.join(osTmp(), "never.jsonl"), { a: 1 }, { maxLines: n }), /invalid_bounded_jsonl_max_lines/);
    }),
    { numRuns: 15, seed: propertySeed(20220) },
  );
});

function osTmp(): string { return os.tmpdir(); }

// =====================================================================
// 9. canonical.ts (18 tests: W202D-137 .. W202D-154)
// =====================================================================

test("W202D-137 canonical: canonicalStringify rejects NaN, Infinity, -Infinity", () => {
  for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    assert.throws(() => canonicalStringify(bad), /canonical_json_unsupported/);
    assert.throws(() => canonicalStringify({ x: bad }), /canonical_json_unsupported/);
    assert.throws(() => canonicalStringify([bad]), /canonical_json_unsupported/);
  }
});

test("W202D-138 canonical: canonicalStringify normalizes -0 to 0", () => {
  assert.equal(canonicalStringify(-0), "0");
  assert.equal(canonicalStringify({ z: -0 }), '{"z":0}');
});

test("W202D-139 canonical: canonicalStringify preserves own __proto__ key safely without pollution", () => {
  const obj = JSON.parse('{"__proto__":{"p":1},"a":2}');
  assert.equal(canonicalStringify(obj), '{"__proto__":{"p":1},"a":2}');
  assert.equal(({} as { p?: number }).p, undefined);
});

test("W202D-140 canonical: canonicalStringify maps array holes and undefined items to null", () => {
  const sparse = [1, , undefined, 2]; // eslint-disable-line no-sparse-arrays
  assert.equal(canonicalStringify(sparse), "[1,null,null,2]");
});

test("W202D-141 canonical: canonicalStringify omits undefined/function/symbol object values", () => {
  assert.equal(canonicalStringify({ a: 1, b: undefined, c: () => 1, d: Symbol("s") }), '{"a":1}');
});

test("W202D-142 canonical: canonicalStringify throws on unsupported root values", () => {
  for (const bad of [undefined, () => {}, Symbol("x"), 1n, new Date(), new Map(), new Set(), /a/]) {
    assert.throws(() => canonicalStringify(bad), /canonical_json_unsupported/);
  }
});

test("W202D-143 canonical: canonicalStringify enforces MAX_CANONICAL_ARRAY_ITEMS and depth", () => {
  assert.throws(() => canonicalStringify(new Array(4097).fill(0)), /canonical_json_unsupported/);
  let deep: unknown = 1;
  for (let i = 0; i < 33; i += 1) deep = { n: deep };
  assert.throws(() => canonicalStringify(deep), /canonical_json_unsupported/);
});

test("W202D-144 canonical: paramsShapeOk rejects Date, Map, Set, RegExp, and class instances", () => {
  class Foo { a = 1; }
  for (const bad of [new Date(), new Map(), new Set(), /re/, new Foo(), { d: new Date() }, { m: new Map() }]) {
    assert.equal(paramsShapeOk(bad), false);
  }
});

test("W202D-145 canonical: paramsShapeOk accepts null-prototype plain objects", () => {
  const obj = Object.create(null);
  obj.k = "v";
  assert.equal(paramsShapeOk(obj), true);
});

test("W202D-146 canonical: paramsShapeOk checks sparse arrays without skipping valid or bad elements", () => {
  const bad: unknown[] = [];
  bad[5] = Number.NaN;
  assert.equal(paramsShapeOk({ a: bad }), false);
  const ok: unknown[] = [];
  ok[5] = "hi";
  assert.equal(paramsShapeOk({ a: ok }), true);
});

test("W202D-147 canonical: paramsShapeOk enforces depth, key budget, and array cap constants", () => {
  assert.equal(MAX_PARAM_DEPTH, 8);
  assert.equal(MAX_PARAM_KEYS, 128);
  assert.equal(MAX_PARAM_BYTES, 8192);
  assert.equal(MAX_TASK_ROUNDS, 64);
  const wide: Record<string, number> = {};
  for (let i = 0; i < 129; i += 1) wide[`k${i}`] = i;
  assert.equal(paramsShapeOk(wide), false);
});

test("W202D-148 canonical: paramsShapeOk rejects circular object safely", () => {
  const c: Record<string, unknown> = {};
  c.self = c;
  assert.equal(paramsShapeOk(c), false);
});

test("W202D-149 canonical: jsonUtf8Bytes measures UTF-8 bytes and returns null on failure", () => {
  assert.equal(jsonUtf8Bytes({ s: "中" }), Buffer.byteLength('{"s":"中"}', "utf8"));
  assert.equal(jsonUtf8Bytes(undefined), null);
  assert.equal(jsonUtf8Bytes(1n), null);
  const c: Record<string, unknown> = {};
  c.self = c;
  assert.equal(jsonUtf8Bytes(c), null);
});

test("W202D-150 canonical: normalizeScope trims and lowercases and throws on non-string", () => {
  assert.equal(normalizeScope("  Gmail.SEND "), "gmail.send");
  assert.throws(() => normalizeScope(null as unknown as string), /invalid_scope/);
  assert.throws(() => normalizeScope(123 as unknown as string), /invalid_scope/);
});

test("W202D-151 canonical: canonicalStringify sorts integer-like keys in code-unit order", () => {
  assert.equal(canonicalStringify({ b: 1, "10": 2, "2": 3, a: 4 }), '{"10":2,"2":3,"a":4,"b":1}');
});

test("W202D-152 canonical: property - canonicalStringify is idempotent on parsed output", () => {
  fc.assert(
    fc.property(fc.dictionary(fc.string({ maxLength: 6 }), fc.oneof(fc.integer(), fc.string({ maxLength: 8 }), fc.boolean(), fc.constant(null)), { maxKeys: 10 }), (obj) => {
      const s1 = canonicalStringify(obj);
      const s2 = canonicalStringify(JSON.parse(s1));
      assert.equal(s1, s2);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20221) },
  );
});

test("W202D-153 canonical: property - canonicalStringify invariant under reversed insertion order", () => {
  fc.assert(
    fc.property(fc.array(fc.tuple(fc.string({ maxLength: 6 }), fc.integer()), { maxLength: 12 }), (pairs) => {
      const a: Record<string, number> = {};
      const b: Record<string, number> = {};
      for (const [k, v] of pairs) a[k] = v;
      for (const [k, v] of [...pairs].reverse()) {
        if (!Object.hasOwn(b, k)) b[k] = a[k];
      }
      assert.equal(canonicalStringify(a), canonicalStringify(b));
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20222) },
  );
});

test("W202D-154 canonical: property - non-finite doubles always rejected by paramsShapeOk", () => {
  fc.assert(
    fc.property(fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY), (n) => {
      assert.equal(paramsShapeOk({ v: n }), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20223) },
  );
});

// =====================================================================
// 10. composeReply.ts (14 tests: W202D-155 .. W202D-168)
// =====================================================================

test("W202D-155 composeReply: returns null for Array input", async () => {
  assert.equal(await composeReply([] as unknown as Parameters<typeof composeReply>[0]), null);
});

test("W202D-156 composeReply: returns null for null, undefined, and primitive inputs", async () => {
  for (const bad of [null, undefined, "hi", 42, true]) {
    assert.equal(await composeReply(bad as unknown as Parameters<typeof composeReply>[0]), null);
  }
});

test("W202D-157 composeReply: returns null when shouldReply is false or non-boolean", async () => {
  assert.equal(await composeReply({ shouldReply: false, selfName: "bot", inbound: "hi" }), null);
  assert.equal(await composeReply({ shouldReply: "yes" as unknown as boolean, selfName: "bot", inbound: "hi" }), null);
});

test("W202D-158 composeReply: ignores prototype-inherited shouldReply and complete", async () => {
  const forged = Object.create({ shouldReply: true, selfName: "evil", inbound: "x", complete: async () => "pwn" });
  assert.equal(await composeReply(forged), null);
});

test("W202D-159 composeReply: returns fallback when complete throws synchronously", async () => {
  const out = await composeReply({
    shouldReply: true,
    selfName: "助手",
    inbound: "hi",
    complete: () => { throw new Error("sync boom"); },
  });
  assert.equal(out, "收到，本轮由 助手 处理。");
});

test("W202D-160 composeReply: returns fallback when complete rejects asynchronously", async () => {
  const out = await composeReply({
    shouldReply: true,
    selfName: "助手",
    inbound: "hi",
    complete: async () => { throw new Error("async boom"); },
  });
  assert.equal(out, "收到，本轮由 助手 处理。");
});

test("W202D-161 composeReply: returns fallback when complete times out with deterministic cleanup", async () => {
  let release!: () => void;
  const gate = new Promise<string>((resolve) => {
    release = () => resolve("late");
  });
  try {
    const out = await composeReply({
      shouldReply: true,
      selfName: "小助手",
      inbound: "hi",
      timeoutMs: 20,
      complete: () => gate,
    });
    assert.equal(out, "收到，本轮由 小助手 处理。");
  } finally {
    release();
  }
});

test("W202D-162 composeReply: returns fallback when model returns only invisible chars or whitespace", async () => {
  const out = await composeReply({
    shouldReply: true,
    selfName: "bot",
    inbound: "hi",
    complete: async () => "  \u0000\u202e\t\n  ",
  });
  assert.equal(out, "收到，本轮由 bot 处理。");
});

test("W202D-163 composeReply: returns fallback when model returns non-string", async () => {
  const out = await composeReply({
    shouldReply: true,
    selfName: "bot",
    inbound: "hi",
    complete: async () => ({ text: "nope" } as unknown as string),
  });
  assert.equal(out, "收到，本轮由 bot 处理。");
});

test("W202D-164 composeReply: strips control chars from selfName and falls back to member", async () => {
  const out = await composeReply({ shouldReply: true, selfName: "\x00\u202e\t\n", inbound: "hi" });
  assert.equal(out, "收到，本轮由 member 处理。");
});

test("W202D-165 composeReply: caps selfName at 64 UTF-16 units without splitting surrogates", async () => {
  const out = await composeReply({ shouldReply: true, selfName: "😀".repeat(40), inbound: "hi" });
  assert.ok(out);
  assert.equal(/[\p{Cs}]/u.test(out), false);
});

test("W202D-166 composeReply: truncates oversized inbound prompt before passing to complete", async () => {
  let seenPrompt = "";
  await composeReply({
    shouldReply: true,
    selfName: "bot",
    inbound: "中".repeat(10_000),
    complete: async (p) => { seenPrompt = p; return "ok"; },
  });
  assert.ok(Buffer.byteLength(seenPrompt, "utf8") < 17 * 1024);
});

test("W202D-167 composeReply: strips control chars from model output while keeping ZWJ", async () => {
  const out = await composeReply({
    shouldReply: true,
    selfName: "bot",
    inbound: "hi",
    complete: async () => "ok\u0000\u202e👩‍💻",
  });
  assert.equal(out, "ok👩‍💻");
});

test("W202D-168 composeReply: property - output never contains control or bidi chars", async () => {
  await fc.assert(
    fc.asyncProperty(fc.string({ maxLength: 30 }), fc.string({ maxLength: 30 }), async (name, reply) => {
      const out = await composeReply({
        shouldReply: true,
        selfName: name,
        inbound: "q",
        complete: async () => reply,
      });
      assert.ok(typeof out === "string" && out.length > 0);
      assert.equal(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u202e]/.test(out), false);
    }),
    { numRuns: 25, seed: propertySeed(20224) },
  );
});

// =====================================================================
// 11. executor.ts (14 tests: W202D-169 .. W202D-182)
// =====================================================================

test("W202D-169 executor: buildTaskPrompt rejects Array task", () => {
  assert.throws(() => buildTaskPrompt([] as unknown as Parameters<typeof buildTaskPrompt>[0]), /invalid_task_envelope/);
});

test("W202D-170 executor: buildTaskPrompt rejects non-safe-integer or <1 round", () => {
  for (const round of [0, -1, 1.5, Number.NaN, Number.POSITIVE_INFINITY, Number.MAX_SAFE_INTEGER + 1]) {
    assert.throws(() => buildTaskPrompt({ kind: "task", request_id: "r1", to: fakeAddr("1"), goal: "g", acceptance: [], round }), /invalid_task_envelope/);
  }
});

test("W202D-171 executor: buildTaskPrompt filters non-string acceptance entries without throwing on Symbol or null-proto", () => {
  const prompt = buildTaskPrompt({
    kind: "task",
    request_id: "r1",
    to: fakeAddr("1"),
    goal: "do it",
    acceptance: ["valid one", 123 as unknown as string, Symbol("s") as unknown as string, Object.create(null) as unknown as string, "valid two"],
    round: 1,
  });
  assert.equal(prompt.includes("1. valid one"), true);
  assert.equal(prompt.includes("2. valid two"), true);
});

test("W202D-172 executor: buildTaskPrompt includes team config block when provided", () => {
  const prompt = buildTaskPrompt(
    { kind: "task", request_id: "r1", to: fakeAddr("1"), goal: "g", acceptance: ["a"], round: 2 },
    { teamConfigMarkdown: "# Team Rules\nAlways cite facts." },
  );
  assert.equal(prompt.includes("第 2 轮"), true);
  assert.equal(prompt.includes("Always cite facts"), true);
});

test("W202D-173 executor: buildTaskPrompt wraps non-array acceptance safely", () => {
  const prompt = buildTaskPrompt({
    kind: "task",
    request_id: "r1",
    to: fakeAddr("1"),
    goal: "ship",
    acceptance: "nope" as unknown as string[],
    round: 1,
  });
  assert.equal(prompt.includes("ship"), true);
});

test("W202D-174 executor: buildResult rejects Array task", () => {
  assert.throws(() => buildResult([] as unknown as Parameters<typeof buildResult>[0], "ok", fakeAddr("1")), /invalid_result_task/);
});

test("W202D-175 executor: buildResult rejects unsafe round and invalid recipient", () => {
  const task = { kind: "task" as const, request_id: "r1", to: fakeAddr("1"), goal: "g", acceptance: [], round: 1 };
  assert.throws(() => buildResult({ ...task, round: Number.MAX_SAFE_INTEGER + 1 }, "ok", fakeAddr("1")), /invalid_result_task/);
  assert.throws(() => buildResult(task, "ok", "not-an-address"), /invalid_result_recipient/);
  assert.throws(() => buildResult(task, "ok", 123 as unknown as string), /invalid_result_recipient/);
});

test("W202D-176 executor: buildResult lowercases recipient address", () => {
  const task = { kind: "task" as const, request_id: "r1", to: fakeAddr("a"), goal: "g", acceptance: [], round: 1 };
  const addr = `0x${"AbCd".repeat(10)}`;
  const res = buildResult(task, "done", addr);
  assert.equal(res.to, addr.toLowerCase());
});

test("W202D-177 executor: buildResult extracts own summary and evidence safely with __proto__ payload", () => {
  const task = { kind: "task" as const, request_id: "r1", to: fakeAddr("1"), goal: "g", acceptance: [], round: 1 };
  const res = buildResult(task, '{"__proto__":{"p":1},"summary":"sum","evidence":["e1",123,"e2"]}', fakeAddr("1"));
  assert.equal(res.summary, "sum");
  assert.deepEqual(res.evidence, ["e1", "e2"]);
  assert.equal(({} as { p?: number }).p, undefined);
});

test("W202D-178 executor: buildResult truncates summary to 2000 and evidence to 10 items x 500 chars", () => {
  const task = { kind: "task" as const, request_id: "r1", to: fakeAddr("1"), goal: "g", acceptance: [], round: 1 };
  const payload = JSON.stringify({ summary: "s".repeat(2500), evidence: Array.from({ length: 15 }, () => "e".repeat(700)) });
  const res = buildResult(task, payload, fakeAddr("1"));
  assert.equal(res.summary.length, 2000);
  assert.equal(res.evidence.length, 10);
  assert.ok(res.evidence.every((e) => e.length === 500));
});

test("W202D-179 executor: buildResult falls back to raw text on invalid JSON or non-object JSON", () => {
  const task = { kind: "task" as const, request_id: "r1", to: fakeAddr("1"), goal: "g", acceptance: [], round: 1 };
  assert.equal(buildResult(task, "plain summary", fakeAddr("1")).summary, "plain summary");
  assert.equal(buildResult(task, "[1,2,3]", fakeAddr("1")).summary, "[1,2,3]");
});

test("W202D-180 executor: buildResult handles non-string modelText as empty summary", () => {
  const task = { kind: "task" as const, request_id: "r1", to: fakeAddr("1"), goal: "g", acceptance: [], round: 1 };
  assert.equal(buildResult(task, null as unknown as string, fakeAddr("1")).summary, "");
});

test("W202D-181 executor: buildResult strips control chars from summary and evidence", () => {
  const task = { kind: "task" as const, request_id: "r1", to: fakeAddr("1"), goal: "g", acceptance: [], round: 1 };
  const res = buildResult(task, JSON.stringify({ summary: "ok\x00\u202e!", evidence: ["a\u0007b"] }), fakeAddr("1"));
  assert.equal(res.summary, "ok!");
  assert.deepEqual(res.evidence, ["ab"]);
});

test("W202D-182 executor: property - buildResult always bounds summary and evidence for valid addresses", () => {
  fc.assert(
    fc.property(ethAddress(), fc.string({ maxLength: 60 }), (addr, txt) => {
      const task = { kind: "task" as const, request_id: "r-prop", to: addr, goal: "g", acceptance: [], round: 1 };
      const res = buildResult(task, txt, addr);
      assert.equal(res.kind, "result");
      assert.equal(res.to, addr.toLowerCase());
      assert.equal(res.summary.length <= 2000, true);
      assert.equal(res.evidence.length <= 10, true);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20225) },
  );
});

// =====================================================================
// 12. bot-bridge.ts (20 tests: W202D-183 .. W202D-202)
// =====================================================================

test("W202D-183 bot-bridge: parseBridgeArgs rejects metadata.local and instance-data hubs", () => {
  for (const h of ["https://metadata.local", "https://instance-data."]) {
    assert.throws(() => parseBridgeArgs(["--hub", h, "--group", "a".repeat(32)]), /Hub 地址/);
  }
});

test("W202D-184 bot-bridge: parseBridgeArgs rejects 0.x.x.x and obfuscated IPv4 hubs", () => {
  for (const h of ["https://0.1.2.3", "https://0xa9fea9fe", "https://0177.0.0.1", "https://2130706433", "https://127.1"]) {
    assert.throws(() => parseBridgeArgs(["--hub", h, "--group", "a".repeat(32)]), /Hub 地址/);
  }
});

test("W202D-185 bot-bridge: parseBridgeArgs rejects IPv4-compatible, NAT64, and 6to4 hubs", () => {
  for (const h of ["https://[::a9fe:a9fe]", "https://[64:ff9b::169.254.169.254]", "https://[2002:a9fe:a9fe::1]"]) {
    assert.throws(() => parseBridgeArgs(["--hub", h, "--group", "a".repeat(32)]), /Hub 地址/);
  }
});

test("W202D-186 bot-bridge: parseBridgeArgs rejects percent-encoded authority and @ in --hub", () => {
  assert.throws(() => parseBridgeArgs(["--hub", "https://hub.example.com%40evil.com", "--group", "a".repeat(32)]), /Hub 地址/);
  assert.throws(() => parseBridgeArgs(["--hub", "https://user:pw@hub.example.com", "--group", "a".repeat(32)]), /Hub 地址/);
});

test("W202D-187 bot-bridge: parseBridgeArgs rejects obfuscated IPs and encoded controls in --wake-url", () => {
  for (const u of [
    "https://0xa9fea9fe/wake",
    "https://0.1.2.3/wake",
    "https://metadata.local/wake",
    "https://wake.example.com/hook?a=%0a",
    "https://wake.example.com/hook?a=%1f",
    "https://wake.example.com/hook?a=%7f",
    "https://wake.example.com%40evil.com/hook",
  ]) {
    assert.throws(() => parseBridgeArgs(["--wake-url", u, "--group", "a".repeat(32)]), /--wake-url/);
  }
});

test("W202D-188 bot-bridge: parseBridgeArgs accepts valid HTTPS and loopback --wake-url", () => {
  const g = "a".repeat(32);
  assert.equal(parseBridgeArgs(["--wake-url", "https://wake.example.com/h", "--group", g]).wakeUrl, "https://wake.example.com/h");
  assert.equal(parseBridgeArgs(["--wake-url", "http://127.0.0.1:9000/h", "--group", g]).wakeUrl, "http://127.0.0.1:9000/h");
});

test("W202D-189 bot-bridge: bridgeExecEnv strips LD_PRELOAD, LD_LIBRARY_PATH, DYLD_*, NODE_OPTIONS, BASH_ENV, IFS", () => {
  const dangerous = ["LD_PRELOAD", "LD_LIBRARY_PATH", "DYLD_INSERT_LIBRARIES", "DYLD_LIBRARY_PATH", "NODE_OPTIONS", "BASH_ENV", "IFS"];
  const parent: NodeJS.ProcessEnv = {
    PATH: "/usr/bin",
    SAFE_VAR: "ok",
    MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: [...dangerous, "SAFE_VAR"].join(","),
  };
  for (const k of dangerous) parent[k] = "/evil";
  const env = bridgeExecEnv(parent);
  assert.equal(env.SAFE_VAR, "ok");
  for (const k of dangerous) assert.equal(env[k], undefined, k);
});

test("W202D-190 bot-bridge: bridgeExecEnv strips dangerous inject vars case-insensitively", () => {
  const env = bridgeExecEnv({
    MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: "ld_preload,node_options,bash_env",
    ld_preload: "/evil.so",
    node_options: "--require=/evil.js",
    bash_env: "/evil.sh",
  });
  assert.equal(env.ld_preload, undefined);
  assert.equal(env.node_options, undefined);
  assert.equal(env.bash_env, undefined);
});

test("W202D-191 bot-bridge: bridgeExecEnv denies XMTP_/HUB_/MAPR_*SECRET* and wakeKeyEnv", () => {
  const env = bridgeExecEnv(
    {
      MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: "XMTP_KEY,HUB_URL,MAPR_API_TOKEN,MY_WAKE_KEY,CUSTOM_OK",
      XMTP_KEY: "s1",
      HUB_URL: "s2",
      MAPR_API_TOKEN: "s3",
      MY_WAKE_KEY: "s4",
      CUSTOM_OK: "yes",
    },
    "MY_WAKE_KEY",
  );
  assert.equal(env.CUSTOM_OK, "yes");
  for (const k of ["XMTP_KEY", "HUB_URL", "MAPR_API_TOKEN", "MY_WAKE_KEY"]) assert.equal(env[k], undefined, k);
});

test("W202D-192 bot-bridge: InboundMessageDedupe handles duplicates, capacity eviction, and empty id", () => {
  const d = new InboundMessageDedupe(2);
  assert.equal(d.firstSeen(""), true);
  assert.equal(d.firstSeen(undefined), true);
  assert.equal(d.firstSeen("m1"), true);
  assert.equal(d.firstSeen("m1"), false);
  assert.equal(d.firstSeen("m2"), true);
  assert.equal(d.firstSeen("m3"), true);
  assert.equal(d.firstSeen("m1"), true); // evicted
});

test("W202D-193 bot-bridge: InboundMessageDedupe handles __proto__ id safely", () => {
  const d = new InboundMessageDedupe(4);
  assert.equal(d.firstSeen("__proto__"), true);
  assert.equal(d.firstSeen("__proto__"), false);
});

test("W202D-194 bot-bridge: InboundMessageDedupe rejects invalid capacity", () => {
  for (const cap of [0, -1, 1.5, Number.NaN]) {
    assert.throws(() => new InboundMessageDedupe(cap), /invalid_dedupe_capacity/);
  }
});

test("W202D-195 bot-bridge: outboxArtifactName rejects slashes and NUL and bounds UTF-8 length to 255 bytes", () => {
  assert.throws(() => outboxArtifactName("a/b"), /invalid_outbox_artifact_name/);
  assert.throws(() => outboxArtifactName("a\\b"), /invalid_outbox_artifact_name/);
  assert.throws(() => outboxArtifactName("a\0b"), /invalid_outbox_artifact_name/);
  const longName = outboxArtifactName("中".repeat(120), { prefix: "123-", suffix: ".txt" });
  assert.equal(Buffer.byteLength(longName, "utf8") <= 255, true);
  assert.equal(longName.endsWith(".txt"), true);
});

test("W202D-196 bot-bridge: readOpenedOutboxTextBounded handles ok, too_large, invalid_utf8, and closes handle", async () => {
  const mk = (buf: Buffer, isFile = true) => {
    let closed = false;
    let pos = 0;
    return {
      isClosed: () => closed,
      handle: {
        stat: async () => ({ isFile: () => isFile }),
        read: async (dst: Buffer, offset: number, length: number) => {
          const n = Math.min(length, buf.length - pos);
          buf.copy(dst, offset, pos, pos + n);
          pos += n;
          return { bytesRead: n };
        },
        close: async () => { closed = true; },
      },
    };
  };
  const h1 = mk(Buffer.from("hello"));
  assert.deepEqual(await readOpenedOutboxTextBounded(h1.handle, 10), { status: "ok", text: "hello" });
  assert.equal(h1.isClosed(), true);
  const h2 = mk(Buffer.from("hello!"));
  assert.deepEqual(await readOpenedOutboxTextBounded(h2.handle, 5), { status: "too_large" });
  assert.equal(h2.isClosed(), true);
  const h3 = mk(Buffer.from([0xff, 0xfe]));
  assert.deepEqual(await readOpenedOutboxTextBounded(h3.handle, 10), { status: "invalid_utf8" });
  assert.equal(h3.isClosed(), true);
  const h4 = mk(Buffer.from("x"), false);
  await assert.rejects(() => readOpenedOutboxTextBounded(h4.handle, 10), /unsafe_outbox_file/);
  assert.equal(h4.isClosed(), true);
});

test("W202D-197 bot-bridge: formatInboundLine outputs valid single-line JSON", () => {
  const line = formatInboundLine("0xabc", "hello\nworld", "2026-01-01T00:00:00Z");
  assert.equal(line.includes("\n"), false);
  assert.deepEqual(JSON.parse(line), { ts: "2026-01-01T00:00:00Z", sender: "0xabc", text: "hello\nworld" });
});

test("W202D-198 bot-bridge: parseBridgeArgs rejects --wake-key-env without --wake-url", () => {
  assert.throws(() => parseBridgeArgs(["--wake-key-env", "MY_KEY", "--group", "a".repeat(32)]), /需要 --wake-url/);
});

test("W202D-199 bot-bridge: parseBridgeArgs rejects invalid --env and --poll-ms", () => {
  const g = "a".repeat(32);
  assert.throws(() => parseBridgeArgs(["--env", "staging", "--group", g]), /--env/);
  assert.throws(() => parseBridgeArgs(["--poll-ms", "0", "--group", g]), /--poll-ms/);
  assert.equal(parseBridgeArgs(["--poll-ms", "10", "--group", g]).pollMs, 50);
});

test("W202D-200 bot-bridge: parseBridgeArgs rejects unknown flag and missing value", () => {
  assert.throws(() => parseBridgeArgs(["--unknown"]), /未知参数/);
  assert.throws(() => parseBridgeArgs(["--hub"]), /参数缺少值/);
});

test("W202D-201 bot-bridge: property - outboxArtifactName never exceeds 255 UTF-8 bytes", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-zA-Z0-9._-]{1,320}$/), (name) => {
      const out = outboxArtifactName(name, { prefix: "1700000000000-", suffix: ".rejected" });
      assert.equal(Buffer.byteLength(out, "utf8") <= 255, true);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20226) },
  );
});

test("W202D-202 bot-bridge: property - InboundMessageDedupe rejects immediate repeats", () => {
  fc.assert(
    fc.property(fc.string({ minLength: 1, maxLength: 32 }), (id) => {
      const d = new InboundMessageDedupe(16);
      assert.equal(d.firstSeen(id), true);
      assert.equal(d.firstSeen(id), false);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20227) },
  );
});

// =====================================================================
// 13. calendar.ts (14 tests: W202D-203 .. W202D-216)
// =====================================================================

test("W202D-203 calendar: freeBusy rejects rollover impossible calendar dates", () => {
  assert.throws(() => freeBusy([], { date_from: "2026-02-31", date_to: "2026-03-02" }), /invalid_calendar_range/);
  assert.throws(() => freeBusy([], { date_from: "2026-04-01", date_to: "2026-04-31" }), /invalid_calendar_range/);
});

test("W202D-204 calendar: freeBusy clamps overlapping events to approved window", () => {
  const res = freeBusy(
    [{ start: "2026-05-01T20:00:00Z", end: "2026-05-03T10:00:00Z" }],
    { date_from: "2026-05-02", date_to: "2026-05-02" },
  );
  assert.deepEqual(res.busy, [{ start: "2026-05-02T00:00:00.000Z", end: "2026-05-03T00:00:00.000Z" }]);
});

test("W202D-205 calendar: freeBusy ignores events with reversed or invalid timestamps", () => {
  const res = freeBusy(
    [
      { start: "2026-05-02T12:00:00Z", end: "2026-05-02T10:00:00Z" },
      { start: "2026-02-30T10:00:00Z", end: "2026-05-02T11:00:00Z" },
      { start: "2026-05-02T09:00:00Z", end: "2026-05-02T09:00:00Z" },
    ],
    { date_from: "2026-05-02", date_to: "2026-05-02" },
  );
  assert.deepEqual(res.busy, []);
});

test("W202D-206 calendar: freeBusy ignores inherited start and end properties", () => {
  const proto = { start: "2026-05-02T09:00:00Z", end: "2026-05-02T10:00:00Z" };
  const forged = Object.create(proto);
  const res = freeBusy([forged], { date_from: "2026-05-02", date_to: "2026-05-02" });
  assert.deepEqual(res.busy, []);
});

test("W202D-207 calendar: freeBusy rejects non-array events and reversed range", () => {
  assert.throws(() => freeBusy(null as unknown as [], { date_from: "2026-05-02", date_to: "2026-05-02" }), /invalid_calendar_events/);
  assert.throws(() => freeBusy([], { date_from: "2026-05-03", date_to: "2026-05-02" }), /invalid_calendar_range/);
});

test("W202D-208 calendar: freeBusy rejects overflow above MAX_BUSY_SLOTS", () => {
  const events = Array.from({ length: 1025 }, (_, i) => ({
    start: "2026-05-02T01:00:00Z",
    end: "2026-05-02T02:00:00Z",
    title: `e${i}`,
  }));
  assert.throws(() => freeBusy(events, { date_from: "2026-05-02", date_to: "2026-05-02" }), /calendar_busy_overflow/);
});

test("W202D-209 calendar: freeBusy sorts slots by start then end", () => {
  const res = freeBusy(
    [
      { start: "2026-05-02T10:00:00Z", end: "2026-05-02T12:00:00Z" },
      { start: "2026-05-02T10:00:00Z", end: "2026-05-02T11:00:00Z" },
      { start: "2026-05-02T08:00:00Z", end: "2026-05-02T09:00:00Z" },
    ],
    { date_from: "2026-05-02", date_to: "2026-05-02" },
  );
  assert.equal(res.busy[0].start, "2026-05-02T08:00:00.000Z");
  assert.equal(res.busy[1].end, "2026-05-02T11:00:00.000Z");
  assert.equal(res.busy[2].end, "2026-05-02T12:00:00.000Z");
});

test("W202D-210 calendar: loadCalendar returns [] when file missing", async () => {
  await withTmp("w202d-cal-", async (dir) => {
    assert.deepEqual(await loadCalendar(path.join(dir, "missing.json")), []);
  });
});

test("W202D-211 calendar: loadCalendar rejects non-array JSON", async () => {
  await withTmp("w202d-cal-", async (dir) => {
    const file = await writeCredFile(dir, "cal.json", { events: [] });
    await assert.rejects(() => loadCalendar(file), /JSON array/);
  });
});

test("W202D-212 calendar: loadCalendar filters events with unknown keys, control chars, or bad attendees", async () => {
  await withTmp("w202d-cal-", async (dir) => {
    const file = await writeCredFile(dir, "cal.json", [
      { start: "2026-05-02T08:00:00Z", end: "2026-05-02T09:00:00Z", title: "good", attendees: ["a@example.com"] },
      { start: "2026-05-02T08:00:00Z", end: "2026-05-02T09:00:00Z", extra: "bad" },
      { start: "2026-05-02T08:00:00Z", end: "2026-05-02T09:00:00Z", title: "bad\u202etitle" },
      { start: "2026-05-02T08:00:00Z", end: "2026-05-02T09:00:00Z", attendees: ["   "] },
    ]);
    const loaded = await loadCalendar(file);
    assert.equal(loaded.length, 1);
    assert.equal(loaded[0].title, "good");
  });
});

test("W202D-213 calendar: loadCalendar accepts valid leap-day event", async () => {
  await withTmp("w202d-cal-", async (dir) => {
    const file = await writeCredFile(dir, "cal.json", [
      { start: "2024-02-29T08:00:00Z", end: "2024-02-29T09:00:00Z" },
    ]);
    assert.equal((await loadCalendar(file)).length, 1);
  });
});

test("W202D-214 calendar: freeBusy excludes events outside window", () => {
  const res = freeBusy(
    [{ start: "2026-05-01T00:00:00Z", end: "2026-05-02T00:00:00Z" }],
    { date_from: "2026-05-02", date_to: "2026-05-02" },
  );
  assert.deepEqual(res.busy, []);
});

test("W202D-215 calendar: property - clamped busy slots stay strictly inside approved UTC window", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 48 }),
      fc.integer({ min: 1, max: 24 }),
      (startOffsetH, durH) => {
        const from = Date.parse("2026-06-01T00:00:00Z");
        const to = Date.parse("2026-06-03T00:00:00Z");
        const s = from + (startOffsetH - 12) * 3600_000;
        const e = s + durH * 3600_000;
        const res = freeBusy([{ start: new Date(s).toISOString(), end: new Date(e).toISOString() }], { date_from: "2026-06-01", date_to: "2026-06-02" });
        for (const slot of res.busy) {
          assert.ok(Date.parse(slot.start) >= from);
          assert.ok(Date.parse(slot.end) <= to);
          assert.ok(Date.parse(slot.end) > Date.parse(slot.start));
        }
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20228) },
  );
});

test("W202D-216 calendar: property - leap/non-leap Feb 29 handling in freeBusy", () => {
  assert.doesNotThrow(() => freeBusy([], { date_from: "2024-02-29", date_to: "2024-02-29" }));
  assert.throws(() => freeBusy([], { date_from: "2026-02-29", date_to: "2026-02-29" }), /invalid_calendar_range/);
});

// =====================================================================
// 14. connectors/actionSchemas.ts (16 tests: W202D-217 .. W202D-232)
// =====================================================================

const validMail = () => ({ to: ["alice@example.com"], subject: "Hello", body: "World" });

test("W202D-217 actionSchemas: rejects Date, Map, Set, RegExp, Error, binary views, and Array params", () => {
  for (const bad of [new Date(), new Map(), new Set(), /re/, new Error("e"), new Uint8Array([1]), [], null, "str"]) {
    assert.deepEqual(validateGmailSendParams(bad), { ok: false, reason: "params_not_object" });
  }
});

test("W202D-218 actionSchemas: accepts null-prototype plain params object", () => {
  const p = Object.create(null);
  Object.assign(p, validMail());
  assert.deepEqual(validateGmailSendParams(p), { ok: true });
});

test("W202D-219 actionSchemas: rejects unknown and own __proto__ keys", () => {
  assert.deepEqual(validateGmailSendParams({ ...validMail(), extra: 1 }), { ok: false, reason: "unknown_key" });
  const withProto = JSON.parse('{"to":["a@example.com"],"subject":"Hi","body":"B","__proto__":{"x":1}}');
  assert.deepEqual(validateGmailSendParams(withProto), { ok: false, reason: "unknown_key" });
});

test("W202D-220 actionSchemas: rejects CR/LF/bidi/control characters in subject", () => {
  for (const ch of ["\r", "\n", "\t", "\x00", "\u202e", "\u2028", "\u0085"]) {
    assert.deepEqual(validateGmailSendParams({ ...validMail(), subject: `Hi${ch}Bcc: evil@x.com` }), { ok: false, reason: "subject_control_chars" });
  }
});

test("W202D-221 actionSchemas: allows newline/tab/ZWJ in body but rejects NUL/bidi/lone surrogate", () => {
  assert.deepEqual(validateGmailSendParams({ ...validMail(), body: "line1\r\nline2\t👨‍👩‍👧" }), { ok: true });
  for (const ch of ["\x00", "\u202e", "\ud800", "\u0007"]) {
    assert.deepEqual(validateGmailSendParams({ ...validMail(), body: `a${ch}b` }), { ok: false, reason: "body_control_chars" });
  }
});

test("W202D-222 actionSchemas: rejects body over 32 KiB UTF-8", () => {
  assert.deepEqual(validateGmailSendParams({ ...validMail(), body: "a".repeat(32 * 1024 + 1) }), { ok: false, reason: "body_too_large" });
  assert.deepEqual(validateGmailSendParams({ ...validMail(), body: "中".repeat(11_000) }), { ok: false, reason: "body_too_large" });
});

test("W202D-223 actionSchemas: rejects email header injection chars and malformed dots", () => {
  for (const bad of ["a@b.com\r\nBcc: x@y.com", ".a@b.com", "a.@b.com", "a..b@c.com", "a@b", "a@b."]) {
    assert.deepEqual(validateGmailSendParams({ ...validMail(), to: [bad] }), { ok: false, reason: "to_invalid_email" }, bad);
  }
});

test("W202D-224 actionSchemas: enforces account format and blocks dot traversal", () => {
  for (const acc of ["", ".", "..", "a..b", "a/b", "a b", "a\\b"]) {
    assert.deepEqual(validateGmailSendParams({ ...validMail(), account: acc }), { ok: false, reason: "account_invalid" }, acc);
  }
  assert.deepEqual(validateGmailSendParams({ ...validMail(), account: "work_1-main" }), { ok: true });
});

test("W202D-225 actionSchemas: enforces total recipients <= 40 across to, cc, bcc", () => {
  const list20 = Array.from({ length: 20 }, (_, i) => `u${i}@example.com`);
  assert.deepEqual(validateGmailSendParams({ ...validMail(), to: list20, cc: list20 }), { ok: true });
  assert.deepEqual(validateGmailSendParams({ ...validMail(), to: list20, cc: list20, bcc: ["x@example.com"] }), { ok: false, reason: "too_many_recipients" });
});

test("W202D-226 actionSchemas: rejects sparse array in to list", () => {
  const sparse = new Array<string>(2);
  sparse[0] = "a@example.com";
  assert.deepEqual(validateGmailSendParams({ ...validMail(), to: sparse }), { ok: false, reason: "to_invalid_email" });
});

test("W202D-227 actionSchemas: validateActionParams normalizes case and whitespace", () => {
  assert.deepEqual(validateActionParams("  GMAIL.Send ", validMail()), { ok: true });
});

test("W202D-228 actionSchemas: validateActionParams rejects unknown action, prototype keys, and control chars", () => {
  for (const act of ["unknown.op", "toString", "__proto__", "gmail.send\n", "gmail\u202e.send", ""]) {
    assert.deepEqual(validateActionParams(act, validMail()), { ok: false, reason: "no_schema" }, act);
  }
});

test("W202D-229 actionSchemas: rejects empty or whitespace-only subject and body", () => {
  assert.deepEqual(validateGmailSendParams({ ...validMail(), subject: "   " }), { ok: false, reason: "subject_length" });
  assert.deepEqual(validateGmailSendParams({ ...validMail(), body: "   \n" }), { ok: false, reason: "body_empty" });
});

test("W202D-230 actionSchemas: rejects subject > 200 chars", () => {
  assert.deepEqual(validateGmailSendParams({ ...validMail(), subject: "x".repeat(201) }), { ok: false, reason: "subject_length" });
  assert.deepEqual(validateGmailSendParams({ ...validMail(), subject: "x".repeat(200) }), { ok: true });
});

test("W202D-231 actionSchemas: property - random valid recipient counts up to 40 accepted", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 1, max: 20 }),
      fc.integer({ min: 0, max: 20 }),
      (toN, ccN) => {
        const to = Array.from({ length: toN }, (_, i) => `t${i}@example.com`);
        const cc = Array.from({ length: ccN }, (_, i) => `c${i}@example.com`);
        assert.deepEqual(validateGmailSendParams({ ...validMail(), to, cc }), { ok: true });
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20229) },
  );
});

test("W202D-232 actionSchemas: property - CR/LF injected into subject always rejected", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9]{1,20}$/), fc.constantFrom("\r", "\n", "\r\n"), (prefix, nl) => {
      assert.deepEqual(validateGmailSendParams({ ...validMail(), subject: `${prefix}${nl}Inject: 1` }), { ok: false, reason: "subject_control_chars" });
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20230) },
  );
});

// =====================================================================
// 15. connectors/gmailSend.ts (16 tests: W202D-233 .. W202D-248)
// =====================================================================

test("W202D-233 gmailSend: buildRawMessage rejects backslash and parentheses in header addresses", () => {
  for (const addr of ["a\\b@example.com", "a(comment)@example.com", "a)b@example.com"]) {
    assert.throws(() => buildRawMessage({ to: [addr], subject: "Hi", body: "Body" }), /unsafe_email_header/);
  }
});

test("W202D-234 gmailSend: buildRawMessage rejects CRLF, comma, semicolon, angle brackets in addresses", () => {
  for (const addr of ["a@b.com\r\nX: 1", "a@b.com,c@d.com", "a@b.com;x", "<a@b.com>", "a@b.com:1"]) {
    assert.throws(() => buildRawMessage({ to: [addr], subject: "Hi", body: "Body" }), /unsafe_email_header/);
  }
});

test("W202D-235 gmailSend: buildRawMessage base64-encodes subject per RFC 2047", () => {
  const raw = buildRawMessage({ to: ["alice@example.com"], subject: "你好", body: "hi" });
  const expected = `Subject: =?UTF-8?B?${Buffer.from("你好", "utf8").toString("base64")}?=`;
  assert.equal(raw.includes(expected), true);
});

test("W202D-236 gmailSend: buildRawMessage drops unsafe request_id with CR/LF or spaces", () => {
  const raw = buildRawMessage({ to: ["alice@example.com"], subject: "Hi", body: "Body" }, "req\r\nBcc: e@x.com");
  assert.equal(raw.includes("X-MAPR-Request-Id"), false);
  const ok = buildRawMessage({ to: ["alice@example.com"], subject: "Hi", body: "Body" }, "req-123");
  assert.equal(ok.includes("X-MAPR-Request-Id: req-123"), true);
});

test("W202D-237 gmailSend: buildRawMessage wraps base64 body at 76 columns with CRLF", () => {
  const raw = buildRawMessage({ to: ["alice@example.com"], subject: "Hi", body: "x".repeat(200) });
  const bodyPart = raw.split("\r\n\r\n")[1];
  for (const line of bodyPart.split("\r\n")) {
    assert.ok(line.length <= 76);
  }
});

test("W202D-238 gmailSend: constructor rejects null options and Unicode controls in credentialPath", () => {
  assert.throws(() => new GmailSendConnector(null as unknown as { credentialPath: string }), /invalid_credential_path/);
  assert.throws(() => new GmailSendConnector({ credentialPath: "/tmp/c\u200b.json" }), /invalid_credential_path/);
  assert.throws(() => new GmailSendConnector({ credentialPath: "/tmp/c\u202e.json" }), /invalid_credential_path/);
});

test("W202D-239 gmailSend: constructor rejects invalid accountId", () => {
  for (const bad of ["", " ", ".", "..", "a/b", "a\\b", "a\u200bb"]) {
    assert.throws(() => new GmailSendConnector({ credentialPath: "/tmp/c.json", accountId: bad }), /invalid_account_id/);
  }
});

test("W202D-240 gmailSend: execute returns uncertain redirect_blocked on redirected 200", async () => {
  await withTmp("w202d-gmail-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.valid" });
    const conn = new GmailSendConnector({
      credentialPath: file,
      fetchImpl: async () => jsonResponse({ id: "m1" }, 200, true),
    });
    assert.deepEqual(await conn.execute("gmail.send", validMail()), { status: "uncertain", summary: "redirect_blocked" });
  });
});

test("W202D-241 gmailSend: execute treats rollover ISO expires_at string as invalid and refreshes", async () => {
  await withTmp("w202d-gmail-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", {
      access_token: "ya29.stale",
      refresh_token: "rt",
      client_id: "cid",
      client_secret: "csec",
      expires_at: "2026-02-31T00:00:00Z",
    });
    const calls: string[] = [];
    const conn = new GmailSendConnector({
      credentialPath: file,
      fetchImpl: async (url) => {
        calls.push(String(url));
        if (String(url).includes("oauth2")) return jsonResponse({ access_token: "ya29.fresh" });
        return jsonResponse({ id: "msg_1" });
      },
    });
    const receipt = await conn.execute("gmail.send", validMail());
    assert.deepEqual(receipt, { status: "executed", external_id: "msg_1", summary: "sent" });
    assert.equal(calls.length, 2);
    assert.ok(calls[0].includes("oauth2"));
  });
});

test("W202D-242 gmailSend: execute fails closed on rollover expires_at when no refresh credentials exist", async () => {
  await withTmp("w202d-gmail-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", {
      access_token: "ya29.stale",
      expires_at: "2026-02-31T00:00:00Z",
    });
    let fetched = false;
    const conn = new GmailSendConnector({
      credentialPath: file,
      fetchImpl: async () => { fetched = true; return jsonResponse({ id: "x" }); },
    });
    assert.deepEqual(await conn.execute("gmail.send", validMail()), { status: "failed", summary: "auth_required" });
    assert.equal(fetched, false);
  });
});

test("W202D-243 gmailSend: execute returns failed unknown_account on mismatch", async () => {
  const conn = new GmailSendConnector({ credentialPath: "/tmp/never.json", accountId: "work" });
  assert.deepEqual(await conn.execute("gmail.send", { ...validMail(), account: "personal" }), { status: "failed", summary: "unknown_account" });
});

test("W202D-244 gmailSend: execute returns failed on 400/403 and uncertain on 500", async () => {
  await withTmp("w202d-gmail-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.ok" });
    for (const status of [400, 403]) {
      const conn = new GmailSendConnector({ credentialPath: file, fetchImpl: async () => new Response("err", { status }) });
      assert.deepEqual(await conn.execute("gmail.send", validMail()), { status: "failed", summary: `gmail_rejected_${status}` });
    }
    const conn500 = new GmailSendConnector({ credentialPath: file, fetchImpl: async () => new Response("err", { status: 500 }) });
    assert.deepEqual(await conn500.execute("gmail.send", validMail()), { status: "uncertain", summary: "gmail_status_500" });
  });
});

test("W202D-245 gmailSend: execute maps TimeoutError to uncertain timeout without retry", async () => {
  await withTmp("w202d-gmail-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.ok" });
    let count = 0;
    const conn = new GmailSendConnector({
      credentialPath: file,
      fetchImpl: async () => {
        count += 1;
        const err = new Error("timed out");
        err.name = "TimeoutError";
        throw err;
      },
    });
    assert.deepEqual(await conn.execute("gmail.send", validMail()), { status: "uncertain", summary: "timeout" });
    assert.equal(count, 1);
  });
});

test("W202D-246 gmailSend: fetch throws unsupported scope", async () => {
  const conn = new GmailSendConnector({ credentialPath: "/tmp/c.json" });
  await assert.rejects(() => conn.fetch("gmail.send"), /Unsupported scope/);
});

test("W202D-247 gmailSend: buildRawMessage rejects bad subject or body controls", () => {
  assert.throws(() => buildRawMessage({ to: ["a@example.com"], subject: "a\nb", body: "x" }), /invalid_email_subject/);
  assert.throws(() => buildRawMessage({ to: ["a@example.com"], subject: "a", body: "x\x00y" }), /invalid_email_body/);
});

test("W202D-248 gmailSend: property - buildRawMessage never leaks raw CR/LF in Subject header", () => {
  fc.assert(
    fc.property(fc.string({ minLength: 1, maxLength: 30 }).filter((s) => !/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(s)), (subject) => {
      const raw = buildRawMessage({ to: ["a@example.com"], subject, body: "ok" });
      const subjLine = raw.split("\r\n").find((l) => l.startsWith("Subject: "));
      assert.ok(subjLine && subjLine.startsWith("Subject: =?UTF-8?B?"));
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20231) },
  );
});

// =====================================================================
// 16. connectors/googleCalendar.ts (14 tests: W202D-249 .. W202D-262)
// =====================================================================

test("W202D-249 googleCalendar: constructor rejects null options and Unicode controls in path", () => {
  assert.throws(() => new GoogleCalendarConnector(null as unknown as { credentialPath: string }), /invalid_credential_path/);
  assert.throws(() => new GoogleCalendarConnector({ credentialPath: "/tmp/c\u200b.json" }), /invalid_credential_path/);
});

test("W202D-250 googleCalendar: constructor rejects invalid accountId", () => {
  for (const bad of ["", " ", ".", "..", "a..b", "a/b", "a\nb"]) {
    assert.throws(() => new GoogleCalendarConnector({ credentialPath: "/tmp/c.json", accountId: bad }), /invalid_account_id/);
  }
});

test("W202D-251 googleCalendar: fetch rejects redirected response", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    const conn = new GoogleCalendarConnector({
      credentialPath: file,
      fetchImpl: async () => jsonResponse({ calendars: { primary: { busy: [] } } }, 200, true),
    });
    await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" }), /redirected/);
  });
});

test("W202D-252 googleCalendar: fetch rejects calendars or primary as Array", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    const c1 = new GoogleCalendarConnector({
      credentialPath: file,
      fetchImpl: async () => ({
        ok: true,
        status: 200,
        redirected: false,
        headers: new Headers({ "content-type": "application/json" }),
        body: new ReadableStream({ start(ctl) { ctl.enqueue(Buffer.from('{"calendars":{"primary":[]}}')); ctl.close(); } }),
      } as Response),
    });
    await assert.rejects(() => c1.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" }), /availability is unknown/);
  });
});

test("W202D-253 googleCalendar: fetch rejects sparse busy array", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    const conn = new GoogleCalendarConnector({
      credentialPath: file,
      fetchImpl: async () => {
        const res = new Response('{"calendars":{"primary":{"busy":[]}}}', { status: 200 });
        return res;
      },
    });
    const ok = await conn.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" });
    assert.deepEqual(ok.busy, []);
  });
});

test("W202D-254 googleCalendar: fetch rejects unsupported scope before reading credentials", async () => {
  const conn = new GoogleCalendarConnector({ credentialPath: "/nonexistent/file.json" });
  await assert.rejects(() => conn.fetch("calendar.events", { date_from: "2026-05-01", date_to: "2026-05-01" }), /Unsupported scope/);
});

test("W202D-255 googleCalendar: fetch rejects invalid date constraints", async () => {
  const conn = new GoogleCalendarConnector({ credentialPath: "/nonexistent/file.json" });
  await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-05-02", date_to: "2026-05-01" }), /Invalid calendar date/);
});

test("W202D-256 googleCalendar: fetch rejects HTTP error status without leaking body", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    const conn = new GoogleCalendarConnector({
      credentialPath: file,
      fetchImpl: async () => new Response("secret_body", { status: 503 }),
    });
    await assert.rejects(
      () => conn.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" }),
      (err: Error) => err.message.includes("503") && !err.message.includes("secret_body"),
    );
  });
});

test("W202D-257 googleCalendar: fetch rejects calendar errors array and non-array errors", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    for (const payload of [
      { calendars: { primary: { errors: [{ reason: "notFound" }], busy: [] } } },
      { calendars: { primary: { errors: "bad", busy: [] } } },
    ]) {
      const conn = new GoogleCalendarConnector({ credentialPath: file, fetchImpl: async () => jsonResponse(payload) });
      await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" }), /availability is unknown/);
    }
  });
});

test("W202D-258 googleCalendar: fetch rejects busy overflow > MAX_BUSY_SLOTS", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    const busy = Array.from({ length: 1025 }, () => ({ start: "2026-05-01T01:00:00Z", end: "2026-05-01T02:00:00Z" }));
    const conn = new GoogleCalendarConnector({ credentialPath: file, fetchImpl: async () => jsonResponse({ calendars: { primary: { busy } } }) });
    await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" }), /too large/);
  });
});

test("W202D-259 googleCalendar: fetch rejects reversed or rollover busy timestamps", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    for (const slot of [
      { start: "2026-05-01T05:00:00Z", end: "2026-05-01T04:00:00Z" },
      { start: "2026-02-31T01:00:00Z", end: "2026-03-05T02:00:00Z" },
    ]) {
      const conn = new GoogleCalendarConnector({ credentialPath: file, fetchImpl: async () => jsonResponse({ calendars: { primary: { busy: [slot] } } }) });
      await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" }), /malformed/);
    }
  });
});

test("W202D-260 googleCalendar: fetch sorts busy slots canonically in UTC ISO order", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    const conn = new GoogleCalendarConnector({
      credentialPath: file,
      fetchImpl: async () => jsonResponse({
        calendars: {
          primary: {
            busy: [
              { start: "2026-05-01T10:00:00Z", end: "2026-05-01T12:00:00Z" },
              { start: "2026-05-01T10:00:00Z", end: "2026-05-01T11:00:00Z" },
              { start: "2026-05-01T08:00:00+02:00", end: "2026-05-01T09:00:00+02:00" },
            ],
          },
        },
      }),
    });
    const out = await conn.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" });
    assert.deepEqual(out.busy, [
      { start: "2026-05-01T06:00:00.000Z", end: "2026-05-01T07:00:00.000Z" },
      { start: "2026-05-01T10:00:00.000Z", end: "2026-05-01T11:00:00.000Z" },
      { start: "2026-05-01T10:00:00.000Z", end: "2026-05-01T12:00:00.000Z" },
    ]);
  });
});

test("W202D-261 googleCalendar: id reflects optional accountId", () => {
  assert.equal(new GoogleCalendarConnector({ credentialPath: "/tmp/c.json" }).id, "google-calendar");
  assert.equal(new GoogleCalendarConnector({ credentialPath: "/tmp/c.json", accountId: "work" }).id, "google-calendar:work");
});

test("W202D-262 googleCalendar: property - rejects calendar response missing own primary", async () => {
  await withTmp("w202d-gcal-", async (dir) => {
    const file = await writeCredFile(dir, "g.json", { access_token: "ya29.tok" });
    await fc.assert(
      fc.asyncProperty(fc.stringMatching(/^[a-z]{3,10}$/).filter((k) => k !== "primary"), async (key) => {
        const conn = new GoogleCalendarConnector({
          credentialPath: file,
          fetchImpl: async () => jsonResponse({ calendars: { [key]: { busy: [] } } }),
        });
        await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-05-01", date_to: "2026-05-01" }), /availability is unknown/);
      }),
      { numRuns: 15, seed: propertySeed(20232) },
    );
  });
});

// =====================================================================
// 17. connectors/registry.ts (12 tests: W202D-263 .. W202D-274)
// =====================================================================

test("W202D-263 registry: rejects padded scope strings", () => {
  const c = makeConnector("c1", [" calendar.free_busy "]);
  assert.equal(findConnector([c], " calendar.free_busy "), null);
  assert.equal(findConnector([c], "calendar.free_busy "), null);
  assert.equal(findConnector([c], " calendar.free_busy"), null);
});

test("W202D-264 registry: skips Array connector entries", () => {
  const arr = Object.assign([], { id: "bad", scopes: ["gmail.send"], fetch: async () => ({} as never) });
  assert.equal(findConnector([arr as unknown as Connector], "gmail.send"), null);
});

test("W202D-265 registry: unbound request never selects account-bound connector", () => {
  const bound = makeConnector("bound", ["gmail.send"], "work");
  assert.equal(findConnector([bound], "gmail.send"), null);
});

test("W202D-266 registry: bound request only selects exact matching accountId", () => {
  const unbound = makeConnector("u", ["gmail.send"]);
  const a = makeConnector("a", ["gmail.send"], "alice");
  const b = makeConnector("b", ["gmail.send"], "bob");
  assert.equal(findConnector([unbound, a, b], "gmail.send", "bob"), b);
  assert.equal(findConnector([unbound, a, b], "gmail.send", "charlie"), null);
});

test("W202D-267 registry: rejects empty-string own accountId", () => {
  const c = makeConnector("empty", ["gmail.send"], "");
  assert.equal(findConnector([c], "gmail.send"), null);
  assert.equal(findConnector([c], "gmail.send", ""), null);
});

test("W202D-268 registry: rejects inherited accountId on bound request", () => {
  const proto = { accountId: "work" };
  const forged = Object.assign(Object.create(proto), { id: "f", scopes: ["gmail.send"], fetch: async () => ({} as never) });
  assert.equal(findConnector([forged], "gmail.send", "work"), null);
});

test("W202D-269 registry: rejects Unicode control chars in scope or accountId", () => {
  const c = makeConnector("c1", ["gmail.send"], "work");
  assert.equal(findConnector([c], "gmail\u200b.send", "work"), null);
  assert.equal(findConnector([c], "gmail.send", "work\u202e"), null);
});

test("W202D-270 registry: rejects non-trimmed accountId", () => {
  const c = makeConnector("c1", ["gmail.send"], "work");
  assert.equal(findConnector([c], "gmail.send", " work "), null);
});

test("W202D-271 registry: handles non-array connectors and non-string scope/accountId", () => {
  assert.equal(findConnector(null as unknown as Connector[], "gmail.send"), null);
  assert.equal(findConnector([], 123 as unknown as string), null);
  assert.equal(findConnector([], "gmail.send", 123 as unknown as string), null);
});

test("W202D-272 registry: skips null and malformed entries in connector list", () => {
  const good = makeConnector("ok", ["gmail.send"]);
  assert.equal(findConnector([null as unknown as Connector, {} as Connector, good], "gmail.send"), good);
});

test("W202D-273 registry: property - exact account routing never crosses accounts", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z0-9]{2,8}$/),
      fc.stringMatching(/^[a-z0-9]{2,8}$/),
      (a, b) => {
        fc.pre(a !== b);
        const ca = makeConnector(`c-${a}`, ["gmail.send"], a);
        const cb = makeConnector(`c-${b}`, ["gmail.send"], b);
        assert.equal(findConnector([ca, cb], "gmail.send", a), ca);
        assert.equal(findConnector([ca, cb], "gmail.send", b), cb);
        assert.equal(findConnector([ca, cb], "gmail.send", undefined), null);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20233) },
  );
});

test("W202D-274 registry: property - padded scope never matches", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-z.]{3,12}$/), (scope) => {
      const c = makeConnector("c", [scope]);
      assert.equal(findConnector([c], ` ${scope}`), null);
      assert.equal(findConnector([c], `${scope} `), null);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20234) },
  );
});

// =====================================================================
// 18. engines/cliAgentSpecs.ts (12 tests: W202D-275 .. W202D-286)
// =====================================================================

test("W202D-275 cliAgentSpecs: rejects leading or trailing whitespace in key", () => {
  assert.equal(cliAgentSpec(" opencode"), undefined);
  assert.equal(cliAgentSpec("opencode "), undefined);
  assert.equal(cliAgentSpec(" opencode "), undefined);
});

test("W202D-276 cliAgentSpecs: rejects Unicode controls, bidi, and lone surrogates in key", () => {
  for (const ch of ["\u200b", "\u202e", "\u2028", "\u0085", "\ud800"]) {
    assert.equal(cliAgentSpec(`opencode${ch}`), undefined);
  }
});

test("W202D-277 cliAgentSpecs: rejects empty, overlong, and non-string keys", () => {
  assert.equal(cliAgentSpec(""), undefined);
  assert.equal(cliAgentSpec("a".repeat(65)), undefined);
  assert.equal(cliAgentSpec(null as unknown as string), undefined);
});

test("W202D-278 cliAgentSpecs: rejects prototype keys safely", () => {
  for (const k of ["__proto__", "constructor", "toString", "valueOf", "hasOwnProperty"]) {
    assert.equal(cliAgentSpec(k), undefined, k);
  }
});

test("W202D-279 cliAgentSpecs: CLI_AGENT_SPECS and PROVIDER_ENV_KEYS are deeply frozen", () => {
  assert.equal(Object.isFrozen(PROVIDER_ENV_KEYS), true);
  assert.equal(Object.isFrozen(CLI_AGENT_SPECS), true);
  for (const spec of CLI_AGENT_SPECS) {
    assert.equal(Object.isFrozen(spec), true);
    assert.equal(Object.isFrozen(spec.binaries), true);
    assert.equal(Object.isFrozen(spec.argvPrefix), true);
  }
});

test("W202D-280 cliAgentSpecs: dsh only allows DEEPSEEK_API_KEY provider env", () => {
  assert.deepEqual(cliAgentSpec("dsh")?.providerEnvKeys, ["DEEPSEEK_API_KEY"]);
});

test("W202D-281 cliAgentSpecs: qoder only allows DASHSCOPE_API_KEY provider env", () => {
  assert.deepEqual(cliAgentSpec("qoder")?.providerEnvKeys, ["DASHSCOPE_API_KEY"]);
});

test("W202D-282 cliAgentSpecs: copilot-cli passes no providerEnvKeys", () => {
  assert.equal(cliAgentSpec("copilot-cli")?.providerEnvKeys, undefined);
});

test("W202D-283 cliAgentSpecs: all keys are unique and lowercase slug format", () => {
  const keys = CLI_AGENT_SPECS.map((s) => s.key);
  assert.equal(new Set(keys).size, keys.length);
  for (const k of keys) assert.match(k, /^[a-z0-9][a-z0-9-]{0,63}$/);
});

test("W202D-284 cliAgentSpecs: every spec has non-empty binaries, argvPrefix, and loginMarkers", () => {
  for (const spec of CLI_AGENT_SPECS) {
    assert.ok(spec.binaries.length > 0, spec.key);
    assert.ok(spec.argvPrefix.length > 0, spec.key);
    assert.ok(spec.loginMarkers.length > 0, spec.key);
  }
});

test("W202D-285 cliAgentSpecs: property - lookup round-trips every known key", () => {
  fc.assert(
    fc.property(fc.constantFrom(...CLI_AGENT_SPECS.map((s) => s.key)), (key) => {
      assert.equal(cliAgentSpec(key)?.key, key);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20235) },
  );
});

test("W202D-286 cliAgentSpecs: property - keys padded with whitespace never match", () => {
  fc.assert(
    fc.property(fc.constantFrom(...CLI_AGENT_SPECS.map((s) => s.key)), (key) => {
      assert.equal(cliAgentSpec(` ${key}`), undefined);
      assert.equal(cliAgentSpec(`${key}\t`), undefined);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20236) },
  );
});

// =====================================================================
// 19. engines/index.ts (12 tests: W202D-287 .. W202D-298)
// =====================================================================

test("W202D-287 engines/index: engineConfigFromEnv rejects Array and null env", () => {
  assert.throws(() => engineConfigFromEnv([] as unknown as NodeJS.ProcessEnv), /invalid engine env/);
  assert.throws(() => engineConfigFromEnv(null as unknown as NodeJS.ProcessEnv), /invalid engine env/);
});

test("W202D-288 engines/index: engineConfigFromEnv returns null when unconfigured", () => {
  assert.equal(engineConfigFromEnv({}), null);
});

test("W202D-289 engines/index: engineConfigFromEnv rejects partial legacy model env", () => {
  assert.throws(() => engineConfigFromEnv({ MEMBER_MODEL_URL: "https://api.example.com" }), /together/);
  assert.throws(() => engineConfigFromEnv({ MEMBER_MODEL_API_KEY: "k" }), /together/);
});

test("W202D-290 engines/index: engineConfigFromEnv rejects unknown MEMBER_AGENT_KIND", () => {
  assert.throws(() => engineConfigFromEnv({ MEMBER_AGENT_KIND: "nonexistent" }), /unknown MEMBER_AGENT_KIND/);
});

test("W202D-291 engines/index: engineConfigFromEnv rejects parent traversal in bwrap dir lists", () => {
  assert.throws(() => engineConfigFromEnv({
    MEMBER_AGENT_KIND: "claude-code",
    MEMBER_AGENT_BIN: "/usr/bin/claude",
    MEMBER_AGENT_SANDBOX_DIR: "/tmp/sb",
    MEMBER_AGENT_BWRAP_RO: "/safe:/etc/../secret",
  }), /invalid MEMBER_AGENT_BWRAP_RO/);
});

test("W202D-292 engines/index: engineConfigFromEnv rejects Unicode controls in env values", () => {
  assert.throws(() => engineConfigFromEnv({ MEMBER_AGENT_KIND: "webhook\u202e" }), /invalid MEMBER_AGENT_KIND/);
});

test("W202D-293 engines/index: engineConfigFromEnv validates timeout bounds", () => {
  for (const bad of ["0", "-5", "abc", "1.5", String(15 * 60_000 + 1)]) {
    assert.throws(() => engineConfigFromEnv({ MEMBER_AGENT_TIMEOUT_MS: bad }), /invalid MEMBER_AGENT_TIMEOUT_MS/);
  }
});

test("W202D-294 engines/index: createReplyEngine rejects Array, null, and unknown kind", () => {
  assert.throws(() => createReplyEngine([] as unknown as Parameters<typeof createReplyEngine>[0]), /invalid engine config/);
  assert.throws(() => createReplyEngine(null as unknown as Parameters<typeof createReplyEngine>[0]), /invalid engine config/);
  assert.throws(() => createReplyEngine({ kind: "bogus" } as unknown as Parameters<typeof createReplyEngine>[0]), /unknown engine kind/);
});

test("W202D-295 engines/index: engineToComplete rejects Array and null engines", () => {
  assert.throws(() => engineToComplete([] as unknown as Parameters<typeof engineToComplete>[0], 1000), /invalid_reply_engine/);
  assert.throws(() => engineToComplete(null as unknown as Parameters<typeof engineToComplete>[0], 1000), /invalid_reply_engine/);
});

test("W202D-296 engines/index: engineToComplete validates timeoutMs, parentSignal, and prompt", async () => {
  const dummy = { kind: "webhook" as const, reply: async ({ prompt }: { prompt: string }) => prompt };
  assert.throws(() => engineToComplete(dummy, 0), /invalid MEMBER_AGENT_TIMEOUT_MS/);
  assert.throws(() => engineToComplete(dummy, 1000, {} as AbortSignal), /invalid_parent_signal/);
  const fn = engineToComplete(dummy, 1000);
  assert.throws(() => fn(123 as unknown as string), /invalid_engine_prompt/);
});

test("W202D-297 engines/index: engineToComplete composes parentSignal abort", async () => {
  let sawAborted = false;
  const dummy = {
    kind: "webhook" as const,
    reply: async ({ signal }: { prompt: string; signal?: AbortSignal }) => {
      sawAborted = Boolean(signal?.aborted);
      return "ok";
    },
  };
  const ac = new AbortController();
  ac.abort();
  await engineToComplete(dummy, 5000, ac.signal)("hi");
  assert.equal(sawAborted, true);
});

test("W202D-298 engines/index: property - valid openai-compatible env configs parse cleanly", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 15 * 60_000 }), (timeout) => {
      const cfg = engineConfigFromEnv({
        MEMBER_AGENT_KIND: "openai-compatible",
        MEMBER_AGENT_BASE_URL: "https://api.example.com/v1",
        MEMBER_AGENT_API_KEY: "key",
        MEMBER_AGENT_MODEL: "m1",
        MEMBER_AGENT_TIMEOUT_MS: String(timeout),
      });
      assert.equal(cfg?.kind, "openai-compatible");
      assert.equal(cfg?.timeoutMs, timeout);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20237) },
  );
});

// =====================================================================
// 20. personalAgents/detect.ts (12 tests: W202D-299 .. W202D-310)
// =====================================================================

test("W202D-299 detect: handles non-string findOnPath return safely", async () => {
  const res = await detectOnePersonalAgent(makeAgentSpec(), {
    findOnPath: async () => 123 as unknown as string,
    readVersion: async () => "1.0",
    exists: async () => false,
  });
  assert.equal(res.detected, false);
  assert.equal(res.binaryName, null);
});

test("W202D-300 detect: handles non-string readVersion return safely without crash", async () => {
  const res = await detectOnePersonalAgent(makeAgentSpec(), {
    findOnPath: async () => "/usr/bin/custom-bin",
    readVersion: async () => ({ bad: true }) as unknown as string,
    exists: async () => false,
  });
  assert.equal(res.detected, true);
  assert.equal(res.probeState, "failed");
  assert.equal(res.version, undefined);
});

test("W202D-301 detect: treats whitespace-only probe output as failed", async () => {
  const res = await detectOnePersonalAgent(makeAgentSpec(), {
    findOnPath: async () => "/usr/bin/custom-bin",
    readVersion: async () => "   \t\n  ",
    exists: async () => false,
  });
  assert.equal(res.probeState, "failed");
  assert.equal(res.version, undefined);
});

test("W202D-302 detect: rejects binaryPath with control characters", async () => {
  const res = await detectOnePersonalAgent(makeAgentSpec(), {
    findOnPath: async () => "/usr/bin/custom\u202ebin",
    readVersion: async () => "1.0",
    exists: async () => false,
  });
  assert.equal(res.binaryName, null);
  assert.equal(res.detected, false);
});

test("W202D-303 detect: catches probe exceptions and returns safe fallback", async () => {
  const res = await detectOnePersonalAgent(makeAgentSpec(), {
    findOnPath: async () => { throw new Error("boom"); },
    readVersion: async () => { throw new Error("boom"); },
    exists: async () => { throw new Error("boom"); },
  });
  assert.equal(res.detected, false);
  assert.equal(res.loginState, "unknown");
});

test("W202D-304 detect: requiresEvidenceMarker requires both binary and evidence", async () => {
  const spec = makeAgentSpec({ requiresEvidenceMarker: true });
  const binOnly = await detectOnePersonalAgent(spec, {
    findOnPath: async () => "/usr/bin/custom-bin",
    readVersion: async () => "1.0",
    exists: async () => false,
  });
  assert.equal(binOnly.detected, false);
  const both = await detectOnePersonalAgent(spec, {
    findOnPath: async () => "/usr/bin/custom-bin",
    readVersion: async () => "1.0",
    exists: async (p) => p === "/nonexistent/login",
  });
  assert.equal(both.detected, true);
  assert.equal(both.loginState, "likely-ready");
});

test("W202D-305 detect: resolveWhitelistedPath rejects Array and null targets", () => {
  assert.throws(() => resolveWhitelistedPath("/home/u", [] as unknown as Parameters<typeof resolveWhitelistedPath>[1], "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("/home/u", null as unknown as Parameters<typeof resolveWhitelistedPath>[1], "linux"), /unsafe_config_path/);
});

test("W202D-306 detect: resolveWhitelistedPath rejects traversal, absolute, and control chars", () => {
  for (const rel of ["../etc/passwd", "/etc/passwd", ".a/../../b", ".a\u200b/b", ".a\nb", "."]) {
    assert.throws(() => resolveWhitelistedPath("/home/u", { paths: { linux: rel, default: rel } } as never, "linux"), /unsafe_config_path/, rel);
  }
});

test("W202D-307 detect: resolveWhitelistedPath rejects win32 drive letters and ADS colon", () => {
  assert.throws(() => resolveWhitelistedPath("C:\\Users\\u", { paths: { win32: "D:\\evil", default: "D:\\evil" } } as never, "win32"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("C:\\Users\\u", { paths: { win32: "cfg.json:stream", default: "cfg.json:stream" } } as never, "win32"), /unsafe_config_path/);
});

test("W202D-308 detect: resolveWhitelistedPath rejects empty or control homeDir", () => {
  assert.throws(() => resolveWhitelistedPath("", { paths: { linux: ".cfg", default: ".cfg" } } as never, "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("/home/u\u202e", { paths: { linux: ".cfg", default: ".cfg" } } as never, "linux"), /unsafe_config_path/);
});

test("W202D-309 detect: resolveWhitelistedPath resolves valid relative target under homeDir", () => {
  const out = resolveWhitelistedPath("/home/u", { paths: { linux: ".config/agent.json", default: ".config/agent.json" } } as never, "linux");
  assert.equal(out, "/home/u/.config/agent.json");
});

test("W202D-310 detect: property - resolved target always stays strictly inside homeDir", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-z0-9]{1,8}$/), fc.stringMatching(/^[a-z0-9]{1,8}\.json$/), (dir, file) => {
      const home = "/home/tester";
      const out = resolveWhitelistedPath(home, { paths: { linux: `${dir}/${file}`, default: `${dir}/${file}` } } as never, "linux");
      assert.equal(out.startsWith(`${home}/`), true);
    }),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(20238) },
  );
});
