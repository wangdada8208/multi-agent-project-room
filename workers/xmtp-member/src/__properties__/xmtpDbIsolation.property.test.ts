import assert from "node:assert/strict";
import { stat } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import {
  createSeatStore,
  effectiveXmtpEnv,
  xmtpDbDirectory,
  SEAT_ID_RE,
} from "../helper/seats.ts";
import type { SeatRecord } from "../helper/types.ts";
import { PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const KNOWN_ENVS = new Set(["local", "dev", "production", "testnet-staging", "testnet-dev", "testnet", "mainnet"]);

const hostileEnvText = fc.oneof(
  unicodeText(0, 32),
  fc.constantFrom(
    "../production",
    "production/../dev",
    "dev\\..\\production",
    "/production",
    "production/",
    "dev\0production",
    " PRODUCTION ",
    "not-a-network"
  )
);

function alphaNum(): fc.Arbitrary<string> {
  return fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789");
}

function idTailChar(): fc.Arbitrary<string> {
  return fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-");
}

const validSeatId = fc.tuple(alphaNum(), fc.array(idTailChar(), { minLength: 0, maxLength: 11 }))
  .map(([first, rest]) => first + rest.join(""));

function seatRecord(seatId: string): SeatRecord {
  return {
    seatId,
    agentKey: "claude-code",
    roomId: "room-1",
    roomName: "Room",
    agentUsername: "agent-user",
    xmtpWalletKey: `0x${"1".repeat(64)}`,
    xmtpDbEncryptionKey: `0x${"2".repeat(64)}`,
    xmtpAddress: `0x${"3".repeat(40)}`,
    xmtpGroupId: null,
    allowedSenders: [],
    agentToken: "agent-token",
    consolePort: 8791,
    createdAt: "2026-11-30T00:00:00.000Z",
  };
}

test("property: XMTP environment normalization is closed over a safe whitelist", () => {
  fc.assert(
    fc.property(hostileEnvText, (input) => {
      const effective = effectiveXmtpEnv(input);
      const normalized = input.trim().toLowerCase();
      assert.equal(effective, KNOWN_ENVS.has(normalized) ? normalized : "dev");
      assert.ok(KNOWN_ENVS.has(effective));
      assert.doesNotMatch(effective, /[\/\\.\0]/u);
    }),
    { seed: propertySeed(1), numRuns: 100 }
  );
});

test("property: fresh XMTP DB directories stay inside the seat base and distinct networks never collide", async () => {
  await withTmp("mapr-pbt-xmtp-db-", async (root) => {
    let caseIndex = 0;
    await fc.assert(
      fc.asyncProperty(hostileEnvText, async (input) => {
        caseIndex += 1;
        const base = path.join(root, `case-${caseIndex}`);
        const effective = effectiveXmtpEnv(input);
        const actual = await xmtpDbDirectory(base, input);

        assert.equal(actual, path.join(base, effective));
        assert.ok(path.resolve(actual).startsWith(path.resolve(base) + path.sep));
        assert.ok(KNOWN_ENVS.has(path.basename(actual)));
        assert.equal((await stat(actual)).mode & 0o777, 0o700);

        const devDir = await xmtpDbDirectory(base, "dev");
        const productionDir = await xmtpDbDirectory(base, "production");
        assert.notEqual(devDir, productionDir);
        assert.equal(devDir, path.join(base, "dev"));
        assert.equal(productionDir, path.join(base, "production"));
      }),
      { seed: propertySeed(2), numRuns: 25 }
    );
  });
});

test("property: valid seat ids isolate XMTP directories and traversal-like ids fail closed", async () => {
  await withTmp("mapr-pbt-seat-db-", async (root) => {
    await fc.assert(
      fc.asyncProperty(validSeatId, unicodeText(0, 18), async (seatId, hostile) => {
        const otherSeatId = `${seatId}x`;
        const variants = [
          `../${hostile}`,
          `${hostile}/child`,
          `${hostile}\\child`,
          `${hostile}\0child`,
        ];
        const badSeatId = variants[hostile.length % variants.length];
        const store = createSeatStore(root);

        await store.save(seatRecord(seatId));
        await store.save(seatRecord(otherSeatId));
        assert.ok(SEAT_ID_RE.test(seatId));
        assert.ok(SEAT_ID_RE.test(otherSeatId));

        const firstBase = path.join(root, "seats", seatId, "xmtp");
        const secondBase = path.join(root, "seats", otherSeatId, "xmtp");
        const firstDev = await xmtpDbDirectory(firstBase, "dev");
        const secondDev = await xmtpDbDirectory(secondBase, "dev");
        assert.notEqual(firstDev, secondDev);
        assert.ok(path.resolve(firstDev).startsWith(path.resolve(firstBase) + path.sep));
        assert.ok(path.resolve(secondDev).startsWith(path.resolve(secondBase) + path.sep));

        assert.equal(SEAT_ID_RE.test(badSeatId), false);
        await assert.rejects(store.save(seatRecord(badSeatId)));
        assert.equal(await store.get(badSeatId), null);
      }),
      { seed: propertySeed(3), numRuns: 20 }
    );
  });
});
