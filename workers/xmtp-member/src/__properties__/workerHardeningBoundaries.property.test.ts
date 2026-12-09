import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { isSelfRemovalUpdate } from "../groupUpdates.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { RoomInbox, type RoomMessage } from "../roomInbox.ts";
import { roomTextForProcessing } from "../roomText.ts";
import { streamRestartDelayMs } from "../runtime/streamRestart.ts";
import { binaryText, hexText, PROPERTY_RUNS, propertySeed, unicodeText, withTmp } from "./propertyTestUtils.ts";

const INLINE_FRAME_PREFIX = "MAPRA1|";
const CHUNKED_FRAME_PREFIX = "MAPRA1C|";
const MAX_ATTACHMENT_FRAME_BYTES = 512 * 1024;
const FIXED_NOW = Date.parse("2026-12-01T00:00:00.000Z");
const VALID_ATTACHMENT_KEY = Buffer.alloc(32, 7).toString("base64url");
const VALID_ATTACHMENT_IV = Buffer.alloc(12, 3).toString("base64url");
const VALID_ATTACHMENT_CIPHERTEXT = Buffer.alloc(4 * 1024, 9).toString("base64url");
const VALID_ATTACHMENT_SHA256 = createHash("sha256").update(Buffer.from(VALID_ATTACHMENT_CIPHERTEXT, "base64url")).digest("hex");

const keyArb = hexText(24).map((hex) => `wave79cKey${hex}`);
const ciphertextArb = hexText(32).map((hex) => `wave79cCiphertext${hex}`);
const jitterArb = fc.oneof(
  fc.double({ min: 0, max: 1, noNaN: true }),
  fc.constantFrom(-0.5, 0, 0.25, 0.5, 0.999999, 1, 2)
);

const humanTextArb = fc.record({
  prefix: unicodeText(0, 20),
  suffix: unicodeText(0, 20),
  controls: binaryText(0, 24),
  nestedControlFrame: fc.boolean(),
}).map((parts) => {
  const nested = parts.nestedControlFrame
    ? 'MAPRA1|{"v":1,"kind":"encrypted-attachment","text":"nested-control-text"}'
    : "";
  return `${parts.prefix}${nested}${parts.controls}${parts.suffix}`;
});

function assertNoAttachmentMaterial(output: { text: string; hasAttachment: boolean }, key: string, ciphertext: string): void {
  assert.equal(output.text.includes(key), false);
  assert.equal(output.text.includes(ciphertext), false);
  const serialized = JSON.stringify(output);
  assert.equal(serialized.includes(key), false);
  assert.equal(serialized.includes(ciphertext), false);
}

function nestedAttachmentPayload(key: string, ciphertext: string, controls: string, depth: number): unknown {
  let nested: unknown = { ciphertext, controls };
  for (let layer = 0; layer < depth; layer += 1) {
    nested = { key, nested, controls };
  }
  return {
    id: "attachment-property",
    fileName: "receipt.pdf",
    mimeType: "application/pdf",
    byteSize: 128,
    envelope: {
      version: 1,
      ciphertextSizeBucket: 4 * 1024,
      ciphertextSha256: VALID_ATTACHMENT_SHA256,
      encryptedMetadata: { iv: VALID_ATTACHMENT_IV, ciphertext: VALID_ATTACHMENT_CIPHERTEXT },
    },
    key: VALID_ATTACHMENT_KEY,
    encryptedMetadata: { ciphertext, controls },
    nested,
  };
}

test("property: valid inline attachment frames expose only the human text while nested keys and ciphertext stay contained", () => {
  const inputArb = fc.record({
    humanText: humanTextArb,
    controls: binaryText(0, 32),
    depth: fc.integer({ min: 0, max: 5 }),
    key: keyArb,
    ciphertext: ciphertextArb,
  });

  fc.assert(
    fc.property(inputArb, (input) => {
      fc.pre(!input.humanText.includes(input.key) && !input.humanText.includes(input.ciphertext));
      const frame = `${INLINE_FRAME_PREFIX}${JSON.stringify({
        v: 1,
        kind: "encrypted-attachment",
        text: input.humanText,
        attachment: nestedAttachmentPayload(input.key, input.ciphertext, input.controls, input.depth),
      })}`;
      const output = roomTextForProcessing(frame);
      assert.deepEqual(output, { text: input.humanText, hasAttachment: true });
      assertNoAttachmentMaterial(output, input.key, input.ciphertext);
    }),
    { seed: propertySeed(150), numRuns: PROPERTY_RUNS }
  );
});

