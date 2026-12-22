/**
 * Pure domain invariant guards for XMTP E2EE boundaries, seat identity & group
 * member sync deduplication, theme/prefetch whitelisting, and waiting-draft slots.
 *
 * Constraints:
 * - Zero runtime imports (safe for main entry chunk and Landing 0 B WASM graph).
 * - Zero top-level side effects (fully tree-shakeable by Rollup/Vite).
 * - Total functions: never throw on malformed or untrusted runtime inputs.
 */

export type GuardedXmtpEnv = "dev" | "production" | "local";
export type GuardedThemePreference = "system" | "light" | "dark";
export type GuardedPrefetchRoute = "approvals" | "agents" | "room";
export type GuardedRoomTabId =
  | "members"
  | "tasks"
  | "dialogue"
  | "files"
  | "permissions"
  | "approvals"
  | "activity";
export type GuardedSeatWorkState = "idle" | "working" | "blocked" | "needs_review";
export type GuardedRemoteMcpScope = "read" | "write" | "tasks" | "approvals";
export type GuardedRevocationStatus = "revoking" | "revoked";
export type GuardedUnlockProgressStage = "opening" | "connecting" | "syncing" | "ready";
export type GuardedTrustTier = "local-cli" | "cloud-api" | "custom-webhook";

export interface GuardedTextMatchRange {
  start: number;
  end: number;
  match: boolean;
}

export const MAX_XMTP_TEXT_PAYLOAD_BYTES = 512 * 1024;
export const MAX_XMTP_SEARCH_QUERY_CHARS = 256;
export const MAX_XMTP_IDEMPOTENCY_KEY_CHARS = 160;
export const MAX_XMTP_INBOX_ID_CHARS = 128;
export const MAX_XMTP_GROUP_ID_CHARS = 160;
export const MAX_TEMPLATE_KEY_CHARS = 96;
export const MAX_WAITING_DRAFT_CHARS = 16_000;
export const MAX_PREFETCH_CACHE_SIZE = 16;
export const MIN_PBKDF2_ITERATIONS = 1;
export const MAX_PBKDF2_ITERATIONS = 5_000_000;

export const DEFAULT_ALLOWED_ATTACHMENT_BUCKETS = /* @__PURE__ */ Object.freeze([
  4 * 1024,
  16 * 1024,
  64 * 1024,
  256 * 1024,
  1024 * 1024,
  4 * 1024 * 1024,
  10 * 1024 * 1024,
] as const);

const ETH_ADDRESS_RE = /^0x[0-9a-fA-F]{40}$/u;
const PRIVATE_KEY_HEX_RE = /^0x[0-9a-fA-F]{64}$/u;
const PREFIXED_HEX_RE = /^0x(?:[0-9a-fA-F]{2})+$/u;
const SHA256_HEX_RE = /^[0-9a-fA-F]{64}$/u;
const BASE64URL_RE = /^[A-Za-z0-9_-]*$/u;
const SESSION_GEN_TOKEN_RE = /^[A-Za-z0-9._:-]{1,128}$/u;
const TEMPLATE_KEY_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$/u;
const CONTROL_CHARS_RE = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/gu;
const ALL_CONTROL_CHARS_RE = /[\u0000-\u001F\u007F]/gu;
const HAS_CONTROL_CHARS_RE = /[\u0000-\u001F\u007F]/u;
const SLOW_NETWORK_TYPES_RE = /^(?:slow-2g|2g|3g)$/iu;
const KNOWN_NETWORK_TYPES_RE = /^(?:slow-2g|2g|3g|4g)$/iu;
const REMOTE_MCP_SECRET_RE = /rmt_[A-Za-z0-9_-]{8,}/gu;

// ── Prototype-safety & object helpers ───────────────────────────────────────

export function isPlainRecord(value: unknown): value is Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

export function isPrototypePollutionKey(key: string): boolean {
  return key === "__proto__" || key === "constructor" || key === "prototype";
}

export function safeOwnValue<T>(
  record: Readonly<Record<string, T>> | null | undefined,
  key: string,
): T | undefined {
  if (!record || typeof key !== "string" || isPrototypePollutionKey(key)) return undefined;
  return Object.prototype.hasOwnProperty.call(record, key) ? record[key] : undefined;
}

// ── Strings, UTF-8 byte bounds & control-char sanitization ──────────────────

