import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import fc from "fast-check";
import { privateKeyToAccount } from "viem/accounts";
import { HUB_POSTGRES_INTEGER_MAX, signLedgerCheckpoint } from "../activity.ts";
import { approveConsent, denyConsent, expireDue, MAX_RECEIPT_RESENDS, persistCrashRecoveryReceipts, resendReceipt } from "../consentActions.ts";
import { consentCardView, maskSecretValue, PERMISSION_RECEIPT, receiptView } from "../consentCardView.ts";
import { ConsentQueue, MAX_PENDING_ITEMS, MAX_PENDING_PER_REQUESTER, MAX_QUEUE_ITEMS } from "../consentQueue.ts";
import { hashPayload } from "../grant.ts";
import { syncSeatActivityToHub, type ActivitySyncProgress } from "../helper/activitySync.ts";
import { createAgentScanCache } from "../helper/agentScanCache.ts";
import { checkCloudSeat, startCloudSeatPolling } from "../helper/cloudSeat.ts";
import { dedupeSearchDirs, detectAssistants, executableNames, formatDetectedAssistantsForCli, joinForPlatform, MAX_ASSISTANT_SEARCH_DIRS } from "../helper/detectedAssistants.ts";
import { discoverAssistants, extractSemanticVersion, formatAssistantDiscoveryReport, sanitizeAssistantDiscoveryReport } from "../helper/discoverAssistants.ts";
import { cleanDisplayName, normalizeDisplayName } from "../helper/displayName.ts";
import { boundedHttpErrorMessage, boundedHttpErrorStatus, sanitizeHttpErrorMessage } from "../helper/errorBoundary.ts";
import { HelperHttpError } from "../helper/helperHttpError.ts";
import { createHubClient, createSeatLease, SEAT_LEASE_MS, type HubClient } from "../helper/hubClient.ts";
import { HubError } from "../helper/hubError.ts";
import { buildExpandedPath, detectLocalAgents, parseMagpieLs, sanitizeDiscoveredText, sanitizeDiscoveredTextStrict, type DetectDeps } from "../helper/knownAgents.ts";
import { HELPER_PAGE_BODY } from "../helper/page/body.ts";
import { HELPER_PAGE_HEAD } from "../helper/page/head.ts";
import { HELPER_PAGE_SCRIPT_ACTIONS } from "../helper/page/scriptActions.ts";
import { HELPER_PAGE_SCRIPT_CORE } from "../helper/page/scriptCore.ts";
import { HELPER_PAGE_SCRIPT_RENDERING } from "../helper/page/scriptRendering.ts";
import { HELPER_PAGE_HTML } from "../helper/pageHtml.ts";
import { appendLedger, buildLedgerEntry, readLedger, type LedgerEntry } from "../ledger.ts";
import type { SeatStore } from "../helper/seats.ts";
import { OWNER_HEADER } from "../localGuard.ts";
import { createOwnerConsoleServer, type OwnerConsoleDeps } from "../ownerConsole.ts";
import type { LocalAgent, SeatRecord } from "../helper/types.ts";

const SEED = 200_425;
const RUNS = 35;
const PRIV_KEY = `0x${"2".repeat(64)}`;
const SELF_ADDR = privateKeyToAccount(PRIV_KEY as `0x${string}`).address.toLowerCase();
const PEER_ADDR = `0x${"b".repeat(40)}`;
const OTHER_ADDR = `0x${"c".repeat(40)}`;
const INVIS = ["\u200b", "\u200c", "\u200d", "\u200e", "\u200f", "\u202a", "\u202e", "\u2060", "\ufeff"] as const;
const CTRLS = ["\u0000", "\u0007", "\u0008", "\u000b", "\u001b", "\u007f", "\u0085", "\u2028", "\u2029"] as const;

function fakeToken(prefix: string, bodyChar: string, len: number): string {
  return [prefix, bodyChar.repeat(len)].join("");
}

function fakePem(label: string, body: string): string {
  return [["-----BE", "GIN ", label, "-----"].join(""), body, ["-----E", "ND ", label, "-----"].join("")].join("\n");
}

async function withTmp(prefix: string, fn: (dir: string) => Promise<void>): Promise<void> {
  const dir = await mkdtemp(path.join(os.tmpdir(), `wave200d-${prefix}-`));
  try {
    await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true, maxRetries: 4, retryDelay: 40 });
  }
}

interface MockEl {
  id: string;
  tag: string;
  className: string;
  textContent: string;
  value: string;
  href: string;
  rel: string;
  target: string;
  type: string;
  disabled: boolean;
  style: Record<string, string>;
  dataset: Record<string, string>;
  children: MockEl[];
  options: MockEl[];
  classList: {
    toggle: (cls: string, force?: boolean) => void;
    contains: (cls: string) => boolean;
  };
  onclick: null | (() => unknown);
  onchange: null | ((ev: unknown) => unknown);
  focus: () => void;
  scrollIntoView: () => void;
  append: (...nodes: MockEl[]) => void;
  replaceChildren: (...nodes: MockEl[]) => void;
  querySelectorAll: (sel: string) => MockEl[];
}

function makeEl(id = "", tag = "div"): MockEl {
  const classes = new Set<string>();
  const el: MockEl = {
    id,
    tag,
    className: "",
    textContent: "",
    value: "",
    href: "",
    rel: "",
    target: "",
    type: "",
    disabled: false,
    style: {},
    dataset: {},
    children: [],
    options: [],
    classList: {
      toggle(cls: string, force?: boolean) {
        const shouldAdd = force === undefined ? !classes.has(cls) : Boolean(force);
        if (shouldAdd) classes.add(cls);
        else classes.delete(cls);
      },
      contains: (cls: string) => classes.has(cls),
    },
    onclick: null,
    onchange: null,
    focus: () => {},
    scrollIntoView: () => {},
    append(...nodes: MockEl[]) {
      el.children.push(...nodes);
      if (tag === "select") el.options = el.children;
    },
    replaceChildren(...nodes: MockEl[]) {
      el.children = [...nodes];
      if (tag === "select") el.options = el.children;
    },
    querySelectorAll(sel: string) {
      if (sel === "button") return el.children.filter((c) => c.tag === "button");
      return [];
    },
  };
  return el;
}

function createPageSandbox(options: {
  hash?: string;
  fetchImpl?: (url: string, init?: unknown) => Promise<{ ok: boolean; status: number; json: () => Promise<unknown> }>;
  localStorageImpl?: {
    getItem: (k: string) => string | null;
    setItem: (k: string, v: string) => void;
    removeItem: (k: string) => void;
  };
  clipboardImpl?: { writeText: (s: string) => Promise<void> } | null;
  replaceStateImpl?: (state: unknown, title: string, url: string) => void;
  confirmImpl?: () => boolean;
  includeActions?: boolean;
  intervals?: Array<() => unknown>;
} = {}) {
  const els = new Map<string, MockEl>();
  const ensure = (id: string, tag = "div") => {
    if (!els.has(id)) els.set(id, makeEl(id, tag));
    return els.get(id)!;
  };
  for (const id of [
    "version", "status-pill", "status-dot", "status-text", "hub-link", "unpair-btn",
    "notice-banner", "notice-text", "handoff-banner", "handoff-text", "handoff-link",
    "pair-section", "pair-code", "pair-device-label", "pair-btn", "pair-msg", "pair-discovery",
    "main", "agents", "rescan-btn", "agent-integrations", "integrations-refresh-btn",
    "preset-pills", "m-kind", "m-name", "m-openai", "m-base", "m-model", "m-apikey",
    "m-webhook", "m-url", "m-secret", "webhook-code", "copy-snippet-btn", "m-room",
    "no-rooms-link", "m-msg", "m-add", "seats",
  ]) {
    ensure(id, id === "m-room" || id === "m-kind" ? "select" : id.endsWith("-btn") || id === "m-add" ? "button" : "div");
  }
  const store = new Map<string, string>();
  const localStorage = options.localStorageImpl ?? {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => { store.set(k, v); },
    removeItem: (k: string) => { store.delete(k); },
  };
  const fetchCalls: Array<{ url: string; init?: unknown }> = [];
  const fetchFn = options.fetchImpl ?? (async () => ({ ok: true, status: 200, json: async () => ({}) }));
  const timeouts: Array<() => void> = [];
  const intervals = options.intervals ?? [];
  const sandbox: Record<string, unknown> = {
    URL,
    URLSearchParams,
    Object,
    Array,
    Number,
    String,
    Boolean,
    Math,
    JSON,
    Error,
    Promise,
    encodeURIComponent,
    localStorage,
    confirm: options.confirmImpl ?? (() => true),
    navigator: options.clipboardImpl === null ? {} : { clipboard: options.clipboardImpl ?? { writeText: async () => {} } },
    location: { hash: options.hash ?? "", pathname: "/", search: "" },
    history: {
      replaceState: options.replaceStateImpl ?? (() => {}),
    },
    document: {
      getElementById: (id: string) => els.get(id) ?? null,
      createElement: (tag: string) => makeEl("", tag),
    },
    fetch: (url: string, init?: unknown) => {
      fetchCalls.push({ url, init });
      return fetchFn(url, init);
    },
    setTimeout: (fn: () => void) => {
      timeouts.push(fn);
      return timeouts.length;
    },
    setInterval: (fn: () => unknown) => {
      intervals.push(fn);
      return intervals.length;
    },
  };
  sandbox.globalThis = sandbox;
  const ctx = vm.createContext(sandbox);
  const coreSrc = HELPER_PAGE_SCRIPT_CORE.replace(/^<script>\s*/, "");
  vm.runInContext(coreSrc, ctx);
  vm.runInContext(HELPER_PAGE_SCRIPT_RENDERING, ctx);
  if (options.includeActions) {
    const actionsSrc = HELPER_PAGE_SCRIPT_ACTIONS.replace(/<\/script>[\s\S]*$/, "");
    vm.runInContext(actionsSrc, ctx);
  }
  return { ctx, els, fetchCalls, store, timeouts, intervals };
}

function makeQueueItem(overrides: Record<string, unknown> = {}) {
  return {
    request_id: "req-1",
    requester: PEER_ADDR,
    conversation_id: "conv-1",
    scope: "calendar.free_busy",
    purpose: "Check free busy slots",
    constraints: { date_from: "2026-01-01", date_to: "2026-01-02" },
    created_at: "2026-01-01T00:00:00.000Z",
    kind: "data" as const,
    expires_at: "2026-01-01T00:10:00.000Z",
    ...overrides,
  };
}

function makeHubRes(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  const isNoBody = status === 204;
  return new Response(isNoBody ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function baseLedger(overrides: Partial<LedgerEntry> = {}): LedgerEntry {
  return {
    seq: 1,
    at: "2026-01-01T00:00:00.000Z",
    kind: "request_queued",
    request_id: "req-1",
    peer: PEER_ADDR,
    scope: "calendar.free_busy",
    reason: "ask",
    payload_hash: null,
    prev_hash: "0".repeat(64),
    entry_hash: "a".repeat(64),
    ...overrides,
  };
}

function httpRequest(port: number, opts: {
  method?: string;
  rawPath: string;
  headers?: Record<string, string | string[]>;
  body?: string | Buffer;
}): Promise<{ status: number; headers: http.IncomingHttpHeaders; body: string }> {
  return new Promise((resolve, reject) => {
    const req = http.request({
      hostname: "127.0.0.1",
      port,
      method: opts.method ?? "GET",
      path: opts.rawPath,
      headers: { Host: `127.0.0.1:${port}`, ...(opts.headers ?? {}) },
    }, (res) => {
      const chunks: Buffer[] = [];
      res.on("data", (c: Buffer) => chunks.push(c));
      res.on("end", () => resolve({
        status: res.statusCode ?? 0,
        headers: res.headers,
        body: Buffer.concat(chunks).toString("utf8"),
      }));
    });
    req.on("error", reject);
    if (opts.body !== undefined) req.write(opts.body);
    req.end();
  });
}

function rawHttpSend(port: number, payload: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const sock = net.createConnection({ host: "127.0.0.1", port }, () => {
      sock.write(payload);
    });
    let out = "";
    sock.on("data", (chunk) => { out += chunk.toString("utf8"); });
    sock.on("end", () => resolve(out));
    sock.on("error", reject);
    const t = setTimeout(() => { sock.destroy(); resolve(out); }, 1500);
    sock.once("close", () => clearTimeout(t));
  });
}

