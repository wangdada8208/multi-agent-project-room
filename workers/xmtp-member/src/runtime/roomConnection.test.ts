import assert from "node:assert/strict";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import type { Agent } from "@xmtp/agent-sdk";
import { connectRoomRuntime, type RoomConnectionDeps } from "./roomConnection.ts";

test("bound group missing after sync becomes terminal and history sync does not loop", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "room-connection-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  let syncs = 0;
  const agent = {
    client: { conversations: { sync: async () => { syncs++; }, syncAll: async () => {} }, preferences: { getInboxStates: async () => [] }, inboxId: "self" },
    getConversationContext: async () => null,
    on: () => {},
  } as unknown as Agent;
  let activeGroupId: string | null = "group-removed";
  let terminal = false;
  const deps: RoomConnectionDeps = {
    agent,
    config: { xmtpEnv: "dev" } as RoomConnectionDeps["config"],
    access: { mode: "watch", caps: new Set() } as RoomConnectionDeps["access"],
    captureRoom: true,
    managedSeatId: "seat",
    selfAddress: "0x2222222222222222222222222222222222222222",
    stateDir: dir,
    currentHubToken: () => "",
    activeGroupId: () => activeGroupId,
    setActiveGroupId: (next) => { activeGroupId = next; },
    activeGroupTerminal: () => terminal,
    markActiveGroupTerminal: () => { terminal = true; },
    groupJoinGraceMs: 0,
    seatUnavailable: () => false,
    seatSignal: () => new AbortController().signal,
    seatPeerAddresses: new Set(),
    seatNamesByAddress: new Map(),
    setSeatPeerNames: () => {},
    messageSource: (sender, roomId, sentAt) => ({ sender, role: "unknown", roomId, sentAt: sentAt.toISOString() }),
    emitWorkState: () => {},
  };
  const runtime = await connectRoomRuntime(deps);
  t.after(() => clearInterval(runtime.historyTimer));
  await runtime.restoreInbox();
  await runtime.restoreInbox();
  assert.equal(syncs, 1);
  assert.equal(terminal, true);
  assert.equal(await runtime.joinedRoom(), null);
});
