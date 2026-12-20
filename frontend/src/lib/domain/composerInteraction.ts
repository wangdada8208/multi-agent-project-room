import type { HomePlainStatusKind } from "../../components/home/plainStatus";

export const COMPOSER_MAX_PENDING_ATTACHMENTS = 5;
export const COMPOSER_MAX_SINGLE_ATTACHMENT_BYTES = 10 * 1024 * 1024;
export const COMPOSER_MAX_TOTAL_ATTACHMENT_BYTES = 25 * 1024 * 1024;
export const DIFF_LINE_PREVIEW_MAX_CHARS = 240;

export interface ComposerKeyEventLike {
  key: string;
  keyCode?: number;
  shiftKey?: boolean;
  defaultPrevented?: boolean;
  composing?: boolean;
  isComposing?: boolean;
}

export type ComposerSubmitGuardReason =
  | "allow"
  | "prevented"
  | "composing"
  | "not-enter"
  | "newline";

/**
 * 纯领域发送键拦截判定：IME 组合态（含 keyCode 229）、Shift+Enter 换行、
 * 以及已被上层处理的按键都绝不触发发送。
 */
export function evaluateComposerSubmitKey(event: ComposerKeyEventLike): ComposerSubmitGuardReason {
  if (event.defaultPrevented) return "prevented";
  if (event.composing || event.isComposing || event.keyCode === 229) return "composing";
  if (event.key !== "Enter") return "not-enter";
  if (event.shiftKey) return "newline";
  return "allow";
}

export function shouldGuardComposerSubmit(event: ComposerKeyEventLike): boolean {
  return evaluateComposerSubmitKey(event) !== "allow";
}

export interface ComposerEscapeState {
  attachmentPreviewOpen: boolean;
  commandMenuOpen: boolean;
  mentionMenuOpen: boolean;
  hasReplyTarget: boolean;
}

export type ComposerEscapeAction =
  | "close-preview"
  | "close-command-menu"
  | "close-mention-menu"
  | "cancel-reply"
  | "none";

export interface ComposerEscapeResolution {
  action: ComposerEscapeAction;
  clearsDraft: false;
  consumesEvent: boolean;
}

/**
 * Esc 分层消解优先级：预览浮层 > 斜杠动作菜单 > @助手菜单 > 取消引用回复。
 * 无论在哪一层，Esc 都绝不清空用户已写的草稿。
 */
export function resolveComposerEscapeAction(state: ComposerEscapeState): ComposerEscapeResolution {
  if (state.attachmentPreviewOpen) {
    return { action: "close-preview", clearsDraft: false, consumesEvent: true };
  }
  if (state.commandMenuOpen) {
    return { action: "close-command-menu", clearsDraft: false, consumesEvent: true };
  }
  if (state.mentionMenuOpen) {
    return { action: "close-mention-menu", clearsDraft: false, consumesEvent: true };
  }
  if (state.hasReplyTarget) {
    return { action: "cancel-reply", clearsDraft: false, consumesEvent: true };
  }
  return { action: "none", clearsDraft: false, consumesEvent: false };
}

export interface PendingAttachmentEntry {
  id: string;
  fileName: string;
  byteSize: number;
}

export interface AttachmentQueueLimits {
  maxCount?: number;
  maxSingleBytes?: number;
  maxTotalBytes?: number;
}

export type AttachmentEnqueueResult =
  | { kind: "added"; queue: PendingAttachmentEntry[]; totalBytes: number }
  | { kind: "duplicate"; queue: PendingAttachmentEntry[]; totalBytes: number; reason: string }
  | { kind: "too-many"; queue: PendingAttachmentEntry[]; totalBytes: number; reason: string }
  | { kind: "file-too-large"; queue: PendingAttachmentEntry[]; totalBytes: number; reason: string }
  | { kind: "total-too-large"; queue: PendingAttachmentEntry[]; totalBytes: number; reason: string }
  | { kind: "invalid"; queue: PendingAttachmentEntry[]; totalBytes: number; reason: string };

function normalizedByteSize(value: number): number | null {
  if (!Number.isFinite(value) || value < 0) return null;
  return Math.floor(value);
}

function sumBytes(items: readonly PendingAttachmentEntry[]): number {
  return items.reduce((sum, item) => sum + (normalizedByteSize(item.byteSize) ?? 0), 0);
}

function attachmentIdentityKey(item: PendingAttachmentEntry): string {
  const safeName = item.fileName.trim().toLocaleLowerCase();
  const size = normalizedByteSize(item.byteSize) ?? 0;
  return `${safeName}::${size}`;
}