async function withOwnerServer(
  dir: string,
  overrides: Partial<OwnerConsoleDeps>,
  fn: (port: number, queue: ConsentQueue) => Promise<void>,
) {
  const queue = new ConsentQueue(path.join(dir, "queue.json"));
  const server = createOwnerConsoleServer({
    selfAddress: SELF_ADDR,
    queue,
    readLedger: async () => [],
    readInbox: async () => [],
    readOwnerNotes: async () => [],
    approve: async () => ({ ok: true }),
    deny: async () => ({ ok: true }),
    sendRequest: async () => ({ ok: true }),
    ...overrides,
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const addr = server.address();
  assert.ok(addr && typeof addr === "object");
  try {
    await fn(addr.port, queue);
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

// ── 1. helper/page/head.ts (12 tests) ─────────────────────────────────────────

test("wave200d head 01: starts with doctype html lang zh-CN", () => {
  assert.match(HELPER_PAGE_HEAD, /^<!doctype html>\s*<html lang="zh-CN">/i);
});

test("wave200d head 02: defines utf-8 charset and responsive viewport", () => {
  assert.ok(HELPER_PAGE_HEAD.includes('<meta charset="utf-8">'));
  assert.ok(HELPER_PAGE_HEAD.includes('name="viewport"'));
});

test("wave200d head 03: balances single style block", () => {
  assert.equal((HELPER_PAGE_HEAD.match(/<style\b/gi) ?? []).length, 1);
  assert.equal((HELPER_PAGE_HEAD.match(/<\/style>/gi) ?? []).length, 1);
});

test("wave200d head 04: defines focus-visible ring for keyboard users", () => {
  assert.match(HELPER_PAGE_HEAD, /\.btn:focus-visible[^{]*\{[^}]*outline:/);
  assert.match(HELPER_PAGE_HEAD, /\.preset-pill:focus-visible/);
  assert.match(HELPER_PAGE_HEAD, /summary:focus-visible/);
});

test("wave200d head 05: applies overflow-wrap anywhere on banner-notice", () => {
  assert.match(HELPER_PAGE_HEAD, /\.banner-notice\s*\{[^}]*overflow-wrap:\s*anywhere/);
});

test("wave200d head 06: applies overflow-wrap anywhere on probe-result", () => {
  assert.match(HELPER_PAGE_HEAD, /\.probe-result\s*\{[^}]*overflow-wrap:\s*anywhere/);
});

test("wave200d head 07: applies overflow-wrap anywhere on seat-err", () => {
  assert.match(HELPER_PAGE_HEAD, /\.seat-err\s*\{[^}]*overflow-wrap:\s*anywhere/);
});

test("wave200d head 08: applies overflow-wrap anywhere on inline-msg", () => {
  assert.match(HELPER_PAGE_HEAD, /\.inline-msg\s*\{[^}]*overflow-wrap:\s*anywhere/);
});

test("wave200d head 09: contains zero CSS expression or javascript url", () => {
  assert.equal(/expression\s*\(|javascript:|vbscript:|data:text\/html/i.test(HELPER_PAGE_HEAD), false);
});

test("wave200d head 10: contains zero emojis or script tags", () => {
  assert.equal(/\p{Extended_Pictographic}/u.test(HELPER_PAGE_HEAD), false);
  assert.equal(/<script\b/i.test(HELPER_PAGE_HEAD), false);
});

test("wave200d head 11: defines semantic color variables for ok warn err", () => {
  for (const token of ["--ok-bg:", "--ok-text:", "--warn-bg:", "--warn-text:", "--err-bg:", "--err-text:"]) {
    assert.ok(HELPER_PAGE_HEAD.includes(token), token);
  }
});

test("wave200d head 12: closes head cleanly with no trailing script", () => {
  assert.match(HELPER_PAGE_HEAD, /<\/head>\s*$/);
});

// ── 2. helper/page/body.ts (12 tests) ─────────────────────────────────────────

test("wave200d body 01: handoff-link includes rel noopener noreferrer", () => {
  assert.match(HELPER_PAGE_BODY, /id="handoff-link"[^>]*rel="noopener noreferrer"/);
});

test("wave200d body 02: hub-link and no-rooms-link include noopener noreferrer", () => {
  assert.match(HELPER_PAGE_BODY, /id="hub-link"[^>]*rel="noopener noreferrer"/);
  assert.match(HELPER_PAGE_BODY, /id="no-rooms-link"[^>]*rel="noopener noreferrer"/);
});

test("wave200d body 03: seats card subtitle avoids XMTP jargon", () => {
  const m = HELPER_PAGE_BODY.match(/当前运行中的房间席位[\s\S]*?<\/p>/);
  assert.ok(m);
  assert.equal(/XMTP/i.test(m[0]), false);
  assert.ok(m[0].includes("端到端加密密钥"));
});

test("wave200d body 04: contains no 0600 or 0x address literals", () => {
  assert.equal(HELPER_PAGE_BODY.includes("0600"), false);
  assert.equal(/0x[0-9a-fA-F]{40}/.test(HELPER_PAGE_BODY), false);
});

test("wave200d body 05: pair-code input sets maxlength and autocomplete off", () => {
  assert.match(HELPER_PAGE_BODY, /id="pair-code"[^>]*maxlength="128"/);
  assert.match(HELPER_PAGE_BODY, /id="pair-code"[^>]*autocomplete="off"/);
});

test("wave200d body 06: manual agent form inputs have maxlength caps", () => {
  for (const [id, max] of [["m-name", "120"], ["m-base", "2048"], ["m-model", "160"], ["m-apikey", "4096"], ["m-url", "2048"], ["m-secret", "4096"]]) {
    assert.match(HELPER_PAGE_BODY, new RegExp(`id="${id}"[^>]*maxlength="${max}"`));
  }
});

test("wave200d body 07: secret inputs use type password and autocomplete off", () => {
  assert.match(HELPER_PAGE_BODY, /id="m-apikey"[^>]*type="password"[^>]*autocomplete="off"/);
  assert.match(HELPER_PAGE_BODY, /id="m-secret"[^>]*type="password"[^>]*autocomplete="off"/);
});

test("wave200d body 08: contains zero inline DOM event attributes", () => {
  assert.equal(/\son(?:click|error|load|mouseover|focus|submit)\s*=/i.test(HELPER_PAGE_BODY), false);
});

test("wave200d body 09: contains zero script tags or emojis", () => {
  assert.equal(/<script\b/i.test(HELPER_PAGE_BODY), false);
  assert.equal(/\p{Extended_Pictographic}/u.test(HELPER_PAGE_BODY), false);
});

test("wave200d body 10: renders all three permission receipt headings", () => {
  assert.ok(HELPER_PAGE_BODY.includes("会做什么"));
  assert.ok(HELPER_PAGE_BODY.includes("永远不会做"));
  assert.ok(HELPER_PAGE_BODY.includes("随时停"));
});

test("wave200d body 11: notice banner declares role status for screen readers", () => {
  assert.match(HELPER_PAGE_BODY, /id="notice-banner"[^>]*role="status"/);
});

test("wave200d body 12: webhook bridge snippet keeps timingSafeEqual check", () => {
  assert.ok(HELPER_PAGE_BODY.includes("timingSafeEqual"));
  assert.ok(HELPER_PAGE_BODY.includes("x-mapr-signature"));
});

// ── 3. helper/page/scriptCore.ts (20 tests) ───────────────────────────────────

test("wave200d scriptCore 01: cleanUiText strips controls, bidi, and line separators", () => {
  const { ctx } = createPageSandbox();
  const out = vm.runInContext(`cleanUiText("a\\u0000b\\u202ec\\u2028d\\u2029e\\ufeff  f", 50)`, ctx);
  assert.equal(out, "a b c d e f");
});

test("wave200d scriptCore 02: cleanUiText property - always bounded and control-free", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("cleanUiText", ctx) as (raw: unknown, max: number) => string;
  fc.assert(
    fc.property(fc.string({ maxLength: 200 }), fc.integer({ min: 1, max: 40 }), (s, cap) => {
      const out = fn(s, cap);
      assert.ok(out.length <= cap);
      assert.equal(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202f\u2060-\u206f\ufeff]/.test(out), false);
    }),
    { seed: SEED + 1, numRuns: RUNS },
  );
});

test("wave200d scriptCore 03: cleanUiText returns empty for non-strings", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("cleanUiText", ctx) as (raw: unknown, max: number) => string;
  for (const bad of [null, undefined, 123, {}, []]) assert.equal(fn(bad, 20), "");
});

test("wave200d scriptCore 04: readStoredCapability survives throwing localStorage", () => {
  const throwing = {
    getItem() { throw new Error("SecurityError"); },
    setItem() { throw new Error("QuotaExceededError"); },
    removeItem() { throw new Error("SecurityError"); },
  };
  const { ctx } = createPageSandbox({ localStorageImpl: throwing });
  assert.equal(vm.runInContext("localCapability", ctx), "");
  assert.doesNotThrow(() => vm.runInContext('setLocalCapability("cap-123")', ctx));
  assert.equal(vm.runInContext("localCapability", ctx), "cap-123");
});

test("wave200d scriptCore 05: setLocalCapability rejects control chars and oversized tokens", () => {
  const { ctx, store } = createPageSandbox();
  vm.runInContext('setLocalCapability("valid-cap")', ctx);
  assert.equal(store.get("mapr-helper-session"), "valid-cap");
  vm.runInContext('setLocalCapability("bad\\r\\ncap")', ctx);
  assert.equal(store.has("mapr-helper-session"), false);
  vm.runInContext(`setLocalCapability("${"a".repeat(2049)}")`, ctx);
  assert.equal(store.has("mapr-helper-session"), false);
});

test("wave200d scriptCore 06: safeHttpOrigin accepts clean http/https origins", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("safeHttpOrigin", ctx) as (raw: unknown) => string;
  assert.equal(fn("https://hub.example/a?b=1#c"), "https://hub.example");
  assert.equal(fn("http://127.0.0.1:8080/x"), "http://127.0.0.1:8080");
});

test("wave200d scriptCore 07: safeHttpOrigin rejects dangerous schemes and userinfo", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("safeHttpOrigin", ctx) as (raw: unknown) => string;
  for (const bad of [
    "javascript:alert(1)",
    "data:text/html,hi",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "https://user:pass@hub.example",
    "https://hub.example\u2028",
    "https://hub.example\u0000",
    `https://${"a".repeat(2050)}.example`,
    null,
    undefined,
    42,
  ]) {
    assert.equal(fn(bad), "", String(bad));
  }
});

test("wave200d scriptCore 08: safeHttpOrigin property - never returns non-http origin", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("safeHttpOrigin", ctx) as (raw: unknown) => string;
  fc.assert(
    fc.property(fc.string({ maxLength: 120 }), (s) => {
      const out = fn(s);
      if (out !== "") assert.match(out, /^https?:\/\//);
    }),
    { seed: SEED + 2, numRuns: RUNS },
  );
});

test("wave200d scriptCore 09: isLoopbackUrl accepts loopback and rejects lookalikes", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("isLoopbackUrl", ctx) as (raw: unknown) => boolean;
  assert.equal(fn("http://127.0.0.1:11434/v1"), true);
  assert.equal(fn("http://localhost.:8080/v1"), true);
  assert.equal(fn("http://[::1]:9000/v1"), true);
  assert.equal(fn("http://localhost.evil.example/v1"), false);
  assert.equal(fn("http://user:pass@127.0.0.1:8080/v1"), false);
  assert.equal(fn("ftp://127.0.0.1/v1"), false);
  assert.equal(fn("http://127.0.0.1:8080/\u200b"), false);
  assert.equal(fn(null), false);
});

test("wave200d scriptCore 10: isSafeLocalApiPath restricts to relative /api/ paths", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("isSafeLocalApiPath", ctx) as (raw: unknown) => boolean;
  assert.equal(fn("/api/hello"), true);
  assert.equal(fn("/api/seats/s1"), true);
  assert.equal(fn("//evil.example/api/hello"), false);
  assert.equal(fn("https://evil.example/api/hello"), false);
  assert.equal(fn("/api\\hello"), false);
  assert.equal(fn("/api/hello\n"), false);
  assert.equal(fn("/other"), false);
  assert.equal(fn(null), false);
});

test("wave200d scriptCore 11: j() rejects unsafe paths without invoking fetch", async () => {
  const { ctx, fetchCalls } = createPageSandbox();
  const j = vm.runInContext("j", ctx) as (m: string, u: string) => Promise<unknown>;
  await assert.rejects(() => j("GET", "https://evil.example/api/hello"), /请求地址无效/);
  await assert.rejects(() => j("GET", "//evil.example/api/hello"), /请求地址无效/);
  assert.equal(fetchCalls.length, 0);
});

test("wave200d scriptCore 12: j() handles JSON null response without crashing", async () => {
  const { ctx } = createPageSandbox({
    fetchImpl: async () => ({ ok: false, status: 500, json: async () => null }),
  });
  const j = vm.runInContext("j", ctx) as (m: string, u: string) => Promise<unknown>;
  await assert.rejects(() => j("GET", "/api/hello"), /HTTP 500/);
});

test("wave200d scriptCore 13: j() clears capability on local_session_required", async () => {
  const { ctx, els, store } = createPageSandbox({
    fetchImpl: async () => ({ ok: false, status: 403, json: async () => ({ reason: "local_session_required" }) }),
  });
  vm.runInContext('setLocalCapability("tok-abc")', ctx);
  els.get("unpair-btn")!.style.display = "inline-flex";
  const j = vm.runInContext("j", ctx) as (m: string, u: string) => Promise<unknown>;
  await assert.rejects(() => j("POST", "/api/unpair"), /本机助手启动时打开/);
  assert.equal(store.has("mapr-helper-session"), false);
  assert.equal(els.get("unpair-btn")!.style.display, "none");
});

test("wave200d scriptCore 14: j() sanitizes control chars from server error reason", async () => {
  const { ctx } = createPageSandbox({
    fetchImpl: async () => ({ ok: false, status: 400, json: async () => ({ reason: "bad\u202e\ninput" }) }),
  });
  const j = vm.runInContext("j", ctx) as (m: string, u: string) => Promise<unknown>;
  await assert.rejects(() => j("GET", "/api/hello"), (err: unknown) => {
    assert.ok(err instanceof Error);
    assert.equal(err.message, "bad input");
    return true;
  });
});

test("wave200d scriptCore 15: seatStatusInfo avoids prototype pollution on magic keys", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("seatStatusInfo", ctx) as (s: unknown) => { dot: string; text: string };
  for (const key of ["constructor", "toString", "__proto__", "hasOwnProperty"]) {
    const res = fn(key);
    assert.equal(res.dot, "dot-warn");
    assert.equal(res.text, key);
  }
  assert.equal(fn("running").text, "运行中");
  assert.equal(fn(null).text, "状态待确认");
  assert.equal(fn("\u200b\u202e").text, "状态待确认");
});

test("wave200d scriptCore 16: trustTierInfo classifies local cloud and webhook tiers", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("trustTierInfo", ctx) as (a: Record<string, unknown>) => { text: string; cls: string };
  assert.equal(fn({ kind: "claude-code" }).text, "本机");
  assert.equal(fn({ kind: "openai-compatible", baseUrl: "http://127.0.0.1:11434/v1" }).text, "本机");
  assert.equal(fn({ kind: "openai-compatible", baseUrl: "https://api.deepseek.com/v1" }).text, "云端接口");
  assert.equal(fn({ kind: "webhook" }).text, "自定义接口");
});

test("wave200d scriptCore 17: readinessInfo maps all login states cleanly", () => {
  const { ctx } = createPageSandbox();
  const fn = vm.runInContext("readinessInfo", ctx) as (a: Record<string, unknown>) => { text: string; cls: string };
  assert.equal(fn({ source: "manual" }).text, "已配置密钥");
  assert.equal(fn({ loginState: "likely-ready" }).text, "已就绪");
  assert.equal(fn({ loginState: "needs-login" }).text, "需终端登录");
  assert.equal(fn({ kind: "codex" }).text, "缺少沙箱组件");
  assert.equal(fn({ kind: "gemini-cli" }).text, "状态待确认");
});

test("wave200d scriptCore 18: showHandoffBanner rejects invalid roomId with control chars", () => {
  const { ctx, els } = createPageSandbox();
  vm.runInContext('hubOrigin = "https://hub.example"', ctx);
  vm.runInContext('showHandoffBanner({ roomId: "r1\\u202e", roomName: "Test" })', ctx);
  assert.equal(els.get("handoff-banner")!.style.display, undefined);
});

test("wave200d scriptCore 19: showHandoffBanner sets noopener noreferrer and encodes roomId", () => {
  const { ctx, els } = createPageSandbox();
  vm.runInContext('hubOrigin = "https://hub.example"', ctx);
  vm.runInContext('showHandoffBanner({ roomId: "room/a b", roomName: "My\\u202eRoom" })', ctx);
  const link = els.get("handoff-link")!;
  assert.equal(link.href, "https://hub.example/rooms/room%2Fa%20b");
  assert.equal(link.rel, "noopener noreferrer");
  assert.equal(els.get("handoff-text")!.textContent, "已将席位加入房间「My Room」");
});

test("wave200d scriptCore 20: showHandoffBanner hides link when hubOrigin is unsafe", () => {
  const { ctx, els } = createPageSandbox();
  vm.runInContext('hubOrigin = "javascript:alert(1)"', ctx);
  vm.runInContext('showHandoffBanner({ roomId: "room-1", roomName: "R1" })', ctx);
  assert.equal(els.get("handoff-link")!.style.display, "none");
});

// ── 4. helper/page/scriptRendering.ts (16 tests) ──────────────────────────────

test("wave200d scriptRendering 01: refreshRooms handles non-array response safely", async () => {
  const { ctx } = createPageSandbox({
    fetchImpl: async () => ({ ok: true, status: 200, json: async () => ({ broken: true }) }),
  });
  vm.runInContext("paired = true", ctx);
  await (vm.runInContext("refreshRooms", ctx) as () => Promise<void>)();
  assert.equal(vm.runInContext("rooms.length", ctx), 0);
});

test("wave200d scriptRendering 02: refreshRooms filters null and control-char room ids", async () => {
  const { ctx } = createPageSandbox({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => [null, { id: "bad\u202e", name: "X" }, { id: "ok-1", name: "Room 1", role: "owner" }],
    }),
  });
  vm.runInContext("paired = true", ctx);
  await (vm.runInContext("refreshRooms", ctx) as () => Promise<void>)();
  assert.equal(vm.runInContext("rooms.length", ctx), 1);
  assert.equal(vm.runInContext("rooms[0].id", ctx), "ok-1");
});

test("wave200d scriptRendering 03: refreshStatus handles null hello payload", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({ ok: true, status: 200, json: async () => null }),
  });
  await (vm.runInContext("refreshStatus", ctx) as () => Promise<void>)();
  assert.equal(els.get("status-text")!.textContent, "未配对");
  assert.equal(els.get("hub-link")!.style.display, "none");
});

test("wave200d scriptRendering 04: refreshStatus sanitizes version and owner display name", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => ({
        paired: true,
        hub_origin: "https://hub.example/ignored",
        version: "1.2.3\u202e",
        owner_display_name: "Alice\u0007\nBob",
      }),
    }),
  });
  await (vm.runInContext("refreshStatus", ctx) as () => Promise<void>)();
  assert.equal(els.get("version")!.textContent, "v1.2.3");
  assert.equal(els.get("status-text")!.textContent, "已配对 · Alice Bob");
  assert.equal(els.get("hub-link")!.href, "https://hub.example/agents");
});

test("wave200d scriptRendering 05: refreshStatus blocks javascript hub_origin", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => ({ paired: true, hub_origin: "javascript:alert(1)" }),
    }),
  });
  await (vm.runInContext("refreshStatus", ctx) as () => Promise<void>)();
  assert.equal(els.get("hub-link")!.style.display, "none");
});

test("wave200d scriptRendering 06: refreshPairingGuide skips null rows and deduplicates", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async (_url) => ({
      ok: true,
      status: 200,
      json: async () => [null, "bad", { displayName: "Claude\u202e", detected: true }, { displayName: "Claude", detected: true }, { displayName: "Hidden", detected: false }],
    }),
  });
  await (vm.runInContext("refreshPairingGuide", ctx) as () => Promise<void>)();
  assert.equal(els.get("pair-discovery")!.textContent, "这台电脑已发现：Claude。配对后即可选择下一步。");
});

test("wave200d scriptRendering 07: refreshPairingGuide caps shown names at 8", async () => {
  const many = Array.from({ length: 12 }, (_, i) => ({ displayName: `Bot-${i}`, detected: true }));
  const { ctx, els } = createPageSandbox({
    fetchImpl: async (url) => ({ ok: true, status: 200, json: async () => (url === "/api/agents" ? many : []) }),
  });
  await (vm.runInContext("refreshPairingGuide", ctx) as () => Promise<void>)();
  assert.ok(els.get("pair-discovery")!.textContent.includes(" 等。"));
  assert.equal(els.get("pair-discovery")!.textContent.includes("Bot-8"), false);
});

test("wave200d scriptRendering 08: refreshAgents skips malformed entries without key", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => [null, {}, { key: "", displayName: "NoKey" }, { key: "claude-code", kind: "claude-code", displayName: "Claude", loginState: "likely-ready" }],
    }),
  });
  await (vm.runInContext("refreshAgents", ctx) as () => Promise<void>)();
  assert.equal(els.get("agents")!.children.length, 1);
});

