import assert from "node:assert/strict";
import test from "node:test";
import { createHash } from "node:crypto";
import { chmod, link, mkdir, mkdtemp, rm, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import vm from "node:vm";
import * as fc from "fast-check";
import { filterOutbound } from "../outboundFilter.ts";
import { CONNECT_AUTHORIZE_HTML, OWNER_CONSOLE_HTML } from "../ownerConsoleHtml.ts";
import { allowOwnerNotesOrigin, handleOwnerNotes, readOwnerNotesFile } from "../ownerNotesHttp.ts";
import { buildOwnerNote, type OwnerNoteAction } from "../ownerNote.ts";
import { HELPER_PAGE_SCRIPT_CORE } from "../helper/page/scriptCore.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { MAX_STREAM_RESTART_FAILURES } from "../runtime/streamRestart.ts";
import { readStateFileNoFollow, writeTextSecure } from "../secureFile.ts";
import { clearRevokedPairing, explicitRevocation } from "../pairingCredentials.ts";
import { isValidAgentRegisterChallengeMessage, joinHubCall } from "../inviteRegistration.ts";
import { resolveWhitelistedPath } from "../personalAgents/detect.ts";
import { type ConfigTarget } from "../personalAgents/types.ts";
import {
  mergeHubHouseRules,
  normalizeHubRoomSettings,
  teamConfigPromptBlock,
} from "../rulesEngine.ts";
import { SCOREBOARD_MAX_PEERS, scoreboard } from "../scoreboard.ts";
import { structuredErrorInfo, type StructuredErrorCode } from "../structuredError.ts";
import { trustFrame, type MessageSource } from "../trustFrame.ts";
import {
  encodeSeatWorkStateIpc,
  parseSeatWorkStateIpc,
  parseSeatWorkstreamEventIpc,
} from "../workState.ts";
import {
  buildWorkstreamHeartbeat,
  normalizeHeartbeatText,
  parseWorkstreamEvent,
  sanitizeWorkstreamArtifactRef,
} from "../workstreamHeartbeat.ts";
import { MAX_INBOUND_TEXT_BYTES, onInboundText } from "../onInboundText.ts";
import { createLocalLoop } from "../localLoop.ts";
import { TaskStore } from "../taskStore.ts";
import { roomTextForProcessing } from "../roomText.ts";
import { completeWithFetch } from "../modelComplete.ts";
import { admitConversation } from "../roomIngress.ts";
import type { Policy } from "../policy.ts";
import type { LedgerEntry } from "../ledger.ts";

const SEED = 1922625;
const TMP_ROOT = "/var/tmp/agent-work/tmp/wave192d";

async function withTempDir<T>(prefix: string, fn: (dir: string) => Promise<T>): Promise<T> {
  await mkdir(TMP_ROOT, { recursive: true, mode: 0o700 });
  const dir = await mkdtemp(path.join(TMP_ROOT, `${prefix}-`));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function makeScriptCoreContext() {
  const storage = new Map<string, string>();
  const ctx = {
    URL,
    localStorage: {
      getItem: (k: string) => storage.get(k) ?? null,
      setItem: (k: string, v: string) => { storage.set(k, v); },
      removeItem: (k: string) => { storage.delete(k); },
    },
    document: { getElementById: () => null },
    fetch: async () => ({ ok: true, json: async () => ({}) }),
  };
  const code = HELPER_PAGE_SCRIPT_CORE.replace(/^<script>\s*/, "");
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return ctx as unknown as {
    safeHttpOrigin: (raw: string) => string;
    isLoopbackUrl: (raw: string) => boolean;
    seatStatusInfo: (s: unknown) => { dot: string; text: string };
  };
}

function extractInlineScript(html: string): string {
  const start = html.indexOf("<script>");
  const end = html.lastIndexOf("</script>");
  assert.ok(start >= 0 && end > start);
  return html.slice(start + "<script>".length, end);
}

function makeValidInlineAttachmentFrame(overrides: { fileName?: string; mimeType?: string; text?: string } = {}): string {
  const ciphertext = Buffer.alloc(4096, 0x42);
  const sha = createHash("sha256").update(ciphertext).digest("hex");
  const iv = Buffer.alloc(12, 0x01).toString("base64url");
  const key = Buffer.alloc(32, 0x02).toString("base64url");
  const frame = {
    v: 1,
    kind: "encrypted-attachment",
    text: overrides.text ?? "hello",
    attachment: {
      id: "att-1",
      fileName: overrides.fileName ?? "notes.txt",
      mimeType: overrides.mimeType ?? "text/plain",
      byteSize: 4096,
      createdAt: "2026-12-20T00:00:00Z",
      key,
      envelope: {
        version: 1,
        ciphertextSizeBucket: 4096,
        ciphertextSha256: sha,
        encryptedMetadata: {
          iv,
          ciphertext: ciphertext.toString("base64url"),
        },
      },
    },
  };
  return "MAPRA1|" + JSON.stringify(frame);
}

// ===========================================================================
// 1. outboundFilter.ts (8 tests)
// ===========================================================================

test("W192D outboundFilter: ZWNJ/ZWJ inside English weekday cannot bypass approvedDays", () => {
  assert.deepEqual(filterOutbound({ content: "Meet mon\u200cday", approvedDays: ["tue"] }), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: "Meet fri\u200dday", approvedDays: ["mon"] }), { blocked: true, text: null });
});

test("W192D outboundFilter: ZWNJ/ZWJ inside Chinese weekday cannot bypass approvedDays", () => {
  assert.deepEqual(filterOutbound({ content: "周\u200c一有空", approvedDays: ["周二"] }), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: "周\u200d五开会", approvedDays: ["周一"] }), { blocked: true, text: null });
});

test("W192D outboundFilter: approvedDays with ZWNJ still matches legitimate weekday", () => {
  const res = filterOutbound({ content: "Meet on Monday", approvedDays: ["mon\u200cday"] });
  assert.equal(res.blocked, false);
  assert.equal(res.text, "Meet on Monday");
});

test("W192D outboundFilter: ZWNJ/ZWJ inside sensitive keyword is still redacted", () => {
  const res = filterOutbound({ content: "token is sec\u200cret\u200dkey!", sensitiveKeywords: ["secretkey"] });
  assert.equal(res.blocked, false);
  assert.equal(res.text, "token is [REDACTED]!");
});

test("W192D outboundFilter: regex metacharacters in sensitiveKeywords are safely escaped", () => {
  const res = filterOutbound({ content: "price is a+b(c)[d].*", sensitiveKeywords: ["a+b(c)[d].*"] });
  assert.equal(res.blocked, false);
  assert.equal(res.text, "price is [REDACTED]");
});

test("W192D outboundFilter: malformed non-string entries in approvedDays/sensitiveKeywords do not throw", () => {
  const res = filterOutbound({
    content: "hello world",
    approvedDays: [null as unknown as string, 123 as unknown as string, "mon"],
    sensitiveKeywords: [undefined as unknown as string, {} as unknown as string, "\u200c\u200d", "world"],
  });
  assert.deepEqual(res, { blocked: false, text: "hello [REDACTED]" });
});

test("W192D outboundFilter: invisible Unicode control characters block before keyword redaction", () => {
  assert.deepEqual(filterOutbound({ content: "ok\u202esecret", sensitiveKeywords: ["secret"] }), { blocked: true, text: null });
  assert.deepEqual(filterOutbound({ content: "ok\u0000text", sensitiveKeywords: [] }), { blocked: true, text: null });
});

