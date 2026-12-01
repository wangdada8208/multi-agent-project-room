import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  ATTACHMENT_CIPHERTEXT_SIZE_BUCKETS,
  MAX_ENCRYPTED_ATTACHMENT_BYTES,
  XmtpAttachmentError,
  decryptXmtpAttachment,
  encryptXmtpAttachment,
  parseXmtpAttachmentEnvelope,
  parseXmtpAttachmentKey,
  serializeXmtpAttachmentEnvelope,
} from "./xmtpAttachments";
import {
  PROPERTY_RUNS,
  propertySeed,
  unicodeText,
} from "../__properties__/propertyTestUtils";

function bytesToBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
  }
  return btoa(binary).replace(/\+/gu, "-").replace(/\//gu, "_").replace(/=+$/u, "");
}

function base64UrlToBytes(value: string): Uint8Array {
  const base64 = value.replace(/-/gu, "+").replace(/_/gu, "/");
  const padded = `${base64}${"=".repeat((4 - (base64.length % 4)) % 4)}`;
  const binary = atob(padded);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return bytes;
}

function containsSubarray(haystack: Uint8Array, needle: Uint8Array): boolean {
  if (needle.length === 0) return true;
  outer: for (let start = 0; start + needle.length <= haystack.length; start += 1) {
    for (let index = 0; index < needle.length; index += 1) {
      if (haystack[start + index] !== needle[index]) continue outer;
    }
    return true;
  }
  return false;
}

async function capturedError(promise: Promise<unknown>): Promise<unknown> {
  try {
    await promise;
    return null;
  } catch (error) {
    return error;
  }
}

const fileNameArb = unicodeText(0, 32);
const mimeTypeArb = unicodeText(0, 40);
const smallBytesArb = fc.uint8Array({ minLength: 0, maxLength: 2048 });

