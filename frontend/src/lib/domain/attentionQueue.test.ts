import { describe, expect, it } from "vitest";
import type { HomePendingRedemption, HomeRoomSummary, HomeSummaryResponse, HomeSummaryRoom } from "../api";
import type { SeatView } from "../../hubContracts.generated";
import {
  approvalAttentionItem,
  ATTENTION_SNOOZE_MS,
  buildWorkspaceAttention,
  createAttentionSnooze,
  parseAttentionSnoozeRecords,
  removeApprovalFromHomeSummary,
  restoreApprovalToHomeSummary,
  roomAttentionRank,
  serializeAttentionSnoozeRecords,
  splitAttentionItems,
} from "./attentionQueue";

function room(id: string, name = `房间 ${id}`): HomeSummaryRoom {
  return {
    id,
    name,
    description: null,
    created_by: "owner-1",
    is_active: true,
    transport: "xmtp",
    xmtp_group_id: `group-${id}`,
    settings_version: 0,
    created_at: "2026-11-30T10:00:00Z",
  };
}

function seat(seatId: string, roomId: string, displayName = "Muse"): SeatView {
  return {
    seat_id: seatId,
    room_id: roomId,
    agent_user_id: `agent-${seatId}`,
    agent_display_name: displayName,
    owner_user_id: "owner-1",
    kind: "cloud-agent",
    trust_tier: "cloud-api",
    xmtp_address: `address-${seatId}`,
    group_status: "added",
    source: "helper",
    paused_at: null,
  };
}

function redemption(id: string, overrides: Partial<HomePendingRedemption> = {}): HomePendingRedemption {
  return {
    id,
    kind: "human",
    status: "pending",
    redeemer_user_id: "user-2",
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-11-30T11:00:00Z",
    redeemer_display_name: "林小满",
    redeemer_username: "lin",
    ...overrides,
  };
}