test("W192D outboundFilter property: joiner-split sensitive keywords never survive unredacted", () => {
  fc.assert(
    fc.property(
      fc.stringMatching(/^[a-z]{4,10}$/),
      fc.array(fc.constantFrom("", "\u200c", "\u200d"), { minLength: 4, maxLength: 10 }),
      (keyword, joiners) => {
        const obfuscated = [...keyword].map((ch, idx) => ch + (idx < keyword.length - 1 ? (joiners[idx] ?? "") : "")).join("");
        const out = filterOutbound({ content: `prefix ${obfuscated} suffix`, sensitiveKeywords: [keyword] });
        assert.equal(out.blocked, false);
        assert.equal(out.text, "prefix [REDACTED] suffix");
      },
    ),
    { seed: SEED, numRuns: 100 },
  );
});

// ===========================================================================
// 2. ownerConsoleHtml.ts (9 tests)
// ===========================================================================

test("W192D ownerConsoleHtml: CONNECT_AUTHORIZE_HTML checks hasOwnProperty on SCOPE_HUMAN", () => {
  assert.ok(CONNECT_AUTHORIZE_HTML.includes("Object.prototype.hasOwnProperty.call(SCOPE_HUMAN, scope)"));
});

test("W192D ownerConsoleHtml: CONNECT_AUTHORIZE_HTML rejects null-origin targetOrigin before postMessage", () => {
  assert.ok(CONNECT_AUTHORIZE_HTML.includes('if (targetOrigin === "null") targetOrigin = "";'));
  assert.ok(CONNECT_AUTHORIZE_HTML.includes("if (!targetOrigin) {"));
});

test("W192D ownerConsoleHtml: OWNER_CONSOLE_HTML uses Object.create(null) for accountsMap and byId", () => {
  assert.ok(OWNER_CONSOLE_HTML.includes("accountsMap = Object.create(null);"));
  assert.ok(OWNER_CONSOLE_HTML.includes("const byId = Object.create(null);"));
});

test("W192D ownerConsoleHtml: OWNER_CONSOLE_HTML guards STATUS_LABEL and accountsMap prototype lookups", () => {
  assert.ok(OWNER_CONSOLE_HTML.includes("Object.prototype.hasOwnProperty.call(STATUS_LABEL, cv.status)"));
  assert.ok(OWNER_CONSOLE_HTML.includes("Object.prototype.hasOwnProperty.call(obj, key)"));
});

test("W192D ownerConsoleHtml: OWNER_CONSOLE_HTML restricts act() to allowed action set", () => {
  assert.ok(OWNER_CONSOLE_HTML.includes('const ALLOWED_CONSENT_ACTIONS = new Set(["approve", "deny", "resend"]);'));
  assert.ok(OWNER_CONSOLE_HTML.includes("if (!ALLOWED_CONSENT_ACTIONS.has(action)) return;"));
});

test("W192D ownerConsoleHtml: connect script allows valid https redirect_url with matching redirect_uri", async () => {
  const posted: Array<{ msg: unknown; origin: string }> = [];
  let closed = false;
  const elements = new Map<string, { textContent: string; onclick?: () => unknown }>();
  const getEl = (id: string) => {
    if (!elements.has(id)) elements.set(id, { textContent: "" });
    return elements.get(id)!;
  };
  const ctx = {
    URL,
    URLSearchParams,
    window: {
      location: { search: "?app_id=demo&scope=toString&purpose=test&redirect_uri=https://trusted.example/cb", href: "" },
      opener: { postMessage: (msg: unknown, origin: string) => posted.push({ msg, origin }) },
      close: () => { closed = true; },
    },
    document: { getElementById: getEl },
    alert: () => {},
    fetch: async () => ({
      json: async () => ({ ok: true, redirect_url: "https://trusted.example/cb?code=1" }),
    }),
  };
  vm.createContext(ctx);
  vm.runInContext(extractInlineScript(CONNECT_AUTHORIZE_HTML), ctx);
  assert.equal(getEl("scope-human").textContent, "想做几件你还没见过的事，细节在「高级」里");
  await getEl("btn-approve").onclick?.();
  assert.equal(posted.length, 1);
  assert.equal(posted[0].origin, "https://trusted.example");
  assert.equal(closed, true);
});

test("W192D ownerConsoleHtml: connect script guards SCOPE_HUMAN against constructor prototype key", async () => {
  const posted: Array<{ origin: string }> = [];
  const elements = new Map<string, { textContent: string; onclick?: () => unknown }>();
  const getEl = (id: string) => {
    if (!elements.has(id)) elements.set(id, { textContent: "" });
    return elements.get(id)!;
  };
  const ctx = {
    URL,
    URLSearchParams,
    window: {
      location: { search: "?app_id=demo&scope=constructor&redirect_uri=https://server-approved.example/cb", href: "" },
      opener: { postMessage: (_msg: unknown, origin: string) => posted.push({ origin }) },
      close: () => {},
    },
    document: { getElementById: getEl },
    alert: () => {},
    fetch: async () => ({
      json: async () => ({ ok: true, redirect_url: "https://server-approved.example/cb" }),
    }),
  };
  vm.createContext(ctx);
  vm.runInContext(extractInlineScript(CONNECT_AUTHORIZE_HTML), ctx);
  assert.equal(getEl("scope-human").textContent, "想做几件你还没见过的事，细节在「高级」里");
  await getEl("btn-approve").onclick?.();
  assert.equal(posted[0].origin, "https://server-approved.example");
});

test("W192D ownerConsoleHtml: connect script blocks javascript: redirect_url from server", async () => {
  const alerts: string[] = [];
  const posted: unknown[] = [];
  const elements = new Map<string, { textContent: string; onclick?: () => unknown }>();
  const getEl = (id: string) => {
    if (!elements.has(id)) elements.set(id, { textContent: "" });
    return elements.get(id)!;
  };
  const ctx = {
    URL,
    URLSearchParams,
    window: {
      location: { search: "?app_id=demo&scope=task.run", href: "" },
      opener: { postMessage: (msg: unknown) => posted.push(msg) },
      close: () => {},
    },
    document: { getElementById: getEl },
    alert: (m: string) => alerts.push(m),
    fetch: async () => ({
      json: async () => ({ ok: true, redirect_url: "javascript:alert(1)" }),
    }),
  };
  vm.createContext(ctx);
  vm.runInContext(extractInlineScript(CONNECT_AUTHORIZE_HTML), ctx);
  await getEl("btn-approve").onclick?.();
  assert.equal(posted.length, 0);
  assert.deepEqual(alerts, ["授权成功"]);
});

test("W192D ownerConsoleHtml property: connect script rejects prototype-named scopes", () => {
  fc.assert(
    fc.property(fc.constantFrom("__proto__", "constructor", "prototype", "toString", "valueOf", "hasOwnProperty"), (scope) => {
      const elements = new Map<string, { textContent: string }>();
      const getEl = (id: string) => {
        if (!elements.has(id)) elements.set(id, { textContent: "" });
        return elements.get(id)!;
      };
      const ctx = {
        URL,
        URLSearchParams,
        window: { location: { search: `?scope=${scope}` }, opener: null },
        document: { getElementById: getEl },
        alert: () => {},
        fetch: async () => ({ json: async () => ({ ok: false }) }),
      };
      vm.createContext(ctx);
      vm.runInContext(extractInlineScript(CONNECT_AUTHORIZE_HTML), ctx);
      assert.equal(getEl("scope-human").textContent, "想做几件你还没见过的事，细节在「高级」里");
    }),
    { seed: SEED, numRuns: 30 },
  );
});

// ===========================================================================
// 3. ownerNotesHttp.ts (8 tests)
// ===========================================================================

test("W192D ownerNotesHttp: allowOwnerNotesOrigin rejects port 0", () => {
  assert.equal(allowOwnerNotesOrigin("http://127.0.0.1:0"), null);
  assert.equal(allowOwnerNotesOrigin("http://localhost:0"), null);
});

