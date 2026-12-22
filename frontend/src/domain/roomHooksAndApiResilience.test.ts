import { afterEach, describe, expect, it, vi } from "vitest";
import {
  buildDecisionLockKey,
  buildPaginatedUrl,
  buildSeatLockKey,
  clampMonotonicWindow,
  clampPageLimit,
  computeRetryDelayMs,
  createIdempotentActionLock,
  createRequestSequenceGuard,
  dedupeByIdStable,
  dedupeSenderOptions,
  encodePathSegment,
  FORBIDDEN_OBJECT_KEYS,
  formatPlainErrorMessage,
  hasInvalidatedRoomContext,
  hasSecretLeak,
  hasTechnicalJargon,
  isAbortError,
  isCurrentRequestSeq,
  isNonRetryableInviteStatus,
  isPlainObject,
  isRetryableHttpStatus,
  isSafeObjectKey,
  isSafeRedirectTarget,
  isScopedStateMatch,
  mapApiErrorToPlainChinese,
  maskAddress,
  mergeChecklistOutbox,
  mergePaginatedItems,
  mergeRoomSummariesSafe,
  mergeUniqueRevocations,
  mergeWorkStateSummaries,
  normalizeChatMessageList,
  normalizeRoomIdParam,
  normalizeSeatWorkStatePatch,
  redactSensitiveErrorText,
  resolveScopedValue,
  runWithActionLock,
  safeArray,
  safeNonNegativeInt,
  safeNullableString,
  safeOwnEntries,
  safeTrimmedString,
  sanitizeChecklistDedupeKey,
  sanitizeCursor,
  sanitizeStringRecord,
  sanitizeUserFacingJargon,
  shouldAcceptAsyncResult,
  shouldRunSyncTick,
  stripPrototypeKeys,
  summarizeErrorForDisplay,
  toSafeRecord,
  validateNextCursor,
} from "./roomHooksAndApiResilience";
import { fetchAgents, formatAgentsLoadError } from "../lib/api/agents";
import { getGlobalApprovals } from "../lib/api/approvals";
import { fetchAuthProviders, login } from "../lib/api/auth";
import { formatHomeSummaryError, getHomeSummary } from "../lib/api/home";
import { bindXmtpGroup, createRoom, fetchRooms, formatRoomIoError } from "../lib/api/io";
import { fetchMessages, searchMessages } from "../lib/api/messages";
import { nextRoomCursor, paginatedRoomUrl, roomPageUrl } from "../lib/api/pagination";
import { fetchRoomBootstrap, RoomBootstrapError } from "../lib/api/roomBootstrap";
import { fetchSharedRoomMessages, formatSharedLinkError, SharedLinkError } from "../lib/api/shared";
import { ApiError, classifyApiError, readLocalError, toPlainApiErrorMessage } from "../lib/apiError";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("prototype-key safety and object helpers", () => {
  it.each(["__proto__", "constructor", "prototype", ""])("rejects forbidden object key %j", (key) => {
    expect(isSafeObjectKey(key)).toBe(false);
    expect(FORBIDDEN_OBJECT_KEYS.has("__proto__")).toBe(true);
  });

  it.each(["id", "room-1", "name", "room_summary", "0", "中文键"])("accepts safe key %j", (key) => {
    expect(isSafeObjectKey(key)).toBe(true);
  });

  it.each([null, undefined, 0, 1, "str", true, [], () => {}])("isPlainObject rejects %j", (value) => {
    expect(isPlainObject(value)).toBe(false);
  });

  it("isPlainObject accepts ordinary objects and Object.create(null)", () => {
    expect(isPlainObject({})).toBe(true);
    expect(isPlainObject({ a: 1 })).toBe(true);
    expect(isPlainObject(Object.create(null))).toBe(true);
  });

  it("toSafeRecord strips prototype pollution keys from parsed JSON", () => {
    const raw = JSON.parse('{"room":"r1","__proto__":{"polluted":true},"constructor":"bad","prototype":"worse"}') as unknown;
    const cleaned = toSafeRecord(raw);
    expect(cleaned).toEqual({ room: "r1" });
    expect(Object.prototype.hasOwnProperty.call(cleaned, "__proto__")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(cleaned, "constructor")).toBe(false);
    expect(Object.prototype.hasOwnProperty.call(cleaned, "prototype")).toBe(false);
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
  });

  it.each([null, undefined, [], "text", 42, false])("toSafeRecord returns {} for %j", (value) => {
    expect(toSafeRecord(value)).toEqual({});
  });

  it("stripPrototypeKeys drops only forbidden keys while keeping valid fields", () => {
    const raw = JSON.parse('{"ok":true,"count":3,"__proto__":{"x":1}}') as Record<string, unknown>;
    expect(stripPrototypeKeys(raw)).toEqual({ ok: true, count: 3 });
  });

  it("safeOwnEntries skips forbidden keys and handles null/arrays", () => {
    const raw = JSON.parse('{"a":1,"__proto__":{"x":1},"b":2,"constructor":3}') as Record<string, unknown>;
    expect(safeOwnEntries(raw)).toEqual([["a", 1], ["b", 2]]);
    expect(safeOwnEntries(null)).toEqual([]);
    expect(safeOwnEntries(undefined)).toEqual([]);
  });

  it("sanitizeStringRecord keeps only string entries with safe keys", () => {
    const raw = JSON.parse('{"a":"ok","b":123,"c":null,"__proto__":{"x":"bad"},"d":"yes"}') as unknown;
    expect(sanitizeStringRecord(raw)).toEqual({ a: "ok", d: "yes" });
    expect(sanitizeStringRecord(["a"])).toEqual({});
    expect(sanitizeStringRecord(null)).toEqual({});
  });

  it("mergeRoomSummariesSafe ignores prototype keys and non-object entries", () => {
    const target: Record<string, Record<string, unknown>> = { r1: { room_id: "r1" } };
    const incoming = JSON.parse('{"r2":{"room_id":"r2"},"bad":"nope","__proto__":{"evil":true},"constructor":{"bad":1}}') as unknown;
    const merged = mergeRoomSummariesSafe(target, incoming);
    expect(merged).toEqual({ r1: { room_id: "r1" }, r2: { room_id: "r2" } });
    expect(({} as Record<string, unknown>).evil).toBeUndefined();
  });

  it("mergeRoomSummariesSafe returns target unchanged when incoming is malformed", () => {
    const target: Record<string, Record<string, unknown>> = { r1: { room_id: "r1" } };
    expect(mergeRoomSummariesSafe(target, null)).toBe(target);
    expect(mergeRoomSummariesSafe(target, [])).toBe(target);
    expect(mergeRoomSummariesSafe(target, "bad")).toBe(target);
  });
});

