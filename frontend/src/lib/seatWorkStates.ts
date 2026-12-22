import { apiFetch } from "./api";
import {
  isPlainRecord,
  isSafeNonNegativeInt,
  isValidSeatWorkStateValue,
  normalizeNonEmptyId,
} from "../domain/xmtpE2eeAndSeatSyncGuards";

export const SEAT_WORK_STATES = ["idle", "working", "blocked", "needs_review"] as const;
export type SeatWorkState = typeof SEAT_WORK_STATES[number];

export interface SeatWorkStateView {
  seatId: string;
  workState: SeatWorkState;
  updatedAt: string | null;
}

export interface SeatWorkStateSummary {
  working: number;
  blocked: number;
  needsReview: number;
}

export function emptySeatWorkStateSummary(): SeatWorkStateSummary {
  return { working: 0, blocked: 0, needsReview: 0 };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return isPlainRecord(value);
}

function isWorkState(value: unknown): value is SeatWorkState {
  return isValidSeatWorkStateValue(value);
}

function countField(record: Record<string, unknown>, key: "working" | "blocked" | "needs_review"): number {
  const value = record[key];
  if (typeof value !== "number" || !Number.isInteger(value) || value < 0) {
    throw new Error("invalid work-state summary");
  }
  if (!isSafeNonNegativeInt(value)) {
    throw new Error("invalid work-state summary");
  }
  return value;
}

function parseSummary(value: unknown): SeatWorkStateSummary {
  if (!isRecord(value)) throw new Error("invalid work-state summary");
  return {
    working: countField(value, "working"),
    blocked: countField(value, "blocked"),
    needsReview: countField(value, "needs_review"),
  };
}

function parseSeatStates(value: unknown): SeatWorkStateView[] {
  if (!Array.isArray(value)) throw new Error("invalid seat work states");
  return value.map((row) => {
    if (!isRecord(row) || typeof row.seat_id !== "string" || !row.seat_id || !isWorkState(row.work_state)) {
      throw new Error("invalid seat work state");
    }
    if (row.updated_at !== null && typeof row.updated_at !== "string") {
      throw new Error("invalid seat work state");
    }
    return { seatId: row.seat_id, workState: row.work_state, updatedAt: row.updated_at };
  });
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

export async function fetchSeatWorkStateSummary(): Promise<SeatWorkStateSummary> {
  try {
    const response = await apiFetch("/api/v1/seat-work-states/summary", { cache: "no-store" });
    if (!response.ok) return emptySeatWorkStateSummary();
    return parseSummary(await readJson(response));
  } catch {
    return emptySeatWorkStateSummary();
  }
}

export async function listSeatWorkStates(roomId: string): Promise<SeatWorkStateView[]> {
  if (!normalizeNonEmptyId(roomId, 256)) return [];
  try {
    const response = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId)}/seat-work-states`, { cache: "no-store" });
    if (!response.ok) return [];
    return parseSeatStates(await readJson(response));
  } catch {
    return [];
  }
}

export async function setSeatWorkState(roomId: string, seatId: string, workState: SeatWorkState): Promise<void> {
  const response = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/seats/${encodeURIComponent(seatId)}/work-state`,
    { method: "POST", body: JSON.stringify({ work_state: workState }) },
  );
  if (response.ok) return;
  if (response.status === 403) throw new Error("只有房主或接入这位助手的人可以更新");
  if (response.status === 409) throw new Error("这位助手已不在房间里");
  throw new Error("更新助手状态失败，请重试");
}
