import { describe, expect, it } from "vitest";
import { brandIdForAssistantName } from "./brandForAssistant";

describe("brandIdForAssistantName", () => {
  it.each([
    ["Gemini-CLI · 验收", "gemini-cli"],
    ["  GEMINI   CLI  ", "gemini-cli"],
    ["Claude Code 与 Claude", "claude-code"],
    ["Claude Web", "claude"],
    ["Codex 助手", "codex"],
    ["OpenAI", "openai"],
    ["ChatGPT", "openai"],
    ["Gemini", "gemini"],
    ["Grok Bot", "grok"],
    ["xAI", "grok"],
    ["Cursor", "cursor"],
    ["DeepSeek", "deepseek"],
    ["Qwen", "qwen"],
    ["Kimi", "kimi"],
    ["OpenCode", "opencode"],
    ["我的助手", null],
    [" \t ", null],
  ])("matches %j to %j", (name, expected) => {
    expect(brandIdForAssistantName(name)).toBe(expected);
  });
});
