import { describe, expect, it } from "vitest";
import type { DisplayMessage } from "./displayMessages";
import type { PendingRequest } from "./pendingRequests";
import {
  acceptanceSummaryFromContent,
  activeAssistantStatusRows,
  assistantRowsWithActivity,
  checklistSummaryFrom,
  checklistSummaryText,
  inspectorStatusText,
  latestAssistantActivities,
  mergeMessagesByCreatedAt,
  redemptionRequestKey,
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


describe("assistant acceptance activity", () => {
  it("keeps only assistant replies and summarizes the first sentence within 60 characters", () => {
    expect(acceptanceSummaryFromContent("第一句完成了。第二句不进入摘要")).toBe("第一句完成了。");
    const long = "这是一段用来验证六十字符截断的助手回复，它包含足够多的汉字，让摘要必须在第六十个字符停止，后面继续增加更多不应该出现在摘要里的汉字和词语。";
    const summary = acceptanceSummaryFromContent(long);
    expect([...summary.replace(/…$/u, "")]).toHaveLength(60);
    expect(summary.endsWith("…")).toBe(true);

    const activities = latestAssistantActivities([
      message("human", "2026-11-29T10:00:00Z"),
      {
        ...message("agent-old", "2026-11-29T10:01:00Z"),
        sender_id: "agent-user-1",
        sender_type: "agent",
        sender_name: "Muse",
        actor: "cloud",
        content: "旧回复。",
      },
      {
        ...message("agent-new", "2026-11-29T10:02:00Z"),
        sender_id: "agent-user-1",
        sender_type: "agent",
        sender_name: "Muse",
        actor: "cloud",
        content: "新回复第一句。\n补充细节不进入摘要",
      },
    ]);

    expect(activities).toHaveLength(1);
    expect(activities[0]).toMatchObject({
      messageId: "agent-new",
      senderId: "agent-user-1",
      senderName: "Muse",
      summary: "新回复第一句。",
    });
  });

  it("enriches rows by precise sender identity and refuses ambiguous duplicate display names", () => {
    const rows = activeAssistantStatusRows([
      { seat_id: "seat-1", agent_display_name: "同名助手", agent_user_id: "agent-user-1", group_status: "added" },
      { seat_id: "seat-2", agent_display_name: "同名助手", agent_user_id: "agent-user-2", group_status: "added" },
    ], [
      { seatId: "seat-1", workState: "needs_review", updatedAt: null },
      { seatId: "seat-2", workState: "blocked", updatedAt: null },
    ]);
    const activities = latestAssistantActivities([
      {
        ...message("m-agent", "2026-11-29T10:02:00Z"),
        sender_id: "agent-user-1",
        sender_type: "agent",
        sender_name: "同名助手",
        actor: "cloud",
        content: "精确身份对应的成果。",
      },
    ]);

    const enriched = assistantRowsWithActivity(rows, activities);
    expect(enriched.find((row) => row.seatId === "seat-1")?.activity?.summary).toBe("精确身份对应的成果。");
    expect(enriched.find((row) => row.seatId === "seat-2")?.activity).toBeUndefined();

    const rowsWithoutIds = rows.map((row) => ({ ...row, identityKeys: [] }));
    expect(assistantRowsWithActivity(rowsWithoutIds, activities).every((row) => !row.activity)).toBe(true);
  });
});

describe("redemption exact matching", () => {
  it("prefers redemption_id as the stable request key", () => {
    const withRedemptionId = { ...request("legacy-id", "林溪"), redemption_id: "redemption-stable-1" };
    expect(redemptionRequestKey(withRedemptionId)).toBe("redemption-stable-1");
    expect(redemptionRequestKey(request("fallback-id", "林溪"))).toBe("fallback-id");
  });

  it("marks only the exact same-name syncing request when redemption identity is available", () => {
    const first = { ...request("r1", "林溪"), redemption_id: "red-1" };
    const second = { ...request("r2", "林溪"), redemption_id: "red-2", status: "approved" };
    const items = streamItemsWithDecisions({
      messages: [],
      requests: [first],
      canDecide: true,
      syncingName: "林溪",
      syncingRequest: second,
    });

    const firstCard = items.find((item) => item.type === "decision" && item.request.id === "r1");
    const secondCard = items.find((item) => item.type === "decision" && item.request.id === "r2");
    expect(firstCard).toMatchObject({ type: "decision" });
    expect(firstCard && "syncingName" in firstCard ? firstCard.syncingName : undefined).toBeUndefined();
    expect(secondCard).toMatchObject({ type: "decision", syncingName: "林溪" });
  });

  it("does not guess between duplicate display names without a stable syncing request", () => {
    const first = { ...request("r1", "林溪"), redemption_id: "red-1" };
    const second = { ...request("r2", "林溪"), redemption_id: "red-2" };
    const items = streamItemsWithDecisions({
      messages: [], requests: [first, second], canDecide: true, syncingName: "林溪",
    });

    expect(items.filter((item) => item.type === "decision" && item.syncingName)).toHaveLength(0);
  });
});
