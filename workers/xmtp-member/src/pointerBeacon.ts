/**
 * 反应与全房钉指针信标（Wave 133D P0-3）——仅指针，零正文。
 *
 * 载荷封闭：`{kind:'reaction'|'room_pin'|'room_unpin', message_id, glyph?, conv_seq}`，
 * 骑既有 MAPR1 信封与 XMTP 发送路径（沿 handleEnvelope/coordinator 既有投递，不新建通道）。
 * 信封层 `to:"*"` 广播本房（与 member_revoked 同一群广播语义）；发送端 `>*` 信封只在
 * 已授权群内流动，接收端在既有流处理中按 conv_seq 后写胜归约，重复/重放幂等。
 *
 * 归约语义：
 * - 反应 = 每人对每条消息至多一枚（再按同枚 = 取消；换枚 = 覆盖）。
 * - 全房钉 = 单槽位（新 room_pin 覆盖旧钉，room_unpin 清空）——与 121C「上限 1/房」同源。
 * - 只存 message_id 与发送者设备已知标识派生键，绝不存摘录；渲染取首行是前端职责。
 *
 * 异房 message_id 混入时丢弃：成员校验沿既有 senderPolicy 路径（`isMember` 缝由调用方注入
 * GroupMemberCache/isSenderAuthorized 的裁决），信标模块本身不做第二套成员表。
 */
import {
  decodeEnvelope,
  encodeEnvelope,
  type Envelope,
  type PointerBeaconEnvelope as EnvelopePointerBeacon,
} from "./envelope.ts";

export type { EnvelopePointerBeacon };

export type PointerBeaconKind = "reaction" | "room_pin" | "room_unpin";

/** 三枚反应（路线图 §3 WhatsApp 轻量反应；封闭枚举，超出即丢弃）。 */
export const POINTER_GLYPHS = ["👍", "👀", "❤️"] as const;
export type PointerGlyph = (typeof POINTER_GLYPHS)[number];

export interface PointerBeacon {
  kind: PointerBeaconKind;
  message_id: string;
  glyph?: PointerGlyph;
  conv_seq: number;
}

/**
 * 广播信标信封（与 envelope.ts 的 PointerBeaconEnvelope 同一形状，此别名供本模块消费者使用）。
 * request_id 仅作链路追踪（信标本身不进 consent 队列）。
 */
export type PointerBeaconEnvelope = EnvelopePointerBeacon;

const MESSAGE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/;
const MAX_CONV_SEQ = 2 ** 31 - 1;

function isPointerGlyph(value: unknown): value is PointerGlyph {
  return value === "👍" || value === "👀" || value === "❤️";
}

/**
 * 发送端构造器：形状校验在构出瞬间完成（非法 message_id/glyph/seq 直接抛错，
 * fail-closed——绝不把未校验指针送上群广播）。
 */
export function buildPointerBeacon(
  input: { kind: PointerBeaconKind; messageId: string; glyph?: string; convSeq: number },
  addr: { requestId: string; to: string },
): PointerBeaconEnvelope {
  assertBeaconAddr(addr);
  if (!isPointerBeaconKind(input.kind)) throw new Error("pointer_beacon_bad_kind");
  if (typeof input.messageId !== "string") throw new Error("pointer_beacon_bad_message_id");
  if (!MESSAGE_ID_RE.test(input.messageId)) throw new Error("pointer_beacon_bad_message_id");
  if (!Number.isInteger(input.convSeq) || input.convSeq < 1 || input.convSeq > MAX_CONV_SEQ) {
    throw new Error("pointer_beacon_bad_conv_seq");
  }
  if (input.kind === "reaction") {
    if (!isPointerGlyph(input.glyph)) throw new Error("pointer_beacon_bad_glyph");
  } else if (input.glyph !== undefined) {
    throw new Error("pointer_beacon_glyph_only_for_reaction");
  }
  if (addr.to !== "*" && !/^0x[0-9a-f]{40}$/.test(addr.to.toLowerCase())) {
    throw new Error("pointer_beacon_bad_recipient");
  }
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(addr.requestId)) {
    throw new Error("pointer_beacon_bad_request_id");
  }
  return {
    kind: "pointer_beacon",
    request_id: addr.requestId,
    to: addr.to === "*" ? "*" : addr.to.toLowerCase(),
    message_id: input.messageId,
    glyph: input.kind === "reaction" ? (input.glyph as PointerGlyph) : undefined,
    conv_seq: input.convSeq,
    beacon_kind: input.kind,
  };
}

