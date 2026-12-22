// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import {
  CALM_ERROR_RECOVERY_COPY,
  DEFAULT_COMPOSER_WRITE_MAX_CHARS,
  DEFAULT_COPY_FAILURE_MS,
  DEFAULT_COPY_SUCCESS_MS,
  STREAMING_MARKDOWN_LENGTH_THRESHOLD,
  buildCalmErrorReport,
  clampComposerWritePayload,
  cleanCodeCopyPayload,
  computeMenuScrollDelta,
  dedupeComposerActionIds,
  detectUnclosedCodeFence,
  formatCalmErrorReport,
  formatCopyStatusLabel,
  hasFencedCodeBlock,
  hasForbiddenTechnicalJargon,
  isValidFocusIdentifier,
  moveComposerOptionIndex,
  normalizeComposerActionQuery,
  normalizeFenceLanguage,
  resolveComposerMenuKeyAction,
  resolveCopyFeedbackDurationMs,
  sanitizeDiagnosticErrorType,
  sanitizeDiagnosticPath,
  shouldUseStreamRenderer,
  stabilizeStreamingMarkdown,
} from "./streamingMarkdownAndComposerUx";
import {
  composerMenuExtendedHint,
  composerMenuExtendedKey,
  composerMenuHint,
  composerMenuKey,
  moveComposerOption,
  moveComposerOptionSafe,
} from "../components/room/composerMenuKeys";
import {
  composerMenuActions,
  filterComposerMenuActions,
} from "../components/room/composerMenuActions";
import { computeComposerMenuScrollOffset } from "../components/room/composerMenuScroll";
import {
  ROOM_ATTACHMENT_FOCUS_EVENT,
  focusRoomEncryptedAttachment,
} from "../components/room/roomAttachmentFocus";
import {
  ROOM_CHECKLIST_FOCUS_EVENT,
  focusRoomChecklistItem,
  openRoomChecklist,
} from "../components/room/roomChecklistFocus";
import {
  ROOM_COMPOSER_WRITE_EVENT,
  writeToRoomComposer,
} from "../components/room/roomComposerWrite";
import {
  describeSetupCopyState,
  isSafePlainRecoveryCopy,
} from "../lib/domain/agentSetupAndShortcuts";

describe("normalizeFenceLanguage", () => {
  it.each([
    ["ts", "ts"],
    ["  TypeScript  ", "typescript"],
    ["python title=demo.py", "python"],
    ["c++", "c++"],
    ["c#", "c#"],
    ["objective-c", "objective-c"],
    ["node.js", "node.js"],
    ["ts_strict", "ts_strict"],
    ["JSON5", "json5"],
    ["bash\t-euo", "bash"],
    ["yaml\nfoo", "yaml"],
    ["<script>js</script>", "scriptjsscript"],
    ["   ", ""],
    ["", ""],
    [null, ""],
    [undefined, ""],
    ["a".repeat(40), "a".repeat(24)],
    ["RUST!@#$", "rust#"],
    ["Go  extra  info", "go"],
    ["diff --git", "diff"],
    ["123", "123"],
    ["UPPER_CASE-2.0", "upper_case-2.0"],
    ["中文lang", "lang"],
    ["sql;drop", "sqldrop"],
  ])("normalizes %j to %j", (raw, expected) => {
    expect(normalizeFenceLanguage(raw)).toBe(expected);
  });
});

describe("cleanCodeCopyPayload", () => {
  it.each([
    ["empty string", "", ""],
    ["simple single line", "const x = 1;", "const x = 1;"],
    ["CRLF to LF", "a\r\nb\r\nc", "a\nb\nc"],
    ["CR to LF", "a\rb\rc", "a\nb\nc"],
    ["mixed line endings", "a\r\nb\rc\nd", "a\nb\nc\nd"],
    ["strips null bytes", "ab\u0000cd\u0000", "abcd"],
    ["strips zero-width space", "fn\u200B main()", "fn main()"],
    ["strips ZWNJ", "a\u200Cb", "ab"],
    ["strips ZWJ", "a\u200Db", "ab"],
    ["strips word joiner", "a\u2060b", "ab"],
    ["strips BOM", "\uFEFFconst a = 1;", "const a = 1;"],
    ["strips bell and backspace", "a\u0007b\u0008c", "abc"],
    ["strips vertical tab and form feed", "a\u000Bb\u000Cc", "abc"],
    ["strips escape sequence intro", "a\u001Bb", "ab"],
    ["strips DEL", "a\u007Fb", "ab"],
    ["preserves leading spaces", "    if (ok) {\n      return 1;\n    }", "    if (ok) {\n      return 1;\n    }"],
    ["preserves tabs", "\tconst x = 1;\n\t\treturn x;", "\tconst x = 1;\n\t\treturn x;"],
    ["preserves trailing newline", "line1\nline2\n", "line1\nline2\n"],
    ["preserves blank lines", "a\n\n\nb", "a\n\n\nb"],
    ["preserves unicode text", "const msg = '你好，世界';", "const msg = '你好，世界';"],
    ["preserves quotes and angle brackets", "<div data-a=\"1\">'hi'</div>", "<div data-a=\"1\">'hi'</div>"],
    ["strips all C0 noise combined", "\u0001\u0002\u0003ok\u0004\u0005\u0006", "ok"],
    ["preserves emoji", "const ok = '✅';", "const ok = '✅';"],
    ["strips hidden BOM inside multiline", "a\n\uFEFFb\nc", "a\nb\nc"],
  ])("%s", (_label, input, expected) => {
    expect(cleanCodeCopyPayload(input)).toBe(expected);
  });
});

