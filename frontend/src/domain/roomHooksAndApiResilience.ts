/**
 * Pure domain helpers for room hooks, pagination, error normalization,
 * request sequencing, prototype-key sanitization, and idempotent actions.
 * Zero external dependencies so first-screen bundles stay lean.
 */

export const FORBIDDEN_OBJECT_KEYS: ReadonlySet<string> = new Set([
  "__proto__",
  "constructor",
  "prototype",
]);

export const DEFAULT_PAGE_LIMIT = 50;
export const MIN_PAGE_LIMIT = 1;
export const MAX_PAGE_LIMIT = 200;
export const MAX_CURSOR_LENGTH = 512;
export const MAX_ROOM_ID_LENGTH = 128;
export const MAX_ERROR_MESSAGE_LENGTH = 200;
export const DEFAULT_SEARCH_PAGE_SIZE = 50;
export const MAX_SEARCH_WINDOW_SIZE = 1_000;

const CONTROL_CHAR_RE = /[\u0000-\u001f\u007f-\u009f]/u;
const BIDI_OR_CONTROL_RE = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const BEARER_TOKEN_RE = /\bbearer\s+[A-Za-z0-9_\-.~+/=]+/giu;
const JWT_TOKEN_RE = /eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{6,}/gu;
const SECRET_PREFIX_RE = /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}|\bAKIA[0-9A-Z]{16}\b|\b(?:sk|pk|mhp|mpc|mjt)[-_][A-Za-z0-9_.\-]{8,}\b/gu;
const PEM_BLOCK_RE = /-----BEGIN [A-Z0-9_ \-]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9_ \-]*PRIVATE KEY-----|$)/giu;
const HEX_ADDRESS_RE = /\b0x[0-9a-fA-F]{12,}\b/gu;
const QUERY_SECRET_RE = /([?&](?:token|access_token|secret|password|key|signature|credential)=)[^&\s#]+/giu;
const STACK_LINE_RE = /\s+at\s+[^\n]+(?:\([^\n]*\)|\/[^\n]+)/gu;
const INTERNAL_URL_RE = /https?:\/\/(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(?::\d+)?[^\s)"']*/giu;
const API_PATH_RE = /\/api\/v\d+\/[^\s)"']*/giu;

const JARGON_REPLACEMENTS: ReadonlyArray<readonly [RegExp, string]> = [
  [/\bHTTP[_\s-]*(?:502|503|504|500|5\d{2})\b/giu, "服务暂时不可用"],
  [/\bHTTP[_\s-]*429\b/giu, "操作太频繁"],
  [/\bHTTP[_\s-]*408\b/giu, "请求超时"],
  [/\bHTTP[_\s-]*40[13]\b/giu, "权限不足"],
  [/\bHTTP[_\s-]*404\b/giu, "内容不存在"],
  [/\bHTTP[_\s-]*\d{3}\b/giu, "请求异常"],
  [/\bXMTP\b/giu, "加密消息"],
  [/\bMCP\b/giu, "本地工具"],
  [/\bWebhook\b/giu, "通知地址"],
  [/\bHub\s*API\b/giu, "云端服务"],
  [/\bscopes?\b/giu, "权限范围"],
  [/\bvault\b/giu, "保险箱"],
  [/\bBearer\b/giu, "登录凭据"],
];

const JARGON_DETECTION_RE = /\b(?:XMTP|MCP|Webhook|vault|scopes?|Bearer|HTTP[_\s-]?\d{3})\b|\bHub\s*API\b|\b0x[0-9a-fA-F]{8,}\b/iu;
const SECRET_DETECTION_RE = /eyJ[A-Za-z0-9_-]{8,}\.|-----BEGIN [A-Z0-9_ \-]*PRIVATE KEY-----|\bbearer\s+[A-Za-z0-9_\-.]+|\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}|\bAKIA[0-9A-Z]{16}\b|\b(?:mhp|mpc|mjt)_[A-Za-z0-9_.\-]{8,}\b|\bsk-[A-Za-z0-9_\-]{8,}\b|\s+at\s+\S+\s+\([^)]+:\d+:\d+\)/iu;

