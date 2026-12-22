import { spawn, type ChildProcess } from "node:child_process";
import { randomUUID } from "node:crypto";
import { constants } from "node:fs";
import { chmod, lstat, mkdir, open, readdir, rename, rm } from "node:fs/promises";
import path from "node:path";
import type { EngineConfig } from "../engines/types.ts";
import { memberAccess, type MemberAccess } from "../capabilities.ts";
import { DEFAULT_GUARD_LIMIT, loadLoopState, loopGuardStatus, type LoopGuardStatus } from "../localLoop.ts";
import {
  fallbackWorkstreamEventForState,
  parseSeatWorkStateIpc,
  parseSeatWorkstreamEventIpc,
  type SeatWorkState,
} from "../workState.ts";
import type { WorkstreamEventInput } from "../workstreamHeartbeat.ts";
import type { HelperConfig, LocalAgent, SeatRecord, SeatStatus, SeatView } from "./types.ts";
import type { WorkStateReporter } from "./workStateReporter.ts";
import type { WorkstreamHeartbeatReporter } from "./workstreamHeartbeatReporter.ts";
import { appendDiagnosticEvent } from "../diagnostics.ts";
import { redactSensitiveText } from "../diagnostics.ts";
import { structuredErrorInfo, StructuredOperationError, type StructuredErrorCode, type StructuredErrorInfo } from "../structuredError.ts";
import { readStateFileNoFollow, writeJsonSecure } from "../secureFile.ts";
import { HIDDEN_IDENTIFIER_RE, strictIsoTimestampMs } from "../textBoundary.ts";

export const SEAT_PORT_BASE = 8791;
const SEAT_RECORD_MAX_BYTES = 1024 * 1024;

const XMTP_PRIVATE_KEY_RE = /^0x[0-9a-fA-F]{64}$/;
const XMTP_ADDRESS_RE = /^0x[0-9a-fA-F]{40}$/;

function boundedPlainText(value: unknown, maxLength: number): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= maxLength && !/[\u0000-\u001f\u007f]/.test(value);
}

function validIsoDate(value: unknown): value is string {
  return typeof value === "string" && value.length <= 64 && strictIsoTimestampMs(value) !== null;
}

function hasMagicSeatRecordKey(value: object): boolean {
  return ["__proto__", "constructor", "prototype"].some((key) => Object.prototype.hasOwnProperty.call(value, key));
}

function isSeatRecordShape(value: unknown): value is SeatRecord {
  if (!value || typeof value !== "object" || Array.isArray(value) || hasMagicSeatRecordKey(value)) return false;
  const record = value as Partial<SeatRecord>;
  if (!SEAT_ID_RE.test(record.seatId || "")) return false;
  if (!boundedPlainText(record.agentKey, 128) || !boundedPlainText(record.roomId, 128)) return false;
  if (!boundedPlainText(record.roomName, 262_208) || !boundedPlainText(record.agentUsername, 256)) return false;
  if (isMagicSeatIdentifier(record.seatId) || isMagicSeatIdentifier(record.agentKey) || isMagicSeatIdentifier(record.roomId)) return false;
  if (!XMTP_PRIVATE_KEY_RE.test(record.xmtpWalletKey || "") || !XMTP_PRIVATE_KEY_RE.test(record.xmtpDbEncryptionKey || "")) return false;
  if (!XMTP_ADDRESS_RE.test(record.xmtpAddress || "")) return false;
  if (record.xmtpGroupId !== null && !boundedPlainText(record.xmtpGroupId, 512)) return false;
  if (!Array.isArray(record.allowedSenders) || record.allowedSenders.length > 1024) return false;
  if (!record.allowedSenders.every((sender) => typeof sender === "string" && XMTP_ADDRESS_RE.test(sender))) return false;
  if (record.ownerXmtpAddress !== undefined && !XMTP_ADDRESS_RE.test(record.ownerXmtpAddress)) return false;
  if (record.responseMode !== undefined && record.responseMode !== "active" && record.responseMode !== "watch") return false;
  if (!boundedPlainText(record.agentToken, 2048)) return false;
  if (!Number.isInteger(record.consolePort) || (record.consolePort as number) < 1 || (record.consolePort as number) > 65_535) return false;
  if (!validIsoDate(record.createdAt)) return false;
  if (record.pausedAt !== undefined && record.pausedAt !== null && !validIsoDate(record.pausedAt)) return false;
  if (record.agentKey === "." || record.agentKey === ".." || record.agentKey.includes("/") || record.agentKey.includes("\\")) return false;
  if (record.roomId === "." || record.roomId === ".." || record.roomId.includes("/") || record.roomId.includes("\\")) return false;
  if (HIDDEN_IDENTIFIER_RE.test(record.agentKey) || HIDDEN_IDENTIFIER_RE.test(record.roomId) ||
      (record.xmtpGroupId !== null && HIDDEN_IDENTIFIER_RE.test(record.xmtpGroupId))) return false;
  if (record.pausedSource !== undefined && record.pausedSource !== null && record.pausedSource !== "hub" && record.pausedSource !== "local") return false;
  return true;
}

