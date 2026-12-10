// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ShortcutHelpModal } from "./ShortcutHelpModal";

describe("ShortcutHelpModal", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    document.body.innerHTML = "";
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function render(open = true, onClose = vi.fn()) {
    act(() => root.render(<ShortcutHelpModal open={open} onClose={onClose} />));
    return onClose;
  }

  it("lists every shortcut in plain Chinese groups", () => {
    render();
    const text = host.textContent ?? "";

    expect(text).toContain("全局跳转");
    expect(text).toContain("快速切房");
    expect(text).toContain("分区导航");
    expect(text).toContain("F6 / Shift + F6");
    expect(text).toContain("在左栏、主区和面板区之间移动");
    expect(text).toContain("房内指挥");
    expect(text).toContain("审批分诊");
    expect(text).toContain("G 然后 H");
    expect(text).toContain("回到房间首页");
    expect(text).toContain("G 然后 P");
    expect(text).toContain("G 然后 A");
    expect(text).toContain("G 然后 U");
    expect(text).toContain("J 或 ]");
    expect(text).toContain("K 或 [");
    expect(text).toContain("Alt + ↓");
    expect(text).toContain("左栏里 ↑ / ↓");
    expect(text).toContain("⌘ / Ctrl + K");
    expect(text).toContain("Alt + M");
    expect(text).toContain("审批页里 J 或 ↓");
    expect(text).toContain("审批页里 K 或 ↑");
    expect(text).toContain("审批页里 A");
    expect(text).toContain("审批页里 R");
    expect(text).toContain("正在打字或中文输入过程中");
  });

  it("avoids engineering jargon in the visible copy", () => {
    render();
    const text = host.textContent ?? "";

    expect(text).not.toMatch(/cache|hook|storage|fanout|RPC|WebSocket|query|api|前端|后端|缓存|接口|请求去重/iu);
  });

  it("closes from the button and the backdrop", () => {
    const onClose = render();
    const closeButton = host.querySelector<HTMLButtonElement>('button[aria-label="关闭快捷键帮助"]');
    expect(closeButton).not.toBeNull();
    act(() => closeButton?.click());
    expect(onClose).toHaveBeenCalledTimes(1);

    const scrim = host.querySelector<HTMLElement>(".lg-dialog-scrim");
    expect(scrim).not.toBeNull();
    act(() => {
      scrim?.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("restores focus to the control that opened it", () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return <>
        <button type="button" onClick={() => setOpen(true)}>打开快捷键</button>
        <ShortcutHelpModal open={open} onClose={() => setOpen(false)} />
      </>;
    }
    act(() => root.render(<Harness />));
    const opener = host.querySelector<HTMLButtonElement>("button");
    if (!opener) throw new Error("missing opener");
    opener.focus();
    act(() => opener.click());
    expect(document.activeElement).toBe(host.querySelector('button[aria-label="关闭快捷键帮助"]'));

    act(() => (document.activeElement as HTMLButtonElement).click());

    expect(document.activeElement).toBe(opener);
  });


  it("keeps shortcut rows at least 44px tall for narrow touch screens", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const source: unknown = fs.readFileSync("src/components/ShortcutHelpModal.css", "utf8");
    if (typeof source !== "string") throw new Error("could not read ShortcutHelpModal.css");

    expect(source).toMatch(/\.shortcut-help \.shortcut-help__item\{[^}]*min-height:44px/);
    expect(source).toContain(".shortcut-help__groups");
    expect(source).toContain(".shortcut-help__close");
  });

  it("renders nothing while closed", () => {
    render(false);
    expect(host.querySelector('[role="dialog"]')).toBeNull();
  });
});
