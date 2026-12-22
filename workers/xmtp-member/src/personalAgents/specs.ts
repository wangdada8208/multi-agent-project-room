import { homePath as hp, type ConfigTarget, type PersonalAgentSpec } from "./types.ts";

const jsonTarget = (
  id: string,
  label: string,
  path: string,
  serverPath: readonly string[],
  entry: NonNullable<Extract<ConfigTarget, { format: "json" }>["entry"]>,
  paths: Partial<Record<"darwin" | "win32" | "linux", string>> = {},
): Extract<ConfigTarget, { format: "json" }> => ({
  format: "json", id, label, serverPath, entry,
  paths: { default: hp(path), ...(paths.darwin ? { darwin: hp(paths.darwin) } : {}), ...(paths.win32 ? { win32: hp(paths.win32) } : {}), ...(paths.linux ? { linux: hp(paths.linux) } : {}) },
});
const yamlTarget = (id: string, label: string, path: string, rootKey: "mcp_servers" | "extensions", entryStyle: "hermes" | "goose"): Extract<ConfigTarget, { format: "yaml" }> =>
  ({ format: "yaml", id, label, rootKey, entryStyle, paths: { default: hp(path) } });
const tomlTarget = (id: string, label: string, path: string, style: "codex-table" | "zeroclaw-array"): Extract<ConfigTarget, { format: "toml" }> =>
  ({ format: "toml", id, label, style, paths: { default: hp(path) } });

const marker = (path: string, minBytes = 1) => ({ path: hp(path), minBytes });
const dirMarker = (path: string) => ({ path: hp(path), kind: "directory" as const });
const versionProbe = { argv: ["--version"], timeoutMs: 3000 } as const;
const mcpProbe = (argv: readonly string[]) => ({ argv, timeoutMs: 3000 }) as const;
const cliRegistration = (argv: (ctx: { serverName: string; url: string }) => string[]) => ({ argv });

function spec(input: PersonalAgentSpec): PersonalAgentSpec { return input; }

