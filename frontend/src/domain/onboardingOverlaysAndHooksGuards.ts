/**
 * Pure domain invariant guards for onboarding, workspace overlays, stream items,
 * keyboard shortcuts, quiet/archive state, notifications, viewport geometry, and
 * agent connection hooks.
 *
 * Zero React, DOM, XMTP, or network dependencies; zero side effects.
 * Tree-shakeable so entry/first-screen chunks stay within strict gzip budgets.
 */

export const MIN_VIEWPORT_WIDTH_PX = 1;
export const MAX_VIEWPORT_WIDTH_PX = 16_384;
export const DEFAULT_VIEWPORT_WIDTH_PX = 1024;
export const MAX_VIEWPORT_HEIGHT_PX = 16_384;
export const MAX_KEYBOARD_OVERLAP_PX = 4_096;

export const FALLBACK_DOCUMENT_TITLE = "Parlor";
export const MAX_DOCUMENT_TITLE_LENGTH = 80;

export const ENCRYPTED_NOTIFICATION_PLACEHOLDER = "收到一条新的加密消息，点开查看";
export const DEFAULT_NOTIFICATION_TITLE = "助手有新回复";
export const MAX_NOTIFICATION_TITLE_LENGTH = 64;
export const MAX_NOTIFICATION_BODY_LENGTH = 120;
export const MAX_NOTIFICATION_TAG_LENGTH = 128;

export const MAX_SAFE_ID_LENGTH = 256;
export const MAX_INVITE_TOKEN_LENGTH = 512;
export const MAX_QUIET_TIMESTAMP_MS = Number.MAX_SAFE_INTEGER;

const PROTOTYPE_KEYS = /*#__PURE__*/ new Set<string>([
  "__proto__",
  "constructor",
  "prototype",
  "toString",
  "valueOf",
  "hasOwnProperty",
  "isPrototypeOf",
  "propertyIsEnumerable",
  "toLocaleString",
]);

const CONTROL_AND_BIDI_RE = /[\u0000-\u001f\u007f-\u009f\u200e\u200f\u202a-\u202e\u2066-\u2069]/gu;
const WHITESPACE_RUN_RE = /\s+/gu;
const EMOJI_PICTOGRAPHIC_RE = /\p{Extended_Pictographic}/gu;
const DANGEROUS_SCHEME_RE = /^(?:javascript|data|vbscript|file|blob):/iu;

