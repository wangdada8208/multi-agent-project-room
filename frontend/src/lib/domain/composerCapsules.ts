import type { ComposerIntent, RecipientRef } from "./composerCommands";
import { formatAttachmentBytes } from "./attachmentReview";
import {
  clampSafeInt,
  sanitizeSingleLineText,
} from "../../domain/coreDomainAndClientGuards";

export type ComposerAttachmentKind = "image" | "code" | "document" | "file";

export const COMPOSER_PRIVACY_COPY = "文件会先在这台电脑上加锁，再发给房间里的人";
export const COMPOSER_ATTACHMENT_STATUS_COPY = "已在这台设备加密 · 点击查看";
export const COMPOSER_ATTACHMENT_EMPTY_NAME = "未命名文件";

export const COMPOSER_CAPSULE_LABELS = {
  mention: "选助手",
  mentionAria: "提及成员",
  actions: "常用动作",
  actionsAria: "常用动作",
  chat: "聊天",
  handoff: "交办",
  chatModeNote: "只聊天",
  handoffModeNote: "交给助手做",
  attachmentTitle: "待发送的加密附件",
} as const;

export const COMPOSER_HINT_COPY = {
  chatPrimary: "/ 快捷动作 · @ 喊助手 · Enter 发送",
  handoffPrimary: "/ 快捷动作 · @ 喊助手 · Enter 交办",
  secondary: "Shift+Enter 换行",
} as const;

export const COMPOSER_LONG_DRAFT_THRESHOLD = 400;

const CONTROL_OR_BIDI_RE = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/gu;
const ENGINEERING_JARGON_RE = /\b(?:AES|XMTP|vault|blob|payload|MIME|token|RPC|WebSocket|ciphertext|envelope|hash|SDK|API|CLI|JSON|chunk|chunks)\b/iu;

