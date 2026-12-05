import assert from "node:assert/strict";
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
  const key = "room-attachment-key-sentinel";
  const ciphertext = "room-attachment-ciphertext-sentinel";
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
    attachment: { key, encryptedMetadata: { ciphertext } },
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
  await runtime.inbound();
  assert.equal(prompts.length, 1);
  assert.equal(sent.length, 1);
  const boundary = `${prompts.join("\n")}\n${await diskText(dir)}`;
  assert.equal(boundary.includes(key), false);
  assert.equal(boundary.includes(ciphertext), false);
  assert.equal(boundary.includes("@Codex 请处理附件"), true);
});
