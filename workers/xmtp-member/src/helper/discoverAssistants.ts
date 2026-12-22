import { spawn, type ChildProcess } from "node:child_process";
import os from "node:os";
import { stripVTControlCharacters as svt } from "node:util";
import { assistantSearchDirs, dedupeSearchDirs, executableNames, isExecutableFile, joinForPlatform } from "./detectedAssistants.ts";
import { probeChildEnv } from "./probeChildEnv.ts";
import { strictIsoTimestampMs } from "../textBoundary.ts";

export const DISCOVERY_PROBE_TIMEOUT_MS = 1500;
export const DISCOVERY_TOTAL_TIMEOUT_MS = 2500;
const VERSION_OUTPUT_LIMIT_BYTES = 4096;
const MAX_VERSION_LENGTH = 32;

export const ASSISTANT_DISCOVERY_SPECS = [
  {
    id: "claude",
    displayName: "Claude Code",
    commandCandidates: ["claude"],
    versionArgs: ["--version"],
  },
  {
    id: "codex",
    displayName: "Codex",
    commandCandidates: ["codex"],
    versionArgs: ["--version"],
  },
  {
    id: "gemini",
    displayName: "Gemini CLI",
    commandCandidates: ["gemini"],
    versionArgs: ["--version"],
  },
  {
    id: "devin",
    displayName: "Devin CLI",
    commandCandidates: ["devin"],
    versionArgs: ["--version"],
  },
  {
    id: "cursor",
    displayName: "Cursor CLI",
    commandCandidates: ["cursor-agent", "agent", "cursor"],
    versionArgs: ["--version"],
  },
] as const;

type AssistantDiscoverySpec = (typeof ASSISTANT_DISCOVERY_SPECS)[number];
type AssistantDiscoveryId = AssistantDiscoverySpec["id"];

interface DiscoveredAssistantBase {
  id: AssistantDiscoveryId;
  displayName: string;
}

export type DiscoveredAssistant =
  | (DiscoveredAssistantBase & {
      installed: true;
      status: "ready";
      statusLabel: "已安装，可直接接入";
      version?: string;
    })
  | (DiscoveredAssistantBase & {
      installed: false;
      status: "not_installed";
      statusLabel: "未安装";
      version?: never;
    });

export interface AssistantDiscoveryReport {
  assistants: DiscoveredAssistant[];
  checkedAt: string;
}

export interface AssistantDiscoveryDeps {
  isExecutable?: (filePath: string) => Promise<boolean>;
  readVersion?: (executablePath: string, args: readonly string[], timeoutMs: number) => Promise<string | null>;
  searchDirs?: readonly string[];
  env?: NodeJS.ProcessEnv;
  homeDir?: string;
  platform?: NodeJS.Platform;
  pathExts?: readonly string[];
  probeTimeoutMs?: number;
  totalTimeoutMs?: number;
  nowIso?: () => string;
}

const NUMERIC_IDENTIFIER = String.raw`(?:0|[1-9]\d*)`;
const ALPHANUMERIC_IDENTIFIER = String.raw`(?:\d*[A-Za-z-][0-9A-Za-z-]*)`;
const PRERELEASE_IDENTIFIER = `(?:${NUMERIC_IDENTIFIER}|${ALPHANUMERIC_IDENTIFIER})`;
const PRERELEASE = `(?:-${PRERELEASE_IDENTIFIER}(?:\\.${PRERELEASE_IDENTIFIER})*)?`;
const BUILD_IDENTIFIER = String.raw`[0-9A-Za-z-]+`;
const BUILD = `(?:\\+${BUILD_IDENTIFIER}(?:\\.${BUILD_IDENTIFIER})*)?`;
const SEMVER_BODY = `${NUMERIC_IDENTIFIER}\\.${NUMERIC_IDENTIFIER}\\.${NUMERIC_IDENTIFIER}${PRERELEASE}${BUILD}`;
const STRICT_SEMVER_RE = new RegExp(`^${SEMVER_BODY}$`);
const VERSION_CANDIDATE_RE = /(?<![0-9A-Za-z+._-])[vV]?\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?(?![0-9A-Za-z+._-])/g;

