// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ActionCardData } from "../../lib/domain/actionCards";
import { AssistantActionCard } from "./AssistantActionCard";

let host: HTMLDivElement;
let root: Root;

const sampleCard: ActionCardData = {
  title: "整理发布前核对",
  summary: "正在复核深浅色对比度",
  status: "running",
  steps: [
    { id: "s1", label: "核对文案与标题", status: "done", detail: "全部使用白话中文" },
    { id: "s2", label: "复核深浅色对比度", status: "running" },
    { id: "s3", label: "等待你的最终确认", status: "pending" },
  ],
};

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

describe("AssistantActionCard", () => {
  it("renders as a compact collapsed single-line card by default", () => {
    act(() => root.render(<AssistantActionCard card={sampleCard} />));
    const card = host.querySelector<HTMLElement>('[data-stream-kind="action-card"]');
    const toggle = host.querySelector<HTMLButtonElement>(".wb-action-card__summary");

    expect(card?.dataset.status).toBe("running");
    expect(toggle?.getAttribute("aria-expanded")).toBe("false");
    expect(toggle?.textContent).toContain("整理发布前核对");
    expect(toggle?.textContent).toContain("正在复核深浅色对比度");
    expect(toggle?.textContent).toContain("进行中 · 第 2/3 步");
    const panel = host.querySelector<HTMLElement>(".wb-action-card__panel");
    expect(panel?.dataset.open).toBe("false");
    expect(panel?.getAttribute("aria-hidden")).toBe("true");
  });

  it("expands and collapses step details cleanly with synced aria-controls", () => {
    act(() => root.render(<AssistantActionCard card={sampleCard} />));
    const toggle = host.querySelector<HTMLButtonElement>(".wb-action-card__summary");
    if (!toggle) throw new Error("Missing action card toggle");

    act(() => toggle.click());
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    const panel = host.querySelector<HTMLElement>(`#${toggle.getAttribute("aria-controls")}`);
    expect(panel?.dataset.open).toBe("true");
    expect(panel?.querySelectorAll(".wb-action-card__step")).toHaveLength(3);
    expect(panel?.textContent).toContain("全部使用白话中文");
    expect(panel?.textContent).toContain("已完成");
    expect(panel?.textContent).toContain("进行中");
    expect(panel?.textContent).toContain("待处理");

    act(() => toggle.click());
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(panel?.dataset.open).toBe("false");
    expect(panel?.getAttribute("aria-hidden")).toBe("true");
  });

  it("respects defaultOpen and shows done status badge", () => {
    const doneCard: ActionCardData = {
      title: "完成核对",
      summary: "所有项已通过",
      status: "done",
      steps: [
        { id: "1", label: "步骤一", status: "done" },
        { id: "2", label: "步骤二", status: "done" },
      ],
    };
    act(() => root.render(<AssistantActionCard card={doneCard} defaultOpen />));
    expect(host.querySelector(".wb-action-card__summary")?.getAttribute("aria-expanded")).toBe("true");
    expect(host.querySelector(".wb-action-card__badge--done")?.textContent).toContain("已完成 · 2/2 步");
  });

  it("shows attention state badge and step highlight clearly", () => {
    const attentionCard: ActionCardData = {
      title: "需要你确认",
      summary: "有 1 处改动需要点头",
      status: "attention",
      steps: [
        { id: "1", label: "读取变更", status: "done" },
        { id: "2", label: "确认删除旧记录", status: "attention" },
      ],
    };
    act(() => root.render(<AssistantActionCard card={attentionCard} defaultOpen />));
    expect(host.querySelector(".wb-action-card--attention")).not.toBeNull();
    expect(host.querySelector(".wb-action-card__badge--attention")?.textContent).toContain("需你留意 · 1 项待确认");
    expect(host.querySelector('[data-step-status="attention"]')?.textContent).toContain("确认删除旧记录");
  });

  it("clips long raw detail logs by default and toggles full visibility on click", () => {
    const detail = Array.from({ length: 12 }, (_, idx) => `记录第 ${idx + 1} 行`).join("\n");
    act(() => root.render(<AssistantActionCard card={{ ...sampleCard, rawDetail: detail }} defaultOpen />));

    const pre = host.querySelector<HTMLElement>(".wb-action-card__detail");
    const more = host.querySelector<HTMLButtonElement>(".wb-action-card__detail-toggle");
    expect(pre?.textContent).toContain("记录第 8 行");
    expect(pre?.textContent).not.toContain("记录第 9 行");
    expect(more?.textContent).toBe("展开其余 4 行");
    expect(more?.getAttribute("aria-expanded")).toBe("false");

    act(() => more?.click());
    expect(pre?.textContent).toContain("记录第 12 行");
    expect(more?.textContent).toBe("收起多余记录");
    expect(more?.getAttribute("aria-expanded")).toBe("true");

    act(() => more?.click());
    expect(pre?.textContent).not.toContain("记录第 9 行");
  });

  it("omits expand button when raw detail fits within maxDetailLines", () => {
    act(() => root.render(<AssistantActionCard card={{ ...sampleCard, rawDetail: "简短记录 1\n简短记录 2" }} defaultOpen />));
    expect(host.querySelector(".wb-action-card__detail")?.textContent).toContain("简短记录 2");
    expect(host.querySelector(".wb-action-card__detail-toggle")).toBeNull();
  });

  it("renders raw detail strictly as escaped text nodes without HTML injection", () => {
    const xss = "<img src=x onerror=alert(1)><script>alert(2)</script>";
    act(() => root.render(<AssistantActionCard card={{ ...sampleCard, rawDetail: xss }} defaultOpen />));
    expect(host.querySelector("img")).toBeNull();
    expect(host.querySelector("script")).toBeNull();
    expect(host.querySelector(".wb-action-card__detail")?.textContent).toContain(xss);
  });

  it("keeps zero inline style attributes for strict production CSP", () => {
    act(() => root.render(<AssistantActionCard card={{ ...sampleCard, rawDetail: "ok" }} defaultOpen />));
    expect(host.querySelectorAll("[style]")).toHaveLength(0);
  });

  it("applies semantic status modifier classes for running, done, attention and pending cards", () => {
    for (const status of ["running", "done", "attention", "pending"] as const) {
      act(() => root.render(<AssistantActionCard card={{ ...sampleCard, status }} />));
      const section = host.querySelector<HTMLElement>('[data-stream-kind="action-card"]');
      expect(section?.classList.contains(`wb-action-card--${status}`)).toBe(true);
      expect(host.querySelectorAll("[style]")).toHaveLength(0);
    }
  });

  it("includes plain Chinese status and count summary in the accessible region label", () => {
    act(() => root.render(<AssistantActionCard card={sampleCard} />));
    const label = host.querySelector('[data-stream-kind="action-card"]')?.getAttribute("aria-label") ?? "";
    expect(label).toContain("整理发布前核对");
    expect(label).toContain("进行中");
    expect(label).toContain("第 2/3 步");
  });
});
