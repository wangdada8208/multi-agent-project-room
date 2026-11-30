import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { ConsentQueue, type ConsentStatus } from "../consentQueue.ts";
import type { Policy } from "../policy.ts";
import { applyMemberRevoked, RevocationDedup, RevocationStore } from "../revocations.ts";
import { PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

const REQUESTERS = [
  "0x1111111111111111111111111111111111111111",
  "0x2222222222222222222222222222222222222222",
] as const;
const CONVERSATIONS = ["conv-active", "dm-1"] as const;
const STATUSES: ConsentStatus[] = [
  "pending", "approved", "executing", "awaiting_receipt", "completed", "denied", "expired", "uncertain",
];
const TRANSITIONS: Record<ConsentStatus, readonly ConsentStatus[]> = {
  pending: ["approved", "denied", "expired"],
  approved: ["executing", "awaiting_receipt", "completed", "pending", "denied", "expired", "uncertain"],
  executing: ["awaiting_receipt", "completed", "uncertain"],
  awaiting_receipt: ["awaiting_receipt", "completed", "uncertain"],
  completed: [],
  denied: [],
  expired: [],
  uncertain: [],
};

type ConsentOp =
  | { type: "add" }
  | { type: "claim"; item: number; status: "approved" | "denied" | "expired" }
  | { type: "transition"; item: number; to: ConsentStatus }
  | { type: "release"; item: number }
  | { type: "revoke"; requester: number; conversation: number }
  | { type: "recover" };

const consentOpArb: fc.Arbitrary<ConsentOp> = fc.oneof(
  fc.record({ type: fc.constant("add" as const) }),
  fc.record({ type: fc.constant("add" as const) }),
  fc.record({
    type: fc.constant("claim" as const),
    item: fc.integer({ min: 0, max: 7 }),
    status: fc.constantFrom("approved" as const, "denied" as const, "expired" as const),
  }),
  fc.record({
    type: fc.constant("transition" as const),
    item: fc.integer({ min: 0, max: 7 }),
    to: fc.constantFrom(...STATUSES),
  }),
  fc.record({ type: fc.constant("release" as const), item: fc.integer({ min: 0, max: 7 }) }),
  fc.record({
    type: fc.constant("revoke" as const),
    requester: fc.integer({ min: 0, max: REQUESTERS.length - 1 }),
    conversation: fc.integer({ min: 0, max: CONVERSATIONS.length - 1 }),
  }),
  fc.record({ type: fc.constant("recover" as const) })
);

function consentItem(id: string, requester: string, conversationId: string, kind: "data" | "action") {
  return {
    request_id: id,
    requester,
    conversation_id: conversationId,
    scope: kind === "action" ? "gmail.send" : "calendar.free_busy",
    purpose: "property test",
    constraints: { date_from: "2026-11-01", date_to: "2026-11-02" },
    created_at: "2026-11-01T00:00:00.000Z",
    kind,
  };
}

test("property: randomized approve/deny/revoke sequences never let unapproved or revoked work execute", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(consentOpArb, { minLength: 8, maxLength: 26 }), async (operations) => {
      await withTmp("mapr-pbt-consent-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        const model = new Map<string, { status: ConsentStatus; requester: string; conversationId: string }>();
        let nextItem = 0;

        const compare = async (): Promise<void> => {
          assert.equal(queue.list().length, model.size);
          for (const [id, expected] of model.entries()) {
            assert.equal(queue.get(id)?.status, expected.status, `${id} status`);
          }
        };

        for (const operation of operations) {
          if (operation.type === "add") {
            const id = `req-${nextItem}`;
            const requester = REQUESTERS[nextItem % REQUESTERS.length];
            const conversationId = CONVERSATIONS[nextItem % CONVERSATIONS.length];
            const kind = nextItem % 2 === 0 ? "action" : "data";
            nextItem += 1;
            assert.equal(await queue.add(consentItem(id, requester, conversationId, kind)), "added");
            model.set(id, { status: "pending", requester, conversationId });
          } else if (operation.type === "claim" || operation.type === "transition" || operation.type === "release") {
            const ids = [...model.keys()];
            if (ids.length === 0) continue;
            const id = ids[operation.item % ids.length];
            const current = model.get(id)!;
            if (operation.type === "release") {
              await queue.releaseApproval(id);
              if (current.status === "approved") current.status = "pending";
            } else {
              const to = operation.type === "claim" ? operation.status : operation.to;
              const legal = TRANSITIONS[current.status].includes(to);
              const changed = operation.type === "claim"
                ? await queue.claim(id, to as "approved" | "denied" | "expired")
                : await queue.transition(id, to);
              assert.equal(changed !== null, legal, `${id}: ${current.status} -> ${to}`);
              if (legal) current.status = to;
            }
          } else if (operation.type === "revoke") {
            const requester = REQUESTERS[operation.requester];
            const conversationId = CONVERSATIONS[operation.conversation];
            const denied = await queue.denyAllPendingForRequester(requester, conversationId, new Date("2026-11-01T01:00:00.000Z"));
            const expectedDenied = [...model.entries()]
              .filter(([, item]) => item.requester === requester && item.conversationId === conversationId
                && (item.status === "pending" || item.status === "approved"))
              .map(([id]) => id);
            assert.deepEqual([...denied].sort(), [...expectedDenied].sort());
            for (const id of expectedDenied) model.get(id)!.status = "denied";
          } else {
            const recovered = await queue.recoverAfterLoad();
            const executing = [...model.entries()].filter(([, item]) => item.status === "executing").map(([id]) => id);
            assert.deepEqual(recovered.map((item) => item.request_id).sort(), [...executing].sort());
            for (const id of executing) model.get(id)!.status = "uncertain";
          }
          await compare();
        }

        for (const [id, expected] of [...model.entries()]) {
          const before = queue.get(id)!;
          const attempt = await queue.transition(id, "executing");
          if (before.status === "approved") {
            assert.notEqual(attempt, null, `${id} was approved and may execute exactly from approved`);
            assert.equal(queue.get(id)?.status, "executing");
          } else {
            assert.equal(attempt, null, `${id} in ${before.status} must never execute`);
            assert.equal(queue.get(id)?.status, before.status);
          }
          assert.equal(expected.status, before.status);
        }

        await queue.recoverAfterLoad();
        for (const id of model.keys()) {
          assert.equal(await queue.transition(id, "executing"), null, "post-crash uncertain/terminal work never re-executes");
        }
      });
    }),
    { seed: propertySeed(12), numRuns: 25 }
  );
});

