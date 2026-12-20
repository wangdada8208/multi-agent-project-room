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

    expect(text).toContain("常去的地方");
    expect(text).toContain("换房间");
    expect(text).toContain("在页面里移动");
    expect(text).toContain("F6 / Shift + F6");
    expect(text).toContain("在左栏、页面中间和右栏之间移动");
    expect(text).toContain("在房间里");
    expect(text).toContain("处理审批");
    expect(text).toContain("G 然后 H");
    expect(text).toContain("回到房间首页");
    expect(text).toContain("G 然后 P");
    expect(text).toContain("G 然后 A");
    expect(text).toContain("G 然后 U");
    expect(text).toContain("J 或 ]");
    expect(text).toContain("K 或 [");
    expect(text).toContain("Alt + ↓");
    expect(text).toContain("在左栏选房间");
    expect(text).toContain("⌘ / Ctrl + K");
    expect(text).toContain("Alt + M");
    expect(text).toContain("J 或 ↓");
    expect(text).toContain("K 或 ↑");
    expect(text).toContain("同意当前选中的申请");
    expect(text).toContain("先看拒绝后果，再确认拒绝");
    expect(text).toContain("打字时，换房间和页面跳转的按键会暂停");
  });

  it("shows sending and inserting a new line as distinct key combinations", () => {
    render();
    const room = [...host.querySelectorAll("section")].find((group) => group.querySelector("h3")?.textContent === "在房间里");
    expect(room).toBeDefined();
    const shortcuts = new Map([...room?.querySelectorAll("li") ?? []].map((row) => [
      row.querySelector("kbd")?.textContent,
      row.querySelector("span")?.textContent,
    ]));
    expect(shortcuts.get("Enter")).toBe("发送消息");
    expect(shortcuts.get("Shift + Enter")).toBe("换一行");
    expect(shortcuts.get("@")).toBe("写消息时选一位助手");
    expect(shortcuts.get("Esc")).toBe("关掉当前弹窗");
  });

  it.each([
    ["常去的地方", "/", "在首页找房间"],
    ["在房间里", "/", "查看房间里能做的事"],
    ["查找助手", "/", "在助手页搜索"],
  ])("describes / in the context of %s", (title, key, description) => {
    render();
    const group = [...host.querySelectorAll("section")].find((section) => section.querySelector("h3")?.textContent === title);
    const row = [...(group?.querySelectorAll("li") ?? [])].find((item) => item.querySelector("kbd")?.textContent === key);
    expect(row?.querySelector("span")?.textContent).toBe(description);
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

    expect(source).toMatch(/@media \(max-width: 640px\)[\s\S]*\.shortcut-help \.shortcut-help__item\s*\{[^}]*min-height:\s*44px/);
    expect(source).toContain(".shortcut-help__groups");
    expect(source).toContain(".shortcut-help__close");
  });

  it("renders nothing while closed", () => {
    render(false);
    expect(host.querySelector('[role="dialog"]')).toBeNull();
  });

  it("filters shortcuts by query and updates the count badge", () => {
    render();
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索快捷键"]');
    expect(input).not.toBeNull();
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, "发送消息");
      input?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(host.querySelector(".shortcut-help__count")?.textContent).toContain("1 /");
    expect(host.querySelectorAll(".shortcut-help__item")).toHaveLength(1);
    expect(host.textContent).toContain("Enter");
  });

  it("shows an empty state with a reset button when nothing matches", () => {
    render();
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索快捷键"]');
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, "完全不存在");
      input?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(host.textContent).toContain("没有找到匹配的快捷键");
    const reset = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === "显示全部快捷键");
    act(() => reset?.click());
    expect(host.querySelectorAll(".shortcut-help__item").length).toBeGreaterThan(10);
  });

  it("switches platform modifier caps between both, Mac, and Windows/Linux", () => {
    render();
    const macBtn = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === "Mac ⌘");
    const winBtn = [...host.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === "Windows / Linux");
    act(() => macBtn?.click());
    expect(host.textContent).toContain("⌘ + K");
    expect(host.textContent).not.toContain("⌘ / Ctrl + K");

    act(() => winBtn?.click());
    expect(host.textContent).toContain("Ctrl + K");
    expect(host.textContent).not.toContain("⌘ + K");
  });

  it("uses token-based CSS with zero bare hex or gradients", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const source: unknown = fs.readFileSync("src/components/ShortcutHelpModal.css", "utf8");
    if (typeof source !== "string") throw new Error("could not read ShortcutHelpModal.css");
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(source).not.toMatch(/linear-gradient|radial-gradient/i);
  });

  it("clears the search input via the inline clear button and restores the total count", () => {
    render();
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索快捷键"]');
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, "发送消息");
      input?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(host.querySelector(".shortcut-help__count")?.textContent).toContain("1 /");
    const clearBtn = host.querySelector<HTMLButtonElement>('button[aria-label="清空搜索"]');
    expect(clearBtn).not.toBeNull();
    act(() => clearBtn?.click());
    expect(host.querySelector(".shortcut-help__count")?.textContent).toContain("共 ");
    expect(host.querySelectorAll(".shortcut-help__item").length).toBeGreaterThan(15);
  });

  it("filters shortcuts by group title in plain Chinese", () => {
    render();
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索快捷键"]');
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, "处理审批");
      input?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const sections = host.querySelectorAll("section");
    expect(sections).toHaveLength(1);
    expect(sections[0]?.querySelector("h3")?.textContent).toBe("处理审批");
  });

  it("updates aria-pressed on platform toggles and switches back to dual mode", () => {
    render();
    const buttons = [...host.querySelectorAll<HTMLButtonElement>(".shortcut-help__platform-btn")];
    const [bothBtn, macBtn, winBtn] = buttons;
    expect(bothBtn?.getAttribute("aria-pressed")).toBe("true");
    act(() => macBtn?.click());
    expect(macBtn?.getAttribute("aria-pressed")).toBe("true");
    expect(bothBtn?.getAttribute("aria-pressed")).toBe("false");
    expect(host.textContent).toContain("⌥ + ↓");
    act(() => winBtn?.click());
    expect(winBtn?.getAttribute("aria-pressed")).toBe("true");
    expect(host.textContent).toContain("Alt + ↓");
    act(() => bothBtn?.click());
    expect(host.textContent).toContain("⌘ / Ctrl + K");
  });

  it("renders tactile keycap spans while preserving screen-reader text", () => {
    render();
    const cap = host.querySelector(".shortcut-help__cap");
    expect(cap).not.toBeNull();
    const kbd = [...host.querySelectorAll("kbd")].find((el) => el.textContent === "Shift + Enter");
    expect(kbd).toBeDefined();
    expect(kbd?.querySelectorAll(".shortcut-help__cap")).toHaveLength(2);
  });

  it("resets the filter query automatically after closing and reopening", () => {
    const onClose = vi.fn();
    act(() => root.render(<ShortcutHelpModal open onClose={onClose} />));
    const input = host.querySelector<HTMLInputElement>('input[aria-label="搜索快捷键"]');
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, "发送消息");
      input?.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(host.querySelectorAll(".shortcut-help__item")).toHaveLength(1);
    act(() => root.render(<ShortcutHelpModal open={false} onClose={onClose} />));
    act(() => root.render(<ShortcutHelpModal open onClose={onClose} />));
    expect(host.querySelectorAll(".shortcut-help__item").length).toBeGreaterThan(15);
  });

  it("uses crisp 1px Direction C borders and 2px keycap bottoms in CSS", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const css: unknown = fs.readFileSync("src/components/ShortcutHelpModal.css", "utf8");
    if (typeof css !== "string") throw new Error("could not read ShortcutHelpModal.css");
    expect(css).toMatch(/\.shortcut-help__group\s*\{[^}]*border:\s*1px solid var\(--border-1\)/u);
    expect(css).toMatch(/\.shortcut-help__cap\s*\{[^}]*border-bottom-width:\s*2px/u);
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)/u);
  });
});
