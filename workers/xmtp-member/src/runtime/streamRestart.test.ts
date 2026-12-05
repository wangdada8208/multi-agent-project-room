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