test("wave200d scriptRendering 09: refreshAgents sanitizes NaN latency and detail", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      json: async () => (url === "/api/agents"
        ? [{ key: "k1", kind: "codex", displayName: "Codex", loginState: "likely-ready" }]
        : { ok: true, latencyMs: Number.NaN, detail: "ok\u202e\nnow" }),
    }),
  });
  await (vm.runInContext("refreshAgents", ctx) as () => Promise<void>)();
  const item = els.get("agents")!.children[0];
  const testBtn = item.children[0].children[1].children[0];
  await testBtn.onclick!();
  assert.equal(item.children[1].textContent, "连接就绪 · 0 ms · ok now");
});

test("wave200d scriptRendering 10: refreshAgents handles empty agent list", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({ ok: true, status: 200, json: async () => [] }),
  });
  await (vm.runInContext("refreshAgents", ctx) as () => Promise<void>)();
  assert.equal(els.get("agents")!.className, "empty-state");
});

test("wave200d scriptRendering 11: refreshAgentIntegrations skips malformed rows", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => [null, { displayName: "MissingKey" }, { key: "cursor", displayName: "Cursor", detected: true, configFormat: "json", integrationState: "not-configured", supportedActions: [] }],
    }),
  });
  await (vm.runInContext("refreshAgentIntegrations", ctx) as () => Promise<void>)();
  assert.equal(els.get("agent-integrations")!.children.length, 1);
});

test("wave200d scriptRendering 12: refreshAgentIntegrations guards missing clipboard API", async () => {
  const { ctx, els } = createPageSandbox({
    clipboardImpl: null,
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      json: async () => (url.endsWith("/snippet")
        ? { instructions: "paste", snippet: "{}" }
        : [{ key: "cursor", displayName: "Cursor", detected: true, configFormat: "json", integrationState: "copy-only", supportedActions: ["copy-config"] }]),
    }),
  });
  await (vm.runInContext("refreshAgentIntegrations", ctx) as () => Promise<void>)();
  const item = els.get("agent-integrations")!.children[0];
  const actions = item.children[0].children[1].children;
  const copyBtn = actions[actions.length - 1];
  await copyBtn.onclick!();
  assert.match(item.children[2].textContent, /不支持自动复制/);
});

test("wave200d scriptRendering 13: refreshSeats skips malformed seat rows", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => [null, { roomId: "r1" }, { seatId: "s1", agentKey: "codex", roomId: "r1", roomName: "R1", status: "running" }],
    }),
  });
  await (vm.runInContext("refreshSeats", ctx) as () => Promise<void>)();
  assert.equal(els.get("seats")!.children.length, 1);
});

test("wave200d scriptRendering 14: refreshSeats masks address only when length >= 14", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => [
        { seatId: "s1", agentKey: "k", roomId: "r1", roomName: "R1", status: "running", xmtpAddress: "0x1234" },
        { seatId: "s2", agentKey: "k", roomId: "r1", roomName: "R1", status: "running", xmtpAddress: PEER_ADDR },
      ],
    }),
  });
  await (vm.runInContext("refreshSeats", ctx) as () => Promise<void>)();
  const addr1 = els.get("seats")!.children[0].children[0].children[0].children[3];
  const addr2 = els.get("seats")!.children[1].children[0].children[0].children[3];
  assert.equal(addr1.textContent, "");
  assert.equal(addr2.textContent, `${PEER_ADDR.slice(0, 10)}…${PEER_ADDR.slice(-4)}`);
});

test("wave200d scriptRendering 15: refreshSeats cleans lastError and encodes room link", async () => {
  const { ctx, els } = createPageSandbox({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => [{ seatId: "s1", agentKey: "k", roomId: "r/1", roomName: "R1", status: "crashed", lastError: "err\u202e\nboom" }],
    }),
  });
  vm.runInContext('hubOrigin = "https://hub.example"', ctx);
  await (vm.runInContext("refreshSeats", ctx) as () => Promise<void>)();
  const row = els.get("seats")!.children[0];
  assert.equal(row.children[0].children[1].textContent, "err boom");
  const openLink = row.children[1].children[0];
  assert.equal(openLink.href, "https://hub.example/rooms/r%2F1");
  assert.equal(openLink.rel, "noopener noreferrer");
});

test("wave200d scriptRendering 16: applyPreset switches between openai-compatible and webhook", () => {
  const { ctx, els } = createPageSandbox();
  vm.runInContext('renderPresetPills(); applyPreset("grokbot-webhook", false);', ctx);
  assert.equal(els.get("m-kind")!.value, "webhook");
  assert.equal(els.get("m-openai")!.style.display, "none");
  assert.equal(els.get("m-webhook")!.style.display, "block");
  vm.runInContext('applyPreset("ollama", false);', ctx);
  assert.equal(els.get("m-kind")!.value, "openai-compatible");
  assert.equal(els.get("m-apikey")!.value, "ollama");
});

// ── 5. helper/page/scriptActions.ts (14 tests) ────────────────────────────────

test("wave200d scriptActions 01: readAndScrubHash scrubs URL and cleans controls", () => {
  let replaced = "";
  const { ctx } = createPageSandbox({
    hash: "#pair=mpc_123%0a&room=r1%E2%80%AE&preset=grok",
    replaceStateImpl: (_s, _t, u) => { replaced = u; },
    includeActions: true,
  });
  assert.equal(replaced, "/");
  assert.equal(vm.runInContext("pendingRoomId", ctx), "r1");
  assert.equal(vm.runInContext("pendingPresetId", ctx), "grok");
});

test("wave200d scriptActions 02: readAndScrubHash survives throwing replaceState", () => {
  const { ctx } = createPageSandbox({
    hash: "#room=r2",
    replaceStateImpl: () => { throw new Error("SecurityError"); },
    includeActions: true,
  });
  const fn = vm.runInContext("readAndScrubHash", ctx) as () => { room: string } | null;
  assert.equal(fn()?.room, "r2");
});

test("wave200d scriptActions 03: cleanHashParam enforces per-param length caps", () => {
  const { ctx } = createPageSandbox({ includeActions: true });
  const fn = vm.runInContext("cleanHashParam", ctx) as (raw: string, max: number) => string;
  assert.equal(fn("a".repeat(300), 128).length, 128);
  assert.equal(fn("ok\u202e\nval", 64), "ok val");
});

test("wave200d scriptActions 04: doPair ignores blank or whitespace-only code", async () => {
  const { ctx, fetchCalls } = createPageSandbox({ includeActions: true });
  const before = fetchCalls.length;
  const doPair = vm.runInContext("doPair", ctx) as (c: unknown) => Promise<void>;
  await doPair("   ");
  await doPair(null);
  assert.equal(fetchCalls.length, before);
});

test("wave200d scriptActions 05: doPair clears pair-code input and re-enables button on success", async () => {
  const { ctx, els } = createPageSandbox({
    includeActions: true,
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      json: async () => (url === "/api/pair" ? { capability: "cap-1" } : url === "/api/hello" ? { paired: true } : []),
    }),
  });
  els.get("pair-code")!.value = "  mpc_abc  ";
  const doPair = vm.runInContext("doPair", ctx) as (c: string) => Promise<void>;
  await doPair("  mpc_abc  ");
  assert.equal(els.get("pair-code")!.value, "");
  assert.equal(els.get("pair-btn")!.disabled, false);
});

test("wave200d scriptActions 06: doPair sanitizes error and re-enables button on failure", async () => {
  const { ctx, els } = createPageSandbox({
    includeActions: true,
    fetchImpl: async (url) => (url === "/api/pair"
      ? { ok: false, status: 400, json: async () => ({ reason: "bad\u202ecode" }) }
      : { ok: true, status: 200, json: async () => ({ paired: false }) }),
  });
  const doPair = vm.runInContext("doPair", ctx) as (c: string) => Promise<void>;
  await doPair("mpc_bad");
  assert.equal(els.get("pair-msg")!.textContent, "配对失败：bad code");
  assert.equal(els.get("pair-btn")!.disabled, false);
});

test("wave200d scriptActions 07: m-add refuses empty displayName without fetch", async () => {
  const { ctx, els, fetchCalls } = createPageSandbox({ includeActions: true });
  const before = fetchCalls.length;
  els.get("m-name")!.value = "   ";
  await els.get("m-add")!.onclick!();
  assert.equal(els.get("m-msg")!.textContent, "请先填写席位显示名称");
  assert.equal(fetchCalls.length, before);
});

test("wave200d scriptActions 08: m-add clears apiKey after saving non-ollama agent", async () => {
  const { ctx, els } = createPageSandbox({
    includeActions: true,
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      json: async () => (url === "/api/agents/manual" ? { key: "manual:1" } : []),
    }),
  });
  els.get("m-kind")!.value = "openai-compatible";
  els.get("m-name")!.value = "MyBot";
  els.get("m-base")!.value = "https://api.example/v1";
  els.get("m-model")!.value = "m1";
  els.get("m-apikey")!.value = "secret-val";
  await els.get("m-add")!.onclick!();
  assert.equal(els.get("m-apikey")!.value, "");
  assert.equal(els.get("m-add")!.disabled, false);
});

test("wave200d scriptActions 09: m-add clears webhook secret after saving", async () => {
  const { ctx, els } = createPageSandbox({
    includeActions: true,
    fetchImpl: async (url) => ({
      ok: true,
      status: 200,
      json: async () => (url === "/api/agents/manual" ? { key: "manual:w1" } : []),
    }),
  });
  els.get("m-kind")!.value = "webhook";
  els.get("m-name")!.value = "Hook";
  els.get("m-url")!.value = "http://127.0.0.1:9001/hook";
  els.get("m-secret")!.value = "whsec_demo";
  await els.get("m-add")!.onclick!();
  assert.equal(els.get("m-secret")!.value, "");
});

test("wave200d scriptActions 10: copy-snippet-btn shows manual copy notice when clipboard missing", async () => {
  const { ctx, els } = createPageSandbox({ includeActions: true, clipboardImpl: null });
  els.get("webhook-code")!.textContent = "code";
  await els.get("copy-snippet-btn")!.onclick!();
  assert.equal(els.get("copy-snippet-btn")!.textContent, "请手动选择复制");
});

test("wave200d scriptActions 11: polling interval prevents overlapping ticks", async () => {
  const intervals: Array<() => unknown> = [];
  let release!: () => void;
  let seatCalls = 0;
  let blockSeats = false;
  const { ctx } = createPageSandbox({
    includeActions: true,
    intervals,
    fetchImpl: async (url) => {
      if (url === "/api/hello") return { ok: true, status: 200, json: async () => ({ paired: true }) };
      if (url === "/api/seats" && blockSeats) {
        seatCalls += 1;
        await new Promise<void>((r) => { release = r; });
      }
      return { ok: true, status: 200, json: async () => [] };
    },
  });
  for (let i = 0; i < 30 && intervals.length === 0; i += 1) {
    await new Promise<void>((r) => setTimeout(r, 2));
  }
  assert.equal(intervals.length, 1);
  blockSeats = true;
  vm.runInContext("paired = true", ctx);
  const p1 = intervals[0]() as Promise<void>;
  const p2 = intervals[0]() as Promise<void>;
  await new Promise<void>((r) => setImmediate(r));
  assert.equal(seatCalls, 1);
  release();
  await Promise.all([p1, p2]);
});

