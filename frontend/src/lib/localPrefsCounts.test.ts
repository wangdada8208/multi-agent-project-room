// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { getLocalPrefs, putLocalPref } from "./localPrefs";
import type { LocalPrefRecord } from "./localPrefs";

const SCOPE = { roomId: "room-counts", identityAddress: "0xcounter01" };
const MATERIAL = "counts material";

function unreadCount(records: readonly LocalPrefRecord[], quietRoomIds: ReadonlySet<string>): number {
  return records.filter((r) => r.kind === "unread" && r.roomId && !quietRoomIds.has(r.roomId)).length;
}

afterEach(() => {
  localStorage.clear();
});

describe("count property", () => {
  it("counts match the action sequence exactly and quiet rooms never count", async () => {
    const sequence: LocalPrefRecord[] = [
      { v: 1, kind: "unread", roomId: "room-a", messageId: "m1", at: 1 },
      { v: 1, kind: "unread", roomId: "room-a", messageId: "m2", at: 2 },
      { v: 1, kind: "unread", roomId: "room-b", messageId: "m3", at: 3 },
      { v: 1, kind: "quiet", roomId: "room-b", dueAt: 9999, at: 4 },
      { v: 1, kind: "later", roomId: "room-a", messageId: "m1", dueAt: 100, at: 5 },
      { v: 1, kind: "pin", roomId: "room-a", messageId: "m2", at: 6 },
    ];
    await putLocalPref(SCOPE, MATERIAL, sequence);
    const stored = await getLocalPrefs(SCOPE, MATERIAL);
    expect(stored).toHaveLength(sequence.length);
    expect(unreadCount(stored, new Set(["room-b"]))).toBe(2);
    expect(unreadCount(stored, new Set())).toBe(3);
    expect(stored.find((r) => r.kind === "pin")?.messageId).toBe("m2");
    expect(stored.filter((r) => r.kind === "later")).toHaveLength(1);
  });

  it("locked reads return no records so counts stay zero without throwing", async () => {
    await putLocalPref(SCOPE, MATERIAL, [{ v: 1, kind: "unread", roomId: "room-a", messageId: "m1", at: 1 }]);
    const locked = await getLocalPrefs(SCOPE, null);
    expect(locked).toEqual([]);
    expect(unreadCount(locked, new Set())).toBe(0);
  });
});
