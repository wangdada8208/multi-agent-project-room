// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { completeMobileCommandDeckAction, MobileCommandDeck, type MobileCommandDeckAction } from "./MobileCommandDeck";

let host: HTMLDivElement;
let root: Root;

function action(id: string, label: string, overrides: Partial<MobileCommandDeckAction> = {}): MobileCommandDeckAction {
  return {
    id,
    kind: "decide",
    label,
    hint: `${label} 的说明`,
    onPress: vi.fn(),
    ...overrides,
  };
}

function render(actions: readonly MobileCommandDeckAction[], onParentClick?: () => void) {
  act(() => root.render(<div onClick={onParentClick}><MobileCommandDeck actions={actions} /></div>));
}

function primary() {
  const button = host.querySelector<HTMLButtonElement>(".wb-mobile-command-deck__button");
  expect(button).not.toBeNull();
  return button;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

describe("MobileCommandDeck", () => {
  it("shows the active action, remaining count, and real secondary actions in plain language", () => {
    const onParentClick = vi.fn();
    const first = action("first", "拍板审批", {
      secondary: { label: "成员页", ariaLabel: "打开成员页，查看全部加入申请", onPress: vi.fn() },
    });
    render([first, action("second", "验收成果")], onParentClick);

    expect(host.textContent).toContain("拍板审批");
    expect(host.textContent).toContain("还有 1 件");
    expect(host.textContent).toContain("成员页");
    expect(host.textContent).toContain("下一条");
    expect(primary()?.getAttribute("aria-label")).toBe("拍板审批，拍板审批 的说明，还有 1 件待处理");
    expect(host.querySelector(".wb-mobile-command-deck__count")?.className).toContain("wb-mobile-command-deck__count");

    act(() => primary()?.click());
    expect(first.onPress).toHaveBeenCalledTimes(1);
    expect(onParentClick).not.toHaveBeenCalled();

    const secondary = host.querySelector<HTMLButtonElement>(".wb-mobile-command-deck__secondary");
    act(() => secondary?.click());
    expect(first.secondary?.onPress).toHaveBeenCalledTimes(1);
    expect(onParentClick).not.toHaveBeenCalled();
  });

  it("renders no empty secondary button or menu for a single action", () => {
    render([action("only", "回复消息", { kind: "reply" })]);

    expect(host.textContent).toContain("回复消息");
    expect(host.querySelector(".wb-mobile-command-deck__footer")).toBeNull();
    expect(host.querySelector(".wb-mobile-command-deck__secondary")).toBeNull();
    expect(host.querySelector(".wb-mobile-command-deck__next")).toBeNull();
    expect(host.textContent).not.toContain("下一条");
  });

  it("rotates through the queue and immediately advances when the active item is completed", () => {
    const first = action("first", "第一件事");
    const second = action("second", "第二件事");
    const third = action("third", "第三件事");
    render([first, second, third]);
    expect(host.textContent).toContain("第一件事");

    const next = host.querySelector<HTMLButtonElement>(".wb-mobile-command-deck__next");
    act(() => next?.click());
    expect(host.textContent).toContain("第二件事");
    expect(host.textContent).not.toContain("第一件事");

    act(() => root.render(<div><MobileCommandDeck actions={[first, third]} /></div>));
    expect(host.textContent).toContain("第三件事");
    expect(host.textContent).toContain("还有 1 件");
    expect(host.textContent).not.toContain("第二件事");
  });

  it("returns to the first deferred item after the last visible item", () => {
    render([action("first", "第一件事"), action("second", "第二件事")]);
    const next = host.querySelector<HTMLButtonElement>(".wb-mobile-command-deck__next");

    act(() => next?.click());
    expect(host.textContent).toContain("第二件事");
    act(() => host.querySelector<HTMLButtonElement>(".wb-mobile-command-deck__next")?.click());
    expect(host.textContent).toContain("第一件事");
  });

  it("clears a completed deferral cycle when the last visible action disappears", () => {
    const first = action("first", "第一件事");
    const second = action("second", "第二件事");
    const third = action("third", "回复消息", { kind: "reply" });
    render([first, second, third]);

    act(() => host.querySelector<HTMLButtonElement>(".wb-mobile-command-deck__next")?.click());
    act(() => host.querySelector<HTMLButtonElement>(".wb-mobile-command-deck__next")?.click());
    expect(host.textContent).toContain("回复消息");

    act(() => root.render(<div><MobileCommandDeck actions={[first, second]} /></div>));
    expect(host.textContent).toContain("第一件事");

    act(() => root.render(<div><MobileCommandDeck actions={[second, third]} /></div>));
    expect(host.textContent).toContain("第二件事");
    expect(host.textContent).not.toContain("回复消息 的说明");
  });

  it("clears a pending completion restore timer when the deck unmounts", () => {
    vi.useFakeTimers();
    try {
      render([action("first", "第一件事")]);
      const baselineTimers = vi.getTimerCount();
      act(() => completeMobileCommandDeckAction("first"));
      expect(vi.getTimerCount()).toBe(baselineTimers + 1);

      act(() => root.render(null));
      expect(vi.getTimerCount()).toBe(baselineTimers);
    } finally {
      vi.useRealTimers();
    }
  });

  it("renders nothing when the queue is empty", () => {
    render([]);
    expect(host.querySelector(".wb-mobile-command-deck")).toBeNull();
  });
});
