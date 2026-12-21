/**
 * Pure domain helpers for Wave 220C (Direction C):
 * - Cursor / Claude Code 2026 streaming Markdown fence stabilization & clean code-copy payload.
 * - Composer slash/mention menu keyboard navigation, scroll-window delta math & safe payload guards.
 * - Signal / 1Password 2026 calm, zero-jargon error recovery formatting & redaction.
 *
 * No DOM, no React, no external dependencies, no side effects.
 */

export type CopyFeedbackState = "idle" | "copying" | "copied" | "fallback_copied" | "failed";

export type ComposerMenuKeyAction =
  | "dismiss"
  | "next"
  | "previous"
  | "confirm"
  | "complete";

export type ComposerMenuExtendedKeyAction =
  | ComposerMenuKeyAction
  | "first"
  | "last"
  | "page_up"
  | "page_down";

export type ComposerOptionDirection =
  | "next"
  | "previous"
  | "first"
  | "last"
  | "page_up"
  | "page_down";

export interface StreamingFenceState {
  readonly char: "`" | "~";
  readonly length: number;
  readonly language: string;
  readonly startLine: number;
}

export interface StabilizedStreamingMarkdown {
  readonly text: string;
  readonly closedFence: boolean;
  readonly openLanguage: string;
}

export interface CalmErrorReport {
  readonly code: string;
  readonly time: string;
  readonly path: string;
  readonly type: string;
}

export const STREAMING_MARKDOWN_LENGTH_THRESHOLD = 1200;
export const DEFAULT_COPY_SUCCESS_MS = 1600;
export const DEFAULT_COPY_FAILURE_MS = 3000;
export const DEFAULT_COMPOSER_WRITE_MAX_CHARS = 8000;
export const DEFAULT_MENU_PAGE_SIZE = 5;

const ZERO_WIDTH_AND_BOM_RE = /[\u200B-\u200D\u2060\uFEFF]/gu;
const CONTROL_EXCEPT_TAB_LF_RE = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/gu;
const CONTROL_ANY_RE = /[\u0000-\u001F\u007F]/u;
const SAFE_LANG_CHAR_RE = /[^a-z0-9_+#.-]/gu;
const ERROR_TYPE_RE = /^[A-Za-z][A-Za-z0-9]{0,31}$/u;

const FORBIDDEN_TECHNICAL_JARGON_RE =
  /(?:\b(?:XMTP|MLS|MCP|Webhook|Hub\s+API|API|Token|RPC|WebSocket|localStorage|IndexedDB|vault|ciphertext|payload|groupId)\b|\b0x[0-9a-fA-F]{6,}\b|\bstack\s*trace\b|\/Users\/|\/home\/|[A-Za-z]:\\|\\n\s*at\s+\S+|\bat\s+[A-Za-z_$][\w$.]*\s*\([^)]*:\d+:\d+\))/iu;

export const CALM_ERROR_RECOVERY_COPY = {
  title: "这个页面刚刚遇到了一点小问题",
  reassurance: "你的草稿和房间内容不会丢。",
  reloadLabel: "重新加载当前页面",
  homeLabel: "回到房间列表",
  copyLabel: "复制脱敏排错摘要",
  copiedStatus: "已复制脱敏排错摘要。",
  failedStatus: "复制未成功，请记下短码。",
  detailsSummary: "查看脱敏排错摘要",
  privacyNote: "摘要不包含口令、私钥、访问令牌、邮箱、房间正文或草稿。",
} as const;

/* -------------------------------------------------------------------------- */
/*  Streaming Markdown & Code-Block Copy (Cursor / Claude Code 2026)          */
/* -------------------------------------------------------------------------- */

export function normalizeFenceLanguage(raw: string | null | undefined): string {
  if (typeof raw !== "string") return "";
  const firstToken = raw.trim().split(/\s+/u)[0] ?? "";
  return firstToken.toLowerCase().replace(SAFE_LANG_CHAR_RE, "").slice(0, 24);
}

/**
 * Removes null bytes, C0/DEL control noise (preserving `\t` and `\n`),
 * and zero-width/BOM characters while strictly keeping indentation and newlines.
 */
export function cleanCodeCopyPayload(raw: string): string {
  if (!raw) return "";
  return raw
    .replace(/\r\n?/gu, "\n")
    .replace(CONTROL_EXCEPT_TAB_LF_RE, "")
    .replace(ZERO_WIDTH_AND_BOM_RE, "");
}