export function enqueuePendingAttachment(
  queue: readonly PendingAttachmentEntry[],
  candidate: PendingAttachmentEntry,
  limits: AttachmentQueueLimits = {},
): AttachmentEnqueueResult {
  const maxCount = Math.max(1, Math.floor(limits.maxCount ?? COMPOSER_MAX_PENDING_ATTACHMENTS));
  const maxSingleBytes = Math.max(1, Math.floor(limits.maxSingleBytes ?? COMPOSER_MAX_SINGLE_ATTACHMENT_BYTES));
  const maxTotalBytes = Math.max(maxSingleBytes, Math.floor(limits.maxTotalBytes ?? COMPOSER_MAX_TOTAL_ATTACHMENT_BYTES));
  const current = [...queue];
  const currentTotal = sumBytes(current);
  const candidateBytes = normalizedByteSize(candidate.byteSize);
  const trimmedName = candidate.fileName.trim();
  const trimmedId = candidate.id.trim();

  if (!trimmedId || !trimmedName || candidateBytes === null) {
    return { kind: "invalid", queue: current, totalBytes: currentTotal, reason: "附件信息不完整，无法加入待发队列。" };
  }
  if (candidateBytes > maxSingleBytes) {
    return { kind: "file-too-large", queue: current, totalBytes: currentTotal, reason: "单个附件超过大小上限，请压缩后再试。" };
  }
  const candidateKey = attachmentIdentityKey({ id: trimmedId, fileName: trimmedName, byteSize: candidateBytes });
  if (current.some((item) => item.id.trim() === trimmedId || attachmentIdentityKey(item) === candidateKey)) {
    return { kind: "duplicate", queue: current, totalBytes: currentTotal, reason: "这个文件已经在待发队列里了。" };
  }
  if (current.length >= maxCount) {
    return { kind: "too-many", queue: current, totalBytes: currentTotal, reason: `一次最多附带 ${maxCount} 个文件。` };
  }
  if (currentTotal + candidateBytes > maxTotalBytes) {
    return { kind: "total-too-large", queue: current, totalBytes: currentTotal, reason: "待发附件总大小超过上限，请先移除一个文件。" };
  }

  const nextEntry: PendingAttachmentEntry = { id: trimmedId, fileName: trimmedName, byteSize: candidateBytes };
  const nextQueue = [...current, nextEntry];
  return { kind: "added", queue: nextQueue, totalBytes: currentTotal + candidateBytes };
}

export function removePendingAttachmentById(
  queue: readonly PendingAttachmentEntry[],
  id: string,
): PendingAttachmentEntry[] {
  const target = id.trim();
  if (!target) return [...queue];
  return queue.filter((item) => item.id.trim() !== target);
}

export interface MenuFilterOption {
  id: string;
  label: string;
  hint?: string;
  aliases?: readonly string[];
  disabled?: boolean;
}

export function filterComposerMenuOptions<T extends MenuFilterOption>(
  items: readonly T[],
  rawQuery: string,
): T[] {
  const query = rawQuery.trim().toLocaleLowerCase();
  if (!query) return [...items];
  return items.filter((item) => {
    const haystack = [item.label, item.hint ?? "", ...(item.aliases ?? [])]
      .join(" ")
      .toLocaleLowerCase();
    return haystack.includes(query);
  });
}

export function wrapMenuIndex(index: number, length: number): number {
  if (!Number.isFinite(length) || length <= 0) return -1;
  const size = Math.floor(length);
  const current = Number.isFinite(index) ? Math.trunc(index) : 0;
  return ((current % size) + size) % size;
}

export type MenuStepDirection = "next" | "previous" | "first" | "last";

export function stepMenuIndex(
  currentIndex: number,
  items: readonly { disabled?: boolean }[],
  direction: MenuStepDirection,
): number {
  const enabledIndices: number[] = [];
  for (let i = 0; i < items.length; i += 1) {
    if (!items[i]?.disabled) enabledIndices.push(i);
  }
  if (enabledIndices.length === 0) return -1;
  if (direction === "first") return enabledIndices[0];
  if (direction === "last") return enabledIndices[enabledIndices.length - 1];

  const pos = enabledIndices.indexOf(currentIndex);
  if (pos === -1) {
    return direction === "next" ? enabledIndices[0] : enabledIndices[enabledIndices.length - 1];
  }
  const delta = direction === "next" ? 1 : -1;
  const nextPos = wrapMenuIndex(pos + delta, enabledIndices.length);
  return enabledIndices[nextPos];
}

