import type { Room } from "../../types/chat";
import { apiFetch, isRecord } from "./io";
import type { HomeSummaryRoom } from "./home";

export type GlobalApprovalRoom = HomeSummaryRoom;

export interface GlobalApprovalRedemption {
  id: string;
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
  room_id: string;
  redeemer_display_name: string | null;
  redeemer_username: string | null;
}

export interface GlobalApprovalsResponse {
  rooms: GlobalApprovalRoom[];
  redemptions: GlobalApprovalRedemption[];
  count: number;
}

function requiredString(value: unknown, label: string): string {
  if (typeof value !== "string" || !value) throw new Error(`invalid global approvals ${label}`);
  return value;
}

function nullableString(value: unknown, label: string): string | null {
  if (value === null) return null;
  if (typeof value !== "string") throw new Error(`invalid global approvals ${label}`);
  return value;
}

function nullableStringArray(value: unknown, label: string): string[] | null {
  if (value === null) return null;
  if (!Array.isArray(value) || value.some((item) => typeof item !== "string")) {
    throw new Error(`invalid global approvals ${label}`);
  }
  return value;
}

function parseGlobalApprovalRoom(value: unknown): GlobalApprovalRoom {
  if (!isRecord(value)) throw new Error("invalid global approvals room");
  if (typeof value.is_active !== "boolean" || typeof value.settings_version !== "number") {
    throw new Error("invalid global approvals room");
  }
  return {
    id: requiredString(value.id, "room id"),
    name: requiredString(value.name, "room name"),
    description: nullableString(value.description, "room description"),
    created_by: nullableString(value.created_by, "room owner"),
    is_active: value.is_active,
    transport: requiredString(value.transport, "room transport"),
    xmtp_group_id: nullableString(value.xmtp_group_id, "room group"),
    settings_version: value.settings_version,
    created_at: nullableString(value.created_at, "room creation time"),
  };
}

function parseGlobalApprovalRedemption(value: unknown): GlobalApprovalRedemption {
  if (!isRecord(value)) throw new Error("invalid global approvals redemption");
  return {
    id: requiredString(value.id, "redemption id"),
    token: requiredString(value.token, "redemption token"),
    kind: requiredString(value.kind, "redemption kind"),
    status: requiredString(value.status, "redemption status"),
    redeemer_user_id: nullableString(value.redeemer_user_id, "redeemer user"),
    redeemer_address: nullableString(value.redeemer_address, "redeemer address"),
    agent_user_id: nullableString(value.agent_user_id, "agent user"),
    seat_id: nullableString(value.seat_id, "seat"),
    approved_scopes: nullableStringArray(value.approved_scopes, "approved scopes"),
    decided_by: nullableString(value.decided_by, "decider"),
    decided_at: nullableString(value.decided_at, "decision time"),
    deny_reason: nullableString(value.deny_reason, "deny reason"),
    expires_at: nullableString(value.expires_at, "expiry"),
    created_at: nullableString(value.created_at, "creation time"),
    room_id: requiredString(value.room_id, "redemption room"),
    redeemer_display_name: nullableString(value.redeemer_display_name, "redeemer display name"),
    redeemer_username: nullableString(value.redeemer_username, "redeemer username"),
  };
}

function parseGlobalApprovalsResponse(value: unknown): GlobalApprovalsResponse {
  if (
    !isRecord(value) ||
    !Array.isArray(value.rooms) ||
    !Array.isArray(value.redemptions) ||
    typeof value.count !== "number" ||
    !Number.isInteger(value.count) ||
    value.count < 0
  ) {
    throw new Error("invalid global approvals");
  }
  return {
    rooms: value.rooms.map(parseGlobalApprovalRoom),
    redemptions: value.redemptions.map(parseGlobalApprovalRedemption),
    count: value.count,
  };
}

export function roomsFromGlobalApprovals(summary: GlobalApprovalsResponse): Room[] {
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

export async function getGlobalApprovals(): Promise<GlobalApprovalsResponse | null> {
  const response = await apiFetch("/api/v1/approvals", { cache: "no-store" });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error("Failed to load approvals");
  }
  return parseGlobalApprovalsResponse(await response.json());
}
