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

  it("closes with Escape while focus stays inside the warm paper drawer", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    if (typeof globalThis.ResizeObserver === "undefined") {
      vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    }
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    const onOpenChange = vi.fn();
    act(() => root?.render(
      <NavDrawer open onOpenChange={onOpenChange} title="导航菜单">
        <button type="button">房间列表</button>
      </NavDrawer>,
    ));

    await vi.waitFor(() => {
      expect(document.body.querySelector(".pd-navdrawer__surface")).not.toBeNull();
    });
    const surface = document.body.querySelector<HTMLElement>(".pd-navdrawer__surface");
    expect(surface?.className).toContain("pd-navdrawer__content");
    expect(document.body.querySelector(".lg-glass")).toBeNull();
    await vi.waitFor(() => {
      expect(surface?.contains(document.activeElement)).toBe(true);
    });

    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    });
    await vi.waitFor(() => {
      expect(onOpenChange).toHaveBeenCalledWith(false);
    });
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

  it("does not render drawer content while closed", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root?.render(
      <NavDrawer open={false} onOpenChange={() => {}} title="隐藏菜单">
        <p>不可见</p>
      </NavDrawer>,
    ));
    expect(document.body.querySelector(".pd-navdrawer__surface")).toBeNull();
  });
});
