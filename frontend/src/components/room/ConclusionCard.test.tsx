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
});
