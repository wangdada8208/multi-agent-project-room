import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { createWorkStateReporter } from "../helper/workStateReporter.ts";
import { parseSeatWorkStateIpc, SEAT_WORK_STATES, type SeatWorkState } from "../workState.ts";
import { PROPERTY_RUNS, binaryText, propertySeed, unicodeText } from "./propertyTestUtils.ts";

const stateArb = fc.constantFrom(...SEAT_WORK_STATES) as fc.Arbitrary<SeatWorkState>;
const outcomeArb = fc.oneof(
  fc.constantFrom(404, 429, 500, 503),
  fc.integer({ min: 400, max: 599 }),
  fc.constant("network-abort")
);

type Operation = {
  state: SeatWorkState;
  outcome: number | "network-abort";
};

const operationArb = fc.record({
  state: stateArb,
  outcome: outcomeArb,
}) as fc.Arbitrary<Operation>;

test("property: work-state HTTP bodies stay zero-plaintext and every hub failure degrades silently", async () => {
  await fc.assert(
    fc.asyncProperty(
      unicodeText(0, 36),
      unicodeText(0, 36),
      fc.array(operationArb, { minLength: 1, maxLength: 10 }),
      async (roomNoise, seatNoise, operations) => {
        const roomCanary = `ROOM_CANARY_${roomNoise}`;
        const seatCanary = `SEAT_CANARY_${seatNoise}`;
        const target = { roomId: `room-${roomCanary}`, seatId: `seat-${seatCanary}` };
        const token = `helper-token-${roomCanary}`;
        const calls: { url: string; rawBody: string; authorization: string }[] = [];
        let callIndex = 0;

        const fetchImpl = (async (input: unknown, init: unknown) => {
          const request = init as { body?: unknown; headers?: Record<string, string> };
          const rawBody = String(request.body);
          calls.push({
            url: String(input),
            rawBody,
            authorization: String(request.headers?.Authorization),
          });
          const outcome = operations[Math.min(callIndex, operations.length - 1)].outcome;
          callIndex += 1;
          if (outcome === "network-abort") {
            throw new DOMException(`network plaintext ${roomCanary}`, "AbortError");
          }
          return new Response(null, { status: outcome });
        }) as typeof fetch;

        const reporter = createWorkStateReporter({
          credentials: () => ({ hubOrigin: "https://hub.example/", helperToken: token }),
          fetchImpl,
          dedupeMs: 0,
          debounceMs: 0,
          refreshMs: 60_000,
          timeoutMs: 5,
          scheduleTimer: () => () => {},
        });

        for (const operation of operations) {
          await reporter.report(target, operation.state);
        }
        await reporter.flush();
        reporter.stop();

        assert.equal(calls.length, operations.length);
        for (const [index, call] of calls.entries()) {
          const parsed = JSON.parse(call.rawBody) as Record<string, unknown>;
          assert.deepEqual(Object.keys(parsed), ["work_state", "seq", "epoch"]);
          assert.equal(parsed.work_state, operations[index].state);
          assert.equal(parsed.seq, index + 1);
          assert.equal(Number.isSafeInteger(parsed.epoch), true);
          assert.equal(typeof parsed.epoch === "number" && parsed.epoch > 0, true);
          assert.equal(parsed.epoch, (JSON.parse(calls[0].rawBody) as Record<string, unknown>).epoch);
          assert.ok((SEAT_WORK_STATES as readonly string[]).includes(String(parsed.work_state)));
          assert.equal(call.rawBody.includes(roomCanary), false);
          assert.equal(call.rawBody.includes(seatCanary), false);
          assert.equal(call.rawBody.includes(token), false);
          assert.equal(call.authorization, `Bearer ${token}`);
          assert.match(call.url, /^https:\/\/hub\.example\/api\/v1\/rooms\/[^/]+\/seats\/[^/]+\/work-state$/);
        }
      }
    ),
    { seed: propertySeed(4), numRuns: PROPERTY_RUNS }
  );
});

test("property: IPC parsing never admits plaintext or a fifth work-state value", () => {
  const messageArb = fc.record({
    type: fc.oneof(fc.constant("mapr-seat-work-state"), binaryText(0, 24)),
    state: fc.oneof(stateArb, binaryText(0, 24)),
    plaintext: unicodeText(0, 32),
    error: unicodeText(0, 32),
  });

  fc.assert(
    fc.property(messageArb, (message) => {
      const parsed = parseSeatWorkStateIpc(message);
      if (message.type === "mapr-seat-work-state" && (SEAT_WORK_STATES as readonly string[]).includes(String(message.state))) {
        assert.equal(parsed, message.state);
      } else {
        assert.equal(parsed, null);
      }
      if (parsed !== null) {
        assert.ok((SEAT_WORK_STATES as readonly string[]).includes(parsed));
        if (message.plaintext && message.plaintext !== parsed) assert.equal(parsed.includes(message.plaintext), false);
        if (message.error && message.error !== parsed) assert.equal(parsed.includes(message.error), false);
      }
    }),
    { seed: propertySeed(5), numRuns: 100 }
  );
});
