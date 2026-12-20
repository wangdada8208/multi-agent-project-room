// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FollowUpBar, followUpChipsFor } from "./FollowUpBar";

let host: HTMLDivElement;
let root: Root;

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

describe("FollowUpBar", () => {
  it("returns base chips for ordinary messages without routine toggle", () => {
    expect(followUpChipsFor("note").map((chip) => chip.kind)).toEqual(["checklist", "mention"]);
  });

  it("adds export chip for report and consensus cards", () => {
    expect(followUpChipsFor("report").map((chip) => chip.kind)).toEqual(["checklist", "mention", "export"]);
    expect(followUpChipsFor("consensus").map((chip) => chip.kind)).toEqual(["checklist", "mention", "export"]);
  });

  it("renders a labelled plain-Chinese group with no engineering jargon", () => {
    act(() => root.render(<FollowUpBar kind="report" author="Codex" />));
    expect(host.querySelector('[role="group"]')?.getAttribute("aria-label")).toBe("接下来可以这样跟进");
    expect(host.textContent).toContain("接下来：");
    expect(host.textContent).toContain("记进清单");
    expect(host.textContent).toContain("转给@助手");
    expect(host.textContent).toContain("导出");
    expect(host.textContent).not.toContain("设为定时");
    expect(host.textContent).not.toMatch(/XMTP|MCP|Webhook|Hub API|scope|0x|vault/iu);
  });

  it("prefills checklist follow-up without auto-sending", () => {
    const onPrefill = vi.fn();
    act(() => root.render(<FollowUpBar kind="note" author="Claude Code" onPrefill={onPrefill} />));
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "记进清单");
    act(() => button?.click());
    expect(onPrefill).toHaveBeenCalledWith("@Claude Code 请把这条结论记进清单，我确认后再继续。");
  });

  it("prefills mention chip with author handle and trailing space", () => {
    const onPrefill = vi.fn();
    act(() => root.render(<FollowUpBar kind="note" author="Gemini CLI" onPrefill={onPrefill} />));
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "转给@助手");
    act(() => button?.click());
    expect(onPrefill).toHaveBeenCalledWith("@Gemini CLI ");
  });

  it("triggers export callback only on report/consensus cards", () => {
    const onExport = vi.fn();
    act(() => root.render(<FollowUpBar kind="consensus" author="Codex" onExport={onExport} />));
    const button = [...host.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent === "导出");
    act(() => button?.click());
    expect(onExport).toHaveBeenCalledTimes(1);
  });

  it("hides itself when the user clicks dismiss", () => {
    act(() => root.render(<FollowUpBar kind="note" author="Codex" />));
    const dismiss = host.querySelector<HTMLButtonElement>('button[aria-label="收起跟进建议"]');
    expect(dismiss).not.toBeNull();
    act(() => dismiss?.click());
    expect(host.querySelector(".wb-followup")).toBeNull();
  });

  it("hides itself automatically when composer typing event fires", () => {
    act(() => root.render(<FollowUpBar kind="note" author="Codex" />));
    expect(host.querySelector(".wb-followup")).not.toBeNull();
    act(() => {
      window.dispatchEvent(new CustomEvent("parlor:composer-typing"));
    });
    expect(host.querySelector(".wb-followup")).toBeNull();
  });

  it("handles missing optional callbacks without throwing", () => {
    act(() => root.render(<FollowUpBar kind="report" author="Codex" />));
    for (const button of host.querySelectorAll<HTMLButtonElement>("button.wb-followup__chip")) {
      expect(() => act(() => button.click())).not.toThrow();
    }
  });

  it("removes typing listener cleanly on unmount", () => {
    const removeSpy = vi.spyOn(window, "removeEventListener");
    act(() => root.render(<FollowUpBar kind="note" author="Codex" />));
    act(() => root.unmount());
    expect(removeSpy).toHaveBeenCalledWith("parlor:composer-typing", expect.any(Function));
    root = createRoot(host);
  });
});