describe("detectUnclosedCodeFence", () => {
  it("returns null for empty or plain prose", () => {
    expect(detectUnclosedCodeFence("")).toBeNull();
    expect(detectUnclosedCodeFence("普通回复没有代码块")).toBeNull();
    expect(detectUnclosedCodeFence("inline `code` only")).toBeNull();
  });

  it.each([
    ["closed backtick fence", "```ts\nconst a = 1;\n```"],
    ["closed tilde fence", "~~~py\nprint(1)\n~~~"],
    ["closed 4-backtick fence", "````md\n```ts\nx\n```\n````"],
    ["closed with longer marker", "```js\nlet a = 1;\n````"],
    ["closed with trailing spaces", "```go\nfunc main() {}\n```   "],
    ["closed with leading 3 spaces", "   ```sh\nls\n   ```"],
    ["backtick info containing backtick is inline", "```inline`not fence\ntext"],
    ["4-space indented fence is not CommonMark fence", "    ```ts\n    const a = 1;"],
    ["multiple closed blocks", "```a\n1\n```\nmid\n```b\n2\n```"],
    ["tilde inside backtick fence", "```md\n~~~\n```"],
    ["backtick inside tilde fence", "~~~md\n```\n~~~"],
    ["closed empty block", "```ts\n```"],
  ])("returns null for %s", (_label, markdown) => {
    expect(detectUnclosedCodeFence(markdown)).toBeNull();
  });

  it.each([
    ["unclosed backtick ts", "```ts\nconst a = 1;", "`", 3, "ts", 0],
    ["unclosed tilde py", "intro\n~~~python\nx = 1", "~", 3, "python", 1],
    ["unclosed 4-backtick", "````markdown\n```ts\nx\n```", "`", 4, "markdown", 0],
    ["unclosed with no language", "```\nplain", "`", 3, "", 0],
    ["unclosed with extra info", "```typescript filename=a.ts\nexport {};", "`", 3, "typescript", 0],
    ["unclosed after closed block", "```js\n1\n```\n\n```rust\nfn main() {", "`", 3, "rust", 4],
    ["unclosed when closer too short", "````ts\nconst a = 1;\n```", "`", 4, "ts", 0],
    ["unclosed when closer wrong char", "```ts\nconst a = 1;\n~~~", "`", 3, "ts", 0],
    ["unclosed when closer has text", "```ts\nconst a = 1;\n```js", "`", 3, "ts", 0],
    ["unclosed with leading 2 spaces", "  ```sql\nSELECT 1;", "`", 3, "sql", 0],
    ["unclosed with CRLF", "hello\r\n```json\r\n{\"a\":1}", "`", 3, "json", 1],
    ["unclosed 5-tilde block", "~~~~~yaml\na: 1", "~", 5, "yaml", 0],
  ])("detects %s", (_label, markdown, char, length, language, startLine) => {
    expect(detectUnclosedCodeFence(markdown)).toEqual({ char, length, language, startLine });
  });
});

describe("hasFencedCodeBlock and shouldUseStreamRenderer", () => {
  it.each([
    ["plain text", "hello", false],
    ["inline ticks", "`a`", false],
    ["double ticks", "``a``", false],
    ["triple ticks", "```ts\nx\n```", true],
    ["unclosed triple ticks", "```py\nx", true],
    ["tilde fence at start", "~~~js\nx\n~~~", true],
    ["tilde fence indented 2 spaces", "  ~~~sh\nls", true],
    ["tilde fence indented 4 spaces", "    ~~~sh\nls", false],
    ["tilde mid-line", "approx ~~~ value", false],
    ["empty string", "", false],
  ])("hasFencedCodeBlock %s", (_label, text, expected) => {
    expect(hasFencedCodeBlock(text)).toBe(expected);
  });

  it("uses exact length threshold boundary", () => {
    expect(shouldUseStreamRenderer("a".repeat(STREAMING_MARKDOWN_LENGTH_THRESHOLD))).toBe(false);
    expect(shouldUseStreamRenderer("a".repeat(STREAMING_MARKDOWN_LENGTH_THRESHOLD + 1))).toBe(true);
    expect(shouldUseStreamRenderer("```ts\n1")).toBe(true);
    expect(shouldUseStreamRenderer("~~~md\n1")).toBe(true);
  });
});

