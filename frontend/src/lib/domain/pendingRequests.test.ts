import { expect, it, vi } from "vitest";
import { pendingRequestsFrom } from "./pendingRequests";
import { collectGroupSyncAddresses } from "../seatGroupSync";
import type { RedemptionView } from "../localHelper";

const address = "0x" + "ab".repeat(20);
const approvedAddress = "0x" + "cd".repeat(20);
const pending: RedemptionView = {
  id: "pending", token: "sample", kind: "agent", status: "pending", redeemer_address: address,
  redeemer_user_id: null, agent_user_id: null, seat_id: null, approved_scopes: null, decided_by: null,
  decided_at: null, deny_reason: null, expires_at: null, created_at: null,
};

it("merges pending humans and agents, using real human applicant names when present", () => {
  const lookup = vi.fn((token) => token === "sample" ? "Muse" : null);
  const humanWithName: RedemptionView & { redeemer_display_name?: string | null; redeemer_username?: string | null } = {
    ...pending, id: "human", kind: "human", redeemer_display_name: "林小满", redeemer_username: "joiner_lin",
  };
  const humanWithUsername: RedemptionView & { redeemer_display_name?: string | null; redeemer_username?: string | null } = {
    ...pending, id: "human-username", kind: "human", redeemer_display_name: "  ", redeemer_username: "joiner_asha",
  };
  const requests = pendingRequestsFrom([
    pending,
    humanWithName,
    humanWithUsername,
    { ...pending, id: "human-fallback", kind: "human" },
    { ...pending, id: "unknown", token: "unknown" },
    { ...pending, id: "approved", status: "approved" },
    { ...pending, id: "denied", status: "denied" },
    { ...pending, id: "expired", status: "expired" },
  ], lookup);
  expect(requests.map(({ id, displayName }) => [id, displayName])).toEqual([
    ["pending", "Muse"], ["human", "林小满"], ["human-username", "joiner_asha"], ["human-fallback", "协作者"], ["unknown", "云端助手"],
  ]);
  expect(lookup.mock.calls).toEqual([["sample"], ["unknown"]]);
  expect(requests.map((row) => row.displayName).join(" ")).not.toMatch(/Agent|0x/);
});

it("blocks unapproved addresses even when duplicated in legacy invite or permissions data", () => {
  expect(collectGroupSyncAddresses({
    invites: [{ redeemed_by_address: address }],
    members: [{ xmtp_address: address.toUpperCase().replace("0X", "0x") }],
    redemptions: [pending, { ...pending, kind: "human", status: "approved", redeemer_address: approvedAddress }],
  })).toEqual([approvedAddress]);
});

it("does not resurrect a removed cloud seat from its historical approval", () => {
  expect(collectGroupSyncAddresses({
    invites: [{ redeemed_by_address: address }],
    members: [{ xmtp_address: address, user_type: "agent" }],
    redemptions: [{ ...pending, status: "consumed" }],
  })).toEqual([]);
});