function parseSeatRecord(text: string, expectedSeatId: string): SeatRecord {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error("seat_record_invalid");
  }
  if (!isSeatRecordShape(parsed) || parsed.seatId !== expectedSeatId) throw new Error("seat_record_invalid");
  const clean: SeatRecord = {
    seatId: parsed.seatId,
    agentKey: parsed.agentKey,
    roomId: parsed.roomId,
    roomName: parsed.roomName,
    agentUsername: parsed.agentUsername,
    xmtpWalletKey: parsed.xmtpWalletKey,
    xmtpDbEncryptionKey: parsed.xmtpDbEncryptionKey,
    xmtpAddress: parsed.xmtpAddress,
    xmtpGroupId: parsed.xmtpGroupId,
    allowedSenders: [...parsed.allowedSenders],
    agentToken: parsed.agentToken,
    consolePort: parsed.consolePort,
    createdAt: parsed.createdAt,
  };
  if (parsed.ownerXmtpAddress !== undefined) clean.ownerXmtpAddress = parsed.ownerXmtpAddress;
  if (parsed.responseMode !== undefined) clean.responseMode = parsed.responseMode;
  if (parsed.pausedAt !== undefined) clean.pausedAt = parsed.pausedAt;
  if (parsed.pausedSource !== undefined) clean.pausedSource = parsed.pausedSource;
  return clean;
}

export function nextFreeConsolePort(usedPorts: Iterable<number>): number {
  const used = new Set(usedPorts);
  let port = SEAT_PORT_BASE;
  while (used.has(port)) {
    if (port === 65_535) throw new Error("seat_console_port_exhausted");
    port += 1;
  }
  return port;
}

/** seatId 来自 Hub（uuid），这里再拦一次，保证它永远不可能拼出越界路径。 */
export const SEAT_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;

/** S5：同组/其他人有任何权限位都拒绝，包括读与执行。 */
function assertSecureMode(mode: number, what: string): void {
  if (mode & 0o077) {
    throw new Error(`refusing to read ${what}: permissions too open`);
  }
}

/** 读写 ~/.mapr/seats/<seatId>/seat.json。写入用 0600，目录用 0700；权限不对时拒绝读取。 */
export interface SeatStore {
  list(): Promise<SeatRecord[]>;
  get(seatId: string): Promise<SeatRecord | null>;
  save(seat: SeatRecord): Promise<void>;
  /** 删除私钥文件与数据目录。只在主人确认移除席位、或 Hub 明确吊销后调用。 */
  remove(seatId: string): Promise<void>;
  /** 从 SEAT_PORT_BASE 起找第一个未被已有席位占用的端口。 */
  nextFreePort(): Promise<number>;
}

export function createSeatStore(rootDir: string): SeatStore {
  const seatsDir = path.join(rootDir, "seats");
  const dirOf = (seatId: string) => path.join(seatsDir, seatId);
  const fileOf = (seatId: string) => path.join(dirOf(seatId), "seat.json");
  const writeChains = new Map<string, Promise<void>>();

  // mkdir 对已存在的目录不改权限，权限位必须显式 chmod 一次。
  const ensureDir = async (dir: string): Promise<void> => {
    await mkdir(dir, { recursive: true, mode: 0o700 });
    const st = await lstat(dir);
    if (st.isSymbolicLink() || !st.isDirectory()) throw new Error(`refusing to write seat directory ${dir}: symlink or non-directory`);
    await chmod(dir, 0o700);
  };

  const readRecord = async (seatId: string): Promise<SeatRecord | null> => {
    if (!SEAT_ID_RE.test(seatId)) return null;
    const file = fileOf(seatId);
    let st;
    try {
      st = await lstat(file);
    } catch {
      return null;
    }
    if (st.isSymbolicLink()) throw new Error(`refusing to read seat record ${seatId}: symlink`);
    if (!st.isFile()) return null;
    const dirSt = await lstat(dirOf(seatId));
    if (dirSt.isSymbolicLink() || !dirSt.isDirectory()) {
      throw new Error(`refusing to read seat directory ${seatId}: symlink or non-directory`);
    }
    assertSecureMode(dirSt.mode & 0o777, `seat directory ${seatId}`);
    assertSecureMode(st.mode & 0o777, `seat record ${seatId}`);
    const text = await readStateFileNoFollow(file, "seat record", SEAT_RECORD_MAX_BYTES, { requirePrivate: true });
    if (text === null) return null;
    const dirStAfter = await lstat(dirOf(seatId));
    if (dirStAfter.dev !== dirSt.dev || dirStAfter.ino !== dirSt.ino) throw new Error(`refusing to read seat directory ${seatId}: directory changed`);
    return parseSeatRecord(text, seatId);
  };

  const listRecords = async (): Promise<SeatRecord[]> => {
    let entries;
    try {
      entries = await readdir(seatsDir, { withFileTypes: true });
    } catch {
      return [];
    }
    const out: SeatRecord[] = [];
    for (const entry of entries) {
      if (!entry.isDirectory() || !SEAT_ID_RE.test(entry.name)) continue;
      const rec = await readRecord(entry.name);
      if (rec) out.push(rec);
    }
    // 稳定排序：端口分配与页面展示都依赖一个可预期的顺序。
    out.sort((a, b) => a.createdAt.localeCompare(b.createdAt) || a.seatId.localeCompare(b.seatId));
    return out;
  };

  const enqueueMutation = async <T>(file: string, operation: () => Promise<T>): Promise<T> => {
    const previous = writeChains.get(file) ?? Promise.resolve();
    const run = previous.then(operation);
    const tail = run.then(() => undefined, () => undefined);
    writeChains.set(file, tail);
    try {
      return await run;
    } finally {
      if (writeChains.get(file) === tail) writeChains.delete(file);
    }
  };

  return {
    list: listRecords,
    get: readRecord,
    async save(seat) {
      if (!SEAT_ID_RE.test(seat.seatId)) throw new Error(`invalid seat id ${seat.seatId}`);
      if (!isSeatRecordShape(seat)) throw new Error("seat_record_invalid");
      const file = fileOf(seat.seatId);
      await enqueueMutation(file, async () => {
        await ensureDir(seatsDir);
        await ensureDir(dirOf(seat.seatId));
        // 先写临时文件再 rename：进程中途被杀不会留下半份 seat.json。
        await writeJsonSecure(file, seat);
      });
    },
    async remove(seatId) {
      if (!SEAT_ID_RE.test(seatId)) return;
      await enqueueMutation(fileOf(seatId), () => rm(dirOf(seatId), { recursive: true, force: true }));
    },
    async nextFreePort() {
      return nextFreeConsolePort((await listRecords()).map((s) => s.consolePort));
    },
  };
}

