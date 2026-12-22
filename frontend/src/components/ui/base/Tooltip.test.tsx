// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Tooltip } from "./Tooltip";
import { TooltipProvider } from "./TooltipProvider";

let host: HTMLDivElement | null = null;
let root: Root | null = null;

describe("Tooltip", () => {
  afterEach(() => {
    if (root) act(() => root?.unmount());
    root = null;
    host?.remove();
    host = null;
    vi.useRealTimers();
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("shows its label after the hover delay on focus", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    if (typeof globalThis.ResizeObserver === "undefined") {
      vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    }
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root?.render(
      <Tooltip label="复制链接">
        <button type="button" aria-label="复制链接">复制</button>
      </Tooltip>,
    ));
    const trigger = host?.querySelector<HTMLButtonElement>("button");
    expect(trigger?.textContent).toBe("复制");
    await act(async () => {
      trigger?.focus();
      await vi.advanceTimersByTimeAsync(600);
    });
    await vi.waitFor(() => {
      expect(document.body.querySelector(".pd-tooltip-popup")?.textContent).toBe("复制链接");
    }, { interval: 50, timeout: 2000 });
  });

  it("shares an 80ms intent delay via TooltipProvider and switches immediately between adjacent triggers", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    if (typeof globalThis.ResizeObserver === "undefined") {
      vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    }
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root?.render(
      <TooltipProvider>
        <Tooltip label="第一个提示">
          <button type="button">按钮一</button>
        </Tooltip>
        <Tooltip label="第二个提示">
          <button type="button">按钮二</button>
        </Tooltip>
      </TooltipProvider>,
    ));
    const [first, second] = host.querySelectorAll<HTMLButtonElement>("button");
    await act(async () => {
      first.dispatchEvent(new MouseEvent("pointerenter", { bubbles: true, pointerType: "mouse" } as MouseEventInit));
      first.dispatchEvent(new MouseEvent("mouseenter", { bubbles: false }));
      first.dispatchEvent(new MouseEvent("mousemove", { bubbles: true }));
      await vi.advanceTimersByTimeAsync(40);
    });
    expect(document.body.querySelector(".pd-tooltip-popup")).toBeNull();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });
    expect(document.body.querySelector(".pd-tooltip-popup")?.textContent).toBe("第一个提示");

    await act(async () => {
      first.dispatchEvent(new MouseEvent("pointerleave", { bubbles: true, pointerType: "mouse" } as MouseEventInit));
      first.dispatchEvent(new MouseEvent("mouseleave", { bubbles: false }));
      second.dispatchEvent(new MouseEvent("pointerenter", { bubbles: true, pointerType: "mouse" } as MouseEventInit));
      second.dispatchEvent(new MouseEvent("mouseenter", { bubbles: false }));
      second.dispatchEvent(new MouseEvent("mousemove", { bubbles: true }));
    });
    expect(document.body.querySelector(".pd-tooltip-popup")?.textContent).toBe("第二个提示");
  });
});
