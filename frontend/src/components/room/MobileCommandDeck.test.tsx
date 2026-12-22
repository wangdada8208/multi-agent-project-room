// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fc from "fast-check";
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
    expect(host.textContent).not.toMatch(/XMTP|SHA256|blob|AES|payload|stack|http/iu);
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

  it("keeps one plain-language active action across the fixed-seed queue regression", () => {
    fc.assert(fc.property(
      fc.array(fc.constantFrom("验收成果", "查看卡住助手", "解锁房间", "回复消息"), { minLength: 1, maxLength: 4 }),
      (labels) => {
        render(labels.map((label, index) => action(`fixed-${index}`, label)));
        expect(host.querySelectorAll(".wb-mobile-command-deck__button")).toHaveLength(1);
        expect(host.textContent).not.toMatch(/XMTP|SHA256|blob|AES|payload|stack|http/iu);
      },
    ), { seed: 175_301, numRuns: 12 });
  });

  it("keeps the paper deck shell and mobile touch floors in the fixed regression contract", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const source = fs.readFileSync(`${processLike.cwd()}/src/components/room/MobileCommandDeck.tsx`, "utf8");
    const css = fs.readFileSync(`${processLike.cwd()}/src/components/room/MobileCommandDeck.css`, "utf8");
    expect(source).not.toContain("<Glass");
    expect(css).not.toContain("wb-mobile-command-deck__glass");
    expect(css).toContain("background: var(--bg-surface)");
    expect(css).toContain("border: 1px solid var(--border-2)");
    expect(css).toMatch(/\.wb-mobile-command-deck__button\s*\{[^}]*min-height:\s*56px/u);
    expect(css).toMatch(/\.wb-mobile-command-deck__secondary,[\s\S]*?min-height:\s*44px/u);
  });

  it("renders nothing when the queue is empty", () => {
    render([]);
    expect(host.querySelector(".wb-mobile-command-deck")).toBeNull();
  });

  it("deduplicates repeated command IDs in the queue count", () => {
    render([action("dup", "重复事项"), action("dup", "重复事项副本"), action("other", "另一件事")]);
    expect(host.textContent).toContain("重复事项");
    expect(host.textContent).toContain("还有 1 件");
  });

  it("sets semantic data-action attribute for unlock, blocked, and review states", () => {
    for (const kind of ["unlock", "blocked", "review"] as const) {
      render([action(`k-${kind}`, `动作-${kind}`, { kind })]);
      expect(host.querySelector(".wb-mobile-command-deck")?.getAttribute("data-action")).toBe(kind);
    }
  });

  it("hides a completed item immediately via completeMobileCommandDeckAction", () => {
    render([action("done-1", "待完成"), action("next-1", "下一项")]);
    expect(host.textContent).toContain("待完成");
    act(() => completeMobileCommandDeckAction("done-1"));
    expect(host.textContent).toContain("下一项");
    expect(host.textContent).not.toContain("待完成");
  });

  it("ignores blank or empty IDs passed to completeMobileCommandDeckAction", () => {
    render([action("keep-1", "保留事项")]);
    act(() => completeMobileCommandDeckAction(""));
    expect(host.textContent).toContain("保留事项");
  });

  it("keeps MobileCommandDeck CSS free of raw hex, gradients, and preserves reduced-motion guard", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/MobileCommandDeck.css`, "utf8");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/u);
    expect(css).toContain("prefers-reduced-motion: reduce");
    expect(css).toContain("var(--jade)");
    expect(css).toContain("var(--attn)");
  });

  it("removes inset top-edge colored shadows that bleed green fringes above the primary button", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/MobileCommandDeck.css`, "utf8");
    expect(css).not.toContain("inset 0 2px 0 var(--jade)");
    expect(css).not.toContain("inset 0 2px 0 var(--attn)");
    expect(css).toContain("overflow: hidden;");
    expect(css).toContain("background-clip: padding-box;");
  });

  it("uses concentric inner border radius var(--r-sm) on buttons inside var(--r-xl) card", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/MobileCommandDeck.css`, "utf8");
    expect(css).toMatch(/\.wb-mobile-command-deck__button\s*\{[^}]*border-radius:\s*var\(--r-sm\)/u);
    expect(css).toMatch(/\.wb-mobile-command-deck__secondary,\s*\.wb-mobile-command-deck__next\s*\{[^}]*border-radius:\s*var\(--r-sm\)/u);
  });

  it("renders semantic plain-language meta tag on the paper surface for non-reply kinds", () => {
    render([action("rev", "验收改动", { kind: "review" })]);
    expect(host.querySelector(".wb-mobile-command-deck__meta--jade")?.textContent).toContain("待验收");

    render([action("blk", "处理卡住", { kind: "blocked" })]);
    expect(host.querySelector(".wb-mobile-command-deck__meta--attn")?.textContent).toContain("需要处理");

    render([action("dec", "拍板审批", { kind: "decide" })]);
    expect(host.querySelector(".wb-mobile-command-deck__meta--attn")?.textContent).toContain("等你拍板");

    render([action("unl", "解锁房间", { kind: "unlock" })]);
    expect(host.querySelector(".wb-mobile-command-deck__meta--jade")?.textContent).toContain("已加密");
  });

  it("omits the semantic meta strip for neutral reply actions", () => {
    render([action("rep", "回复消息", { kind: "reply" })]);
    expect(host.querySelector(".wb-mobile-command-deck__meta")).toBeNull();
  });
});
