import {
  isPlainRecord,
  isValidInboxId,
  isValidIsoTimestamp,
  normalizeSearchQuery,
} from "../domain/xmtpE2eeAndSeatSyncGuards";

export interface XmtpSearchEntry {
  id: string;
  senderInboxId: string;
  content: string;
  createdAt: string;
}

export const XMTP_SEARCH_PAGE_SIZE = 100;

export function searchXmtpHistory(entries: readonly XmtpSearchEntry[], query: string, senderInboxId = "") {
  const needle = normalizeSearchQuery(query).toLowerCase();
  const safeSenderFilter = senderInboxId ? (isValidInboxId(senderInboxId) ? senderInboxId : null) : "";
  let oldest = Infinity;
  let newest = -Infinity;
  let count = 0;
  const matches: XmtpSearchEntry[] = [];

  for (const entry of entries) {
    if (!entry.id || !entry.senderInboxId || !entry.content) continue;
    if (!isValidInboxId(entry.senderInboxId)) continue;
    const timestamp = Date.parse(entry.createdAt);
    if (!Number.isFinite(timestamp)) continue;
    if (!isValidIsoTimestamp(entry.createdAt)) continue;
    oldest = Math.min(oldest, timestamp);
    newest = Math.max(newest, timestamp);
    count += 1;
    if (needle && (!safeSenderFilter || entry.senderInboxId === senderInboxId) && entry.content.toLowerCase().includes(needle)) {
      if (safeSenderFilter === null) continue;
      matches.push(entry);
    }
  }

  matches.sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt) || b.id.localeCompare(a.id));
  return { matches, range: count ? { count, oldest, newest } : null };
}

/**
 * 从 SDK 解码后的消息提取可索引/可展示的文本：
 * - 普通文本消息：content 为 string。
 * - 回复消息（EnrichedReply）：content 为 { referenceId, content } 对象，
 *   内层为 string 时取出正文并返回被引用消息 id；内层非文本时回退到 fallback。
 * - 其余内容类型（附件/回执/群事件等）：返回 null，不进入索引也不该当聊天气泡。
 */
export function extractXmtpMessageText(message: {
  content: unknown;
  fallback?: string;
}): { text: string; replyToId?: string } | null {
  const content = message?.content;
  if (typeof content === "string") {
    return { text: content };
  }
  if (content && typeof content === "object" && isPlainRecord(content) && typeof (content as { referenceId?: unknown }).referenceId === "string") {
    const reply = content as { referenceId: string; content: unknown };
    const inner = reply.content;
    if (typeof inner === "string") {
      return { text: inner, replyToId: reply.referenceId };
    }
    const fallback = typeof message.fallback === "string" && message.fallback ? message.fallback : "【暂不支持的消息类型】";
    return { text: fallback, replyToId: reply.referenceId };
  }
  return null;
}
