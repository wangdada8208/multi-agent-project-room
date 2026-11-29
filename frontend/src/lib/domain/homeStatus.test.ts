import { describe, expect, it } from "vitest";
import type { HubActivityFeed } from "../activityApi";
import type { HubSeatView } from "../localHelper";
import type { Room } from "../../types/chat";
import { summarizeHomeStatus } from "./homeStatus";

const nowMs = Date.parse("2026-12-01T12:00:00Z");
const room = (id: string, createdAt = "2026-11-30T12:00:00Z"): Room => ({
  id,
  name: id,
  description: "",
  created_at: createdAt,
});

const seat = (overrides: Partial<HubSeatView>): HubSeatView => ({
  seat_id: "seat-1",
  room_id: "room-1",
  agent_user_id: "agent-1",
  agent_display_name: "Codex",
  owner_user_id: "owner-1",
  kind: "codex",
  trust_tier: "local-cli",
  xmtp_address: "address",
  group_status: "added",
  source: "helper",
  paused_at: null,
  ...overrides,
});

const feed = (items: HubActivityFeed["items"]): HubActivityFeed => ({
  room_id: "room-1",
  items,
  checkpoints: [],
  count: items.length,
});

const activity = (id: string, status: string, createdAt = "2026-12-01T11:00:00Z") => ({
  id,
  source: "activity",
  actor_kind: "agent",
  actor_id: "agent-1",
  kind: "action_finished",
  status,
  created_at: createdAt,
});

describe("summarizeHomeStatus", () => {
  it("returns an empty summary for a new owner with zero rooms", () => {
    const summary = summarizeHomeStatus({
      rooms: [],
      seatsByRoom: new Map(),
      activityByRoom: new Map(),
      pendingApprovals: 0,
      nowMs,
    });

    expect(summary.totalRooms).toBe(0);
    expect(summary.waitingCount).toBe(0);
    expect(summary.assistantCount).toBe(0);
    expect(summary.activeRooms).toBe(0);
  });

  it("aggregates approvals, paused assistants, issue metadata and live seats across rooms", () => {
    const rooms = [room("room-1"), room("room-2")];
    const summary = summarizeHomeStatus({
      rooms,
      seatsByRoom: new Map([
        ["room-1", [
          seat({ seat_id: "active", group_status: "added" }),
          seat({ seat_id: "pending", group_status: "pending" }),
          seat({ seat_id: "paused", paused_at: "2026-12-01T10:00:00Z" }),
          seat({ seat_id: "removed", group_status: "removed" }),
        ]],
        ["room-2", [seat({ seat_id: "other-active", room_id: "room-2", group_status: "added" })]],
      ]),
      activityByRoom: new Map([
        ["room-1", feed([activity("issue-1", "failed")])],
        ["room-2", feed([activity("ok-1", "ok")])],
      ]),
      pendingApprovals: 2,
      nowMs,
    });

    expect(summary.activeRooms).toBe(2);
    expect(summary.assistantCount).toBe(4);
    expect(summary.activeAssistantCount).toBe(2);
    expect(summary.pendingAssistantCount).toBe(1);
    expect(summary.pausedAssistantCount).toBe(1);
    expect(summary.issueEventCount).toBe(1);
    expect(summary.waitingCount).toBe(4);
    expect(summary.waitingDetail).toBe("2 条审批 · 1 位暂停 · 1 条异常");
    expect(summary.firstAttentionRoomId).toBe("room-1");
  });

  it("folds live blocked and review states into waiting work and shows working assistants plainly", () => {
    const summary = summarizeHomeStatus({
      rooms: [room("room-1")],
      seatsByRoom: new Map([["room-1", [seat({})]]]),
      activityByRoom: new Map([["room-1", feed([activity("ok-1", "ok")])]]),
      pendingApprovals: 1,
      workStateSummary: { working: 2, blocked: 1, needsReview: 2 },
      nowMs,
    });

    expect(summary.waitingCount).toBe(4);
    expect(summary.waitingDetail).toBe("1 条审批 · 1 位卡住 · 2 项待验收");
    expect(summary.assistantsDetail).toContain("2 位正在干活");
    expect(summary.workingAssistantCount).toBe(2);
    expect(summary.blockedAssistantCount).toBe(1);
    expect(summary.needsReviewCount).toBe(2);
  });

  it("does not count quiet old rooms as active", () => {
    const summary = summarizeHomeStatus({
      rooms: [room("room-1", "2026-11-01T12:00:00Z")],
      seatsByRoom: new Map([["room-1", []]]),
      activityByRoom: new Map([["room-1", feed([])]]),
      pendingApprovals: 0,
      nowMs,
    });

    expect(summary.activeRooms).toBe(0);
    expect(summary.activeRoomsDetail).toBe("最近 24 小时较安静");
    expect(summary.waitingDetail).toBe("现在没有等你处理的事");
    expect(summary.assistantsDetail).toBe("还没有助手接入");
  });
});
