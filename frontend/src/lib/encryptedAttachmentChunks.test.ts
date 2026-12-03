import * as fc from "fast-check";
import { describe, expect, it, beforeEach } from "vitest";
import {
  CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES,
  CHUNKED_ATTACHMENT_FRAME_PREFIX,
  ChunkedAttachmentError,
  cancelOutboundChunkedAttachmentSend,
  clearChunkedAttachmentTransferState,
  decryptStoredChunkedXmtpAttachment,
  encryptChunkedXmtpAttachment,
  getChunkedAttachmentReception,
  getChunkedAttachmentSendProgress,
  hasOutboundChunkedAttachment,
  ingestChunkedAttachmentFrames,
  readChunkedAttachmentManifest,
  registerOutboundChunkedAttachment,
  sendOutboundChunkedAttachment,
  serializeChunkedAttachmentFrame,
  shouldUseChunkedAttachment,
  type ChunkedAttachmentEncryptionResult,
  type ChunkedAttachmentSendPart,
} from "./encryptedAttachmentChunks";
import { MAX_INLINE_ATTACHMENT_SOURCE_BYTES } from "./xmtp/attachmentMessages";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "../__properties__/propertyTestUtils";

function deterministicBytes(byteSize: number, seed = 7): Uint8Array {
  const bytes = new Uint8Array(byteSize);
  let state = seed >>> 0;
  for (let index = 0; index < byteSize; index += 1) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    bytes[index] = state >>> 24;
  }
  return bytes;
}

async function sha256Hex(bytes: Uint8Array): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", bytes as unknown as BufferSource);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function prepare(byteSize: number, fileName = "大文件.bin"): Promise<{
  bytes: Uint8Array;
  encrypted: ChunkedAttachmentEncryptionResult;
}> {
  const bytes = deterministicBytes(byteSize);
  const encrypted = await encryptChunkedXmtpAttachment({
    attachmentId: `attachment-${byteSize}`,
    fileName,
    mimeType: "application/octet-stream",
    bytes,
  });
  return { bytes, encrypted };
}

function framesFor(encrypted: ChunkedAttachmentEncryptionResult): string[] {
  return encrypted.chunks.map((ciphertext, index) => serializeChunkedAttachmentFrame({
    attachmentId: encrypted.manifest.attachmentId,
    index,
    ciphertext,
  }));
}

function ingestFrames(frames: readonly string[]) {
  return ingestChunkedAttachmentFrames(frames.map((content, index) => ({ id: `frame-${index}`, content })));
}

async function capturedError(promise: Promise<unknown>): Promise<unknown> {
  try {
    await promise;
    return null;
  } catch (error) {
    return error;
  }
}

beforeEach(() => {
  clearChunkedAttachmentTransferState();
});

