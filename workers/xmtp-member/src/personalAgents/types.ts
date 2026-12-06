/** 统一个人代理产品模型。所有路径均为相对用户主目录的白名单路径，绝不接受外部传入。 */
export type PersonalAgentFamily = "claw" | "dev-cli" | "desktop-agent" | "ide-extension" | "self-hosted-cloud";
export type McpClientMode = "streamable-http" | "stdio" | "unknown";
export type ConfigFormat = "json" | "yaml" | "toml" | "cli" | "copy-only";
export type ProbeState = "passed" | "failed" | "unavailable";
export type IntegrationState = "not-configured" | "configured" | "configured-but-probe-failed" | "copy-only" | "unsupported";

export type HomeRelativePath = string & { readonly __brand: "HomeRelativePath" };
export function homePath(value: string): HomeRelativePath {
  if (!value || value.startsWith("/") || /^[A-Za-z]:[\\/]/.test(value) || value.split(/[\\/]+/).includes("..")) {
    throw new Error("unsafe_home_relative_path");
  }
  return value as HomeRelativePath;
}

export interface ProbePath {
  path: HomeRelativePath;
  minBytes?: number;
  kind?: "file" | "directory";
}

export interface JsonEntryShape {
  urlField: "url" | "httpUrl" | "serverUrl";
  typeField?: string;
  typeValue?: string;
  oauthFalse?: boolean;
  extra?: Record<string, unknown>;
}
export interface JsonConfigTarget {
  format: "json";
  id: string;
  label: string;
  paths: { default: HomeRelativePath; darwin?: HomeRelativePath; win32?: HomeRelativePath; linux?: HomeRelativePath };
  serverPath: readonly string[];
  entry: JsonEntryShape;
}
export interface YamlConfigTarget {
  format: "yaml";
  id: string;
  label: string;
  paths: { default: HomeRelativePath; darwin?: HomeRelativePath; win32?: HomeRelativePath; linux?: HomeRelativePath };
  rootKey: "mcp_servers" | "extensions";
  entryStyle: "hermes" | "goose";
}
export interface TomlConfigTarget {
  format: "toml";
  id: string;
  label: string;
  paths: { default: HomeRelativePath; darwin?: HomeRelativePath; win32?: HomeRelativePath; linux?: HomeRelativePath };
  style: "codex-table" | "zeroclaw-array";
}
export type ConfigTarget = JsonConfigTarget | YamlConfigTarget | TomlConfigTarget;

export type PersonalAgentTrigger =
  | { mode: "one-shot-cli"; cliAgentKey?: string }
  | { mode: "persistent-mcp-client" }
  | { mode: "manual-gui" }
  | { mode: "unsupported" };
export interface PersonalAgentCliRegistration {
  argv: (ctx: { serverName: string; url: string }) => string[];
}
export type PersonalAgentRegistration =
  | { mode: "cli-first"; argv: (ctx: { serverName: string; url: string }) => string[] }
  | { mode: "file-first" }
  | { mode: "copy-only" };

export interface PersonalAgentSpec {
  key: string;
  displayName: string;
  family: PersonalAgentFamily;
  binaries: readonly string[];
  loginMarkers: readonly ProbePath[];
  configTargets: readonly ConfigTarget[];
  mcpClientMode: McpClientMode;
  trigger: PersonalAgentTrigger;
  registration: PersonalAgentRegistration;
  /** 经核实可非交互执行的官方 CLI 注册方式；只用于脱敏片段，不替代安全文件写入。 */
  cliRegistration?: PersonalAgentCliRegistration;
  verificationProbe?: { argv: readonly string[]; timeoutMs: number };
  /** 仅二进制名不足以区分同名系统程序时，必须同时命中登录/配置标记。 */
  requiresEvidenceMarker?: boolean;
}

export interface PersonalAgentDetection {
  key: string;
  displayName: string;
  detected: boolean;
  loginState: "likely-ready" | "needs-login" | "unknown";
  probeState: ProbeState;
  version?: string;
  binaryName: string | null;
  configPresent: boolean;
}

export interface AgentIntegrationView {
  key: string;
  displayName: string;
  detected: boolean;
  loginState: "likely-ready" | "needs-login" | "unknown";
  integrationState: IntegrationState;
  supportedActions: readonly ("install-mcp" | "remove-mcp" | "copy-config")[];
  configFormat: ConfigFormat;
}

export interface AgentIntegrationWriteResult {
  key: string;
  seatId: string;
  configured: boolean;
  method: "file";
  probeState: ProbeState;
  detail: string;
}

export function targetPathFor(target: ConfigTarget, platform: NodeJS.Platform): HomeRelativePath {
  return target.paths[platform as "darwin" | "win32" | "linux"] ?? target.paths.default;
}
