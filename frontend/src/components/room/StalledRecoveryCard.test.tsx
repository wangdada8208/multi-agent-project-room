// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AssistantWorkstream as WorkstreamRow } from "../../lib/domain/assistantWorkstream";
import { followUpChipsFor, FollowUpBar } from "./FollowUpBar";
import { StalledRecoveryCard } from "./StalledRecoveryCard";

let host: HTMLDivElement;
let root: Root;

function lane(overrides: Partial<WorkstreamRow> = {}): WorkstreamRow {
  return {
    seatId: "seat-1",
    seatName: "小明助手",
    workState: "blocked",
    phaseCode: "blocked_input",
    currentAction: "正在整理验收清单",
    nextStep: "等你补一句",
    blockerHint: "缺了负责人确认",
    artifactRef: null,
    activeTask: null,
    updatedAt: "2026-12-01T11:58:00.000Z",
    collapsedHeartbeats: 1,
    ...overrides,
  };
}

function clickButton(text: string) {
  const button = [...host.querySelectorAll("button")].find((b) => b.textContent?.includes(text));
  if (!button) throw new Error(`button not found: ${text}`);
  act(() => { button.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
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
  vi.restoreAllMocks();
});

describe("StalledRecoveryCard", () => {
  it("renders last action and stuck-at with five prefill actions and never auto-sends", () => {
    const onContinue = vi.fn();
    const onRetry = vi.fn();
    const onSwitch = vi.fn();
    const onAnswer = vi.fn();
    const onLater = vi.fn();
    act(() => root.render(
      <StalledRecoveryCard lane={lane()} onContinue={onContinue} onRetry={onRetry} onSwitch={onSwitch} onAnswer={onAnswer} onLater={onLater} />,
    ));
    expect(host.textContent).toContain("最后动作");
    expect(host.textContent).toContain("停在哪");
    expect(host.textContent).toContain("缺了负责人确认");
    clickButton("继续");
    expect(onContinue).toHaveBeenCalledTimes(1);
    clickButton("重试这一步");
    expect(onRetry).toHaveBeenCalledTimes(1);
    clickButton("换一位助手");
    expect(onSwitch).toHaveBeenCalledTimes(1);
    clickButton("在这回答");
    expect(onAnswer).toHaveBeenCalledTimes(1);
    clickButton("先放一放");
    expect(onLater).toHaveBeenCalledTimes(1);
  });

  it("shows a plain-language next step when an error is present", () => {
    act(() => root.render(<StalledRecoveryCard lane={lane()} error="刚才没有连上。" />));
    expect(host.textContent).toContain("下一步");
  });
});

describe("FollowUpBar", () => {
  it("offers checklist/mention/export by result kind and never renders the routine chip while 128B is missing", () => {
    expect(followUpChipsFor("report").map((c) => c.kind)).toEqual(["checklist", "mention", "export"]);
    expect(followUpChipsFor("consensus").some((c) => c.kind === "routine")).toBe(false);
    expect(followUpChipsFor("text").map((c) => c.kind)).toEqual(["checklist", "mention"]);
  });

  it("prefills only, never sends, and dismisses when the user starts typing", () => {
    const onPrefill = vi.fn();
    act(() => root.render(<FollowUpBar kind="report" author="小明" onPrefill={onPrefill} />));
    clickButton("记进清单");
    expect(onPrefill).toHaveBeenCalledWith(expect.stringContaining("记进清单"));
    clickButton("转给@助手");
    expect(onPrefill).toHaveBeenCalledWith("@小明 ");
    act(() => { window.dispatchEvent(new CustomEvent("parlor:composer-typing")); });
    expect(host.textContent).not.toContain("接下来");
  });
});
