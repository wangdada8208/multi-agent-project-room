import type { AsyncLocalStorage } from "node:async_hooks";
import type { MemberAccess } from "../capabilities.ts";
import { decideReply } from "../turnPolicy.ts";
import { decodeEnvelope, ENVELOPE_PREFIX } from "../envelope.ts";
import { handleEnvelope, type HandleEnvelopeDeps } from "../handleEnvelope.ts";
import { buildLedgerEntry, type LedgerEntry } from "../ledger.ts";
import { ingest, saveLoopState, type LocalLoopState } from "../localLoop.ts";
import { onInboundText } from "../onInboundText.ts";
import { appendOwnerNote } from "./config.ts";
import { admitConversation, authorizeInboundSender, ingressSkipLog } from "../roomIngress.ts";
import { routeLiveMessage, type RoomInbox } from "../roomInbox.ts";
import { hasInvisibleUnicodeControlText } from "../textBoundary.ts";
import { roomTextForProcessing } from "../roomText.ts";
import type { GroupMemberCache } from "../senderPolicy.ts";
import type { MessageSource } from "../trustFrame.ts";
import type { HubRoomSettings } from "../rulesEngine.ts";
import type { RevocationStore } from "../revocations.ts";
import type { SeatWorkStateEmit } from "../workState.ts";

export interface RoomEventContext {
  conversation: {
    id: string;
    isActive: boolean;
    members?: () => Promise<unknown>;
    sendText: (text: string) => unknown;
  };
  isGroup: () => boolean;
  getSenderAddress: () => Promise<string | undefined>;
  message: {
    id: string;
    content: string;
    sentAt: Date;
  };
}

export interface RoomEventRuntimeDeps {
  selfAddress: string;
  ownerAddress?: string;
  access: MemberAccess;
  captureRoom: boolean;
  roomSeat: boolean;
  activeGroupId: () => string | null;
  activeGroupTerminal?: () => boolean;
  allowedSenders: string[];
  dmHandoffEnabled: boolean;
  dmHandoffSenders: string[];
  allowGroupMembers: boolean;
  groupMembers: GroupMemberCache;
  revokedStore: RevocationStore;
  writeLedger: (entry: LedgerEntry) => Promise<void>;
  config: {
    selfName?: string;
    hubRoomId?: string;
    approvedDays?: string[];
    sensitiveKeywords?: string[];
  };
  seatPeerAddresses: Set<string>;
  seatPeerNames: () => string[];
  loopGuardLimit?: number;
  roomInbox: () => RoomInbox;
  loopState: () => LocalLoopState;
  setLoopState: (state: LocalLoopState) => void;
  statePath: string;
  seatUnavailable: () => boolean;
  seatSignal: () => AbortSignal;
  operation: AsyncLocalStorage<AbortSignal>;
  operationSignal: () => AbortSignal;
  messageSource: (sender: string, roomId: string, sentAt: Date) => MessageSource;
  envelopeDeps: HandleEnvelopeDeps;
  complete?: (prompt: string) => Promise<string>;
  hubRoomSettings: () => HubRoomSettings | null;
  ownerNotesPath: string;
  emitWorkState: SeatWorkStateEmit;
  maxPendingEvents?: number;
}

export interface RoomEventRuntime<TContext extends RoomEventContext> {
  enqueue: (ctx: TContext, markdown?: boolean) => void;
  inbound: () => Promise<void>;
}