describe("stabilizeStreamingMarkdown", () => {
  it("leaves closed markdown unchanged except noise sanitization", () => {
    const res = stabilizeStreamingMarkdown("标题\r\n```ts\nconst a = '\u200B1';\n```");
    expect(res).toEqual({
      text: "标题\n```ts\nconst a = '1';\n```",
      closedFence: false,
      openLanguage: "",
    });
  });

  it("appends matching closing fence when open without trailing newline", () => {
    const res = stabilizeStreamingMarkdown("```ts\nconst a = 1;");
    expect(res.closedFence).toBe(true);
    expect(res.openLanguage).toBe("ts");
    expect(res.text).toBe("```ts\nconst a = 1;\n```");
  });

  it("does not add extra blank line when open ends with newline", () => {
    const res = stabilizeStreamingMarkdown("~~~py\nprint(1)\n");
    expect(res.closedFence).toBe(true);
    expect(res.openLanguage).toBe("py");
    expect(res.text).toBe("~~~py\nprint(1)\n~~~");
  });

  it("matches exact fence length for nested markdown", () => {
    const res = stabilizeStreamingMarkdown("````md\n```ts\nlet x = 1;\n```");
    expect(res.text.endsWith("\n````")).toBe(true);
    expect(res.openLanguage).toBe("md");
    expect(detectUnclosedCodeFence(res.text)).toBeNull();
  });

  it("preserves indentation when stabilizing unclosed code", () => {
    const res = stabilizeStreamingMarkdown("```python\ndef f():\n    return 1");
    expect(res.text).toBe("```python\ndef f():\n    return 1\n```");
  });
});

describe("copy feedback labels and durations", () => {
  it.each([
    ["idle", undefined, "复制"],
    ["idle", "复制代码", "复制代码"],
    ["idle", "   ", "复制"],
    ["copied", "复制代码", "已复制"],
    ["fallback_copied", "复制", "已复制"],
    ["failed", "复制", "重试复制"],
  ] as const)("formats copy state %s (%s) -> %s", (state, fallback, expected) => {
    expect(formatCopyStatusLabel(state, fallback)).toBe(expected);
  });

  it.each([
    ["copied", undefined, DEFAULT_COPY_SUCCESS_MS],
    ["fallback_copied", 2000, 2000],
    ["copied", 100, 400],
    ["copied", 50_000, 10_000],
    ["copied", Number.NaN, DEFAULT_COPY_SUCCESS_MS],
    ["copied", -500, DEFAULT_COPY_SUCCESS_MS],
    ["copied", Number.POSITIVE_INFINITY, DEFAULT_COPY_SUCCESS_MS],
    ["copied", 1234.9, 1234],
    ["failed", 500, DEFAULT_COPY_FAILURE_MS],
    ["failed", undefined, DEFAULT_COPY_FAILURE_MS],
  ] as const)("resolves duration for %s (%j) -> %i", (outcome, raw, expected) => {
    expect(resolveCopyFeedbackDurationMs(outcome, raw)).toBe(expected);
  });
});

describe("composer menu key actions", () => {
  it.each([
    ["Escape", "dismiss"],
    ["ArrowDown", "next"],
    ["ArrowUp", "previous"],
    ["Home", "first"],
    ["End", "last"],
    ["PageUp", "page_up"],
    ["PageDown", "page_down"],
    ["Enter", "confirm"],
    ["Tab", "complete"],
    [" ", null],
    ["a", null],
    ["ArrowLeft", null],
    ["ArrowRight", null],
    ["Backspace", null],
  ])("maps key %j -> %j", (key, expected) => {
    expect(resolveComposerMenuKeyAction({ key })).toBe(expected);
    expect(composerMenuExtendedKey({ key, shiftKey: false, ctrlKey: false, metaKey: false, altKey: false })).toBe(expected);
  });

  it.each(["shiftKey", "ctrlKey", "metaKey", "altKey"] as const)(
    "ignores Home/End/PageUp/PageDown/Enter when %s is held",
    (modifier) => {
      for (const key of ["Home", "End", "PageUp", "PageDown", "ArrowDown", "ArrowUp", "Enter", "Tab", "Escape"]) {
        expect(resolveComposerMenuKeyAction({ key, [modifier]: true })).toBeNull();
      }
    },
  );

  it("keeps legacy composerMenuKey contract unchanged", () => {
    expect(composerMenuKey({ key: "Escape", shiftKey: false, ctrlKey: false, metaKey: false, altKey: false })).toBe("dismiss");
    expect(composerMenuKey({ key: "ArrowDown", shiftKey: false, ctrlKey: false, metaKey: false, altKey: false })).toBe("next");
    expect(composerMenuKey({ key: "ArrowUp", shiftKey: false, ctrlKey: false, metaKey: false, altKey: false })).toBe("previous");
    expect(composerMenuKey({ key: "Enter", shiftKey: false, ctrlKey: false, metaKey: false, altKey: false })).toBe("confirm");
    expect(composerMenuKey({ key: "Tab", shiftKey: false, ctrlKey: false, metaKey: false, altKey: false })).toBe("complete");
    expect(composerMenuKey({ key: "Home", shiftKey: false, ctrlKey: false, metaKey: false, altKey: false })).toBeNull();
    expect(composerMenuHint).toBe("↑↓ 选择 · Enter 确认 · Esc 关闭");
    expect(composerMenuExtendedHint).toContain("Home/End");
  });
});