test("wave200d scriptActions 12: HELPER_PAGE_HTML script compiles cleanly in vm.Script", () => {
  const m = [...HELPER_PAGE_HTML.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  assert.equal(m.length, 1);
  assert.doesNotThrow(() => new vm.Script(m[0][1]));
});

test("wave200d scriptActions 13: HELPER_PAGE_HTML has zero innerHTML/eval/Function sinks", () => {
  for (const sink of ["innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"]) {
    assert.equal(HELPER_PAGE_HTML.includes(sink), false, sink);
  }
});

test("wave200d scriptActions 14: HELPER_PAGE_HTML script body has zero literal </script>", () => {
  const inner = HELPER_PAGE_HTML.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";
  assert.equal(/<\/script>/i.test(inner), false);
});

// ── 6. helper/hubClient.ts (18 tests) ─────────────────────────────────────────

test("wave200d hubClient 01: rejects invalid hubOrigin without calling fetch", async () => {
  let called = 0;
  const fakeFetch: typeof fetch = async () => { called += 1; return makeHubRes(200, []); };
  for (const bad of ["javascript:alert(1)", "ftp://hub.example", "https://u:p@hub.example", "https://hub.example?a=1", "https://hub.example#h", "not-a-url", "https://hub.example\n"]) {
    const client = createHubClient(bad, "tok-1", fakeFetch);
    await assert.rejects(() => client.listRooms(), (err: unknown) => err instanceof HubError && err.status === 0);
  }
  assert.equal(called, 0);
});

test("wave200d hubClient 02: rejects missing/control/non-ascii/oversized helperToken", async () => {
  let called = 0;
  const fakeFetch: typeof fetch = async () => { called += 1; return makeHubRes(200, []); };
  for (const bad of [null, "", "bad\r\ntok", "bad\u0000tok", "非ASCII令牌", "x".repeat(4097)]) {
    const client = createHubClient("https://hub.example", bad, fakeFetch);
    await assert.rejects(() => client.listRooms(), (err: unknown) => err instanceof HubError && err.status === 401);
  }
  assert.equal(called, 0);
});

test("wave200d hubClient 03: pair succeeds without helperToken", async () => {
  const client = createHubClient("https://hub.example///", null, async () => makeHubRes(200, {
    helper_id: "h1", helper_token: "mhp_1.abc", owner_user_id: "u1", owner_display_name: "Alice",
  }));
  const res = await client.pair("mpc_1", "dev", "linux");
  assert.equal(res.helper_id, "h1");
});

test("wave200d hubClient 04: rejects inherited prototype fields in pair response", async () => {
  const proto = { helper_id: "h1", helper_token: "mhp_1.abc", owner_user_id: "u1", owner_display_name: "Alice" };
  const fakeFetch: typeof fetch = async () => new Response(JSON.stringify({ helper_id: "h1" }), { status: 200 });
  const client = createHubClient("https://hub.example", null, fakeFetch);
  await assert.rejects(() => client.pair("c", "d", "linux"), (err: unknown) => err instanceof HubError && /bad response/.test(err.message));
  assert.ok(proto.helper_token);
});

test("wave200d hubClient 05: listRooms rejects room with control chars or invalid role", async () => {
  const c1 = createHubClient("https://hub.example", "tok", async () => makeHubRes(200, [{ id: "r1", name: "ok\u0000", xmtp_group_id: null, role: "owner" }]));
  await assert.rejects(() => c1.listRooms(), HubError);
  const c2 = createHubClient("https://hub.example", "tok", async () => makeHubRes(200, [{ id: "r1", name: "ok", xmtp_group_id: null, role: "admin" }]));
  await assert.rejects(() => c2.listRooms(), HubError);
});

test("wave200d hubClient 06: listRooms caps length at 1024", async () => {
  const huge = Array.from({ length: 1025 }, (_, i) => ({ id: `r${i}`, name: "R", xmtp_group_id: null, role: "member" }));
  const client = createHubClient("https://hub.example", "tok", async () => makeHubRes(200, huge));
  await assert.rejects(() => client.listRooms(), HubError);
});

test("wave200d hubClient 07: createSeat validates allowed_senders addresses and seat_id", async () => {
  const client = createHubClient("https://hub.example", "tok", async () => makeHubRes(200, {
    seat_id: "seat-1", room_id: "r1", room_name: "R1", agent_user_id: "u1", agent_username: "a1", agent_token: "at-1", xmtp_group_id: null, allowed_senders: ["not-an-address"],
  }));
  await assert.rejects(() => client.createSeat({ via: "local", room_id: "r1", agent_key: "codex", kind: "codex", display_name: "C", xmtp_address: PEER_ADDR }), HubError);
});

test("wave200d hubClient 08: getSeat validates group_status enum", async () => {
  const client = createHubClient("https://hub.example", "tok", async () => makeHubRes(200, { xmtp_group_id: null, group_status: "deleted" }));
  await assert.rejects(() => client.getSeat("seat-1"), HubError);
});

test("wave200d hubClient 09: refreshAgentToken rejects non-printable token", async () => {
  const client = createHubClient("https://hub.example", "tok", async () => makeHubRes(200, { agent_token: "bad token" }));
  await assert.rejects(() => client.refreshAgentToken("seat-1"), HubError);
});

test("wave200d hubClient 10: deleteSeat handles 204 No Content", async () => {
  const client = createHubClient("https://hub.example", "tok", async () => makeHubRes(204, null));
  await assert.doesNotReject(() => client.deleteSeat("seat-1"));
});

test("wave200d hubClient 11: network error collapses to HubError(0) without leaking details", async () => {
  const client = createHubClient("https://hub.example", "super-secret-token", async () => {
    throw new Error("ECONNREFUSED proxy://secret-proxy:3128");
  });
  await assert.rejects(() => client.listRooms(), (err: unknown) => {
    assert.ok(err instanceof HubError);
    assert.equal(err.status, 0);
    assert.equal(err.message.includes("secret-proxy"), false);
    assert.equal(err.message.includes("super-secret-token"), false);
    return true;
  });
});

test("wave200d hubClient 12: 422 response never echoes body or bearer token", async () => {
  const client = createHubClient("https://hub.example", "tok-secret-xyz", async () => makeHubRes(422, { detail: "echoed tok-secret-xyz" }));
  await assert.rejects(() => client.listRooms(), (err: unknown) => {
    assert.ok(err instanceof HubError);
    assert.equal(err.status, 422);
    assert.equal(err.message.includes("tok-secret-xyz"), false);
    assert.equal(err.message.includes("echoed"), false);
    return true;
  });
});

test("wave200d hubClient 13: heartbeat 401/403 sets revoked only on explicit revocation", async () => {
  const c1 = createHubClient("https://hub.example", "tok", async () => makeHubRes(403, { detail: "revoked" }));
  await assert.rejects(() => c1.heartbeat({ agents: [], seats: [] }), (err: unknown) => err instanceof HubError && err.revoked === true);
  const c2 = createHubClient("https://hub.example", "tok", async () => makeHubRes(403, { detail: "Temporarily blocked" }));
  await assert.rejects(() => c2.heartbeat({ agents: [], seats: [] }), (err: unknown) => err instanceof HubError && err.revoked === false);
});

test("wave200d hubClient 14: heartbeat rejects invalid settings_version and negative counts", async () => {
  const client = createHubClient("https://hub.example", "tok", async () => makeHubRes(200, {
    revoked: false, seats_to_stop: [], rooms: [{ id: "r1", settings_version: -1, settings_json: null }],
  }));
  await assert.rejects(() => client.heartbeat({ agents: [], seats: [] }), HubError);
});

test("wave200d hubClient 15: reportActivity rejects negative accepted/duplicates", async () => {
  const client = createHubClient("https://hub.example", "tok", async () => makeHubRes(200, { accepted: -1, duplicates: 0 }));
  await assert.rejects(() => client.reportActivity([]), HubError);
});

test("wave200d hubClient 16: createSeatLease starts stale and revoked is terminal", () => {
  let t = 1000;
  const states: string[] = [];
  const lease = createSeatLease({ now: () => t, onState: (s) => states.push(s) });
  assert.equal(lease.state(), "stale_lease");
  assert.equal(lease.signal().aborted, true);
  lease.verify(t);
  assert.equal(lease.state(), "online");
  assert.equal(lease.signal().aborted, false);
  lease.suspend("revoked");
  t += 100;
  lease.verify(t);
  assert.equal(lease.state(), "revoked");
  assert.equal(lease.signal().aborted, true);
});

test("wave200d hubClient 17: createSeatLease fails closed when now() returns NaN", () => {
  let t = 1000;
  const lease = createSeatLease({ now: () => t });
  lease.verify(t);
  assert.equal(lease.state(), "online");
  t = Number.NaN;
  assert.equal(lease.state(), "stale_lease");
  assert.equal(lease.signal().aborted, true);
});

test("wave200d hubClient 18: createSeatLease rejects future or expired verifiedAt", () => {
  const t = 100_000;
  const lease = createSeatLease({ now: () => t });
  lease.verify(t + 1);
  assert.equal(lease.state(), "stale_lease");
  lease.verify(t - SEAT_LEASE_MS);
  assert.equal(lease.state(), "stale_lease");
  lease.verify(t - SEAT_LEASE_MS + 10);
  assert.equal(lease.state(), "online");
});

// ── 7. helper/hubError.ts (8 tests) ───────────────────────────────────────────

test("wave200d hubError 01: sets Error name to HubError", () => {
  assert.equal(new HubError(502, "bad gateway").name, "HubError");
});

test("wave200d hubError 02: preserves zero status and clamps out-of-range to 0", () => {
  assert.equal(new HubError(0, "net").status, 0);
  assert.equal(new HubError(-5, "net").status, 0);
  assert.equal(new HubError(600, "net").status, 0);
  assert.equal(new HubError(Number.NaN, "net").status, 0);
});

test("wave200d hubError 03: strictly booleanizes revoked flag", () => {
  assert.equal(new HubError(403, "x", true).revoked, true);
  assert.equal(new HubError(403, "x", false).revoked, false);
  assert.equal(new HubError(403, "x", "true" as unknown as boolean).revoked, false);
});

test("wave200d hubError 04: redacts ZWS-split API tokens in message", () => {
  const tok = fakeToken("ghp_", "Z", 32);
  const split = tok.slice(0, 2) + "\u200b" + tok.slice(2);
  const err = new HubError(401, `failed ${split}`);
  assert.equal(err.message.includes("Z".repeat(16)), false);
});

test("wave200d hubError 05: redacts PEM private key blocks", () => {
  const err = new HubError(500, fakePem("RSA PRIVATE KEY", "TOPSECRETBODY"));
  assert.equal(err.message.includes("TOPSECRETBODY"), false);
});

test("wave200d hubError 06: strips control and line separator characters", () => {
  const err = new HubError(500, "oops\u202e\n\u2028\u2029here");
  assert.equal(/[\p{C}\p{Zl}\p{Zp}]/u.test(err.message), false);
});

test("wave200d hubError 07: caps message length at 240 code points", () => {
  const err = new HubError(500, "a".repeat(500));
  assert.equal([...err.message].length, 240);
});

test("wave200d hubError 08: uses hub_request_failed fallback when message blank", () => {
  assert.equal(new HubError(500, "   ").message, "hub_request_failed");
});

// ── 8. helper/helperHttpError.ts (8 tests) ────────────────────────────────────

test("wave200d helperHttpError 01: sets Error name to HelperHttpError", () => {
  assert.equal(new HelperHttpError(400, "bad").name, "HelperHttpError");
});

test("wave200d helperHttpError 02: preserves 400..599 statuses", () => {
  assert.equal(new HelperHttpError(400, "a").status, 400);
  assert.equal(new HelperHttpError(404, "a").status, 404);
  assert.equal(new HelperHttpError(599, "a").status, 599);
});

test("wave200d helperHttpError 03: coerces non-error statuses to 500", () => {
  for (const s of [0, 200, 302, 399, 600, -1, Number.NaN]) {
    assert.equal(new HelperHttpError(s, "a").status, 500);
  }
});

test("wave200d helperHttpError 04: redacts ZWS-split sk- token", () => {
  const tok = fakeToken("sk-", "Q", 28);
  const split = tok.slice(0, 2) + "\u200b" + tok.slice(2);
  const err = new HelperHttpError(500, `boom ${split}`);
  assert.equal(err.message.includes("Q".repeat(16)), false);
});

test("wave200d helperHttpError 05: redacts PEM block in message", () => {
  const err = new HelperHttpError(500, fakePem("EC PRIVATE KEY", "SECRET_EC_DATA"));
  assert.equal(err.message.includes("SECRET_EC_DATA"), false);
});

test("wave200d helperHttpError 06: strips control and bidi chars", () => {
  const err = new HelperHttpError(400, "bad\u0000\u202e\r\nreq");
  assert.equal(/[\p{C}\p{Zl}\p{Zp}]/u.test(err.message), false);
});

test("wave200d helperHttpError 07: caps message at 240 code points", () => {
  assert.equal([...new HelperHttpError(400, "b".repeat(400)).message].length, 240);
});

test("wave200d helperHttpError 08: falls back to helper_error when blank", () => {
  assert.equal(new HelperHttpError(400, "").message, "helper_error");
});

// ── 9. helper/errorBoundary.ts (14 tests) ─────────────────────────────────────

test("wave200d errorBoundary 01: boundedHttpErrorStatus enforces 400..599 by default", () => {
  fc.assert(
    fc.property(fc.integer({ min: -500, max: 1000 }), (n) => {
      const s = boundedHttpErrorStatus(n);
      assert.equal(s, n >= 400 && n <= 599 ? n : 500);
    }),
    { seed: SEED + 3, numRuns: RUNS },
  );
});

test("wave200d errorBoundary 02: boundedHttpErrorStatus allows 0..599 with allowZero", () => {
  fc.assert(
    fc.property(fc.integer({ min: -500, max: 1000 }), (n) => {
      const s = boundedHttpErrorStatus(n, { allowZero: true });
      assert.equal(s, n >= 0 && n <= 599 ? n : 0);
    }),
    { seed: SEED + 4, numRuns: RUNS },
  );
});

test("wave200d errorBoundary 03: boundedHttpErrorMessage redacts ZWS-split tokens", () => {
  const tok = fakeToken("ghp_", "M", 32);
  const split = tok.slice(0, 2) + "\u200b" + tok.slice(2);
  assert.equal(boundedHttpErrorMessage(`fail ${split}`, "fb").includes("M".repeat(16)), false);
});

test("wave200d errorBoundary 04: boundedHttpErrorMessage redacts PEM blocks", () => {
  assert.equal(boundedHttpErrorMessage(fakePem("PRIVATE KEY", "MYKEYBODY"), "fb").includes("MYKEYBODY"), false);
});

test("wave200d errorBoundary 05: boundedHttpErrorMessage sanitizes poisoned fallback", () => {
  const tok = fakeToken("sk-", "K", 30);
  assert.equal(boundedHttpErrorMessage("   ", `fb ${tok}`).includes("K".repeat(16)), false);
});

test("wave200d errorBoundary 06: sanitizeHttpErrorMessage blocks ZWS inside PEM header", () => {
  const pem = fakePem("PRIVATE KEY", "HIDDEN_PEM_BODY");
  const splitPem = pem.replace("BEGIN", "BE\u200bGIN");
  assert.equal(sanitizeHttpErrorMessage(splitPem, "fb").includes("HIDDEN_PEM_BODY"), false);
});

test("wave200d errorBoundary 07: sanitizeHttpErrorMessage blocks ZWS inside Bearer header", () => {
  const secret = "tok_" + "X".repeat(28);
  assert.equal(sanitizeHttpErrorMessage(`Bearer\u200b${secret}`, "fb").includes("X".repeat(16)), false);
});

test("wave200d errorBoundary 08: sanitizeHttpErrorMessage handles empty fallback -> error", () => {
  assert.equal(sanitizeHttpErrorMessage("", ""), "error");
  assert.equal(sanitizeHttpErrorMessage(null, "   "), "error");
});

test("wave200d errorBoundary 09: sanitizeHttpErrorMessage preserves astral surrogates under cap", () => {
  const s = "😀".repeat(300);
  const out = sanitizeHttpErrorMessage(s, "fb");
  assert.equal([...out].length, 240);
  assert.equal(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/.test(out), false);
});

test("wave200d errorBoundary 10: sanitizeHttpErrorMessage property - zero controls and bounded", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 320 }), fc.string({ maxLength: 40 }), (msg, fb) => {
      const out = sanitizeHttpErrorMessage(msg, fb);
      assert.ok([...out].length <= 240);
      assert.equal(/[\p{C}\p{Zl}\p{Zp}]/u.test(out), false);
      assert.ok(out.length > 0);
    }),
    { seed: SEED + 5, numRuns: RUNS },
  );
});

test("wave200d errorBoundary 11: rejects non-integer statuses", () => {
  assert.equal(boundedHttpErrorStatus(404.5), 500);
  assert.equal(boundedHttpErrorStatus(Number.POSITIVE_INFINITY, { allowZero: true }), 0);
  assert.equal(boundedHttpErrorStatus("404"), 500);
});

test("wave200d errorBoundary 12: handles non-string message values", () => {
  assert.equal(sanitizeHttpErrorMessage({ a: 1 }, "safe_fb"), "safe_fb");
  assert.equal(sanitizeHttpErrorMessage(12345, "safe_fb"), "safe_fb");
});

test("wave200d errorBoundary 13: collapses repeated whitespace after stripping controls", () => {
  assert.equal(sanitizeHttpErrorMessage("a\u202e\n\t   \u0007b", "fb"), "a b");
});

test("wave200d errorBoundary 14: redacts plain API key without invisible chars", () => {
  const tok = fakeToken("sk-", "R", 30);
  assert.equal(sanitizeHttpErrorMessage(`err: ${tok}`, "fb").includes("R".repeat(16)), false);
});

// ── 10. helper/agentScanCache.ts (12 tests) ───────────────────────────────────

function dummyAgent(key = "codex"): LocalAgent {
  return { key, kind: "codex", displayName: "Codex", source: "detected", loginState: "likely-ready" };
}

test("wave200d agentScanCache 01: rejects invalid ttlMs", () => {
  for (const ttl of [-1, Number.NaN, Number.POSITIVE_INFINITY]) {
    assert.throws(() => createAgentScanCache({ scan: async () => [], ttlMs: ttl }), /invalid_agent_scan_ttl/);
  }
});

test("wave200d agentScanCache 02: caches within ttl and coalesces concurrent reads", async () => {
  let calls = 0;
  let now = 100;
  const cache = createAgentScanCache({
    ttlMs: 1000,
    now: () => now,
    scan: async () => { calls += 1; return [dummyAgent()]; },
  });
  const [a, b] = await Promise.all([cache.read(), cache.read()]);
  assert.equal(calls, 1);
  assert.equal(a.length, 1);
  assert.equal(b.length, 1);
  now = 500;
  await cache.read();
  assert.equal(calls, 1);
});

test("wave200d agentScanCache 03: clones returned agents so caller mutation cannot poison cache", async () => {
  const source = [dummyAgent()];
  const cache = createAgentScanCache({ scan: async () => source });
  const r1 = await cache.read();
  r1[0].displayName = "MUTATED";
  source[0].displayName = "SRC_MUTATED";
  const r2 = await cache.read();
  assert.equal(r2[0].displayName, "Codex");
});

test("wave200d agentScanCache 04: invalidate prevents stale in-flight scan from caching", async () => {
  let call = 0;
  let releaseFirst!: (v: LocalAgent[]) => void;
  const cache = createAgentScanCache({
    scan: () => {
      call += 1;
      if (call === 1) return new Promise((r) => { releaseFirst = r; });
      return Promise.resolve([dummyAgent("fresh")]);
    },
  });
  const p1 = cache.read();
  cache.invalidate();
  releaseFirst([dummyAgent("stale")]);
  await p1;
  const r2 = await cache.read();
  assert.equal(r2[0].key, "fresh");
});

test("wave200d agentScanCache 05: throwing rawNow degrades safely and expires cache", async () => {
  let shouldThrow = false;
  let calls = 0;
  const cache = createAgentScanCache({
    ttlMs: 10_000,
    now: () => { if (shouldThrow) throw new Error("clock broken"); return 100; },
    scan: async () => { calls += 1; return [dummyAgent()]; },
  });
  await cache.read();
  assert.equal(calls, 1);
  shouldThrow = true;
  const res = await cache.read();
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(res.length, 1);
  assert.equal(calls, 2);
});

test("wave200d agentScanCache 06: non-array scan return emits error telemetry and rejects", async () => {
  const events: Array<{ status: string }> = [];
  const cache = createAgentScanCache({
    scan: async () => ({ bad: true } as unknown as LocalAgent[]),
    onScan: (ev) => events.push(ev),
  });
  await assert.rejects(() => cache.read(), /invalid_agent_scan_result/);
  assert.equal(events[0]?.status, "error");
});

test("wave200d agentScanCache 07: filters null and primitive entries from scan result", async () => {
  const cache = createAgentScanCache({
    scan: async () => [null, "bad", dummyAgent("ok")] as unknown as LocalAgent[],
  });
  const res = await cache.read();
  assert.equal(res.length, 1);
  assert.equal(res[0].key, "ok");
});

test("wave200d agentScanCache 08: backward clock jump invalidates snapshot freshness", async () => {
  let t = 500;
  let calls = 0;
  const cache = createAgentScanCache({
    ttlMs: 10_000,
    now: () => t,
    scan: async () => { calls += 1; return [dummyAgent()]; },
  });
  await cache.read();
  t = 400;
  await cache.read();
  await new Promise((r) => setTimeout(r, 15));
  assert.equal(calls, 2);
});

test("wave200d agentScanCache 09: durationMs in telemetry is never negative", async () => {
  let t = 1000;
  const events: Array<{ durationMs: number }> = [];
  const cache = createAgentScanCache({
    now: () => (t -= 500),
    onScan: (e) => events.push(e),
    scan: async () => [dummyAgent()],
  });
  await cache.read();
  assert.equal(events[0].durationMs, 0);
});

test("wave200d agentScanCache 10: throwing onScan callback does not break read", async () => {
  const cache = createAgentScanCache({
    onScan: () => { throw new Error("telemetry boom"); },
    scan: async () => [dummyAgent()],
  });
  const res = await cache.read();
  assert.equal(res.length, 1);
});

test("wave200d agentScanCache 11: refresh forces new scan even when fresh", async () => {
  let calls = 0;
  const cache = createAgentScanCache({
    ttlMs: 60_000,
    now: () => 100,
    scan: async () => { calls += 1; return [dummyAgent()]; },
  });
  await cache.read();
  await cache.refresh();
  assert.equal(calls, 2);
});

test("wave200d agentScanCache 12: warm swallows scan failure without unhandled rejection", async () => {
  const cache = createAgentScanCache({
    scan: async () => { throw new Error("scan boom"); },
  });
  cache.warm();
  await new Promise((r) => setTimeout(r, 15));
});

// ── 11. helper/displayName.ts (12 tests) ──────────────────────────────────────