export function utf8ByteLength(text: string): number {
  let bytes = 0;
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    if (code <= 0x7f) {
      bytes += 1;
    } else if (code <= 0x7ff) {
      bytes += 2;
    } else if (code >= 0xd800 && code <= 0xdbff) {
      if (i + 1 < text.length) {
        const next = text.charCodeAt(i + 1);
        if (next >= 0xdc00 && next <= 0xdfff) {
          bytes += 4;
          i += 1;
          continue;
        }
      }
      // Unpaired high surrogate encodes as U+FFFD (3 bytes) in UTF-8.
      bytes += 3;
    } else {
      bytes += 3;
    }
  }
  return bytes;
}

export function isWithinUtf8ByteLimit(text: string, maxBytes = MAX_XMTP_TEXT_PAYLOAD_BYTES): boolean {
  if (typeof text !== "string" || !Number.isFinite(maxBytes) || maxBytes < 0) return false;
  // Fast upper bound: each UTF-16 code unit produces at most 3 UTF-8 bytes.
  if (text.length * 3 <= maxBytes) return true;
  if (text.length > maxBytes) return false;
  return utf8ByteLength(text) <= maxBytes;
}

export function stripControlChars(value: string, preserveNewlines = true): string {
  if (typeof value !== "string") return "";
  return value.replace(preserveNewlines ? CONTROL_CHARS_RE : ALL_CONTROL_CHARS_RE, "");
}

export function normalizeNonEmptyId(value: unknown, maxLength = 160): string | null {
  if (typeof value !== "string") return null;
  const cleaned = stripControlChars(value, false).trim();
  if (!cleaned || cleaned.length > maxLength || isPrototypePollutionKey(cleaned)) return null;
  return cleaned;
}

export function normalizeSearchQuery(raw: unknown, maxLength = MAX_XMTP_SEARCH_QUERY_CHARS): string {
  if (typeof raw !== "string") return "";
  const cleaned = stripControlChars(raw, false).trim();
  if (!cleaned) return "";
  const limit = Number.isInteger(maxLength) && maxLength > 0 ? maxLength : MAX_XMTP_SEARCH_QUERY_CHARS;
  return cleaned.length > limit ? cleaned.slice(0, limit) : cleaned;
}

export function isValidIdempotencyKey(value: unknown): value is string {
  if (typeof value !== "string") return false;
  const cleaned = value.trim();
  return cleaned.length > 0
    && cleaned.length <= MAX_XMTP_IDEMPOTENCY_KEY_CHARS
    && !HAS_CONTROL_CHARS_RE.test(cleaned);
}

/**
 * Compute non-overlapping case-insensitive match ranges without regex/ReDoS.
 * Invariant: concatenating text.slice(r.start, r.end) strictly equals text.
 */
export function computeSafeTextMatchRanges(text: string, query: string): GuardedTextMatchRange[] {
  if (!text) return [{ start: 0, end: 0, match: false }];
  const needle = normalizeSearchQuery(query).toLowerCase();
  if (!needle) return [{ start: 0, end: text.length, match: false }];
  const haystack = text.toLowerCase();
  const ranges: GuardedTextMatchRange[] = [];
  let cursor = 0;
  let found = haystack.indexOf(needle, cursor);
  while (found !== -1) {
    const matchEnd = found + needle.length;
    if (matchEnd > text.length) break;
    if (found > cursor) ranges.push({ start: cursor, end: found, match: false });
    ranges.push({ start: found, end: matchEnd, match: true });
    cursor = matchEnd;
    found = haystack.indexOf(needle, cursor);
  }
  if (cursor === 0) return [{ start: 0, end: text.length, match: false }];
  if (cursor < text.length) ranges.push({ start: cursor, end: text.length, match: false });
  return ranges;
}

export function clampMaxExcerptLength(maxLength: number, fallback = 132): number {
  if (!Number.isFinite(maxLength) || maxLength < 1) return fallback;
  return Math.min(2_000, Math.floor(maxLength));
}

// ── Numeric, timestamp, deadline & crypto-boundary checks ───────────────────