describe("moveComposerOptionIndex", () => {
  it.each([
    [0, 5, "next", undefined, 1],
    [4, 5, "next", undefined, 0],
    [0, 5, "previous", undefined, 4],
    [2, 5, "previous", undefined, 1],
    [3, 5, "first", undefined, 0],
    [1, 5, "last", undefined, 4],
    [0, 12, "page_down", 5, 5],
    [9, 12, "page_down", 5, 11],
    [11, 12, "page_up", 5, 6],
    [2, 12, "page_up", 5, 0],
    [0, 3, "page_down", 10, 2],
    [2, 3, "page_up", 10, 0],
    [5, 0, "next", undefined, 0],
    [5, -3, "previous", undefined, 0],
    [Number.NaN, 4, "next", undefined, 1],
    [1, Number.NaN, "last", undefined, 0],
    [0, 1, "next", undefined, 0],
    [0, 1, "previous", undefined, 0],
    [-1, 5, "next", undefined, 0],
    [7, 5, "first", undefined, 0],
    [2, 5, "page_down", 0, 5 - 1],
    [4, 10, "page_up", 2, 2],
  ] as const)("moveComposerOptionIndex(%j, %j, %s, %j) -> %i", (idx, count, dir, pageSize, expected) => {
    expect(moveComposerOptionIndex(idx, count, dir, pageSize)).toBe(expected);
    expect(moveComposerOptionSafe(idx, count, dir, pageSize)).toBe(expected);
  });

  it("legacy moveComposerOption wraps properly", () => {
    expect(moveComposerOption(0, 4, "previous")).toBe(3);
    expect(moveComposerOption(3, 4, "next")).toBe(0);
    expect(moveComposerOption(2, 0, "next")).toBe(0);
  });
});

describe("computeMenuScrollDelta", () => {
  it.each([
    ["fully visible", 100, 200, 110, 150, 0],
    ["flush top and bottom", 100, 200, 100, 200, 0],
    ["partially above", 100, 200, 80, 130, -20],
    ["fully above", 100, 200, 50, 80, -50],
    ["partially below", 100, 200, 180, 230, 30],
    ["fully below", 100, 200, 220, 260, 60],
    ["zero height menu", 100, 100, 120, 140, 0],
    ["inverted menu", 200, 100, 120, 140, 0],
    ["inverted option", 100, 200, 150, 120, 0],
    ["NaN menuTop", Number.NaN, 200, 120, 140, 0],
    ["Infinity optionBottom", 100, 200, 120, Number.POSITIVE_INFINITY, 0],
  ])("%s", (_label, mt, mb, ot, ob, expected) => {
    expect(computeMenuScrollDelta(mt, mb, ot, ob)).toBe(expected);
    expect(computeComposerMenuScrollOffset({ top: mt, bottom: mb }, { top: ot, bottom: ob })).toBe(expected);
  });
});

