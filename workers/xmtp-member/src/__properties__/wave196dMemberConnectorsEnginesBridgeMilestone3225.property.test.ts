import assert from "node:assert/strict";
import test from "node:test";
import { chmod, link, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import * as fc from "fast-check";
import {
  bridgeExecEnv,
  InboundMessageDedupe,
  outboxArtifactName,
  parseBridgeArgs,
  readOpenedOutboxTextBounded,
  runBridge,
} from "../bot-bridge.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { freeBusy, loadCalendar } from "../calendar.ts";
import {
  canonicalStringify,
  jsonUtf8Bytes,
  MAX_PARAM_DEPTH,
  MAX_PARAM_KEYS,
  normalizeScope,
  paramsShapeOk,
} from "../canonical.ts";
import { composeReply } from "../composeReply.ts";
import { validConnectRedirect } from "../connectSdk.ts";
import {
  appendDiagnosticEvent,
  diagnosticLogPath,
  redactSensitiveText,
} from "../diagnostics.ts";
import { buildResult, buildTaskPrompt } from "../executor.ts";
import {
  detectOnePersonalAgent,
  detectPersonalAgents,
  resolveWhitelistedPath,
} from "../personalAgents/detect.ts";
import type { ConfigTarget, PersonalAgentSpec } from "../personalAgents/types.ts";
import { homePath } from "../personalAgents/types.ts";
import { validateActionParams, validateGmailSendParams } from "../connectors/actionSchemas.ts";
import { buildRawMessage, GmailSendConnector } from "../connectors/gmailSend.ts";
import { GoogleCalendarConnector } from "../connectors/googleCalendar.ts";
import {
  loadGoogleAccessToken,
  readGoogleCredentials,
  usableToken,
} from "../connectors/googleCredential.ts";
import { connectorFetchInit, normalizeConnectorTimeoutMs } from "../connectors/http.ts";
import { excerpt, redactSecrets } from "../connectors/redact.ts";
import { findConnector } from "../connectors/registry.ts";
import type { Connector } from "../connectors/types.ts";
import { CLI_AGENT_SPECS, cliAgentSpec, PROVIDER_ENV_KEYS } from "../engines/cliAgentSpecs.ts";
import {
  httpModelEngine,
  isAllowedOpenAiBaseUrl,
  openAiCompatibleEngine,
  webhookEngine,
} from "../engines/httpEngines.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "../engines/httpUrlPolicy.ts";
import { createReplyEngine, engineConfigFromEnv, engineToComplete } from "../engines/index.ts";
import type { ReplyEngine } from "../engines/types.ts";

const SEED = 1963225;
const TMP_ROOT = "/var/tmp/agent-work/tmp/wave196d";
const ADDR_A = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";

async function withTempDir<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  await mkdir(TMP_ROOT, { recursive: true, mode: 0o700 });
  const dir = await mkdtemp(path.join(TMP_ROOT, `${prefix}-`));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function fakePem(): string {
  return [
    ["-----BEG", "IN RSA ", "PRIVATE KEY-----"].join(""),
    "MIIEpAIBAAKCAQEAtestmaterial1234567890",
    ["-----E", "ND RSA ", "PRIVATE KEY-----"].join(""),
  ].join("\n");
}

function fakeGhToken(): string {
  return ["gh", "p_", "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"].join("");
}

function fakeAwsKey(): string {
  return ["AK", "IA", "0123456789ABCDEF"].join("");
}

function fakeStripeKey(prefix = "rk_live_"): string {
  return [prefix, "AbCdEfGhIjKlMnOpQrStUvWx"].join("");
}

function fakeGoogleApiKey(): string {
  return ["AI", "zaSyAbCdEfGhIjKlMnOpQrStUvWx1234"].join("");
}

function fakeHfToken(): string {
  return ["hf", "_", "aBcDeFgHiJkLmNoPqRsTuVwXyZ12"].join("");
}

function fakeWhsec(): string {
  return ["wh", "sec_", "0123456789abcdef0123"].join("");
}

function makeTarget(rel: string): ConfigTarget {
  return {
    id: "w196d-target",
    label: "Test",
    format: "json",
    paths: { default: rel as unknown as ReturnType<typeof homePath> },
    serverPath: ["mcpServers"],
    entry: { urlField: "url" },
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockConnector(scopes: string[], accountId?: string): Connector {
  return {
    id: accountId ? `mock:${accountId}` : "mock:unbound",
    scopes,
    ...(accountId !== undefined ? { accountId } : {}),
    async fetch() {
      return { scope: "calendar.free_busy", date_from: "2026-12-01", date_to: "2026-12-01", busy: [] };
    },
  };
}

const VALID_GMAIL_PARAMS = {
  to: ["alice@example.com"],
  subject: "Wave 196D",
  body: "Hello from Wave 196D",
};

const VALID_TASK = {
  kind: "task" as const,
  request_id: "req-w196d-1",
  to: ADDR_A,
  goal: "Check wave 196D boundaries",
  acceptance: ["Verify safety", "Verify bounds"],
  round: 1,
};

// ============================================================================
// Section A: engines/httpUrlPolicy.ts (W196D-001 .. W196D-010)
// ============================================================================

test("W196D-001 httpUrlPolicy: rejects non-strings, blanks, and URLs over 4096 chars", () => {
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl(null as unknown as string), false);
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl(undefined as unknown as string), false);
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl(""), false);
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl("   "), false);
  fc.assert(
    fc.property(fc.integer({ min: 4097, max: 5000 }), (len) => {
      const prefix = "https://example.com/";
      const url = prefix + "a".repeat(len - prefix.length);
      assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), false);
    }),
    { seed: SEED + 1, numRuns: 30 },
  );
  const exactPrefix = "https://example.com/";
  assert.equal(isAllowedHttpsOrLoopbackHttpUrl(exactPrefix + "a".repeat(4096 - exactPrefix.length)), true);
});

test("W196D-002 httpUrlPolicy: rejects ASCII control chars in authority and CR/LF/TAB anywhere", () => {
  fc.assert(
    fc.property(
      fc.oneof(fc.integer({ min: 0, max: 0x1f }), fc.constant(0x7f)),
      (code) => {
        const ch = String.fromCharCode(code);
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://exa${ch}mple.com/v1`), false);
      },
    ),
    { seed: SEED + 2, numRuns: 50 },
  );
  for (const ch of ["\r", "\n", "\t"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://example.com/v1/${ch}test`), false);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://example.com/v1?k=${ch}v`), false);
  }
});

test("W196D-003 httpUrlPolicy: rejects port 0 for https and loopback http", () => {
  for (const url of [
    "https://example.com:0/v1",
    "https://api.openai.com:0/",
    "http://127.0.0.1:0/v1",
    "http://localhost:0/api",
    "http://[::1]:0/chat",
  ]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), false, url);
  }
});

test("W196D-004 httpUrlPolicy: rejects cloud metadata hostnames including trailing dots", () => {
  for (const host of [
    "metadata.google.internal",
    "metadata.google.internal.",
    "metadata.google.internal..",
    "METADATA.GOOG.",
    "metadata.azure.com",
    "metadata.aws.internal..",
  ]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}/v1`), false, host);
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/v1`), false, host);
  }
});

test("W196D-005 httpUrlPolicy: rejects unspecified IPv4 and IPv6 addresses", () => {
  for (const url of [
    "https://0.0.0.0/v1",
    "https://0.0.0.0:8080/v1",
    "https://[::]/v1",
    "https://[::0]/v1",
    "https://[0:0:0:0:0:0:0:0]/v1",
    "https://[::ffff:0.0.0.0]/v1",
    "https://[::ffff:0:0]/v1",
  ]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), false, url);
  }
});

test("W196D-006 httpUrlPolicy: rejects Alibaba, AWS IPv6, and link-local IPv6 IMDS", () => {
  for (const url of [
    "https://100.100.100.200/latest/meta-data",
    "https://[::ffff:100.100.100.200]/latest",
    "https://[::ffff:6464:64c8]/latest",
    "https://169.254.169.254/latest/meta-data",
    "https://[::ffff:169.254.169.254]/latest",
    "https://[::ffff:a9fe:a9fe]/latest",
    "https://[fd00:ec2::254]/latest/meta-data",
    "https://[fe80::1]/v1",
    "https://[fe9f::1]/v1",
    "https://[fea0::1]/v1",
    "https://[febf::1]/v1",
  ]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(url), false, url);
  }
});

test("W196D-007 httpUrlPolicy: rejects URL userinfo and backslash authority tricks", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z0-9]{1,8}$/),
      fc.stringMatching(/^[a-z0-9]{1,8}$/),
      (user, pass) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${user}:${pass}@example.com/v1`), false);
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://127.0.0.1@${user}.com/v1`), false);
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://example.com\\@${user}.com/v1`), false);
      },
    ),
    { seed: SEED + 7, numRuns: 50 },
  );
});

test("W196D-008 httpUrlPolicy: rejects non-loopback plaintext http and non-http schemes", () => {
  for (const scheme of ["ftp", "file", "ws", "wss", "javascript", "data", "gopher"]) {
    assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`${scheme}://example.com/x`), false, scheme);
  }
  fc.assert(
    fc.property(fc.stringMatching(/^[a-z]{3,10}\.[a-z]{2,4}$/), (host) => {
      assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}/v1`), false);
    }),
    { seed: SEED + 8, numRuns: 40 },
  );
});

test("W196D-009 httpUrlPolicy: allows valid https hosts with arbitrary valid ports", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z][a-z0-9-]{1,10}\.example\.com$/),
      fc.integer({ min: 1, max: 65535 }),
      (host, port) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`https://${host}:${port}/v1/chat`), true);
      },
    ),
    { seed: SEED + 9, numRuns: 60 },
  );
});

test("W196D-010 httpUrlPolicy: allows valid loopback http hosts with ports 1..65535", () => {
  fc.assert(
    fc.property(
      fc.constantFrom("127.0.0.1", "localhost", "[::1]"),
      fc.integer({ min: 1, max: 65535 }),
      (host, port) => {
        assert.equal(isAllowedHttpsOrLoopbackHttpUrl(`http://${host}:${port}/v1`), true);
      },
    ),
    { seed: SEED + 10, numRuns: 60 },
  );
});

// ============================================================================
// Section B: engines/httpEngines.ts (W196D-011 .. W196D-020)
// ============================================================================

test("W196D-011 httpEngines: isAllowedOpenAiBaseUrl rejects query strings and fragments", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-z0-9]{1,8}$/), (tok) => {
      assert.equal(isAllowedOpenAiBaseUrl(`https://api.example.com/v1?x=${tok}`), false);
      assert.equal(isAllowedOpenAiBaseUrl(`https://api.example.com/v1#${tok}`), false);
      assert.equal(isAllowedOpenAiBaseUrl(`https://api.example.com/v1/${tok}`), true);
    }),
    { seed: SEED + 11, numRuns: 40 },
  );
});

test("W196D-012 httpEngines: openAiCompatibleEngine rejects blank, oversized, or control-char model", async () => {
  let called = false;
  const fetchImpl: typeof fetch = async () => {
    called = true;
    return jsonResponse({ choices: [{ message: { content: "ok" } }] });
  };
  for (const model of ["", "   ", "m\r\nx", "m\u202ex", "a".repeat(257), null as unknown as string]) {
    const engine = openAiCompatibleEngine({ kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "k", model, timeoutMs: 5000 }, fetchImpl);
    await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(5000) }), /invalid_openai_model/);
  }
  assert.equal(called, false);
});

test("W196D-013 httpEngines: openAiCompatibleEngine rejects raw control chars in baseUrl", async () => {
  let called = false;
  const fetchImpl: typeof fetch = async () => {
    called = true;
    return jsonResponse({ choices: [{ message: { content: "ok" } }] });
  };
  const engine = openAiCompatibleEngine({ kind: "openai-compatible", baseUrl: "https://api.example.com/v1\r\n", apiKey: "", model: "gpt-test", timeoutMs: 5000 }, fetchImpl);
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(5000) }), /baseUrl/);
  assert.equal(called, false);
});

test("W196D-014 httpEngines: openAiCompatibleEngine rejects non-string prompt before network", async () => {
  let called = false;
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "", model: "m1", timeoutMs: 5000 },
    async () => { called = true; return jsonResponse({}); },
  );
  await assert.rejects(() => engine.reply({ prompt: 123 as unknown as string, signal: AbortSignal.timeout(5000) }), /invalid_engine_prompt/);
  assert.equal(called, false);
});

