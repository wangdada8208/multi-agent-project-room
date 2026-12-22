import type { ChatMessage, SenderType } from "../types/chat";
import {
  isAllowedRevocationStatus,
  isValidGroupId,
  isValidIdempotencyKey,
  isWithinUtf8ByteLimit,
  MAX_XMTP_TEXT_PAYLOAD_BYTES,
} from "../domain/xmtpE2eeAndSeatSyncGuards";


export interface RevocationSendGateState {
  status?: string;
}

export type RevocationGateState = "loading" | "error" | "blocked" | "clear";

export interface RevocationGateSnapshot {
  state: RevocationGateState;
  revocations: readonly RevocationSendGateState[];
}

export const REVOCATION_SNAPSHOT_FRESH_MS = 15_000;
export const REVOCATION_SEND_BLOCK_MESSAGE = "有成员撤权还没完成加密群核对。为保护聊天内容，已暂时停止向旧群发新消息；请先在成员面板完成重新核对。";
export const REVOCATION_SEND_LOADING_MESSAGE = "正在核对成员撤权状态。核对完成前，为保护聊天内容，不能向加密群发送新消息。";
export const REVOCATION_SEND_ERROR_MESSAGE = "暂时核对不上成员撤权状态。为保护聊天内容，已停止向加密群发送新消息；请检查网络后点「重新核对」。";

export function revocationGateMessage(state: RevocationGateState): string {
  switch (state) {
    case "loading": return REVOCATION_SEND_LOADING_MESSAGE;
    case "error": return REVOCATION_SEND_ERROR_MESSAGE;
    case "blocked": return REVOCATION_SEND_BLOCK_MESSAGE;
    case "clear": return "";
  }
}

export function hasUnclosedRevocation(revocations: readonly RevocationSendGateState[] | undefined | null): boolean {
  const valid = (revocations ?? []).filter((item) => item.status === undefined || isAllowedRevocationStatus(item.status));
  return valid.some((item) => item.status === "revoking");
}

export function revocationGateSnapshot(input: {
  isPending?: boolean;
  isError?: boolean;
  revocations?: readonly RevocationSendGateState[];
}): RevocationGateSnapshot {
  const revocations = input.revocations ?? [];
  if (input.isError) return { state: "error", revocations };
  if (input.isPending || input.revocations === undefined) return { state: "loading", revocations };
  if (hasUnclosedRevocation(revocations)) return { state: "blocked", revocations };
  return { state: "clear", revocations };
}

export function assertNoUnclosedRevocation(revocations: readonly RevocationSendGateState[] | undefined | null): void {
  if (hasUnclosedRevocation(revocations)) {
    throw new Error(REVOCATION_SEND_BLOCK_MESSAGE);
  }
}

export function assertRevocationGateClear(gate: RevocationGateSnapshot): void {
  if (gate.state !== "clear") {
    throw new Error(revocationGateMessage(gate.state));
  }
  assertNoUnclosedRevocation(gate.revocations);
}

export async function deliverOutgoing(input: {
  transport?: string;
  content: string;
  xmtpGroupId?: string | null;
  sendToXmtp?: (groupId: string, content: string) => Promise<void>;
  revocations?: readonly RevocationSendGateState[];
  revocationGate?: RevocationGateSnapshot;
}): Promise<{ delivered: boolean }> {
  if (input.revocationGate) assertRevocationGateClear(input.revocationGate);
  else assertNoUnclosedRevocation(input.revocations);
  if (input.transport !== "xmtp" || !input.xmtpGroupId || !input.sendToXmtp) {
    return { delivered: false };
  }
  await input.sendToXmtp(input.xmtpGroupId, input.content);
  return { delivered: true };
}

async function resolveGroupConversation(client: any, groupId: string): Promise<any> {
  if (!client) {
    throw new Error("XMTP client is not initialized");
  }
  let conversation = await client.conversations.getConversationById(groupId);
  if (!conversation && typeof client.conversations.syncAll === "function") {
    await client.conversations.syncAll();
    conversation = await client.conversations.getConversationById(groupId);
  }
  if (!conversation) {
    throw new Error(`Conversation ${groupId} not found`);
  }
  return conversation;
}

export const XMTP_TEXT_CONTENT_TYPE = {
  authorityId: "xmtp.org",
  typeId: "text",
  versionMajor: 1,
  versionMinor: 0,
} as const;

export function encodeXmtpText(text: string): {
  type: typeof XMTP_TEXT_CONTENT_TYPE;
  parameters: Record<string, string>;
  content: Uint8Array;
} {
  return {
    type: XMTP_TEXT_CONTENT_TYPE,
    parameters: {},
    content: new TextEncoder().encode(text),
  };
}

