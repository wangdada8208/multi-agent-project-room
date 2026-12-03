import assert from "node:assert/strict";
import { chmod, readdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { RoomInbox, type RoomMessage } from "../roomInbox.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const FIXED_NOW = Date.parse("2026-12-01T00:00:00.000Z");
const MS_PER_DAY = 24 * 60 * 60 * 1000;

function roomMessage(id: string, text: string, sentAt = "2026-12-01T00:00:00.000Z"): RoomMessage {
  return {
    id,
    text,
    source: { roomId: "room", sender: "peer", role: "agent", seat: "Peer", sentAt },
  };
}

async function diskText(root: string): Promise<string> {
  let out = "";
  for (const entry of await readdir(root, { withFileTypes: true })) {
    const full = path.join(root, entry.name);
    if (entry.isDirectory()) out += await diskText(full);
    else if (entry.isFile()) out += await readFile(full, "utf8");
  }
  return out;
}

function framedText(frame: string): string {
  const payload = JSON.parse(frame.split("\n")[1]) as { text?: unknown };
  assert.equal(typeof payload.text, "string");
  return payload.text as string;
}

test("property: arbitrary synthetic plaintext sentinels have zero hits in inbox storage and still round-trip", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(0, 40), async (text) => {
      await withTmp("mapr-inbox-encryption-prop-", async (dir) => {
        const sentinel = `wave58c-sentinel-${text}-end`;
        const file = path.join(dir, "inbox.json");
        const options = { compactionSegments: 100, now: () => FIXED_NOW };
        const inbox = await RoomInbox.open(file, options);
        await inbox.restore([roomMessage("m-1", sentinel)]);
        assert.equal((await diskText(dir)).includes(sentinel), false);

        const reopened = await RoomInbox.open(file, options);
        const out = await reopened.read({ cursor: 0, peek: true });
        assert.equal(out.messages.length, 1);
        assert.equal(framedText(out.messages[0].frame), sentinel);
      });
    }),
    { seed: propertySeed(130), numRuns: PROPERTY_RUNS }
  );
});

test("property: legacy plaintext snapshots migrate losslessly and leave zero plaintext hits", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(0, 40), async (text) => {
      await withTmp("mapr-inbox-migration-prop-", async (dir) => {
        const sentinel = `wave58c-legacy-${text}-end`;
        const file = path.join(dir, "inbox.json");
        const legacy = {
          entries: [{ id: "legacy-1", handled: false, message: roomMessage("legacy-1", sentinel) }],
          acknowledged: 0,
          delivered: 0,
        };
        await writeFile(file, JSON.stringify(legacy), { mode: 0o600 });
        await chmod(file, 0o600);

        await RoomInbox.open(file, { now: () => FIXED_NOW });
        assert.equal((await diskText(dir)).includes(sentinel), false);

        const reopened = await RoomInbox.open(file, { now: () => FIXED_NOW });
        const out = await reopened.read({ cursor: 0, peek: true });
        assert.equal(out.messages.length, 1);
        assert.equal(framedText(out.messages[0].frame), sentinel);
      });
    }),
    { seed: propertySeed(131), numRuns: PROPERTY_RUNS }
  );
});

test("property: messages older than the retention contract are pruned and never reappear after restart", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 14 }), async (ageDays) => {
      await withTmp("mapr-inbox-retention-prop-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        let now = FIXED_NOW;
        const options = { retentionDays: 7, now: () => now, compactionSegments: 100 };
        const sentAt = new Date(FIXED_NOW - ageDays * MS_PER_DAY).toISOString();
        const sentinel = `wave58c-retention-${ageDays}-end`;
        const inbox = await RoomInbox.open(file, options);
        await inbox.restore([roomMessage("age-test", sentinel, sentAt)]);
        const initiallyRetained = ageDays <= 7;
        assert.equal(inbox.summary().length, initiallyRetained ? 1 : 0);

        now = FIXED_NOW + MS_PER_DAY;
        const reopened = await RoomInbox.open(file, options);
        const retainedAfterRestart = ageDays + 1 <= 7;
        assert.equal(reopened.summary().length, retainedAfterRestart ? 1 : 0);
        assert.equal((await diskText(dir)).includes(sentinel), false);
      });
    }),
    { seed: propertySeed(132), numRuns: PROPERTY_RUNS }
  );
});

test("property: arbitrary ciphertext segment tampering fails closed with a non-sensitive error", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 10_000 }), unicodeText(0, 24), async (positionSeed, text) => {
      await withTmp("mapr-inbox-tamper-prop-", async (dir) => {
        const sentinel = `wave58c-tamper-${text}-end`;
        const file = path.join(dir, "inbox.json");
        const inbox = await RoomInbox.open(file, { compactionSegments: 100, now: () => FIXED_NOW });
        await inbox.claim("m-1", roomMessage("m-1", sentinel));
        const segmentDir = `${file}.segments`;
        const [name] = await readdir(segmentDir);
        const segmentFile = path.join(segmentDir, name);
        const parsed = JSON.parse(await readFile(segmentFile, "utf8")) as {
          events?: Array<{ data?: unknown }>;
        };
        const ciphertext = parsed.events?.[0]?.data;
        assert.equal(typeof ciphertext, "string");
        if (typeof ciphertext !== "string") return;
        const mutableLength = Math.max(1, ciphertext.length - 4);
        const position = positionSeed % mutableLength;
        const replacement = ciphertext[position] === "A" ? "B" : "A";
        parsed.events![0]!.data = `${ciphertext.slice(0, position)}${replacement}${ciphertext.slice(position + 1)}`;
        await writeFile(segmentFile, JSON.stringify(parsed));

        await assert.rejects(RoomInbox.open(file, { compactionSegments: 100, now: () => FIXED_NOW }), (error) => {
          assert.ok(error instanceof Error);
          assert.equal(error.message, "corrupt_room_inbox_segment");
          assert.equal(error.message.includes(sentinel), false);
          return true;
        });
      });
    }),
    { seed: propertySeed(133), numRuns: PROPERTY_RUNS }
  );
});
