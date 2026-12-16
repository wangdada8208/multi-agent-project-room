import assert from "node:assert/strict";
import path from "node:path";
import { writeFile } from "node:fs/promises";
import test from "node:test";
import * as fc from "fast-check";
import { readOutboxTextBounded } from "../bot-bridge.ts";
import { MAX_TASK_ROUNDS } from "../canonical.ts";
import { ConsentQueue } from "../consentQueue.ts";
import { decodeEnvelope, encodeEnvelope } from "../envelope.ts";
import { createConsentLifecycleReconciler } from "../runtime/maintenance.ts";
import { createStreamRestartSupervisor } from "../runtime/streamRestart.ts";
import { PROPERTY_RUNS, flushMicrotasks, propertySeed, signedDisclosureOutbox, TEST_OWNER_ADDRESS, TEST_OWNER_KEY, withTmp } from "./propertyTestUtils.ts";

const TO = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";

test("property: task/result/verdict rounds follow one shared protocol boundary", () => {
  fc.assert(
    fc.property(fc.integer({ min: -8, max: MAX_TASK_ROUNDS + 8 }), (round) => {
      const task = {
        kind: "task",
        request_id: "task-pbt",
        to: TO,
        goal: "检查轮次边界",
        acceptance: ["协议一致"],
        round,
      } as any;
      const decoded = decodeEnvelope(encodeEnvelope(task));
      if (Number.isInteger(round) && round >= 1 && round <= MAX_TASK_ROUNDS) {
        assert.deepEqual(decoded, task);
      } else {
        assert.equal(decoded, null);
      }
    }),
    { seed: propertySeed(1031), numRuns: PROPERTY_RUNS },
  );
});

test("property: concurrent consent lifecycle reconciliation never duplicates a persisted receipt send", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 2, max: 8 }), async (callers) => {
      await withTmp("mapr-pbt-consent-race-", async (dir) => {
        const queue = new ConsentQueue(path.join(dir, "consents.json"));
        await queue.load();
        await queue.add({
          request_id: "receipt-pbt",
          requester: "0x1111111111111111111111111111111111111111",
          conversation_id: "room-1",
          scope: "calendar.free_busy",
          purpose: "property test",
          constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
          created_at: "2026-10-01T00:00:00.000Z",
        });
        await queue.claim("receipt-pbt", "approved", new Date("2026-10-01T00:00:01Z"));
        const receiptOutbox = await signedDisclosureOutbox({
          requestId: "receipt-pbt",
          requester: "0x1111111111111111111111111111111111111111",
          constraints: { date_from: "2026-10-01", date_to: "2026-10-02" },
          now: new Date("2026-10-01T00:00:02Z"),
        });
        await queue.transition("receipt-pbt", "awaiting_receipt", new Date("2026-10-01T00:00:02Z"), {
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
        const pending = Array.from({ length: callers }, () => reconcile());
        await flushMicrotasks();
        release();
        await Promise.all(pending);
        assert.equal(sends.length, 1);
      });
    }),
    { seed: propertySeed(1032), numRuns: PROPERTY_RUNS },
  );
});

test("property: stream restart never starts before repeated stop failures are followed by a successful stop", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 4 }), async (stopFailures) => {
      let stops = 0;
      let starts = 0;
      let reported = 0;
      const supervisor = createStreamRestartSupervisor({
        start: async () => { starts += 1; },
        stop: async () => {
          stops += 1;
          if (stops <= stopFailures) throw new Error("stop failed");
        },
        isStopped: () => false,
        random: () => 0.5,
        sleep: async () => {},
        onStopFailure: () => { reported += 1; },
      });
      await supervisor.noteStreamError();
      assert.equal(stops, stopFailures + 1);
      assert.equal(starts, 1);
      assert.equal(reported, stopFailures);
      supervisor.stop();
    }),
    { seed: propertySeed(1033), numRuns: PROPERTY_RUNS },
  );
});

test("property: bounded outbox reads accept exactly the byte boundary and reject one byte beyond it", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 8, max: 32 }),
      fc.integer({ min: 0, max: 40 }),
      async (maxBytes, size) => {
        await withTmp("mapr-pbt-outbox-read-", async (dir) => {
          const file = path.join(dir, "message.txt");
          const payload = "x".repeat(size);
          await writeFile(file, payload);
          const read = await readOutboxTextBounded(file, maxBytes);
          if (size <= maxBytes) {
            assert.deepEqual(read, { status: "ok", text: payload });
          } else {
            assert.deepEqual(read, { status: "too_large" });
          }
        });
      },
    ),
    { seed: propertySeed(1034), numRuns: PROPERTY_RUNS },
  );
});