describe("chunked encrypted attachment protocol", () => {
  it("keeps the single-package boundary exactly at 240 KiB", () => {
    expect(shouldUseChunkedAttachment(MAX_INLINE_ATTACHMENT_SOURCE_BYTES - 1)).toBe(false);
    expect(shouldUseChunkedAttachment(MAX_INLINE_ATTACHMENT_SOURCE_BYTES)).toBe(false);
    expect(shouldUseChunkedAttachment(MAX_INLINE_ATTACHMENT_SOURCE_BYTES + 1)).toBe(true);
  });

  it("creates an encrypted manifest and wire frames whose ciphertext stays below the transport budget", async () => {
    const { bytes, encrypted } = await prepare(MAX_INLINE_ATTACHMENT_SOURCE_BYTES + 1, "合同终稿.pdf");
    expect(encrypted.manifest.byteSize).toBe(bytes.byteLength);
    expect(encrypted.manifest.chunkCount).toBe(2);
    expect(encrypted.manifest.chunkPlaintextBytes).toBe(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);
    expect(encrypted.manifest.plaintextSha256).toBe(await sha256Hex(bytes));

    const serializedEnvelope = JSON.stringify(encrypted.envelope);
    expect(serializedEnvelope).not.toContain("合同终稿.pdf");
    expect(serializedEnvelope).not.toContain(encrypted.key);
    expect(encrypted.envelope.ciphertextSizeBucket).toBe(16 * 1024);

    for (const frame of framesFor(encrypted)) {
      expect(frame.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX)).toBe(true);
      expect(new TextEncoder().encode(frame).byteLength).toBeLessThan(230 * 1024);
      expect(frame).not.toContain("合同终稿.pdf");
      expect(frame).not.toContain(encrypted.key);
    }
  });

  it("round-trips a 1.5 MiB random binary file after out-of-order and duplicate delivery", async () => {
    const byteSize = Math.floor(1.5 * 1024 * 1024);
    const { bytes, encrypted } = await prepare(byteSize);
    const frames = framesFor(encrypted);
    const reordered = [frames[2], frames[0], frames[1], frames[2], frames[0], ...frames.slice(3)];
    const split = ingestFrames(reordered);
    expect(split.visibleMessages).toEqual([]);
    expect(split.ingestedCount).toBe(frames.length);
    const reception = getChunkedAttachmentReception(encrypted.manifest.attachmentId);
    expect(reception).toMatchObject({ receivedCount: frames.length, conflicted: false, seen: true });

    const manifest = await readChunkedAttachmentManifest({ envelope: encrypted.envelope, key: encrypted.key });
    expect(manifest).toEqual(encrypted.manifest);
    const plaintext = await decryptStoredChunkedXmtpAttachment({ manifest: encrypted.manifest, key: encrypted.key });
    expect(plaintext.fileName).toBe("大文件.bin");
    expect(plaintext.mimeType).toBe("application/octet-stream");
    expect(plaintext.bytes).toEqual(bytes);
  });

  it("rejects any one-bit ciphertext tamper instead of rendering or saving", async () => {
    const { encrypted } = await prepare(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 17);
    const frames = framesFor(encrypted);
    const tamperedChunk = new Uint8Array(encrypted.chunks[0]);
    tamperedChunk[Math.floor(tamperedChunk.length / 2)] ^= 1;
    const tamperedFrame = serializeChunkedAttachmentFrame({
      attachmentId: encrypted.manifest.attachmentId,
      index: 0,
      ciphertext: tamperedChunk,
    });
    ingestFrames([tamperedFrame, ...frames.slice(1)]);
    const error = await capturedError(decryptStoredChunkedXmtpAttachment({ manifest: encrypted.manifest, key: encrypted.key }));
    expect(error).toBeInstanceOf(ChunkedAttachmentError);
    expect((error as ChunkedAttachmentError).code).toBe("integrity_mismatch");
    expect((error as Error).message).toBe("文件传输不完整，请让对方重发。");
  });

  it("degrades safely when one chunk is missing", async () => {
    const { encrypted } = await prepare(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 17);
    const frames = framesFor(encrypted);
    ingestFrames(frames.slice(1));
    expect(getChunkedAttachmentReception(encrypted.manifest.attachmentId).receivedCount).toBe(frames.length - 1);
    const error = await capturedError(decryptStoredChunkedXmtpAttachment({ manifest: encrypted.manifest, key: encrypted.key }));
    expect(error).toBeInstanceOf(ChunkedAttachmentError);
    expect((error as ChunkedAttachmentError).code).toBe("incomplete");
    expect((error as Error).message).toBe("文件传输不完整，请让对方重发。");
  });

  it("treats an exact duplicate as idempotent and a conflicting duplicate as damage", async () => {
    const { encrypted } = await prepare(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 1);
    const frames = framesFor(encrypted);
    ingestFrames([frames[0], frames[0], frames[1]]);
    expect(getChunkedAttachmentReception(encrypted.manifest.attachmentId)).toMatchObject({ receivedCount: 2, conflicted: false });

    clearChunkedAttachmentTransferState();
    const conflicting = new Uint8Array(encrypted.chunks[0]);
    conflicting[3] ^= 2;
    ingestFrames([
      frames[0],
      serializeChunkedAttachmentFrame({ attachmentId: encrypted.manifest.attachmentId, index: 0, ciphertext: conflicting }),
      frames[1],
    ]);
    expect(getChunkedAttachmentReception(encrypted.manifest.attachmentId).conflicted).toBe(true);
    const error = await capturedError(decryptStoredChunkedXmtpAttachment({ manifest: encrypted.manifest, key: encrypted.key }));
    expect((error as ChunkedAttachmentError).code).toBe("integrity_mismatch");
  });

  it("uses exactly 64 chunks at 10 MiB and rejects one byte above the limit", async () => {
    const tenMiB = 10 * 1024 * 1024;
    const { encrypted } = await prepare(tenMiB);
    expect(encrypted.manifest.chunkCount).toBe(64);
    expect(encrypted.chunks).toHaveLength(64);

    const error = await capturedError(encryptChunkedXmtpAttachment({
      attachmentId: "too-large",
      fileName: "too-large.bin",
      mimeType: "application/octet-stream",
      bytes: new Uint8Array(tenMiB + 1),
    }));
    expect(error).toBeInstanceOf(ChunkedAttachmentError);
    expect((error as ChunkedAttachmentError).code).toBe("too_large");
  }, 20000);
});