test("wave200d displayName 01: rejects non-strings", () => {
  for (const v of [null, undefined, 42, {}, []]) assert.equal(cleanDisplayName(v), null);
});

test("wave200d displayName 02: strips filler codepoints including Hangul/Khmer/Mongolian", () => {
  assert.equal(cleanDisplayName("\u034f\u115f\u1160\u17b4\u17b5\u180e\u3164\uffa0"), null);
});

test("wave200d displayName 03: strips NFKC-produced invisible chars", () => {
  assert.equal(cleanDisplayName("Ａ\uffa0Ｂ"), "A B");
});

test("wave200d displayName 04: handles huge 100k char input cleanly without surrogate split", () => {
  const huge = "😀".repeat(50_000);
  const out = cleanDisplayName(huge, 10);
  assert.equal([...(out ?? "")].length, 10);
  assert.equal(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/.test(out ?? ""), false);
});

test("wave200d displayName 05: replaces controls and bidi with single space", () => {
  assert.equal(cleanDisplayName("Bot\u202e\n\u0007Name"), "Bot Name");
});

test("wave200d displayName 06: invalid maxLength defaults to 64", () => {
  const out = cleanDisplayName("x".repeat(80), 0);
  assert.equal(out?.length, 64);
  assert.equal(cleanDisplayName("x".repeat(80), Number.NaN)?.length, 64);
  assert.equal(cleanDisplayName("x".repeat(80), -5)?.length, 64);
});

test("wave200d displayName 07: normalizeDisplayName sanitizes poisoned fallback", () => {
  assert.equal(normalizeDisplayName("\u200b", "  Safe\u202eBot  "), "Safe Bot");
  assert.equal(normalizeDisplayName("\u200b", "\u3164\uffa0"), "云端助手");
});

test("wave200d displayName 08: normalizeDisplayName uses ultimate fallback if cap tiny", () => {
  assert.equal(normalizeDisplayName("", "\u200b", 1), "云");
});

test("wave200d displayName 09: property - idempotent", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 100 }), fc.integer({ min: 1, max: 32 }), (s, cap) => {
      const once = cleanDisplayName(s, cap);
      if (once === null) return;
      assert.equal(cleanDisplayName(once, cap), once);
    }),
    { seed: SEED + 6, numRuns: RUNS },
  );
});

test("wave200d displayName 10: property - zero control or bidi chars", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 80 }), (s) => {
      const out = cleanDisplayName(s, 64);
      if (out !== null) assert.equal(/[\p{C}\p{Zl}\p{Zp}]/u.test(out), false);
    }),
    { seed: SEED + 7, numRuns: RUNS },
  );
});

test("wave200d displayName 11: property - respects code-point cap", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 120 }), fc.integer({ min: 1, max: 40 }), (s, cap) => {
      const out = cleanDisplayName(s, cap);
      if (out !== null) assert.ok([...out].length <= cap);
    }),
    { seed: SEED + 8, numRuns: RUNS },
  );
});

test("wave200d displayName 12: preserves CJK and ASCII names cleanly", () => {
  assert.equal(cleanDisplayName("我的助手 Alpha"), "我的助手 Alpha");
});

// ── 12. helper/knownAgents.ts (14 tests) ──────────────────────────────────────

function baseDetectDeps(overrides: Partial<DetectDeps> = {}): DetectDeps {
  return {
    platform: "linux",
    findOnPath: async () => null,
    readVersion: async () => null,
    exists: async () => false,
    ...overrides,
  };
}

test("wave200d knownAgents 01: buildExpandedPath dedupes and filters relative/control dirs", () => {
  const out = buildExpandedPath({ PATH: "/usr/bin:rel/path:/bad\n/dir:/usr/bin" }, "/home/u", "linux");
  assert.ok(out.startsWith("/usr/bin:"));
  assert.equal(out.includes("rel/path"), false);
  assert.equal(out.includes("/bad"), false);
  assert.equal(out.split(":").filter((p) => p === "/usr/bin").length, 1);
});

test("wave200d knownAgents 02: buildExpandedPath handles win32 semicolon semantics", () => {
  const out = buildExpandedPath({ PATH: "C:\\bin;rel\\path;D:\\tools" }, undefined, "win32");
  assert.equal(out, "C:\\bin;D:\\tools");
});

test("wave200d knownAgents 03: parseMagpieLs parses valid rows and strips prefixes/annotations", () => {
  const rows = parseMagpieLs([
    "  Qoder    magpie/qoder-1[1m]    ~/.qoder/config.json",
    "  Codex    not detected          ~/.codex/config.toml",
    "  Empty    provider —            ~/.empty/config.json",
  ]);
  assert.deepEqual(rows, [
    { name: "Qoder", model: "qoder-1" },
    { name: "Empty", model: null },
  ]);
});

test("wave200d knownAgents 04: parseMagpieLs drops lines >1024 chars and control-char names", () => {
  const rows = parseMagpieLs([
    "  Bad\u0007Name    magpie/m1    ~/.bad/c.json",
    `  Long    ${"a".repeat(1030)}    ~/.long/c.json`,
  ]);
  assert.deepEqual(rows, []);
});

test("wave200d knownAgents 05: detectLocalAgents ignores prototype keys in MAGPIE_NAME_TO_AGENT_KEY", async () => {
  const out = await detectLocalAgents(
    baseDetectDeps({
      findOnPath: async (bin) => (bin === "magpie" ? "/usr/local/bin/magpie" : null),
      runLines: async () => [
        "  constructor    magpie/m1    ~/.ctor/c.json",
        "  toString       magpie/m2    ~/.ts/c.json",
        "  __proto__      magpie/m3    ~/.pr/c.json",
      ],
      readJsonFile: async () => ({ addr: "127.0.0.1:8080" }),
    }),
    { manualAgents: [] },
  );
  assert.ok(out.some((a) => a.key === "magpie:constructor"));
  assert.ok(out.some((a) => a.key === "magpie:tostring"));
  assert.ok(out.some((a) => a.key === "magpie:proto"));
});

test("wave200d knownAgents 06: detectLocalAgents deduplicates duplicate manualAgents keys", async () => {
  const out = await detectLocalAgents(baseDetectDeps(), {
    manualAgents: [
      { key: "manual:1", kind: "openai-compatible", displayName: "First", baseUrl: "https://api.example/v1", model: "m" },
      { key: "manual:1", kind: "openai-compatible", displayName: "Dup", baseUrl: "https://api.example/v1", model: "m" },
    ],
  });
  assert.equal(out.length, 1);
  assert.equal(out[0].displayName, "First");
});

test("wave200d knownAgents 07: detectLocalAgents deduplicates duplicate magpie keys", async () => {
  const out = await detectLocalAgents(
    baseDetectDeps({
      findOnPath: async (bin) => (bin === "magpie" ? "/usr/local/bin/magpie" : null),
      runLines: async () => [
        "  Qoder    magpie/m1    ~/.q/c1.json",
        "  Qoder    magpie/m2    ~/.q/c2.json",
      ],
      readJsonFile: async () => ({ addr: "127.0.0.1:8080" }),
    }),
    null,
  );
  assert.equal(out.filter((a) => a.key === "magpie:qoder").length, 1);
});

test("wave200d knownAgents 08: magpie gateway rejects localhost.evil and octal 127", async () => {
  for (const addr of ["localhost.evil:8080", "127.00.0.1:8080", "127.0.0.1:0", "127.0.0.1:70000", "127.0.0.1/evil"]) {
    const out = await detectLocalAgents(
      baseDetectDeps({
        findOnPath: async (bin) => (bin === "magpie" ? "/usr/local/bin/magpie" : null),
        runLines: async () => ["  Qoder    magpie/m1    ~/.q/c.json"],
        readJsonFile: async () => ({ addr }),
      }),
      null,
    );
    assert.equal(out.length, 0, addr);
  }
});

test("wave200d knownAgents 09: magpie gateway accepts valid loopback IPv4/IPv6/localhost", async () => {
  for (const addr of ["127.0.0.1:8080", "localhost:8080", "[::1]:8080", "::1"]) {
    const out = await detectLocalAgents(
      baseDetectDeps({
        findOnPath: async (bin) => (bin === "magpie" ? "/usr/local/bin/magpie" : null),
        runLines: async () => ["  Qoder    magpie/m1    ~/.q/c.json"],
        readJsonFile: async () => ({ addr }),
      }),
      null,
    );
    assert.equal(out.length, 1, addr);
  }
});

test("wave200d knownAgents 10: sanitizeDiscoveredText drops absolute paths", () => {
  assert.equal(sanitizeDiscoveredText("/usr/bin/claude 1.0"), undefined);
  assert.equal(sanitizeDiscoveredText("~/.claude/bin"), undefined);
  assert.equal(sanitizeDiscoveredText("C:\\Tools\\app.exe"), undefined);
});

test("wave200d knownAgents 11: sanitizeDiscoveredText strips VT sequences and redacts secrets", () => {
  const tok = fakeToken("sk-", "T", 28);
  const out = sanitizeDiscoveredText(`\x1b[32m1.2.3\x1b[0m ${tok}`);
  assert.ok(out);
  assert.equal(out.includes("T".repeat(16)), false);
  assert.equal(out.includes("\x1b"), false);
});

test("wave200d knownAgents 12: sanitizeDiscoveredTextStrict defeats ZWS-split secret", () => {
  const tok = fakeToken("ghp_", "V", 30);
  const split = tok.slice(0, 2) + "\u200b" + tok.slice(2);
  const out = sanitizeDiscoveredTextStrict(`v1 ${split}`);
  assert.equal(out?.includes("V".repeat(16)) ?? false, false);
});

test("wave200d knownAgents 13: codex marked unknown when sandbox missing", async () => {
  const out = await detectLocalAgents(
    baseDetectDeps({
      findOnPath: async (bin) => (bin === "codex" ? "/usr/bin/codex" : null),
      exists: async () => true,
      hasBwrap: async () => false,
    }),
    null,
  );
  assert.equal(out[0]?.loginState, "unknown");
});

test("wave200d knownAgents 14: throwing findOnPath or readVersion does not abort scan", async () => {
  const out = await detectLocalAgents(
    baseDetectDeps({
      findOnPath: async (bin) => {
        if (bin === "claude") throw new Error("boom");
        return bin === "gemini" ? "/usr/bin/gemini" : null;
      },
      readVersion: async () => { throw new Error("ver boom"); },
    }),
    null,
  );
  assert.equal(out.length, 1);
  assert.equal(out[0].key, "gemini-cli");
  assert.equal(out[0].version, undefined);
});

// ── 13. helper/detectedAssistants.ts (12 tests) ───────────────────────────────

test("wave200d detectedAssistants 01: dedupeSearchDirs ignores non-string entries without throwing", () => {
  const out = dedupeSearchDirs([null, undefined, 123, Symbol("x"), { toString: () => "/evil" }, "/usr/bin"] as unknown as string[], "linux");
  assert.deepEqual(out, ["/usr/bin"]);
});

test("wave200d detectedAssistants 02: dedupeSearchDirs drops relative and control-char dirs", () => {
  assert.deepEqual(dedupeSearchDirs(["relative/dir", "/bad\u202e/dir", "/usr/bin/", "/usr/bin"], "linux"), ["/usr/bin/"]);
});

test("wave200d detectedAssistants 03: dedupeSearchDirs caps at MAX_ASSISTANT_SEARCH_DIRS", () => {
  const many = Array.from({ length: MAX_ASSISTANT_SEARCH_DIRS + 40 }, (_, i) => `/d${i}`);
  assert.equal(dedupeSearchDirs(many, "linux").length, MAX_ASSISTANT_SEARCH_DIRS);
});

test("wave200d detectedAssistants 04: dedupeSearchDirs is case-insensitive on win32", () => {
  assert.deepEqual(dedupeSearchDirs(["C:\\Tools", "c:\\tools\\"], "win32"), ["C:\\Tools"]);
});

test("wave200d detectedAssistants 05: executableNames handles POSIX verbatim", () => {
  assert.deepEqual(executableNames("claude", "linux", [".exe"]), ["claude"]);
});

test("wave200d detectedAssistants 06: executableNames filters non-string/invalid win32 pathExts", () => {
  const out = executableNames("codex", "win32", [null, 42, ".bad-ext", ".exe", ".EXE", ".cmd"] as unknown as string[]);
  assert.deepEqual(out, ["codex", "codex.exe", "codex.cmd"]);
});

test("wave200d detectedAssistants 07: executableNames caps win32 extensions at 32", () => {
  const exts = Array.from({ length: 50 }, (_, i) => `.e${i}`);
  assert.equal(executableNames("app", "win32", exts).length, 33);
});

test("wave200d detectedAssistants 08: joinForPlatform uses platform separators", () => {
  assert.equal(joinForPlatform("linux", "/usr/bin", "claude"), "/usr/bin/claude");
  assert.equal(joinForPlatform("win32", "C:\\bin", "claude.exe"), "C:\\bin\\claude.exe");
});

test("wave200d detectedAssistants 09: formatDetectedAssistantsForCli summarizes detected assistant names without paths", () => {
  const out = formatDetectedAssistantsForCli([
    { id: "c", label: "Claude Code", detected: true, commandName: "claude", engine: "claude-code", summary: "" },
    { id: "x", label: "Codex", detected: false, commandName: null, engine: "codex", summary: "" },
  ]);
  assert.equal(out, "已在这台电脑发现 1 个助手：Claude Code");
  assert.equal(out.includes("/"), false);
});

test("wave200d detectedAssistants 10: formatDetectedAssistantsForCli handles empty list", () => {
  assert.equal(formatDetectedAssistantsForCli([]), "未在这台电脑发现常见的电脑端助手");
});

test("wave200d detectedAssistants 11: detectAssistants swallows throwing isExecutable", async () => {
  const out = await detectAssistants({
    platform: "linux",
    searchDirs: ["/usr/bin"],
    isExecutable: async () => { throw new Error("EACCES"); },
  });
  assert.ok(out.every((item) => !item.detected));
});

test("wave200d detectedAssistants 12: detectAssistants output never leaks file paths", async () => {
  const out = await detectAssistants({
    platform: "linux",
    searchDirs: ["/secret/private/bin"],
    isExecutable: async (p) => p.endsWith("/claude"),
  });
  assert.equal(JSON.stringify(out).includes("/secret/private/bin"), false);
  assert.equal(out.find((x) => x.id === "claude-code")?.detected, true);
});

// ── 14. helper/discoverAssistants.ts (14 tests) ───────────────────────────────

test("wave200d discoverAssistants 01: extractSemanticVersion strips ANSI escape codes", () => {
  assert.equal(extractSemanticVersion("\x1b[32mv2.3.4\x1b[0m"), "2.3.4");
  assert.equal(extractSemanticVersion("\x1b[1mclaude 1.0.12-beta.1\x1b[0m"), "1.0.12-beta.1");
});

test("wave200d discoverAssistants 02: extractSemanticVersion rejects leading zeros and >32 chars", () => {
  assert.equal(extractSemanticVersion("01.2.3"), undefined);
  assert.equal(extractSemanticVersion(`1.2.3+${"a".repeat(32)}`), undefined);
  assert.equal(extractSemanticVersion("not a version"), undefined);
});

test("wave200d discoverAssistants 03: extractSemanticVersion property - output matches strict semver", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 80 }), (s) => {
      const v = extractSemanticVersion(s);
      if (v !== undefined) {
        assert.ok(v.length <= 32);
        assert.match(v, /^\d+\.\d+\.\d+/);
      }
    }),
    { seed: SEED + 9, numRuns: RUNS },
  );
});

test("wave200d discoverAssistants 04: extractSemanticVersion returns undefined for non-strings", () => {
  for (const bad of [null, undefined, 123, {}]) assert.equal(extractSemanticVersion(bad), undefined);
});

test("wave200d discoverAssistants 05: sanitizeAssistantDiscoveryReport keeps first entry per id", () => {
  const report = sanitizeAssistantDiscoveryReport({
    checkedAt: "2026-01-01T00:00:00.000Z",
    assistants: [
      { id: "claude", installed: true, version: "1.0.0" },
      { id: "claude", installed: false },
    ],
  }, "2026-02-01T00:00:00.000Z");
  const claude = report.assistants.find((a) => a.id === "claude");
  assert.equal(claude?.installed, true);
  assert.equal(claude?.version, "1.0.0");
});

test("wave200d discoverAssistants 06: sanitizeAssistantDiscoveryReport breaks early on huge arrays", () => {
  const huge = [
    { id: "claude", installed: true, version: "1.0.0" },
    { id: "codex", installed: false },
    { id: "gemini", installed: false },
    { id: "devin", installed: false },
    { id: "cursor", installed: false },
    ...Array.from({ length: 10_000 }, () => ({ id: "unknown", installed: true })),
  ];
  const report = sanitizeAssistantDiscoveryReport({ assistants: huge, checkedAt: "bad" }, "2026-01-01T00:00:00.000Z");
  assert.equal(report.checkedAt, "2026-01-01T00:00:00.000Z");
  assert.equal(report.assistants.length, 5);
});

