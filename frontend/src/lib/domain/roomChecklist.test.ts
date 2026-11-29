import { describe, expect, it } from "vitest";
import {
  checklistDraftFromMessage,
  nextRoomChecklistStatus,
  roomChecklistActionLabel,
  sortRoomChecklistItems,
  type RoomChecklistItem,
} from "./roomChecklist";

function item(status: RoomChecklistItem["status"], updatedAt: string, title = status): RoomChecklistItem {
  return { id: `${status}-${updatedAt}`, title, assigneeLabel: "助手", status, createdAt: updatedAt, updatedAt };
}

describe("room checklist domain", () => {
  it("uses the first meaningful message line and the leading mention as the owner label", () => {
    expect(checklistDraftFromMessage({
      content: "\n@小助手 请先核对上线清单\n第二行不进入标题",
      sender_name: "房主",
      sender_id: "user-1",
    })).toEqual({ title: "@小助手 请先核对上线清单", assigneeLabel: "小助手" });
  });

  it("strips markdown list markers, collapses whitespace, and falls back to the sender", () => {
    expect(checklistDraftFromMessage({
      content: "-   明天上午    确认邀请链接",
      sender_name: "同事甲",
      sender_id: "user-2",
    })).toEqual({ title: "明天上午 确认邀请链接", assigneeLabel: "同事甲" });
  });

  it("cycles the three review states in order", () => {
    expect(nextRoomChecklistStatus("doing")).toBe("needs_review");
    expect(nextRoomChecklistStatus("needs_review")).toBe("done");
    expect(nextRoomChecklistStatus("done")).toBe("doing");
    expect(roomChecklistActionLabel("needs_review")).toBe("通过验收");
  });

  it("groups active work before review and accepted items", () => {
    const sorted = sortRoomChecklistItems([
      item("done", "2026-11-29T03:00:00.000Z"),
      item("needs_review", "2026-11-29T02:00:00.000Z"),
      item("doing", "2026-11-29T01:00:00.000Z"),
    ]);
    expect(sorted.map((entry) => entry.status)).toEqual(["doing", "needs_review", "done"]);
  });
});
