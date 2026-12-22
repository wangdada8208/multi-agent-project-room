import assert from "node:assert/strict";
import { readdir, stat } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { RoomInbox, type RoomMessage } from "../roomInbox.ts";
import { trustFrame } from "../trustFrame.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const FIXED_NOW = Date.parse("2026-12-01T00:00:00.000Z");
const SEGMENT_BYTE_BOUND = 40 * 1024;

test("property: captured room messages have bounded storage bytes but unchanged trust-frame semantics", async () => {
  const inputArbitrary = fc.record({
    textPadding: fc.integer({ min: 0, max: 40_000 }),
    idPadding: fc.integer({ min: 0, max: 4_096 }),
    senderPadding: fc.integer({ min: 0, max: 512 }),
    seatPadding: fc.integer({ min: 0, max: 512 }),
    roomPadding: fc.integer({ min: 0, max: 512 }),
    prefix: unicodeText(0, 24),
    useSeat: fc.boolean(),
  });

  await fc.assert(
    fc.asyncProperty(inputArbitrary, async (input) => {
      await withTmp("mapr-wave96c-inbox-bound-", async (dir) => {
        const file = path.join(dir, "room-inbox.json");
        const inbox = await RoomInbox.open(file, {
          retentionDays: 7,
          retentionMessages: 4,
          dedupeLimit: 8,
          compactionSegments: 100,
          now: () => FIXED_NOW,
        });
        const message: RoomMessage = {
          id: `message-${"i".repeat(input.idPadding)}`,
          text: `${input.prefix}${"x".repeat(input.textPadding)}`,
          source: {
            sender: `sender-${"s".repeat(input.senderPadding)}`,
            role: "unknown",
            roomId: `room-${"r".repeat(input.roomPadding)}`,
            sentAt: new Date(FIXED_NOW).toISOString(),
            ...(input.useSeat ? { seat: `seat-${"t".repeat(input.seatPadding)}` } : {}),
          },
        };

        await inbox.claim(message.id, message);
        const segmentDir = `${file}.segments`;
        const names = await readdir(segmentDir);
        assert.equal(names.length, 1);
        const size = (await stat(path.join(segmentDir, names[0]))).size;
        assert.ok(size <= SEGMENT_BYTE_BOUND, `segment bytes ${size} exceed ${SEGMENT_BYTE_BOUND}`);

        const out = await inbox.read({ cursor: 0, peek: true, limit: 1 });
        assert.equal(out.messages.length, 1);
        assert.equal(out.messages[0].frame, trustFrame(message.text, message.source, message.verifiedOwner));
      });
    }),
    { seed: propertySeed(160), numRuns: PROPERTY_RUNS }
  );
});