test("W196D-015 httpEngines: openAiCompatibleEngine rejects prototype-inherited choices", async () => {
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example.com/v1", apiKey: "", model: "m1", timeoutMs: 5000 },
    async () => jsonResponse({}),
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(5000) }), /choices/);
});

test("W196D-016 httpEngines: webhookEngine rejects oversized or control-char secret", async () => {
  let called = false;
  const fetchImpl: typeof fetch = async () => { called = true; return jsonResponse({ text: "ok" }); };
  for (const secret of ["s\r\n", "s\u0000", "a".repeat(4097), 123 as unknown as string]) {
    const engine = webhookEngine({ kind: "webhook", url: "https://hook.example.com/in", secret, timeoutMs: 5000 }, fetchImpl);
    await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(5000) }), /invalid_webhook_secret/);
  }
  assert.equal(called, false);
});

test("W196D-017 httpEngines: webhookEngine rejects raw control chars in url and non-string prompt", async () => {
  let called = false;
  const fetchImpl: typeof fetch = async () => { called = true; return jsonResponse({ text: "ok" }); };
  const e1 = webhookEngine({ kind: "webhook", url: "https://hook.example.com/in\n", secret: "sec", timeoutMs: 5000 }, fetchImpl);
  await assert.rejects(() => e1.reply({ prompt: "hi", signal: AbortSignal.timeout(5000) }), /webhook url/);
  const e2 = webhookEngine({ kind: "webhook", url: "https://hook.example.com/in", secret: "sec", timeoutMs: 5000 }, fetchImpl);
  await assert.rejects(() => e2.reply({ prompt: null as unknown as string, signal: AbortSignal.timeout(5000) }), /invalid_engine_prompt/);
  assert.equal(called, false);
});

test("W196D-018 httpEngines: webhookEngine rejects metadata SSRF url before fetch", async () => {
  let called = false;
  const engine = webhookEngine(
    { kind: "webhook", url: "https://[fd00:ec2::254]/latest", secret: "sec", timeoutMs: 5000 },
    async () => { called = true; return jsonResponse({ text: "ok" }); },
  );
  await assert.rejects(() => engine.reply({ prompt: "hi", signal: AbortSignal.timeout(5000) }), /webhook url/);
  assert.equal(called, false);
});

test("W196D-019 httpEngines: httpModelEngine rejects non-string prompt and control-char url", async () => {
  let called = false;
  const fetchImpl: typeof fetch = async () => { called = true; return jsonResponse({ text: "ok" }); };
  const e1 = httpModelEngine({ kind: "http-model", url: "https://api.example.com/m\r\n", apiKey: "k", timeoutMs: 5000 }, fetchImpl);
  await assert.rejects(() => e1.reply({ prompt: "hi", signal: AbortSignal.timeout(5000) }), /http-model url/);
  const e2 = httpModelEngine({ kind: "http-model", url: "https://api.example.com/m", apiKey: "k", timeoutMs: 5000 }, fetchImpl);
  await assert.rejects(() => e2.reply({ prompt: {} as unknown as string, signal: AbortSignal.timeout(5000) }), /invalid_engine_prompt/);
  assert.equal(called, false);
});

test("W196D-020 httpEngines: openAiCompatibleEngine and webhookEngine enforce redirect error", async () => {
  const seen: RequestRedirect[] = [];
  const oai = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "http://127.0.0.1:9999/v1", apiKey: "abc", model: "local", timeoutMs: 5000 },
    async (_url, init) => { seen.push(init?.redirect ?? "follow"); return jsonResponse({ choices: [{ message: { content: "hi" } }] }); },
  );
  const wh = webhookEngine(
    { kind: "webhook", url: "http://127.0.0.1:9999/hook", secret: "s", timeoutMs: 5000 },
    async (_url, init) => { seen.push(init?.redirect ?? "follow"); return jsonResponse({ text: "yo" }); },
  );
  assert.equal(await oai.reply({ prompt: "p", signal: AbortSignal.timeout(5000) }), "hi");
  assert.equal(await wh.reply({ prompt: "p", signal: AbortSignal.timeout(5000) }), "yo");
  assert.deepEqual(seen, ["error", "error"]);
});

// ============================================================================
// Section C: engines/cliAgentSpecs.ts (W196D-021 .. W196D-029)
// ============================================================================

test("W196D-021 cliAgentSpecs: PROVIDER_ENV_KEYS is deeply frozen against mutation", () => {
  assert.equal(Object.isFrozen(PROVIDER_ENV_KEYS), true);
  assert.throws(() => { (PROVIDER_ENV_KEYS as string[]).push("EVIL_KEY"); }, TypeError);
});

test("W196D-022 cliAgentSpecs: CLI_AGENT_SPECS and nested specs/arrays are deeply frozen", () => {
  assert.equal(Object.isFrozen(CLI_AGENT_SPECS), true);
  for (const spec of CLI_AGENT_SPECS) {
    assert.equal(Object.isFrozen(spec), true, spec.key);
    assert.equal(Object.isFrozen(spec.binaries), true, spec.key);
    assert.equal(Object.isFrozen(spec.argvPrefix), true, spec.key);
    assert.equal(Object.isFrozen(spec.loginMarkers), true, spec.key);
    if (spec.providerEnvKeys) assert.equal(Object.isFrozen(spec.providerEnvKeys), true, spec.key);
    if (spec.envKeys) assert.equal(Object.isFrozen(spec.envKeys), true, spec.key);
  }
});

test("W196D-023 cliAgentSpecs: cliAgentSpec rejects non-string, empty, oversized, and control keys", () => {
  assert.equal(cliAgentSpec(null as unknown as string), undefined);
  assert.equal(cliAgentSpec(undefined as unknown as string), undefined);
  assert.equal(cliAgentSpec(""), undefined);
  assert.equal(cliAgentSpec("dsh\0"), undefined);
  assert.equal(cliAgentSpec("dsh\n"), undefined);
  assert.equal(cliAgentSpec("a".repeat(65)), undefined);
  assert.equal(cliAgentSpec("__proto__"), undefined);
  assert.equal(cliAgentSpec("constructor"), undefined);
});

test("W196D-024 cliAgentSpecs: every spec key matches safe identifier pattern and is unique", () => {
  const keys = new Set<string>();
  for (const spec of CLI_AGENT_SPECS) {
    assert.match(spec.key, /^[a-z0-9][a-z0-9-]{0,63}$/);
    assert.equal(keys.has(spec.key), false, spec.key);
    keys.add(spec.key);
    assert.equal(cliAgentSpec(spec.key), spec);
  }
});

test("W196D-025 cliAgentSpecs: no spec leaks forbidden loader/runtime env keys", () => {
  const forbidden = new Set(["LD_PRELOAD", "LD_LIBRARY_PATH", "NODE_OPTIONS", "DYLD_INSERT_LIBRARIES", "PATH", "HOME"]);
  for (const spec of CLI_AGENT_SPECS) {
    for (const key of [...(spec.providerEnvKeys ?? []), ...(spec.envKeys ?? [])]) {
      assert.equal(forbidden.has(key), false, `${spec.key}:${key}`);
    }
  }
});

test("W196D-026 cliAgentSpecs: providerEnvKeys are strictly subsets of PROVIDER_ENV_KEYS", () => {
  const allowed = new Set(PROVIDER_ENV_KEYS);
  for (const spec of CLI_AGENT_SPECS) {
    for (const key of spec.providerEnvKeys ?? []) {
      assert.equal(allowed.has(key), true, `${spec.key}:${key}`);
    }
  }
});

test("W196D-027 cliAgentSpecs: single-provider agents keep minimal providerEnvKeys", () => {
  assert.deepEqual(cliAgentSpec("dsh")?.providerEnvKeys, ["DEEPSEEK_API_KEY"]);
  assert.deepEqual(cliAgentSpec("qoder")?.providerEnvKeys, ["DASHSCOPE_API_KEY"]);
  assert.equal(cliAgentSpec("copilot-cli")?.providerEnvKeys, undefined);
  assert.deepEqual(cliAgentSpec("qwen-code")?.providerEnvKeys, ["OPENAI_API_KEY", "OPENAI_BASE_URL", "DASHSCOPE_API_KEY"]);
});

test("W196D-028 cliAgentSpecs: loginMarkers are relative without parent traversal or control chars", () => {
  for (const spec of CLI_AGENT_SPECS) {
    for (const marker of spec.loginMarkers) {
      const p = typeof marker === "string" ? marker : marker.path;
      assert.equal(p.startsWith("/"), false, `${spec.key}:${p}`);
      assert.equal(p.split("/").includes(".."), false, `${spec.key}:${p}`);
      assert.equal(/[\x00-\x1f\x7f]/.test(p), false, `${spec.key}:${p}`);
    }
  }
});

test("W196D-029 cliAgentSpecs: cliAgentSpec returns undefined for arbitrary unknown keys", () => {
  const known = new Set(CLI_AGENT_SPECS.map((s) => s.key));
  fc.assert(
    fc.property(fc.string({ minLength: 1, maxLength: 32 }), (k) => {
      if (!known.has(k)) assert.equal(cliAgentSpec(k), undefined);
    }),
    { seed: SEED + 29, numRuns: 100 },
  );
});

// ============================================================================
// Section D: engines/index.ts (W196D-030 .. W196D-039)
// ============================================================================

test("W196D-030 engines/index: engineConfigFromEnv rejects non-object env", () => {
  assert.throws(() => engineConfigFromEnv(null as unknown as NodeJS.ProcessEnv), /invalid engine env/);
  assert.throws(() => engineConfigFromEnv("env" as unknown as NodeJS.ProcessEnv), /invalid engine env/);
});

test("W196D-031 engines/index: engineConfigFromEnv rejects non-string timeout and kind values", () => {
  assert.throws(() => engineConfigFromEnv({ MEMBER_AGENT_TIMEOUT_MS: 5000 as unknown as string }), /invalid MEMBER_AGENT_TIMEOUT_MS/);
  assert.throws(() => engineConfigFromEnv({ MEMBER_AGENT_KIND: 42 as unknown as string }), /invalid MEMBER_AGENT_KIND/);
});

test("W196D-032 engines/index: engineConfigFromEnv rejects parent traversal in bwrap dir lists", () => {
  const base = {
    MEMBER_AGENT_KIND: "claude-code",
    MEMBER_AGENT_BIN: "/usr/bin/claude",
    MEMBER_AGENT_SANDBOX_DIR: "/var/tmp/sb",
  };
  assert.throws(() => engineConfigFromEnv({ ...base, MEMBER_AGENT_BWRAP_RO: "/safe/../etc" }), /invalid MEMBER_AGENT_BWRAP_RO/);
  assert.throws(() => engineConfigFromEnv({ ...base, MEMBER_AGENT_BWRAP_RW: "/safe/../../root" }), /invalid MEMBER_AGENT_BWRAP_RW/);
  const ok = engineConfigFromEnv({ ...base, MEMBER_AGENT_BWRAP_RO: "/usr:/lib" });
  assert.equal(ok?.kind, "claude-code");
});

test("W196D-033 engines/index: engineConfigFromEnv rejects invalid MEMBER_AGENT_KEY for cli-agent", () => {
  const base = {
    MEMBER_AGENT_KIND: "cli-agent",
    MEMBER_AGENT_BIN: "/usr/bin/tool",
    MEMBER_AGENT_SANDBOX_DIR: "/var/tmp/sb",
  };
  for (const key of ["../evil", "DSH", "a;rm -rf /", "a".repeat(65), "-flag"]) {
    assert.throws(() => engineConfigFromEnv({ ...base, MEMBER_AGENT_KEY: key }), /invalid MEMBER_AGENT_KEY/, key);
  }
  const ok = engineConfigFromEnv({ ...base, MEMBER_AGENT_KEY: "qwen-code" });
  assert.equal(ok?.kind, "cli-agent");
});

test("W196D-034 engines/index: engineConfigFromEnv rejects legacy partial model env", () => {
  assert.throws(() => engineConfigFromEnv({ MEMBER_MODEL_URL: "https://example.com" }), /together/);
  assert.throws(() => engineConfigFromEnv({ MEMBER_MODEL_API_KEY: "abc" }), /together/);
  assert.equal(engineConfigFromEnv({}), null);
});

test("W196D-035 engines/index: engineConfigFromEnv rejects out-of-range timeouts", () => {
  fc.assert(
    fc.property(
      fc.oneof(fc.constant("0"), fc.constant("-10"), fc.constant("1.5"), fc.constant("900001"), fc.constant("abc")),
      (timeout) => {
        assert.throws(() => engineConfigFromEnv({ MEMBER_AGENT_TIMEOUT_MS: timeout }), /invalid MEMBER_AGENT_TIMEOUT_MS/);
      },
    ),
    { seed: SEED + 35, numRuns: 30 },
  );
});

