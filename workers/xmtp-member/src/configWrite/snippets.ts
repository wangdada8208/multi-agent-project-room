import type { ConfigFormat, ConfigTarget, PersonalAgentSpec, PersonalAgentCliRegistration } from "../personalAgents/types.ts";
import { targetPathFor } from "../personalAgents/types.ts";
import { hasConfigControlChars } from "./controlChars.ts";
import { jsonEntry, tomlFields, yamlFields } from "./mcpTargets.ts";
import { upsertTomlServer } from "./tomlConfig.ts";
import type { McpConnection } from "./types.ts";
import { upsertYamlServer } from "./yamlConfig.ts";

const PARLOR_MCP_URL_PLACEHOLDER = "<PARLOR_MCP_URL>";
const PARLOR_MCP_TOKEN_PLACEHOLDER = "<PARLOR_MCP_TOKEN>";
const PARLOR_SNIPPET_SERVER_NAME = "parlor-personal";

export interface AgentIntegrationSnippet {
  key: string;
  displayName: string;
  format: ConfigFormat;
  configLabel: string;
  snippet: string;
  instructions: string;
  triggerMode: PersonalAgentSpec["trigger"]["mode"];
}

function placeholderConnection(): McpConnection {
  return {
    url: PARLOR_MCP_URL_PLACEHOLDER,
    token: PARLOR_MCP_TOKEN_PLACEHOLDER,
    serverName: PARLOR_SNIPPET_SERVER_NAME,
  };
}

const UNSAFE_JSON_CONFIG_KEYS = new Set(["__proto__", "constructor", "prototype"]);

function nestedJson(serverPath: readonly string[], serverName: string, entry: unknown): unknown {
  if (
    serverPath.length > 16 ||
    !serverName ||
    /[\x00-\x1f\x7f]/.test(serverName) ||
    hasConfigControlChars(serverName) ||
    UNSAFE_JSON_CONFIG_KEYS.has(serverName) ||
    serverPath.some((segment) => !segment || /[\x00-\x1f\x7f]/.test(segment) || hasConfigControlChars(segment) || UNSAFE_JSON_CONFIG_KEYS.has(segment))
  ) {
    throw new Error("unsafe_config_key");
  }
  if (serverPath.length === 0) return { [serverName]: entry };
  return { [serverPath[0]]: nestedJson(serverPath.slice(1), serverName, entry) };
}

function jsonSnippet(target: Extract<ConfigTarget, { format: "json" }>, connection: McpConnection): string {
  return JSON.stringify(nestedJson(target.serverPath, connection.serverName, jsonEntry(target, connection)), null, 2) + "\n";
}

function manualJsonSnippet(connection: McpConnection): string {
  return JSON.stringify({
    mcpServers: {
      [connection.serverName]: {
        type: "http",
        url: connection.url,
        headers: { Authorization: `Bearer ${connection.token}` },
      },
    },
  }, null, 2) + "\n";
}

