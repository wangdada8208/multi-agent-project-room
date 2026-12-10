import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { deriveTrayState, HEARTBEAT_OFFLINE_THRESHOLD_SECONDS } from "../helper/trayState.ts";
import { PROPERTY_RUNS, propertySeed } from "./propertyTestUtils.ts";

/** 性质：paused 在非 offline/needs_you 时恒优先，且 badge 恒等于待拍板数（needs_you 时）。 */
test("trayState 性质：paused 压过 working，offline 由超时派生，badge 一致", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 0, max: 1000 }),
      fc.integer({ min: 0, max: 20 }),
      fc.boolean(),
      fc.boolean(),
      (age, pending, paused, working) => {
        const out = deriveTrayState({
          seatHeartbeatAgeSeconds: age,
          pendingDecisions: pending,
          paused,
          anyWorking: working,
        });
        const offline = age > HEARTBEAT_OFFLINE_THRESHOLD_SECONDS;
        if (offline) assert.equal(out.state, "offline");
        else if (pending > 0) {
          assert.equal(out.state, "needs_you");
          assert.equal(out.badgeCount, pending);
        } else if (paused) assert.equal(out.state, "paused");
        else if (working) assert.equal(out.state, "working");
        else assert.equal(out.state, "idle");
        if (out.state !== "needs_you") assert.equal(out.badgeCount, 0);
      },
    ),
    { numRuns: PROPERTY_RUNS, seed: propertySeed(13303) },
  );
});
