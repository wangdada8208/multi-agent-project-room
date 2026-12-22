import {
  dedupeByStableId,
  mergeUniqueSortedByCreatedAt,
  safeOwnGet,
  safeParseTimestampMs,
} from "../../domain/onboardingOverlaysAndHooksGuards";
import type { SeatWorkState } from "../seatWorkStates";
import { dedupeDecisionRequests } from "./decisionStream";
import type { DisplayMessage } from "./displayMessages";
import type { PendingRequest } from "./pendingRequests";
import type { RoomChecklistItem } from "./roomChecklist";

export type InspectorLevel = "status" | "peek" | "focus";

export type ActiveSeatWorkState = Exclude<SeatWorkState, "idle">;

export interface AssistantActivity {
  messageId: string;
  senderId: string;
  senderName: string;
  actor: "cloud" | "local";
  summary: string;
  createdAt: string;
  xmtpSenderInboxId?: string;
}

export interface AssistantStatusRow {
  seatId: string;
  label: string;
  workState: ActiveSeatWorkState;
  updatedAt: string | null;
  identityKeys?: readonly string[];
  activity?: AssistantActivity;
}

export type StreamItem =
  | { type: "message"; id: string; message: DisplayMessage }
  | { type: "decision"; id: string; request: PendingRequest; canDecide: boolean; syncingName?: string }
  | { type: "assistant-status"; id: string; rows: AssistantStatusRow[] };

export interface AssistantSeatStatusSource {
  seat_id: string;
  agent_user_id?: string | null;
  agent_display_name?: string | null;
  xmtp_address?: string | null;
  group_status?: string | null;
}

export interface InspectorNowInput {
  pendingCount: number;
  assistantRows: readonly AssistantStatusRow[];
}

export interface ChecklistSummary {
  total: number;
  doing: number;
  needsReview: number;
  done: number;
}

export const assistantWorkStateLabel: Record<ActiveSeatWorkState, string> = {
  working: "干活中",
  blocked: "等你拍板",
  needs_review: "等你验收",
};

export const assistantWorkStateActionLabel: Record<ActiveSeatWorkState, string> = {
  working: "打开现在概览",
  blocked: "定位到最后一条消息",
  needs_review: "去看验收",
};

export const lockedAssistantActivitySummary = "解锁后查看助手成果摘要";

export function assistantActivitySummaryText(row: Pick<AssistantStatusRow, "activity">, locked: boolean): string {
  if (locked) return lockedAssistantActivitySummary;
  return row.activity?.summary ?? "还没有看到它的最近回复";
}

export const ASSISTANT_HEALTH_STALE_MS = 3 * 60 * 1000;

function parseHealthTime(value: string | null | undefined): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function onlineDurationLabel(onlineSinceAt: string | null | undefined, nowMs: number): string {
  const since = parseHealthTime(onlineSinceAt);
  if (since === null || since > nowMs) return "";
  const minutes = Math.floor((nowMs - since) / 60_000);
  if (minutes < 1) return "已在线不到 1 分钟";
  if (minutes < 60) return `已在线 ${minutes} 分钟`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `已在线 ${hours} 小时`;
  return `已在线 ${Math.floor(hours / 24)} 天`;
}

/**
 * 助手运行健康微条（Wave 144C §1.2）：只消费既有时间戳，不新增请求；文案全白话。
 * 没有可信时间戳时返回空串，绝不臆测在线时长。
 */
export function assistantHealthLabel(input: {
  lastActivityAt?: string | null;
  onlineSinceAt?: string | null;
  nowMs?: number;
}): string {
  const now = input.nowMs ?? Date.now();
  const parts: string[] = [];
  const online = onlineDurationLabel(input.onlineSinceAt, now);
  if (online) parts.push(online);
  const last = parseHealthTime(input.lastActivityAt);
  if (last !== null && last <= now) {
    parts.push(now - last < ASSISTANT_HEALTH_STALE_MS ? "刚刚汇报过" : "超过 3 分钟未响应");
  }
  return parts.join(" · ");
}