function assertBeaconAddr(addr: { requestId: string; to: string }): void {
  if (!addr || typeof addr !== "object" || typeof addr.to !== "string") throw new Error("pointer_beacon_bad_recipient");
  if (typeof addr.requestId !== "string") throw new Error("pointer_beacon_bad_request_id");
}

function isPointerBeaconKind(value: unknown): value is PointerBeaconKind {
  return value === "reaction" || value === "room_pin" || value === "room_unpin";
}

export function encodePointerBeacon(envelope: PointerBeaconEnvelope): string {
  return encodeEnvelope(envelope as unknown as Envelope);
}

/**
 * 接收端解码：骑既有 decodeEnvelope 的封闭键集校验——富载荷（正文/摘录/房名混入）
 * 整包丢弃（信封层已返回 null）。返回 null 即「不是合法信标」，调用方按既有
 * 非法信封语义处理（不记正文、不回显）。
 */
export function decodePointerBeacon(text: string): PointerBeacon | null {
  if (typeof text !== "string") return null;
  const decoded = decodeEnvelope(text);
  if (!decoded || decoded.kind !== "pointer_beacon") return null;
  const env = decoded as EnvelopePointerBeacon;
  if (env.beacon_kind === "reaction") {
    if (!isPointerGlyph(env.glyph)) return null;
    return { kind: "reaction", message_id: env.message_id, glyph: env.glyph, conv_seq: env.conv_seq };
  }
  return { kind: env.beacon_kind, message_id: env.message_id, conv_seq: env.conv_seq };
}

/** 已解码的广播信标携带完整信封（分发层需要 request_id 记账）。 */
export function beaconFromEnvelope(env: EnvelopePointerBeacon): PointerBeacon {
  if (env.beacon_kind === "reaction") {
    if (!isPointerGlyph(env.glyph)) throw new Error("pointer_beacon_bad_glyph");
    return { kind: "reaction", message_id: env.message_id, glyph: env.glyph, conv_seq: env.conv_seq };
  }
  return { kind: env.beacon_kind, message_id: env.message_id, conv_seq: env.conv_seq };
}

export type PointerApplyOutcome = "applied" | "duplicate" | "conflict" | "stale" | "not_member" | "invalid";

export const POINTER_MAX_TRACKED_SENDERS = 1024;
export const POINTER_MAX_REACTION_MESSAGES = 512;
export const POINTER_MAX_REACTION_ENTRIES = 2048;

export interface PointerBeaconSnapshot {
  reactions: { message_id: string; sender: string; glyph: PointerGlyph }[];
  pinned_message_id: string | null;
}

interface SeqRecord {
  conv_seq: number;
  signature: string;
}

function beaconSignature(beacon: PointerBeacon): string {
  return `${beacon.kind}|${beacon.message_id}|${beacon.glyph ?? ""}`;
}

/**
 * 指针归约器：按 stream/conv_seq 后写胜，重复/重放幂等（同 conv_seq 同 payload 短路，
 * 同 seq 异 payload 冲突丢弃；沿 ActivityEvent.same_payload 同语义——本仓以既有
 * 去重原语（seq 签名表）实现，不新建第二套存储）。
 */
export class PointerBeaconReducer {
  private readonly isMember?: (sender: string) => boolean;
  /**
   * 每位发送者的单流序号与负载签名：`sender` → {conv_seq, signature}。
   * conv_seq 是会话内单调序号——同一发送者不会在同一序号发两条不同的信标；
   * 出现即冲突（同 seq 异 payload 丢弃），同 seq 同 payload 为重放短路。
   */
  private readonly seqTable = new Map<string, SeqRecord>();
  /** message_id → (sender → glyph)；Map 插入序兼作最近更新序，溢出时逐出最久未更新消息。 */
  private readonly reactions = new Map<string, Map<string, PointerGlyph>>();
  private reactionEntryCount = 0;
  private pinned: string | null = null;

  constructor(opts: { isMember?: (sender: string) => boolean } = {}) {
    this.isMember = opts.isMember;
  }

