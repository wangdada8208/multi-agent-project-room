import { describe, expect, it } from "vitest";
import { bytesToHex } from "viem";
import { draftStorageKey, openEncryptedDraft } from "./encryptedDrafts";
import { memoryStorage } from "../__properties__/propertyTestUtils";

const scope = { roomId: "room-1", identityAddress: "0xAbCDef" };
const material = "test draft material";

describe("encrypted drafts", () => {
  it("commits immediately and restores across editor lifecycles", () => {
    const storage = memoryStorage();
    const draft = openEncryptedDraft(scope, material, storage);
    expect(draft?.text).toBe("");
    draft?.save("最后一笔");
    draft?.close();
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
});