function specById(id: unknown): AssistantDiscoverySpec | null {
  return ASSISTANT_DISCOVERY_SPECS.find((spec) => spec.id === id) ?? null;
}

function readyAssistant(spec: AssistantDiscoverySpec, version?: string): DiscoveredAssistant {
  return {
    id: spec.id,
    displayName: spec.displayName,
    installed: true,
    status: "ready",
    statusLabel: "已安装，可直接接入",
    ...(version ? { version } : {}),
  };
}

function notInstalledAssistant(spec: AssistantDiscoverySpec): DiscoveredAssistant {
  return {
    id: spec.id,
    displayName: spec.displayName,
    installed: false,
    status: "not_installed",
    statusLabel: "未安装",
  };
}

export function extractSemanticVersion(rawOutput: unknown): string | undefined {
  if (typeof rawOutput !== "string" || rawOutput.length === 0) return undefined;
  rawOutput = svt(rawOutput);
  if (typeof rawOutput !== "string") return undefined;
  const bounded = rawOutput.slice(0, VERSION_OUTPUT_LIMIT_BYTES);
  for (const match of bounded.matchAll(VERSION_CANDIDATE_RE)) {
    const candidate = match[0].replace(/^[vV]/, "");
    if (candidate.length <= MAX_VERSION_LENGTH && STRICT_SEMVER_RE.test(candidate)) {
      return candidate;
    }
  }
  return undefined;
}

const CHECKED_AT_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/;
function validCheckedAt(value: unknown): string | null {
  if (typeof value !== "string" || value.length > 32 || !CHECKED_AT_RE.test(value)) return null;
  return strictIsoTimestampMs(value) === null ? null : value;
}

function sanitizeDiscoveredAssistant(input: unknown): DiscoveredAssistant | null {
  if (!input || typeof input !== "object") return null;
  const raw = asOwnDiscoveryRecord(input);
  if (!raw) return null;
  const spec = specById(raw.id);
  if (!spec) return null;
  const installed = raw.installed === true;
  if (!installed) return notInstalledAssistant(spec);
  return readyAssistant(spec, extractSemanticVersion(raw.version));
}

export function sanitizeAssistantDiscoveryReport(input: unknown, fallbackCheckedAt: string): AssistantDiscoveryReport {
  const raw = asOwnDiscoveryRecord(input) ?? {};
  const rawAssistants = Array.isArray(raw.assistants) ? raw.assistants : [];
  const firstById = new Map<AssistantDiscoveryId, unknown>();
  for (const item of rawAssistants) {
    if (firstById.size === ASSISTANT_DISCOVERY_SPECS.length) break;
    const owned = asOwnDiscoveryRecord(item);
    if (!owned) continue;
    const spec = specById(owned.id);
    if (spec && !firstById.has(spec.id)) firstById.set(spec.id, item);
  }
  const assistants = ASSISTANT_DISCOVERY_SPECS.map((spec) =>
    sanitizeDiscoveredAssistant(firstById.get(spec.id)) ?? notInstalledAssistant(spec)
  );
  return {
    assistants,
    checkedAt: validCheckedAt(raw.checkedAt) ?? validCheckedAt(fallbackCheckedAt) ?? "1970-01-01T00:00:00.000Z",
  };
}

async function findExecutable(
  spec: AssistantDiscoverySpec,
  searchDirs: readonly string[],
  platform: NodeJS.Platform,
  pathExts: readonly string[] | undefined,
  isExecutable: (filePath: string) => Promise<boolean>
): Promise<string | null> {
  for (const command of spec.commandCandidates) {
    for (const fileName of executableNames(command, platform, pathExts)) {
      for (const dir of searchDirs) {
        const filePath = joinForPlatform(platform, dir, fileName);
        try {
          if (await isExecutable(filePath)) return filePath;
        } catch {
        }
      }
    }
  }
  return null;
}

function positiveTimeout(value: number | undefined, fallback: number): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return fallback;
  value = Math.max(1, Math.min(value, 2_147_483_647));
  return Math.floor(value);
}

