import {
  dedupeByIdStable,
  formatPlainErrorMessage,
  isSafeObjectKey,
  mergeRoomSummariesSafe,
  mergeWorkStateSummaries,
} from "../../domain/roomHooksAndApiResilience";
import type { ActivityItem, SeatView } from "../../hubContracts.generated";
import type { Room } from "../../types/chat";
import { apiFetch, isRecord } from "./io";
import { nextRoomCursor, roomPageUrl } from "./pagination";

export interface HomeSummaryRoom {
  id: string;
  name: string;
  description: string | null;
  created_by: string | null;
  is_active: boolean;
  transport: string;
  xmtp_group_id: string | null;
  settings_version: number;
  created_at: string | null;
}

export interface HomeWorkStateSummary {
  working: number;
  blocked: number;
  needs_review: number;
}

export type HomeSeatWorkState = "idle" | "working" | "blocked" | "needs_review";

export interface HomeSeatWorkStateView {
  seatId: string;
  workState: HomeSeatWorkState;
  updatedAt: string | null;
}

export interface HomePendingRedemption {
  id: string;
  kind: string;
  status: string;
  redeemer_user_id: string | null;
  redeemer_address: string | null;
  agent_user_id: string | null;
  seat_id: string | null;
  approved_scopes: string[] | null;
  decided_by: string | null;
  decided_at: string | null;
  deny_reason: string | null;
  expires_at: string | null;
  created_at: string | null;
  redeemer_display_name: string | null;
  redeemer_username: string | null;
}

export interface HomeActivitySummary {
  room_id: string;
  items: ActivityItem[];
  count: number;
}

export interface HomeRoomSummary {
  room_id: string;
  role: "owner" | "member" | "viewer";
  human_member_count?: number;
  seats: SeatView[];
  seat_count: number;
  total_seat_count: number;
  seat_status_counts: {
    pending: number;
    added: number;
    removed: number;
  };
  paused_seat_count: number;
  work_state_summary: HomeWorkStateSummary | null;
  workStates?: HomeSeatWorkStateView[];
  pending_redemption_count: number;
  pending_redemptions: HomePendingRedemption[];
  activity_summary: HomeActivitySummary;
}

export interface HomeSummaryResponse {
  rooms: HomeSummaryRoom[];
  room_summaries: Record<string, HomeRoomSummary>;
  work_state_summary: HomeWorkStateSummary;
}

export function roomsFromHomeSummary(summary: HomeSummaryResponse): Room[] {
  return summary.rooms.map((room) => ({
    id: room.id,
    name: room.name,
    description: room.description ?? "",
    created_by: room.created_by,
    created_at: room.created_at ?? "",
    transport: room.transport,
    xmtp_group_id: room.xmtp_group_id,
    settings_version: room.settings_version,
  }));
}

type HomeRoomSummaryWire = Omit<HomeRoomSummary, "workStates"> & { work_states?: unknown };
type HomeSummaryResponseWire = Omit<HomeSummaryResponse, "room_summaries"> & {
  room_summaries: Record<string, HomeRoomSummaryWire>;
};
function isHomeSeatWorkState(value: unknown): value is HomeSeatWorkState {
  return value === "idle" || value === "working" || value === "blocked" || value === "needs_review";
}

function parseHomeSeatWorkState(row: unknown): HomeSeatWorkStateView {
  if (!isRecord(row) || typeof row.seat_id !== "string" || !row.seat_id) {
    throw new Error("invalid home seat work state");
  }
  if (!isHomeSeatWorkState(row.work_state)) {
    throw new Error("invalid home seat work state");
  }
  if (row.updated_at !== null && typeof row.updated_at !== "string") {
    throw new Error("invalid home seat work state");
  }
  return { seatId: row.seat_id, workState: row.work_state, updatedAt: row.updated_at };
}

function parseHomeSummaryResponse(value: unknown): HomeSummaryResponse {
  if (!isRecord(value) || !Array.isArray(value.rooms) || !isRecord(value.room_summaries)) {
    throw new Error("invalid home summary");
  }
  const wire = value as unknown as HomeSummaryResponseWire;
  const roomSummaries: Record<string, HomeRoomSummary> = {};
  for (const [roomId, summary] of Object.entries(wire.room_summaries)) {
    if (!isSafeObjectKey(roomId) || !isRecord(summary)) continue;
    const { work_states: workStates, ...summaryWithoutWireStates } = summary;
    if (workStates === undefined) {
      roomSummaries[roomId] = summaryWithoutWireStates;
      continue;
    }
    if (!Array.isArray(workStates)) throw new Error("invalid home seat work states");
    roomSummaries[roomId] = {
      ...summaryWithoutWireStates,
      workStates: workStates.map(parseHomeSeatWorkState),
    };
  }
  return {
    rooms: wire.rooms,
    work_state_summary: mergeWorkStateSummaries({ working: 0, blocked: 0, needs_review: 0 }, wire.work_state_summary),
    room_summaries: roomSummaries,
  };
}

export async function getHomeSummary(): Promise<HomeSummaryResponse | null> {
  const seen = new Set<string>();
  let cursor: string | undefined;
  let summary: HomeSummaryResponse | null = null;
  do {
    const response = await apiFetch(roomPageUrl("/api/v1/home-summary", cursor), { cache: "no-store" });
    if (response.status === 404 && !cursor) return null;
    if (!response.ok) throw new Error("Failed to load home summary");
    const wire: unknown = await response.json();
    const page = parseHomeSummaryResponse(wire);
    if (!summary) {
      summary = {
        ...page,
        rooms: dedupeByIdStable(page.rooms, (room) => room.id, { prefer: "last" }),
      };
    } else {
      summary.rooms = dedupeByIdStable([...summary.rooms, ...page.rooms], (room) => room.id, { prefer: "last" });
      mergeRoomSummariesSafe(summary.room_summaries, page.room_summaries);
      for (const state of ["working", "blocked", "needs_review"] as const) {
        summary.work_state_summary[state] += page.work_state_summary[state];
      }
    }
    cursor = nextRoomCursor(wire, seen);
  } while (cursor);
  return summary;
}

export function formatHomeSummaryError(error: unknown): string {
  return formatPlainErrorMessage(error, "首页摘要暂时没能加载出来，请稍后重试。");
}
