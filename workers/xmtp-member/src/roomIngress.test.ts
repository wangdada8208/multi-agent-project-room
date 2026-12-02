import assert from "node:assert/strict";
import test from "node:test";
import { admitConversation, authorizeInboundSender, ingressSkipLog } from "./roomIngress.ts";
import { GroupMemberCache } from "./senderPolicy.ts";

const A = "0x1111111111111111111111111111111111111111";
const B = "0x2222222222222222222222222222222222222222";

function group(id: string, members: string[]) {
  return {
    id,
    members: async () => members.map((identifier) => ({ accountIdentifiers: [{ identifier }] })),
  };
}

function deps(overrides: Record<string, unknown> = {}) {
  return {
    allowedSenders: [],
    dmHandoffSenders: [],
    allowGroupMembers: true,
    groupMembers: new GroupMemberCache(),
    revoked: { has: () => false, remove: async () => {} },
    ...overrides,
  };
}

test("bound room group is admitted only when id matches and the group is active", () => {
  const base = {
    seatAvailable: true,
    roomSeat: true,
    activeGroupId: "group-a",
    conversationId: "group-a",
    conversationActive: true,
    isGroup: true,
    dmHandoffEnabled: false,
  };
  assert.deepEqual(admitConversation(base), { kind: "admit", channel: "bound-group" });
  assert.deepEqual(admitConversation({ ...base, conversationId: "group-b" }), { kind: "drop", reason: "unbound_conversation" });
  assert.deepEqual(admitConversation({ ...base, conversationActive: false }), { kind: "drop", reason: "inactive_group" });
  assert.deepEqual(admitConversation({ ...base, activeGroupId: null }), { kind: "drop", reason: "no_bound_group" });
});

test("room-seat DM is closed by default and uses only the independent handoff switch", () => {
  const base = {
    seatAvailable: true,
    roomSeat: true,
    activeGroupId: "group-a",
    conversationId: "dm-1",
    conversationActive: true,
    isGroup: false,
    dmHandoffEnabled: false,
  };
  assert.deepEqual(admitConversation(base), { kind: "drop", reason: "dm_handoff_disabled" });
  assert.deepEqual(admitConversation({ ...base, dmHandoffEnabled: true }), { kind: "admit", channel: "dm-handoff" });
});

test("authorization rejects unauthorized DM before sender policy or content handling", async () => {
  const g = group("dm-1", [A]);
  let memberCalls = 0;
  const counting = { ...g, members: async () => { memberCalls += 1; return g.members(); } };
  const result = await authorizeInboundSender({
    seatAvailable: true,
    roomSeat: true,
    activeGroupId: "group-a",
    conversationId: "dm-1",
    conversationActive: true,
    isGroup: false,
    dmHandoffEnabled: true,
    sender: B,
    conversationMembers: counting.members,
  }, deps({ dmHandoffSenders: [A] }));
  assert.deepEqual(result, { kind: "drop", reason: "unauthorized_dm" });
  assert.equal(memberCalls, 0);
});

test("authorization admits a current member of the bound group and rejects wrong-group input before member lookup", async () => {
  const g = group("group-a", [A]);
  let memberCalls = 0;
  const members = async () => { memberCalls += 1; return g.members(); };
  const common = {
    seatAvailable: true,
    roomSeat: true,
    activeGroupId: "group-a",
    conversationActive: true,
    isGroup: true,
    dmHandoffEnabled: false,
    sender: A,
    conversationMembers: members,
  };
  assert.deepEqual(await authorizeInboundSender({ ...common, conversationId: "group-a" }, deps()), { kind: "admit", channel: "bound-group" });
  assert.equal(memberCalls, 1);
  assert.deepEqual(await authorizeInboundSender({ ...common, conversationId: "group-b" }, deps()), { kind: "drop", reason: "unbound_conversation" });
  assert.equal(memberCalls, 1, "wrong-group input must not query membership");
});

test("skip log is structured and contains no content or identifiers", () => {
  const line = ingressSkipLog("unbound_conversation", true);
  const parsed = JSON.parse(line);
  assert.equal(parsed.event, "room_ingress_skipped");
  assert.equal(parsed.reason, "unbound_conversation");
  assert.deepEqual(Object.keys(parsed).sort(), ["conversationKind", "event", "occurredAt", "reason"]);
  assert.equal(line.includes("正文"), false);
});
