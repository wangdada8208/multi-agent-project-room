import { describe, expect, it } from "vitest";
import { filterVisibleInRoom, type RoomTabId } from "./roomTabs";

const ALL_TABS: RoomTabId[] = [
  "members",
  "tasks",
  "dialogue",
  "files",
  "permissions",
  "approvals",
  "activity",
];

describe("filterVisibleInRoom", () => {
  it("hides the files filter in encrypted rooms", () => {
    expect(filterVisibleInRoom("files", true)).toBe(false);
    expect(filterVisibleInRoom("all", true)).toBe(true);
  });

  it("keeps every filter in plaintext rooms", () => {
    for (const tab of ALL_TABS) {
      expect(filterVisibleInRoom(tab, false)).toBe(true);
    }
  });

  it("keeps non-file filters in encrypted rooms", () => {
    for (const tab of ALL_TABS.filter((t) => t !== "files")) {
      expect(filterVisibleInRoom(tab, true)).toBe(true);
    }
  });
});
