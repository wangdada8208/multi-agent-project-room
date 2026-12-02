import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { draftStorageKey, openEncryptedDraft } from "../lib/encryptedDrafts";
import {
  ethAddress,
  memoryStorage,
  PROPERTY_RUNS,
  propertySeed,
  unicodeText,
} from "./propertyTestUtils";

const scopeArb = fc.record({
  roomId: unicodeText(1, 48),
  identityAddress: ethAddress(),
});
const keyMaterialArb = unicodeText(1, 64);
const draftTextArb = unicodeText(1, 160);

function flipHexDigit(hex: string): string {
  if (!hex.startsWith("0x") || hex.length <= 2) return `${hex}00`;
  const index = 2 + ((hex.length - 2) >> 1);
  const digit = hex[index];
  const replacement = digit === "0" ? "1" : "0";
  return `${hex.slice(0, index)}${replacement}${hex.slice(index + 1)}`;
}

function corruptDraftPayload(raw: string, mode: string): string {
  if (mode === "not-json") return "{not-json";
  if (mode === "wrong-shape") return JSON.stringify({ v: 1, iv: false, ct: null });
  const parsed = JSON.parse(raw) as { v: 1; iv: string; ct: string };
  if (mode === "flip-iv") return JSON.stringify({ ...parsed, iv: flipHexDigit(parsed.iv) });
  if (mode === "truncate-ciphertext") return JSON.stringify({ ...parsed, ct: parsed.ct.slice(0, Math.max(2, parsed.ct.length - 4)) });
  return JSON.stringify({ ...parsed, ct: flipHexDigit(parsed.ct) });
}

describe("encrypted draft persistence properties", () => {
  it("round-trips arbitrary Unicode drafts while keeping plaintext out of the stored payload", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, draftTextArb, async (scope, keyMaterial, text) => {
        const storage = memoryStorage();
        openEncryptedDraft(scope, keyMaterial, storage)?.save(text);
        const raw = [...storage.map.values()][0] ?? "";
        expect(raw).toBeTruthy();
        if (text.length >= 8) expect(raw).not.toContain(text);
        expect(openEncryptedDraft(scope, keyMaterial, storage)?.text).toBe(text);
      }),
      { seed: propertySeed(51), numRuns: PROPERTY_RUNS },
    );
  });

  it("room and identity storage keys are isolated for arbitrary distinct scopes", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, scopeArb, keyMaterialArb, draftTextArb, draftTextArb, async (first, second, keyMaterial, firstText, secondText) => {
        fc.pre(
          first.roomId !== second.roomId
          || first.identityAddress.toLowerCase() !== second.identityAddress.toLowerCase(),
        );
        const storage = memoryStorage();
        expect(draftStorageKey(first)).not.toBe(draftStorageKey(second));
        openEncryptedDraft(first, keyMaterial, storage)?.save(firstText);
        openEncryptedDraft(second, keyMaterial, storage)?.save(secondText);
        expect(openEncryptedDraft(first, keyMaterial, storage)?.text).toBe(firstText);
        expect(openEncryptedDraft(second, keyMaterial, storage)?.text).toBe(secondText);
      }),
      { seed: propertySeed(52), numRuns: PROPERTY_RUNS },
    );
  });

  it("locking preserves ciphertext and unlocking with the same material restores the exact draft", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, draftTextArb, async (scope, keyMaterial, text) => {
        const storage = memoryStorage();
        openEncryptedDraft(scope, keyMaterial, storage)?.save(text);
        const rawBeforeLock = [...storage.map.values()][0];

        expect(openEncryptedDraft(scope, null, storage)).toBeNull();
        expect([...storage.map.values()][0]).toBe(rawBeforeLock);

        expect(openEncryptedDraft(scope, keyMaterial, storage)?.text).toBe(text);
      }),
      { seed: propertySeed(53), numRuns: PROPERTY_RUNS },
    );
  });

  it("corrupted ciphertext and wrong keys fail closed, never throw, and clear the damaged entry", async () => {
    const corruption = fc.constantFrom("not-json", "wrong-shape", "flip-iv", "flip-ciphertext", "truncate-ciphertext", "wrong-key");
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, keyMaterialArb, draftTextArb, corruption, async (scope, keyMaterial, otherKeyMaterial, text, mode) => {
        fc.pre(mode !== "wrong-key" || otherKeyMaterial !== keyMaterial);
        const storage = memoryStorage();
        openEncryptedDraft(scope, keyMaterial, storage)?.save(text);
        const key = storage.key(0) ?? "";
        if (mode !== "wrong-key") storage.map.set(key, corruptDraftPayload(storage.map.get(key) ?? "", mode));
        expect(openEncryptedDraft(scope, mode === "wrong-key" ? otherKeyMaterial : keyMaterial, storage)?.text).toBe("");
        expect(storage.map.has(key)).toBe(false);
      }),
      { seed: propertySeed(54), numRuns: PROPERTY_RUNS },
    );
  });

  it("clearing is exact for the target scope and identity address case does not split the key", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, draftTextArb, async (scope, keyMaterial, text) => {
        const upperIdentity = `0x${scope.identityAddress.slice(2).toUpperCase()}`;
        expect(draftStorageKey(scope)).toBe(draftStorageKey({ ...scope, identityAddress: upperIdentity }));
        const storage = memoryStorage();
        openEncryptedDraft({ ...scope, identityAddress: upperIdentity }, keyMaterial, storage)?.save(text);
        openEncryptedDraft(scope, keyMaterial, storage)?.save("");
        expect(storage.map.size).toBe(0);
        expect(openEncryptedDraft({ ...scope, identityAddress: upperIdentity }, keyMaterial, storage)?.text).toBe("");
      }),
      { seed: propertySeed(55), numRuns: PROPERTY_RUNS },
    );
  });

  it("for any sequence of immediate saves and clears, only the final user operation remains visible", async () => {
    const operation = fc.oneof(
      draftTextArb.map((text) => ({ kind: "save" as const, text })),
      fc.constant({ kind: "clear" as const }),
    );
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, fc.array(operation, { minLength: 2, maxLength: 5 }), async (scope, keyMaterial, operations) => {
        const storage = memoryStorage();
        const draft = openEncryptedDraft(scope, keyMaterial, storage);
        for (const operationValue of operations) draft?.save(operationValue.kind === "save" ? operationValue.text : "");

        const last = operations[operations.length - 1];
        const stored = openEncryptedDraft(scope, keyMaterial, storage)?.text;
        if (last.kind === "save") expect(stored).toBe(last.text);
        else expect(stored).toBe("");
      }),
      { seed: propertySeed(56), numRuns: PROPERTY_RUNS },
    );
  });
});