export function isSafeNonNegativeInt(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

export function isValidPbkdf2Iterations(value: unknown): value is number {
  return isSafeNonNegativeInt(value)
    && value >= MIN_PBKDF2_ITERATIONS
    && value <= MAX_PBKDF2_ITERATIONS;
}

export function isValidDraftRecordVersion(version: unknown): version is 1 | 2 {
  return version === 1 || version === 2;
}

export function isValidHexPrefixed(value: unknown): value is `0x${string}` {
  return typeof value === "string" && PREFIXED_HEX_RE.test(value);
}

export function isValidPrivateKeyHex(value: unknown): value is `0x${string}` {
  return typeof value === "string" && PRIVATE_KEY_HEX_RE.test(value);
}

export function isValidSha256Hex(value: unknown): value is string {
  return typeof value === "string" && SHA256_HEX_RE.test(value);
}

export function isValidBase64UrlToken(value: unknown): value is string {
  return typeof value === "string" && BASE64URL_RE.test(value) && value.length % 4 !== 1;
}

export function isAllowedBucketSize(value: unknown): value is number {
  if (typeof value !== "number" || !Number.isSafeInteger(value)) return false;
  return (DEFAULT_ALLOWED_ATTACHMENT_BUCKETS as readonly number[]).includes(value);
}

export function clampUnitRatio(ratio: number): number {
  if (!Number.isFinite(ratio)) return 0;
  return Math.min(1, Math.max(0, ratio));
}

export function clampRoundedMs(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.round(value * 10) / 10);
}

export function isValidIsoTimestamp(value: unknown): value is string {
  if (typeof value !== "string" || !value.trim()) return false;
  return Number.isFinite(Date.parse(value));
}

export function isValidMonotonicDeadline(endMs: number, nowMs: number): boolean {
  return Number.isFinite(endMs) && Number.isFinite(nowMs) && endMs > nowMs;
}

export function remainingDeadlineMs(endMs: number, nowMs: number): number {
  if (!Number.isFinite(endMs) || !Number.isFinite(nowMs)) return 0;
  return Math.max(0, endMs - nowMs);
}

export function isValidSessionGenerationToken(value: unknown): value is string {
  return typeof value === "string" && SESSION_GEN_TOKEN_RE.test(value);
}

export function isValidRoomStorageKey(value: unknown): value is string {
  if (typeof value !== "string" || HAS_CONTROL_CHARS_RE.test(value)) return false;
  const trimmed = value.trim();
  return trimmed.length > 0 && trimmed.length <= 256;
}

export function isSafeAttachmentId(value: unknown): value is string {
  return typeof value === "string"
    && value.trim().length > 0
    && value.length <= 96
    && !HAS_CONTROL_CHARS_RE.test(value);
}

export function isSafeAttachmentFileName(value: unknown): value is string {
  return typeof value === "string"
    && value.trim().length > 0
    && value.length <= 512
    && !HAS_CONTROL_CHARS_RE.test(value);
}

export function isSafeMimeType(value: unknown): value is string {
  return typeof value === "string"
    && value.length <= 200
    && !HAS_CONTROL_CHARS_RE.test(value);
}

// ── XMTP env, network policy & unlock stages ────────────────────────────────

export function parseXmtpEnvValue(raw: string | undefined): GuardedXmtpEnv {
  const value = typeof raw === "string" ? raw.trim() : "";
  if (value === "production" || value === "local") return value;
  return "dev";
}

export function isSlowEffectiveNetworkType(effectiveType: string | null | undefined): boolean {
  return typeof effectiveType === "string" && SLOW_NETWORK_TYPES_RE.test(effectiveType.trim());
}

export function isSafePrewarmNetworkType(effectiveType: string | null | undefined): boolean {
  return typeof effectiveType === "string" && KNOWN_NETWORK_TYPES_RE.test(effectiveType.trim());
}

export function isValidUnlockProgressStage(value: unknown): value is GuardedUnlockProgressStage {
  return value === "opening" || value === "connecting" || value === "syncing" || value === "ready";
}

// ── Seat identity, inboxId & group member sync deduplication ────────────────

export function isValidEthAddressFormat(address: unknown): address is string {
  return typeof address === "string" && ETH_ADDRESS_RE.test(address.trim());
}

export function normalizeEthAddress(address: unknown): string | null {
  if (typeof address !== "string") return null;
  const trimmed = address.trim();
  return ETH_ADDRESS_RE.test(trimmed) ? trimmed.toLowerCase() : null;
}

export function normalizeInboxId(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const cleaned = stripControlChars(value, false).trim();
  if (!cleaned || cleaned.length > MAX_XMTP_INBOX_ID_CHARS || isPrototypePollutionKey(cleaned)) {
    return null;
  }
  return cleaned;
}

export function isValidInboxId(value: unknown): value is string {
  return normalizeInboxId(value) !== null;
}

export function isValidGroupId(value: unknown): value is string {
  return typeof value === "string"
    && value.trim().length > 0
    && value.length <= MAX_XMTP_GROUP_ID_CHARS
    && !HAS_CONTROL_CHARS_RE.test(value);
}