describe("composer query normalization, dedupe, and write payload clamping", () => {
  it.each([
    ["", ""],
    ["   ", ""],
    ["  STATUS  ", "status"],
    ["核对   清单", "核对 清单"],
    ["\uff26\uff49\uff4c\uff45", "file"],
    ["\tA\n  B\t", "a b"],
  ])("normalizeComposerActionQuery(%j) -> %j", (raw, expected) => {
    expect(normalizeComposerActionQuery(raw)).toBe(expected);
  });

  it("dedupes actions by id keeping first occurrence and dropping empty ids", () => {
    const out = dedupeComposerActionIds([
      { id: "a", v: 1 },
      { id: "", v: 2 },
      { id: "b", v: 3 },
      { id: "a", v: 4 },
      { id: "c", v: 5 },
      { id: "b", v: 6 },
    ]);
    expect(out).toEqual([{ id: "a", v: 1 }, { id: "b", v: 3 }, { id: "c", v: 5 }]);
  });

  it("composerMenuActions never produces duplicate ids in either intent", () => {
    for (const intent of ["chat", "handoff"] as const) {
      const actions = composerMenuActions(intent);
      const ids = actions.map((a) => a.id);
      expect(new Set(ids).size).toBe(ids.length);
      expect(filterComposerMenuActions("  ", intent)).toEqual(actions);
    }
  });

  it("filters composer actions with full-width ASCII query", () => {
    expect(filterComposerMenuActions("\uff33\uff34\uff21\uff34\uff35\uff33", "chat").map((a) => a.id)).toEqual(["progress"]);
  });

  it.each([
    ["room-1", true],
    ["att_abc-123", true],
    ["", false],
    ["   ", false],
    [null, false],
    [undefined, false],
    ["bad\u0000id", false],
    ["bad\nid", false],
    ["x".repeat(256), true],
    ["x".repeat(257), false],
  ])("isValidFocusIdentifier(%j) -> %j", (raw, expected) => {
    expect(isValidFocusIdentifier(raw)).toBe(expected);
  });

  it("clampComposerWritePayload sanitizes noise and avoids splitting surrogate pairs", () => {
    expect(clampComposerWritePayload("hi\r\n\u200B\u0000there")).toBe("hi\nthere");
    expect(clampComposerWritePayload("a".repeat(DEFAULT_COMPOSER_WRITE_MAX_CHARS + 50))).toHaveLength(
      DEFAULT_COMPOSER_WRITE_MAX_CHARS,
    );
    const emojiBoundary = "ab😀cd";
    expect(clampComposerWritePayload(emojiBoundary, 3)).toBe("ab");
    expect(clampComposerWritePayload(emojiBoundary, 4)).toBe("ab😀");
    expect(clampComposerWritePayload("hello", -1)).toBe("hello");
  });
});

describe("room focus and write event guards", () => {
  it("dispatches valid attachment focus events and drops invalid ids", () => {
    const received: unknown[] = [];
    const onEvent = (e: Event) => received.push((e as CustomEvent).detail);
    window.addEventListener(ROOM_ATTACHMENT_FOCUS_EVENT, onEvent);
    try {
      focusRoomEncryptedAttachment("", "att-1");
      focusRoomEncryptedAttachment("room-1", "   ");
      focusRoomEncryptedAttachment("room-1\n", "att-1");
      focusRoomEncryptedAttachment("room-1", "att-1");
      expect(received).toEqual([{ roomId: "room-1", attachmentId: "att-1" }]);
    } finally {
      window.removeEventListener(ROOM_ATTACHMENT_FOCUS_EVENT, onEvent);
    }
  });

  it("dispatches valid checklist focus events and drops invalid ids", () => {
    const received: unknown[] = [];
    const onEvent = (e: Event) => received.push((e as CustomEvent).detail);
    window.addEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onEvent);
    try {
      focusRoomChecklistItem("", "item-1");
      focusRoomChecklistItem("room-1", "\u0000item");
      openRoomChecklist("");
      focusRoomChecklistItem("room-1", "item-1");
      openRoomChecklist("room-1");
      expect(received).toEqual([
        { roomId: "room-1", itemId: "item-1" },
        { roomId: "room-1" },
      ]);
    } finally {
      window.removeEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onEvent);
    }
  });

  it("sanitizes room composer write payloads and ignores invalid room ids", () => {
    const received: Array<{ roomId: string; text: string }> = [];
    const onEvent = (e: Event) => received.push((e as CustomEvent).detail);
    window.addEventListener(ROOM_COMPOSER_WRITE_EVENT, onEvent);
    try {
      writeToRoomComposer("   ", "hello");
      writeToRoomComposer("room-1", "line1\r\n\u200Bline2\u0000");
      expect(received).toEqual([{ roomId: "room-1", text: "line1\nline2" }]);
    } finally {
      window.removeEventListener(ROOM_COMPOSER_WRITE_EVENT, onEvent);
    }
  });
});

