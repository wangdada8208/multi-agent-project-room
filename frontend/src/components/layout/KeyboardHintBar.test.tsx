// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { KeyboardHintBar } from "./ShellSidebar";

let container: HTMLDivElement;
let root: Root;

function render() {
  act(() => root.render(<KeyboardHintBar />));
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("KeyboardHintBar", () => {
  it("shows real shortcuts in one dismissible line", () => {
    render();
    expect(container.textContent).toContain("切换");
    expect(container.textContent).toContain("打开命令");
    expect(container.textContent).toContain("查看全部快捷键");
    expect(container.querySelectorAll("kbd").length).toBeGreaterThanOrEqual(3);
  });

  it("dismisses and stays dismissed on remount", () => {
    render();
    const close = container.querySelector<HTMLButtonElement>("button[aria-label='关闭键盘提示']");
    expect(close).not.toBeNull();
    act(() => close?.click());
    expect(container.textContent).toBe("");
    expect(localStorage.getItem("parlor:keyboard-hint-dismissed-v1")).toBe("1");

    act(() => root.render(<KeyboardHintBar />));
    expect(container.textContent).toBe("");
  });

  it("renders arrow key navigation guidance in roomNavigation mode", () => {
    act(() => root.render(<KeyboardHintBar roomNavigation />));
    expect(container.textContent).toContain("选房间");
    expect(container.textContent).toContain("回车进入");
    expect(container.textContent).toContain("↑");
    expect(container.textContent).toContain("↓");
  });

  it("renders assistant shortcut toggle and preserves visibility even if dismissed", () => {
    localStorage.setItem("parlor:keyboard-hint-dismissed-v1", "1");
    const onToggle = vi.fn();
    act(() => root.render(<KeyboardHintBar assistantShortcuts={{ enabled: true, onToggle }} />));
    const toggle = container.querySelector<HTMLButtonElement>("button.pd-kbd-hint__toggle");
    expect(toggle).not.toBeNull();
    expect(toggle?.getAttribute("aria-pressed")).toBe("true");
    expect(container.textContent).toContain("搜助手");
    act(() => toggle?.click());
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("announces disabled single-key shortcuts clearly in plain Chinese", () => {
    act(() => root.render(<KeyboardHintBar assistantShortcuts={{ enabled: false, onToggle: vi.fn() }} />));
    const toggle = container.querySelector<HTMLButtonElement>("button.pd-kbd-hint__toggle");
    expect(toggle?.getAttribute("aria-pressed")).toBe("false");
    expect(container.textContent).toContain("单键快捷键已关闭");
    expect(container.querySelector("[role='note']")).not.toBeNull();
  });

  it("stays functional when localStorage throws", () => {
    const spy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });
    try {
      render();
      const close = container.querySelector<HTMLButtonElement>("button[aria-label='关闭键盘提示']");
      expect(close).not.toBeNull();
      act(() => close?.click());
      expect(container.textContent).toBe("");
    } finally {
      spy.mockRestore();
    }
  });
});
