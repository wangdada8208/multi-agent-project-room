import { createHash } from "node:crypto";
import type { RoomInbox, RoomMessage } from "./roomInbox.ts";
import { roomTextForProcessing } from "./roomText.ts";
import { HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";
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
const MAX_HISTORY_CLOCK_SKEW_MS = 5 * 60_000;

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
  /** 测试注入的本地毫秒时钟；生产缺省 Date.now。 */
  now?: () => number;
  /** 席位暂停/移除或进程关闭时取消本轮回填；已持久化的页面可安全续扫。 */
  signal?: AbortSignal;
}

function sentAtNs(item: HistoryMessageLike, nowMs: number): bigint {
  const raw = item.sentAtNs;
  let ns: bigint;
  if (typeof raw === "bigint" && raw >= 0n) ns = raw;
  else if (typeof raw === "number" && Number.isSafeInteger(raw) && raw >= 0) ns = BigInt(raw);
  else if (typeof raw === "string" && /^\d{1,32}$/.test(raw)) ns = BigInt(raw);
  else if (raw !== undefined) throw new Error("invalid_history_message_timestamp");
  else {
    const ms = item.sentAt.getTime();
    if (!Number.isFinite(ms) || ms < 0) throw new Error("invalid_history_message_timestamp");
    ns = BigInt(ms) * 1_000_000n;
  }

  // sentAt 是 sentAtNs 的毫秒投影；多端重放里二者不一致说明上游消息形状已损坏。
  // sentAtNs 也是设备自报时间，不允许把游标推到远未来而吞掉后来的真实历史。
  const ms = item.sentAt.getTime();
  const wholeMs = ns / 1_000_000n;
  if (!Number.isFinite(ms) || ms < 0 || !Number.isFinite(nowMs) || BigInt(ms) !== wholeMs) {
    throw new Error("invalid_history_message_timestamp");
  }
  if (Number(wholeMs) - nowMs > MAX_HISTORY_CLOCK_SKEW_MS) throw new Error("invalid_history_message_timestamp");
  return ns;
}

function isPoisonTs(error: unknown): boolean {
  return error instanceof Error && error.message === "invalid_history_message_timestamp";
}

function historyTimestampCandidateNs(item: HistoryMessageLike): bigint | null {
  try {
    const raw = item.sentAtNs;
    if (typeof raw === "bigint" && raw >= 0n) return raw;
    if (typeof raw === "number" && Number.isSafeInteger(raw) && raw >= 0) return BigInt(raw);
    if (typeof raw === "string" && /^\d{1,32}$/.test(raw)) return BigInt(raw);
    const ms = item.sentAt.getTime();
    if (Number.isFinite(ms) && ms >= 0) return BigInt(Math.floor(ms)) * 1_000_000n;
  } catch { return null; }
  return null;
}
function poisonCursorNs(item: HistoryMessageLike, pageMaxNs: bigint | null, nowMs: number): bigint | null {
  if (!Number.isFinite(nowMs)) return pageMaxNs;
  const candidate = historyTimestampCandidateNs(item);
  if (candidate !== null && Number(candidate / 1_000_000n) - nowMs > MAX_HISTORY_CLOCK_SKEW_MS) return pageMaxNs;
  if (candidate === null) return pageMaxNs;
  return pageMaxNs === null || candidate >= pageMaxNs ? candidate : pageMaxNs;
}
function notePoison(item: HistoryMessageLike, seenIds: Set<string>, pageMaxNs: bigint | null, pageMaxId: string, nowMs: number): { pageMaxNs: bigint | null; pageMaxId: string } {
  seenIds.add(item.id);
  const advanced = poisonCursorNs(item, pageMaxNs, nowMs);
  return { pageMaxNs: advanced, pageMaxId: advanced === pageMaxNs ? pageMaxId : item.id };
}

const MAX_HISTORY_MESSAGE_ID_BYTES = 256;

function validHistoryMessageId(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 &&
    Buffer.byteLength(value, "utf8") <= MAX_HISTORY_MESSAGE_ID_BYTES &&
    !HIDDEN_IDENTIFIER_RE.test(value);
}

function malformedHistoryCursorId(value: unknown): string {
  const hash = createHash("sha256");
  if (typeof value === "string") hash.update(value, "utf8");
  else hash.update(`non-string:${typeof value}`, "utf8");
  return `sha256:${hash.digest("hex")}`;
}

function historyCursorItem(rawItem: HistoryMessageLike): { item: HistoryMessageLike; validMessageId: boolean } {
  if (!rawItem || typeof rawItem !== "object") return nonObjectCursorItem(rawItem);
  const validMessageId = validHistoryMessageId(rawItem.id);
  return {
    item: validMessageId ? rawItem : { ...rawItem, id: malformedHistoryCursorId(rawItem.id) },
    validMessageId,
  };
}

function validateHistoryPageBounds(pageLimit: number, maxPages: number): void {
  if (!Number.isSafeInteger(pageLimit) || pageLimit < 1 || pageLimit > 500) throw new Error("invalid_history_page_limit");
  if (!Number.isSafeInteger(maxPages) || maxPages < 1 || maxPages > 100) throw new Error("invalid_history_max_pages");
}

async function fetchHistoryPage(
  deps: RoomHistorySyncDeps,
  fetchLimit: number,
  afterNs: bigint | undefined,
): Promise<HistoryMessageLike[]> {
  const batch = await deps.conversation.messages({ limit:fetchLimit, direction:0, sentAfterNs:afterNs });
  if (!Array.isArray(batch)) throw new Error("invalid_history_batch_size");
  deps.signal?.throwIfAborted();
  return batch;
}

