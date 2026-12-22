import { constants as fsConstants } from "node:fs";
import { access, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { buildExpandedPath } from "./knownAgents.ts";
import type { DetectedAssistant, DetectedAssistantEngine } from "./types.ts";

/**
 * 电脑端助手自动探测的公开目录。
 *
 * 这张表只描述“普通用户电脑上常见哪些助手、默认该用哪种执行方式”。
 * 它刻意不同于 knownAgents.ts 的登录态/版本探测：这里只看可执行文件是否存在，
 * 不执行任何外部命令，不读取任何登录文件，也不把路径暴露给调用方。
 */
interface AssistantCatalogEntry {
  id: string;
  label: string;
  commandCandidates: readonly string[];
  engine: DetectedAssistantEngine;
}

export const ASSISTANT_CATALOG: readonly AssistantCatalogEntry[] = [
  {
    id: "claude-code",
    label: "Claude Code",
    commandCandidates: ["claude"],
    engine: "claude-code",
  },
  {
    id: "codex",
    label: "Codex",
    commandCandidates: ["codex"],
    engine: "codex",
  },
  {
    id: "gemini-cli",
    label: "Gemini CLI",
    commandCandidates: ["gemini"],
    engine: "gemini-cli",
  },
  {
    id: "cursor-agent",
    label: "Cursor",
    commandCandidates: ["cursor-agent", "agent", "cursor"],
    engine: "cli-agent",
  },
  {
    id: "devin",
    label: "Devin",
    commandCandidates: ["devin"],
    engine: "cli-agent",
  },
  {
    id: "opencode",
    label: "OpenCode",
    commandCandidates: ["opencode"],
    engine: "cli-agent",
  },
  {
    id: "goose",
    label: "Goose",
    commandCandidates: ["goose"],
    engine: "cli-agent",
  },
];

/**
 * 文件系统与平台边界。生产实现只 stat/access 文件；测试可以完全注入内存假文件系统。
 * searchDirs 供测试或宿主显式指定扫描目录；缺省时按 PATH 与常见安装位置构造。
 */
export interface AssistantDetectDeps {
  isExecutable: (filePath: string) => Promise<boolean>;
  searchDirs?: readonly string[];
  env?: NodeJS.ProcessEnv;
  homeDir?: string;
  platform?: NodeJS.Platform;
  pathExts?: readonly string[];
}

export function joinForPlatform(platform: NodeJS.Platform, ...parts: string[]): string {
  return platform === "win32" ? path.win32.join(...parts) : path.posix.join(...parts);
}

function normalizeDirKey(dir: string, platform: NodeJS.Platform): string {
  if (platform === "win32") {
    dir = path.win32.normalize(dir);
    return dir.replace(/[\\/]+/g, "\\").replace(/\\+$/g, "").toLowerCase();
  }
  return path.posix.normalize(dir).replace(/\/+$/g, "") || "/";
}

export const MAX_ASSISTANT_SEARCH_DIRS = 256;
const MAX_WINDOWS_PATH_EXTS = 32;
const WINDOWS_PATH_EXT_RE = /^\.[A-Za-z0-9]{1,16}$/;

export function dedupeSearchDirs(dirs: readonly string[], platform: NodeJS.Platform): string[] {
  const seen = new Set<string>(), out: string[] = [];
  for (const raw of dirs) {
    if (out.length >= MAX_ASSISTANT_SEARCH_DIRS) break;
    if (typeof raw !== "string") continue; const dir = String(raw ?? "").trim();
    if (!dir) continue;
    if (hasPathControlChars(dir)) continue;
    const absolute = platform === "win32" ? path.win32.isAbsolute(dir) : path.posix.isAbsolute(dir);
    if (!absolute) continue;
    const key = normalizeDirKey(dir, platform);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(dir);
  }
  return out;
}

/** 构造只读扫描目录：原 PATH 优先，再补常见用户级/系统级安装位置。 */
export function assistantSearchDirs(
  env: NodeJS.ProcessEnv,
  homeDir: string,
  platform: NodeJS.Platform
): string[] {
  const raw: string[] = [];
  if (platform === "win32") {
    raw.push(...(env.PATH ?? env.Path ?? env.path ?? "").split(";"));
    if (env.XDG_BIN_HOME) raw.push(env.XDG_BIN_HOME);
    const home = homeDir.trim();
    const appData = env.APPDATA ?? (home ? joinForPlatform(platform, home, "AppData", "Roaming") : "");
    const localAppData = env.LOCALAPPDATA ?? (home ? joinForPlatform(platform, home, "AppData", "Local") : "");
    if (appData) raw.push(joinForPlatform(platform, appData, "npm"));
    if (home) {
      raw.push(joinForPlatform(platform, home, "scoop", "shims"));
      raw.push(joinForPlatform(platform, home, ".local", "bin"));
      raw.push(joinForPlatform(platform, home, ".npm-global", "bin"));
      raw.push(joinForPlatform(platform, home, ".volta", "bin"));
      raw.push(joinForPlatform(platform, home, ".bun", "bin"));
      raw.push(joinForPlatform(platform, home, ".cargo", "bin"));
      raw.push(joinForPlatform(platform, home, ".opencode", "bin"));
    }
    if (env.ProgramData) raw.push(joinForPlatform(platform, env.ProgramData, "chocolatey", "bin"));
    if (localAppData) {
      raw.push(joinForPlatform(platform, localAppData, "cursor-agent"));
      raw.push(joinForPlatform(platform, localAppData, "Programs", "cursor-agent"));
      raw.push(joinForPlatform(platform, localAppData, "Programs", "cursor"));
      raw.push(joinForPlatform(platform, localAppData, "Programs", "Cursor"));
    }
  } else {
    raw.push(...buildExpandedPath(env, homeDir, platform).split(":"));
    if (env.XDG_BIN_HOME) raw.push(env.XDG_BIN_HOME);
    const home = homeDir.trim();
    if (home) raw.push(path.posix.join(home, ".opencode", "bin"));
    raw.push("/usr/local/bin", "/usr/bin", "/bin", "/opt/homebrew/bin");
  }
  return dedupeSearchDirs(raw, platform);
}

/** 默认文件判断：只检查文件存在与 POSIX 可执行位，绝不运行该文件。 */
export async function isExecutableFile(filePath: string, platform: NodeJS.Platform = process.platform): Promise<boolean> {
  if (!safeExecPath(filePath)) return false;
  try {
    const st = await stat(filePath);
    if (!st.isFile()) return false;
    if (platform === "win32") return true;
    await access(filePath, fsConstants.X_OK);
    return true;
  } catch {
    return false;
  }
}

export function defaultAssistantDetectDeps(): AssistantDetectDeps {
  const platform = process.platform;
  return {
    isExecutable: (filePath) => isExecutableFile(filePath, platform),
    env: process.env,
    homeDir: os.homedir(),
    platform,
  };
}

function windowsPathExtensions(pathExts: readonly string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of pathExts) {
    if (out.length >= MAX_WINDOWS_PATH_EXTS) break;
    if (typeof raw !== "string") continue;
    const ext = raw.trim().toLowerCase();
    if (!WINDOWS_PATH_EXT_RE.test(ext) || seen.has(ext)) continue;
    seen.add(ext);
    out.push(ext);
  }
  return out;
}

