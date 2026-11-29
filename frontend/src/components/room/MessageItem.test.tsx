// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { MessageItem } from "./MessageItem";

function fixture(content = "纯文本 **不解析**"): DisplayMessage {
  return {
    id: "m1",
    room_id: "room-1",
    sender_id: "agent-1",
    sender_type: "agent",
    sender_name: "助手",
    content,
    msg_type: "text",
    created_at: "2026-11-29T10:00:00.000Z",
    actor: "local",
    sourceSubtitle: "电脑端 Agent",
  };
}

function pointerEvent(type: string, x: number, y: number) {
  const event = new Event(type, { bubbles: true, cancelable: true });
  Object.defineProperties(event, {
    pointerType: { value: "touch" },
    clientX: { value: x },
    clientY: { value: y },
  });
  return event;
}

describe("MessageItem copy action", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("copies the plain message text and shows copied feedback for 1.5 seconds", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText } });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const content = "纯文本 **不解析**";

    try {
      act(() => root.render(<MessageItem message={fixture(content)} />));
      const button = host.querySelector<HTMLButtonElement>('button[aria-label="复制消息"]');
      if (!button) throw new Error("Missing message copy button");

      await act(async () => {
        button.click();
        await Promise.resolve();
      });
      expect(writeText).toHaveBeenCalledWith(content);
      expect(button.textContent).toContain("已复制");

      act(() => vi.advanceTimersByTime(1499));
      expect(button.textContent).toContain("已复制");
      act(() => vi.advanceTimersByTime(1));
      expect(button.textContent).toContain("复制");
      expect(button.textContent).not.toContain("已复制");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("opens the action row after a light touch on the message body", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<MessageItem message={fixture()} />));
      const article = host.querySelector("article");
      if (!article) throw new Error("Missing message article");
      act(() => article.dispatchEvent(pointerEvent("pointerdown", 24, 24)));
      act(() => article.dispatchEvent(pointerEvent("pointerup", 25, 25)));

      expect(article.className).toContain("wb-message--actions-open");
      expect(host.querySelector('button[aria-label="复制消息"]')).not.toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });
});
