import type { RoomInbox, RoomMessage } from "./roomInbox.ts";
import { roomTextForProcessing } from "./roomText.ts";
import type { MessageSource } from "./trustFrame.ts";

export interface HistoryMessageLike {
  id: string;
  senderInboxId: string;
  content: unknown;
  sentAt: Date;
  sentAtNs?: bigint | number | string;
}

export interface HistoryConversationLike {
  messages(options?: {
    limit?: number;
    direction?: number;
    sentAfterNs?: bigint;
  }): Promise<HistoryMessageLike[]>;
}

const MAX_HISTORY_TIE_FETCH_LIMIT = 1_000;

interface RoomHistorySyncDeps {
  conversation: HistoryConversationLike;
  selfInboxId: string;
  inbox: RoomInbox;
  sourceFor: (sender: string, item: HistoryMessageLike) => MessageSource;
  verifiedOwner?: string;
  isEnvelope: (text: string) => boolean;
  resolveSender: (inboxId: string) => Promise<string>;
  pageLimit?: number;
  maxPages?: number;
}

function sentAtNs(item: HistoryMessageLike): bigint {
  const raw = item.sentAtNs;
  if (typeof raw === "bigint" && raw >= 0n) return raw;
  if (typeof raw === "number" && Number.isSafeInteger(raw) && raw >= 0) return BigInt(raw);
  if (typeof raw === "string" && /^\d{1,32}$/.test(raw)) return BigInt(raw);
  if (raw !== undefined) throw new Error("invalid_history_message_timestamp");
  const ms = item.sentAt.getTime();
  if (!Number.isFinite(ms) || ms < 0) throw new Error("invalid_history_message_timestamp");
  return BigInt(ms) * 1_000_000n;
}

/**
 * 增量房间历史同步。游标使用 XMTP sentAtNs；因为边界没有按消息 ID 续页的 API，
 * 游标回退 1ns 形成极小重叠，重复项由 inbox 的持久去重 ID 集合兜底。
 */
export async function syncRoomHistory(deps: RoomHistorySyncDeps): Promise<{ scanned: number; captured: number }> {
  const pageLimit = deps.pageLimit ?? 200;
  const maxPages = deps.maxPages ?? 20;
  if (!Number.isSafeInteger(pageLimit) || pageLimit < 1 || pageLimit > 500) throw new Error("invalid_history_page_limit");
  if (!Number.isSafeInteger(maxPages) || maxPages < 1 || maxPages > 100) throw new Error("invalid_history_max_pages");
  const prior = deps.inbox.syncCursor;
  let afterNs = prior ? BigInt(prior.sentAtNs) - 1n : undefined;
  if (afterNs !== undefined && afterNs < 0n) afterNs = 0n;
  const seenIds = new Set<string>(prior ? [prior.messageId] : []);
  let scanned = 0;
  let captured = 0;
  let fetchLimit = pageLimit;
  let previousPageMaxNs: bigint | null = null;

  for (let page = 0; page < maxPages; page += 1) {
    const batch = await deps.conversation.messages({
      limit: fetchLimit,
      direction: 0,
      ...(afterNs !== undefined ? { sentAfterNs: afterNs } : {}),
    });
    if (!batch.length) break;
    scanned += batch.length;
    const pageRestored: RoomMessage[] = [];
    let pageMaxNs: bigint | null = null;
    let pageMaxId = "";
    for (const item of batch) {
      const ns = sentAtNs(item);
      if (pageMaxNs === null || ns >= pageMaxNs) {
        pageMaxNs = ns;
        pageMaxId = item.id;
      }
      if (seenIds.has(item.id)) continue;
      seenIds.add(item.id);
      if (item.senderInboxId === deps.selfInboxId || typeof item.content !== "string" || deps.isEnvelope(item.content)) continue;
      const extracted = roomTextForProcessing(item.content);
      if (extracted.hasAttachment && extracted.text.length === 0) continue;
      const sender = await deps.resolveSender(item.senderInboxId);
      pageRestored.push({
        id: item.id,
        text: extracted.text,
        source: deps.sourceFor(sender, item),
        verifiedOwner: deps.verifiedOwner,
      });
    }
    if (pageMaxNs !== null) {
      await deps.inbox.restore(pageRestored, { syncCursor: { sentAtNs: String(pageMaxNs), messageId: pageMaxId } });
      captured += pageRestored.length;
    }
    if (batch.length < fetchLimit) break;
    if (pageMaxNs !== null && previousPageMaxNs === pageMaxNs) {
      if (fetchLimit >= MAX_HISTORY_TIE_FETCH_LIMIT) throw new Error("history_timestamp_tie_overflow");
      fetchLimit = Math.min(MAX_HISTORY_TIE_FETCH_LIMIT, Math.max(fetchLimit + 1, fetchLimit * 2));
    } else {
      fetchLimit = pageLimit;
    }
    previousPageMaxNs = pageMaxNs;
    afterNs = (pageMaxNs ?? 0n) - 1n;
    if (afterNs < 0n) afterNs = 0n;
  }

  return { scanned, captured };
}