export type ErrorCategory =
  | "auth"
  | "permission"
  | "not_found"
  | "timeout"
  | "conflict"
  | "rate_limit"
  | "server"
  | "network"
  | "aborted"
  | "malformed"
  | "client"
  | "unknown";

export interface PlainErrorMapping {
  readonly message: string;
  readonly retryable: boolean;
  readonly category: ErrorCategory;
}

export type CursorValidationResult =
  | { readonly kind: "done" }
  | { readonly kind: "next"; readonly cursor: string }
  | { readonly kind: "invalid"; readonly reason: "missing_cursor" | "duplicate_cursor" | "invalid_cursor" };

export interface RequestSequenceGuard {
  next(): number;
  isLatest(seq: number): boolean;
  invalidate(): number;
  current(): number;
}

export interface IdempotentActionLock {
  tryAcquire(key: string): boolean;
  release(key: string): void;
  isLocked(key: string): boolean;
  size(): number;
  clear(): void;
}

export type ActionLockRunResult<T> =
  | { readonly executed: true; readonly value: T }
  | { readonly executed: false };

export interface WorkStateCounts {
  working: number;
  blocked: number;
  needs_review: number;
}

export function isSafeObjectKey(key: string): boolean {
  return key.length > 0 && !FORBIDDEN_OBJECT_KEYS.has(key);
}

export function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function toSafeRecord(value: unknown): Record<string, unknown> {
  if (!isPlainObject(value)) return {};
  const result: Record<string, unknown> = {};
  for (const key of Object.keys(value)) {
    if (isSafeObjectKey(key)) {
      result[key] = value[key];
    }
  }
  return result;
}

export function stripPrototypeKeys<T extends Record<string, unknown>>(value: T): Partial<T> {
  const result: Partial<T> = {};
  for (const key of Object.keys(value)) {
    if (isSafeObjectKey(key)) {
      (result as Record<string, unknown>)[key] = value[key];
    }
  }
  return result;
}

export function safeOwnEntries<T>(
  record: Readonly<Record<string, T>> | null | undefined,
): Array<[string, T]> {
  if (!record || typeof record !== "object" || Array.isArray(record)) return [];
  const entries: Array<[string, T]> = [];
  for (const key of Object.keys(record)) {
    if (isSafeObjectKey(key)) {
      entries.push([key, record[key]]);
    }
  }
  return entries;
}

export function sanitizeStringRecord(value: unknown): Record<string, string> {
  if (!isPlainObject(value)) return {};
  const result: Record<string, string> = {};
  for (const key of Object.keys(value)) {
    if (!isSafeObjectKey(key)) continue;
    const item = value[key];
    if (typeof item === "string") {
      result[key] = item;
    }
  }
  return result;
}

export function mergeRoomSummariesSafe<T extends object>(
  target: Record<string, T>,
  incoming: unknown,
): Record<string, T> {
  if (!isPlainObject(incoming)) return target;
  for (const key of Object.keys(incoming)) {
    if (!isSafeObjectKey(key)) continue;
    const entry = incoming[key];
    if (isPlainObject(entry)) {
      target[key] = entry as T;
    }
  }
  return target;
}

export function safeArray<T>(
  value: unknown,
  itemGuard?: (item: unknown) => item is T,
): T[] {
  if (!Array.isArray(value)) return [];
  if (!itemGuard) return [...value] as T[];
  return value.filter(itemGuard);
}

export function safeTrimmedString(value: unknown, fallback = ""): string {
  if (typeof value !== "string") return fallback;
  const trimmed = value.trim();
  return trimmed || fallback;
}

export function safeNullableString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

export function safeNonNegativeInt(value: unknown, fallback = 0): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
  const truncated = Math.trunc(value);
  return truncated >= 0 ? truncated : fallback;
}

