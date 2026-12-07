// @vitest-environment jsdom
import * as fc from "fast-check";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DisplayMessage } from "../lib/domain/displayMessages";
import { MarkdownLite } from "../components/room/MarkdownLite";
import { MessageList } from "../components/room/MessageList";
import { PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils";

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
  }
}

const codeLine = fc.oneof(
  unicodeText(0, 140).map((value) => {
    const withoutBreaks = value.replace(/[\r\n]/gu, "␤");
    return withoutBreaks.startsWith("```") ? ` ${withoutBreaks}` : withoutBreaks;
  }),
  fc.constantFrom(
    "const veryLongLine = \"" + "x".repeat(700) + "\";",
    "<script>alert(1)</script><img src=x onerror=alert(1)>",
    "[x](javascript:alert(1)) javascript:alert(2) data:text/html;base64,AAAA",
    "+added <b>not html</b> javascript:alert(1)",
    "-removed `code` <script>alert(3)</script>",
    "+++ b/semantic-header.ts",
    "--- a/semantic-header.ts",
    "@@ -1,4 +1,5 @@ mixed ± 符号",
    "\\ path\\with\\backslashes",
    "\u0000\u0001 control characters",
  ),
);

const codeLines = fc.integer({ min: 0, max: 36 }).chain((length) => (
  fc.array(codeLine, { minLength: length, maxLength: length })
));

const language = fc.constantFrom("", "diff", "patch", "ts", "javascript", "javascript:alert(1)", "<script>", "差异");

function fencedCode(lines: readonly string[], lang: string) {
  const opening = lang ? `\`\`\`${lang}` : "```";
  if (lines.length === 0) return `${opening}\n\`\`\``;
  return `${opening}\n${lines.join("\n")}\n\`\`\``;
}

function message(id: string, content = `消息 ${id}`): DisplayMessage {
  return {
    id,
    room_id: "room-1",
    sender_id: "sender-1",
    sender_type: "agent",
    sender_name: "助手",
    content,
    msg_type: "text",
    created_at: "2026-11-29T10:00:00.000Z",
    actor: "local",
    sourceSubtitle: "电脑端 Agent",
  };
}

describe("room code block security and folding properties", () => {
  it("constructed code blocks keep exact line statistics and never emit executable markup", () => {
    fc.assert(
      fc.property(codeLines, language, (lines, lang) => {
        const html = renderToStaticMarkup(<MarkdownLite text={fencedCode(lines, lang)} />);
        const doc = parse(html);
        expectNoExecutableMarkup(doc);

        const blocks = [...doc.querySelectorAll<HTMLElement>(".wb-code")];
        expect(blocks).toHaveLength(1);
        const block = blocks[0];
        expect(block?.dataset.lineCount).toBe(String(lines.length));
        expect(block?.dataset.collapsible).toBe(String(lines.length > 14));
        expect(block?.dataset.collapsed).toBe(String(lines.length > 14));
        const toggle = block?.querySelector(".wb-code-toggle");
        if (lines.length > 14) {
          expect(toggle?.textContent).toContain(`展开全部 ${lines.length} 行`);
          expect(toggle?.getAttribute("aria-expanded")).toBe("false");
        } else {
          expect(toggle).toBeNull();
        }
        if (block?.dataset.diff === "true") {
          expect(block.querySelectorAll(".wb-code-line")).toHaveLength(lines.length);
        }
      }),
      { seed: propertySeed(31), numRuns: PROPERTY_RUNS },
    );
  });

  it("adversarial markdown around code blocks never breaks sanitization or crashes rendering", () => {
    fc.assert(
      fc.property(unicodeText(0, 140), codeLines, language, unicodeText(0, 80), (before, lines, lang, after) => {
        const markdown = [
          before,
          "[script](javascript:alert(1)) <script>alert(2)</script>",
          fencedCode(lines, lang),
          after,
        ].join("\n");
        const doc = parse(renderToStaticMarkup(<MarkdownLite text={markdown} />));
        expectNoExecutableMarkup(doc);
      }),
      { seed: propertySeed(32), numRuns: PROPERTY_RUNS },
    );
  });
});

describe("room jump-to-latest scroll properties", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("the pill appears exactly when distance from bottom is greater than 240px", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 600 }), (distance) => {
        const host = document.createElement("div");
        document.body.append(host);
        const root = createRoot(host);
        const messages = [message("m1")];
        try {
          act(() => root.render(<MessageList roomId="room-1" messages={messages} byId={new Map(messages.map((item) => [item.id, item]))} />));
          const stream = host.querySelector<HTMLDivElement>(".wb-stream");
          if (!stream) throw new Error("Missing message stream");
          Object.defineProperty(stream, "scrollHeight", { configurable: true, value: 1000 });
          Object.defineProperty(stream, "clientHeight", { configurable: true, value: 400 });
          stream.scrollTop = 600 - distance;
          act(() => stream.dispatchEvent(new Event("scroll", { bubbles: true })));
          if (distance > 240) {
            expect(host.querySelector(".wb-stream-jump")?.textContent).toContain("回到最新消息 ↓");
          } else {
            expect(host.querySelector(".wb-stream-jump")).toBeNull();
          }
        } finally {
          act(() => root.unmount());
          host.remove();
        }
      }),
      { seed: propertySeed(33), numRuns: 60 },
    );
  });
});
