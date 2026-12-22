import assert from "node:assert/strict";
import test from "node:test";
import { createStreamRestartSupervisor, streamRestartDelayMs } from "./streamRestart.ts";

test("stream restart delay is exponential, jittered, and capped", () => {
  assert.equal(streamRestartDelayMs(1, () => 0, { baseDelayMs: 1000, capDelayMs: 30_000 }), 500);
  assert.equal(streamRestartDelayMs(1, () => 0.999, { baseDelayMs: 1000, capDelayMs: 30_000 }), 999);
  assert.equal(streamRestartDelayMs(3, () => 0.5, { baseDelayMs: 1000, capDelayMs: 30_000 }), 3000);
  for (const random of [0, 0.25, 0.5, 0.999]) {
    const delay = streamRestartDelayMs(20, () => random, { baseDelayMs: 1000, capDelayMs: 30_000 });
    assert.ok(delay >= 15_000 && delay <= 30_000, String(delay));
  }
});

test("simultaneous stream failures coalesce into one supervised restart", async () => {
  let stops = 0;
  let starts = 0;
  const supervisor = createStreamRestartSupervisor({
    start: async () => { starts++; },
    stop: async () => { stops++; },
    isStopped: () => false,
    baseDelayMs: 1,
    capDelayMs: 2,
    random: () => 0.5,
  });
  const first = supervisor.noteStreamError();
  const second = supervisor.noteStreamError();
  await Promise.all([first, second]);
  assert.equal(stops, 1);
  assert.equal(starts, 1);
});

test("a failure during the restarted stream schedules the next backed-off restart", async () => {
  let stops = 0;
  let starts = 0;
  let failNextStart = true;
  const supervisor = createStreamRestartSupervisor({
    start: async () => {
      starts++;
      if (failNextStart) {
        failNextStart = false;
        void supervisor.noteStreamError();
      }
    },
    stop: async () => { stops++; },
    isStopped: () => false,
    baseDelayMs: 1,
    capDelayMs: 4,
    random: () => 0.5,
  });
  await supervisor.noteStreamError();
  assert.equal(stops, 2);
  assert.equal(starts, 2);
});

test("stop releases a pending backoff instead of keeping shutdown alive", async () => {
  const supervisor = createStreamRestartSupervisor({
    start: async () => {},
    stop: async () => {},
    isStopped: () => false,
    baseDelayMs: 10_000,
    capDelayMs: 10_000,
    random: () => 1,
  });
  const restart = supervisor.noteStreamError();
  await new Promise((resolve) => setTimeout(resolve, 5));
  supervisor.stop();
  await assert.doesNotReject(Promise.race([
    restart,
    new Promise((_, reject) => setTimeout(() => reject(new Error("restart sleep was not cancelled")), 200)),
  ]));
});

test("a failed stop does not start a duplicate stream and is observable", async () => {
  let stops = 0;
  let starts = 0;
  let reported = 0;
  const supervisor = createStreamRestartSupervisor({
    start: async () => { starts++; },
    stop: async () => {
      stops++;
      if (stops === 1) throw new Error("old stream did not stop");
    },
    isStopped: () => false,
    baseDelayMs: 1,
    capDelayMs: 2,
    random: () => 0.5,
    onStopFailure: () => { reported++; },
  });
  await supervisor.noteStreamError();
  assert.equal(stops, 2, "the failed stop is retried instead of ignored");
  assert.equal(starts, 1, "start happens only after a stop has succeeded");
  assert.equal(reported, 1);
  supervisor.stop();
});

test("start failure is retried with backoff instead of leaving streams dead", async () => {
  let starts = 0;
  let stops = 0;
  const sleeps: number[] = [];
  const supervisor = createStreamRestartSupervisor({
    start: async () => {
      starts++;
      if (starts === 1) throw new Error("network down");
    },
    stop: async () => { stops++; },
    isStopped: () => false,
    random: () => 0.5,
    sleep: async (ms) => { sleeps.push(ms); },
  });
  await supervisor.noteStreamError();
  assert.equal(starts, 2);
  assert.equal(stops, 2);
  assert.deepEqual(sleeps, [750, 1500]);
  supervisor.stop();
});
