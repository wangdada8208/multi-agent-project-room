import type { SeatWorkState } from "../seatWorkStates";
import type { DisplayMessage } from "./displayMessages";
import type { PendingRequest } from "./pendingRequests";
import type { RoomChecklistItem } from "./roomChecklist";

export type InspectorLevel = "status" | "peek" | "focus";
export type InspectorFocusTab = "members" | "invite" | "rules" | "activity";

export type ActiveSeatWorkState = Exclude<SeatWorkState, "idle">;

export interface AssistantStatusRow {
  seatId: string;
  label: string;
  workState: ActiveSeatWorkState;
  updatedAt: string | null;
}

export type StreamItem =
  | { type: "message"; id: string; message: DisplayMessage }
  | { type: "decision"; id: string; request: PendingRequest; canDecide: boolean; syncingName?: string }
  | { type: "assistant-status"; id: string; rows: AssistantStatusRow[] };

export interface AssistantSeatStatusSource {
  seat_id: string;
  agent_display_name?: string | null;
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
  working: "正在干活",
  blocked: "卡住了",
  needs_review: "待验收",
};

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

export function activeAssistantStatusRows(
  seats: readonly AssistantSeatStatusSource[],
  states: readonly { seatId: string; workState: SeatWorkState; updatedAt: string | null }[],
): AssistantStatusRow[] {
  const seatsById = new Map(seats.map((seat) => [seat.seat_id, seat]));
  return states
    .filter((state): state is { seatId: string; workState: ActiveSeatWorkState; updatedAt: string | null } => state.workState !== "idle")
    .filter((state) => seatsById.get(state.seatId)?.group_status !== "removed")
    .map((state) => ({
      seatId: state.seatId,
      label: seatsById.get(state.seatId)?.agent_display_name?.trim() || "云端助手",
      workState: state.workState,
      updatedAt: state.updatedAt,
    }))
    .sort((left, right) =>
      assistantStatusPriority[left.workState] - assistantStatusPriority[right.workState]
      || assistantTimestamp(right) - assistantTimestamp(left)
      || left.label.localeCompare(right.label, "zh-CN")
      || left.seatId.localeCompare(right.seatId));
}

export function mergeMessagesByCreatedAt(
  messages: readonly DisplayMessage[],
  additions: readonly DisplayMessage[],
): DisplayMessage[] {
  const merged = [...messages];
  const orderedAdditions = [...additions].sort((left, right) =>
    Date.parse(left.created_at) - Date.parse(right.created_at) || left.id.localeCompare(right.id));
  for (const addition of orderedAdditions) {
    const additionTime = Date.parse(addition.created_at);
    const index = merged.findIndex((message) => Date.parse(message.created_at) > additionTime);
    if (index < 0) merged.push(addition);
    else merged.splice(index, 0, addition);
  }
  return merged;
}

export function streamItemsWithDecisions({ messages, requests, canDecide, syncingName, syncingRequest }: {
  messages: readonly DisplayMessage[];
  requests: readonly PendingRequest[];
  canDecide: boolean;
  syncingName?: string;
  syncingRequest?: PendingRequest;
}): StreamItem[] {
  const items: StreamItem[] = messages.map((message) => ({ type: "message", id: message.id, message }));
  const decisionRequests = [...requests];
  if (syncingRequest && !decisionRequests.some((request) => request.id === syncingRequest.id)) {
    decisionRequests.push(syncingRequest);
  }
  for (const request of decisionRequests) {
    items.push({
      type: "decision",
      id: `decision-${request.id}`,
      request,
      canDecide,
      ...(syncingName && request.displayName === syncingName ? { syncingName } : {}),
    });
  }
  return items;
}

export function countActiveAssistantStates(rows: readonly AssistantStatusRow[]): Record<ActiveSeatWorkState, number> {
  const counts: Record<ActiveSeatWorkState, number> = { working: 0, blocked: 0, needs_review: 0 };
  for (const row of rows) counts[row.workState] += 1;
  return counts;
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