test("property: malformed inline attachment frames fail closed with no key or ciphertext passthrough", () => {
  const inputArb = fc.record({
    key: keyArb,
    ciphertext: ciphertextArb,
    controls: binaryText(0, 32),
    cutSeed: fc.integer({ min: 0, max: 100_000 }),
    truncate: fc.boolean(),
  });

  fc.assert(
    fc.property(inputArb, (input) => {
      const validPayload = JSON.stringify({
        v: 1,
        kind: "encrypted-attachment",
        text: "human text",
        attachment: nestedAttachmentPayload(input.key, input.ciphertext, input.controls, 3),
      });
      let payload: string;
      if (input.truncate) {
        const cut = 1 + (input.cutSeed % Math.max(1, validPayload.length - 1));
        payload = validPayload.slice(0, Math.min(cut, validPayload.length - 1));
      } else {
        const position = input.cutSeed % (validPayload.length + 1);
        payload = `${validPayload.slice(0, position)}\u0000raw-${input.controls}${validPayload.slice(position)}`;
      }
      const output = roomTextForProcessing(`${INLINE_FRAME_PREFIX}${payload}`);
      assert.deepEqual(output, { text: "", hasAttachment: true });
      assertNoAttachmentMaterial(output, input.key, input.ciphertext);
    }),
    { seed: propertySeed(151), numRuns: PROPERTY_RUNS }
  );
});

test("property: wrong-shape inline attachment frames never contribute room text", () => {
  const inputArb = fc.record({
    shape: fc.constantFrom("wrong-version", "wrong-kind", "primitive", "array", "textless", "non-string-text"),
    key: keyArb,
    ciphertext: ciphertextArb,
    controls: binaryText(0, 24),
  });

  fc.assert(
    fc.property(inputArb, (input) => {
      const base: Record<string, unknown> = {
        v: 1,
        kind: "encrypted-attachment",
        attachment: nestedAttachmentPayload(input.key, input.ciphertext, input.controls, 2),
      };
      let payload: unknown = base;
      if (input.shape === "wrong-version") payload = { ...base, v: 2, text: "wrong version text" };
      if (input.shape === "wrong-kind") payload = { ...base, kind: "plaintext", text: input.key };
      if (input.shape === "primitive") payload = `not-a-frame-${input.key}`;
      if (input.shape === "array") payload = [base, input.ciphertext];
      if (input.shape === "non-string-text") payload = { ...base, text: { value: input.key } };
      const output = roomTextForProcessing(`${INLINE_FRAME_PREFIX}${JSON.stringify(payload)}`);
      assert.deepEqual(output, { text: "", hasAttachment: true });
      assertNoAttachmentMaterial(output, input.key, input.ciphertext);
    }),
    { seed: propertySeed(152), numRuns: PROPERTY_RUNS }
  );
});

test("property: chunked attachment frames are dropped whole before parsing or reassembly", () => {
  const inputArb = fc.record({
    key: keyArb,
    ciphertext: ciphertextArb,
    controls: binaryText(0, 24),
    index: fc.integer({ min: 0, max: 64 }),
    paddingLength: fc.integer({ min: 0, max: 2048 }),
    malformed: fc.boolean(),
  });

  fc.assert(
    fc.property(inputArb, (input) => {
      let payload = JSON.stringify({
        v: 1,
        kind: "encrypted-attachment-chunk",
        attachmentId: `att-${input.key}`,
        index: input.index,
        ciphertext: `${input.ciphertext}${"x".repeat(input.paddingLength)}`,
        controls: input.controls,
      });
      if (input.malformed) payload = `${payload.slice(0, Math.max(1, payload.length - 1))}\u0000`;
      const output = roomTextForProcessing(`${CHUNKED_FRAME_PREFIX}${payload}`);
      assert.deepEqual(output, { text: "", hasAttachment: true });
      assertNoAttachmentMaterial(output, input.key, input.ciphertext);
    }),
    { seed: propertySeed(153), numRuns: PROPERTY_RUNS }
  );
});