/**
 * 生成成员进程（src/index.ts）的完整设置项。这是席位与现有成员进程之间唯一的接口：
 *   XMTP_SELF_NAME, XMTP_ENV, XMTP_WALLET_KEY, XMTP_DB_ENCRYPTION_KEY, XMTP_DB_DIRECTORY,
 *   XMTP_ALLOWED_SENDERS, XMTP_ALLOW_GROUP_MEMBERS=1, XMTP_GROUP_ID, XMTP_LOOP_STATE_PATH,
 *   HUB_BASE_URL, HUB_ROOM_ID, HUB_TOKEN(=agentToken，不是主人的登录令牌),
 *   OWNER_NOTES_PORT(=consolePort),
 *   MEMBER_AGENT_KIND 及该种类需要的 MEMBER_AGENT_* 项（见 engines/index.ts）。
 * 不继承父进程的设置项，只给 PATH、HOME、LANG（S2 白名单：helper 令牌、配对码之类
 * 绝不下发；HOME 指回真实家目录是因为命令行 Agent 的登录凭证存在那里）。
 */
export function seatEnv(
  seat: SeatRecord,
  agent: LocalAgent,
  engine: EngineConfig,
  helper: Pick<HelperConfig, "hubOrigin">,
  paths: { dbDir: string; statePath: string },
  xmtpEnv: string,
  access?: MemberAccess,
): NodeJS.ProcessEnv {
  const env: Record<string, string> = {};
  for (const key of ["PATH", "HOME", "LANG"] as const) {
    const value = process.env[key];
    if (value !== undefined && !/[\0\r\n]/.test(value)) env[key] = value;
  }
  env.XMTP_SELF_NAME = agent.displayName;
  env.XMTP_ENV = xmtpEnv;
  env.XMTP_WALLET_KEY = seat.xmtpWalletKey;
  env.XMTP_DB_ENCRYPTION_KEY = seat.xmtpDbEncryptionKey;
  env.XMTP_DB_DIRECTORY = paths.dbDir;
  env.XMTP_LOOP_STATE_PATH = paths.statePath;
  env.MAPR_DIAGNOSTIC_LOG = path.join(path.dirname(paths.statePath), "diagnostics.jsonl");
  env.XMTP_ALLOWED_SENDERS = seat.allowedSenders.join(",");
  // 决定 D3：同一加密群里的成员都算允许的发送者；群外私信仍按白名单。
  env.XMTP_ALLOW_GROUP_MEMBERS = "1";
  // 本机助手管理的席位默认严格按 @席位名 或 @all / @全体 唤醒，避免偶数轮无故抢答。
  env.XMTP_MENTION_ONLY = "1";
  if (seat.xmtpGroupId) env.XMTP_GROUP_ID = seat.xmtpGroupId;
  env.HUB_BASE_URL = helper.hubOrigin;
  env.HUB_ROOM_ID = seat.roomId;
  env.HUB_TOKEN = seat.agentToken;
  env.MAPR_HELPER_SEAT_ID = seat.seatId;
  env.MAPR_ROOM_NAME = seat.roomName;
  if (seat.ownerXmtpAddress) env.MAPR_OWNER_XMTP_ADDRESS = seat.ownerXmtpAddress;
  const mode = seat.responseMode ?? access?.mode;
  if (mode) {
    // 席位级 watch 是主人显式选择的产品模式；旁听能力随之授予，不要求主人再理解 caps。
    const caps = new Set(access?.caps ?? []);
    if (mode === "watch") caps.add("watch");
    const selected = memberAccess([...caps].join(","), mode);
    env.MAPR_CAPS = [...selected.caps].join(",");
    env.MAPR_RESPONSE_MODE = selected.mode;
  }
  env.OWNER_NOTES_PORT = String(seat.consolePort);
  env.MEMBER_AGENT_KIND = engine.kind;
  env.MEMBER_AGENT_TIMEOUT_MS = String(engine.timeoutMs);
  switch (engine.kind) {
    case "claude-code":
    case "codex":
    case "gemini-cli":
      env.MEMBER_AGENT_BIN = engine.binaryPath;
      env.MEMBER_AGENT_SANDBOX_DIR = engine.sandboxDir;
      if (engine.model) env.MEMBER_AGENT_MODEL = engine.model;
      // bwrap 挂载清单是可选透传项，原样写回让 engineConfigFromEnv 重新解析。
      if (engine.bwrapRoDirs?.length) env.MEMBER_AGENT_BWRAP_RO = engine.bwrapRoDirs.join(path.delimiter);
      if (engine.bwrapRwDirs?.length) env.MEMBER_AGENT_BWRAP_RW = engine.bwrapRwDirs.join(path.delimiter);
      break;
    case "cli-agent":
      env.MEMBER_AGENT_BIN = engine.binaryPath;
      env.MEMBER_AGENT_SANDBOX_DIR = engine.sandboxDir;
      env.MEMBER_AGENT_KEY = engine.agentKey;
      if (engine.model) env.MEMBER_AGENT_MODEL = engine.model;
      break;
    case "openai-compatible":
      env.MEMBER_AGENT_BASE_URL = engine.baseUrl;
      env.MEMBER_AGENT_API_KEY = engine.apiKey;
      env.MEMBER_AGENT_MODEL = engine.model;
      break;
    case "webhook":
      env.MEMBER_AGENT_WEBHOOK_URL = engine.url;
      env.MEMBER_AGENT_WEBHOOK_SECRET = engine.secret;
      break;
    case "http-model":
      env.MEMBER_MODEL_URL = engine.url;
      env.MEMBER_MODEL_API_KEY = engine.apiKey;
      break;
  }
  return env;
}

