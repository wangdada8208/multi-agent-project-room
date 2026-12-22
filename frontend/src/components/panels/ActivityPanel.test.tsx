// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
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

describe("ActivityPanel grouped timeline and filter reset", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("groups fetched events under today, yesterday, and earlier headings", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const now = new Date();
    const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 12, 0, 0);
    const earlier = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 5, 12, 0, 0);
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({
      items: [
        { id: "e-today", source: "activity", kind: "task_completed", actor_kind: "agent", app: "hub", status: "ok", created_at: now.toISOString() },
        { id: "e-yest", source: "activity", kind: "request_queued", actor_kind: "human", app: "calendar", status: "pending", created_at: yesterday.toISOString() },
        { id: "e-early", source: "activity", kind: "send_failed", actor_kind: "helper", app: "gmail", status: "failed", created_at: earlier.toISOString() },
      ],
    })));
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      await act(async () => {
        root.render(<ActivityPanel roomId="room-1" />);
        await new Promise((resolve) => window.setTimeout(resolve, 10));
      });
      const headings = [...host.querySelectorAll(".room-activity__day-head h3")].map((el) => el.textContent);
      expect(headings).toEqual(["今天", "昨天", "更早"]);
      expect(host.querySelector(".room-activity__count")?.textContent).toBe("3 条");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("shows a one-click clear-filters button when filters are active and resets them", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ items: [] })));
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      await act(async () => {
        root.render(<ActivityPanel roomId="room-1" />);
        await new Promise((resolve) => window.setTimeout(resolve, 10));
      });
      expect(host.querySelector(".room-activity__clear-btn")).toBeNull();
      const actorInput = host.querySelector<HTMLInputElement>('input[aria-label="按操作方过滤"]')!;
      await act(async () => {
        const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
        setter?.call(actorInput, "小云");
        actorInput.dispatchEvent(new Event("input", { bubbles: true }));
        actorInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      const clearBtn = host.querySelector<HTMLButtonElement>(".room-activity__clear-btn")!;
      expect(clearBtn.textContent).toContain("清空筛选 (1)");
      await act(async () => clearBtn.click());
      expect(actorInput.value).toBe("");
      expect(host.querySelector(".room-activity__clear-btn")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("shows a readable empty message when there are no matching activities", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ items: [] })));
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      await act(async () => {
        root.render(<ActivityPanel roomId="room-1" />);
        await new Promise((resolve) => window.setTimeout(resolve, 10));
      });
      expect(host.textContent).toContain("没有符合条件的活动。");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("renders a danger alert when activity loading fails", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("err", { status: 500 })));
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      await act(async () => {
        root.render(<ActivityPanel roomId="room-1" />);
        await new Promise((resolve) => window.setTimeout(resolve, 10));
      });
      expect(host.querySelector('[role="alert"]')?.textContent).toContain("暂时无法读取活动记录");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});
