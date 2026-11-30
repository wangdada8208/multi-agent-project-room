// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AssistantStatusRow } from "../../lib/domain/streamItems";
import { AssistantStatusStrip } from "./AssistantStatusStrip";

function row(seatId: string, label: string, workState: AssistantStatusRow["workState"]): AssistantStatusRow {
  return { seatId, label, workState, updatedAt: null };
}

function appendRenderedAssistantMessage({ id, name, content, actor = "cloud" }: {
  id: string;
  name: string;
  content: string;
  actor?: "cloud" | "local";
}) {
  const stream = document.createElement("div");
  stream.className = "wb-stream__inner";
  const article = document.createElement("article");
  article.className = `wb-message wb-message--${actor}`;
  article.dataset.messageId = id;
  const contentBox = document.createElement("div");
  contentBox.className = "wb-message__content";
  const header = document.createElement("header");
  const strong = document.createElement("strong");
  strong.textContent = name;
  const time = document.createElement("time");
  time.setAttribute("datetime", "2026-11-29T10:02:00Z");
  header.append(strong, time);
  const markdown = document.createElement("div");
  markdown.className = "wb-markdown";
  const paragraph = document.createElement("p");
  paragraph.textContent = content;
  markdown.append(paragraph);
  contentBox.append(header, markdown);
  article.append(contentBox);
  stream.append(article);
  document.body.append(stream);
  return stream;
}

describe("AssistantStatusStrip", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows at most two assistants and one overflow count", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const rows = [row("a", "小林", "working"), row("b", "Muse", "blocked"), row("c", "Review", "needs_review")];

    try {
      act(() => root.render(<AssistantStatusStrip rows={rows} onSelect={() => {}} />));
      const text = host.textContent ?? "";
      expect(text).toContain("小林");
      expect(text).toContain("正在干活");
      expect(text).toContain("Muse");
      expect(text).toContain("卡住了");
      expect(text).toContain("还有 1 位");
      expect(text).not.toContain("Review");
      expect(host.querySelectorAll(".wb-assistant-strip__row")).toHaveLength(2);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("sends the clicked row to the caller without exposing task details", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const onSelect = vi.fn();
    const review = row("review", "Muse", "needs_review");

    try {
      act(() => root.render(<AssistantStatusStrip rows={[review]} onSelect={onSelect} />));
      const button = host.querySelector<HTMLButtonElement>(".wb-assistant-strip__row");
      expect(button?.textContent).toContain("待验收");
      act(() => button?.click());
      expect(onSelect).toHaveBeenCalledWith(review);
      expect(host.textContent).not.toMatch(/error|query|http|\/tmp|stack/iu);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("disappears when every assistant is idle", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<AssistantStatusStrip rows={[]} onSelect={() => {}} />));
      expect(host.querySelector(".wb-assistant-strip")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("shows the same one-line local assistant result summary derived from rendered plaintext", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const stream = appendRenderedAssistantMessage({ id: "m1", name: "Muse", content: "已经完成初稿。第二句不出现" });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<AssistantStatusStrip rows={[row("review", "Muse", "needs_review")]} onSelect={() => {}} />));
      expect(host.textContent).toContain("已经完成初稿。");
      expect(host.textContent).not.toContain("第二句不出现");
      expect(host.querySelector(".wb-assistant-strip__row")?.getAttribute("aria-label")).toContain("去看验收");
    } finally {
      act(() => root.unmount());
      host.remove();
      stream.remove();
    }
  });

  it("keeps plaintext summaries hidden while the encrypted room is locked", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const stream = appendRenderedAssistantMessage({ id: "m-secret", name: "Muse", content: "这是一句不能出现在锁房态的明文。" });
    const badge = document.createElement("div");
    badge.className = "wb-encryption__badge";
    badge.textContent = "加密未解锁";
    document.body.append(badge);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<AssistantStatusStrip rows={[row("review", "Muse", "needs_review")]} onSelect={() => {}} />));
      expect(host.textContent).toContain("解锁后查看助手成果摘要");
      expect(host.textContent).not.toContain("不能出现在锁房态");
    } finally {
      act(() => root.unmount());
      host.remove();
      stream.remove();
      badge.remove();
    }
  });

});
