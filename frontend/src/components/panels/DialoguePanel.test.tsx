// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DialoguePanel } from "./DialoguePanel";

vi.mock("../../lib/api", () => ({
  apiFetch: vi.fn(),
}));

import { apiFetch } from "../../lib/api";

describe("DialoguePanel accessible form labels", () => {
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
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  function labelForText(text: string): HTMLLabelElement {
    const label = [...host.querySelectorAll<HTMLLabelElement>("label")]
      .find((candidate) => candidate.textContent?.includes(text));
    if (!label) throw new Error(`missing label containing "${text}"`);
    return label;
  }

  it("binds all four setup controls to their visible labels via htmlFor/id", () => {
    act(() => {
      root.render(<DialoguePanel roomId="room-1" onlineAgents={["架构助手", "测试助手"]} />);
    });

    for (const labelText of ["对话主题", "发起方", "参与方", "最大轮数"]) {
      const label = labelForText(labelText);
      expect(label.htmlFor).toBeTruthy();
      const control = document.getElementById(label.htmlFor);
      expect(control).not.toBeNull();
      expect(host.contains(control)).toBe(true);
      expect(label.control).toBe(control);
    }
  });

  it("binds the human opinion injection input to its visible label while dialogue is active", async () => {
    vi.mocked(apiFetch).mockResolvedValue({
      ok: true,
      json: async () => ({ result: { dialogue_id: "dlg-1", max_turns: 6 } }),
    } as Response);

    act(() => {
      root.render(<DialoguePanel roomId="room-1" onlineAgents={["架构助手", "测试助手"]} />);
    });

    const topicLabel = labelForText("对话主题");
    const topicInput = topicLabel.control as HTMLInputElement;
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
    await act(async () => {
      setter?.call(topicInput, "设计登录页面方案");
      topicInput.dispatchEvent(new Event("input", { bubbles: true }));
    });

    const startBtn = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.includes("自动运行对话"));
    expect(startBtn).toBeDefined();
    await act(async () => startBtn?.click());

    await vi.waitFor(() => {
      expect(host.textContent).toContain("补充我的意见");
    });

    const injectLabel = labelForText("补充我的意见");
    expect(injectLabel.htmlFor).toBeTruthy();
    const injectInput = document.getElementById(injectLabel.htmlFor) as HTMLInputElement | null;
    expect(injectInput).not.toBeNull();
    expect(host.contains(injectInput)).toBe(true);
    expect(injectLabel.control).toBe(injectInput);
  });
});
