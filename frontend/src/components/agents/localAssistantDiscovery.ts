import type { AgentPromptClientId } from "../AgentPromptSetupPicker";

export const LOCAL_HELPER_DISCOVERY_URL = "http://127.0.0.1:8790/api/discover";

export interface LocalAssistantDiscoveryFetchOptions {
  /** true 时要求电脑端连接程序立刻重新扫描；旧版本会忽略这个查询参数并按原样返回。 */
  fresh?: boolean;
}

export const LOCAL_ASSISTANT_DISCOVERY_TIMEOUT_MS = 1500;
export const LOCAL_ASSISTANT_DISCOVERY_FRESH_TIMEOUT_MS = 5000;
export const LOCAL_ASSISTANT_DISCOVERY_IDS = ["claude", "codex", "gemini", "devin", "cursor"] as const;
export type LocalAssistantDiscoveryId = (typeof LOCAL_ASSISTANT_DISCOVERY_IDS)[number];

interface CanonicalLocalAssistant {
  displayName: string;
  promptClientId?: AgentPromptClientId;
}

const CANONICAL_LOCAL_ASSISTANTS: Record<LocalAssistantDiscoveryId, CanonicalLocalAssistant> = {
  claude: { displayName: "Claude Code", promptClientId: "claude-code" },
  codex: { displayName: "Codex", promptClientId: "codex" },
  gemini: { displayName: "Gemini CLI", promptClientId: "gemini-cli" },
  devin: { displayName: "Devin CLI" },
  cursor: { displayName: "Cursor CLI" },
};

interface LocalAssistantBase {
  id: LocalAssistantDiscoveryId;
  displayName: string;
}

export type LocalAssistantDiscoveryEntry = LocalAssistantBase & (
  | {
      installed: true;
      status: "ready";
      statusLabel: "已安装，可直接接入";
      version?: string;
    }
  | {
      installed: false;
      status: "not_installed";
      statusLabel: "未安装";
      version?: never;
    }
);

export interface LocalAssistantDiscoveryReport {
  assistants: LocalAssistantDiscoveryEntry[];
  checkedAt: string;
}

const NUMERIC_IDENTIFIER = String.raw`(?:0|[1-9]\d*)`;
const ALPHANUMERIC_IDENTIFIER = String.raw`(?:\d*[A-Za-z-][0-9A-Za-z-]*)`;
const PRERELEASE_IDENTIFIER = `(?:${NUMERIC_IDENTIFIER}|${ALPHANUMERIC_IDENTIFIER})`;
const SEMVER_RE = new RegExp(
  `^${NUMERIC_IDENTIFIER}\\.${NUMERIC_IDENTIFIER}\\.${NUMERIC_IDENTIFIER}` +
  `(?:-${PRERELEASE_IDENTIFIER}(?:\\.${PRERELEASE_IDENTIFIER})*)?` +
  `(?:\\+[0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*)?$`,
);
const CHECKED_AT_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/;
const TOP_LEVEL_KEYS = new Set(["assistants", "checkedAt"]);
const ASSISTANT_KEYS = new Set(["id", "displayName", "installed", "status", "statusLabel", "version"]);

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isLocalAssistantId(value: unknown): value is LocalAssistantDiscoveryId {
  return typeof value === "string" && (LOCAL_ASSISTANT_DISCOVERY_IDS as readonly string[]).includes(value);
}

function validCheckedAt(value: unknown): string | null {
  if (typeof value !== "string" || value.length > 32 || !CHECKED_AT_RE.test(value)) return null;
  return Number.isNaN(Date.parse(value)) ? null : value;
}

function validVersion(value: unknown): string | null {
  if (typeof value !== "string" || value.length > 32 || !SEMVER_RE.test(value)) return null;
  return value;
}

function notInstalled(id: LocalAssistantDiscoveryId): LocalAssistantDiscoveryEntry {
  return {
    id,
    displayName: CANONICAL_LOCAL_ASSISTANTS[id].displayName,
    installed: false,
    status: "not_installed",
    statusLabel: "未安装",
  };
}

