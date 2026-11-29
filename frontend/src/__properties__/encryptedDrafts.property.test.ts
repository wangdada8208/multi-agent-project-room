import * as fc from "fast-check";
import { beforeEach, describe, expect, it } from "vitest";
import {
  clearEncryptedDraft,
  draftStorageKey,
  loadEncryptedDraft,
  saveEncryptedDraft,
  setDraftSessionKeyMaterial,
} from "../lib/encryptedDrafts";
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

beforeEach(() => {
  setDraftSessionKeyMaterial(null);
});

describe("encrypted draft persistence properties", () => {
  it("round-trips arbitrary Unicode drafts while keeping plaintext out of the stored payload", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, draftTextArb, async (scope, keyMaterial, text) => {
        const storage = memoryStorage();
        setDraftSessionKeyMaterial(keyMaterial);
        expect(await saveEncryptedDraft({ ...scope, text, storage })).toBe(true);
        const raw = storage.map.get(draftStorageKey(scope)) ?? "";
        expect(raw).toBeTruthy();
        if (text.length >= 8) expect(raw).not.toContain(text);
        expect(await loadEncryptedDraft({ ...scope, storage })).toBe(text);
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
        setDraftSessionKeyMaterial(keyMaterial);
        expect(draftStorageKey(first)).not.toBe(draftStorageKey(second));
        expect(await saveEncryptedDraft({ ...first, text: firstText, storage })).toBe(true);
        expect(await saveEncryptedDraft({ ...second, text: secondText, storage })).toBe(true);
        expect(await loadEncryptedDraft({ ...first, storage })).toBe(firstText);
        expect(await loadEncryptedDraft({ ...second, storage })).toBe(secondText);
      }),
      { seed: propertySeed(52), numRuns: PROPERTY_RUNS },
    );
  });

  it("locking preserves ciphertext and unlocking with the same material restores the exact draft", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, draftTextArb, async (scope, keyMaterial, text) => {
        const storage = memoryStorage();
        setDraftSessionKeyMaterial(keyMaterial);
        expect(await saveEncryptedDraft({ ...scope, text, storage })).toBe(true);
        const rawBeforeLock = storage.map.get(draftStorageKey(scope));

        setDraftSessionKeyMaterial(null);
        expect(await loadEncryptedDraft({ ...scope, storage })).toBeNull();
        expect(storage.map.get(draftStorageKey(scope))).toBe(rawBeforeLock);

        setDraftSessionKeyMaterial(keyMaterial);
        expect(await loadEncryptedDraft({ ...scope, storage })).toBe(text);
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
        setDraftSessionKeyMaterial(keyMaterial);
        expect(await saveEncryptedDraft({ ...scope, text, storage })).toBe(true);
        const key = draftStorageKey(scope);
        if (mode !== "wrong-key") storage.map.set(key, corruptDraftPayload(storage.map.get(key) ?? "", mode));
        if (mode === "wrong-key") setDraftSessionKeyMaterial(otherKeyMaterial);

        await expect(loadEncryptedDraft({ ...scope, storage })).resolves.toBeNull();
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
        setDraftSessionKeyMaterial(keyMaterial);
        expect(await saveEncryptedDraft({ ...scope, identityAddress: upperIdentity, text, storage })).toBe(true);
        clearEncryptedDraft({ ...scope, storage });
        expect(storage.map.size).toBe(0);
        expect(await loadEncryptedDraft({ ...scope, identityAddress: upperIdentity, storage })).toBeNull();
      }),
      { seed: propertySeed(55), numRuns: PROPERTY_RUNS },
    );
  });

  it("for any overlapping sequence of saves and clears, only the final user operation remains visible", async () => {
    const operation = fc.oneof(
      draftTextArb.map((text) => ({ kind: "save" as const, text })),
      fc.constant({ kind: "clear" as const }),
    );
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, fc.array(operation, { minLength: 2, maxLength: 5 }), async (scope, keyMaterial, operations) => {
        const storage = memoryStorage();
        setDraftSessionKeyMaterial(keyMaterial);
        const writes = operations.map((operationValue) => (
          operationValue.kind === "save"
            ? saveEncryptedDraft({ ...scope, text: operationValue.text, storage })
            : Promise.resolve(clearEncryptedDraft({ ...scope, storage }))
        ));
        await Promise.allSettled(writes);

        const last = operations[operations.length - 1];
        const stored = await loadEncryptedDraft({ ...scope, storage });
        if (last.kind === "save") expect(stored).toBe(last.text);
        else expect(stored).toBeNull();
      }),
      { seed: propertySeed(56), numRuns: PROPERTY_RUNS },
    );
  });
});