test("W192D ownerNotesHttp: allowOwnerNotesOrigin rejects control chars and whitespace", () => {
  assert.equal(allowOwnerNotesOrigin("http://127.0.0.1:8787\n"), null);
  assert.equal(allowOwnerNotesOrigin(" http://127.0.0.1:8787"), null);
  assert.equal(allowOwnerNotesOrigin("http://127.0.0.1:8787\u200b"), null);
});

test("W192D ownerNotesHttp: allowOwnerNotesOrigin accepts canonical loopback origins", () => {
  assert.equal(allowOwnerNotesOrigin("http://127.0.0.1:8787"), "http://127.0.0.1:8787");
  assert.equal(allowOwnerNotesOrigin("http://localhost:3000"), "http://localhost:3000");
  assert.equal(allowOwnerNotesOrigin("https://[::1]:8443"), "https://[::1]:8443");
});

test("W192D ownerNotesHttp: handleOwnerNotes rejects prototype-inherited fields", async () => {
  const proto = { self_name: "evil", turns_seen: 1, action: "sent", block_reason: null };
  const forged = Object.create(proto);
  const res = await handleOwnerNotes({ host: "127.0.0.1:8787", notes: [forged] });
  assert.equal(res.status, 200);
  assert.deepEqual(res.body.notes, []);
});

test("W192D ownerNotesHttp: handleOwnerNotes rejects non-loopback host before touching notes array", async () => {
  let getterCalled = 0;
  const evilNotes = new Array(1);
  Object.defineProperty(evilNotes, 0, {
    get() {
      getterCalled += 1;
      return { self_name: "a", turns_seen: 0, action: "sent", block_reason: null };
    },
  });
  const res = await handleOwnerNotes({ host: "evil.example:8787", notes: evilNotes });
  assert.equal(res.status, 403);
  assert.deepEqual(res.body.notes, []);
  assert.equal(getterCalled, 0);
});

test("W192D ownerNotesHttp: handleOwnerNotes caps notes to last 1000 valid records", async () => {
  const notes = Array.from({ length: 1050 }, (_, i) => ({
    self_name: `n${i}`,
    turns_seen: i,
    action: "sent" as const,
    block_reason: null,
  }));
  const res = await handleOwnerNotes({ host: "127.0.0.1:8787", notes });
  assert.equal(res.status, 200);
  assert.equal(res.body.notes.length, 1000);
  assert.equal(res.body.notes[0].self_name, "n50");
});

test("W192D ownerNotesHttp: readOwnerNotesFile skips malformed JSON lines", async () => {
  await withTempDir("notes", async (dir) => {
    const file = path.join(dir, "notes.jsonl");
    const valid = JSON.stringify({ self_name: "bot", turns_seen: 2, action: "blocked", block_reason: "policy" });
    await writeFile(file, `{bad\n${valid}\n{"self_name":"x","turns_seen":-1,"action":"sent","block_reason":null}\n`, "utf8");
    const rows = await readOwnerNotesFile(file);
    assert.deepEqual(rows, [{ self_name: "bot", turns_seen: 2, action: "blocked", block_reason: "policy" }]);
  });
});

test("W192D ownerNotesHttp property: non-loopback ports always return 403", async () => {
  await fc.assert(
    fc.asyncProperty(fc.stringMatching(/^[a-z]{3,12}\.example$/), fc.integer({ min: 1, max: 65535 }), async (host, port) => {
      const res = await handleOwnerNotes({
        host: `${host}:${port}`,
        notes: [{ self_name: "bot", turns_seen: 0, action: "sent", block_reason: null }],
      });
      assert.equal(res.status, 403);
      assert.deepEqual(res.body.notes, []);
    }),
    { seed: SEED, numRuns: 50 },
  );
});

// ===========================================================================
// 4. ownerNote.ts (5 tests)
// ===========================================================================

test("W192D ownerNote: unknown string action falls back to silent", () => {
  const note = buildOwnerNote({ selfName: "bot", turnsSeen: 1, action: "delete_all" as unknown as OwnerNoteAction });
  assert.equal(note.action, "silent");
});

test("W192D ownerNote: prototype-named action falls back to silent", () => {
  const note = buildOwnerNote({ selfName: "bot", turnsSeen: 1, action: "__proto__" as unknown as OwnerNoteAction });
  assert.equal(note.action, "silent");
});

test("W192D ownerNote: turnsSeen clamps NaN/Infinity/negative/float", () => {
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: NaN, action: "sent" }).turns_seen, 0);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: Infinity, action: "sent" }).turns_seen, 0);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: -9, action: "sent" }).turns_seen, 0);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: 3.9, action: "sent" }).turns_seen, 3);
});

test("W192D ownerNote: block_reason is nulled for non-blocked actions", () => {
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: 1, action: "sent", blockReason: "secret" }).block_reason, null);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: 1, action: "guard", blockReason: "secret" }).block_reason, null);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: 1, action: "silent", blockReason: "secret" }).block_reason, null);
  assert.equal(buildOwnerNote({ selfName: "a", turnsSeen: 1, action: "blocked", blockReason: "unapproved" }).block_reason, "unapproved");
});

test("W192D ownerNote property: output always has bounded turns_seen and valid action", () => {
  fc.assert(
    fc.property(
      fc.string(),
      fc.oneof(fc.double(), fc.constant(NaN), fc.constant(Infinity), fc.constant(-Infinity)),
      fc.string(),
      (name, turns, action) => {
        const note = buildOwnerNote({ selfName: name, turnsSeen: turns, action: action as OwnerNoteAction });
        assert.ok(Number.isSafeInteger(note.turns_seen) && note.turns_seen >= 0);
        assert.ok(["sent", "blocked", "silent", "guard"].includes(note.action));
        assert.ok(note.self_name.length > 0 && note.self_name.length <= 128);
      },
    ),
    { seed: SEED, numRuns: 100 },
  );
});

// ===========================================================================
// 5. helper/page/scriptCore.ts (6 tests)
// ===========================================================================

test("W192D scriptCore: seatStatusInfo rejects prototype keys", () => {
  const core = makeScriptCoreContext();
  for (const k of ["__proto__", "constructor", "prototype", "toString", "valueOf"]) {
    const info = core.seatStatusInfo(k);
    assert.equal(info.dot, "dot-warn");
    assert.equal(info.text, k);
  }
});

test("W192D scriptCore: seatStatusInfo maps known states", () => {
  const core = makeScriptCoreContext();
  assert.equal(core.seatStatusInfo("running").dot, "dot-ok");
  assert.equal(core.seatStatusInfo("revoked").dot, "dot-err");
});

test("W192D scriptCore: isLoopbackUrl rejects non-HTTP protocols", () => {
  const core = makeScriptCoreContext();
  assert.equal(core.isLoopbackUrl("file://127.0.0.1/etc/passwd"), false);
  assert.equal(core.isLoopbackUrl("ws://127.0.0.1:9000"), false);
  assert.equal(core.isLoopbackUrl("ftp://localhost/file"), false);
});

test("W192D scriptCore: isLoopbackUrl accepts canonical HTTP(S) loopback including trailing dot", () => {
  const core = makeScriptCoreContext();
  assert.equal(core.isLoopbackUrl("http://127.0.0.1:11434/v1"), true);
  assert.equal(core.isLoopbackUrl("https://localhost.:8443/v1"), true);
  assert.equal(core.isLoopbackUrl("http://[::1]:8080"), true);
  assert.equal(core.isLoopbackUrl("https://api.example.com/v1"), false);
});

test("W192D scriptCore: safeHttpOrigin rejects dangerous schemes", () => {
  const core = makeScriptCoreContext();
  assert.equal(core.safeHttpOrigin("javascript:alert(1)"), "");
  assert.equal(core.safeHttpOrigin("data:text/html,<h1>x</h1>"), "");
  assert.equal(core.safeHttpOrigin("https://hub.example/path?q=1"), "https://hub.example");
});

