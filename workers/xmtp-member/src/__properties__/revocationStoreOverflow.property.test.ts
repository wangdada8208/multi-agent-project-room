import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { RevocationStore } from "../revocations.ts";
import { PROPERTY_RUNS, propertySeed, withTmp } from "./propertyTestUtils.ts";

type RevocationOp =
  | { type: "add-random"; slot: number }
  | { type: "add-fresh" }
  | { type: "remove"; slot: number }
  | { type: "reload" };

const revocationOpArb: fc.Arbitrary<RevocationOp> = fc.oneof(
  fc.record({ type: fc.constant("add-random" as const), slot: fc.integer({ min: 0, max: 47 }) }),
  fc.record({ type: fc.constant("add-random" as const), slot: fc.integer({ min: 0, max: 47 }) }),
  fc.record({ type: fc.constant("add-fresh" as const) }),
  fc.record({ type: fc.constant("add-fresh" as const) }),
  fc.record({ type: fc.constant("remove" as const), slot: fc.integer({ min: 0, max: 127 }) }),
  fc.record({ type: fc.constant("reload" as const) }),
);

const revocationCaseArb = fc.record({
  maxEntries: fc.integer({ min: 2, max: 5 }),
  conversationOffset: fc.integer({ min: 0, max: 79 }),
  operations: fc.array(revocationOpArb, { minLength: 12, maxLength: 28 }),
});

const SENDER = "0x3333333333333333333333333333333333333333";

type Key = {
  address: string;
  conversationId: string;
  modelKey: string;
};

function address(index: number): string {
  return `0x${(index + 1).toString(16).padStart(40, "0")}`;
}

function keyFor(addressIndex: number, conversationIndex: number): Key {
  const key = {
    address: address(addressIndex),
    conversationId: `conv-${conversationIndex}`,
  };
  return { ...key, modelKey: `${key.conversationId}:${key.address}` };
}

function randomKey(slot: number, conversationOffset: number): Key {
  return keyFor(100 + slot, (slot * 7 + conversationOffset) % 80);
}

function freshKey(freshIndex: number, conversationOffset: number): Key {
  return keyFor(1_000 + freshIndex, (freshIndex + conversationOffset) % 80);
}

function splitModelKey(modelKey: string): { address: string; conversationId: string } {
  const separator = modelKey.indexOf(":");
  assert.notEqual(separator, -1);
  return {
    conversationId: modelKey.slice(0, separator),
    address: modelKey.slice(separator + 1),
  };
}

test("property: randomized revocation churn never reopens an unremoved revocation after overflow", async () => {
  await fc.assert(
    fc.asyncProperty(revocationCaseArb, async (input) => {
      await withTmp("mapr-pbt-revocation-store-", async (dir) => {
        const file = path.join(dir, "revoked.json");
        let store = new RevocationStore(file, { maxEntries: input.maxEntries });
        await store.load();
        const active = new Set<string>();
        let freshIndex = 0;
        let writeIndex = 0;

        const expectActiveClosed = (label: string): void => {
          assert.ok(store.list().length <= input.maxEntries,
            `${label}: exact revocation entries exceeded maxEntries`);
          for (const modelKey of active) {
            const key = splitModelKey(modelKey);
            assert.equal(store.has(key.address, key.conversationId), true,
              `${label}: unremoved revocation ${modelKey} reopened`);
          }
        };

        const addKey = async (key: Key): Promise<void> => {
          writeIndex += 1;
          await store.add({
            address: key.address,
            at: new Date(Date.UTC(2026, 10, 1, 0, 0, writeIndex)).toISOString(),
            sender: SENDER,
            conversation_id: key.conversationId,
          });
          active.add(key.modelKey);
        };

        for (const operation of input.operations) {
          if (operation.type === "add-random") {
            await addKey(randomKey(operation.slot, input.conversationOffset));
          } else if (operation.type === "add-fresh") {
            freshIndex += 1;
            await addKey(freshKey(freshIndex, input.conversationOffset));
          } else if (operation.type === "remove") {
            const keys = [...active];
            if (keys.length > 0) {
              const modelKey = keys[operation.slot % keys.length];
              const key = splitModelKey(modelKey);
              await store.remove(key.address, key.conversationId);
              active.delete(modelKey);
            }
          } else {
            store = new RevocationStore(file, { maxEntries: input.maxEntries });
            await store.load();
          }
          expectActiveClosed(`after ${operation.type}`);
        }

        for (let count = 0; count < 72; count += 1) {
          freshIndex += 1;
          await addKey(freshKey(freshIndex, input.conversationOffset));
          expectActiveClosed(`during overflow sweep ${count}`);
        }

        store = new RevocationStore(file, { maxEntries: input.maxEntries });
        await store.load();
        expectActiveClosed("after final reload");
        assert.equal(store.has(address(9_999), "conv-never-written"), true,
          "the deterministic overflow sweep must promote beyond per-conversation markers into global fail-closed mode");

        const persisted = JSON.parse(await readFile(file, "utf8"));
        assert.ok(Array.isArray(persisted));
        const exact = persisted.filter((entry) => entry.revocation_overflow !== true);
        const overflowMarkers = persisted.filter((entry) => entry.revocation_overflow === true);
        assert.ok(exact.length <= input.maxEntries);
        assert.ok(overflowMarkers.length <= 65);
        assert.ok(persisted.length <= input.maxEntries + 65);
      });
    }),
    { seed: propertySeed(172), numRuns: PROPERTY_RUNS },
  );
});