/**
 * 席位进程管理。每个席位一个子进程：node --experimental-strip-types src/index.ts。
 * - start：已在运行则直接返回（重复运行也不会出问题）。
 * - 子进程异常退出：状态记为 crashed，按 2s/4s/8s… 最长 60s 退避重启；连续 5 次失败后停止重启。
 *   进程稳定跑满 60 秒后的退出不累计「连续失败」（否则偶发抖动几天也会耗尽重启次数）。
 * - stop：SIGTERM，5 秒后 SIGKILL；状态记为 stopped，并如实保留最后的错误。
 * - 本机助手退出时停止所有子进程。
 */
export interface SeatSupervisor {
  start(seatId: string): Promise<void>;
  stop(seatId: string): Promise<void>;
  stopAll(): Promise<void>;
  views(): Promise<SeatView[]>;
  forget?(seatId: string): Promise<void>;
}

export interface SupervisorDeps {
  store: SeatStore;
  helper: () => HelperConfig;
  agents: () => Promise<LocalAgent[]>;
  /** 从 LocalAgent 推出引擎配置；手动云端 Agent 会在这里读取 ~/.mapr/agents/<key>.secret。 */
  engineFor: (agent: LocalAgent, seat: SeatRecord) => Promise<EngineConfig>;
  memberEntry: string;
  rootDir: string;
  /** 传给席位子进程的 XMTP_ENV（dev / production 等）。 */
  xmtpEnv: string;
  access?: MemberAccess;
  /** 测试注入点：自定义退避间隔（毫秒）。默认 2s/4s/8s… 封顶 60s。 */
  restartDelayMs?: (consecutiveFailures: number) => number;
  /** 测试注入点：spawn 后多久视作稳定运行。生产默认 5 秒。 */
  markRunningMs?: number;
  /** helper 父进程侧的零明文状态上报器；缺省时席位进程行为完全不变。 */
  workStateReporter?: WorkStateReporter;
  workstreamHeartbeatReporter?: WorkstreamHeartbeatReporter;
}

/** 异常退出后存活满这个时长，重启计数清零。 */
const STABLE_RUN_MS = 60_000;
/** 连续异常退出达到此次数后放弃重启。 */
const MAX_FAILURES = 5;
/** spawn 成功后存活满这个时长才把状态从 starting 改成 running。 */
const MARK_RUNNING_MS = 5_000;
/** SIGTERM 之后等这么久仍不死就补 SIGKILL。 */
const SIGKILL_GRACE_MS = 5_000;
/** stderr 滚动尾部只用于本地崩溃分类，保留有界长度；它不进入浏览器可见状态。 */
const STDERR_TAIL = 400;
/** 透传子进程日志时保留的滚动缓冲，供 lastError 使用。 */
const PIPE_TAIL_BYTES = 4096;

const EMPTY_GUARD: LoopGuardStatus = {
  loopGuardPaused: false,
  consecutiveAgentTurns: 0,
  guardLimit: DEFAULT_GUARD_LIMIT,
};

/** 与 @xmtp/node-sdk 6.0.0 的有效网络名保持一致；无效值在 SDK 里会回落到 dev。 */
const KNOWN_XMTP_ENVS = new Set(["local", "dev", "production", "testnet-staging", "testnet-dev", "testnet", "mainnet"]);
const XMTP_DB_FILE_RE = /^xmtp-.+\.db3(?:-.+)?$/;

/** 成员进程实际会使用的网络名。路径名只能来自这个白名单，绝不用原始环境变量拼路径。 */
export function effectiveXmtpEnv(value: string): string {
  const normalized = value.trim().toLowerCase();
  return KNOWN_XMTP_ENVS.has(normalized) ? normalized : "dev";
}

async function legacyXmtpDbFiles(dir: string): Promise<string[]> {
  try {
    return (await readdir(dir, { withFileTypes: true }))
      .filter((entry) => entry.isFile() && XMTP_DB_FILE_RE.test(entry.name))
      .map((entry) => entry.name)
      .sort();
  } catch {
    return [];
  }
}

async function assertPrivateXmtpDirectory(dir: string): Promise<void> {
  const info = await lstat(dir);
  if (!info.isDirectory() || info.isSymbolicLink()) throw new Error("insecure_xmtp_db_directory");
  await chmod(dir, 0o700);
}

