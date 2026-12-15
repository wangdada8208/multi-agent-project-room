// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { COMPOSER_COMMAND_ACTIONS } from "../../lib/domain/composerCommands";
import { ComposerCommandMenu, composerCommandOptionId } from "./ComposerCommandMenu";

afterEach(() => {
  vi.unstubAllGlobals();
});

it("renders plain-Chinese actions as listbox options with the active option linked by id", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  const choose = vi.fn();

  try {
    act(() => root.render(<ComposerCommandMenu id="menu" items={COMPOSER_COMMAND_ACTIONS} activeId="search" onChoose={choose} />));
    expect(host.querySelector('[role="listbox"]')?.getAttribute("aria-label")).toBe("可用动作");
    expect([...host.querySelectorAll('[role="option"]')].map((item) => item.textContent)).toEqual([
      expect.stringContaining("记为待办"),
      expect.stringContaining("搜索聊天"),
      expect.stringContaining("邀请成员或助手"),
      expect.stringContaining("立即锁定"),
      expect.stringContaining("切换交办模式"),
    ]);
    expect(document.getElementById(composerCommandOptionId("menu", "search"))?.getAttribute("aria-selected")).toBe("true");
    expect(host.querySelector("footer")?.textContent).toBe("↑↓ 选择 · Enter 确认 · Esc 关闭");
    expect(host.querySelector('[role="listbox"] footer')).toBeNull();
    expect(host.textContent).not.toMatch(/slash|command|intent|protocol|XMTP|payload|token|RPC|WebSocket/iu);

    const lock = [...host.querySelectorAll<HTMLButtonElement>('[role="option"]')]
      .find((item) => item.textContent?.includes("立即锁定"));
    act(() => lock?.click());
    expect(choose).toHaveBeenCalledWith(expect.objectContaining({ id: "lock", insertText: "/锁定" }));
  } finally {
    act(() => root.unmount());
    host.remove();
  }
});
