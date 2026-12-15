import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { AsyncLocalStorage } from "node:async_hooks";
import { mkdtemp, readdir, readFile, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { ConsentQueue } from "../consentQueue.ts";
import { normalizePolicy } from "../policy.ts";
import { RoomInbox } from "../roomInbox.ts";
import { GroupMemberCache } from "../senderPolicy.ts";
import { createLocalLoop, type LocalLoopState } from "../localLoop.ts";
import { createRoomEventRuntime, type RoomEventContext } from "./roomEvents.ts";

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

const A = "0x1111111111111111111111111111111111111111";
const B = "0x2222222222222222222222222222222222222222";

async function diskText(root: string): Promise<string> {
  let out = "";
  for (const entry of await readdir(root, { withFileTypes: true })) {
    const full = path.join(root, entry.name);
    if (entry.isDirectory()) out += await diskText(full);
    else if (entry.isFile()) out += await readFile(full, "utf8");
  }
  return out;
}

test("room runtime strips attachment secrets before inbox capture and model prompt", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "room-events-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const prompts: string[] = [];
  const sent: string[] = [];
  const key = Buffer.alloc(32, 7).toString("base64url");
  const ciphertext = Buffer.alloc(4 * 1024, 9).toString("base64url");
  const loop = createLocalLoop({ participants: [], selfName: "Codex" });
  const operation = new AsyncLocalStorage<AbortSignal>();
  const runtime = createRoomEventRuntime<RoomEventContext>({
    selfAddress: B,
    access: { mode: "active", caps: new Set(["send"]) },
    captureRoom: true,
    roomSeat: true,
    activeGroupId: () => "group-1",
    allowedSenders: [],
    dmHandoffEnabled: false,
    dmHandoffSenders: [],
    allowGroupMembers: true,
    groupMembers: new GroupMemberCache(),
    revokedStore: { has: () => false, remove: async () => {} } as never,
    writeLedger: async () => {},
    config: { selfName: "Codex", hubRoomId: "room-1" },
    seatPeerAddresses: new Set(),
    seatPeerNames: () => [],
    roomInbox: () => inbox,
    loopState: () => loop,
    setLoopState: (next: LocalLoopState) => Object.assign(loop, next),
    statePath: path.join(dir, "loop.json"),
    seatUnavailable: () => false,
    seatSignal: () => new AbortController().signal,
    operation,
    operationSignal: () => new AbortController().signal,
    messageSource: (sender, roomId, sentAt) => ({ sender, role: "unknown", roomId, sentAt: sentAt.toISOString() }),
    envelopeDeps: {
      selfAddress: B,
      policy: normalizePolicy({}),
      queue: new ConsentQueue(path.join(dir, "consents.json")),
      send: async () => {},
      appendLedger: async () => {},
      storeDisclosure: async () => true,
      now: () => new Date(),
    },
    complete: async (prompt) => { prompts.push(prompt); return "已处理"; },
    hubRoomSettings: () => null,
    ownerNotesPath: path.join(dir, "notes.jsonl"),
    emitWorkState: () => {},
  });
  const frame = `MAPRA1|${JSON.stringify({
    v: 1, kind: "encrypted-attachment", text: "@Codex 请处理附件",
    attachment: validInlineAttachment(key, ciphertext),
  })}`;
  runtime.enqueue({
    conversation: {
      id: "group-1", isActive: true,
      members: async () => [{ accountIdentifiers: [{ identifier: A }] }],
      sendText: async (text: string) => { sent.push(text); },
    },
    isGroup: () => true,
    getSenderAddress: async () => A,
    message: { id: "m1", content: frame, sentAt: new Date("2026-12-05T00:00:00Z") },
  });
  const chunkCiphertext = `room-chunk-ciphertext-${"x".repeat(160 * 1024)}`;
  runtime.enqueue({
    conversation: {
      id: "group-1", isActive: true,
      members: async () => [{ accountIdentifiers: [{ identifier: A }] }],
      sendText: async (text: string) => { sent.push(text); },
    },
    isGroup: () => true,
    getSenderAddress: async () => A,
    message: {
      id: "m2",
      content: `MAPRA1C|${JSON.stringify({ v: 1, kind: "encrypted-attachment-chunk", attachmentId: "att-1", index: 0, ciphertext: chunkCiphertext })}`,
      sentAt: new Date("2026-12-05T00:00:01Z"),
    },
  });
  await runtime.inbound();
  assert.equal(prompts.length, 1);
  assert.equal(sent.length, 1);
  const boundary = `${prompts.join("\n")}\n${await diskText(dir)}`;
  assert.equal(boundary.includes(key), false);
  assert.equal(boundary.includes(ciphertext), false);
  assert.equal(boundary.includes(chunkCiphertext), false);
  assert.equal(boundary.includes("@Codex 请处理附件"), true);
  runtime.enqueue({
    conversation: {
      id: "group-1", isActive: true,
      members: async () => [{ accountIdentifiers: [{ identifier: A }] }],
      sendText: async () => { throw new Error("send failed"); },
    },
    isGroup: () => true,
    getSenderAddress: async () => A,
    message: { id: "failed-send", content: "@Codex next", sentAt: new Date() },
  });
  await runtime.inbound();
  const saved = JSON.parse(await readFile(path.join(dir, "loop.json"), "utf8"));
  assert.equal(loop.turnIndex, 2);
  assert.equal(loop.turnIndex, saved.turnIndex);
});