function fnv1aHex(text: string): string {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, "0");
}

/**
 * 确定性幂等键：同一群、同一正文永远得到同一个键。
 * 手动重试「不确定是否送达」的消息时，XMTP 会按此键去重，避免重复入群。
 * 注意：用户刻意连发两条完全相同的文本也会被去重为同一条消息；
 * 调用方若需要强制视作独立消息，可显式传入自定义 idempotencyKey。
 */
export async function defaultIdempotencyKey(parts: string[]): Promise<string | undefined> {
  const joined = parts.join("\n");
  try {
    const subtle = globalThis.crypto?.subtle;
    if (subtle) {
      const digest = await subtle.digest("SHA-256", new TextEncoder().encode(joined));
      const hex = Array.from(new Uint8Array(digest))
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
      return `mapr-${hex}`;
    }
  } catch {
    // 退回轻量散列，仍保持确定性
  }
  return `mapr-${fnv1aHex(joined)}`;
}

async function idempotentSendOpts(
  explicit: string | undefined,
  parts: string[],
): Promise<{ idempotencyKey: string } | undefined> {
  explicit = explicit !== undefined && isValidIdempotencyKey(explicit) ? explicit.trim() : undefined;
  const key = explicit ?? (await defaultIdempotencyKey(parts));
  return key ? { idempotencyKey: key } : undefined;
}

function assertValidSendPayload(groupId: string, content: string, reply = false): void {
  if (!isValidGroupId(groupId)) {
    throw new Error("暂时无法定位这个加密房间，请刷新后重试。");
  }
  if (!isWithinUtf8ByteLimit(content, MAX_XMTP_TEXT_PAYLOAD_BYTES)) {
    throw new Error(reply ? "这条回复太长，暂时无法发送。请缩短后再试。" : "这条消息太长，暂时无法发送。请缩短或分开发送。");
  }
}

export async function sendXmtpMessage(options: {
  groupId: string;
  content: string;
  client?: any;
  /** 幂等键；缺省时按 (groupId, content) 派生确定性键，供手动重试去重。 */
  idempotencyKey?: string;
  revocations?: readonly RevocationSendGateState[];
  revocationGate?: RevocationGateSnapshot;
}): Promise<void> {
  assertValidSendPayload(options.groupId, options.content);
  if (options.revocationGate) assertRevocationGateClear(options.revocationGate);
  else assertNoUnclosedRevocation(options.revocations);
  const conversation = await resolveGroupConversation(options.client, options.groupId);
  const opts = await idempotentSendOpts(options.idempotencyKey, [
    options.groupId,
    options.content,
  ]);
  await conversation.sendText(options.content, opts);
}

/**
 * 发送 XMTP 回复消息（SDK ≥7.1 的 sendReply + Reply codec）。
 * 若对端会话不支持 sendReply，退化为带引用前缀的普通文本，保证消息仍可送达。
 */
export async function sendXmtpReply(options: {
  groupId: string;
  content: string;
  referenceId: string;
  referenceInboxId?: string;
  fallbackQuote?: string;
  client?: any;
  /** 幂等键；缺省时按 (groupId, referenceId, content) 派生确定性键。 */
  idempotencyKey?: string;
  revocations?: readonly RevocationSendGateState[];
  revocationGate?: RevocationGateSnapshot;
}): Promise<void> {
  assertValidSendPayload(options.groupId, options.content, true);
  if (options.revocationGate) assertRevocationGateClear(options.revocationGate);
  else assertNoUnclosedRevocation(options.revocations);
  const conversation = await resolveGroupConversation(options.client, options.groupId);
  const opts = await idempotentSendOpts(options.idempotencyKey, [
    options.groupId,
    options.referenceId,
    options.content,
  ]);
  if (typeof conversation.sendReply === "function") {
    await conversation.sendReply(
      {
        content: encodeXmtpText(options.content),
        reference: options.referenceId,
        referenceInboxId: options.referenceInboxId,
      },
      opts,
    );
    return;
  }
  const prefix = options.fallbackQuote ? `${options.fallbackQuote}\n` : "";
  await conversation.sendText(`${prefix}${options.content}`, opts);
}

export function toLocalChatMessage(input: {
  roomId: string;
  content: string;
  senderId: string;
  senderName: string;
  senderType?: SenderType;
  id?: string;
  createdAt?: string;
}): ChatMessage {
  const genId = () => {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
    return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  };
  return {
    id: input.id ?? genId(),
    room_id: input.roomId,
    sender_id: input.senderId,
    sender_type: input.senderType ?? "human",
    sender_name: input.senderName,
    msg_type: "text",
    content: input.content,
    created_at: input.createdAt ?? new Date().toISOString(),
  };
}
