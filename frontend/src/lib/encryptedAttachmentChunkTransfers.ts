import {
  AES_GCM_TAG_BYTES,
  CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES,
  CHUNKED_ATTACHMENT_FRAME_PREFIX,
  MAX_CHUNKED_ATTACHMENT_CHUNKS,
  MAX_INBOUND_ATTACHMENTS,
  MAX_INBOUND_CIPHERTEXT_BYTES,
  MAX_OUTBOUND_ATTACHMENTS,
  aborted,
  invalidInput,
  parseChunkedAttachmentFrame,
  sameBytes,
  serializeChunkedAttachmentFrame,
  type ChunkedAttachmentReception,
  type ChunkedAttachmentSendPart,
  type ChunkedAttachmentSendProgress,
  ChunkedAttachmentError,
} from "./encryptedAttachmentChunkFormat";
import { MAX_ENCRYPTED_ATTACHMENT_BYTES } from "./xmtpAttachments";
import {
  clampNonNegativeInt,
  isSafeStorageToken,
  isValidChunkByteSize,
  isValidChunkCiphertextLength,
  isValidChunkCount,
  isValidChunkIndex,
} from "../domain/e2eeStorageAndTriageInvariants";

export interface ReceptionEntry {
  chunks: Map<number, Uint8Array>;
  conflicted: boolean;
  ciphertextBytes: number;
  updatedAt: number;
}

interface OutboundEntry {
  attachmentId: string;
  fileName: string;
  byteSize: number;
  chunks: Uint8Array[];
  createdAt: number;
  activeController: AbortController | null;
}

const receptionByAttachmentId = new Map<string, ReceptionEntry>();
const outboundByAttachmentId = new Map<string, OutboundEntry>();
const sendProgressByAttachmentId = new Map<string, ChunkedAttachmentSendProgress>();
const receptionListeners = new Set<() => void>();
const sendProgressListeners = new Set<() => void>();

function receptionSnapshot(entry: ReceptionEntry | undefined): ChunkedAttachmentReception {
  return {
    seen: Boolean(entry),
    receivedCount: entry?.chunks.size ?? 0,
    conflicted: entry?.conflicted ?? false,
  };
}

function emitReception(): void {
  for (const listener of [...receptionListeners]) listener();
}

function emitSendProgress(): void {
  for (const listener of [...sendProgressListeners]) listener();
}

function totalInboundCiphertextBytes(): number {
  let total = 0;
  for (const entry of receptionByAttachmentId.values()) total += entry.ciphertextBytes;
  return total;
}

function evictInboundIfNeeded(): void {
  while (
    receptionByAttachmentId.size > MAX_INBOUND_ATTACHMENTS
    || totalInboundCiphertextBytes() > MAX_INBOUND_CIPHERTEXT_BYTES
  ) {
    let oldestId: string | null = null;
    let oldest = Number.POSITIVE_INFINITY;
    for (const [id, entry] of receptionByAttachmentId) {
      const updated = Number.isFinite(entry.updatedAt) ? entry.updatedAt : 0;
      if (updated < oldest) {
        oldest = updated;
        oldestId = id;
      }
    }
    if (!oldestId) return;
    receptionByAttachmentId.delete(oldestId);
  }
}

function ingestChunkCiphertext(attachmentId: string, index: number, ciphertext: Uint8Array): boolean {
  if (!isSafeStorageToken(attachmentId, 96)) return false;
  if (!isValidChunkIndex(index, MAX_CHUNKED_ATTACHMENT_CHUNKS)) return false;
  if (index < 0 || index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) return false;
  if (!isValidChunkCiphertextLength(ciphertext.byteLength, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, AES_GCM_TAG_BYTES)) return false;
  if (ciphertext.byteLength < AES_GCM_TAG_BYTES || ciphertext.byteLength > CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + AES_GCM_TAG_BYTES) return false;
  let entry = receptionByAttachmentId.get(attachmentId);
  if (!entry) {
    entry = { chunks: new Map(), conflicted: false, ciphertextBytes: 0, updatedAt: Date.now() };
    receptionByAttachmentId.set(attachmentId, entry);
  }
  const existing = entry.chunks.get(index);
  if (existing) {
    if (sameBytes(existing, ciphertext)) return false;
    entry.conflicted = true;
    entry.updatedAt = Date.now();
    return false;
  }
  const copy = new Uint8Array(ciphertext);
  entry.chunks.set(index, copy);
  entry.ciphertextBytes += copy.byteLength;
  entry.updatedAt = Date.now();
  evictInboundIfNeeded();
  return true;
}

