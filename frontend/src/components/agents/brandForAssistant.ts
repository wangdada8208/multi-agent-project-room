import type { BrandId } from "../ui/brand/brandIcons";

const brands: ReadonlyArray<readonly [BrandId, readonly string[]]> = [
  ["gemini-cli", ["gemini-cli", "gemini cli"]],
  ["claude-code", ["claude code"]],
  ["claude", ["claude"]],
  ["codex", ["codex"]],
  ["openai", ["openai", "chatgpt"]],
  ["gemini", ["gemini"]],
  ["grok", ["grok", "xai"]],
  ["cursor", ["cursor"]],
  ["deepseek", ["deepseek"]],
  ["qwen", ["qwen"]],
  ["kimi", ["kimi"]],
  ["opencode", ["opencode"]],
];

export function brandIdForAssistantName(name: string): BrandId | null {
  const normalized = name.trim().toLowerCase().replace(/\s+/gu, " ");
  return brands.find(([, aliases]) => aliases.some((alias) => normalized.includes(alias)))?.[0] ?? null;
}