const assistantStatusPriority: Record<ActiveSeatWorkState, number> = {
  needs_review: 0,
  blocked: 1,
  working: 2,
};

function assistantTimestamp(row: AssistantStatusRow): number {
  if (!row.updatedAt) return 0;
  const parsed = Date.parse(row.updatedAt);
  return Number.isNaN(parsed) ? 0 : parsed;
}

function cleanIdentity(value: string | null | undefined): string {
  return value?.trim().toLocaleLowerCase() ?? "";
}

function preciseSeatIdentityKeys(seat: AssistantSeatStatusSource): string[] {
  return [...new Set([seat.seat_id, seat.agent_user_id, seat.xmtp_address]
    .map((value) => value?.trim())
    .filter((value): value is string => Boolean(value)))];
}

export function activeAssistantStatusRows(
  seats: readonly AssistantSeatStatusSource[],
  states: readonly { seatId: string; workState: SeatWorkState; updatedAt: string | null }[],
): AssistantStatusRow[] {
  const seatsById = new Map(seats.map((seat) => [seat.seat_id, seat]));
  return states
    .filter((state): state is { seatId: string; workState: ActiveSeatWorkState; updatedAt: string | null } => state.workState !== "idle")
    .filter((state) => seatsById.get(state.seatId)?.group_status !== "removed")
    .map((state) => {
      const seat = seatsById.get(state.seatId);
      return {
        seatId: state.seatId,
        label: seat?.agent_display_name?.trim() || "云端助手",
        workState: state.workState,
        updatedAt: state.updatedAt,
        identityKeys: seat ? preciseSeatIdentityKeys(seat) : [],
      };
    })
    .sort((left, right) =>
      assistantStatusPriority[left.workState] - assistantStatusPriority[right.workState]
      || assistantTimestamp(right) - assistantTimestamp(left)
      || left.label.localeCompare(right.label, "zh-CN")
      || left.seatId.localeCompare(right.seatId));
}

