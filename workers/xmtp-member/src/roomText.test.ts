import assert from "node:assert/strict";
import test from "node:test";
import { roomTextForProcessing } from "./roomText.ts";

test("encrypted attachment control frames expose only human text to room processing", () => {
  const key = "attachment-key-sentinel";
  const ciphertext = "attachment-ciphertext-sentinel";
  const frame = `MAPRA1|${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment",
    text: "请总结这份附件",
    attachment: { encryptedMetadata: { ciphertext }, key },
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

test("ordinary room text is passed through unchanged", () => {
  const extracted = roomTextForProcessing("@Codex 请看这个");
  assert.deepEqual(extracted, { text: "@Codex 请看这个", hasAttachment: false });
});
