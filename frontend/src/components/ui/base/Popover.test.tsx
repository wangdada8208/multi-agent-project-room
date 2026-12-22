// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Popover } from "./Popover";

let host: HTMLDivElement | null = null;
let root: Root | null = null;

describe("Popover", () => {
  afterEach(() => {
    if (root) act(() => root?.unmount());
    root = null;
    host?.remove();
    host = null;
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("opens its content from the trigger and closes on Escape", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    if (typeof globalThis.ResizeObserver === "undefined") {
      vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    }
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root?.render(
      <Popover trigger={<button type="button">打开菜单</button>} title="菜单标题">
        <p>弹层内容</p>
      </Popover>,
    ));
    const trigger = host?.querySelector<HTMLButtonElement>("button");
    expect(trigger?.textContent).toBe("打开菜单");
    await act(async () => trigger?.click());
    await vi.waitFor(() => {
      expect(document.body.textContent).toContain("弹层内容");
    });
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    await vi.waitFor(() => {
      expect(document.body.textContent).not.toContain("弹层内容");
    });
  });
});