/** 房间消息入口裁决、去重、信封分发与正文回应；事件仍按到达顺序串行处理。 */
export function createRoomEventRuntime<TContext extends RoomEventContext>(
  deps: RoomEventRuntimeDeps
): RoomEventRuntime<TContext> {
  const processText = async (ctx: TContext, markdown: boolean) => {
    if (!ctx || typeof ctx !== "object" || !ctx.conversation || !ctx.message || typeof ctx.isGroup !== "function") return;
    if (typeof ctx.message.id !== "string" || !ctx.message.id) return;
    if (!(ctx.message.sentAt instanceof Date) || !Number.isFinite(ctx.message.sentAt.getTime())) return;
    const isGroup = ctx.isGroup();
    if (isGroup && deps.activeGroupTerminal?.() && ctx.conversation.id === deps.activeGroupId()) return;
    // SEC-P0-04：房间席位先按物理群绑定裁决入口。这里故意不读取正文；
    // 非绑定会话在进入去重、工具、推理引擎或私聊策略之前就被丢弃。
    const admissionProbe = {
      seatAvailable: !deps.seatUnavailable(),
      roomSeat: deps.roomSeat,
      activeGroupId: deps.activeGroupId(),
      conversationId: ctx.conversation.id,
      conversationActive: ctx.conversation.isActive,
      isGroup,
      dmHandoffEnabled: deps.dmHandoffEnabled,
    };
    const rawSender = await ctx.getSenderAddress().catch(() => undefined);
    const sender = (typeof rawSender === "string" ? rawSender : "").toLowerCase();
    if (sender && sender === deps.selfAddress) return;
    const admission = await authorizeInboundSender(
      { ...admissionProbe, sender, conversationMembers: ctx.conversation.members?.bind(ctx.conversation) },
      {
        allowedSenders: deps.allowedSenders,
        dmHandoffSenders: deps.dmHandoffSenders,
        allowGroupMembers: deps.allowGroupMembers,
        groupMembers: deps.groupMembers,
        revoked: deps.revokedStore,
      }
    );
    if (admission.kind === "drop") {
      console.info(`[member] ${ingressSkipLog(admission.reason, isGroup)}`);
      if (admission.reason === "sender_not_allowed" && deps.access.mode === "active" && !markdown) {
        await deps.writeLedger(
          buildLedgerEntry({
            now: new Date(),
            kind: "sender_dropped",
            peer: sender || null,
            reason: "sender_not_allowed",
          })
        );
      }
      return;
    }
    const currentBinding = admitConversation({
      ...admissionProbe,
      seatAvailable: !deps.seatUnavailable(),
      activeGroupId: deps.activeGroupId(),
      conversationActive: ctx.conversation.isActive,
    });
    if (currentBinding.kind === "drop" || currentBinding.channel !== admission.channel) return;
    if (admission.channel === "bound-group" && deps.activeGroupTerminal?.()) return;
    if (typeof ctx.message.content !== "string") return;
    const extracted = roomTextForProcessing(ctx.message.content);
    const text = extracted.text;
    if (hasInvisibleUnicodeControlText(text, { allowJoiners: true })) return;
    const isRoom = admission.channel === "bound-group";
    const source = deps.messageSource(sender, isRoom ? deps.config.hubRoomId || ctx.conversation.id : ctx.conversation.id,
      ctx.message.sentAt);
    const plain = !text.startsWith(ENVELOPE_PREFIX);
    const message = isRoom && plain && deps.captureRoom
      ? { id: ctx.message.id, text, source, verifiedOwner: deps.ownerAddress } : undefined;
    const mentioned = !markdown && decideReply({
      text,
      selfName: deps.config.selfName || "Codex",
      participants: [],
      peerNames: deps.seatPeerNames(),
      turnIndex: 0,
    }).reason === "mentioned";
    // 安静旁听不主动接话；主人或同房成员明确点名时仍给一次回应。
    const active = (deps.access.mode === "active" || (deps.access.mode === "watch" && mentioned)) && !markdown;
    const senderAllowed = active;
    if (deps.seatUnavailable() || (!senderAllowed && !message)) return;
    if (extracted.hasAttachment && !text.trim()) {
      await deps.roomInbox().claim(ctx.message.id);
      return;
    }
    await routeLiveMessage({
      inbox: deps.roomInbox(), id: ctx.message.id, message, mode: senderAllowed ? "active" : "watch",
      observe: isRoom && plain && deps.access.mode === "watch" && !senderAllowed ? async () => {
        // 旁听席位即使不回应，也要继续观察房间节奏。这里在去重成功后运行，
        // 重启回放旧消息不会重复计数；被点名消息走 dispatchText，也不会双重计数。
        deps.setLoopState(ingest(deps.loopState(), text, {
          senderIsAgent: deps.seatPeerAddresses.has(sender),
          guardLimit: deps.loopGuardLimit,
        }).state);
        await saveLoopState(deps.statePath, deps.loopState());
      } : undefined,
      arrived: isRoom && plain && deps.access.caps.has("notify") ?
        () => console.info("[member] new encrypted room message available") : undefined,
      dispatch: async () => {
        const bindingAtDispatch = admitConversation({
          ...admissionProbe,
          seatAvailable: !deps.seatUnavailable(),
          activeGroupId: deps.activeGroupId(),
          conversationActive: ctx.conversation.isActive,
        });
        if (bindingAtDispatch.kind === "drop" || bindingAtDispatch.channel !== admission.channel) return;
        if (admission.channel === "bound-group" && deps.activeGroupTerminal?.()) return;
        const signal = deps.seatSignal();
        if (!signal.aborted && !markdown) await deps.operation.run(signal, () => dispatchText(ctx, text, source));
      },
    });
  };

  const dispatchText = async (ctx: TContext, text: string, source: MessageSource) => {
    const sender = source.sender;
    const envelope = decodeEnvelope(text);
    if (envelope) {
      try {
        const outcome = await handleEnvelope({
          envelope, sender, conversationId: ctx.conversation.id, source, verifiedOwner: deps.ownerAddress,
        }, deps.envelopeDeps);
        if (outcome === "queued") {
          deps.emitWorkState("blocked", "owner_confirmation_needed");
        } else if (outcome === "auto_failed") {
          deps.emitWorkState("blocked", "approval_execution_blocked");
        } else if (outcome === "auto_approved") {
          deps.emitWorkState("needs_review", "approval_execution_finished");
        } else if (outcome === "task_executed" || outcome === "verdict_processed") {
          deps.emitWorkState("needs_review", "assistant_finished");
        }
      } catch {
        deps.emitWorkState("blocked", "processing_failed");
        console.error("[member] envelope processing failed");
      }
      return;
    }
    if (text.startsWith(ENVELOPE_PREFIX)) return;

    try {
      await onInboundText({
        state: deps.loopState(),
        text,
        source,
        verifiedOwner: deps.ownerAddress,
        senderIsAgent: deps.seatPeerAddresses.has(sender),
        peerNames: deps.seatPeerNames(),
        guardLimit: deps.loopGuardLimit,
        complete: deps.complete,
        approvedDays: deps.config.approvedDays,
        sensitiveKeywords: deps.config.sensitiveKeywords,
        teamConfigMarkdown: deps.hubRoomSettings()?.teamConfigMarkdown,
        recordOwner: async (note) => {
          await appendOwnerNote(deps.ownerNotesPath, note);
        },
        onWorkState: deps.emitWorkState,
        sendText: async (body: string) => {
          deps.operationSignal().throwIfAborted();
          await ctx.conversation.sendText(body);
        },
        saveState: async (nextState: LocalLoopState) => {
          await saveLoopState(deps.statePath, nextState);
          deps.setLoopState(nextState);
        },
      });
    } catch {
      deps.emitWorkState("blocked", "processing_failed");
      console.error("[member] reply processing failed");
    }
  };

  const maxPendingEvents = deps.maxPendingEvents ?? 64;
  if (!Number.isSafeInteger(maxPendingEvents) || maxPendingEvents < 1 || maxPendingEvents > 1024) {
    throw new Error("invalid_room_event_backlog_limit");
  }
  const pending: { ctx: TContext; markdown: boolean }[] = [];
  let active: Promise<void> | null = null;
  let overflowDrops = 0;
  let overflowOpen = false;

  const pump = (): void => {
    if (active) return;
    const next = pending.shift();
    if (!next) {
      if (overflowDrops > 0) {
        console.error(`[member] inbound event backlog overflow dropped ${overflowDrops} events`);
        overflowDrops = 0;
        overflowOpen = false;
      }
      return;
    }
    active = processText(next.ctx, next.markdown)
      .catch(() => {
        console.error("[member] inbound message processing failed");
      })
      .finally(() => {
        active = null;
        pump();
      });
  };

  const enqueue = (ctx: TContext, markdown = false) => {
    if (!ctx || typeof ctx !== "object" || !ctx.conversation || !ctx.message) return;
    if (pending.length >= maxPendingEvents) {
      overflowDrops += 1;
      if (!overflowOpen) {
        overflowOpen = true;
        console.error("[member] inbound event backlog full; dropping new room events");
      }
      return;
    }
    pending.push({ ctx, markdown });
    pump();
  };

  const inbound = async (): Promise<void> => {
    while (active || pending.length > 0) {
      if (!active) {
        pump();
        await Promise.resolve();
      } else {
        await active;
      }
    }
  };
  return { enqueue, inbound };
}
