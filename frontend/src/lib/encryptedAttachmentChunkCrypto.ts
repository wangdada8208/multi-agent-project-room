import {
  parseXmtpAttachmentEnvelope,
  parseXmtpAttachmentKey,
  type XmtpAttachmentEnvelope,
  type XmtpAttachmentKey,
  type XmtpAttachmentPlaintext,
  MAX_ENCRYPTED_ATTACHMENT_BYTES,
} from "./xmtpAttachments";
import {
  AES_GCM_IV_BYTES,
  AES_GCM_TAG_BYTES,
  ATTACHMENT_KEY_BYTES,
  CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES,
  CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES,
  MANIFEST_AAD,
  MANIFEST_MAGIC,
  MANIFEST_PLAINTEXT_BYTES,
  MAX_FILE_NAME_CHARS,
  MAX_MIME_TYPE_CHARS,
  ChunkedAttachmentError,
  base64UrlToBytes,
  bytesToBase64Url,
  chunkAdditionalData,
  chunkInitializationVector,
  encryptManifest,
  expectedChunkCount,
  expectedChunkPlaintextBytes,
  incomplete,
  integrityMismatch,
  invalidInput,
  normalizeBytes,
  reportProgress,
  requireSubtleCrypto,
  sha256Hex,
  throwIfAborted,
  validateManifestRecord,
  type ChunkedAttachmentEncryptionResult,
  type ChunkedAttachmentManifest,
  type ProgressOptions,
} from "./encryptedAttachmentChunkFormat";
import { getChunkedReceptionEntry } from "./encryptedAttachmentChunkTransfers";
import {
  constantTimeEqualStrings,
  isSafeStorageToken,
  isValidIvLength,
} from "../domain/e2eeStorageAndTriageInvariants";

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
  if (!isSafeStorageToken(input.attachmentId, 96)) throw invalidInput("附件编号格式不对，无法处理。");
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
  let exportedKey: XmtpAttachmentKey;
  try {
    try {
      key = await subtle.importKey("raw", keyBytes as unknown as BufferSource, { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
    } catch {
      throw new ChunkedAttachmentError("decryption_failed", "附件加密失败。请再试一次。");
    }
    exportedKey = parseXmtpAttachmentKey(bytesToBase64Url(keyBytes));
  } finally {
    keyBytes.fill(0);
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
    key: exportedKey,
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
  if (!isValidIvLength(iv, AES_GCM_IV_BYTES) || keyBytes.byteLength !== ATTACHMENT_KEY_BYTES || ciphertext.byteLength !== CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES) {
    keyBytes.fill(0);
    return null;
  }
  if (await sha256Hex(subtle, ciphertext) !== envelope.ciphertextSha256.toLowerCase()) return null;
  let key: CryptoKey;
  try {
    key = await subtle.importKey("raw", keyBytes as unknown as BufferSource, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  } catch {
    return null;
  } finally {
    keyBytes.fill(0);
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
  const entry = getChunkedReceptionEntry(manifest.attachmentId);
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
  if (!isValidIvLength(baseIv, AES_GCM_IV_BYTES) || keyBytes.byteLength !== ATTACHMENT_KEY_BYTES || digestBytes.byteLength !== manifest.chunkCount * 32) {
    keyBytes.fill(0);
    throw new ChunkedAttachmentError("invalid_manifest", "附件信息不完整，无法读取。");
  }
  let key: CryptoKey;
  try {
    key = await subtle.importKey("raw", keyBytes as unknown as BufferSource, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  } catch {
    throw new ChunkedAttachmentError("decryption_failed", "附件密钥不对，或附件内容已经损坏。");
  } finally {
    keyBytes.fill(0);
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
  if (!constantTimeEqualStrings(actualPlaintextDigest, manifest.plaintextSha256)) throw integrityMismatch();
  reportProgress(input.onProgress, input.signal, 1);
  return { fileName: manifest.fileName, mimeType: manifest.mimeType, bytes: plaintext };
}
