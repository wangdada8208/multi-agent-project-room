// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LogRow } from "./LogRow";

let host: HTMLDivElement | null = null;
let root: Root | null = null;

describe("LogRow", () => {
  afterEach(() => {
    if (root) act(() => root?.unmount());
    root = null;
    host?.remove();
    host = null;
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("renders state, title and subtitle, and expands its body", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    if (typeof globalThis.ResizeObserver === "undefined") {
      vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    }
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root?.render(
      <LogRow state="done" title="已完成整理" subtitle="3 个步骤">
        <p>展开详情内容</p>
      </LogRow>,
    ));
    expect(host?.querySelector('.pd-logrow[data-state="done"]')).not.toBeNull();
    expect(host?.textContent).toContain("已完成整理");
    expect(host?.textContent).toContain("3 个步骤");
    const trigger = host?.querySelector<HTMLButtonElement>(".pd-collapsible__trigger");
    await act(async () => trigger?.click());
    expect(host?.textContent).toContain("展开详情内容");
  });
});
