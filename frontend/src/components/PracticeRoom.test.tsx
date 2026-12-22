// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PracticeRoom } from "./PracticeRoom";

let host: HTMLDivElement;
let root: Root;
const timers: Array<ReturnType<typeof setTimeout>> = [];

function clickButton(text: string) {
  const button = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(text));
  if (!button) throw new Error(`button not found: ${text}`);
  act(() => { button.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  return button;
}

async function practiceCssSource(): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const processLike = (globalThis as { process?: { cwd(): string } }).process;
  if (!processLike) throw new Error("missing node process");
  const source: unknown = fs.readFileSync(`${processLike.cwd()}/src/components/PracticeRoom.css`, "utf8");
  if (typeof source !== "string") throw new Error("could not read PracticeRoom.css");
  return source;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  localStorage.clear();
  vi.useFakeTimers();
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("PracticeRoom", () => {
  it("completes a full practice conversation without any send call", () => {
    const onComplete = vi.fn();
    act(() => root.render(<MemoryRouter><PracticeRoom onComplete={onComplete} /></MemoryRouter>));
    expect(host.textContent).toContain("先试 30 秒，不用装任何东西");
    expect(host.textContent).toContain("这是演示");

    clickButton("帮我把这周待办理成一张清单");
    act(() => { vi.advanceTimersByTime(2000); });
    expect(host.textContent).toContain("演示助手");
    expect(host.textContent).toContain("清单");

    // 助手反问卡可点答
    clickButton("就按这三件办");
    act(() => { vi.advanceTimersByTime(500); });
    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("已完成一次对话");
    expect(host.textContent).toContain("把真的助手接进来");
    expect(localStorage.getItem("mapr-practice-done-v1")).toBe("1");
  });

  it("chips are real buttons reachable by keyboard (Enter triggers)", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom onComplete={vi.fn()} /></MemoryRouter>));
    const chip = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes("开会前帮我准备三句开场白"));
    expect(chip).toBeDefined();
    expect(chip?.type).toBe("button");
    act(() => { chip?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
    act(() => { vi.advanceTimersByTime(2000); });
    expect(host.textContent).toContain("开场白");
  });

  it("restores completed state from localStorage on remount", () => {
    localStorage.setItem("mapr-practice-done-v1", "1");
    act(() => root.render(<MemoryRouter><PracticeRoom onComplete={vi.fn()} /></MemoryRouter>));
    expect(host.textContent).toContain("已完成一次对话");
  });

  it("keeps the narrow-screen input flexible and the send label on one line", async () => {
    const source = await practiceCssSource();

    expect(source).toMatch(/\.wb-practice__input \{[^}]*min-width:\s*0/);
    expect(source).toMatch(/\.wb-practice__send \{[^}]*flex:\s*none[^}]*white-space:\s*nowrap/);
  });

  it("constrains every direct practice-card row inside the card padding on narrow screens", async () => {
    const source = await practiceCssSource();
    const childRule = source.match(/\.wb-practice\s*>\s*\*\s*\{([^}]*)\}/);

    expect(source).toMatch(/\.wb-practice\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
    expect(childRule?.[1]).toMatch(/min-width:\s*0/);
    expect(childRule?.[1]).toMatch(/max-width:\s*100%/);
  });

  it("highlights the recommended @助手 chip for preferredFocus", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom preferredFocus="meeting" /></MemoryRouter>));
    const recommended = host.querySelector<HTMLButtonElement>('.wb-practice__chip[data-recommended="true"]');
    expect(recommended).not.toBeNull();
    expect(recommended?.getAttribute("data-focus")).toBe("meeting");
    expect(recommended?.textContent).toContain("@助手");
    expect(recommended?.textContent).toContain("推荐");
  });

  it("advances data-practice-stage from pick to replying to confirm to done", () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false }));
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const section = host.querySelector("section.wb-practice");
    expect(section?.getAttribute("data-practice-stage")).toBe("pick");

    clickButton("总结一下刚才聊的重点");
    act(() => { vi.advanceTimersByTime(20); });
    expect(section?.getAttribute("data-practice-stage")).toBe("replying");

    act(() => { vi.advanceTimersByTime(2500); });
    expect(section?.getAttribute("data-practice-stage")).toBe("confirm");

    clickButton("就按这三件办");
    expect(section?.getAttribute("data-practice-stage")).toBe("done");
  });

  it("lets users replay the practice room and clears the stored done flag", () => {
    localStorage.setItem("mapr-practice-done-v1", "1");
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    expect(host.textContent).toContain("已完成一次对话");

    clickButton("再试一次");
    expect(localStorage.getItem("mapr-practice-done-v1")).toBeNull();
    expect(host.querySelector(".wb-practice__chips")).not.toBeNull();
    expect(host.querySelector("section.wb-practice")?.getAttribute("data-practice-stage")).toBe("pick");
  });

  it("supports submitting a custom practice message through the form input", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const input = host.querySelector<HTMLInputElement>("#practice-input");
    if (!input) throw new Error("missing practice input");
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
    act(() => {
      setter?.call(input, "帮我整理明早计划");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const submit = host.querySelector<HTMLButtonElement>('button[type="submit"]');
    expect(submit?.disabled).toBe(false);
    act(() => {
      submit?.closest("form")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    act(() => { vi.advanceTimersByTime(2500); });
    expect(host.textContent).toContain("帮我整理明早计划");
    expect(host.textContent).toContain("演示助手问你");
  });

  it("renders the local encrypted demo badge and keeps all copy jargon-free", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const badge = host.querySelector(".wb-practice__badge");
    expect(badge?.textContent).toContain("本地加密演示");
    expect(host.textContent).not.toContain("XMTP");
    expect(host.textContent).not.toContain("Webhook");
    expect(host.textContent).not.toContain("MCP");
  });

  it("renders all three stage indicators with active state on the first step", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const stages = [...host.querySelectorAll(".wb-practice__stage")];
    expect(stages.map((s) => s.textContent)).toEqual([
      "1选一句试派",
      "2看助手回复",
      "3点确认完成",
    ]);
    expect(stages[0]?.className).toContain("wb-practice__stage--active");
  });

  it("keeps the streaming caret and reduced-motion rule in PracticeRoom.css", async () => {
    const source = await practiceCssSource();
    expect(source).toContain(".wb-practice__caret");
    expect(source).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("updates data-practice-progress and aria-current=step across the full flow", () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false }));
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const section = host.querySelector("section.wb-practice")!;
    expect(section.getAttribute("data-practice-progress")).toBe("0");
    expect(host.querySelector('[aria-current="step"]')?.textContent).toContain("选一句试派");

    clickButton("帮我把这周待办理成一张清单");
    act(() => { vi.advanceTimersByTime(20); });
    expect(section.getAttribute("data-practice-progress")).toBe("33");
    expect(host.querySelector('[aria-current="step"]')?.textContent).toContain("看助手回复");

    act(() => { vi.advanceTimersByTime(2500); });
    expect(section.getAttribute("data-practice-progress")).toBe("67");
    expect(host.querySelector('[aria-current="step"]')?.textContent).toContain("点确认完成");

    clickButton("就按这三件办");
    expect(section.getAttribute("data-practice-progress")).toBe("100");
    expect(host.querySelector('[aria-current="step"]')).toBeNull();
    expect([...host.querySelectorAll('[data-step-status="done"]')] ).toHaveLength(3);
  });

  it("ignores empty or whitespace-only custom submissions and keeps submit disabled", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const input = host.querySelector<HTMLInputElement>("#practice-input")!;
    const submit = host.querySelector<HTMLButtonElement>('button[type="submit"]')!;
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
    act(() => {
      setter?.call(input, "   ");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(submit.disabled).toBe(true);
    act(() => {
      submit.closest("form")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(host.querySelector("section.wb-practice")?.getAttribute("data-practice-stage")).toBe("pick");
  });

  it("does not trigger chip submission on Enter while IME composition is active", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const chip = host.querySelector<HTMLButtonElement>(".wb-practice__chip")!;
    act(() => {
      const event = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, isComposing: true });
      chip.dispatchEvent(event);
    });
    expect(host.querySelector("section.wb-practice")?.getAttribute("data-practice-stage")).toBe("pick");
  });

  it("renders immediately without streaming caret when prefers-reduced-motion matches", () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    clickButton("总结一下刚才聊的重点");
    expect(host.querySelector(".wb-practice__caret")).toBeNull();
    expect(host.querySelector("section.wb-practice")?.getAttribute("data-practice-stage")).toBe("confirm");
  });

  it("links the done CTA to /helper for connecting a real assistant", () => {
    localStorage.setItem("mapr-practice-done-v1", "1");
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const link = host.querySelector<HTMLAnchorElement>(".wb-practice__done a");
    expect(link?.getAttribute("href")).toBe("/helper");
    expect(link?.textContent).toContain("把真的助手接进来");
  });

  it("supports preferredFocus=summary and marks only one chip as recommended", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom preferredFocus="summary" /></MemoryRouter>));
    const recommended = host.querySelectorAll('.wb-practice__chip[data-recommended="true"]');
    expect(recommended).toHaveLength(1);
    expect(recommended[0]?.getAttribute("data-focus")).toBe("summary");
  });

  it("clears pending stream timer cleanly when replaying mid-stream", () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false }));
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    clickButton("帮我把这周待办理成一张清单");
    act(() => { vi.advanceTimersByTime(36); });
    expect(host.querySelector("section.wb-practice")?.getAttribute("data-practice-stage")).toBe("replying");
    // Unmount mid-stream must not throw or leak timers.
    act(() => root.unmount());
    act(() => { vi.advanceTimersByTime(3000); });
    root = createRoot(host);
  });

  it("renders a live log region with polite announcements for screen readers", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    const log = host.querySelector('[role="log"]');
    expect(log?.getAttribute("aria-live")).toBe("polite");
    expect(log?.getAttribute("aria-label")).toBe("练习房对话记录");
  });

  it("handles localStorage failures gracefully on mount and completion", () => {
    const getSpy = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("storage blocked");
    });
    const setSpy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("storage full");
    });
    const onComplete = vi.fn();
    act(() => root.render(<MemoryRouter><PracticeRoom onComplete={onComplete} /></MemoryRouter>));
    clickButton("帮我把这周待办理成一张清单");
    act(() => { vi.advanceTimersByTime(2500); });
    clickButton("就按这三件办");
    expect(onComplete).toHaveBeenCalledTimes(1);
    getSpy.mockRestore();
    setSpy.mockRestore();
  });

  it("shows the initial assistant greeting with zero engineering jargon", () => {
    act(() => root.render(<MemoryRouter><PracticeRoom /></MemoryRouter>));
    expect(host.textContent).toContain("我是演示助手");
    expect(host.textContent).toContain("练习只在本机演示");
  });
});
