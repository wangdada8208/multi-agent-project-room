import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";
function validInlineAttachment(key: string, ciphertext: string) {
  return {
    id: "attachment-test",
    fileName: "receipt.pdf",
    mimeType: "application/pdf",
    byteSize: 128,
    envelope: {
      version: 1,
      ciphertextSizeBucket: 4 * 1024,
      ciphertextSha256: createHash("sha256").update(Buffer.from(ciphertext, "base64url")).digest("hex"),
      encryptedMetadata: {
        iv: Buffer.alloc(12, 3).toString("base64url"),
        ciphertext,
      },
    },
    key,
  };
}

import { roomTextForProcessing } from "./roomText.ts";

test("encrypted attachment control frames expose only human text to room processing", () => {
  const key = Buffer.alloc(32, 7).toString("base64url");
  const ciphertext = Buffer.alloc(4 * 1024, 9).toString("base64url");
  const frame = `MAPRA1|${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment",
    text: "请总结这份附件",
    attachment: validInlineAttachment(key, ciphertext),
  })}`;
  const extracted = roomTextForProcessing(frame);
  assert.equal(extracted.text, "请总结这份附件");
  assert.equal(extracted.hasAttachment, true);
  assert.equal(JSON.stringify(extracted).includes(key), false);
  assert.equal(JSON.stringify(extracted).includes(ciphertext), false);
});

test("malformed or textless attachment control frames never enter the plaintext path", () => {
  const secret = "attachment-secret-sentinel";
  for (const frame of [
    `MAPRA1|{"v":1,"kind":"encrypted-attachment","attachment":{"key":"${secret}"}}`,
    `MAPRA1|not-json-${secret}`,
  ]) {
    const extracted = roomTextForProcessing(frame);
    assert.equal(extracted.text, "");
    assert.equal(extracted.hasAttachment, true);
    assert.equal(JSON.stringify(extracted).includes(secret), false);
  }
});
test("10 MiB chunked attachment ciphertext frames are dropped before room processing", () => {
  const ciphertext = `chunk-ciphertext-${"x".repeat(160 * 1024)}`;
  const frame = `MAPRA1C|${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment-chunk",
    attachmentId: "att-1",
    index: 0,
    ciphertext,
  })}`;
  const extracted = roomTextForProcessing(frame);
  assert.equal(extracted.text, "");
  assert.equal(extracted.hasAttachment, true);
  assert.equal(JSON.stringify(extracted).includes("chunk-ciphertext"), false);
});


test("ordinary room text is passed through unchanged", () => {
  const extracted = roomTextForProcessing("@Codex 请看这个");
  assert.deepEqual(extracted, { text: "@Codex 请看这个", hasAttachment: false });
});
