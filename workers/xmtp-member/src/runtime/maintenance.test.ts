import assert from "node:assert/strict";
import test from "node:test";
import { createMaintenanceTimer } from "./maintenance.ts";

test("maintenance timer does not overlap a slow maintenance operation", async (t) => {
  let tick: (() => void) | undefined;
  const fakeTimer = { unref() { return this; } } as unknown as NodeJS.Timeout;
  const originalSetInterval = globalThis.setInterval;
  (globalThis as { setInterval: typeof globalThis.setInterval }).setInterval = ((callback: () => void) => {
    tick = callback;
    return fakeTimer;
  }) as typeof globalThis.setInterval;
  t.after(() => {
    (globalThis as { setInterval: typeof globalThis.setInterval }).setInterval = originalSetInterval;
  });

  let started = 0;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const timer = createMaintenanceTimer({
    accessMode: "active",
    seatUnavailable: () => false,
    reconcileConsentLifecycle: async () => {},
    writeLedgerCheckpoint: async () => {
      started += 1;
      await gate;
    },
    hubRoomSettingsPath: "/definitely/missing/room-settings.json",
    applyHubRoomSettings: () => {},
    revocationReady: () => false,
    revocationReconciler: { reconcile: async () => {} },
    reportRevocationError: () => {},
  });
  assert.equal(timer, fakeTimer);
  assert.ok(tick);

  const flush = async () => {
    for (let index = 0; index < 8; index += 1) await new Promise((resolve) => setImmediate(resolve));
  };

  for (let index = 0; index < 5; index += 1) tick();
  await flush();
  assert.equal(started, 1, "a slow operation must not accumulate overlapping invocations");

  release();
  await flush();
  tick();
  await flush();
  assert.equal(started, 2, "the next tick runs after the slow operation finishes");
});