/** 事实唯一入口：探测、配置写入、API、CLI 和本机页面都读这张表。 */
export const PERSONAL_AGENT_SPECS: readonly PersonalAgentSpec[] = [
  spec({ key: "openclaw", displayName: "OpenClaw", family: "claw", binaries: ["openclaw"], loginMarkers: [marker(".openclaw/openclaw.json", 8)],
    configTargets: [jsonTarget("user", "OpenClaw 用户配置", ".openclaw/openclaw.json", ["mcp", "servers"], { urlField: "url", typeField: "type", typeValue: "http" })],
    mcpClientMode: "streamable-http", trigger: { mode: "persistent-mcp-client" }, registration: { mode: "file-first" }, verificationProbe: mcpProbe(["mcp", "list"]) }),
  spec({ key: "hermes-agent", displayName: "Hermes Agent", family: "claw", binaries: ["hermes"], loginMarkers: [marker(".hermes/config.yaml", 8)],
    configTargets: [yamlTarget("user", "Hermes 用户配置", ".hermes/config.yaml", "mcp_servers", "hermes")],
    mcpClientMode: "streamable-http", trigger: { mode: "persistent-mcp-client" }, registration: { mode: "file-first" }, verificationProbe: mcpProbe(["mcp"]) }),
  spec({ key: "picoclaw", displayName: "PicoClaw", family: "claw", binaries: ["picoclaw"], loginMarkers: [marker(".picoclaw/config.json", 8)],
    configTargets: [jsonTarget("user", "PicoClaw 用户配置", ".picoclaw/config.json", ["tools", "mcp", "servers"], { urlField: "url", typeField: "type", typeValue: "http" })],
    mcpClientMode: "streamable-http", trigger: { mode: "persistent-mcp-client" }, registration: { mode: "file-first" }, verificationProbe: mcpProbe(["mcp", "list"]) }),
  spec({ key: "zeroclaw", displayName: "ZeroClaw", family: "claw", binaries: ["zeroclaw"], loginMarkers: [marker(".zeroclaw/config.toml", 8)],
    configTargets: [tomlTarget("user", "ZeroClaw 用户配置", ".zeroclaw/config.toml", "zeroclaw-array")],
    mcpClientMode: "streamable-http", trigger: { mode: "persistent-mcp-client" }, registration: { mode: "file-first" }, verificationProbe: versionProbe }),
  spec({ key: "ironclaw", displayName: "IronClaw", family: "claw", binaries: ["ironclaw"], loginMarkers: [dirMarker(".ironclaw/reborn")],
    configTargets: [], mcpClientMode: "unknown", trigger: { mode: "unsupported" }, registration: { mode: "copy-only" }, verificationProbe: versionProbe }),
  spec({ key: "nanoclaw", displayName: "NanoClaw", family: "claw", binaries: ["nanoclaw"], loginMarkers: [dirMarker(".nanoclaw"), dirMarker(".config/nanoclaw")],
    configTargets: [], mcpClientMode: "unknown", trigger: { mode: "unsupported" }, registration: { mode: "copy-only" }, verificationProbe: versionProbe }),
  spec({ key: "open-instinct", displayName: "Open Instinct", family: "self-hosted-cloud", binaries: ["instinct"], loginMarkers: [marker(".env", 8), marker("package.json", 8)],
    configTargets: [], mcpClientMode: "unknown", trigger: { mode: "unsupported" }, registration: { mode: "copy-only" }, verificationProbe: versionProbe }),
  spec({ key: "letta", displayName: "Letta", family: "desktop-agent", binaries: ["letta", "letta-mcp"], loginMarkers: [dirMarker(".letta")],
    configTargets: [], mcpClientMode: "unknown", trigger: { mode: "unsupported" }, registration: { mode: "copy-only" }, verificationProbe: versionProbe }),
  spec({ key: "pi", displayName: "Pi", family: "desktop-agent", binaries: ["pi"], loginMarkers: [dirMarker(".pi/agent")],
    configTargets: [], mcpClientMode: "unknown", trigger: { mode: "unsupported" }, registration: { mode: "copy-only" }, verificationProbe: versionProbe, requiresEvidenceMarker: true }),
  spec({ key: "claude-desktop", displayName: "Claude Desktop", family: "desktop-agent", binaries: ["claude-desktop"], loginMarkers: [],
    configTargets: [jsonTarget("user", "Claude Desktop 配置", ".config/Claude/claude_desktop_config.json", ["mcpServers"], { urlField: "url", typeField: "type", typeValue: "http" }, { darwin: "Library/Application Support/Claude/claude_desktop_config.json", win32: "AppData/Roaming/Claude/claude_desktop_config.json" })],
    mcpClientMode: "streamable-http", trigger: { mode: "persistent-mcp-client" }, registration: { mode: "file-first" } }),
  spec({ key: "cursor", displayName: "Cursor", family: "ide-extension", binaries: ["cursor"], loginMarkers: [marker(".cursor/mcp.json", 2)],
    configTargets: [jsonTarget("user", "Cursor 用户 MCP 配置", ".cursor/mcp.json", ["mcpServers"], { urlField: "url" })],
    mcpClientMode: "streamable-http", trigger: { mode: "manual-gui" }, registration: { mode: "file-first" } }),
  spec({ key: "windsurf", displayName: "Windsurf", family: "ide-extension", binaries: ["windsurf"], loginMarkers: [marker(".codeium/windsurf/mcp_config.json", 2)],
    configTargets: [jsonTarget("user", "Windsurf 用户 MCP 配置", ".codeium/windsurf/mcp_config.json", ["mcpServers"], { urlField: "serverUrl" })],
    mcpClientMode: "streamable-http", trigger: { mode: "manual-gui" }, registration: { mode: "file-first" } }),
  spec({ key: "cline", displayName: "Cline", family: "ide-extension", binaries: ["cline"], loginMarkers: [marker(".cline/data/settings/cline_mcp_settings.json", 2)],
    configTargets: [jsonTarget("user", "Cline MCP 配置", ".cline/data/settings/cline_mcp_settings.json", ["mcpServers"], { urlField: "url", typeField: "type", typeValue: "streamableHttp", extra: { disabled: false, autoApprove: [] } })],
    mcpClientMode: "streamable-http", trigger: { mode: "manual-gui" }, registration: { mode: "file-first" }, verificationProbe: versionProbe }),
  spec({ key: "roo-code", displayName: "Roo Code", family: "ide-extension", binaries: ["roo-code", "roo"], loginMarkers: [marker(".roo/mcp.json", 2)],
    configTargets: [jsonTarget("user", "Roo Code MCP 配置", ".roo/mcp.json", ["mcpServers"], { urlField: "url", typeField: "type", typeValue: "streamable-http" })],
    mcpClientMode: "streamable-http", trigger: { mode: "manual-gui" }, registration: { mode: "file-first" } }),
  spec({ key: "antigravity", displayName: "Antigravity", family: "ide-extension", binaries: ["antigravity"], loginMarkers: [dirMarker(".antigravity")],
    configTargets: [], mcpClientMode: "unknown", trigger: { mode: "unsupported" }, registration: { mode: "copy-only" }, verificationProbe: versionProbe }),
  spec({ key: "orca", displayName: "Orca", family: "ide-extension", binaries: ["orca"], loginMarkers: [dirMarker(".config/devin")],
    configTargets: [], mcpClientMode: "unknown", trigger: { mode: "unsupported" }, registration: { mode: "copy-only" }, verificationProbe: versionProbe, requiresEvidenceMarker: true }),
  spec({ key: "claude-code", displayName: "Claude Code", family: "dev-cli", binaries: ["claude"], loginMarkers: [marker(".claude/.credentials.json", 32)],
    configTargets: [jsonTarget("user", "Claude Code 用户配置", ".claude.json", ["mcpServers"], { urlField: "url", typeField: "type", typeValue: "http" })],
    mcpClientMode: "streamable-http", trigger: { mode: "one-shot-cli", cliAgentKey: "claude-code" }, registration: { mode: "file-first" }, cliRegistration: cliRegistration(({ serverName, url }) => ["claude", "mcp", "add", "--transport", "http", "--scope", "user", serverName, url, "--header", "Authorization: Bearer <PARLOR_MCP_TOKEN>"]), verificationProbe: mcpProbe(["mcp", "list"]) }),
  spec({ key: "codex", displayName: "Codex", family: "dev-cli", binaries: ["codex"], loginMarkers: [marker(".codex/auth.json", 8)],
    configTargets: [tomlTarget("user", "Codex 用户配置", ".codex/config.toml", "codex-table")],
    mcpClientMode: "streamable-http", trigger: { mode: "one-shot-cli", cliAgentKey: "codex" }, registration: { mode: "file-first" }, cliRegistration: cliRegistration(({ serverName, url }) => ["codex", "mcp", "add", serverName, "--url", url, "--bearer-token-env-var", "PARLOR_MCP_TOKEN"]), verificationProbe: mcpProbe(["mcp", "list"]) }),
  spec({ key: "gemini-cli", displayName: "Gemini CLI", family: "dev-cli", binaries: ["gemini"], loginMarkers: [dirMarker(".gemini")],
    configTargets: [jsonTarget("user", "Gemini CLI 用户配置", ".gemini/settings.json", ["mcpServers"], { urlField: "httpUrl" })],
    mcpClientMode: "streamable-http", trigger: { mode: "one-shot-cli", cliAgentKey: "gemini-cli" }, registration: { mode: "file-first" }, cliRegistration: cliRegistration(({ serverName, url }) => ["gemini", "mcp", "add", "--transport", "http", "--scope", "user", "--header", "Authorization: Bearer <PARLOR_MCP_TOKEN>", serverName, url]), verificationProbe: mcpProbe(["mcp"]) }),
  spec({ key: "opencode", displayName: "OpenCode", family: "dev-cli", binaries: ["opencode"], loginMarkers: [marker(".local/share/opencode/auth.json", 8)],
    configTargets: [jsonTarget("user", "OpenCode 用户配置", ".config/opencode/opencode.json", ["mcp", "servers"], { urlField: "url", typeField: "type", typeValue: "remote", oauthFalse: true })],
    mcpClientMode: "streamable-http", trigger: { mode: "one-shot-cli", cliAgentKey: "opencode" }, registration: { mode: "file-first" }, cliRegistration: cliRegistration(({ serverName, url }) => ["opencode", "mcp", "add", serverName, "--url", url, "--header", "Authorization=Bearer {env:PARLOR_MCP_TOKEN}", "--global"]), verificationProbe: mcpProbe(["mcp", "list"]) }),
  spec({ key: "goose", displayName: "Goose", family: "dev-cli", binaries: ["goose"], loginMarkers: [marker(".config/goose/config.yaml", 8)],
    configTargets: [yamlTarget("user", "Goose 用户配置", ".config/goose/config.yaml", "extensions", "goose")],
    mcpClientMode: "streamable-http", trigger: { mode: "one-shot-cli", cliAgentKey: "goose" }, registration: { mode: "file-first" }, verificationProbe: versionProbe }),
  spec({ key: "devin", displayName: "Devin", family: "dev-cli", binaries: ["devin"], loginMarkers: [marker(".local/share/devin/credentials.toml", 8)],
    configTargets: [], mcpClientMode: "unknown", trigger: { mode: "one-shot-cli", cliAgentKey: "devin" }, registration: { mode: "copy-only" }, verificationProbe: versionProbe }),
];

function deepFreeze<T>(value: T): T {
  if (value && typeof value === "object") {
    Object.freeze(value);
    for (const child of Object.values(value as Record<string, unknown>)) {
      deepFreeze(child);
    }
  }
  return value;
}

export const PERSONAL_AGENT_SPEC_BY_KEY: ReadonlyMap<string, PersonalAgentSpec> = new Map(
  PERSONAL_AGENT_SPECS.map((s) => {
    deepFreeze(s);
    return [s.key, s] as const;
  }),
);
Object.freeze(PERSONAL_AGENT_SPECS);

export function getPersonalAgentSpec(key: unknown): PersonalAgentSpec | undefined {
  return typeof key === "string" ? PERSONAL_AGENT_SPEC_BY_KEY.get(key) : undefined;
}
