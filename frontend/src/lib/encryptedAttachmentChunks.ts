import {
  MAX_ENCRYPTED_ATTACHMENT_BYTES,
  parseXmtpAttachmentEnvelope,
  parseXmtpAttachmentKey,
  type XmtpAttachmentEnvelope,
  type XmtpAttachmentKey,
  type XmtpAttachmentPlaintext,
} from "./xmtpAttachments";

export const CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES = 160 * 1024;
export const CHUNKED_ATTACHMENT_FRAME_PREFIX = "MAPRA1C|";
export const MAX_CHUNKED_ATTACHMENT_CHUNKS = Math.ceil(MAX_ENCRYPTED_ATTACHMENT_BYTES / CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
export const CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES = 16 * 1024;
export const CHUNKED_ATTACHMENT_MAX_FRAME_WIRE_BYTES = 230 * 1024;

const AES_GCM_IV_BYTES = 12;
const AES_GCM_TAG_BYTES = 16;
const ATTACHMENT_KEY_BYTES = 32;
const MANIFEST_MAGIC = new Uint8Array([0x4d, 0x41, 0x43, 0x31]);
const MANIFEST_PLAINTEXT_BYTES = CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES - AES_GCM_TAG_BYTES;
const MANIFEST_AAD = new TextEncoder().encode("MAPRA1C-MANIFEST-V1");
const BASE64URL_PATTERN = /^[A-Za-z0-9_-]*$/u;
const SHA256_HEX_PATTERN = /^[0-9a-f]{64}$/u;
const MAX_FILE_NAME_CHARS = 512;
const MAX_MIME_TYPE_CHARS = 200;
const MAX_INBOUND_ATTACHMENTS = 4;
const MAX_INBOUND_CIPHERTEXT_BYTES = 48 * 1024 * 1024;
const MAX_OUTBOUND_ATTACHMENTS = 2;

export type Sha256Hex = string & { readonly __brand: "Sha256Hex" };

export type ChunkedAttachmentErrorCode =
  | "aborted"
  | "crypto_unavailable"
  | "decryption_failed"
  | "incomplete"
  | "integrity_mismatch"
  | "invalid_input"
  | "invalid_manifest"
  | "missing_outbound"
  | "send_in_progress"
  | "too_large";

export class ChunkedAttachmentError extends Error {
  readonly code: ChunkedAttachmentErrorCode;

  constructor(code: ChunkedAttachmentErrorCode, message: string) {
    super(message);
    this.name = "ChunkedAttachmentError";
    this.code = code;
  }
}

export interface ChunkedAttachmentManifest {
  version: 1;
  attachmentId: string;
  fileName: string;
  mimeType: string;
  byteSize: number;
  plaintextSha256: Sha256Hex;
  chunkCount: number;
  chunkPlaintextBytes: number;
  chunkCiphertextDigests: string;
  baseIv: string;
}

export interface ChunkedAttachmentEncryptionResult {
  envelope: XmtpAttachmentEnvelope;
  key: XmtpAttachmentKey;
  manifest: ChunkedAttachmentManifest;
  chunks: readonly Uint8Array[];
}

export type ChunkedAttachmentProgress = (ratio: number) => void;

interface ProgressOptions {
  onProgress?: ChunkedAttachmentProgress;
  signal?: AbortSignal;
}

export type ChunkedAttachmentSendPart =
  | { kind: "manifest" }
  | { kind: "chunk"; index: number };

export interface ChunkedAttachmentSendProgress {
  status: "sending" | "cancelling" | "cancelled" | "failed" | "sent";
  sentChunks: number;
  totalChunks: number;
  updatedAt: number;
}

export interface ChunkedAttachmentReception {
  seen: boolean;
  receivedCount: number;
  conflicted: boolean;
}

interface ReceptionEntry {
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

function invalidInput(message: string): ChunkedAttachmentError {
  return new ChunkedAttachmentError("invalid_input", message);
}

function incomplete(): ChunkedAttachmentError {
  return new ChunkedAttachmentError("incomplete", "文件传输不完整，请让对方重发。");
}

function integrityMismatch(): ChunkedAttachmentError {
  return new ChunkedAttachmentError("integrity_mismatch", "文件传输不完整，请让对方重发。");
}

function aborted(message = "已停止发送。已发出的部分不能收回。"): ChunkedAttachmentError {
  return new ChunkedAttachmentError("aborted", message);
}

function throwIfAborted(signal?: AbortSignal): void {
  if (signal?.aborted) throw aborted("已取消。附件没有继续处理。");
}

function reportProgress(onProgress: ChunkedAttachmentProgress | undefined, signal: AbortSignal | undefined, ratio: number): void {
  throwIfAborted(signal);
  if (onProgress) onProgress(Math.min(1, Math.max(0, ratio)));
  throwIfAborted(signal);
}

function requireSubtleCrypto(): SubtleCrypto {
  if (typeof crypto === "undefined" || !crypto.subtle) {
    throw new ChunkedAttachmentError("crypto_unavailable", "当前浏览器不支持安全加密。请换用新版本浏览器。");
  }
  return crypto.subtle;
}

function normalizeBytes(bytes: ArrayBuffer | Uint8Array): Uint8Array {
  if (bytes instanceof Uint8Array) return bytes;
  if (bytes instanceof ArrayBuffer) return new Uint8Array(bytes);
  throw invalidInput("附件内容格式不对，无法处理。");
}

function base64UrlLength(byteLength: number): number {
  const remainder = byteLength % 3;
  return Math.floor(byteLength / 3) * 4 + (remainder === 0 ? 0 : remainder + 1);
}

function base64UrlDecodedLength(value: string): number | null {
  if (!BASE64URL_PATTERN.test(value) || value.length % 4 === 1) return null;
  const remainder = value.length % 4;
  return Math.floor(value.length / 4) * 3 + (remainder === 0 ? 0 : remainder - 1);
}

function bytesToBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
  }
  return btoa(binary).replace(/\+/gu, "-").replace(/\//gu, "_").replace(/=+$/u, "");
}

function base64UrlToBytes(value: string): Uint8Array | null {
  if (base64UrlDecodedLength(value) === null) return null;
  const base64 = value.replace(/-/gu, "+").replace(/_/gu, "/");
  const padded = `${base64}${"=".repeat((4 - (base64.length % 4)) % 4)}`;
  try {
    const binary = atob(padded);
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
    return bytes;
  } catch {
    return null;
  }
}

async function sha256Hex(subtle: SubtleCrypto, bytes: Uint8Array): Promise<Sha256Hex> {
  const digest = await subtle.digest("SHA-256", bytes as unknown as BufferSource);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("") as Sha256Hex;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function sameBytes(left: Uint8Array, right: Uint8Array): boolean {
  if (left.byteLength !== right.byteLength) return false;
  for (let index = 0; index < left.byteLength; index += 1) {
    if (left[index] !== right[index]) return false;
  }
  return true;
}

function chunkInitializationVector(baseIv: Uint8Array, chunkIndex: number): Uint8Array {
  const iv = new Uint8Array(baseIv);
  const view = new DataView(iv.buffer, iv.byteOffset, AES_GCM_IV_BYTES);
  view.setUint32(8, (view.getUint32(8) + chunkIndex) >>> 0);
  return iv;
}

function chunkAdditionalData(manifest: Pick<ChunkedAttachmentManifest, "attachmentId" | "chunkCount" | "plaintextSha256">, chunkIndex: number): Uint8Array {
  return new TextEncoder().encode(JSON.stringify([
    "MAPRA1C-CHUNK",
    1,
    manifest.attachmentId,
    chunkIndex,
    manifest.chunkCount,
    manifest.plaintextSha256,
  ]));
}

function expectedChunkCount(byteSize: number): number {
  return byteSize === 0 ? 0 : Math.ceil(byteSize / CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
}

function expectedChunkPlaintextBytes(byteSize: number, chunkIndex: number): number {
  const start = chunkIndex * CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES;
  return Math.min(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, Math.max(0, byteSize - start));
}

function validateManifestRecord(value: unknown): ChunkedAttachmentManifest | null {
  const record = asRecord(value);
  if (!record || record.v !== 1 || record.kind !== "encrypted-attachment-manifest") return null;
  const attachmentId = record.attachmentId;
  const fileName = record.fileName;
  const mimeType = record.mimeType;
  const byteSize = record.byteSize;
  const plaintextSha256 = record.plaintextSha256;
  const chunkCount = record.chunkCount;
  const chunkPlaintextBytes = record.chunkPlaintextBytes;
  const chunkCiphertextDigests = record.chunkCiphertextDigests;
  const baseIv = record.baseIv;
  if (typeof attachmentId !== "string" || !attachmentId.trim() || attachmentId.length > 96) return null;
  if (typeof fileName !== "string" || fileName.length > MAX_FILE_NAME_CHARS) return null;
  if (typeof mimeType !== "string" || mimeType.length > MAX_MIME_TYPE_CHARS) return null;
  if (typeof byteSize !== "number" || !Number.isSafeInteger(byteSize) || byteSize < 0 || byteSize > MAX_ENCRYPTED_ATTACHMENT_BYTES) return null;
  if (typeof plaintextSha256 !== "string" || !SHA256_HEX_PATTERN.test(plaintextSha256)) return null;
  if (typeof chunkCount !== "number" || !Number.isSafeInteger(chunkCount) || chunkCount < 0 || chunkCount > MAX_CHUNKED_ATTACHMENT_CHUNKS) return null;
  if (chunkPlaintextBytes !== CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES) return null;
  if (chunkCount !== expectedChunkCount(byteSize)) return null;
  if (typeof chunkCiphertextDigests !== "string") return null;
  const digests = base64UrlToBytes(chunkCiphertextDigests);
  if (!digests || digests.byteLength !== chunkCount * 32) return null;
  if (typeof baseIv !== "string" || base64UrlDecodedLength(baseIv) !== AES_GCM_IV_BYTES) return null;
  return {
    version: 1,
    attachmentId,
    fileName,
    mimeType,
    byteSize,
    plaintextSha256: plaintextSha256 as Sha256Hex,
    chunkCount,
    chunkPlaintextBytes,
    chunkCiphertextDigests,
    baseIv,
  };
}

function manifestJson(manifest: ChunkedAttachmentManifest): string {
  return JSON.stringify({
    v: 1,
    kind: "encrypted-attachment-manifest",
    attachmentId: manifest.attachmentId,
    fileName: manifest.fileName,
    mimeType: manifest.mimeType,
    byteSize: manifest.byteSize,
    plaintextSha256: manifest.plaintextSha256,
    chunkCount: manifest.chunkCount,
    chunkPlaintextBytes: manifest.chunkPlaintextBytes,
    chunkCiphertextDigests: manifest.chunkCiphertextDigests,
    baseIv: manifest.baseIv,
  });
}

async function encryptManifest(input: {
  subtle: SubtleCrypto;
  key: CryptoKey;
  manifest: ChunkedAttachmentManifest;
}): Promise<XmtpAttachmentEnvelope> {
  const jsonBytes = new TextEncoder().encode(manifestJson(input.manifest));
  if (jsonBytes.byteLength + 8 > MANIFEST_PLAINTEXT_BYTES) {
    throw invalidInput("附件信息太长，无法安全打包。请换一个短一点的文件名。");
  }
  const plaintext = crypto.getRandomValues(new Uint8Array(MANIFEST_PLAINTEXT_BYTES));
  plaintext.set(MANIFEST_MAGIC, 0);
  new DataView(plaintext.buffer, plaintext.byteOffset, plaintext.byteLength).setUint32(4, jsonBytes.byteLength);
  plaintext.set(jsonBytes, 8);
  const iv = crypto.getRandomValues(new Uint8Array(AES_GCM_IV_BYTES));
  iv[0] |= 0x80;
  let ciphertext: Uint8Array;
  try {
    ciphertext = new Uint8Array(await input.subtle.encrypt(
      { name: "AES-GCM", iv: iv as unknown as BufferSource, additionalData: MANIFEST_AAD as unknown as BufferSource },
      input.key,
      plaintext as unknown as BufferSource,
    ));
  } catch {
    throw new ChunkedAttachmentError("decryption_failed", "附件加密失败。请再试一次。");
  }
  if (ciphertext.byteLength !== CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES) {
    throw new ChunkedAttachmentError("decryption_failed", "附件加密失败。请再试一次。");
  }
  return {
    version: 1,
    ciphertextSizeBucket: CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES,
    ciphertextSha256: await sha256Hex(input.subtle, ciphertext),
    encryptedMetadata: {
      iv: bytesToBase64Url(iv),
      ciphertext: bytesToBase64Url(ciphertext),
    },
  };
}

export function shouldUseChunkedAttachment(byteSize: number): boolean {
  return Number.isSafeInteger(byteSize) && byteSize > 240 * 1024 && byteSize <= MAX_ENCRYPTED_ATTACHMENT_BYTES;
}

export async function encryptChunkedXmtpAttachment(input: {
  attachmentId: string;
  fileName: string;
  mimeType?: string;
  bytes: ArrayBuffer | Uint8Array;
} & ProgressOptions): Promise<ChunkedAttachmentEncryptionResult> {
  reportProgress(input.onProgress, input.signal, 0);
  const subtle = requireSubtleCrypto();
  const bytes = normalizeBytes(input.bytes);
  if (bytes.byteLength > MAX_ENCRYPTED_ATTACHMENT_BYTES) {
    throw new ChunkedAttachmentError("too_large", "这个文件超过 10 MB 上限。请压缩后再试，或分成几个小文件。");
  }
  if (!input.attachmentId.trim() || input.attachmentId.length > 96) throw invalidInput("附件编号格式不对，无法处理。");
  if (typeof input.fileName !== "string" || input.fileName.length > MAX_FILE_NAME_CHARS) throw invalidInput("附件文件名太长，无法处理。");
  const mimeType = input.mimeType ?? "";
  if (typeof mimeType !== "string" || mimeType.length > MAX_MIME_TYPE_CHARS) throw invalidInput("附件类型格式不对，无法处理。");

  const plaintextSha256 = await sha256Hex(subtle, bytes);
  reportProgress(input.onProgress, input.signal, 0.06);
  const keyBytes = crypto.getRandomValues(new Uint8Array(ATTACHMENT_KEY_BYTES));
  const baseIvBytes = crypto.getRandomValues(new Uint8Array(AES_GCM_IV_BYTES));
  baseIvBytes[0] &= 0x7f;
  const chunkCount = expectedChunkCount(bytes.byteLength);
  let key: CryptoKey;
  try {
    key = await subtle.importKey("raw", keyBytes as unknown as BufferSource, { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
  } catch {
    throw new ChunkedAttachmentError("decryption_failed", "附件加密失败。请再试一次。");
  }

  const partialManifest = {
    attachmentId: input.attachmentId,
    chunkCount,
    plaintextSha256,
  };
  const chunks: Uint8Array[] = [];
  const ciphertextDigests = new Uint8Array(chunkCount * 32);
  for (let index = 0; index < chunkCount; index += 1) {
    throwIfAborted(input.signal);
    const start = index * CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES;
    const end = Math.min(start + CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, bytes.byteLength);
    const iv = chunkInitializationVector(baseIvBytes, index);
    let ciphertext: Uint8Array;
    try {
      ciphertext = new Uint8Array(await subtle.encrypt(
        {
          name: "AES-GCM",
          iv: iv as unknown as BufferSource,
          additionalData: chunkAdditionalData(partialManifest, index) as unknown as BufferSource,
        },
        key,
        bytes.subarray(start, end) as unknown as BufferSource,
      ));
    } catch {
      throw new ChunkedAttachmentError("decryption_failed", "附件加密失败。请再试一次。");
    }
    chunks.push(ciphertext);
    const digest = new Uint8Array(await subtle.digest("SHA-256", ciphertext as unknown as BufferSource));
    ciphertextDigests.set(digest, index * 32);
    const ratio = 0.06 + 0.82 * ((index + 1) / Math.max(1, chunkCount));
    reportProgress(input.onProgress, input.signal, ratio);
  }

  const manifest: ChunkedAttachmentManifest = {
    version: 1,
    attachmentId: input.attachmentId,
    fileName: input.fileName,
    mimeType,
    byteSize: bytes.byteLength,
    plaintextSha256,
    chunkCount,
    chunkPlaintextBytes: CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES,
    chunkCiphertextDigests: bytesToBase64Url(ciphertextDigests),
    baseIv: bytesToBase64Url(baseIvBytes),
  };
  const envelope = await encryptManifest({ subtle, key, manifest });
  reportProgress(input.onProgress, input.signal, 1);
  return {
    envelope,
    key: parseXmtpAttachmentKey(bytesToBase64Url(keyBytes)),
    manifest,
    chunks,
  };
}

export async function readChunkedAttachmentManifest(input: {
  envelope: unknown;
  key: unknown;
  signal?: AbortSignal;
}): Promise<ChunkedAttachmentManifest | null> {
  throwIfAborted(input.signal);
  const subtle = requireSubtleCrypto();
  let envelope: XmtpAttachmentEnvelope;
  let encodedKey: XmtpAttachmentKey;
  try {
    envelope = parseXmtpAttachmentEnvelope(input.envelope);
    encodedKey = parseXmtpAttachmentKey(input.key);
  } catch {
    return null;
  }
  if (envelope.ciphertextSizeBucket !== CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES) return null;
  const iv = base64UrlToBytes(envelope.encryptedMetadata.iv);
  const ciphertext = base64UrlToBytes(envelope.encryptedMetadata.ciphertext);
  const keyBytes = base64UrlToBytes(encodedKey);
  if (!iv || !ciphertext || !keyBytes) return null;
  if (await sha256Hex(subtle, ciphertext) !== envelope.ciphertextSha256.toLowerCase()) return null;
  let key: CryptoKey;
  try {
    key = await subtle.importKey("raw", keyBytes as unknown as BufferSource, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  } catch {
    return null;
  }
  let plaintext: Uint8Array;
  try {
    plaintext = new Uint8Array(await subtle.decrypt(
      { name: "AES-GCM", iv: iv as unknown as BufferSource, additionalData: MANIFEST_AAD as unknown as BufferSource },
      key,
      ciphertext as unknown as BufferSource,
    ));
  } catch {
    return null;
  }
  throwIfAborted(input.signal);
  if (plaintext.byteLength !== MANIFEST_PLAINTEXT_BYTES) return null;
  for (let index = 0; index < MANIFEST_MAGIC.length; index += 1) {
    if (plaintext[index] !== MANIFEST_MAGIC[index]) return null;
  }
  const jsonLength = new DataView(plaintext.buffer, plaintext.byteOffset, plaintext.byteLength).getUint32(4);
  if (jsonLength > plaintext.byteLength - 8) return null;
  try {
    const json = new TextDecoder("utf-8", { fatal: true }).decode(plaintext.subarray(8, 8 + jsonLength));
    return validateManifestRecord(JSON.parse(json));
  } catch {
    return null;
  }
}

function receptionSnapshot(entry: ReceptionEntry | undefined): ChunkedAttachmentReception {
  return {
    seen: Boolean(entry),
    receivedCount: entry?.chunks.size ?? 0,
    conflicted: entry?.conflicted ?? false,
  };
}

function emitReception(): void {
  for (const listener of receptionListeners) listener();
}

function emitSendProgress(): void {
  for (const listener of sendProgressListeners) listener();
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
      if (entry.updatedAt < oldest) {
        oldest = entry.updatedAt;
        oldestId = id;
      }
    }
    if (!oldestId) return;
    receptionByAttachmentId.delete(oldestId);
  }
}

function ingestChunkCiphertext(attachmentId: string, index: number, ciphertext: Uint8Array): boolean {
  if (index < 0 || index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) return false;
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

export function serializeChunkedAttachmentFrame(input: {
  attachmentId: string;
  index: number;
  ciphertext: Uint8Array;
}): string {
  if (!input.attachmentId.trim() || input.attachmentId.length > 96) throw invalidInput("附件编号格式不对，无法处理。");
  if (!Number.isSafeInteger(input.index) || input.index < 0 || input.index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) throw invalidInput("附件分块编号不对，无法处理。");
  const encoded = `${CHUNKED_ATTACHMENT_FRAME_PREFIX}${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment-chunk",
    attachmentId: input.attachmentId,
    index: input.index,
    ciphertext: bytesToBase64Url(input.ciphertext),
  })}`;
  if (new TextEncoder().encode(encoded).byteLength > CHUNKED_ATTACHMENT_MAX_FRAME_WIRE_BYTES) {
    throw invalidInput("附件分块太大，无法安全发送。");
  }
  return encoded;
}

function parseChunkedAttachmentFrame(content: string): { attachmentId: string; index: number; ciphertext: Uint8Array } | null {
  if (!content.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX)) return null;
  if (new TextEncoder().encode(content).byteLength > CHUNKED_ATTACHMENT_MAX_FRAME_WIRE_BYTES) return null;
  try {
    const record = asRecord(JSON.parse(content.slice(CHUNKED_ATTACHMENT_FRAME_PREFIX.length)));
    if (!record || record.v !== 1 || record.kind !== "encrypted-attachment-chunk") return null;
    const attachmentId = record.attachmentId;
    const index = record.index;
    const encodedCiphertext = record.ciphertext;
    if (typeof attachmentId !== "string" || !attachmentId.trim() || attachmentId.length > 96) return null;
    if (typeof index !== "number" || !Number.isSafeInteger(index) || index < 0 || index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) return null;
    if (typeof encodedCiphertext !== "string") return null;
    const ciphertext = base64UrlToBytes(encodedCiphertext);
    if (!ciphertext) return null;
    return { attachmentId, index, ciphertext };
  } catch {
    return null;
  }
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

function writeSendProgress(attachmentId: string, progress: ChunkedAttachmentSendProgress): void {
  sendProgressByAttachmentId.set(attachmentId, progress);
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

export async function decryptStoredChunkedXmtpAttachment(input: {
  manifest: ChunkedAttachmentManifest;
  key: unknown;
} & ProgressOptions): Promise<XmtpAttachmentPlaintext> {
  reportProgress(input.onProgress, input.signal, 0);
  const subtle = requireSubtleCrypto();
  const manifest = validateManifestRecord({
    v: input.manifest.version,
    kind: "encrypted-attachment-manifest",
    attachmentId: input.manifest.attachmentId,
    fileName: input.manifest.fileName,
    mimeType: input.manifest.mimeType,
    byteSize: input.manifest.byteSize,
    plaintextSha256: input.manifest.plaintextSha256,
    chunkCount: input.manifest.chunkCount,
    chunkPlaintextBytes: input.manifest.chunkPlaintextBytes,
    chunkCiphertextDigests: input.manifest.chunkCiphertextDigests,
    baseIv: input.manifest.baseIv,
  });
  if (!manifest) throw new ChunkedAttachmentError("invalid_manifest", "附件信息不完整，无法读取。");
  const entry = receptionByAttachmentId.get(manifest.attachmentId);
  if (entry?.conflicted) throw integrityMismatch();
  if (manifest.chunkCount > 0 && (!entry || entry.chunks.size < manifest.chunkCount)) throw incomplete();
  let encodedKey: XmtpAttachmentKey;
  try {
    encodedKey = parseXmtpAttachmentKey(input.key);
  } catch {
    throw new ChunkedAttachmentError("decryption_failed", "附件密钥不对，或附件内容已经损坏。");
  }
  const keyBytes = base64UrlToBytes(encodedKey);
  const baseIv = base64UrlToBytes(manifest.baseIv);
  const digestBytes = base64UrlToBytes(manifest.chunkCiphertextDigests);
  if (!keyBytes || !baseIv || !digestBytes) throw new ChunkedAttachmentError("invalid_manifest", "附件信息不完整，无法读取。");
  let key: CryptoKey;
  try {
    key = await subtle.importKey("raw", keyBytes as unknown as BufferSource, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  } catch {
    throw new ChunkedAttachmentError("decryption_failed", "附件密钥不对，或附件内容已经损坏。");
  }

  const plaintext = new Uint8Array(manifest.byteSize);
  for (let index = 0; index < manifest.chunkCount; index += 1) {
    throwIfAborted(input.signal);
    const ciphertext = entry?.chunks.get(index);
    if (!ciphertext) throw incomplete();
    const expectedPlaintextBytes = expectedChunkPlaintextBytes(manifest.byteSize, index);
    if (ciphertext.byteLength !== expectedPlaintextBytes + AES_GCM_TAG_BYTES) throw integrityMismatch();
    const actualDigest = await sha256Hex(subtle, ciphertext);
    const expectedDigest = [...digestBytes.subarray(index * 32, index * 32 + 32)]
      .map((byte) => byte.toString(16).padStart(2, "0")).join("");
    if (actualDigest !== expectedDigest) throw integrityMismatch();
    const iv = chunkInitializationVector(baseIv, index);
    let decrypted: Uint8Array;
    try {
      decrypted = new Uint8Array(await subtle.decrypt(
        {
          name: "AES-GCM",
          iv: iv as unknown as BufferSource,
          additionalData: chunkAdditionalData(manifest, index) as unknown as BufferSource,
        },
        key,
        ciphertext as unknown as BufferSource,
      ));
    } catch {
      throw integrityMismatch();
    }
    if (decrypted.byteLength !== expectedPlaintextBytes) throw integrityMismatch();
    plaintext.set(decrypted, index * CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
    reportProgress(input.onProgress, input.signal, 0.08 + 0.82 * ((index + 1) / Math.max(1, manifest.chunkCount)));
  }
  const actualPlaintextDigest = await sha256Hex(subtle, plaintext);
  if (actualPlaintextDigest !== manifest.plaintextSha256) throw integrityMismatch();
  reportProgress(input.onProgress, input.signal, 1);
  return { fileName: manifest.fileName, mimeType: manifest.mimeType, bytes: plaintext };
}

export function clearChunkedAttachmentTransferState(): void {
  receptionByAttachmentId.clear();
  for (const outbound of outboundByAttachmentId.values()) outbound.activeController?.abort();
  outboundByAttachmentId.clear();
  sendProgressByAttachmentId.clear();
  emitReception();
  emitSendProgress();
}