export function ingestChunkedAttachmentFrames<T extends { content: string }>(messages: readonly T[]): {
  visibleMessages: T[];
  ingestedCount: number;
} {
  const visibleMessages: T[] = [];
  let ingestedCount = 0;
  let changed = false;
  for (const message of messages) {
    if (!message.content.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX)) {
      visibleMessages.push(message);
      continue;
    }
    const frame = parseChunkedAttachmentFrame(message.content);
    if (frame && ingestChunkCiphertext(frame.attachmentId, frame.index, frame.ciphertext)) {
      ingestedCount += 1;
      changed = true;
    } else if (frame) {
      const entry = receptionByAttachmentId.get(frame.attachmentId);
      if (entry?.conflicted) changed = true;
    }
  }
  if (changed) emitReception();
  return { visibleMessages, ingestedCount };
}

export function subscribeChunkedAttachmentReception(listener: () => void): () => void {
  receptionListeners.add(listener);
  return () => receptionListeners.delete(listener);
}

export function getChunkedAttachmentReception(attachmentId: string): ChunkedAttachmentReception {
  return receptionSnapshot(receptionByAttachmentId.get(attachmentId));
}

export function registerOutboundChunkedAttachment(input: {
  attachmentId: string;
  fileName: string;
  byteSize: number;
  chunks: readonly Uint8Array[];
}): void {
  if (!isSafeStorageToken(input.attachmentId, 96)) throw invalidInput("附件编号格式不对，无法处理。");
  if (!isValidChunkByteSize(input.byteSize, MAX_ENCRYPTED_ATTACHMENT_BYTES)) throw invalidInput("附件大小不对，无法处理。");
  if (!isValidChunkCount(input.chunks.length, MAX_CHUNKED_ATTACHMENT_CHUNKS)) throw invalidInput("附件分块数量不对，无法处理。");
  if (!input.attachmentId.trim() || input.attachmentId.length > 96) throw invalidInput("附件编号格式不对，无法处理。");
  if (input.chunks.length > MAX_CHUNKED_ATTACHMENT_CHUNKS) throw invalidInput("附件分块数量不对，无法处理。");
  let changed = false;
  input.chunks.forEach((ciphertext, index) => {
    changed = ingestChunkCiphertext(input.attachmentId, index, ciphertext) || changed;
  });
  if (changed) emitReception();
  outboundByAttachmentId.set(input.attachmentId, {
    attachmentId: input.attachmentId,
    fileName: input.fileName,
    byteSize: input.byteSize,
    chunks: input.chunks.map((chunk) => new Uint8Array(chunk)),
    createdAt: Date.now(),
    activeController: null,
  });
  while (outboundByAttachmentId.size > MAX_OUTBOUND_ATTACHMENTS) {
    const oldest = [...outboundByAttachmentId.values()].sort((left, right) => left.createdAt - right.createdAt)[0];
    if (!oldest || oldest.attachmentId === input.attachmentId) break;
    oldest.activeController?.abort();
    outboundByAttachmentId.delete(oldest.attachmentId);
  }
}

export function hasOutboundChunkedAttachment(attachmentId: string): boolean {
  return outboundByAttachmentId.has(attachmentId);
}

function pruneTerminalSendProgress(): void {
  const terminal = [...sendProgressByAttachmentId].filter(([, progress]) =>
    progress.status === "sent" || progress.status === "failed" || progress.status === "cancelled"
  );
  while (terminal.length > MAX_OUTBOUND_ATTACHMENTS) sendProgressByAttachmentId.delete(terminal.shift()![0]);
}