/**
 * Deduplicate and normalize Ethereum addresses idempotently, skipping invalid,
 * empty, or excluded addresses while preserving first-seen order.
 */
export function dedupeNormalizedAddresses(
  rawAddresses: readonly (string | null | undefined)[],
  exclude?: ReadonlySet<string>,
): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const raw of rawAddresses) {
    const normalized = normalizeEthAddress(raw);
    if (!normalized || seen.has(normalized) || exclude?.has(normalized)) continue;
    seen.add(normalized);
    result.push(normalized);
  }
  return result;
}

export function normalizeAgentCatalogKey(value: string): string {
  if (typeof value !== "string") return "";
  return stripControlChars(value, false).trim().toLowerCase().replace(/[\s_]+/gu, "-");
}

export function resolveTrustTierFromKind(kind: string): GuardedTrustTier {
  if (typeof kind !== "string" || isPrototypePollutionKey(kind)) return "custom-webhook";
  switch (kind) {
    case "claude-code":
    case "codex":
    case "gemini-cli":
    case "cli-agent":
      return "local-cli";
    case "openai-compatible":
    case "http-model":
    case "cloud-agent":
      return "cloud-api";
    default:
      return "custom-webhook";
  }
}

export function isValidSeatWorkStateValue(value: unknown): value is GuardedSeatWorkState {
  return value === "idle" || value === "working" || value === "blocked" || value === "needs_review";
}

export function isAllowedRevocationStatus(value: unknown): value is GuardedRevocationStatus {
  return value === "revoking" || value === "revoked";
}

export function isValidRemoteMcpScopeValue(value: unknown): value is GuardedRemoteMcpScope {
  return value === "read" || value === "write" || value === "tasks" || value === "approvals";
}

export function isValidRemoteMcpUrl(value: string): boolean {
  if (typeof value !== "string" || !value.trim()) return false;
  try {
    const url = new URL(value);
    return (url.protocol === "https:" || url.protocol === "http:")
      && url.pathname.includes("/api/v1/mcp/")
      && !url.searchParams.has("token")
      && !url.hash;
  } catch {
    return false;
  }
}

export function redactRemoteMcpSecrets(message: string): string {
  if (typeof message !== "string") return "";
  return message.replace(REMOTE_MCP_SECRET_RE, "rmt_…");
}

// ── Theme, route prefetch, tabs, templates & waiting-draft slots ────────────

export function parseThemePreferenceValue(value: unknown): GuardedThemePreference {
  return value === "light" || value === "dark" || value === "system" ? value : "system";
}

export function isPrefetchableRoute(route: unknown): route is GuardedPrefetchRoute {
  return route === "approvals" || route === "agents" || route === "room";
}

export function canStartPrefetch(
  existingCount: number,
  alreadyCached: boolean,
  maxEntries = MAX_PREFETCH_CACHE_SIZE,
): boolean {
  if (alreadyCached) return false;
  if (!Number.isFinite(existingCount) || !Number.isFinite(maxEntries)) return false;
  return existingCount < Math.max(0, Math.floor(maxEntries));
}

export function isValidRoomTabId(value: unknown): value is GuardedRoomTabId {
  switch (value) {
    case "members":
    case "tasks":
    case "dialogue":
    case "files":
    case "permissions":
    case "approvals":
    case "activity":
      return true;
    default:
      return false;
  }
}

export function isTabAllowedInRoom(filter: string, isEncrypted: boolean): boolean {
  if (filter === "all") return true;
  if (!isValidRoomTabId(filter)) return false;
  return !(isEncrypted && filter === "files");
}

export function isValidTemplateKey(value: unknown): value is string {
  return typeof value === "string"
    && value.length <= MAX_TEMPLATE_KEY_CHARS
    && TEMPLATE_KEY_RE.test(value)
    && !isPrototypePollutionKey(value);
}

export function normalizeWaitingDraftKey(roomId: unknown): string | null {
  return normalizeNonEmptyId(roomId, 256);
}

export function sanitizeWaitingDraftText(text: unknown, maxLength = MAX_WAITING_DRAFT_CHARS): string {
  if (typeof text !== "string" || !text) return "";
  const limit = Number.isInteger(maxLength) && maxLength > 0 ? maxLength : MAX_WAITING_DRAFT_CHARS;
  return text.length > limit ? text.slice(0, limit) : text;
}
