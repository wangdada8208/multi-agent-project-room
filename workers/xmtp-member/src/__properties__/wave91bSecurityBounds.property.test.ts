import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chmod, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { GmailReceiptConnector } from "../connectors/gmailReceipt.ts";
import { isValidAgentRegisterChallengeMessage } from "../inviteRegistration.ts";
import { createLocalLoop, loadLoopState, saveLoopState } from "../localLoop.ts";
import { RoomInbox } from "../roomInbox.ts";
import { syncRoomHistory, type HistoryMessageLike } from "../roomHistorySync.ts";
import { ethAddress, hexText, PROPERTY_RUNS, propertySeed, stringOf, unicodeText, withTmp } from "./propertyTestUtils.ts";

const safeTokenText = stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"), { minLength: 1, maxLength: 32 });
const challengeExpiry = "2099-01-01T00:00:00Z";

function canonicalChallenge(token: string, address: string, nonce: string): string {
  return [
    "MAPR-XP1",
    "action: invite-agent-register",
    `resource: ${token}`,
    `address: ${address}`,
    `nonce: ${nonce}`,
    `expires_at: ${challengeExpiry}`,
  ].join("\n");
}

test("property: pairing challenge validation is exactly the canonical bound message", () => {
  const inputArb = fc.record({
    token: safeTokenText,
    nonce: safeTokenText,
    address: ethAddress(),
    useCanonical: fc.boolean(),
    lines: fc.array(unicodeText(0, 30), { minLength: 6, maxLength: 6 }),
  });
  fc.assert(
    fc.property(inputArb, ({ token, nonce, address, useCanonical, lines }) => {
      const expected = canonicalChallenge(token, address, nonce);
      const message = useCanonical ? expected : lines.join("\n");
      assert.equal(
        isValidAgentRegisterChallengeMessage(message, { token, address, nonce }),
        message === expected,
      );
    }),
    { seed: propertySeed(191), numRuns: PROPERTY_RUNS },
  );
});

async function fetchReceiptAttachment(bytes: Uint8Array, declaredSize: number) {
  return withTmp("wave91b-gmail-", async (dir) => {
    const credentialPath = path.join(dir, "token.json");
    await writeFile(credentialPath, JSON.stringify({ access_token: "mock-token" }), { mode: 0o600 });
    await chmod(credentialPath, 0o600);
    const encoded = Buffer.from(bytes).toString("base64url");
    const fetchImpl = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/attachments/")) return Response.json({ data: encoded, size: declaredSize });
      if (url.includes("/messages?")) return Response.json({ messages: [{ id: "msg-1" }] });
      return Response.json({
        id: "msg-1",
        internalDate: "1790851200000",
        payload: {
          headers: [{ name: "Subject", value: "receipt" }],
          parts: [{ filename: "receipt.pdf", body: { attachmentId: "att-1", size: declaredSize } }],
        },
      });
    }) as typeof fetch;
    const connector = new GmailReceiptConnector({ credentialPath, fetchImpl });
    return connector.fetch("email.receipt", { query: "receipt", date_from: "2026-10-01", date_to: "2026-10-10" });
  });
}

test("property: Gmail attachment bytes must decode strictly and match every declared size", async () => {
  const inputArb = fc.record({
    bytes: fc.uint8Array({ minLength: 1, maxLength: 96 }),
    delta: fc.integer({ min: 1, max: 16 }),
    shrink: fc.boolean(),
  });
  await fc.assert(
    fc.asyncProperty(inputArb, async ({ bytes, delta, shrink }) => {
      const correct = await fetchReceiptAttachment(bytes, bytes.length);
      assert.equal(correct.attachment_sha256, createHash("sha256").update(bytes).digest("hex"));
      const wrongSize = bytes.length + (shrink && bytes.length > delta ? -delta : delta);
      fc.pre(wrongSize !== bytes.length && wrongSize >= 0);
      await assert.rejects(fetchReceiptAttachment(bytes, wrongSize), /attachment/i);
    }),
    { seed: propertySeed(192), numRuns: PROPERTY_RUNS },
  );
});

function historyMessage(id: string, ns: bigint, content: string): HistoryMessageLike {
  return { id, senderInboxId: "inbox-peer", content, sentAt: new Date(Number(ns / 1_000_000n)), sentAtNs: ns };
}