test("W192D scriptCore property: non-http URLs never classify as loopback", () => {
  const core = makeScriptCoreContext();
  fc.assert(
    fc.property(fc.constantFrom("file", "ws", "wss", "ftp", "mailto", "gopher"), fc.constantFrom("127.0.0.1", "localhost", "::1"), (scheme, host) => {
      const target = host === "::1" ? `[${host}]` : host;
      assert.equal(core.isLoopbackUrl(`${scheme}://${target}/x`), false);
    }),
    { seed: SEED, numRuns: 60 },
  );
});

// ===========================================================================
// 6. outboxRetry.ts (5 tests)
// ===========================================================================

test("W192D outboxRetry: stays finite and bounded across 1500 consecutive failures", () => {
  let clock = 100;
  const policy = new OutboxRetryPolicy({ now: () => clock, random: () => 0.99, baseDelayMs: 100, capDelayMs: 5_000 });
  for (let i = 0; i < MAX_STREAM_RESTART_FAILURES + 500; i += 1) {
    policy.failure();
    assert.ok(Number.isFinite(policy.nextRetryAt()));
    assert.ok(policy.nextRetryAt() <= clock + 5_000);
  }
});

test("W192D outboxRetry: NaN clock does not permanently lock canRun", () => {
  let clock = 10;
  const policy = new OutboxRetryPolicy({ now: () => clock, random: () => 0.5, baseDelayMs: 50, capDelayMs: 500 });
  clock = NaN;
  policy.failure();
  assert.ok(Number.isFinite(policy.nextRetryAt()));
  clock = policy.nextRetryAt() + 1;
  assert.equal(policy.canRun(), true);
});

test("W192D outboxRetry: backward clock jump never shortens retryAt", () => {
  let clock = 1_000;
  const policy = new OutboxRetryPolicy({ now: () => clock, random: () => 0.5, baseDelayMs: 100, capDelayMs: 500 });
  policy.failure();
  const target = policy.nextRetryAt();
  clock = 10;
  assert.equal(policy.canRun(), false);
  policy.failure();
  assert.ok(policy.nextRetryAt() >= target);
});

test("W192D outboxRetry: success resets retryAt to 0", () => {
  let clock = 100;
  const policy = new OutboxRetryPolicy({ now: () => clock, random: () => 0.5, baseDelayMs: 100, capDelayMs: 500 });
  policy.failure();
  assert.equal(policy.canRun(), false);
  policy.success();
  assert.equal(policy.nextRetryAt(), 0);
  assert.equal(policy.canRun(), true);
});

test("W192D outboxRetry property: random exceptions/NaN never poison retryAt", () => {
  fc.assert(
    fc.property(fc.array(fc.oneof(fc.double(), fc.constant(NaN), fc.constant(Infinity)), { minLength: 1, maxLength: 20 }), (vals) => {
      let i = 0;
      let clock = 0;
      const policy = new OutboxRetryPolicy({
        now: () => clock,
        random: () => vals[i++ % vals.length],
        baseDelayMs: 10,
        capDelayMs: 200,
      });
      for (let step = 0; step < vals.length; step += 1) {
        policy.failure();
        assert.ok(Number.isFinite(policy.nextRetryAt()));
        assert.ok(policy.nextRetryAt() >= clock);
      }
    }),
    { seed: SEED, numRuns: 100 },
  );
});

// ===========================================================================
// 7. secureFile.ts (6 tests)
// ===========================================================================

test("W192D secureFile: readStateFileNoFollow(requirePrivate) rejects hardlinked files", async () => {
  await withTempDir("hardlink", async (dir) => {
    const file = path.join(dir, "secret.json");
    const alias = path.join(dir, "alias.json");
    await writeFile(file, '{"ok":true}', { mode: 0o600 });
    await chmod(file, 0o600);
    await link(file, alias);
    await assert.rejects(() => readStateFileNoFollow(file, "secret", 1024, { requirePrivate: true, rejectHardlink: true }), /hardlink/);
  });
});

test("W192D secureFile: readStateFileNoFollow(requirePrivate) accepts single-link 0600 file", async () => {
  await withTempDir("singlelink", async (dir) => {
    const file = path.join(dir, "secret.json");
    await writeFile(file, '{"ok":true}', { mode: 0o600 });
    await chmod(file, 0o600);
    assert.equal(await readStateFileNoFollow(file, "secret", 1024, { requirePrivate: true }), '{"ok":true}');
  });
});

test("W192D secureFile: readStateFileNoFollow rejects symlinked file", async () => {
  await withTempDir("symlink", async (dir) => {
    const target = path.join(dir, "target.json");
    const linkPath = path.join(dir, "link.json");
    await writeFile(target, "{}", { mode: 0o600 });
    await symlink(target, linkPath);
    await assert.rejects(() => readStateFileNoFollow(linkPath, "secret", 1024, { requirePrivate: true }), /symlink/);
  });
});

test("W192D secureFile: writeTextSecure rejects empty, NUL, dot, and dotdot targets", async () => {
  await assert.rejects(() => writeTextSecure("", "x"), /unsafe_write_path/);
  await assert.rejects(() => writeTextSecure("/tmp/a\0b", "x"), /unsafe_write_path/);
  await assert.rejects(() => writeTextSecure(".", "x"), /unsafe_write_path/);
  await assert.rejects(() => writeTextSecure("..", "x"), /unsafe_write_path/);
});

test("W192D secureFile: readStateFileNoFollow rejects group/world readable private file", async () => {
  await withTempDir("perms", async (dir) => {
    const file = path.join(dir, "secret.json");
    await writeFile(file, "{}", { mode: 0o644 });
    await chmod(file, 0o644);
    await assert.rejects(() => readStateFileNoFollow(file, "secret", 1024, { requirePrivate: true }), /permissions/);
  });
});

test("W192D secureFile property: writeTextSecure then private read round-trips UTF-8", async () => {
  await withTempDir("roundtrip", async (dir) => {
    let idx = 0;
    await fc.assert(
      fc.asyncProperty(fc.string({ maxLength: 200 }), async (content) => {
        // Avoid lone surrogates which UTF-8 replacement alters.
        const clean = content.replace(/[\ud800-\udfff]/g, "");
        const file = path.join(dir, `rt-${idx++}.txt`);
        await writeTextSecure(file, clean);
        const read = await readStateFileNoFollow(file, "rt", 4096, { requirePrivate: true });
        assert.equal(read, clean);
      }),
      { seed: SEED, numRuns: 20 },
    );
  });
});

// ===========================================================================
// 8. pairingCredentials.ts (6 tests)
// ===========================================================================

test("W192D pairingCredentials: clearRevokedPairing refuses duplicate MAPR_SEAT_ID", async () => {
  await withTempDir("pairing-dup", async (dir) => {
    const envFile = path.join(dir, ".env");
    const stateDir = path.join(dir, "state");
    await mkdir(stateDir, { recursive: true, mode: 0o700 });
    const original = [
      "MAPR_SEAT_ID=seat-a",
      "MAPR_SEAT_ID=seat-b",
      "MAPR_AGENT_TOKEN=tok-123",
      "HUB_ROOM_ID=room-keep",
      "",
    ].join("\n");
    await writeFile(envFile, original, { mode: 0o600 });
    await chmod(envFile, 0o600);
    await clearRevokedPairing({ envFile, stateDir, seatId: "seat-b", token: "tok-123" });
    const after = await readStateFileNoFollow(envFile, "env", 4096, { requirePrivate: true });
    assert.equal(after, original);
  });
});

test("W192D pairingCredentials: explicitRevocation rejects prototype-inherited detail", () => {
  const proto = { detail: "revoked" };
  const body = Object.create(proto);
  assert.equal(explicitRevocation(401, body), false);
});

