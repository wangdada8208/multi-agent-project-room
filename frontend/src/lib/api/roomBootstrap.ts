import {
  encodePathSegment,
  mapApiErrorToPlainChinese,
  sanitizeUserFacingJargon,
  toSafeRecord,
} from "../../domain/roomHooksAndApiResilience";
import type { RoomPermissionMember, SeatView } from "../../hubContracts.generated";
import { apiFetch, isRecord } from "./io";

export interface RoomBootstrapRoom {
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

export interface RoomBootstrapWorkState {
  seat_id: string;
  work_state: "idle" | "working" | "blocked" | "needs_review";
  updated_at: string | null;
}

export interface RoomBootstrapPendingRedemption {
  id: string;
  redemption_id: string;
  token: string;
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

export interface RoomBootstrapTask {
  id: string;
  context_id: string | null;
  source_agent: string;
  target_agent: string | null;
  query: string;
  status: string;
  result: unknown;
  room_id: string | null;
  source_message_id: string | null;
  approval_id: string | null;
  event_seq: number;
  created_at: string | null;
  completed_at: string | null;
}

export interface RoomBootstrapResponse {
  room: RoomBootstrapRoom;
  my_role: "owner" | "member" | "viewer";
  permissions: RoomPermissionMember[];
  seats: SeatView[];
  work_states: RoomBootstrapWorkState[] | null;
  pending_redemptions: RoomBootstrapPendingRedemption[];
  tasks: RoomBootstrapTask[];
}

export class RoomBootstrapError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "RoomBootstrapError";
  }
}

function parseRoomBootstrapResponse(value: unknown): RoomBootstrapResponse {
  if (
    !isRecord(value) ||
    !isRecord(value.room) ||
    typeof value.room.id !== "string" ||
    typeof value.room.name !== "string"
  ) {
    throw new Error("invalid room bootstrap");
  }
  if (
    !Array.isArray(value.permissions) ||
    !Array.isArray(value.seats) ||
    !Array.isArray(value.pending_redemptions) ||
    !Array.isArray(value.tasks)
  ) {
    throw new Error("invalid room bootstrap");
  }
  if (value.work_states !== null && !Array.isArray(value.work_states)) {
    throw new Error("invalid room bootstrap");
  }
  return value as unknown as RoomBootstrapResponse;
}

async function roomBootstrapError(response: Response): Promise<RoomBootstrapError> {
  const payload = await response.json().catch(() => undefined);
  const body = toSafeRecord(payload);
  const detail = toSafeRecord(body.detail);
  const code = detail.code ?? body.code;
  const message = detail.message ?? body.detail ?? body.message ?? body.error;
  const safeMessage = typeof message === "string" && message.trim()
    ? sanitizeUserFacingJargon(message)
    : "";
  return new RoomBootstrapError(
    response.status,
    typeof code === "string" ? code : `HTTP_${response.status}`,
    safeMessage || mapApiErrorToPlainChinese({ status: response.status }).message,
  );
}

/** GET /api/v1/rooms/{room_id}/bootstrap：单房首屏只读聚合快照，不含聊天正文。 */
export async function fetchRoomBootstrap(roomId: string): Promise<RoomBootstrapResponse> {
  const safeRoomId = encodePathSegment(roomId, "房间编号");
  const response = await apiFetch(`/api/v1/rooms/${safeRoomId}/bootstrap`, { cache: "no-store" });
  if (!response.ok) throw await roomBootstrapError(response);
  return parseRoomBootstrapResponse(await response.json());
}
