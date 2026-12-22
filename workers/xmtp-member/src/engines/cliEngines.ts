import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { accessSync, closeSync, constants, existsSync, openSync, readdirSync, readSync, realpathSync } from "node:fs";
import { mkdir, open, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { appendDiagnosticEvent, diagnosticLogPath } from "../diagnostics.ts";
import { buildExpandedPath } from "../helper/knownAgents.ts";
import { structuredErrorInfo, StructuredOperationError, type StructuredErrorCode } from "../structuredError.ts";
import { HIDDEN_IDENTIFIER_RE, hasInvisibleUnicodeControlText, hasUnicodeControlText } from "../textBoundary.ts";
import { cliAgentSpec } from "./cliAgentSpecs.ts";
import type { EngineConfig, ReplyEngine, ReplyRequest } from "./types.ts";
import { MAX_REPLY_BYTES, truncateUtf8Bytes } from "./types.ts";

type CliConfig<K extends "claude-code" | "codex" | "gemini-cli"> = Extract<EngineConfig, { kind: K }>;

export interface CliRun {
  argv: string[];
  stdin: string;
  cwd: string;
  signal: AbortSignal;
  /** 只传白名单设置项；不得把成员进程的 XMTP_WALLET_KEY、HUB_TOKEN 等传给子进程。 */
  env: NodeJS.ProcessEnv;
  maxOutputBytes: number;
}

interface CliResult {
  code: number | null;
  stdout: string;
  stderr: string;
  truncated: boolean;
}

const SIGKILL_AFTER_MS = 5_000;

// room 归一化：负数归零，正值钳到块长，NaN 返回空。
export function copyOutputChunkWithinCap(chunk: Buffer, room: number): Buffer {
  if(room!==room)room=0;
  room = Math.min(chunk.length, Math.max(0, room));
  return Buffer.from(chunk.subarray(0, room));
}

function abortError(): Error {
  return new DOMException("The operation was aborted", "AbortError");
}

async function cliFailure(
  engine: string,
  errorCode: StructuredErrorCode,
  result: Pick<CliResult, "code" | "stdout" | "stderr">,
  env: NodeJS.ProcessEnv
): Promise<StructuredOperationError> {
  const info = structuredErrorInfo(errorCode, { exitCode: result.code });
  const log = diagnosticLogPath(env);
  if (log) {
    await appendDiagnosticEvent(log, {
      source: "cli-engine",
      event: errorCode,
      occurredAt: info.occurredAt,
      requestId: info.requestId,
      errorCode,
      exitCode: result.code,
      detail: {
        engine,
        stdoutBytes: Buffer.byteLength(result.stdout, "utf8"),
        stderrBytes: Buffer.byteLength(result.stderr, "utf8"),
      },
    }, env).catch(() => {});
  }
  return new StructuredOperationError(info);
}

/**
 * 运行一次本机 Agent 命令。
 * - 用 spawn(argv[0], argv.slice(1))，不经过 shell。
 * - signal 触发时先 SIGTERM，5 秒后 SIGKILL，并以 AbortError 拒绝。
 * - stdout 超过 maxOutputBytes 时截断并标记 truncated。
 */
export async function runCli(run: CliRun): Promise<CliResult> {
  return new Promise((resolve, reject) => {
    if (run.signal.aborted) {
      reject(abortError());
      return;
    }
    validateCliRun(run);
    const child = spawn(run.argv[0], run.argv.slice(1), {
      cwd: run.cwd,
      env: run.env,
      shell: false,
      detached: process.platform !== "win32",
      stdio: ["pipe", "pipe", "pipe"],
    });
    // 输出上限在挂接数据处理器前归一化（见函数头注释）：Infinity 不限量、NaN 谎报未截断。
    run = {
      ...run,
      maxOutputBytes: Number.isFinite(run.maxOutputBytes) && run.maxOutputBytes > 0
        ? Math.max(1, Math.floor(run.maxOutputBytes))
        : run.maxOutputBytes === 0 ? 0 : MAX_REPLY_BYTES,
    };
    run.maxOutputBytes = Math.min(run.maxOutputBytes, MAX_REPLY_BYTES);

    const outChunks: Buffer[] = [];
    const errChunks: Buffer[] = [];
    let outBytes = 0;
    let errBytes = 0;
    let truncated = false;
    let settled = false;
    let killTimer: ReturnType<typeof setTimeout> | undefined;

    const killGroup = (signal: NodeJS.Signals) => {
      if (process.platform === "win32" || child.pid === undefined) return;
      try {
        process.kill(-child.pid, signal);
      } catch {
      }
    };
    const kill = () => {
      child.kill("SIGTERM");
      killGroup("SIGTERM");
      if (killTimer) return;
      killTimer = setTimeout(() => { child.kill("SIGKILL"); killGroup("SIGKILL"); }, SIGKILL_AFTER_MS);
      killTimer.unref();
    };
    const onAbort = () => kill();
    if (run.signal.aborted) {
      kill();
    } else {
      run.signal.addEventListener("abort", onAbort, { once: true });
    }

    const destroyOutputPipes = () => {
      child.stdout.destroy();
      child.stderr.destroy();
    };
    const capOutput = () => {
      truncated = true;
      destroyOutputPipes();
      if (!killTimer) kill();
    };
    child.stdout.on("data", (chunk: Buffer) => {
      const room = run.maxOutputBytes - outBytes;
      if (room > 0) outChunks.push(copyOutputChunkWithinCap(chunk, room));
      outBytes += chunk.length;
      if (outBytes > run.maxOutputBytes) capOutput();
    });
    child.stderr.on("data", (chunk: Buffer) => {
      const room = run.maxOutputBytes - errBytes;
      if (room > 0) errChunks.push(copyOutputChunkWithinCap(chunk, room));
      errBytes += chunk.length;
      if (errBytes > run.maxOutputBytes) capOutput();
    });
    child.stdin.on("error", () => {
      // 子进程提前退出会触发 EPIPE，结果以 close 事件为准。
    });
    child.stdin.end(run.stdin);

    child.on("exit", () => killGroup("SIGKILL"));
    child.on("error", (err) => {
      if (settled) return;
      settled = true;
      // spawn 后错误（如句柄异常）也要收口进程组：只清计时器会留下孤儿孙进程继续写沙箱。
      killGroup("SIGKILL");
      if (killTimer) clearTimeout(killTimer);
      run.signal.removeEventListener("abort", onAbort);
      // Node spawn errors may embed the executable path and arguments.
      void err;
      reject(new StructuredOperationError(structuredErrorInfo("cli_exited")));
    });
    child.on("close", (code) => {
      if (settled) return;
      settled = true;
      if (killTimer) {
        killGroup("SIGKILL");
        clearTimeout(killTimer);
      } else {
        killGroup("SIGKILL");
      }
      run.signal.removeEventListener("abort", onAbort);
      if (run.signal.aborted) {
        reject(abortError());
        return;
      }
      resolve({
        code,
        stdout: truncateUtf8Bytes(Buffer.concat(outChunks).toString("utf8"), run.maxOutputBytes),
        stderr: truncateUtf8Bytes(Buffer.concat(errChunks).toString("utf8"), run.maxOutputBytes),
        truncated,
      });
    });
  });
}

function validateModelArg(model: string): void {
  if (typeof model !== "string" || model.startsWith("-") || hasUnicodeControlText(model)) throw new Error("invalid_cli_argument");
}

function validateCliRun(run: CliRun): void {
  if (!Array.isArray(run.argv) || typeof run.cwd !== "string" || !run.cwd ||
      typeof run.stdin !== "string" ||
      typeof run.argv[0] !== "string" || run.argv.some((value) => typeof value !== "string" || value.includes("\0")) ||
      run.cwd.includes("\0")) {
    throw new Error("invalid_cli_argument");
  }
  if (!run.env || typeof run.env !== "object" ||
      Object.values(run.env).some((value) => value !== undefined && typeof value !== "string")) {
    throw new Error("invalid_cli_environment");
  }
  const [binary, ...args] = run.argv;
  if (!binary || HIDDEN_IDENTIFIER_RE.test(binary) || HIDDEN_IDENTIFIER_RE.test(run.cwd) ||
      args.some((value) => hasInvisibleUnicodeControlText(value, { allowJoiners: true }))) {
    throw new Error("invalid_cli_argument");
  }
  if (Object.entries(run.env).some(([name, value]) =>
    !/^[^=]+$/.test(name) || HIDDEN_IDENTIFIER_RE.test(name) ||
    (value !== undefined && HIDDEN_IDENTIFIER_RE.test(value)))) {
    throw new Error("invalid_cli_environment");
  }
  if (Object.entries(run.env).some(([name, value]) => name.includes("\0") || (value !== undefined && value.includes("\0")))) {
    throw new Error("invalid_cli_environment");
  }
}

/**
 * 子进程设置项白名单：PATH、HOME、LANG、TERM，以及该 Agent 自己登录所需的项
 * （claude-code: ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN / ANTHROPIC_BASE_URL / ANTHROPIC_MODEL；
 * codex: OPENAI_API_KEY、CODEX_HOME；gemini-cli: GEMINI_API_KEY）。
 */
const CHILD_ENV_KEYS: Record<"claude-code" | "codex" | "gemini-cli", readonly string[]> = {
  "claude-code": ["PATH", "HOME", "LANG", "TERM", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL"],
  codex: ["PATH", "HOME", "LANG", "TERM", "OPENAI_API_KEY", "CODEX_HOME"],
  "gemini-cli": ["PATH", "HOME", "LANG", "TERM", "GEMINI_API_KEY"],
};

const MINIMAL_ENV_PASSTHROUGH = ["HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "TMPDIR"] as const;
const POSIX_SYSTEM_PATHS = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"] as const;

/**
 * 极简安全子进程环境：仅透传基础非敏感系统变量并补齐可执行文件目录与常见包管理器 PATH，
 * 确保 systemd / launchd 极简环境下 `#!/usr/bin/env node` 始终可用，且绝不泄露宿主机 API Key。
 */
export function minimalEnv(
  parent: NodeJS.ProcessEnv = process.env,
  binaryPath?: string,
  platform: NodeJS.Platform = process.platform
): NodeJS.ProcessEnv {
  const out: NodeJS.ProcessEnv = {};
  for (const key of MINIMAL_ENV_PASSTHROUGH) {
    const value = parent[key];
    if (value !== undefined) out[key] = value;
  }

  if (platform === "win32") {
    const parts: string[] = [];
    if (binaryPath && path.win32.isAbsolute(binaryPath)) parts.push(path.win32.dirname(binaryPath));
    const rawPath = parent.PATH ?? parent.Path ?? "";
    if (rawPath) {
      parts.push(...rawPath.split(";").map((value) => value.trim()).filter((value) => path.win32.isAbsolute(value)));
    }
    if (parts.length > 0) out.PATH = parts.join(";");
    for (const winKey of ["SystemRoot", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PATHEXT"] as const) {
      if (parent[winKey] !== undefined) out[winKey] = parent[winKey];
    }
    return out;
  }

  const seen = new Set<string>();
  const dirs: string[] = [];
  const add = (dir: string | undefined) => {
    const cleaned = (dir || "").trim();
    if (!cleaned || !path.posix.isAbsolute(cleaned) || seen.has(cleaned)) return;
    seen.add(cleaned);
    dirs.push(cleaned);
  };

  if (binaryPath) {
    add(path.posix.dirname(binaryPath));
  }
  if (parent.HOME) {
    for (const d of buildExpandedPath(parent, parent.HOME, platform).split(":")) {
      add(d);
    }
  } else {
    for (const d of (parent.PATH || "").split(":")) {
      add(d);
    }
  }
  for (const d of POSIX_SYSTEM_PATHS) {
    add(d);
  }
  out.PATH = dirs.join(":");
  return out;
}

export function childEnv(kind: "claude-code" | "codex" | "gemini-cli", parent: NodeJS.ProcessEnv): NodeJS.ProcessEnv {
  if (!Object.hasOwn(CHILD_ENV_KEYS, kind)) return {};
  const out: NodeJS.ProcessEnv = {};
  for (const key of CHILD_ENV_KEYS[kind]) {
    const value = parent[key];
    if (value !== undefined) out[key] = value;
  }
  return out;
}

export async function readUtf8BoundedLoop(
  readChunk: (buffer: Buffer, offset: number, length: number, position: number) => Promise<number>,
  maxBytes: number
): Promise<string> {
  if (!Number.isSafeInteger(maxBytes) || maxBytes < 0) throw new Error("invalid_cli_output_limit");
  const buffer = Buffer.alloc(maxBytes + 1);
  let offset = 0;
  for (;;) {
    const bytesRead = await checkedRead(readChunk, buffer, offset);
    if (bytesRead === 0) break;
    offset += bytesRead;
    if (offset > maxBytes) throw new Error("cli_output_too_large");
  }
  return buffer.subarray(0, offset).toString("utf8");
}

async function checkedRead(
  readChunk: (buffer: Buffer, offset: number, length: number, position: number) => Promise<number>,
  buffer: Buffer,
  offset: number,
): Promise<number> {
  const bytesRead = await readChunk(buffer, offset, buffer.length - offset, offset);
  assertNonNegSafeRead(bytesRead);
  return bytesRead;
}

function assertNonNegSafeRead(bytesRead: number): void {
  if (!Number.isSafeInteger(bytesRead) || bytesRead < 0) throw new Error("invalid_cli_output_read");
}

async function readUtf8FileBounded(file: string, maxBytes: number): Promise<string> {
  const noFollow = "O_NOFOLLOW" in constants ? constants.O_NOFOLLOW : 0;
  const handle = await open(file, constants.O_RDONLY | noFollow);
  try {
    const stat = await handle.stat();
    if (!stat.isFile()) throw new Error("cli_output_not_regular_file");
    if (stat.nlink !== 1) throw new Error("cli_output_hardlink_rejected");
    return await readUtf8BoundedLoop(async (buffer, offset, length, position) => {
      const { bytesRead } = await handle.read(buffer, offset, length, position);
      return bytesRead;
    }, maxBytes);
  } finally {
    await handle.close();
  }
}

/**
 * Claude Code 纯对话模式，提示词走 stdin：
 *   claude -p --output-format json --tools "" --strict-mcp-config
 *          --setting-sources project --no-session-persistence [--model M]
 * 工作目录是空白沙箱，因此 project 级设置为空，主人的自动触发设置不会执行。
 * 输出是单个 JSON，取 `result` 字段；`is_error` 为 true 时抛错。
 */
export function claudeArgv(config: CliConfig<"claude-code">): string[] {
  if (config.model) validateModelArg(config.model);
  const argv = [
    config.binaryPath,
    "-p",
    "--output-format", "json",
    "--tools", "",
    "--strict-mcp-config",
    "--setting-sources", "project",
    "--no-session-persistence",
  ];
  if (config.model) argv.push("--model", config.model);
  return argv;
}

/** Codex 非交互模式，提示词走 stdin，回复从 outFile 读取。 */
export function codexArgv(config: CliConfig<"codex">, outFile: string): string[] {
  const argv = [
    config.binaryPath,
    "exec",
    "--sandbox", "read-only",
    "--skip-git-repo-check",
    "--ephemeral",
    "-C", config.sandboxDir,
    "-o", outFile,
  ];
  if (config.model) validateModelArg(config.model);
  if (config.model) argv.push("-m", config.model);
  argv.push("-");
  return argv;
}

/** Gemini CLI：gemini -p <prompt>。这台 Linux 机器没有装 gemini，实现者必须先用真实命令核对参数。 */
export function geminiArgv(config: CliConfig<"gemini-cli">, prompt: string): string[] {
  const argv = [config.binaryPath, "-p", prompt];
  if (config.model) validateModelArg(config.model);
  if (config.model) argv.push("-m", config.model);
  return argv;
}

export function claudeCodeEngine(config: CliConfig<"claude-code">): ReplyEngine {
  return {
    kind: "claude-code",
    async reply(req: ReplyRequest): Promise<string> {
      const base = minimalEnv(process.env, config.binaryPath);
      const result = await runCli({
        argv: claudeArgv(config),
        stdin: req.prompt,
        cwd: config.sandboxDir,
        signal: req.signal,
        env: { ...childEnv("claude-code", process.env), PATH: base.PATH },
        maxOutputBytes: MAX_REPLY_BYTES,
      });
      let data: any = null;
      try {
        data = JSON.parse(result.stdout);
      } catch {
        // claude 的非零退出也可能不带 JSON，报错走 stderr。
      }
      const resultText = typeof data?.result === "string" ? data.result : null;
      if (result.code !== 0 || data?.is_error) {
        throw await cliFailure("claude-code", "cli_exited", result, process.env);
      }
      if (result.truncated || resultText === null) {
        throw await cliFailure("claude-code", "cli_output_missing", result, process.env);
      }
      return resultText;
    },
  };
}

export interface BwrapSpec {
  bwrapPath: string;
  binaryPath: string;
  sandboxDir: string;
  codexHome: string | null;
  homeDir: string | null;
  /** 环境相关的额外只读目录（如本机模型网关的配置目录）。 */
  extraRoDirs?: string[];
  /** 环境相关的额外可写目录（如本机模型网关的状态目录）。 */
  extraRwDirs?: string[];
}

const BWRAP_SYSTEM_DIRS = ["/usr", "/bin", "/lib", "/lib64", "/sbin", "/etc"];

function isSystemDir(dir: string): boolean {
  return BWRAP_SYSTEM_DIRS.some((s) => dir === s || dir.startsWith(s + path.sep));
}

/** dir 是家目录本身、或是家目录的上级（挂了它等于挂了整个家）。 */
function coversHome(dir: string, homeDir: string | null): boolean {
  if (!homeDir) return false;
  const normDir = path.posix.normalize(dir).replace(/\/+$/, "") || "/";
  const normHome = path.posix.normalize(homeDir).replace(/\/+$/, "") || "/";
  if (normDir === "/") return true;
  return normDir === normHome || normHome.startsWith(normDir + path.sep);
}

const EXEC_TARGET_RE = /exec\s+['"]?(\/[^\s'"`]+)/g;

/** 包装脚本里 exec 到的绝对路径目标；只读文件头，非脚本返回空。 */
function scriptExecTargets(file: string): string[] {
  try {
    const fd = openSync(file, "r");
    try {
      const buf = Buffer.alloc(16_384);
      const n = readSync(fd, buf, 0, buf.length, 0);
      const head = buf.subarray(0, n).toString("utf8");
      if (!head.startsWith("#!")) return [];
      return [...head.matchAll(EXEC_TARGET_RE)].map((m) => m[1]);
    } finally {
      closeSync(fd);
    }
  } catch {
    return [];
  }
}

/**
 * 工具链要挂载的目录：入口文件所在目录和它的上一级；若是包装脚本，再跟上
 * exec 目标的两级目录（最多追 3 层，覆盖 script → script → binary 的链）。
 * 已挂在系统目录下的不重复挂；家目录本身及其上级永远不挂。
 * 家目录下面的具体子目录可以挂：不隔离时子进程本来就能读整个家目录，
 * 只读挂它自己的安装目录是更小的暴露。
 */
export function toolchainDirs(resolvedBinary: string, homeDir: string | null): string[] {
  const dirs = new Set<string>();
  const seen = new Set<string>();
  let frontier = [resolvedBinary];
  for (let level = 0; level < 3 && frontier.length > 0; level++) {
    const next: string[] = [];
    for (const file of frontier) {
      if (seen.has(file)) continue;
      seen.add(file);
      for (const dir of [path.dirname(file), path.dirname(path.dirname(file))]) {
        if (dir !== "/" && !isSystemDir(dir) && !coversHome(dir, homeDir)) {
          dirs.add(dir);
        }
      }
      for (const target of scriptExecTargets(file)) {
        try {
          next.push(realpathSync(target));
        } catch { /* 目标不存在则跳过 */ }
      }
    }
    frontier = next;
  }
  return [...dirs];
}

const ARG0_SCAN_DIRS = 8;
const ARG0_SCAN_FILES = 32;

/**
 * codex 会把 apply_patch、codex-linux-sandbox 等辅助二进制以软链形式释放到
 * $CODEX_HOME/tmp/arg0/codex-arg0XXXX/ 与 $CODEX_HOME/agents/<id>/tmp/arg0/…/。
 * 软链目标指向安装包 vendor 目录；白名单模式下目标目录可能在家目录遮挡之下，
 * 需要把解析后的目标目录补挂回去。扫描有上限，悬空软链跳过。
 */
function pathInside(dir: string, root: string): boolean {
  const relative = path.relative(root, dir);
  return relative === "" || (!relative.startsWith("..") && !path.isAbsolute(relative));
}

const CODEX_VENDOR_DIR_RE = /(?:^|\/)node_modules\/@openai\/codex(?:-(?:linux|darwin|win32)-(?:x64|arm64))?\/vendor(?:\/|$)/;

function isCodexVendorDir(dir: string): boolean {
  return CODEX_VENDOR_DIR_RE.test(path.posix.normalize(dir));
}

function arg0HelperDirs(codexHome: string, allowedRoots: readonly string[]): string[] {
  const dirs = new Set<string>();
  const roots = [path.join(codexHome, "tmp", "arg0")];
  const agentsDir = path.join(codexHome, "agents");
  try {
    for (const agent of readdirSync(agentsDir).slice(0, ARG0_SCAN_DIRS)) {
      roots.push(path.join(agentsDir, agent, "tmp", "arg0"));
    }
  } catch { /* 没有 agents 目录 */ }
  for (const root of roots) {
    let entries: string[];
    try {
      entries = readdirSync(root).slice(0, ARG0_SCAN_DIRS);
    } catch {
      continue;
    }
    for (const entry of entries) {
      const dir = path.join(root, entry);
      let files: string[];
      try {
        files = readdirSync(dir).slice(0, ARG0_SCAN_FILES);
      } catch {
        continue;
      }
      for (const file of files) {
        try {
          const targetDir = path.dirname(realpathSync(path.join(dir, file)));
          if (allowedRoots.some((root) => pathInside(targetDir, root)) || isCodexVendorDir(targetDir)) dirs.add(targetDir);
        } catch { /* 悬空软链跳过 */ }
      }
    }
  }
  return [...dirs];
}

/** home 不在 /home、/root 之下时（如 /data）需要单独遮住；软链真实目标也要一起遮住。 */
function homeMaskDirs(homeDir: string | null): string[] {
  if (!homeDir) return [];
  const candidates = new Set<string>([path.posix.normalize(homeDir)]);
  try {
    candidates.add(realpathSync(homeDir));
  } catch { /* 家目录不存在时仍遮住字面路径 */ }
  return [...candidates].filter((candidate) => {
    if (candidate === "/") return false;
    if (candidate === "/home" || candidate === "/root") return false;
    if (candidate.startsWith("/home/") || candidate.startsWith("/root/")) return false;
    return true;
  });
}

/**
 * 用 bwrap 包住 codex：S3 实测证实 codex 的 read-only 沙箱仍能读家目录，
 * 所以进程级隔离交给 bubblewrap。
 *
 * 白名单模型（实测确认可让 codex exec 正常出话）：
 * 1. --ro-bind / / 先让整个文件系统只读可见，保证系统库与运行时不缺文件；
 * 2. --tmpfs 遮住 /home、/root 与非标准位置的家目录，藏掉全部用户文件；
 * 3. 遮挡之后逐个放行：工具链目录与 arg0 辅助二进制目标（只读）、
 *    CODEX_HOME、空白沙箱、extraRwDirs（可写）；extraRoDirs 只读。
 * 4. 网络保持共享（要调模型接口）。
 *
 * 挂载顺序敏感：--ro-bind / / 必须在 --proc / --dev / --tmpfs 之前，
 * 家目录 tmpfs 必须在放行挂载之前。
 */
export function bwrapWrap(inner: string[], spec: BwrapSpec): string[] {
  const resolved = realpathSync(spec.binaryPath);
  const argv = [
    spec.bwrapPath,
    "--unshare-all", "--share-net", "--die-with-parent",
    "--ro-bind", "/", "/",
    "--proc", "/proc",
    "--dev", "/dev",
    "--tmpfs", "/tmp",
    "--tmpfs", "/home",
    "--tmpfs", "/root",
  ];
  for (const homeMask of homeMaskDirs(spec.homeDir)) {
    argv.push("--tmpfs", homeMask);
  }

  const roDirs = new Set<string>(spec.extraRoDirs ?? []);
  const installDirs = toolchainDirs(resolved, spec.homeDir);
  for (const dir of installDirs) roDirs.add(dir);
  if (spec.codexHome) {
    for (const dir of arg0HelperDirs(spec.codexHome, installDirs)) roDirs.add(dir);
  }
  const rwDirs = new Set<string>(spec.extraRwDirs ?? []);
  for (const dir of [...roDirs].sort()) {
    argv.push("--ro-bind", dir, dir);
  }
  argv.push("--ro-bind", resolved, resolved);
  for (const dir of [...rwDirs].sort()) {
    argv.push("--bind", dir, dir);
  }
  if (spec.codexHome && existsSync(spec.codexHome)) {
    argv.push("--bind", spec.codexHome, spec.codexHome);
  }
  argv.push("--bind", spec.sandboxDir, spec.sandboxDir);
  argv.push("--chdir", spec.sandboxDir);
  argv.push(...inner);
  return argv;
}

let bwrapPathCache: string | null | undefined;

/** 在 PATH 里找可执行的 bwrap；找不到返回 null（调用方决定降级或标记有风险）。 */
function findBwrap(): string | null {
  if (bwrapPathCache !== undefined) return bwrapPathCache;
  if (process.platform !== "linux") {
    bwrapPathCache = null;
    return null;
  }
  for (const dir of (process.env.PATH || "").split(path.delimiter)) {
    if (!dir) continue;
    const candidate = path.join(dir, "bwrap");
    try {
      accessSync(candidate, constants.X_OK);
      bwrapPathCache = candidate;
      return candidate;
    } catch { /* 下一个目录 */ }
  }
  bwrapPathCache = null;
  return null;
}

export const DARWIN_SANDBOX_EXEC = "/usr/bin/sandbox-exec";

const DARWIN_SENSITIVE_HOME_SUBDIRS = [
  ".mapr",
  ".ssh",
  ".aws",
  ".gnupg",
  ".config/gcloud",
] as const;

export function escapeSbplString(value: string): string {
  if (typeof value !== "string" || /[\x00-\x1f\x7f]/.test(value) || hasUnicodeControlText(value)) {
    throw new Error("invalid path for sandbox profile");
  }
  return value.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
}

/**
 * macOS Seatbelt 沙箱规则（/usr/bin/sandbox-exec -p）：
 * - 允许 codex 所需的基础读取、进程与网络能力；
 * - 拒绝读取主目录敏感配置/密钥目录（.mapr / .ssh / .aws / .gnupg / .config/gcloud，不拦截 .codex / .claude / .gemini），
 *   随后显式放行 sandboxDir（含 realpath）与 extraRwDirs（含 realpath）读取，确保 ~/.mapr/sandbox/<seatId> 可读写而 ~/.mapr 其他密钥文件不可读；
 * - 全局拒绝 file-write*，仅放行 sandboxDir、extraRwDirs、系统临时目录与 /dev/null。
 */
export function buildDarwinSeatbeltProfile(
  sandboxDir: string,
  realSandboxDir?: string,
  extraRwDirs: readonly string[] = [],
  homeDir?: string,
  realpathFn?: (target: string) => string
): string {
  const resolveRealpath =
    realpathFn ??
    ((target: string) => {
      try {
        return realpathSync(target);
      } catch {
        return target;
      }
    });

  const addUnique = (list: string[], seen: Set<string>, dir: string | undefined) => {
    if (!dir || dir.trim().length === 0 || seen.has(dir)) return;
    seen.add(dir);
    list.push(dir);
  };

  const rawHome = homeDir !== undefined ? homeDir : os.homedir();
  const realHome = rawHome && rawHome.trim().length > 0 ? resolveRealpath(rawHome) : "";
  const homeRoots: string[] = [];
  const seenHomes = new Set<string>();
  addUnique(homeRoots, seenHomes, rawHome);
  addUnique(homeRoots, seenHomes, realHome);

  const deniedReadSubpaths: string[] = [];
  const seenDeniedRead = new Set<string>();
  for (const h of homeRoots) {
    for (const rel of DARWIN_SENSITIVE_HOME_SUBDIRS) {
      const candidate = path.join(h, rel);
      addUnique(deniedReadSubpaths, seenDeniedRead, candidate);
      addUnique(deniedReadSubpaths, seenDeniedRead, resolveRealpath(candidate));
    }
  }

  const allowedReadSubpaths: string[] = [];
  const seenAllowedRead = new Set<string>();
  const addReadSubpathWithRealpath = (dir: string | undefined) => {
    if (!dir || dir.trim().length === 0) return;
    addUnique(allowedReadSubpaths, seenAllowedRead, dir);
    addUnique(allowedReadSubpaths, seenAllowedRead, resolveRealpath(dir));
  };

  addReadSubpathWithRealpath(sandboxDir);
  addUnique(allowedReadSubpaths, seenAllowedRead, realSandboxDir);

  const expandedExtraRwDirs: string[] = [];
  for (const rawEntry of extraRwDirs) {
    if (!rawEntry) continue;
    for (const seg of rawEntry.split(":")) {
      if (seg.trim().length === 0) continue;
      expandedExtraRwDirs.push(seg);
    }
  }
  for (const extra of expandedExtraRwDirs) {
    addReadSubpathWithRealpath(extra);
  }

  const writableSubpaths: string[] = [];
  const seenWritable = new Set<string>();
  const addWritable = (dir: string | undefined) => addUnique(writableSubpaths, seenWritable, dir);

  addWritable(sandboxDir);
  if (sandboxDir && sandboxDir.trim().length > 0) {
    addWritable(resolveRealpath(sandboxDir));
  }
  addWritable(realSandboxDir);
  addWritable("/tmp");
  addWritable("/private/tmp");
  addWritable("/var/folders");
  addWritable("/private/var/folders");
  for (const extra of expandedExtraRwDirs) {
    addWritable(extra);
    addWritable(resolveRealpath(extra));
  }

  const lines: string[] = [
    "(version 1)",
    "(allow default)",
    "(allow file-read* process* network*)",
  ];

  if (deniedReadSubpaths.length > 0) {
    lines.push(
      "(deny file-read*",
      ...deniedReadSubpaths.map((dir) => `  (subpath "${escapeSbplString(dir)}")`),
      ")"
    );
  }

  if (allowedReadSubpaths.length > 0) {
    lines.push(
      "(allow file-read*",
      ...allowedReadSubpaths.map((dir) => `  (subpath "${escapeSbplString(dir)}")`),
      ")"
    );
  }

  lines.push(
    "(deny file-write*)",
    "(allow file-write*",
    '  (literal "/dev/null")',
    ...writableSubpaths.map((dir) => `  (subpath "${escapeSbplString(dir)}")`),
    ")"
  );

  return lines.join("\n");
}

interface CodexEngineDeps {
  platform?: NodeJS.Platform;
  accessImpl?: (filePath: string, mode?: number) => void;
  realpathImpl?: (filePath: string) => string;
  runCliImpl?: typeof runCli;
  findBwrapImpl?: () => string | null;
  env?: NodeJS.ProcessEnv;
  hostHomeDir?: string;
}

export function codexEngine(config: CliConfig<"codex">, deps?: CodexEngineDeps): ReplyEngine {
  const platform = deps?.platform ?? process.platform;
  const accessFn = deps?.accessImpl ?? accessSync;
  const realpathFn =
    deps?.realpathImpl ??
    ((target: string) => {
      try {
        return realpathSync(target);
      } catch {
        return target;
      }
    });
  const runCliFn = deps?.runCliImpl ?? runCli;
  const envSrc = deps?.env ?? process.env;
  const hostHomeDir = deps?.hostHomeDir ?? os.homedir();

  if (platform === "darwin") {
    try {
      accessFn(DARWIN_SANDBOX_EXEC, constants.X_OK);
    } catch {
      throw new Error(
        "codex engine requires /usr/bin/sandbox-exec on macOS for filesystem isolation"
      );
    }
    return {
      kind: "codex",
      async reply(req: ReplyRequest): Promise<string> {
        const realSandboxDir = realpathFn(config.sandboxDir);
        const outFile = path.join(config.sandboxDir, `codex-last-${randomUUID()}.txt`);
        const inner = codexArgv(config, outFile);
        const profile = buildDarwinSeatbeltProfile(
          config.sandboxDir,
          realSandboxDir,
          config.bwrapRwDirs,
          envSrc.HOME || hostHomeDir,
          realpathFn
        );
        const argv = [DARWIN_SANDBOX_EXEC, "-p", profile, ...inner];
        const base = minimalEnv(envSrc, config.binaryPath, platform);
        const result = await runCliFn({
          argv,
          stdin: req.prompt,
          cwd: config.sandboxDir,
          signal: req.signal,
          env: { ...childEnv("codex", envSrc), PATH: base.PATH },
          maxOutputBytes: MAX_REPLY_BYTES,
        });
        if (result.code !== 0) {
          await rm(outFile, { force: true });
          throw await cliFailure("codex", "cli_exited", result, envSrc);
        }
        if (result.truncated) {
          await rm(outFile, { force: true });
          throw await cliFailure("codex", "cli_output_missing", result, envSrc);
        }
        let text: string;
        try {
          text = await readUtf8FileBounded(outFile, MAX_REPLY_BYTES);
        } catch {
          throw await cliFailure("codex", "cli_output_missing", result, envSrc);
        } finally {
          await rm(outFile, { force: true });
        }
        return text.trimEnd();
      },
    };
  }

  const bwrap = (deps?.findBwrapImpl ?? findBwrap)();
  if (!bwrap) {
    // S3 实测：codex 的 read-only 沙箱读得到家目录，不加系统级隔离就是泄密。
    // 没有 bubblewrap 时拒绝启动这个引擎，绝不裸跑。
    throw new Error(
      "codex engine requires bubblewrap (bwrap) for filesystem isolation; install bubblewrap or choose another agent"
    );
  }
  return {
    kind: "codex",
    async reply(req: ReplyRequest): Promise<string> {
      const outFile = path.join(config.sandboxDir, `codex-last-${randomUUID()}.txt`);
      const inner = codexArgv(config, outFile);
      const effectiveHomeDir = envSrc.HOME || hostHomeDir;
      const argv = bwrapWrap(inner, {
        bwrapPath: bwrap,
        binaryPath: config.binaryPath,
        sandboxDir: config.sandboxDir,
        codexHome: envSrc.CODEX_HOME || path.join(effectiveHomeDir, ".codex"),
        homeDir: effectiveHomeDir,
        extraRoDirs: config.bwrapRoDirs,
        extraRwDirs: config.bwrapRwDirs,
      });
      const base = minimalEnv(envSrc, config.binaryPath, platform);
      const result = await runCliFn({
        argv,
        stdin: req.prompt,
        cwd: config.sandboxDir,
        signal: req.signal,
        env: { ...childEnv("codex", envSrc), PATH: base.PATH },
        maxOutputBytes: MAX_REPLY_BYTES,
      });
      if (result.code !== 0) {
        await rm(outFile, { force: true });
        throw await cliFailure("codex", "cli_exited", result, envSrc);
      }
      if (result.truncated) {
        await rm(outFile, { force: true });
        throw await cliFailure("codex", "cli_output_missing", result, envSrc);
      }
      let text: string;
      try {
        text = await readUtf8FileBounded(outFile, MAX_REPLY_BYTES);
      } catch {
        throw await cliFailure("codex", "cli_output_missing", result, envSrc);
      } finally {
        await rm(outFile, { force: true });
      }
      return text.trimEnd();
    },
  };
}

interface GeminiCliEngineDeps {
  runCliImpl?: typeof runCli;
  env?: NodeJS.ProcessEnv;
}

export function geminiCliEngine(
  config: CliConfig<"gemini-cli">,
  deps?: GeminiCliEngineDeps
): ReplyEngine {
  const runCliFn = deps?.runCliImpl ?? runCli;
  const envSrc = deps?.env ?? process.env;
  return {
    kind: "gemini-cli",
    async reply(req: ReplyRequest): Promise<string> {
      const cwd = config.sandboxDir?.trim() ? config.sandboxDir : os.tmpdir();
      if (config.sandboxDir?.trim()) await mkdir(config.sandboxDir, { recursive: true, mode: 0o700 });
      const base = minimalEnv(envSrc, config.binaryPath);
      const result = await runCliFn({
        argv: geminiArgv(config, req.prompt),
        stdin: "",
        cwd,
        signal: req.signal,
        env: { ...childEnv("gemini-cli", envSrc), PATH: base.PATH },
        maxOutputBytes: MAX_REPLY_BYTES,
      });
      if (result.code !== 0) {
        throw await cliFailure("gemini-cli", "cli_exited", result, envSrc);
      }
      if (result.truncated) {
        throw await cliFailure("gemini-cli", "cli_output_missing", result, envSrc);
      }
      return result.stdout.trimEnd();
    },
  };
}

// ── 通用一次性问答 CLI Agent（kind: "cli-agent"，规格见 cliAgentSpecs.ts） ──

export function cliAgentArgv(spec: { argvPrefix: readonly string[]; promptVia: "argv" | "stdin"; modelFlag?: string }, binaryPath: string, prompt: string, model?: string): string[] {
  const argv = [binaryPath, ...spec.argvPrefix];
  if (model && spec.modelFlag) {
    validateModelArg(model);
    argv.push(spec.modelFlag, model);
  }
  if (spec.promptVia === "argv") argv.push(prompt);
  return argv;
}

function cliAgentEnv(spec: { providerEnvKeys?: readonly string[]; envKeys?: readonly string[] }, parent: NodeJS.ProcessEnv): NodeJS.ProcessEnv {
  const out: NodeJS.ProcessEnv = {};
  for (const key of ["LANG", "TERM", ...(spec.providerEnvKeys ?? []), ...(spec.envKeys ?? [])]) {
    const value = parent[key];
    if (value !== undefined) out[key] = value;
  }
  return out;
}

export function cliAgentEngine(
  config: Extract<EngineConfig, { kind: "cli-agent" }>,
  deps?: { runCliImpl?: typeof runCli; env?: NodeJS.ProcessEnv }
): ReplyEngine {
  const spec = cliAgentSpec(config.agentKey);
  if (!spec) throw new Error("unknown cli-agent spec");
  const runCliFn = deps?.runCliImpl ?? runCli;
  const envSrc = deps?.env ?? process.env;
  return {
    kind: "cli-agent",
    async reply(req: ReplyRequest): Promise<string> {
      const cwd = config.sandboxDir?.trim() ? config.sandboxDir : os.tmpdir();
      if (config.sandboxDir?.trim()) await mkdir(config.sandboxDir, { recursive: true, mode: 0o700 });
      const base = minimalEnv(envSrc, config.binaryPath);
      const result = await runCliFn({
        argv: cliAgentArgv(spec, config.binaryPath, req.prompt, config.model),
        stdin: spec.promptVia === "stdin" ? req.prompt : "",
        cwd,
        signal: req.signal,
        env: { ...cliAgentEnv(spec, envSrc), ...(envSrc.HOME ? { HOME: envSrc.HOME } : {}), PATH: base.PATH },
        maxOutputBytes: MAX_REPLY_BYTES,
      });
      if (result.code !== 0) {
        throw await cliFailure(spec.key, "cli_exited", result, envSrc);
      }
      const text = result.stdout.trimEnd();
      if (result.truncated) throw await cliFailure(spec.key, "cli_output_missing", result, envSrc);
      if (!text) throw await cliFailure(spec.key, "cli_empty_reply", result, envSrc);
      return text;
    },
  };
}