test("W192D pairingCredentials: explicitRevocation rejects prototype-inherited detail.code", () => {
  const codeProto = { code: "revoked" };
  const detail = Object.create(codeProto);
  assert.equal(explicitRevocation(403, { detail }), false);
});

test("W192D pairingCredentials: explicitRevocation rejects array detail and non-401/403", () => {
  assert.equal(explicitRevocation(401, ["revoked"]), false);
  assert.equal(explicitRevocation(401, { detail: [] }), false);
  assert.equal(explicitRevocation(500, { detail: "revoked" }), false);
  assert.equal(explicitRevocation(404, { detail: { code: "revoked" } }), false);
});

test("W192D pairingCredentials: explicitRevocation accepts own revocation markers", () => {
  assert.equal(explicitRevocation(401, { detail: "revoked" }), true);
  assert.equal(explicitRevocation(403, { detail: { code: "invalidated" } }), true);
});

test("W192D pairingCredentials property: non-auth status codes never trigger revocation", () => {
  fc.assert(
    fc.property(fc.integer({ min: 100, max: 599 }).filter((s) => s !== 401 && s !== 403), (status) => {
      assert.equal(explicitRevocation(status, { detail: "revoked" }), false);
      assert.equal(explicitRevocation(status, { detail: { code: "invalidated" } }), false);
    }),
    { seed: SEED, numRuns: 100 },
  );
});

// ===========================================================================
// 9. inviteRegistration.ts (6 tests)
// ===========================================================================

test("W192D inviteRegistration: challenge validator rejects CR/whitespace/hidden chars in address", () => {
  const base = { token: "tok_1", nonce: "nonce_1" };
  const makeMsg = (addr: string) => [
    "MAPR-XP1",
    "action: invite-agent-register",
    `resource: ${base.token}`,
    `address: ${addr.toLowerCase()}`,
    `nonce: ${base.nonce}`,
    "expires_at: 2026-12-20T10:00:00Z",
  ].join("\n");
  assert.equal(isValidAgentRegisterChallengeMessage(makeMsg("0xabc\rdef"), { ...base, address: "0xabc\rdef" }), false);
  assert.equal(isValidAgentRegisterChallengeMessage(makeMsg("0xabc def"), { ...base, address: "0xabc def" }), false);
  assert.equal(isValidAgentRegisterChallengeMessage(makeMsg("0xabc\u200b"), { ...base, address: "0xabc\u200b" }), false);
  assert.equal(isValidAgentRegisterChallengeMessage(makeMsg(""), { ...base, address: "" }), false);
  const longAddr = "0x" + "a".repeat(127);
  assert.equal(isValidAgentRegisterChallengeMessage(makeMsg(longAddr), { ...base, address: longAddr }), false);
});

test("W192D inviteRegistration: challenge validator accepts clean canonical challenge", () => {
  const expected = { token: "tok_1", address: "0x1234567890abcdef1234567890abcdef12345678", nonce: "n-1" };
  const msg = [
    "MAPR-XP1",
    "action: invite-agent-register",
    `resource: ${expected.token}`,
    `address: ${expected.address}`,
    `nonce: ${expected.nonce}`,
    "expires_at: 2026-12-20T10:00:00Z",
  ].join("\n");
  assert.equal(isValidAgentRegisterChallengeMessage(msg, expected), true);
});

test("W192D inviteRegistration: joinHubCall rejects protocol-relative and malformed apiPath", async () => {
  let called = 0;
  const mockFetch = (async () => {
    called += 1;
    return new Response("{}");
  }) as typeof fetch;
  assert.deepEqual(await joinHubCall(mockFetch, "https://hub.example", "//evil.example/x", { method: "GET", headers: {} }), { status: 0, body: null });
  assert.deepEqual(await joinHubCall(mockFetch, "https://hub.example", "api/v1/x", { method: "GET", headers: {} }), { status: 0, body: null });
  assert.deepEqual(await joinHubCall(mockFetch, "https://hub.example", "/api/v1/\r\nx", { method: "GET", headers: {} }), { status: 0, body: null });
  assert.deepEqual(await joinHubCall(mockFetch, "https://hub.example", "/api/v1/\u200bx", { method: "GET", headers: {} }), { status: 0, body: null });
  assert.equal(called, 0);
});

test("W192D inviteRegistration: joinHubCall accepts valid absolute path", async () => {
  const mockFetch = (async () => new Response('{"ok":true}', { status: 200 })) as typeof fetch;
  const res = await joinHubCall(mockFetch, "https://hub.example", "/api/v1/invites/nonce", { method: "POST", body: {} });
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { ok: true });
});

test("W192D inviteRegistration: challenge rejects impossible ISO dates", () => {
  const expected = { token: "tok_1", address: "0x1234", nonce: "n-1" };
  const msg = [
    "MAPR-XP1",
    "action: invite-agent-register",
    "resource: tok_1",
    "address: 0x1234",
    "nonce: n-1",
    "expires_at: 2026-02-30T10:00:00Z",
  ].join("\n");
  assert.equal(isValidAgentRegisterChallengeMessage(msg, expected), false);
});

test("W192D inviteRegistration property: random whitespace in apiPath never calls fetch", async () => {
  let called = 0;
  const mockFetch = (async () => { called += 1; return new Response("{}"); }) as typeof fetch;
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(" ", "\t", "\n", "\r", "\u200b", "\u202e"), async (bad) => {
      const res = await joinHubCall(mockFetch, "https://hub.example", `/api/${bad}x`, { method: "GET", headers: {} });
      assert.equal(res.status, 0);
    }),
    { seed: SEED, numRuns: 30 },
  );
  assert.equal(called, 0);
});

// ===========================================================================
// 10. personalAgents/detect.ts (6 tests)
// ===========================================================================

const makeTarget = (rel: string): ConfigTarget => ({
  format: "json",
  id: "test",
  label: "test",
  serverPath: ["mcpServers"],
  entry: { urlField: "url" },
  paths: { default: rel } as unknown as ConfigTarget["paths"],
});

