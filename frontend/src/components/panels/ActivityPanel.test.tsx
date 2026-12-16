// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import fc from "fast-check";
import { ActivityPanel, activityTimelineRow } from "./ActivityPanel";

describe("ActivityPanel plain-language defaults", () => {
  it("does not expose protocol, hub, raw status, or kind jargon in the default filter copy", () => {
    const host = document.createElement("div");
    host.innerHTML = renderToStaticMarkup(<ActivityPanel roomId="room-1" />);
    const text = host.textContent ?? "";

    expect(text).toContain("平台任务/审批");
    expect(text).toContain("加密聊天");
    expect(text).toContain("待审批");
    expect(text).toContain("状态不明");
    expect(text).not.toMatch(/XMTP|Hub|pending|\bok\b|denied|failed|expired|uncertain|按类型 kind/);
  });
});

const rawEntry = {
  id: "private-event", source: "activity", kind: "request_queued", actor_kind: "agent", actor_id: "private-actor",
  app: "calendar", status: "pending", subject_id: "private-subject", stream_seq: 12, created_at: "2026-12-17T09:04:00Z",
  scope: "private-scope", reason: "private-payload", title: "private-title",
};

describe("activity timeline privacy", () => {
  it.each([
    ["request_queued", "请求等待审批"],
    ["task_created", "新建了任务"],
    ["task_updated", "更新了任务"],
    ["task_completed", "任务已完成"],
    ["send_failed", "发送失败"],
  ])("describes %s in plain language", (kind, action) => {
    expect(activityTimelineRow({ ...rawEntry, kind }).action).toBe(action);
  });

  it.each(["__proto__", "constructor", "toString", "private-webhook"])("uses allowlisted fallbacks for %s", (value) => {
    expect(activityTimelineRow({ ...rawEntry, source: value, kind: value, actor_kind: value, app: value, status: value }))
      .toMatchObject({ source: "房间记录", action: "更新了房间活动", actor: "房间成员", app: "其他应用", status: "处理中" });
  });

  it.each([null, "", "private-invalid-time"])("omits a missing or invalid date %j", (created_at) => {
    expect(activityTimelineRow({ ...rawEntry, created_at })).toMatchObject({ time: null, dateTime: null });
  });

  it("keeps only a valid display time", () => {
    expect(activityTimelineRow(rawEntry).dateTime).toBe("2026-12-17T09:04:00.000Z");
  });

  it("does not project raw metadata or identifiers into the row", () => {
    fc.assert(fc.property(fc.uuid(), (secret) => {
      const row = activityTimelineRow({
        ...rawEntry, id: secret, actor_id: secret, subject_id: secret, scope: secret, reason: secret, title: secret,
      });
      expect(JSON.stringify(row)).not.toContain(secret);
      expect(row).toMatchObject({ actor: "助手", app: "日历", status: "待审批", tone: "warn" });
    }), { seed: 182_1500, numRuns: 100 });
  });
});