describe("safe primitive normalizers", () => {
  it.each([null, undefined, "nope", 123, {}])("safeArray returns [] for %j", (input) => {
    expect(safeArray(input)).toEqual([]);
  });

  it("safeArray clones arrays and applies optional guard", () => {
    const src = [1, "a", 2, null, 3];
    const copied = safeArray(src);
    expect(copied).toEqual(src);
    expect(copied).not.toBe(src);
    expect(safeArray(src, (item): item is number => typeof item === "number")).toEqual([1, 2, 3]);
  });

  it.each([
    ["  hello  ", "", "hello"],
    ["   ", "fallback", "fallback"],
    [null, "fb", "fb"],
    [123, "fb", "fb"],
    ["", "fb", "fb"],
  ])("safeTrimmedString(%j, %j) => %j", (value, fallback, expected) => {
    expect(safeTrimmedString(value, fallback)).toBe(expected);
  });

  it.each([
    ["ok", "ok"],
    ["", ""],
    [null, null],
    [undefined, null],
    [42, null],
    [{}, null],
  ])("safeNullableString(%j) => %j", (value, expected) => {
    expect(safeNullableString(value)).toBe(expected);
  });

  it.each([
    [0, 0, 0],
    [5, 0, 5],
    [3.9, 0, 3],
    [-1, 7, 7],
    [Number.NaN, 2, 2],
    [Number.POSITIVE_INFINITY, 4, 4],
    ["10", 1, 1],
    [null, 9, 9],
  ])("safeNonNegativeInt(%j, %j) => %j", (value, fallback, expected) => {
    expect(safeNonNegativeInt(value, fallback)).toBe(expected);
  });
});

describe("URL, room id, cursor, and page limit sanitization", () => {
  it.each([
    ["room-1", "room-1"],
    ["  room_abc.2  ", "room_abc.2"],
    ["房间-1", "房间-1"],
  ])("normalizeRoomIdParam accepts %j", (input, expected) => {
    expect(normalizeRoomIdParam(input)).toBe(expected);
  });

  it.each([
    "",
    "   ",
    null,
    undefined,
    ".",
    "..",
    "a/b",
    "a\\b",
    "a?b",
    "a#b",
    "a\nb",
    "a\u0000b",
    "a\u202eb",
    "x".repeat(129),
  ])("normalizeRoomIdParam rejects %j", (input) => {
    expect(normalizeRoomIdParam(input)).toBeNull();
  });

  it("encodePathSegment encodes safe values and throws on traversal/control", () => {
    expect(encodePathSegment("room-1")).toBe("room-1");
    expect(encodePathSegment("a/b?c=1")).toBe("a%2Fb%3Fc%3D1");
    expect(() => encodePathSegment("")).toThrow("路径参数无效");
    expect(() => encodePathSegment("..")).toThrow("路径参数无效");
    expect(() => encodePathSegment(".")).toThrow("路径参数无效");
    expect(() => encodePathSegment("bad\u0000id", "房间编号")).toThrow("房间编号无效");
  });

  it.each([
    ["/", true],
    ["/rooms/r1", true],
    ["/rooms/r1?tab=tasks#top", true],
    ["//evil.example", false],
    ["/\\evil.example", false],
    ["https://evil.example", false],
    ["javascript:alert(1)", false],
    ["rooms/r1", false],
    ["/ok\nLocation: evil", false],
    ["", false],
  ])("isSafeRedirectTarget(%j) => %j", (target, expected) => {
    expect(isSafeRedirectTarget(target)).toBe(expected);
  });

  it.each([
    ["cur-1", "cur-1"],
    ["  a/b  ", "a/b"],
    ["", undefined],
    ["   ", undefined],
    [null, undefined],
    [123, undefined],
    ["bad\u0007cur", undefined],
    ["c".repeat(513), undefined],
  ])("sanitizeCursor(%j) => %j", (raw, expected) => {
    expect(sanitizeCursor(raw)).toBe(expected);
  });

  it.each([
    [50, 50, 1, 200, 50],
    [0, 50, 1, 200, 1],
    [-10, 50, 1, 200, 1],
    [999, 50, 1, 200, 200],
    [Number.NaN, 25, 1, 200, 25],
    [Number.POSITIVE_INFINITY, 25, 1, 200, 25],
    [12.8, 50, 1, 200, 12],
    ["20", 30, 1, 200, 30],
    [undefined, 40, 10, 100, 40],
  ])("clampPageLimit(%j, %j, %j, %j) => %j", (raw, fallback, min, max, expected) => {
    expect(clampPageLimit(raw, fallback, min, max)).toBe(expected);
  });

  it("buildPaginatedUrl handles cursor, limit, query, and existing query strings", () => {
    expect(buildPaginatedUrl("/api/v1/rooms")).toBe("/api/v1/rooms");
    expect(buildPaginatedUrl("/api/v1/rooms", { cursor: "a/b" })).toBe("/api/v1/rooms?cursor=a%2Fb");
    expect(buildPaginatedUrl("/api/v1/rooms", { limit: 999 })).toBe("/api/v1/rooms?limit=200");
    expect(buildPaginatedUrl("/api/v1/rooms?active=true", { cursor: "c1", limit: -5 })).toBe(
      "/api/v1/rooms?active=true&cursor=c1&limit=1",
    );
    expect(buildPaginatedUrl("/api/v1/search", { query: { q: "  你好  ", skip: "", bad: null, n: Number.NaN } })).toBe(
      "/api/v1/search?q=%E4%BD%A0%E5%A5%BD",
    );
    expect(buildPaginatedUrl("/api/v1/rooms", { query: JSON.parse('{"__proto__":{"x":"1"},"ok":true}') })).toBe(
      "/api/v1/rooms?ok=true",
    );
  });
});

