// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { CopyButton } from "../CopyButton";
import { MarkdownLite } from "./MarkdownLite";

function render(text: string, candidates: Parameters<typeof MarkdownLite>[0]["candidates"] = []) {
  return renderToStaticMarkup(<MarkdownLite text={text} candidates={candidates} />);
}

describe("MarkdownLite safe rich inline rendering", () => {
  it("renders GFM tables with header, alignment, inline formatting, and a horizontal scroll container", () => {
    const html = render("| 项目 | 状态 | 负责人 |\n| --- | :---: | ---: |\n| 表格 | **完成** | @助手 |\n| 引用 | `代码` | 小明 |", [
      { id: "seat-1", name: "助手", actor: "local", disabled: false },
    ]);

    expect(html).toContain('<div class="wb-table-scroll">');
    expect(html).toContain("<table>");
    expect(html).toContain("<thead>");
    expect(html).toContain('<th scope="col">项目</th>');
    expect(html).toContain('<th scope="col" class="wb-table-align-center">状态</th>');
    expect(html).toContain('<th scope="col" class="wb-table-align-right">负责人</th>');
    expect(html).toContain("<strong>完成</strong>");
    expect(html).toContain('<mark data-actor="local">@助手</mark>');
    expect(html).toContain('<code class="wb-inline-code">代码</code>');
    expect(html).not.toContain("| 项目 | 状态 | 负责人 |");
  });

  it("follows GFM delimiter and row-shape rules for compact tables", () => {
    const html = render("| a | b |\n| - | :-: |\n| `x|y` | z |\n| escaped \\| pipe |");

    expect(html).toContain("<table>");
    expect(html).toContain('<code class="wb-inline-code">x|y</code>');
    expect(html).toContain("escaped | pipe");
    expect(html).toContain('<td class="wb-table-align-center"></td>');
  });

  it("renders block quotes and compact heading levels without exposing raw markdown markers", () => {
    const html = render("# 发布计划\n> 请注意 **上线窗口**\n> 需要房主确认\n## 下一步\n正文");

    expect(html).toMatch(/<h2 class="wb-markdown__heading wb-markdown__heading--1">发布计划<\/h2>/);
    expect(html).toMatch(/<h3 class="wb-markdown__heading wb-markdown__heading--2">下一步<\/h3>/);
    expect(html).toContain("<blockquote>");
    expect(html).toContain("请注意 <strong>上线窗口</strong>");
    expect(html).toContain("需要房主确认");
    expect(html).not.toContain("&gt; 请注意");
    expect(html).not.toContain("# 发布计划");
  });

  it("renders safe relative links without external-link attributes", () => {
    const html = render("打开 [房间](/rooms/room-1) 或 [相对文档](./docs/setup)。");

    expect(html).toContain('<a href="/rooms/room-1">房间</a>');
    expect(html).toContain('<a href="./docs/setup">相对文档</a>');
    expect(html).not.toContain('href="//evil.example"');
  });

  it("keeps scheme-relative and non-http markdown links as plain text", () => {
    const html = render("[协议相对](//evil.example) [邮件](mailto:a@example.com) [脚本](javascript:alert(1))");

    expect(html).toContain("[协议相对](//evil.example)");
    expect(html).toContain("[邮件](mailto:a");
    expect(html).toContain("[脚本](javascript:alert(1))");
    expect(html).not.toContain('href="//evil.example"');
    expect(html).not.toContain('href="mailto:');
    expect(html).not.toContain('href="javascript:');
  });

  it("renders bold, italic, automatic links, and safe Markdown links as React elements", () => {
    const html = render("请看 **加粗** 和 *斜体*，访问 https://example.com 或 [文档](https://example.com/docs)。");

    expect(html).toContain("<strong>加粗</strong>");
    expect(html).toContain("<em>斜体</em>");
    expect(html).toContain('<a href="https://example.com" target="_blank" rel="noopener noreferrer">https://example.com</a>');
    expect(html).toContain('<a href="https://example.com/docs" target="_blank" rel="noopener noreferrer">文档</a>');
  });


  it("highlights fixed-seed search matches in formatted text without rewriting inline code", () => {
    const html = renderToStaticMarkup(<MarkdownLite text="**needle** `needle` needle" highlightQuery="needle" />);

    expect(html.match(/class="wb-search-mark"/gu)).toHaveLength(2);
    expect(html).toContain('<code class="wb-inline-code">needle</code>');
    expect(html).toContain("<strong><mark");
  });

  it("renders inline code as a capsule and code blocks with language and copy controls", () => {
    const html = render("请 @助手 看 `**code**`。\n```ts\nconst x = 1;\n```", [
      { id: "seat-1", name: "助手", actor: "local", disabled: false },
    ]);

    expect(html).toContain('<mark data-actor="local">@助手</mark>');
    expect(html).toContain('<code class="wb-inline-code">**code**</code>');
    expect(html).toContain('<div class="wb-code"');
    expect(html).toContain('<span class="wb-code__lang">TypeScript</span>');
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

  it("collapses code blocks longer than fourteen lines and expands them on demand", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    const code = Array.from({ length: 15 }, (_, index) => `const line${index + 1} = ${index + 1};`).join("\n");

    try {
      act(() => root.render(<MarkdownLite text={`\`\`\`ts\n${code}\n\`\`\``} />));
      const block = host.querySelector<HTMLElement>(".wb-code");
      const toggle = host.querySelector<HTMLButtonElement>(".wb-code-toggle");
      if (!block || !toggle) throw new Error("Missing collapsible code block");

      expect(block.dataset.lineCount).toBe("15");
      expect(block.dataset.collapsible).toBe("true");
      expect(block.dataset.collapsed).toBe("true");
      expect(toggle.textContent).toContain("展开全部 15 行");
      expect(toggle.getAttribute("aria-expanded")).toBe("false");

      act(() => toggle.click());
      expect(block.dataset.collapsed).toBe("false");
      expect(toggle.textContent).toContain("收起");
      expect(toggle.getAttribute("aria-expanded")).toBe("true");

      act(() => toggle.click());
      expect(block.dataset.collapsed).toBe("true");
      expect(toggle.textContent).toContain("展开全部 15 行");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("does not add a collapse control at exactly fourteen lines", () => {
    const code = Array.from({ length: 14 }, (_, index) => `line ${index + 1}`).join("\n");
    const doc = new DOMParser().parseFromString(render(`\`\`\`text\n${code}\n\`\`\``), "text/html");
    const block = doc.querySelector<HTMLElement>(".wb-code");

    expect(block?.dataset.lineCount).toBe("14");
    expect(block?.dataset.collapsible).toBe("false");
    expect(doc.querySelector(".wb-code-toggle")).toBeNull();
  });

  it("marks diff rows with semantic add, delete, hunk, and metadata classes", () => {
    const diff = [
      "diff --git a/app.ts b/app.ts",
      "index 1111111..2222222 100644",
      "--- a/app.ts",
      "+++ b/app.ts",
      "@@ -1,2 +1,2 @@",
      "-const oldName = \"room\";",
      "+const newName = \"parlor\";",
      " export const ready = true;",
    ].join("\n");
    const doc = new DOMParser().parseFromString(render(`\`\`\`diff\n${diff}\n\`\`\``), "text/html");

    expect(doc.querySelector(".wb-code")?.getAttribute("data-diff")).toBe("true");
    expect(doc.querySelector('[data-diff-kind="add"]')?.textContent).toBe("+const newName = \"parlor\";");
    expect(doc.querySelector('[data-diff-kind="del"]')?.textContent).toBe("-const oldName = \"room\";");
    expect(doc.querySelector('[data-diff-kind="hunk"]')?.textContent).toBe("@@ -1,2 +1,2 @@");
    expect(doc.querySelector('[data-diff-kind="meta"]')?.textContent).toBe("diff --git a/app.ts b/app.ts");
    expect(doc.querySelectorAll('[data-diff-kind="meta"]')[3]?.textContent).toBe("+++ b/app.ts");
    expect(doc.querySelector('[data-diff-kind="context"]')?.textContent).toBe(" export const ready = true;");
  });

  it("confirms the exact code was copied after the clipboard write and resets after two seconds", async () => {
    vi.useFakeTimers();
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

      act(() => button.click());
      expect(writeText).toHaveBeenCalledWith(code);
      expect(button.textContent).toContain("复制代码");
      await act(async () => {});
      expect(button.textContent).toContain("已复制 ✓");
      expect(host.querySelector('[role="status"]')?.textContent).toBe("代码已复制");

      act(() => vi.advanceTimersByTime(1999));
      expect(button.textContent).toContain("已复制 ✓");
      act(() => vi.advanceTimersByTime(1));
      expect(button.textContent).toContain("复制代码");
      expect(button.textContent).not.toContain("已复制 ✓");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });

  it("shows a plain-language diff summary header with file name and add/remove counts", () => {
    const diff = [
      "diff --git a/src/room.ts b/src/room.ts",
      "--- a/src/room.ts",
      "+++ b/src/room.ts",
      "@@ -1,2 +1,3 @@",
      "-const mode = 'old';",
      "+const mode = 'warm';",
      "+const clean = true;",
    ].join("\n");
    const doc = new DOMParser().parseFromString(render(`\`\`\`diff\n${diff}\n\`\`\``), "text/html");
    expect(doc.querySelector(".wb-code__lang")?.textContent).toBe("改动摘要 · room.ts");
    expect(doc.querySelector(".wb-code__stat--add")?.textContent).toBe("+2");
    expect(doc.querySelector(".wb-code__stat--del")?.textContent).toBe("−1");
    expect(doc.querySelector(".wb-code__diff-stats")?.getAttribute("aria-label")).toBe("新增 2 行 · 删除 1 行");
  });

  it("shows a file-count summary when a diff touches multiple files", () => {
    const diff = [
      "diff --git a/src/a.ts b/src/a.ts",
      "+++ b/src/a.ts",
      "+const a = 1;",
      "diff --git a/src/b.ts b/src/b.ts",
      "+++ b/src/b.ts",
      "+const b = 2;",
    ].join("\n");
    const doc = new DOMParser().parseFromString(render(`\`\`\`patch\n${diff}\n\`\`\``), "text/html");
    expect(doc.querySelector(".wb-code__lang")?.textContent).toBe("改动摘要 · 2 个文件");
    expect(doc.querySelector(".wb-code__stat--add")?.textContent).toBe("+2");
    expect(doc.querySelector(".wb-code__stat--del")).toBeNull();
  });

  it("shows a line-count label for regular code blocks", () => {
    const doc = new DOMParser().parseFromString(render("```ts\nconst a = 1;\nconst b = 2;\nconst c = 3;\n```"), "text/html");
    expect(doc.querySelector(".wb-code__lang")?.textContent).toBe("TypeScript");
    expect(doc.querySelector(".wb-code__meta")?.textContent).toBe("3 行");
    expect(doc.querySelector(".wb-code__diff-stats")).toBeNull();
  });

  it("keeps zero inline styles on rendered code and diff blocks", () => {
    const doc = new DOMParser().parseFromString(render("```diff\n@@ -1 +1 @@\n-a\n+b\n```"), "text/html");
    expect(doc.querySelectorAll("[style]")).toHaveLength(0);
  });

  it("blocks vbscript, file, blob, and ftp markdown links from becoming unsafe hrefs", () => {
    const html = render("[v](vbscript:msgbox(1)) [f](file:///etc/passwd) [b](blob:https://a/b) [p](ftp://example.com)");
    expect(html).not.toContain('href="vbscript:');
    expect(html).not.toContain('href="file:');
    expect(html).not.toContain('href="blob:');
    expect(html).not.toContain('href="ftp:');
    expect(html).toContain("vbscript:msgbox(1)");
    expect(html).toContain("file:///etc/passwd");
  });

  it("rejects backslashes, spaces, and control characters in markdown link URLs", () => {
    const html = render("[b](/rooms\\evil) [s](https://example.com/a b) [c](/rooms/a\u0007b)");
    expect(html).not.toContain('href="/rooms\\evil"');
    expect(html).not.toContain('href="https://example.com/a b"');
    expect(html).not.toContain('href="/rooms/a\u0007b"');
  });

  it("keeps trailing Chinese punctuation and following prose outside autolink anchors", () => {
    const html = render("访问 https://example.com/guide，即可查看。");
    expect(html).toContain('<a href="https://example.com/guide" target="_blank" rel="noopener noreferrer">https://example.com/guide</a>，即可查看。');
  });

  it("keeps Chinese sentence-end periods and semicolons outside autolink anchors", () => {
    const html = render("详见 https://example.com/a；或 https://example.com/b。");
    expect(html).toContain('<a href="https://example.com/a" target="_blank" rel="noopener noreferrer">https://example.com/a</a>；');
    expect(html).toContain('<a href="https://example.com/b" target="_blank" rel="noopener noreferrer">https://example.com/b</a>。');
  });

  it("renders external markdown links with noopener noreferrer and target=_blank", () => {
    const html = render("阅读 [说明](https://parlor.example/help)");
    expect(html).toContain('<a href="https://parlor.example/help" target="_blank" rel="noopener noreferrer">说明</a>');
  });

  it("renders ordered lists and unordered lists cleanly without raw markers", () => {
    const html = render("1. 第一步\n2. 第二步\n\n- 项一\n- 项二");
    expect(html).toContain("<ol>");
    expect(html).toContain("<ul>");
    expect(html).toContain("第一步");
    expect(html).toContain("项二");
  });

  it("renders inline code without interpreting nested markdown emphasis", () => {
    const html = render("运行 `*not italic*` 即可");
    expect(html).toContain('<code class="wb-inline-code">*not italic*</code>');
    expect(html).not.toContain("<em>");
  });

  it("keeps mention pills typed by actor when candidates are supplied", () => {
    const html = render("请 @Codex 检查", [{ id: "seat-2", name: "Codex", actor: "local", disabled: false }]);
    expect(html).toContain('<mark data-actor="local">@Codex</mark>');
  });

  it("marks rendered markdown roots with data-safe-links='whitelist'", () => {
    const html = render("你好");
    expect(html).toContain('data-safe-links="whitelist"');
  });

  it("handles empty strings and unclosed code fences without crashing", () => {
    expect(render("")).toContain('class="wb-markdown"');
    const unclosed = render("```js\nconst a = 1;");
    expect(unclosed).toContain("const a = 1;");
    expect(unclosed).toContain('class="wb-code"');
  });

  it("renders nested bold inside headings and blockquotes without leaking raw tags", () => {
    const html = render("## **重要**说明\n> 记住 **先确认** <svg onload=alert(1)>");
    expect(html).toContain("<strong>重要</strong>");
    expect(html).toContain("<blockquote>");
    expect(html).toContain("&lt;svg onload=alert(1)&gt;");
    expect(html).not.toContain("<svg");
  });

  it("CopyButton uses clipboard API when available and resets after 1.6s", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const writeText = vi.fn(() => Promise.resolve());
    const onCopied = vi.fn();
    Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText } });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      act(() => root.render(<CopyButton text="room-invite" label="复制链接" onCopied={onCopied} />));
      const button = host.querySelector<HTMLButtonElement>("button")!;
      await act(async () => { button.click(); });
      expect(writeText).toHaveBeenCalledWith("room-invite");
      expect(onCopied).toHaveBeenCalledTimes(1);
      expect(button.dataset.copyState).toBe("copied");
      expect(button.textContent).toContain("已复制");
      act(() => vi.advanceTimersByTime(1600));
      expect(button.dataset.copyState).toBe("idle");
      expect(button.textContent).toContain("复制链接");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });

  it("CopyButton falls back to execCommand when clipboard write rejects", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const writeText = vi.fn(() => Promise.reject(new Error("denied")));
    const execCommand = vi.fn(() => true);
    const onCopied = vi.fn();
    Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText } });
    Object.defineProperty(document, "execCommand", { configurable: true, value: execCommand });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      act(() => root.render(<CopyButton text="fallback-val" onCopied={onCopied} />));
      const button = host.querySelector<HTMLButtonElement>("button")!;
      await act(async () => { button.click(); });
      expect(execCommand).toHaveBeenCalledWith("copy");
      expect(onCopied).toHaveBeenCalledTimes(1);
      expect(button.dataset.copyState).toBe("fallback_copied");
      expect(button.textContent).toContain("已复制");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("CopyButton shows 重试复制 and triggers onError when both copy mechanisms fail", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const writeText = vi.fn(() => Promise.reject(new Error("denied")));
    const execCommand = vi.fn(() => false);
    const onError = vi.fn();
    Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText } });
    Object.defineProperty(document, "execCommand", { configurable: true, value: execCommand });
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    try {
      act(() => root.render(<CopyButton text="oops" onError={onError} />));
      const button = host.querySelector<HTMLButtonElement>("button")!;
      await act(async () => { button.click(); });
      expect(onError).toHaveBeenCalledTimes(1);
      expect(button.dataset.copyState).toBe("failed");
      expect(button.textContent).toContain("重试复制");
    } finally {
      act(() => root.unmount());
      host.remove();
      vi.unstubAllGlobals();
    }
  });

  it("CopyButton honors disabled and cleans up cleanly on unmount", async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    const onCopied = vi.fn();
    const host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    act(() => root.render(<CopyButton text="x" disabled onCopied={onCopied} />));
    const button = host.querySelector<HTMLButtonElement>("button")!;
    expect(button.disabled).toBe(true);
    await act(async () => { button.click(); });
    expect(onCopied).not.toHaveBeenCalled();
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });
});