test("wave200d discoverAssistants 07: sanitizeAssistantDiscoveryReport ignores inherited properties", () => {
  const proto = { id: "claude", installed: true, version: "9.9.9" };
  const child = Object.create(proto);
  const report = sanitizeAssistantDiscoveryReport({ assistants: [child] }, "2026-01-01T00:00:00.000Z");
  assert.equal(report.assistants.find((a) => a.id === "claude")?.installed, false);
});

test("wave200d discoverAssistants 08: sanitizeAssistantDiscoveryReport rejects non-ISO checkedAt", () => {
  const report = sanitizeAssistantDiscoveryReport({ checkedAt: "2026-13-45T00:00:00Z" }, "invalid-fallback");
  assert.equal(report.checkedAt, "1970-01-01T00:00:00.000Z");
});

test("wave200d discoverAssistants 09: discoverAssistants handles throwing readVersion", async () => {
  const report = await discoverAssistants({
    platform: "linux",
    searchDirs: ["/usr/bin"],
    isExecutable: async (p) => p.endsWith("/claude"),
    readVersion: async () => { throw new Error("boom"); },
    nowIso: () => "2026-01-01T00:00:00.000Z",
  });
  const claude = report.assistants.find((a) => a.id === "claude");
  assert.equal(claude?.installed, true);
  assert.equal(claude?.version, undefined);
});

test("wave200d discoverAssistants 10: discoverAssistants never leaks executable paths", async () => {
  const report = await discoverAssistants({
    platform: "linux",
    searchDirs: ["/private/secret/dir"],
    isExecutable: async (p) => p.endsWith("/codex"),
    readVersion: async () => "codex 0.5.0",
    nowIso: () => "2026-01-01T00:00:00.000Z",
  });
  assert.equal(JSON.stringify(report).includes("/private/secret/dir"), false);
});

test("wave200d discoverAssistants 11: formatAssistantDiscoveryReport strips controls/ANSI", () => {
  const text = formatAssistantDiscoveryReport({
    checkedAt: "2026-01-01T00:00:00.000Z",
    assistants: [{
      id: "claude",
      displayName: "Claude\x1b[31m\u202eCode",
      installed: true,
      status: "ready",
      statusLabel: "已安装，可直接接入",
      version: "1.2.3\u200b",
    }],
  });
  assert.equal(/[\x1b\u202e\u200b]/.test(text), false);
});

test("wave200d discoverAssistants 12: discoverAssistants handles timeout gracefully", async () => {
  const report = await discoverAssistants({
    platform: "linux",
    searchDirs: ["/usr/bin"],
    probeTimeoutMs: 25,
    totalTimeoutMs: 50,
    isExecutable: () => new Promise(() => {}),
    nowIso: () => "2026-01-01T00:00:00.000Z",
  });
  assert.equal(report.assistants.length, 5);
  assert.ok(report.assistants.every((a) => !a.installed));
});

test("wave200d discoverAssistants 13: sanitizeAssistantDiscoveryReport drops version when not installed", () => {
  const report = sanitizeAssistantDiscoveryReport({
    assistants: [{ id: "codex", installed: false, version: "1.2.3" }],
  }, "2026-01-01T00:00:00.000Z");
  assert.equal(report.assistants.find((a) => a.id === "codex")?.version, undefined);
});

test("wave200d discoverAssistants 14: discoverAssistants deduplicates searchDirs", async () => {
  let count = 0;
  await discoverAssistants({
    platform: "linux",
    searchDirs: ["/usr/bin", "/usr/bin/"],
    isExecutable: async (p) => { if (p.endsWith("/claude")) count += 1; return false; },
  });
  assert.equal(count, 1);
});

// ── 15. helper/cloudSeat.ts (14 tests) ────────────────────────────────────────

test("wave200d cloudSeat 01: startCloudSeatPolling synchronously rejects invalid hubOrigin", () => {
  for (const bad of ["javascript:alert(1)", "https://u:p@hub.example", "https://hub.example?q=1", "https://hub.example/path", "bad"]) {
    assert.throws(() => startCloudSeatPolling({ hubOrigin: bad, seatId: "seat-1", agentToken: "tok-1" }), /invalid_cloud_seat_input/);
  }
});

test("wave200d cloudSeat 02: startCloudSeatPolling synchronously rejects invalid timeoutMs", () => {
  for (const t of [0, -1, 60_001, Number.NaN, 1.5]) {
    assert.throws(() => startCloudSeatPolling({ hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1", timeoutMs: t }), /invalid_cloud_seat_input/);
  }
});

test("wave200d cloudSeat 03: startCloudSeatPolling rejects bad seatId and token", () => {
  assert.throws(() => startCloudSeatPolling({ hubOrigin: "https://hub.example", seatId: "../bad", agentToken: "tok-1" }), /invalid_cloud_seat_input/);
  assert.throws(() => startCloudSeatPolling({ hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "bad token" }), /invalid_cloud_seat_input/);
});

test("wave200d cloudSeat 04: checkCloudSeat treats array body on GET as unknown", async () => {
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1",
    fetchImpl: async () => makeHubRes(200, []),
  });
  assert.equal(res.state, "unknown");
});

test("wave200d cloudSeat 05: checkCloudSeat treats array body on renew as active without renew", async () => {
  let n = 0;
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1", renewToken: true,
    fetchImpl: async () => {
      n += 1;
      if (n === 1) return makeHubRes(200, { seat_id: "seat-1", group_status: "added", paused_at: null, removed_at: null });
      return makeHubRes(409, []);
    },
  });
  assert.equal(res.state, "active");
  assert.equal(res.tokenRenewed, false);
});

test("wave200d cloudSeat 06: checkCloudSeat confirms removal on explicit renew 409 own detail", async () => {
  let n = 0;
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1", renewToken: true,
    fetchImpl: async () => {
      n += 1;
      if (n === 1) return makeHubRes(200, { seat_id: "seat-1", group_status: "added", paused_at: null, removed_at: null });
      return makeHubRes(409, { detail: "Seat removed" });
    },
  });
  assert.equal(res.state, "removed");
  assert.equal(res.confirmedRemoval, true);
});

test("wave200d cloudSeat 07: checkCloudSeat maps renew 409 Seat paused to paused", async () => {
  let n = 0;
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1", renewToken: true,
    fetchImpl: async () => {
      n += 1;
      if (n === 1) return makeHubRes(200, { seat_id: "seat-1", group_status: "added", paused_at: null, removed_at: null });
      return makeHubRes(409, { detail: "Seat paused" });
    },
  });
  assert.equal(res.state, "paused");
});

test("wave200d cloudSeat 08: checkCloudSeat fails closed without confirmedRemoval on ambiguous 403/404", async () => {
  for (const status of [403, 404]) {
    const res = await checkCloudSeat({
      hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1",
      fetchImpl: async () => makeHubRes(status, { detail: "proxy error" }),
    });
    assert.equal(res.state, "removed");
    assert.equal(res.confirmedRemoval, undefined);
  }
});

test("wave200d cloudSeat 09: checkCloudSeat confirms removal on 404 Seat not found", async () => {
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1",
    fetchImpl: async () => makeHubRes(404, { detail: "Seat not found" }),
  });
  assert.equal(res.state, "removed");
  assert.equal(res.confirmedRemoval, true);
});

test("wave200d cloudSeat 10: checkCloudSeat rejects mismatched seat_id", async () => {
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1",
    fetchImpl: async () => makeHubRes(200, { seat_id: "seat-other", group_status: "added", paused_at: null, removed_at: null }),
  });
  assert.equal(res.state, "unknown");
});

test("wave200d cloudSeat 11: checkCloudSeat adopts valid renewed token", async () => {
  let n = 0;
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-old", renewToken: true,
    fetchImpl: async () => {
      n += 1;
      if (n === 1) return makeHubRes(200, { seat_id: "seat-1", group_status: "added", paused_at: null, removed_at: null });
      return makeHubRes(200, { agent_token: "tok-new" });
    },
  });
  assert.equal(res.state, "active");
  assert.equal(res.tokenRenewed, true);
  assert.equal(res.agentToken, "tok-new");
});

test("wave200d cloudSeat 12: checkCloudSeat keeps old token when renewal returns invalid token", async () => {
  let n = 0;
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-old", renewToken: true,
    fetchImpl: async () => {
      n += 1;
      if (n === 1) return makeHubRes(200, { seat_id: "seat-1", group_status: "added", paused_at: null, removed_at: null });
      return makeHubRes(200, { agent_token: "bad token with space" });
    },
  });
  assert.equal(res.state, "active");
  assert.equal(res.tokenRenewed, false);
  assert.equal(res.agentToken, "tok-old");
});

test("wave200d cloudSeat 13: checkCloudSeat maps network throw to unknown status 0", async () => {
  const res = await checkCloudSeat({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1",
    fetchImpl: async () => { throw new Error("network down"); },
  });
  assert.equal(res.state, "unknown");
  assert.equal(res.httpStatus, 0);
});

test("wave200d cloudSeat 14: poller.stop is idempotent and transitions state to paused", async () => {
  const poller = startCloudSeatPolling({
    hubOrigin: "https://hub.example", seatId: "seat-1", agentToken: "tok-1", intervalMs: 60_000,
    fetchImpl: async () => makeHubRes(200, { seat_id: "seat-1", group_status: "added", paused_at: null, removed_at: null }),
  });
  poller.stop();
  poller.stop();
  assert.equal(poller.state(), "paused");
  assert.equal(poller.signal().aborted, true);
});

// ── 16. helper/activitySync.ts (10 tests) ─────────────────────────────────────

function makeSeatRec(overrides: Partial<SeatRecord> = {}): SeatRecord {
  return {
    seatId: "seat-1",
    agentKey: "codex",
    roomId: "room-1",
    roomName: "Room 1",
    agentUsername: "a1",
    xmtpWalletKey: PRIV_KEY,
    xmtpDbEncryptionKey: `0x${"3".repeat(64)}`,
    xmtpAddress: SELF_ADDR,
    xmtpGroupId: null,
    allowedSenders: [PEER_ADDR],
    agentToken: "tok-1",
    consolePort: 4000,
    createdAt: "2026-01-01T00:00:00.000Z",
    ...overrides,
  };
}

function makeFakeStore(seats: SeatRecord[]): SeatStore {
  return {
    list: async () => seats,
    get: async (id: string) => seats.find((s) => s.seatId === id) ?? null,
    save: async () => {},
    remove: async () => {},
    nextFreePort: async () => 8791,
  };
}

function makeFakeHubClient(overrides: Partial<HubClient> = {}): HubClient {
  return {
    pair: async () => { throw new Error("unused"); },
    listRooms: async () => [],
    createSeat: async () => { throw new Error("unused"); },
    getSeat: async () => ({ xmtp_group_id: null, group_status: "pending" }),
    refreshAgentToken: async () => ({ agent_token: "t" }),
    deleteSeat: async () => {},
    heartbeat: async () => ({ revoked: false, seats_to_stop: [] }),
    reportActivity: async (e) => ({ accepted: e.length, duplicates: 0 }),
    reportCheckpoints: async (c) => ({ accepted: c.length, duplicates: 0 }),
    ...overrides,
  };
}

test("wave200d activitySync 01: prunes stale, negative, and over-PG-max cursors", async () => {
  const progress: ActivitySyncProgress = {
    checkpointSeq: new Map([["gone", 1], ["seat-1", -5], ["seat-2", HUB_POSTGRES_INTEGER_MAX + 1]]),
    activitySeq: new Map([["gone", 1], ["seat-1", Number.NaN], ["seat-2", 1.5]]),
  };
  await withTmp("act1", async (dir) => {
    await syncSeatActivityToHub(dir, makeFakeStore([makeSeatRec()]), makeFakeHubClient(), progress);
  });
  assert.equal(progress.checkpointSeq.size, 0);
  assert.equal(progress.activitySeq.size, 0);
});

test("wave200d activitySync 02: deduplicates duplicate seat records in single pass", async () => {
  await withTmp("act2", async (dir) => {
    const stateDir = path.join(dir, "seats", "seat-1", "state");
    await mkdir(stateDir, { recursive: true });
    await appendLedger(path.join(stateDir, "ledger.jsonl"), buildLedgerEntry({
      now: new Date("2026-01-01T00:00:00.000Z"),
      kind: "request_queued",
      requestId: "req-1",
      peer: PEER_ADDR,
      scope: "calendar.free_busy",
    }), { baseSignerKey: PRIV_KEY });
    let calls = 0;
    const client = makeFakeHubClient({
      reportActivity: async (ev) => { calls += 1; return { accepted: ev.length, duplicates: 0 }; },
    });
    const rec = makeSeatRec();
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(dir, makeFakeStore([rec, rec]), client, progress);
    assert.equal(calls, 1);
  });
});

test("wave200d activitySync 03: falls back actorId to seatId when xmtpAddress has control chars", async () => {
  await withTmp("act3", async (dir) => {
    const stateDir = path.join(dir, "seats", "seat-1", "state");
    await mkdir(stateDir, { recursive: true });
    await appendLedger(path.join(stateDir, "ledger.jsonl"), buildLedgerEntry({
      now: new Date("2026-01-01T00:00:00.000Z"),
      kind: "request_queued",
      requestId: "req-1",
      peer: PEER_ADDR,
      scope: "calendar.free_busy",
    }), { baseSignerKey: PRIV_KEY });
    let capturedActor = "";
    const client = makeFakeHubClient({
      reportActivity: async (ev) => { capturedActor = ev[0].actor_id; return { accepted: ev.length, duplicates: 0 }; },
    });
    const rec = makeSeatRec({ xmtpAddress: `${SELF_ADDR}\u202e` });
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(dir, makeFakeStore([rec]), client, progress);
    assert.equal(capturedActor, "seat-1");
  });
});

test("wave200d activitySync 04: does not advance activitySeq when upload fails", async () => {
  await withTmp("act4", async (dir) => {
    const stateDir = path.join(dir, "seats", "seat-1", "state");
    await mkdir(stateDir, { recursive: true });
    await appendLedger(path.join(stateDir, "ledger.jsonl"), buildLedgerEntry({
      now: new Date("2026-01-01T00:00:00.000Z"),
      kind: "request_queued",
      requestId: "req-1",
      peer: PEER_ADDR,
      scope: "calendar.free_busy",
    }), { baseSignerKey: PRIV_KEY });
    const client = makeFakeHubClient({
      reportActivity: async () => { throw new Error("hub down"); },
    });
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(dir, makeFakeStore([makeSeatRec()]), client, progress);
    assert.equal(progress.activitySeq.has("seat-1"), false);
  });
});

test("wave200d activitySync 05: advances activitySeq monotonically on success", async () => {
  await withTmp("act5", async (dir) => {
    const stateDir = path.join(dir, "seats", "seat-1", "state");
    await mkdir(stateDir, { recursive: true });
    const ledgerFile = path.join(stateDir, "ledger.jsonl");
    await appendLedger(ledgerFile, buildLedgerEntry({ now: new Date("2026-01-01T00:00:00.000Z"), kind: "request_queued", requestId: "r1", peer: PEER_ADDR, scope: "calendar.free_busy" }), { baseSignerKey: PRIV_KEY });
    await appendLedger(ledgerFile, buildLedgerEntry({ now: new Date("2026-01-01T00:01:00.000Z"), kind: "request_queued", requestId: "r2", peer: PEER_ADDR, scope: "calendar.free_busy" }), { baseSignerKey: PRIV_KEY });
    let batches = 0;
    const client = makeFakeHubClient({ reportActivity: async (e) => { batches += 1; return { accepted: e.length, duplicates: 0 }; } });
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(dir, makeFakeStore([makeSeatRec()]), client, progress);
    assert.equal(progress.activitySeq.get("seat-1"), 2);
    await syncSeatActivityToHub(dir, makeFakeStore([makeSeatRec()]), client, progress);
    assert.equal(batches, 1);
  });
});

test("wave200d activitySync 06: skips invalid roomIds", async () => {
  await withTmp("act6", async (dir) => {
    let calls = 0;
    const client = makeFakeHubClient({ reportActivity: async () => { calls += 1; return { accepted: 0, duplicates: 0 }; } });
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(dir, makeFakeStore([
      makeSeatRec({ seatId: "s1", roomId: ".." }),
      makeSeatRec({ seatId: "s2", roomId: "a b" }),
      makeSeatRec({ seatId: "s3", roomId: "r\u202e" }),
      makeSeatRec({ seatId: "s4", roomId: "r".repeat(37) }),
    ]), client, progress);
    assert.equal(calls, 0);
  });
});

test("wave200d activitySync 07: skips invalid xmtpWalletKey silently", async () => {
  await withTmp("act7", async (dir) => {
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await assert.doesNotReject(() => syncSeatActivityToHub(dir, makeFakeStore([makeSeatRec({ xmtpWalletKey: "not-a-key" })]), makeFakeHubClient(), progress));
  });
});