describe("chunked attachment sending", () => {
  async function registered(byteSize = CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 5) {
    const { encrypted } = await prepare(byteSize);
    registerOutboundChunkedAttachment({
      attachmentId: encrypted.manifest.attachmentId,
      fileName: encrypted.manifest.fileName,
      byteSize: encrypted.manifest.byteSize,
      chunks: encrypted.chunks,
    });
    return encrypted;
  }

  it("sends the encrypted manifest first and then every encrypted chunk with live progress", async () => {
    const encrypted = await registered();
    const sent: { content: string; part: ChunkedAttachmentSendPart }[] = [];
    await sendOutboundChunkedAttachment({
      attachmentId: encrypted.manifest.attachmentId,
      manifestContent: "manifest-wire",
      send: async (content, part) => { sent.push({ content, part }); },
    });
    expect(sent).toHaveLength(encrypted.chunks.length + 1);
    expect(sent[0]).toEqual({ content: "manifest-wire", part: { kind: "manifest" } });
    expect(sent.slice(1).map((entry) => entry.part)).toEqual(encrypted.chunks.map((_chunk, index) => ({ kind: "chunk" as const, index })));
    expect(getChunkedAttachmentSendProgress(encrypted.manifest.attachmentId)).toMatchObject({
      status: "sent",
      sentChunks: encrypted.chunks.length,
      totalChunks: encrypted.chunks.length,
    });
    expect(hasOutboundChunkedAttachment(encrypted.manifest.attachmentId)).toBe(false);
  });

  it("keeps a failed send retryable and stops before the first wire write when the gate callback throws", async () => {
    const encrypted = await registered();
    const calls: string[] = [];
    const error = await capturedError(sendOutboundChunkedAttachment({
      attachmentId: encrypted.manifest.attachmentId,
      manifestContent: "manifest-wire",
      send: async (content) => {
        calls.push(content);
        throw new Error("gate closed");
      },
    }));
    expect(error).toBeInstanceOf(Error);
    expect(calls).toEqual(["manifest-wire"]);
    expect(hasOutboundChunkedAttachment(encrypted.manifest.attachmentId)).toBe(true);
    expect(getChunkedAttachmentSendProgress(encrypted.manifest.attachmentId)?.status).toBe("failed");
  });

  it("cancellation stops later chunks and keeps the prepared attachment for retry", async () => {
    const encrypted = await registered();
    const sent: string[] = [];
    let releaseFirstChunk: () => void = () => {};
    const firstChunkGate = new Promise<void>((resolve) => { releaseFirstChunk = resolve; });
    const sending = sendOutboundChunkedAttachment({
      attachmentId: encrypted.manifest.attachmentId,
      manifestContent: "manifest-wire",
      send: async (content, part) => {
        sent.push(part.kind);
        if (part.kind === "chunk" && part.index === 0) await firstChunkGate;
      },
    });
    await new Promise((resolve) => setTimeout(resolve, 0));
    cancelOutboundChunkedAttachmentSend(encrypted.manifest.attachmentId);
    expect(getChunkedAttachmentSendProgress(encrypted.manifest.attachmentId)?.status).toBe("cancelling");
    releaseFirstChunk();
    const error = await capturedError(sending);
    expect(error).toBeInstanceOf(ChunkedAttachmentError);
    expect((error as ChunkedAttachmentError).code).toBe("aborted");
    expect(sent).toEqual(["manifest", "chunk"]);
    expect(hasOutboundChunkedAttachment(encrypted.manifest.attachmentId)).toBe(true);
    expect(getChunkedAttachmentSendProgress(encrypted.manifest.attachmentId)?.status).toBe("cancelled");
  });
});