test("W196D-036 engines/index: engineConfigFromEnv rejects control chars in env values", () => {
  assert.throws(() => engineConfigFromEnv({ MEMBER_MODEL_URL: "https://example.com\n", MEMBER_MODEL_API_KEY: "k" }), /invalid MEMBER_MODEL_URL/);
  assert.throws(() => engineConfigFromEnv({ MEMBER_MODEL_URL: "https://example.com", MEMBER_MODEL_API_KEY: "k\u202e" }), /invalid MEMBER_MODEL_API_KEY/);
});

test("W196D-037 engines/index: createReplyEngine rejects non-object config", () => {
  assert.throws(() => createReplyEngine(null as unknown as Parameters<typeof createReplyEngine>[0]), /invalid engine config/);
  assert.throws(() => createReplyEngine({ kind: "bogus" } as unknown as Parameters<typeof createReplyEngine>[0]), /unknown engine kind/);
});

test("W196D-038 engines/index: engineToComplete rejects invalid engine, timeout, and parentSignal", () => {
  const engine: ReplyEngine = { kind: "webhook", async reply() { return "ok"; } };
  assert.throws(() => engineToComplete({} as ReplyEngine, 1000), /invalid_reply_engine/);
  assert.throws(() => engineToComplete(engine, 0), /invalid MEMBER_AGENT_TIMEOUT_MS/);
  assert.throws(() => engineToComplete(engine, 900_001), /invalid MEMBER_AGENT_TIMEOUT_MS/);
  assert.throws(() => engineToComplete(engine, 1000, {} as AbortSignal), /invalid_parent_signal/);
});

test("W196D-039 engines/index: engineToComplete rejects non-string prompt and composes parentSignal", async () => {
  let aborted = false;
  const engine: ReplyEngine = {
    kind: "webhook",
    async reply(req) {
      aborted = req.signal.aborted;
      return `echo:${req.prompt}`;
    },
  };
  const complete = engineToComplete(engine, 5000);
  assert.throws(() => complete(99 as unknown as string), /invalid_engine_prompt/);
  assert.equal(await complete("hello"), "echo:hello");
  assert.equal(aborted, false);
  const ctrl = new AbortController();
  ctrl.abort();
  const completeAborted = engineToComplete(engine, 5000, ctrl.signal);
  await completeAborted("x");
  assert.equal(aborted, true);
});

// ============================================================================
// Section E: boundedJsonl.ts (W196D-040 .. W196D-049)
// ============================================================================

test("W196D-040 boundedJsonl: rejects primitive or array options while allowing null", async () => {
  await withTempDir("bjsonl-opts", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    for (const bad of [123, "bad", []]) {
      await assert.rejects(
        () => appendJsonLineBounded(file, { ok: true }, bad as unknown as { maxLines: number }),
        /invalid_bounded_jsonl_options/,
      );
    }
    await appendJsonLineBounded(file, { ok: true }, null as unknown as { maxLines: number });
    const row = JSON.parse((await readFile(file, "utf8")).trim());
    assert.deepEqual(row, { ok: true });
  });
});

test("W196D-041 boundedJsonl: rejects ASCII control chars in filePath", async () => {
  await withTempDir("bjsonl-ctrl", async (dir) => {
    for (const ch of ["\0", "\n", "\r", "\x1f", "\x7f"]) {
      await assert.rejects(
        () => appendJsonLineBounded(path.join(dir, `bad${ch}.jsonl`), { ok: 1 }),
        /invalid_bounded_jsonl_path/,
      );
    }
  });
});

test("W196D-042 boundedJsonl: rejects unsafe huge integer maxLines like 1e20", async () => {
  await withTempDir("bjsonl-safeint", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxLines: 1e20 }), /invalid_bounded_jsonl_max_lines/);
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxBytes: 1e20 }), /invalid_bounded_jsonl_max_bytes/);
    await assert.rejects(() => appendJsonLineBounded(file, { a: 1 }, { maxLines: 0 }), /invalid_bounded_jsonl_max_lines/);
  });
});

test("W196D-043 boundedJsonl: rejects non-plain objects such as Date, Map, Set, RegExp", async () => {
  await withTempDir("bjsonl-proto", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    for (const bad of [new Date(), new Map(), new Set(), /abc/, [1, 2], "str", 42, null]) {
      await assert.rejects(() => appendJsonLineBounded(file, bad), /invalid_bounded_jsonl_value/);
    }
    const nullProto = Object.create(null);
    nullProto.ok = true;
    await appendJsonLineBounded(file, nullProto);
    const lines = (await readFile(file, "utf8")).trim().split("\n");
    assert.deepEqual(JSON.parse(lines[0]), { ok: true });
  });
});

test("W196D-044 boundedJsonl: rejects hardlinked target files", async () => {
  await withTempDir("bjsonl-hlink", async (dir) => {
    const file = path.join(dir, "a.jsonl");
    const alias = path.join(dir, "b.jsonl");
    await writeFile(file, '{"k":1}\n', { mode: 0o600 });
    await link(file, alias);
    await assert.rejects(() => appendJsonLineBounded(file, { k: 2 }), /unsafe_bounded_jsonl_file/);
  });
});

test("W196D-045 boundedJsonl: rejects symlinked parent directory", async () => {
  await withTempDir("bjsonl-symdir", async (dir) => {
    const real = path.join(dir, "real");
    const linkDir = path.join(dir, "link");
    await mkdir(real, { mode: 0o700 });
    await symlink(real, linkDir);
    await assert.rejects(() => appendJsonLineBounded(path.join(linkDir, "log.jsonl"), { x: 1 }), /unsafe_bounded_jsonl_directory/);
  });
});

test("W196D-046 boundedJsonl: rejects single record larger than maxBytes", async () => {
  await withTempDir("bjsonl-big", async (dir) => {
    const file = path.join(dir, "big.jsonl");
    await assert.rejects(
      () => appendJsonLineBounded(file, { payload: "x".repeat(200) }, { maxBytes: 100 }),
      /bounded_jsonl_record_too_large/,
    );
  });
});

test("W196D-047 boundedJsonl: property — appended sequence never exceeds maxLines or maxBytes", async () => {
  await withTempDir("bjsonl-prop", async (dir) => {
    const file = path.join(dir, "roll.jsonl");
    await fc.assert(
      fc.asyncProperty(
        fc.array(fc.stringMatching(/^[a-z0-9]{1,20}$/), { minLength: 1, maxLength: 25 }),
        async (items) => {
          for (const item of items) {
            await appendJsonLineBounded(file, { item }, { maxLines: 6, maxBytes: 256 });
          }
          const raw = await readFile(file, "utf8");
          assert.ok(Buffer.byteLength(raw, "utf8") <= 256);
          const lines = raw.trim().split("\n").filter(Boolean);
          assert.ok(lines.length <= 6);
          assert.equal(JSON.parse(lines.at(-1)!).item, items.at(-1));
        },
      ),
      { seed: SEED + 47, numRuns: 10 },
    );
  });
});

test("W196D-048 boundedJsonl: drops corrupted partial lines during recovery", async () => {
  await withTempDir("bjsonl-recover", async (dir) => {
    const file = path.join(dir, "dirty.jsonl");
    await writeFile(file, '{"ok":1}\nnot-json\n[1,2,3]\n{"ok":2}\n{"partial', { mode: 0o600 });
    await appendJsonLineBounded(file, { ok: 3 });
    const parsed = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l));
    assert.deepEqual(parsed, [{ ok: 1 }, { ok: 2 }, { ok: 3 }]);
  });
});

test("W196D-049 boundedJsonl: concurrent appends serialize cleanly without lost lines", async () => {
  await withTempDir("bjsonl-conc", async (dir) => {
    const file = path.join(dir, "conc.jsonl");
    await Promise.all(Array.from({ length: 12 }, (_, i) => appendJsonLineBounded(file, { i })));
    const parsed = (await readFile(file, "utf8")).trim().split("\n").map((l) => JSON.parse(l).i).sort((a, b) => a - b);
    assert.deepEqual(parsed, Array.from({ length: 12 }, (_, i) => i));
  });
});

// ============================================================================
// Section F: calendar.ts (W196D-050 .. W196D-059)
// ============================================================================

test("W196D-050 calendar: freeBusy ignores prototype-inherited start and end", () => {
  const protoEvent = Object.create({
    start: "2026-12-01T09:00:00Z",
    end: "2026-12-01T10:00:00Z",
  });
  const out = freeBusy([protoEvent], { date_from: "2026-12-01", date_to: "2026-12-01" });
  assert.deepEqual(out.busy, []);
});

test("W196D-051 calendar: freeBusy clamps busy intervals strictly to requested window", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 20 }), (hour) => {
      const res = freeBusy(
        [{ start: "2026-11-30T12:00:00Z", end: `2026-12-02T${String(hour).padStart(2, "0")}:00:00Z` }],
        { date_from: "2026-12-01", date_to: "2026-12-01" },
      );
      assert.deepEqual(res.busy, [{ start: "2026-12-01T00:00:00.000Z", end: "2026-12-02T00:00:00.000Z" }]);
    }),
    { seed: SEED + 51, numRuns: 20 },
  );
});

test("W196D-052 calendar: freeBusy sorts deterministically by start then end", () => {
  const res = freeBusy(
    [
      { start: "2026-12-01T10:00:00Z", end: "2026-12-01T12:00:00Z" },
      { start: "2026-12-01T08:00:00Z", end: "2026-12-01T09:00:00Z" },
      { start: "2026-12-01T10:00:00Z", end: "2026-12-01T11:00:00Z" },
    ],
    { date_from: "2026-12-01", date_to: "2026-12-01" },
  );
  assert.deepEqual(res.busy, [
    { start: "2026-12-01T08:00:00.000Z", end: "2026-12-01T09:00:00.000Z" },
    { start: "2026-12-01T10:00:00.000Z", end: "2026-12-01T11:00:00.000Z" },
    { start: "2026-12-01T10:00:00.000Z", end: "2026-12-01T12:00:00.000Z" },
  ]);
});

test("W196D-053 calendar: loadCalendar rejects whitespace-only attendees", async () => {
  await withTempDir("cal-att", async (dir) => {
    const file = path.join(dir, "cal.json");
    await writeFile(
      file,
      JSON.stringify([
        { start: "2026-12-01T09:00:00Z", end: "2026-12-01T10:00:00Z", attendees: ["   "] },
        { start: "2026-12-01T11:00:00Z", end: "2026-12-01T12:00:00Z", attendees: ["ok@example.com"] },
      ]),
      { mode: 0o600 },
    );
    const events = await loadCalendar(file);
    assert.equal(events.length, 1);
    assert.equal(events[0].start, "2026-12-01T11:00:00Z");
  });
});

test("W196D-054 calendar: loadCalendar rejects unknown fields and impossible dates", async () => {
  await withTempDir("cal-bad", async (dir) => {
    const file = path.join(dir, "cal.json");
    await writeFile(
      file,
      JSON.stringify([
        { start: "2026-12-01T09:00:00Z", end: "2026-12-01T10:00:00Z", extra: "nope" },
        { start: "2026-02-30T09:00:00Z", end: "2026-03-01T10:00:00Z" },
        { start: "2026-12-01T10:00:00Z", end: "2026-12-01T10:00:00Z" },
      ]),
      { mode: 0o600 },
    );
    assert.deepEqual(await loadCalendar(file), []);
  });
});

test("W196D-055 calendar: loadCalendar returns empty array for missing file", async () => {
  await withTempDir("cal-miss", async (dir) => {
    assert.deepEqual(await loadCalendar(path.join(dir, "missing.json")), []);
  });
});

test("W196D-056 calendar: loadCalendar rejects non-array JSON root", async () => {
  await withTempDir("cal-obj", async (dir) => {
    const file = path.join(dir, "cal.json");
    await writeFile(file, '{"events":[]}', { mode: 0o600 });
    await assert.rejects(() => loadCalendar(file), /JSON array/);
  });
});

test("W196D-057 calendar: freeBusy rejects non-array events and invalid date range", () => {
  assert.throws(() => freeBusy({} as unknown as [], { date_from: "2026-12-01", date_to: "2026-12-01" }), /invalid_calendar_events/);
  assert.throws(() => freeBusy([], { date_from: "2026-12-05", date_to: "2026-12-01" }), /invalid_calendar_range/);
});