function roomSummary(roomId: string, overrides: Partial<HomeRoomSummary> = {}): HomeRoomSummary {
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

function summary(configure: Record<string, Partial<HomeRoomSummary>>): HomeSummaryResponse {
  const rooms = Object.keys(configure).map((roomId) => room(roomId));
  const roomSummaries: Record<string, HomeRoomSummary> = {};
  for (const row of rooms) {
    roomSummaries[row.id] = roomSummary(row.id, configure[row.id]);
  }
  return {
    rooms,
    room_summaries: roomSummaries,
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

describe("buildWorkspaceAttention", () => {
  it("builds approval, blocked and review items in triage order without adding working seats", () => {
    const attention = buildWorkspaceAttention(summary({
      approvals: {
        pending_redemption_count: 1,
        pending_redemptions: [redemption("join-1")],
      },
      blocked: {
        seats: [seat("seat-blocked", "blocked", "Muse")],
        workStates: [
          { seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-30T11:20:00Z" },
          { seatId: "seat-working", workState: "working", updatedAt: "2026-11-30T11:30:00Z" },
        ],
      },
      review: {
        seats: [seat("seat-review", "review", "Codex")],
        workStates: [{ seatId: "seat-review", workState: "needs_review", updatedAt: "2026-11-30T11:10:00Z" }],
      },
    }));

    expect(attention.items.map((item) => item.kind)).toEqual(["approval", "blocked", "needsReview"]);
    expect(attention.items.map((item) => item.primaryLabel)).toEqual(["去拍板", "看看", "去验收"]);
    expect(attention.items[0].title).toBe("林小满想进入「房间 approvals」");
    expect(attention.items[1].title).toBe("「房间 blocked」里的Muse卡住了");
    expect(attention.items[2].title).toBe("「房间 review」里有 1 项等你验收");
    expect(attention.items.some((item) => item.title.includes("正在干活"))).toBe(false);
    expect(attention.byRoomId.get("blocked")).toMatchObject({ kind: "blocked", label: "卡住了", count: 1 });
    expect(attention.byRoomId.get("review")).toMatchObject({ kind: "review", label: "待验收", count: 1 });
  });

  it("keeps working as a quiet room pill while idle rooms stay clean", () => {
    const attention = buildWorkspaceAttention(summary({
      working: {
        workStates: [{ seatId: "seat-1", workState: "working", updatedAt: "2026-11-30T11:00:00Z" }],
      },
      idle: {
        workStates: [{ seatId: "seat-2", workState: "idle", updatedAt: null }],
      },
    }));

    expect(attention.items).toEqual([]);
    expect(attention.byRoomId.get("working")).toMatchObject({ kind: "working", label: "正在干活", count: 1 });
    expect(attention.byRoomId.get("idle")).toMatchObject({ kind: "idle", label: null, count: 0 });
  });

  it("merges several approvals into one decide pill but keeps separate queue entries", () => {
    const attention = buildWorkspaceAttention(summary({
      roomA: {
        pending_redemption_count: 2,
        pending_redemptions: [
          redemption("join-1", { created_at: "2026-11-30T11:00:00Z" }),
          redemption("join-2", { kind: "agent", redeemer_display_name: null, redeemer_username: null }),
        ],
      },
    }));

    expect(attention.items).toHaveLength(2);
    expect(attention.items.map((item) => item.id)).toEqual(["approval:join-1", "approval:join-2"]);
    expect(attention.items[1].title).toBe("云端助手想接入「房间 roomA」");
    expect(attention.byRoomId.get("roomA")).toMatchObject({ kind: "decide", label: "等你拍板", count: 2 });
  });

  it("never derives approvals or work attention for viewers even if a stale payload contains rows", () => {
    const attention = buildWorkspaceAttention(summary({
      watched: {
        role: "viewer",
        pending_redemption_count: 1,
        pending_redemptions: [redemption("join-viewer")],
        workStates: [{ seatId: "seat-1", workState: "blocked", updatedAt: "2026-11-30T11:00:00Z" }],
      },
    }));

    expect(attention.items).toEqual([]);
    expect(attention.byRoomId.get("watched")).toMatchObject({ kind: "idle", label: null, count: 0 });
  });

  it("lets members use work states but not owner-only approvals", () => {
    const attention = buildWorkspaceAttention(summary({
      shared: {
        role: "member",
        pending_redemption_count: 1,
        pending_redemptions: [redemption("join-member")],
        seats: [seat("seat-1", "shared", "Muse")],
        workStates: [{ seatId: "seat-1", workState: "needs_review", updatedAt: "2026-11-30T11:00:00Z" }],
      },
    }));

    expect(attention.items.map((item) => item.kind)).toEqual(["needsReview"]);
    expect(attention.byRoomId.get("shared")).toMatchObject({ kind: "review", label: "待验收", count: 1 });
  });

  it("gives decision the highest room status and ranks blocked before review", () => {
    const attention = buildWorkspaceAttention(summary({
      mixed: {
        pending_redemptions: [redemption("join-1")],
        workStates: [
          { seatId: "seat-1", workState: "blocked", updatedAt: null },
          { seatId: "seat-2", workState: "needs_review", updatedAt: null },
        ],
      },
    }));

    expect(attention.byRoomId.get("mixed")?.kind).toBe("decide");
    expect(roomAttentionRank("decide")).toBeLessThan(roomAttentionRank("blocked"));
    expect(roomAttentionRank("blocked")).toBeLessThan(roomAttentionRank("review"));
    expect(roomAttentionRank("review")).toBeLessThan(roomAttentionRank("working"));
    expect(roomAttentionRank("working")).toBeLessThan(roomAttentionRank("idle"));
  });
});

describe("approvalAttentionItem", () => {
  it("falls back to a plain applicant label and uses the members panel destination", () => {
    const item = approvalAttentionItem({
      redemption: { id: "join 1", kind: "human", created_at: null },
      roomId: "room 1",
      roomName: "产品发布",
      applicantName: " ",
    });

    expect(item.title).toBe("协作者想进入「产品发布」");
    expect(item.href).toBe("/rooms/room%201?panel=members&focus=approval&redemption=join+1");
    expect(item.primaryLabel).toBe("去拍板");
  });
});


describe("attention triage local state", () => {
  it("snoozes only non-approval items for thirty minutes without storing room titles", () => {
    const attention = buildWorkspaceAttention(summary({
      roomA: {
        pending_redemptions: [redemption("join-1")],
        workStates: [{ seatId: "seat-1", workState: "blocked", updatedAt: "2026-11-30T11:00:00Z" }],
      },
    }));
    const approval = attention.items.find((item) => item.kind === "approval");
    const blocked = attention.items.find((item) => item.kind === "blocked");
    if (!approval || !blocked) throw new Error("missing fixture items");

    expect(createAttentionSnooze(approval, 1000)).toBeNull();
    const record = createAttentionSnooze(blocked, 1000);
    expect(record).toMatchObject({ itemId: blocked.id, roomId: blocked.roomId, snoozedAtMs: 1000 });
    expect(record?.restoreAtMs).toBe(1000 + ATTENTION_SNOOZE_MS);
    expect(serializeAttentionSnoozeRecords(record ? { [record.itemId]: record } : {})).not.toContain(blocked.roomName);
  });

  it("round-trips valid snooze metadata, drops expired or malformed rows, and partitions the queue", () => {
    const attention = buildWorkspaceAttention(summary({
      roomA: { workStates: [{ seatId: "seat-1", workState: "blocked", updatedAt: null }] },
    }));
    const blocked = attention.items[0];
    const record = createAttentionSnooze(blocked, 10_000);
    if (!record) throw new Error("missing snooze record");
    const serialized = serializeAttentionSnoozeRecords({ [record.itemId]: record });
    const parsed = parseAttentionSnoozeRecords(JSON.parse(serialized), 20_000);
    const split = splitAttentionItems(attention.items, parsed, 20_000);

    expect(split.activeItems).toEqual([]);
    expect(split.snoozedItems.map((item) => item.id)).toEqual([blocked.id]);
    expect(splitAttentionItems(attention.items, parsed, record.restoreAtMs).activeItems).toHaveLength(1);
    expect(parseAttentionSnoozeRecords({ v: 1, items: [{ itemId: "x", roomId: "r", snoozedAtMs: "bad", restoreAtMs: 9 }] }, 1)).toEqual({});
  });

  it("removes one optimistic approval and its count without touching other pending rows", () => {
    const payload = summary({
      roomA: {
        pending_redemption_count: 2,
        pending_redemptions: [redemption("join-1"), redemption("join-2")],
      },
    });
    const next = removeApprovalFromHomeSummary(payload, "roomA", "join-1");

    expect(next.room_summaries.roomA.pending_redemptions.map((row) => row.id)).toEqual(["join-2"]);
    expect(next.room_summaries.roomA.pending_redemption_count).toBe(1);
    expect(payload.room_summaries.roomA.pending_redemptions).toHaveLength(2);
    expect(removeApprovalFromHomeSummary(payload, "roomA", "missing")).toBe(payload);
  });

  it("restores only the failed approval so another optimistic decision is not revived", () => {
    const payload = summary({
      roomA: {
        pending_redemption_count: 2,
        pending_redemptions: [redemption("join-1"), redemption("join-2")],
      },
    });
    const failedRedemption = payload.room_summaries.roomA.pending_redemptions[0];
    const withoutFirst = removeApprovalFromHomeSummary(payload, "roomA", "join-1");
    const withoutBoth = removeApprovalFromHomeSummary(withoutFirst, "roomA", "join-2");
    const restored = restoreApprovalToHomeSummary(withoutBoth, "roomA", failedRedemption);

    expect(restored.room_summaries.roomA.pending_redemptions.map((row) => row.id)).toEqual(["join-1"]);
    expect(restored.room_summaries.roomA.pending_redemption_count).toBe(1);
    expect(restored.room_summaries.roomA.pending_redemptions.some((row) => row.id === "join-2")).toBe(false);
    expect(restoreApprovalToHomeSummary(restored, "roomA", failedRedemption)).toBe(restored);
  });
});
