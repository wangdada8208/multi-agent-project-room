// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Button, type ButtonProps } from "./Button";

let container: HTMLDivElement;
let root: Root;

function renderButton(props: ButtonProps) {
  act(() => {
    root.render(<Button {...props}>保存新密码</Button>);
  });
  const button = container.querySelector<HTMLButtonElement>("button");
  if (!button) throw new Error("missing button");
  return button;
}

describe("Button async states and width-locked overlays", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("keeps backward-compatible loading={true} behavior without flashing a spinner before 150ms", () => {
    const btn = renderButton({ loading: true });
    expect(btn.disabled).toBe(true);
    expect(btn.getAttribute("aria-busy")).toBe("true");
    expect(btn.dataset.phase).toBe("pending-quiet");
    expect(btn.querySelector(".ui-spinner")).toBeNull();
    expect(btn.querySelector(".ui-button__label")?.textContent).toBe("保存新密码");

    // Completes fast (< 150ms): never flashes spinner.
    act(() => {
      vi.advanceTimersByTime(100);
    });
    expect(btn.querySelector(".ui-spinner")).toBeNull();

    renderButton({ loading: false });
    expect(btn.disabled).toBe(false);
    expect(btn.dataset.phase).toBe("idle");
    expect(btn.querySelector(".ui-spinner")).toBeNull();
  });

  it("shows the spinner after 150ms and holds it for at least 300ms before transitioning to success", () => {
    const btn = renderButton({ status: "loading", loadingLabel: "正在保存…", successLabel: "已保存" });
    expect(btn.textContent).toContain("正在保存…");
    expect(btn.querySelector(".ui-spinner")).toBeNull();

    // Advance past spinnerDelayMs (150ms)
    act(() => {
      vi.advanceTimersByTime(150);
    });
    expect(btn.dataset.phase).toBe("spinner");
    expect(btn.querySelector(".ui-spinner")).not.toBeNull();
    expect(btn.querySelector(".ui-button__label")?.getAttribute("aria-hidden")).toBe("true");

    // Request finishes 50ms after spinner appeared: must hold spinner for remaining 250ms
    act(() => {
      vi.advanceTimersByTime(50);
    });
    renderButton({ status: "success", successLabel: "已保存" });
    expect(btn.dataset.phase).toBe("spinner");
    expect(btn.querySelector(".ui-spinner")).not.toBeNull();
    expect(btn.querySelector(".t-success-check")).toBeNull();

    // Advance 249ms -> still holding spinner
    act(() => {
      vi.advanceTimersByTime(249);
    });
    expect(btn.dataset.phase).toBe("spinner");

    // Advance final 1ms -> transitions to stroke-drawn success check
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(btn.dataset.phase).toBe("success");
    expect(btn.querySelector(".ui-spinner")).toBeNull();
    const checkPath = btn.querySelector<SVGPathElement>(".t-success-check__path");
    expect(checkPath).not.toBeNull();
    expect(Number(checkPath?.getAttribute("stroke-dasharray"))).toBeGreaterThan(0);
    expect(checkPath?.getAttribute("style")).toBeNull();
    expect(btn.textContent).toContain("已保存");

    // After successHoldMs (1200ms) -> returns cleanly to idle
    act(() => {
      vi.advanceTimersByTime(1200);
    });
    expect(btn.dataset.phase).toBe("idle");
    expect(btn.querySelector(".t-success-check")).toBeNull();
  });

  it("measures SVG path length via getTotalLength() when available", () => {
    const original = SVGElement.prototype;
    const spy = vi.fn(() => 18.4);
    Object.defineProperty(original, "getTotalLength", {
      configurable: true,
      value: spy,
    });
    try {
      const btn = renderButton({ status: "success" });
      const checkPath = btn.querySelector<SVGPathElement>(".t-success-check__path");
      expect(spy).toHaveBeenCalled();
      expect(checkPath?.getAttribute("stroke-dasharray")).toBe("20");
      expect(checkPath?.getAttribute("stroke-dashoffset")).toBe("20");
    } finally {
      delete (original as unknown as Record<string, unknown>).getTotalLength;
    }
  });
});
