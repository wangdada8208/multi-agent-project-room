/**
 * Shared pure-domain and API-client boundary guards.
 * No DOM, no React, no network I/O — zero runtime dependency footprint.
 */

export const DANGEROUS_PROTOTYPE_KEYS = new Set<string>([
  "__proto__",
  "constructor",
  "prototype",
]);

export const MAX_PALETTE_QUERY_CHARS = 256;
export const MAX_CODE_BLOCK_SUMMARY_LINES = 50_000;
export const MAX_ACTION_CARD_INPUT_CHARS = 128 * 1024;
export const MAX_PROTOTYPE_SCAN_DEPTH = 16;

// C0/C1 control chars, zero-width spaces/joiners, bidi overrides/isolates, and BOM.
const CONTROL_OR_ZERO_WIDTH_RE = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/gu;
const CONTROL_OR_ZERO_WIDTH_TEST_RE = /[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/u;
// Same set excluding tab/newline/CR for single-line collapsing.
const CONTROL_OR_ZERO_WIDTH_EXCEPT_WS_RE = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/gu;
const DANGEROUS_SCHEME_RE = /^(?:javascript|data|vbscript|file|blob):/iu;
const HAS_SCHEME_RE = /^[a-z][a-z0-9+.-]*:/iu;
const MAX_SAFE_INT_CEILING = Number.MAX_SAFE_INTEGER;

export function isDangerousPrototypeKey(key: string): boolean {
  return DANGEROUS_PROTOTYPE_KEYS.has(key);
}

export function isPlainRecord(value: unknown): value is Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

export function safeRecordLookup<T>(
  record: Readonly<Record<string, T>> | null | undefined,
  key: string,
): T | undefined {
  if (!record || typeof record !== "object") return undefined;
  if (isDangerousPrototypeKey(key)) return undefined;
  if (!Object.prototype.hasOwnProperty.call(record, key)) return undefined;
  return record[key];
}

export function stripPrototypeKeys<T extends Record<string, unknown>>(
  record: T | null | undefined,
): Record<string, unknown> {
  const clean: Record<string, unknown> = {};
  if (!record || typeof record !== "object") return clean;
  for (const key of Object.keys(record)) {
    if (isDangerousPrototypeKey(key)) continue;
    clean[key] = record[key];
  }
  return clean;
}

export function pruneDangerousPrototypeKeysInPlace(
  record: Record<string, unknown>,
): Record<string, unknown> {
  for (const key of DANGEROUS_PROTOTYPE_KEYS) {
    if (Object.prototype.hasOwnProperty.call(record, key)) {
      delete record[key];
    }
  }
  return record;
}

export function containsDangerousPrototypeKeyDeep(
  value: unknown,
  maxDepth = MAX_PROTOTYPE_SCAN_DEPTH,
): boolean {
  if (maxDepth < 0 || value === null || typeof value !== "object") return false;
  if (Array.isArray(value)) {
    for (const item of value) {
      if (containsDangerousPrototypeKeyDeep(item, maxDepth - 1)) return true;
    }
    return false;
  }
  const ownKeys = Object.getOwnPropertyNames(value);
  for (const key of ownKeys) {
    if (isDangerousPrototypeKey(key)) return true;
    const child = (value as Record<string, unknown>)[key];
    if (containsDangerousPrototypeKeyDeep(child, maxDepth - 1)) return true;
  }
  return false;
}

export function stripControlAndZeroWidthChars(raw: string): string {
  if (!raw) return "";
  return raw.replace(CONTROL_OR_ZERO_WIDTH_RE, "");
}

export function capInputLength(raw: string, maxChars: number): string {
  const limit = clampNonNegativeInt(maxChars);
  if (limit === 0 || !raw) return "";
  if (raw.length <= limit) return raw;
  const codePoints = Array.from(raw);
  if (codePoints.length <= limit) return raw;
  return codePoints.slice(0, limit).join("");
}

export function sanitizeSingleLineText(raw: string, maxChars?: number): string {
  if (!raw) return "";
  const cleaned = raw
    .replace(/[\t\r\n]+/gu, " ")
    .replace(CONTROL_OR_ZERO_WIDTH_EXCEPT_WS_RE, "")
    .replace(/\s+/gu, " ")
    .trim();
  return maxChars === undefined ? cleaned : capInputLength(cleaned, maxChars);
}

export function safeStringField(value: unknown, maxChars?: number): string | null {
  if (typeof value !== "string") return null;
  const cleaned = stripControlAndZeroWidthChars(value).trim();
  if (!cleaned) return null;
  return maxChars === undefined ? cleaned : capInputLength(cleaned, maxChars);
}

export function normalizeBoundedQuery(
  raw: string,
  maxChars = MAX_PALETTE_QUERY_CHARS,
): string {
  if (!raw) return "";
  const stripped = stripControlAndZeroWidthChars(raw);
  const capped = capInputLength(stripped, maxChars);
  return capped.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
}

export function normalizeTokenKey(raw: string, maxChars = 128): string {
  const cleaned = capInputLength(stripControlAndZeroWidthChars(raw), maxChars);
  return cleaned.trim().toLowerCase().replace(/[_.\s]+/gu, "-");
}

function stripAsciiControlsAndWhitespace(raw: string): string {
  return raw.replace(/[\u0000-\u0020\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]+/gu, "");
}

/** Strict absolute http(s) URL check that defeats control-char / whitespace scheme smuggling. */
export function isSafeAbsoluteHttpUrl(raw: string): boolean {
  if (typeof raw !== "string") return false;
  const collapsed = stripAsciiControlsAndWhitespace(raw);
  if (!collapsed || DANGEROUS_SCHEME_RE.test(collapsed)) return false;
  const trimmed = raw.trim();
  if (CONTROL_OR_ZERO_WIDTH_TEST_RE.test(trimmed)) return false;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

/** Safe navigation/redirect/preview URL: relative same-origin path (no // or \\), fragment, or http(s). */
export function isSafeNavigationUrl(raw: string): boolean {
  if (typeof raw !== "string") return false;
  const collapsed = stripAsciiControlsAndWhitespace(raw);
  if (!collapsed || DANGEROUS_SCHEME_RE.test(collapsed)) return false;
  const trimmed = raw.trim();
  if (CONTROL_OR_ZERO_WIDTH_TEST_RE.test(trimmed)) return false;
  if (trimmed.startsWith("#")) return true;
  if (trimmed.startsWith("/")) {
    return !trimmed.startsWith("//") && !trimmed.includes("\\");
  }
  if (HAS_SCHEME_RE.test(trimmed)) {
    return isSafeAbsoluteHttpUrl(trimmed);
  }
  return false;
}

export function isSafePathSegment(raw: string): boolean {
  if (typeof raw !== "string") return false;
  if (CONTROL_OR_ZERO_WIDTH_TEST_RE.test(raw)) return false;
  const trimmed = raw.trim();
  if (!trimmed || trimmed === "." || trimmed === "..") return false;
  if (trimmed.includes("/") || trimmed.includes("\\")) return false;
  return true;
}

/** Sanitizes and percent-encodes a single URL path segment; throws if empty or unsafe. */
export function encodeSafePathSegment(raw: string): string {
  if (typeof raw !== "string") {
    throw new Error("无效的路径标识");
  }
  const trimmed = stripControlAndZeroWidthChars(raw).trim();
  if (!trimmed || trimmed === "." || trimmed === "..") {
    throw new Error("无效的路径标识");
  }
  return encodeURIComponent(trimmed);
}

export function clampSafeInt(
  value: number,
  min: number,
  max: number,
  fallback: number,
): number {
  const safeMin = Number.isFinite(min) ? Math.floor(min) : 0;
  const safeMax = Number.isFinite(max) ? Math.floor(max) : MAX_SAFE_INT_CEILING;
  const lo = Math.min(safeMin, safeMax);
  const hi = Math.max(safeMin, safeMax);
  const safeFallback = Number.isFinite(fallback)
    ? Math.max(lo, Math.min(hi, Math.round(fallback)))
    : lo;
  if (typeof value !== "number" || !Number.isFinite(value)) return safeFallback;
  return Math.max(lo, Math.min(hi, Math.round(value)));
}

export function clampNonNegativeInt(
  value: number,
  max?: number,
): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return 0;
  const floored = Math.floor(value);
  if (max === undefined || !Number.isFinite(max) || max < 0) return floored;
  return Math.min(Math.floor(max), floored);
}

export function normalizeSafeTimestampMs(iso: string | null | undefined): number | null {
  if (typeof iso !== "string") return null;
  const cleaned = stripControlAndZeroWidthChars(iso).trim();
  if (!cleaned) return null;
  const parsed = Date.parse(cleaned);
  return Number.isFinite(parsed) ? parsed : null;
}

export function compareTextStable(left: string, right: string, locale = "zh-CN"): number {
  const primary = left.localeCompare(right, locale);
  if (primary !== 0) return primary;
  if (left < right) return -1;
  if (left > right) return 1;
  return 0;
}

export function dedupeByKey<T>(
  items: readonly T[],
  keyOf: (item: T) => string | null | undefined,
): T[] {
  const seen = new Set<string>();
  const result: T[] = [];
  for (const item of items) {
    const key = keyOf(item);
    if (!key || seen.has(key)) continue;
    seen.add(key);
    result.push(item);
  }
  return result;
}
