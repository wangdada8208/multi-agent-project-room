import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  draftStorageKey,
  openEncryptedDraft,
  retireUnencryptedDraftIdentity,
  unencryptedDraftKeyMaterialForIdentity,
} from "./encryptedDrafts";
import {
  memoryStorage,
  printableUnicodeText,
  PROPERTY_RUNS,
  propertySeed,
} from "../__properties__/propertyTestUtils";

type DraftHandle = NonNullable<ReturnType<typeof openEncryptedDraft>>;
type MemoryStorage = ReturnType<typeof memoryStorage>;

type MultiTabAction =
  | { kind: "write"; tab: number; text: string }
  | { kind: "clear"; tab: number }
  | { kind: "close"; tab: number }
  | { kind: "refresh"; tab: number }
  | { kind: "read"; tab: number }
  | { kind: "lock" }
  | { kind: "unlock" };

interface TabActor {
  handle: DraftHandle | null;
  observed: Set<string>;
  lastText: string;
}

const textArb = printableUnicodeText(8, 64);
const roomIdArb = printableUnicodeText(4, 32);
const identityArb = printableUnicodeText(4, 32);
const tabIndexArb = fc.integer({ min: 0, max: 3 });
const multiTabActionArb: fc.Arbitrary<MultiTabAction> = fc.oneof(
  fc.record({ tab: tabIndexArb, text: textArb }).map((value) => ({ kind: "write" as const, ...value })),
  fc.record({ tab: tabIndexArb, text: textArb }).map((value) => ({ kind: "write" as const, ...value })),
  tabIndexArb.map((tab) => ({ kind: "clear" as const, tab })),
  tabIndexArb.map((tab) => ({ kind: "close" as const, tab })),
  tabIndexArb.map((tab) => ({ kind: "refresh" as const, tab })),
  tabIndexArb.map((tab) => ({ kind: "read" as const, tab })),
  fc.constant({ kind: "lock" as const }),
  fc.constant({ kind: "unlock" as const }),
  fc.constant({ kind: "unlock" as const }),
);

function keysForScope(storage: MemoryStorage, scope: { roomId: string; identityAddress: string }): string[] {
  const baseKey = draftStorageKey(scope);
  return [...storage.map.keys()]
    .filter((key) => key === baseKey || key.startsWith(`${baseKey}:revision:`))
    .sort();
}

function expectedRecoveredText(keys: readonly string[], revisionTexts: ReadonlyMap<string, string>): string {
  const recovered = new Set<string>();
  for (const key of keys) {
    const text = revisionTexts.get(key);
    expect(text).toBeDefined();
    recovered.add(text ?? "");
  }
  return [...recovered].join("\n\n");
}

function expectFreshRead(
  storage: MemoryStorage,
  scope: { roomId: string; identityAddress: string },
  material: string,
  revisionTexts: ReadonlyMap<string, string>,
): void {
  const keys = keysForScope(storage, scope);
  const draft = openEncryptedDraft(scope, material, storage);
  expect(draft).not.toBeNull();
  expect(draft?.text).toBe(expectedRecoveredText(keys, revisionTexts));
  expect(draft?.conflicted).toBe(new Set(keys.map((key) => revisionTexts.get(key))).size > 1);
  draft?.close();
}

function assertNoPlaintextInStorage(storage: MemoryStorage, plaintexts: ReadonlySet<string>): void {
  const stored = [...storage.map.values()].join("\n");
  for (const plaintext of plaintexts) expect(stored).not.toContain(plaintext);
}

function cloneStorage(storage: MemoryStorage): MemoryStorage {
  const copy = memoryStorage();
  for (const [key, value] of storage.map) copy.setItem(key, value);
  return copy;
}