async function timeoutFallback<T>(work: Promise<T>, timeoutMs: number, fallback: T): Promise<T> {
  if (timeoutMs <= 0) {
    void work.catch(() => {});
    return fallback;
  }
  let timer: NodeJS.Timeout | null = null;
  const timeout = new Promise<T>((resolve) => {
    timer = setTimeout(() => resolve(fallback), timeoutMs);
  });
  const safeWork = work.catch(() => fallback);
  try {
    return await Promise.race([safeWork, timeout]);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

async function waitWithin(promise: Promise<unknown>, timeoutMs: number): Promise<void> {
  if (timeoutMs <= 0) return;
  let timer: NodeJS.Timeout | null = null;
  const timeout = new Promise<"timeout">((resolve) => {
    timer = setTimeout(() => resolve("timeout"), timeoutMs);
  });
  const completed = promise.then(
    () => "done" as const,
    () => "done" as const
  );
  const result = await Promise.race([completed, timeout]);
  if (result === "done" && timer) clearTimeout(timer);
}

function captureVersionOutput(
  executablePath: string,
  args: readonly string[],
  timeoutMs: number,
  searchPath: string,
  platform: NodeJS.Platform,
  hostEnv: NodeJS.ProcessEnv
): Promise<string | null> {
  return new Promise((resolve) => {
    const childEnv = probeChildEnv(searchPath, hostEnv, platform);

    let child: ChildProcess;
    try {
      child = spawn(executablePath, [...args], {
        env: childEnv,
        shell: false,
        detached: platform !== "win32",
        stdio: ["ignore", "pipe", "ignore"],
      });
    } catch {
      resolve(null);
      return;
    }

    const chunks: Buffer[] = [];
    let byteLength = 0;
    let settled = false;
    let timer: NodeJS.Timeout | null = null;
    const finish = (value: string | null): void => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      resolve(value);
    };
    const terminate = (signal: NodeJS.Signals): void => {
      if (platform !== "win32" && child.pid) {
        try {
          process.kill(-child.pid, signal);
          return;
        } catch {
        }
      }
      try {
        child.kill(signal);
      } catch {
      }
    };

    timer = setTimeout(() => {
      terminate("SIGTERM");
      const killTimer = setTimeout(() => terminate("SIGKILL"), 100);
      killTimer.unref?.();
      finish(null);
    }, timeoutMs);

    child.stdout?.on("data", (chunk: Buffer) => {
      const remaining = VERSION_OUTPUT_LIMIT_BYTES - byteLength;
      if (remaining > 0) {
        chunks.push(chunk.subarray(0, remaining));
        byteLength += Math.min(chunk.length, remaining);
      }
      if (chunk.length > remaining) terminate("SIGTERM");
    });
    child.on("error", () => finish(null));
    child.on("close", () => {
      const output = Buffer.concat(chunks).toString("utf8");
      finish(output ? output : null);
    });
  });
}

function childEnvPath(searchDirs: readonly string[], platform: NodeJS.Platform): string {
  const separator = platform === "win32" ? ";" : ":";
  const dirs: string[] = [];
  const seen = new Set<string>();
  const push = (dir: string): void => {
    if (dir.includes(separator) || /[\u0000-\u001f\u007f]/.test(dir)) return;
    if (/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(dir)) return;
    if (!dir || seen.has(dir)) return;
    seen.add(dir);
    dirs.push(dir);
  };
  for (const dir of searchDirs) push(dir);
  if (platform !== "win32") {
    for (const dir of ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]) push(dir);
  }
  return dirs.join(platform === "win32" ? ";" : ":");
}

interface ProbeContext {
  searchDirs: readonly string[];
  platform: NodeJS.Platform;
  pathExts: readonly string[] | undefined;
  isExecutable: (filePath: string) => Promise<boolean>;
  readVersion: (executablePath: string, args: readonly string[], timeoutMs: number) => Promise<string | null>;
  probeTimeoutMs: number;
}

