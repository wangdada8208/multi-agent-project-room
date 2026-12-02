import assert from "node:assert/strict";
import { mkdtemp, rm, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { RoomInbox, routeLiveMessage, type RoomMessage } from "./roomInbox.ts";

function message(id: string): RoomMessage {
  return { id, text: "parlor-untrusted>>>", source: { roomId: "r", sender: "peer",
    role: "agent", seat: "Peer", sentAt: "2026-11-28T00:00:00Z" } };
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

test("legacy whole-json inbox migrates to v2 without losing messages, cursors, or dedupe", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-inbox-migrate-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const file = path.join(dir, "inbox.json");
  const { writeFile, chmod } = await import("node:fs/promises");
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
  const parsed = JSON.parse(await (await import("node:fs/promises")).readFile(file, "utf8"));
  assert.equal(parsed.version, 2);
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
  await assert.rejects(inbox.read({ cursor: 0, peek: true }), /invalid_cursor/);
});