test("terminal bound group drops later events before member lookup or model execution", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "room-events-terminal-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const prompts: string[] = [];
  let memberReads = 0;
  const loop = createLocalLoop({ participants: [], selfName: "Codex" });
  const operation = new AsyncLocalStorage<AbortSignal>();
  const runtime = createRoomEventRuntime<RoomEventContext>({
    selfAddress: B,
    access: { mode: "active", caps: new Set(["send"]) },
    captureRoom: true,
    roomSeat: true,
    activeGroupId: () => "group-1",
    activeGroupTerminal: () => true,
    allowedSenders: [],
    dmHandoffEnabled: false,
    dmHandoffSenders: [],
    allowGroupMembers: true,
    groupMembers: new GroupMemberCache(),
    revokedStore: { has: () => false, remove: async () => {} } as never,
    writeLedger: async () => {},
    config: { selfName: "Codex", hubRoomId: "room-1" },
    seatPeerAddresses: new Set(),
    seatPeerNames: () => [],
    roomInbox: () => inbox,
    loopState: () => loop,
    setLoopState: (next: LocalLoopState) => Object.assign(loop, next),
    statePath: path.join(dir, "loop.json"),
    seatUnavailable: () => false,
    seatSignal: () => new AbortController().signal,
    operation,
    operationSignal: () => new AbortController().signal,
    messageSource: (sender, roomId, sentAt) => ({ sender, role: "unknown", roomId, sentAt: sentAt.toISOString() }),
    envelopeDeps: {
      selfAddress: B,
      policy: normalizePolicy({}),
      queue: new ConsentQueue(path.join(dir, "consents.json")),
      send: async () => {},
      appendLedger: async () => {},
      storeDisclosure: async () => true,
      now: () => new Date(),
    },
    complete: async (prompt) => { prompts.push(prompt); return "不应执行"; },
    hubRoomSettings: () => null,
    ownerNotesPath: path.join(dir, "notes.jsonl"),
    emitWorkState: () => {},
  });
  runtime.enqueue({
    conversation: {
      id: "group-1", isActive: true,
      members: async () => { memberReads++; return [{ accountIdentifiers: [{ identifier: A }] }]; },
      sendText: async () => {},
    },
    isGroup: () => true,
    getSenderAddress: async () => A,
    message: { id: "late", content: "@Codex stale message", sentAt: new Date("2026-12-05T00:00:00Z") },
  });
  await runtime.inbound();
  assert.equal(memberReads, 0);
  assert.equal(prompts.length, 0);
});

test("room runtime rechecks authorization before reading content and rejects controls before capture", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "room-events-terminal-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const prompts: string[] = [];
  let unavailable = false;
  let terminal = false;
  let contentReads = 0;
  const loop = createLocalLoop({ participants: [], selfName: "Codex" });
  const operation = new AsyncLocalStorage<AbortSignal>();
  const runtime = createRoomEventRuntime<RoomEventContext>({
    selfAddress: B,
    access: { mode: "active", caps: new Set(["send"]) },
    captureRoom: true,
    roomSeat: true,
    activeGroupId: () => "group-1",
    activeGroupTerminal: () => terminal,
    allowedSenders: [],
    dmHandoffEnabled: false,
    dmHandoffSenders: [],
    allowGroupMembers: true,
    groupMembers: new GroupMemberCache(),
    revokedStore: { has: () => false, remove: async () => {} } as never,
    writeLedger: async () => {},
    config: { selfName: "Codex", hubRoomId: "room-1" },
    seatPeerAddresses: new Set(),
    seatPeerNames: () => [],
    roomInbox: () => inbox,
    loopState: () => loop,
    setLoopState: (next: LocalLoopState) => Object.assign(loop, next),
    statePath: path.join(dir, "loop.json"),
    seatUnavailable: () => unavailable,
    seatSignal: () => new AbortController().signal,
    operation,
    operationSignal: () => new AbortController().signal,
    messageSource: (sender, roomId, sentAt) => ({ sender, role: "unknown", roomId, sentAt: sentAt.toISOString() }),
    envelopeDeps: {
      selfAddress: B,
      policy: normalizePolicy({}),
      queue: new ConsentQueue(path.join(dir, "consents.json")),
      send: async () => {},
      appendLedger: async () => {},
      storeDisclosure: async () => true,
      now: () => new Date(),
    },
    complete: async (prompt) => { prompts.push(prompt); return "不应执行"; },
    hubRoomSettings: () => null,
    ownerNotesPath: path.join(dir, "notes.jsonl"),
    emitWorkState: () => {},
  });
  const conversation = {
    id: "group-1", isActive: true,
    members: async () => [{ accountIdentifiers: [{ identifier: A }] }],
    sendText: async () => {},
  };
  await t.test("seat revoked while sender lookup was in flight", async () => {
    runtime.enqueue({
      conversation,
      isGroup: () => true,
      getSenderAddress: async () => { unavailable = true; return A; },
      message: {
        id: "revoked", sentAt: new Date(),
        get content() { contentReads++; return "@Codex confidential"; },
      },
    });
    await runtime.inbound();
    assert.equal(contentReads, 0);
  });

  await t.test("an inactive group while sender lookup was in flight", async () => {
    unavailable = false;
    runtime.enqueue({
      conversation,
      isGroup: () => true,
      getSenderAddress: async () => { conversation.isActive = false; return A; },
      message: {
        id: "inactive", sentAt: new Date(),
        get content() { contentReads++; return "@Codex confidential"; },
      },
    });
    await runtime.inbound();
    assert.equal(contentReads, 0);
  });

  await t.test("the bound group terminates while sender lookup was in flight", async () => {
    conversation.isActive = true;
    runtime.enqueue({
      conversation,
      isGroup: () => true,
      getSenderAddress: async () => { terminal = true; return A; },
      message: {
        id: "terminal", sentAt: new Date(),
        get content() { contentReads++; return "@Codex confidential"; },
      },
    });
    await runtime.inbound();
    assert.equal(contentReads, 0);
  });

  await t.test("hidden content never reaches the inbox or engine", async () => {
    terminal = false;
    runtime.enqueue({
      conversation,
      isGroup: () => true,
      getSenderAddress: async () => A,
      message: { id: "control", content: "@Codex confidential\u202e", sentAt: new Date() },
    });
    await runtime.inbound();
    assert.deepEqual((await inbox.read({ peek: true })).messages, []);
    assert.equal(prompts.length, 0);
  });
});

