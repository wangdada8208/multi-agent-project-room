// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Tooltip } from "./Tooltip";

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
});
