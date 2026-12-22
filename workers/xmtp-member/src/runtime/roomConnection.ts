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
import { HIDDEN_IDENTIFIER_RE } from "../textBoundary.ts";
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

export interface SeatPeerRoster {
  addresses: Set<string>;
  namesByAddress: Map<string, string>;
  displayNames: string[];
}

const SEAT_PEER_NAME_INVISIBLE_CHARS = /[\p{Cf}\p{Zl}\p{Zp}]/u;
const MAX_GROUP_JOIN_GRACE_MS = 24 * 60 * 60_000;
const MAX_SEAT_PEERS = 1024;
const SEAT_PEER_NAME_CONTROL_CHARS = /[\p{Cc}\p{Cs}]/u;

/**
 * 先把整份席位名单校验并建成新集合（wave132d P0-3）：任一条目形状损坏
 * （含运行期带毒对象/Proxy 在访问时抛错）都在此处抛出，此时调用方尚未
 * 动过旧名单，旧份完好。地址与显示名必须为字符串，否则整轮刷新放弃。
 */
export function buildSeatPeerRoster(
  peers: readonly { xmtp_address: unknown; agent_display_name: unknown }[],
  selfAddress: string,
): SeatPeerRoster {
  checkValidPeerArray(peers);
  if (typeof selfAddress !== "string") throw new Error("invalid_seat_peer_entry");
  const self = selfAddress.toLowerCase();
  const addresses = new Set<string>();
  const namesByAddress = new Map<string, string>();
  const displayNames: string[] = [];
  for (const peer of peers) {
    const rawAddress = peer.xmtp_address;
    const rawName = peer.agent_display_name;
    if (typeof rawAddress !== "string" || typeof rawName !== "string") {
      throw new Error("invalid_seat_peer_entry");
    }
    const address = rawAddress.toLowerCase();
    if (!/^0x[0-9a-f]{40}$/.test(address)) {
      throw new Error("invalid_seat_peer_entry");
    }
    if (SEAT_PEER_NAME_CONTROL_CHARS.test(rawName)) {
      throw new Error("invalid_seat_peer_entry");
    }
    if (SEAT_PEER_NAME_INVISIBLE_CHARS.test(rawName)) {
      throw new Error("invalid_seat_peer_entry");
    }
    const name = [...rawName].slice(0, 128).join("");
    if (HIDDEN_IDENTIFIER_RE.test(rawName)) {
      throw new Error("invalid_seat_peer_entry");
    }
    if (address !== self) addresses.add(address);
    namesByAddress.set(address, name);
    const trimmed = name.trim();
    if (trimmed) displayNames.push(trimmed);
  }
  return { addresses, namesByAddress, displayNames };
}

function checkValidPeerArray(peers: readonly unknown[]): void {
  if (!Array.isArray(peers) || peers.length > MAX_SEAT_PEERS) throw new Error("invalid_seat_peer_entry");
  for (const peer of peers) if (!peer || typeof peer !== "object") throw new Error("invalid_seat_peer_entry");
}

/**
 * 同步整体替换既有 Set/Map 内容（引用不变，外部持有者无需重绑）。
 * 本函数不含 await：JS 单线程下 clear→回填的同步块不可被事件处理插入，
 * 并发观察者只会看到全量旧份或全量新份；回填的都是已校验的纯字符串键，
 * 同步块内不会抛错。
 */
function assertRosterShape(roster: SeatPeerRoster): void {
  if (!roster || !(roster.addresses instanceof Set) || !(roster.namesByAddress instanceof Map)) {
    throw new Error("invalid_seat_peer_entry");
  }
}

export function replaceSeatPeerRoster(
  targetAddresses: Set<string>,
  targetNames: Map<string, string>,
  roster: SeatPeerRoster,
): void {
  assertRosterShape(roster);
  targetAddresses.clear();
  for (const address of roster.addresses) targetAddresses.add(address);
  targetNames.clear();
  for (const [address, name] of roster.namesByAddress) targetNames.set(address, name);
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
  let lastMonotonicNow: number | undefined;
  const monotonicNow = () => {
    const raw = deps.now?.() ?? performance.now();
    const finite = Number.isFinite(raw) ? raw : performance.now();
    if (lastMonotonicNow !== undefined && finite < lastMonotonicNow) return lastMonotonicNow;
    lastMonotonicNow = finite;
    return finite;
  };
  const noteMissingRoom = () => {
    // 从未进群可能是房主尚未拉人，给有界宽限；宽限耗尽或曾进群后消失都按移除终态处理。
    const now = monotonicNow();
    firstMissingAt ??= now;
    const grace = deps.groupJoinGraceMs ?? 10 * 60_000;
    // 非有限、负值或超大宽限都先归一（10 分钟回退、0 下限、24 小时封顶），等待判断一律走 boundedGrace。
    const boundedGrace = Number.isFinite(grace) ? Math.min(Math.max(0, grace), MAX_GROUP_JOIN_GRACE_MS) : 10 * 60_000;
    if (!activeObserved && now - firstMissingAt < boundedGrace) return;
    if (deps.activeGroupId() && (activeObserved || now - firstMissingAt >= grace)) {
      deps.markActiveGroupTerminal?.();
      return;
    }
    if (deps.activeGroupId() && !activeObserved) {
      // raw grace 超过封顶或不可比较（Infinity/NaN）时，按 boundedGrace 耗尽同样收口终态。
      deps.markActiveGroupTerminal?.();
    }
  };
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
        noteMissingRoom();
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
        const historyResult = await syncRoomHistory({
          conversation: room.conversation as unknown as HistoryConversationLike,
          selfInboxId: agent.client.inboxId,
          inbox: roomInbox,
          sourceFor: (sender, item) => deps.messageSource(sender, room.id, item.sentAt),
          verifiedOwner: deps.ownerAddress,
          isEnvelope: (text) => text.startsWith(ENVELOPE_PREFIX),
          resolveSender: (inboxId) => senderIdentities.resolveXmtpAddress(inboxId, async (id) => {
            const [state] = await agent.client.preferences.getInboxStates([id]).catch(() => []);
            return state?.identifiers[0]?.identifier;
          }),
          signal: syncSignal,
        });
        if (historyResult.skippedMalformed > 0) {
          console.warn(`[member] history sync skipped ${historyResult.skippedMalformed} malformed-timestamp message(s)`);
        }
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

  if (hubConfigured) {
    let refreshingPeers = false;
    const refreshSeatPeers = async () => {
      if (refreshingPeers) return;
      refreshingPeers = true;
      try {
        try {
          const peers = await fetchHubSeatPeers({
            hubBaseUrl: config.hubBaseUrl!,
            hubRoomId: config.hubRoomId!,
            hubToken: deps.currentHubToken(),
          });
          if (peers === null) return; // 旧版 Hub 没有此接口或暂时失败，保留上一份名单
          // wave132d P0-3：先完整构建+校验新名单（含 setSeatPeerNames 入参），
          // 全部成功后才同步整体替换；中途抛错时旧名单一字不动。
          const roster = buildSeatPeerRoster(peers, deps.selfAddress);
          deps.setSeatPeerNames(roster.displayNames);
          replaceSeatPeerRoster(deps.seatPeerAddresses, deps.seatNamesByAddress, roster);
        } catch {
          // 网络抖动不致命，下一轮再试。
        }
      } finally {
        refreshingPeers = false;
      }
    };
    await refreshSeatPeers();
    peerTimer = setInterval(refreshSeatPeers, 60_000);
    peerTimer.unref();
  }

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
