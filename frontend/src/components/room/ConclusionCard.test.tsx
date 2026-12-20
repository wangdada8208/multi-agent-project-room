// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConclusionCard } from "./ConclusionCard";

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

describe("ConclusionCard artifacts", () => {
  it("badges the artifact kind and names its source in one plain line", () => {
    act(() => root.render(
      <ConclusionCard content={"# 结论标题\n\n正文一段。"} author="小蓝" />,
    ));
    expect(container.textContent).toContain("成果物 · 文字总结");
    expect(container.textContent).toContain("小蓝 提出 · 这次任务的结论");
    expect(container.textContent).toContain("待你确认");
  });

  it("badges code-bearing conclusions differently", () => {
    act(() => root.render(
      <ConclusionCard content={"说明\n\n```ts\nconst a = 1;\n```"} author="小蓝" />,
    ));
    expect(container.textContent).toContain("成果物 · 带代码的总结");
  });

  it("opens an in-room preview panel with the full text, then closes it", () => {
    act(() => root.render(
      <ConclusionCard content={"# 结论标题\n\n正文一段。"} author="小蓝" />,
    ));
    expect(container.querySelector(".wb-conclusion__preview")).toBeNull();
    const toggle = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "在房内预览");
    expect(toggle).toBeTruthy();
    act(() => toggle?.click());
    expect(container.querySelector(".wb-conclusion__preview")).not.toBeNull();
    expect(container.querySelector(".wb-conclusion__preview")?.textContent).toContain("结论标题");
    const close = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "收起预览");
    act(() => close?.click());
    expect(container.querySelector(".wb-conclusion__preview")).toBeNull();
  });

  it("shows 已做好，等你验收 alongside 待你确认 for default review conclusions", () => {
    act(() => root.render(
      <ConclusionCard content={"[CONSENSUS]\n# 改动总结\n\n已经整理好了。"} author="小蓝" />,
    ));
    expect(container.querySelector(".wb-conclusion")?.getAttribute("data-conclusion-status")).toBe("needs_review");
    expect(container.textContent).toContain("已做好，等你验收");
    expect(container.textContent).toContain("待你确认");
    expect(container.textContent).not.toContain("[CONSENSUS]");
  });

  it("shows 需要你拍板 when decision cues are present", () => {
    act(() => root.render(
      <ConclusionCard content={"方案 A 与 B 已列明，需要你拍板。"} author="阿澈" />,
    ));
    expect(container.querySelector(".wb-conclusion--needs_decision")).not.toBeNull();
    expect(container.textContent).toContain("需要你拍板");
    expect(container.querySelector(".wb-conclusion__badges")?.textContent).toContain("需要你拍板");
  });

  it("shows 已按计划完成 with ok tone when completed", () => {
    act(() => root.render(
      <ConclusionCard content={"所有检查已按计划完成。"} author="Muse" />,
    ));
    expect(container.querySelector(".wb-conclusion--completed")).not.toBeNull();
    expect(container.textContent).toContain("已按计划完成");
    expect(container.querySelector(".wb-conclusion__badges")?.textContent).toContain("已按计划完成");
  });

  it("honors explicit status override regardless of body wording", () => {
    act(() => root.render(
      <ConclusionCard content={"普通总结内容。"} author="Muse" status="completed" />,
    ));
    expect(container.querySelector(".wb-conclusion")?.getAttribute("data-conclusion-status")).toBe("completed");
    expect(container.textContent).toContain("已按计划完成");
  });

  it("badges table-bearing conclusions correctly", () => {
    act(() => root.render(
      <ConclusionCard content={"| 项 | 状态 |\n| --- | --- |\n| UI | 完成 |"} author="小蓝" />,
    ));
    expect(container.textContent).toContain("成果物 · 带表格的总结");
  });

  it("invokes onPrefill for continue discussion and adopt conclusion actions", () => {
    const onPrefill = vi.fn();
    act(() => root.render(
      <ConclusionCard content={"# 总结\n\n内容。"} author="小蓝" onPrefill={onPrefill} />,
    ));
    const buttons = [...container.querySelectorAll<HTMLButtonElement>("button")];
    act(() => buttons.find((button) => button.textContent?.trim() === "继续讨论")?.click());
    act(() => buttons.find((button) => button.textContent?.trim() === "采纳结论")?.click());
    expect(onPrefill).toHaveBeenNthCalledWith(1, "@小蓝 请继续讨论这条结论。");
    expect(onPrefill).toHaveBeenNthCalledWith(2, "@小蓝 我采纳这条结论。");
  });
});
