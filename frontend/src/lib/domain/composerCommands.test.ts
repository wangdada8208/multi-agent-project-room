import { describe, expect, it } from "vitest";
import {
  extractComposerCommand,
  filterComposerCommandActions,
  isStandaloneComposerCommand,
  removeComposerCommandLine,
  parseComposerActionQuery,
  serializeComposerSubmission,
} from "./composerCommands";

describe("extractComposerCommand", () => {
  it("recognizes a known action at a new line while marking mixed input as not standalone", () => {
    const input = "先保留这段草稿\n/锁定";
    const match = extractComposerCommand(input);
    expect(match?.command).toEqual({ type: "room.lock" });
    expect(match && isStandaloneComposerCommand(input, match)).toBe(false);
  });

  it("treats whitespace around one command as standalone", () => {
    const input = "\n/搜索 价格\n";
    const match = extractComposerCommand(input);
    expect(match?.command).toEqual({ type: "room.search", query: "价格" });
    expect(match && isStandaloneComposerCommand(input, match)).toBe(true);
  });

  it("removes only the command line and preserves the rest of the draft", () => {
    const input = "先保留这段草稿\n/搜索 价格\n后面也要保留";
    const match = extractComposerCommand(input);
    expect(match).not.toBeNull();
    expect(match && removeComposerCommandLine(input, match)).toBe("先保留这段草稿\n后面也要保留");
  });
});

describe("parseComposerActionQuery", () => {
  it("opens only for a slash at the start of input or a new line", () => {
    expect(parseComposerActionQuery("/")?.query).toBe("");
    expect(parseComposerActionQuery("第一行\n/待", 7)?.query).toBe("待");
    expect(parseComposerActionQuery("https://example.com/a/b")).toBeNull();
    expect(parseComposerActionQuery("2026/11/30")).toBeNull();
    expect(parseComposerActionQuery("空格 /")).toBeNull();
    expect(parseComposerActionQuery("/待办 ")).toBeNull();
  });
});

describe("serializeComposerSubmission", () => {
  it("serializes recipient pills back to the compatible mention prefix", () => {
    expect(serializeComposerSubmission({
      text: "请把这三项整理成今天能验收的结果",
      intent: "chat",
      recipients: [
        { key: "seat-1", label: "小林", kind: "assistant" },
        { key: "seat-1", label: "小林", kind: "assistant" },
      ],
    })).toBe("@小林 请把这三项整理成今天能验收的结果");
  });

  it("uses plain Chinese handoff framing without new metadata", () => {
    expect(serializeComposerSubmission({
      text: "请把这三项整理成今天能验收的结果",
      intent: "handoff",
      recipients: [{ key: "seat-1", label: "小林", kind: "assistant" }],
    })).toBe("@小林 【交办】请把这三项整理成今天能验收的结果。\n完成后请告诉我：做成了什么、还需要我决定什么、下一步是什么。");
  });

  it("leaves ordinary chat text byte-for-byte unchanged when no pills are present", () => {
    const text = "URL https://example.com/a/b 和 2026/11/30 都正常发送";
    expect(serializeComposerSubmission({ text, intent: "chat", recipients: [] })).toBe(text);
  });
});

describe("filterComposerCommandActions", () => {
  it("lists every plain-Chinese action for an empty query and filters partial input", () => {
    expect(filterComposerCommandActions("").map((action) => action.label)).toEqual([
      "记为待办",
      "搜索聊天",
      "邀请成员或助手",
      "立即锁定",
      "切换交办模式",
    ]);
    expect(filterComposerCommandActions("待").map((action) => action.id)).toEqual(["checklist"]);
    expect(filterComposerCommandActions("不存在")).toEqual([]);
  });
});