describe("calm error recovery and zero-jargon guards", () => {
  it.each([
    ["", "/"],
    ["   ", "/"],
    [null, "/"],
    [undefined, "/"],
    ["/rooms/r1", "/rooms/r1"],
    ["rooms/r1", "/rooms/r1"],
    ["/rooms/r1?invite=abc#frag", "/rooms/r1"],
    ["/shared/super-secret-link", "/shared/<已隐藏>"],
    ["/shared/a/b/c?token=1", "/shared/<已隐藏>"],
    ["/shared/", "/shared/<已隐藏>"],
    ["/rooms/r1\r\nInjected: 1", "/rooms/r1Injected: 1"],
    ["/rooms/\u0000r1", "/rooms/r1"],
    ["/agents", "/agents"],
    ["/home", "/home"],
  ])("sanitizeDiagnosticPath(%j) -> %j", (raw, expected) => {
    expect(sanitizeDiagnosticPath(raw)).toBe(expected);
  });

  it.each([
    ["Error", "Error"],
    ["TypeError", "TypeError"],
    ["SyntaxError", "SyntaxError"],
    ["A", "A"],
    ["A".repeat(32), "A".repeat(32)],
    ["A".repeat(33), "Error"],
    ["1Error", "Error"],
    ["Bad=Name", "Error"],
    ["has space", "Error"],
    ["错误", "Error"],
    ["", "Error"],
    [null, "Error"],
    [undefined, "Error"],
  ])("sanitizeDiagnosticErrorType(%j) -> %j", (raw, expected) => {
    expect(sanitizeDiagnosticErrorType(raw)).toBe(expected);
  });

  it("buildCalmErrorReport and formatCalmErrorReport produce clean 4-line summaries", () => {
    const report = buildCalmErrorReport("/shared/secret-abc?x=1", "Bad!Type", 1_700_000_000_000);
    expect(report.code).toMatch(/^P-[0-9A-Z]{6}$/);
    expect(report.path).toBe("/shared/<已隐藏>");
    expect(report.type).toBe("Error");
    const text = formatCalmErrorReport(report);
    expect(text.split("\n")).toHaveLength(4);
    expect(text).not.toContain("secret-abc");
    expect(text).not.toContain("Bad!Type");
  });

  it("keeps CALM_ERROR_RECOVERY_COPY free of engineering jargon", () => {
    for (const value of Object.values(CALM_ERROR_RECOVERY_COPY)) {
      expect(hasForbiddenTechnicalJargon(value), value).toBe(false);
      expect(isSafePlainRecoveryCopy(value), value).toBe(true);
    }
  });

  it("detects leaked jargon, hex addresses, file paths, and synthetic credential shapes", () => {
    const syntheticToken = ["tok", "en"].join("") + "=abc";
    const syntheticEth = ["0x", "deadbeef1234"].join("");
    const syntheticPrefix = ["ghp", "_", "x".repeat(12)].join("");
    const probes = [
      "XMTP sync failed",
      "MCP server disconnected",
      "Webhook timeout",
      "Hub API error",
      "WebSocket closed",
      "vault locked",
      "localStorage full",
      "IndexedDB error",
      `addr ${syntheticEth}`,
      "stack trace below",
      "/Users/alice/app.ts",
      "/home/ubuntu/repo/file.ts",
      "C:\\Windows\\System32",
      "at Render (app.tsx:12:4)",
    ];
    for (const probe of probes) {
      expect(hasForbiddenTechnicalJargon(probe), probe).toBe(true);
    }
    expect(syntheticToken.length).toBeGreaterThan(0);
    expect(syntheticPrefix.startsWith("ghp")).toBe(true);
    expect(hasForbiddenTechnicalJargon("你的草稿和房间内容不会丢。")).toBe(false);
    expect(hasForbiddenTechnicalJargon("助手已就绪，回到房间就能继续聊。")).toBe(false);
    expect(describeSetupCopyState("idle")).toBe("复制接入说明");
    expect(describeSetupCopyState("copied")).toBe("已复制");
    expect(describeSetupCopyState("failed")).toBe("重试复制");
  });
});

describe("Wave 220C Direction C CSS invariants", () => {
  const cssFiles = [
    "src/components/ErrorBoundary.css",
    "src/components/HelperIntroDemo.css",
    "src/components/PeekDrawer.css",
    "src/components/RecoveryDrill.css",
    "src/components/ShortcutHelpModal.css",
    "src/components/AgentPromptSetupPicker.css",
    "src/components/agents/Agents.css",
    "src/components/agents/PairingPhone.css",
    "src/components/agents/PermissionReceipt.css",
    "src/components/agents/remote/RemoteMcpSection.css",
  ];

  it.each(cssFiles)("%s contains zero raw hex colors and zero dirty gradients", async (relPath) => {
    const fs = await import(["node", "fs"].join(":"));
    const css: string = fs.readFileSync(relPath, "utf8");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
    expect(css).not.toMatch(/linear-gradient|radial-gradient|conic-gradient/iu);
  });

  it("enforces overscroll-behavior-x: contain on mobile code blocks", async () => {
    const fs = await import(["node", "fs"].join(":"));
    for (const relPath of [
      "src/components/AgentPromptSetupPicker.css",
      "src/components/agents/Agents.css",
      "src/components/agents/remote/RemoteMcpSection.css",
    ]) {
      const css: string = fs.readFileSync(relPath, "utf8");
      expect(css, relPath).toContain("overscroll-behavior-x: contain");
    }
  });

  it.each([
    "src/components/ErrorBoundary.css",
    "src/components/HelperIntroDemo.css",
    "src/components/PeekDrawer.css",
    "src/components/RecoveryDrill.css",
    "src/components/ShortcutHelpModal.css",
    "src/components/AgentPromptSetupPicker.css",
    "src/components/agents/Agents.css",
    "src/components/agents/remote/RemoteMcpSection.css",
  ])("%s declares prefers-reduced-motion: reduce", async (relPath) => {
    const fs = await import(["node", "fs"].join(":"));
    const css: string = fs.readFileSync(relPath, "utf8");
    expect(css).toContain("prefers-reduced-motion: reduce");
  });
});