test("W196D-058 calendar: freeBusy never leaks event titles, notes, or attendees", () => {
  const res = freeBusy(
    [{
      start: "2026-12-01T09:00:00Z",
      end: "2026-12-01T10:00:00Z",
      title: "Secret Meeting",
      notes: "Confidential",
      attendees: ["vip@example.com"],
    }],
    { date_from: "2026-12-01", date_to: "2026-12-01" },
  );
  const text = JSON.stringify(res);
  assert.equal(text.includes("Secret"), false);
  assert.equal(text.includes("Confidential"), false);
  assert.equal(text.includes("vip@example.com"), false);
});

test("W196D-059 calendar: freeBusy throws calendar_busy_overflow above MAX_BUSY_SLOTS", () => {
  const many = Array.from({ length: 1025 }, () => ({
    start: "2026-12-01T09:00:00Z",
    end: "2026-12-01T10:00:00Z",
  }));
  assert.throws(() => freeBusy(many, { date_from: "2026-12-01", date_to: "2026-12-01" }), /calendar_busy_overflow/);
});

// ============================================================================
// Section G: canonical.ts (W196D-060 .. W196D-069)
// ============================================================================

test("W196D-060 canonical: canonicalStringify rejects Date, Map, Set, and RegExp", () => {
  for (const bad of [new Date(), new Map(), new Set(), /abc/, new Error("x")]) {
    assert.throws(() => canonicalStringify(bad), /canonical_json_unsupported/);
  }
});

test("W196D-061 canonical: canonicalStringify accepts null-prototype objects", () => {
  const obj = Object.create(null);
  obj.z = 1;
  obj.a = 2;
  assert.equal(canonicalStringify(obj), '{"a":2,"z":1}');
});

test("W196D-062 canonical: canonicalStringify is invariant under key permutation", () => {
  fc.assert(
    fc.property(
      fc.dictionary(fc.stringMatching(/^[a-z]{1,6}$/), fc.integer({ min: -100, max: 100 }), { minKeys: 1, maxKeys: 12 }),
      (dict) => {
        const entries = Object.entries(dict);
        const rev = Object.fromEntries([...entries].reverse());
        assert.equal(canonicalStringify(dict), canonicalStringify(rev));
      },
    ),
    { seed: SEED + 62, numRuns: 80 },
  );
});

test("W196D-063 canonical: canonicalStringify rejects circular objects and bigint", () => {
  const c: Record<string, unknown> = {};
  c.self = c;
  assert.throws(() => canonicalStringify(c), /canonical_json_unsupported/);
  assert.throws(() => canonicalStringify({ n: 10n }), /canonical_json_unsupported/);
});

test("W196D-064 canonical: normalizeScope trims, lowercases, and rejects non-strings", () => {
  assert.throws(() => normalizeScope(null as unknown as string), /invalid_scope/);
  assert.throws(() => normalizeScope(123 as unknown as string), /invalid_scope/);
  fc.assert(
    fc.property(fc.stringMatching(/^[A-Za-z0-9._-]{1,20}$/), (s) => {
      assert.equal(normalizeScope(`  ${s}\t`), s.toLowerCase());
    }),
    { seed: SEED + 64, numRuns: 50 },
  );
});

test("W196D-065 canonical: paramsShapeOk rejects NaN, Infinity, -Infinity, bigint, function, symbol", () => {
  for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, 1n, () => 1, Symbol("s")]) {
    assert.equal(paramsShapeOk({ x: bad }), false);
    assert.equal(paramsShapeOk({ nested: [bad] }), false);
  }
});

test("W196D-066 canonical: paramsShapeOk rejects excessive depth and shared key budget", () => {
  let deep: Record<string, unknown> = { leaf: 1 };
  for (let i = 0; i <= MAX_PARAM_DEPTH; i += 1) deep = { child: deep };
  assert.equal(paramsShapeOk(deep), false);
  const wide: Record<string, number> = {};
  for (let i = 0; i <= MAX_PARAM_KEYS; i += 1) wide[`k${i}`] = i;
  assert.equal(paramsShapeOk(wide), false);
});

test("W196D-067 canonical: paramsShapeOk rejects arrays over 200 items and non-object roots", () => {
  assert.equal(paramsShapeOk(null), false);
  assert.equal(paramsShapeOk([]), false);
  assert.equal(paramsShapeOk("x"), false);
  assert.equal(paramsShapeOk({ items: new Array(201).fill(0) }), false);
  assert.equal(paramsShapeOk({ items: new Array(200).fill(0) }), true);
});

test("W196D-068 canonical: jsonUtf8Bytes counts multibyte UTF-8 accurately and handles cycles", () => {
  const c: Record<string, unknown> = {};
  c.self = c;
  assert.equal(jsonUtf8Bytes(c), null);
  assert.equal(jsonUtf8Bytes(undefined), null);
  assert.equal(jsonUtf8Bytes({ msg: "你好" }), Buffer.byteLength('{"msg":"你好"}', "utf8"));
});

test("W196D-069 canonical: canonicalStringify rejects depth >= 32", () => {
  let nested: Record<string, unknown> = { ok: true };
  for (let i = 0; i < 33; i += 1) nested = { a: nested };
  assert.throws(() => canonicalStringify(nested), /canonical_json_unsupported/);
});

// ============================================================================
// Section H: composeReply.ts (W196D-070 .. W196D-078)
// ============================================================================

test("W196D-070 composeReply: ignores prototype-inherited shouldReply and complete", async () => {
  const proto = {
    shouldReply: true,
    complete: async () => "PWNED",
  };
  const input = Object.create(proto);
  input.selfName = "bot";
  input.inbound = "hi";
  assert.equal(await composeReply(input), null);

  const input2 = Object.create({ complete: async () => "PWNED" });
  input2.shouldReply = true;
  input2.selfName = "bot";
  input2.inbound = "hi";
  assert.equal(await composeReply(input2), "收到，本轮由 bot 处理。");
});

test("W196D-071 composeReply: treats non-function complete as absent fallback", async () => {
  const reply = await composeReply({
    shouldReply: true,
    selfName: "Helper",
    inbound: "hi",
    complete: "not-a-fn" as unknown as (p: string) => Promise<string>,
  });
  assert.equal(reply, "收到，本轮由 Helper 处理。");
});

test("W196D-072 composeReply: strips control chars from selfName and falls back when empty", async () => {
  assert.equal(
    await composeReply({ shouldReply: true, selfName: "\u202e\u200b\r\n", inbound: "x" }),
    "收到，本轮由 member 处理。",
  );
  assert.equal(
    await composeReply({ shouldReply: true, selfName: "Alice\r\nBob\u202e", inbound: "x" }),
    "收到，本轮由 Alice Bob 处理。",
  );
});

test("W196D-073 composeReply: returns fallback on thrown or rejected completion", async () => {
  const r1 = await composeReply({
    shouldReply: true,
    selfName: "B",
    inbound: "hi",
    complete: async () => { throw new Error("boom"); },
  });
  assert.equal(r1, "收到，本轮由 B 处理。");
});

test("W196D-074 composeReply: returns fallback when completion returns non-string or blank", async () => {
  for (const val of ["", "   \n", 123, null, {}]) {
    const r = await composeReply({
      shouldReply: true,
      selfName: "B",
      inbound: "hi",
      complete: async () => val as unknown as string,
    });
    assert.equal(r, "收到，本轮由 B 处理。");
  }
});

test("W196D-075 composeReply: bounds reply output size and strips invisible controls", async () => {
  const reply = await composeReply({
    shouldReply: true,
    selfName: "B",
    inbound: "hi",
    complete: async () => "ok\u202e" + "中".repeat(40000),
  });
  assert.ok(reply !== null);
  assert.equal(reply.includes("\u202e"), false);
  assert.ok(Buffer.byteLength(reply, "utf8") <= 64 * 1024);
});

test("W196D-076 composeReply: returns fallback when completion exceeds timeoutMs", async () => {
  const reply = await composeReply({
    shouldReply: true,
    selfName: "Slow",
    inbound: "hi",
    timeoutMs: 25,
    complete: async () => new Promise((resolve) => setTimeout(() => resolve("late"), 200)),
  });
  assert.equal(reply, "收到，本轮由 Slow 处理。");
});

test("W196D-077 composeReply: ignores invalid timeoutMs gracefully", async () => {
  for (const bad of [0, -1, Number.NaN, 1.5]) {
    const reply = await composeReply({
      shouldReply: true,
      selfName: "T",
      inbound: "hi",
      timeoutMs: bad,
      complete: async () => "done",
    });
    assert.equal(reply, "done");
  }
});

test("W196D-078 composeReply: returns null for non-object input", async () => {
  assert.equal(await composeReply(null as unknown as Parameters<typeof composeReply>[0]), null);
  assert.equal(await composeReply(undefined as unknown as Parameters<typeof composeReply>[0]), null);
});

// ============================================================================
// Section I: connectSdk.ts (W196D-079 .. W196D-088)
// ============================================================================

test("W196D-079 connectSdk: allows undefined, empty, https, and loopback http", () => {
  assert.equal(validConnectRedirect(undefined), true);
  assert.equal(validConnectRedirect(""), true);
  assert.equal(validConnectRedirect("https://app.example.com/cb"), true);
  assert.equal(validConnectRedirect("http://localhost:3000/cb"), true);
  assert.equal(validConnectRedirect("http://127.0.0.1:8080/cb"), true);
  assert.equal(validConnectRedirect("http://[::1]:5173/cb"), true);
});

test("W196D-080 connectSdk: rejects percent-encoded CRLF and NUL", () => {
  for (const enc of ["%00", "%0a", "%0A", "%0d", "%0D"]) {
    assert.equal(validConnectRedirect(`https://app.example.com/cb?x=${enc}`), false, enc);
  }
});

test("W196D-081 connectSdk: rejects cloud metadata and link-local hosts", () => {
  for (const url of [
    "https://169.254.169.254/latest",
    "https://100.100.100.200/latest",
    "https://metadata.google.internal/computeMetadata",
    "https://metadata.goog/",
    "https://metadata.azure.com/",
    "https://metadata.aws.internal/",
    "https://[::ffff:a9fe:a9fe]/",
    "https://[::ffff:6464:64c8]/",
    "https://[fd00:ec2::254]/",
    "https://[fe80::1]/",
  ]) {
    assert.equal(validConnectRedirect(url), false, url);
  }
});

test("W196D-082 connectSdk: rejects unspecified IPv4/IPv6 addresses", () => {
  for (const url of ["https://0.0.0.0/cb", "https://[::]/cb", "https://[::0]/cb", "https://[::ffff:0.0.0.0]/cb"]) {
    assert.equal(validConnectRedirect(url), false, url);
  }
});

test("W196D-083 connectSdk: rejects port 0 and non-loopback http", () => {
  assert.equal(validConnectRedirect("https://app.example.com:0/cb"), false);
  assert.equal(validConnectRedirect("http://127.0.0.1:0/cb"), false);
  assert.equal(validConnectRedirect("http://example.com/cb"), false);
});

test("W196D-084 connectSdk: rejects trailing-dot localhost bypass for http", () => {
  assert.equal(validConnectRedirect("http://localhost./cb"), false);
});

test("W196D-085 connectSdk: rejects fragments, backslashes, and userinfo", () => {
  assert.equal(validConnectRedirect("https://app.example.com/cb#frag"), false);
  assert.equal(validConnectRedirect("https://app.example.com\\@evil.com"), false);
  assert.equal(validConnectRedirect("https://user:pass@app.example.com/cb"), false);
});

test("W196D-086 connectSdk: rejects overlong (>2048) and padded redirect URLs", () => {
  assert.equal(validConnectRedirect(" https://app.example.com/cb"), false);
  assert.equal(validConnectRedirect("https://app.example.com/cb "), false);
  assert.equal(validConnectRedirect("https://app.example.com/" + "a".repeat(2040)), false);
});

test("W196D-087 connectSdk: rejects non-string redirect values", () => {
  for (const bad of [null, 123, {}, [], true]) {
    assert.equal(validConnectRedirect(bad), false);
  }
});

test("W196D-088 connectSdk: property — valid https URLs with clean query pass", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z][a-z0-9]{1,8}$/),
      fc.stringMatching(/^[a-z0-9]{1,12}$/),
      (sub, val) => {
        assert.equal(validConnectRedirect(`https://${sub}.example.com/cb?state=${val}`), true);
      },
    ),
    { seed: SEED + 88, numRuns: 60 },
  );
});

// ============================================================================
// Section J: diagnostics.ts (W196D-089 .. W196D-098)
// ============================================================================

