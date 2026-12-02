import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  loadEncryptedRoomChecklist,
  roomChecklistStorageKey,
  saveEncryptedRoomChecklist,
} from "../lib/encryptedRoomChecklist";
import type { RoomChecklistItem } from "../lib/domain/roomChecklist";
import {
  ethAddress,
  isoDate,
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
const itemArb: fc.Arbitrary<RoomChecklistItem> = fc.record({
  id: unicodeText(1, 40),
  title: unicodeText(1, 96),
  assigneeLabel: unicodeText(0, 48),
  status: fc.constantFrom("doing", "needs_review", "done"),
  createdAt: isoDate(),
  updatedAt: isoDate(),
  version: fc.integer({ min: 1, max: 1000 }),
  actor: unicodeText(1, 48),
  sourceMessageId: fc.constant(null),
  origin: fc.constantFrom("shared", "local"),
});
const itemsArb = fc.array(itemArb, { minLength: 1, maxLength: 6 });

function flipHexDigit(hex: string): string {
  if (!hex.startsWith("0x") || hex.length <= 2) return `${hex}00`;
  const index = 2 + ((hex.length - 2) >> 1);
  const digit = hex[index];
  const replacement = digit === "0" ? "1" : "0";
  return `${hex.slice(0, index)}${replacement}${hex.slice(index + 1)}`;
}

function tamperStoredPayload(raw: string, mode: string): string {
  if (mode === "not-json") return "{not-json";
  if (mode === "wrong-shape") return JSON.stringify({ v: 1, iv: 1, ct: [] });
  const parsed = JSON.parse(raw) as { iv: string; ct: string; v: 1 };
  if (mode === "flip-iv") return JSON.stringify({ ...parsed, iv: flipHexDigit(parsed.iv) });
  if (mode === "truncate-ciphertext") return JSON.stringify({ ...parsed, ct: parsed.ct.slice(0, Math.max(2, parsed.ct.length - 4)) });
  return JSON.stringify({ ...parsed, ct: flipHexDigit(parsed.ct) });
}

describe("encrypted room checklist properties", () => {
  it("AES-GCM round-trips arbitrary Unicode checklists without plaintext in storage", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, itemsArb, async (scope, keyMaterial, items) => {
        const storage = memoryStorage();
        expect(await saveEncryptedRoomChecklist({ ...scope, keyMaterial, items, storage })).toBe(true);

        const key = roomChecklistStorageKey(scope);
        const raw = storage.map.get(key) ?? "";
        expect(raw).toBeTruthy();
        for (const item of items) {
          if (item.title.length >= 8) expect(raw).not.toContain(item.title);
        }
        expect((await loadEncryptedRoomChecklist({ ...scope, keyMaterial, storage }))?.items).toEqual(items);
      }),
      { seed: propertySeed(1), numRuns: PROPERTY_RUNS },
    );
  });

  it("saving an empty checklist always removes the prior ciphertext", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, itemsArb, async (scope, keyMaterial, items) => {
        const storage = memoryStorage();
        expect(await saveEncryptedRoomChecklist({ ...scope, keyMaterial, items, storage })).toBe(true);
        expect(await saveEncryptedRoomChecklist({ ...scope, keyMaterial, items: [], storage })).toBe(true);
        expect(storage.map.has(roomChecklistStorageKey(scope))).toBe(false);
        expect(await loadEncryptedRoomChecklist({ ...scope, keyMaterial, storage })).toBeNull();
      }),
      { seed: propertySeed(2), numRuns: PROPERTY_RUNS },
    );
  });

  it("tampered ciphertext, malformed payloads, and wrong keys fail closed without throwing", async () => {
    const tamperMode = fc.constantFrom(
      "not-json",
      "wrong-shape",
      "flip-iv",
      "flip-ciphertext",
      "truncate-ciphertext",
      "wrong-key",
    );
    await fc.assert(
      fc.asyncProperty(
        scopeArb,
        keyMaterialArb,
        keyMaterialArb,
        itemsArb,
        tamperMode,
        async (scope, keyMaterial, otherKeyMaterial, items, mode) => {
          fc.pre(mode !== "wrong-key" || otherKeyMaterial !== keyMaterial);
          const storage = memoryStorage();
          expect(await saveEncryptedRoomChecklist({ ...scope, keyMaterial, items, storage })).toBe(true);
          const key = roomChecklistStorageKey(scope);
          if (mode !== "wrong-key") {
            storage.map.set(key, tamperStoredPayload(storage.map.get(key) ?? "", mode));
          }

          const readKey = mode === "wrong-key" ? otherKeyMaterial : keyMaterial;
          await expect(loadEncryptedRoomChecklist({ ...scope, keyMaterial: readKey, storage })).resolves.toBeNull();
          expect(storage.map.has(key)).toBe(false);
        },
      ),
      { seed: propertySeed(3), numRuns: PROPERTY_RUNS },
    );
  });

  it("storage keys remain isolated across arbitrary rooms and identities", async () => {
    await fc.assert(
      fc.asyncProperty(scopeArb, scopeArb, (first, second) => {
        fc.pre(
          first.roomId !== second.roomId
          || first.identityAddress.toLowerCase() !== second.identityAddress.toLowerCase(),
        );
        expect(roomChecklistStorageKey(first)).not.toBe(roomChecklistStorageKey(second));
      }),
      { seed: propertySeed(4), numRuns: PROPERTY_RUNS },
    );
  });

  it("for overlapping write sequences, the final checklist write is the only visible state", async () => {
    const writeArb = fc.oneof(
      itemsArb.map((items) => ({ kind: "replace" as const, items })),
      fc.constant({ kind: "empty" as const }),
    );
    await fc.assert(
      fc.asyncProperty(scopeArb, keyMaterialArb, fc.array(writeArb, { minLength: 2, maxLength: 5 }), async (scope, keyMaterial, writes) => {
        const storage = memoryStorage();
        const pending = writes.map((write) => saveEncryptedRoomChecklist({
          ...scope,
          keyMaterial,
          items: write.kind === "replace" ? write.items : [],
          storage,
        }));
        await Promise.allSettled(pending);

        const last = writes[writes.length - 1];
        const stored = await loadEncryptedRoomChecklist({ ...scope, keyMaterial, storage });
        if (last.kind === "replace") expect(stored?.items).toEqual(last.items);
        else expect(stored).toBeNull();
      }),
      { seed: propertySeed(5), numRuns: PROPERTY_RUNS },
    );
  });
});