async function copyFileNoFollow(source: string, target: string): Promise<void> {
  const sourceHandle = await open(source, constants.O_RDONLY | constants.O_NOFOLLOW);
  try {
    const sourceInfo = await sourceHandle.stat();
    if (!sourceInfo.isFile()) throw new Error("insecure_xmtp_db_file");
    const targetHandle = await open(target, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL, 0o600);
    try {
      const buffer = Buffer.alloc(1024 * 1024);
      let offset = 0;
      for (;;) {
        const { bytesRead } = await sourceHandle.read(buffer, 0, buffer.length, offset);
        if (bytesRead === 0) break;
        let written = 0;
        while (written < bytesRead) {
          written += (await targetHandle.write(buffer, written, bytesRead - written, offset + written)).bytesWritten;
        }
        offset += bytesRead;
      }
      await targetHandle.chmod(0o600);
      await targetHandle.sync();
    } finally {
      await targetHandle.close();
    }
  } finally {
    await sourceHandle.close();
  }
}

const COPY_STAGING_ACTIVE_MS = 60_000;

function processAlive(pid: number): boolean {
  if (!Number.isSafeInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return Boolean(error && typeof error === "object" && "code" in error && error.code === "EPERM");
  }
}

function processGroupAlive(pid: number): boolean {
  if (process.platform === "win32" || !Number.isSafeInteger(pid) || pid <= 0) return false;
  try {
    process.kill(-pid, 0);
    return true;
  } catch (error) {
    return Boolean(error && typeof error === "object" && "code" in error && error.code === "EPERM");
  }
}

function terminateMemberProcessTree(child: ChildProcess, signal: NodeJS.Signals): void {
  if (process.platform !== "win32" && typeof child.pid === "number") {
    try {
      process.kill(-child.pid, signal);
    } catch {
    }
  }
  try {
    child.kill(signal);
  } catch {
  }
}

function destroyMemberPipeEnds(child: ChildProcess): void {
  child.stdout?.destroy();
  child.stderr?.destroy();
  if (child.connected) {
    try {
      child.disconnect();
    } catch {
    }
  }
}

function discardMemberProcessTree(child: ChildProcess): void {
  terminateMemberProcessTree(child, "SIGTERM");
  destroyMemberPipeEnds(child);
  const hardKill = setTimeout(() => terminateMemberProcessTree(child, "SIGKILL"), SIGKILL_GRACE_MS);
  const finish = () => {
    clearTimeout(hardKill);
    destroyMemberPipeEnds(child);
  };
  child.once("exit", finish);
  child.once("error", finish);
}

async function reapMemberGroup(child: ChildProcess, deadline: number): Promise<void> {
  if (process.platform === "win32" || typeof child.pid !== "number") return;
  while (processGroupAlive(child.pid) && Date.now() < deadline) {
    await new Promise<void>((resolve) => setTimeout(resolve, Math.min(20, deadline - Date.now())));
  }
  if (processGroupAlive(child.pid)) terminateMemberProcessTree(child, "SIGKILL");
}

async function cleanupLegacyCopyArtifacts(baseDir: string, now = Date.now()): Promise<void> {
  const entries = await readdir(baseDir, { withFileTypes: true }).catch(() => []);
  await Promise.all(entries.map(async (entry) => {
    const match = /^\.copy-(\d+)-(?:[0-9a-f-]{36}|\d+)$/.exec(entry.name);
    if (!match) return;
    const full = path.join(baseDir, entry.name);
    const info = await lstat(full).catch(() => null);
    if (!info) return;
    if (info.isSymbolicLink()) {
      await rm(full, { force: true }).catch(() => {});
      return;
    }
    if (!info.isDirectory()) return;
    const active = processAlive(Number(match[1])) && now - info.mtimeMs <= COPY_STAGING_ACTIVE_MS;
    if (!active) await rm(full, { recursive: true, force: true }).catch(() => {});
  }));
}

/**
 * Copy a legacy root-level database into an environment directory without
 * deleting the original. Copies are staged first and renamed into place, so a
 * crash can only leave either a complete copied file or no copied file; the
 * next run reconciles missing names from the still-present legacy originals.
 */
async function copyLegacyXmtpDb(baseDir: string, targetDir: string): Promise<void> {
  await cleanupLegacyCopyArtifacts(baseDir);
  const legacyFiles = await legacyXmtpDbFiles(baseDir);
  if (!legacyFiles.length) return;
  let existing = new Set<string>();
  try {
    existing = new Set((await readdir(targetDir, { withFileTypes: true }))
      .filter((entry) => entry.isFile())
      .map((entry) => entry.name));
  } catch {
    // targetDir is created by the caller before copyLegacyXmtpDb runs.
  }
  const missing = legacyFiles.filter((name) => !existing.has(name));
  if (!missing.length) return;
  const staging = path.join(baseDir, `.copy-${process.pid}-${randomUUID()}`);
  await mkdir(staging, { recursive: true, mode: 0o700 });
  try {
    for (const name of missing) {
      await copyFileNoFollow(path.join(baseDir, name), path.join(staging, name));
    }
    for (const name of missing) {
      await rename(path.join(staging, name), path.join(targetDir, name));
    }
  } finally {
    await rm(staging, { recursive: true, force: true });
  }
}

/**
 * 返回本席位的加密客户端数据目录，并保证不同网络互不混用。
 *
 * 旧版本把生产网络数据库直接放在 `<seat>/xmtp/` 根目录。为了不丢老席位，
 * 只有生产网络发现这种旧文件时继续沿用根目录；新建席位一律进入
 * `<seat>/xmtp/<网络名>/`。非生产网络会把根目录旧文件完整复制一份后先试；
 * 若网络不匹配，成员进程仍会明确失败并进入下面的中文修复路径。原件保留在
 * 原处，不会被删除或覆盖。
 */