describe("pagination cursor, dedupe merge, and monotonic windows", () => {
  it("validateNextCursor returns done when has_more is not true", () => {
    const seen = new Set<string>();
    expect(validateNextCursor(null, seen)).toEqual({ kind: "done" });
    expect(validateNextCursor({}, seen)).toEqual({ kind: "done" });
    expect(validateNextCursor({ has_more: false, next_cursor: "c1" }, seen)).toEqual({ kind: "done" });
    expect(validateNextCursor({ has_more: "true", next_cursor: "c1" }, seen)).toEqual({ kind: "done" });
  });

  it("validateNextCursor records new cursor and catches duplicates/invalid/empty", () => {
    const seen = new Set<string>();
    expect(validateNextCursor({ has_more: true, next_cursor: "c1" }, seen)).toEqual({ kind: "next", cursor: "c1" });
    expect(validateNextCursor({ has_more: true, next_cursor: "c1" }, seen)).toEqual({ kind: "invalid", reason: "duplicate_cursor" });
    expect(validateNextCursor({ has_more: true, next_cursor: "   " }, seen)).toEqual({ kind: "invalid", reason: "missing_cursor" });
    expect(validateNextCursor({ has_more: true, next_cursor: 42 }, seen)).toEqual({ kind: "invalid", reason: "invalid_cursor" });
    expect(validateNextCursor({ has_more: true, next_cursor: "x\u0000y" }, seen)).toEqual({ kind: "invalid", reason: "missing_cursor" });
  });

  it("dedupeByIdStable preserves order and supports first vs last preference", () => {
    const rows = [
      { id: "a", v: 1 },
      { id: "b", v: 1 },
      { id: "", v: 99 },
      { id: "a", v: 2 },
      { id: "c", v: 1 },
    ];
    expect(dedupeByIdStable(rows, (r) => r.id, { prefer: "first" })).toEqual([
      { id: "a", v: 1 },
      { id: "b", v: 1 },
      { id: "c", v: 1 },
    ]);
    expect(dedupeByIdStable(rows, (r) => r.id, { prefer: "last" })).toEqual([
      { id: "a", v: 2 },
      { id: "b", v: 1 },
      { id: "c", v: 1 },
    ]);
  });

  it("mergePaginatedItems merges and sorts ascending or descending cleanly", () => {
    const existing = [
      { id: "m2", ts: "2026-01-02T00:00:00Z", body: "old" },
      { id: "m1", ts: "2026-01-01T00:00:00Z", body: "first" },
    ];
    const incoming = [
      { id: "m3", ts: "2026-01-03T00:00:00Z", body: "third" },
      { id: "m2", ts: "2026-01-02T00:00:00Z", body: "updated" },
    ];
    const asc = mergePaginatedItems(existing, incoming, (m) => m.id, {
      getTimestamp: (m) => m.ts,
      sortOrder: "asc",
    });
    expect(asc.map((m) => [m.id, m.body])).toEqual([
      ["m1", "first"],
      ["m2", "updated"],
      ["m3", "third"],
    ]);
    const desc = mergePaginatedItems(existing, incoming, (m) => m.id, {
      getTimestamp: (m) => m.ts,
      sortOrder: "desc",
    });
    expect(desc.map((m) => m.id)).toEqual(["m3", "m2", "m1"]);
  });

  it.each([
    [50, 50, { min: 50, max: 500 }, 100],
    [50, -20, { min: 50, max: 500 }, 50],
    [480, 50, { min: 50, max: 500 }, 500],
    [50, Number.NaN, { min: 50, max: 500 }, 50],
    [Number.NaN, 50, { min: 50, max: 500 }, 100],
    [100, 50, { min: 50, max: 500, total: 120 }, 120],
    [100, 50, { min: 50, max: 500, total: 10 }, 50],
  ])("clampMonotonicWindow(%j, %j, %j) => %j", (cur, delta, opts, expected) => {
    expect(clampMonotonicWindow(cur, delta, opts)).toBe(expected);
  });

  it("mergeWorkStateSummaries guards against malformed, negative, or NaN counts", () => {
    expect(mergeWorkStateSummaries({ working: 2, blocked: 1, needs_review: 0 }, { working: 3, blocked: -5, needs_review: Number.NaN })).toEqual({
      working: 5,
      blocked: 1,
      needs_review: 0,
    });
    expect(mergeWorkStateSummaries({ working: 1, blocked: 2, needs_review: 3 }, null)).toEqual({
      working: 1,
      blocked: 2,
      needs_review: 3,
    });
  });
});

describe("zero-jargon error mapping and secret redaction", () => {
  it.each([
    "XMTP connection failed",
    "MCP tool crashed",
    "Webhook timeout",
    "Hub API error",
    "missing scope",
    "vault locked",
    "Bearer token invalid",
    "HTTP 502 Bad Gateway",
    "HTTP 429",
    "address 0x1234567890abcdef",
  ])("hasTechnicalJargon detects %j", (sample) => {
    expect(hasTechnicalJargon(sample)).toBe(true);
  });

  it.each([
    "网络不太稳定，请检查连接后重试。",
    "操作有点频繁，请稍等一会儿再试。",
    "你暂时没有执行这项操作的权限。",
    "服务暂时开小差了，请稍后再试。",
  ])("hasTechnicalJargon accepts plain Chinese %j", (sample) => {
    expect(hasTechnicalJargon(sample)).toBe(false);
  });

  it("redactSensitiveErrorText strips tokens, keys, addresses, URLs, and stack traces", () => {
    const raw = [
      "Failed Bearer abcdef123456",
      "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sig12345",
      ["ghp", "1234567890123456789012345678901234"].join("_"),
      ["AKIA", "1234567890ABCDEF"].join(""),
      ["sk", "supersecret12345"].join("-"),
      ["mhp", "abc.def12345"].join("_"),
      "0xabcdef0123456789abcdef0123456789",
      "http://localhost:8000/api/v1/secret?token=xyz123",
      "/api/v1/rooms/r1/messages",
      ["-----BEGIN", "PRIVATE KEY-----abc-----END", "PRIVATE KEY-----"].join(" "),
      "\n    at runTask (/app/src/index.ts:12:4)",
    ].join(" ");
    const redacted = redactSensitiveErrorText(raw);
    expect(redacted).not.toContain("abcdef123456");
    expect(redacted).not.toContain("eyJhbGciOi");
    expect(redacted).not.toContain("ghp_12345");
    expect(redacted).not.toContain("AKIA123456");
    expect(redacted).not.toContain("sk-supersecret");
    expect(redacted).not.toContain("mhp_abc");
    expect(redacted).not.toContain("0xabcdef012345");
    expect(redacted).not.toContain("localhost:8000");
    expect(redacted).not.toContain("xyz123");
    expect(redacted).not.toContain("/api/v1/rooms");
    expect(redacted).not.toContain("PRIVATE KEY");
    expect(redacted).not.toContain("at runTask");
    expect(hasSecretLeak(redacted)).toBe(false);
  });

  it("sanitizeUserFacingJargon replaces technical terms with plain Chinese", () => {
    const cleaned = sanitizeUserFacingJargon("XMTP MCP Webhook Hub API vault HTTP 502 scope Bearer");
    expect(hasTechnicalJargon(cleaned)).toBe(false);
    expect(cleaned).toContain("加密消息");
    expect(cleaned).toContain("本地工具");
    expect(cleaned).toContain("通知地址");
    expect(cleaned).toContain("云端服务");
    expect(cleaned).toContain("保险箱");
    expect(cleaned).toContain("服务暂时不可用");
    expect(cleaned).toContain("权限范围");
  });

  it("maskAddress never exposes raw 0x addresses", () => {
    expect(maskAddress("")).toBe("未登记身份");
    expect(maskAddress("0x1234567890abcdef1234567890abcdef12345678")).toBe("已绑定身份");
    expect(maskAddress("小王")).toBe("小王");
  });

  it.each([
    [401, false, "auth"],
    [403, false, "permission"],
    [404, false, "not_found"],
    [408, true, "timeout"],
    [409, false, "conflict"],
    [410, false, "not_found"],
    [429, true, "rate_limit"],
    [500, true, "server"],
    [502, true, "server"],
    [503, true, "server"],
    [504, true, "server"],
    [422, false, "client"],
  ] as const)("mapApiErrorToPlainChinese maps HTTP %d with zero jargon", (status, retryable, category) => {
    const mapped = mapApiErrorToPlainChinese({ status });
    expect(mapped.retryable).toBe(retryable);
    expect(mapped.category).toBe(category);
    expect(hasTechnicalJargon(mapped.message)).toBe(false);
    expect(hasSecretLeak(mapped.message)).toBe(false);
  });

  it("mapApiErrorToPlainChinese handles AbortError, SyntaxError, and network TypeError", () => {
    const abortErr = Object.assign(new Error("aborted"), { name: "AbortError" });
    expect(isAbortError(abortErr)).toBe(true);
    expect(mapApiErrorToPlainChinese({ error: abortErr })).toMatchObject({ category: "aborted", retryable: true });
    expect(mapApiErrorToPlainChinese({ error: new SyntaxError("Unexpected token <") })).toMatchObject({
      category: "malformed",
      retryable: true,
    });
    expect(mapApiErrorToPlainChinese({ error: new TypeError("Failed to fetch") })).toMatchObject({
      category: "network",
      retryable: true,
    });
    expect(mapApiErrorToPlainChinese({ isNetworkError: true })).toMatchObject({
      category: "network",
      retryable: true,
    });
    expect(mapApiErrorToPlainChinese({})).toMatchObject({ category: "unknown", retryable: true });
  });

  it.each([408, 429, 500, 502, 503, 504, 599])("isRetryableHttpStatus(%d) is true", (code) => {
    expect(isRetryableHttpStatus(code)).toBe(true);
  });

  it.each([undefined, Number.NaN, 200, 400, 401, 403, 404, 409, 410, 422, 600])(
    "isRetryableHttpStatus(%j) is false",
    (code) => {
      expect(isRetryableHttpStatus(code)).toBe(false);
    },
  );

  it.each([404, 409, 410])("isNonRetryableInviteStatus(%d) is true", (status) => {
    expect(isNonRetryableInviteStatus(status)).toBe(true);
  });

  it.each([undefined, 400, 401, 403, 429, 500, 502])("isNonRetryableInviteStatus(%j) is false", (status) => {
    expect(isNonRetryableInviteStatus(status)).toBe(false);
  });

  it("formatPlainErrorMessage hides English internals and respects max length", () => {
    expect(formatPlainErrorMessage(new Error("Failed to load rooms"), "房间加载失败")).toBe("房间加载失败");
    expect(formatPlainErrorMessage(new Error("Bearer secret123"), "操作失败")).toBe("操作失败");
    expect(formatPlainErrorMessage(new Error("x".repeat(400)), "操作失败").length).toBeLessThanOrEqual(200);
    expect(formatPlainErrorMessage(new Error("权限不够，联系房主"), "操作失败")).toBe("权限不够，联系房主");
    expect(summarizeErrorForDisplay(new Error("invalid json"), "重试一下")).toBe("重试一下");
    expect(formatPlainErrorMessage(null, "XMTP HTTP 502")).not.toMatch(/XMTP|502/u);
  });
});

