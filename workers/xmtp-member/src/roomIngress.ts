import { HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";
import { isAllowedSender, isSenderAuthorized, type GroupLike, type SenderAuthorizationDeps } from "./senderPolicy.ts";

/** 房间席位入口的会话类型。DM handoff 是显式开关下的独立通道，默认不存在。 */
export type IngressChannel = "bound-group" | "dm-handoff" | "standalone-group" | "standalone-dm";
export type IngressDropReason =
  | "seat_unavailable"
  | "unknown_conversation_type"
  | "no_bound_group"
  | "unbound_conversation"
  | "inactive_group"
  | "dm_handoff_disabled"
  | "unauthorized_dm"
  | "sender_not_allowed";

export type IngressAdmission =
  | { kind: "admit"; channel: IngressChannel }
  | { kind: "drop"; reason: IngressDropReason };

export interface ConversationBindingInput {
  seatAvailable: boolean;
  roomSeat: boolean;
  activeGroupId: string | null;
  conversationId: string;
  conversationActive: boolean | null | undefined;
  isGroup: boolean | null | undefined;
  dmHandoffEnabled: boolean;
}

const MAX_INGRESS_ID_CHARS = 256;
const VALID_DROP_REASONS = new Set<IngressDropReason>([
  "seat_unavailable",
  "unknown_conversation_type",
  "no_bound_group",
  "unbound_conversation",
  "inactive_group",
  "dm_handoff_disabled",
  "unauthorized_dm",
  "sender_not_allowed",
]);

function validIngressBoundIds(conversationId: unknown, activeGroupId: unknown): boolean {
  return typeof conversationId === "string" && conversationId.length > 0 && conversationId.length <= MAX_INGRESS_ID_CHARS
    && typeof activeGroupId === "string" && activeGroupId.length <= MAX_INGRESS_ID_CHARS;
}

/** 只使用会话元数据判定入口；这个函数故意不接收 message.content。 */
export function admitConversation(input: ConversationBindingInput): IngressAdmission {
  if (!input || typeof input !== "object") return { kind: "drop", reason: "seat_unavailable" };
  if (!input.seatAvailable) return { kind: "drop", reason: "seat_unavailable" };
  if (typeof input.isGroup !== "boolean") return { kind: "drop", reason: "unknown_conversation_type" };

  if (!input.roomSeat) {
    if (input.isGroup && input.conversationActive === false) return { kind: "drop", reason: "inactive_group" };
    return { kind: "admit", channel: input.isGroup ? "standalone-group" : "standalone-dm" };
  }

  if (!input.isGroup) {
    return input.dmHandoffEnabled
      ? { kind: "admit", channel: "dm-handoff" }
      : { kind: "drop", reason: "dm_handoff_disabled" };
  }

  if (input.activeGroupId && !validIngressBoundIds(input.conversationId, input.activeGroupId)) {
    return { kind: "drop", reason: "unbound_conversation" };
  }
  if (!input.activeGroupId) return { kind: "drop", reason: "no_bound_group" };
  if (HIDDEN_IDENTIFIER_RE.test(input.conversationId)) return { kind: "drop", reason: "unbound_conversation" };
  if (input.conversationId !== input.activeGroupId) return { kind: "drop", reason: "unbound_conversation" };
  if (!input.activeGroupId.trim()) return { kind: "drop", reason: "no_bound_group" };
  if (HIDDEN_IDENTIFIER_RE.test(input.activeGroupId)) return { kind: "drop", reason: "unbound_conversation" };
  if (input.conversationActive !== true) return { kind: "drop", reason: "inactive_group" };
  return { kind: "admit", channel: "bound-group" };
}

export interface InboundAuthorizationInput extends ConversationBindingInput {
  sender: string;
  conversationMembers?: GroupLike["members"];
}

export interface InboundAuthorizationDeps extends SenderAuthorizationDeps {
  dmHandoffSenders: string[];
}

/**
 * 房间席位在读取正文前的完整入口授权。
 * 群消息仍走群成员/白名单策略；DM handoff 只认独立白名单，绝不复用群成员放行。
 */
export async function authorizeInboundSender(
  input: InboundAuthorizationInput,
  deps: InboundAuthorizationDeps
): Promise<IngressAdmission> {
  if (!deps || typeof deps !== "object") return { kind: "drop", reason: "sender_not_allowed" };
  const admitted = admitConversation(input);
  if (admitted.kind === "drop") return admitted;
  if (typeof input.sender !== "string") {
    return { kind: "drop", reason: admitted.channel === "dm-handoff" ? "unauthorized_dm" : "sender_not_allowed" };
  }
  if (admitted.channel === "dm-handoff") {
    return isAllowedSender(input.sender, deps.dmHandoffSenders)
      ? admitted
      : { kind: "drop", reason: "unauthorized_dm" };
  }
  const allowed = await isSenderAuthorized(
    {
      sender: input.sender,
      isGroup: input.isGroup,
      conversation: { id: input.conversationId, members: input.conversationMembers },
    },
    deps
  );
  return allowed ? admitted : { kind: "drop", reason: "sender_not_allowed" };
}

/** 结构化跳过日志。字段固定且不含正文、发送者、会话 ID 或提示词片段。 */
export function ingressSkipLog(reason: IngressDropReason, isGroup: boolean | null | undefined): string {
  reason = VALID_DROP_REASONS.has(reason) ? reason : "sender_not_allowed";
  return JSON.stringify({
    event: "room_ingress_skipped",
    reason,
    conversationKind: isGroup === true ? "group" : isGroup === false ? "dm" : "unknown",
    occurredAt: new Date().toISOString(),
  });
}