export function normalizeRoomIdParam(raw: string | null | undefined): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > MAX_ROOM_ID_LENGTH) return null;
  if (trimmed === "." || trimmed === "..") return null;
  if (BIDI_OR_CONTROL_RE.test(trimmed)) return null;
  if (trimmed.includes("/") || trimmed.includes("\\") || trimmed.includes("?") || trimmed.includes("#")) {
    return null;
  }
  return trimmed;
}

export function encodePathSegment(raw: string, label = "路径参数"): string {
  const trimmed = raw.trim();
  if (!trimmed || trimmed === "." || trimmed === ".." || CONTROL_CHAR_RE.test(trimmed)) {
    throw new Error(`${label}无效`);
  }
  return encodeURIComponent(trimmed);
}

export function isSafeRedirectTarget(target: string): boolean {
  if (!target.startsWith("/") || target.startsWith("//") || target.startsWith("/\\")) {
    return false;
  }
  if (CONTROL_CHAR_RE.test(target)) return false;
  return true;
}

export function sanitizeCursor(raw: unknown): string | undefined {
  if (typeof raw !== "string") return undefined;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > MAX_CURSOR_LENGTH || CONTROL_CHAR_RE.test(trimmed)) {
    return undefined;
  }
  return trimmed;
}

export function clampPageLimit(
  raw: unknown,
  fallback = DEFAULT_PAGE_LIMIT,
  min = MIN_PAGE_LIMIT,
  max = MAX_PAGE_LIMIT,
): number {
  const safeMin = Number.isFinite(min) && min >= 1 ? Math.trunc(min) : MIN_PAGE_LIMIT;
  const safeMax = Number.isFinite(max) && max >= safeMin ? Math.trunc(max) : Math.max(safeMin, MAX_PAGE_LIMIT);
  const safeFallback = Number.isFinite(fallback)
    ? Math.min(safeMax, Math.max(safeMin, Math.trunc(fallback)))
    : Math.min(safeMax, Math.max(safeMin, DEFAULT_PAGE_LIMIT));
  if (typeof raw !== "number" || !Number.isFinite(raw)) return safeFallback;
  const truncated = Math.trunc(raw);
  if (truncated < safeMin) return safeMin;
  if (truncated > safeMax) return safeMax;
  return truncated;
}

export function buildPaginatedUrl(
  path: string,
  options: {
    cursor?: unknown;
    limit?: unknown;
    query?: Readonly<Record<string, unknown>>;
    minLimit?: number;
    maxLimit?: number;
  } = {},
): string {
  const basePath = path.trim();
  const pairs: string[] = [];
  const cursor = sanitizeCursor(options.cursor);
  if (cursor) pairs.push(`cursor=${encodeURIComponent(cursor)}`);
  if (options.limit !== undefined) {
    const safeLimit = clampPageLimit(options.limit, DEFAULT_PAGE_LIMIT, options.minLimit, options.maxLimit);
    pairs.push(`limit=${encodeURIComponent(String(safeLimit))}`);
  }
  if (options.query) {
    for (const [key, val] of safeOwnEntries(options.query)) {
      if (val === undefined || val === null) continue;
      if (typeof val === "string") {
        const trimmed = val.trim();
        if (trimmed && !CONTROL_CHAR_RE.test(trimmed)) {
          pairs.push(`${encodeURIComponent(key)}=${encodeURIComponent(trimmed)}`);
        }
      } else if (typeof val === "number" && Number.isFinite(val)) {
        pairs.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(val))}`);
      } else if (typeof val === "boolean") {
        pairs.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(val))}`);
      }
    }
  }
  if (pairs.length === 0) return basePath;
  return `${basePath}${basePath.includes("?") ? "&" : "?"}${pairs.join("&")}`;
}

export function validateNextCursor(page: unknown, seen: Set<string>): CursorValidationResult {
  if (!isPlainObject(page) || page.has_more !== true) {
    return { kind: "done" };
  }
  const raw = page.next_cursor;
  if (typeof raw !== "string") {
    return { kind: "invalid", reason: "invalid_cursor" };
  }
  const next = sanitizeCursor(raw);
  if (!next) {
    return { kind: "invalid", reason: "missing_cursor" };
  }
  if (seen.has(next)) {
    return { kind: "invalid", reason: "duplicate_cursor" };
  }
  seen.add(next);
  return { kind: "next", cursor: next };
}