export async function xmtpDbDirectory(baseDir: string, xmtpEnv: string): Promise<string> {
  const effective = effectiveXmtpEnv(xmtpEnv);
  await mkdir(baseDir, { recursive: true, mode: 0o700 });
  await assertPrivateXmtpDirectory(baseDir);
  if (effective === "production" && (await legacyXmtpDbFiles(baseDir)).length) {
    return baseDir;
  }
  const dir = path.join(baseDir, effective);
  await mkdir(dir, { recursive: true, mode: 0o700 });
  await assertPrivateXmtpDirectory(dir);
  await copyLegacyXmtpDb(baseDir, dir);
  return dir;
}

const MISSING_IDENTITY_UPDATE_RE = /missing identity update/i;

/** 读取席位成员进程落盘的护栏计数。文件不存在、半写或损坏都不影响席位列表可用性。 */
export async function readSeatLoopGuard(rootDir: string, seatId: string): Promise<LoopGuardStatus> {
  if (!SEAT_ID_RE.test(seatId)) return EMPTY_GUARD;
  const statePath = path.join(rootDir, "seats", seatId, "state", "loop.json");
  try {
    return loopGuardStatus(await loadLoopState(statePath));
  } catch {
    return EMPTY_GUARD;
  }
}

interface ProcState {
  child: ChildProcess | null;
  status: SeatStatus;
  lastError: StructuredErrorInfo | null;
  failures: number;
  /** 主动停止中：退出属于预期，不触发重启。 */
  stopping: boolean;
  restartTimer: NodeJS.Timeout | null;
  upTimer: NodeJS.Timeout | null;
  startedAt: number;
  /** stop/start 的世代号；异步 spawn 准备完成后若世代已变，绝不再落子进程。 */
  generation: number;
  /** 上一次非主动崩溃尚未被一个稳定运行的新进程收口。 */
  recoveringFromCrash: boolean;
  /** 本次启动后是否已收到成员进程自报的有效四态。 */
  workStateSinceStart: boolean;
}