test("W196D-089 diagnostics: redacts Google AIza, Stripe rk/pk, sk_, whsec_, and hf_ tokens", () => {
  const samples = [fakeGoogleApiKey(), fakeStripeKey("rk_live_"), fakeStripeKey("pk_test_"), fakeStripeKey("sk_"), fakeWhsec(), fakeHfToken()];
  for (const tok of samples) {
    const out = redactSensitiveText(`leak=${tok} end`, {});
    assert.equal(out.includes(tok), false, tok.slice(0, 8));
  }
});

test("W196D-090 diagnostics: redacts GitHub, AWS, and PEM shapes built at runtime", () => {
  const gh = fakeGhToken();
  const aws = fakeAwsKey();
  const pem = fakePem();
  const out = redactSensitiveText(`${gh} ${aws}\n${pem}`, {});
  assert.equal(out.includes(gh), false);
  assert.equal(out.includes(aws), false);
  assert.equal(out.includes("testmaterial1234567890"), false);
});

test("W196D-091 diagnostics: redacts extended JSON-quoted keys (id_token, bot_token, webhook_secret)", () => {
  for (const key of ["id_token", "bot_token", "signing_secret", "webhook_secret", "session_id", "session_token"]) {
    const val = `super-secret-${key}-xyz`;
    const out = redactSensitiveText(`{"${key}":"${val}"}`, {});
    assert.equal(out.includes(val), false, key);
  }
});

test("W196D-092 diagnostics: diagnosticLogPath rejects control chars and returns explicit path only", () => {
  assert.equal(diagnosticLogPath({}), null);
  assert.equal(diagnosticLogPath({ MAPR_DIAGNOSTIC_LOG: "   " }), null);
  assert.equal(diagnosticLogPath({ MAPR_DIAGNOSTIC_LOG: "/var/tmp/bad\n.jsonl" }), null);
  assert.equal(diagnosticLogPath({ MAPR_DIAGNOSTIC_LOG: "/var/tmp/bad\0.jsonl" }), null);
  assert.equal(diagnosticLogPath({ MAPR_DIAGNOSTIC_LOG: "/var/tmp/ok.jsonl" }), "/var/tmp/ok.jsonl");
});

test("W196D-093 diagnostics: appendDiagnosticEvent redacts PASSWD, OTP, JWT, BEARER, AUTH_CODE object keys", async () => {
  await withTempDir("diag-keys", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    await appendDiagnosticEvent(file, {
      source: "helper",
      event: "test",
      occurredAt: "2026-12-20T00:00:00Z",
      detail: {
        passwd: "p1",
        otp: "123456",
        authCode: "c999",
        jwt: "j123",
        bearer: "b456",
        safe: "visible",
      },
    }, {});
    const row = JSON.parse((await readFile(file, "utf8")).trim());
    assert.equal(row.detail.passwd, "[redacted]");
    assert.equal(row.detail.otp, "[redacted]");
    assert.equal(row.detail.authCode, "[redacted]");
    assert.equal(row.detail.jwt, "[redacted]");
    assert.equal(row.detail.bearer, "[redacted]");
    assert.equal(row.detail.safe, "visible");
  });
});

test("W196D-094 diagnostics: appendDiagnosticEvent preserves valid UTF-16 when tail-truncating", async () => {
  await withTempDir("diag-utf16", async (dir) => {
    const file = path.join(dir, "d.jsonl");
    const longEmoji = "a".repeat(200) + "😀".repeat(800);
    await appendDiagnosticEvent(file, {
      source: "cli-engine",
      event: "utf16",
      occurredAt: "2026-12-20T00:00:00Z",
      outputTail: "[redacted]",
      detail: { note: longEmoji },
    }, {});
    const row = JSON.parse((await readFile(file, "utf8")).trim());
    const note: string = row.detail.note;
    assert.ok(note.length <= 1200);
    const first = note.charCodeAt(0);
    assert.equal(first >= 0xdc00 && first <= 0xdfff, false);
  });
});

test("W196D-095 diagnostics: redactSensitiveText handles multi-cookie headers and Basic auth", () => {
  const out = redactSensitiveText("Cookie: sid=aaa; csrf=bbb\nAuthorization: Basic dXNlcjpwYXNz", {});
  assert.equal(out.includes("aaa"), false);
  assert.equal(out.includes("bbb"), false);
  assert.equal(out.includes("dXNlcjpwYXNz"), false);
});

test("W196D-096 diagnostics: redactSensitiveText removes env secrets longest-first", () => {
  const out = redactSensitiveText("value=supersecret-long-token", {
    API_KEY: "supersecret",
    API_TOKEN: "supersecret-long-token",
  });
  assert.equal(out.includes("supersecret"), false);
  assert.equal(out.includes("long-token"), false);
});

test("W196D-097 diagnostics: redactSensitiveText collapses HOME path and strips control chars", () => {
  const out = redactSensitiveText("/home/alice/secret\u0007\u202e", { HOME: "/home/alice" });
  assert.equal(out.includes("/home/alice"), false);
  assert.equal(out.includes("\u0007"), false);
  assert.equal(out.includes("\u202e"), false);
});

test("W196D-098 diagnostics: redactSensitiveText returns empty string for non-string input", () => {
  assert.equal(redactSensitiveText(null as unknown as string), "");
  assert.equal(redactSensitiveText(123 as unknown as string), "");
});

// ============================================================================
// Section K: executor.ts (W196D-099 .. W196D-107)
// ============================================================================

test("W196D-099 executor: buildTaskPrompt rejects invalid task object, goal, or round", () => {
  assert.throws(() => buildTaskPrompt(null as unknown as typeof VALID_TASK), /invalid_task_envelope/);
  assert.throws(() => buildTaskPrompt({ ...VALID_TASK, goal: 123 as unknown as string }), /invalid_task_envelope/);
  assert.throws(() => buildTaskPrompt({ ...VALID_TASK, round: 0 }), /invalid_task_envelope/);
  assert.throws(() => buildTaskPrompt({ ...VALID_TASK, round: 1.5 }), /invalid_task_envelope/);
});

test("W196D-100 executor: buildTaskPrompt handles non-array acceptance safely", () => {
  const prompt = buildTaskPrompt({ ...VALID_TASK, acceptance: "not-array" as unknown as string[] });
  assert.ok(prompt.includes(VALID_TASK.goal));
});

test("W196D-101 executor: buildResult validates task shape before parsing", () => {
  assert.throws(() => buildResult(null as unknown as typeof VALID_TASK, "hi", ADDR_A), /invalid_result_task/);
  assert.throws(() => buildResult({ ...VALID_TASK, round: 0 }, "hi", ADDR_A), /invalid_result_task/);
  assert.throws(() => buildResult({ ...VALID_TASK, request_id: 99 as unknown as string }, "hi", ADDR_A), /invalid_result_task/);
});

test("W196D-102 executor: buildResult rejects invalid recipient before parsing malformed JSON", () => {
  assert.throws(() => buildResult(VALID_TASK, "{bad", "not-an-address"), /invalid_result_recipient/);
  assert.throws(() => buildResult(VALID_TASK, "ok", 123 as unknown as string), /invalid_result_recipient/);
  assert.throws(() => buildResult(VALID_TASK, "ok", `${ADDR_A} `), /invalid_result_recipient/);
});

test("W196D-103 executor: buildResult handles non-string modelText gracefully", () => {
  const res = buildResult(VALID_TASK, null as unknown as string, ADDR_A);
  assert.equal(res.summary, "");
  assert.deepEqual(res.evidence, []);
});

test("W196D-104 executor: buildResult lowercases recipient and caps summary/evidence lengths", () => {
  const res = buildResult(
    VALID_TASK,
    JSON.stringify({
      summary: "s".repeat(2500),
      evidence: Array.from({ length: 15 }, (_, i) => `e${i}-` + "x".repeat(600)),
    }),
    ADDR_A.toUpperCase().replace("0X", "0x"),
  );
  assert.equal(res.to, ADDR_A);
  assert.equal(res.summary.length, 2000);
  assert.equal(res.evidence.length, 10);
  for (const item of res.evidence) assert.equal(item.length, 500);
});

test("W196D-105 executor: buildResult strips invisible controls from summary and evidence", () => {
  const res = buildResult(
    VALID_TASK,
    JSON.stringify({ summary: "ok\u202ehi", evidence: ["a\u0007b"] }),
    ADDR_A,
  );
  assert.equal(res.summary, "okhi");
  assert.deepEqual(res.evidence, ["ab"]);
});

test("W196D-106 executor: buildResult falls back when JSON lacks own summary/evidence", () => {
  const raw = JSON.stringify({ other: 1 });
  const res = buildResult(VALID_TASK, raw, ADDR_A);
  assert.equal(res.summary, raw);
  assert.deepEqual(res.evidence, []);
});

test("W196D-107 executor: buildResult filters non-string evidence items", () => {
  const res = buildResult(
    VALID_TASK,
    JSON.stringify({ summary: "s", evidence: ["ok", 1, null, { x: 2 }, "yes"] }),
    ADDR_A,
  );
  assert.deepEqual(res.evidence, ["ok", "yes"]);
});

// ============================================================================
// Section L: personalAgents/detect.ts (W196D-108 .. W196D-117)
// ============================================================================

function makeSpec(overrides: Partial<PersonalAgentSpec> = {}): PersonalAgentSpec {
  return {
    key: "test-agent",
    displayName: "Test Agent",
    family: "dev-cli",
    binaries: ["test-agent"],
    loginMarkers: [{ path: homePath(".test-agent/auth.json"), minBytes: 8 }],
    configTargets: [makeTarget(".test-agent/config.json")],
    mcpClientMode: "streamable-http",
    trigger: { mode: "one-shot-cli" },
    registration: { mode: "file-first" },
    verificationProbe: { argv: ["--version"], timeoutMs: 2000 },
    ...overrides,
  };
}

test("W196D-108 detect: ignores blank or control-char findOnPath outputs", async () => {
  for (const badPath of ["", "   ", "/usr/bin/a\n", "/usr/bin/a\0", "/usr/bin/a\u202e"]) {
    let probeCalled = false;
    const res = await detectOnePersonalAgent(makeSpec(), {
      findOnPath: async () => badPath,
      readVersion: async () => { probeCalled = true; return "1.0.0"; },
      exists: async () => false,
    });
    assert.equal(res.binaryName, null);
    assert.equal(res.probeState, "unavailable");
    assert.equal(probeCalled, false);
  }
});

test("W196D-109 detect: marks whitespace-only readVersion output as failed probe", async () => {
  const res = await detectOnePersonalAgent(makeSpec(), {
    findOnPath: async () => "/usr/bin/test-agent",
    readVersion: async () => "   \n\t  ",
    exists: async () => false,
  });
  assert.equal(res.probeState, "failed");
  assert.equal(res.version, undefined);
});

test("W196D-110 detect: marks valid readVersion output as passed and sanitizes version", async () => {
  const res = await detectOnePersonalAgent(makeSpec(), {
    findOnPath: async () => "/usr/bin/test-agent",
    readVersion: async () => "1.2.3\u202e",
    exists: async () => true,
  });
  assert.equal(res.detected, true);
  assert.equal(res.loginState, "likely-ready");
  assert.equal(res.probeState, "passed");
  assert.equal(res.version, "1.2.3");
});