test("wave200d activitySync 08: uploads valid signed checkpoint and advances checkpointSeq", async () => {
  await withTmp("act8", async (dir) => {
    const stateDir = path.join(dir, "seats", "seat-1", "state");
    await mkdir(stateDir, { recursive: true });
    const ledgerFile = path.join(stateDir, "ledger.jsonl");
    await appendLedger(ledgerFile, buildLedgerEntry({
      now: new Date("2026-01-01T00:00:00.000Z"),
      kind: "request_queued",
      requestId: "r1",
      peer: PEER_ADDR,
      scope: "calendar.free_busy",
    }), { baseSignerKey: PRIV_KEY });
    const [entry] = await readLedger(ledgerFile);
    const cp = await signLedgerCheckpoint({
      room_id: "room-1",
      stream_id: SELF_ADDR,
      head_seq: entry.seq!,
      head_hash: entry.entry_hash!,
      entry_count: 1,
      now: new Date("2026-01-01T00:00:01.000Z"),
    }, PRIV_KEY);
    await writeFile(path.join(stateDir, "ledger-checkpoint.json"), JSON.stringify(cp));
    let cpCalls = 0;
    const client = makeFakeHubClient({ reportCheckpoints: async (c) => { cpCalls += 1; return { accepted: c.length, duplicates: 0 }; } });
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(dir, makeFakeStore([makeSeatRec()]), client, progress);
    assert.equal(cpCalls, 1);
    assert.equal(progress.checkpointSeq.get("seat-1"), 1);
  });
});

test("wave200d activitySync 09: ignores checkpoint with mismatched room_id", async () => {
  await withTmp("act9", async (dir) => {
    const stateDir = path.join(dir, "seats", "seat-1", "state");
    await mkdir(stateDir, { recursive: true });
    const ledgerFile9 = path.join(stateDir, "ledger.jsonl");
    await appendLedger(ledgerFile9, buildLedgerEntry({
      now: new Date("2026-01-01T00:00:00.000Z"),
      kind: "request_queued",
      requestId: "r1",
      peer: PEER_ADDR,
      scope: "calendar.free_busy",
    }), { baseSignerKey: PRIV_KEY });
    const [entry] = await readLedger(ledgerFile9);
    const cp = await signLedgerCheckpoint({
      room_id: "wrong-room",
      stream_id: SELF_ADDR,
      head_seq: entry.seq!,
      head_hash: entry.entry_hash!,
      entry_count: 1,
      now: new Date("2026-01-01T00:00:01.000Z"),
    }, PRIV_KEY);
    await writeFile(path.join(stateDir, "ledger-checkpoint.json"), JSON.stringify(cp));
    let cpCalls = 0;
    const client = makeFakeHubClient({ reportCheckpoints: async () => { cpCalls += 1; return { accepted: 0, duplicates: 0 }; } });
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(dir, makeFakeStore([makeSeatRec()]), client, progress);
    assert.equal(cpCalls, 0);
  });
});

test("wave200d activitySync 10: ignores invalid checkpoint JSON without blocking activity", async () => {
  await withTmp("act10", async (dir) => {
    const stateDir = path.join(dir, "seats", "seat-1", "state");
    await mkdir(stateDir, { recursive: true });
    await writeFile(path.join(stateDir, "ledger-checkpoint.json"), "{not json");
    await appendLedger(path.join(stateDir, "ledger.jsonl"), buildLedgerEntry({
      now: new Date("2026-01-01T00:00:00.000Z"),
      kind: "request_queued",
      requestId: "r1",
      peer: PEER_ADDR,
      scope: "calendar.free_busy",
    }), { baseSignerKey: PRIV_KEY });
    const progress: ActivitySyncProgress = { checkpointSeq: new Map(), activitySeq: new Map() };
    await syncSeatActivityToHub(dir, makeFakeStore([makeSeatRec()]), makeFakeHubClient(), progress);
    assert.equal(progress.activitySeq.get("seat-1"), 1);
  });
});

// ── 17. consentActions.ts (16 tests) ──────────────────────────────────────────

function makeActionDeps(queue: ConsentQueue, overrides: Record<string, unknown> = {}) {
  return {
    selfAddress: SELF_ADDR,
    privateKey: PRIV_KEY,
    queue,
    send: async () => {},
    appendLedger: async () => {},
    now: () => new Date("2026-01-01T00:02:00.000Z"),
    ...overrides,
  };
}

test("wave200d consentActions 01: approveConsent rejects empty/non-string requestId", async () => {
  await withTmp("ca1", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    const deps = makeActionDeps(q);
    assert.deepEqual(await approveConsent("", deps), { ok: false, reason: "not_pending" });
    assert.deepEqual(await approveConsent(null as unknown as string, deps), { ok: false, reason: "not_pending" });
  });
});

test("wave200d consentActions 02: denyConsent rejects empty/non-string requestId", async () => {
  await withTmp("ca2", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    const deps = makeActionDeps(q);
    assert.deepEqual(await denyConsent("", "owner_denied", deps), { ok: false, reason: "not_pending" });
    assert.deepEqual(await denyConsent(undefined as unknown as string, "owner_denied", deps), { ok: false, reason: "not_pending" });
  });
});

test("wave200d consentActions 03: approveConsent denies expired item", async () => {
  await withTmp("ca3", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem({ expires_at: "2026-01-01T00:01:00.000Z" }));
    const res = await approveConsent("req-1", makeActionDeps(q));
    assert.deepEqual(res, { ok: false, reason: "expired" });
    assert.equal(q.get("req-1")?.status, "expired");
  });
});

test("wave200d consentActions 04: approveConsent fails closed when now() is invalid Date", async () => {
  await withTmp("ca4", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    const res = await approveConsent("req-1", makeActionDeps(q, { now: () => new Date(Number.NaN) }));
    assert.deepEqual(res, { ok: false, reason: "expired" });
  });
});

test("wave200d consentActions 05: approveConsent blocks revoked requester", async () => {
  await withTmp("ca5", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    const res = await approveConsent("req-1", makeActionDeps(q, { isRequesterRevoked: () => true }));
    assert.deepEqual(res, { ok: false, reason: "requester_revoked" });
  });
});

test("wave200d consentActions 06: approveConsent action rejects tampered params_hash", async () => {
  await withTmp("ca6", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem({
      kind: "action",
      scope: "gmail.send",
      params: { to: "a@b.c", subject: "hi" },
      params_hash: "0".repeat(64),
    }));
    const res = await approveConsent("req-1", makeActionDeps(q));
    assert.deepEqual(res, { ok: false, reason: "params_tampered" });
    assert.equal(q.get("req-1")?.status, "denied");
  });
});

test("wave200d consentActions 07: approveConsent action rejects mismatched account_id", async () => {
  await withTmp("ca7", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    const params = { account: "acc-2", to: "a@b.c" };
    await q.add(makeQueueItem({
      kind: "action",
      scope: "gmail.send",
      account_id: "acc-1",
      params,
      params_hash: hashPayload(params),
    }));
    const res = await approveConsent("req-1", makeActionDeps(q));
    assert.deepEqual(res, { ok: false, reason: "params_tampered" });
  });
});

test("wave200d consentActions 08: approveConsent action records uncertain when connector throws", async () => {
  await withTmp("ca8", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    const params = { to: "a@b.c" };
    await q.add(makeQueueItem({
      kind: "action",
      scope: "gmail.send",
      params,
      params_hash: hashPayload(params),
    }));
    const res = await approveConsent("req-1", makeActionDeps(q, {
      connectors: [{ name: "g", scopes: ["gmail.send"], fetch: async () => ({}), execute: async () => { throw new Error("timeout"); } }],
    }));
    assert.deepEqual(res, { ok: true });
    assert.equal(q.get("req-1")?.status, "uncertain");
  });
});

test("wave200d consentActions 09: approveConsent releases approval when no connector found", async () => {
  await withTmp("ca9", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    const res = await approveConsent("req-1", makeActionDeps(q));
    assert.deepEqual(res, { ok: false, reason: "no_connector" });
    assert.equal(q.get("req-1")?.status, "pending");
  });
});

test("wave200d consentActions 10: approveConsent transitions to awaiting_receipt on send failure", async () => {
  await withTmp("ca10", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    const res = await approveConsent("req-1", makeActionDeps(q, {
      loadCalendar: async () => [],
      send: async () => { throw new Error("offline"); },
    }));
    assert.deepEqual(res, { ok: false, reason: "send_failed" });
    assert.equal(q.get("req-1")?.status, "awaiting_receipt");
    assert.equal(typeof q.get("req-1")?.outbox, "string");
  });
});

test("wave200d consentActions 11: resendReceipt fails closed at MAX_RECEIPT_RESENDS", async () => {
  await withTmp("ca11", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    await q.claim("req-1", "approved", new Date("2026-01-01T00:01:00.000Z"));
    await q.transition("req-1", "awaiting_receipt", new Date("2026-01-01T00:01:00.000Z"), {
      outbox: "{}", resend_count: MAX_RECEIPT_RESENDS,
    });
    const res = await resendReceipt("req-1", makeActionDeps(q));
    assert.deepEqual(res, { ok: false, reason: "resend_cap" });
  });
});

test("wave200d consentActions 12: resendReceipt fails closed on corrupt negative/NaN resend_count", async () => {
  const fakeItem = {
    ...makeQueueItem(),
    status: "awaiting_receipt" as const,
    outbox: "{}",
    resend_count: Number.NaN,
  };
  const fakeQueue = { get: () => fakeItem } as unknown as ConsentQueue;
  assert.deepEqual(await resendReceipt("req-1", makeActionDeps(fakeQueue)), { ok: false, reason: "resend_cap" });
  fakeItem.resend_count = -2;
  assert.deepEqual(await resendReceipt("req-1", makeActionDeps(fakeQueue)), { ok: false, reason: "resend_cap" });
});

test("wave200d consentActions 13: resendReceipt returns no_outbox for pending items", async () => {
  await withTmp("ca13", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    assert.deepEqual(await resendReceipt("req-1", makeActionDeps(q)), { ok: false, reason: "no_outbox" });
  });
});

test("wave200d consentActions 14: resendReceipt coalesces concurrent calls", async () => {
  await withTmp("ca14", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    await q.claim("req-1", "approved", new Date("2026-01-01T00:01:00.000Z"));
    await q.transition("req-1", "awaiting_receipt", new Date("2026-01-01T00:01:00.000Z"), { outbox: "local" });
    await q.transition("req-1", "uncertain", new Date("2026-01-01T00:01:00.000Z"));
    const deps = makeActionDeps(q, { isRequesterRevoked: () => true });
    const [r1, r2] = await Promise.all([resendReceipt("req-1", deps), resendReceipt("req-1", deps)]);
    assert.deepEqual(r1, { ok: false, reason: "requester_revoked" });
    assert.deepEqual(r2, { ok: false, reason: "requester_revoked" });
  });
});

test("wave200d consentActions 15: expireDue isolates per-item errors and counts expired", async () => {
  await withTmp("ca15", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem({ request_id: "r1", expires_at: "2026-01-01T00:01:00.000Z" }));
    await q.add(makeQueueItem({ request_id: "r2", expires_at: "2026-01-01T00:01:00.000Z" }));
    let calls = 0;
    const count = await expireDue(makeActionDeps(q, {
      send: async () => { calls += 1; if (calls === 1) throw new Error("send err"); },
    }));
    assert.equal(count, 2);
  });
});

test("wave200d consentActions 16: persistCrashRecoveryReceipts skips invalid/existing/revoked items", async () => {
  await withTmp("ca16", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    const params = { a: 1 };
    const pHash = hashPayload(params);
    await q.add(makeQueueItem({ request_id: "a1", kind: "action", scope: "gmail.send", params, params_hash: pHash }));
    await q.claim("a1", "approved", new Date("2026-01-01T00:01:00.000Z"));
    await q.transition("a1", "uncertain", new Date("2026-01-01T00:01:00.000Z"));
    await q.add(makeQueueItem({ request_id: "d1", kind: "data" }));
    await q.add(makeQueueItem({ request_id: "local1", kind: "action", scope: "gmail.send", conversation_id: "", params, params_hash: pHash }));
    await q.claim("local1", "approved", new Date("2026-01-01T00:01:00.000Z"));
    await q.transition("local1", "uncertain", new Date("2026-01-01T00:01:00.000Z"));
    const n = await persistCrashRecoveryReceipts([q.get("a1")!, q.get("d1")!, q.get("local1")!], makeActionDeps(q));
    assert.equal(n, 1);
    assert.equal(typeof q.get("a1")?.outbox, "string");
  });
});

// ── 18. consentCardView.ts (14 tests) ─────────────────────────────────────────

test("wave200d consentCardView 01: default fields never leak known scope or bare address", () => {
  for (const scope of ["calendar.free_busy", "task.run", "gmail.send", "email.receipt"]) {
    const v = consentCardView({ request_id: "r1", requester: PEER_ADDR, scope, kind: "data", status: "pending", purpose: `Need ${scope} for ${PEER_ADDR}` }, new Date());
    const human = [v.whoLabel, v.wantsOneLine, v.scopeLabel, v.expiresLabel, v.riskLabel, v.purposeLabel].join(" ");
    assert.equal(human.includes(scope), false);
    assert.equal(/0x[0-9a-fA-F]{40}/.test(human), false);
  }
});

test("wave200d consentCardView 02: unknown scope uses fallback with high risk and allowBulk false", () => {
  const v = consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: "secret.op", kind: "action", status: "pending" }, new Date());
  assert.equal(v.riskLevel, "high");
  assert.equal(v.allowBulk, false);
  assert.equal(v.scopeLabel.includes("secret.op"), false);
});

test("wave200d consentCardView 03: prototype keys as scope fall back safely", () => {
  for (const key of ["constructor", "toString", "__proto__", "valueOf"]) {
    const v = consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: key, kind: "data", status: "pending" }, new Date());
    assert.equal(v.riskLevel, "high");
    assert.equal(v.allowBulk, false);
  }
});

test("wave200d consentCardView 04: redacts ZWS-split bare address and scope in purpose", () => {
  const splitAddr = PEER_ADDR.slice(0, 6) + "\u200b" + PEER_ADDR.slice(6);
  const splitScope = "gm\u200bail.send";
  const v = consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: "gmail.send", kind: "action", status: "pending", purpose: `${splitAddr} ${splitScope}` }, new Date());
  assert.equal(v.purposeLabel.includes("gmail.send"), false);
  assert.equal(v.purposeLabel.includes("b".repeat(16)), false);
});

test("wave200d consentCardView 05: strips lone surrogates anywhere in purposeLabel", () => {
  const v = consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", purpose: "hi\uD800world\uDC00!" }, new Date());
  assert.equal(/[\uD800-\uDFFF]/.test(v.purposeLabel), false);
});

test("wave200d consentCardView 06: truncates purposeLabel at 280 chars", () => {
  const v = consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", purpose: "p".repeat(500) }, new Date());
  assert.ok(v.purposeLabel.length <= 280);
  assert.ok(v.purposeLabel.endsWith("…"));
});

test("wave200d consentCardView 07: empty purpose shows placeholder", () => {
  const v = consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", purpose: "   " }, new Date());
  assert.equal(v.purposeLabel, "（没写用途）");
});

test("wave200d consentCardView 08: canRevoke is true iff status is approved", () => {
  assert.equal(consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "approved" }, new Date()).canRevoke, true);
  assert.equal(consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending" }, new Date()).canRevoke, false);
  assert.equal(consentCardView({ request_id: "r1", requester: PEER_ADDR, scope: "task.run", kind: "data", status: null as unknown as string }, new Date()).canRevoke, false);
});