export function executableNames(command: string, platform: NodeJS.Platform, pathExts: readonly string[] | undefined): string[] {
  if (platform !== "win32") return [command];
  pathExts = pathExts?.filter((ext): ext is string => typeof ext === "string");
  const rawExts = (pathExts && pathExts.length > 0 ? pathExts : [".exe", ".cmd", ".bat", ".com"]).map((ext) => ext.toLowerCase());
  const exts = windowsPathExtensions(rawExts);
  return [command, ...exts.map((ext) => `${command}${ext}`)];
}

function assistantSummary(label: string, detected: boolean): string {
  return detected
    ? `已在这台电脑找到 ${label}，可以一键加入房间。`
    : `没有在这台电脑找到 ${label}。`;
}

/**
 * 只读探测固定目录。任一文件系统异常都按“没找到”处理；返回结果不含任何路径，
 * 因此可以安全地通过本机回环接口交给页面渲染。
 */
export async function detectAssistants(deps: AssistantDetectDeps): Promise<DetectedAssistant[]> {
  const platform = deps.platform ?? process.platform;
  const env = deps.env ?? process.env;
  const homeDir = deps.homeDir ?? os.homedir();
  const searchDirs = deps.searchDirs
    ? dedupeSearchDirs(deps.searchDirs, platform)
    : assistantSearchDirs(env, homeDir, platform);
  const pathExts =
    deps.pathExts ??
    (platform === "win32" ? (env.PATHEXT ?? "").split(";").map((ext) => ext.trim()).filter(Boolean) : undefined);
  const results: DetectedAssistant[] = [];

  for (const entry of ASSISTANT_CATALOG) {
    let commandName: string | null = null;
    outer: for (const command of entry.commandCandidates) {
      for (const fileName of executableNames(command, platform, pathExts)) {
        for (const dir of searchDirs) {
          const filePath = joinForPlatform(platform, dir, fileName);
          let found = false;
          try {
            found = await deps.isExecutable(filePath);
          } catch {
            found = false;
          }
          if (found) {
            commandName = command;
            break outer;
          }
        }
      }
    }
    const detected = commandName !== null;
    results.push({
      id: entry.id,
      label: entry.label,
      detected,
      commandName,
      engine: entry.engine,
      summary: assistantSummary(entry.label, detected),
    });
  }
  return results;
}

/** CLI 启动输出使用的白话中文摘要；只含数量和产品名，不含路径。 */
export function formatDetectedAssistantsForCli(results: readonly DetectedAssistant[]): string {
  const labels = results.filter((item) => item.detected).map((item) => item.label);
  if (labels.length === 0) return "未在这台电脑发现常见的电脑端助手";
  return `已在这台电脑发现 ${labels.length} 个助手：${labels.join("、")}`;
}

const PATH_CONTROL_CHARS_RE = /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u;

function hasPathControlChars(value: string): boolean {
  return PATH_CONTROL_CHARS_RE.test(value);
}

function safeExecPath(p: unknown): p is string {
  return typeof p === "string" && p.length > 0 && !hasPathControlChars(p);
}
