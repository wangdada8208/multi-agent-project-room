// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { ShellNavButton, ShellTopbar, ShellTopbarSlot } from "./ShellTopbar";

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

it("omits subtitle and actions nodes when not provided", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  try {
    act(() => root.render(<ShellTopbar title="发布冲刺" />));
    expect(host.querySelector(".pd-topbar__title")?.textContent).toBe("发布冲刺");
    expect(host.querySelector(".pd-topbar__subtitle")).toBeNull();
    expect(host.querySelector(".pd-topbar__actions")).toBeNull();
    expect(host.querySelector(".pd-topbar__nav")).toBeNull();
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});

it("prefers custom navButton over fallback onOpenNav trigger", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  const fallback = vi.fn();
  try {
    act(() => root.render(
      <ShellTopbar title="房间" onOpenNav={fallback} navButton={<button type="button" data-custom-nav>自定义</button>} />,
    ));
    expect(host.querySelector("[data-custom-nav]")).not.toBeNull();
    expect(host.querySelector(".pd-topbar__nav")).toBeNull();
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});

it("exposes dialog popup semantics and aria-expanded on ShellNavButton", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  try {
    act(() => root.render(<ShellNavButton open onClick={vi.fn()} />));
    const button = host.querySelector<HTMLButtonElement>("button.pd-topbar__nav");
    expect(button?.getAttribute("aria-haspopup")).toBe("dialog");
    expect(button?.getAttribute("aria-expanded")).toBe("true");
    expect(button?.getAttribute("aria-label")).toBe("打开导航");
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});

it("renders very long Chinese titles inside the truncatable title wrapper", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  const longTitle = "超长房间标题用于检验手机端单层顶栏截断与零横向溢出表现";
  try {
    act(() => root.render(<ShellTopbar title={longTitle} subtitle="端到端加密" />));
    const titleEl = host.querySelector(".pd-topbar__titles > .pd-topbar__title");
    expect(titleEl?.textContent).toBe(longTitle);
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});

it("forwards click handler cleanly on ShellNavButton when closed", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.body.appendChild(document.createElement("div"));
  const root = createRoot(host);
  const onClick = vi.fn();
  try {
    act(() => root.render(<ShellNavButton open={false} onClick={onClick} />));
    const button = host.querySelector<HTMLButtonElement>("button.pd-topbar__nav");
    expect(button?.getAttribute("aria-expanded")).toBe("false");
    act(() => button?.click());
    expect(onClick).toHaveBeenCalledTimes(1);
  } finally {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  }
});