describe("request sequencing, cross-room isolation, and retry delay", () => {
  it("request sequence guard tracks monotonic sequence and invalidates stale results", () => {
    const guard = createRequestSequenceGuard();
    expect(guard.current()).toBe(0);
    const s1 = guard.next();
    expect(guard.isLatest(s1)).toBe(true);
    const s2 = guard.next();
    expect(guard.isLatest(s1)).toBe(false);
    expect(guard.isLatest(s2)).toBe(true);
    guard.invalidate();
    expect(guard.isLatest(s2)).toBe(false);
    expect(guard.isLatest(0)).toBe(false);
    expect(guard.isLatest(-1)).toBe(false);
  });

  it("isCurrentRequestSeq and isScopedStateMatch enforce exact positive match", () => {
    expect(isCurrentRequestSeq(3, 3)).toBe(true);
    expect(isCurrentRequestSeq(2, 3)).toBe(false);
    expect(isCurrentRequestSeq(0, 0)).toBe(false);
    expect(isCurrentRequestSeq(1.5, 1.5)).toBe(false);
    expect(isScopedStateMatch("r1", "r1")).toBe(true);
    expect(isScopedStateMatch("r1", "r2")).toBe(false);
    expect(isScopedStateMatch("", "")).toBe(false);
    expect(isScopedStateMatch(null, "r1")).toBe(false);
  });

  it("resolveScopedValue isolates room-scoped errors and busy entries", () => {
    const entry = { roomId: "r1", text: "失败" };
    expect(resolveScopedValue(entry, "r1")).toBe(entry);
    expect(resolveScopedValue(entry, "r2")).toBeNull();
    expect(resolveScopedValue(null, "r1")).toBeNull();
  });

  it("shouldAcceptAsyncResult rejects cancelled, stale, or cross-room responses", () => {
    expect(shouldAcceptAsyncResult({ requestSeq: 2, latestSeq: 2, requestRoomId: "r1", activeRoomId: "r1" })).toBe(true);
    expect(shouldAcceptAsyncResult({ requestSeq: 1, latestSeq: 2, requestRoomId: "r1", activeRoomId: "r1" })).toBe(false);
    expect(shouldAcceptAsyncResult({ requestSeq: 2, latestSeq: 2, requestRoomId: "r1", activeRoomId: "r2" })).toBe(false);
    expect(shouldAcceptAsyncResult({ requestSeq: 2, latestSeq: 2, requestRoomId: "r1", activeRoomId: "r1", cancelled: true })).toBe(false);
  });

  it("computeRetryDelayMs grows exponentially and respects cap", () => {
    expect(computeRetryDelayMs(0, { baseMs: 500, maxMs: 4000 })).toBe(500);
    expect(computeRetryDelayMs(1, { baseMs: 500, maxMs: 4000 })).toBe(1000);
    expect(computeRetryDelayMs(2, { baseMs: 500, maxMs: 4000 })).toBe(2000);
    expect(computeRetryDelayMs(3, { baseMs: 500, maxMs: 4000 })).toBe(4000);
    expect(computeRetryDelayMs(99, { baseMs: 500, maxMs: 4000 })).toBe(4000);
    expect(computeRetryDelayMs(-5, { baseMs: 500, maxMs: 4000 })).toBe(500);
  });
});