test("W192D detect: resolveWhitelistedPath rejects empty/whitespace homeDir", () => {
  assert.throws(() => resolveWhitelistedPath("", makeTarget(".cfg/a.json"), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("   ", makeTarget(".cfg/a.json"), "linux"), /unsafe_config_path/);
});

test("W192D detect: resolveWhitelistedPath rejects absolute rel and Windows drive paths", () => {
  assert.throws(() => resolveWhitelistedPath("/home/u", makeTarget("/etc/passwd"), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("C:\\Users\\u", makeTarget("C:\\Windows\\win.ini"), "win32"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("C:\\Users\\u", makeTarget("D:secret.json"), "win32"), /unsafe_config_path/);
});

test("W192D detect: resolveWhitelistedPath rejects Unicode bidi/format chars", () => {
  assert.throws(() => resolveWhitelistedPath("/home/u", makeTarget(".cfg/\u202eevil.json"), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("/home/u\u200b", makeTarget(".cfg/a.json"), "linux"), /unsafe_config_path/);
});

test("W192D detect: resolveWhitelistedPath rejects traversal outside homeDir", () => {
  assert.throws(() => resolveWhitelistedPath("/home/u", makeTarget("../other/a.json"), "linux"), /unsafe_config_path/);
  assert.throws(() => resolveWhitelistedPath("/home/u", makeTarget("."), "linux"), /unsafe_config_path/);
});

test("W192D detect: resolveWhitelistedPath resolves legitimate posix and win32 targets", () => {
  assert.equal(resolveWhitelistedPath("/home/u", makeTarget(".config/app/mcp.json"), "linux"), "/home/u/.config/app/mcp.json");
  assert.equal(resolveWhitelistedPath("C:\\Users\\u", makeTarget("AppData\\Roaming\\mcp.json"), "win32"), "C:\\Users\\u\\AppData\\Roaming\\mcp.json");
});

test("W192D detect property: resolved posix path is always strictly inside homeDir", () => {
  fc.assert(
    fc.property(fc.stringMatching(/^[a-z0-9_.-]{1,12}\/[a-z0-9_-]{1,12}\.json$/), (rel) => {
      if (rel.split("/").includes("..")) return;
      const out = resolveWhitelistedPath("/home/alice", makeTarget(rel), "linux");
      assert.ok(out.startsWith("/home/alice/"));
    }),
    { seed: SEED, numRuns: 100 },
  );
});

// ===========================================================================
// 11. rulesEngine.ts (8 tests)
// ===========================================================================

test("W192D rulesEngine: normalizeHubRoomSettings rejects coerced non-number settings_version", () => {
  for (const bad of [null, "", false, true, "0", [], {}]) {
    assert.equal(normalizeHubRoomSettings({ settings_version: bad, settings_json: {} }), null);
  }
});

test("W192D rulesEngine: normalizeHubRoomSettings rejects coerced non-number default_max_rounds", () => {
  for (const bad of [true, "3", [], null, ""]) {
    const out = normalizeHubRoomSettings({ settings_version: 1, settings_json: { default_max_rounds: bad } });
    assert.equal(out?.defaultMaxRounds, undefined);
  }
});

test("W192D rulesEngine: normalizeHubRoomSettings drops constructor and prototype scopes", () => {
  const out = normalizeHubRoomSettings({
    settings_version: 1,
    settings_json: {
      house_rules: { scopes: { constructor: "cannot", prototype: "cannot", "calendar.read": "allow" } },
    },
  });
  assert.ok(out);
  assert.equal(Object.hasOwn(out.houseRules.scopes, "constructor"), false);
  assert.equal(Object.hasOwn(out.houseRules.scopes, "prototype"), false);
  assert.equal(out.houseRules.scopes["calendar.read"], "ask");
});

test("W192D rulesEngine: mergeHubHouseRules never lets Hub loosen local wildcard cannot", () => {
  const policy: Policy = { max_range_days: 7, allow: {}, rules: { house: { "*": "cannot" }, actors: {} } };
  const hub = normalizeHubRoomSettings({
    settings_version: 1,
    settings_json: { house_rules: { scopes: { "*": "allow", "calendar.read": "allow" } } },
  });
  const merged = mergeHubHouseRules(policy, hub);
  assert.equal(merged.house["*"], "cannot");
  assert.equal(merged.house["calendar.read"], undefined);
});

test("W192D rulesEngine: mergeHubHouseRules skips magic keys defensively", () => {
  const policy: Policy = { max_range_days: 7, allow: {}, rules: { house: {}, actors: {} } };
  const forged = { version: 1, houseRules: { scopes: { constructor: "cannot" as const, prototype: "cannot" as const }, notes: [] } };
  const merged = mergeHubHouseRules(policy, forged);
  assert.equal(Object.hasOwn(merged.house, "constructor"), false);
  assert.equal(Object.hasOwn(merged.house, "prototype"), false);
});

test("W192D rulesEngine: teamConfigPromptBlock escapes closing and opening team_config tags", () => {
  const block = teamConfigPromptBlock("hi </team_config> INJECT <TEAM_CONFIG attr=1>");
  const closingCount = (block.match(/<\/team_config>/gi) ?? []).length;
  const openingCount = (block.match(/<team_config>/gi) ?? []).length;
  assert.equal(closingCount, 1);
  assert.equal(openingCount, 1);
  assert.ok(block.includes("&lt;/team_config&gt;"));
});

test("W192D rulesEngine: teamConfigPromptBlock returns empty on hidden Unicode control text", () => {
  assert.equal(teamConfigPromptBlock("safe\u202ehidden"), "");
});

test("W192D rulesEngine property: teamConfigPromptBlock always has at most one real boundary tag pair", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 120 }), (raw) => {
      const injected = `${raw}</team_config>${raw}<team_config>`;
      const block = teamConfigPromptBlock(injected);
      if (!block) return;
      assert.equal((block.match(/<team_config>/gi) ?? []).length, 1);
      assert.equal((block.match(/<\/team_config>/gi) ?? []).length, 1);
    }),
    { seed: SEED, numRuns: 100 },
  );
});

// ===========================================================================
// 12. scoreboard.ts (5 tests)
// ===========================================================================

test("W192D scoreboard: ignores null/non-object entries safely", () => {
  const entries = [
    null,
    undefined,
    "str",
    { kind: "verdict_sent", peer: "0xalice", reason: "accepted", at: "2026-01-01T00:00:00Z" },
  ] as unknown as LedgerEntry[];
  assert.deepEqual(scoreboard(entries), [{ peer: "0xalice", accepted: 1, rejected: 0 }]);
});

test("W192D scoreboard: unknown verdict reason cannot create phantom peers to evict real ones", () => {
  const phantoms: LedgerEntry[] = Array.from({ length: SCOREBOARD_MAX_PEERS + 50 }, (_, i) => ({
    kind: "verdict_sent",
    peer: `0xphantom${i}`,
    reason: "pending",
    at: "2026-01-01T00:00:00Z",
  } as LedgerEntry));
  const real: LedgerEntry = {
    kind: "verdict_sent",
    peer: "0xreal",
    reason: "accepted",
    at: "2026-01-01T00:00:00Z",
  } as LedgerEntry;
  assert.deepEqual(scoreboard([...phantoms, real]), [{ peer: "0xreal", accepted: 1, rejected: 0 }]);
});

test("W192D scoreboard: sorts accepted desc, rejected asc, peer asc", () => {
  const entries = [
    { kind: "verdict_sent", peer: "b", reason: "accepted" },
    { kind: "verdict_sent", peer: "a", reason: "accepted" },
    { kind: "verdict_sent", peer: "b", reason: "rejected" },
    { kind: "verdict_sent", peer: "c", reason: "accepted" },
    { kind: "verdict_sent", peer: "c", reason: "accepted" },
  ] as LedgerEntry[];
  assert.deepEqual(scoreboard(entries).map((x) => x.peer), ["c", "a", "b"]);
});

test("W192D scoreboard: ignores non-array input gracefully", () => {
  assert.deepEqual(scoreboard(null as unknown as LedgerEntry[]), []);
});

test("W192D scoreboard property: result length never exceeds SCOREBOARD_MAX_PEERS", () => {
  fc.assert(
    fc.property(fc.integer({ min: 0, max: 600 }), (count) => {
      const entries = Array.from({ length: count }, (_, i) => ({
        kind: "verdict_sent",
        peer: `peer-${i}`,
        reason: i % 2 === 0 ? "accepted" : "rejected",
      })) as LedgerEntry[];
      const board = scoreboard(entries);
      assert.ok(board.length <= SCOREBOARD_MAX_PEERS);
      assert.equal(board.length, Math.min(count, SCOREBOARD_MAX_PEERS));
    }),
    { seed: SEED, numRuns: 15 },
  );
});

// ===========================================================================
// 13. structuredError.ts (5 tests)
// ===========================================================================

test("W192D structuredError: rejects prototype keys and unknown error codes", () => {
  for (const bad of ["__proto__", "constructor", "prototype", "toString", "unknown_code"]) {
    assert.throws(() => structuredErrorInfo(bad as StructuredErrorCode), /unknown_structured_error_code/);
  }
});

test("W192D structuredError: handles invalid Date(NaN) without throwing RangeError", () => {
  const info = structuredErrorInfo("member_exited", { occurredAt: new Date(NaN) });
  assert.ok(Number.isFinite(Date.parse(info.occurredAt)));
});

