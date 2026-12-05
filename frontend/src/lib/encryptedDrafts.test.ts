// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { bytesToHex } from "viem";
import {
  draftStorageKey,
  openEncryptedDraft,
  purgeDraftsForIdentity,
  retireUnencryptedDraftIdentity,
  unencryptedDraftKeyMaterialForIdentity,
} from "./encryptedDrafts";
import { lockXmtpIdentity } from "./xmtpUnlockSession";
import { memoryStorage } from "../__properties__/propertyTestUtils";

const scope = { roomId: "room-1", identityAddress: "0xAbCDef" };
const material = "test draft material";

function copyStorage(storage: ReturnType<typeof memoryStorage>) {
  const copy = memoryStorage();
  for (const [key, value] of storage.map) copy.setItem(key, value);
  return copy;
}

function draftKeysInLocalStorage(): string[] {
  return Array.from({ length: localStorage.length }, (_, index) => localStorage.key(index) ?? "")
    .filter((key) => key.startsWith("mapr-draft-v1:"));
}

function draftKeysInStorage(storage: ReturnType<typeof memoryStorage>): string[] {
  return [...storage.map.keys()].filter((key) => key.startsWith("mapr-draft-v1:"));
}

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("encrypted drafts", () => {
  it("commits immediately and restores across editor lifecycles", () => {
    const storage = memoryStorage();
    const draft = openEncryptedDraft(scope, material, storage);
    expect(draft?.text).toBe("");
    draft?.save("最后一笔");
    draft?.close();
    draft?.save("锁房后迟到写入");
    expect([...storage.map.values()][0]).not.toContain("最后一笔");
    expect(openEncryptedDraft(scope, null, storage)).toBeNull();
    expect(openEncryptedDraft(scope, material, storage)?.text).toBe("最后一笔");
  });

  it("preserves two independently edited versions and retires only observed revisions", () => {
    const storage = memoryStorage();
    const first = openEncryptedDraft(scope, material, storage);
    const second = openEncryptedDraft(scope, material, storage);
    first?.save("标签页 A");
    second?.save("标签页 B");
    first?.save("");
    expect(openEncryptedDraft(scope, material, storage)?.text).toBe("标签页 B");
    first?.save("A 的新版本");
    const recovered = openEncryptedDraft(scope, material, storage);
    expect(recovered?.conflicted).toBe(true);
    expect(recovered?.text).toContain("A 的新版本");
    expect(recovered?.text).toContain("标签页 B");
    recovered?.save("合并内容");
    expect(storage.map.size).toBe(1);
    expect(openEncryptedDraft(scope, material, storage)?.text).toBe("合并内容");
  });

  it("restores a v1 ciphertext created by the previous Web Crypto implementation", async () => {
    const storage = memoryStorage();
    const encoder = new TextEncoder();
    const secret = await crypto.subtle.importKey("raw", encoder.encode(material), "HKDF", false, ["deriveKey"]);
    const key = await crypto.subtle.deriveKey({
      name: "HKDF", hash: "SHA-256", salt: encoder.encode("mapr-draft:0xabcdef"), info: encoder.encode("room:room-1"),
    }, secret, { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, encoder.encode("旧版草稿"));
    storage.setItem(draftStorageKey(scope), JSON.stringify({ v: 1, iv: bytesToHex(iv), ct: bytesToHex(new Uint8Array(ct)) }));
    expect(openEncryptedDraft(scope, material, storage)?.text).toBe("旧版草稿");
  });

  it("derives stable identity-scoped material without using a login token", async () => {
    const identity = `user-${crypto.randomUUID()}`;
    const storage = memoryStorage();
    const scoped = { roomId: "room-token-boundary", identityAddress: identity };
    const first = await unencryptedDraftKeyMaterialForIdentity(identity);
    const repeated = await unencryptedDraftKeyMaterialForIdentity(identity);
    const otherIdentity = await unencryptedDraftKeyMaterialForIdentity(`${identity}-other`);
    expect(first).toMatch(/^0x[0-9a-f]{64}$/);
    expect(repeated).toBe(first);
    expect(otherIdentity).not.toBe(first);

    const plaintext = "令牌泄露后也不能离线还原的草稿";
    openEncryptedDraft(scoped, first, storage)?.save(plaintext);
    const offlineCopy = copyStorage(storage);
    expect(openEncryptedDraft(scoped, "leaked-login-token", offlineCopy)?.text).toBe("");
    expect(openEncryptedDraft(scoped, first, storage)?.text).toBe(plaintext);
    retireUnencryptedDraftIdentity(identity, storage);
    retireUnencryptedDraftIdentity(`${identity}-other`, storage);
  });

  it("retiring an identity removes every draft revision and rotates its key material", async () => {
    const identity = `user-${crypto.randomUUID()}`;
    const scoped = { roomId: "room-retire", identityAddress: identity };
    const storage = memoryStorage();
    const before = await unencryptedDraftKeyMaterialForIdentity(identity);
    const first = openEncryptedDraft(scoped, before, storage);
    const second = openEncryptedDraft(scoped, before, storage);
    first?.save("第一个标签页");
    second?.save("第二个标签页");
    first?.close();
    second?.close();
    expect(storage.map.size).toBeGreaterThan(1);
    const storedBeforeRetire = storage.map.size;

    const removed = retireUnencryptedDraftIdentity(identity, storage);
    expect(removed).toBe(storedBeforeRetire);
    expect(draftKeysInStorage(storage)).toEqual([]);
    expect(purgeDraftsForIdentity(identity, storage)).toBe(0);

    const after = await unencryptedDraftKeyMaterialForIdentity(identity);
    expect(after).toMatch(/^0x[0-9a-f]{64}$/);
    expect(after).not.toBe(before);
    retireUnencryptedDraftIdentity(identity, storage);
  });

  it("fences a delayed write from a stale tab after another tab retires the identity", async () => {
    vi.resetModules();
    const staleTab = await import("./encryptedDrafts");
    vi.resetModules();
    const retiringTab = await import("./encryptedDrafts");
    const identity = `user-${crypto.randomUUID()}`;
    const scoped = { roomId: "room-stale-tab", identityAddress: identity };
    const storage = memoryStorage();
    const stale = staleTab.openEncryptedDraft(scoped, material, storage);
    stale?.save("退役前已经看见");
    expect(stale).not.toBeNull();

    const removed = retiringTab.retireUnencryptedDraftIdentity(identity, storage);
    expect(removed).toBeGreaterThan(0);
    stale?.save("旧标签页延迟写入");
    expect(draftKeysInStorage(storage)).toEqual([]);

    const reopened = retiringTab.openEncryptedDraft(scoped, material, storage);
    expect(reopened?.text ?? "").toBe("");
    reopened?.close();
    stale?.close();
  });

  it("a cross-tab account switch retires the previous identity drafts", async () => {
    const identity = `user-${crypto.randomUUID()}`;
    const scoped = { roomId: "room-switch", identityAddress: identity };
    const material = await unencryptedDraftKeyMaterialForIdentity(identity);
    openEncryptedDraft(scoped, material)?.save("切换账号前不能留下");
    expect(draftKeysInLocalStorage().length).toBeGreaterThan(0);

    window.dispatchEvent(new StorageEvent("storage", {
      key: "mapr-auth-user",
      newValue: JSON.stringify({ id: `user-${crypto.randomUUID()}` }),
    }));

    expect(draftKeysInLocalStorage()).toEqual([]);
    retireUnencryptedDraftIdentity(identity);
  });

  it("logout invalidation purges active unencrypted-room drafts and their cached key material", async () => {
    const identity = `user-${crypto.randomUUID()}`;
    const scoped = { roomId: "room-logout", identityAddress: identity };
    const before = await unencryptedDraftKeyMaterialForIdentity(identity);
    const openHandle = openEncryptedDraft(scoped, before);
    openHandle?.save("登出后不能留下的草稿");
    expect(draftKeysInLocalStorage().length).toBeGreaterThan(0);

    lockXmtpIdentity("logout");
    openHandle?.save("登出后的迟到写入");

    expect(draftKeysInLocalStorage()).toEqual([]);
    expect(openEncryptedDraft(scoped, before)?.text).toBe("");
    const after = await unencryptedDraftKeyMaterialForIdentity(identity);
    expect(after).not.toBe(before);
    retireUnencryptedDraftIdentity(identity);
  });
});