function writeSendProgress(attachmentId: string, progress: ChunkedAttachmentSendProgress): void {
  const totalChunks = clampNonNegativeInt(progress.totalChunks, MAX_CHUNKED_ATTACHMENT_CHUNKS);
  const sentChunks = clampNonNegativeInt(progress.sentChunks, totalChunks);
  sendProgressByAttachmentId.delete(attachmentId);
  sendProgressByAttachmentId.set(attachmentId, { ...progress, sentChunks, totalChunks });
  pruneTerminalSendProgress();
  emitSendProgress();
}

export function subscribeChunkedAttachmentSendProgress(listener: () => void): () => void {
  sendProgressListeners.add(listener);
  return () => sendProgressListeners.delete(listener);
}

export function getChunkedAttachmentSendProgress(attachmentId: string): ChunkedAttachmentSendProgress | null {
  return sendProgressByAttachmentId.get(attachmentId) ?? null;
}

export function cancelOutboundChunkedAttachmentSend(attachmentId: string): void {
  const outbound = outboundByAttachmentId.get(attachmentId);
  const progress = sendProgressByAttachmentId.get(attachmentId);
  if (!outbound?.activeController || !progress || progress.status !== "sending") return;
  writeSendProgress(attachmentId, { ...progress, status: "cancelling", updatedAt: Date.now() });
  outbound.activeController.abort();
}

export async function sendOutboundChunkedAttachment(input: {
  attachmentId: string;
  manifestContent: string;
  send: (content: string, part: ChunkedAttachmentSendPart) => Promise<void>;
}): Promise<void> {
  const outbound = outboundByAttachmentId.get(input.attachmentId);
  if (!outbound) {
    throw new ChunkedAttachmentError("missing_outbound", "附件准备信息已经过期。请重新选择这个文件。");
  }
  if (outbound.activeController) {
    throw new ChunkedAttachmentError("send_in_progress", "这个附件正在发送。请等这次发送结束。");
  }
  const controller = new AbortController();
  outbound.activeController = controller;
  const totalChunks = outbound.chunks.length;
  writeSendProgress(input.attachmentId, { status: "sending", sentChunks: 0, totalChunks, updatedAt: Date.now() });
  let sentChunks = 0;
  try {
    if (controller.signal.aborted) throw aborted();
    await input.send(input.manifestContent, { kind: "manifest" });
    for (let index = 0; index < outbound.chunks.length; index += 1) {
      if (controller.signal.aborted) throw aborted();
      const content = serializeChunkedAttachmentFrame({
        attachmentId: input.attachmentId,
        index,
        ciphertext: outbound.chunks[index],
      });
      await input.send(content, { kind: "chunk", index });
      if (controller.signal.aborted) throw aborted();
      sentChunks = index + 1;
      writeSendProgress(input.attachmentId, { status: "sending", sentChunks, totalChunks, updatedAt: Date.now() });
    }
    outboundByAttachmentId.delete(input.attachmentId);
    writeSendProgress(input.attachmentId, { status: "sent", sentChunks, totalChunks, updatedAt: Date.now() });
  } catch (error) {
    if (controller.signal.aborted || (error instanceof ChunkedAttachmentError && error.code === "aborted")) {
      writeSendProgress(input.attachmentId, { status: "cancelled", sentChunks, totalChunks, updatedAt: Date.now() });
      throw aborted();
    }
    writeSendProgress(input.attachmentId, { status: "failed", sentChunks, totalChunks, updatedAt: Date.now() });
    throw error;
  } finally {
    const current = outboundByAttachmentId.get(input.attachmentId);
    if (current === outbound) current.activeController = null;
  }
}


export function getChunkedReceptionEntry(attachmentId: string): ReceptionEntry | undefined {
  return receptionByAttachmentId.get(attachmentId);
}

export function clearChunkedAttachmentTransferState(): void {
  receptionByAttachmentId.clear();
  for (const outbound of outboundByAttachmentId.values()) outbound.activeController?.abort();
  outboundByAttachmentId.clear();
  sendProgressByAttachmentId.clear();
  emitReception();
  emitSendProgress();
}
