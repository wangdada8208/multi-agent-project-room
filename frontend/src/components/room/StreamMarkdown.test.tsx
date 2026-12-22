// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";
import { MarkdownLite } from "./MarkdownLite";
import { StreamMarkdown } from "./StreamMarkdown";

const roots: ReturnType<typeof createRoot>[] = [];

afterEach(() => {
  for (const root of roots.splice(0)) act(() => root.unmount());
});

function mount(element: React.ReactElement) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  roots.push(root);
  act(() => root.render(element));
  return host;
}

describe("StreamMarkdown lazy boundary", () => {
  it("renders short replies exactly like MarkdownLite without loading the streaming chunk", () => {
    const text = "普通短回复，只需要走原有渲染。";
    const viaBoundary = mount(<StreamMarkdown text={text} />);
    const direct = mount(<MarkdownLite text={text} />);
    expect(viaBoundary.innerHTML).toBe(direct.innerHTML);
    expect(viaBoundary.textContent).toContain("普通短回复");
  });

  it("falls back to MarkdownLite first, then swaps in the streaming renderer for long replies", async () => {
    const text = `# 交付报告\n\n${"说明".repeat(700)}`;
    const host = mount(<StreamMarkdown text={text} />);
    // 同步第一帧即兜底渲染，先保证正文可读。
    expect(host.textContent).toContain("交付报告");
    await act(async () => { await Promise.resolve(); });
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
    expect(host.querySelector("h2.wb-markdown__heading--1")?.textContent).toBe("交付报告");
  });
});
