import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { GroupMemberCache } from "../senderPolicy.ts";
import { flushMicrotasks, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils.ts";

const A = "0x1111111111111111111111111111111111111111";
const B = "0x2222222222222222222222222222222222222222";
const SENDERS = [A, B] as const;

type CacheOp =
  | { type: "start"; group: number; sender: number }
  | { type: "settle"; slot: number; shape: number }
  | { type: "invalidate"; group: number }
  | { type: "invalidate-sweep"; offset: number }
  | { type: "probe"; group: number; sender: number };

const cacheOpArb: fc.Arbitrary<CacheOp> = fc.oneof(
  fc.record({ type: fc.constant("start" as const), group: fc.integer({ min: 0, max: 8 }), sender: fc.integer({ min: 0, max: 1 }) }),
  fc.record({ type: fc.constant("start" as const), group: fc.integer({ min: 0, max: 8 }), sender: fc.integer({ min: 0, max: 1 }) }),
  fc.record({ type: fc.constant("start" as const), group: fc.integer({ min: 0, max: 8 }), sender: fc.integer({ min: 0, max: 1 }) }),
  fc.record({ type: fc.constant("settle" as const), slot: fc.integer({ min: 0, max: 63 }), shape: fc.integer({ min: 0, max: 3 }) }),
  fc.record({ type: fc.constant("settle" as const), slot: fc.integer({ min: 0, max: 63 }), shape: fc.integer({ min: 0, max: 3 }) }),
  fc.record({ type: fc.constant("settle" as const), slot: fc.integer({ min: 0, max: 63 }), shape: fc.integer({ min: 0, max: 3 }) }),
  fc.record({ type: fc.constant("invalidate" as const), group: fc.integer({ min: 0, max: 8 }) }),
  fc.record({ type: fc.constant("invalidate" as const), group: fc.integer({ min: 0, max: 8 }) }),
  fc.record({ type: fc.constant("invalidate-sweep" as const), offset: fc.integer({ min: 0, max: 8 }) }),
  fc.record({ type: fc.constant("probe" as const), group: fc.integer({ min: 0, max: 8 }), sender: fc.integer({ min: 0, max: 1 }) }),
  fc.record({ type: fc.constant("probe" as const), group: fc.integer({ min: 0, max: 8 }), sender: fc.integer({ min: 0, max: 1 }) }),
);

const cacheCaseArb = fc.integer({ min: 2, max: 4 }).chain((maxGroups) => fc.record({
  maxGroups: fc.constant(maxGroups),
  groupCount: fc.constant(maxGroups + 3),
  operations: fc.array(cacheOpArb, { minLength: 18, maxLength: 36 }),
}));

type MemberRow = { accountIdentifiers: Array<{ identifier: string }> };

type Deferred<T> = {
  promise: Promise<T>;
  resolve: (value: T | PromiseLike<T>) => void;
};

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T | PromiseLike<T>) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

type PendingLookup = {
  id: number;
  groupIndex: number;
  groupId: string;
  startVersion: number;
  deferred: Deferred<MemberRow[]>;
};

function memberRows(members: string[]): MemberRow[] {
  return members.map((identifier) => ({ accountIdentifiers: [{ identifier }] }));
}

function membersForShape(shape: number): string[] {
  if (shape % 4 === 0) return [A];
  if (shape % 4 === 1) return [B];
  if (shape % 4 === 2) return [A, B];
  return [];
}