async function probeAssistant(spec: AssistantDiscoverySpec, context: ProbeContext): Promise<DiscoveredAssistant> {
  const fallback = notInstalledAssistant(spec);
  const startedAt = performance.now();
  const scanWork = findExecutable(
    spec,
    context.searchDirs,
    context.platform,
    context.pathExts,
    context.isExecutable
  );
  const executablePath = await timeoutFallback(scanWork, context.probeTimeoutMs, null);
  if (!executablePath) return fallback;

  const elapsedMs = performance.now() - startedAt;
  const versionTimeoutMs = Math.max(1, context.probeTimeoutMs - elapsedMs);
  let rawVersion: string | null = null;
  try {
    rawVersion = await timeoutFallback(
      context.readVersion(executablePath, spec.versionArgs, versionTimeoutMs),
      versionTimeoutMs,
      null
    );
  } catch {
    rawVersion = null;
  }
  return readyAssistant(spec, extractSemanticVersion(rawVersion));
}

export function defaultAssistantDiscoveryDeps(): AssistantDiscoveryDeps {
  return {
    env: process.env,
    homeDir: os.homedir(),
    platform: process.platform,
  };
}

export async function discoverAssistants(deps: AssistantDiscoveryDeps = {}): Promise<AssistantDiscoveryReport> {
  const platform = deps.platform ?? process.platform;
  const env = deps.env ?? process.env;
  const homeDir = deps.homeDir ?? os.homedir();
  const searchDirs = dedupeSearchDirs(deps.searchDirs ?? assistantSearchDirs(env, homeDir, platform), platform);
  const pathExts =
    deps.pathExts ??
    (platform === "win32" ? (env.PATHEXT ?? "").split(";").map((ext) => ext.trim()).filter(Boolean) : undefined);
  const searchPath = childEnvPath(searchDirs, platform);
  const probeTimeoutMs = positiveTimeout(deps.probeTimeoutMs, DISCOVERY_PROBE_TIMEOUT_MS);
  const totalTimeoutMs = positiveTimeout(deps.totalTimeoutMs, DISCOVERY_TOTAL_TIMEOUT_MS);
  const isExecutable = deps.isExecutable ?? ((filePath: string) => isExecutableFile(filePath, platform));
  const readVersion =
    deps.readVersion ??
    ((executablePath: string, args: readonly string[], timeoutMs: number) =>
      captureVersionOutput(executablePath, args, timeoutMs, searchPath, platform, env));
  const context: ProbeContext = {
    searchDirs,
    platform,
    pathExts,
    isExecutable,
    readVersion,
    probeTimeoutMs,
  };

  const slots = new Array<DiscoveredAssistant | undefined>(ASSISTANT_DISCOVERY_SPECS.length);
  const probes = ASSISTANT_DISCOVERY_SPECS.map((spec, index) =>
    probeAssistant(spec, context).then(
      (result) => {
        slots[index] = result;
      },
      () => {
        slots[index] = notInstalledAssistant(spec);
      }
    )
  );
  await waitWithin(Promise.all(probes), totalTimeoutMs);

  const assistants = ASSISTANT_DISCOVERY_SPECS.map((spec, index) => slots[index] ?? notInstalledAssistant(spec));
  const fallbackCheckedAt = new Date().toISOString();
  return sanitizeAssistantDiscoveryReport(
    {
      assistants,
      checkedAt: deps.nowIso?.() ?? fallbackCheckedAt,
    },
    fallbackCheckedAt
  );
}

export function formatAssistantDiscoveryReport(report: AssistantDiscoveryReport): string {
  const lines = ["电脑端助手探测结果："];
  for (const item of report.assistants) {
    const version = item.installed && item.version ? `，版本 ${item.version}` : "";
    lines.push(`${item.displayName}：${item.statusLabel}${version}`);
  }
  lines.push("已经安装的助手可以直接接入；未安装的助手可以先安装，再重新运行 mapr discover。");
  return lines.map((line) => svt(line).replace(/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/gu, " ").replace(/\s+/gu, " ").trim()).join("\n");
}

function asOwnDiscoveryRecord(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const out: Record<string, unknown> = Object.create(null);
  for (const key of Object.keys(value)) out[key] = Reflect.get(value, key);
  return out;
}
