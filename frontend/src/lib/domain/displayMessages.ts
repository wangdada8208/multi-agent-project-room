import { resolveXmtpSender } from "../roomIdentity";
import type { HubSeatView, TrustTier } from "../localHelper";
import { toLocalChatMessage } from "../xmtpSend";
import type { ChatMessage } from "../../types/chat";
import { stripControlCharacters } from "../../domain/e2eeStorageAndTriageInvariants";

export type ActorKind = "me" | "human" | "cloud" | "local";
export interface RawXmtpMessage {
  id: string;
  senderInboxId: string;
  content: string;
  createdAt: string;
  replyToId?: string;
}
export interface DisplayMessage extends ChatMessage {
  actor: ActorKind;
  sourceSubtitle: string;
  trustTier?: TrustTier;
  replyToId?: string;
  xmtpSenderInboxId?: string;
}

function enrich(message: ChatMessage, me: boolean, seat?: HubSeatView, trustTier?: TrustTier): DisplayMessage {
  const actor: ActorKind = me ? "me" : message.sender_type !== "agent" ? "human"
    : seat?.source === "invite" || seat?.kind === "cloud-agent" ? "cloud" : "local";
  const sourceSubtitle = { me: "我", human: "协作者", cloud: "云端 Agent", local: "电脑端 Agent" }[actor];
  return { ...message, actor, sourceSubtitle, ...(trustTier ? { trustTier } : {}) };
}

type Source =
  | { transport: "hub"; messages: readonly ChatMessage[]; seats: readonly HubSeatView[]; userId?: string }
  | {
      transport: "xmtp"; messages: readonly RawXmtpMessage[]; inboxAddresses: Record<string, string>;
      seats: HubSeatView[]; roomId: string; myInboxId: string; myUsername: string; userId?: string;
      humanNames?: ReadonlyMap<string, string>;
      memberNames?: ReadonlyMap<string, string>;
    };

export function deriveDisplayMessages(source: Source): DisplayMessage[] {
  if (source.transport === "hub") {
    return source.messages.map((message) => enrich(message, message.sender_id === source.userId,
      source.seats.find((seat) => seat.agent_user_id === message.sender_id)));
  }
  const { messages, inboxAddresses, seats, roomId, myInboxId, myUsername, userId, humanNames } = source;
  const sanitizedMemberNames = source.memberNames
    ? new Map([...source.memberNames].map(([k, v]) => [k, stripControlCharacters(v, false).trim()]))
    : undefined;
  source = { ...source, memberNames: sanitizedMemberNames };
  return messages.map((raw) => {
    const resolved = resolveXmtpSender({ senderInboxId: raw.senderInboxId, myInboxId, myUsername, inboxAddresses, seats });
    const me = Boolean(myInboxId && raw.senderInboxId === myInboxId);
    const seat = seats.find((item) => item.group_status !== "removed" && item.xmtp_address.toLowerCase() === resolved.address)
      ?? seats.find((item) => item.xmtp_address.toLowerCase() === resolved.address);
    const humanName = !me && !seat ? humanNames?.get(inboxAddresses[raw.senderInboxId]) : undefined;
    const seatOwner = seat && seat.owner_user_id !== userId ? source.memberNames?.get(seat.owner_user_id) : undefined;
    const cleanSenderName = stripControlCharacters(humanName || resolved.senderName, false).trim() || resolved.senderName;
    const message = toLocalChatMessage({
      id: raw.id, roomId, content: raw.content,
      senderId: me ? userId ?? raw.senderInboxId : raw.senderInboxId,
      senderName: cleanSenderName, senderType: resolved.senderType, createdAt: raw.createdAt,
    });
    const display = enrich(message, me, seat, resolved.trustTier);
    return {
      ...display,
      sourceSubtitle: display.actor === "local" && seatOwner ? `电脑端 · ${seatOwner} 接入` : display.sourceSubtitle,
      xmtpSenderInboxId: raw.senderInboxId,
      ...(raw.replyToId ? { replyToId: raw.replyToId } : {}),
    };
  });
}
