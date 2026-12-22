// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CopyButton } from "./CopyButton";

async function readCss(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error(`could not read ${path}`);
  return source;
}

describe("CopyButton", () => {
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("locks width via data-sizer and cross-fades Copy and Check icons in a single slot", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(window.navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });

    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    try {
      act(() => {
        root.render(<CopyButton text="hello" label="复制" />);
      });

      const button = host.querySelector<HTMLButtonElement>("button.copy-btn")!;
      expect(button.textContent).toBe("复制");
      expect(button.querySelector(".copy-btn__icon-copy")).not.toBeNull();
      expect(button.querySelector(".copy-btn__icon-check")).not.toBeNull();
      const textSlot = button.querySelector<HTMLElement>(".copy-btn__text")!;
      expect(textSlot.dataset.sizer).toBe("重试复制");

      await act(async () => {
        button.click();
        await Promise.resolve();
      });

      expect(writeText).toHaveBeenCalledWith("hello");
      expect(button.classList.contains("copied")).toBe(true);
      expect(button.textContent).toBe("已复制");
      expect(textSlot.dataset.sizer).toBe("重试复制");
      expect(button.querySelector(".copy-btn__icon-copy")).not.toBeNull();
      expect(button.querySelector(".copy-btn__icon-check")).not.toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("uses the custom label as sizer when longer than fallback labels and respects disabled", () => {
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    try {
      act(() => {
        root.render(<CopyButton text="cmd" label="复制备用命令" disabled />);
      });
      const button = host.querySelector<HTMLButtonElement>("button.copy-btn")!;
      expect(button.disabled).toBe(true);
      expect(button.querySelector<HTMLElement>(".copy-btn__text")?.dataset.sizer).toBe("复制备用命令");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("defines width-lock, press scale, instant focus-visible, hover gating, and reduced-motion rules in AppShell.css", async () => {
    const css = await readCss("./layout/AppShell.css");
    expect(css).toContain(".copy-btn__text::after");
    expect(css).toContain("content: attr(data-sizer);");
    expect(css).toContain(".copy-btn:active:not(:disabled)");
    expect(css).toContain(".copy-btn:focus-visible");
    expect(css).toContain("@media (hover: hover)");
    expect(css).toContain("@media (prefers-reduced-motion: reduce)");
  });
});
