import {
  MAX_ENCRYPTED_ATTACHMENT_BYTES,
  parseXmtpAttachmentEnvelope,
  parseXmtpAttachmentKey,
  type XmtpAttachmentEnvelope,
  type XmtpAttachmentKey,
} from "../xmtpAttachments";
import {
  isPlainRecord,
  isSafeAttachmentFileName,
  isSafeAttachmentId,
  isSafeMimeType,
  isSafeNonNegativeInt,
  isValidIsoTimestamp,
  normalizeNonEmptyId,
  utf8ByteLength,
} from "../../domain/xmtpE2eeAndSeatSyncGuards";

export const MAX_INLINE_ATTACHMENT_SOURCE_BYTES = 240 * 1024;
export const MAX_INLINE_ATTACHMENT_MESSAGE_BYTES = 512 * 1024;

const MESSAGE_PREFIX = "MAPRA1|";

export type XmtpAttachmentMessageErrorCode = "invalid_attachment" | "transport_too_large";

export class XmtpAttachmentMessageError extends Error {
  readonly code: XmtpAttachmentMessageErrorCode;

  constructor(code: XmtpAttachmentMessageErrorCode, message: string) {
    super(message);
    this.name = "XmtpAttachmentMessageError";
    this.code = code;
  }
}

export interface XmtpAttachmentTransfer {
  id: string;
  fileName: string;
  mimeType: string;
  byteSize: number;
  createdAt?: string;
  envelope: XmtpAttachmentEnvelope;
  key: XmtpAttachmentKey;
}

export interface XmtpAttachmentMessage {
  text: string;
  attachment: XmtpAttachmentTransfer;
}

export type ParsedXmtpAttachmentMessage =
  | { kind: "none" }
  | { kind: "invalid" }
  | { kind: "attachment"; message: XmtpAttachmentMessage };

function byteLength(text: string): number {
  return utf8ByteLength(text);
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (!isPlainRecord(value)) return null;
  return value;
}

function invalidAttachment(): XmtpAttachmentMessageError {
  return new XmtpAttachmentMessageError("invalid_attachment", "附件信息不完整，暂时不能发送。");
}

function validateTransfer(input: unknown): XmtpAttachmentTransfer {
  const record = asRecord(input);
  if (!record) throw invalidAttachment();
  const id = record.id;
  const fileName = record.fileName;
  const mimeType = record.mimeType;
  const byteSize = record.byteSize;
  const createdAt = record.createdAt;
  if (typeof id !== "string" || !id.trim() || id.length > 96) throw invalidAttachment();
  if (typeof fileName !== "string" || !fileName.trim() || fileName.length > 512) throw invalidAttachment();
  if (typeof mimeType !== "string" || mimeType.length > 200) throw invalidAttachment();
  if (typeof byteSize !== "number" || !Number.isSafeInteger(byteSize) || byteSize < 0 || byteSize > MAX_ENCRYPTED_ATTACHMENT_BYTES) {
    throw invalidAttachment();
  }
  if (createdAt !== undefined && (typeof createdAt !== "string" || Number.isNaN(Date.parse(createdAt)))) throw invalidAttachment();
  if (!isSafeAttachmentId(id) || !isSafeAttachmentFileName(fileName) || !isSafeMimeType(mimeType)) {
    throw invalidAttachment();
  }
  if (!isSafeNonNegativeInt(byteSize) || (createdAt !== undefined && !isValidIsoTimestamp(createdAt))) {
    throw invalidAttachment();
  }
  let envelope: XmtpAttachmentEnvelope;
  let key: XmtpAttachmentKey;
  try {
    envelope = parseXmtpAttachmentEnvelope(record.envelope);
    key = parseXmtpAttachmentKey(record.key);
  } catch {
    throw invalidAttachment();
  }
  const transfer: XmtpAttachmentTransfer = {
    id,
    fileName,
    mimeType,
    byteSize,
    ...(typeof createdAt === "string" ? { createdAt } : {}),
    envelope,
    key,
  };
  Object.freeze(transfer.envelope.encryptedMetadata);
  Object.freeze(transfer.envelope);
  Object.freeze(transfer);
  return transfer;
}

export function serializeEncryptedAttachmentMessage(input: {
  text: string;
  attachment: XmtpAttachmentTransfer;
}): string {
  const attachment = validateTransfer(input.attachment);
  if (typeof input.text !== "string") throw invalidAttachment();
  const encoded = `${MESSAGE_PREFIX}${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment",
    text: input.text,
    attachment,
  })}`;
  if (byteLength(encoded) > MAX_INLINE_ATTACHMENT_MESSAGE_BYTES) {
    throw new XmtpAttachmentMessageError(
      "transport_too_large",
      "这条消息连同附件太大，暂时不能保证送达。请把附件分成几个小文件，或把文字缩短后再试。",
    );
  }
  return encoded;
}

export function parseEncryptedAttachmentMessage(content: string): ParsedXmtpAttachmentMessage {
  if (!content.startsWith(MESSAGE_PREFIX)) return { kind: "none" };
  if (byteLength(content) > MAX_INLINE_ATTACHMENT_MESSAGE_BYTES) return { kind: "invalid" };
  try {
    const raw = JSON.parse(content.slice(MESSAGE_PREFIX.length)) as unknown;
    const record = asRecord(raw);
    if (!record || record.v !== 1 || record.kind !== "encrypted-attachment") return { kind: "invalid" };
    if (typeof record.text !== "string") return { kind: "invalid" };
    return {
      kind: "attachment",
      message: {
        text: record.text,
        attachment: validateTransfer(record.attachment),
      },
    };
  } catch {
    return { kind: "invalid" };
  }
}

const payloadByMessageId = new Map<string, XmtpAttachmentMessage>();

export function prepareIncomingXmtpMessage(messageId: string, content: string): string {
  const safeId = normalizeNonEmptyId(messageId, 512);
  if (!safeId) {
    const parsed = parseEncryptedAttachmentMessage(content);
    if (parsed.kind === "none") return content;
    if (parsed.kind === "invalid") return "【无法打开的附件】";
    return parsed.message.text;
  }
  messageId = safeId;
  const cached = payloadByMessageId.get(messageId);
  if (cached) return cached.text;
  const parsed = parseEncryptedAttachmentMessage(content);
  if (parsed.kind === "none") return content;
  if (parsed.kind === "invalid") return "【无法打开的附件】";
  payloadByMessageId.set(messageId, parsed.message);
  return parsed.message.text;
}

export function encryptedAttachmentForMessage(messageId: string): XmtpAttachmentTransfer | null {
  const safeId = normalizeNonEmptyId(messageId, 512);
  if (!safeId) return null;
  messageId = safeId;
  return payloadByMessageId.get(messageId)?.attachment ?? null;
}

export function clearEncryptedAttachmentMessages(): void {
  payloadByMessageId.clear();
}