export function acceptanceSummaryFromContent(content: string, maxLength = 60): string {
  const firstLine = content
    .split(/\r?\n/u)
    .map((line) => line.trim())
    .find(Boolean) ?? "";
  const plain = firstLine
    .replace(/^(?:#+\s*|>\s*|[-*+]\s+|\d+[.)]\s*)/u, "")
    .replace(/\s+/gu, " ")
    .trim();
  if (!plain) return "";
  const sentenceEnd = plain.search(/[。！？!?]/u);
  const sentence = sentenceEnd >= 0 ? plain.slice(0, sentenceEnd + 1) : plain;
  const characters = [...sentence];
  return characters.length > maxLength
    ? `${characters.slice(0, maxLength).join("")}…`
    : sentence;
}

type AssistantActivityMessage = Pick<DisplayMessage,
  "id" | "sender_id" | "sender_type" | "sender_name" | "content" | "msg_type" | "created_at" | "actor" | "xmtpSenderInboxId"
>;

function activityTimestamp(message: Pick<AssistantActivityMessage, "created_at">): number {
  const parsed = Date.parse(message.created_at);
  return Number.isNaN(parsed) ? 0 : parsed;
}

export function latestAssistantActivities(messages: readonly AssistantActivityMessage[]): AssistantActivity[] {
  const latestBySender = new Map<string, AssistantActivity & { timestamp: number }>();
  for (const message of messages) {
    if (message.sender_type !== "agent" || (message.actor !== "cloud" && message.actor !== "local")) continue;
    if (message.msg_type === "system") continue;
    const summary = acceptanceSummaryFromContent(message.content);
    if (!summary) continue;
    const senderId = message.sender_id.trim();
    const senderName = message.sender_name?.trim() || senderId.slice(0, 8) || "助手";
    const key = cleanIdentity(senderId || senderName);
    if (!key) continue;
    const timestamp = activityTimestamp(message);
    const activity = {
      messageId: message.id,
      senderId,
      senderName,
      actor: message.actor,
      summary,
      createdAt: message.created_at,
      ...(message.xmtpSenderInboxId ? { xmtpSenderInboxId: message.xmtpSenderInboxId } : {}),
      timestamp,
    };
    const previous = latestBySender.get(key);
    if (!previous || timestamp >= previous.timestamp) latestBySender.set(key, activity);
  }
  return [...latestBySender.values()].map(({ timestamp: _timestamp, ...activity }) => activity);
}

function activityMatchesKey(activity: AssistantActivity, key: string): boolean {
  const normalized = cleanIdentity(key);
  return Boolean(normalized) && (
    cleanIdentity(activity.senderId) === normalized
    || cleanIdentity(activity.xmtpSenderInboxId) === normalized
  );
}

export function assistantRowsWithActivity(
  rows: readonly AssistantStatusRow[],
  activities: readonly AssistantActivity[],
): AssistantStatusRow[] {
  const labelCounts = new Map<string, number>();
  for (const row of rows) {
    const key = cleanIdentity(row.label);
    if (key) labelCounts.set(key, (labelCounts.get(key) ?? 0) + 1);
  }
  return rows.map((row) => {
    const keys = row.identityKeys ?? [];
    let activity = activities.find((candidate) => keys.some((key) => activityMatchesKey(candidate, key)));
    const labelKey = cleanIdentity(row.label);
    if (!activity && labelKey && (labelCounts.get(labelKey) ?? 0) === 1) {
      activity = activities.find((candidate) => cleanIdentity(candidate.senderName) === labelKey);
    }
    return { ...row, activity };
  });
}


export const inspectorAssistantWorkStateLabel: Record<SeatWorkState, string> = {
  idle: "空闲",
  working: "干活中",
  blocked: "等你拍板",
  needs_review: "等你验收",
};

export function assistantActivityForSeat(
  seat: AssistantSeatStatusSource & { agent_display_name?: string | null },
  activities: readonly AssistantActivity[],
): AssistantActivity | undefined {
  const label = typeof seat.agent_display_name === "string" && seat.agent_display_name.trim()
    ? seat.agent_display_name.trim()
    : seat.seat_id;
  const row: AssistantStatusRow = {
    seatId: seat.seat_id,
    label,
    workState: "working",
    updatedAt: null,
    identityKeys: preciseSeatIdentityKeys(seat),
  };
  return assistantRowsWithActivity([row], activities)[0]?.activity;
}

function cleanRedemptionValue(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

export function redemptionRequestKey(request: PendingRequest): string {
  const candidate = "redemption_id" in request ? request.redemption_id : null;
  return cleanRedemptionValue(candidate) ?? request.id;
}

export function decisionSyncingMatches(request: PendingRequest, syncingName: string | undefined): boolean {
  const syncing = syncingName?.trim();
  if (!syncing) return false;
  return syncing === redemptionRequestKey(request)
    || syncing === request.id
    || syncing === request.displayName;
}

let approvedDecisionKey: string | null = null;

export function rememberApprovedDecisionKey(request: PendingRequest): void {
  approvedDecisionKey = redemptionRequestKey(request);
}

export function clearApprovedDecisionKey(request: PendingRequest): void {
  if (approvedDecisionKey === redemptionRequestKey(request)) approvedDecisionKey = null;
}

export function mergeMessagesByCreatedAt(
  messages: readonly DisplayMessage[],
  additions: readonly DisplayMessage[],
): DisplayMessage[] {
  const merged = dedupeByStableId(messages, (message) => message.id);
  const existingIds = new Set(merged.map((message) => message.id));
  const orderedAdditions = [...additions].sort((left, right) =>
    Date.parse(left.created_at) - Date.parse(right.created_at) || left.id.localeCompare(right.id));
  for (const addition of orderedAdditions) {
    if (!addition || typeof addition.id !== "string" || existingIds.has(addition.id)) continue;
    existingIds.add(addition.id);
    const additionTime = Date.parse(addition.created_at);
    const index = merged.findIndex((message) => Date.parse(message.created_at) > additionTime);
    if (index < 0) merged.push(addition);
    else merged.splice(index, 0, addition);
  }
  return merged;
}

export function mergeMessagesByCreatedAtSafe(
  messages: readonly DisplayMessage[],
  additions: readonly DisplayMessage[],
): DisplayMessage[] {
  return mergeUniqueSortedByCreatedAt(messages, additions);
}

export function streamItemsWithDecisions({ messages, requests, canDecide, syncingName, syncingRequest }: {
  messages: readonly DisplayMessage[];
  requests: readonly PendingRequest[];
  canDecide: boolean;
  syncingName?: string;
  syncingRequest?: PendingRequest;
}): StreamItem[] {
  const uniqueMessages = dedupeByStableId(messages, (message) => message.id);
  const items: StreamItem[] = uniqueMessages.map((message) => ({ type: "message", id: message.id, message }));
  const decisionRequests = dedupeDecisionRequests(requests);
  if (syncingRequest && !decisionRequests.some((request) => redemptionRequestKey(request) === redemptionRequestKey(syncingRequest))) {
    decisionRequests.push(syncingRequest);
  }
  const displayNameCounts = new Map<string, number>();
  for (const request of decisionRequests) {
    displayNameCounts.set(request.displayName, (displayNameCounts.get(request.displayName) ?? 0) + 1);
  }
  const syncingKey = approvedDecisionKey ?? (syncingRequest ? redemptionRequestKey(syncingRequest) : "");
  for (const request of decisionRequests) {
    const exactSync = Boolean(syncingKey) && redemptionRequestKey(request) === syncingKey;
    const legacyUnambiguousName = Boolean(syncingName)
      && syncingName === request.displayName
      && (displayNameCounts.get(request.displayName) ?? 0) === 1;
    const syncing = exactSync || (!syncingRequest && decisionSyncingMatches(request, syncingName) && (
      syncingName !== request.displayName || legacyUnambiguousName
    ));
    items.push({
      type: "decision",
      id: `decision-${redemptionRequestKey(request)}`,
      request,
      canDecide,
      ...(syncing && syncingName ? { syncingName } : {}),
    });
  }
  return items;
}

export function countActiveAssistantStates(rows: readonly AssistantStatusRow[]): Record<ActiveSeatWorkState, number> {
  const counts: Record<ActiveSeatWorkState, number> = { working: 0, blocked: 0, needs_review: 0 };
  for (const row of rows) {
    if (safeOwnGet(assistantStatusPriority, row.workState) !== undefined) {
      counts[row.workState] += 1;
    }
  }
  return counts;
}

export function safeStreamTimestampMs(value: unknown): number {
  return safeParseTimestampMs(value) ?? 0;
}

export function inspectorStatusText({ pendingCount, assistantRows }: InspectorNowInput): string | null {
  if (pendingCount > 0) return `${pendingCount} 件等你处理`;
  const counts = countActiveAssistantStates(assistantRows);
  if (counts.needs_review > 0) return `${counts.needs_review} 件待验收`;
  if (counts.blocked > 0) return `${counts.blocked} 位卡住了`;
  if (counts.working > 0) return `${counts.working} 位正在干活`;
  return null;
}

export function checklistSummaryFrom(items: readonly Pick<RoomChecklistItem, "status">[]): ChecklistSummary {
  const summary: ChecklistSummary = { total: items.length, doing: 0, needsReview: 0, done: 0 };
  for (const item of items) {
    if (item.status === "doing") summary.doing += 1;
    else if (item.status === "needs_review") summary.needsReview += 1;
    else summary.done += 1;
  }
  return summary;
}

export function checklistSummaryText(summary: ChecklistSummary): string {
  if (summary.total === 0) return "清单是空的";
  const parts = [
    summary.doing > 0 ? `${summary.doing} 进行中` : "",
    summary.needsReview > 0 ? `${summary.needsReview} 等你验收` : "",
    summary.done > 0 ? `${summary.done} 已通过` : "",
  ].filter(Boolean);
  return parts.join(" · ");
}
