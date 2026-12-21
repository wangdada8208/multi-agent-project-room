import {
  buildRoomSearchEmptyState,
  normalizeSearchText,
  splitSafeHighlightSegments,
  type HighlightSegment,
  type RoomSearchEmptyState,
} from "../../domain/shellPanelsAndPermissionsUx";
import type { HomeSeatWorkStateView } from "../../lib/api";
import { HOME_STATUS_LABELS, type HomeRoomStatusVm } from "./plainStatus";
import type { HubSeatView } from "../../lib/localHelper";
import type { Room } from "../../types/chat";

type SearchableRoom = Pick<Room, "name" | "description">;
type SearchableSeat = Pick<HubSeatView, "agent_display_name" | "kind" | "group_status" | "paused_at">;

export interface RoomSearchFacts {
  room: SearchableRoom;
  seats: readonly SearchableSeat[];
  attention?: HomeRoomStatusVm;
  workStates: readonly Pick<HomeSeatWorkStateView, "workState">[];
  pendingCount: number;
}

function normalized(value: string): string {
  return value.trim().toLowerCase();
}

function liveSeats(seats: readonly SearchableSeat[]): readonly SearchableSeat[] {
  return seats.filter((seat) => seat.group_status !== "removed");
}

function attentionStatusPhrases(kind: HomeRoomStatusVm["kind"]): string[] {
  switch (kind) {
    case "decide":
      return ["等你拍板", "拍板", "待审批", "审批", "待处理", "卡住", "decide", "approval", "blocked"];
    case "review":
      return [HOME_STATUS_LABELS.review, "刚刚完成", "等你验收", "验收", "待处理", "review", "needs review"];
    case "working":
      return [HOME_STATUS_LABELS.working, "正在干活", "干活中", "干活", "working"];
    case "idle":
      return ["空闲待命", "空闲", "idle"];
  }
}

function workStatePhrases(workState: HomeSeatWorkStateView["workState"]): string[] {
  switch (workState) {
    case "blocked":
      return ["等你拍板", "拍板", "卡住", "待处理", "blocked"];
    case "needs_review":
      return attentionStatusPhrases("review");
    case "working":
      return attentionStatusPhrases("working");
    case "idle":
      return ["空闲待命", "空闲", "idle"];
  }
}

function statusPhrases(facts: RoomSearchFacts): string[] {
  const seats = liveSeats(facts.seats);
  const phrases = attentionStatusPhrases(facts.attention?.kind ?? "idle");
  for (const state of facts.workStates) phrases.push(...workStatePhrases(state.workState));
  if (facts.pendingCount > 0 && !phrases.includes("审批")) {
    phrases.push("等你拍板", "拍板", "待审批", "审批", "待处理", "approval");
  }
  if (seats.some((seat) => seat.paused_at)) {
    phrases.push("已暂停", "暂停", "paused");
  }
  return phrases;
}

export function roomMatchesSearch(facts: RoomSearchFacts, rawQuery: string): boolean {
  const query = normalized(rawQuery);
  if (!query) return true;

  const directText = [
    facts.room.name,
    facts.room.description ?? "",
    ...liveSeats(facts.seats).flatMap((seat) => [seat.agent_display_name, seat.kind]),
  ];
  if (directText.some((text) => normalized(text).includes(query))) return true;

  const cleanQuery = normalizeSearchText(rawQuery);
  return statusPhrases(facts).some((phrase) => normalized(phrase).includes(query))
    || (Boolean(cleanQuery) && cleanQuery !== query && (
      directText.some((text) => normalizeSearchText(text).includes(cleanQuery))
      || statusPhrases(facts).some((phrase) => normalizeSearchText(phrase).includes(cleanQuery))
    ));
}

export function highlightRoomSearchText(text: string, rawQuery: string): HighlightSegment[] {
  return splitSafeHighlightSegments(text, rawQuery);
}

export function getRoomSearchEmptyState(rawQuery: string, hasRooms: boolean): RoomSearchEmptyState {
  return buildRoomSearchEmptyState(rawQuery, hasRooms);
}
