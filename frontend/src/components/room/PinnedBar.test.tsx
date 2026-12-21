// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import { PinnedBar } from "./PinnedBar";

function renderPinned(props: Parameters<typeof PinnedBar>[0], run: (host: HTMLDivElement) => void) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  const root = createRoot(host);
  try {
    act(() => root.render(<PinnedBar {...props} />));
    run(host);
  } finally {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  }
}

describe("PinnedBar", () => {
  it("shows a private pin and wires the jump and unpin actions separately", () => {
    const onJump = vi.fn();
    const onUnpin = vi.fn();
    renderPinned({ sender: "小满", excerpt: "验收记录", onJump, onUnpin }, (host) => {
      const region = host.querySelector('[role="region"]');
      expect(region?.getAttribute("aria-label")).toBe("钉在房顶（只对我），只保存在这台设备上，别人看不到。");
      expect(region?.textContent).toContain("小满：验收记录");
      expect(region?.textContent).toContain("仅我可见");
      act(() => region?.querySelector<HTMLButtonElement>(".wb-pinned-bar__jump")?.click());
      expect(onJump).toHaveBeenCalledTimes(1);
      expect(onUnpin).not.toHaveBeenCalled();
      act(() => region?.querySelector<HTMLButtonElement>('[aria-label="取消钉住"]')?.click());
      expect(onUnpin).toHaveBeenCalledTimes(1);
    });
  });

  it("collapses whitespace and newlines into a single clean summary line", () => {
    renderPinned({ sender: "  阿周  ", excerpt: "第一行\n\n   第二行", onJump: vi.fn(), onUnpin: vi.fn() }, (host) => {
      expect(host.querySelector(".wb-pinned-bar__copy")?.textContent).toBe("阿周：第一行 第二行");
    });
  });

  it("truncates excessively long excerpts with an ellipsis", () => {
    renderPinned({ sender: "小林", excerpt: "长".repeat(160), onJump: vi.fn(), onUnpin: vi.fn() }, (host) => {
      const excerptText = host.querySelector(".wb-pinned-bar__excerpt")?.textContent ?? "";
      expect(excerptText.endsWith("…")).toBe(true);
      expect(excerptText.length).toBeLessThan(100);
    });
  });

  it("falls back safely when sender or excerpt is blank", () => {
    renderPinned({ sender: "   ", excerpt: "   ", onJump: vi.fn(), onUnpin: vi.fn() }, (host) => {
      expect(host.querySelector(".wb-pinned-bar__copy")?.textContent).toBe("房间成员：已钉住的消息");
    });
  });

  it("uses no bare hex colors or gradients in PinnedBar.css", async () => {
    const fsSpecifier = ["node", "fs"].join(":");
    const fs = await import(fsSpecifier);
    const proc = (globalThis as { process?: { cwd(): string } }).process;
    if (!proc) throw new Error("missing node process");
    const css: unknown = fs.readFileSync(`${proc.cwd()}/src/components/room/PinnedBar.css`, "utf8");
    if (typeof css !== "string") throw new Error("could not read PinnedBar.css");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/i);
  });

  it("uses crisp Direction C hairline borders, AA tag text, and 44px touch targets", async () => {
    const fsSpecifier = ["node", "fs"].join(":");
    const fs = await import(fsSpecifier);
    const proc = (globalThis as { process?: { cwd(): string } }).process;
    if (!proc) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${proc.cwd()}/src/components/room/PinnedBar.css`, "utf8");
    expect(css).toContain("border: 1px solid var(--border-2)");
    expect(css).toMatch(/\.wb-pinned-bar__tag\s*\{[^}]*color:\s*var\(--text-2\)/u);
    expect(css).toMatch(/\.wb-pinned-bar__unpin\s*\{[^}]*min-height:\s*44px/u);
    expect(css).toContain("prefers-reduced-motion: reduce");
  });
});