function sizedInlineFrame(targetBytes: number, key: string, ciphertext: string, humanText: string): string {
  const basePayload = JSON.stringify({
    v: 1,
    kind: "encrypted-attachment",
    text: humanText,
    attachment: nestedAttachmentPayload(key, ciphertext, "", 0),
  });
  const padWrapper = ',"pad":"';
  const padSuffix = '"}';
  const padLength = targetBytes
    - Buffer.byteLength(INLINE_FRAME_PREFIX, "utf8")
    - Buffer.byteLength(basePayload, "utf8")
    - Buffer.byteLength(padWrapper + padSuffix, "utf8")
    + 1;
  assert.ok(padLength >= 0);
  const payload = `${basePayload.slice(0, -1)}${padWrapper}${"x".repeat(padLength)}${padSuffix}`;
  const frame = `${INLINE_FRAME_PREFIX}${payload}`;
  assert.equal(Buffer.byteLength(frame, "utf8"), targetBytes);
  return frame;
}

test("property: the attachment byte cap is exact and oversize frames fail closed", () => {
  const inputArb = fc.record({
    key: keyArb,
    ciphertext: ciphertextArb,
    humanText: unicodeText(0, 24),
    extraBytes: fc.integer({ min: 1, max: 256 }),
    atCap: fc.boolean(),
  });

  fc.assert(
    fc.property(inputArb, (input) => {
      fc.pre(!input.humanText.includes(input.key) && !input.humanText.includes(input.ciphertext));
      const target = input.atCap ? MAX_ATTACHMENT_FRAME_BYTES : MAX_ATTACHMENT_FRAME_BYTES + input.extraBytes;
      const output = roomTextForProcessing(sizedInlineFrame(target, input.key, input.ciphertext, input.humanText));
      assert.deepEqual(output, { text: input.atCap ? input.humanText : "", hasAttachment: true });
      assertNoAttachmentMaterial(output, input.key, input.ciphertext);
    }),
    { seed: propertySeed(154), numRuns: PROPERTY_RUNS }
  );
});

const inboxIdArb = fc.integer({ min: 8, max: 64 })
  .chain((length) => hexText(length))
  .filter((id) => /[a-f]/.test(id));

function toggleAlphaCase(value: string): string {
  return [...value].map((char) => {
    if (char >= "a" && char <= "z") return char.toUpperCase();
    if (char >= "A" && char <= "Z") return char.toLowerCase();
    return char;
  }).join("");
}

function lookalikeInboxId(self: string, kind: string, noise: string): string {
  let candidate: string;
  if (kind === "case") candidate = toggleAlphaCase(self);
  else if (kind === "prefix") candidate = `${noise || "x"}${self}`;
  else if (kind === "suffix") candidate = `${self}${noise || "x"}`;
  else if (kind === "substring") candidate = self.slice(1);
  else if (kind === "whitespace") candidate = ` ${self} `;
  else if (kind === "control") candidate = `${self}\u0000`;
  else candidate = `${self}\u200b`;
  return candidate === self ? `${self}x` : candidate;
}

const lookalikeArb = fc.record({
  kind: fc.constantFrom("case", "prefix", "suffix", "substring", "whitespace", "control", "zero-width"),
  noise: hexText(6),
});

test("property: exact local inboxId removal is recognized anywhere in removedInboxes", () => {
  fc.assert(
    fc.property(
      inboxIdArb,
      fc.array(lookalikeArb, { minLength: 0, maxLength: 6 }),
      fc.integer({ min: 0, max: 20 }),
      (self, lookalikes, positionSeed) => {
        const entries: unknown[] = lookalikes.map((item) => ({ inboxId: lookalikeInboxId(self, item.kind, item.noise) }));
        const position = positionSeed % (entries.length + 1);
        entries.splice(position, 0, { inboxId: self, extra: "metadata must not matter" });
        assert.equal(isSelfRemovalUpdate({ removedInboxes: entries }, self), true);
      }
    ),
    { seed: propertySeed(155), numRuns: PROPERTY_RUNS }
  );
});