describe("idempotent action locks and sync tick gating", () => {
  it("prevents duplicate concurrent acquires and releases cleanly", () => {
    const lock = createIdempotentActionLock();
    expect(lock.tryAcquire("  k1  ")).toBe(true);
    expect(lock.isLocked("k1")).toBe(true);
    expect(lock.tryAcquire("k1")).toBe(false);
    expect(lock.size()).toBe(1);
    expect(lock.tryAcquire("   ")).toBe(false);
    lock.release("k1");
    expect(lock.isLocked("k1")).toBe(false);
    expect(lock.tryAcquire("k1")).toBe(true);
    lock.clear();
    expect(lock.size()).toBe(0);
  });

  it("runWithActionLock skips duplicate call and releases on rejection", async () => {
    const lock = createIdempotentActionLock();
    let releasePromise: (() => void) | undefined;
    const first = runWithActionLock(lock, "decide-1", () => new Promise<string>((resolve) => {
      releasePromise = () => resolve("ok");
    }));
    const second = await runWithActionLock(lock, "decide-1", async () => "dup");
    expect(second).toEqual({ executed: false });
    releasePromise?.();
    await expect(first).resolves.toEqual({ executed: true, value: "ok" });
    expect(lock.isLocked("decide-1")).toBe(false);

    await expect(runWithActionLock(lock, "decide-2", async () => { throw new Error("boom"); })).rejects.toThrow("boom");
    expect(lock.isLocked("decide-2")).toBe(false);
  });

  it("buildDecisionLockKey and buildSeatLockKey scope keys deterministically", () => {
    expect(buildDecisionLockKey(" r1 ", " req1 ", "approve")).toBe("r1::req1::approve");
    expect(buildDecisionLockKey("r1", "req1")).not.toBe(buildDecisionLockKey("r2", "req1"));
    expect(buildSeatLockKey("r1", "s1", "remove")).toBe("seat::r1::s1::remove");
    expect(buildSeatLockKey("r1", "s1", "pause")).not.toBe(buildSeatLockKey("r1", "s1", "mode"));
  });

  it.each([
    [{ cancelled: false, running: false, hidden: false }, true],
    [{ cancelled: true, running: false, hidden: false }, false],
    [{ cancelled: false, running: true, hidden: false }, false],
    [{ cancelled: false, running: false, hidden: true }, false],
  ])("shouldRunSyncTick(%j) => %j", (input, expected) => {
    expect(shouldRunSyncTick(input)).toBe(expected);
  });
});

describe("domain normalizers for search, checklist, seats, and revocations", () => {
  it("dedupeSenderOptions drops empty IDs, deduplicates, and redacts labels", () => {
    const result = dedupeSenderOptions([
      ["", "ignored"],
      ["u1", "小助手"],
      ["u1", "重复"],
      ["u2", "Bearer secret123"],
      ["u3", "   "],
    ]);
    expect(result[0]).toEqual(["u1", "小助手"]);
    expect(result[1]?.[0]).toBe("u2");
    expect(result[1]?.[1]).not.toContain("secret123");
    expect(result[2]).toEqual(["u3", "u3"]);
  });

  it("normalizeSeatWorkStatePatch updates only matching seat without mutating original array", () => {
    const rows = [
      { seatId: "s1", workState: "blocked" },
      { seatId: "s2", workState: "working" },
    ];
    const next = normalizeSeatWorkStatePatch(rows, "s1", "idle");
    expect(next).toEqual([
      { seatId: "s1", workState: "idle" },
      { seatId: "s2", workState: "working" },
    ]);
    expect(rows[0]?.workState).toBe("blocked");
  });

  it("normalizeChatMessageList guards malformed payloads and dedupes identified messages", () => {
    expect(normalizeChatMessageList(null)).toEqual([]);
    expect(normalizeChatMessageList([
      null,
      "bad",
      { id: "m1", content: "v1" },
      { id: "m2", content: "ok" },
      { id: "m1", content: "v2" },
    ])).toEqual([
      { id: "m1", content: "v2" },
      { id: "m2", content: "ok" },
    ]);
    expect(normalizeChatMessageList([{ content: "no-id-1" }, { content: "no-id-2" }])).toHaveLength(2);
  });

  it("hasInvalidatedRoomContext detects room switches", () => {
    expect(hasInvalidatedRoomContext("r1", "r2")).toBe(true);
    expect(hasInvalidatedRoomContext("r1", " r1 ")).toBe(false);
  });

  it("mergeChecklistOutbox isolates rooms and removes duplicates", () => {
    const merged = mergeChecklistOutbox(
      [
        { eventId: "e1", roomId: "r1" },
        { eventId: "e2", roomId: "r2" },
      ],
      [
        { eventId: "e1", roomId: "r1" },
        { eventId: "e3", roomId: "r1" },
        { eventId: "", roomId: "r1" },
      ],
      "r1",
    );
    expect(merged).toEqual([
      { eventId: "e1", roomId: "r1" },
      { eventId: "e3", roomId: "r1" },
    ]);
  });

  it("sanitizeChecklistDedupeKey cleans special chars and caps to 80 chars", () => {
    expect(sanitizeChecklistDedupeKey("att:123/abc_def-9")).toBe("att123abc_def-9");
    expect(sanitizeChecklistDedupeKey("!!!")).toBeNull();
    expect(sanitizeChecklistDedupeKey("a".repeat(120))?.length).toBe(80);
  });

  it("mergeUniqueRevocations filters revoking target matches and dedupes by id", () => {
    const rows = [
      null,
      { id: "rev1", status: "revoking", target_seat_id: "s1", target_user_id: "other" },
      { id: "rev1", status: "revoking", target_seat_id: "s1", target_user_id: "other" },
      { id: "rev2", status: "revoked", target_seat_id: "s1", target_user_id: "agent1" },
      { id: "rev3", status: "revoking", target_seat_id: "s2", target_user_id: "agent1" },
      { id: "rev4", status: "revoking", target_seat_id: "s9", target_user_id: "agent9" },
    ];
    expect(mergeUniqueRevocations(rows, "s1", "agent1").map((r) => r.id)).toEqual(["rev1", "rev3"]);
    expect(mergeUniqueRevocations("bad", "s1", "agent1")).toEqual([]);
  });
});

