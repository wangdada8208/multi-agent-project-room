import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { createAgentScanCache } from "../helper/agentScanCache.ts";
import type { LocalAgent } from "../helper/types.ts";
import { flushMicrotasks, PROPERTY_RUNS, propertySeed } from "./propertyTestUtils.ts";

type CacheOp =
  | { type: "read" }
  | { type: "refresh" }
  | { type: "invalidate" }
  | { type: "advance"; ms: number }
  | { type: "settle"; ok: boolean };

const opArb: fc.Arbitrary<CacheOp> = fc.oneof(
  fc.record({ type: fc.constant("read" as const) }),
  fc.record({ type: fc.constant("read" as const) }),
  fc.record({ type: fc.constant("refresh" as const) }),
  fc.record({ type: fc.constant("refresh" as const) }),
  fc.record({ type: fc.constant("invalidate" as const) }),
  fc.record({ type: fc.constant("advance" as const), ms: fc.integer({ min: 1, max: 260 }) }),
  fc.record({ type: fc.constant("settle" as const), ok: fc.boolean() }),
  fc.record({ type: fc.constant("settle" as const), ok: fc.boolean() }),
  fc.record({ type: fc.constant("settle" as const), ok: fc.boolean() })
);

function agent(name: string): LocalAgent {
  return {
    key: name,
    kind: "cli-agent",
    displayName: name,
    source: "manual",
    loginState: "unknown",
  };
}

function deferred<T>(): {
  promise: Promise<T>;
  resolve: (value: T | PromiseLike<T>) => void;
  reject: (reason?: unknown) => void;
} {
  let resolve!: (value: T | PromiseLike<T>) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

test("property: randomized concurrent cache operations preserve single-flight, generations, and non-poisoning", async () => {
  await fc.assert(
    fc.asyncProperty(fc.array(opArb, { minLength: 8, maxLength: 32 }), async (operations) => {
      let clock = 0;
      let modelGeneration = 0;
      let latestCachedKey: string | null = null;
      let scanSequence = 0;
      let activeScans = 0;
      let maxActiveScans = 0;
      const pendingScans: {
        id: number;
        startGeneration: number;
        deferred: ReturnType<typeof deferred<LocalAgent[]>>;
      }[] = [];
      const callers: Promise<unknown>[] = [];

      const cache = createAgentScanCache({
        ttlMs: 100,
        now: () => clock,
        scan: () => {
          scanSequence += 1;
          activeScans += 1;
          maxActiveScans = Math.max(maxActiveScans, activeScans);
          const scanDeferred = deferred<LocalAgent[]>();
          pendingScans.push({
            id: scanSequence,
            startGeneration: modelGeneration,
            deferred: scanDeferred,
          });
          return scanDeferred.promise;
        },
      });

      const observe = (promise: Promise<LocalAgent[]>): void => {
        callers.push(promise.then(
          (agents) => ({ ok: true as const, agents }),
          (error: unknown) => ({ ok: false as const, error })
        ));
      };

      const settleOne = async (ok: boolean): Promise<void> => {
        const scan = pendingScans.shift();
        if (!scan) return;
        activeScans -= 1;
        const key = `scan-${scan.id}-gen-${scan.startGeneration}`;
        if (ok) {
          scan.deferred.resolve([agent(key)]);
          await flushMicrotasks(4);
          if (scan.startGeneration === modelGeneration) latestCachedKey = key;
        } else {
          scan.deferred.reject(new Error(`scan ${scan.id} failed`));
          await flushMicrotasks(4);
        }
      };

      for (const operation of operations) {
        if (operation.type === "read") {
          observe(cache.read());
        } else if (operation.type === "refresh") {
          observe(cache.refresh());
        } else if (operation.type === "invalidate") {
          cache.invalidate();
          modelGeneration += 1;
          latestCachedKey = null;
        } else if (operation.type === "advance") {
          clock += operation.ms;
        } else {
          await settleOne(operation.ok);
        }
        assert.ok(maxActiveScans <= 1, `concurrent scans observed: ${maxActiveScans}`);
      }

      let drainGuard = 0;
      while (pendingScans.length > 0) {
        drainGuard += 1;
        assert.ok(drainGuard < 128, "scan chaining did not quiesce");
        await settleOne(true);
      }
      await Promise.all(callers);
      assert.ok(maxActiveScans <= 1, `concurrent scans observed: ${maxActiveScans}`);

      const finalRead = cache.read();
      if (latestCachedKey === null) {
        assert.equal(pendingScans.length, 1, "an empty cache must start exactly one scan");
        await settleOne(true);
      }
      const finalAgents = await finalRead;
      assert.equal(finalAgents[0]?.key, latestCachedKey);

      drainGuard = 0;
      while (pendingScans.length > 0) {
        drainGuard += 1;
        assert.ok(drainGuard < 128, "post-read scan chaining did not quiesce");
        await settleOne(true);
      }
      await flushMicrotasks(4);
    }),
    { seed: propertySeed(6), numRuns: PROPERTY_RUNS }
  );
});