test("property: case changes, substrings, forged shapes, and wrong keys never count as self removal", () => {
  const entryShapeArb = fc.constantFrom("plain", "boxed", "missing-key", "primitive", "nested-array", "null-prototype");
  const contentShapeArb = fc.constantFrom(
    "correct-array",
    "capital-key",
    "lowercase-key",
    "removed-string",
    "removed-null",
    "added-only",
    "nested-removed"
  );

  fc.assert(
    fc.property(
      inboxIdArb,
      fc.array(lookalikeArb, { minLength: 1, maxLength: 6 }),
      entryShapeArb,
      contentShapeArb,
      (self, lookalikes, entryShape, contentShape) => {
        const entries = lookalikes.map((item) => {
          const candidate = lookalikeInboxId(self, item.kind, item.noise);
          if (entryShape === "plain") return { inboxId: candidate };
          if (entryShape === "boxed") return { inboxId: new String(self) };
          if (entryShape === "missing-key") return { id: self };
          if (entryShape === "primitive") return self;
          if (entryShape === "nested-array") return [{ inboxId: self }];
          const entry: object = Object.create(null);
          Object.defineProperty(entry, "inboxId", {
            value: candidate,
            enumerable: true,
            writable: true,
            configurable: true,
          });
          return entry;
        });
        let content: unknown = { removedInboxes: entries };
        if (contentShape === "capital-key") content = { RemovedInboxes: entries };
        if (contentShape === "lowercase-key") content = { removedinboxes: entries };
        if (contentShape === "removed-string") content = { removedInboxes: self };
        if (contentShape === "removed-null") content = { removedInboxes: null };
        if (contentShape === "added-only") content = { addedInboxes: [{ inboxId: self }] };
        if (contentShape === "nested-removed") content = { removedInboxes: [entries] };
        assert.equal(isSelfRemovalUpdate(content, self), false);
      }
    ),
    { seed: propertySeed(156), numRuns: PROPERTY_RUNS }
  );
});

test("property: stream restart delay stays inside jittered exponential bounds and never exceeds the cap", () => {
  const inputArb = fc.record({
    failure: fc.oneof(
      fc.integer({ min: -32, max: 128 }),
      fc.integer({ min: 129, max: 10_000 }),
      fc.constant(Number.MAX_SAFE_INTEGER)
    ),
    randomValue: jitterArb,
    baseDelayMs: fc.integer({ min: 1, max: 10_000 }),
    capDelayMs: fc.integer({ min: 1, max: 120_000 }),
  });

  fc.assert(
    fc.property(inputArb, (input) => {
      const delay = streamRestartDelayMs(input.failure, () => input.randomValue, {
        baseDelayMs: input.baseDelayMs,
        capDelayMs: input.capDelayMs,
      });
      const exponential = Math.min(
        input.capDelayMs,
        input.baseDelayMs * 2 ** Math.max(0, input.failure - 1)
      );
      assert.ok(Number.isSafeInteger(delay));
      assert.ok(delay >= 1, `delay ${delay} below one`);
      assert.ok(delay <= input.capDelayMs, `delay ${delay} above cap ${input.capDelayMs}`);
      assert.ok(delay <= Math.max(1, exponential), `delay ${delay} above exponential bound ${exponential}`);
      assert.ok(delay >= Math.max(1, Math.floor(exponential * 0.5)), `delay ${delay} below jitter lower bound`);
    }),
    { seed: propertySeed(157), numRuns: PROPERTY_RUNS }
  );
});

test("property: equal jitter keeps stream backoff nondecreasing as failures grow", () => {
  fc.assert(
    fc.property(
      fc.integer({ min: 1, max: 1_000 }),
      fc.integer({ min: 0, max: 100 }),
      jitterArb,
      fc.integer({ min: 1, max: 10_000 }),
      fc.integer({ min: 1, max: 120_000 }),
      (failure, increment, randomValue, baseDelayMs, capDelayMs) => {
        const options = { baseDelayMs, capDelayMs };
        const first = streamRestartDelayMs(failure, () => randomValue, options);
        const second = streamRestartDelayMs(failure + increment, () => randomValue, options);
        assert.ok(first <= second, `${first} decreased to ${second}`);
      }
    ),
    { seed: propertySeed(158), numRuns: PROPERTY_RUNS }
  );
});

