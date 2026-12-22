import {
  MAX_ENCRYPTED_ATTACHMENT_BYTES,
  type XmtpAttachmentEnvelope,
  type XmtpAttachmentKey,
} from "./xmtpAttachments";
import {
  computeExpectedChunkCount,
  computeExpectedChunkPlaintextBytes,
  isSafePlainRecord,
  isSafeStorageToken,
  isValidBase64UrlString,
  isValidChunkByteSize,
  isValidChunkCiphertextLength,
  isValidChunkCount,
  isValidChunkIndex,
  isValidIvLength,
} from "../domain/e2eeStorageAndTriageInvariants";

export const CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES = 160 * 1024;
export const CHUNKED_ATTACHMENT_FRAME_PREFIX = "MAPRA1C|";
export const MAX_CHUNKED_ATTACHMENT_CHUNKS = Math.ceil(MAX_ENCRYPTED_ATTACHMENT_BYTES / CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
export const CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES = 16 * 1024;
export const CHUNKED_ATTACHMENT_MAX_FRAME_WIRE_BYTES = 230 * 1024;

export const AES_GCM_IV_BYTES = 12;
export const AES_GCM_TAG_BYTES = 16;
export const ATTACHMENT_KEY_BYTES = 32;
export const MANIFEST_MAGIC = new Uint8Array([0x4d, 0x41, 0x43, 0x31]);
export const MANIFEST_PLAINTEXT_BYTES = CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES - AES_GCM_TAG_BYTES;
export const MANIFEST_AAD = new TextEncoder().encode("MAPRA1C-MANIFEST-V1");
const BASE64URL_PATTERN = /^[A-Za-z0-9_-]*$/u;
const SHA256_HEX_PATTERN = /^[0-9a-f]{64}$/u;
export const MAX_FILE_NAME_CHARS = 512;
export const MAX_MIME_TYPE_CHARS = 200;
export const MAX_INBOUND_ATTACHMENTS = 4;
export const MAX_INBOUND_CIPHERTEXT_BYTES = 48 * 1024 * 1024;
export const MAX_OUTBOUND_ATTACHMENTS = 2;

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

export interface ProgressOptions {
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

export function invalidInput(message: string): ChunkedAttachmentError {
  return new ChunkedAttachmentError("invalid_input", message);
}

export function incomplete(): ChunkedAttachmentError {
  return new ChunkedAttachmentError("incomplete", "文件传输不完整，请让对方重发。");
}

export function integrityMismatch(): ChunkedAttachmentError {
  return new ChunkedAttachmentError("integrity_mismatch", "文件传输不完整，请让对方重发。");
}

export function aborted(message = "已停止发送。已发出的部分不能收回。"): ChunkedAttachmentError {
  return new ChunkedAttachmentError("aborted", message);
}

export function throwIfAborted(signal?: AbortSignal): void {
  if (signal?.aborted) throw aborted("已取消。附件没有继续处理。");
}

export function reportProgress(onProgress: ChunkedAttachmentProgress | undefined, signal: AbortSignal | undefined, ratio: number): void {
  throwIfAborted(signal);
  if (onProgress) onProgress(Math.min(1, Math.max(0, ratio)));
  throwIfAborted(signal);
}

export function requireSubtleCrypto(): SubtleCrypto {
  if (typeof crypto === "undefined" || !crypto.subtle) {
    throw new ChunkedAttachmentError("crypto_unavailable", "当前浏览器不支持安全加密。请换用新版本浏览器。");
  }
  return crypto.subtle;
}

export function normalizeBytes(bytes: ArrayBuffer | Uint8Array): Uint8Array {
  if (bytes instanceof Uint8Array) return bytes;
  if (bytes instanceof ArrayBuffer) return new Uint8Array(bytes);
  throw invalidInput("附件内容格式不对，无法处理。");
}

function base64UrlLength(byteLength: number): number {
  const remainder = byteLength % 3;
  return Math.floor(byteLength / 3) * 4 + (remainder === 0 ? 0 : remainder + 1);
}

function base64UrlDecodedLength(value: string): number | null {
  if (!isValidBase64UrlString(value)) return null;
  if (!BASE64URL_PATTERN.test(value) || value.length % 4 === 1) return null;
  const remainder = value.length % 4;
  return Math.floor(value.length / 4) * 3 + (remainder === 0 ? 0 : remainder - 1);
}

export function bytesToBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
  }
  return btoa(binary).replace(/\+/gu, "-").replace(/\//gu, "_").replace(/=+$/u, "");
}

export function base64UrlToBytes(value: string): Uint8Array | null {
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

export async function sha256Hex(subtle: SubtleCrypto, bytes: Uint8Array): Promise<Sha256Hex> {
  const digest = await subtle.digest("SHA-256", bytes as unknown as BufferSource);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("") as Sha256Hex;
}

export function asRecord(value: unknown): Record<string, unknown> | null {
  if (!isSafePlainRecord(value)) return null;
  return value;
}

export function sameBytes(left: Uint8Array, right: Uint8Array): boolean {
  if (left.byteLength !== right.byteLength) return false;
  for (let index = 0; index < left.byteLength; index += 1) {
    if (left[index] !== right[index]) return false;
  }
  return true;
}

export function chunkInitializationVector(baseIv: Uint8Array, chunkIndex: number): Uint8Array {
  if (!isValidIvLength(baseIv, AES_GCM_IV_BYTES) || !isValidChunkIndex(chunkIndex, MAX_CHUNKED_ATTACHMENT_CHUNKS)) {
    throw invalidInput("附件分块校验信息不对，无法处理。");
  }
  const iv = new Uint8Array(baseIv);
  const view = new DataView(iv.buffer, iv.byteOffset, AES_GCM_IV_BYTES);
  view.setUint32(8, (view.getUint32(8) + chunkIndex) >>> 0);
  return iv;
}

export function chunkAdditionalData(manifest: Pick<ChunkedAttachmentManifest, "attachmentId" | "chunkCount" | "plaintextSha256">, chunkIndex: number): Uint8Array {
  return new TextEncoder().encode(JSON.stringify([
    "MAPRA1C-CHUNK",
    1,
    manifest.attachmentId,
    chunkIndex,
    manifest.chunkCount,
    manifest.plaintextSha256,
  ]));
}

export function expectedChunkCount(byteSize: number): number {
  const count = computeExpectedChunkCount(byteSize, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, MAX_ENCRYPTED_ATTACHMENT_BYTES);
  if (count !== null) return count;
  return byteSize === 0 ? 0 : Math.ceil(byteSize / CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
}

export function expectedChunkPlaintextBytes(byteSize: number, chunkIndex: number): number {
  const expected = computeExpectedChunkPlaintextBytes(
    byteSize,
    chunkIndex,
    CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES,
    MAX_ENCRYPTED_ATTACHMENT_BYTES,
  );
  if (expected === null) return 0;
  const start = chunkIndex * CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES;
  return Math.min(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, Math.max(0, byteSize - start));
}

export function validateManifestRecord(value: unknown): ChunkedAttachmentManifest | null {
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
  if (!isSafeStorageToken(attachmentId, 96)) return null;
  if (typeof fileName !== "string" || fileName.length > MAX_FILE_NAME_CHARS) return null;
  if (typeof mimeType !== "string" || mimeType.length > MAX_MIME_TYPE_CHARS) return null;
  if (typeof byteSize !== "number" || !Number.isSafeInteger(byteSize) || byteSize < 0 || byteSize > MAX_ENCRYPTED_ATTACHMENT_BYTES) return null;
  if (!isValidChunkByteSize(byteSize, MAX_ENCRYPTED_ATTACHMENT_BYTES)) return null;
  if (typeof plaintextSha256 !== "string" || !SHA256_HEX_PATTERN.test(plaintextSha256)) return null;
  if (typeof chunkCount !== "number" || !Number.isSafeInteger(chunkCount) || chunkCount < 0 || chunkCount > MAX_CHUNKED_ATTACHMENT_CHUNKS) return null;
  if (!isValidChunkCount(chunkCount, MAX_CHUNKED_ATTACHMENT_CHUNKS)) return null;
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

export async function encryptManifest(input: {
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

export function serializeChunkedAttachmentFrame(input: {
  attachmentId: string;
  index: number;
  ciphertext: Uint8Array;
}): string {
  if (!input.attachmentId.trim() || input.attachmentId.length > 96) throw invalidInput("附件编号格式不对，无法处理。");
  if (!isSafeStorageToken(input.attachmentId, 96)) throw invalidInput("附件编号格式不对，无法处理。");
  if (!Number.isSafeInteger(input.index) || input.index < 0 || input.index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) throw invalidInput("附件分块编号不对，无法处理。");
  if (!isValidChunkCiphertextLength(input.ciphertext.byteLength, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, AES_GCM_TAG_BYTES)) {
    throw invalidInput("附件分块大小不对，无法安全发送。");
  }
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

export function parseChunkedAttachmentFrame(content: string): { attachmentId: string; index: number; ciphertext: Uint8Array } | null {
  if (!content.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX)) return null;
  if (new TextEncoder().encode(content).byteLength > CHUNKED_ATTACHMENT_MAX_FRAME_WIRE_BYTES) return null;
  try {
    const record = asRecord(JSON.parse(content.slice(CHUNKED_ATTACHMENT_FRAME_PREFIX.length)));
    if (!record || record.v !== 1 || record.kind !== "encrypted-attachment-chunk") return null;
    const attachmentId = record.attachmentId;
    const index = record.index;
    const encodedCiphertext = record.ciphertext;
    if (typeof attachmentId !== "string" || !attachmentId.trim() || attachmentId.length > 96) return null;
    if (!isSafeStorageToken(attachmentId, 96)) return null;
    if (typeof index !== "number" || !Number.isSafeInteger(index) || index < 0 || index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) return null;
    if (typeof encodedCiphertext !== "string") return null;
    const ciphertext = base64UrlToBytes(encodedCiphertext);
    if (!ciphertext) return null;
    if (!isValidChunkCiphertextLength(ciphertext.byteLength, CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, AES_GCM_TAG_BYTES)) return null;
    return { attachmentId, index, ciphertext };
  } catch {
    return null;
  }
}