/**
 * Detects an unclosed CommonMark fenced code block (backticks or tildes)
 * so streaming replies can keep language labels and layout stable mid-output.
 */
export function detectUnclosedCodeFence(text: string): StreamingFenceState | null {
  if (!text) return null;
  const lines = text.replace(/\r\n?/gu, "\n").split("\n");
  let open: StreamingFenceState | null = null;

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i] ?? "";
    if (!open) {
      const match = line.match(/^[ ]{0,3}(`{3,}|~{3,})(.*)$/u);
      if (!match) continue;
      const marker = match[1] ?? "";
      const info = match[2] ?? "";
      const char = marker[0] as "`" | "~";
      if (char === "`" && info.includes("`")) continue;
      open = {
        char,
        length: marker.length,
        language: normalizeFenceLanguage(info),
        startLine: i,
      };
    } else {
      const closeMatch = line.match(/^[ ]{0,3}(`{3,}|~{3,})[ \t]*$/u);
      if (!closeMatch) continue;
      const marker = closeMatch[1] ?? "";
      if (marker[0] === open.char && marker.length >= open.length) {
        open = null;
      }
    }
  }

  return open;
}

export function hasFencedCodeBlock(text: string): boolean {
  if (!text) return false;
  return text.includes("```") || /^[ ]{0,3}~{3,}/mu.test(text);
}

export function shouldUseStreamRenderer(text: string): boolean {
  return text.length > STREAMING_MARKDOWN_LENGTH_THRESHOLD || hasFencedCodeBlock(text);
}

export function stabilizeStreamingMarkdown(raw: string): StabilizedStreamingMarkdown {
  const cleaned = cleanCodeCopyPayload(raw);
  const open = detectUnclosedCodeFence(cleaned);
  if (!open) {
    return { text: cleaned, closedFence: false, openLanguage: "" };
  }
  const suffix = cleaned.endsWith("\n") ? "" : "\n";
  return {
    text: `${cleaned}${suffix}${open.char.repeat(open.length)}`,
    closedFence: true,
    openLanguage: open.language,
  };
}

export function formatCopyStatusLabel(state: CopyFeedbackState, defaultLabel = "复制"): string {
  if (state === "copied" || state === "fallback_copied") return "已复制";
  if (state === "failed") return "重试复制";
  return defaultLabel.trim() || "复制";
}

export function resolveCopyFeedbackDurationMs(
  outcome: Exclude<CopyFeedbackState, "idle" | "copying">,
  successDurationMs = DEFAULT_COPY_SUCCESS_MS,
): number {
  if (outcome === "failed") return DEFAULT_COPY_FAILURE_MS;
  if (!Number.isFinite(successDurationMs) || successDurationMs <= 0) return DEFAULT_COPY_SUCCESS_MS;
  return Math.min(10_000, Math.max(400, Math.floor(successDurationMs)));
}

/* -------------------------------------------------------------------------- */
/*  Composer Menu Keyboard Navigation & Scroll Window                         */
/* -------------------------------------------------------------------------- */

export function resolveComposerMenuKeyAction(
  event: { key: string; shiftKey?: boolean; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean },
): ComposerMenuExtendedKeyAction | null {
  if (event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return null;
  switch (event.key) {
    case "Escape": return "dismiss";
    case "ArrowDown": return "next";
    case "ArrowUp": return "previous";
    case "Home": return "first";
    case "End": return "last";
    case "PageUp": return "page_up";
    case "PageDown": return "page_down";
    case "Enter": return "confirm";
    case "Tab": return "complete";
    default: return null;
  }
}

export function moveComposerOptionIndex(
  index: number,
  count: number,
  direction: ComposerOptionDirection,
  pageSize = DEFAULT_MENU_PAGE_SIZE,
): number {
  if (!Number.isFinite(count) || count <= 0) return 0;
  const total = Math.floor(count);
  if (total <= 0) return 0;
  const safeIndex = Number.isFinite(index)
    ? ((Math.floor(index) % total) + total) % total
    : 0;
  const step = Number.isFinite(pageSize) && pageSize >= 1
    ? Math.min(total, Math.floor(pageSize))
    : Math.min(total, DEFAULT_MENU_PAGE_SIZE);

  switch (direction) {
    case "next": return (safeIndex + 1) % total;
    case "previous": return (safeIndex + total - 1) % total;
    case "first": return 0;
    case "last": return total - 1;
    case "page_up": return Math.max(0, safeIndex - step);
    case "page_down": return Math.min(total - 1, safeIndex + step);
  }
}

export function computeMenuScrollDelta(
  menuTop: number,
  menuBottom: number,
  optionTop: number,
  optionBottom: number,
): number {
  if (
    !Number.isFinite(menuTop)
    || !Number.isFinite(menuBottom)
    || !Number.isFinite(optionTop)
    || !Number.isFinite(optionBottom)
    || menuBottom <= menuTop
    || optionBottom < optionTop
  ) {
    return 0;
  }
  if (optionTop < menuTop) return optionTop - menuTop;
  if (optionBottom > menuBottom) return optionBottom - menuBottom;
  return 0;
}

export function normalizeComposerActionQuery(query: string): string {
  return query.normalize("NFKC").trim().replace(/\s+/gu, " ").toLocaleLowerCase();
}

export function dedupeComposerActionIds<T extends { readonly id: string }>(actions: readonly T[]): T[] {
  const seen = new Set<string>();
  const result: T[] = [];
  for (const action of actions) {
    if (!action.id || seen.has(action.id)) continue;
    seen.add(action.id);
    result.push(action);
  }
  return result;
}

export function isValidFocusIdentifier(value: string | null | undefined): value is string {
  if (typeof value !== "string") return false;
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > 256) return false;
  return !CONTROL_ANY_RE.test(value);
}

export function clampComposerWritePayload(
  raw: string,
  maxChars = DEFAULT_COMPOSER_WRITE_MAX_CHARS,
): string {
  const cleaned = cleanCodeCopyPayload(raw);
  const limit = Number.isFinite(maxChars) && maxChars > 0
    ? Math.floor(maxChars)
    : DEFAULT_COMPOSER_WRITE_MAX_CHARS;
  if (cleaned.length <= limit) return cleaned;
  let end = limit;
  const lastCode = cleaned.charCodeAt(end - 1);
  if (lastCode >= 0xD800 && lastCode <= 0xDBFF) {
    end -= 1;
  }
  return cleaned.slice(0, Math.max(0, end));
}

/* -------------------------------------------------------------------------- */
/*  Calm, Zero-Jargon Error Recovery (Signal / 1Password 2026)                */
/* -------------------------------------------------------------------------- */

export function sanitizeDiagnosticPath(rawPathname: string | null | undefined): string {
  if (typeof rawPathname !== "string") return "/";
  const stripped = rawPathname
    .replace(CONTROL_EXCEPT_TAB_LF_RE, "")
    .replace(/[\r\n\t]+/gu, "")
    .split(/[?#]/u, 1)[0]
    ?.trim() ?? "";
  if (!stripped) return "/";
  const normalized = stripped.startsWith("/") ? stripped : `/${stripped}`;
  return normalized.replace(/^\/shared\/.*/u, "/shared/<已隐藏>") || "/";
}

export function sanitizeDiagnosticErrorType(rawName: string | null | undefined): string {
  if (typeof rawName !== "string") return "Error";
  return ERROR_TYPE_RE.test(rawName) ? rawName : "Error";
}

export function formatCalmErrorReport(report: CalmErrorReport): string {
  return `短码：${report.code}\n时间：${report.time}\n页面：${report.path}\n错误类型：${report.type}`;
}

export function buildCalmErrorReport(
  rawPathname: string,
  rawErrorName: string,
  nowMs = Date.now(),
): CalmErrorReport {
  const safeNow = Number.isFinite(nowMs) && nowMs > 0 ? Math.floor(nowMs) : 0;
  return {
    code: `P-${safeNow.toString(36).slice(-6).toUpperCase().padStart(6, "0")}`,
    time: new Date(safeNow).toISOString(),
    path: sanitizeDiagnosticPath(rawPathname),
    type: sanitizeDiagnosticErrorType(rawErrorName),
  };
}

export function hasForbiddenTechnicalJargon(text: string): boolean {
  if (!text) return false;
  return FORBIDDEN_TECHNICAL_JARGON_RE.test(text);
}