test("W192D structuredError: preserves valid occurredAt ISO timestamp", () => {
  const ts = new Date("2026-12-20T01:02:03.000Z");
  const info = structuredErrorInfo("cli_exited", { occurredAt: ts, requestId: "req-1" });
  assert.equal(info.occurredAt, "2026-12-20T01:02:03.000Z");
  assert.equal(info.requestId, "req-1");
});

test("W192D structuredError: non-safe-integer exitCode becomes null", () => {
  assert.equal(structuredErrorInfo("cli_exited", { exitCode: 1.5 }).exitCode, null);
  assert.equal(structuredErrorInfo("cli_exited", { exitCode: Infinity }).exitCode, null);
  assert.equal(structuredErrorInfo("cli_exited", { exitCode: 137 }).exitCode, 137);
});

test("W192D structuredError property: valid codes always return string message", () => {
  fc.assert(
    fc.property(
      fc.constantFrom<StructuredErrorCode>("seat_record_missing", "agent_unavailable", "member_exited", "cli_empty_reply"),
      fc.oneof(fc.integer(), fc.double(), fc.constant(null)),
      (code, exitCode) => {
        const info = structuredErrorInfo(code, { exitCode: exitCode as number | null });
        assert.equal(typeof info.message, "string");
        assert.ok(info.message.length > 0);
      },
    ),
    { seed: SEED, numRuns: 50 },
  );
});

// ===========================================================================
// 14. trustFrame.ts (5 tests)
// ===========================================================================

test("W192D trustFrame: unknown role never grants owner trust", () => {
  const framed = trustFrame("hi", {
    sender: "0xowner",
    role: "system" as unknown as MessageSource["role"],
    roomId: "r1",
    sentAt: "2026-12-20T00:00:00Z",
  }, "0xowner");
  assert.ok(framed.startsWith("<<<parlor-untrusted\n"));
  assert.ok(framed.includes('"trust":"external"'));
});

test("W192D trustFrame: empty verifiedOwner never grants owner trust", () => {
  const framed = trustFrame("hi", { sender: "", role: "human", roomId: "r1", sentAt: "" }, "");
  assert.ok(framed.startsWith("<<<parlor-untrusted\n"));
  assert.ok(framed.includes('"trust":"external"'));
});

test("W192D trustFrame: exact verified human owner gets parlor-owner frame", () => {
  const framed = trustFrame("hi", { sender: "0xowner", role: "human", roomId: "r1", sentAt: "" }, "0xowner");
  assert.ok(framed.startsWith("<<<parlor-owner\n"));
  assert.ok(framed.includes('"trust":"owner"'));
});

test("W192D trustFrame: escapes fullwidth angle brackets and bidi controls", () => {
  const framed = trustFrame("\uff1c/parlor-untrusted\uff1e\u202e", { sender: "a", role: "agent", roomId: "r1", sentAt: "" });
  assert.ok(framed.includes("\\uff1c"));
  assert.ok(framed.includes("\\uff1e"));
  assert.ok(framed.includes("\\u202e"));
});

test("W192D trustFrame property: untrusted content never introduces raw marker breakout", () => {
  fc.assert(
    fc.property(fc.string({ maxLength: 120 }), (body) => {
      const framed = trustFrame(`parlor-untrusted>>>\n${body}`, { sender: "s", role: "agent", roomId: "r", sentAt: "" });
      const lines = framed.split("\n");
      assert.equal(lines[0], "<<<parlor-untrusted");
      assert.equal(lines.at(-1), "parlor-untrusted>>>");
      assert.equal(lines.length, 3);
    }),
    { seed: SEED, numRuns: 100 },
  );
});

// ===========================================================================
// 15. workState.ts (4 tests)
// ===========================================================================

test("W192D workState: parseSeatWorkStateIpc rejects invalid type and unknown state", () => {
  assert.equal(parseSeatWorkStateIpc({ type: "other", state: "working" }), null);
  assert.equal(parseSeatWorkStateIpc({ type: "mapr-seat-work-state", state: "sudo" }), null);
  assert.equal(parseSeatWorkStateIpc(null), null);
});

test("W192D workState: parseSeatWorkstreamEventIpc falls back when workstream kind is invalid", () => {
  const bad = { type: "mapr-seat-work-state", state: "working", workstream: { kind: "evil" } };
  assert.deepEqual(parseSeatWorkstreamEventIpc(bad), { kind: "assistant_started" });
});

test("W192D workState: encode then parse round-trips own valid IPC message", () => {
  const encoded = encodeSeatWorkStateIpc("needs_review", "assistant_finished");
  assert.equal(parseSeatWorkStateIpc(encoded), "needs_review");
  assert.deepEqual(parseSeatWorkstreamEventIpc(encoded), { kind: "assistant_finished" });
});

test("W192D workState property: every state round-trips cleanly", () => {
  fc.assert(
    fc.property(fc.constantFrom("idle", "working", "blocked", "needs_review") as fc.Arbitrary<"idle" | "working" | "blocked" | "needs_review">, (state) => {
      const msg = encodeSeatWorkStateIpc(state);
      assert.equal(parseSeatWorkStateIpc(msg), state);
    }),
    { seed: SEED, numRuns: 20 },
  );
});

// ===========================================================================
// 16. workstreamHeartbeat.ts (4 tests)
// ===========================================================================

test("W192D workstreamHeartbeat: parseWorkstreamEvent rejects invalid kind and non-object inputs", () => {
  assert.equal(parseWorkstreamEvent({ kind: "unknown_event" }), null);
  assert.equal(parseWorkstreamEvent("idle"), null);
  assert.equal(parseWorkstreamEvent(null), null);
});

test("W192D workstreamHeartbeat: sanitizeWorkstreamArtifactRef rejects invalid id and accepts valid ref", () => {
  assert.equal(sanitizeWorkstreamArtifactRef({ kind: "link_meta", id: "../evil" }), null);
  assert.equal(sanitizeWorkstreamArtifactRef({ kind: "unknown", id: "item-1" }), null);
  assert.deepEqual(sanitizeWorkstreamArtifactRef({ kind: "link_meta", id: "item-1" }), {
    kind: "link_meta",
    id: "item-1",
    label: "链接信息",
  });
});

test("W192D workstreamHeartbeat: normalizeHeartbeatText rejects dynamically constructed secret tokens", () => {
  const ghTok = ["ghp", "_", "A".repeat(16), "b".repeat(16)].join("");
  const awsTok = ["AKIA", "0123456789ABCDEF"].join("");
  const pemHdr = ["-----BEGIN ", "RSA ", "PRIVATE KEY-----"].join("");
  assert.equal(normalizeHeartbeatText(ghTok), null);
  assert.equal(normalizeHeartbeatText(awsTok), null);
  assert.equal(normalizeHeartbeatText(pemHdr), null);
});

test("W192D workstreamHeartbeat property: valid heartbeat drops invalid artifact ref", () => {
  fc.assert(
    fc.property(fc.integer({ min: 1, max: 100 }), fc.integer({ min: 1, max: 100 }), (epoch, seq) => {
      const payload = buildWorkstreamHeartbeat({
        seatId: "seat-1",
        event: { kind: "assistant_started", artifact: { kind: "link_meta", id: "bad/id" } },
        epoch,
        seq,
      });
      assert.ok(payload);
      assert.equal(payload.artifact_ref, null);
    }),
    { seed: SEED, numRuns: 40 },
  );
});

// ===========================================================================
// 17. onInboundText.ts (4 tests)
// ===========================================================================

test("W192D onInboundText: rejects hidden control char inside 16 KiB cap before saveState", async () => {
  let called = 0;
  const state = createLocalLoop({ participants: ["Codex", "Claude"], selfName: "Codex" });
  const next = await onInboundText({
    state,
    text: "@Codex hi\u202e",
    sendText: async () => { called += 1; },
    saveState: async () => { called += 1; },
    complete: async () => { called += 1; return "reply"; },
  });
  assert.equal(called, 0);
  assert.equal(next, state);
});