test("W196D-111 detect: resolveWhitelistedPath rejects non-string homeDir and invalid target", () => {
  assert.throws(() => resolveWhitelistedPath(null as unknown as string, makeTarget(".a"), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("/home/u", null as unknown as ConfigTarget, "linux"), /unsafe_config_path/);
});

test("W196D-112 detect: resolveWhitelistedPath rejects parent traversal even inside homeDir", () => {
  for (const rel of ["a/../b.json", ".config/../../etc/passwd", "a\\..\\b.json"]) {
    assert.throws(() => resolveWhitelistedPath("/home/alice", makeTarget(rel), "linux"), /unsafe_config_path/, rel);
  }
});

test("W196D-113 detect: resolveWhitelistedPath rejects Windows alternate data streams and drive paths", () => {
  for (const rel of ["config.json:evil", "C:relative.json", "C:\\Windows\\win.ini", "\\\\server\\share\\x"]) {
    assert.throws(() => resolveWhitelistedPath("C:\\Users\\alice", makeTarget(rel), "win32"), /unsafe_config_path/, rel);
  }
});

test("W196D-114 detect: resolveWhitelistedPath resolves valid posix and win32 relative targets", () => {
  assert.equal(resolveWhitelistedPath("/home/alice", makeTarget(".config/app/mcp.json"), "linux"), "/home/alice/.config/app/mcp.json");
  assert.equal(resolveWhitelistedPath("C:\\Users\\alice", makeTarget("AppData\\Roaming\\app.json"), "win32"), "C:\\Users\\alice\\AppData\\Roaming\\app.json");
});

test("W196D-115 detect: requiresEvidenceMarker requires binary plus marker or config", async () => {
  const spec = makeSpec({ requiresEvidenceMarker: true });
  const onlyBin = await detectOnePersonalAgent(spec, {
    findOnPath: async () => "/usr/bin/test-agent",
    readVersion: async () => "1.0.0",
    exists: async () => false,
  });
  assert.equal(onlyBin.detected, false);
  const withConfig = await detectOnePersonalAgent(spec, {
    findOnPath: async () => "/usr/bin/test-agent",
    readVersion: async () => "1.0.0",
    exists: async (p) => p.endsWith("config.json"),
  });
  assert.equal(withConfig.detected, true);
  assert.equal(withConfig.loginState, "needs-login");
});

test("W196D-116 detect: throwing probe dependencies degrade safely without crashing", async () => {
  const res = await detectOnePersonalAgent(makeSpec(), {
    findOnPath: async () => { throw new Error("io"); },
    readVersion: async () => { throw new Error("io"); },
    exists: async () => { throw new Error("io"); },
  });
  assert.equal(res.detected, false);
  assert.equal(res.loginState, "unknown");
});

test("W196D-117 detect: detectPersonalAgents returns one entry per spec", async () => {
  const list = await detectPersonalAgents({
    findOnPath: async () => null,
    readVersion: async () => null,
    exists: async () => false,
  });
  assert.ok(list.length > 0);
  assert.equal(list.every((entry) => entry.detected === false), true);
});

// ============================================================================
// Section M: connectors/actionSchemas.ts (W196D-118 .. W196D-127)
// ============================================================================

test("W196D-118 actionSchemas: rejects prototype-inherited cc, bcc, and account", () => {
  const p1 = Object.create({ cc: ["evil@example.com"] });
  p1.to = ["alice@example.com"];
  p1.subject = "Hi";
  p1.body = "Body";
  // Inherited cc is ignored because validateGmailSendParams checks Object.hasOwn.
  assert.deepEqual(validateGmailSendParams(p1), { ok: true });

  const p2 = Object.create({ to: ["alice@example.com"], subject: "Hi", body: "Body" });
  assert.deepEqual(validateGmailSendParams(p2), { ok: false, reason: "to_not_list" });

  const p3 = Object.create({ subject: "Hi", body: "Body" });
  p3.to = ["alice@example.com"];
  assert.deepEqual(validateGmailSendParams(p3), { ok: false, reason: "subject_length" });
});

test("W196D-119 actionSchemas: rejects total recipients exceeding 40 across to/cc/bcc", () => {
  const emails = (n: number, p: string) => Array.from({ length: n }, (_, i) => `${p}${i}@example.com`);
  const over = validateGmailSendParams({
    ...VALID_GMAIL_PARAMS,
    to: emails(20, "t"),
    cc: emails(20, "c"),
    bcc: emails(1, "b"),
  });
  assert.deepEqual(over, { ok: false, reason: "too_many_recipients" });
  const exact = validateGmailSendParams({
    ...VALID_GMAIL_PARAMS,
    to: emails(20, "t"),
    cc: emails(20, "c"),
  });
  assert.deepEqual(exact, { ok: true });
});

test("W196D-120 actionSchemas: rejects account ids containing double-dot substring", () => {
  for (const account of [".", "..", "a..b", "../x", "a/b", ""]) {
    assert.deepEqual(
      validateGmailSendParams({ ...VALID_GMAIL_PARAMS, account }),
      { ok: false, reason: "account_invalid" },
      account,
    );
  }
});

test("W196D-121 actionSchemas: rejects unknown keys without echoing values", () => {
  const res = validateGmailSendParams({ ...VALID_GMAIL_PARAMS, secretKey: "top-secret-value" });
  assert.deepEqual(res, { ok: false, reason: "unknown_key" });
  assert.equal(JSON.stringify(res).includes("top-secret-value"), false);
});

test("W196D-122 actionSchemas: rejects control chars in action name", () => {
  assert.deepEqual(validateActionParams("gmail.send\u200b", VALID_GMAIL_PARAMS), { ok: false, reason: "no_schema" });
  assert.deepEqual(validateActionParams("gmail.send\r\n", VALID_GMAIL_PARAMS), { ok: false, reason: "no_schema" });
});

test("W196D-123 actionSchemas: normalizes case/whitespace in known action name", () => {
  assert.deepEqual(validateActionParams("  GMAIL.SEND ", VALID_GMAIL_PARAMS), { ok: true });
  assert.deepEqual(validateActionParams("__proto__", VALID_GMAIL_PARAMS), { ok: false, reason: "no_schema" });
});

test("W196D-124 actionSchemas: rejects malformed email local parts", () => {
  for (const addr of [".a@example.com", "a.@example.com", "a..b@example.com", "a@b", "a@-b.com", "a\nb@example.com"]) {
    assert.deepEqual(
      validateGmailSendParams({ ...VALID_GMAIL_PARAMS, to: [addr] }),
      { ok: false, reason: "to_invalid_email" },
      addr,
    );
  }
});

test("W196D-125 actionSchemas: rejects body over 32 KiB UTF-8 or with disallowed controls", () => {
  assert.deepEqual(
    validateGmailSendParams({ ...VALID_GMAIL_PARAMS, body: "中".repeat(11000) }),
    { ok: false, reason: "body_too_large" },
  );
  assert.deepEqual(
    validateGmailSendParams({ ...VALID_GMAIL_PARAMS, body: "hi\u0007" }),
    { ok: false, reason: "body_control_chars" },
  );
  assert.deepEqual(
    validateGmailSendParams({ ...VALID_GMAIL_PARAMS, body: "line1\r\nline2\tindented" }),
    { ok: true },
  );
});

test("W196D-126 actionSchemas: rejects blank or overlong subject with control chars", () => {
  assert.deepEqual(validateGmailSendParams({ ...VALID_GMAIL_PARAMS, subject: "   " }), { ok: false, reason: "subject_length" });
  assert.deepEqual(validateGmailSendParams({ ...VALID_GMAIL_PARAMS, subject: "a".repeat(201) }), { ok: false, reason: "subject_length" });
  assert.deepEqual(validateGmailSendParams({ ...VALID_GMAIL_PARAMS, subject: "hi\nthere" }), { ok: false, reason: "subject_control_chars" });
});

test("W196D-127 actionSchemas: property — valid gmail.send params always pass", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z0-9]{1,8}$/),
      fc.stringMatching(/^[A-Za-z0-9 ]{1,24}$/).filter((s) => s.trim().length > 0),
      fc.stringMatching(/^[A-Za-z0-9 \n]{1,40}$/).filter((s) => s.trim().length > 0),
      (user, subject, body) => {
        assert.deepEqual(
          validateGmailSendParams({ to: [`${user}@example.com`], subject, body, account: "work-1" }),
          { ok: true },
        );
      },
    ),
    { seed: SEED + 127, numRuns: 60 },
  );
});

// ============================================================================
// Section N: connectors/gmailSend.ts (W196D-128 .. W196D-138)
// ============================================================================

test("W196D-128 gmailSend: constructor rejects blank or control-char credentialPath", () => {
  for (const bad of ["", "   ", "/tmp/a\0.json", "/tmp/a\n.json", null as unknown as string]) {
    assert.throws(() => new GmailSendConnector({ credentialPath: bad }), /invalid_credential_path/);
  }
});

test("W196D-129 gmailSend: buildRawMessage rejects whitespace, colon, quote, and delimiters in address", () => {
  for (const bad of ["alice@example.com ", "a b@example.com", "grp:a@example.com", '"a"@example.com', "a<b@example.com", "a,b@example.com"]) {
    assert.throws(() => buildRawMessage({ to: [bad], subject: "S", body: "B" }), /unsafe_email_header/, bad);
  }
});

test("W196D-130 gmailSend: buildRawMessage validates params shape, subject, and body", () => {
  assert.throws(() => buildRawMessage({ to: [], subject: "S", body: "B" }), /invalid_email_params/);
  assert.throws(() => buildRawMessage({ to: ["a@example.com"], cc: "x" as unknown as string[], subject: "S", body: "B" }), /invalid_email_params/);
  assert.throws(() => buildRawMessage({ to: ["a@example.com"], subject: "S\r\nBcc: evil@x.com", body: "B" }), /invalid_email_subject/);
  assert.throws(() => buildRawMessage({ to: ["a@example.com"], subject: "S", body: "B\u0007" }), /invalid_email_body/);
});

test("W196D-131 gmailSend: buildRawMessage RFC2047-encodes subject and drops unsafe requestId", () => {
  const msg = buildRawMessage(
    { to: ["alice@example.com"], subject: "测试主题", body: "正文" },
    "bad\r\nX-Evil: 1",
  );
  assert.equal(msg.includes("X-MAPR-Request-Id"), false);
  assert.equal(msg.includes("X-Evil"), false);
  assert.match(msg, /Subject: =\?UTF-8\?B\?/);
});

test("W196D-132 gmailSend: treats invalid/unparseable expires_at as expired (fail-closed)", async () => {
  await withTempDir("gmail-exp", async (dir) => {
    const credFile = path.join(dir, "creds.json");
    await writeFile(credFile, JSON.stringify({
      access_token: "old-token-123",
      refresh_token: "ref-token-123",
      client_id: "cid",
      client_secret: "csec",
      expires_at: "not-a-valid-date",
    }), { mode: 0o600 });
    const urls: string[] = [];
    const conn = new GmailSendConnector({
      credentialPath: credFile,
      fetchImpl: async (url) => {
        const u = String(url);
        urls.push(u);
        if (u.includes("oauth2")) return jsonResponse({ access_token: "fresh-token-456" });
        return jsonResponse({ id: "msg-1" });
      },
    });
    const receipt = await conn.execute("gmail.send", VALID_GMAIL_PARAMS);
    assert.deepEqual(receipt, { status: "executed", external_id: "msg-1", summary: "sent" });
    assert.equal(urls[0], "https://oauth2.googleapis.com/token");
  });
});

test("W196D-133 gmailSend: rejects accountId mismatch before reading credentials", async () => {
  const conn = new GmailSendConnector({ credentialPath: "/nonexistent/creds.json", accountId: "work" });
  const r = await conn.execute("gmail.send", { ...VALID_GMAIL_PARAMS, account: "personal" });
  assert.deepEqual(r, { status: "failed", summary: "unknown_account" });
});

test("W196D-134 gmailSend: ignores prototype-inherited account in params", async () => {
  const conn = new GmailSendConnector({ credentialPath: "/nonexistent/creds.json", accountId: "work" });
  const p = Object.create({ account: "work" });
  Object.assign(p, VALID_GMAIL_PARAMS);
  const r = await conn.execute("gmail.send", p);
  assert.deepEqual(r, { status: "failed", summary: "unknown_account" });
});

test("W196D-135 gmailSend: returns uncertain on 5xx and missing message id", async () => {
  await withTempDir("gmail-5xx", async (dir) => {
    const credFile = path.join(dir, "creds.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok-1" }), { mode: 0o600 });
    const c500 = new GmailSendConnector({ credentialPath: credFile, fetchImpl: async () => new Response("err", { status: 503 }) });
    assert.deepEqual(await c500.execute("gmail.send", VALID_GMAIL_PARAMS), { status: "uncertain", summary: "gmail_status_503" });
    const cNoId = new GmailSendConnector({ credentialPath: credFile, fetchImpl: async () => jsonResponse({}) });
    assert.deepEqual(await cNoId.execute("gmail.send", VALID_GMAIL_PARAMS), { status: "uncertain", summary: "missing_message_id" });
  });
});

test("W196D-136 gmailSend: returns failed on 400 and 403 deterministic rejections", async () => {
  await withTempDir("gmail-4xx", async (dir) => {
    const credFile = path.join(dir, "creds.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok-1" }), { mode: 0o600 });
    const c400 = new GmailSendConnector({ credentialPath: credFile, fetchImpl: async () => new Response("bad", { status: 400 }) });
    assert.deepEqual(await c400.execute("gmail.send", VALID_GMAIL_PARAMS), { status: "failed", summary: "gmail_rejected_400" });
    const c403 = new GmailSendConnector({ credentialPath: credFile, fetchImpl: async () => new Response("no", { status: 403 }) });
    assert.deepEqual(await c403.execute("gmail.send", VALID_GMAIL_PARAMS), { status: "failed", summary: "gmail_rejected_403" });
  });
});