function messageOf(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

export function createSeatSupervisor(deps: SupervisorDeps): SeatSupervisor {
  const states = new Map<string, ProcState>();
  const rawDelayFor =
    deps.restartDelayMs ?? ((failures: number) => Math.min(2000 * 2 ** (failures - 1), 60_000));
  const delayFor = (failures: number) => clampRestartDelay(rawDelayFor(failures));

  const ensureState = (seatId: string): ProcState => {
    let state = states.get(seatId);
    if (!state) {
      state = {
        child: null,
        status: "stopped",
        lastError: null,
        failures: 0,
        stopping: false,
        restartTimer: null,
        upTimer: null,
        startedAt: 0,
        generation: 0,
        recoveringFromCrash: false,
        workStateSinceStart: false,
      };
      states.set(seatId, state);
    }
    return state;
  };

  const fail = (state: ProcState, errorCode: StructuredErrorCode): Error => {
    const info = structuredErrorInfo(errorCode);
    state.status = "crashed";
    state.lastError = info;
    return new StructuredOperationError(info);
  };

  const reportWorkState = (seat: SeatRecord, state: SeatWorkState, event?: WorkstreamEventInput): void => {
    try {
      void deps.workStateReporter
        ?.report({ roomId: seat.roomId, seatId: seat.seatId }, state)
        .catch(() => {});
    } catch {
      // 状态上报绝不允许影响席位进程管理。
    }
    try {
      void deps.workstreamHeartbeatReporter
        ?.report(
          { roomId: seat.roomId, seatId: seat.seatId },
          event ?? { kind: fallbackWorkstreamEventForState(state) }
        )
        .catch(() => {});
    } catch {
      // 工作流心跳绝不允许影响席位进程管理。
    }
  };

  const reportSeatIdWorkState = (seatId: string, state: SeatWorkState): void => {
    void deps.store.get(seatId)
      .then((seat) => {
        if (seat) reportWorkState(seat, state);
      })
      .catch(() => {});
  };

  const seatPaths = (seatId: string) => {
    const seatDir = path.join(deps.rootDir, "seats", seatId);
    return {
      seatDir,
      dbDir: path.join(seatDir, "xmtp"),
      statePath: path.join(seatDir, "state", "loop.json"),
      sandboxDir: path.join(deps.rootDir, "sandbox", seatId),
    };
  };

  const clearTimers = (state: ProcState): void => {
    if (state.restartTimer) {
      clearTimeout(state.restartTimer);
      state.restartTimer = null;
    }
    if (state.upTimer) {
      clearTimeout(state.upTimer);
      state.upTimer = null;
    }
  };

  const onExit = (seat: SeatRecord, child: ChildProcess, why: string, errTail: string): void => {
    const seatId = seat.seatId;
    const state = states.get(seatId);
    // 旧进程迟到的退出事件不得覆盖新进程的状态（stop 后立即 start 的场景）。
    if (!state || state.child !== child) return;
    state.child = null;
    clearTimers(state);
    if (state.stopping) {
      state.status = "stopped";
      reportWorkState(seat, "idle");
      return;
    }
    if (why === "exit code 0") {
      state.status = "stopped";
      state.lastError = null;
      state.recoveringFromCrash = false;
      reportWorkState(seat, "idle");
      return;
    }
    reportWorkState(seat, "blocked");
    state.recoveringFromCrash = true;
    const uptime = Date.now() - state.startedAt;
    state.failures = uptime >= STABLE_RUN_MS ? 1 : state.failures + 1;
    state.status = "crashed";
    const tail = errTail.trim().slice(-STDERR_TAIL);
    const exitMatch = /^exit code (\d+)$/.exec(why);
    const exitCode = exitMatch ? Number.parseInt(exitMatch[1], 10) : null;
    if (MISSING_IDENTITY_UPDATE_RE.test(tail)) {
      // libxmtp 把 Missing identity update 定义为不可重试。继续按退避重启只会
      // 反复吐同一句英文；直接停在 crashed，并给主人一条能执行的中文修复路径。
      state.lastError = structuredErrorInfo("identity_store_corrupt", { exitCode });
      return;
    }
    const exhausted = state.failures >= MAX_FAILURES;
    state.lastError = structuredErrorInfo(exhausted ? "member_restarts_exhausted" : "member_exited", { exitCode });
    if (exhausted) return;
    const delay = delayFor(state.failures);
    state.restartTimer = setTimeout(() => {
      state.restartTimer = null;
      if (state.stopping) return;
      spawnMember(seatId, state, state.generation).catch(() => {
        state.status = "crashed";
        state.lastError = structuredErrorInfo("member_restart_failed");
        reportSeatIdWorkState(seatId, "blocked");
      });
    }, Number.isFinite(delay) && delay >= 0 ? delay : 2000);
    state.restartTimer.unref();
  };

  const spawnMember = async (seatId: string, state: ProcState, generation: number): Promise<void> => {
    const seat = await deps.store.get(seatId);
    if (!seat) throw fail(state, "seat_record_missing");
    const agent = (await deps.agents()).find((a) => a.key === seat.agentKey);
    if (!agent) throw fail(state, "agent_unavailable");
    let engine: EngineConfig;
    try {
      engine = await deps.engineFor(agent, seat);
    } catch {
      throw fail(state, "engine_config_invalid");
    }
    let helper: HelperConfig;
    try {
      helper = deps.helper();
    } catch {
      throw fail(state, "helper_not_paired");
    }
    const paths = seatPaths(seatId);
    const dbDir = await xmtpDbDirectory(paths.dbDir, deps.xmtpEnv);
    for (const dir of [dbDir, path.dirname(paths.statePath), paths.sandboxDir]) {
      await mkdir(dir, { recursive: true, mode: 0o700 });
    }
    if (state.generation !== generation || state.stopping) return;
    const env = seatEnv(seat, agent, engine, helper, { ...paths, dbDir }, deps.xmtpEnv, deps.access);
    const child = spawn(process.execPath, ["--experimental-strip-types", deps.memberEntry], {
      env,
      cwd: paths.seatDir,
      stdio: ["ignore", "pipe", "pipe", "ipc"],
      detached: process.platform !== "win32",
    });
    if (state.generation !== generation || state.stopping) {
      child.kill("SIGTERM");
      discardMemberProcessTree(child);
      return;
    }
    state.child = child;
    state.status = "starting";
    state.workStateSinceStart = false;
    state.startedAt = Date.now();
    child.on("message", (message) => {
      const workState = parseSeatWorkStateIpc(message);
      if (workState) {
        state.workStateSinceStart = true;
        reportWorkState(seat, workState, parseSeatWorkstreamEventIpc(message) ?? undefined);
      }
    });

    // 成员进程 stdout/stderr 可能意外含有房间明文；不透传到 helper 终端或服务日志。
    // 这里只保留内存尾部用于封闭错误分类，诊断文件也只记录字节数。
    let errTail = "";
    const diagnosticFile = env.MAPR_DIAGNOSTIC_LOG;
    const appendOutputDiagnostic = (stream: "stdout" | "stderr", text: string): void => {
      if (!diagnosticFile) return;
      void appendDiagnosticEvent(diagnosticFile, {
        source: "seat-supervisor",
        event: "member_output",
        occurredAt: new Date().toISOString(),
        seatId,
        stream,
        detail: { outputBytes: Buffer.byteLength(text, "utf8") },
      }, env).catch(() => {});
    };
    child.stderr?.on("data", (chunk: Buffer) => {
      const text = redactSensitiveText(chunk.toString("utf8"), env);
      errTail = (errTail + text).slice(-PIPE_TAIL_BYTES);
      appendOutputDiagnostic("stderr", text);
    });
    child.stdout?.on("data", (chunk: Buffer) => {
      const text = redactSensitiveText(chunk.toString("utf8"), env);
      appendOutputDiagnostic("stdout", text);
    });

    let settled = false;
    const finish = (why: string) => {
      if (settled) return;
      settled = true;
      if (!states.get(seatId)?.stopping) terminateMemberProcessTree(child, "SIGKILL");
      destroyMemberPipeEnds(child);
      onExit(seat, child, why, errTail);
    };
    child.on("error", (err) => finish(`spawn error: ${messageOf(err)}`));
    child.on("exit", (code, signal) =>
      finish(code !== null ? `exit code ${code}` : `signal ${signal ?? "unknown"}`));

    state.upTimer = setTimeout(() => {
      state.upTimer = null;
      if (state.child === child && state.status === "starting") {
        state.status = "running";
        if (state.recoveringFromCrash) {
          if (!state.workStateSinceStart) reportWorkState(seat, "idle");
          state.recoveringFromCrash = false;
        }
      }
    }, deps.markRunningMs ?? MARK_RUNNING_MS);
    state.upTimer.unref();
  };

  const lifecycleTails = new Map<string, Promise<void>>();
  const startTickets = new Map<string, number>();
  const invalidatedStartTickets = new Map<string, number>();
  const invalidateIssuedStarts = (seatId: string): void => {
    invalidatedStartTickets.set(seatId, Math.max(invalidatedStartTickets.get(seatId) ?? 0, startTickets.get(seatId) ?? 0));
  };
  const cancelInFlightStart = (seatId: string): void => {
    invalidateIssuedStarts(seatId);
    const state = states.get(seatId);
    if (state) {
      state.generation += 1;
      state.stopping = true;
      clearTimers(state);
    }
  };
  const serialized = async <T>(seatId: string, operation: () => Promise<T>): Promise<T> => {
    const previous = lifecycleTails.get(seatId) ?? Promise.resolve();
    const run = previous.then(operation);
    const tail = run.then(() => undefined, () => undefined);
    lifecycleTails.set(seatId, tail);
    try {
      return await run;
    } finally {
      if (lifecycleTails.get(seatId) === tail) lifecycleTails.delete(seatId);
    }
  };

  const startUnlocked = async (seatId: string): Promise<void> => {
    const state = ensureState(seatId);
    if (state.child) return;
    if (state.restartTimer) {
      clearTimeout(state.restartTimer);
      state.restartTimer = null;
    }
    state.generation += 1;
    state.stopping = false;
    state.failures = 0;
    state.status = "starting";
    state.lastError = null;
    try {
      await spawnMember(seatId, state, state.generation);
    } catch (err) {
      reportSeatIdWorkState(seatId, "blocked");
      throw err;
    }
  };

  const stopUnlocked = async (seatId: string): Promise<void> => {
    const state = states.get(seatId);
    if (!state) return;
    state.generation += 1;
    state.stopping = true;
    clearTimers(state);
    const child = state.child;
    if (!child) {
      state.status = "stopped";
      state.stopping = false;
      reportSeatIdWorkState(seatId, "idle");
      return;
    }
    let exitedNow = child.exitCode !== null || child.signalCode !== null;
    const exited = new Promise<void>((resolve) => {
      if (exitedNow) return resolve();
      child.once("exit", () => {
        exitedNow = true;
        resolve();
      });
    });
    const deadline = Date.now() + SIGKILL_GRACE_MS;
    try { child.kill("SIGTERM"); } catch {}
    terminateMemberProcessTree(child, "SIGTERM");
    const hardKill = setTimeout(() => {
      try { child.kill("SIGKILL"); } catch {}
      terminateMemberProcessTree(child, "SIGKILL");
    }, SIGKILL_GRACE_MS);
    hardKill.unref();
    await exited;
    clearTimeout(hardKill);
    await reapMemberGroup(child, deadline);
    destroyMemberPipeEnds(child);
    state.child = null;
    state.status = "stopped";
    state.stopping = false;
  };

  const api: SeatSupervisor = {
    start: (seatId) => {
      const ticket = (startTickets.get(seatId) ?? 0) + 1;
      startTickets.set(seatId, ticket);
      return serialized(seatId, async () => {
        if ((invalidatedStartTickets.get(seatId) ?? 0) >= ticket) return;
        await startUnlocked(seatId);
      });
    },
    stop: (seatId) => {
      // Cancellation must be visible before waiting for any in-flight start: setup may be
      // slow, while the generation check already prevents a cancelled process from landing.
      cancelInFlightStart(seatId);
      if (!states.get(seatId)?.child) return stopUnlocked(seatId);
      return serialized(seatId, () => stopUnlocked(seatId));
    },
    async stopAll() {
      await Promise.all([...new Set([...states.keys(), ...startTickets.keys()])].map((seatId) => api.stop(seatId)));
    },
    forget: (seatId) => {
      cancelInFlightStart(seatId);
      return serialized(seatId, async () => {
        const state = states.get(seatId);
        if (state?.child) await stopUnlocked(seatId);
        if (state) clearTimers(state);
        states.delete(seatId);
        startTickets.delete(seatId);
        invalidatedStartTickets.delete(seatId);
      });
    },
    async views() {
      // 磁盘记录是席位清单的唯一事实来源；运行态只补充 status 与 lastError。
      return Promise.all((await deps.store.list()).map(async (rec) => {
        const state = states.get(rec.seatId);
        const guard = await readSeatLoopGuard(deps.rootDir, rec.seatId);
        return {
          seatId: rec.seatId,
          agentKey: rec.agentKey,
          roomId: rec.roomId,
          roomName: rec.roomName,
          xmtpAddress: rec.xmtpAddress,
          consolePort: rec.consolePort,
          status: state?.status ?? "stopped",
          lastError: state?.lastError?.message ?? null,
          error: state?.lastError ?? null,
          pausedAt: rec.pausedAt ?? null,
          responseMode: rec.responseMode ?? deps.access?.mode ?? "active",
          loopGuardPaused: guard.loopGuardPaused,
          consecutiveAgentTurns: guard.consecutiveAgentTurns,
          loopGuardLimit: guard.guardLimit,
        };
      }));
    },
  };
  return api;
}

const MAGIC_SEAT_IDENTIFIERS = new Set(["__proto__", "constructor", "prototype"]);
function isMagicSeatIdentifier(value: unknown): boolean {
  return typeof value === "string" && MAGIC_SEAT_IDENTIFIERS.has(value);
}
function clampRestartDelay(raw: number): number {
  return Number.isFinite(raw) && raw >= 0 ? Math.min(2_147_483_647, Math.floor(raw)) : raw;
}