describe("hardened API module integration", () => {
  it("pagination encodes cursors and rejects cycles", () => {
    expect(roomPageUrl("/api/v1/rooms", "a/b")).toBe("/api/v1/rooms?cursor=a%2Fb");
    expect(roomPageUrl("/api/v1/rooms", undefined)).toBe("/api/v1/rooms");
    expect(paginatedRoomUrl("/api/v1/rooms", "a b", 999)).toBe("/api/v1/rooms?cursor=a%20b&limit=200");
    const seen = new Set<string>();
    expect(nextRoomCursor({ has_more: true, next_cursor: "c1" }, seen)).toBe("c1");
    expect(() => nextRoomCursor({ has_more: true, next_cursor: "c1" }, seen)).toThrow("Invalid room page cursor");
    expect(() => nextRoomCursor({ has_more: true, next_cursor: "bad\u0000c" }, seen)).toThrow("Invalid room page cursor");
  });

  it("fetchAgents dedupes valid agents and formatAgentsLoadError produces plain Chinese", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(Response.json({ agents: [{ id: "a1", name: "旧" }, { id: "a1", name: "新" }, { broken: true }] }))
      .mockResolvedValueOnce(new Response("down", { status: 502 })));
    await expect(fetchAgents()).resolves.toEqual([{ id: "a1", name: "新" }]);
    await expect(fetchAgents()).rejects.toThrow("Failed to load agents");
    expect(formatAgentsLoadError(new Error("Failed to load agents"))).toContain("助手列表暂时没能加载出来");
    expect(formatAgentsLoadError(Object.assign(new Error("down"), { status: 502 }))).toContain("服务暂时开小差了");
  });

  it("getGlobalApprovals rejects NaN settings_version and dedupes entries", async () => {
    const baseRoom = {
      id: "r1", name: "R1", description: null, created_by: "u1", is_active: true,
      transport: "hub", xmtp_group_id: null, settings_version: 1, created_at: null,
    };
    const redemption = {
      id: "rd1", token: "t1", kind: "human", status: "pending", redeemer_user_id: null,
      redeemer_address: null, agent_user_id: null, seat_id: null, approved_scopes: null,
      decided_by: null, decided_at: null, deny_reason: null, expires_at: null, created_at: null,
      room_id: "r1", redeemer_display_name: null, redeemer_username: null,
    };
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(Response.json({ rooms: [baseRoom, baseRoom], redemptions: [redemption, redemption], count: 1 }))
      .mockResolvedValueOnce(Response.json({ rooms: [{ ...baseRoom, settings_version: Number.NaN }], redemptions: [], count: 0 }))
      .mockResolvedValueOnce(new Response("fail", { status: 429 })));
    const result = await getGlobalApprovals();
    expect(result?.rooms).toHaveLength(1);
    expect(result?.redemptions).toHaveLength(1);
    await expect(getGlobalApprovals()).rejects.toThrow("invalid global approvals room");
    await expect(getGlobalApprovals()).rejects.toThrow("操作有点频繁");
  });

  it("fetchAuthProviders survives malformed JSON and login redacts HTML/non-JSON errors", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(new Response("not-json", { status: 200 }))
      .mockResolvedValueOnce(new Response("<html>502 Bad Gateway</html>", { status: 502 })));
    await expect(fetchAuthProviders()).resolves.toEqual({ email_enabled: false, google_enabled: false, google_client_id: "" });
    await expect(login({ username: "u", password: "p" })).rejects.toThrow("服务暂时开小差了");
  });

  it("getHomeSummary dedupes rooms and ignores prototype keys and NaN counts", async () => {
    const page1 = JSON.parse(
      '{"rooms":[{"id":"r1","name":"R1","description":null,"created_by":null,"is_active":true,"transport":"hub","xmtp_group_id":null,"settings_version":0,"created_at":null}],"room_summaries":{"r1":{"room_id":"r1"},"__proto__":{"polluted":true}},"work_state_summary":{"working":2,"blocked":0,"needs_review":1},"has_more":true,"next_cursor":"p2"}',
    );
    const page2 = {
      rooms: [{ id: "r1", name: "R1-new", description: null, created_by: null, is_active: true, transport: "hub", xmtp_group_id: null, settings_version: 0, created_at: null }],
      room_summaries: { r2: { room_id: "r2" } },
      work_state_summary: { working: 1, blocked: -3, needs_review: null },
      has_more: false,
    };
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(Response.json(page1))
      .mockResolvedValueOnce(Response.json(page2)));
    const summary = await getHomeSummary();
    expect(summary?.rooms).toHaveLength(1);
    expect(summary?.rooms[0]?.name).toBe("R1-new");
    expect(summary?.work_state_summary).toEqual({ working: 3, blocked: 0, needs_review: 1 });
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
  });

  it("fetchRooms, createRoom, and bindXmtpGroup guard paths, payloads, and jargon", async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ rooms: [{ id: "r1" }, { id: "r1" }, { bad: true }] }))
      .mockResolvedValueOnce(Response.json({ room: null }))
      .mockResolvedValueOnce(new Response("err", { status: 409 }))
      .mockResolvedValueOnce(new Response("err", { status: 503 }));
    vi.stubGlobal("fetch", fetcher);
    await expect(fetchRooms()).resolves.toEqual([{ id: "r1" }]);
    await expect(createRoom("demo")).rejects.toThrow("收到的房间信息不太完整");
    await expect(bindXmtpGroup("room/1", "g1")).resolves.toBeUndefined();
    expect(fetcher).toHaveBeenLastCalledWith("/api/v1/rooms/room%2F1/xmtp-binding", expect.anything());
    await expect(bindXmtpGroup("room-1", "g1")).rejects.toThrow("加密群绑定失败，请重试");
    await expect(bindXmtpGroup("..", "g1")).rejects.toThrow("房间编号无效");
    expect(hasTechnicalJargon(formatRoomIoError(new Error("XMTP HTTP 502")))).toBe(false);
    expect(formatSharedLinkError(new SharedLinkError("链接已过期或不存在", 404))).toBe("链接已过期或不存在");
  });

  it("fetchMessages and searchMessages encode roomId and dedupe messages", async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ data: [{ id: "m1", content: "a" }, { id: "m1", content: "b" }] }))
      .mockResolvedValueOnce(Response.json({ results: [{ id: "s1", content: "hit" }] }));
    vi.stubGlobal("fetch", fetcher);
    await expect(fetchMessages("r/1")).resolves.toEqual([{ id: "m1", content: "b" }]);
    expect(fetcher).toHaveBeenCalledWith("/api/v1/rooms/r%2F1/messages?limit=200", expect.anything());
    await expect(searchMessages("r/1", "  你好  ")).resolves.toEqual([{ id: "s1", content: "hit" }]);
    await expect(searchMessages("r1", "   ")).resolves.toEqual([]);
  });

  it("fetchRoomBootstrap sanitizes jargon in error payloads", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(
      Response.json({ detail: { code: "bad_gw", message: "XMTP HTTP 502 Bearer secret123" } }, { status: 502 }),
    ));
    let caught: unknown;
    try {
      await fetchRoomBootstrap("room-1");
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(RoomBootstrapError);
    expect(hasTechnicalJargon((caught as Error).message)).toBe(false);
    expect((caught as Error).message).not.toContain("secret123");
  });

  it("fetchSharedRoomMessages tolerates malformed 200 and maps 429 cleanly", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(new Response("not-json", { status: 200 }))
      .mockResolvedValueOnce(new Response("slow", { status: 429 })));
    await expect(fetchSharedRoomMessages("tok")).resolves.toEqual({ roomName: "只读分享", messages: [] });
    let caught: unknown;
    try {
      await fetchSharedRoomMessages("tok");
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(SharedLinkError);
    expect((caught as Error).message).toContain("操作有点频繁");
  });

  it("apiError helpers classify status, retryability, and sanitize prototype keys", async () => {
    const err502 = new ApiError(502, "HTTP_502", "Bad Gateway");
    expect(err502.retryable).toBe(true);
    expect(classifyApiError(err502)).toMatchObject({ category: "server", retryable: true });
    expect(toPlainApiErrorMessage(err502)).toContain("服务暂时开小差了");
    expect(new ApiError(403, "forbidden", "no").retryable).toBe(false);
    const pollutedResp = new Response('{"__proto__":{"polluted":true},"reason":"已拒绝"}', { status: 400 });
    await expect(readLocalError(pollutedResp, "失败")).resolves.toBe("已拒绝");
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
  });
});

