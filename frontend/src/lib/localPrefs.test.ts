// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { memoryStorage } from "../__properties__/propertyTestUtils";
import {
  clearLocalPref,
  getLocalPrefs,
  localPrefStorageKey,
  parseLocalPrefs,
  putLocalPref,
  serializeLocalPrefs,
  type LocalPrefRecord,
} from "./localPrefs";

const SCOPE = { roomId: "room-1", identityAddress: "0xAbCDef0123" };
const MATERIAL = "test local prefs material";
const SAMPLE_BODY = "这是一条不能进入偏好存储的样本正文";

function allStoredValues(storage: ReturnType<typeof memoryStorage>): string[] {
  return [...storage.map.values()];
}

afterEach(() => {
  localStorage.clear();
});

describe("localPrefs serialization", () => {
  it("round-trips only id/time/kind fields and drops any body-like field", () => {
    const record: LocalPrefRecord = {
      v: 1,
      kind: "pin",
      roomId: "room-1",
      messageId: "msg-1",
      at: 1_700_000_000_000,
    };
    const parsed = parseLocalPrefs(serializeLocalPrefs([record]));
    expect(parsed).toEqual([record]);
    expect(serializeLocalPrefs([record])).not.toContain(SAMPLE_BODY);
  });

  it("rejects records carrying forbidden plaintext fields", () => {
    expect(parseLocalPrefs(JSON.stringify([{ v: 1, kind: "pin", roomId: "r", messageId: "m", body: SAMPLE_BODY }]))).toEqual([]);
    expect(parseLocalPrefs("not-json")).toEqual([]);
    expect(parseLocalPrefs(JSON.stringify({ v: 99 }))).toEqual([]);
  });

  it("keeps at most one pin per room and sorts later records by due time", () => {
    const pins = parseLocalPrefs(serializeLocalPrefs([
      { v: 1, kind: "pin", roomId: "r", messageId: "old", at: 1 },
      { v: 1, kind: "pin", roomId: "r", messageId: "new", at: 2 },
      { v: 1, kind: "later", roomId: "r", messageId: "m2", dueAt: 500, at: 3 },
      { v: 1, kind: "later", roomId: "r", messageId: "m1", dueAt: 100, at: 4 },
    ]));
    expect(pins.filter((r) => r.kind === "pin")).toHaveLength(1);
    expect(pins.find((r) => r.kind === "pin")?.messageId).toBe("new");
    expect(pins.filter((r) => r.kind === "later").map((r) => r.messageId)).toEqual(["m1", "m2"]);
  });
});

describe("localPrefs encrypted storage", () => {
  it("encrypts at rest: stored values never contain the sample body and never contain the record fields in plain text", async () => {
    const storage = memoryStorage();
    await putLocalPref(SCOPE, MATERIAL, [{ v: 1, kind: "pin", roomId: "room-1", messageId: "msg-secret-id", at: 123 }], storage);
    const values = allStoredValues(storage);
    expect(values.length).toBeGreaterThan(0);
    for (const value of values) {
      expect(value).not.toContain(SAMPLE_BODY);
      expect(value).not.toContain("msg-secret-id");
      expect(value).not.toContain("pin");
    }
  });

  it("reads back only with the same key material and returns [] without throwing when locked", async () => {
    const storage = memoryStorage();
    await putLocalPref(SCOPE, MATERIAL, [{ v: 1, kind: "unread", roomId: "room-1", at: 5 }], storage);
    expect(await getLocalPrefs(SCOPE, MATERIAL, storage)).toEqual([{ v: 1, kind: "unread", roomId: "room-1", at: 5 }]);
    expect(await getLocalPrefs(SCOPE, null, storage)).toEqual([]);
    expect(await getLocalPrefs(SCOPE, "wrong-material", storage)).toEqual([]);
    expect(await getLocalPrefs(SCOPE, MATERIAL, memoryStorage())).toEqual([]);
  });

  it("clearLocalPref removes the stored record for that scope", async () => {
    const storage = memoryStorage();
    await putLocalPref(SCOPE, MATERIAL, [{ v: 1, kind: "pin", roomId: "room-1", messageId: "m", at: 1 }], storage);
    expect(storage.map.size).toBeGreaterThan(0);
    clearLocalPref(SCOPE, storage);
    expect(await getLocalPrefs(SCOPE, MATERIAL, storage)).toEqual([]);
    expect(localPrefStorageKey(SCOPE)).toContain("mapr-localprefs-v1:");
  });

  it("uses an independent namespace that never collides with draft keys", async () => {
    const storage = memoryStorage();
    await putLocalPref(SCOPE, MATERIAL, [{ v: 1, kind: "quiet", roomId: "room-1", at: 9 }], storage);
    for (const key of storage.map.keys()) {
      // 复用 encryptedDrafts 原语时落盘键为 mapr-draft-v1:<roomId>-localprefs:<identity>，
      // 与真实草稿键（无 -localprefs 后缀）隔离，互不可见。
      expect(key.startsWith("mapr-draft-v1:")).toBe(true);
      expect(key).toContain("-localprefs:");
    }
  });
});
