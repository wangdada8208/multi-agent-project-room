import assert from "node:assert/strict";
import test from "node:test";
import { createAgentScanCache } from "./agentScanCache.ts";
import type { LocalAgent } from "./types.ts";

function agent(name: string): LocalAgent {
  return {
    key: name,
    kind: "cli-agent",
    displayName: name,
    source: "manual",
    loginState: "unknown",
  };
}

function deferred<T>(): { promise: Promise<T>; resolve: (value: T | PromiseLike<T>) => void } {
  let resolve!: (value: T | PromiseLike<T>) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

test("agent scan cache：热缓存不重跑扫描，单次读取低于 100ms", async () => {
  let scans = 0;
  const events: string[] = [];
  const cache = createAgentScanCache({
    scan: async () => {
      scans += 1;
      await new Promise((resolve) => setTimeout(resolve, 5));
      return [agent("one")];
    },
    onScan: (event) => events.push(`${event.status}:${event.agentCount ?? -1}`),
  });

  await cache.read();
  const started = performance.now();
  const warm = await cache.read();
  const warmMs = performance.now() - started;

  assert.equal(warm[0].key, "one");
  assert.equal(scans, 1);
  assert.ok(warmMs < 100, `warm cache read took ${warmMs.toFixed(1)}ms`);
  assert.deepEqual(events, ["ok:1"]);
});

test("agent scan cache：并发冷读取合并成一次扫描", async () => {
  let scans = 0;
  const gate = deferred<null>();
  const cache = createAgentScanCache({
    scan: async () => {
      scans += 1;
      await gate.promise;
      return [agent("one")];
    },
  });

  const reads = Promise.all(Array.from({ length: 12 }, () => cache.read()));
  assert.equal(scans, 1);
  gate.resolve(null);
  const results = await reads;

  assert.equal(scans, 1);
  assert.ok(results.every((agents) => agents[0].key === "one"));
});

test("agent scan cache：过期数据先返回，后台单飞刷新后再给新数据", async () => {
  let clock = 0;
  let scans = 0;
  const secondScan = deferred<null>();
  const cache = createAgentScanCache({
    ttlMs: 100,
    now: () => clock,
    scan: async () => {
      scans += 1;
      if (scans === 2) await secondScan.promise;
      return [agent(`scan-${scans}`)];
    },
  });

  assert.equal((await cache.read())[0].key, "scan-1");
  clock = 101;
  const stale = await cache.read();

  assert.equal(stale[0].key, "scan-1");
  assert.equal(scans, 2);
  secondScan.resolve(null);
  assert.equal((await cache.refresh())[0].key, "scan-2");
  assert.equal((await cache.read())[0].key, "scan-2");
  assert.equal(scans, 2);
});

test("agent scan cache：显式刷新绕过新鲜缓存并写回新结果", async () => {
  let scans = 0;
  const cache = createAgentScanCache({
    scan: async () => {
      scans += 1;
      return [agent(`scan-${scans}`)];
    },
  });

  assert.equal((await cache.read())[0].key, "scan-1");
  assert.equal((await cache.refresh())[0].key, "scan-2");
  assert.equal((await cache.read())[0].key, "scan-2");
  assert.equal(scans, 2);
});

test("agent scan cache：失效后旧扫描不能写缓存，新读取等待新世代", async () => {
  let scans = 0;
  const gates: ReturnType<typeof deferred<null>>[] = [];
  const cache = createAgentScanCache({
    scan: async () => {
      const index = scans;
      scans += 1;
      gates[index] ??= deferred<null>();
      await gates[index].promise;
      return [agent(`scan-${index + 1}`)];
    },
  });

  const firstRead = cache.read();
  cache.invalidate();
  const secondRead = cache.read();
  assert.equal(scans, 1);

  gates[0].resolve(null);
  assert.equal((await firstRead)[0].key, "scan-1");
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(scans, 2);

  gates[1].resolve(null);
  assert.equal((await secondRead)[0].key, "scan-2");
  assert.equal((await cache.read())[0].key, "scan-2");
  assert.equal(scans, 2);
});
