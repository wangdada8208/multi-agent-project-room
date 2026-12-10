// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { ShellTopbarSlot } from "./ShellTopbar";

it("renders the chrome slot with page actions and a drawer trigger", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("matchMedia", vi.fn(() => ({
    matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  })));
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  const openDrawer = vi.fn();
  try {
    act(() => root.render(<ShellTopbarSlot title="房间" subtitle="我的工作台" onOpenNav={openDrawer}
      actions={<><button>创建</button><button className="pd-topbar__secondary">设置</button></>} />));
    const chrome = host.querySelector("header > .pd-topbar__body[data-glass-scope=chrome]");
    expect(chrome?.textContent).toContain("房间");
    expect(chrome?.textContent).toContain("我的工作台");
    expect(chrome?.querySelectorAll("button")).toHaveLength(3);
    act(() => chrome?.querySelector<HTMLButtonElement>('button[aria-label="打开导航"]')?.click());
    expect(openDrawer).toHaveBeenCalledOnce();
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});