export type DiffRowTone = "same" | "added" | "removed" | "changed";

export interface DiffLineSummary {
  totalRows: number;
  sameCount: number;
  addedCount: number;
  removedCount: number;
  changedCount: number;
  truncatedRowCount: number;
  plainLabel: string;
}

export function summarizeDiffRows(
  rows: ReadonlyArray<{ tone: DiffRowTone; truncated?: boolean }>,
): DiffLineSummary {
  let sameCount = 0;
  let addedCount = 0;
  let removedCount = 0;
  let changedCount = 0;
  let truncatedRowCount = 0;
  for (const row of rows) {
    if (row.tone === "same") sameCount += 1;
    else if (row.tone === "added") addedCount += 1;
    else if (row.tone === "removed") removedCount += 1;
    else changedCount += 1;
    if (row.truncated) truncatedRowCount += 1;
  }
  const parts: string[] = [];
  if (addedCount > 0) parts.push(`新增 ${addedCount} 行`);
  if (removedCount > 0) parts.push(`删除 ${removedCount} 行`);
  if (changedCount > 0) parts.push(`修改 ${changedCount} 行`);
  if (truncatedRowCount > 0) parts.push(`${truncatedRowCount} 行已折叠`);
  return {
    totalRows: rows.length,
    sameCount,
    addedCount,
    removedCount,
    changedCount,
    truncatedRowCount,
    plainLabel: parts.length > 0 ? parts.join(" · ") : "没有内容改动",
  };
}

/**
 * 截断单行代码预览而不拆坏 UTF-16 代理对（emoji / 罕见汉字安全）。
 */
export function truncateDiffLineSafe(text: string, maxChars = DIFF_LINE_PREVIEW_MAX_CHARS): {
  text: string;
  truncated: boolean;
} {
  const limit = Math.max(1, Math.floor(Number.isFinite(maxChars) ? maxChars : DIFF_LINE_PREVIEW_MAX_CHARS));
  const codePoints = Array.from(text);
  if (codePoints.length <= limit) return { text, truncated: false };
  return { text: `${codePoints.slice(0, limit).join("")}…`, truncated: true };
}

export interface RailRoomBadgeEntry {
  id: string;
  status: HomePlainStatusKind;
  pinned: boolean;
  unread: number;
}

/**
 * 侧栏房间状态优先级：等你拍板 (0) > 待验收 (1) > 正在处理 (2) > 置顶 (3) > 未读 (4) > 空闲 (5)。
 */
export function railBadgePriority(entry: Pick<RailRoomBadgeEntry, "status" | "pinned" | "unread">): number {
  if (entry.status === "decide") return 0;
  if (entry.status === "review") return 1;
  if (entry.status === "working") return 2;
  if (entry.pinned) return 3;
  if (entry.unread > 0) return 4;
  return 5;
}

export function sortRailRoomEntries<T extends RailRoomBadgeEntry>(entries: readonly T[]): T[] {
  return entries
    .map((entry, index) => ({ entry, index, priority: railBadgePriority(entry) }))
    .sort((left, right) => left.priority - right.priority || left.index - right.index)
    .map(({ entry }) => entry);
}

export interface RailBadgeCounts {
  decideCount: number;
  reviewCount: number;
  workingCount: number;
  unreadRoomCount: number;
  totalUnreadMessages: number;
  primaryTone: "attention" | "review" | "working" | "idle";
}

export function summarizeRailBadgeCounts(entries: readonly RailRoomBadgeEntry[]): RailBadgeCounts {
  let decideCount = 0;
  let reviewCount = 0;
  let workingCount = 0;
  let unreadRoomCount = 0;
  let totalUnreadMessages = 0;
  for (const entry of entries) {
    if (entry.status === "decide") decideCount += 1;
    else if (entry.status === "review") reviewCount += 1;
    else if (entry.status === "working") workingCount += 1;
    const safeUnread = Number.isFinite(entry.unread) && entry.unread > 0 ? Math.floor(entry.unread) : 0;
    if (safeUnread > 0) {
      unreadRoomCount += 1;
      totalUnreadMessages += safeUnread;
    }
  }
  const primaryTone = decideCount > 0
    ? "attention"
    : reviewCount > 0
      ? "review"
      : workingCount > 0
        ? "working"
        : "idle";
  return {
    decideCount,
    reviewCount,
    workingCount,
    unreadRoomCount,
    totalUnreadMessages,
    primaryTone,
  };
}
