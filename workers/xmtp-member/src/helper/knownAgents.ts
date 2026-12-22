import { spawn } from "node:child_process";
import { constants, readdirSync } from "node:fs";
import { access, lstat, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { stripVTControlCharacters } from "node:util";
import { redactSecrets } from "../connectors/redact.ts";
import { CLI_AGENT_SPECS } from "../engines/cliAgentSpecs.ts";
import { readStateFileNoFollow } from "../secureFile.ts";
import { probeChildEnv } from "./probeChildEnv.ts";
import { cleanDisplayName } from "./displayName.ts";
import type { HelperConfig, KnownCliAgent, LocalAgent, LoginState } from "./types.ts";

/**
 * 在 POSIX（linux / darwin）环境下保留原有 env.PATH 顺序，并去重追加用户级与常见包管理器 CLI 目录，
 * 解决 systemd / launchd 后台服务默认 PATH 过窄导致扫不到 claude / codex / gemini 的问题。
 */
export function buildExpandedPath(
  env: NodeJS.ProcessEnv,
  homeDir?: string,
  platform: NodeJS.Platform = process.platform
): string {
  const absoluteDir = (dir: string): boolean => platform === "win32" ? path.win32.isAbsolute(dir) : path.posix.isAbsolute(dir);
  if (platform === "win32") {
    return (env.PATH ?? env.Path ?? "")
      .split(";")
      .map((dir) => dir.trim())
      .filter((dir) => dir && absoluteDir(dir))
      .join(";");
  }

  const home = (homeDir ?? env.HOME ?? os.homedir()).trim();
  const seen = new Set<string>();
  const entries: string[] = [];
  const push = (dir: string | undefined) => {
    const cleaned = (dir || "").trim();
    if (cleaned.includes(path.posix.delimiter) || /[\p{Cc}\p{Cs}]/u.test(cleaned)) return;
    if (!cleaned || !absoluteDir(cleaned) || seen.has(cleaned)) return;
    seen.add(cleaned);
    entries.push(cleaned);
  };

  for (const existing of (env.PATH || "").split(":")) {
    push(existing);
  }

  if (home) {
    push(path.posix.join(home, ".local/bin"));
    push(path.posix.join(home, ".npm-global/bin"));
    push(path.posix.join(home, ".volta/bin"));
    push(path.posix.join(home, ".bun/bin"));
    push(path.posix.join(home, ".cargo/bin"));

    const nvmNodesDir = path.posix.join(home, ".nvm/versions/node");
    try {
      const versions = readdirSync(nvmNodesDir, { withFileTypes: true })
        .filter((d) => d.isDirectory() || d.isSymbolicLink())
        .map((d) => d.name)
        .sort((a, b) => b.localeCompare(a, undefined, { numeric: true, sensitivity: "base" }));
      for (const ver of versions) {
        push(path.posix.join(nvmNodesDir, ver, "bin"));
      }
    } catch {
      // 未安装 nvm 时忽略。
    }
  }

  push("/opt/homebrew/bin");
  push("/usr/local/bin");

  return entries.join(":");
}

/**
 * 能自动探测的本机命令行 Agent。新增一种 = 在这里加一行，并在 engines/ 里加一个引擎。
 * 云端 Agent（Grok、Muse 等）无法探测，由主人在本机页面或网站上手动添加，见 ManualAgent。
 */
export const KNOWN_CLI_AGENTS: readonly KnownCliAgent[] = [
  {
    kind: "claude-code",
    displayName: "Claude Code",
    binaries: ["claude"],
    versionArgs: ["--version"],
    // .claude 目录和 .claude.json 都是首次启动就自动创建的，不算登录。
    // 唯一可靠标记是 OAuth 凭证文件；空壳/截断文件（实测 15B 残桩）按未登录处理。
    // 纯 API key 用户会被标 needs-login——这只是提示不是门禁，见 AgentsPage 的 loginHint。
    loginMarkers: [{ path: ".claude/.credentials.json", minBytes: 32 }],
  },
  {
    kind: "codex",
    displayName: "Codex",
    binaries: ["codex"],
    versionArgs: ["--version"],
    loginMarkers: [".codex/auth.json"],
  },
  {
    kind: "gemini-cli",
    displayName: "Gemini CLI",
    binaries: ["gemini"],
    versionArgs: ["--version"],
    loginMarkers: [".gemini"],
  },
  // 通用一次性问答 CLI Agent：规格表同时驱动探测与引擎（cliAgentEngine）。
  ...CLI_AGENT_SPECS.map(
    (s): KnownCliAgent => ({
      key: s.key,
      kind: "cli-agent",
      displayName: s.displayName,
      binaries: [...s.binaries],
      versionArgs: [...s.versionArgs],
      loginMarkers: [...s.loginMarkers],
    })
  ),
];

export interface DetectDeps {
  /** 在 PATH 中查找命令，返回绝对路径或 null。不得调用 shell（不用 `which`）。 */
  findOnPath: (binary: string) => Promise<string | null>;
  /** 直接执行只读探测命令；默认 3 秒、调用方可给更严格超时，返回首行或 null。 */
  readVersion: (binaryPath: string, args: string[], timeoutMs?: number) => Promise<string | null>;
  /** 判断存在与否，不读内容；minBytes 时文件还需达到最小字节数。 */
  exists: (pathFromHome: string, minBytes?: number) => Promise<boolean>;
  /** 运行命令并返回 stdout 全部行（Magpie `ls` 这类多行输出用）；失败/超时返回 null。 */
  runLines?: (binaryPath: string, args: string[]) => Promise<string[] | null>;
  /** 读家目录相对路径的 JSON 文件（限 1MB）；不存在或解析失败返回 null。 */
  readJsonFile?: (pathFromHome: string) => Promise<unknown | null>;
  /** Linux 沙箱（bubblewrap）是否可用；向后兼容可选提供。 */
  hasBwrap?: () => Promise<boolean>;
  /** macOS 原生 Seatbelt 沙箱（/usr/bin/sandbox-exec）是否可用。 */
  hasDarwinSandbox?: () => Promise<boolean>;
  /** 运行平台覆盖（便于跨平台单测），缺省取 process.platform。 */
  platform?: NodeJS.Platform;
}

const MAGPIE_MAX_ROWS = 128;
const MAGPIE_MAX_LINE_CHARS = 1_024;
const MAGPIE_MAX_NAME_CHARS = 64;
const MAGPIE_MAX_MODEL_CHARS = 80;
const MAGPIE_AGENT_KEY_MAX_CHARS = 45;

/**
 * magpie ls 一行 → {name, model}。模型列是 `—` / `provider` / 空时记 null（Magpie 未托管该 Agent 的模型）。
 * 行尾必须是 Agent 配置文件路径（~ 或 / 开头），否则不是有效 Agent 行。
 * `magpie/` 前缀是来源标记（实测 /v1/models 里没有），`server/` 是模型 id 的一部分，保留；
 * `[1m]` 这类上下文标注属于选择器，不入模型 id。
 */
export function parseMagpieLs(lines: string[]): { name: string; model: string | null }[] {
  const rows: { name: string; model: string | null }[] = [];
  for (const line of lines.slice(0, MAGPIE_MAX_ROWS)) {
    if (line.length > MAGPIE_MAX_LINE_CHARS) continue;
    const m = /^\s*(.+?)\s{2,}(.+?)\s{2,}((?:~|\/)\S+)\s*$/.exec(line);
    if (!m) continue;
    const name = m[1].trim();
    if (!name || name.length > MAGPIE_MAX_NAME_CHARS || /not detected/i.test(m[2])) continue;
    let spec = m[2].split("·")[0].trim().replace(/\[.*?\]\s*$/, "");
    if (spec.startsWith("magpie/")) spec = spec.slice("magpie/".length);
    // "provider —" 这类「用回自家服务商」的写法也算未托管；模型 id 本身不含空格。
    spec = spec.split(/\s+/)[0];
    const model = spec === "—" || spec === "-" || spec === "provider" || !spec || spec.length > MAGPIE_MAX_MODEL_CHARS ? null : spec;
    if (/[\p{Cc}\p{Cf}\p{Cs}]/u.test(name)) continue;
    rows.push({ name, model });
  }
  return rows;
}

/** magpie ls 里的显示名 → 本机 Agent 稳定键（探测项 key；用于托管提升与去重）。 */
const MAGPIE_NAME_TO_AGENT_KEY: Record<string, string> = {
  "claude code": "claude-code",
  codex: "codex",
  "gemini cli": "gemini-cli",
  "antigravity cli": "gemini-cli",
  "deepseek harness": "dsh",
  qoder: "qoder",
  "qoder cn": "qoder",
  "qwen code": "qwen-code",
  opencode: "opencode",
  crush: "crush",
  goose: "goose",
  "copilot cli": "copilot-cli",
  "cursor cli": "cursor-agent",
  "minimax code": "minimax-code",
  "mimo code": "minimax-code",
  codebuddy: "codebuddy",
  aider: "aider",
  kilocode: "kilocode",
  "kilo code": "kilocode",
  "kimi code": "kimi",
  kimi: "kimi",
  "freecode (histh)": "freecode",
  freecode: "freecode",
};

/** 网关地址的记录文件，按布局依次尝试（家目录相对路径）。 */
const MAGPIE_GATEWAY_JSON_CANDIDATES = [
  "magpie/config/gateway.json",
  ".config/magpie/config/gateway.json",
  ".config/magpie/gateway.json",
  "Library/Application Support/magpie/config/gateway.json",
] as const;

function homePathAllowedOnPlatform(pathFromHome: string, platform: NodeJS.Platform): boolean {
  const normalized = pathFromHome.replace(/\\/g, "/");
  if (normalized.startsWith("Library/")) return platform === "darwin";
  if (normalized.startsWith("AppData/")) return platform === "win32";
  return true;
}

function magpieAgentKey(name: string): string | null {
  const key = `magpie:${name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "")}`;
  return key.length > "magpie:".length && key.length <= MAGPIE_AGENT_KEY_MAX_CHARS ? key : null;
}

/** 只接受明确的回环网关地址；`localhost.evil` 或畸形的 127 串绝不能变成出站 URL。 */
function magpieGatewayBaseUrl(addr: string): string | null {
  const trimmed = addr.trim();
  if (!trimmed || trimmed.length > 128 || /[\s/?#]/.test(trimmed)) return null;

  let host: string | null = null;
  let portText: string | undefined;
  const localhost = /^localhost(?::(\d{1,5}))?$/i.exec(trimmed);
  const bracketedIpv6 = /^\[::1\](?::(\d{1,5}))?$/.exec(trimmed);
  const bareIpv6 = /^::1$/.exec(trimmed);
  const ipv4 = /^(127(?:\.(?:\d{1,3})){3})(?::(\d{1,5}))?$/.exec(trimmed);
  if (localhost) {
    host = "localhost";
    portText = localhost[1];
  } else if (bracketedIpv6) {
    host = "[::1]";
    portText = bracketedIpv6[1];
  } else if (bareIpv6) {
    host = "[::1]";
  } else if (ipv4) {
    if (ipv4[1].split(".").some((part) => /^0\d/.test(part))) return null;
    const octets = ipv4[1].split(".").map(Number);
    if (octets.some((part) => part > 255)) return null;
    host = ipv4[1];
    portText = ipv4[2];
  }
  if (!host) return null;
  let port = "";
  if (portText !== undefined) {
    const parsed = Number(portText);
    if (!Number.isInteger(parsed) || parsed < 1 || parsed > 65535) return null;
    port = `:${parsed}`;
  }
  return `http://${host}${port}/v1`;
}

const AGENT_PROBE_CONCURRENCY = 6;

async function mapWithConcurrency<T, R>(
  items: readonly T[],
  concurrency: number,
  mapper: (item: T, index: number) => Promise<R>
): Promise<R[]> {
  const results = new Array<R>(items.length);
  let nextIndex = 0;
  const workerCount = Math.min(concurrency, items.length);
  await Promise.all(
    Array.from({ length: workerCount }, async () => {
      for (;;) {
        const index = nextIndex;
        nextIndex += 1;
        if (index >= items.length) return;
        results[index] = await mapper(items[index], index);
      }
    })
  );
  return results;
}

/** 探测输出进入本机页面与 Hub 心跳前一律降敏：控制字符折叠、密钥模式遮盖、绝对路径整条丢弃。 */
export function sanitizeDiscoveredText(input: unknown, maxLength = 80): string | undefined {
  if (typeof input !== "string") return undefined;
  const value = stripVTControlCharacters(input);
  const cleaned = cleanDisplayName(redactSecrets(value), maxLength);
  if (!cleaned) return undefined;
  if (/(^|[^\p{L}\p{N}_./\\-])(?:\/+|~[\\/]|[A-Za-z]:[\\/]|\\\\)/u.test(cleaned)) return undefined;
  return cleaned;
}

/** Hardened discovery sanitizer that also defeats invisible-format (ZWS/bidi) split secrets. */
export function sanitizeDiscoveredTextStrict(input: unknown, maxLength = 80): string | undefined {
  if (typeof input !== "string") return undefined;
  const stripped = stripVTControlCharacters(input);
  const spaced = redactSecrets(stripped.replace(/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]+/gu, " "));
  const compactedRaw = stripped.replace(/\p{Cf}+/gu, "");
  const compacted = redactSecrets(compactedRaw);
  const best = compacted !== compactedRaw && compacted.includes("[REDACTED") ? compacted : spaced;
  return sanitizeDiscoveredText(best, maxLength);
}

async function safeProbe<T>(probe: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await probe();
  } catch {
    return fallback;
  }
}

async function detectKnownCliAgent(
  spec: KnownCliAgent,
  deps: DetectDeps,
  platform: NodeJS.Platform
): Promise<LocalAgent | null> {
  let binaryPath: string | null = null;
  for (const name of spec.binaries) {
    binaryPath = await safeProbe(() => deps.findOnPath(name), null);
    if (binaryPath) break;
  }
  if (!binaryPath) return null;
  let sanitizedVersion: string | undefined;
  try {
    const version = sanitizeDiscoveredText(await deps.readVersion(binaryPath, spec.versionArgs));
    sanitizedVersion = version;
  } catch {
    sanitizedVersion = undefined;
  }
  const version = sanitizedVersion;

  let loginState: LoginState = "needs-login";
  for (const marker of spec.loginMarkers) {
    const markerPath = typeof marker === "string" ? marker : marker.path;
    const markerMin = typeof marker === "string" ? undefined : marker.minBytes;
    const markerPlatforms = typeof marker === "string" ? undefined : marker.platforms;
    const platformAllowed = !markerPlatforms || markerPlatforms.some((item) => item === "posix" ? platform !== "win32" : item === platform);
    if (!platformAllowed || !homePathAllowedOnPlatform(markerPath, platform)) continue;
    if (await safeProbe(() => deps.exists(markerPath, markerMin), false)) {
      loginState = "likely-ready";
      break;
    }
  }
  if (spec.kind === "codex") {
    let sandboxReady = false;
    if (platform === "darwin" && deps.hasDarwinSandbox) {
      sandboxReady = await safeProbe(() => deps.hasDarwinSandbox!(), false);
    } else if (deps.hasBwrap) {
      sandboxReady = await safeProbe(() => deps.hasBwrap!(), false);
    } else if (platform === "linux") {
      sandboxReady = Boolean(await safeProbe(() => deps.findOnPath("bwrap"), null));
    }
    if (!sandboxReady) loginState = "unknown";
  }
  return {
    key: spec.key ?? spec.kind,
    kind: spec.kind,
    displayName: spec.displayName,
    source: "detected",
    binaryPath,
    version,
    loginState,
  };
}

interface MagpieDetection {
  rows: ReturnType<typeof parseMagpieLs>;
  gatewayBaseUrl: string | null;
}

async function detectMagpie(deps: DetectDeps): Promise<MagpieDetection> {
  const magpiePath = await safeProbe(() => deps.findOnPath("magpie"), null);
  if (!magpiePath || !deps.runLines) return { rows: [], gatewayBaseUrl: null };
  const rows = parseMagpieLs((await safeProbe(() => deps.runLines!(magpiePath, ["ls"]), null)) ?? []);
  const platform = deps.platform ?? process.platform;
  let gatewayBaseUrl: string | null = null;
  if (rows.some((r) => r.model !== null) && deps.readJsonFile) {
    for (const rel of MAGPIE_GATEWAY_JSON_CANDIDATES) {
      if (!homePathAllowedOnPlatform(rel, platform)) continue;
      const j = (await safeProbe(() => deps.readJsonFile!(rel), null)) as { addr?: unknown } | null;
      const addr = typeof j?.addr === "string" ? j.addr.trim() : "";
      const parsed = magpieGatewayBaseUrl(addr);
      if (parsed) {
        gatewayBaseUrl = parsed;
        break;
      }
    }
  }
  return { rows, gatewayBaseUrl };
}

/**
 * 探测这台电脑上的全部 Agent：KNOWN_CLI_AGENTS 并行探测 + Magpie 托管的 Agent + config.manualAgents。
 * 结果按 KNOWN_CLI_AGENTS 顺序，其次是 Magpie 托管项，手动添加的排在最后。
 * 没装的命令行 Agent 不出现在结果里。
 *
 * Magpie 段（装了 magpie 才走）：
 * - `magpie ls` 报某 CLI Agent 的模型被托管 → 该 Agent 无需自己的服务商登录态，标 likely-ready
 *   （CLI 自己读 Magpie 写好的配置文件，照常经网关出模型请求）。
 * - 其它被托管的 Agent（Qoder、MiniMax 等我们没专用引擎的）→ 以 openai-compatible 探测项列出，
 *   入座后经本机网关 /v1 应答；网关地址读 gateway.json，本机回环免密钥。
 *
 * codex 特例：Linux 要求 bwrap、macOS 要求 /usr/bin/sandbox-exec 做文件系统写隔离（S1/S3）。
 * 缺少对应平台沙箱时标 "unknown"，让本机页面如实提示缺少沙箱而不是谎称已就绪。
 */
export async function detectLocalAgents(
  deps: DetectDeps,
  config: Pick<HelperConfig, "manualAgents"> | null
): Promise<LocalAgent[]> {
  const platform = deps.platform ?? process.platform;
  const [detected, magpie] = await Promise.all([
    mapWithConcurrency(KNOWN_CLI_AGENTS, AGENT_PROBE_CONCURRENCY, (spec) =>
      safeProbe(() => detectKnownCliAgent(spec, deps, platform), null)
    ),
    safeProbe(() => detectMagpie(deps), { rows: [], gatewayBaseUrl: null } as MagpieDetection),
  ]);
  const out = detected.filter((agent): agent is LocalAgent => agent !== null);

  for (const row of magpie.rows) {
    const lowerName = row.name.toLowerCase();
    const agentKey = MAGPIE_NAME_TO_AGENT_KEY[row.name.toLowerCase()];
    if (agentKey && Object.hasOwn(MAGPIE_NAME_TO_AGENT_KEY, lowerName)) {
      // 被托管的 CLI Agent：模型经 Magpie 写好的配置走网关，不再要求自己的服务商登录态。
      // 本体已探测到就用本体席位（比纯网关应答能力完整），不再重复发 magpie: 条目。
      if (row.model !== null) {
        const a = out.find((x) => x.key === agentKey && x.source === "detected");
        if (a && a.loginState === "needs-login") a.loginState = "likely-ready";
        if (a) continue;
      }
    }
    if (row.model === null || !magpie.gatewayBaseUrl) continue;
    const model = sanitizeDiscoveredText(row.model, 80);
    if (!model) continue;
    const key = magpieAgentKey(row.name);
    if (!key) continue;
    out.push({
      key,
      kind: "openai-compatible",
      displayName: sanitizeDiscoveredText(row.name, 64) ?? "Magpie Agent",
      source: "detected",
      baseUrl: magpie.gatewayBaseUrl,
      model,
      version: model,
      loginState: "likely-ready",
    });
  }

  const seenManualKeys = new Set<string>();
  for (const manual of config?.manualAgents ?? []) {
    if (!manual || typeof manual.key !== "string" || !manual.key || seenManualKeys.has(manual.key)) continue;
    seenManualKeys.add(manual.key);
    out.push({
      key: manual.key,
      kind: manual.kind,
      displayName: manual.displayName,
      source: "manual",
      loginState: "unknown",
      ...(manual.baseUrl ? { baseUrl: manual.baseUrl } : {}),
    });
  }
  const emittedMagpieKeys = new Set<string>();
  return out.filter((agent) => {
    if (!agent.key.startsWith("magpie:")) return true;
    if (emittedMagpieKeys.has(agent.key)) return false;
    emittedMagpieKeys.add(agent.key);
    return true;
  });
}

/**
 * 生产用探测实现。
 * - findOnPath：逐个扩展 PATH 目录 stat，不经过 shell，返回第一个可执行文件的绝对路径。
 * - readVersion：spawn 直接执行（无 shell，注入扩展 PATH 保证 #!/usr/bin/env node 可用），3 秒超时杀进程。
 * - exists：相对家目录拼接，只 stat 不读内容。
 */
/** spawn 直接执行（无 shell，注入扩展 PATH），超时杀进程；退出码为 0 才返回 stdout。 */
function runAndCapture(
  binaryPath: string,
  args: string[],
  searchPath: string,
  timeoutMs: number
): Promise<string | null> {
  let closeCode: number | null = null;
  const completed = new Promise<string | null>((resolve) => {
    let out = "";
    let done = false;
    const finish = (value: string | null) => {
      if (!done) {
        done = true;
        resolve(value);
      }
    };
    let child;
    try {
      child = spawn(binaryPath, args, {
        env: probeChildEnv(searchPath, process.env, process.platform),
        stdio: ["ignore", "pipe", "ignore"],
        shell: false,
        detached: process.platform !== "win32",
      });
    } catch {
      finish(null);
      return;
    }
    const killTree = () => {
      if (process.platform !== "win32" && typeof child.pid === "number") {
        try { process.kill(-child.pid, "SIGKILL"); } catch {}
      }
      try { child.kill("SIGKILL"); } catch {}
    };
    const timer = setTimeout(() => {
      killTree();
      finish(null);
    }, Math.max(1, timeoutMs));
    timer.unref?.();
    child.stdout?.on("data", (chunk: Buffer) => {
      if (out.length < 64 * 1024) out += chunk.toString("utf8", 0, Math.min(chunk.length, 64 * 1024 - out.length));
      if (out.length >= 64 * 1024) killTree();
    });
    child.on("close", (code) => { closeCode = code; });
    child.on("error", () => { clearTimeout(timer); finish(null); });
    child.on("close", () => { clearTimeout(timer); finish(out); });
  });
  return completed.then((out) => closeCode === 0 ? out : null);
}

export function defaultDetectDeps(homeDir?: string): DetectDeps {
  const home = homeDir ?? os.homedir();
  const searchPath = buildExpandedPath(process.env, home);
  const pathexts =
    process.platform === "win32"
      ? (process.env.PATHEXT || ".EXE;.CMD;.BAT;.COM").split(";").map((s) => s.trim()).filter(Boolean)
      : [];
  const candidateNames = (binary: string): string[] => {
    if (process.platform !== "win32") return [binary];
    const names = [binary];
    for (const ext of pathexts) {
      names.push(binary + ext.toLowerCase(), binary + ext);
    }
    return names;
  };

  const findOnPath = async (binary: string): Promise<string | null> => {
    for (const dir of searchPath.split(path.delimiter)) {
      if (!dir) continue;
      for (const name of candidateNames(binary)) {
        const candidate = path.join(dir, name);
        try {
          const st = await stat(candidate);
          if (!st.isFile()) continue;
          await access(candidate, constants.X_OK);
          return candidate;
        } catch {
          // 不存在或不可执行：下一个候选。
        }
      }
    }
    return null;
  };

  return {
    platform: process.platform,
    findOnPath,
    readVersion(binaryPath, args, timeoutMs = 3000) {
      return runAndCapture(binaryPath, args, searchPath, timeoutMs).then(
        (out) =>
          out
            ?.split(/\r?\n/)
            .map((s) => s.trim())
            .find((s) => s.length > 0) ?? null
      );
    },
    runLines(binaryPath, args) {
      return runAndCapture(binaryPath, args, searchPath, 8000).then(
        (out) => out?.split(/\r?\n/) ?? null
      );
    },
    async readJsonFile(pathFromHome) {
      try {
        const p = path.join(home, pathFromHome);
        const text = await readStateFileNoFollow(p, "assistant config", 1024 * 1024);
        if (text === null) return null;
        return JSON.parse(text) as unknown;
      } catch {
        return null;
      }
    },
    async exists(pathFromHome, minBytes) {
      try {
        const st = await lstat(path.join(home, pathFromHome));
        if (st.isSymbolicLink()) return false;
        if (minBytes !== undefined) return st.isFile() && st.size >= minBytes;
        return true;
      } catch {
        return false;
      }
    },
    async hasBwrap() {
      if (process.platform !== "linux") return false;
      return Boolean(await findOnPath("bwrap"));
    },
    async hasDarwinSandbox() {
      if (process.platform !== "darwin") return false;
      try {
        await access("/usr/bin/sandbox-exec", constants.X_OK);
        return true;
      } catch {
        return false;
      }
    },
  };
}
