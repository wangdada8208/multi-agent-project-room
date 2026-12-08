import type { HomeSummaryResponse } from "../api";
import type { ActivityItem } from "../../hubContracts.generated";

export interface HomeWorkingAssistantItem {
  id: string;
  roomId: string;
  roomName: string;
  seatId: string;
  name: string;
  updatedAt: string | null;
  href: string;
}

export interface HomeCompletionItem {
  id: string;
  roomId: string;
  roomName: string;
  actorName: string;
  text: string;
  createdAt: string | null;
  href: string;
}

export function assistantFocusHref(roomId: string, seatId: string): string {
  return `/rooms/${encodeURIComponent(roomId)}?focus=assistant&seat=${encodeURIComponent(seatId)}`;
}

export function reviewFocusHref(roomId: string): string {
  return `/rooms/${encodeURIComponent(roomId)}?focus=review`;
}

function cleanName(value: unknown, fallback: string): string {
  return typeof value === "string" && value.trim() ? value.trim() : fallback;
}

function timeMs(value: string | null | undefined): number {
  if (!value) return 0;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function buildWorkingAssistantItems(summary: HomeSummaryResponse | null | undefined): HomeWorkingAssistantItem[] {
  if (!summary) return [];
  const rows: HomeWorkingAssistantItem[] = [];
  for (const room of summary.rooms) {
    const roomSummary = summary.room_summaries[room.id];
    if (!roomSummary || roomSummary.role === "viewer") continue;
    const seatNameById = new Map(roomSummary.seats.map((seat) => [seat.seat_id, seat.agent_display_name]));
    for (const state of roomSummary.workStates ?? []) {
      if (state.workState !== "working") continue;
      const name = cleanName(seatNameById.get(state.seatId), "一位助手");
      rows.push({
        id: `working:${state.seatId}`,
        roomId: room.id,
        roomName: room.name,
        seatId: state.seatId,
        name,
        updatedAt: state.updatedAt,
        href: assistantFocusHref(room.id, state.seatId),
      });
    }
  }
  return rows.sort((left, right) => timeMs(right.updatedAt) - timeMs(left.updatedAt) || left.id.localeCompare(right.id));
}

const COMPLETION_KINDS = new Set(["action_finished", "task_completed", "verdict_sent"]);
const COMPLETION_STATUSES = new Set(["ok", "completed", "approved"]);

function completionText(item: ActivityItem): string {
  if (item.kind === "task_completed") return "完成了一项任务";
  if (item.kind === "verdict_sent") return "送来了验收结果";
  return "完成了一步操作";
}

export function buildRecentCompletionItems(
  summary: HomeSummaryResponse | null | undefined,
  limit = 3,
): HomeCompletionItem[] {
  if (!summary) return [];
  const rows: HomeCompletionItem[] = [];
  for (const room of summary.rooms) {
    const roomSummary = summary.room_summaries[room.id];
    if (!roomSummary || roomSummary.role === "viewer") continue;
    const seatNameByAgentId = new Map(roomSummary.seats.map((seat) => [seat.agent_user_id, seat.agent_display_name]));
    for (const item of roomSummary.activity_summary.items) {
      if (!COMPLETION_KINDS.has(item.kind) || (item.status && !COMPLETION_STATUSES.has(item.status))) continue;
      const actorName = cleanName(item.actor_id ? seatNameByAgentId.get(item.actor_id) : null, item.actor_kind === "agent" ? "助手" : "房间成员");
      rows.push({
        id: `done:${item.id}`,
        roomId: room.id,
        roomName: room.name,
        actorName,
        text: item.title?.trim() || completionText(item),
        createdAt: item.created_at ?? null,
        href: `/rooms/${encodeURIComponent(room.id)}?panel=activity`,
      });
    }
  }
  return rows
    .sort((left, right) => timeMs(right.createdAt) - timeMs(left.createdAt) || left.id.localeCompare(right.id))
    .slice(0, limit);
}