type RevocationOp = {
  target: number;
  context: "activeGroup" | "otherGroup" | "activeDm";
  present: boolean;
};

const revocationOpArb: fc.Arbitrary<RevocationOp> = fc.record({
  target: fc.integer({ min: 0, max: 1 }),
  context: fc.constantFrom("activeGroup" as const, "otherGroup" as const, "activeDm" as const),
  present: fc.boolean(),
});

test("property: revocation is conversation-scoped, verified, and fail-closed", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(revocationOpArb, { minLength: 1, maxLength: 12 }), async (operations) => {
      await withTmp("mapr-pbt-revocation-", async (dir) => {
        const activeGroupId = "conv-active";
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        const revoked = new RevocationStore(path.join(dir, "revoked.json"));
        const policy: Policy = {
          allow: Object.fromEntries(REQUESTERS.map((requester) => [requester, ["calendar.free_busy"]])),
          max_range_days: 14,
        };
        for (const requester of REQUESTERS) {
          await queue.add(consentItem(`active-${requester}`, requester, activeGroupId, "action"));
          await queue.add(consentItem(`dm-${requester}`, requester, "dm-1", "action"));
        }

        for (const [index, operation] of operations.entries()) {
          const target = REQUESTERS[operation.target];
          const conversationId = operation.context === "otherGroup" ? "other-group" : activeGroupId;
          const wasRevoked = revoked.has(target, activeGroupId);
          const result = await applyMemberRevoked(
            {
              address: target,
              conversationId,
              sender: REQUESTERS[1 - operation.target],
              requestId: `broadcast-${index}`,
            },
            {
              activeGroupId: () => activeGroupId,
              getConversation: async (id) => ({
                isGroup: () => operation.context !== "activeDm",
                conversation: {
                  id,
                  sync: async () => {},
                  members: async () => [
                    {
                      accountIdentifiers: [
                        { identifier: operation.present ? target : "0x3333333333333333333333333333333333333333" },
                      ],
                    },
                  ],
                },
              }),
              syncAll: async () => {},
              policy,
              allowedSenders: [...REQUESTERS],
              revoked,
              dedup: new RevocationDedup({ verifyIntervalMs: 0, globalVerifyIntervalMs: 0 }),
              queue,
              now: () => new Date("2026-11-01T02:00:00.000Z"),
            }
          );

          const activeConsentId = `active-${target}`;
          const dmConsentId = `dm-${target}`;
          if (operation.context === "otherGroup") {
            assert.equal(result.outcome, "ignored_context");
            assert.equal(revoked.has(target, activeGroupId), wasRevoked);
          } else if (operation.context === "activeDm") {
            assert.equal(result.outcome, wasRevoked ? "already_revoked" : "ignored_context");
            assert.equal(revoked.has(target, activeGroupId), wasRevoked);
          } else if (wasRevoked) {
            assert.equal(result.outcome, "already_revoked");
          } else if (operation.present) {
            assert.equal(result.outcome, "unconfirmed");
            assert.equal(result.subjectPresent, true);
            assert.equal(revoked.has(target, activeGroupId), false);
            assert.equal(queue.get(activeConsentId)?.status, "pending");
          } else {
            assert.equal(result.outcome, "applied");
            assert.equal(revoked.has(target, activeGroupId), true);
            assert.equal(queue.get(activeConsentId)?.status, "denied");
            assert.equal(await queue.transition(activeConsentId, "executing"), null);
          }
          assert.equal(queue.get(dmConsentId)?.status, "pending", "DM consent must survive group revocation");
        }
      });
    }),
    { seed: propertySeed(13), numRuns: PROPERTY_RUNS }
  );
});
