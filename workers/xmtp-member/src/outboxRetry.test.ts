import assert from "node:assert/strict";
import test from "node:test";
import { OutboxRetryPolicy } from "./outboxRetry.ts";

test("outbox retry policy backs off exponentially with jitter bounds and resets after success", () => {
  let now = 10_000;
  const policy = new OutboxRetryPolicy({ now: () => now, random: () => 0.5, baseDelayMs: 1000, capDelayMs: 30_000 });
  assert.equal(policy.canRun(), true);
  policy.failure();
  assert.equal(policy.canRun(), false);
  now += 749;
  assert.equal(policy.canRun(), false);
  now += 1;
  assert.equal(policy.canRun(), true);
  policy.failure();
  now += 1499;
  assert.equal(policy.canRun(), false);
  now += 1;
  assert.equal(policy.canRun(), true);
  policy.success();
  assert.equal(policy.canRun(), true);
  policy.failure();
  assert.equal(policy.nextRetryAt(), 13_000);
});

test("outbox retry delay is capped", () => {
  let now = 0;
  const policy = new OutboxRetryPolicy({ now: () => now, random: () => 0.999, baseDelayMs: 1000, capDelayMs: 30_000 });
  for (let index = 0; index < 20; index += 1) {
    policy.failure();
    now = policy.nextRetryAt();
  }
  assert.ok(policy.nextRetryAt() - now <= 30_000);
});
