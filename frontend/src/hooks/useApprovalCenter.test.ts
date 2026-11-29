import { describe, expect, it } from "vitest";
import {
  applicantIdentityFrom,
  approvalCenterItemFrom,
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