describe("extended zero-jargon & status matrix coverage", () => {
  it.each([
    [400, "client", false],
    [402, "client", false],
    [405, "client", false],
    [406, "client", false],
    [407, "client", false],
    [411, "client", false],
    [413, "client", false],
    [414, "client", false],
    [415, "client", false],
    [418, "client", false],
    [423, "client", false],
    [426, "client", false],
    [451, "client", false],
    [501, "server", true],
    [505, "server", true],
    [507, "server", true],
    [511, "server", true],
    [520, "server", true],
    [522, "server", true],
    [524, "server", true],
  ] as const)("classifies HTTP %d as %s (retryable=%s) with plain Chinese", (status, category, retryable) => {
    const mapped = mapApiErrorToPlainChinese({ status });
    expect(mapped.category).toBe(category);
    expect(mapped.retryable).toBe(retryable);
    expect(hasTechnicalJargon(mapped.message)).toBe(false);
    expect(mapped.message).not.toMatch(/\d{3}/u);
  });

  it.each([
    "HTTP 400",
    "HTTP 401",
    "HTTP 403",
    "HTTP 404",
    "HTTP 408",
    "HTTP 429",
    "HTTP 500",
    "HTTP 502",
    "HTTP 503",
    "HTTP 504",
    "HTTP_502",
    "HTTP-429",
    "xmtp",
    "XMTP",
    "mcp",
    "MCP",
    "webhook",
    "Webhook",
    "hub api",
    "Hub API",
    "scope",
    "scopes",
    "vault",
    "Bearer",
  ])("sanitizeUserFacingJargon neutralizes %j", (term) => {
    const result = sanitizeUserFacingJargon(`出现 ${term} 错误`);
    expect(hasTechnicalJargon(result)).toBe(false);
    expect(result.length).toBeGreaterThan(0);
  });

  it.each([
    "Bearer eyJhbGciOi.payload.sig",
    ["gho", "12345678901234567890"].join("_"),
    ["ghu", "12345678901234567890"].join("_"),
    ["ghs", "12345678901234567890"].join("_"),
    ["ghr", "12345678901234567890"].join("_"),
    ["AKIA", "IOSFODNN7EXAMPLE"].join(""),
    ["pk", "live", "1234567890"].join("_"),
    ["mpc", "session.secretvalue"].join("_"),
    ["mjt", "token.secretvalue"].join("_"),
    "0x000000000000000000000000000000000000dead",
    "http://127.0.0.1:43123/local",
    "http://0.0.0.0:8080/health",
    "https://localhost:3000/callback?secret=abc",
    "/?access_token=topsecret",
    "/?password=hunter2",
    "/?signature=deadbeef",
    "/?credential=mycred",
    "/?key=mykey",
    ["-----BEGIN", "RSA PRIVATE KEY-----\nMIIE\n-----END", "RSA PRIVATE KEY-----"].join(" "),
    ["-----BEGIN", "EC PRIVATE KEY-----\nMHcC\n-----END", "EC PRIVATE KEY-----"].join(" "),
    ["-----BEGIN", "OPENSSH PRIVATE KEY-----\nb3Bl\n-----END", "OPENSSH PRIVATE KEY-----"].join(" "),
  ])("redactSensitiveErrorText removes sensitive sample %#", (sample) => {
    const redacted = redactSensitiveErrorText(sample);
    expect(hasSecretLeak(redacted)).toBe(false);
    expect(redacted).not.toContain("hunter2");
    expect(redacted).not.toContain("topsecret");
    expect(redacted).not.toContain("mycred");
    expect(redacted).not.toContain("mykey");
    expect(redacted).not.toContain("PRIVATE KEY");
  });

  it.each([
    "Failed to fetch",
    "NetworkError when attempting to fetch resource.",
    "Load failed",
    "network request failed",
    "connect ECONNREFUSED 127.0.0.1:8000",
    "getaddrinfo ENOTFOUND example.invalid",
    "ERR_INTERNET_DISCONNECTED",
  ])("mapApiErrorToPlainChinese treats %j as retryable network error", (msg) => {
    expect(mapApiErrorToPlainChinese({ message: msg })).toMatchObject({
      category: "network",
      retryable: true,
    });
  });

  it.each([
    [new Error("unexpected EOF"), "兜底提示"],
    [new Error("invalid response"), "兜底提示"],
    [new Error("Failed to parse"), "兜底提示"],
    [new Error("error: raw"), "兜底提示"],
    ["non-error-value", "兜底提示"],
    [12345, "兜底提示"],
    [undefined, "兜底提示"],
    [null, "兜底提示"],
    [{ message: "plain object" }, "兜底提示"],
  ])("formatPlainErrorMessage falls back cleanly for %#", (err, fallback) => {
    expect(formatPlainErrorMessage(err, fallback)).toBe(fallback);
  });

  it.each([
    [new DOMException("aborted", "AbortError"), true],
    [{ name: "AbortError" }, true],
    [{ name: "TypeError" }, false],
    [new Error("AbortError"), false],
    [null, false],
    ["AbortError", false],
  ])("isAbortError handles %#", (err, expected) => {
    expect(isAbortError(err)).toBe(expected);
  });
});