describe("encrypted draft multi-tab properties", () => {
  it("2-4 interleaved tabs never retire unobserved revisions, recover conflicts, and lock without plaintext reads", async () => {
    await fc.assert(
      fc.asyncProperty(
        fc.record({
          roomId: roomIdArb,
          identityAddress: identityArb,
          keyMaterial: printableUnicodeText(16, 48),
          tabCount: fc.integer({ min: 2, max: 4 }),
          seedA: textArb,
          seedB: textArb,
          actions: fc.array(multiTabActionArb, { minLength: 4, maxLength: 18 }),
        }),
        async ({ roomId, identityAddress, keyMaterial, tabCount, seedA, seedB, actions }) => {
          fc.pre(seedA !== seedB);
          const scope = { roomId, identityAddress };
          const storage = memoryStorage();
          const revisionTexts = new Map<string, string>();
          const plaintexts = new Set([seedA, seedB]);
          const actors: TabActor[] = Array.from({ length: tabCount }, () => ({
            handle: null,
            observed: new Set<string>(),
            lastText: "",
          }));
          let locked = false;

          const openActor = (index: number): void => {
            if (locked) return;
            const actor = actors[index];
            actor.handle?.close();
            const handle = openEncryptedDraft(scope, keyMaterial, storage);
            expect(handle).not.toBeNull();
            actor.handle = handle;
            actor.observed = new Set(keysForScope(storage, scope));
            actor.lastText = handle?.text ?? "";
          };

          const writeActor = (index: number, text: string): void => {
            if (locked) return;
            const actor = actors[index];
            if (!actor.handle) return;
            if (text.length >= 8) plaintexts.add(text);
            const before = keysForScope(storage, scope);
            const previousText = actor.lastText;
            actor.handle.save(text);
            const after = keysForScope(storage, scope);
            const removed = before.filter((key) => !after.includes(key));
            const added = after.filter((key) => !before.includes(key));
            for (const key of removed) expect(actor.observed.has(key)).toBe(true);
            if (text === previousText) {
              expect(added).toEqual([]);
              expect(removed).toEqual([]);
              return;
            }
            if (text) {
              expect(added).toHaveLength(1);
              revisionTexts.set(added[0], text);
              actor.observed = new Set(added);
            } else {
              expect(added).toEqual([]);
              actor.observed = new Set();
            }
            actor.lastText = text;
          };

          for (let index = 0; index < tabCount; index += 1) openActor(index);
          writeActor(0, seedA);
          writeActor(1, seedB);
          expect(keysForScope(storage, scope)).toHaveLength(2);
          expectFreshRead(storage, scope, keyMaterial, revisionTexts);

          const scriptedActions: MultiTabAction[] = [...actions, { kind: "lock" }, { kind: "unlock" }];
          for (const action of scriptedActions) {
            const tab = "tab" in action ? action.tab % tabCount : 0;
            switch (action.kind) {
              case "write":
                writeActor(tab, action.text);
                break;
              case "clear":
                writeActor(tab, "");
                break;
              case "close": {
                const actor = actors[tab];
                actor.handle?.close();
                actor.handle = null;
                actor.observed = new Set();
                actor.lastText = "";
                break;
              }
              case "refresh":
                openActor(tab);
                break;
              case "read":
                if (!locked) expectFreshRead(storage, scope, keyMaterial, revisionTexts);
                break;
              case "lock": {
                const staleHandles = actors.map((actor) => actor.handle);
                plaintexts.add("锁房后的迟到写入");
                const keysBeforeLateWrites = keysForScope(storage, scope);
                for (const actor of actors) {
                  actor.handle?.close();
                  actor.handle = null;
                  actor.observed = new Set();
                  actor.lastText = "";
                }
                for (const handle of staleHandles) handle?.save("锁房后的迟到写入");
                expect(keysForScope(storage, scope)).toEqual(keysBeforeLateWrites);
                locked = true;
                expect(openEncryptedDraft(scope, null, storage)).toBeNull();
                break;
              }
              case "unlock":
                locked = false;
                break;
            }
            for (const key of keysForScope(storage, scope)) expect(revisionTexts.has(key)).toBe(true);
            assertNoPlaintextInStorage(storage, plaintexts);
          }

          if (locked) expect(openEncryptedDraft(scope, null, storage)).toBeNull();
          expectFreshRead(storage, scope, keyMaterial, revisionTexts);
          for (const actor of actors) actor.handle?.close();
        },
      ),
      { seed: propertySeed(69), numRuns: PROPERTY_RUNS },
    );
  });

  it("identity retirement rotates keys, preserves other users, and a leaked login token cannot restore an offline copy", async () => {
    await fc.assert(
      fc.asyncProperty(
        fc.record({
          roomId: roomIdArb,
          firstIdentity: identityArb,
          secondIdentity: identityArb,
          firstText: textArb,
          secondText: textArb,
          leakedToken: printableUnicodeText(12, 48),
        }),
        async ({ roomId, firstIdentity, secondIdentity, firstText, secondText, leakedToken }) => {
          fc.pre(firstIdentity.toLowerCase() !== secondIdentity.toLowerCase());
          const storage = memoryStorage();
          const firstScope = { roomId, identityAddress: firstIdentity };
          const secondScope = { roomId, identityAddress: secondIdentity };
          const firstMaterial = await unencryptedDraftKeyMaterialForIdentity(firstIdentity);
          const secondMaterial = await unencryptedDraftKeyMaterialForIdentity(secondIdentity);
          expect(firstMaterial).toBeTruthy();
          expect(secondMaterial).toBeTruthy();
          expect(firstMaterial).not.toBe(secondMaterial);

          openEncryptedDraft(firstScope, firstMaterial, storage)?.save(firstText);
          openEncryptedDraft(secondScope, secondMaterial, storage)?.save(secondText);
          const offlineCopy = cloneStorage(storage);
          expect(openEncryptedDraft(firstScope, leakedToken, offlineCopy)?.text).toBe("");
          expect(openEncryptedDraft(firstScope, firstMaterial, storage)?.text).toBe(firstText);

          retireUnencryptedDraftIdentity(firstIdentity, storage);
          expect(openEncryptedDraft(firstScope, firstMaterial, storage)?.text).toBe("");
          expect(openEncryptedDraft(secondScope, secondMaterial, storage)?.text).toBe(secondText);

          const rotated = await unencryptedDraftKeyMaterialForIdentity(firstIdentity);
          expect(rotated).toBeTruthy();
          expect(rotated).not.toBe(firstMaterial);
          retireUnencryptedDraftIdentity(firstIdentity, storage);
          retireUnencryptedDraftIdentity(secondIdentity, storage);
        },
      ),
      { seed: propertySeed(70), numRuns: PROPERTY_RUNS },
    );
  });
});
