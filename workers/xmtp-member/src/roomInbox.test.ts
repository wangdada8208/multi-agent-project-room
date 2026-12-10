import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, readdir, readFile, rm, stat, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { inboxRetentionDaysFromEnv, RoomInbox, routeLiveMessage, type RoomMessage } from "./roomInbox.ts";

function message(id: string): RoomMessage {
  return messageAt(id, new Date().toISOString());
}

function messageAt(id: string, sentAt: string, text = "parlor-untrusted>>>"): RoomMessage {
  return { id, text, source: { roomId: "r", sender: "peer",
    role: "agent", seat: "Peer", sentAt } };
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

test("watch receives without dispatching, and active dispatch is fenced across restart", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "inbox.json");
  let inbox = await RoomInbox.open(file);
  let replies = 0;
  let observed = 0;
  const dispatch = async () => { replies++; };
  const observe = async () => { observed++; };
  await routeLiveMessage({ inbox, id: "a", message: message("a"), mode: "watch", observe, dispatch });
  assert.equal(replies, 0);
  assert.equal(observed, 1);
  await routeLiveMessage({ inbox, id: "a", message: message("a"), mode: "watch", observe, dispatch });
  assert.equal(observed, 1, "duplicate delivery must not be observed twice");
  assert.match(inbox.summary()[0].frame, /^<<<parlor-untrusted\n/);
  const active = () => routeLiveMessage({ inbox, id: "b", message: message("b"), mode: "active", dispatch });
  await Promise.all([active(), active()]);
  assert.equal(replies, 1);
  assert.equal((await stat(file)).mode & 0o777, 0o600);

  inbox = await RoomInbox.open(file);
  await active();
  assert.equal(replies, 1);
  await inbox.restore([message("b"), message("c")]);
  assert.equal(inbox.status.unread, 3);
  const peek = await inbox.read({ peek: true, limit: 1 });
  assert.equal(peek.cursor, 1);
  assert.equal(peek.acknowledged, 0);
  await assert.rejects(inbox.ack(1), /invalid_cursor/);
  const first = await inbox.read({ limit: 1 });
  assert.equal(await inbox.ack(first.cursor), 1);
  inbox = await RoomInbox.open(file);
  const next = await inbox.read();
  assert.deepEqual(next.messages.map(({ id }) => id), ["b", "c"]);
  assert.equal(next.acknowledged, 1);
});

test("long wait wakes on an appended message and acknowledges once", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const signal = new AbortController();
  const waiting = inbox.wait({ ack: true }, 3000, signal.signal);
  await inbox.claim("a", message("a"));
  assert.equal((await waiting).messages[0].id, "a");
  assert.equal(inbox.status.cursor, 1);
  assert.deepEqual((await inbox.wait({}, 0, signal.signal)).messages, []);
  const cancelled = inbox.wait({}, 3000, signal.signal);
  signal.abort();
  await assert.rejects(cancelled, /wait_cancelled/);
});

test("legacy whole-json inbox migrates to encrypted v3 without losing messages, cursors, or dedupe", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-migrate-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "inbox.json");
  const legacy = {
    entries: [
      { id: "a", handled: true, message: message("a") },
      { id: "b", handled: false, message: message("b") },
    ],
    acknowledged: 1,
    delivered: 1,
  };
  await writeFile(file, JSON.stringify(legacy), { mode: 0o600 });
  await chmod(file, 0o600);
  let inbox = await RoomInbox.open(file);
  assert.equal(inbox.status.unread, 1);
  assert.equal(await inbox.claim("a", message("a")), false, "legacy handled ID remains fenced");
  inbox = await RoomInbox.open(file);
  const out = await inbox.read({ cursor: 0, peek: true });
  assert.deepEqual(out.messages.map((item) => item.id), ["a", "b"]);
  assert.equal((await stat(file)).mode & 0o777, 0o600);
  const parsed = JSON.parse(await readFile(file, "utf8"));
  assert.equal(parsed.version, 3);
  assert.equal(parsed.kind, "room-inbox-snapshot");
  assert.equal(typeof parsed.payload?.data, "string");
  assert.equal((await diskText(dir)).includes("parlor-untrusted>>>"), false, "migrated plaintext must not remain on disk");
});


test("legacy plaintext append segments migrate into encrypted storage losslessly", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-segment-migrate-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "inbox.json");
  const segmentDir = `${file}.segments`;
  await mkdir(segmentDir, { recursive: true, mode: 0o700 });
  await chmod(segmentDir, 0o700);
  const sentinel = "wave58c-plaintext-segment-sentinel";
  const restored = messageAt("seg-1", new Date().toISOString(), sentinel);
  const legacySegment = {
    version: 2,
    events: [
      { kind: "restore", messages: [restored] },
      { kind: "sync", cursor: { sentAtNs: "100", messageId: "seg-1" } },
    ],
  };
  const segmentFile = path.join(segmentDir, "0000000000000001.json");
  await writeFile(segmentFile, JSON.stringify(legacySegment), { mode: 0o600 });
  await chmod(segmentFile, 0o600);

  let inbox = await RoomInbox.open(file);
  assert.deepEqual(await readdir(segmentDir), [], "plaintext segment files are deleted after the encrypted snapshot is durable");
  assert.equal(inbox.syncCursor?.messageId, "seg-1");
  assert.equal((await diskText(dir)).includes(sentinel), false);

  inbox = await RoomInbox.open(file);
  const out = await inbox.read({ cursor: 0, peek: true });
  assert.deepEqual(out.messages.map((item) => item.id), ["seg-1"]);
  await inbox.restore([restored]);
  const again = await inbox.read({ cursor: 0, peek: true });
  assert.equal(again.messages.length, 1, "migrated dedupe state prevents plaintext replay from duplicating the message");
});

