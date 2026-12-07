import assert from "node:assert/strict";
import { chmod, readdir, readFile, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { createSeatStore } from "../helper/seats.ts";
import type { SeatRecord } from "../helper/types.ts";
import { readInbox } from "../inbox.ts";
import { clearRevokedPairing } from "../pairingCredentials.ts";
import { readStateFileNoFollow } from "../secureFile.ts";
import { hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const seatIdContract = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;

function seatRecord(seatId: string): SeatRecord {
  return {
    seatId,
    agentKey: "manual:property",
    roomId: "room",
    roomName: "room",
    agentUsername: "agent",
    xmtpWalletKey: `0x${"11".repeat(32)}`,
    xmtpDbEncryptionKey: `0x${"22".repeat(32)}`,
    xmtpAddress: `0x${"1".repeat(40)}`,
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "token",
    consolePort: 9100,
    createdAt: new Date(0).toISOString(),
  };
}

test("property: state files opened through a symlink are rejected without touching the target", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 180), async (content) => {
      await withTmp("mapr-pbt-state-symlink-", async (dir) => {
        const target = path.join(dir, "target.json");
        const link = path.join(dir, "state.json");
        await writeFile(target, content, { mode: 0o600 });
        await chmod(target, 0o600);
        await symlink(target, link);
        await assert.rejects(readStateFileNoFollow(link, "State file"), /symlink/i);
        assert.equal(await readFile(target, "utf8"), content);
      });
    }),
    { seed: propertySeed(101), numRuns: PROPERTY_RUNS },
  );
});

test("property: invalid seat ids are rejected before any filesystem placement", async () => {
  const invalidSeatId = fc.string({ minLength: 0, maxLength: 96 }).filter((id) => !seatIdContract.test(id));
  await fc.assert(
    fc.asyncProperty(invalidSeatId, async (seatId) => {
      await withTmp("mapr-pbt-seat-id-", async (root) => {
        const store = createSeatStore(root);
        await assert.rejects(store.save(seatRecord(seatId)), /invalid seat id/);
        assert.deepEqual(await readdir(root), []);
      });
    }),
    { seed: propertySeed(102), numRuns: PROPERTY_RUNS },
  );
});

test("property: valid seat ids round-trip inside the seat root", async () => {
  const first = fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789");
  const rest = fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-");
  const validSeatId = fc.record({
    first,
    rest: fc.array(rest, { minLength: 0, maxLength: 20 }).map((chars) => chars.join("")),
  }).map(({ first: head, rest }) => `${head}${rest}`);
  await fc.assert(
    fc.asyncProperty(validSeatId, async (seatId) => {
      await withTmp("mapr-pbt-seat-valid-", async (root) => {
        const store = createSeatStore(root);
        await store.save(seatRecord(seatId));
        assert.equal((await store.get(seatId))?.seatId, seatId);
        const seatsRoot = path.join(root, "seats");
        assert.ok(path.resolve(root, "seats", seatId).startsWith(`${path.resolve(seatsRoot)}${path.sep}`));
      });
    }),
    { seed: propertySeed(103), numRuns: 20 },
  );
});

test("property: revocation removes seat-scoped routing metadata in any env-file order", async () => {
  const inputArb = fc.record({
    token: hexText(12),
    otherToken: hexText(12),
    userValue: hexText(10),
    order: fc.array(fc.integer({ min: 0, max: 999 }), { minLength: 8, maxLength: 8 }),
  });
  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      await withTmp("mapr-pbt-pairing-", async (dir) => {
        const entries: Array<[string, string]> = [
          ["MAPR_SEAT_ID", "seat-property"],
          ["MAPR_AGENT_TOKEN", input.token],
          ["HUB_TOKEN", input.token],
          ["HUB_ROOM_ID", "room-old"],
          ["XMTP_GROUP_ID", "group-old"],
          ["XMTP_ALLOW_GROUP_MEMBERS", "1"],
          ["MAPR_OTHER_TOKEN", input.otherToken],
          ["USER_SETTING", input.userValue],
        ];
        const shuffled = entries
          .map((entry, index) => ({ entry, rank: input.order[index] }))
          .sort((a, b) => a.rank - b.rank)
          .map(({ entry }) => entry);
        const envFile = path.join(dir, ".env");
        await writeFile(envFile, `${shuffled.map(([key, value]) => `${key}=${value}`).join("\n")}\n`, { mode: 0o600 });
        await chmod(envFile, 0o600);
        await clearRevokedPairing({ envFile, stateDir: path.join(dir, ".state"), seatId: "seat-property", token: input.token });
        const text = await readFile(envFile, "utf8");
        assert.equal(text.includes("room-old"), false);
        assert.equal(text.includes("group-old"), false);
        assert.equal(text.includes("XMTP_ALLOW_GROUP_MEMBERS"), false);
        assert.equal(text.includes(input.token), false);
        assert.equal(text.includes(`MAPR_OTHER_TOKEN=${input.otherToken}`), true);
        assert.equal(text.includes(`USER_SETTING=${input.userValue}`), true);
      });
    }),
    { seed: propertySeed(104), numRuns: PROPERTY_RUNS },
  );
});

test("property: every non-array JSON inbox shape fails closed and preserves the original bytes", async () => {
  const nonArrayJson = fc.oneof(
    fc.object({ maxDepth: 2 }),
    fc.string(),
    fc.integer(),
    fc.boolean(),
    fc.constant(null),
  );
  await fc.assert(
    fc.asyncProperty(nonArrayJson, async (value) => {
      await withTmp("mapr-pbt-inbox-shape-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const original = `${JSON.stringify(value)}\n`;
        await writeFile(file, original, { mode: 0o600 });
        await chmod(file, 0o600);
        await assert.rejects(readInbox(file), /corrupt/i);
        assert.equal(await readFile(file, "utf8"), original);
      });
    }),
    { seed: propertySeed(105), numRuns: PROPERTY_RUNS },
  );
});
