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
});
