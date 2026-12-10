// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NavDrawer } from "./NavDrawer";

let host: HTMLDivElement | null = null;
let root: Root | null = null;

describe("NavDrawer", () => {
  afterEach(() => {
    if (root) act(() => root?.unmount());
    root = null;
    host?.remove();
    host = null;
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("renders a titled left drawer surface when open", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    if (typeof globalThis.ResizeObserver === "undefined") {
      vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    }
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root?.render(
      <NavDrawer open onOpenChange={() => {}} title="导航菜单">
        <p>抽屉内容</p>
      </NavDrawer>,
    ));
    await vi.waitFor(() => {
      expect(document.body.textContent).toContain("导航菜单");
      expect(document.body.textContent).toContain("抽屉内容");
    });
    expect(document.body.querySelector(".pd-navdrawer__surface")).not.toBeNull();
  });
});