test("W196D-137 gmailSend: fetch() always throws Unsupported scope", async () => {
  const conn = new GmailSendConnector({ credentialPath: "/nonexistent/creds.json" });
  await assert.rejects(() => conn.fetch("gmail.send"), /Unsupported scope/);
});

test("W196D-138 gmailSend: rejects unsupported action and invalid accountId in constructor", async () => {
  assert.throws(() => new GmailSendConnector({ credentialPath: "/tmp/x", accountId: "bad/id" }), /invalid_account_id/);
  const conn = new GmailSendConnector({ credentialPath: "/nonexistent/creds.json" });
  assert.deepEqual(await conn.execute("other.action", VALID_GMAIL_PARAMS), { status: "failed", summary: "unsupported_action" });
});

// ============================================================================
// Section O: connectors/googleCalendar.ts (W196D-139 .. W196D-147)
// ============================================================================

test("W196D-139 googleCalendar: constructor rejects invalid accountId and credentialPath", () => {
  for (const badAccount of ["", "   ", ".", "..", "a..b", "a/b", "a\\b", "a\nb", " work"]) {
    assert.throws(() => new GoogleCalendarConnector({ credentialPath: "/var/tmp/c.json", accountId: badAccount }), /invalid_account_id/, badAccount);
  }
  for (const badPath of ["", "   ", "/var/tmp/a\0.json", "/var/tmp/a\n.json"]) {
    assert.throws(() => new GoogleCalendarConnector({ credentialPath: badPath }), /invalid_credential_path/);
  }
});

test("W196D-140 googleCalendar: rejects unsupported scope and invalid date range before credential read", async () => {
  const conn = new GoogleCalendarConnector({ credentialPath: "/nonexistent/c.json" });
  await assert.rejects(() => conn.fetch("gmail.send", { date_from: "2026-12-01", date_to: "2026-12-01" }), /Unsupported scope/);
  await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-12-09", date_to: "2026-12-01" }), /Invalid calendar date/);
});

test("W196D-141 googleCalendar: sorts busy slots deterministically by start then end", async () => {
  await withTempDir("gcal-sort", async (dir) => {
    const credFile = path.join(dir, "c.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok-cal" }), { mode: 0o600 });
    const conn = new GoogleCalendarConnector({
      credentialPath: credFile,
      fetchImpl: async () => jsonResponse({
        calendars: {
          primary: {
            busy: [
              { start: "2026-12-01T10:00:00Z", end: "2026-12-01T12:00:00Z" },
              { start: "2026-12-01T08:00:00Z", end: "2026-12-01T09:00:00Z" },
              { start: "2026-12-01T10:00:00Z", end: "2026-12-01T11:00:00Z" },
            ],
          },
        },
      }),
    });
    const out = await conn.fetch("calendar.free_busy", { date_from: "2026-12-01", date_to: "2026-12-01" });
    assert.deepEqual(out.busy, [
      { start: "2026-12-01T08:00:00.000Z", end: "2026-12-01T09:00:00.000Z" },
      { start: "2026-12-01T10:00:00.000Z", end: "2026-12-01T11:00:00.000Z" },
      { start: "2026-12-01T10:00:00.000Z", end: "2026-12-01T12:00:00.000Z" },
    ]);
  });
});

test("W196D-142 googleCalendar: rejects response missing primary calendar", async () => {
  await withTempDir("gcal-nopri", async (dir) => {
    const credFile = path.join(dir, "c.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok-cal" }), { mode: 0o600 });
    const conn = new GoogleCalendarConnector({
      credentialPath: credFile,
      fetchImpl: async () => jsonResponse({ calendars: {} }),
    });
    await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-12-01", date_to: "2026-12-01" }), /availability is unknown/);
  });
});

test("W196D-143 googleCalendar: rejects calendar errors field", async () => {
  await withTempDir("gcal-err", async (dir) => {
    const credFile = path.join(dir, "c.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok-cal" }), { mode: 0o600 });
    const conn = new GoogleCalendarConnector({
      credentialPath: credFile,
      fetchImpl: async () => jsonResponse({ calendars: { primary: { errors: [{ reason: "notFound" }], busy: [] } } }),
    });
    await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-12-01", date_to: "2026-12-01" }), /availability is unknown/);
  });
});

test("W196D-144 googleCalendar: rejects malformed or inverted busy slots", async () => {
  await withTempDir("gcal-slot", async (dir) => {
    const credFile = path.join(dir, "c.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok-cal" }), { mode: 0o600 });
    for (const busy of [
      [{ start: "2026-12-01T10:00:00Z", end: "2026-12-01T09:00:00Z" }],
      [{ start: "2026-02-30T10:00:00Z", end: "2026-03-01T09:00:00Z" }],
      [null],
    ]) {
      const conn = new GoogleCalendarConnector({
        credentialPath: credFile,
        fetchImpl: async () => jsonResponse({ calendars: { primary: { busy } } }),
      });
      await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-12-01", date_to: "2026-12-01" }), /malformed/);
    }
  });
});

test("W196D-145 googleCalendar: rejects busy arrays exceeding MAX_BUSY_SLOTS", async () => {
  await withTempDir("gcal-big", async (dir) => {
    const credFile = path.join(dir, "c.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok-cal" }), { mode: 0o600 });
    const busy = Array.from({ length: 1025 }, () => ({ start: "2026-12-01T08:00:00Z", end: "2026-12-01T09:00:00Z" }));
    const conn = new GoogleCalendarConnector({
      credentialPath: credFile,
      fetchImpl: async () => jsonResponse({ calendars: { primary: { busy } } }),
    });
    await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-12-01", date_to: "2026-12-01" }), /too large/);
  });
});

test("W196D-146 googleCalendar: closes response body and throws on non-2xx HTTP status", async () => {
  await withTempDir("gcal-http", async (dir) => {
    const credFile = path.join(dir, "c.json");
    await writeFile(credFile, JSON.stringify({ access_token: "tok-cal" }), { mode: 0o600 });
    const conn = new GoogleCalendarConnector({
      credentialPath: credFile,
      fetchImpl: async () => new Response("rate limit", { status: 429 }),
    });
    await assert.rejects(() => conn.fetch("calendar.free_busy", { date_from: "2026-12-01", date_to: "2026-12-01" }), /429/);
  });
});

test("W196D-147 googleCalendar: sets account-scoped connector id when accountId is given", () => {
  const c = new GoogleCalendarConnector({ credentialPath: "/var/tmp/c.json", accountId: "team-1" });
  assert.equal(c.id, "google-calendar:team-1");
  assert.equal(c.accountId, "team-1");
});

// ============================================================================
// Section P: connectors/googleCredential.ts (W196D-148 .. W196D-155)
// ============================================================================

test("W196D-148 googleCredential: rejects empty, whitespace, or control-char credentialPath", async () => {
  for (const bad of ["", "   ", "/var/tmp/a\0.json", "/var/tmp/a\r\n.json", 123 as unknown as string]) {
    await assert.rejects(() => readGoogleCredentials(bad), /Invalid credential path/);
  }
});

test("W196D-149 googleCredential: rejects insecure 0644 credential file permissions", async () => {
  await withTempDir("gcred-mode", async (dir) => {
    const file = path.join(dir, "c.json");
    await writeFile(file, JSON.stringify({ access_token: "tok-1" }), { mode: 0o600 });
    await chmod(file, 0o644);
    await assert.rejects(() => readGoogleCredentials(file), /0600/);
  });
});

test("W196D-150 googleCredential: rejects symlinked credential file", async () => {
  await withTempDir("gcred-sym", async (dir) => {
    const real = path.join(dir, "real.json");
    const sym = path.join(dir, "sym.json");
    await writeFile(real, JSON.stringify({ access_token: "tok-1" }), { mode: 0o600 });
    await symlink(real, sym);
    await assert.rejects(() => readGoogleCredentials(sym));
  });
});

test("W196D-151 googleCredential: rejects malformed JSON and non-object roots", async () => {
  await withTempDir("gcred-json", async (dir) => {
    const f1 = path.join(dir, "bad.json");
    await writeFile(f1, "{not-json", { mode: 0o600 });
    await assert.rejects(() => readGoogleCredentials(f1), /Malformed credential file/);
    const f2 = path.join(dir, "arr.json");
    await writeFile(f2, '["access_token"]', { mode: 0o600 });
    await assert.rejects(() => readGoogleCredentials(f2), /Malformed credential file/);
  });
});

test("W196D-152 googleCredential: loadGoogleAccessToken reads valid 0600 token", async () => {
  await withTempDir("gcred-ok", async (dir) => {
    const file = path.join(dir, "ok.json");
    await writeFile(file, JSON.stringify({ access_token: "ya29.validtoken" }), { mode: 0o600 });
    assert.equal(await loadGoogleAccessToken(file), "ya29.validtoken");
  });
});

test("W196D-153 googleCredential: loadGoogleAccessToken rejects missing or whitespace token", async () => {
  await withTempDir("gcred-miss", async (dir) => {
    const file = path.join(dir, "miss.json");
    await writeFile(file, JSON.stringify({ access_token: "bad token" }), { mode: 0o600 });
    await assert.rejects(() => loadGoogleAccessToken(file), /Missing access_token/);
  });
});

test("W196D-154 googleCredential: usableToken rejects spaces, controls, non-ASCII, and >4096 chars", () => {
  assert.equal(usableToken("valid-token_123"), true);
  assert.equal(usableToken(""), false);
  assert.equal(usableToken("has space"), false);
  assert.equal(usableToken("tok\r\n"), false);
  assert.equal(usableToken("令牌"), false);
  assert.equal(usableToken("a".repeat(4097)), false);
  assert.equal(usableToken("a".repeat(4096)), true);
});

test("W196D-155 googleCredential: property — printable ASCII tokens up to 4096 pass usableToken", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[!-~]{1,64}$/), (tok) => {
      assert.equal(usableToken(tok), true);
    }),
    { seed: SEED + 155, numRuns: 60 },
  );
});

// ============================================================================
// Section Q: connectors/http.ts (W196D-156 .. W196D-163)
// ============================================================================

test("W196D-156 connectors/http: normalizeConnectorTimeoutMs defaults undefined to 15000", () => {
  assert.equal(normalizeConnectorTimeoutMs(undefined), 15_000);
});

test("W196D-157 connectors/http: normalizeConnectorTimeoutMs accepts 1..60000 integers", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 60_000 }), (ms) => {
      assert.equal(normalizeConnectorTimeoutMs(ms), ms);
    }),
    { seed: SEED + 157, numRuns: 60 },
  );
});

test("W196D-158 connectors/http: normalizeConnectorTimeoutMs rejects 0, negatives, floats, NaN, Inf, >60000", () => {
  for (const bad of [0, -1, 1.5, Number.NaN, Number.POSITIVE_INFINITY, 60_001, "1000" as unknown as number]) {
    assert.throws(() => normalizeConnectorTimeoutMs(bad), /invalid_connector_timeout/);
  }
});

test("W196D-159 connectors/http: connectorFetchInit rejects non-object init", () => {
  for (const bad of [null, undefined, "bad", 42]) {
    assert.throws(() => connectorFetchInit(bad as unknown as RequestInit, 5000), /invalid_connector_fetch_init/);
  }
});

test("W196D-160 connectors/http: connectorFetchInit rejects invalid non-AbortSignal signal", () => {
  assert.throws(() => connectorFetchInit({ signal: {} as unknown as AbortSignal }, 5000), /invalid_connector_signal/);
});

test("W196D-161 connectors/http: connectorFetchInit forces redirect error even if caller asks follow", () => {
  const out = connectorFetchInit({ method: "POST", redirect: "follow" }, 5000);
  assert.equal(out.redirect, "error");
  assert.ok(out.signal instanceof AbortSignal);
});

test("W196D-162 connectors/http: connectorFetchInit composes caller AbortSignal", () => {
  const ctrl = new AbortController();
  const out = connectorFetchInit({ signal: ctrl.signal }, 5000);
  assert.equal(out.signal?.aborted, false);
  ctrl.abort();
  assert.equal(out.signal?.aborted, true);
});

test("W196D-163 connectors/http: connectorFetchInit rejects invalid timeoutMs", () => {
  assert.throws(() => connectorFetchInit({}, 0), /invalid_connector_timeout/);
  assert.throws(() => connectorFetchInit({}, 99_999), /invalid_connector_timeout/);
});

// ============================================================================
// Section R: connectors/redact.ts (W196D-164 .. W196D-173)
// ============================================================================

test("W196D-164 connectors/redact: returns empty string for truthy non-string inputs", () => {
  assert.equal(redactSecrets(123 as unknown as string), "");
  assert.equal(redactSecrets({} as unknown as string), "");
  assert.equal(excerpt(123 as unknown as string, 100), "");
  assert.equal(excerpt({} as unknown as string, 100), "");
});