function parseAssistant(value: unknown): LocalAssistantDiscoveryEntry | null {
  if (!isObject(value)) return null;
  if (Object.keys(value).some((key) => !ASSISTANT_KEYS.has(key))) return null;
  if (!isLocalAssistantId(value.id)) return null;
  const id = value.id;
  const canonical = CANONICAL_LOCAL_ASSISTANTS[id];
  if (value.displayName !== canonical.displayName || typeof value.installed !== "boolean") return null;

  if (!value.installed) {
    if (value.status !== "not_installed" || value.statusLabel !== "未安装" || "version" in value) return null;
    return notInstalled(id);
  }

  if (value.status !== "ready" || value.statusLabel !== "已安装，可直接接入") return null;
  const version = "version" in value ? validVersion(value.version) : null;
  if ("version" in value && !version) return null;
  return {
    id,
    displayName: canonical.displayName,
    installed: true,
    status: "ready",
    statusLabel: "已安装，可直接接入",
    ...(version ? { version } : {}),
  };
}

/** 把 `/api/discover` 的外部 JSON 严格收敛成固定白名单；坏条目静默丢弃，缺失条目按未安装补齐。 */
export function parseLocalAssistantDiscoveryReport(value: unknown): LocalAssistantDiscoveryReport | null {
  if (!isObject(value)) return null;
  if (Object.keys(value).some((key) => !TOP_LEVEL_KEYS.has(key))) return null;
  if (!Array.isArray(value.assistants) || value.assistants.length > 20) return null;
  const checkedAt = validCheckedAt(value.checkedAt);
  if (!checkedAt) return null;

  const firstValidById = new Map<LocalAssistantDiscoveryId, LocalAssistantDiscoveryEntry>();
  for (const item of value.assistants) {
    const parsed = parseAssistant(item);
    if (parsed && !firstValidById.has(parsed.id)) firstValidById.set(parsed.id, parsed);
  }
  return {
    assistants: LOCAL_ASSISTANT_DISCOVERY_IDS.map((id) => firstValidById.get(id) ?? notInstalled(id)),
    checkedAt,
  };
}

export function installedLocalAssistants(report: LocalAssistantDiscoveryReport | null): LocalAssistantDiscoveryEntry[] {
  return report?.assistants.filter((assistant) => assistant.installed) ?? [];
}

export function compactAssistantVersion(version: string): string {
  const match = /^(\d+)\.(\d+)/u.exec(version);
  return match ? `${match[1]}.${match[2]}` : version;
}

export function installedAssistantBadgeLabel(assistant: LocalAssistantDiscoveryEntry): string {
  return assistant.installed && assistant.version
    ? `已安装 · ${compactAssistantVersion(assistant.version)}`
    : "已安装";
}

export function promptClientForLocalAssistant(id: LocalAssistantDiscoveryId): AgentPromptClientId | undefined {
  return CANONICAL_LOCAL_ASSISTANTS[id].promptClientId;
}

/** 读取本机 `/api/discover`。所有网络、超时、状态码和脏数据失败都返回 null，不向外抛错。 */
export function localAssistantDiscoveryUrl(options: LocalAssistantDiscoveryFetchOptions = {}): string {
  return options.fresh ? `${LOCAL_HELPER_DISCOVERY_URL}?fresh=1` : LOCAL_HELPER_DISCOVERY_URL;
}

export async function fetchLocalAssistantDiscovery(
  fetchImpl?: typeof fetch,
  options: LocalAssistantDiscoveryFetchOptions = {},
): Promise<LocalAssistantDiscoveryReport | null> {
  const implementation = fetchImpl ?? globalThis.fetch?.bind(globalThis);
  if (typeof implementation !== "function") return null;
  const controller = new AbortController();
  const timeout = setTimeout(
    () => controller.abort(),
    options.fresh ? LOCAL_ASSISTANT_DISCOVERY_FRESH_TIMEOUT_MS : LOCAL_ASSISTANT_DISCOVERY_TIMEOUT_MS,
  );
  try {
    const response = await implementation(localAssistantDiscoveryUrl(options), {
      cache: "no-store",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      signal: controller.signal,
    });
    if (!response.ok) return null;
    const body: unknown = await response.json();
    return parseLocalAssistantDiscoveryReport(body);
  } catch {
    return null;
  } finally {
    clearTimeout(timeout);
  }
}
