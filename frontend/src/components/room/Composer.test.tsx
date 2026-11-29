// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Composer } from "./Composer";

function typeText(input: HTMLTextAreaElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
  if (!setter) throw new Error("Missing textarea value setter");
  act(() => {
    setter.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

describe("Composer adaptive height", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("grows with multiline content and caps at 160px with internal scrolling", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={() => true} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      if (!input) throw new Error("Missing composer textarea");
      let measuredHeight = 96;
      Object.defineProperty(input, "scrollHeight", { configurable: true, get: () => measuredHeight });

      typeText(input, "第一行\n第二行\n第三行");
      expect(input.style.height).toBe("96px");
      expect(input.style.overflowY).toBe("hidden");

      measuredHeight = 220;
      typeText(input, "第一行\n第二行\n第三行\n第四行\n第五行\n第六行\n第七行\n第八行");
      expect(input.style.height).toBe("160px");
      expect(input.style.overflowY).toBe("auto");
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});

describe("Composer send state", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("moves from empty to ready to sending and resets after a successful send", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    let finishSend: ((value: boolean) => void) | undefined;
    const send = vi.fn(() => new Promise<boolean>((resolve) => { finishSend = resolve; }));

    try {
      act(() => root.render(<Composer disabled={false} onlineAgents={[]} onSend={send} />));
      const input = host.querySelector<HTMLTextAreaElement>("textarea");
      const button = host.querySelector<HTMLButtonElement>(".wb-send");
      if (!input || !button) throw new Error("Missing composer controls");

      expect(button.dataset.state).toBe("empty");
      expect(button.disabled).toBe(true);

      typeText(input, "请总结这条讨论");
      expect(button.dataset.state).toBe("ready");
      expect(button.disabled).toBe(false);

      act(() => button.click());
      expect(send).toHaveBeenCalledWith("请总结这条讨论", "human");
      expect(button.dataset.state).toBe("sending");
      expect(button.getAttribute("aria-busy")).toBe("true");
      expect(button.querySelector(".wb-send__spinner")).not.toBeNull();
      expect(button.disabled).toBe(true);

      await act(async () => {
        finishSend?.(true);
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(input.value).toBe("");
      expect(button.dataset.state).toBe("empty");
      expect(button.querySelector(".wb-send__spinner")).toBeNull();
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });
});
