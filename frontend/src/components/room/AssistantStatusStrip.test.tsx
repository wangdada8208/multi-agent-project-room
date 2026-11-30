// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AssistantStatusRow } from "../../lib/domain/streamItems";
import { AssistantStatusStrip } from "./AssistantStatusStrip";

function row(seatId: string, label: string, workState: AssistantStatusRow["workState"]): AssistantStatusRow {
  return { seatId, label, workState, updatedAt: null };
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
});
