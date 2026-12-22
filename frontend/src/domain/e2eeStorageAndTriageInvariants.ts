/**
 * Pure domain invariants for Wave 217C:
 * - Chunked encrypted attachment bounds & integrity checks
 * - Prototype-pollution-safe JSON parsing & plain-record guards
 * - Fault-tolerant localStorage access helpers (quota / disabled / corrupt storage)
 * - Loopback port/path validation for local helper & owner console clients
 * - Control-character stripping, monotonic risk-tier escalation, ReDoS-free @mention parsing,
 *   stable deduplication, and deterministic sorting helpers
 *
 * Zero dependencies, zero DOM assumptions, zero side effects.
 */

export const FORBIDDEN_OBJECT_KEYS: ReadonlySet<string> = new Set([
  "__proto__",
  "constructor",
  "prototype",
]);

const BASE64URL_SAFE_RE = /^[A-Za-z0-9_-]*$/u;
const CONTROL_CHARS_MULTILINE_SAFE_RE = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/gu;
const CONTROL_CHARS_ALL_RE = /[\u0000-\u001F\u007F]/gu;
const CONTROL_CHARS_MULTILINE_TEST_RE = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/u;
const CONTROL_CHARS_ALL_TEST_RE = /[\u0000-\u001F\u007F]/u;

/* -------------------------------------------------------------------------- */
/*  1. Prototype-pollution guards & safe JSON parsing                         */
/* -------------------------------------------------------------------------- */

export function hasForbiddenOwnKey(value: object): boolean {
  for (const key of Object.keys(value)) {
    if (FORBIDDEN_OBJECT_KEYS.has(key)) return true;
  }
  return false;
}

function hasDeepForbiddenOwnKey(value: unknown, maxDepth = 32): boolean {
  if (maxDepth < 0) return true;
  if (value === null || typeof value !== "object") return false;
  if (Array.isArray(value)) {
    for (let i = 0; i < value.length; i += 1) {
      if (hasDeepForbiddenOwnKey(value[i], maxDepth - 1)) return true;
    }
    return false;
  }
  if (hasForbiddenOwnKey(value)) return true;
  for (const key of Object.keys(value)) {
    if (hasDeepForbiddenOwnKey((value as Record<string, unknown>)[key], maxDepth - 1)) return true;
  }
  return false;
}

export function isSafePlainRecord(value: unknown): value is Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return false;
  const proto = Object.getPrototypeOf(value);
  if (proto !== Object.prototype && proto !== null) return false;
  return !hasForbiddenOwnKey(value);
}

export function toSafeNullProtoRecord(input: unknown): Record<string, unknown> {
  const out = Object.create(null) as Record<string, unknown>;
  if (input === null || typeof input !== "object" || Array.isArray(input)) return out;
  for (const [key, val] of Object.entries(input)) {
    if (!FORBIDDEN_OBJECT_KEYS.has(key)) {
      out[key] = val;
    }
  }
  return out;
}

export function parseSafeJsonValue(raw: string, maxDepth = 32): { ok: true; value: unknown } | { ok: false } {
  if (typeof raw !== "string" || !raw) return { ok: false };
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return { ok: false };
  }
  if (hasDeepForbiddenOwnKey(parsed, maxDepth)) return { ok: false };
  return { ok: true, value: parsed };
}

export function parseSafeJsonObject(raw: string, maxDepth = 32): Record<string, unknown> | null {
  const result = parseSafeJsonValue(raw, maxDepth);
  if (!result.ok || !isSafePlainRecord(result.value)) return null;
  return result.value;
}

/* -------------------------------------------------------------------------- */
/*  2. Numeric, integer & timestamp invariants                                */
/* -------------------------------------------------------------------------- */

export function isSafeNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

export function toSafeNonNegativeIntOrNull(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return null;
  const floored = Math.floor(value);
  return Number.isSafeInteger(floored) ? floored : null;
}

export function clampNonNegativeInt(value: unknown, max?: number): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return 0;
  const floored = Math.floor(value);
  if (typeof max === "number" && Number.isFinite(max) && max >= 0) {
    return Math.min(floored, Math.floor(max));
  }
  return floored;
}

export function clampPositiveInt(value: unknown, fallback: number, min = 1, max?: number): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return fallback;
  const floored = Math.floor(value);
  if (floored < min) return fallback;
  if (typeof max === "number" && Number.isFinite(max) && max >= min) {
    return Math.min(floored, Math.floor(max));
  }
  return floored;
}