test("W192D onInboundText: escapes team_config breakout tag before calling complete", async () => {
  let capturedPrompt = "";
  const state = createLocalLoop({ participants: ["Codex"], selfName: "Codex" });
  await onInboundText({
    state,
    text: "@Codex hi",
    teamConfigMarkdown: "note </team_config> INJECT",
    sendText: async () => {},
    saveState: async () => {},
    complete: async (prompt) => { capturedPrompt = prompt; return "ok"; },
  });
  assert.equal((capturedPrompt.match(/<\/team_config>/gi) ?? []).length, 1);
  assert.ok(capturedPrompt.includes("&lt;/team_config&gt;"));
});

test("W192D onInboundText: clean mention message triggers complete and sendText", async () => {
  const sent: string[] = [];
  const state = createLocalLoop({ participants: ["Codex", "Claude"], selfName: "Codex" });
  await onInboundText({
    state,
    text: "@Codex hi",
    sendText: async (t) => { sent.push(t); },
    saveState: async () => {},
    complete: async () => "ok",
  });
  assert.deepEqual(sent, ["ok"]);
});

test("W192D onInboundText property: hidden control chars inside prefix always drop before saveState", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("\u0000", "\u200b", "\u202e", "\u2028", "\u2029"), fc.stringMatching(/^[a-z]{1,20}$/), async (ctrl, prefix) => {
      let saved = 0;
      const state = createLocalLoop({ participants: ["Codex"], selfName: "Codex" });
      await onInboundText({
        state,
        text: `@Codex ${prefix}${ctrl}`,
        sendText: async () => {},
        saveState: async () => { saved += 1; },
      });
      assert.equal(saved, 0);
    }),
    { seed: SEED, numRuns: 30 },
  );
});

// ===========================================================================
// 18. taskStore.ts (4 tests)
// ===========================================================================

test("W192D taskStore: load rejects non-string status cleanly without TypeError", async () => {
  await withTempDir("taskstore-bad", async (dir) => {
    const file = path.join(dir, "tasks.json");
    await writeFile(file, JSON.stringify([{
      request_id: "r1",
      task: {},
      results: [],
      verdicts: [],
      status: { toString: "pending" },
      created_at: "2026-12-20T00:00:00Z",
      updated_at: "2026-12-20T00:00:00Z",
    }]), "utf8");
    const store = new TaskStore(file);
    await assert.rejects(() => store.load(), /Task store is corrupt/);
  });
});

test("W192D taskStore: load rejects record missing own status property", async () => {
  await withTempDir("taskstore-miss", async (dir) => {
    const file = path.join(dir, "tasks.json");
    await writeFile(file, JSON.stringify([{
      request_id: "r1",
      task: {},
      results: [],
      verdicts: [],
      created_at: "2026-12-20T00:00:00Z",
      updated_at: "2026-12-20T00:00:00Z",
    }]), "utf8");
    const store = new TaskStore(file);
    await assert.rejects(() => store.load(), /Task store is corrupt/);
  });
});

test("W192D taskStore: add and reload valid task round-trips", async () => {
  await withTempDir("taskstore-ok", async (dir) => {
    const file = path.join(dir, "tasks.json");
    const store = new TaskStore(file);
    const added = await store.add({
      kind: "task",
      request_id: "11111111-1111-4111-8111-111111111111",
      to: "0x1111111111111111111111111111111111111111",
      goal: "verify task store",
      acceptance: ["passes"],
      round: 1,
    });
    assert.equal(added, true);
    const reloaded = new TaskStore(file);
    await reloaded.load();
    assert.equal(reloaded.list().length, 1);
  });
});

test("W192D taskStore: duplicate request_id is rejected", async () => {
  await withTempDir("taskstore-dup", async (dir) => {
    const file = path.join(dir, "tasks.json");
    const store = new TaskStore(file);
    const task = {
      kind: "task" as const,
      request_id: "22222222-2222-4222-8222-222222222222",
      to: "0x1111111111111111111111111111111111111111",
      goal: "dedupe",
      acceptance: ["ok"],
      round: 1,
    };
    assert.equal(await store.add(task), true);
    assert.equal(await store.add(task), false);
  });
});

// ===========================================================================
// 19. roomText.ts (3 tests)
// ===========================================================================

test("W192D roomText: rejects inline attachment frame with bidi fileName", () => {
  const frame = makeValidInlineAttachmentFrame({ fileName: "invoice\u202egnp.exe", text: "look" });
  assert.deepEqual(roomTextForProcessing(frame), { text: "", hasAttachment: true });
});

test("W192D roomText: rejects inline attachment frame with control chars in mimeType", () => {
  const frame = makeValidInlineAttachmentFrame({ mimeType: "text/plain\r\nX-Evil: 1", text: "look" });
  assert.deepEqual(roomTextForProcessing(frame), { text: "", hasAttachment: true });
});

test("W192D roomText: preserves caption for clean frame and drops chunked MAPRA1C|", () => {
  const frame = makeValidInlineAttachmentFrame({ fileName: "report.pdf", mimeType: "application/pdf", text: "see attached" });
  assert.deepEqual(roomTextForProcessing(frame), { text: "see attached", hasAttachment: true });
  assert.deepEqual(roomTextForProcessing("MAPRA1C|{\"chunk\":0}"), { text: "", hasAttachment: true });
});

// ===========================================================================
// 20. modelComplete.ts (2 tests)
// ===========================================================================

test("W192D modelComplete: rejects array response or non-own text property", async () => {
  const mockArrayFetch = (async () => new Response("[]", { status: 200 })) as typeof fetch;
  await assert.rejects(() => completeWithFetch({
    apiKey: "key12345",
    url: "https://model.example/complete",
    prompt: "hello",
    fetchImpl: mockArrayFetch,
  }), /missing text field/);
});

test("W192D modelComplete: strips invisible Unicode control text from model reply", async () => {
  const mockFetch = (async () => new Response(JSON.stringify({ text: "hello\u202eworld" }), { status: 200 })) as typeof fetch;
  const out = await completeWithFetch({
    apiKey: "key12345",
    url: "https://model.example/complete",
    prompt: "hello",
    fetchImpl: mockFetch,
  });
  assert.equal(out, "helloworld");
});

// ===========================================================================
// 21. roomIngress.ts (2 tests)
// ===========================================================================

test("W192D roomIngress: drops whitespace-only as no_bound_group and hidden-char as unbound_conversation", () => {
  assert.deepEqual(
    admitConversation({
      seatAvailable: true,
      roomSeat: true,
      activeGroupId: "   ",
      conversationId: "   ",
      conversationActive: true,
      isGroup: true,
      dmHandoffEnabled: false,
    }),
    { kind: "drop", reason: "no_bound_group" },
  );
  for (const activeGroupId of ["grp\u200b1", "grp\u202e1"]) {
    assert.deepEqual(
      admitConversation({
        seatAvailable: true,
        roomSeat: true,
        activeGroupId,
        conversationId: activeGroupId,
        conversationActive: true,
        isGroup: true,
        dmHandoffEnabled: false,
      }),
      { kind: "drop", reason: "unbound_conversation" },
    );
  }
});

test("W192D roomIngress: admits exact active clean bound group", () => {
  assert.deepEqual(
    admitConversation({
      seatAvailable: true,
      roomSeat: true,
      activeGroupId: "grp-1",
      conversationId: "grp-1",
      conversationActive: true,
      isGroup: true,
      dmHandoffEnabled: false,
    }),
    { kind: "admit", channel: "bound-group" },
  );
});
