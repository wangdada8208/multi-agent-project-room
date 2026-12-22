import { lazy } from "react";

export type BrandId = "claude" | "claude-code" | "openai" | "codex" | "gemini" | "gemini-cli" | "grok" | "cursor" | "deepseek" | "qwen" | "kimi" | "opencode";

// Deep paths only: the package root pulls in @lobehub/ui (Emotion) via IconAvatar.
// OpenAI, Grok, Cursor and OpenCode ship no Color variant in 6.21.0; Codex Color and GeminiCLI Color ship opaque square tiles, so BRAND_COLOR uses Codex Inner and GeminiCLI Mono.
export const BRAND_MONO = {
  claude: lazy(() => import("@lobehub/icons/es/Claude/components/Mono")),
  "claude-code": lazy(() => import("@lobehub/icons/es/ClaudeCode/components/Mono")),
  openai: lazy(() => import("@lobehub/icons/es/OpenAI/components/Mono")),
  codex: lazy(() => import("@lobehub/icons/es/Codex/components/Mono")),
  gemini: lazy(() => import("@lobehub/icons/es/Gemini/components/Mono")),
  "gemini-cli": lazy(() => import("@lobehub/icons/es/GeminiCLI/components/Mono")),
  grok: lazy(() => import("@lobehub/icons/es/Grok/components/Mono")),
  cursor: lazy(() => import("@lobehub/icons/es/Cursor/components/Mono")),
  deepseek: lazy(() => import("@lobehub/icons/es/DeepSeek/components/Mono")),
  qwen: lazy(() => import("@lobehub/icons/es/Qwen/components/Mono")),
  kimi: lazy(() => import("@lobehub/icons/es/Kimi/components/Mono")),
  opencode: lazy(() => import("@lobehub/icons/es/OpenCode/components/Mono")),
} satisfies Record<BrandId, unknown>;

export const BRAND_COLOR = {
  claude: lazy(() => import("@lobehub/icons/es/Claude/components/Color")),
  "claude-code": lazy(() => import("@lobehub/icons/es/ClaudeCode/components/Color")),
  openai: lazy(() => import("@lobehub/icons/es/OpenAI/components/Mono")),
  codex: lazy(() => import("@lobehub/icons/es/Codex/components/Inner")),
  gemini: lazy(() => import("@lobehub/icons/es/Gemini/components/Color")),
  "gemini-cli": lazy(() => import("@lobehub/icons/es/GeminiCLI/components/Mono")),
  grok: lazy(() => import("@lobehub/icons/es/Grok/components/Mono")),
  cursor: lazy(() => import("@lobehub/icons/es/Cursor/components/Mono")),
  deepseek: lazy(() => import("@lobehub/icons/es/DeepSeek/components/Color")),
  qwen: lazy(() => import("@lobehub/icons/es/Qwen/components/Color")),
  kimi: lazy(() => import("@lobehub/icons/es/Kimi/components/Color")),
  opencode: lazy(() => import("@lobehub/icons/es/OpenCode/components/Mono")),
} satisfies Record<BrandId, unknown>;