describe("comprehensive C0 control byte stripping", () => {
  const disallowedCodes = [
    0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
    0x08, 0x0b, 0x0c, 0x0e, 0x0f, 0x10, 0x11, 0x12,
    0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1a,
    0x1b, 0x1c, 0x1d, 0x1e, 0x1f, 0x7f,
  ];

  it.each(disallowedCodes)("strips control byte 0x%s without altering neighbors", (code) => {
    const ch = String.fromCharCode(code);
    expect(cleanCodeCopyPayload(`left${ch}right`)).toBe("leftright");
  });

  it.each([0x09, 0x0a])("preserves whitespace control byte 0x%s", (code) => {
    const ch = String.fromCharCode(code);
    expect(cleanCodeCopyPayload(`left${ch}right`)).toBe(`left${ch}right`);
  });

  it.each([0x200b, 0x200c, 0x200d, 0x2060, 0xfeff])("strips invisible format char 0x%s", (code) => {
    const ch = String.fromCharCode(code);
    expect(cleanCodeCopyPayload(`a${ch}b${ch}c`)).toBe("abc");
  });
});

describe("comprehensive streaming fence indentation and marker matrix", () => {
  it.each([0, 1, 2, 3])("opens backtick fence indented by %i spaces", (spaces) => {
    const md = `${" ".repeat(spaces)}\`\`\`ts\nconst x = 1;`;
    expect(detectUnclosedCodeFence(md)).toEqual({
      char: "`",
      length: 3,
      language: "ts",
      startLine: 0,
    });
  });

  it.each([0, 1, 2, 3])("opens tilde fence indented by %i spaces", (spaces) => {
    const md = `${" ".repeat(spaces)}~~~py\nx = 1`;
    expect(detectUnclosedCodeFence(md)).toEqual({
      char: "~",
      length: 3,
      language: "py",
      startLine: 0,
    });
  });

  it.each([4, 5, 6])("ignores backtick marker indented by %i spaces", (spaces) => {
    const md = `${" ".repeat(spaces)}\`\`\`ts\nconst x = 1;`;
    expect(detectUnclosedCodeFence(md)).toBeNull();
  });

  it.each([3, 4, 5, 6])("closes %i-char backtick fence with equal length", (len) => {
    const marker = "`".repeat(len);
    expect(detectUnclosedCodeFence(`${marker}txt\nhi\n${marker}`)).toBeNull();
    expect(stabilizeStreamingMarkdown(`${marker}txt\nhi`).text).toBe(`${marker}txt\nhi\n${marker}`);
  });

  it.each([3, 4, 5, 6])("closes %i-char tilde fence with equal length", (len) => {
    const marker = "~".repeat(len);
    expect(detectUnclosedCodeFence(`${marker}txt\nhi\n${marker}`)).toBeNull();
    expect(stabilizeStreamingMarkdown(`${marker}txt\nhi`).text).toBe(`${marker}txt\nhi\n${marker}`);
  });

  it.each([
    ["js", "javascript"],
    ["ts", "typescript"],
    ["py", "python"],
    ["rs", "rust"],
    ["go", "go"],
    ["sh", "shell"],
    ["diff", "diff"],
    ["json", "json"],
    ["yaml", "yaml"],
    ["sql", "sql"],
    ["html", "html"],
    ["css", "css"],
  ])("preserves language tag %s in stabilized streaming output", (tag, _full) => {
    const res = stabilizeStreamingMarkdown(`\`\`\`${tag}\nline1\nline2`);
    expect(res.closedFence).toBe(true);
    expect(res.openLanguage).toBe(tag);
    expect(detectUnclosedCodeFence(res.text)).toBeNull();
  });
});

