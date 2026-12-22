import {
  clampUnitRatio,
  isAllowedBucketSize,
  isPlainRecord,
  isSafeNonNegativeInt,
  isValidBase64UrlToken,
  isValidSha256Hex,
} from "../domain/xmtpE2eeAndSeatSyncGuards";

export const MAX_ENCRYPTED_ATTACHMENT_BYTES = 10 * 1024 * 1024;
export const ATTACHMENT_CIPHERTEXT_SIZE_BUCKETS = Object.freeze([
  4 * 1024,
  16 * 1024,
  64 * 1024,
  256 * 1024,
  1024 * 1024,
  4 * 1024 * 1024,
  MAX_ENCRYPTED_ATTACHMENT_BYTES,
] as const);

const AES_GCM_IV_BYTES = 12;
const AES_GCM_TAG_BYTES = 16;
const ATTACHMENT_KEY_BYTES = 32;
const COPY_CHUNK_BYTES = 256 * 1024;
const ENCRYPTION_CHUNK_BYTES = 64 * 1024;
const PAYLOAD_MAGIC = new Uint8Array([0x4d, 0x41, 0x50, 0x31]);
const PAYLOAD_HEADER_BYTES = 16;
const BASE64URL_PATTERN = /^[A-Za-z0-9_-]*$/u;

export type XmtpAttachmentKey = string & { readonly __brand: "XmtpAttachmentKey" };

export type XmtpAttachmentErrorCode =
  | "aborted"
  | "crypto_unavailable"
  | "decryption_failed"
  | "encryption_failed"
  | "integrity_mismatch"
  | "invalid_envelope"
  | "invalid_input"
  | "invalid_key"
  | "too_large"
  | "unsupported_version";

export class XmtpAttachmentError extends Error {
  readonly code: XmtpAttachmentErrorCode;

  constructor(code: XmtpAttachmentErrorCode, message: string) {
    super(message);
    this.name = "XmtpAttachmentError";
    this.code = code;
  }
}

export interface XmtpAttachmentEnvelope {
  version: 1;
  ciphertextSizeBucket: number;
  ciphertextSha256: string;
  encryptedMetadata: {
    iv: string;
    ciphertext: string;
  };
}

export interface XmtpEncryptedAttachment {
  envelope: XmtpAttachmentEnvelope;
  key: XmtpAttachmentKey;
}

export interface XmtpAttachmentPlaintext {
  fileName: string;
  mimeType: string;
  bytes: Uint8Array;
}

export type XmtpAttachmentProgress = (ratio: number) => void;

interface ProgressOptions {
  onProgress?: XmtpAttachmentProgress;
  signal?: AbortSignal;
}

function invalidInput(message: string): XmtpAttachmentError {
  return new XmtpAttachmentError("invalid_input", message);
}

function invalidEnvelope(message = "附件信封不完整或格式不对，无法读取。"): XmtpAttachmentError {
  return new XmtpAttachmentError("invalid_envelope", message);
}

function tooLarge(): XmtpAttachmentError {
  return new XmtpAttachmentError("too_large", "附件加密后超过 10 MB 上限。请换成更小的文件。");
}

function aborted(): XmtpAttachmentError {
  return new XmtpAttachmentError("aborted", "已取消。附件没有继续处理。");
}

function throwIfAborted(signal?: AbortSignal): void {
  if (signal?.aborted) throw aborted();
}

function reportProgress(onProgress: XmtpAttachmentProgress | undefined, signal: AbortSignal | undefined, ratio: number): void {
  throwIfAborted(signal);
  if (onProgress) onProgress(clampUnitRatio(ratio));
  throwIfAborted(signal);
}

function requireSubtleCrypto(): SubtleCrypto {
  if (typeof crypto === "undefined" || !crypto.subtle) {
    throw new XmtpAttachmentError("crypto_unavailable", "当前浏览器不支持安全加密。请换用新版本浏览器。");
  }
  return crypto.subtle;
}

function normalizeBytes(bytes: ArrayBuffer | Uint8Array): Uint8Array {
  if (bytes instanceof Uint8Array) return bytes;
  if (bytes instanceof ArrayBuffer) return new Uint8Array(bytes);
  throw invalidInput("附件内容格式不对，无法处理。");
}

function encodeStringLossless(text: string): Uint8Array {
  const bytes = new Uint8Array(text.length * 2);
  for (let index = 0; index < text.length; index += 1) {
    const unit = text.charCodeAt(index);
    bytes[index * 2] = unit & 0xff;
    bytes[index * 2 + 1] = unit >>> 8;
  }
  return bytes;
}