test("property: randomized refresh invalidate and eviction interleavings never resurrect stale group members", async () => {
  await fc.assert(
    fc.asyncProperty(cacheCaseArb, async (input) => {
      const cache = new GroupMemberCache(60_000, input.maxGroups);
      const pending: PendingLookup[] = [];
      const callers: Promise<void>[] = [];
      const modelExact = new Map<string, number>();
      const modelCache = new Map<string, Set<string>>();
      let modelFloor = 0;
      let modelNextEpoch = 0;
      let nextLookupId = 0;

      const groupId = (groupIndex: number): string => `group-${groupIndex % input.groupCount}`;
      const senderFor = (senderIndex: number): string => SENDERS[senderIndex % SENDERS.length];
      const modelEpoch = (id: string): number => Math.max(modelExact.get(id) ?? 0, modelFloor);
      const assertBounded = (label: string): void => {
        assert.ok(cache.size() <= input.maxGroups, `${label}: cache size ${cache.size()} exceeds maxGroups=${input.maxGroups}`);
      };
      const commitModel = (id: string, members: string[]): void => {
        if (modelCache.has(id)) modelCache.delete(id);
        modelCache.set(id, new Set(members));
        while (modelCache.size > input.maxGroups) {
          modelCache.delete(modelCache.keys().next().value as string);
        }
      };
      const invalidate = (groupIndex: number): void => {
        const id = groupId(groupIndex);
        modelExact.delete(id);
        modelExact.set(id, ++modelNextEpoch);
        while (modelExact.size > input.maxGroups) {
          const oldestKey = modelExact.keys().next().value as string | undefined;
          if (oldestKey === undefined) break;
          modelFloor = Math.max(modelFloor, modelExact.get(oldestKey) ?? 0);
          modelExact.delete(oldestKey);
        }
        modelCache.delete(id);
        cache.invalidate(id);
      };
      const makeGroup = (groupIndex: number) => {
        const id = groupId(groupIndex);
        let created: PendingLookup | undefined;
        return {
          group: {
            id,
            members: () => {
              const lookupDeferred = deferred<MemberRow[]>();
              created = {
                id: nextLookupId,
                groupIndex,
                groupId: id,
                startVersion: modelEpoch(id),
                deferred: lookupDeferred,
              };
              nextLookupId += 1;
              pending.push(created);
              return lookupDeferred.promise;
            },
          },
          created: () => created,
        };
      };
      const settleLookup = async (lookup: PendingLookup, shape: number): Promise<void> => {
        const index = pending.indexOf(lookup);
        if (index >= 0) pending.splice(index, 1);
        const members = membersForShape(shape);
        lookup.deferred.resolve(memberRows(members));
        await flushMicrotasks(5);
        if (members.length > 0 && lookup.startVersion === modelEpoch(lookup.groupId)) {
          commitModel(lookup.groupId, members);
        }
      };
      const probe = async (groupIndex: number, senderIndex: number): Promise<void> => {
        const id = groupId(groupIndex);
        const sender = senderFor(senderIndex);
        const handle = makeGroup(groupIndex);
        let settled = false;
        let value: boolean | undefined;
        const promise = cache.allows(sender, handle.group);
        callers.push(promise.then(() => undefined));
        const tracked = promise.then((result) => {
          settled = true;
          value = result;
        });
        await flushMicrotasks(3);
        if (settled) {
          if (value === true) {
            assert.equal(modelCache.get(id)?.has(sender), true,
              `stale in-flight membership resurrected ${sender} in ${id}; model=${JSON.stringify([...modelCache.entries()].map(([key, members]) => [key, [...members]]))} pending=${JSON.stringify(pending.map((lookup) => [lookup.id, lookup.groupId, lookup.startVersion]))}`);
          }
          return;
        }
        const created = handle.created();
        assert.ok(created, "probe neither hit the cache nor started a member lookup");
        const index = pending.indexOf(created);
        if (index >= 0) pending.splice(index, 1);
        created.deferred.resolve([]);
        await flushMicrotasks(3);
        await tracked;
        assert.equal(value, false);
      };

      for (const [operationIndex, operation] of input.operations.entries()) {
        if (operation.type === "start") {
          const handle = makeGroup(operation.group);
          const promise = cache.allows(senderFor(operation.sender), handle.group, { forceRefresh: true });
          callers.push(promise.then(() => undefined));
          await flushMicrotasks(2);
          assert.ok(handle.created(), "forceRefresh did not start a member lookup");
        } else if (operation.type === "settle") {
          if (pending.length > 0) {
            await settleLookup(pending[operation.slot % pending.length], operation.shape);
          }
        } else if (operation.type === "invalidate") {
          invalidate(operation.group);
        } else if (operation.type === "invalidate-sweep") {
          for (let step = 0; step < input.maxGroups + 1; step += 1) {
            invalidate(operation.offset + step);
          }
        } else {
          await probe(operation.group, operation.sender);
        }
        assertBounded(`after operation ${operationIndex} ${operation.type}`);
      }

      while (pending.length > 0) {
        await settleLookup(pending[0], pending[0].id % 3);
      }
      for (let groupIndex = 0; groupIndex < input.groupCount; groupIndex += 1) {
        for (let senderIndex = 0; senderIndex < SENDERS.length; senderIndex += 1) {
          await probe(groupIndex, senderIndex);
        }
      }
      assertBounded("after final probes");
      await Promise.all(callers);
    }),
    { seed: propertySeed(174), numRuns: PROPERTY_RUNS },
  );
});