export function dedupeByIdStable<T>(
  items: readonly T[],
  getId: (item: T) => string,
  options: { prefer?: "first" | "last" } = {},
): T[] {
  const prefer = options.prefer ?? "first";
  const result: T[] = [];
  const indexById = new Map<string, number>();
  for (const item of items) {
    const id = getId(item);
    if (!id) continue;
    const existingIndex = indexById.get(id);
    if (existingIndex === undefined) {
      indexById.set(id, result.length);
      result.push(item);
    } else if (prefer === "last") {
      result[existingIndex] = item;
    }
  }
  return result;
}

function parseSortableTimestamp(value: string | number | null | undefined): number {
  if (typeof value === "number") return Number.isFinite(value) ? value : 0;
  if (typeof value === "string" && value.trim()) {
    const parsed = Date.parse(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
}

export function mergePaginatedItems<T>(
  existing: readonly T[],
  incoming: readonly T[],
  getId: (item: T) => string,
  options: {
    getTimestamp?: (item: T) => string | number | null | undefined;
    sortOrder?: "preserve" | "asc" | "desc";
    prefer?: "first" | "last";
  } = {},
): T[] {
  const merged = dedupeByIdStable([...existing, ...incoming], getId, {
    prefer: options.prefer ?? "last",
  });
  const sortOrder = options.sortOrder ?? "preserve";
  const getTimestamp = options.getTimestamp;
  if (sortOrder === "preserve" || !getTimestamp) return merged;
  const direction = sortOrder === "asc" ? 1 : -1;
  return merged
    .map((item, index) => ({ item, index, ts: parseSortableTimestamp(getTimestamp(item)) }))
    .sort((a, b) => (a.ts - b.ts) * direction || a.index - b.index)
    .map((entry) => entry.item);
}

export function clampMonotonicWindow(
  currentLimit: number,
  delta: number,
  options: { min?: number; max?: number; total?: number } = {},
): number {
  const min = Number.isFinite(options.min) && (options.min ?? 0) > 0 ? Math.trunc(options.min!) : DEFAULT_SEARCH_PAGE_SIZE;
  const rawMax = Number.isFinite(options.max) && (options.max ?? 0) >= min ? Math.trunc(options.max!) : Math.max(min, MAX_SEARCH_WINDOW_SIZE);
  const max = Number.isFinite(options.total) && (options.total ?? 0) >= 0
    ? Math.max(min, Math.min(rawMax, Math.trunc(options.total!)))
    : rawMax;
  const safeCurrent = Number.isFinite(currentLimit) ? Math.max(min, Math.trunc(currentLimit)) : min;
  const safeDelta = Number.isFinite(delta) && delta > 0 ? Math.trunc(delta) : 0;
  return Math.min(max, Math.max(safeCurrent, safeCurrent + safeDelta));
}

export function mergeWorkStateSummaries(
  base: WorkStateCounts,
  incoming: unknown,
): WorkStateCounts {
  const source = isPlainObject(incoming) ? incoming : {};
  return {
    working: safeNonNegativeInt(base.working) + safeNonNegativeInt(source.working),
    blocked: safeNonNegativeInt(base.blocked) + safeNonNegativeInt(source.blocked),
    needs_review: safeNonNegativeInt(base.needs_review) + safeNonNegativeInt(source.needs_review),
  };
}

export function hasTechnicalJargon(text: string): boolean {
  return JARGON_DETECTION_RE.test(text);
}

export function hasSecretLeak(text: string): boolean {
  return SECRET_DETECTION_RE.test(text);
}

export function redactSensitiveErrorText(raw: string): string {
  if (!raw) return "";
  return raw
    .replace(PEM_BLOCK_RE, "[已隐藏敏感内容]")
    .replace(JWT_TOKEN_RE, "[已隐藏凭据]")
    .replace(BEARER_TOKEN_RE, "[已隐藏凭据]")
    .replace(SECRET_PREFIX_RE, "[已隐藏凭据]")
    .replace(QUERY_SECRET_RE, "$1[已隐藏]")
    .replace(HEX_ADDRESS_RE, "[已隐藏地址]")
    .replace(INTERNAL_URL_RE, "[内部地址]")
    .replace(API_PATH_RE, "[接口路径]")
    .replace(STACK_LINE_RE, "")
    .replace(BIDI_OR_CONTROL_RE, " ")
    .replace(/\s+/gu, " ")
    .trim();
}

export function sanitizeUserFacingJargon(text: string): string {
  let cleaned = redactSensitiveErrorText(text);
  for (const [pattern, replacement] of JARGON_REPLACEMENTS) {
    cleaned = cleaned.replace(pattern, replacement);
  }
  return cleaned.trim();
}

export function maskAddress(address: string): string {
  const trimmed = address.trim();
  if (!trimmed) return "未登记身份";
  if (/^0x[0-9a-fA-F]+$/u.test(trimmed)) return "已绑定身份";
  return redactSensitiveErrorText(trimmed).slice(0, 32) || "已绑定身份";
}

export function isAbortError(error: unknown): boolean {
  if (!error || typeof error !== "object") return false;
  return "name" in error && (error as { name?: unknown }).name === "AbortError";
}

export function isRetryableHttpStatus(status: number | undefined): boolean {
  if (typeof status !== "number" || !Number.isFinite(status)) return false;
  const code = Math.trunc(status);
  return code === 408 || code === 429 || (code >= 500 && code <= 599);
}

export function isNonRetryableInviteStatus(status: unknown): boolean {
  return status === 404 || status === 410 || status === 409;
}

function isNetworkFailureMessage(text: string): boolean {
  return /failed to fetch|networkerror|load failed|network request failed|econnrefused|enotfound|err_internet_disconnected/iu.test(text);
}

function readErrorStatus(error: unknown): number | undefined {
  if (!error || typeof error !== "object") return undefined;
  const raw = (error as { status?: unknown }).status;
  return typeof raw === "number" && Number.isFinite(raw) ? Math.trunc(raw) : undefined;
}

export function mapApiErrorToPlainChinese(input: {
  status?: number;
  code?: string;
  message?: string;
  error?: unknown;
  isNetworkError?: boolean;
}): PlainErrorMapping {
  const status = typeof input.status === "number" && Number.isFinite(input.status)
    ? Math.trunc(input.status)
    : readErrorStatus(input.error);
  const rawMessage = input.message ?? (input.error instanceof Error ? input.error.message : "");

  if (isAbortError(input.error)) {
    return { message: "这次操作已取消，需要时可以再试。", retryable: true, category: "aborted" };
  }
  if (input.error instanceof SyntaxError) {
    return { message: "收到的数据格式有点异常，请刷新后再试。", retryable: true, category: "malformed" };
  }
  if (status === 401) {
    return { message: "登录已过期，请重新登录后再试。", retryable: false, category: "auth" };
  }
  if (status === 403) {
    return { message: "你暂时没有执行这项操作的权限。", retryable: false, category: "permission" };
  }
  if (status === 404) {
    return { message: "没找到对应的内容，可能已被移出或删除。", retryable: false, category: "not_found" };
  }
  if (status === 408) {
    return { message: "请求等待超时了，请稍后再试。", retryable: true, category: "timeout" };
  }
  if (status === 409) {
    return { message: "内容刚刚有更新，请刷新后再试。", retryable: false, category: "conflict" };
  }
  if (status === 410) {
    return { message: "这条链接或内容已经过期了。", retryable: false, category: "not_found" };
  }
  if (status === 429) {
    return { message: "操作有点频繁，请稍等一会儿再试。", retryable: true, category: "rate_limit" };
  }
  if (status !== undefined && status >= 500 && status <= 599) {
    return { message: "服务暂时开小差了，请稍后再试。", retryable: true, category: "server" };
  }
  if (input.isNetworkError || (input.error instanceof TypeError && isNetworkFailureMessage(rawMessage)) || isNetworkFailureMessage(rawMessage)) {
    return { message: "网络不太稳定，请检查连接后重试。", retryable: true, category: "network" };
  }
  if (status !== undefined && status >= 400 && status < 500) {
    return { message: "请求没有通过检查，请确认内容后重试。", retryable: false, category: "client" };
  }
  return { message: "暂时没能完成这次操作，请稍后重试。", retryable: true, category: "unknown" };
}

export function formatPlainErrorMessage(
  error: unknown,
  fallback: string,
  status?: number,
): string {
  const safeFallback = sanitizeUserFacingJargon(fallback).slice(0, MAX_ERROR_MESSAGE_LENGTH)
    || "暂时没能完成这次操作，请稍后重试。";
  const resolvedStatus = typeof status === "number" && Number.isFinite(status)
    ? Math.trunc(status)
    : readErrorStatus(error);
  if (resolvedStatus !== undefined || isAbortError(error) || error instanceof SyntaxError || error instanceof TypeError) {
    return mapApiErrorToPlainChinese({ status: resolvedStatus, error }).message;
  }
  if (error instanceof Error && error.message.trim()) {
    const cleaned = sanitizeUserFacingJargon(error.message).slice(0, MAX_ERROR_MESSAGE_LENGTH);
    if (!cleaned || /^\[.*\]$/u.test(cleaned)) return safeFallback;
    if (isNetworkFailureMessage(error.message)) {
      return mapApiErrorToPlainChinese({ isNetworkError: true }).message;
    }
    if (/^(?:failed to |invalid |unexpected |error\b)/iu.test(cleaned)) {
      return safeFallback;
    }
    return cleaned;
  }
  return safeFallback;
}

export function summarizeErrorForDisplay(error: unknown, fallback: string): string {
  return formatPlainErrorMessage(error, fallback);
}

export function createRequestSequenceGuard(): RequestSequenceGuard {
  let seq = 0;
  return {
    next() {
      seq += 1;
      return seq;
    },
    isLatest(candidate: number) {
      return Number.isInteger(candidate) && candidate > 0 && candidate === seq;
    },
    invalidate() {
      seq += 1;
      return seq;
    },
    current() {
      return seq;
    },
  };
}

export function isCurrentRequestSeq(requestSeq: number, latestSeq: number): boolean {
  return Number.isInteger(requestSeq) && Number.isInteger(latestSeq) && requestSeq > 0 && requestSeq === latestSeq;
}

export function isScopedStateMatch(
  entryRoomId: string | null | undefined,
  activeRoomId: string | null | undefined,
): boolean {
  return Boolean(entryRoomId && activeRoomId && entryRoomId === activeRoomId);
}

export function resolveScopedValue<T extends { roomId: string }>(
  entry: T | null | undefined,
  activeRoomId: string,
): T | null {
  if (!entry || !isScopedStateMatch(entry.roomId, activeRoomId)) return null;
  return entry;
}

export function shouldAcceptAsyncResult(input: {
  requestSeq: number;
  latestSeq: number;
  requestRoomId: string;
  activeRoomId: string;
  cancelled?: boolean;
}): boolean {
  if (input.cancelled) return false;
  return isCurrentRequestSeq(input.requestSeq, input.latestSeq)
    && isScopedStateMatch(input.requestRoomId, input.activeRoomId);
}

export function computeRetryDelayMs(
  attempt: number,
  options: { baseMs?: number; maxMs?: number } = {},
): number {
  const baseMs = Number.isFinite(options.baseMs) && (options.baseMs ?? 0) > 0 ? Math.trunc(options.baseMs!) : 500;
  const maxMs = Number.isFinite(options.maxMs) && (options.maxMs ?? 0) >= baseMs ? Math.trunc(options.maxMs!) : 15_000;
  const safeAttempt = Number.isFinite(attempt) && attempt > 0 ? Math.min(30, Math.trunc(attempt)) : 0;
  return Math.min(maxMs, baseMs * (2 ** safeAttempt));
}

export function createIdempotentActionLock(): IdempotentActionLock {
  const locked = new Set<string>();
  return {
    tryAcquire(key: string) {
      const normalized = key.trim();
      if (!normalized || locked.has(normalized)) return false;
      locked.add(normalized);
      return true;
    },
    release(key: string) {
      locked.delete(key.trim());
    },
    isLocked(key: string) {
      return locked.has(key.trim());
    },
    size() {
      return locked.size;
    },
    clear() {
      locked.clear();
    },
  };
}

export async function runWithActionLock<T>(
  lock: IdempotentActionLock,
  key: string,
  action: () => Promise<T>,
): Promise<ActionLockRunResult<T>> {
  if (!lock.tryAcquire(key)) {
    return { executed: false };
  }
  try {
    const value = await action();
    return { executed: true, value };
  } finally {
    lock.release(key);
  }
}

export function buildDecisionLockKey(roomId: string, requestId: string, action = "decide"): string {
  return `${roomId.trim()}::${requestId.trim()}::${action.trim()}`;
}

export function buildSeatLockKey(
  roomId: string,
  seatId: string,
  action: "remove" | "pause" | "mode",
): string {
  return `seat::${roomId.trim()}::${seatId.trim()}::${action}`;
}

export function shouldRunSyncTick(input: {
  cancelled: boolean;
  running: boolean;
  hidden: boolean;
}): boolean {
  return !input.cancelled && !input.running && !input.hidden;
}

export function dedupeSenderOptions(
  entries: readonly (readonly [string, string])[],
): Array<[string, string]> {
  const options = new Map<string, string>();
  for (const [id, label] of entries) {
    const cleanId = id.trim();
    if (!cleanId || options.has(cleanId)) continue;
    const cleanLabel = redactSensitiveErrorText(label).trim() || cleanId.slice(0, 8);
    options.set(cleanId, cleanLabel);
  }
  return [...options.entries()];
}

export function normalizeSeatWorkStatePatch<T extends { seatId: string; workState: string }>(
  rows: readonly T[],
  seatId: string,
  nextState: T["workState"],
): T[] {
  return rows.map((row) => (row.seatId === seatId ? { ...row, workState: nextState } : row));
}

export function normalizeChatMessageList<T extends { id?: string; created_at?: string }>(
  items: unknown,
): T[] {
  if (!Array.isArray(items)) return [];
  const valid = items.filter((item): item is T => isPlainObject(item));
  const withIds = valid.filter((item) => typeof item.id === "string" && item.id.length > 0);
  if (withIds.length !== valid.length) {
    return valid;
  }
  return dedupeByIdStable(valid, (item) => item.id ?? "", { prefer: "last" });
}

export function hasInvalidatedRoomContext(prevRoomId: string, nextRoomId: string): boolean {
  return prevRoomId.trim() !== nextRoomId.trim();
}

export function mergeChecklistOutbox<T extends { eventId: string; roomId: string }>(
  existing: readonly T[],
  incoming: readonly T[],
  roomId: string,
): T[] {
  const seen = new Set<string>();
  const result: T[] = [];
  for (const item of [...existing, ...incoming]) {
    if (!item || item.roomId !== roomId || !item.eventId || seen.has(item.eventId)) continue;
    seen.add(item.eventId);
    result.push(item);
  }
  return result;
}

export function sanitizeChecklistDedupeKey(raw: string): string | null {
  const compact = raw.replace(/[^a-zA-Z0-9_-]/gu, "").slice(0, 80);
  return compact || null;
}

export function mergeUniqueRevocations<T extends { id: string; status: string; target_seat_id?: string | null; target_user_id?: string | null }>(
  rows: unknown,
  seatId: string,
  agentUserId: string,
): T[] {
  if (!Array.isArray(rows)) return [];
  const matching = rows.filter((row): row is T =>
    isPlainObject(row)
    && typeof row.id === "string"
    && row.status === "revoking"
    && (row.target_seat_id === seatId || row.target_user_id === agentUserId),
  );
  return dedupeByIdStable(matching, (row) => row.id, { prefer: "first" });
}
