import { createHash } from "node:crypto";
import path from "node:path";
import type { Agent } from "@xmtp/agent-sdk";
import type { MemberAccess } from "../capabilities.ts";
import { fetchHubGroupId, fetchHubSeatPeers, resolveGroupPlan } from "../groupPlan.ts";
import { missingMembers } from "../groupMembers.ts";
import { BoundedIdentityCache } from "../identityCache.ts";
import { startLocalMcp } from "../mcp.ts";
import { filterOutbound } from "../outboundFilter.ts";
import { RoomInbox } from "../roomInbox.ts";
import { syncRoomHistory, type HistoryConversationLike } from "../roomHistorySync.ts";
import { ENVELOPE_PREFIX } from "../envelope.ts";
import type { MessageSource } from "../trustFrame.ts";
import type { SeatWorkStateEmit } from "../workState.ts";
import { bindGroupToHub, type MemberConfig } from "./config.ts";

export interface RoomConnectionDeps {
  agent: Agent;
  config: MemberConfig;
  access: MemberAccess;
  captureRoom: boolean;
  managedSeatId: string;
  selfAddress: string;
  ownerAddress?: string;
  stateDir: string;
  currentHubToken: () => string;
  activeGroupId: () => string | null;
  setActiveGroupId: (groupId: string | null) => void;
  activeGroupTerminal?: () => boolean;
  markActiveGroupTerminal?: () => void;
  groupJoinGraceMs?: number;
  now?: () => number;
  seatUnavailable: () => boolean;
  seatSignal: () => AbortSignal;
  seatPeerAddresses: Set<string>;
  seatNamesByAddress: Map<string, string>;
  setSeatPeerNames: (names: string[]) => void;
  messageSource: (sender: string, roomId: string, sentAt: Date) => MessageSource;
  emitWorkState: SeatWorkStateEmit;
}

async function ensurePeersInGroup(agent: Agent, groupId: string, peers: string[]): Promise<void> {
  if (peers.length === 0) return;
  await agent.client.conversations.syncAll();
  const ctx = await agent.getConversationContext(groupId);
  if (!ctx || !ctx.isGroup()) {
    console.warn(`[member] group ${groupId} not found locally; is this member in the group?`);
    return;
  }
  const members = await ctx.conversation.members();
  const present = members.flatMap((m) => m.accountIdentifiers.map((i) => i.identifier));
  const missing = missingMembers(present, peers);
  if (missing.length === 0) return;
  await agent.addMembersWithAddresses(ctx.conversation, missing as `0x${string}`[]);
  console.log(`[member] added ${missing.length} peer(s) to group`);
}