describe("xmtp attachment encryption", () => {
  it("round-trips a file and keeps the key outside the envelope", async () => {
    const content = new TextEncoder().encode("这是一段不能出现在信封里的正文。".repeat(80));
    const encrypted = await encryptXmtpAttachment({
      fileName: "secret-合同-终稿.pdf",
      mimeType: "application/pdf",
      bytes: content,
    });
    const serialized = serializeXmtpAttachmentEnvelope(encrypted.envelope);
    const ciphertext = base64UrlToBytes(encrypted.envelope.encryptedMetadata.ciphertext);

    expect(serialized).not.toContain("secret-合同-终稿.pdf");
    expect(serialized).not.toContain(encrypted.key);
    expect(containsSubarray(ciphertext, new TextEncoder().encode("secret-合同-终稿.pdf"))).toBe(false);
    expect(containsSubarray(ciphertext, content)).toBe(false);

    const decrypted = await decryptXmtpAttachment({
      envelope: parseXmtpAttachmentEnvelope(serialized),
      key: encrypted.key,
    });
    expect(decrypted.fileName).toBe("secret-合同-终稿.pdf");
    expect(decrypted.mimeType).toBe("application/pdf");
    expect(decrypted.bytes).toEqual(content);
  });

  it("uses a fresh key and IV for identical files", async () => {
    const input = { fileName: "same.txt", mimeType: "text/plain", bytes: new Uint8Array([1, 2, 3]) };
    const first = await encryptXmtpAttachment(input);
    const second = await encryptXmtpAttachment(input);
    expect(first.key).not.toBe(second.key);
    expect(first.envelope.encryptedMetadata.iv).not.toBe(second.envelope.encryptedMetadata.iv);
    expect(first.envelope.encryptedMetadata.ciphertext).not.toBe(second.envelope.encryptedMetadata.ciphertext);
  });

  it("reports monotonic progress from zero to one", async () => {
    const ratios: number[] = [];
    await encryptXmtpAttachment({
      fileName: "progress.bin",
      mimeType: "application/octet-stream",
      bytes: fc.sample(fc.uint8Array({ minLength: 2048, maxLength: 2048 }), 1)[0],
      onProgress: (ratio) => ratios.push(ratio),
    });
    expect(ratios[0]).toBe(0);
    expect(ratios[ratios.length - 1]).toBe(1);
    for (let index = 1; index < ratios.length; index += 1) {
      expect(ratios[index]).toBeGreaterThanOrEqual(ratios[index - 1]);
      expect(ratios[index]).toBeLessThanOrEqual(1);
    }
  });

  it("rejects input larger than ten mebibytes before doing encryption work", async () => {
    const error = await capturedError(encryptXmtpAttachment({
      fileName: "too-large.bin",
      mimeType: "application/octet-stream",
      bytes: new Uint8Array(MAX_ENCRYPTED_ATTACHMENT_BYTES + 1),
    }));
    expect(error).toBeInstanceOf(XmtpAttachmentError);
    expect((error as XmtpAttachmentError).code).toBe("too_large");
  });

  it("decryption rejects a wrong key", async () => {
    const encrypted = await encryptXmtpAttachment({
      fileName: "key.txt",
      mimeType: "text/plain",
      bytes: new Uint8Array([9, 8, 7]),
    });
    const wrongKey = parseXmtpAttachmentKey(bytesToBase64Url(crypto.getRandomValues(new Uint8Array(32))));
    const error = await capturedError(decryptXmtpAttachment({ envelope: encrypted.envelope, key: wrongKey }));
    expect(error).toBeInstanceOf(XmtpAttachmentError);
    expect((error as XmtpAttachmentError).code).toBe("decryption_failed");
  });

  it("rejects malformed and unsupported envelopes at the boundary", () => {
    expect(() => parseXmtpAttachmentEnvelope("not json")).toThrow(XmtpAttachmentError);
    expect(() => parseXmtpAttachmentEnvelope({ version: 2 })).toThrow(XmtpAttachmentError);
    expect(() => parseXmtpAttachmentKey("not-a-key")).toThrow(XmtpAttachmentError);
  });

  it("pads ciphertext into size buckets so close file sizes have the same outer length", async () => {
    const first = await encryptXmtpAttachment({
      fileName: "a.txt",
      mimeType: "text/plain",
      bytes: new Uint8Array(100),
    });
    const second = await encryptXmtpAttachment({
      fileName: "b.txt",
      mimeType: "text/plain",
      bytes: new Uint8Array(200),
    });
    expect(first.envelope.ciphertextSizeBucket).toBe(second.envelope.ciphertextSizeBucket);
    expect(first.envelope.encryptedMetadata.ciphertext.length).toBe(second.envelope.encryptedMetadata.ciphertext.length);
    expect(ATTACHMENT_CIPHERTEXT_SIZE_BUCKETS).toContain(first.envelope.ciphertextSizeBucket);
  });

  it("round-trips a payload spanning multiple encrypted chunks", async () => {
    const bytes = new Uint8Array(70_000);
    for (let index = 0; index < bytes.length; index += 1) bytes[index] = index % 251;
    const encrypted = await encryptXmtpAttachment({
      fileName: "multi-chunk.bin",
      mimeType: "application/octet-stream",
      bytes,
    });
    const decrypted = await decryptXmtpAttachment({ envelope: encrypted.envelope, key: encrypted.key });
    expect(decrypted.bytes).toEqual(bytes);
    expect(encrypted.envelope.ciphertextSizeBucket).toBeGreaterThan(64 * 1024);
  });

  it("rejects reordered ciphertext chunks even when the outer digest is recomputed", async () => {
    const encrypted = await encryptXmtpAttachment({
      fileName: "ordered.bin",
      mimeType: "application/octet-stream",
      bytes: new Uint8Array(70_000),
    });
    const envelope = parseXmtpAttachmentEnvelope(serializeXmtpAttachmentEnvelope(encrypted.envelope));
    const ciphertext = base64UrlToBytes(envelope.encryptedMetadata.ciphertext);
    const firstChunkLength = 64 * 1024 + 16;
    const first = ciphertext.slice(0, firstChunkLength);
    const second = ciphertext.slice(firstChunkLength, firstChunkLength * 2);
    const rest = ciphertext.slice(firstChunkLength * 2);
    const reordered = new Uint8Array(ciphertext.length);
    reordered.set(second, 0);
    reordered.set(first, second.length);
    reordered.set(rest, second.length + first.length);
    const digest = await crypto.subtle.digest("SHA-256", reordered);
    const digestHex = [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
    const tampered = {
      ...envelope,
      ciphertextSha256: digestHex,
      encryptedMetadata: {
        ...envelope.encryptedMetadata,
        ciphertext: bytesToBase64Url(reordered),
      },
    };
    const error = await capturedError(decryptXmtpAttachment({ envelope: tampered, key: encrypted.key }));
    expect(error).toBeInstanceOf(XmtpAttachmentError);
    expect((error as XmtpAttachmentError).code).toBe("decryption_failed");
  });

  it("rejects a modified IV even when the ciphertext digest still matches", async () => {
    const encrypted = await encryptXmtpAttachment({
      fileName: "iv.bin",
      mimeType: "application/octet-stream",
      bytes: new Uint8Array([1, 2, 3]),
    });
    const envelope = parseXmtpAttachmentEnvelope(serializeXmtpAttachmentEnvelope(encrypted.envelope));
    const iv = base64UrlToBytes(envelope.encryptedMetadata.iv);
    iv[0] ^= 1;
    const tampered = {
      ...envelope,
      encryptedMetadata: {
        ...envelope.encryptedMetadata,
        iv: bytesToBase64Url(iv),
      },
    };
    const error = await capturedError(decryptXmtpAttachment({ envelope: tampered, key: encrypted.key }));
    expect(error).toBeInstanceOf(XmtpAttachmentError);
    expect((error as XmtpAttachmentError).code).toBe("decryption_failed");
  });

  it("cancels decryption cleanly when the signal aborts during unpacking", async () => {
    const encrypted = await encryptXmtpAttachment({
      fileName: "cancel.bin",
      mimeType: "application/octet-stream",
      bytes: new Uint8Array(4096),
    });
    const controller = new AbortController();
    let seenPositiveProgress = false;
    const error = await capturedError(decryptXmtpAttachment({
      envelope: encrypted.envelope,
      key: encrypted.key,
      signal: controller.signal,
      onProgress: (ratio) => {
        if (ratio > 0.7 && !seenPositiveProgress) {
          seenPositiveProgress = true;
          controller.abort();
        }
      },
    }));
    expect(error).toBeInstanceOf(XmtpAttachmentError);
    expect((error as XmtpAttachmentError).code).toBe("aborted");
  });
});

describe("xmtp attachment encryption properties", () => {
  it("round-trips arbitrary byte streams, names, and content types", async () => {
    await fc.assert(
      fc.asyncProperty(fileNameArb, mimeTypeArb, smallBytesArb, async (fileName, mimeType, bytes) => {
        const encrypted = await encryptXmtpAttachment({ fileName, mimeType, bytes });
        const decrypted = await decryptXmtpAttachment({
          envelope: parseXmtpAttachmentEnvelope(serializeXmtpAttachmentEnvelope(encrypted.envelope)),
          key: encrypted.key,
        });
        expect(decrypted.fileName).toBe(fileName);
        expect(decrypted.mimeType).toBe(mimeType);
        expect(decrypted.bytes).toEqual(bytes);
      }),
      { seed: propertySeed(150), numRuns: PROPERTY_RUNS },
    );
  });

  it("rejects every one-bit ciphertext tamper", async () => {
    await fc.assert(
      fc.asyncProperty(
        smallBytesArb,
        fc.integer({ min: 0, max: 4095 }),
        fc.integer({ min: 0, max: 7 }),
        async (bytes, bytePosition, bitPosition) => {
          const encrypted = await encryptXmtpAttachment({ fileName: "tamper.bin", mimeType: "application/octet-stream", bytes });
          const envelope = parseXmtpAttachmentEnvelope(serializeXmtpAttachmentEnvelope(encrypted.envelope));
          const ciphertext = base64UrlToBytes(envelope.encryptedMetadata.ciphertext);
          const byteIndex = bytePosition % ciphertext.length;
          ciphertext[byteIndex] ^= 1 << bitPosition;
          const tampered = {
            ...envelope,
            encryptedMetadata: {
              ...envelope.encryptedMetadata,
              ciphertext: bytesToBase64Url(ciphertext),
            },
          };
          const error = await capturedError(decryptXmtpAttachment({ envelope: tampered, key: encrypted.key }));
          expect(error).toBeInstanceOf(XmtpAttachmentError);
          expect((error as XmtpAttachmentError).code).toBe("integrity_mismatch");
        },
      ),
      { seed: propertySeed(151), numRuns: PROPERTY_RUNS },
    );
  });

  it("never places arbitrary names or plaintext bytes in the ciphertext envelope", async () => {
    await fc.assert(
      fc.asyncProperty(fileNameArb, mimeTypeArb, smallBytesArb, async (fileName, mimeType, bytes) => {
        const encrypted = await encryptXmtpAttachment({ fileName, mimeType, bytes });
        const serialized = serializeXmtpAttachmentEnvelope(encrypted.envelope);
        const ciphertext = base64UrlToBytes(encrypted.envelope.encryptedMetadata.ciphertext);
        if (fileName.length >= 6) expect(serialized).not.toContain(fileName);
        if (bytes.length >= 6) {
          expect(containsSubarray(ciphertext, bytes)).toBe(false);
        }
        expect(serialized).not.toContain(encrypted.key);
      }),
      { seed: propertySeed(152), numRuns: PROPERTY_RUNS },
    );
  });

  it("stops encryption at a chunk boundary after an abort signal", async () => {
    await fc.assert(
      fc.asyncProperty(fc.uint8Array({ minLength: 256, maxLength: 2048 }), async (bytes) => {
        const controller = new AbortController();
        const error = await capturedError(encryptXmtpAttachment({
          fileName: "abort.bin",
          mimeType: "application/octet-stream",
          bytes,
          signal: controller.signal,
          onProgress: (ratio) => {
            if (ratio > 0) controller.abort();
          },
        }));
        expect(error).toBeInstanceOf(XmtpAttachmentError);
        expect((error as XmtpAttachmentError).code).toBe("aborted");
      }),
      { seed: propertySeed(153), numRuns: PROPERTY_RUNS },
    );
  });
});
