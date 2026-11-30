import { describe, expect, it } from "vitest";
import type { HomeSummaryResponse } from "../lib/api";
import {
  applicantIdentityFrom,
  approvalCenterItemFrom,
  homeSummaryWithoutDecisions,
  type RedemptionWithApplicantIdentity,
} from "./useApprovalCenter";

function redemption(overrides: Partial<RedemptionWithApplicantIdentity> = {}): RedemptionWithApplicantIdentity {
  return {
    id: "redemption-1",
    token: "invite-token",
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
    created_at: "2026-11-28T12:00:00Z",
    ...overrides,
  };
}

function homeSummary(): HomeSummaryResponse {
  const first = redemption({ id: "join-1" });
  const second = redemption({ id: "join-2" });
  return {
    rooms: [{
      id: "room-1",
      name: "产品讨论",
      description: "",
      created_by: "user-1",
      is_active: true,
      transport: "xmtp",
      xmtp_group_id: null,
      settings_version: 0,
      created_at: "2026-11-28T00:00:00Z",
    }],
    room_summaries: {
      "room-1": {
        room_id: "room-1",
        role: "owner",
        human_member_count: 1,
        seats: [],
        seat_count: 0,
        total_seat_count: 0,
        seat_status_counts: { pending: 0, added: 0, removed: 0 },
        paused_seat_count: 0,
        work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
        workStates: [],
        pending_redemption_count: 2,
        pending_redemptions: [
          {
            id: first.id,
            kind: first.kind,
            status: first.status,
            redeemer_user_id: first.redeemer_user_id,
            redeemer_address: first.redeemer_address,
            agent_user_id: first.agent_user_id,
            seat_id: first.seat_id,
            approved_scopes: first.approved_scopes,
            decided_by: first.decided_by,
            decided_at: first.decided_at,
            deny_reason: first.deny_reason,
            expires_at: first.expires_at,
            created_at: first.created_at,
            redeemer_display_name: null,
            redeemer_username: null,
          },
          {
            id: second.id,
            kind: second.kind,
            status: second.status,
            redeemer_user_id: second.redeemer_user_id,
            redeemer_address: second.redeemer_address,
            agent_user_id: second.agent_user_id,
            seat_id: second.seat_id,
            approved_scopes: second.approved_scopes,
            decided_by: second.decided_by,
            decided_at: second.decided_at,
            deny_reason: second.deny_reason,
            expires_at: second.expires_at,
            created_at: second.created_at,
            redeemer_display_name: null,
            redeemer_username: null,
          },
        ],
        activity_summary: { room_id: "room-1", items: [], count: 0 },
      },
    },
    work_state_summary: { working: 0, blocked: 0, needs_review: 0 },
  };
}

describe("applicantIdentityFrom", () => {
  it("prefers the real display name and keeps the username as a verification clue", () => {
    expect(applicantIdentityFrom(redemption({
      redeemer_display_name: "林小满",
      redeemer_username: "joiner_lin",
    }))).toEqual({ name: "林小满", username: "joiner_lin" });
  });

  it("falls back to username when display name is blank, then to nothing", () => {
    expect(applicantIdentityFrom(redemption({
      redeemer_display_name: "   ",
      redeemer_username: "joiner_asha",
    }))).toEqual({ name: "joiner_asha", username: "joiner_asha" });
    expect(applicantIdentityFrom(redemption())).toEqual({ name: null, username: null });
  });
});

describe("approvalCenterItemFrom", () => {
  it("uses the applicant's real identity for human approval rows", () => {
    const item = approvalCenterItemFrom(redemption({
      redeemer_display_name: "林小满",
      redeemer_username: "joiner_lin",
    }), "room-1");

    expect(item?.displayName).toBe("林小满");
    expect(item?.username).toBe("joiner_lin");
  });

  it("keeps the neutral human fallback only when both identity fields are absent", () => {
    const item = approvalCenterItemFrom(redemption(), "room-1");

    expect(item?.displayName).toBe("协作者");
    expect(item?.username).toBeNull();
  });

  it("does not let human identity fields change cloud assistant rows", () => {
    const item = approvalCenterItemFrom(redemption({
      kind: "agent",
      redeemer_user_id: null,
      redeemer_display_name: "不应使用",
      redeemer_username: "not_used",
    }), "room-1");

    expect(item?.displayName).toBe("智能助手");
    expect(item?.username).toBeNull();
  });
});

describe("homeSummaryWithoutDecisions", () => {
  it("removes only successful decisions and zeroes the visible count when the last one leaves", () => {
    const summary = homeSummary();
    const withoutFirst = homeSummaryWithoutDecisions(summary, [
      { roomId: "room-1", redemptionId: "join-1", approved: true },
    ]);

    expect(withoutFirst.room_summaries["room-1"].pending_redemptions.map((row) => row.id)).toEqual(["join-2"]);
    expect(withoutFirst.room_summaries["room-1"].pending_redemption_count).toBe(1);

    const withoutBoth = homeSummaryWithoutDecisions(summary, [
      { roomId: "room-1", redemptionId: "join-1", approved: true },
      { roomId: "room-1", redemptionId: "join-2", approved: false },
    ]);
    expect(withoutBoth.room_summaries["room-1"].pending_redemptions).toEqual([]);
    expect(withoutBoth.room_summaries["room-1"].pending_redemption_count).toBe(0);
  });

  it("returns the same summary object when a decision is not present", () => {
    const summary = homeSummary();
    expect(homeSummaryWithoutDecisions(summary, [
      { roomId: "room-1", redemptionId: "missing", approved: true },
    ])).toBe(summary);
  });
});