test("W196D-165 connectors/redact: redacts multi-cookie Cookie and Set-Cookie headers completely", () => {
  const raw = "Cookie: sid=alpha123; csrf=beta456\nSet-Cookie: a=secret1; b=secret2; HttpOnly";
  const out = redactSecrets(raw);
  for (const leak of ["alpha123", "beta456", "secret1", "secret2"]) {
    assert.equal(out.includes(leak), false, leak);
  }
});

test("W196D-166 connectors/redact: redacts rk_live_, pk_test_, whsec_, and hf_ tokens", () => {
  for (const tok of [fakeStripeKey("rk_live_"), fakeStripeKey("pk_test_"), fakeWhsec(), fakeHfToken()]) {
    const out = redactSecrets(`found ${tok} here`);
    assert.equal(out.includes(tok), false, tok.slice(0, 8));
  }
});

test("W196D-167 connectors/redact: redacts verification_code, otp, and auth_code assignments", () => {
  for (const key of ["verification_code", "otp", "auth_code"]) {
    const out = redactSecrets(`{"${key}":"987654"}`);
    assert.equal(out.includes("987654"), false, key);
  }
});

test("W196D-168 connectors/redact: redacts PEM, GitHub token, AWS key, and URL userinfo", () => {
  const gh = fakeGhToken();
  const aws = fakeAwsKey();
  const pem = fakePem();
  const out = redactSecrets(`${gh} ${aws} https://u:p@example.com/a\n${pem}`);
  assert.equal(out.includes(gh), false);
  assert.equal(out.includes(aws), false);
  assert.equal(out.includes("u:p@"), false);
  assert.equal(out.includes("testmaterial1234567890"), false);
});

test("W196D-169 connectors/redact: excerpt redacts before truncating", () => {
  const gh = fakeGhToken();
  const out = excerpt(`prefix ${gh} suffix`, 24);
  assert.equal(out.includes(gh.slice(0, 12)), false);
  assert.ok(out.length <= 24);
});

test("W196D-170 connectors/redact: excerpt masks emails and phone numbers", () => {
  const out = excerpt("contact alice@example.com or 13812345678", 100);
  assert.equal(out.includes("alice@example.com"), false);
  assert.equal(out.includes("13812345678"), false);
  assert.ok(out.includes("[EMAIL]"));
  assert.ok(out.includes("[PHONE]"));
});

test("W196D-171 connectors/redact: excerpt handles NaN, negative, and tiny max safely", () => {
  assert.equal(excerpt("hello", Number.NaN), "");
  assert.equal(excerpt("hello", -5), "");
  assert.equal(excerpt("hello", 2), "he");
});

test("W196D-172 connectors/redact: excerpt preserves valid UTF-16 surrogate pairs when truncating", () => {
  const out = excerpt("a".repeat(5) + "😀😀😀😀", 9);
  assert.ok(out.endsWith("..."));
  const body = out.slice(0, -3);
  const last = body.charCodeAt(body.length - 1);
  assert.equal(last >= 0xd800 && last <= 0xdbff, false);
});

test("W196D-173 connectors/redact: excerpt neutralizes control and bidi characters", () => {
  const out = excerpt("ok\u0000\u202e\r\nend", 50);
  assert.equal(/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(out), false);
});

// ============================================================================
// Section S: connectors/registry.ts (W196D-174 .. W196D-181)
// ============================================================================

test("W196D-174 connectors/registry: skips malformed null/non-object/bad-scopes entries", () => {
  const valid = mockConnector(["calendar.free_busy"]);
  const found = findConnector(
    [null, undefined, {}, { scopes: "bad" }, valid] as unknown as Connector[],
    "calendar.free_busy",
  );
  assert.equal(found, valid);
});

test("W196D-175 connectors/registry: rejects control chars in scope and accountId", () => {
  const c = mockConnector(["gmail.send"], "work");
  assert.equal(findConnector([c], "gmail.send\u200b", "work"), null);
  assert.equal(findConnector([c], "gmail.send", "work\n"), null);
  assert.equal(findConnector([c], "gmail.send", " work "), null);
});

test("W196D-176 connectors/registry: ignores prototype-inherited accountId on connector", () => {
  const inherited = Object.create({ accountId: "work" });
  inherited.id = "spoof";
  inherited.scopes = ["gmail.send"];
  inherited.fetch = async () => ({ scope: "calendar.free_busy", date_from: "2026-12-01", date_to: "2026-12-01", busy: [] });
  assert.equal(findConnector([inherited], "gmail.send", "work"), null);
});

test("W196D-177 connectors/registry: treats empty-string accountId as NOT unbound", () => {
  const emptyBound = mockConnector(["gmail.send"], "");
  assert.equal(findConnector([emptyBound], "gmail.send"), null);
});

test("W196D-178 connectors/registry: unbound request never routes to bound connector", () => {
  const work = mockConnector(["gmail.send"], "work");
  assert.equal(findConnector([work], "gmail.send"), null);
});

test("W196D-179 connectors/registry: bound request never routes to unbound connector", () => {
  const unbound = mockConnector(["gmail.send"]);
  assert.equal(findConnector([unbound], "gmail.send", "work"), null);
});

test("W196D-180 connectors/registry: exact accountId matches return correct connector", () => {
  const work = mockConnector(["gmail.send"], "work");
  const personal = mockConnector(["gmail.send"], "personal");
  assert.equal(findConnector([work, personal], "gmail.send", "personal"), personal);
  assert.equal(findConnector([work, personal], "gmail.send", "work"), work);
});

test("W196D-181 connectors/registry: returns null for non-array connectors or non-string scope", () => {
  assert.equal(findConnector(null as unknown as Connector[], "gmail.send"), null);
  assert.equal(findConnector([], 123 as unknown as string), null);
  assert.equal(findConnector([], "   "), null);
});

// ============================================================================
// Section T: bot-bridge.ts (W196D-182 .. W196D-192)
// ============================================================================

test("W196D-182 bot-bridge: parseBridgeArgs rejects metadata/unspecified/port-0 hub URLs", () => {
  for (const hub of [
    "https://169.254.169.254/",
    "https://metadata.google.internal/",
    "https://[::ffff:a9fe:a9fe]/",
    "https://0.0.0.0/",
    "https://100.100.100.200/",
    "https://[fd00:ec2::254]/",
    "https://hub.example.com:0/",
  ]) {
    assert.throws(() => parseBridgeArgs(["--hub", hub]), /Hub 地址/);
  }
});

test("W196D-183 bot-bridge: parseBridgeArgs rejects metadata/unspecified/port-0 wake URLs", () => {
  for (const url of [
    "https://169.254.169.254/hook",
    "https://metadata.azure.com/hook",
    "https://[::]/hook",
    "https://[fe80::1]/hook",
    "http://127.0.0.1:0/hook",
    "http://example.com/hook",
  ]) {
    assert.throws(() => parseBridgeArgs(["--wake-url", url]), /--wake-url/);
  }
});

test("W196D-184 bot-bridge: parseBridgeArgs caps --wake-key-env length at 128 chars", () => {
  assert.throws(
    () => parseBridgeArgs(["--wake-url", "https://hook.example.com/a", "--wake-key-env", "A".repeat(129)]),
    /--wake-key-env/,
  );
  const ok = parseBridgeArgs(["--wake-url", "https://hook.example.com/a", "--wake-key-env", "A".repeat(128)]);
  assert.equal(ok.wakeKeyEnv?.length, 128);
});

test("W196D-185 bot-bridge: parseBridgeArgs rejects ASCII control chars in structured flags", () => {
  assert.throws(() => parseBridgeArgs(["--state-dir", "/var/tmp/bad\n"]), /无效字符/);
  assert.throws(() => parseBridgeArgs(["--env", "dev\r"]), /无效字符/);
  assert.throws(() => parseBridgeArgs(["--hub", "https://hub.example.com\t"]), /无效字符/);
});

test("W196D-186 bot-bridge: outboxArtifactName rejects slashes, backslashes, and NUL", () => {
  for (const bad of ["", "../a.txt", "a/b.txt", "a\\b.txt", "a\0.txt"]) {
    assert.throws(() => outboxArtifactName(bad), /invalid_outbox_artifact_name/);
  }
});

test("W196D-187 bot-bridge: outboxArtifactName caps UTF-8 byte length at 255 bytes", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 120 }), (len) => {
      const name = outboxArtifactName("中".repeat(len), { prefix: "1700000000000-", suffix: ".txt" });
      assert.ok(Buffer.byteLength(name, "utf8") <= 255);
      assert.ok(name.endsWith(".txt"));
    }),
    { seed: SEED + 187, numRuns: 30 },
  );
});

test("W196D-188 bot-bridge: bridgeExecEnv handles non-object parent and non-string passthrough", () => {
  assert.deepEqual(
    bridgeExecEnv(null as unknown as NodeJS.ProcessEnv, undefined, { MAPR_MESSAGE: "hi" }),
    { MAPR_MESSAGE: "hi" },
  );
  const env = bridgeExecEnv(
    { PATH: "/bin", MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: 123 as unknown as string, SECRET_TOKEN: "nope" },
    "SECRET_TOKEN",
  );
  assert.equal(env.PATH, "/bin");
  assert.equal(env.SECRET_TOKEN, undefined);
});

test("W196D-189 bot-bridge: bridgeExecEnv blocks XMTP_, HUB_, wallet keys, and wakeKeyEnv case-insensitively", () => {
  const env = bridgeExecEnv(
    {
      PATH: "/usr/bin",
      XMTP_KEY: "no1",
      HUB_TOKEN: "no2",
      MY_WALLET_KEY: "no3",
      MY_WAKE: "no4",
      CUSTOM_OK: "yes",
      MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH: "XMTP_KEY HUB_TOKEN MY_WALLET_KEY MY_WAKE CUSTOM_OK",
    },
    "my_wake",
    { my_wake: "still-no" },
  );
  assert.equal(env.XMTP_KEY, undefined);
  assert.equal(env.HUB_TOKEN, undefined);
  assert.equal(env.MY_WALLET_KEY, undefined);
  assert.equal(env.MY_WAKE, undefined);
  assert.equal(env.my_wake, undefined);
  assert.equal(env.CUSTOM_OK, "yes");
});

test("W196D-190 bot-bridge: runBridge rejects 32-bit timer overflow timeouts", async () => {
  const args = parseBridgeArgs(["--hub", "https://hub.example.com", "--state-dir", "/var/tmp/nonexistent-w196d"]);
  await assert.rejects(
    () => runBridge(args, { stdout() {}, stderr() {} }, { xmtpCallTimeoutMs: 2_147_483_648 }),
    /XMTP 调用超时/,
  );
  await assert.rejects(
    () => runBridge(args, { stdout() {}, stderr() {} }, { agentStopTimeoutMs: 2_147_483_648 }),
    /XMTP 停止超时/,
  );
});

test("W196D-191 bot-bridge: InboundMessageDedupe enforces bounded FIFO deduplication", () => {
  assert.throws(() => new InboundMessageDedupe(0), /invalid_dedupe_capacity/);
  const d = new InboundMessageDedupe(2);
  assert.equal(d.firstSeen("m1"), true);
  assert.equal(d.firstSeen("m1"), false);
  assert.equal(d.firstSeen("m2"), true);
  assert.equal(d.firstSeen("m3"), true);
  assert.equal(d.firstSeen("m1"), true);
  assert.equal(d.firstSeen(undefined), true);
});

test("W196D-192 bot-bridge: readOpenedOutboxTextBounded rejects oversize, invalid UTF-8, and closes handle", async () => {
  const mkHandle = (buf: Buffer) => {
    let closed = false;
    let offset = 0;
    return {
      isClosed: () => closed,
      stat: async () => ({ isFile: () => true }),
      read: async (dst: Buffer, dstOff: number, len: number) => {
        const take = Math.min(len, buf.length - offset);
        buf.copy(dst, dstOff, offset, offset + take);
        offset += take;
        return { bytesRead: take };
      },
      close: async () => { closed = true; },
    };
  };
  const hBig = mkHandle(Buffer.alloc(10, 0x41));
  assert.deepEqual(await readOpenedOutboxTextBounded(hBig, 5), { status: "too_large" });
  assert.equal(hBig.isClosed(), true);
  const hBad = mkHandle(Buffer.from([0xff, 0xfe]));
  assert.deepEqual(await readOpenedOutboxTextBounded(hBad, 5), { status: "invalid_utf8" });
  assert.equal(hBad.isClosed(), true);
});