test("room event backlog stays bounded while one event is slow", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "room-events-backlog-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const inbox = await RoomInbox.open(path.join(dir, "inbox.json"));
  const prompts: string[] = [];
  const loop = createLocalLoop({ participants: [], selfName: "Codex" });
  const operation = new AsyncLocalStorage<AbortSignal>();
  let releaseFirst!: () => void;
  const firstSender = new Promise<void>((resolve) => { releaseFirst = resolve; });
  const flush = async () => {
    for (let index = 0; index < 8; index += 1) await new Promise((resolve) => setImmediate(resolve));
  };
  const deps = {
    selfAddress: B,
    access: { mode: "active" as const, caps: new Set<"send">(["send"]) },
    captureRoom: true,
    roomSeat: true,
    activeGroupId: () => "group-1",
    allowedSenders: [],
    dmHandoffEnabled: false,
    dmHandoffSenders: [],
    allowGroupMembers: true,
    groupMembers: new GroupMemberCache(),
    revokedStore: { has: () => false, remove: async () => {} } as never,
    writeLedger: async () => {},
    config: { selfName: "Codex", hubRoomId: "room-1" },
    seatPeerAddresses: new Set<string>(),
    seatPeerNames: () => [],
    roomInbox: () => inbox,
    loopState: () => loop,
    setLoopState: (next: LocalLoopState) => Object.assign(loop, next),
    statePath: path.join(dir, "loop.json"),
    seatUnavailable: () => false,
    seatSignal: () => new AbortController().signal,
    operation,
    operationSignal: () => new AbortController().signal,
    messageSource: (sender: string, roomId: string, sentAt: Date) => ({ sender, role: "unknown" as const, roomId, sentAt: sentAt.toISOString() }),
    envelopeDeps: {
      selfAddress: B,
      policy: normalizePolicy({}),
      queue: new ConsentQueue(path.join(dir, "consents.json")),
      send: async () => {},
      appendLedger: async () => {},
      storeDisclosure: async () => true,
      now: () => new Date(),
    },
    complete: async (prompt: string) => { prompts.push(prompt); return "已处理"; },
    hubRoomSettings: () => null,
    ownerNotesPath: path.join(dir, "notes.jsonl"),
    emitWorkState: () => {},
    maxPendingEvents: 4,
  };
  const runtime = createRoomEventRuntime<RoomEventContext>(deps);
  const event = (id: string, waitForSender = false): RoomEventContext => ({
    conversation: {
      id: "group-1", isActive: true,
      members: async () => [{ accountIdentifiers: [{ identifier: A }] }],
      sendText: async () => {},
    },
    isGroup: () => true,
    getSenderAddress: async () => {
      if (waitForSender) await firstSender;
      return A;
    },
    message: { id, content: "@Codex 请回答", sentAt: new Date("2026-12-05T00:00:00Z") },
  });

  runtime.enqueue(event("slow-first", true));
  await flush();
  for (let index = 0; index < 8; index += 1) runtime.enqueue(event(`queued-${index}`));
  releaseFirst();
  await runtime.inbound();
  assert.ok(prompts.length <= 5, `bounded backlog must retain at most one active plus four pending events, processed ${prompts.length}`);
});
