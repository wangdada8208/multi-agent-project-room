import type { HomeSummaryResponse } from "../api";
import type { ActivityItem } from "../../hubContracts.generated";
import {
  clampNonNegativeInt,
  parseFiniteTimestampMs,
  stripControlCharacters,
} from "../../domain/e2eeStorageAndTriageInvariants";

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

export type HomeRoomActivityItem = HomeCompletionItem;

export function assistantFocusHref(roomId: string, seatId: string): string {
  return `/rooms/${encodeURIComponent(roomId)}?focus=assistant&seat=${encodeURIComponent(seatId)}`;
}

export function reviewFocusHref(roomId: string): string {
  return `/rooms/${encodeURIComponent(roomId)}?focus=review`;
}

function cleanName(value: unknown, fallback: string): string {
  if (typeof value !== "string") return fallback;
  const cleaned = stripControlCharacters(value, false).trim();
  return cleaned || fallback;
}

function timeMs(value: string | null | undefined): number {
  return parseFiniteTimestampMs(value);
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
  limit = clampNonNegativeInt(limit);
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

function activityText(item: ActivityItem): string {
  if (item.title?.trim()) return item.title.trim();
  if (item.kind === "task_completed") return "完成了一项任务";
  if (item.kind === "verdict_sent") return "送来了验收结果";
  if (item.kind === "action_finished") return "完成了一步操作";
  if (item.source === "approval") return "发起了一项审批";
  if (item.source === "task_event") return "更新了任务状态";
  return "房间里有新动态";
}

/** 每个房间只取最新一条元数据动态，避免一个活跃房间把总览挤满；不读取加密聊天正文。 */
export function buildRecentRoomActivityItems(
  summary: HomeSummaryResponse | null | undefined,
  limit = 3,
): HomeRoomActivityItem[] {
  if (!summary) return [];
  const rows: HomeRoomActivityItem[] = [];
  for (const room of summary.rooms) {
    const roomSummary = summary.room_summaries[room.id];
    if (!roomSummary || roomSummary.role === "viewer") continue;
    const latest = [...roomSummary.activity_summary.items]
      .sort((left, right) => timeMs(right.created_at) - timeMs(left.created_at) || right.id.localeCompare(left.id))[0];
    if (!latest) continue;
    const seatNameByAgentId = new Map(roomSummary.seats.map((seat) => [seat.agent_user_id, seat.agent_display_name]));
    rows.push({
      id: `activity:${latest.id}`,
      roomId: room.id,
      roomName: room.name,
      actorName: cleanName(latest.actor_id ? seatNameByAgentId.get(latest.actor_id) : null, latest.actor_kind === "agent" ? "助手" : "房间成员"),
      text: activityText(latest),
      createdAt: latest.created_at ?? null,
      href: `/rooms/${encodeURIComponent(room.id)}?panel=activity`,
    });
  }
  return rows
    .sort((left, right) => timeMs(right.createdAt) - timeMs(left.createdAt) || left.id.localeCompare(right.id))
    .slice(0, clampNonNegativeInt(limit));
}
/** 总览动态以「每个房间最新一条」为主，再补入未被覆盖的完成/验收结果，避免同一事件重复出现。 */
export function buildHomeRoomPulseItems(
  summary: HomeSummaryResponse | null | undefined,
  limit = 3,
): HomeCompletionItem[] {
  limit = clampNonNegativeInt(limit);
  const rows = [...buildRecentRoomActivityItems(summary, limit)];
  for (const completion of buildRecentCompletionItems(summary, limit)) {
    const duplicate = rows.some((row) => row.roomId === completion.roomId && row.createdAt === completion.createdAt && row.text === completion.text);
    if (!duplicate) rows.push(completion);
  }
  return rows
    .sort((left, right) => timeMs(right.createdAt) - timeMs(left.createdAt) || left.id.localeCompare(right.id))
    .slice(0, limit);
}
