import { createHash } from "node:crypto";
import { HIDDEN_IDENTIFIER_RE, strictIsoTimestampMs } from "./textBoundary.ts";

const ATTACHMENT_FRAME_PREFIX = "MAPRA1|";
const CHUNKED_ATTACHMENT_FRAME_PREFIX = "MAPRA1C|";
const MAX_ATTACHMENT_FRAME_BYTES = 512 * 1024;
const MAX_ENCRYPTED_ATTACHMENT_BYTES = 10 * 1024 * 1024;
const ATTACHMENT_CIPHERTEXT_SIZE_BUCKETS = new Set([
  4 * 1024,
  16 * 1024,
  64 * 1024,
  256 * 1024,
  1024 * 1024,
  4 * 1024 * 1024,
  MAX_ENCRYPTED_ATTACHMENT_BYTES,
]);
const BASE64URL_RE = /^[A-Za-z0-9_-]*$/;
const SHA256_RE = /^[0-9a-fA-F]{64}$/;

export interface RoomTextForProcessing {
  text: string;
  hasAttachment: boolean;
}

interface InlineAttachmentFrame {
  v?: unknown;
  kind?: unknown;
  text?: unknown;
  attachment?: unknown;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

function base64UrlDecodedLength(value: unknown): number | null {
  if (typeof value !== "string" || !BASE64URL_RE.test(value) || value.length % 4 === 1) return null;
  const remainder = value.length % 4;
  return Math.floor(value.length / 4) * 3 + (remainder === 0 ? 0 : remainder - 1);
}

function decodeBase64Url(value: unknown): Buffer | null {
  if (typeof value !== "string") return null;
  const expectedLength = base64UrlDecodedLength(value);
  if (expectedLength === null) return null;
  const bytes = Buffer.from(value, "base64url");
  return bytes.length === expectedLength ? bytes : null;
}

function wellFormedUtf16(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const unit = value.charCodeAt(index);
    if (unit >= 0xd800 && unit <= 0xdbff) {
      index += 1;
      if (index >= value.length) return false;
      const low = value.charCodeAt(index);
      if (low < 0xdc00 || low > 0xdfff) return false;
    } else if (unit >= 0xdc00 && unit <= 0xdfff) {
      return false;
    }
  }
  return true;
}

/**
 * 与前端 transport 的 v1 闭合 schema 对齐。成员进程不解密附件，
 * 但必须确认控制帧本身真的是完整附件帧；否则 text 字段只是藏在
 * 损坏帧里的普通指令，不能进入房间处理链。
 */
function validInlineAttachment(value: unknown): boolean {
  const attachment = asRecord(value);
  if (!attachment) return false;
  if (!Object.hasOwn(attachment, "id") || !Object.hasOwn(attachment, "fileName") || !Object.hasOwn(attachment, "mimeType") ||
      !Object.hasOwn(attachment, "byteSize") || !Object.hasOwn(attachment, "envelope") || !Object.hasOwn(attachment, "key")) {
    return false;
  }
  if (typeof attachment.id !== "string" || !attachment.id.trim() || attachment.id.length > 96) return false;
  if (typeof attachment.fileName !== "string" || !attachment.fileName.trim() || attachment.fileName.length > 512) return false;
  if (typeof attachment.mimeType !== "string" || attachment.mimeType.length > 200) return false;
  if (HIDDEN_IDENTIFIER_RE.test(attachment.id)) return false;
  if (HIDDEN_IDENTIFIER_RE.test(attachment.fileName) || HIDDEN_IDENTIFIER_RE.test(attachment.mimeType)) return false;
  if (typeof attachment.byteSize !== "number" || !Number.isSafeInteger(attachment.byteSize) ||
      attachment.byteSize < 0 || attachment.byteSize > MAX_ENCRYPTED_ATTACHMENT_BYTES) return false;
  if (attachment.createdAt !== undefined &&
      (typeof attachment.createdAt !== "string" || strictIsoTimestampMs(attachment.createdAt) === null)) return false;

  const envelope = asRecord(attachment.envelope);
  if (!envelope || envelope.version !== 1) return false;
  if (typeof envelope.ciphertextSizeBucket !== "number" || !ATTACHMENT_CIPHERTEXT_SIZE_BUCKETS.has(envelope.ciphertextSizeBucket)) return false;
  if (typeof envelope.ciphertextSha256 !== "string" || !SHA256_RE.test(envelope.ciphertextSha256)) return false;
  const metadata = asRecord(envelope.encryptedMetadata);
  if (!metadata) return false;
  if (base64UrlDecodedLength(metadata.iv) !== 12) return false;
  if (base64UrlDecodedLength(metadata.ciphertext) !== envelope.ciphertextSizeBucket) return false;
  const ciphertext = decodeBase64Url(metadata.ciphertext);
  if (!ciphertext || createHash("sha256").update(ciphertext).digest("hex") !== envelope.ciphertextSha256.toLowerCase()) return false;
  return base64UrlDecodedLength(attachment.key) === 32;
}

function validInlinePayload(value: unknown): boolean {
  const frame = asRecord(value);
  return !!frame && Object.hasOwn(frame, "v") && Object.hasOwn(frame, "kind") && Object.hasOwn(frame, "text") && Object.hasOwn(frame, "attachment") &&
    typeof frame.text === "string" && wellFormedUtf16(frame.text) && validInlineAttachment(frame.attachment);
}

/**
 * XMTP 加密附件控制帧把密文与一次性密钥放在同一根字符串里。
 * 成员进程当前不解密附件；这里只允许人类附带文本继续进入正文处理链，
 * 控制帧其余字段不得进入房间收件箱、模型提示词、桥接输出或日志。
 */
export function roomTextForProcessing(content: string): RoomTextForProcessing {
  if (typeof content !== "string") return { text: "", hasAttachment: false };
  // MAPRA1C 是 10 MiB 分块附件的密文片。成员端不组装、不缓存、不投递：
  // 无论帧是否完整，都不能把大块密文当成房间正文写入收件箱或模型提示词。
  if (content.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX)) return { text: "", hasAttachment: true };
  if (!content.startsWith(ATTACHMENT_FRAME_PREFIX)) return { text: content, hasAttachment: false };
  if (Buffer.byteLength(content, "utf8") > MAX_ATTACHMENT_FRAME_BYTES) return { text: "", hasAttachment: true };
  try {
    const parsed: unknown = JSON.parse(content.slice(ATTACHMENT_FRAME_PREFIX.length));
    if (!validInlinePayload(parsed)) return { text: "", hasAttachment: true };
    const frame = parsed as InlineAttachmentFrame;
    if (frame.v !== 1 || frame.kind !== "encrypted-attachment") return { text: "", hasAttachment: true };
    return { text: typeof frame.text === "string" ? frame.text : "", hasAttachment: true };
  } catch {
    return { text: "", hasAttachment: true };
  }
}