function decodeStringLossless(bytes: Uint8Array): string {
  if (bytes.length % 2 !== 0) {
    throw new XmtpAttachmentError("decryption_failed", "附件内容损坏，无法还原。");
  }
  let result = "";
  for (let offset = 0; offset < bytes.length; offset += 0x10000) {
    const end = Math.min(offset + 0x10000, bytes.length);
    const units: number[] = [];
    for (let index = offset; index < end; index += 2) {
      units.push(bytes[index] | (bytes[index + 1] << 8));
    }
    result += String.fromCharCode(...units);
  }
  return result;
}

function base64UrlLength(byteLength: number): number {
  const remainder = byteLength % 3;
  return Math.floor(byteLength / 3) * 4 + (remainder === 0 ? 0 : remainder + 1);
}

function base64UrlDecodedLength(value: string): number | null {
  if (!BASE64URL_PATTERN.test(value) || value.length % 4 === 1 || !isValidBase64UrlToken(value)) return null;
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

function asRecord(value: unknown): Record<string, unknown> | null {
  if (!isPlainRecord(value)) return null;
  return value;
}

function ciphertextLayout(bucket: number): { plaintextLength: number; chunkCount: number } | null {
  const maximumChunks = Math.ceil(bucket / ENCRYPTION_CHUNK_BYTES);
  for (let chunkCount = 1; chunkCount <= maximumChunks; chunkCount += 1) {
    const plaintextLength = bucket - chunkCount * AES_GCM_TAG_BYTES;
    if (plaintextLength > 0 && Math.ceil(plaintextLength / ENCRYPTION_CHUNK_BYTES) === chunkCount) {
      return { plaintextLength, chunkCount };
    }
  }
  return null;
}

function selectCiphertextBucket(payloadLength: number): { bucket: number; plaintextLength: number; chunkCount: number } {
  for (const bucket of ATTACHMENT_CIPHERTEXT_SIZE_BUCKETS) {
    const layout = ciphertextLayout(bucket);
    if (layout && payloadLength <= layout.plaintextLength) return { bucket, ...layout };
  }
  throw tooLarge();
}

function chunkInitializationVector(baseIv: Uint8Array, chunkIndex: number): Uint8Array {
  const iv = new Uint8Array(baseIv);
  const view = new DataView(iv.buffer, iv.byteOffset, AES_GCM_IV_BYTES);
  view.setUint32(8, (view.getUint32(8) + chunkIndex) >>> 0);
  return iv;
}

function chunkAdditionalData(bucket: number, chunkIndex: number, chunkCount: number): Uint8Array {
  const bytes = new Uint8Array(16);
  bytes.set(PAYLOAD_MAGIC, 0);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  view.setUint32(4, bucket);
  view.setUint32(8, chunkIndex);
  view.setUint32(12, chunkCount);
  return bytes;
}

function copyIntoChunked(input: {
  target: Uint8Array;
  source: Uint8Array;
  targetOffset: number;
  onProgress?: XmtpAttachmentProgress;
  signal?: AbortSignal;
  progressStart: number;
  progressEnd: number;
}): void {
  const total = input.source.byteLength;
  if (total === 0) {
    reportProgress(input.onProgress, input.signal, input.progressEnd);
    return;
  }
  let copied = 0;
  while (copied < total) {
    throwIfAborted(input.signal);
    const end = Math.min(copied + COPY_CHUNK_BYTES, total);
    input.target.set(input.source.subarray(copied, end), input.targetOffset + copied);
    copied = end;
    const ratio = input.progressStart + (input.progressEnd - input.progressStart) * (copied / total);
    reportProgress(input.onProgress, input.signal, ratio);
  }
}

function writePayloadHeader(payload: Uint8Array, fileNameBytes: number, mimeTypeBytes: number, contentBytes: number): void {
  payload.set(PAYLOAD_MAGIC, 0);
  const view = new DataView(payload.buffer, payload.byteOffset, PAYLOAD_HEADER_BYTES);
  view.setUint32(4, fileNameBytes);
  view.setUint32(8, mimeTypeBytes);
  view.setUint32(12, contentBytes);
}

function readPayloadLength(view: DataView, offset: number): number {
  return view.getUint32(offset);
}

async function sha256Hex(subtle: SubtleCrypto, bytes: Uint8Array): Promise<string> {
  const digest = await subtle.digest("SHA-256", bytes as unknown as BufferSource);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function parseXmtpAttachmentKey(value: unknown): XmtpAttachmentKey {
  if (typeof value !== "string" || !isValidBase64UrlToken(value)) {
    throw new XmtpAttachmentError("invalid_key", "附件密钥格式不对，无法解密。");
  }
  const decoded = base64UrlToBytes(value);
  if (!decoded || decoded.byteLength !== ATTACHMENT_KEY_BYTES) {
    throw new XmtpAttachmentError("invalid_key", "附件密钥格式不对，无法解密。");
  }
  return value as XmtpAttachmentKey;
}

export function parseXmtpAttachmentEnvelope(input: unknown): XmtpAttachmentEnvelope {
  let raw = input;
  if (typeof raw === "string") {
    if (raw.length > base64UrlLength(MAX_ENCRYPTED_ATTACHMENT_BYTES) + 512) throw invalidEnvelope();
    try {
      raw = JSON.parse(raw);
    } catch {
      throw invalidEnvelope();
    }
  }
  const record = asRecord(raw);
  if (!record) throw invalidEnvelope();
  if (record.version !== 1) {
    throw new XmtpAttachmentError("unsupported_version", "这个附件版本太新或太旧，当前无法读取。");
  }
  const bucket = record.ciphertextSizeBucket;
  if (typeof bucket !== "number" || !ATTACHMENT_CIPHERTEXT_SIZE_BUCKETS.some((candidate) => candidate === bucket)) {
    throw invalidEnvelope();
  }
  if (!isAllowedBucketSize(bucket)) throw invalidEnvelope();
  const digest = record.ciphertextSha256;
  if (typeof digest !== "string" || !/^[0-9a-fA-F]{64}$/u.test(digest) || !isValidSha256Hex(digest)) throw invalidEnvelope();
  const metadata = asRecord(record.encryptedMetadata);
  if (!metadata) throw invalidEnvelope();
  const iv = metadata.iv;
  const ciphertext = metadata.ciphertext;
  if (typeof iv !== "string" || typeof ciphertext !== "string") throw invalidEnvelope();
  if (base64UrlDecodedLength(iv) !== AES_GCM_IV_BYTES) throw invalidEnvelope();
  if (base64UrlDecodedLength(ciphertext) !== bucket) throw invalidEnvelope();
  return {
    version: 1,
    ciphertextSizeBucket: bucket,
    ciphertextSha256: digest.toLowerCase(),
    encryptedMetadata: { iv, ciphertext },
  };
}

export function serializeXmtpAttachmentEnvelope(input: unknown): string {
  const envelope = parseXmtpAttachmentEnvelope(input);
  return JSON.stringify({
    version: envelope.version,
    ciphertextSizeBucket: envelope.ciphertextSizeBucket,
    ciphertextSha256: envelope.ciphertextSha256,
    encryptedMetadata: {
      iv: envelope.encryptedMetadata.iv,
      ciphertext: envelope.encryptedMetadata.ciphertext,
    },
  });
}

async function encryptPayloadChunks(input: {
  subtle: SubtleCrypto;
  key: CryptoKey;
  baseIv: Uint8Array;
  payload: Uint8Array;
  bucket: number;
  chunkCount: number;
  onProgress?: XmtpAttachmentProgress;
  signal?: AbortSignal;
}): Promise<Uint8Array> {
  const ciphertext = new Uint8Array(input.bucket);
  let ciphertextOffset = 0;
  for (let chunkIndex = 0; chunkIndex < input.chunkCount; chunkIndex += 1) {
    throwIfAborted(input.signal);
    const plaintextStart = chunkIndex * ENCRYPTION_CHUNK_BYTES;
    const plaintextEnd = Math.min(plaintextStart + ENCRYPTION_CHUNK_BYTES, input.payload.byteLength);
    const iv = chunkInitializationVector(input.baseIv, chunkIndex);
    let encryptedChunk: Uint8Array;
    try {
      encryptedChunk = new Uint8Array(await input.subtle.encrypt(
        {
          name: "AES-GCM",
          iv: iv as unknown as BufferSource,
          additionalData: chunkAdditionalData(input.bucket, chunkIndex, input.chunkCount) as unknown as BufferSource,
        },
        input.key,
        input.payload.subarray(plaintextStart, plaintextEnd) as unknown as BufferSource,
      ));
    } catch {
      throw new XmtpAttachmentError("encryption_failed", "附件加密失败。请再试一次。");
    }
    ciphertext.set(encryptedChunk, ciphertextOffset);
    ciphertextOffset += encryptedChunk.byteLength;
    const ratio = 0.45 + 0.45 * ((chunkIndex + 1) / input.chunkCount);
    reportProgress(input.onProgress, input.signal, ratio);
  }
  if (ciphertextOffset !== input.bucket) {
    throw new XmtpAttachmentError("encryption_failed", "附件加密失败。请再试一次。");
  }
  return ciphertext;
}

async function decryptPayloadChunks(input: {
  subtle: SubtleCrypto;
  key: CryptoKey;
  baseIv: Uint8Array;
  ciphertext: Uint8Array;
  bucket: number;
  onProgress?: XmtpAttachmentProgress;
  signal?: AbortSignal;
}): Promise<Uint8Array> {
  const layout = ciphertextLayout(input.bucket);
  if (!layout) throw invalidEnvelope();
  const plaintext = new Uint8Array(layout.plaintextLength);
  let ciphertextOffset = 0;
  for (let chunkIndex = 0; chunkIndex < layout.chunkCount; chunkIndex += 1) {
    throwIfAborted(input.signal);
    const plaintextStart = chunkIndex * ENCRYPTION_CHUNK_BYTES;
    const plaintextEnd = Math.min(plaintextStart + ENCRYPTION_CHUNK_BYTES, layout.plaintextLength);
    const ciphertextLength = plaintextEnd - plaintextStart + AES_GCM_TAG_BYTES;
    if (ciphertextOffset + ciphertextLength > input.ciphertext.byteLength) throw invalidEnvelope();
    const iv = chunkInitializationVector(input.baseIv, chunkIndex);
    let decryptedChunk: Uint8Array;
    try {
      decryptedChunk = new Uint8Array(await input.subtle.decrypt(
        {
          name: "AES-GCM",
          iv: iv as unknown as BufferSource,
          additionalData: chunkAdditionalData(input.bucket, chunkIndex, layout.chunkCount) as unknown as BufferSource,
        },
        input.key,
        input.ciphertext.subarray(ciphertextOffset, ciphertextOffset + ciphertextLength) as unknown as BufferSource,
      ));
    } catch {
      throw new XmtpAttachmentError("decryption_failed", "附件密钥不对，或附件内容已经损坏。");
    }
    plaintext.set(decryptedChunk, plaintextStart);
    ciphertextOffset += ciphertextLength;
    const ratio = 0.25 + 0.5 * ((chunkIndex + 1) / layout.chunkCount);
    reportProgress(input.onProgress, input.signal, ratio);
  }
  if (ciphertextOffset !== input.ciphertext.byteLength) throw invalidEnvelope();
  return plaintext;
}

export async function encryptXmtpAttachment(input: {
  fileName: string;
  mimeType?: string;
  bytes: ArrayBuffer | Uint8Array;
} & ProgressOptions): Promise<XmtpEncryptedAttachment> {
  reportProgress(input.onProgress, input.signal, 0);
  const subtle = requireSubtleCrypto();
  const content = normalizeBytes(input.bytes);
  if (!isSafeNonNegativeInt(content.byteLength)) throw tooLarge();
  if (content.byteLength > MAX_ENCRYPTED_ATTACHMENT_BYTES) throw tooLarge();
  if (typeof input.fileName !== "string") throw invalidInput("附件文件名格式不对，无法处理。");
  const mimeType = input.mimeType ?? "";
  if (typeof mimeType !== "string") throw invalidInput("附件类型格式不对，无法处理。");

  const fileNameBytes = encodeStringLossless(input.fileName);
  const mimeTypeBytes = encodeStringLossless(mimeType);
  const payloadLength = PAYLOAD_HEADER_BYTES + fileNameBytes.byteLength + mimeTypeBytes.byteLength + content.byteLength;
  const layout = selectCiphertextBucket(payloadLength);
  const payload = new Uint8Array(layout.plaintextLength);
  writePayloadHeader(payload, fileNameBytes.byteLength, mimeTypeBytes.byteLength, content.byteLength);
  payload.set(fileNameBytes, PAYLOAD_HEADER_BYTES);
  payload.set(mimeTypeBytes, PAYLOAD_HEADER_BYTES + fileNameBytes.byteLength);
  reportProgress(input.onProgress, input.signal, 0.05);
  copyIntoChunked({
    target: payload,
    source: content,
    targetOffset: PAYLOAD_HEADER_BYTES + fileNameBytes.byteLength + mimeTypeBytes.byteLength,
    onProgress: input.onProgress,
    signal: input.signal,
    progressStart: 0.05,
    progressEnd: 0.45,
  });

  const keyBytes = crypto.getRandomValues(new Uint8Array(ATTACHMENT_KEY_BYTES));
  const iv = crypto.getRandomValues(new Uint8Array(AES_GCM_IV_BYTES));
  let key: CryptoKey;
  try {
    key = await subtle.importKey("raw", keyBytes as unknown as BufferSource, { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
  } catch {
    throw new XmtpAttachmentError("encryption_failed", "附件加密失败。请再试一次。");
  }
  throwIfAborted(input.signal);
  const ciphertext = await encryptPayloadChunks({
    subtle,
    key,
    baseIv: iv,
    payload,
    bucket: layout.bucket,
    chunkCount: layout.chunkCount,
    onProgress: input.onProgress,
    signal: input.signal,
  });
  const digest = await sha256Hex(subtle, ciphertext);
  throwIfAborted(input.signal);
  const encodedKey = parseXmtpAttachmentKey(bytesToBase64Url(keyBytes));
  reportProgress(input.onProgress, input.signal, 1);
  return {
    envelope: {
      version: 1,
      ciphertextSizeBucket: layout.bucket,
      ciphertextSha256: digest,
      encryptedMetadata: {
        iv: bytesToBase64Url(iv),
        ciphertext: bytesToBase64Url(ciphertext),
      },
    },
    key: encodedKey,
  };
}

function decodeProtectedPayload(input: {
  plaintext: Uint8Array;
  onProgress?: XmtpAttachmentProgress;
  signal?: AbortSignal;
}): XmtpAttachmentPlaintext {
  const { plaintext } = input;
  const damaged = () => new XmtpAttachmentError("decryption_failed", "附件内容损坏，无法还原。");
  if (plaintext.byteLength < PAYLOAD_HEADER_BYTES) throw damaged();
  for (let index = 0; index < PAYLOAD_MAGIC.length; index += 1) {
    if (plaintext[index] !== PAYLOAD_MAGIC[index]) throw damaged();
  }
  const view = new DataView(plaintext.buffer, plaintext.byteOffset, PAYLOAD_HEADER_BYTES);
  const fileNameLength = readPayloadLength(view, 4);
  const mimeTypeLength = readPayloadLength(view, 8);
  const contentLength = readPayloadLength(view, 12);
  const fileNameStart = PAYLOAD_HEADER_BYTES;
  const mimeTypeStart = fileNameStart + fileNameLength;
  const contentStart = mimeTypeStart + mimeTypeLength;
  const contentEnd = contentStart + contentLength;
  if (mimeTypeStart < fileNameStart || contentStart < mimeTypeStart || contentEnd < contentStart || contentEnd > plaintext.byteLength) {
    throw damaged();
  }
  const fileName = decodeStringLossless(plaintext.subarray(fileNameStart, mimeTypeStart));
  const mimeType = decodeStringLossless(plaintext.subarray(mimeTypeStart, contentStart));
  const bytes = new Uint8Array(contentLength);
  copyIntoChunked({
    target: bytes,
    source: plaintext.subarray(contentStart, contentEnd),
    targetOffset: 0,
    onProgress: input.onProgress,
    signal: input.signal,
    progressStart: 0.75,
    progressEnd: 1,
  });
  return { fileName, mimeType, bytes };
}

export async function decryptXmtpAttachment(input: {
  envelope: unknown;
  key: unknown;
} & ProgressOptions): Promise<XmtpAttachmentPlaintext> {
  reportProgress(input.onProgress, input.signal, 0);
  const subtle = requireSubtleCrypto();
  const envelope = parseXmtpAttachmentEnvelope(input.envelope);
  const encodedKey = parseXmtpAttachmentKey(input.key);
  const iv = base64UrlToBytes(envelope.encryptedMetadata.iv);
  const ciphertext = base64UrlToBytes(envelope.encryptedMetadata.ciphertext);
  if (!iv || !ciphertext) throw invalidEnvelope();
  const actualDigest = await sha256Hex(subtle, ciphertext);
  reportProgress(input.onProgress, input.signal, 0.25);
  if (actualDigest !== envelope.ciphertextSha256) {
    throw new XmtpAttachmentError("integrity_mismatch", "附件在传输中被改动过，已经停止打开。");
  }
  const keyBytes = base64UrlToBytes(encodedKey);
  if (!keyBytes) throw new XmtpAttachmentError("invalid_key", "附件密钥格式不对，无法解密。");
  let key: CryptoKey;
  try {
    key = await subtle.importKey("raw", keyBytes as unknown as BufferSource, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  } catch {
    throw new XmtpAttachmentError("invalid_key", "附件密钥格式不对，无法解密。");
  }
  throwIfAborted(input.signal);
  const plaintext = await decryptPayloadChunks({
    subtle,
    key,
    baseIv: iv,
    ciphertext,
    bucket: envelope.ciphertextSizeBucket,
    onProgress: input.onProgress,
    signal: input.signal,
  });
  const result = decodeProtectedPayload({ plaintext, onProgress: input.onProgress, signal: input.signal });
  reportProgress(input.onProgress, input.signal, 1);
  return result;
}