const NOTIFICATION_SECRET_RULES: readonly (readonly [RegExp, string])[] = [
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)/gu, "[已隐藏密钥]"],
  [/\bghp_[A-Za-z0-9]{20,}\b/gu, "[已隐藏令牌]"],
  [/\bAKIA[0-9A-Z]{16}\b/gu, "[已隐藏密钥]"],
  [/\bsk-[A-Za-z0-9_-]{16,}\b/gu, "[已隐藏密钥]"],
  [/\b(Bearer\s+)[A-Za-z0-9._~+/=-]{12,}/giu, "$1[已隐藏密钥]"],
  [/([?&](?:token|key|invite|secret|access_token)=)[^&#\s"'`]+/giu, "$1[已隐藏]"],
];

const ENGINEER_JARGON_RE = /\b(?:xmtp|e2ee|wasm|websocket|jsonrpc|grpc|oauth|jwt|stdout|stderr|traceback|exception|payload|endpoint|redemption_id)\b|0x[0-9a-fA-F]{40}/iu;

export type OverlayModalId =
  | "commandPalette"
  | "inspector"
  | "members"
  | "invite"
  | "settings"
  | "approvals"
  | "peek"
  | "navDrawer"
  | "createRoom"
  | "checklist"
  | "search";

export interface OverlayStackState {
  readonly activeModal: string | null;
  readonly history: readonly string[];
}

export type OverlayStackEvent =
  | { readonly type: "open"; readonly id: string }
  | { readonly type: "close"; readonly id?: string }
  | { readonly type: "toggle"; readonly id: string }
  | { readonly type: "escape" }
  | { readonly type: "reset" };

export interface NotificationPayloadInput {
  readonly title?: unknown;
  readonly senderName?: unknown;
  readonly body?: unknown;
  readonly content?: unknown;
  readonly tag?: unknown;
  readonly id?: unknown;
  readonly encrypted?: boolean;
  readonly hasXmtpSender?: boolean;
}

export interface SafeNotificationPayload {
  readonly title: string;
  readonly body: string;
  readonly tag: string;
  readonly redacted: boolean;
}

export interface VisualViewportMetrics {
  readonly innerHeight: unknown;
  readonly visualHeight: unknown;
  readonly offsetTop: unknown;
  readonly scale: unknown;
}

/* ── Prototype-key & safe lookup guards ─────────────────────────────────── */

export function isPrototypeKey(key: unknown): boolean {
  return typeof key === "string" && PROTOTYPE_KEYS.has(key);
}

export function isSafeRecordKey(key: unknown): key is string {
  if (typeof key !== "string") return false;
  const trimmed = key.trim();
  return trimmed.length > 0 && trimmed.length <= MAX_SAFE_ID_LENGTH && !PROTOTYPE_KEYS.has(trimmed) && !PROTOTYPE_KEYS.has(key);
}

export function safeOwnGet<T>(record: Readonly<Record<string, T>>, key: unknown): T | undefined {
  if (typeof key !== "string" || isPrototypeKey(key)) return undefined;
  if (!Object.prototype.hasOwnProperty.call(record, key)) return undefined;
  return record[key];
}

export function safeNumericOwnGet(record: Readonly<Record<number, string>>, key: unknown): string | undefined {
  if (typeof key !== "number" || !Number.isInteger(key) || !Number.isFinite(key)) return undefined;
  if (!Object.prototype.hasOwnProperty.call(record, key)) return undefined;
  return record[key];
}

/* ── Control-char, ID & numeric clamping guards ─────────────────────────── */

export function stripControlAndBidi(input: unknown): string {
  if (typeof input !== "string") return "";
  return input.replace(CONTROL_AND_BIDI_RE, " ").replace(WHITESPACE_RUN_RE, " ").trim();
}

export function truncateCodePoints(text: string, maxLength: number): string {
  const limit = Number.isFinite(maxLength) && maxLength > 0 ? Math.floor(maxLength) : 1;
  const chars = Array.from(text);
  if (chars.length <= limit) return text;
  if (limit === 1) return chars[0];
  return `${chars.slice(0, limit - 1).join("").trimEnd()}…`;
}

export function clampFiniteInt(value: unknown, min: number, max: number, fallback: number): number {
  const safeMin = Number.isFinite(min) ? Math.ceil(min) : 0;
  const safeMax = Number.isFinite(max) && max >= safeMin ? Math.floor(max) : safeMin;
  const safeFallback = Number.isFinite(fallback) ? Math.min(safeMax, Math.max(safeMin, Math.round(fallback))) : safeMin;
  if (typeof value !== "number" || !Number.isFinite(value)) return safeFallback;
  return Math.min(safeMax, Math.max(safeMin, Math.round(value)));
}

export function safeFiniteNonNegativeInt(value: unknown, fallback = 0): number {
  const safeFallback = Number.isFinite(fallback) && fallback >= 0 ? Math.floor(fallback) : 0;
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return safeFallback;
  return Math.min(Number.MAX_SAFE_INTEGER, Math.floor(value));
}

export function safeParseTimestampMs(value: unknown): number | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Date.parse(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

export function isSafeEntityId(value: unknown, maxLength = MAX_SAFE_ID_LENGTH): value is string {
  if (typeof value !== "string") return false;
  if (isPrototypeKey(value)) return false;
  const cleaned = value.trim();
  if (!cleaned || cleaned !== value) return false;
  if (isPrototypeKey(cleaned)) return false;
  if (CONTROL_AND_BIDI_RE.test(cleaned)) {
    CONTROL_AND_BIDI_RE.lastIndex = 0;
    return false;
  }
  CONTROL_AND_BIDI_RE.lastIndex = 0;
  return cleaned.length <= Math.max(1, Math.floor(Number.isFinite(maxLength) ? maxLength : MAX_SAFE_ID_LENGTH));
}

export function sanitizeEntityId(value: unknown, maxLength = MAX_SAFE_ID_LENGTH): string | null {
  if (typeof value !== "string") return null;
  const cleaned = value.replace(CONTROL_AND_BIDI_RE, "").trim();
  if (!cleaned || isPrototypeKey(cleaned)) return null;
  const limit = Math.max(1, Math.floor(Number.isFinite(maxLength) ? maxLength : MAX_SAFE_ID_LENGTH));
  if (cleaned.length > limit) return null;
  return cleaned;
}

export function containsEngineerJargonCopy(text: unknown): boolean {
  if (typeof text !== "string" || !text) return false;
  return ENGINEER_JARGON_RE.test(text);
}

/* ── Viewport & Document Title guards ───────────────────────────────────── */

export function clampViewportWidth(raw: unknown, fallback = DEFAULT_VIEWPORT_WIDTH_PX): number {
  const safeFallback = clampFiniteInt(fallback, MIN_VIEWPORT_WIDTH_PX, MAX_VIEWPORT_WIDTH_PX, DEFAULT_VIEWPORT_WIDTH_PX);
  if (typeof raw !== "number" || !Number.isFinite(raw) || raw <= 0) return safeFallback;
  return clampFiniteInt(raw, MIN_VIEWPORT_WIDTH_PX, MAX_VIEWPORT_WIDTH_PX, safeFallback);
}

export function clampViewportHeight(raw: unknown, fallback = 0): number {
  const safeFallback = clampFiniteInt(fallback, 0, MAX_VIEWPORT_HEIGHT_PX, 0);
  if (typeof raw !== "number" || !Number.isFinite(raw) || raw <= 0) return safeFallback;
  return clampFiniteInt(raw, 0, MAX_VIEWPORT_HEIGHT_PX, safeFallback);
}

export function computeKeyboardOverlapPx(metrics: VisualViewportMetrics): number {
  if (typeof metrics.scale !== "number" || !Number.isFinite(metrics.scale) || metrics.scale !== 1) {
    return 0;
  }
  const inner = typeof metrics.innerHeight === "number" && Number.isFinite(metrics.innerHeight) && metrics.innerHeight > 0
    ? Math.min(metrics.innerHeight, MAX_VIEWPORT_HEIGHT_PX)
    : 0;
  const visual = typeof metrics.visualHeight === "number" && Number.isFinite(metrics.visualHeight) && metrics.visualHeight >= 0
    ? Math.min(metrics.visualHeight, MAX_VIEWPORT_HEIGHT_PX)
    : inner;
  const offset = typeof metrics.offsetTop === "number" && Number.isFinite(metrics.offsetTop) && metrics.offsetTop >= 0
    ? Math.min(metrics.offsetTop, MAX_VIEWPORT_HEIGHT_PX)
    : 0;
  const rawOverlap = inner - visual - offset;
  if (!Number.isFinite(rawOverlap) || rawOverlap <= 0) return 0;
  return Math.min(MAX_KEYBOARD_OVERLAP_PX, Math.round(rawOverlap));
}

export function sanitizeDocumentTitle(
  raw: unknown,
  fallback = FALLBACK_DOCUMENT_TITLE,
  maxLength = MAX_DOCUMENT_TITLE_LENGTH,
): string {
  const safeFallback = stripControlAndBidi(fallback) || FALLBACK_DOCUMENT_TITLE;
  const cleaned = stripControlAndBidi(raw);
  if (!cleaned) return safeFallback;
  return truncateCodePoints(cleaned, maxLength);
}

/* ── Zero-plaintext OS notification guards ──────────────────────────────── */

export function scrubNotificationSecrets(raw: string): { text: string; redacted: boolean } {
  let text = raw;
  let redacted = false;
  for (const [pattern, replacement] of NOTIFICATION_SECRET_RULES) {
    pattern.lastIndex = 0;
    const next = text.replace(pattern, (...args) => {
      redacted = true;
      return replacement.replace("$1", typeof args[1] === "string" ? args[1] : "");
    });
    text = next;
  }
  return { text, redacted };
}

export function sanitizeNotificationTitle(raw: unknown, fallback = DEFAULT_NOTIFICATION_TITLE): string {
  const cleaned = stripControlAndBidi(raw).replace(EMOJI_PICTOGRAPHIC_RE, "").replace(WHITESPACE_RUN_RE, " ").trim();
  const safeFallback = stripControlAndBidi(fallback) || DEFAULT_NOTIFICATION_TITLE;
  if (!cleaned) return safeFallback;
  const scrubbed = scrubNotificationSecrets(cleaned);
  return truncateCodePoints(scrubbed.text.trim() || safeFallback, MAX_NOTIFICATION_TITLE_LENGTH);
}

export function sanitizeNotificationTag(raw: unknown): string {
  const cleaned = stripControlAndBidi(raw).replace(/\s+/gu, "-");
  if (!cleaned) return "parlor-notification";
  return Array.from(cleaned).slice(0, MAX_NOTIFICATION_TAG_LENGTH).join("");
}

export function buildSafeNotificationPayload(input: NotificationPayloadInput): SafeNotificationPayload {
  const rawSender = stripControlAndBidi(input.senderName).replace(EMOJI_PICTOGRAPHIC_RE, "").trim();
  const titleCandidate = input.title !== undefined
    ? input.title
    : `${rawSender || "Agent"} 回复了`;
  const title = sanitizeNotificationTitle(titleCandidate, DEFAULT_NOTIFICATION_TITLE);
  const tag = sanitizeNotificationTag(input.tag ?? input.id);

  const isEncrypted = input.encrypted === true || input.hasXmtpSender === true;
  if (isEncrypted) {
    return {
      title,
      body: ENCRYPTED_NOTIFICATION_PLACEHOLDER,
      tag,
      redacted: true,
    };
  }

  const rawBody = stripControlAndBidi(input.body ?? input.content);
  if (!rawBody) {
    return {
      title,
      body: ENCRYPTED_NOTIFICATION_PLACEHOLDER,
      tag,
      redacted: true,
    };
  }

  const scrubbed = scrubNotificationSecrets(rawBody);
  const body = truncateCodePoints(scrubbed.text.trim() || ENCRYPTED_NOTIFICATION_PLACEHOLDER, MAX_NOTIFICATION_BODY_LENGTH);
  return {
    title,
    body,
    tag,
    redacted: scrubbed.redacted,
  };
}

/* ── Overlay stack mutual-exclusion state machine ───────────────────────── */

export const INITIAL_OVERLAY_STACK: OverlayStackState = /*#__PURE__*/ Object.freeze({
  activeModal: null,
  history: /*#__PURE__*/ Object.freeze([]),
});

export function transitionOverlayStack(
  state: OverlayStackState,
  event: OverlayStackEvent,
): OverlayStackState {
  const currentActive = state && isSafeRecordKey(state.activeModal) ? state.activeModal : null;
  const currentHistory = Array.isArray(state?.history)
    ? state.history.filter((entry): entry is string => isSafeRecordKey(entry))
    : [];

  switch (event.type) {
    case "reset":
      return INITIAL_OVERLAY_STACK;
    case "open": {
      if (!isSafeRecordKey(event.id)) return { activeModal: currentActive, history: currentHistory };
      const id = event.id.trim();
      if (currentActive === id) return { activeModal: currentActive, history: currentHistory };
      const nextHistory = currentActive
        ? [...currentHistory.filter((item) => item !== currentActive && item !== id), currentActive]
        : currentHistory.filter((item) => item !== id);
      return {
        activeModal: id,
        history: nextHistory.slice(-8),
      };
    }
    case "close": {
      if (event.id !== undefined) {
        if (!isSafeRecordKey(event.id)) return { activeModal: currentActive, history: currentHistory };
        const id = event.id.trim();
        if (currentActive !== id) {
          return {
            activeModal: currentActive,
            history: currentHistory.filter((item) => item !== id),
          };
        }
      }
      if (!currentActive) return INITIAL_OVERLAY_STACK;
      const previous = currentHistory.at(-1) ?? null;
      return {
        activeModal: previous,
        history: previous ? currentHistory.slice(0, -1) : [],
      };
    }
    case "toggle": {
      if (!isSafeRecordKey(event.id)) return { activeModal: currentActive, history: currentHistory };
      const id = event.id.trim();
      if (currentActive === id) {
        return transitionOverlayStack({ activeModal: currentActive, history: currentHistory }, { type: "close", id });
      }
      return transitionOverlayStack({ activeModal: currentActive, history: currentHistory }, { type: "open", id });
    }
    case "escape":
      return transitionOverlayStack({ activeModal: currentActive, history: currentHistory }, { type: "close" });
    default:
      return { activeModal: currentActive, history: currentHistory };
  }
}

export function hasSingleActiveOverlayInvariant(state: OverlayStackState): boolean {
  if (state.activeModal === null) return state.history.length === 0 || state.history.every((id) => isSafeRecordKey(id));
  return isSafeRecordKey(state.activeModal)
    && !state.history.includes(state.activeModal)
    && new Set(state.history).size === state.history.length
    && state.history.every((id) => isSafeRecordKey(id));
}

/* ── Quiet timestamp boundary guard ─────────────────────────────────────── */

export function normalizeQuietTimestamp(value: unknown, sentinel = MAX_QUIET_TIMESTAMP_MS): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  if (value === sentinel) return sentinel;
  if (value <= 0) return null;
  if (value > MAX_QUIET_TIMESTAMP_MS) return sentinel;
  const floored = Math.floor(value);
  return floored > 0 ? floored : null;
}

export function isQuietTimestampValidFuture(quietUntil: unknown, nowMs: unknown, sentinel = MAX_QUIET_TIMESTAMP_MS): boolean {
  const normalizedUntil = normalizeQuietTimestamp(quietUntil, sentinel);
  if (normalizedUntil === null) return false;
  if (typeof nowMs !== "number" || !Number.isFinite(nowMs)) return false;
  return normalizedUntil > nowMs;
}

/* ── Invite URL, origin & local agent discovery sanitization ────────────── */

export function sanitizeInviteToken(raw: unknown, maxLength = MAX_INVITE_TOKEN_LENGTH): string | null {
  if (typeof raw !== "string") return null;
  const cleaned = raw.replace(CONTROL_AND_BIDI_RE, "").trim();
  if (!cleaned || isPrototypeKey(cleaned)) return null;
  if (/\s/u.test(cleaned)) return null;
  const limit = clampFiniteInt(maxLength, 8, 1024, MAX_INVITE_TOKEN_LENGTH);
  if (cleaned.length > limit) return null;
  return cleaned;
}

export function sanitizeHttpOrigin(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed || DANGEROUS_SCHEME_RE.test(trimmed)) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (!parsed.host || parsed.username || parsed.password) return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

export function isSafeRelativeRoomPath(raw: unknown): boolean {
  if (typeof raw !== "string") return false;
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("\\")) return false;
  if (DANGEROUS_SCHEME_RE.test(trimmed)) return false;
  if (/[\u0000-\u001f\u007f]/u.test(trimmed)) return false;
  return /^\/rooms\/[^/?#]+\/?(?:\?.*)?$/u.test(trimmed);
}

export function sanitizeDiscoveredAgentKey(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const cleaned = raw.replace(CONTROL_AND_BIDI_RE, "").trim();
  if (!cleaned || isPrototypeKey(cleaned)) return null;
  if (cleaned.length > 128) return null;
  if (!/^[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}$/u.test(cleaned)) return null;
  return cleaned;
}

export function sanitizeHelperDisplayLabel(raw: unknown, fallback = "助手", maxLength = 48): string {
  const cleaned = stripControlAndBidi(raw);
  if (!cleaned) return fallback;
  return truncateCodePoints(cleaned, maxLength);
}

/* ── Stream deduplication & stable merge ────────────────────────────────── */

export function dedupeByStableId<T>(
  items: readonly T[],
  getId: (item: T) => unknown,
): T[] {
  const seen = new Set<string>();
  const result: T[] = [];
  for (const item of items) {
    if (item === null || item === undefined) continue;
    const rawId = getId(item);
    const id = sanitizeEntityId(rawId);
    if (!id || seen.has(id)) continue;
    seen.add(id);
    result.push(item);
  }
  return result;
}

export function compareStableTimestampAndId(
  leftCreatedAt: unknown,
  leftId: unknown,
  rightCreatedAt: unknown,
  rightId: unknown,
): number {
  const leftMs = safeParseTimestampMs(leftCreatedAt) ?? 0;
  const rightMs = safeParseTimestampMs(rightCreatedAt) ?? 0;
  if (leftMs !== rightMs) return leftMs - rightMs;
  const a = typeof leftId === "string" ? leftId : "";
  const b = typeof rightId === "string" ? rightId : "";
  if (a < b) return -1;
  if (a > b) return 1;
  return 0;
}

export function mergeUniqueSortedByCreatedAt<T extends { id: string; created_at: string }>(
  existing: readonly T[],
  additions: readonly T[],
): T[] {
  const byId = new Map<string, T>();
  for (const item of existing) {
    if (!item || typeof item !== "object") continue;
    if (!isSafeEntityId(item.id)) continue;
    if (!byId.has(item.id)) byId.set(item.id, item);
  }
  for (const item of additions) {
    if (!item || typeof item !== "object") continue;
    if (!isSafeEntityId(item.id)) continue;
    if (!byId.has(item.id)) byId.set(item.id, item);
  }
  return [...byId.values()].sort((left, right) =>
    compareStableTimestampAndId(left.created_at, left.id, right.created_at, right.id),
  );
}

export function normalizePlainSystemNotice(raw: unknown, exactMap: Readonly<Record<string, string>>): string {
  if (typeof raw !== "string") return "";
  const trimmed = raw.trim();
  if (!trimmed) return "";
  const mapped = safeOwnGet(exactMap, trimmed);
  return mapped !== undefined ? mapped : raw;
}
