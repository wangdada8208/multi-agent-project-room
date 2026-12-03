import { describe, expect, it } from "vitest";
import type { HomePendingRedemption } from "../api";
import { approvalAttentionItem } from "./attentionQueue";
import {
  approvalCenterItemForAttention,
  approvalCenterItemFromHomeRedemption,
  commandPaletteFooterModel,
  createCommandPaletteLaterRecord,
  summarizeCommandPaletteBatches,
  undoableCommandPaletteBatchIds,
  type CommandPaletteBatch,
} from "./commandPaletteActions";

function redemption(id: string, overrides: Partial<HomePendingRedemption> = {}): HomePendingRedemption {
  return {
    id,
    kind: "human",
    status: "pending",
    redeemer_user_id: "user-2",
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: "2026-12-04T10:00:00Z",
    redeemer_display_name: "林小满",
    redeemer_username: "lin",
    ...overrides,
  };
}

describe("approvalCenterItemFromHomeRedemption", () => {
  it("builds a decision target from home-summary data without inventing a broader identity", () => {
    const item = approvalCenterItemFromHomeRedemption(redemption("join-1"), "room-1");

    expect(item).toMatchObject({
      id: "join-1",
      roomId: "room-1",
      kind: "human",
      displayName: "林小满",
      username: "lin",
      actionLabel: "想加入房间",
    });
    expect(item?.redemption.token).toBe("");
  });

  it("rejects non-pending or unknown request kinds at the boundary", () => {
    expect(approvalCenterItemFromHomeRedemption(redemption("approved", { status: "approved" }), "room-1")).toBeNull();
    expect(approvalCenterItemFromHomeRedemption(redemption("other", { kind: "service" }), "room-1")).toBeNull();
  });

  it("finds the exact redemption for an attention item", () => {
    const attention = approvalAttentionItem({
      redemption: redemption("join-2"),
      roomId: "room-1",
      roomName: "发布冲刺",
      applicantName: "林小满",
    });
    if (attention.kind !== "approval") throw new Error("expected approval attention");

    const item = approvalCenterItemForAttention(attention, [redemption("join-1"), redemption("join-2")]);

    expect(item?.id).toBe("join-2");
  });
});

describe("createCommandPaletteLaterRecord", () => {
  it("keeps approvals visible while letting other attention kinds come back later", () => {
    const attention = approvalAttentionItem({
      redemption: redemption("join-1"),
      roomId: "room-1",
      roomName: "发布冲刺",
      applicantName: "林小满",
    });

    expect(createCommandPaletteLaterRecord(attention, 1000)).toBeNull();
  });
});

describe("summarizeCommandPaletteBatches", () => {
  const entries = {
    "join-1": { status: "succeeded" as const },
    "join-3": { status: "submitting" as const },
    "join-4": { status: "undo" as const },
  };
  const batches: CommandPaletteBatch[] = [
    { id: "batch-decision", action: "approve", itemIds: ["join-1", "join-2", "join-3", "join-4"], undoableUntilMs: 4000 },
    { id: "batch-later", action: "later", itemIds: ["blocked-1", "review-1"], undoableUntilMs: 2000 },
  ];

  it("keeps success, failure, in-progress, and undoable counts separate", () => {
    const counts = summarizeCommandPaletteBatches(batches, entries, { "join-2": "网络异常" }, 5000);

    expect(counts).toEqual({ processed: 3, failed: 1, undoable: 1, inProgress: 1 });
  });

  it("counts a failed item only in its newest batch when it is retried", () => {
    const retry: CommandPaletteBatch = { id: "retry", action: "reject", itemIds: ["join-2"], undoableUntilMs: 8000 };
    const counts = summarizeCommandPaletteBatches(
      [...batches, retry],
      { ...entries, "join-2": { status: "undo" as const } },
      {},
      5000,
    );

    expect(counts.failed).toBe(0);
    expect(counts.undoable).toBe(2);
  });
});

describe("undoableCommandPaletteBatchIds", () => {
  it("returns only batches whose actions are still inside their undo state", () => {
    const batches: CommandPaletteBatch[] = [
      { id: "decision-undo", action: "approve", itemIds: ["join-1"], undoableUntilMs: 5000 },
      { id: "decision-done", action: "approve", itemIds: ["join-2"], undoableUntilMs: 5000 },
      { id: "later-undo", action: "later", itemIds: ["blocked-1"], undoableUntilMs: 7000 },
    ];

    expect(undoableCommandPaletteBatchIds(batches, {
      "join-1": { status: "undo" as const },
      "join-2": { status: "succeeded" as const },
    }, 6000)).toEqual(["decision-undo", "later-undo"]);
  });
});

describe("commandPaletteFooterModel", () => {
  it("shows approval actions, multi-select, details, close, and the undo consequence", () => {
    const model = commandPaletteFooterModel({
      subject: { kind: "approval" },
      selectedCount: 0,
      selectedApprovalCount: 0,
      selectedLaterCount: 0,
      quickKeysAvailable: true,
    });

    expect(model.hints).toEqual(expect.arrayContaining([
      { key: "A", label: "同意" },
      { key: "R", label: "拒绝" },
      { key: "Enter", label: "打开详情" },
      { key: "Esc", label: "关闭" },
    ]));
    expect(model.consequence).toContain("5 秒内可以撤销");
  });

  it("uses exact batch counts when selections exist", () => {
    const model = commandPaletteFooterModel({
      subject: { kind: "approval" },
      selectedCount: 3,
      selectedApprovalCount: 2,
      selectedLaterCount: 1,
      quickKeysAvailable: true,
    });

    expect(model.hints).toEqual(expect.arrayContaining([
      { key: "A", label: "同意 2 条" },
      { key: "R", label: "拒绝 2 条" },
      { key: "S", label: "稍后 1 条" },
    ]));
  });

  it("always leaves an explicit open action for navigation-only rows", () => {
    const model = commandPaletteFooterModel({
      subject: { kind: "navigation" },
      selectedCount: 0,
      selectedApprovalCount: 0,
      selectedLaterCount: 0,
      quickKeysAvailable: true,
    });

    expect(model.hints.length).toBeGreaterThanOrEqual(2);
    expect(model.hints).toContainEqual({ key: "Enter", label: "打开" });
  });
});
