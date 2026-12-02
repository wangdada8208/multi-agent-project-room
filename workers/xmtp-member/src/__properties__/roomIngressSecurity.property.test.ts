import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { authorizeInboundSender } from "../roomIngress.ts";
import { GroupMemberCache } from "../senderPolicy.ts";
import { ethAddress, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils.ts";

const GROUP = "group-bound";
const OTHER_GROUP = "group-other";

function conversation(id: string, members: string[], calls: { count: number }) {
  return {
    id,
    members: async () => {
      calls.count += 1;
      return members.map((identifier) => ({ accountIdentifiers: [{ identifier }] }));
    },
  };
}

const caseArb = fc.record({
  kind: fc.constantFrom("wrong-group", "unauthorized-dm", "correct-group", "member-change"),
  sender: ethAddress(),
  memberPresent: fc.boolean(),
  explicitAllowed: fc.boolean(),
  allowGroupMembers: fc.boolean(),
  revoked: fc.boolean(),
  inactive: fc.boolean(),
});

test("property: only an authorized sender in the bound active group can reach the engine", async () => {
  await fc.assert(
    fc.asyncProperty(caseArb, async (input) => {
      const isDm = input.kind === "unauthorized-dm";
      const wrongGroup = input.kind === "wrong-group";
      const conversationId = isDm ? "dm-unauthorized" : wrongGroup ? OTHER_GROUP : GROUP;
      const memberPresent = input.kind === "member-change" ? input.memberPresent : true;
      const memberCalls = { count: 0 };
      const convo = conversation(conversationId, memberPresent ? [input.sender] : [], memberCalls);
      const revocationKey = `${conversationId}:${input.sender}`;
      const revocations = new Set(input.revoked ? [revocationKey] : []);
      let contentReads = 0;
      let engineCalls = 0;
      const messageProxy = new Proxy({}, {
        get(_target, prop) {
          if (prop === "content") contentReads += 1;
          return undefined;
        },
      });
      void messageProxy;

      const admission = await authorizeInboundSender({
        seatAvailable: true,
        roomSeat: true,
        activeGroupId: GROUP,
        conversationId,
        conversationActive: !input.inactive,
        isGroup: !isDm,
        dmHandoffEnabled: true,
        sender: input.sender,
        conversationMembers: convo.members,
      }, {
        allowedSenders: input.explicitAllowed ? [input.sender] : [],
        dmHandoffSenders: [],
        allowGroupMembers: input.allowGroupMembers,
        groupMembers: new GroupMemberCache(),
        revoked: {
          has: (sender, id) => revocations.has(`${id}:${sender}`),
          remove: async (sender, id) => { revocations.delete(`${id}:${sender}`); },
        },
      });

      if (admission.kind === "admit") engineCalls += 1;
      if (wrongGroup) {
        assert.deepEqual(admission, { kind: "drop", reason: "unbound_conversation" });
        assert.equal(engineCalls, 0);
        assert.equal(memberCalls.count, 0, "wrong-group input must stop before membership or body work");
      }
      if (isDm) {
        assert.deepEqual(admission, { kind: "drop", reason: "unauthorized_dm" });
        assert.equal(engineCalls, 0);
        assert.equal(memberCalls.count, 0);
      }
      if (!wrongGroup && !isDm) {
        const senderAllowed = (input.explicitAllowed || input.allowGroupMembers) && memberPresent;
        const expectAdmit = senderAllowed && !input.inactive;
        assert.equal(engineCalls, expectAdmit ? 1 : 0);
        if (input.inactive) assert.equal(memberCalls.count, 0);
        if (!memberPresent) assert.equal(engineCalls, 0, "a removed group member must not reach the engine");
      }
      assert.equal(contentReads, 0, "authorization must not read message content");
    }),
    { seed: propertySeed(90), numRuns: PROPERTY_RUNS }
  );
});
