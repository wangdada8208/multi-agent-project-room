// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MarkdownLite } from "./MarkdownLite";
import { StreamMarkdownImpl } from "./StreamMarkdownImpl";
import { shouldUseStreamMarkdown } from "./StreamMarkdown";

const documentText = [
  "# 交付报告",
  "安全链接：[完整文档](https://example.com/docs)。危险链接：[脚本](javascript:alert(1))。",
  "> 引用：上线前先确认房主批准。\n> 第二行引用保持成块。",
  "| 检查项目 | 详细说明 | 负责人 |\n| --- | :---: | ---: |\n| 甲 | 乙 | 丙 |",
  "```ts\nconst result = '<img src=x>';\n```",
].join("\n\n");

describe("room streaming Markdown", () => {
  it("loads the streaming renderer only for long or fenced content", () => {
    expect(shouldUseStreamMarkdown("长".repeat(1200))).toBe(false);
    expect(shouldUseStreamMarkdown("长".repeat(1201))).toBe(true);
    expect(shouldUseStreamMarkdown("```ts\nconst answer = 42;\n```")).toBe(true);
  });

  it.each([MarkdownLite, StreamMarkdownImpl])("preserves safe links and the room markup contract in $name", (Renderer) => {
    const dom = new DOMParser().parseFromString(renderToStaticMarkup(<Renderer text={documentText} />), "text/html");
    expect(dom.querySelector("h2.wb-markdown__heading--1")?.textContent).toBe("交付报告");
    expect(dom.querySelector("blockquote")?.textContent).toContain("第二行引用保持成块。");
    expect(dom.querySelectorAll("blockquote")).toHaveLength(1);
    expect(dom.querySelector(".wb-table-scroll table th.wb-table-align-center")?.textContent).toBe("详细说明");
    expect(dom.querySelector(".wb-table-scroll td.wb-table-align-right")?.textContent).toBe("丙");
    expect([...dom.querySelectorAll("a")].map((link) => link.getAttribute("href"))).toEqual(["https://example.com/docs"]);
    expect(dom.querySelector(".wb-code pre code")?.textContent).toBe("const result = '<img src=x>';");
    expect(dom.querySelector("[style], img, script")).toBeNull();
  });

  it("blocks images, raw HTML and unsafe URL schemes without generating styles", () => {
    const text = "![tracking](https://example.com/pixel.png)\n\n<span style=\"color:red\">HTML</span>\n\n[data](data:text/html,x) [vb](vbscript:abc) [network](//example.com/)";
    const dom = new DOMParser().parseFromString(renderToStaticMarkup(<StreamMarkdownImpl text={text} />), "text/html");
    expect(dom.querySelector("a, [style], img, script, link")).toBeNull();
    expect(dom.body.textContent).toContain("HTML");
  });

  it("sanitizes CRLF and null bytes inside fenced code blocks", () => {
    const text = "```ts\nconst a = 1;\r\nconst b = 'x\u0000y';\n```";
    const dom = new DOMParser().parseFromString(renderToStaticMarkup(<StreamMarkdownImpl text={text} />), "text/html");
    const code = dom.querySelector(".wb-code pre code")?.textContent ?? "";
    expect(code).not.toContain("\r");
    expect(code).not.toContain("\u0000");
    expect(code).toContain("const a = 1;\nconst b = 'xy';");
  });

  it("blocks mixed-case javascript links and keeps readable link text", () => {
    const text = "请勿点击 [危险链接](JaVaScRiPt:alert(1))，只保留 [正常链接](https://example.com)。";
    const dom = new DOMParser().parseFromString(renderToStaticMarkup(<StreamMarkdownImpl text={text} />), "text/html");
    expect([...dom.querySelectorAll("a")].map((link) => link.getAttribute("href"))).toEqual(["https://example.com"]);
    expect(dom.body.textContent).toContain("危险链接");
  });

  it("wraps wide tables inside horizontal scroll containers with scoped headers", () => {
    const text = "| 字段一 | 字段二 | 字段三 |\n| --- | :---: | ---: |\n| A | B | 100 |";
    const dom = new DOMParser().parseFromString(renderToStaticMarkup(<StreamMarkdownImpl text={text} />), "text/html");
    expect(dom.querySelector(".wb-table-scroll")).not.toBeNull();
    expect(dom.querySelectorAll(".wb-table-scroll th[scope='col']")).toHaveLength(3);
  });

  it("renders diff fences cleanly without losing diff metadata", () => {
    const text = "```diff\n--- a/app.ts\n+++ b/app.ts\n@@ -1,1 +1,1 @@\n-old\n+new\n```";
    const dom = new DOMParser().parseFromString(renderToStaticMarkup(<StreamMarkdownImpl text={text} />), "text/html");
    const codeBlock = dom.querySelector<HTMLElement>(".wb-code");
    expect(codeBlock?.dataset.diff).toBe("true");
    expect(dom.querySelector(".wb-code__stat--add")?.textContent).toBe("+1");
    expect(dom.querySelector(".wb-code__stat--del")?.textContent).toBe("−1");
  });
});
