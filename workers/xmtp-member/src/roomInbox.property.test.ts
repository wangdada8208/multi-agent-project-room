import assert from "node:assert/strict";
import { chmod, copyFile, mkdir, readdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { RoomInbox, type RoomMessage } from "./roomInbox.ts";
import { PROPERTY_RUNS, hexText, propertySeed, unicodeText, withTmp } from "./__properties__/propertyTestUtils.ts";

const FIXED_NOW = Date.parse("2026-12-01T00:00:00.000Z");
const MS_PER_HOUR = 60 * 60 * 1000;
const MS_PER_DAY = 24 * MS_PER_HOUR;
const RETENTION_DAYS = 7;

type RawSpec = {
  idSuffix: string;
  tokenA: string;
  tokenB: string;
  prefix: string;
  suffix: string;
  senderSuffix: string;
  paddingLength: number;
  ageHours: number;
  role: "agent" | "human" | "unknown";
  useSeat: boolean;
  useVerifiedOwner: boolean;
};

type MessageSpec = {
  id: string;
  token: string;
  text: string;
  sentAt: string;
  sender: string;
  role: "agent" | "human" | "unknown";
  roomId: string;
  seat?: string;
  verifiedOwner?: string;
};

type LiveOp = {
  kind: "claim" | "restore";
  spec: MessageSpec;
};

const rawSpecArbitrary: fc.Arbitrary<RawSpec> = fc.record({
  idSuffix: hexText(8),
  tokenA: hexText(10),
  tokenB: hexText(5),
  prefix: unicodeText(0, 14),
  suffix: unicodeText(0, 14),
  senderSuffix: hexText(6),
  paddingLength: fc.integer({ min: 0, max: 700 }),
  ageHours: fc.integer({ min: -24, max: 240 }),
  role: fc.constantFrom("agent" as const, "human" as const, "unknown" as const),
  useSeat: fc.boolean(),
  useVerifiedOwner: fc.boolean(),
});

const liveOpInputArbitrary = fc.record({
  kind: fc.constantFrom("claim" as const, "restore" as const),
  raw: rawSpecArbitrary,
});

function toSpec(raw: RawSpec, group: string, index: number, forcedAgeHours?: number): MessageSpec {
  const ageHours = forcedAgeHours ?? raw.ageHours;
  const token = `W61B-${raw.tokenA}-_${raw.tokenB}~`;
  const text = `${raw.prefix}${token}${raw.suffix}${"x".repeat(raw.paddingLength)}`;
  const sender = `sender-${raw.senderSuffix}-${raw.prefix}`;
  return {
    id: `${group}-${index}-${raw.idSuffix}`,
    token,
    text,
    sentAt: new Date(FIXED_NOW - ageHours * MS_PER_HOUR).toISOString(),
    sender,
    role: raw.role,
    roomId: `room-${group}`,
    ...(raw.useSeat ? { seat: `seat-${raw.senderSuffix}` } : {}),
    ...(raw.useVerifiedOwner && raw.role === "human" ? { verifiedOwner: sender } : {}),
  };
}

function toRoomMessage(spec: MessageSpec): RoomMessage {
  return {
    id: spec.id,
    text: spec.text,
    source: {
      sender: spec.sender,
      role: spec.role,
      roomId: spec.roomId,
      sentAt: spec.sentAt,
      ...(spec.seat === undefined ? {} : { seat: spec.seat }),
    },
    ...(spec.verifiedOwner === undefined ? {} : { verifiedOwner: spec.verifiedOwner }),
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

function framePayload(frame: string): {
  text: string;
  sender: string;
  role: "agent" | "human" | "unknown";
  roomId: string;
  sentAt: string;
  seat: string;
} {
  const payload = JSON.parse(frame.split("\n")[1]) as {
    text?: unknown;
    sender?: unknown;
    role?: unknown;
    roomId?: unknown;
    sentAt?: unknown;
    seat?: unknown;
  };
  assert.equal(typeof payload.text, "string");
  assert.equal(typeof payload.sender, "string");
  assert.equal(typeof payload.roomId, "string");
  assert.equal(typeof payload.sentAt, "string");
  assert.ok(payload.role === "agent" || payload.role === "human" || payload.role === "unknown");
  return {
    text: payload.text as string,
    sender: payload.sender as string,
    role: payload.role,
    roomId: payload.roomId as string,
    sentAt: payload.sentAt as string,
    seat: typeof payload.seat === "string" ? payload.seat : "",
  };
}

function retained(spec: MessageSpec): boolean {
  return Date.parse(spec.sentAt) >= FIXED_NOW - RETENTION_DAYS * MS_PER_DAY;
}

async function writeLegacyV1Snapshot(file: string, messages: RoomMessage[]): Promise<void> {
  const legacy = {
    entries: messages.map((message, index) => ({
      id: message.id,
      handled: index % 2 === 0,
      message,
    })),
    acknowledged: 0,
    delivered: 0,
  };
  await writeFile(file, JSON.stringify(legacy), { mode: 0o600 });
  await chmod(file, 0o600);
}

async function writeLegacyV2Segment(segmentFile: string, messages: RoomMessage[]): Promise<void> {
  const segment = {
    version: 2,
    events: [{ kind: "restore", messages }],
  };
  await mkdir(path.dirname(segmentFile), { recursive: true, mode: 0o700 });
  await chmod(path.dirname(segmentFile), 0o700);
  await writeFile(segmentFile, JSON.stringify(segment), { mode: 0o600 });
  await chmod(segmentFile, 0o600);
}

test("property: mixed v1/v2 plaintext and v3 ciphertext round-trip losslessly inside the seven-day window with zero plaintext at rest", async () => {
  const scenarioArbitrary = fc.record({
    v1First: rawSpecArbitrary,
    v1Tail: fc.array(rawSpecArbitrary, { minLength: 0, maxLength: 1 }),
    v2: fc.array(rawSpecArbitrary, { minLength: 1, maxLength: 2 }),
    v3Pre: rawSpecArbitrary,
    liveOps: fc.array(liveOpInputArbitrary, { minLength: 1, maxLength: 5 }),
  }).map((raw) => {
    const v1 = [toSpec(raw.v1First, "v1", 0, 0), ...raw.v1Tail.map((spec, index) => toSpec(spec, "v1", index + 1))];
    const v2 = raw.v2.map((spec, index) => toSpec(spec, "v2", index));
    const v3Pre = toSpec(raw.v3Pre, "v3pre", 0);
    const liveOps: LiveOp[] = raw.liveOps.map((op, index) => ({
      kind: op.kind,
      spec: toSpec(op.raw, `live-${op.kind}`, index),
    }));
    return { v1, v2, v3Pre, liveOps };
  });

  await fc.assert(
    fc.asyncProperty(scenarioArbitrary, async ({ v1, v2, v3Pre, liveOps }) => {
      await withTmp("mapr-w61b-inbox-roundtrip-", async (dir) => {
        const file = path.join(dir, "inbox.json");
        const segmentDir = `${file}.segments`;
        const options = {
          retentionDays: RETENTION_DAYS,
          retentionMessages: 100,
          dedupeLimit: 200,
          compactionSegments: 100,
          now: () => FIXED_NOW,
        };

        const seed = await RoomInbox.open(file, options);
        await seed.claim("w61b-numbering-sacrifice");
        await seed.claim(v3Pre.id, toRoomMessage(v3Pre));
        await rm(path.join(segmentDir, "0000000000000001.json"), { force: true });
        await writeLegacyV2Segment(path.join(segmentDir, "0000000000000001.json"), v2.map(toRoomMessage));
        await writeLegacyV1Snapshot(file, v1.map(toRoomMessage));

        const migrated = await RoomInbox.open(file, options);
        for (const op of liveOps) {
          if (op.kind === "claim") await migrated.claim(op.spec.id, toRoomMessage(op.spec));
          else await migrated.restore([toRoomMessage(op.spec)]);
        }

        const reloaded = await RoomInbox.open(file, options);
        const out = await reloaded.read({ cursor: 0, peek: true, limit: 100 });
        const actual = out.messages.map((item) => ({ id: item.id, payload: framePayload(item.frame) }));
        const insertionOrder = [...v1, ...v2, v3Pre, ...liveOps.map((op) => op.spec)];
        const expected = insertionOrder.filter(retained);
        const expired = insertionOrder.filter((spec) => !retained(spec));

        assert.deepEqual(actual.map((item) => item.id), expected.map((spec) => spec.id));
        assert.deepEqual(actual.map((item) => item.payload.text), expected.map((spec) => spec.text));
        assert.deepEqual(actual.map((item) => item.payload.sentAt), expected.map((spec) => spec.sentAt));
        assert.deepEqual(actual.map((item) => item.payload.sender), expected.map((spec) => spec.sender));
        assert.deepEqual(actual.map((item) => item.payload.role), expected.map((spec) => spec.role));
        assert.deepEqual(actual.map((item) => item.payload.roomId), expected.map((spec) => spec.roomId));
        assert.deepEqual(actual.map((item) => item.payload.seat), expected.map((spec) => spec.seat ?? ""));
        assert.equal(new Set(actual.map((item) => item.id)).size, actual.length);
        for (const spec of expired) assert.equal(actual.some((item) => item.id === spec.id), false);

        const disk = await diskText(dir);
        for (const spec of insertionOrder) {
          assert.equal(disk.includes(spec.token), false, `plaintext token leaked for ${spec.id}`);
        }
      });
    }),
    { seed: propertySeed(140), numRuns: PROPERTY_RUNS }
  );
});

function mutateBase64(encoded: string, positionSeed: number): string {
  const unpadded = encoded.replace(/=+$/, "");
  const meaningfulChars = Math.max(1, unpadded.length - (unpadded.length === encoded.length ? 0 : 1));
  const position = positionSeed % meaningfulChars;
  const replacement = encoded[position] === "A" ? "B" : "A";
  return `${encoded.slice(0, position)}${replacement}${encoded.slice(position + 1)}`;
}

type EncryptedPayloadJson = {
  data?: unknown;
  iv?: unknown;
  tag?: unknown;
};

function mutateEncryptedField(payload: EncryptedPayloadJson | undefined, field: "data" | "iv" | "tag", positionSeed: number): void {
  assert.ok(payload);
  const current = payload[field];
  assert.equal(typeof current, "string");
  if (typeof current === "string") payload[field] = mutateBase64(current, positionSeed);
}

test("property: one-byte ciphertext, IV, tag, AAD, or cross-room tampering fails closed", async () => {
  await fc.assert(
    fc.asyncProperty(
      rawSpecArbitrary,
      fc.constantFrom(
        "snapshot-ciphertext" as const,
        "snapshot-iv" as const,
        "snapshot-tag" as const,
        "segment-ciphertext" as const,
        "segment-iv" as const,
        "segment-tag" as const,
        "segment-aad-name" as const,
        "cross-room-segment" as const,
      ),
      fc.integer({ min: 0, max: 100_000 }),
      async (raw, tamperKind, positionSeed) => {
        await withTmp("mapr-w61b-inbox-tamper-", async (dir) => {
          const spec = toSpec(raw, "tamper", 0, 0);
          const victimFile = path.join(dir, "room-a", "inbox.json");
          const inSnapshot = tamperKind.startsWith("snapshot-");
          const options = {
            retentionDays: RETENTION_DAYS,
            compactionSegments: inSnapshot ? 1 : 100,
            now: () => FIXED_NOW,
          };
          const victim = await RoomInbox.open(victimFile, options);
          await victim.claim(spec.id, toRoomMessage(spec));

          if (inSnapshot) {
            const parsed = JSON.parse(await readFile(victimFile, "utf8")) as { payload?: EncryptedPayloadJson };
            const field = tamperKind === "snapshot-ciphertext" ? "data" : tamperKind === "snapshot-iv" ? "iv" : "tag";
            mutateEncryptedField(parsed.payload, field, positionSeed);
            await writeFile(victimFile, JSON.stringify(parsed), { mode: 0o600 });
            await chmod(victimFile, 0o600);
          } else {
            const victimSegmentDir = `${victimFile}.segments`;
            const [victimSegmentName] = await readdir(victimSegmentDir);
            assert.equal(victimSegmentName, "0000000000000001.json");
            const victimSegmentFile = path.join(victimSegmentDir, victimSegmentName);
            if (tamperKind === "segment-aad-name") {
              await rename(victimSegmentFile, path.join(victimSegmentDir, "0000000000000009.json"));
            } else if (tamperKind === "cross-room-segment") {
              const donorSpec = toSpec(raw, "donor", 0, 0);
              const donorFile = path.join(dir, "room-b", "inbox.json");
              const donor = await RoomInbox.open(donorFile, { ...options, compactionSegments: 100 });
              await donor.claim(donorSpec.id, toRoomMessage(donorSpec));
              await copyFile(path.join(`${donorFile}.segments`, "0000000000000001.json"), victimSegmentFile);
              await chmod(victimSegmentFile, 0o600);
            } else {
              const parsed = JSON.parse(await readFile(victimSegmentFile, "utf8")) as { events?: EncryptedPayloadJson[] };
              const field = tamperKind === "segment-ciphertext" ? "data" : tamperKind === "segment-iv" ? "iv" : "tag";
              mutateEncryptedField(parsed.events?.[0], field, positionSeed);
              await writeFile(victimSegmentFile, JSON.stringify(parsed), { mode: 0o600 });
              await chmod(victimSegmentFile, 0o600);
            }
          }

          // wave132d P0-1：带既有密钥的快照 GCM 认证失败统一归为 inbox_key_mismatch
          // （覆盖篡改与换键两种情形，仍 fail-closed 且不泄露正文）；段失败保持 corrupt 段码。
          const expectedError = inSnapshot ? "inbox_key_mismatch" : "corrupt_room_inbox_segment";
          await assert.rejects(RoomInbox.open(victimFile, options), (error) => {
            assert.ok(error instanceof Error);
            assert.equal(error.message, expectedError);
            assert.equal(error.message.includes(spec.token), false);
            return true;
          });
          assert.equal((await diskText(dir)).includes(spec.token), false);
        });
      }
    ),
    { seed: propertySeed(141), numRuns: PROPERTY_RUNS }
  );
});
