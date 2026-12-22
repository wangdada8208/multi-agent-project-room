// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as uiGeneration from "../lib/ui-generation/ui-generation";
import { HelperIntroDemo } from "./HelperIntroDemo";

let container: HTMLDivElement;
let root: Root;

function installMatchMedia(matches: boolean) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: (query: string) => ({
      matches,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
}

function mountDemo() {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root.render(<HelperIntroDemo />));
}

function unmountDemo() {
  act(() => root.unmount());
  container.remove();
}

function buttonByText(text: string): HTMLButtonElement {
  const button = Array.from(container.querySelectorAll("button")).find((item) => item.textContent?.includes(text));
  expect(button, `missing button ${text}`).toBeTruthy();
  return button as HTMLButtonElement;
}

function activeStepLabel() {
  return container.querySelector('[aria-current="step"]')?.textContent ?? "";
}

describe("HelperIntroDemo", () => {
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    installMatchMedia(false);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("用白话讲清发现、配对和协作，不出现协议或工程缩写", () => {
    mountDemo();
    try {
      expect(container.textContent).toContain("找到电脑上的助手");
      expect(container.textContent).toContain("Claude Code");
      expect(container.textContent).toContain("Codex");
      expect(container.textContent).toContain("Gemini CLI");
      expect(container.textContent).toContain("项目讨论");
      expect(container.textContent).not.toMatch(/XMTP|MCP|Webhook|Hub|0x|vault/iu);
      expect(activeStepLabel()).toContain("发现");
      expect(buttonByText("暂停演示")).toBeTruthy();
    } finally {
      unmountDemo();
    }
  });

  it("自动前进，也能暂停和继续", async () => {
    vi.useFakeTimers();
    mountDemo();
    try {
      await act(async () => vi.advanceTimersByTimeAsync(4200));
      expect(activeStepLabel()).toContain("配对");

      act(() => buttonByText("暂停演示").click());
      await act(async () => vi.advanceTimersByTimeAsync(12000));
      expect(activeStepLabel()).toContain("配对");

      act(() => buttonByText("播放演示").click());
      await act(async () => vi.advanceTimersByTimeAsync(3600));
      expect(activeStepLabel()).toContain("协作");
    } finally {
      unmountDemo();
    }
  });

  it("观众点选步骤后停止自动播放", async () => {
    vi.useFakeTimers();
    mountDemo();
    try {
      act(() => buttonByText("协作").click());
      expect(activeStepLabel()).toContain("协作");
      expect(container.textContent).toContain("在房间里一起协作");
      await act(async () => vi.advanceTimersByTimeAsync(15000));
      expect(activeStepLabel()).toContain("协作");
    } finally {
      unmountDemo();
    }
  });

  it("系统要求减弱动态时，直接显示可读的最终结果", () => {
    installMatchMedia(true);
    mountDemo();
    try {
      expect(activeStepLabel()).toContain("协作");
      expect(container.textContent).toContain("在房间里一起协作");
      expect(container.textContent).toContain("已按系统设置直接显示最终结果");
      expect(Array.from(container.querySelectorAll("button")).some((button) => button.textContent?.includes("播放演示"))).toBe(false);
    } finally {
      unmountDemo();
    }
  });

  it("wraps back to discover step after completing collaborate timer", async () => {
    vi.useFakeTimers();
    mountDemo();
    try {
      await act(async () => vi.advanceTimersByTimeAsync(4200));
      expect(activeStepLabel()).toContain("配对");
      await act(async () => vi.advanceTimersByTimeAsync(3600));
      expect(activeStepLabel()).toContain("协作");
      await act(async () => vi.advanceTimersByTimeAsync(5200));
      expect(activeStepLabel()).toContain("发现");
    } finally {
      unmountDemo();
    }
  });

  it("updates member count from 2 to 5 when entering collaborate step", () => {
    mountDemo();
    try {
      expect(container.textContent).toContain("加密房间 · 2 位成员");
      act(() => buttonByText("协作").click());
      expect(container.textContent).toContain("加密房间 · 5 位成员");
      expect(container.textContent).toContain("3 位助手已加入");
    } finally {
      unmountDemo();
    }
  });

  it("renders discover and pair scene states with crisp data-step attributes", () => {
    mountDemo();
    try {
      expect(container.querySelector('.helper-intro__scene[data-step="discover"]')).not.toBeNull();
      act(() => buttonByText("配对").click());
      expect(container.querySelector('.helper-intro__scene[data-step="pair"]')).not.toBeNull();
      expect(container.textContent).toContain("正在配对");
    } finally {
      unmountDemo();
    }
  });

  it("keeps HelperIntroDemo.css token-pure with Direction C semantic status colors", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const css: unknown = fs.readFileSync("src/components/HelperIntroDemo.css", "utf8");
    if (typeof css !== "string") throw new Error("could not read HelperIntroDemo.css");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/i);
    expect(css).toContain('data-step="pair"] .helper-intro__assistant-status { color: var(--attn); }');
    expect(css).toContain('data-step="collaborate"] .helper-intro__assistant-status { color: var(--jade); }');
    expect(css).toContain("min-height: 44px;");
  });

  it("runs scan on DevicePane during discover while playing and cancels on pause, step exit, or unmount", async () => {
    const cancel = vi.fn();
    const scanSpy = vi.spyOn(uiGeneration, "scan").mockImplementation((el) => ({
      finished: Promise.resolve(el as Element),
      cancel,
      element: el as Element,
    }));

    mountDemo();
    try {
      await act(async () => {
        await Promise.resolve();
      });
      expect(scanSpy).toHaveBeenCalledTimes(1);
      expect(scanSpy).toHaveBeenCalledWith(container.querySelector(".helper-intro__device"));

      act(() => buttonByText("暂停演示").click());
      expect(cancel).toHaveBeenCalledTimes(1);

      act(() => buttonByText("播放演示").click());
      await act(async () => {
        await Promise.resolve();
      });
      expect(scanSpy).toHaveBeenCalledTimes(2);

      act(() => buttonByText("配对").click());
      expect(cancel).toHaveBeenCalledTimes(2);
    } finally {
      unmountDemo();
    }
  });

  it("skips scan when prefers-reduced-motion is enabled", async () => {
    const scanSpy = vi.spyOn(uiGeneration, "scan").mockImplementation((el) => ({
      finished: Promise.resolve(el as Element),
      cancel: vi.fn(),
      element: el as Element,
    }));
    installMatchMedia(true);
    mountDemo();
    try {
      await act(async () => {
        await Promise.resolve();
      });
      expect(scanSpy).not.toHaveBeenCalled();
    } finally {
      unmountDemo();
    }
  });
});