export function parseFiniteTimestampOrNull(value: string | number | null | undefined): number | null {
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Date.parse(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

export function parseFiniteTimestampMs(value: string | number | null | undefined): number {
  return parseFiniteTimestampOrNull(value) ?? 0;
}

export function toSafePositiveTimestamp(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : 0;
}

export function wrapCyclicIndex(index: number, length: number): number {
  if (!Number.isFinite(length) || length <= 0) return -1;
  const size = Math.floor(length);
  const current = Number.isFinite(index) ? Math.trunc(index) : 0;
  return ((current % size) + size) % size;
}

/* -------------------------------------------------------------------------- */
/*  3. Chunked encrypted attachment boundary & integrity invariants           */
/* -------------------------------------------------------------------------- */

export function isValidChunkByteSize(byteSize: unknown, maxBytes: number): byteSize is number {
  return isSafeNonNegativeInteger(byteSize)
    && Number.isSafeInteger(maxBytes)
    && maxBytes >= 0
    && byteSize <= maxBytes;
}

export function isValidChunkCount(chunkCount: unknown, maxChunks: number): chunkCount is number {
  return isSafeNonNegativeInteger(chunkCount)
    && Number.isSafeInteger(maxChunks)
    && maxChunks >= 0
    && chunkCount <= maxChunks;
}

export function isValidChunkIndex(index: unknown, chunkLimit: number): index is number {
  return isSafeNonNegativeInteger(index)
    && Number.isSafeInteger(chunkLimit)
    && chunkLimit > 0
    && index < chunkLimit;
}

export function computeExpectedChunkCount(byteSize: number, chunkPlaintextBytes: number, maxBytes: number): number | null {
  if (!isValidChunkByteSize(byteSize, maxBytes)) return null;
  if (!Number.isSafeInteger(chunkPlaintextBytes) || chunkPlaintextBytes <= 0) return null;
  return byteSize === 0 ? 0 : Math.ceil(byteSize / chunkPlaintextBytes);
}

export function computeExpectedChunkPlaintextBytes(
  byteSize: number,
  chunkIndex: number,
  chunkPlaintextBytes: number,
  maxBytes: number,
): number | null {
  const count = computeExpectedChunkCount(byteSize, chunkPlaintextBytes, maxBytes);
  if (count === null || count === 0) return null;
  if (!isValidChunkIndex(chunkIndex, count)) return null;
  const start = chunkIndex * chunkPlaintextBytes;
  return Math.min(chunkPlaintextBytes, Math.max(0, byteSize - start));
}

export function isValidChunkCiphertextLength(
  byteLength: unknown,
  chunkPlaintextBytes: number,
  tagBytes: number,
): byteLength is number {
  if (!isSafeNonNegativeInteger(byteLength)) return false;
  if (!Number.isSafeInteger(chunkPlaintextBytes) || chunkPlaintextBytes <= 0) return false;
  if (!Number.isSafeInteger(tagBytes) || tagBytes <= 0) return false;
  return byteLength >= tagBytes && byteLength <= chunkPlaintextBytes + tagBytes;
}

export function isValidIvLength(iv: Uint8Array | null | undefined, expectedBytes: number): boolean {
  return iv instanceof Uint8Array
    && Number.isSafeInteger(expectedBytes)
    && expectedBytes > 0
    && iv.byteLength === expectedBytes;
}

export function isValidBase64UrlString(value: unknown): value is string {
  return typeof value === "string" && value.length % 4 !== 1 && BASE64URL_SAFE_RE.test(value);
}

export function constantTimeEqualStrings(left: string, right: string): boolean {
  if (left.length !== right.length) return false;
  let diff = 0;
  for (let i = 0; i < left.length; i += 1) {
    diff |= left.charCodeAt(i) ^ right.charCodeAt(i);
  }
  return diff === 0;
}

export function isSafeStorageToken(value: unknown, maxLength: number): value is string {
  if (typeof value !== "string") return false;
  const trimmed = value.trim();
  if (!trimmed || value.length > maxLength) return false;
  return !hasControlCharacters(value, false);
}

/* -------------------------------------------------------------------------- */
/*  4. Fault-tolerant localStorage & loopback boundary helpers                */
/* -------------------------------------------------------------------------- */

export type SafeStorageLike = Pick<Storage, "getItem" | "setItem" | "removeItem"> &
  Partial<Pick<Storage, "key" | "length">>;

export function safeStorageLength(storage: SafeStorageLike | undefined): number {
  if (!storage) return 0;
  try {
    const length = storage.length;
    if (typeof length !== "number") return 0;
    return clampNonNegativeInt(length);
  } catch {
    return 0;
  }
}

export function safeStorageKey(storage: SafeStorageLike | undefined, index: number): string | null {
  if (!storage || typeof storage.key !== "function" || !isSafeNonNegativeInteger(index)) return null;
  try {
    const key = storage.key(index);
    return typeof key === "string" ? key : null;
  } catch {
    return null;
  }
}

export function safeStorageGetItem(storage: SafeStorageLike | undefined, key: string): string | null {
  if (!storage || typeof key !== "string") return null;
  try {
    const value = storage.getItem(key);
    return typeof value === "string" ? value : null;
  } catch {
    return null;
  }
}

export function safeStorageSetItem(storage: SafeStorageLike | undefined, key: string, value: string): boolean {
  if (!storage || typeof key !== "string" || typeof value !== "string") return false;
  try {
    storage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

export function safeStorageRemoveItem(storage: SafeStorageLike | undefined, key: string): boolean {
  if (!storage || typeof key !== "string") return false;
  try {
    storage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}

export function isValidLoopbackPort(port: unknown): port is number {
  return typeof port === "number" && Number.isSafeInteger(port) && port >= 1 && port <= 65535;
}

export function isSafeLoopbackPath(path: unknown): path is string {
  if (typeof path !== "string" || !path.startsWith("/") || path.startsWith("//")) return false;
  if (path.includes("\\") || hasControlCharacters(path, false)) return false;
  return true;
}

/* -------------------------------------------------------------------------- */
/*  5. Text hygiene, monotonic risk, ReDoS-free @mentions & stable ordering   */
/* -------------------------------------------------------------------------- */

export function hasControlCharacters(text: string, preserveWhitespace = true): boolean {
  if (typeof text !== "string") return false;
  return preserveWhitespace
    ? CONTROL_CHARS_MULTILINE_TEST_RE.test(text)
    : CONTROL_CHARS_ALL_TEST_RE.test(text);
}

export function stripControlCharacters(text: string, preserveWhitespace = true): string {
  if (typeof text !== "string") return "";
  return preserveWhitespace
    ? text.replace(CONTROL_CHARS_MULTILINE_SAFE_RE, "")
    : text.replace(CONTROL_CHARS_ALL_RE, "");
}

export function collapseSafeText(text: unknown, maxChars?: number): string {
  if (typeof text !== "string") return "";
  const cleaned = stripControlCharacters(text, false).replace(/\s+/gu, " ").trim();
  if (typeof maxChars === "number" && Number.isFinite(maxChars) && maxChars >= 0) {
    return cleaned.slice(0, Math.floor(maxChars));
  }
  return cleaned;
}

export function truncateCodePointsSafe(text: string, maxChars: number): {
  text: string;
  truncated: boolean;
} {
  const safeText = typeof text === "string" ? text : "";
  const limit = clampPositiveInt(maxChars, 1, 1);
  const codePoints = Array.from(safeText);
  if (codePoints.length <= limit) return { text: safeText, truncated: false };
  return { text: `${codePoints.slice(0, limit).join("")}…`, truncated: true };
}

export type MonotonicRiskLevel = "low" | "medium" | "high";

export function riskTierRank(tier: MonotonicRiskLevel): 0 | 1 | 2 {
  if (tier === "high") return 2;
  if (tier === "medium") return 1;
  return 0;
}

/** Monotonic join on the risk lattice: high risk can never be downgraded. */
export function escalateRiskTier(current: MonotonicRiskLevel, next: MonotonicRiskLevel): MonotonicRiskLevel {
  return riskTierRank(next) > riskTierRank(current) ? next : current;
}

export interface ParsedMentionToken {
  query: string;
  start: number;
  end: number;
}

/**
 * Linear-time backward scanner for `@query` right before `cursor`.
 * Immune to ReDoS regardless of input length or repetition of `@` / whitespace.
 */
export function parseTrailingMentionToken(text: string, cursor = text.length): ParsedMentionToken | null {
  if (typeof text !== "string" || text.length === 0) return null;
  const end = Number.isFinite(cursor)
    ? Math.max(0, Math.min(text.length, Math.trunc(cursor)))
    : text.length;
  if (end === 0) return null;

  let index = end - 1;
  while (index >= 0) {
    const ch = text[index];
    if (ch === "@") {
      if (index === 0 || /\s/u.test(text[index - 1])) {
        return {
          query: text.slice(index + 1, end),
          start: index,
          end,
        };
      }
      return null;
    }
    if (/\s/u.test(ch)) {
      return null;
    }
    index -= 1;
  }
  return null;
}

export function normalizeLookupKey(value: string): string {
  return stripControlCharacters(value, false).trim().toLocaleLowerCase();
}

export function dedupePreservingOrder<T>(items: readonly T[]): T[] {
  const seen = new Set<T>();
  const result: T[] = [];
  for (const item of items) {
    if (seen.has(item)) continue;
    seen.add(item);
    result.push(item);
  }
  return result;
}

export function dedupeByKeyPreservingOrder<T, K>(
  items: readonly T[],
  keyOf: (item: T) => K,
): T[] {
  const seen = new Set<K>();
  const result: T[] = [];
  for (const item of items) {
    const key = keyOf(item);
    if (seen.has(key)) continue;
    seen.add(key);
    result.push(item);
  }
  return result;
}

export function stableCompareStrings(left: string, right: string): number {
  if (left === right) return 0;
  return left < right ? -1 : 1;
}

export function stableSortByRank<T>(
  items: readonly T[],
  rankOf: (item: T) => number,
): T[] {
  return items
    .map((item, index) => ({ item, index, rank: rankOf(item) }))
    .sort((left, right) => {
      const safeLeft = Number.isFinite(left.rank) ? left.rank : Number.MAX_SAFE_INTEGER;
      const safeRight = Number.isFinite(right.rank) ? right.rank : Number.MAX_SAFE_INTEGER;
      if (safeLeft !== safeRight) return safeLeft - safeRight;
      return left.index - right.index;
    })
    .map((entry) => entry.item);
}
