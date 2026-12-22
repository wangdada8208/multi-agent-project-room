// @vitest-environment jsdom
import fc from "fast-check";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "../__properties__/propertyTestUtils";
import { OnboardingView, parseInviteLinkTarget, type OnboardingProgress } from "./OnboardingPage";

function progress(overrides: Partial<OnboardingProgress> = {}): OnboardingProgress {
  return {
    roomCount: 0,
    hasAgentSeat: false,
    hasInvitedMember: false,
    isLoading: false,
    allComplete: false,
    firstRoomId: null,
    ...overrides,
  };
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function renderOnboarding(options: {
  progress?: OnboardingProgress;
  onStartTemplate?: () => void;
  onDismiss?: () => void;
} = {}) {
  await act(async () => {
    root.render(
      <MemoryRouter>
        <OnboardingView
          embedded
          progress={options.progress ?? progress()}
          onStartTemplate={options.onStartTemplate}
          onDismiss={options.onDismiss}
        />
      </MemoryRouter>,
    );
  });
}

function buttonByText(text: string): HTMLButtonElement {
  const button = [...container.querySelectorAll<HTMLButtonElement>("button")]
    .find((candidate) => candidate.textContent?.trim() === text);
  if (!button) throw new Error(`找不到按钮「${text}」`);
  return button;
}

function setInputValue(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

describe("Q06 empty onboarding", () => {
  it("keeps one primary template action and one secondary invite action without the prompt picker", async () => {
    const onStartTemplate = vi.fn();
    await renderOnboarding({ onStartTemplate });

    const primary = [...container.querySelectorAll<HTMLButtonElement>(".wb-onb .ui-button--primary")];
    const secondary = [...container.querySelectorAll<HTMLButtonElement>(".wb-onb .ui-button--secondary")];
    expect(primary.map((button) => button.textContent?.trim())).toEqual(["用模板开第一个房间"]);
    expect(secondary.map((button) => button.textContent?.trim())).toEqual(["粘贴邀请链接加入"]);
    expect(container.querySelector(".agent-prompt-setup")).toBeNull();
    expect(container.querySelector(".wb-onb-choice")).toBeNull();
    expect(container.textContent).not.toContain("先接入一个云端 Agent");
    expect(container.textContent).not.toContain("智能助手");

    await act(async () => buttonByText("用模板开第一个房间").click());
    expect(onStartTemplate).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem("mapr-onboarded")).toBeNull();
  });

  it("does not write the legacy graduation flag when the invite path is used", async () => {
    await renderOnboarding();
    const input = container.querySelector<HTMLInputElement>('input[aria-label="粘贴邀请链接"]');
    if (!input) throw new Error("missing invite input");
    await act(async () => {
      setInputValue(input, "https://hub.example/rooms/room-1?invite=abc");
    });
    await act(async () => buttonByText("粘贴邀请链接加入").click());

    expect(container.textContent).not.toContain("请粘贴有效的房间邀请链接");
    expect(localStorage.getItem("mapr-onboarded")).toBeNull();
  });

  it("makes the solo and team mental models switchable in plain language", async () => {
    await renderOnboarding();

    expect(container.querySelector('[role="radiogroup"][aria-label="选择使用方式"]')).not.toBeNull();
    expect(container.textContent).toContain("一个人也可以先带一队助手开始");
    expect(container.textContent).toContain("适合自己先整理事情");
    expect(container.textContent).not.toContain("XMTP");
    expect(container.textContent).not.toContain("智能助手");

    const team = container.querySelector<HTMLInputElement>('input[name="onboarding-scenario"][value="team"]');
    if (!team) throw new Error("missing team scenario radio");
    await act(async () => team.click());

    expect(team.checked).toBe(true);
    expect(container.textContent).toContain("和同事从一个房间开始");
    expect(container.textContent).toContain("适合一开始就要协作");
  });

  it("restores focus to the invite input when the pasted link is invalid", async () => {
    await renderOnboarding();
    const input = container.querySelector<HTMLInputElement>('input[aria-label="粘贴邀请链接"]');
    if (!input) throw new Error("missing invite input");
    await act(async () => {
      setInputValue(input, "not-an-invite");
    });
    await act(async () => buttonByText("粘贴邀请链接加入").click());

    expect(container.textContent).toContain("请粘贴有效的房间邀请链接");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.getAttribute("aria-describedby")).toBe("onboarding-invite-error");
    expect(document.activeElement).toBe(input);
  });

  it("fixed-seed arbitrary invite text never throws or leaves the room path", () => {
    fc.assert(fc.property(unicodeText(0, 160), (raw) => {
      const target = parseInviteLinkTarget(raw);
      if (!target) return;
      expect(target.startsWith("/rooms/")).toBe(true);
      expect(target).not.toContain("//");
      expect(target).not.toMatch(/[\u0000-\u0020]/u);
      expect(target).not.toMatch(/^\/rooms\/(?:\.|\.\.)(?:[/?#]|$)/u);
    }), { seed: propertySeed(99), numRuns: PROPERTY_RUNS });
  });
});

describe("Q07 real onboarding progress", () => {
  it("marks only the room step complete when a real room exists", async () => {
    await renderOnboarding({
      progress: progress({ roomCount: 1, firstRoomId: "room-1" }),
    });

    expect(container.querySelector('[aria-label="第 1 步：开第一个房间，已完成"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="第 2 步：接入一个助手，未完成"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="第 3 步：邀请一位同事，未完成"]')).not.toBeNull();
    expect(container.textContent).toContain("去接入助手");
  });

  it("moves to the invite step only after a real agent seat exists", async () => {
    await renderOnboarding({
      progress: progress({ roomCount: 1, hasAgentSeat: true, firstRoomId: "room-1" }),
    });

    expect(container.querySelector('[aria-label="第 2 步：接入一个助手，已完成"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="第 3 步：邀请一位同事，未完成"]')).not.toBeNull();
    expect(container.querySelector('a[href="/rooms/room-1?panel=invite"]')?.textContent).toContain("去邀请一位同事");
  });

  it("uses an explicit dismiss control instead of click-based graduation", async () => {
    const onDismiss = vi.fn();
    await renderOnboarding({ onDismiss });
    await act(async () => buttonByText("我知道了，收起引导").click());
    expect(onDismiss).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem("mapr-onboarded")).toBeNull();
  });

  it("reports accurate completed step counts in the progress list aria-label", async () => {
    await renderOnboarding({
      progress: progress({ roomCount: 1, hasAgentSeat: true, firstRoomId: "room-2" }),
    });
    expect(container.querySelector(".wb-onb-progress")?.getAttribute("aria-label")).toBe("新手进度（已完成 2/3）");
  });

  it("renders the finished state with return link and dismiss action when all steps complete", async () => {
    const onDismiss = vi.fn();
    await renderOnboarding({
      progress: progress({
        roomCount: 1,
        hasAgentSeat: true,
        hasInvitedMember: true,
        allComplete: true,
        firstRoomId: "room-1",
      }),
      onDismiss,
    });
    expect(container.textContent).toContain("新手设置已完成");
    expect(container.querySelector('a[href="/home"]')?.textContent).toContain("返回房间");
    expect(container.querySelector(".wb-onb-progress")?.getAttribute("aria-label")).toBe("新手进度（已完成 3/3）");
    await act(async () => buttonByText("我知道了，收起引导").click());
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("falls back to /home when room and agent exist without a firstRoomId", async () => {
    await renderOnboarding({
      progress: progress({ roomCount: 1, hasAgentSeat: true, firstRoomId: null }),
    });
    expect(container.querySelector('a[href="/home"]')?.textContent).toContain("查看房间");
  });

  it("clears the invite error message immediately after editing the input", async () => {
    await renderOnboarding();
    const input = container.querySelector<HTMLInputElement>('input[aria-label="粘贴邀请链接"]');
    if (!input) throw new Error("missing invite input");
    await act(async () => setInputValue(input, "invalid"));
    await act(async () => buttonByText("粘贴邀请链接加入").click());
    expect(container.querySelector("#onboarding-invite-error")).not.toBeNull();

    await act(async () => setInputValue(input, "https://hub.example/rooms/ok"));
    expect(container.querySelector("#onboarding-invite-error")).toBeNull();
    expect(input.getAttribute("aria-invalid")).toBeNull();
  });

  it("keeps the invite submit button disabled when input is blank or whitespace", async () => {
    await renderOnboarding();
    const submit = buttonByText("粘贴邀请链接加入");
    expect(submit.disabled).toBe(true);
    const input = container.querySelector<HTMLInputElement>('input[aria-label="粘贴邀请链接"]');
    if (!input) throw new Error("missing invite input");
    await act(async () => setInputValue(input, "   "));
    expect(submit.disabled).toBe(true);
  });

  it("omits the dismiss button when no onDismiss handler is supplied", async () => {
    await renderOnboarding();
    const dismiss = [...container.querySelectorAll("button")].find((b) => b.textContent?.includes("收起引导"));
    expect(dismiss).toBeUndefined();
  });
});
