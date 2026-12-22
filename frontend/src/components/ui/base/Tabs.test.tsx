// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Tabs } from "./Tabs";

let host: HTMLDivElement | null = null;
let root: Root | null = null;

describe("Tabs", () => {
  afterEach(() => {
    if (root) act(() => root?.unmount());
    root = null;
    host?.remove();
    host = null;
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("selects tabs by click with aria-selected state", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    if (typeof globalThis.ResizeObserver === "undefined") {
      vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    }
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root?.render(
      <Tabs.Root defaultValue="one">
        <Tabs.List>
          <Tabs.Tab value="one">第一页</Tabs.Tab>
          <Tabs.Tab value="two">第二页</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="one">内容一</Tabs.Panel>
        <Tabs.Panel value="two">内容二</Tabs.Panel>
      </Tabs.Root>,
    ));
    const tabs = host?.querySelectorAll<HTMLButtonElement>(".pd-tabs__tab");
    expect(host?.querySelector(".pd-tabs__indicator")).not.toBeNull();
    expect(tabs?.[0]?.getAttribute("aria-selected")).toBe("true");
    await act(async () => tabs?.[1]?.click());
    expect(tabs?.[1]?.getAttribute("aria-selected")).toBe("true");
    expect(host?.textContent).toContain("内容二");
  });
});
