import assert from "node:assert/strict";
import { mkdtemp } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { ConsentQueue } from "../consentQueue.ts";
import { createConsentLifecycleReconciler, createMaintenanceTimer } from "./maintenance.ts";
import { signedDisclosureOutbox, TEST_OWNER_ADDRESS, TEST_OWNER_KEY } from "../__properties__/propertyTestUtils.ts";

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

test("consent lifecycle reconciler is single-flight across manual and timer-driven callers", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-consent-reconcile-"));
  const queue = new ConsentQueue(path.join(dir, "consents.json"));
  await queue.load();
  await queue.add({
    request_id: "receipt-race",
    requester: "0x1111111111111111111111111111111111111111",
    conversation_id: "room-1",
    scope: "calendar.free_busy",
    purpose: "test",
    constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
    created_at: "2026-10-01T00:00:00.000Z",
  });
  await queue.claim("receipt-race", "approved", new Date("2026-10-01T00:00:01Z"));
  const receiptOutbox = await signedDisclosureOutbox({
    requestId: "receipt-race",
    requester: "0x1111111111111111111111111111111111111111",
    constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
    now: new Date("2026-10-01T00:00:02Z"),
  });
  await queue.transition("receipt-race", "awaiting_receipt", new Date("2026-10-01T00:00:02Z"), {
    outbox: receiptOutbox,
    outbox_at: "2026-10-01T00:00:02.000Z",
    result_status: "executed",
  });

  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const sends: string[] = [];
  const reconcile = createConsentLifecycleReconciler({
    actionDeps: {
      selfAddress: TEST_OWNER_ADDRESS,
      privateKey: TEST_OWNER_KEY,
      queue,
      send: async (_conversation, text) => { sends.push(text); await gate; },
      appendLedger: async () => {},
      now: () => new Date("2026-10-01T00:01:00Z"),
    },
    consentWorkState: () => null,
    emitConsentSettledWorkState: () => {},
  });

  const first = reconcile();
  await new Promise((resolve) => setImmediate(resolve));
  const second = reconcile();
  release();
  await Promise.all([first, second]);
  assert.equal(sends.length, 1, "overlapping reconciliation must not send the same persisted receipt twice");
});
