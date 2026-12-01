import type { HomeSeatWorkStateView } from "../../lib/api";
import type { RoomAttentionVm } from "../../lib/domain/attentionQueue";
import type { HubSeatView } from "../../lib/localHelper";
import type { Room } from "../../types/chat";

type SearchableRoom = Pick<Room, "name" | "description">;
type SearchableSeat = Pick<HubSeatView, "agent_display_name" | "kind" | "group_status" | "paused_at">;

export interface RoomSearchFacts {
  room: SearchableRoom;
  seats: readonly SearchableSeat[];
  attention?: RoomAttentionVm;
  workStates: readonly Pick<HomeSeatWorkStateView, "workState">[];
  pendingCount: number;
}

function normalized(value: string): string {
  return value.trim().toLowerCase();
}

function liveSeats(seats: readonly SearchableSeat[]): readonly SearchableSeat[] {
  return seats.filter((seat) => seat.group_status !== "removed");
}

function attentionStatusPhrases(kind: RoomAttentionVm["kind"]): string[] {
  switch (kind) {
    case "decide":
      return ["等你拍板", "待审批", "审批", "待处理", "decide", "approval"];
    case "blocked":
      return ["卡住了", "卡住", "待处理", "blocked"];
    case "review":
      return ["待验收", "验收", "待处理", "review", "needs review"];
    case "working":
      return ["正在干活", "干活", "working"];
    case "idle":
      return [];
  }
}

function workStatePhrases(workState: HomeSeatWorkStateView["workState"]): string[] {
  switch (workState) {
    case "blocked":
      return ["卡住了", "卡住", "待处理", "blocked"];
    case "needs_review":
      return ["待验收", "验收", "待处理", "review", "needs review"];
    case "working":
      return ["正在干活", "干活", "working"];
    case "idle":
      return [];
  }
}

function statusPhrases(facts: RoomSearchFacts): string[] {
  const seats = liveSeats(facts.seats);
  const phrases = attentionStatusPhrases(facts.attention?.kind ?? "idle");
  for (const state of facts.workStates) phrases.push(...workStatePhrases(state.workState));
  if (facts.pendingCount > 0 && !phrases.includes("审批")) {
    phrases.push("等你拍板", "待审批", "审批", "待处理", "approval");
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

  return statusPhrases(facts).some((phrase) => normalized(phrase).includes(query));
}
