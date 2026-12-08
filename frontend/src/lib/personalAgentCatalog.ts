export type PersonalAgentSupportKind = "auto-configure" | "copy-config" | "unsupported";
export type PersonalAgentAvailability = "detected" | "not-detected" | "unknown";

export interface PersonalAgentCatalogEntry {
  key: string;
  displayName: string;
  shortName: string;
  family: string;
  description: string;
  aliases: string[];
  gui: boolean;
  guiNote?: string;
  support: PersonalAgentSupportKind;
}

function entry(key: string, displayName: string, family: string, description: string, support: PersonalAgentSupportKind, aliases: string[] = [], gui = false): PersonalAgentCatalogEntry {
  return {
    key,
    displayName,
    shortName: displayName,
    family,
    description,
    aliases,
    gui,
    guiNote: gui ? "需要手动打开对应应用后生效" : undefined,
    support,
  };
}

/** 本机个人代理与开发者工具目录。这里只保存非敏感的静态说明，不保存路径、密钥或配置正文。 */
export const PERSONAL_AGENT_CATALOG: readonly PersonalAgentCatalogEntry[] = [
  entry("openclaw", "OpenClaw", "Claw", "这台电脑上的助手，可由桌面小助手自动写入连接配置。", "auto-configure", ["open-claw"]),
  entry("hermes-agent", "Hermes", "Claw", "这台电脑上的助手，可由桌面小助手自动写入连接配置。", "auto-configure", ["hermes"]),
  entry("picoclaw", "PicoClaw", "Claw", "这台电脑上的轻量助手，可由桌面小助手自动写入连接配置。", "auto-configure"),
  entry("zeroclaw", "ZeroClaw", "Claw", "这台电脑上的助手，可由桌面小助手自动写入连接配置。", "auto-configure"),
  entry("ironclaw", "IronClaw", "Claw", "本机助手；当前复制配置说明后手动完成。", "copy-config"),
  entry("nanoclaw", "NanoClaw", "Claw", "本机助手；当前复制配置说明后手动完成。", "copy-config"),
  entry("open-instinct", "Open Instinct", "Instinct", "开源 Instinct 客户端，可按说明接入这台电脑上的助手。", "copy-config", ["open instinct"]),
  entry("letta", "Letta", "代理运行环境", "本机或自建代理运行环境，可按说明接入这台电脑上的助手。", "copy-config"),
  entry("pi", "Pi", "Assistant", "个人助手客户端，可按说明接入这台电脑上的助手。", "copy-config"),
  entry("claude-desktop", "Claude Desktop", "Claude", "桌面客户端，可由桌面小助手写入连接配置。", "auto-configure", ["claude desktop"], true),
  entry("claude-code", "Claude Code", "Claude", "命令行编程助手，可由桌面小助手写入连接配置。", "auto-configure", ["claude"]),
  entry("codex", "Codex", "OpenAI", "命令行编程助手，可由桌面小助手写入连接配置。", "auto-configure", ["codex-cli", "openai-codex"]),
  entry("gemini-cli", "Gemini CLI", "Google", "命令行编程助手，可由桌面小助手写入连接配置。", "auto-configure", ["gemini"]),
  entry("opencode", "OpenCode", "Terminal", "命令行编程助手，可由桌面小助手写入连接配置。", "auto-configure", ["open-code"]),
  entry("goose", "Goose", "Terminal", "命令行代理，当前复制配置说明后手动完成。", "copy-config"),
  entry("cursor", "Cursor", "IDE", "桌面 IDE，可在本机页面配置后重启生效。", "auto-configure", ["cursor-agent"], true),
  entry("windsurf", "Windsurf", "IDE", "桌面 IDE；需要手动打开应用检查配置。", "copy-config", [], true),
  entry("cline", "Cline", "IDE extension", "编辑器扩展；需要手动打开对应编辑器。", "copy-config", [], true),
  entry("roo-code", "Roo Code", "IDE extension", "编辑器扩展；需要手动打开对应编辑器。", "copy-config", ["roo"], true),
  entry("devin", "Devin", "Cloud CLI", "Devin 命令行或工作环境，可按说明接入这台电脑上的助手。", "copy-config"),
  entry("antigravity", "Antigravity", "IDE", "桌面开发环境，可按说明接入这台电脑上的助手。", "copy-config", [], true),
  entry("orca", "Orca", "Multi-agent IDE", "多助手开发环境，可按说明接入这台电脑上的助手。", "copy-config"),
];

export function normalizeAgentKey(value: string): string {
  return value.trim().toLowerCase().replace(/[\s_]+/gu, "-");
}

export function findPersonalAgentCatalogEntry(key: string): PersonalAgentCatalogEntry | undefined {
  const normalized = normalizeAgentKey(key);
  return PERSONAL_AGENT_CATALOG.find((item) => normalizeAgentKey(item.key) === normalized || item.aliases.some((alias) => normalizeAgentKey(alias) === normalized));
}

export interface PersonalAgentIntegrationLike {
  key: string;
  detected?: boolean;
  loginState?: string;
  integrationState?: string;
  supportedActions?: readonly string[];
}

export function matchPersonalAgentIntegration<T extends PersonalAgentIntegrationLike>(entryValue: PersonalAgentCatalogEntry, integrations: readonly T[]): T | undefined {
  const normalized = normalizeAgentKey(entryValue.key);
  return integrations.find((item) => normalizeAgentKey(item.key) === normalized || entryValue.aliases.some((alias) => normalizeAgentKey(alias) === normalizeAgentKey(item.key)));
}

export function personalAgentSupport(entryValue: PersonalAgentCatalogEntry, integration?: PersonalAgentIntegrationLike): { kind: PersonalAgentSupportKind | "configured" | "needs-check"; label: string } {
  if (integration?.integrationState === "configured") return { kind: "configured", label: "已配置" };
  if (integration?.integrationState === "configured-but-probe-failed") return { kind: "needs-check", label: "需检查" };
  if (integration?.integrationState === "unsupported") return { kind: "unsupported", label: "不支持" };
  if (integration?.supportedActions?.includes("install-mcp")) return { kind: "auto-configure", label: "可自动配置" };
  if (integration?.supportedActions?.includes("copy-config")) return { kind: "copy-config", label: "复制配置说明" };
  if (entryValue.support === "auto-configure") return { kind: "auto-configure", label: "可自动配置" };
  if (entryValue.support === "copy-config") return { kind: "copy-config", label: "复制配置说明" };
  return { kind: "unsupported", label: "不支持" };
}

export function buildPersonalAgentCopyText(entryValue: PersonalAgentCatalogEntry): string {
  const guiLine = entryValue.guiNote ? `\n5. ${entryValue.guiNote}。` : "";
  return `${entryValue.displayName} 接入 Parlor\n\n1. 在电脑打开本机管理入口 http://127.0.0.1:8790。\n2. 进入 Integrations，选择 ${entryValue.displayName}。\n3. 按页面提示写入或复制连接配置。\n4. 重启 ${entryValue.displayName} 后检查 Parlor 工具是否出现。${guiLine}\n\nParlor 网页只读取本机状态，不会替你写入配置。`;
}
