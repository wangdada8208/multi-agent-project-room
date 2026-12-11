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
});
