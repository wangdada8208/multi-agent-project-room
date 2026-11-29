// @vitest-environment jsdom
import * as fc from "fast-check";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MarkdownLite } from "../components/room/MarkdownLite";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";

function render(text: string): string {
  return renderToStaticMarkup(<MarkdownLite text={text} />);
}

function parse(html: string): Document {
  return new DOMParser().parseFromString(html, "text/html");
}

function expectNoExecutableMarkup(doc: Document) {
  expect(doc.querySelector("script,img,iframe,object,embed,form,input,textarea,select,meta,link")).toBeNull();
  for (const element of [...doc.querySelectorAll("*")]) {
    for (const attribute of element.getAttributeNames()) {
      expect(attribute.toLowerCase().startsWith("on")).toBe(false);
    }
  }
  for (const anchor of [...doc.querySelectorAll("a")]) {
    const href = anchor.getAttribute("href") ?? "";
    expect(href).not.toMatch(/^\s*(?:javascript|data|vbscript):/iu);
    expect(href).not.toMatch(/[\u0000-\u001f\u007f]/u);
    expect(href.includes("\\")).toBe(false);
    expect(href.startsWith("//")).toBe(false);
    if (/^[A-Za-z][A-Za-z0-9+.-]*:/u.test(href)) expect(href).toMatch(/^https?:\/\//iu);
    if (anchor.getAttribute("target") === "_blank") {
      expect(anchor.getAttribute("rel") ?? "").toContain("noopener");
      expect(anchor.getAttribute("rel") ?? "").toContain("noreferrer");
    }
  }
}

const word = fc.stringMatching(/^[A-Za-z0-9]{1,12}$/u);
const attackUrl = fc.oneof(
  fc.constantFrom(
    "javascript:alert(1)",
    "JavaScript:alert(document.domain)",
    "data:text/html;base64,PGltZz4=",
    "vbscript:msgbox(1)",
    "//evil.example/path",
    "https://example.com/ok\\@evil.example",
    "java\tscript:alert(1)",
  ),
  unicodeText(0, 48).map((value) => value.replace(/[()]/gu, "x")),
);

describe("MarkdownLite security properties", () => {
  it("arbitrary adversarial input never produces executable elements or unsafe hrefs", () => {
    fc.assert(
      fc.property(unicodeText(0, 240), (text) => {
        const doc = parse(render(text));
        expectNoExecutableMarkup(doc);
      }),
      { seed: propertySeed(11), numRuns: PROPERTY_RUNS },
    );
  });

  it("arbitrary markdown link destinations are either safe links or plain text", () => {
    fc.assert(
      fc.property(word, attackUrl, (label, url) => {
        const doc = parse(render(`[${label}](${url})`));
        expectNoExecutableMarkup(doc);
        for (const anchor of [...doc.querySelectorAll("a")]) {
          expect(anchor.textContent).toBe(label);
        }
      }),
      { seed: propertySeed(12), numRuns: PROPERTY_RUNS },
    );
  });

  it("raw HTML-looking input is always represented as text, never markup", () => {
    const htmlish = fc.oneof(
      fc.constantFrom("<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<iframe src=https://evil.example>", "<svg onload=alert(1)>"),
      fc.tuple(word, word).map(([name, body]) => `<${name}>${body}</${name}>`),
    );
    fc.assert(
      fc.property(htmlish, unicodeText(0, 60), (payload, noise) => {
        const doc = parse(render(`${noise}\n${payload}\n${noise}`));
        expectNoExecutableMarkup(doc);
      }),
      { seed: propertySeed(13), numRuns: PROPERTY_RUNS },
    );
  });

  it("valid tables always render as tables with the exact row and column shape", () => {
    const table = fc.integer({ min: 1, max: 4 }).chain((columns) => fc.record({
      columns: fc.constant(columns),
      header: fc.array(word, { minLength: columns, maxLength: columns }),
      rows: fc.array(fc.array(word, { minLength: columns, maxLength: columns }), { minLength: 0, maxLength: 4 }),
    }));
    fc.assert(
      fc.property(table, ({ columns, header, rows }) => {
        const markdown = [
          `| ${header.join(" | ")} |`,
          `| ${Array.from({ length: columns }, () => "---").join(" | ")} |`,
          ...rows.map((row) => `| ${row.join(" | ")} |`),
        ].join("\n");
        const doc = parse(render(markdown));
        expectNoExecutableMarkup(doc);
        expect(doc.querySelectorAll("table")).toHaveLength(1);
        expect(doc.querySelectorAll("thead th")).toHaveLength(columns);
        expect(doc.querySelectorAll("tbody td")).toHaveLength(rows.length * columns);
      }),
      { seed: propertySeed(14), numRuns: PROPERTY_RUNS },
    );
  });

  it("valid external and relative links keep their safe rendering contract", () => {
    fc.assert(
      fc.property(word, word, word, (label, path, relativePath) => {
        const markdown = `[${label}](https://example.com/${path}) [站内](/docs/${relativePath})`;
        const doc = parse(render(markdown));
        expectNoExecutableMarkup(doc);
        const anchors = [...doc.querySelectorAll("a")];
        expect(anchors).toHaveLength(2);
        expect(anchors[0]?.getAttribute("href")).toBe(`https://example.com/${path}`);
        expect(anchors[0]?.getAttribute("target")).toBe("_blank");
        expect(anchors[1]?.getAttribute("href")).toBe(`/docs/${relativePath}`);
        expect(anchors[1]?.getAttribute("target")).toBeNull();
      }),
      { seed: propertySeed(15), numRuns: PROPERTY_RUNS },
    );
  });

  it("quote nesting is bounded even when adversarial input is deeper than the renderer limit", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 40 }), word, (depth, text) => {
        const doc = parse(render(`${"> ".repeat(depth)}${text}`));
        expectNoExecutableMarkup(doc);
        const quotes = [...doc.querySelectorAll("blockquote")];
        const deepest = quotes.reduce((max, quote) => {
          let depthSeen = 1;
          let parent = quote.parentElement;
          while (parent) {
            if (parent.tagName.toLowerCase() === "blockquote") depthSeen += 1;
            parent = parent.parentElement;
          }
          return Math.max(max, depthSeen);
        }, 0);
        expect(deepest).toBeLessThanOrEqual(8);
      }),
      { seed: propertySeed(16), numRuns: PROPERTY_RUNS },
    );
  });
});
