import { describe, expect, it } from "vitest";
import * as fc from "fast-check";
import {
  MAX_INLINE_ATTACHMENT_MESSAGE_BYTES,
  XmtpAttachmentMessageError,
  clearEncryptedAttachmentMessages,
  encryptedAttachmentForMessage,
  parseEncryptedAttachmentMessage,
  prepareIncomingXmtpMessage,
  serializeEncryptedAttachmentMessage,
  type XmtpAttachmentTransfer,
} from "./attachmentMessages";
import { PROPERTY_RUNS, printableUnicodeText, propertySeed } from "../../__properties__/propertyTestUtils";

function base64UrlLength(byteLength: number): number {
  const remainder = byteLength % 3;
  return Math.floor(byteLength / 3) * 4 + (remainder === 0 ? 0 : remainder + 1);
}

function transfer(overrides: Partial<XmtpAttachmentTransfer> = {}): XmtpAttachmentTransfer {
  return {
    id: "attachment-1",
    fileName: "修复.patch",
    mimeType: "text/plain",
    byteSize: 42,
    createdAt: "2026-12-01T00:00:00.000Z",
    envelope: {
      version: 1,
      ciphertextSizeBucket: 4096,
      ciphertextSha256: "0".repeat(64),
      encryptedMetadata: {
        iv: "A".repeat(16),
        ciphertext: "A".repeat(base64UrlLength(4096)),
      },
    },
    key: "A".repeat(43) as XmtpAttachmentTransfer["key"],
    ...overrides,
  };
}

describe("encrypted attachment message envelope", () => {
  it("round-trips text and attachment details without losing unicode", () => {
    fc.assert(
      fc.property(printableUnicodeText(0, 120), (text) => {
        const original = transfer();
        const encoded = serializeEncryptedAttachmentMessage({ text, attachment: original });
        const parsed = parseEncryptedAttachmentMessage(encoded);
        expect(parsed.kind).toBe("attachment");
        if (parsed.kind !== "attachment") return;
        expect(parsed.message.text).toBe(text);
        expect(parsed.message.attachment).toEqual(original);
      }),
      { numRuns: PROPERTY_RUNS, seed: propertySeed(41) },
    );
  });

  it("stops oversized outgoing messages with plain language before sending", () => {
    expect(() => serializeEncryptedAttachmentMessage({
      text: "很".repeat(MAX_INLINE_ATTACHMENT_MESSAGE_BYTES),
      attachment: transfer(),
    })).toThrowError(XmtpAttachmentMessageError);
    try {
      serializeEncryptedAttachmentMessage({ text: "很".repeat(MAX_INLINE_ATTACHMENT_MESSAGE_BYTES), attachment: transfer() });
    } catch (error) {
      expect(error).toBeInstanceOf(XmtpAttachmentMessageError);
      expect((error as XmtpAttachmentMessageError).code).toBe("transport_too_large");
      expect((error as Error).message).toContain("不能保证送达");
      expect((error as Error).message).not.toMatch(/XMTP|AES-GCM|SHA-256|payload|blob|chunk/iu);
    }
  });

  it.each([
    ["broken json", "MAPRA1|{"],
    ["wrong version", `MAPRA1|${JSON.stringify({ v: 2, kind: "encrypted-attachment", text: "", attachment: transfer() })}`],
    ["bad key", `MAPRA1|${JSON.stringify({ v: 1, kind: "encrypted-attachment", text: "", attachment: { ...transfer(), key: "bad" } })}`],
    ["bad envelope", `MAPRA1|${JSON.stringify({ v: 1, kind: "encrypted-attachment", text: "", attachment: { ...transfer(), envelope: { version: 1 } } })}`],
  ])("treats malformed input as unavailable instead of throwing: %s", (_label, content) => {
    expect(parseEncryptedAttachmentMessage(content)).toEqual({ kind: "invalid" });
  });

  it("keeps ciphertext and keys out of visible text and clears them with the room", () => {
    const original = transfer();
    const encoded = serializeEncryptedAttachmentMessage({ text: "请看一下这个改动", attachment: original });
    const visible = prepareIncomingXmtpMessage("message-1", encoded);
    expect(visible).toBe("请看一下这个改动");
    expect(visible).not.toContain(original.key);
    expect(visible).not.toContain(original.envelope.encryptedMetadata.ciphertext.slice(0, 32));
    expect(encryptedAttachmentForMessage("message-1")).toEqual(original);
    clearEncryptedAttachmentMessages();
    expect(encryptedAttachmentForMessage("message-1")).toBeNull();
  });

  it("shows one plain fallback for malformed incoming attachments", () => {
    expect(prepareIncomingXmtpMessage("message-2", "MAPRA1|{")).toBe("【无法打开的附件】");
    expect(encryptedAttachmentForMessage("message-2")).toBeNull();
  });
});