type OutboxOp =
  | { kind: "failure"; jitter: number }
  | { kind: "success" }
  | { kind: "advance"; ms: number };

const outboxOpArb: fc.Arbitrary<OutboxOp> = fc.oneof(
  fc.record({ kind: fc.constant("failure" as const), jitter: jitterArb }),
  fc.record({ kind: fc.constant("success" as const) }),
  fc.record({ kind: fc.constant("advance" as const), ms: fc.integer({ min: 0, max: 250 }) })
);

test("property: randomized outbox retry sequences preserve capped backoff, gating, and success reset", () => {
  const scenarioArb = fc.record({
    baseDelayMs: fc.integer({ min: 1, max: 2_000 }),
    capDelayMs: fc.integer({ min: 1, max: 30_000 }),
    startNow: fc.integer({ min: 0, max: 100_000 }),
    ops: fc.array(outboxOpArb, { minLength: 1, maxLength: 32 }),
  });

  fc.assert(
    fc.property(scenarioArb, (scenario) => {
      let now = scenario.startNow;
      let nextJitter = 0.5;
      let failures = 0;
      const policy = new OutboxRetryPolicy({
        now: () => now,
        random: () => nextJitter,
        baseDelayMs: scenario.baseDelayMs,
        capDelayMs: scenario.capDelayMs,
      });

      for (const op of scenario.ops) {
        if (op.kind === "advance") {
          now += op.ms;
          assert.equal(policy.canRun(), now >= policy.nextRetryAt());
          continue;
        }
        if (op.kind === "success") {
          policy.success();
          failures = 0;
          assert.equal(policy.nextRetryAt(), 0);
          assert.equal(policy.canRun(), true);
          continue;
        }

        failures += 1;
        nextJitter = op.jitter;
        const before = now;
        policy.failure();
        const retryAt = policy.nextRetryAt();
        const delay = retryAt - before;
        const exponential = Math.min(
          scenario.capDelayMs,
          scenario.baseDelayMs * 2 ** Math.max(0, failures - 1)
        );
        assert.ok(Number.isSafeInteger(delay));
        assert.ok(delay >= 1, `retry delay ${delay} below one`);
        assert.ok(delay <= scenario.capDelayMs, `retry delay ${delay} above cap`);
        assert.ok(delay <= Math.max(1, exponential), `retry delay ${delay} forgot the success reset`);
        assert.ok(delay >= Math.max(1, Math.floor(exponential * 0.5)), `retry delay ${delay} below jitter lower bound`);

        now = before + delay - 0.5;
        assert.equal(policy.canRun(), false);
        now = before + delay;
        assert.equal(policy.canRun(), true);
      }
    }),
    { seed: propertySeed(159), numRuns: PROPERTY_RUNS }
  );
});

type InboxOp =
  | { kind: "save"; refs: number[] }
  | { kind: "claim"; ref: number; withMessage: boolean }
  | { kind: "reload" };

type InboxModelEntry = {
  claimed: boolean;
  message?: RoomMessage;
};

const inboxOpArb: fc.Arbitrary<InboxOp> = fc.oneof(
  fc.record({
    kind: fc.constant("save" as const),
    refs: fc.array(fc.integer({ min: 0, max: 5 }), { minLength: 1, maxLength: 4 }),
  }),
  fc.record({
    kind: fc.constant("claim" as const),
    ref: fc.integer({ min: 0, max: 5 }),
    withMessage: fc.boolean(),
  }),
  fc.record({ kind: fc.constant("reload" as const) })
);

function inboxTaskId(index: number, token: string): string {
  return `inbound-task:wave79c-${index}-${token}`;
}