const IMAGE_EXTS = new Set(["png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "bmp", "ico", "heic"]);
const CODE_EXTS = new Set([
  "diff", "patch", "ts", "tsx", "js", "jsx", "mjs", "cjs", "py", "go", "rs", "java",
  "kt", "swift", "c", "cc", "cpp", "h", "hpp", "css", "scss", "html", "sql", "sh", "yml", "yaml", "toml",
]);
const DOC_EXTS = new Set(["pdf", "md", "markdown", "txt", "doc", "docx", "rtf", "xls", "xlsx", "csv", "ppt", "pptx"]);

const ATTACHMENT_KIND_LABELS: Record<ComposerAttachmentKind, string> = {
  image: "图片",
  code: "改动",
  document: "文档",
  file: "文件",
};

export function sanitizeComposerDisplayName(raw: string, fallback = COMPOSER_ATTACHMENT_EMPTY_NAME): string {
  raw = sanitizeSingleLineText(raw);
  const cleaned = raw.replace(/[\t\n\r]+/gu, " ").replace(CONTROL_OR_BIDI_RE, "").replace(/\s+/gu, " ").trim();
  return cleaned || fallback;
}

function fileExtension(fileName: string): string {
  const dot = fileName.lastIndexOf(".");
  if (dot <= 0 || dot === fileName.length - 1) return "";
  return fileName.slice(dot + 1).toLocaleLowerCase();
}

export function classifyComposerAttachment(fileName: string, mimeType = ""): ComposerAttachmentKind {
  const safeName = sanitizeComposerDisplayName(fileName, "");
  const ext = fileExtension(safeName);
  if (ext && IMAGE_EXTS.has(ext)) return "image";
  if (ext && CODE_EXTS.has(ext)) return "code";
  if (ext && DOC_EXTS.has(ext)) return "document";
  const normalizedMime = mimeType.trim().toLocaleLowerCase();
  if (normalizedMime.startsWith("image/")) return "image";
  if (normalizedMime.startsWith("text/")) return "document";
  if (normalizedMime === "application/pdf") return "document";
  return "file";
}

export function safeAttachmentByteSize(byteSize: number): number {
  if (!Number.isFinite(byteSize) || byteSize <= 0) return 0;
  return Math.floor(byteSize);
}

export interface ComposerAttachmentView {
  displayName: string;
  kind: ComposerAttachmentKind;
  kindLabel: string;
  sizeLabel: string;
  byteSize: number;
  statusLabel: string;
  privacyNote: string;
  openAriaLabel: string;
  removeAriaLabel: string;
}

export function describeComposerAttachment(input: {
  fileName: string;
  byteSize: number;
  mimeType?: string;
}): ComposerAttachmentView {
  const displayName = sanitizeComposerDisplayName(input.fileName);
  const kind = classifyComposerAttachment(displayName, input.mimeType);
  const byteSize = safeAttachmentByteSize(input.byteSize);
  const sizeLabel = formatAttachmentBytes(byteSize);
  return {
    displayName,
    kind,
    kindLabel: ATTACHMENT_KIND_LABELS[kind],
    sizeLabel,
    byteSize,
    statusLabel: COMPOSER_ATTACHMENT_STATUS_COPY,
    privacyNote: COMPOSER_PRIVACY_COPY,
    openAriaLabel: `查看加密附件 ${displayName}`,
    removeAriaLabel: `移除附件 ${displayName}`,
  };
}

export interface PendingAttachmentSummary {
  count: number;
  totalBytes: number;
  label: string;
  privacyNote: string;
}

export function summarizePendingAttachments(
  items: ReadonlyArray<{ byteSize: number }>,
): PendingAttachmentSummary | null {
  if (items.length === 0) return null;
  const totalBytes = items.reduce((sum, item) => sum + safeAttachmentByteSize(item.byteSize), 0);
  const label = items.length === 1
    ? `1 个加密文件 · ${formatAttachmentBytes(totalBytes)}`
    : `${items.length} 个加密文件 · 共 ${formatAttachmentBytes(totalBytes)}`;
  return {
    count: items.length,
    totalBytes,
    label,
    privacyNote: COMPOSER_PRIVACY_COPY,
  };
}

export function dedupeRecipients(recipients: readonly RecipientRef[]): RecipientRef[] {
  const seen = new Set<string>();
  const result: RecipientRef[] = [];
  for (const item of recipients) {
    const label = sanitizeComposerDisplayName(item.label, "");
    if (!item.key || !label || seen.has(item.key)) continue;
    seen.add(item.key);
    result.push({ ...item, label });
  }
  return result;
}

export interface RecipientPillView {
  key: string;
  label: string;
  displayText: string;
  kind: RecipientRef["kind"];
  kindLabel: string;
  isAllShortcut: boolean;
  removeAriaLabel: string;
}

export function describeRecipientPill(recipient: RecipientRef): RecipientPillView {
  const label = sanitizeComposerDisplayName(recipient.label, "成员");
  const isAllShortcut = recipient.key === "all" || label === "全体";
  const kindLabel = isAllShortcut ? "全体" : recipient.kind === "human" ? "成员" : "助手";
  return {
    key: recipient.key,
    label,
    displayText: `给 ${label}`,
    kind: recipient.kind,
    kindLabel,
    isAllShortcut,
    removeAriaLabel: `不再发给 ${label}`,
  };
}

export interface ComposerDraftSummary {
  charCount: number;
  lineCount: number;
  isEmpty: boolean;
  canSend: boolean;
  isLong: boolean;
  metaLabel: string | null;
}

export function describeComposerDraft(input: {
  text: string;
  hasAttachment: boolean;
  longThreshold?: number;
}): ComposerDraftSummary {
  const threshold = clampSafeInt(
    input.longThreshold ?? COMPOSER_LONG_DRAFT_THRESHOLD,
    1,
    100_000,
    COMPOSER_LONG_DRAFT_THRESHOLD,
  );
  const normalized = input.text.replace(/\r\n/gu, "\n");
  const trimmed = normalized.trim();
  const charCount = [...trimmed].length;
  const lineCount = normalized.length === 0 ? 0 : normalized.split("\n").length;
  const isEmpty = trimmed.length === 0;
  const canSend = !isEmpty || input.hasAttachment;
  const isLong = charCount >= threshold;
  const metaLabel = isLong
    ? `${lineCount} 行 · ${charCount} 字`
    : lineCount >= 3
      ? `${lineCount} 行`
      : null;
  return {
    charCount,
    lineCount,
    isEmpty,
    canSend,
    isLong,
    metaLabel,
  };
}

export interface ComposerHintCopy {
  primary: string;
  secondary: string;
  combined: string;
}

export function formatComposerHint(intent: ComposerIntent): ComposerHintCopy {
  const primary = intent === "handoff"
    ? COMPOSER_HINT_COPY.handoffPrimary
    : COMPOSER_HINT_COPY.chatPrimary;
  return {
    primary,
    secondary: COMPOSER_HINT_COPY.secondary,
    combined: `${primary} · ${COMPOSER_HINT_COPY.secondary}`,
  };
}

export interface SlashTriggerPlan {
  kind: "open" | "focus-existing";
  nextText: string;
  nextCursor: number;
}

/**
 * 规划「/ 常用动作」胶囊点击：空草稿直接插入 `/`，
 * 已有草稿时换行追加 `/` 以避免吞掉或覆盖用户已写的文字。
 */
export function planSlashQuickTrigger(text: string, cursor: number): SlashTriggerPlan {
  if (!Number.isFinite(cursor)) cursor = text.length;
  const bounded = Math.max(0, Math.min(cursor, text.length));
  const before = text.slice(0, bounded);
  if (/(?:^|\n)\/[^\s/]*$/u.test(before)) {
    return { kind: "focus-existing", nextText: text, nextCursor: bounded };
  }
  if (!text) {
    return { kind: "open", nextText: "/", nextCursor: 1 };
  }
  const needsNewline = text.length > 0 && !text.endsWith("\n");
  const token = needsNewline ? "\n/" : "/";
  const nextText = `${text}${token}`;
  return { kind: "open", nextText, nextCursor: nextText.length };
}

export interface ComposerCapsuleState {
  mentionActive: boolean;
  actionsActive: boolean;
  disabled: boolean;
  modeNote: string;
}

export function computeComposerCapsuleState(input: {
  disabled: boolean;
  hasMentionMenu: boolean;
  hasCommandMenu: boolean;
  intent: ComposerIntent;
}): ComposerCapsuleState {
  return {
    mentionActive: !input.disabled && input.hasMentionMenu,
    actionsActive: !input.disabled && input.hasCommandMenu,
    disabled: input.disabled,
    modeNote: input.intent === "handoff"
      ? COMPOSER_CAPSULE_LABELS.handoffModeNote
      : COMPOSER_CAPSULE_LABELS.chatModeNote,
  };
}

export function hasComposerEngineeringJargon(text: string): boolean {
  return ENGINEERING_JARGON_RE.test(text);
}