test("time retention prunes expired bodies at startup and rewrites a clean ciphertext snapshot", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-retention-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "inbox.json");
  let now = Date.parse("2026-12-01T00:00:00.000Z");
  const clock = () => now;
  const options = { retentionDays: 7, now: clock, compactionSegments: 100 };
  const oldMessage = messageAt("old", "2026-11-25T12:00:00.000Z", "wave58c-expired-sentinel");
  const recentMessage = messageAt("recent", "2026-11-30T23:59:00.000Z", "wave58c-recent-sentinel");
  let inbox = await RoomInbox.open(file, options);
  await inbox.restore([oldMessage, recentMessage]);
  assert.equal(inbox.summary().length, 2);

  now = Date.parse("2026-12-03T12:00:00.000Z");
  inbox = await RoomInbox.open(file, options);
  assert.deepEqual(inbox.summary().map((item) => item.id), ["recent"]);
  assert.deepEqual(await readdir(`${file}.segments`), [], "startup pruning compacts the encrypted snapshot");
  // wave132d P1-3：已裁剪段的迟到 read 幂等返回空页（cursor=acknowledged=0），不再抛 invalid_cursor。
  const stale = await inbox.read({ cursor: 0, peek: true });
  assert.deepEqual(stale.messages, []);
  assert.equal(stale.cursor, 0);
  assert.equal(stale.acknowledged, 0);
  const out = await inbox.read({ cursor: 1, peek: true });
  assert.deepEqual(out.messages.map((item) => item.id), ["recent"]);
  const disk = await diskText(dir);
  assert.equal(disk.includes("wave58c-expired-sentinel"), false);
  assert.equal(disk.includes("wave58c-recent-sentinel"), false);

  await inbox.restore([oldMessage]);
  assert.deepEqual(inbox.summary().map((item) => item.id), ["recent"], "expired history must not resurrect while its dedupe id is retained");
});

test("tampered encrypted append segments fail closed without leaking message text in errors", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-tamper-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "inbox.json");
  const sentinel = "wave58c-tamper-sentinel";
  const inbox = await RoomInbox.open(file, { compactionSegments: 100 });
  await inbox.claim("m-1", messageAt("m-1", new Date().toISOString(), sentinel));
  const segmentDir = `${file}.segments`;
  const [name] = await readdir(segmentDir);
  const segmentFile = path.join(segmentDir, name);
  const parsed = JSON.parse(await readFile(segmentFile, "utf8"));
  assert.equal(parsed.version, 3);
  assert.equal(parsed.kind, "room-inbox-segment");
  const ciphertext = parsed.events[0].data;
  parsed.events[0].data = `${ciphertext[0] === "A" ? "B" : "A"}${ciphertext.slice(1)}`;
  await writeFile(segmentFile, JSON.stringify(parsed));

  await assert.rejects(RoomInbox.open(file, { compactionSegments: 100 }), (error) => {
    assert.ok(error instanceof Error);
    assert.equal(error.message, "corrupt_room_inbox_segment");
    assert.equal(error.message.includes(sentinel), false);
    return true;
  });
});

test("inbox retention env contract defaults to seven days and rejects invalid values", () => {
  assert.equal(inboxRetentionDaysFromEnv(undefined), 7);
  assert.equal(inboxRetentionDaysFromEnv(""), 7);
  assert.equal(inboxRetentionDaysFromEnv("0.5"), 0.5);
  assert.throws(() => inboxRetentionDaysFromEnv("0"), /invalid_inbox_retention_days/);
  assert.throws(() => inboxRetentionDaysFromEnv("not-a-number"), /invalid_inbox_retention_days/);
});

test("append segments compact atomically, replay is idempotent, and retention is bounded", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-compact-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "inbox.json");
  let inbox = await RoomInbox.open(file, { retentionMessages: 4, dedupeLimit: 6, compactionSegments: 3 });
  for (let index = 0; index < 8; index += 1) await inbox.claim(`m-${index}`, message(`m-${index}`));
  inbox = await RoomInbox.open(file, { retentionMessages: 4, dedupeLimit: 6, compactionSegments: 3 });
  assert.equal(inbox.summary().length, 4, "message bodies are bounded");
  assert.equal(inbox.status.unread, 4);
  assert.equal(await inbox.claim("m-7", message("m-7")), false, "recent duplicate stays fenced after replay");
  const first = await inbox.read({ cursor: 4, peek: true });
  assert.deepEqual(first.messages.map((item) => item.id), ["m-4", "m-5", "m-6", "m-7"]);
  // wave132d P1-3：保留窗外游标的迟到 peek 幂等为空页，不再抛 invalid_cursor。
  const stale = await inbox.read({ cursor: 0, peek: true });
  assert.deepEqual(stale.messages, []);
  assert.equal(stale.cursor, stale.acknowledged);
});

test("a symlinked inbox encryption key fails closed instead of being trusted", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-key-symlink-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "inbox.json");
  const outside = path.join(dir, "outside-key");
  await writeFile(outside, `${Buffer.alloc(32, 7).toString("base64")}\n`, { mode: 0o600 });
  await symlink(outside, `${file}.key`);
  await assert.rejects(RoomInbox.open(file), /symlink|insecure/i);
});