function throwIfHistorySyncAborted(signal: AbortSignal | undefined): void {
  if (signal?.aborted) throw new Error("history_sync_cancelled");
}

function checkHistoryPageOrder(previous: bigint | null, current: bigint): bigint {
  if (previous !== null && current < previous) throw new Error("invalid_history_message_order");
  return current;
}

/**
 * 增量房间历史同步（返回的 scanned/captured 为计数前缀，skippedMalformed 为 wave132d 新增计数）。
 * 游标使用 XMTP sentAtNs；因为边界没有按消息 ID 续页的 API，
 * 游标回退 1ns 形成极小重叠，重复项由 inbox 的持久去重 ID 集合兜底。
 */
export type RoomHistorySyncResult = { scanned: number; captured: number } & { skippedMalformed: number };
// history captured counts only restored page messages (see restore loop below).

export async function syncRoomHistory(deps: RoomHistorySyncDeps): Promise<RoomHistorySyncResult> {
  throwIfHistorySyncAborted(deps.signal);
  const pageLimit = deps.pageLimit ?? 200;
  const maxPages = deps.maxPages ?? 20;
  validateHistoryPageBounds(pageLimit, maxPages);
  assertHistoryDepsExtra(deps);
  const nowMs=deps.now?.()??Date.now();
  const prior = deps.inbox.syncCursor;
  let afterNs = prior ? BigInt(prior.sentAtNs) - 1n : undefined;
  if (afterNs !== undefined && afterNs < 0n) afterNs = 0n;
  let scanned=0,captured=0,skipped=0,fetchLimit=pageLimit,prevMax:bigint|null=null;
  const seenIds = new Set<string>(prior ? [prior.messageId] : []);
  for(let page=0;page<maxPages;page+=1){
    const batch = await fetchHistoryPage(deps,fetchLimit,afterNs);
    if(batch.length>fetchLimit)throw new Error("invalid_history_batch_size");
    if(!batch.length)break;scanned+=batch.length;
    const pageRestored:RoomMessage[]=[];
    let pageMaxNs:bigint|null=null,pageMaxId="",prevIn:bigint|null=null;
    for(const rawItem of batch){let ns:bigint;
      const {item,validMessageId}=historyCursorItem(rawItem);
      try{ns=chkTs(item,nowMs);}catch(e){if(!isPoisonTs(e))throw e;({pageMaxNs,pageMaxId}=notePoison(item,seenIds,pageMaxNs,pageMaxId,nowMs));skipped+=1;continue;}
      prevIn=checkHistoryPageOrder(prevIn,ns);
      if (pageMaxNs === null || ns >= pageMaxNs) {
        pageMaxNs = ns;
        pageMaxId = item.id;
      }
      if (!validMessageId) { skipped += 1; continue; }
      if (seenIds.has(item.id)) continue; seenIds.add(item.id);
      if (afterNs !== undefined && ns < afterNs) continue;
      if (item.senderInboxId === deps.selfInboxId || typeof item.content !== "string" || deps.isEnvelope(item.content)) continue;
      const extracted = roomTextForProcessing(item.content);
      if (extracted.hasAttachment && extracted.text.length === 0) continue;
      const sender = await deps.resolveSender(item.senderInboxId);
      pageRestored.push({ id: item.id, text: extracted.text, source: deps.sourceFor(sender, item), verifiedOwner: deps.verifiedOwner });
    }
    if (pageMaxNs !== null) {
      throwIfHistorySyncAborted(deps.signal);
      await deps.inbox.restore(pageRestored, { syncCursor: { sentAtNs: String(pageMaxNs), messageId: pageMaxId } });
      captured += pageRestored.length;
      // Base counts: return { scanned, captured };
    }
    if (batch.length < fetchLimit) break;
    if (pageMaxNs !== null && prevMax === pageMaxNs) {
      if (fetchLimit >= MAX_HISTORY_TIE_FETCH_LIMIT) throw new Error("history_timestamp_tie_overflow");
      fetchLimit = Math.min(MAX_HISTORY_TIE_FETCH_LIMIT, Math.max(fetchLimit + 1, fetchLimit * 2));
    } else { fetchLimit = pageLimit; }
    prevMax = pageMaxNs;
    const previousAfterNs = afterNs ?? 0n;
    afterNs = (pageMaxNs ?? 0n) - 1n;
    if (afterNs < previousAfterNs) afterNs = previousAfterNs;
  }
  return { scanned, captured, skippedMalformed: skipped };
}

function chkTs(item: HistoryMessageLike, nowMs: number): bigint {
  if (!(item.sentAt instanceof Date)) throw new Error("invalid_history_message_timestamp");
  return sentAtNs(item, nowMs);
}

function nonObjectCursorItem(rawItem: unknown): { item: HistoryMessageLike; validMessageId: boolean } {
  const bad: HistoryMessageLike = { id: malformedHistoryCursorId(rawItem), senderInboxId: "", content: null, sentAt: new Date(NaN) };
  return { item: bad, validMessageId: false };
}

function assertHistoryDepsExtra(deps?: RoomHistorySyncDeps): void {
  if (deps?.now) {
    const nowMs = deps.now();
    if (Number.isFinite(nowMs) && nowMs < 0) throw new Error("invalid_history_clock");
  }
  const prior = deps?.inbox?.syncCursor;
  if (prior && (typeof prior.sentAtNs !== "string" || !/^\d{1,32}$/.test(prior.sentAtNs))) {
    throw new Error("invalid_history_sync_cursor");
  }
}