function shellQuote(arg: string): string {
  if (/^[A-Za-z0-9_@%+=:,./-]+$/.test(arg)) return arg;
  return "'" + arg.replace(/'/g, `'"'"'`) + "'";
}

function cliSnippet(spec: PersonalAgentCliRegistration, connection: McpConnection): string {
  const argv = spec.argv({ serverName: connection.serverName, url: connection.url });
  if (argv.length === 0 || argv.some((arg) => !arg || /[\x00-\x1f\x7f]/.test(arg))) throw new Error("unsafe_cli_snippet");
  if (argv.some(hasConfigControlChars)) throw new Error("unsafe_cli_snippet");
  if (argv[0].startsWith("-") || !argv[0].trim()) throw new Error("unsafe_cli_snippet");
  return argv.map(shellQuote).join(" ") + "\n";
}

function formatOf(spec: PersonalAgentSpec): ConfigFormat {
  if (spec.registration.mode === "copy-only") return "copy-only";
  if (spec.cliRegistration) return "cli";
  return spec.configTargets[0]?.format ?? "copy-only";
}

function targetInstructions(spec: PersonalAgentSpec, target: ConfigTarget | undefined, platform: NodeJS.Platform): string {
  if (spec.cliRegistration) {
    return `确认命令中的服务器名称与网址后，在终端执行下面这一行；不要把它包进 sh、bash 或 eval。`;
  }
  if (target) {
    return `把下面内容合并进${target.label}（通常是 ~/${targetPathFor(target, platform)}）；如果文件已有内容，只新增或更新同名服务器块。`;
  }
  return `打开 ${spec.displayName} 的 MCP、Tools 或 Connected Apps 设置，新增一个远程 HTTP 服务器；如果该产品只支持 stdio 或不支持远程 MCP，不要使用这个片段。`;
}

function triggerInstructions(spec: PersonalAgentSpec): string {
  const mode = spec.trigger.mode;
  switch (mode) {
    case "persistent-mcp-client":
      return "保存后重启或重新连接该产品，然后检查 Parlor 工具是否出现。";
    case "manual-gui":
      return "保存后打开或重启对应桌面应用，并在它的 MCP 状态界面复核连接。";
    case "one-shot-cli":
      return "保存后运行该产品的一次性命令或新会话，并确认它能列出 Parlor 工具。";
    case "unsupported":
      return "这个产品尚未被确认能稳定消费该配置；只在它自己的官方设置明确要求这些字段时使用。";
    default: {
      const exhaustive: never = mode;
      return exhaustive;
    }
  }
}

function instructionsFor(spec: PersonalAgentSpec, target: ConfigTarget | undefined, platform: NodeJS.Platform, snippet: string): string {
  const tokenStep = snippet.includes(PARLOR_MCP_TOKEN_PLACEHOLDER)
    ? `把 ${PARLOR_MCP_TOKEN_PLACEHOLDER} 替换为对应席位的访问密钥；不要把它发给他人、写进公开仓库或拼进网址。`
    : `把 ${PARLOR_MCP_TOKEN_PLACEHOLDER} 对应的席位访问密钥写入本机 PARLOR_MCP_TOKEN 环境变量；不要把它发给他人、写进公开仓库或拼进网址。`;
  return [
    `把 ${PARLOR_MCP_URL_PLACEHOLDER} 替换为本机 Parlor MCP 地址，例如 http://127.0.0.1:<port>/mcp。`,
    tokenStep,
    targetInstructions(spec, target, platform),
    triggerInstructions(spec),
    "如果需要连接多个席位，为每个席位使用不同的 parlor- 服务器名称。",
  ].join("\n");
}

function assertRedacted(result: AgentIntegrationSnippet): AgentIntegrationSnippet {
  if (hasConfigControlChars(result.snippet) || hasConfigControlChars(result.instructions)) throw new Error("snippet_redaction_failed");
  const serialized = JSON.stringify(result);
  if (/[a-f0-9]{64}/i.test(serialized)) throw new Error("snippet_redaction_failed");
  if (/(?:\/home\/|\/Users\/|\/root\/|[A-Za-z]:[\\/](?:Users|home)[\\/])/i.test(serialized)) throw new Error("snippet_home_path_failed");
  return result;
}

export function renderPersonalAgentSnippet(spec: PersonalAgentSpec, platform: NodeJS.Platform = process.platform): AgentIntegrationSnippet {
  const connection = placeholderConnection();
  const target = spec.configTargets[0];
  const format = formatOf(spec);
  let snippet: string;
  let configLabel: string;
  const cliRegistration = spec.cliRegistration;
  if (cliRegistration) {
    snippet = cliSnippet(cliRegistration, connection);
    configLabel = "命令行注册命令";
  } else if (spec.registration.mode === "file-first" && target) {
    if (target.format === "json") snippet = jsonSnippet(target, connection);
    else if (target.format === "yaml") snippet = upsertYamlServer(null, target.rootKey, connection.serverName, yamlFields(target, connection));
    else if (target.format === "toml") snippet = upsertTomlServer(null, target.style, connection.serverName, tomlFields(target, connection));
    else throw new Error("invalid_mcp_target");
    configLabel = target.label;
  } else {
    snippet = manualJsonSnippet(connection);
    configLabel = "手动远程 MCP JSON（参考）";
  }
  return assertRedacted({
    key: spec.key,
    displayName: spec.displayName,
    format,
    configLabel,
    snippet,
    instructions: instructionsFor(spec, target, platform, snippet),
    triggerMode: spec.trigger.mode,
  });
}