describe("extended pagination, lock, and path matrices", () => {
  it.each([
    ["/api/v1/rooms", "a b", "/api/v1/rooms?cursor=a%20b"],
    ["/api/v1/rooms", "x&y=z", "/api/v1/rooms?cursor=x%26y%3Dz"],
    ["/api/v1/rooms", "p+q", "/api/v1/rooms?cursor=p%2Bq"],
    ["/api/v1/rooms", "中文游标", "/api/v1/rooms?cursor=%E4%B8%AD%E6%96%87%E6%B8%B8%E6%A0%87"],
    ["/api/v1/rooms", "   ", "/api/v1/rooms"],
    ["/api/v1/rooms", undefined, "/api/v1/rooms"],
  ])("buildPaginatedUrl encodes cursor %j properly", (path, cursor, expected) => {
    expect(buildPaginatedUrl(path, { cursor })).toBe(expected);
  });

  it.each([
    [0, 500, 15000, 500],
    [1, 500, 15000, 1000],
    [2, 500, 15000, 2000],
    [3, 500, 15000, 4000],
    [4, 500, 15000, 8000],
    [5, 500, 15000, 15000],
    [10, 500, 15000, 15000],
    [Number.NaN, 300, 1000, 300],
    [Number.POSITIVE_INFINITY, 300, 1000, 300],
    [0, -100, 1000, 500],
    [0, 500, 100, 500],
  ])("computeRetryDelayMs(%j, base=%j, max=%j) => %j", (attempt, baseMs, maxMs, expected) => {
    expect(computeRetryDelayMs(attempt, { baseMs, maxMs })).toBe(expected);
  });

  it.each([
    ["r1", "r2", "approve", "deny"],
    ["room-a", "req-1", "decide", "approve"],
    ["room-b", "req-2", "approve", "deny"],
  ])("decision lock keys remain distinct across actions (%s/%s)", (room, req, a1, a2) => {
    expect(buildDecisionLockKey(room, req, a1)).not.toBe(buildDecisionLockKey(room, req, a2));
  });

  it.each([
    ["remove", "pause"],
    ["pause", "mode"],
    ["remove", "mode"],
  ] as const)("seat lock keys remain distinct between %s and %s", (a1, a2) => {
    expect(buildSeatLockKey("r1", "s1", a1)).not.toBe(buildSeatLockKey("r1", "s1", a2));
  });

  it("encodePathSegment rejects control characters and whitespace-only values", () => {
    for (const bad of [" ", "\t", "\n", "a\rb", "a\u001fb", "a\u007fb", ".", ".."]) {
      expect(() => encodePathSegment(bad, "参数")).toThrow("参数无效");
    }
  });

  it("buildPaginatedUrl skips boolean false? no keeps boolean false and valid numbers", () => {
    expect(buildPaginatedUrl("/api/v1/x", { query: { active: false, page: 0, ok: true } })).toBe(
      "/api/v1/x?active=false&page=0&ok=true",
    );
  });

  it("mergePaginatedItems handles preserve mode and invalid timestamps safely", () => {
    const merged = mergePaginatedItems< { id: string; ts: string | null | undefined } >(
      [{ id: "b", ts: "not-a-date" }, { id: "a", ts: null }],
      [{ id: "c", ts: undefined }, { id: "a", ts: "2026-01-01T00:00:00Z" }],
      (x) => x.id,
      { sortOrder: "preserve", prefer: "first" },
    );
    expect(merged.map((x) => x.id)).toEqual(["b", "a", "c"]);
    expect(merged[1]?.ts).toBeNull();
  });

  it("mergePaginatedItems handles numeric timestamps and tie-breaking stably", () => {
    const merged = mergePaginatedItems(
      [{ id: "m1", ts: 10 }, { id: "m2", ts: 10 }],
      [{ id: "m3", ts: 5 }, { id: "m4", ts: 10 }],
      (x) => x.id,
      { getTimestamp: (x) => x.ts, sortOrder: "asc" },
    );
    expect(merged.map((x) => x.id)).toEqual(["m3", "m1", "m2", "m4"]);
  });

  it("clampPageLimit handles malformed min/max bounds gracefully", () => {
    expect(clampPageLimit(10, 50, Number.NaN, Number.NaN)).toBe(10);
    expect(clampPageLimit(10, 50, -5, 5)).toBe(5);
    expect(clampPageLimit(10, 50, 20, 5)).toBe(20);
  });

  it("clampMonotonicWindow handles negative or NaN min/max/total bounds", () => {
    expect(clampMonotonicWindow(50, 25, { min: -1, max: Number.NaN })).toBe(75);
    expect(clampMonotonicWindow(50, 25, { min: 50, max: 200, total: -10 })).toBe(75);
    expect(clampMonotonicWindow(50, 0, { min: 50, max: 200 })).toBe(50);
  });

  it("fetchRooms survives paginated responses and stops on has_more false", async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json({ data: [{ id: "r1" }], has_more: true, next_cursor: "p2" }))
      .mockResolvedValueOnce(Response.json({ data: [{ id: "r2" }], has_more: false }));
    vi.stubGlobal("fetch", fetcher);
    await expect(fetchRooms()).resolves.toEqual([{ id: "r1" }, { id: "r2" }]);
  });

  it("fetchRooms rejects cursor cycle from server", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(Response.json({ rooms: [{ id: "r1" }], has_more: true, next_cursor: "loop" }))
      .mockResolvedValueOnce(Response.json({ rooms: [{ id: "r2" }], has_more: true, next_cursor: "loop" })));
    await expect(fetchRooms()).rejects.toThrow("Invalid room page cursor");
  });

  it.each([401, 403, 404, 408, 429, 500, 502, 503])("fetchMessages maps HTTP %d to jargon-free Chinese", async (status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response("err", { status })));
    let msg = "";
    try {
      await fetchMessages("room-1");
    } catch (err) {
      msg = err instanceof Error ? err.message : "";
    }
    expect(msg.length).toBeGreaterThan(0);
    expect(hasTechnicalJargon(msg)).toBe(false);
  });

  it.each([401, 403, 404, 408, 429, 500, 502, 503])("searchMessages maps HTTP %d to jargon-free Chinese", async (status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response("err", { status })));
    let msg = "";
    try {
      await searchMessages("room-1", "query");
    } catch (err) {
      msg = err instanceof Error ? err.message : "";
    }
    expect(msg.length).toBeGreaterThan(0);
    expect(hasTechnicalJargon(msg)).toBe(false);
  });

  it.each([401, 403, 404, 408, 429, 500, 502, 503])("fetchAgents maps HTTP %d to jargon-free Chinese via formatter", async (status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response("err", { status })));
    let msg = "";
    try {
      await fetchAgents();
    } catch (err) {
      msg = formatAgentsLoadError(err);
    }
    expect(msg.length).toBeGreaterThan(0);
    expect(hasTechnicalJargon(msg)).toBe(false);
  });

  it("fetchRoomBootstrap rejects dot-segment roomId before network call", async () => {
    const fetcher = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetcher);
    await expect(fetchRoomBootstrap("..")).rejects.toThrow("房间编号无效");
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("createRoom surfaces calm Chinese error on HTTP failure and validates payload", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(new Response("bad", { status: 429 }))
      .mockResolvedValueOnce(Response.json({ room: { id: "r1", name: "新房间" } })));
    await expect(createRoom("demo")).rejects.toThrow("操作有点频繁");
    await expect(createRoom("新房间")).resolves.toEqual({ id: "r1", name: "新房间" });
  });

  it("login handles array validation details and non-object JSON safely", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(Response.json({ detail: [{ loc: ["body", "password"], msg: "too short" }, { loc: ["body", "email"], msg: "bad" }] }, { status: 422 }))
      .mockResolvedValueOnce(new Response("null", { status: 400 })));
    await expect(login({ username: "u", password: "1" })).rejects.toThrow("密码长度至少需要 8 位，请重新输入；请输入有效的邮箱地址");
    await expect(login({ username: "u", password: "1" })).rejects.toThrow("请求没有通过检查");
  });

  it("getHomeSummary returns null on 404 for first page and throws on non-404", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(new Response("nope", { status: 404 }))
      .mockResolvedValueOnce(new Response("boom", { status: 500 })));
    await expect(getHomeSummary()).resolves.toBeNull();
    await expect(getHomeSummary()).rejects.toThrow("Failed to load home summary");
    expect(formatHomeSummaryError(Object.assign(new Error("boom"), { status: 500 }))).toContain("服务暂时开小差了");
  });

  it("getGlobalApprovals returns null on 404 and rejects malformed payload", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(new Response("nope", { status: 404 }))
      .mockResolvedValueOnce(Response.json({ rooms: "bad" })));
    await expect(getGlobalApprovals()).resolves.toBeNull();
    await expect(getGlobalApprovals()).rejects.toThrow("invalid global approvals");
  });

  it("classifyApiError handles plain non-ApiError objects and AbortError", () => {
    const abortErr = Object.assign(new Error("stop"), { name: "AbortError" });
    expect(classifyApiError(abortErr)).toMatchObject({ category: "aborted", retryable: true });
    expect(toPlainApiErrorMessage(new SyntaxError("bad json"))).toContain("格式有点异常");
  });
});