describe("chunked encrypted attachment properties", () => {
  it("round-trips arbitrary small binary files, names and types", async () => {
    await fc.assert(
      fc.asyncProperty(
        unicodeText(0, 32),
        unicodeText(0, 40),
        fc.uint8Array({ minLength: 0, maxLength: 1536 }),
        async (fileName, mimeType, bytes) => {
          clearChunkedAttachmentTransferState();
          const encrypted = await encryptChunkedXmtpAttachment({
            attachmentId: "property-small",
            fileName,
            mimeType,
            bytes,
          });
          ingestFrames(framesFor(encrypted));
          const plaintext = await decryptStoredChunkedXmtpAttachment({ manifest: encrypted.manifest, key: encrypted.key });
          expect(plaintext).toEqual({ fileName, mimeType, bytes });
        },
      ),
      { seed: propertySeed(580), numRuns: PROPERTY_RUNS },
    );
  });

  it("reassembles every random arrival order to the same bytes", async () => {
    const byteSize = CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES * 2 + 123;
    const { bytes, encrypted } = await prepare(byteSize);
    const frames = framesFor(encrypted);
    await fc.assert(
      fc.asyncProperty(fc.shuffledSubarray([0, 1, 2], { minLength: 3, maxLength: 3 }), async (order) => {
        clearChunkedAttachmentTransferState();
        ingestFrames(order.map((index) => frames[index]));
        const plaintext = await decryptStoredChunkedXmtpAttachment({ manifest: encrypted.manifest, key: encrypted.key });
        expect(plaintext.bytes).toEqual(bytes);
      }),
      { seed: propertySeed(581), numRuns: 30 },
    );
  });

  it("rejects one-bit tampering at arbitrary positions in arbitrary chunks", async () => {
    await fc.assert(
      fc.asyncProperty(
        fc.integer({ min: 0, max: 1 }),
        fc.integer({ min: 0, max: 2048 }),
        fc.integer({ min: 0, max: 7 }),
        async (chunkIndex, bytePosition, bitPosition) => {
          clearChunkedAttachmentTransferState();
          const { encrypted } = await prepare(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + 111);
          const frames = framesFor(encrypted);
          const changed = new Uint8Array(encrypted.chunks[chunkIndex]);
          changed[bytePosition % changed.length] ^= 1 << bitPosition;
          frames[chunkIndex] = serializeChunkedAttachmentFrame({
            attachmentId: encrypted.manifest.attachmentId,
            index: chunkIndex,
            ciphertext: changed,
          });
          ingestFrames(frames);
          const error = await capturedError(decryptStoredChunkedXmtpAttachment({ manifest: encrypted.manifest, key: encrypted.key }));
          expect(error).toBeInstanceOf(ChunkedAttachmentError);
          expect((error as ChunkedAttachmentError).code).toBe("integrity_mismatch");
        },
      ),
      { seed: propertySeed(582), numRuns: 30 },
    );
  });
});