  apply(input: { sender: string; beacon: PointerBeacon }): PointerApplyOutcome {
    if (!input || typeof input !== "object") return "invalid";
    const senderInput = (input as { sender?: unknown }).sender;
    const beaconInput = (input as { beacon?: unknown }).beacon;
    if (typeof senderInput !== "string" || !beaconInput || typeof beaconInput !== "object" || Array.isArray(beaconInput)) return "invalid";
    const sender = senderInput.toLowerCase();
    const beacon = beaconInput as PointerBeacon;
    if (!isPointerBeaconKind(beacon.kind)) return "invalid";
    const allowedKeys = beacon.kind === "reaction"
      ? ["kind", "message_id", "glyph", "conv_seq"]
      : ["kind", "message_id", "conv_seq"];
    const ownKeys = Object.keys(beaconInput);
    if (
      ownKeys.some((key) => !allowedKeys.includes(key)) ||
      !Object.hasOwn(beaconInput, "kind") ||
      !Object.hasOwn(beaconInput, "message_id") ||
      !Object.hasOwn(beaconInput, "conv_seq") ||
      (beacon.kind === "reaction" && !Object.hasOwn(beaconInput, "glyph"))
    ) {
      return "invalid";
    }
    if (beacon.kind !== "reaction" && beacon.glyph !== undefined) return "invalid";
    if (!/^0x[0-9a-f]{40}$/.test(sender)) return "invalid";
    if (typeof beacon.message_id !== "string") return "invalid";
    if (!MESSAGE_ID_RE.test(beacon.message_id)) return "invalid";
    if (!Number.isInteger(beacon.conv_seq) || beacon.conv_seq < 1 || beacon.conv_seq > MAX_CONV_SEQ) return "invalid";
    if (beacon.kind === "reaction" && !isPointerGlyph(beacon.glyph)) return "invalid";
    // 异房/非成员丢弃：成员校验走既有 senderPolicy 缝（调用方注入裁决）。
    if (this.isMember && !this.isMember(sender)) return "not_member";
    const sig = beaconSignature(beacon);
    const prev = this.seqTable.get(sender);
    if (prev) {
      if (beacon.conv_seq === prev.conv_seq) {
        return sig === prev.signature ? "duplicate" : "conflict";
      }
      if (beacon.conv_seq < prev.conv_seq) return "stale";
    }
    if (!prev && this.seqTable.size >= POINTER_MAX_TRACKED_SENDERS) return "invalid";
    this.seqTable.set(sender, { conv_seq: beacon.conv_seq, signature: sig });
    if (beacon.kind === "reaction" && beacon.glyph) {
      let bySender = this.reactions.get(beacon.message_id);
      if (!bySender) bySender = new Map<string, PointerGlyph>();
      const hadSender = bySender.has(sender);
      if (bySender.get(sender) === beacon.glyph) {
        bySender.delete(sender);
        this.reactionEntryCount -= 1;
      } else {
        if (!hadSender) this.reactionEntryCount += 1;
        bySender.set(sender, beacon.glyph);
      }
      this.reactions.delete(beacon.message_id);
      if (bySender.size > 0) this.reactions.set(beacon.message_id, bySender);
      this.evictReactionOverflow();
    } else if (beacon.kind === "room_pin") {
      // conv_seq 只在同一发送者流内可比；跨发送者的可见全房顺序只能按 stream 到达序归约。
      this.pinned = beacon.message_id;
    } else if (beacon.kind === "room_unpin") {
      if (this.pinned === beacon.message_id) this.pinned = null;
    }
    return "applied";
  }

  private evictReactionOverflow(): void {
    while (this.reactions.size > POINTER_MAX_REACTION_MESSAGES || this.reactionEntryCount > POINTER_MAX_REACTION_ENTRIES) {
      const oldest = this.reactions.keys().next();
      if (oldest.done) break;
      const entries = this.reactions.get(oldest.value);
      if (entries) this.reactionEntryCount -= entries.size;
      this.reactions.delete(oldest.value);
    }
  }

  reactionsFor(messageId: string): { sender: string; glyph: PointerGlyph }[] {
    const bySender = this.reactions.get(messageId);
    if (!bySender) return [];
    return [...bySender.entries()]
      .map(([sender, glyph]) => ({ sender, glyph }))
      .sort((a, b) => a.sender.localeCompare(b.sender));
  }

  pinnedMessageId(): string | null {
    return this.pinned;
  }

  snapshot(): PointerBeaconSnapshot {
    const reactions: PointerBeaconSnapshot["reactions"] = [];
    for (const [message_id, bySender] of this.reactions) {
      for (const [sender, glyph] of bySender) reactions.push({ message_id, sender, glyph });
    }
    reactions.sort((a, b) => `${a.message_id}|${a.sender}`.localeCompare(`${b.message_id}|${b.sender}`));
    return { reactions, pinned_message_id: this.pinned };
  }
}
