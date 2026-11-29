// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { MarkdownLite } from "./MarkdownLite";

function render(text: string, candidates: Parameters<typeof MarkdownLite>[0]["candidates"] = []) {
  return renderToStaticMarkup(<MarkdownLite text={text} candidates={candidates} />);
}

describe("MarkdownLite safe rich inline rendering", () => {
  it("renders bold, italic, automatic links, and safe Markdown links as React elements", () => {
    const html = render("请看 **加粗** 和 *斜体*，访问 https://example.com 或 [文档](https://example.com/docs)。");

    expect(html).toContain("<strong>加粗</strong>");
    expect(html).toContain("<em>斜体</em>");
    expect(html).toContain('<a href="https://example.com" target="_blank" rel="noopener noreferrer">https://example.com</a>');
    expect(html).toContain('<a href="https://example.com/docs" target="_blank" rel="noopener noreferrer">文档</a>');
  });

  it("renders inline code as a capsule and code blocks with language and copy controls", () => {
    const html = render("请 @助手 看 `**code**`。\n```ts\nconst x = 1;\n```", [
      { id: "seat-1", name: "助手", actor: "local", disabled: false },
    ]);

    expect(html).toContain('<mark data-actor="local">@助手</mark>');
    expect(html).toContain('<code class="wb-inline-code">**code**</code>');
    expect(html).toContain('<div class="wb-code">');
    expect(html).toContain('<span class="wb-code__lang">ts</span>');
    expect(html).toContain('aria-label="复制代码"');
    expect(html).toContain("const x = 1;");
  });

  it("does not italicize spaced arithmetic or underscore variable names", () => {
    const html = render("公式 2 * 3 * 4 与 snake_case_value 保持原样");

    expect(html).not.toContain("<em>");
    expect(html).toContain("2 * 3 * 4");
    expect(html).toContain("snake_case_value");
  });

  it("rejects javascript and data links and never emits raw HTML", () => {
    const html = render("[点我](javascript:alert(1)) [数据](data:text/html;base64,PGltZz4=) <img src=x onerror=alert(1)> <script>alert(2)</script>");

    expect(html).not.toContain('href="javascript:');
    expect(html).not.toContain('href="data:');
    expect(html).not.toContain("<img");
    expect(html).not.toContain("<script");
    expect(html).not.toContain("dangerouslySetInnerHTML");
    expect(html).toContain("[点我](javascript:alert(1))");
    expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;");
    expect(html).toContain("&lt;script&gt;alert(2)&lt;/script&gt;");
  });

  it("copies the exact code block text", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText } });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const code = "const answer = 42;\nconsole.log(answer);";

    try {
      act(() => root.render(<MarkdownLite text={`\`\`\`ts\n${code}\n\`\`\``} />));
      const button = host.querySelector<HTMLButtonElement>('button[aria-label="复制代码"]');
      if (!button) throw new Error("Missing code copy button");

      await act(async () => {
        button.click();
        await Promise.resolve();
      });
      expect(writeText).toHaveBeenCalledWith(code);
      expect(button.textContent).toContain("已复制");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });
});
