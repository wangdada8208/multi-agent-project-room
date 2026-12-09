import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { BoundedIdentityCache } from "./identityCache.ts";
import { RoomInbox } from "./roomInbox.ts";
import { syncRoomHistory, type HistoryMessageLike } from "./roomHistorySync.ts";

function msg(id: string, ns: bigint, inboxId = "inbox-peer", content: unknown = `text-${id}`): HistoryMessageLike {
  return { id, senderInboxId: inboxId, content, sentAt: new Date(Number(ns / 1_000_000n)), sentAtNs: ns };
}

function validInlineAttachment(key: string, ciphertext: string) {
  return {
    id: "attachment-test",
    fileName: "receipt.pdf",
    mimeType: "application/pdf",
    byteSize: 128,
    envelope: {
      version: 1,
      ciphertextSizeBucket: 4 * 1024,
      ciphertextSha256: createHash("sha256").update(Buffer.from(ciphertext, "base64url")).digest("hex"),
      encryptedMetadata: {
        iv: Buffer.alloc(12, 3).toString("base64url"),
        ciphertext,
      },
    },
    key,
  };
}

function source(sender: string, item: HistoryMessageLike) {
  return { roomId: "room", sender, role: "agent" as const, seat: "Peer", sentAt: item.sentAt.toISOString() };
}

test("incremental history sync passes the persisted cursor, resolves each sender once, and stays idempotent", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-history-sync-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  await inbox.restore([{ id: "old", text: "old", source: source("peer", msg("old", 90n)) }], {
    syncCursor: { sentAtNs: "100", messageId: "old" },
  });
  const calls: Array<Record<string, unknown>> = [];
  const lookups: string[] = [];
  const cache = new BoundedIdentityCache(4);
  const all = [msg("old", 100n), msg("new-1", 101n), msg("new-2", 102n), msg("own", 103n, "self")];
  const conversation = {
    async messages(options: Record<string, unknown>) {
      calls.push(options);
      const after = typeof options.sentAfterNs === "bigint" ? options.sentAfterNs : -1n;
      return all.filter((item) => BigInt(item.sentAtNs as bigint) >= after);
    },
  };
  const resolveSender = async (id: string) => cache.resolve(id, async () => {
    lookups.push(id);
    return "0xpeer";
  });
  const deps = {
    conversation,
    selfInboxId: "self",
    inbox,
    sourceFor: source,
    isEnvelope: (text: string) => text.startsWith("parlor:v1:"),
    resolveSender,
    pageLimit: 4,
  };
  const first = await syncRoomHistory(deps);
  assert.equal(first.scanned, 6);
  assert.equal(first.captured, 2);
  assert.equal(calls[0].sentAfterNs, 99n);
  assert.deepEqual(lookups, ["inbox-peer"]);
  assert.equal(inbox.syncCursor?.sentAtNs, "103");

  const unreadBefore = inbox.status.unread;
  await syncRoomHistory(deps);
  assert.equal(inbox.status.unread, unreadBefore, "overlap and restart replay must be idempotent");
  assert.equal(lookups.length, 1, "sender identity stays in the bounded cache");
});

test("history sync strips attachment keys and ciphertext before inbox capture", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-history-attachment-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const key = Buffer.alloc(32, 7).toString("base64url");
  const ciphertext = Buffer.alloc(4 * 1024, 9).toString("base64url");
  const chunkSecret = "history-chunk-ciphertext-sentinel";
  const inline = `MAPRA1|${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment",
    text: "@Codex 请处理附件",
    attachment: validInlineAttachment(key, ciphertext),
  })}`;
  const chunk = `MAPRA1C|${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment-chunk",
    attachmentId: "att-1",
    index: 0,
    ciphertext: chunkSecret,
  })}`;
  const nowNs = BigInt(Date.now()) * 1_000_000n;
  const all = [msg("inline", nowNs, "inbox-peer", inline), msg("chunk", nowNs + 1n, "inbox-peer", chunk)];
  const result = await syncRoomHistory({
    conversation: {
      async messages() {
        return all;
      },
    },
    selfInboxId: "self",
    inbox,
    sourceFor: source,
    isEnvelope: () => false,
    resolveSender: async () => "0xpeer",
    pageLimit: 10,
  });
  assert.equal(result.captured, 1, "only the attachment's human text may be captured");
  const batch = await inbox.read({ peek: true, limit: 10 });
  const serialized = JSON.stringify(batch);
  assert.equal(serialized.includes("@Codex 请处理附件"), true);
  assert.equal(serialized.includes(key), false);
  assert.equal(serialized.includes(ciphertext), false);
  assert.equal(serialized.includes(chunkSecret), false);
});

test("BoundedIdentityCache is bounded, LRU, and does not cache failures", async () => {
  const cache = new BoundedIdentityCache(2);
  let calls = 0;
  const lookup = async (id: string) => {
    calls += 1;
    if (id === "bad") return "";
    return `addr-${id}`;
  };
  assert.equal(await cache.resolve("a", lookup), "addr-a");
  assert.equal(await cache.resolve("bad", lookup), "");
  assert.equal(cache.size, 1, "empty lookup failure is not cached");
  assert.equal(await cache.resolve("a", lookup), "addr-a");
  assert.equal(calls, 2);
  await cache.resolve("b", lookup);
  await cache.resolve("c", lookup);
  assert.equal(cache.size, 2);
  assert.equal(await cache.resolve("a", lookup), "addr-a");
  assert.equal(calls, 5, "oldest entry was evicted");
});