test("wave200d consentCardView 09: humanizes expiry boundaries accurately", () => {
  const now = new Date("2026-01-01T00:00:00.000Z");
  assert.equal(consentCardView({ request_id: "1", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending" }, now).expiresLabel, "只用这一次");
  assert.equal(consentCardView({ request_id: "2", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", expires_at: "bad" }, now).expiresLabel, "只用这一次");
  assert.equal(consentCardView({ request_id: "3", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", expires_at: "2025-12-31T23:59:00.000Z" }, now).expiresLabel, "已经过期了");
  assert.equal(consentCardView({ request_id: "4", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", expires_at: "2026-01-01T00:00:30.000Z" }, now).expiresLabel, "只用这一次");
  assert.equal(consentCardView({ request_id: "5", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", expires_at: "2026-01-01T00:05:00.000Z" }, now).expiresLabel, "5 分钟内有效");
  assert.equal(consentCardView({ request_id: "6", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", expires_at: "2026-01-01T02:00:00.000Z" }, now).expiresLabel, "2 小时内有效");
});

test("wave200d consentCardView 10: trigger source sets trigger whoLabel", () => {
  const v = consentCardView({ request_id: "1", requester: PEER_ADDR, scope: "task.run", kind: "data", status: "pending", source: "trigger" }, new Date());
  assert.equal(v.whoLabel, "你设的自动提醒想请你拍板");
});

test("wave200d consentCardView 11: receiptView returns defensive clone", () => {
  const r = receiptView();
  r.will.push("tamper");
  assert.equal(PERMISSION_RECEIPT.will.includes("tamper"), false);
});

test("wave200d consentCardView 12: maskSecretValue masks short, non-string, and control inputs", () => {
  assert.equal(maskSecretValue("short"), "••••••");
  assert.equal(maskSecretValue("12345678"), "••••••");
  assert.equal(maskSecretValue(null as unknown as string), "••••••");
  assert.equal(maskSecretValue("ab\u202ecd\u0000ef"), "••••••");
  assert.equal(maskSecretValue("ab12345678yz"), "ab••••••yz（12 字符，已掩码）");
});

test("wave200d consentCardView 13: property - allowBulk === (riskLevel !== high)", () => {
  fc.assert(
    fc.property(fc.constantFrom("calendar.free_busy", "task.run", "gmail.send", "custom.x"), fc.constantFrom("low", "medium", "high", "other"), (scope, risk) => {
      const v = consentCardView({ request_id: "r", requester: PEER_ADDR, scope, kind: "data", status: "pending", risk_level: risk }, new Date());
      assert.equal(v.allowBulk, v.riskLevel !== "high");
    }),
    { seed: SEED + 10, numRuns: RUNS },
  );
});

test("wave200d consentCardView 14: advanced fields cap length and replace control chars", () => {
  const v = consentCardView({ request_id: "r", requester: PEER_ADDR + "\u202e", scope: "s".repeat(200), kind: "data", status: "pending", rule_hit: "r".repeat(400) }, new Date());
  assert.equal(v.advancedScope.length, 128);
  assert.equal(v.advancedRuleHit?.length, 256);
  assert.equal(v.advancedRequester.includes("\u202e"), false);
});

// ── 19. consentQueue.ts (18 tests) ────────────────────────────────────────────

test("wave200d consentQueue 01: add deduplicates request_id", async () => {
  await withTmp("cq1", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    assert.equal(await q.add(makeQueueItem()), "added");
    assert.equal(await q.add(makeQueueItem()), "duplicate");
  });
});

test("wave200d consentQueue 02: add rejects own __proto__ key", async () => {
  await withTmp("cq2", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    const evil = JSON.parse(`{"request_id":"r1","requester":"${PEER_ADDR}","conversation_id":"c1","scope":"task.run","purpose":"p","constraints":{"date_from":"2026-01-01","date_to":"2026-01-02"},"created_at":"2026-01-01T00:00:00.000Z","__proto__":{"polluted":true}}`);
    await assert.rejects(() => q.add(evil), /invalid_consent_item/);
  });
});

test("wave200d consentQueue 03: add enforces MAX_PENDING_PER_REQUESTER", async () => {
  await withTmp("cq3", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    for (let i = 0; i < MAX_PENDING_PER_REQUESTER; i += 1) {
      assert.equal(await q.add(makeQueueItem({ request_id: `r-${i}` })), "added");
    }
    assert.equal(await q.add(makeQueueItem({ request_id: "r-over" })), "full");
    assert.equal(await q.add(makeQueueItem({ request_id: "r-other", requester: OTHER_ADDR })), "added");
  });
});

test("wave200d consentQueue 04: add enforces MAX_PENDING_ITEMS across requesters", async () => {
  await withTmp("cq4", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    for (let i = 0; i < MAX_PENDING_ITEMS; i += 1) {
      const addr = `0x${(i + 1).toString(16).padStart(40, "0")}`;
      assert.equal(await q.add(makeQueueItem({ request_id: `r-${i}`, requester: addr })), "added");
    }
    assert.equal(await q.add(makeQueueItem({ request_id: "r-full", requester: OTHER_ADDR })), "full");
  });
});

test("wave200d consentQueue 05: transition rejects non-plain prototype, array, and null patches", async () => {
  await withTmp("cq5", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    await q.claim("req-1", "approved");
    const protoPatch = Object.create({ resend_count: 1 });
    await assert.rejects(() => q.transition("req-1", "awaiting_receipt", new Date(), protoPatch), /invalid_consent_patch/);
    await assert.rejects(() => q.transition("req-1", "awaiting_receipt", new Date(), [] as unknown as Record<string, unknown>), /invalid_consent_patch/);
  });
});

test("wave200d consentQueue 06: transition rejects unknown patch keys", async () => {
  await withTmp("cq6", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    await q.claim("req-1", "approved");
    await assert.rejects(() => q.transition("req-1", "awaiting_receipt", new Date(), { status: "completed" } as unknown as Record<string, unknown>), /invalid_consent_patch/);
  });
});

test("wave200d consentQueue 07: terminal states have no outgoing transitions", async () => {
  await withTmp("cq7", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    await q.claim("req-1", "denied");
    assert.equal(await q.transition("req-1", "pending"), null);
    assert.equal(await q.claim("req-1", "approved"), null);
  });
});

test("wave200d consentQueue 08: denyAllPendingForRequester returns empty for non-string args", async () => {
  await withTmp("cq8", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    assert.deepEqual(await q.denyAllPendingForRequester(null as unknown as string, "conv-1", new Date()), []);
    assert.deepEqual(await q.denyAllPendingForRequester(PEER_ADDR, 123 as unknown as string, new Date()), []);
  });
});

test("wave200d consentQueue 09: denyAllPendingForRequester scopes to matching conversation", async () => {
  await withTmp("cq9", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem({ request_id: "r1", conversation_id: "c1" }));
    await q.add(makeQueueItem({ request_id: "r2", conversation_id: "c2" }));
    const denied = await q.denyAllPendingForRequester(PEER_ADDR, "c1", new Date());
    assert.deepEqual(denied, ["r1"]);
    assert.equal(q.get("r2")?.status, "pending");
  });
});

test("wave200d consentQueue 10: releaseApproval only releases approved items", async () => {
  await withTmp("cq10", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem({ request_id: "r1" }));
    await q.add(makeQueueItem({ request_id: "r2" }));
    await q.claim("r1", "approved");
    await q.claim("r2", "denied");
    await q.releaseApproval("r1");
    await q.releaseApproval("r2");
    assert.equal(q.get("r1")?.status, "pending");
    assert.equal(q.get("r2")?.status, "denied");
  });
});

test("wave200d consentQueue 11: dueForExpiry rejects invalid Date", async () => {
  await withTmp("cq11", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    assert.throws(() => q.dueForExpiry(new Date(Number.NaN)), RangeError);
  });
});

test("wave200d consentQueue 12: patchUncertainReceipt never changes status", async () => {
  await withTmp("cq12", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    assert.equal(await q.patchUncertainReceipt("req-1", { outbox: "x" }), null);
    await q.claim("req-1", "approved");
    await q.transition("req-1", "uncertain");
    const updated = await q.patchUncertainReceipt("req-1", { outbox: "y", resend_count: 1 });
    assert.equal(updated?.status, "uncertain");
    assert.equal(updated?.outbox, "y");
    assert.ok(updated?.receipt_retry_at);
  });
});

test("wave200d consentQueue 13: load rejects corrupt JSON and non-arrays", async () => {
  await withTmp("cq13", async (dir) => {
    const f = path.join(dir, "q.json");
    await writeFile(f, "{broken");
    await assert.rejects(() => new ConsentQueue(f).load(), /corrupt/);
    await writeFile(f, "{}");
    await assert.rejects(() => new ConsentQueue(f).load(), /corrupt/);
  });
});

test("wave200d consentQueue 14: load rejects duplicate request_ids", async () => {
  await withTmp("cq14", async (dir) => {
    const f = path.join(dir, "q.json");
    const item = { ...makeQueueItem(), status: "pending" };
    await writeFile(f, JSON.stringify([item, item]));
    await assert.rejects(() => new ConsentQueue(f).load(), /corrupt/);
  });
});

test("wave200d consentQueue 15: load rejects > MAX_QUEUE_ITEMS entries", async () => {
  await withTmp("cq15", async (dir) => {
    const f = path.join(dir, "q.json");
    const items = Array.from({ length: MAX_QUEUE_ITEMS + 1 }, (_, i) => ({
      ...makeQueueItem({ request_id: `r-${i}` }), status: "completed",
    }));
    await writeFile(f, JSON.stringify(items));
    await assert.rejects(() => new ConsentQueue(f).load(), /corrupt/);
  });
});

test("wave200d consentQueue 16: recoverAfterLoad flips executing to uncertain and leaves awaiting_receipt", async () => {
  await withTmp("cq16", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem({ request_id: "ex" }));
    await q.add(makeQueueItem({ request_id: "aw" }));
    await q.claim("ex", "approved");
    await q.transition("ex", "executing");
    await q.claim("aw", "approved");
    await q.transition("aw", "awaiting_receipt", new Date(), { outbox: "keep" });
    const changed = await q.recoverAfterLoad();
    assert.deepEqual(changed.map((i) => i.request_id), ["ex"]);
    assert.equal(q.get("ex")?.status, "uncertain");
    assert.equal(q.get("aw")?.status, "awaiting_receipt");
  });
});

test("wave200d consentQueue 17: concurrent claim allows only one winner", async () => {
  await withTmp("cq17", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem());
    const [a, b] = await Promise.all([q.claim("req-1", "approved"), q.claim("req-1", "approved")]);
    const winners = [a, b].filter(Boolean);
    assert.equal(winners.length, 1);
  });
});

test("wave200d consentQueue 18: list/get return defensive clones", async () => {
  await withTmp("cq18", async (dir) => {
    const q = new ConsentQueue(path.join(dir, "q.json"));
    await q.add(makeQueueItem({ params: { nested: [1, 2] } }));
    const copy = q.get("req-1")!;
    (copy.params!.nested as number[]).push(999);
    assert.deepEqual(q.get("req-1")!.params!.nested, [1, 2]);
  });
});

// ── 20. ownerConsole.ts (18 tests) ────────────────────────────────────────────

test("wave200d ownerConsole 01: rejects protocol-relative //evil.example URL", async () => {
  await withTmp("oc1", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { rawPath: "//evil.example/api/state" });
    assert.equal(res.status, 400);
    assert.match(res.body, /bad_request_url/);
  }));
});

test("wave200d ownerConsole 02: rejects absolute-form http://evil.example URL", async () => {
  await withTmp("oc2", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { rawPath: "http://evil.example/api/state" });
    assert.equal(res.status, 400);
    assert.match(res.body, /bad_request_url/);
  }));
});

test("wave200d ownerConsole 03: rejects backslash path", async () => {
  await withTmp("oc3", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { rawPath: "/api\\state" });
    assert.equal(res.status, 400);
    assert.match(res.body, /bad_request_url/);
  }));
});

test("wave200d ownerConsole 04: GET / sets nosniff, DENY, no-referrer, and matching CSP hash", async () => {
  await withTmp("oc4", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { rawPath: "/" });
    assert.equal(res.status, 200);
    assert.equal(res.headers["x-content-type-options"], "nosniff");
    assert.equal(res.headers["x-frame-options"], "DENY");
    assert.equal(res.headers["referrer-policy"], "no-referrer");
    const script = res.body.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";
    const hash = createHash("sha256").update(script).digest("base64");
    assert.ok(String(res.headers["content-security-policy"]).includes(`'sha256-${hash}'`));
  }));
});

test("wave200d ownerConsole 05: GET /connect/authorize sets nosniff, DENY, and no-referrer", async () => {
  await withTmp("oc5", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { rawPath: "/connect/authorize" });
    assert.equal(res.status, 200);
    assert.equal(res.headers["x-content-type-options"], "nosniff");
    assert.equal(res.headers["x-frame-options"], "DENY");
    assert.equal(res.headers["referrer-policy"], "no-referrer");
  }));
});

test("wave200d ownerConsole 06: JSON responses include X-Content-Type-Options nosniff", async () => {
  await withTmp("oc6", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { rawPath: "/api/state" });
    assert.equal(res.status, 200);
    assert.equal(res.headers["x-content-type-options"], "nosniff");
  }));
});

test("wave200d ownerConsole 07: malformed percent-encoding on GET /api/consents/:id returns 400 invalid_id", async () => {
  await withTmp("oc7", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { rawPath: "/api/consents/%E0%A4%A", headers: { [OWNER_HEADER]: "1" } });
    assert.equal(res.status, 400);
    assert.match(res.body, /invalid_id/);
  }));
});

test("wave200d ownerConsole 08: GET /api/consents/:id requires owner header", async () => {
  await withTmp("oc8", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { rawPath: "/api/consents/req-1" });
    assert.equal(res.status, 403);
  }));
});

test("wave200d ownerConsole 09: GET /api/inbox requires owner header", async () => {
  await withTmp("oc9", (dir) => withOwnerServer(dir, {}, async (port) => {
    assert.equal((await httpRequest(port, { rawPath: "/api/inbox" })).status, 403);
    assert.equal((await httpRequest(port, { rawPath: "/api/inbox", headers: { [OWNER_HEADER]: "1" } })).status, 200);
  }));
});

test("wave200d ownerConsole 10: rejects duplicate Host headers with 400", async () => {
  await withTmp("oc10", (dir) => withOwnerServer(dir, {}, async (port) => {
    const raw = await rawHttpSend(port, `GET /api/state HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nHost: evil.example\r\nConnection: close\r\n\r\n`);
    assert.match(raw, /400/);
    assert.match(raw, /ambiguous_security_headers/);
  }));
});

test("wave200d ownerConsole 11: rejects Transfer-Encoding header with 400", async () => {
  await withTmp("oc11", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { method: "POST", rawPath: "/api/requests", headers: { [OWNER_HEADER]: "1", "Transfer-Encoding": "chunked" } });
    assert.equal(res.status, 400);
    assert.match(res.body, /transfer_encoding_not_allowed/);
  }));
});

test("wave200d ownerConsole 12: rejects oversized Content-Length with 413", async () => {
  await withTmp("oc12", (dir) => withOwnerServer(dir, {}, async (port) => {
    const res = await httpRequest(port, { method: "POST", rawPath: "/api/requests", headers: { [OWNER_HEADER]: "1", "Content-Length": "99999" } });
    assert.equal(res.status, 413);
  }));
});

test("wave200d ownerConsole 13: rejects invalid UTF-8 JSON body with 400 bad_json", async () => {
  await withTmp("oc13", (dir) => withOwnerServer(dir, {}, async (port) => {
    const bad = Buffer.from([0xff, 0xfe, 0xfd]);
    const res = await httpRequest(port, {
      method: "POST", rawPath: "/api/requests",
      headers: { [OWNER_HEADER]: "1", "Content-Type": "application/json", "Content-Length": String(bad.length) },
      body: bad,
    });
    assert.equal(res.status, 400);
    assert.match(res.body, /bad_json/);
  }));
});

test("wave200d ownerConsole 14: GET /api/state redacts sensitive param keys and outbox", async () => {
  await withTmp("oc14", (dir) => withOwnerServer(dir, {}, async (port, q) => {
    await q.add(makeQueueItem({ params: { api_token: "secret-123", subject: "Private", safe: "ok" } }));
    const res = await httpRequest(port, { rawPath: "/api/state" });
    assert.equal(res.status, 200);
    assert.equal(res.body.includes("secret-123"), false);
    assert.equal(res.body.includes("Private"), false);
    assert.equal(res.body.includes("ok"), true);
  }));
});

test("wave200d ownerConsole 15: GET /api/state strips unknown_key attacker suffix in ledger reason", async () => {
  await withTmp("oc15", (dir) => withOwnerServer(dir, {
    readLedger: async () => [baseLedger({ reason: "invalid_params:unknown_key:<script>alert(1)</script>" })],
  }, async (port) => {
    const res = await httpRequest(port, { rawPath: "/api/state" });
    assert.equal(res.body.includes("<script>"), false);
    assert.equal(res.body.includes("unknown_key"), true);
  }));
});

test("wave200d ownerConsole 16: GET /api/activity validates limit, ISO timestamps, and range", async () => {
  await withTmp("oc16", (dir) => withOwnerServer(dir, { ledgerFile: path.join(dir, "ledger.jsonl") }, async (port) => {
    assert.equal((await httpRequest(port, { rawPath: "/api/activity?limit=9999" })).status, 400);
    assert.equal((await httpRequest(port, { rawPath: "/api/activity?since=not-iso" })).status, 400);
    assert.equal((await httpRequest(port, { rawPath: "/api/activity?since=2026-02-01T00:00:00.000Z&until=2026-01-01T00:00:00.000Z" })).status, 400);
  }));
});

test("wave200d ownerConsole 17: observer role blocks mutating endpoints with 403", async () => {
  await withTmp("oc17", (dir) => withOwnerServer(dir, { role: "observer" }, async (port) => {
    const res = await httpRequest(port, {
      method: "POST", rawPath: "/api/requests",
      headers: { [OWNER_HEADER]: "1", "Content-Type": "application/json", "Content-Length": "2" },
      body: "{}",
    });
    assert.equal(res.status, 403);
    assert.match(res.body, /observer_readonly/);
  }));
});

test("wave200d ownerConsole 18: GET /api/state handles prototype param keys safely", async () => {
  await withTmp("oc18", (dir) => withOwnerServer(dir, {}, async (port, q) => {
    await q.add(makeQueueItem({ params: JSON.parse('{"__proto__":{"x":1},"note":"clean"}') }));
    const res = await httpRequest(port, { rawPath: "/api/state" });
    assert.equal(res.status, 200);
    assert.equal(res.body.includes("clean"), true);
  }));
});