function inboxMessage(id: string, token: string, noise: string, index: number): RoomMessage {
  return {
    id,
    text: `before-${noise}-${token}-after`,
    source: {
      roomId: "room-wave79c",
      sender: `sender-${index}`,
      role: "agent",
      seat: "Peer",
      sentAt: new Date(FIXED_NOW).toISOString(),
    },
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

async function assertNoPlaintextSentinels(dir: string, tokens: string[]): Promise<void> {
  const disk = await diskText(dir);
  for (const token of tokens) {
    assert.equal(disk.includes(token), false, `plaintext inbox sentinel leaked: ${token}`);
  }
}

function framedText(frame: string): string {
  const payload: unknown = JSON.parse(frame.split("\n")[1]);
  if (!payload || typeof payload !== "object" || !("text" in payload) || typeof payload.text !== "string") {
    throw new Error("test frame did not contain text");
  }
  return payload.text;
}

test("property: randomized save reload and claim sequences keep inbound tasks at-most-once with ciphertext-only storage", async () => {
  const scenarioArb = fc.record({
    tokens: fc.array(hexText(12), { minLength: 6, maxLength: 6 }),
    noises: fc.array(unicodeText(0, 12), { minLength: 6, maxLength: 6 }),
    compactionSegments: fc.integer({ min: 1, max: 4 }),
    ops: fc.array(inboxOpArb, { minLength: 4, maxLength: 18 }),
  });

  await fc.assert(
    fc.asyncProperty(scenarioArb, async (scenario) => {
      await withTmp("mapr-wave79c-inbox-dedupe-", async (dir) => {
        const tokens = scenario.tokens.map((token, index) => `W79C${index}${token}Z`);
        const ids = tokens.map((token, index) => inboxTaskId(index, token));
        const messages = tokens.map((token, index) => inboxMessage(
          ids[index],
          token,
          scenario.noises[index],
          index
        ));
        const file = path.join(dir, "room-inbox.json");
        const options = {
          retentionDays: 7,
          retentionMessages: 100,
          dedupeLimit: 100,
          compactionSegments: scenario.compactionSegments,
          now: () => FIXED_NOW,
        };
        let inbox = await RoomInbox.open(file, options);
        const model = new Map<number, InboxModelEntry>();
        const successfulClaims = new Map<number, number>();

        for (const op of scenario.ops) {
          if (op.kind === "reload") {
            inbox = await RoomInbox.open(file, options);
          } else if (op.kind === "save") {
            const batch = op.refs.map((ref) => messages[ref]);
            await inbox.restore(batch);
            for (const ref of new Set(op.refs)) {
              if (!model.has(ref)) model.set(ref, { claimed: false, message: messages[ref] });
            }
          } else {
            const current = model.get(op.ref);
            const expectedFresh = current?.claimed !== true;
            const accepted = await inbox.claim(ids[op.ref], op.withMessage ? messages[op.ref] : undefined);
            assert.equal(accepted, expectedFresh, `claim state diverged for ${ids[op.ref]}`);
            if (expectedFresh) {
              successfulClaims.set(op.ref, (successfulClaims.get(op.ref) ?? 0) + 1);
              const message = current?.message ?? (op.withMessage ? messages[op.ref] : undefined);
              model.set(op.ref, { claimed: true, ...(message ? { message } : {}) });
            }
            assert.ok((successfulClaims.get(op.ref) ?? 0) <= 1, `inbound task ${ids[op.ref]} executed twice`);
          }
          await assertNoPlaintextSentinels(dir, tokens);
        }

        const reloaded = await RoomInbox.open(file, options);
        for (const [ref, entry] of model) {
          if (entry.claimed) {
            assert.equal(await reloaded.claim(ids[ref]), false, `claim for ${ids[ref]} did not survive reload`);
          }
        }
        const out = await reloaded.read({ cursor: 0, peek: true, limit: 100 });
        const actualTexts = new Map(out.messages.map((item) => [item.id, framedText(item.frame)]));
        let expectedMessageCount = 0;
        for (const [ref, entry] of model) {
          if (entry.message) {
            expectedMessageCount += 1;
            assert.equal(actualTexts.get(ids[ref]), entry.message.text);
          } else {
            assert.equal(actualTexts.has(ids[ref]), false);
          }
        }
        assert.equal(actualTexts.size, expectedMessageCount);
        assert.equal(reloaded.status.unread, expectedMessageCount);
        await assertNoPlaintextSentinels(dir, tokens);
      });
    }),
    { seed: propertySeed(160), numRuns: PROPERTY_RUNS }
  );
});