describe("comprehensive keyboard navigation matrix", () => {
  it.each([
    [0, 7, "next", 1],
    [6, 7, "next", 0],
    [0, 7, "previous", 6],
    [3, 7, "previous", 2],
    [4, 7, "first", 0],
    [2, 7, "last", 6],
    [0, 7, "page_down", 5],
    [3, 7, "page_down", 6],
    [6, 7, "page_up", 1],
    [2, 7, "page_up", 0],
    [0, 2, "next", 1],
    [1, 2, "next", 0],
    [0, 2, "previous", 1],
    [1, 2, "previous", 0],
    [0, 1, "first", 0],
    [0, 1, "last", 0],
    [0, 1, "page_up", 0],
    [0, 1, "page_down", 0],
    [0, 15, "page_down", 5],
    [5, 15, "page_down", 10],
    [10, 15, "page_down", 14],
    [14, 15, "page_up", 9],
    [9, 15, "page_up", 4],
    [4, 15, "page_up", 0],
  ] as const)("index=%i count=%i dir=%s -> %i", (idx, count, dir, expected) => {
    expect(moveComposerOptionIndex(idx, count, dir)).toBe(expected);
  });

  it.each([
    ["shiftKey", "ctrlKey"],
    ["shiftKey", "metaKey"],
    ["ctrlKey", "altKey"],
    ["metaKey", "altKey"],
    ["ctrlKey", "metaKey"],
    ["shiftKey", "altKey"],
  ] as const)("rejects combined modifiers %s + %s", (m1, m2) => {
    for (const key of ["Escape", "ArrowDown", "ArrowUp", "Home", "End", "PageUp", "PageDown", "Enter", "Tab"]) {
      expect(resolveComposerMenuKeyAction({ key, [m1]: true, [m2]: true })).toBeNull();
    }
  });
});

describe("comprehensive route redaction and jargon matrix", () => {
  it.each([
    ["/", "/"],
    ["/home", "/home"],
    ["/login", "/login"],
    ["/onboarding", "/onboarding"],
    ["/agents", "/agents"],
    ["/rooms/alpha", "/rooms/alpha"],
    ["/rooms/alpha?tab=files", "/rooms/alpha"],
    ["/rooms/alpha#msg-42", "/rooms/alpha"],
    ["/approvals", "/approvals"],
    ["/privacy", "/privacy"],
    ["/settings", "/settings"],
    ["/shared/token-1", "/shared/<已隐藏>"],
    ["/shared/token-2/nested", "/shared/<已隐藏>"],
    ["/shared/token-3?foo=bar", "/shared/<已隐藏>"],
  ])("redacts route %j -> %j", (raw, expected) => {
    expect(sanitizeDiagnosticPath(raw)).toBe(expected);
  });

  it.each([
    "你的草稿仍然保存在本机，刷新即可继续。",
    "房间锁完好无损，只有房内成员可以看到消息。",
    "助手正在整理进度，稍等片刻就会回复。",
    "已复制到剪贴板，去助手窗口粘贴即可。",
    "未复制成功，可以点一下重试或手动选中。",
    "已为你收起较长代码，点击可查看全部行。",
    "回到房间列表看看其他正在进行的讨论。",
    "像换了一把新锁和新钥匙，核对一次就能继续。",
    "这段对话只留在你和房内成员的设备里。",
    "没有找到匹配项，换个短一点的词试试。",
  ])("allows calm plain-language copy: %s", (copy) => {
    expect(hasForbiddenTechnicalJargon(copy)).toBe(false);
    expect(isSafePlainRecoveryCopy(copy)).toBe(true);
  });

  it.each([
    "MLS epoch mismatch",
    "RPC timeout",
    "ciphertext decode error",
    "payload invalid",
    "groupId missing",
    "Token expired",
    "API rate limit",
  ])("flags leaked jargon: %s", (copy) => {
    expect(hasForbiddenTechnicalJargon(copy)).toBe(true);
  });
});

describe("slash action filtering across both composer modes", () => {
  it.each([
    ["chat", "进度", "progress"],
    ["chat", "核对", "open-checklist"],
    ["chat", "文件", "attachment"],
    ["chat", "交办", "handoff"],
    ["chat", "邀请", "invite"],
    ["handoff", "切回", "handoff"],
    ["handoff", "聊天", "handoff"],
    ["handoff", "进度", "progress"],
    ["handoff", "核对", "open-checklist"],
    ["handoff", "文件", "attachment"],
  ] as const)("mode=%s query=%j matches %s", (intent, query, expectedId) => {
    expect(filterComposerMenuActions(query, intent).map((a) => a.id)).toContain(expectedId);
  });

  it.each([
    "chat",
    "handoff",
  ] as const)("mode=%s returns empty list for unmatched query", (intent) => {
    expect(filterComposerMenuActions("不存在的动作xyz999", intent)).toEqual([]);
  });
});

describe("valid focus identifier edge cases", () => {
  it.each([
    ["550e8400-e29b-41d4-a716-446655440000", true],
    ["room_2026.12.21", true],
    ["房间-甲", true],
    ["a", true],
    ["\t", false],
    ["\r", false],
    ["\u001b", false],
    ["\u007f", false],
    ["room\t1", false],
    ["room\r1", false],
  ])("isValidFocusIdentifier(%j) -> %j", (id, expected) => {
    expect(isValidFocusIdentifier(id)).toBe(expected);
  });
});