/** Hub 群绑定、席位名单刷新、加密房收件箱恢复、MCP 入口与历史同步计时器。 */
export async function connectRoomRuntime(deps: RoomConnectionDeps) {
  const { agent, config, access, captureRoom } = deps;
  const hubConfigured = Boolean(config.hubBaseUrl && config.hubRoomId && config.hubToken);
  const hubGroupId = hubConfigured && !config.xmtpGroupId
    ? await fetchHubGroupId({
        hubBaseUrl: config.hubBaseUrl!,
        hubRoomId: config.hubRoomId!,
        hubToken: config.hubToken!,
      })
    : null;

  let peerTimer: NodeJS.Timeout | undefined;
  if (hubConfigured) {
    const refreshSeatPeers = async () => {
      try {
        const peers = await fetchHubSeatPeers({
          hubBaseUrl: config.hubBaseUrl!,
          hubRoomId: config.hubRoomId!,
          hubToken: deps.currentHubToken(),
        });
        if (peers === null) return; // 旧版 Hub 没有此接口或暂时失败，保留上一份名单
        deps.seatPeerAddresses.clear();
        deps.seatNamesByAddress.clear();
        for (const p of peers) {
          const addr = p.xmtp_address.toLowerCase();
          if (addr !== deps.selfAddress) deps.seatPeerAddresses.add(addr);
          deps.seatNamesByAddress.set(addr, p.agent_display_name);
        }
        deps.setSeatPeerNames(peers.map((p) => p.agent_display_name.trim()).filter(Boolean));
      } catch {
        // 网络抖动不致命，下一轮再试。
      }
    };
    await refreshSeatPeers();
    peerTimer = setInterval(refreshSeatPeers, 60_000);
    peerTimer.unref();
  }

  const peerAddresses = deps.managedSeatId ? [] : config.xmtpPeerAddresses || [];
  const plan = resolveGroupPlan({ envGroupId: config.xmtpGroupId, hubGroupId, peerAddresses });

  if (plan.action === "create") {
    const group = await agent.createGroupWithAddresses(
      peerAddresses as `0x${string}`[]
    );
    deps.setActiveGroupId(group.id);
    console.log(`[member] created group ${group.id}`);
    if (hubConfigured) {
      await bindGroupToHub(config.hubBaseUrl!, config.hubRoomId!, config.hubToken!, group.id);
    }
  } else if (plan.action === "use") {
    deps.setActiveGroupId(plan.groupId);
    console.log(`[member] using group ${plan.groupId} from ${plan.source}`);
    await ensurePeersInGroup(agent, plan.groupId, peerAddresses);
  } else {
    console.log("[member] no group configured; listening only");
  }

  const journalId = createHash("sha256")
    .update(JSON.stringify([deps.selfAddress, config.xmtpEnv, deps.activeGroupId()])).digest("hex").slice(0, 24);
  const roomInbox = await RoomInbox.open(path.join(deps.stateDir, `room-inbox-${journalId}.json`));
  const joinedRoom = async () => {
    const activeGroupId = deps.activeGroupId();
    if (!activeGroupId || deps.seatUnavailable() || deps.activeGroupTerminal?.()) return null;
    const ctx = await agent.getConversationContext(activeGroupId);
    if (!ctx || !ctx.isGroup() || !ctx.conversation.isActive) return null;
    return {
      id: config.hubRoomId || ctx.conversation.id,
      name: process.env.MAPR_ROOM_NAME || ctx.conversation.name || config.hubRoomId || ctx.conversation.id,
      inbox: roomInbox,
      conversation: ctx.conversation,
    };
  };
  let syncing = false;
  let activeObserved = false;
  let firstMissingAt: number | null = null;
  const senderIdentities = new BoundedIdentityCache(512);
  const restoreInbox = async () => {
    if (syncing || deps.seatUnavailable() || deps.activeGroupTerminal?.()) return;
    syncing = true;
    const syncSignal = deps.seatSignal();
    try {
      syncSignal.throwIfAborted();
      await agent.client.conversations.sync();
      syncSignal.throwIfAborted();
      const room = await joinedRoom();
      if (!room) {
        // 从未进群可能是房主尚未拉人，给有界宽限；宽限耗尽或曾进群后消失都按移除终态处理。
        const now = deps.now?.() ?? Date.now();
        firstMissingAt ??= now;
        const grace = deps.groupJoinGraceMs ?? 10 * 60_000;
        if (deps.activeGroupId() && (activeObserved || now - firstMissingAt >= grace)) {
          deps.markActiveGroupTerminal?.();
        }
        return;
      }
      activeObserved = true;
      firstMissingAt = null;
      await room.conversation.sync();
      syncSignal.throwIfAborted();
      if (!room.conversation.isActive) {
        deps.markActiveGroupTerminal?.();
        return;
      }
      if (captureRoom && !deps.seatUnavailable()) {
        await syncRoomHistory({
          conversation: room.conversation as unknown as HistoryConversationLike,
          selfInboxId: agent.client.inboxId,
          inbox: roomInbox,
          sourceFor: (sender, item) => deps.messageSource(sender, room.id, item.sentAt),
          verifiedOwner: deps.ownerAddress,
          isEnvelope: (text) => text.startsWith(ENVELOPE_PREFIX),
          resolveSender: (inboxId) => senderIdentities.resolve(inboxId, async (id) => {
            const [state] = await agent.client.preferences.getInboxStates([id]).catch(() => []);
            return state?.identifiers[0]?.identifier.toLowerCase() || "";
          }),
          signal: syncSignal,
        });
      }
    } catch {
      if (!syncSignal.aborted) console.error("[member] encrypted room history sync failed; retrying");
    } finally {
      syncing = false;
    }
  };
  let connected = false;
  const mcp = access.caps.has("mcp") ? await startLocalMcp({
    ...access,
    stateDir: deps.stateDir,
    room: () => connected ? joinedRoom() : Promise.resolve(null),
    connected: () => connected && !deps.seatUnavailable(),
    audit: (reason) => console.warn(`[member] MCP: ${reason}`),
    onWorkState: deps.emitWorkState,
    send: async (id, text) => {
      const signal = deps.seatSignal();
      const room = await joinedRoom();
      signal.throwIfAborted();
      if (!room || room.id !== id) throw new Error("room_unavailable");
      await room.conversation.sync();
      signal.throwIfAborted();
      if (!room.conversation.isActive) {
        deps.markActiveGroupTerminal?.();
        throw new Error("room_unavailable");
      }
      const filtered = filterOutbound({ content: text, approvedDays: config.approvedDays,
        sensitiveKeywords: config.sensitiveKeywords });
      if (filtered.blocked || filtered.text !== text || !text.trim() || text.trimStart().startsWith(ENVELOPE_PREFIX)) {
        throw new Error("send_rejected");
      }
      await room.conversation.sendText(text);
    },
  }) : null;
  agent.on("start", () => { connected = true; });
  agent.on("stop", () => { connected = false; });
  // 即使不落房间正文，也用同一低频对账探测群活性；一旦确认缺失/失效即进入终态，后续不再重试。
  const historyTimer = setInterval(() => void restoreInbox(), 30_000);
  historyTimer.unref();

  return {
    roomInbox,
    joinedRoom,
    restoreInbox,
    historyTimer,
    peerTimer,
    mcp,
    connected: () => connected,
  };
}
