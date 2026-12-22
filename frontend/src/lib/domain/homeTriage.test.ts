import { describe, expect, it } from "vitest";
import type { HomeRoomSummary, HomeSummaryResponse, HomeSummaryRoom } from "../api";
import type { SeatView } from "../../hubContracts.generated";
import { assistantFocusHref, buildHomeRoomPulseItems, buildRecentCompletionItems, buildRecentRoomActivityItems, buildWorkingAssistantItems, reviewFocusHref } from "./homeTriage";

function room(id: string): HomeSummaryRoom {
  return {
    id,
    name: `房间 ${id}`,
    description: null,
    created_by: "owner-1",
    is_active: true,
    transport: "xmtp",
    xmtp_group_id: null,
    settings_version: 0,
    created_at: null,
  };
}

function seat(seatId: string, roomId: string, agentUserId = `agent-${seatId}`): SeatView {
  return {
    seat_id: seatId,
    room_id: roomId,
    agent_user_id: agentUserId,
    agent_display_name: `助手 ${seatId}`,
    owner_user_id: "owner-1",
    kind: "cloud-agent",
    trust_tier: "cloud-api",
    xmtp_address: `address-${seatId}`,
    group_status: "added",
    source: "helper",
    paused_at: null,
  };
}

function summary(roomId: string, roomSummary: HomeRoomSummary): HomeSummaryResponse {
  return {
    rooms: [room(roomId)],
    room_summaries: { [roomId]: roomSummary },
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

function roomSummary(roomId: string, overrides: Partial<HomeRoomSummary>): HomeRoomSummary {
  return {
    room_id: roomId,
    role: "owner",
    human_member_count: 1,
    seats: [],
    seat_count: 0,
    total_seat_count: 0,
    seat_status_counts: { pending: 0, added: 0, removed: 0 },
    paused_seat_count: 0,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
    pending_redemption_count: 0,
    pending_redemptions: [],
    activity_summary: { room_id: roomId, items: [], count: 0 },
    ...overrides,
  };
}

describe("home triage pulse", () => {
  it("builds working assistant rows with direct focus links", () => {
    const result = buildWorkingAssistantItems(summary("room 1", roomSummary("room 1", {
      seats: [seat("seat 1", "room 1")],
      workStates: [
        { seatId: "seat 1", workState: "working", updatedAt: "2026-12-08T10:00:00Z" },
        { seatId: "seat 2", workState: "blocked", updatedAt: "2026-12-08T11:00:00Z" },
      ],
    })));

    expect(result).toHaveLength(1);
    expect(result[0]).toMatchObject({ name: "助手 seat 1", seatId: "seat 1" });
    expect(result[0].href).toBe("/rooms/room%201?focus=assistant&seat=seat%201");
    expect(assistantFocusHref("room 1", "seat 1")).toBe(result[0].href);
    expect(reviewFocusHref("room 1")).toBe("/rooms/room%201?focus=review");
  });

  it("keeps only successful completion metadata, newest first, without room content", () => {
    const result = buildRecentCompletionItems(summary("room-1", roomSummary("room-1", {
      seats: [seat("seat-1", "room-1", "agent-1")],
      activity_summary: {
        room_id: "room-1",
        count: 4,
        items: [
          { id: "old", source: "activity", actor_kind: "agent", actor_id: "agent-1", kind: "action_finished", status: "ok", created_at: "2026-12-08T09:00:00Z" },
          { id: "failed", source: "activity", actor_kind: "agent", actor_id: "agent-1", kind: "action_finished", status: "failed", created_at: "2026-12-08T11:00:00Z" },
          { id: "new", source: "task_event", actor_kind: "agent", actor_id: "agent-1", kind: "task_completed", status: "completed", title: "整理好的方案", created_at: "2026-12-08T10:00:00Z" },
        ],
      },
    })));

    expect(result.map((row) => row.id)).toEqual(["done:new", "done:old"]);
    expect(result[0]).toMatchObject({ actorName: "助手 seat-1", text: "整理好的方案" });
    expect(result[0].href).toBe("/rooms/room-1?panel=activity");
  });
  it("keeps one latest plain-language activity row per room for the multi-room pulse", () => {
    const result = buildRecentRoomActivityItems(summary("room 1", roomSummary("room 1", {
      seats: [seat("seat 1", "room 1", "agent-1")],
      activity_summary: {
        room_id: "room 1",
        count: 2,
        items: [
          { id: "older", source: "activity", actor_kind: "agent", actor_id: "agent-1", kind: "action_finished", status: "ok", created_at: "2026-12-08T09:00:00Z" },
          { id: "newer", source: "task_event", actor_kind: "agent", actor_id: "agent-1", kind: "task_completed", status: "completed", title: "整理好的方案", created_at: "2026-12-08T10:00:00Z" },
        ],
      },
    })));

    expect(result).toHaveLength(1);
    expect(result[0]).toMatchObject({
      id: "activity:newer",
      roomName: "房间 room 1",
      actorName: "助手 seat 1",
      text: "整理好的方案",
      href: "/rooms/room%201?panel=activity",
    });
  });

  it("merges uncovered completion metadata into room dynamics without duplicating the same event", () => {
    const result = buildHomeRoomPulseItems(summary("room-1", roomSummary("room-1", {
      seats: [seat("seat-1", "room-1", "agent-1")],
      activity_summary: {
        room_id: "room-1",
        count: 2,
        items: [
          { id: "same", source: "task_event", actor_kind: "agent", actor_id: "agent-1", kind: "task_completed", status: "completed", title: "整理好的方案", created_at: "2026-12-08T10:00:00Z" },
          { id: "older-done", source: "task_event", actor_kind: "agent", actor_id: "agent-1", kind: "task_completed", status: "completed", title: "早一点的方案", created_at: "2026-12-08T09:00:00Z" },
        ],
      },
    })));

    expect(result.map((row) => row.id)).toEqual(["activity:same", "done:older-done"]);
    expect(result.map((row) => row.text)).toEqual(["整理好的方案", "早一点的方案"]);
  });

});
