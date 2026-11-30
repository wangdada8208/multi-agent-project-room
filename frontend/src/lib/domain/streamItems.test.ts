import { describe, expect, it } from "vitest";
import type { DisplayMessage } from "./displayMessages";
import type { PendingRequest } from "./pendingRequests";
import {
  activeAssistantStatusRows,
  checklistSummaryFrom,
  checklistSummaryText,
  inspectorStatusText,
  mergeMessagesByCreatedAt,
  streamItemsWithDecisions,
} from "./streamItems";

function message(id: string, createdAt: string): DisplayMessage {
  return {
    id,
    room_id: "room",
    sender_id: "sender",
    sender_type: "human",
    content: id,
    msg_type: "text",
    created_at: createdAt,
    actor: "human",
    sourceSubtitle: "协作者",
  };
}

function request(id: string, displayName = id): PendingRequest {
  return {
    id,
    token: `token-${id}`,
    kind: "human",
    status: "pending",
    displayName,
    redeemer_user_id: null,
    redeemer_address: null,
    agent_user_id: null,
    seat_id: null,
    approved_scopes: null,
    decided_by: null,
    decided_at: null,
    deny_reason: null,
    expires_at: null,
    created_at: null,
  };
}

describe("activeAssistantStatusRows", () => {
  it("keeps only live non-idle assistants, uses plain labels, and puts review first", () => {
    const rows = activeAssistantStatusRows([
      { seat_id: "seat-working", agent_display_name: "小林", group_status: "added" },
      { seat_id: "seat-blocked", agent_display_name: "Muse", group_status: "added" },
      { seat_id: "seat-review", agent_display_name: "Review", group_status: "added" },
      { seat_id: "seat-removed", agent_display_name: "Removed", group_status: "removed" },
    ], [
      { seatId: "seat-working", workState: "working", updatedAt: "2026-11-29T10:00:00Z" },
      { seatId: "seat-blocked", workState: "blocked", updatedAt: "2026-11-29T10:01:00Z" },
      { seatId: "seat-review", workState: "needs_review", updatedAt: "2026-11-29T09:59:00Z" },
      { seatId: "seat-removed", workState: "working", updatedAt: "2026-11-29T10:02:00Z" },
      { seatId: "seat-idle", workState: "idle", updatedAt: "2026-11-29T10:03:00Z" },
    ]);

    expect(rows.map((row) => [row.label, row.workState])).toEqual([
      ["Review", "needs_review"],
      ["Muse", "blocked"],
      ["小林", "working"],
    ]);
  });
});

describe("streamItemsWithDecisions", () => {
  it("appends decisions after messages without changing message order", () => {
    const items = streamItemsWithDecisions({
      messages: [message("m1", "2026-11-29T10:00:00Z"), message("m2", "2026-11-29T10:01:00Z")],
      requests: [request("r1", "林溪")],
      canDecide: true,
    });

    expect(items.map((item) => item.type)).toEqual(["message", "message", "decision"]);
    expect(items[2]).toMatchObject({ request: expect.objectContaining({ displayName: "林溪" }), canDecide: true });
  });

  it("keeps a syncing decision visible after the pending row disappears", () => {
    const approved = { ...request("r1", "林溪"), status: "approved" };
    const items = streamItemsWithDecisions({
      messages: [], requests: [], canDecide: true, syncingName: "林溪", syncingRequest: approved,
    });

    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({ type: "decision", syncingName: "林溪" });
  });
});

describe("mergeMessagesByCreatedAt", () => {
  it("inserts system join messages at their timeline position", () => {
    const merged = mergeMessagesByCreatedAt([
      message("before", "2026-11-29T10:00:00Z"),
      message("after", "2026-11-29T10:05:00Z"),
    ], [message("joined", "2026-11-29T10:03:00Z")]);

    expect(merged.map((item) => item.id)).toEqual(["before", "joined", "after"]);
  });
});

describe("inspector summaries", () => {
  it("prioritizes decisions, review, blocked, then working", () => {
    const row = { seatId: "seat", label: "小林", workState: "working" as const, updatedAt: null };
    expect(inspectorStatusText({ pendingCount: 2, assistantRows: [row] })).toBe("2 件等你处理");
    expect(inspectorStatusText({ pendingCount: 0, assistantRows: [{ ...row, workState: "needs_review" }, row] })).toBe("1 件待验收");
    expect(inspectorStatusText({ pendingCount: 0, assistantRows: [{ ...row, workState: "blocked" }, row] })).toBe("1 位卡住了");
    expect(inspectorStatusText({ pendingCount: 0, assistantRows: [row] })).toBe("1 位正在干活");
    expect(inspectorStatusText({ pendingCount: 0, assistantRows: [] })).toBeNull();
  });

  it("summarizes checklist state without carrying item text", () => {
    const summary = checklistSummaryFrom([
      { status: "doing" }, { status: "needs_review" }, { status: "done" }, { status: "done" },
    ]);
    expect(summary).toEqual({ total: 4, doing: 1, needsReview: 1, done: 2 });
    expect(checklistSummaryText(summary)).toBe("1 进行中 · 1 等你验收 · 2 已通过");
  });
});