test("property: history sync never persists attachment keys ciphertext or chunks under duplicates and reordering", async () => {
  const inputArb = fc.record({
    key: hexKey("key"),
    ciphertext: hexKey("cipher"),
    chunk: hexKey("chunk"),
    humanText: unicodeText(1, 32),
    normalText: unicodeText(1, 32),
    duplicate: fc.boolean(),
    reverse: fc.boolean(),
  });
  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      fc.pre(!input.humanText.includes(input.key) && !input.humanText.includes(input.ciphertext));
      await withTmp("wave91b-history-", async (dir) => {
        const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
        const inline = `MAPRA1|${JSON.stringify({
          v: 1,
          kind: "encrypted-attachment",
          text: input.humanText,
          attachment: {
            id: "history-attachment",
            fileName: "receipt.pdf",
            mimeType: "application/pdf",
            byteSize: 128,
            envelope: {
              version: 1,
              ciphertextSizeBucket: 4 * 1024,
              ciphertextSha256: createHash("sha256").update(Buffer.alloc(4 * 1024, 9)).digest("hex"),
              encryptedMetadata: {
                iv: Buffer.alloc(12, 3).toString("base64url"),
                ciphertext: Buffer.alloc(4 * 1024, 9).toString("base64url"),
              },
            },
            key: Buffer.alloc(32, 7).toString("base64url"),
            nestedSecretProbe: { key: input.key, encryptedMetadata: { ciphertext: input.ciphertext } },
          },
        })}`;
        const chunk = `MAPRA1C|${JSON.stringify({
          v: 1,
          kind: "encrypted-attachment-chunk",
          attachmentId: "att-1",
          index: 0,
          ciphertext: input.chunk,
        })}`;
        const baseNs = BigInt(Date.now()) * 1_000_000n;
        let items = [
          historyMessage("inline", baseNs, inline),
          historyMessage("chunk", baseNs + 1n, chunk),
          historyMessage("plain", baseNs + 2n, input.normalText),
        ];
        if (input.duplicate) items = items.flatMap((item) => [item, item]);
        if (input.reverse) items.reverse();
        const syncInput: Parameters<typeof syncRoomHistory>[0] = {
          conversation: { messages: async () => items },
          selfInboxId: "self",
          inbox,
          sourceFor: (sender, item) => ({ roomId: "room", sender, role: "agent", sentAt: item.sentAt.toISOString() }),
          isEnvelope: () => false,
          resolveSender: async () => "0xpeer",
          pageLimit: 500,
        };
        if (input.reverse) {
          await assert.rejects(syncRoomHistory(syncInput), /invalid_history_message_order/);
          assert.equal(inbox.status.unread, 0, "out-of-order pages fail closed before capture");
          return;
        }
        const result = await syncRoomHistory(syncInput);
        const batch = await inbox.read({ peek: true, limit: 100 });
        const serialized = JSON.stringify(batch);
        assert.equal(serialized.includes(input.key), false);
        assert.equal(serialized.includes(input.ciphertext), false);
        assert.equal(serialized.includes(input.chunk), false);
        assert.equal(serialized.includes(input.humanText), true);
        assert.equal(result.captured, 2, "duplicate deliveries and attachment chunks must not add extra inbox entries");
      });
    }),
    { seed: propertySeed(193), numRuns: PROPERTY_RUNS },
  );
});

function hexKey(label: string) {
  return hexText(12).map((hex) => `${label}-${hex}`);
}

test("property: loop state persistence keeps every random valid state private and readable back", async () => {
  const inputArb = fc.record({
    participants: fc.array(unicodeText(1, 16), { minLength: 0, maxLength: 4 }),
    selfName: unicodeText(1, 20),
    turns: fc.integer({ min: 0, max: 20 }),
    agentChain: fc.integer({ min: 0, max: 20 }),
  });
  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      await withTmp("wave91b-loop-", async (dir) => {
        const file = path.join(dir, "loop.json");
        const state = {
          ...createLocalLoop({ participants: input.participants, selfName: input.selfName }),
          turnIndex: input.turns,
          turnsSeen: input.turns,
          agentChain: input.agentChain,
        };
        await saveLoopState(file, state);
        assert.equal((await stat(file)).mode & 0o777, 0o600);
        assert.deepEqual(await loadLoopState(file), state);
      });
    }),
    { seed: propertySeed(194), numRuns: PROPERTY_RUNS },
  );
});
