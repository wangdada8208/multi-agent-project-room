import { describe, expect, it } from "vitest";
import type { AttentionItemVm } from "./attentionQueue";
import {
  orderedTriageSelection,
  planTriageBatch,
  pruneTriageSelection,
  summarizeTriageSelection,
  toggleTriageSelection,
  triageBatchButtonLabel,
  triageSelectionBreakdown,
  triageSelectionConsequence,
  triageUndoMessage,
} from "./triageActions";

function item(id: string, kind: AttentionItemVm["kind"]): AttentionItemVm {
  const base = {
    id: `${kind}:${id}`,
    roomId: `room-${id}`,
    roomName: `房间 ${id}`,
    title: `${kind} ${id}`,
    priority: kind === "approval" ? 0 : kind === "blocked" ? 1 : 2,
    href: `/rooms/room-${id}`,
  };
  if (kind === "approval") {
    return { ...base, kind, primaryLabel: "去拍板", redemptionId: id };
  }
  if (kind === "blocked") {
    return { ...base, kind, primaryLabel: "看看" };
  }
  return { ...base, kind, primaryLabel: "去验收" };
}

function mixedTwenty(): AttentionItemVm[] {
  return [
    ...Array.from({ length: 8 }, (_, index) => item(`approval-${index}`, "approval")),
    ...Array.from({ length: 8 }, (_, index) => item(`blocked-${index}`, "blocked")),
    ...Array.from({ length: 4 }, (_, index) => item(`review-${index}`, "needsReview")),
  ];
}

describe("triage selection domain", () => {
  it("keeps selection in visible queue order and prunes disappeared rows", () => {
    const items = mixedTwenty();
    let selected = toggleTriageSelection([], items[8].id);
    selected = toggleTriageSelection(selected, items[0].id);
    selected = toggleTriageSelection(selected, items[0].id);
    selected = toggleTriageSelection(selected, items[0].id);

    expect(orderedTriageSelection(items, selected).map((row) => row.id)).toEqual([items[0].id, items[8].id]);
    expect(pruneTriageSelection(items.slice(1), selected)).toEqual([items[8].id]);
  });

  it("plans approval batches from twenty mixed rows without touching reminders", () => {
    const items = mixedTwenty();
    const selected = [items[0].id, items[1].id, items[8].id, items[16].id];
    const summary = summarizeTriageSelection(items, selected);
    const approve = planTriageBatch(items, selected, "approve");

    expect(summary).toEqual({ selectedCount: 4, approvalCount: 2, deferrableCount: 2 });
    expect(triageSelectionBreakdown(summary)).toBe("2 条可拍板 · 2 条可稍后");
    expect(triageSelectionConsequence(summary)).toBe("同意或拒绝只作用于 2 条申请；稍后只作用于 2 条提醒。5 秒内可撤销。");
    expect(approve).toMatchObject({ kind: "ready", selectedCount: 4, skippedCount: 2 });
    if (approve.kind !== "ready") throw new Error("missing approval batch plan");
    expect(approve.items.map((row) => row.id)).toEqual([items[0].id, items[1].id]);
    expect(approve.items.every((row) => row.kind === "approval")).toBe(true);
  });

  it("plans snooze batches only for non-approval reminders and reports empty plans distinctly", () => {
    const items = mixedTwenty();
    const selected = [items[0].id, items[8].id, items[9].id, items[16].id];
    const snooze = planTriageBatch(items, selected, "snooze");
    const empty = planTriageBatch(items, [items[0].id], "snooze");

    expect(snooze).toMatchObject({ kind: "ready", selectedCount: 4, skippedCount: 1 });
    if (snooze.kind !== "ready") throw new Error("missing snooze batch plan");
    expect(snooze.items.map((row) => row.kind)).toEqual(["blocked", "blocked", "needsReview"]);
    expect(empty).toEqual({ kind: "empty", action: "snooze", selectedCount: 1, skippedCount: 1 });
  });

  it("uses exact action, consequence and undo copy for single and batch execution", () => {
    expect(triageBatchButtonLabel("approve", 2)).toBe("同意 2 条");
    expect(triageBatchButtonLabel("deny", 3)).toBe("拒绝 3 条");
    expect(triageBatchButtonLabel("snooze", 4)).toBe("稍后 4 条");
    expect(triageUndoMessage("approve", 1)).toBe("已选好「同意」· 5 秒内可撤销");
    expect(triageUndoMessage("deny", 2)).toBe("已选好「拒绝」· 将处理 2 条 · 5 秒内可撤销");
    expect(triageUndoMessage("snooze", 1)).toBe("已暂缓这项提醒 · 5 秒内可撤销");
    expect(triageUndoMessage("snooze", 2)).toBe("已暂缓 2 条提醒 · 5 秒内可撤销");
    expect(triageSelectionConsequence({ selectedCount: 2, approvalCount: 2, deferrableCount: 0 }))
      .toBe("同意后对方才能进房；拒绝后这次申请不会通过。5 秒内可撤销。");
    expect(triageSelectionConsequence({ selectedCount: 2, approvalCount: 0, deferrableCount: 2 }))
      .toBe("稍后会先从首页收起，约 30 分钟后回来。5 秒内可撤销。");
  });
});
