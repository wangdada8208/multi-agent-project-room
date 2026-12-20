// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ErrorBoundary } from "./ErrorBoundary";

function BrokenComponent(): never {
  throw new Error("测试渲染错误 token=secret alice@example.com 房间正文");
}

describe("ErrorBoundary", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    window.history.pushState({}, "", "/rooms/room-private-id?invite=secret-token");
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    window.history.pushState({}, "", "/");
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function renderBroken() {
    await act(async () => {
      root.render(<ErrorBoundary><BrokenComponent /></ErrorBoundary>);
      await Promise.resolve();
    });
  }

  it("catches a rendering error and shows a plain-language recovery card without raw technical details", async () => {
    await renderBroken();

    expect(host.textContent).toContain("这个页面刚刚遇到了一点小问题");
    expect(host.textContent).toContain("你的草稿和房间内容不会丢");
    expect(host.textContent).toContain("重新加载当前页面");
    expect(host.textContent).toContain("回到房间列表");
    expect(host.textContent).toContain("复制脱敏排错摘要");
    expect(host.querySelector('a.error-boundary__button[href="/home"]')).not.toBeNull();
    expect(host.textContent).not.toContain("测试渲染错误");
    expect(host.textContent).not.toContain("调用栈");
    expect(host.textContent).not.toContain("组件位置");
    expect(host.querySelector("pre")?.textContent).not.toContain("测试渲染错误");
    expect(host.querySelector("details")?.hasAttribute("open")).toBe(false);
  });

  it("copies only the sanitized four-line diagnostic summary", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    await renderBroken();
    const copy = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("复制脱敏排错摘要"));
    expect(copy).toBeDefined();

    await act(async () => {
      copy?.click();
      await Promise.resolve();
    });

    expect(writeText).toHaveBeenCalledTimes(1);
    const copied = String(writeText.mock.calls[0]?.[0] ?? "");
    const lines = copied.split("\n");
    expect(lines).toHaveLength(4);
    expect(lines[0]).toMatch(/^短码：P-[0-9A-Z]{6}$/);
    expect(lines[1]).toMatch(/^时间：\d{4}-\d{2}-\d{2}T/);
    expect(lines[2]).toBe("页面：/rooms/room-private-id");
    expect(lines[3]).toBe("错误类型：Error");
    for (const forbidden of ["测试渲染错误", "secret", "alice@example.com", "房间正文", "token=secret", "invite=secret-token"]) {
      expect(copied).not.toContain(forbidden);
    }
    expect(host.textContent).toContain("已复制脱敏排错摘要。");
  });

  it("redacts shared invite tokens from the reported page path", async () => {
    window.history.pushState({}, "", "/shared/very-secret-invite-token");
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    await renderBroken();
    const copy = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("复制脱敏排错摘要"));

    await act(async () => {
      copy?.click();
      await Promise.resolve();
    });

    const copied = String(writeText.mock.calls[0]?.[0] ?? "");
    expect(copied).toContain("页面：/shared/<已隐藏>");
    expect(copied).not.toContain("very-secret-invite-token");
  });

  it("shows copy failure as a recoverable state", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("clipboard unavailable"));
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    await renderBroken();
    const copy = [...host.querySelectorAll("button")].find((button) => button.textContent?.includes("复制脱敏排错摘要"));

    await act(async () => {
      copy?.click();
      await Promise.resolve();
    });

    expect(host.textContent).toContain("复制未成功，请记下短码。");
  });

  it("renders children normally when nothing throws", () => {
    act(() => root.render(<ErrorBoundary><p>正常内容</p></ErrorBoundary>));
    expect(host.textContent).toContain("正常内容");
    expect(host.textContent).not.toContain("这个页面刚刚遇到了一点小问题");
  });

  it("normalizes non-alphanumeric error names to plain Error in the report", async () => {
    function WeirdError(): never {
      const err = new Error("hidden");
      err.name = "Secret=Token!";
      throw err;
    }
    await act(async () => {
      root.render(<ErrorBoundary><WeirdError /></ErrorBoundary>);
      await Promise.resolve();
    });
    const pre = host.querySelector("pre")?.textContent ?? "";
    expect(pre).toContain("错误类型：Error");
    expect(pre).not.toContain("Secret=Token");
  });

  it("reloads the page when clicking the reload recovery action", async () => {
    const reload = vi.fn();
    const originalLocation = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...originalLocation, pathname: "/rooms/r1", reload },
    });
    try {
      await renderBroken();
      const btn = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("重新加载当前页面"));
      act(() => btn?.click());
      expect(reload).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(window, "location", { configurable: true, value: originalLocation });
    }
  });

  it("never exposes stack traces or engineering jargon in the visible recovery card", async () => {
    await renderBroken();
    const cardText = host.querySelector(".error-boundary__card")?.textContent ?? "";
    expect(cardText).not.toMatch(/at BrokenComponent|stack|XMTP|MCP|WebSocket/iu);
  });

  it("keeps the diagnostic details collapsed by default and opens on click", async () => {
    await renderBroken();
    const details = host.querySelector("details");
    expect(details?.open).toBe(false);
    const summary = host.querySelector("summary");
    expect(summary?.textContent).toBe("查看脱敏排错摘要");
    act(() => { if (details) details.open = true; });
    expect(host.querySelector("pre")?.textContent).toContain("短码：P-");
  });

  it("sets role=alert on main and links heading via aria-labelledby", async () => {
    await renderBroken();
    const main = host.querySelector('main[role="alert"]');
    expect(main).not.toBeNull();
    const section = host.querySelector("section[aria-labelledby='error-boundary-title']");
    expect(section).not.toBeNull();
    expect(host.querySelector("#error-boundary-title")?.textContent).toContain("遇到了一点小问题");
  });

  it("normalizes empty pathname to root in the sanitized report", async () => {
    const originalLocation = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...originalLocation, pathname: "" },
    });
    try {
      await renderBroken();
      expect(host.querySelector("pre")?.textContent).toContain("页面：/");
    } finally {
      Object.defineProperty(window, "location", { configurable: true, value: originalLocation });
    }
  });

  it("keeps ErrorBoundary.css token-pure with 40px desktop / 44px mobile buttons", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const css: unknown = fs.readFileSync("src/components/ErrorBoundary.css", "utf8");
    if (typeof css !== "string") throw new Error("could not read ErrorBoundary.css");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/i);
    expect(css).toMatch(/\.error-boundary__button\s*\{[^}]*min-height:\s*40px/u);
    expect(css).toMatch(/\.error-boundary__button,\s*\.error-boundary__details summary\s*\{[^}]*min-height:\s*44px/u);
    expect(css).toContain("@media (prefers-reduced-motion: reduce)");
  });
});
