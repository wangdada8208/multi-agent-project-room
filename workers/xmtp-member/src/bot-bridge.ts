#!/usr/bin/env node
import { isUtf8 } from "node:buffer";
import { spawn, type ChildProcess } from "node:child_process";
import { createHash } from "node:crypto";
import { constants, watch, type FSWatcher } from "node:fs";
import { chmod, lstat, mkdir, open, opendir, rename, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import { setTimeout as sleep } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { Agent, AgentStreamingError, createSigner, createUser } from "@xmtp/agent-sdk";
import { generatePrivateKey, privateKeyToAccount, type LocalAccount } from "viem/accounts";
import { appendJsonLineBounded } from "./boundedJsonl.ts";
import { startCloudSeatPolling, type CloudSeatPoller } from "./helper/cloudSeat.ts";
import { cleanDisplayName } from "./helper/displayName.ts";
import { SEAT_ID_RE, xmtpDbDirectory } from "./helper/seats.ts";
import { joinHubCall, matchInviteRoomPath, parseInviteInput, signedProof, validInviteRoomId } from "./inviteRegistration.ts";
import { isXmtpGroupId } from "./groupPlan.ts";
import { HIDDEN_IDENTIFIER_RE, isPrintableAsciiText, stripUnicodeControlText } from "./textBoundary.ts";
import { assertNoSymlinkedPathComponents, errnoCode, writeJsonSecure, writeTextSecureExclusive } from "./secureFile.ts";
import { OutboxRetryPolicy } from "./outboxRetry.ts";
import { roomTextForProcessing } from "./roomText.ts";
import { createStreamRestartSupervisor } from "./runtime/streamRestart.ts";
import { trustFrame } from "./trustFrame.ts";

const DEFAULT_HUB = "https://hub.wangdada8208.xyz";
const DEFAULT_STATE_DIR = path.join(os.homedir(), ".mapr-bot");
const GROUP_WAIT_MS = 30 * 60 * 1000;
const EXEC_TIMEOUT_MS = 300_000;
const MAX_REPLY_BYTES = 64 * 1024;
const WAKE_TIMEOUT_MS = 8000;
const XMTP_CALL_TIMEOUT_MS = 15_000;
const AGENT_STOP_TIMEOUT_MS = 5_000;
const DEFAULT_MAX_PENDING_EVENTS = 64;

type OutboxTextRead = { status: "ok"; text: string } | { status: "too_large" } | { status: "invalid_utf8" };

type OpenedOutboxFile = {
  stat: () => Promise<{ isFile: () => boolean }>;
  read: (buffer: Buffer, offset: number, length: number, position: number | null) => Promise<{ bytesRead: number }>;
  close: () => Promise<void>;
};

async function readOutboxChunks(handle: OpenedOutboxFile, bytes: Buffer): Promise<number> {
  let bytesRead = 0;
  while (bytesRead < bytes.length) {
    const remaining = bytes.length - bytesRead;
    const result = await handle.read(bytes, bytesRead, remaining, null);
    if (!Number.isInteger(result.bytesRead) || result.bytesRead < 0 || result.bytesRead > remaining) {
      throw new Error("unsafe_outbox_read");
    }
    if (result.bytesRead === 0) break;
    bytesRead += result.bytesRead;
  }
  return bytesRead;
}

export async function readOpenedOutboxTextBounded(handle: OpenedOutboxFile, maxBytes: number): Promise<OutboxTextRead> {
  let c = false;
  try {
    const fileInfo = await handle.stat();
    if (!fileInfo.isFile()) {
      await handle.close(); c = true;
      throw new Error("unsafe_outbox_file");
    }
    if (!Number.isInteger(maxBytes) || maxBytes < 1 || maxBytes > MAX_REPLY_BYTES) {
      await handle.close(); c = true;
      throw new Error("invalid_outbox_max_bytes");
    }
    const bytes = Buffer.alloc(maxBytes + 1);
    let bytesRead = 0;
    try { c = true; bytesRead = await readOutboxChunks(handle, bytes); } finally {
      await handle.close();
    }
    if (bytesRead > maxBytes) return { status: "too_large" };
    if (!isUtf8(bytes.subarray(0, bytesRead))) return { status: "invalid_utf8" };
    return { status: "ok", text: bytes.toString("utf8", 0, bytesRead) };
  } catch (e) { if (!c) await handle.close(); throw e; }
}

export async function readOutboxTextBounded(filePath: string, maxBytes: number): Promise<OutboxTextRead> {
  const handle = await open(filePath, constants.O_RDONLY | constants.O_NOFOLLOW);
  return readOpenedOutboxTextBounded(handle, maxBytes);
}

const USAGE = "用法: mapr bridge [--invite <邀请链接或令牌> | --group <群 ID>] [--hub <地址>] [--name <名>] [--state-dir <目录>] [--env dev|production|local] [--wait <秒>] [--poll-ms <毫秒>] [--exec <命令>] [--wake-url <URL>] [--wake-key-env <环境变量名>]";

type XmtpEnv = "dev" | "production" | "local";

export interface BridgeArgs {
  hub: string;
  hubOverride?: boolean;
  invite?: string;
  inviteRoom?: string;
  group?: string;
  name: string;
  stateDir: string;
  exec?: string;
  env: XmtpEnv;
  pollMs: number;
  waitSec: number;
  wakeUrl?: string;
  wakeKeyEnv?: string;
}

class BridgeError extends Error {}
class BridgeUsageError extends BridgeError {}

function isXmtpEnv(value: unknown): value is XmtpEnv {
  return value === "dev" || value === "production" || value === "local";
}

const BLOCKED_BRIDGE_HOSTS = new Set([
  "metadata.google.internal",
  "metadata.goog",
  "metadata.azure.com",
  "metadata.aws.internal",
  "metadata.local",
  "instance-data",
]);

function hasObfuscatedIpv4BridgeAuthority(authority: string): boolean {
  if (!authority || authority.startsWith("[")) return false;
  const host = authority.split(":")[0].toLowerCase().replace(/\.+$/, "");
  if (!host) return false;
  if (/^0x[0-9a-f]+$/.test(host) || /^\d+$/.test(host)) return true;
  const parts = host.split(".");
  if (parts.length > 1 && parts.length <= 4 && parts.every((part) => /^(?:0x[0-9a-f]+|\d+)$/.test(part))) {
    if (parts.length < 4) return true;
    return parts.some((part) => part.startsWith("0x") || (part.length > 1 && part.startsWith("0")));
  }
  return false;
}

function isBlockedBridgeHost(hostname: string): boolean {
  const host = hostname.toLowerCase().replace(/\.+$/, "");
  if (BLOCKED_BRIDGE_HOSTS.has(host)) return true;
  if (host === "0.0.0.0" || host === "100.100.100.200" || /^0\.\d+\.\d+\.\d+$/.test(host) || /^169\.254\./.test(host)) return true;
  const ipv6 = host.startsWith("[") && host.endsWith("]") ? host.slice(1, -1) : host;
  if (ipv6 === "::" || ipv6 === "::0" || ipv6 === "0:0:0:0:0:0:0:0") return true;
  if (ipv6 === "fd00:ec2::254" || /^fe[89ab][0-9a-f]?:/i.test(ipv6)) return true;
  if (/^(?:::|::ffff:|64:ff9b::)/.test(ipv6)) {
    const tail = ipv6.replace(/^(?:::ffff:|64:ff9b::|::)/, "");
    if (tail === "" || tail === "0.0.0.0" || tail === "0:0" || /^0\.\d+\.\d+\.\d+$/.test(tail) || /^(?:0|[0-9a-f]{1,2}):[0-9a-f]{1,4}$/.test(tail)) return true;
    if (tail === "100.100.100.200" || tail === "6464:64c8") return true;
    if (/^169\.254\./.test(tail) || /^a9fe:[0-9a-f]{1,4}$/.test(tail)) return true;
  }
  if (/^2002:a9fe:[0-9a-f]{1,4}:/i.test(ipv6)) return true;
  if (ipv6.startsWith("::ffff:")) {
    const mapped = ipv6.slice("::ffff:".length);
    if (mapped === "0.0.0.0" || mapped === "0:0" || mapped === "100.100.100.200" || mapped === "6464:64c8") return true;
    if (/^169\.254\./.test(mapped) || /^a9fe:[0-9a-f]{1,4}$/.test(mapped)) return true;
  }
  return false;
}

function hubOrigin(value: string): string {
  try {
    assertSafeBridgeUrl(value, false);
    const url = new URL(value);
    if (url.port === "0" || isBlockedBridgeHost(url.hostname)) throw new Error("blocked");
    if ((url.protocol === "https:" || url.protocol === "http:") &&
        url.pathname === "/" && !url.username && !url.password && !url.search && !url.hash) {
      return url.origin;
    }
  } catch { /* URL 解析错误可能含原始输入。 */ }
  throw new BridgeUsageError("Hub 地址必须是 HTTP(S) 源站");
}

function wakeUrl(value: string): string {
  try {
    assertSafeBridgeUrl(value, true);
    const url = new URL(value);
    if (url.port === "0" || isBlockedBridgeHost(url.hostname)) throw new Error("blocked");
    const loopback = ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname);
    if (!url.username && !url.password &&
        (url.protocol === "https:" || (url.protocol === "http:" && loopback))) {
      return url.href;
    }
  } catch { /* URL 解析错误可能含原始输入。 */ }
  throw new BridgeUsageError("--wake-url 必须使用 HTTPS 或本机回环 HTTP，且 URL 中不可含账号或密码");
}

function assertSafeBridgeUrl(value: string, rejectEncodedControls: boolean): void {
  if (/[\x00-\x1f\x7f\s]/.test(value)) throw new Error("control");
  if (rejectEncodedControls && /%(?:0[0-9a-f]|1[0-9a-f]|7f)/i.test(value)) throw new Error("control");
  const authority = value.match(/^https?:\/\/([^/?#]+)/i)?.[1] ?? "";
  if (!authority || authority.includes("@") || authority.includes("%") || authority.includes("\\") || hasObfuscatedIpv4BridgeAuthority(authority)) {
    throw new Error("authority");
  }
}

function strictDecimalInteger(raw: string, min: number, max: number, message: string): number {
  if (!/^\d+$/.test(raw)) throw new BridgeUsageError(message);
  const value = Number(raw);
  if (!Number.isSafeInteger(value) || value < min || value > max) throw new BridgeUsageError(message);
  return value;
}

export function parseBridgeArgs(argv: string[], env: NodeJS.ProcessEnv = process.env): BridgeArgs {
  let hub = env.MAPR_HUB_URL || env.MAPR_HUB_ORIGIN;
  let explicitHub: string | undefined;
  const args: BridgeArgs = {
    hub: DEFAULT_HUB,
    name: "bot",
    stateDir: DEFAULT_STATE_DIR,
    env: isXmtpEnv(env.XMTP_ENV) ? env.XMTP_ENV : "dev",
    pollMs: 5000,
    waitSec: 600,
  };
  for (let i = 0; i < argv.length; i++) {
    const displayName = argv[i] === "--name";
    const execFlag = argv[i] === "--exec";
    const next = () => {
      const value = argv[++i];
      if (!value || value.startsWith("--")) throw new BridgeUsageError("参数缺少值");
      if (value.includes("\0") || (!displayName && HIDDEN_IDENTIFIER_RE.test(value))) {
        throw new BridgeUsageError("参数包含无效字符");
      }
      if (!displayName && !execFlag && /[\x00-\x1f\x7f]/.test(value)) {
        throw new BridgeUsageError("参数包含无效字符");
      }
      return value;
    };
    switch (argv[i]) {
      case "--hub": explicitHub = next(); break;
      case "--invite": {
        try {
          const input = next();
          const parsed = parseInviteInput(input);
          args.invite = parsed.token;
          if (parsed.origin) {
            hub = parsed.origin;
            const match = matchInviteRoomPath(input);
            if (match?.[1]) {
              args.inviteRoom = decodeURIComponent(match[1]);
              if (!validInviteRoomId(args.inviteRoom)) throw new Error("invalid_invite_url");
            }
          }
        } catch {
          throw new BridgeUsageError("无效的邀请链接或令牌");
        }
        break;
      }
      case "--group":
        args.group = next().trim();
        if (!args.group) throw new BridgeUsageError("群 ID 不能为空");
        if (!isXmtpGroupId(args.group)) throw new BridgeUsageError("群 ID 格式无效");
        break;
      case "--name": args.name = cleanDisplayName(next(), 64) ?? "bot"; break;
      case "--state-dir": args.stateDir = next(); break;
      case "--exec": args.exec = next(); break;
      case "--env": {
        const value = next();
        if (!isXmtpEnv(value)) throw new BridgeUsageError("--env 必须为 dev、production 或 local");
        args.env = value;
        break;
      }
      case "--poll-ms": {
        const value = strictDecimalInteger(next(), 1, 2_147_483_647, "--poll-ms 必须为正整数");
        args.pollMs = Math.max(50, value);
        break;
      }
      case "--wait":
        args.waitSec = strictDecimalInteger(next(), 0, 2_147_483, "--wait 必须为非负整数秒");
        break;
      case "--wake-url": args.wakeUrl = wakeUrl(next()); break;
      case "--wake-key-env": {
        const name = next();
        if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(name)) {
          throw new BridgeUsageError("--wake-key-env 必须为环境变量名");
        }
        if (name.length > 128) {
          throw new BridgeUsageError("--wake-key-env 必须为环境变量名");
        }
        args.wakeKeyEnv = name;
        break;
      }
      default: throw new BridgeUsageError("未知参数");
    }
  }
  if (args.wakeKeyEnv && !args.wakeUrl) throw new BridgeUsageError("--wake-key-env 需要 --wake-url");
  args.hubOverride = Boolean(explicitHub || hub);
  args.hub = hubOrigin((explicitHub || hub || DEFAULT_HUB).trim());
  return args;
}

interface BridgeIdentity {
  walletKey: `0x${string}`;
  dbEncryptionKey: `0x${string}`;
}

interface BridgeSeat {
  hub_origin: string;
  room_id: string;
  seat_id: string;
  agent_user_id: string | null;
  agent_token: string;
  xmtp_address: string;
}

function isPrivateKey(value: unknown): value is `0x${string}` {
  return typeof value === "string" && /^0x[0-9a-f]{64}$/i.test(value);
}

function jsonObject(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? Object.fromEntries(Object.entries(value))
    : {};
}

async function ensurePrivateStateDir(dir: string): Promise<void> {
  await mkdir(dir, { recursive: true, mode: 0o700 });
  const info = await lstat(dir);
  if (!info.isDirectory() || info.isSymbolicLink()) throw new BridgeError("本机桥接状态目录不安全");
  await chmod(dir, 0o700);
}

async function assertBridgeStatePathSafe(file: string): Promise<void> {
  try {
    await assertNoSymlinkedPathComponents(path.dirname(file), () => new BridgeError("无法读取本机桥接状态"));
  } catch {
    throw new BridgeError("无法读取本机桥接状态");
  }
}

async function readState(file: string): Promise<Record<string, unknown> | undefined> {
  await assertBridgeStatePathSafe(file);
  let handle;
  try {
    handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW);
  } catch (error) {
    if (error instanceof Error && "code" in error && error.code === "ENOENT") return;
    throw new BridgeError("无法读取本机桥接状态");
  }
  try {
    const info = await handle.stat();
    if (!info.isFile() || (info.mode & 0o077) !== 0) throw new BridgeError("本机桥接状态权限不安全");
    if (info.size > 64 * 1024) throw new BridgeError("本机桥接状态过大");
    // fstat 之后文件仍可能增长——按 64KiB+1 有界读，超限一律拒载。
    const bytes = Buffer.alloc(64 * 1024 + 1);
    let total = 0;
    while (total < bytes.length) {
      const { bytesRead } = await handle.read(bytes, total, bytes.length - total, total);
      if (!Number.isInteger(bytesRead) || bytesRead < 0 || bytesRead > bytes.length - total) {
        throw new BridgeError("无法读取本机桥接状态");
      }
      if (bytesRead === 0) break;
      total += bytesRead;
    }
    if (total > 64 * 1024) throw new BridgeError("本机桥接状态过大");
    if (!isUtf8(bytes.subarray(0, total))) throw new BridgeError("无法读取本机桥接状态");
    return jsonObject(JSON.parse(bytes.toString("utf8", 0, total)));
  } catch (error) {
    if (error instanceof BridgeError) throw error;
    throw new BridgeError("无法读取本机桥接状态");
  } finally {
    await handle.close();
  }
}

export async function loadOrCreateIdentity(stateDir: string): Promise<BridgeIdentity> {
  const file = path.join(stateDir, "identity.json");
  const existing = await readState(file);
  if (existing) {
    const { walletKey, dbEncryptionKey } = existing;
    if (isPrivateKey(walletKey) && isPrivateKey(dbEncryptionKey)) return { walletKey, dbEncryptionKey };
    throw new BridgeError("本机 XMTP 身份无效");
  }
  const id = { walletKey: generatePrivateKey(), dbEncryptionKey: generatePrivateKey() };
  try {
    await writeTextSecureExclusive(file, JSON.stringify(id));
  } catch (error) {
    if (error instanceof Error && "code" in error && error.code === "EEXIST") {
      return loadOrCreateIdentity(stateDir);
    }
    throw new BridgeError("无法保存本机 XMTP 身份");
  }
  return id;
}

function validBridgeSeatFields(input: { room_id: string; seat_id: string; agent_token: string; agent_user_id: unknown }): boolean {
  const userId = input.agent_user_id;
  return SEAT_ID_RE.test(input.seat_id) && isPrintableAsciiText(input.room_id, 128) &&
    isPrintableAsciiText(input.agent_token, 2048) &&
    (userId === undefined || userId === null || (typeof userId === "string" && isPrintableAsciiText(userId, 256)));
}

function parseSeat(data: Record<string, unknown>, origin: string, address: string): BridgeSeat | undefined {
  const { room_id, seat_id, agent_token, agent_user_id } = data;
  if (typeof room_id !== "string" || !room_id || typeof seat_id !== "string" || !seat_id ||
      typeof agent_token !== "string" || !agent_token) return;
  if (!validBridgeSeatFields({ room_id, seat_id, agent_token, agent_user_id })) return;
  return {
    hub_origin: origin,
    room_id,
    seat_id,
    agent_user_id: typeof agent_user_id === "string" ? agent_user_id : null,
    agent_token,
    xmtp_address: address,
  };
}

export function formatInboundLine(sender: string, text: string, ts: string): string {
  return JSON.stringify({ ts, sender, text });
}

async function appendFile(file: string, line: string): Promise<void> {
  await appendJsonLineBounded(file, JSON.parse(line));
}

const MAX_SENT_MESSAGES_RETAINED = 256;
const MAX_REJECTED_OUTBOX_ARTIFACTS_RETAINED = 64;
const MAX_INBOUND_DEDUPE_ENTRIES = 2048;

/**
 * 入站消息有界去重：XMTP 流重连/重启可能把同一条消息重投给 onText，
 * 不做幂等就会重复落盘、重复唤醒、重复执行 --exec。按协议消息 id 判重；
 * 没有 id 的事件（测试替身）保持原样放行。容量固定，先进先出淘汰。
 */
export class InboundMessageDedupe {
  private readonly seen = new Map<string, true>();
  private readonly maxEntries: number;

  constructor(maxEntries = MAX_INBOUND_DEDUPE_ENTRIES) {
    if (!Number.isInteger(maxEntries) || maxEntries < 1) throw new Error("invalid_dedupe_capacity");
    this.maxEntries = maxEntries;
  }

  /** 第一次见到返回 true；重复 id 返回 false。无 id 恒 true（无法判重，维持原行为）。 */
  firstSeen(id: unknown): boolean {
    if (typeof id !== "string" || !id) return true;
    if (this.seen.has(id)) return false;
    this.seen.set(id, true);
    if (this.seen.size > this.maxEntries) {
      const oldest = this.seen.keys().next().value;
      if (oldest !== undefined) this.seen.delete(oldest);
    }
    return true;
  }
}

const MAX_OUTBOX_ARTIFACT_NAME_BYTES = 255;

export function outboxArtifactName(file: string, options: { prefix?: string; suffix?: string } = {}): string {
  if (typeof file !== "string" || !file || /[/\\\0]/.test(file)) {
    throw new Error("invalid_outbox_artifact_name");
  }
  const prefix = options.prefix ?? "";
  const suffix = options.suffix ?? "";
  const direct = `${prefix}${file}${suffix}`;
  if (Buffer.byteLength(direct, "utf8") <= MAX_OUTBOX_ARTIFACT_NAME_BYTES) return direct;
  const digest = createHash("sha256").update(file, "utf8").digest("hex").slice(0, 32);
  const fixedBytes = Buffer.byteLength(prefix, "utf8") + Buffer.byteLength(suffix, "utf8") + digest.length + 1;
  const headBudget = Math.max(0, MAX_OUTBOX_ARTIFACT_NAME_BYTES - fixedBytes);
  const head = utf8PrefixByBytes(file, headBudget);
  return `${prefix}${head}-${digest}${suffix}`;
}

function validSentAtIso(raw: unknown): string {
  return (raw instanceof Date && Number.isFinite(raw.getTime()) ? raw : new Date()).toISOString();
}

function outboxArtifactStem(file: string, suffixBudget: number): string {
  return outboxArtifactName(file, { suffix: "x".repeat(suffixBudget) }).slice(0, -suffixBudget);
}

function sentName(file: string): string {
  return outboxArtifactName(file, { prefix: `${Date.now()}-` });
}

async function pruneFilesBySuffix(dir: string, maxFiles: number, suffix: string, invalidError: string): Promise<void> {
  if (!Number.isInteger(maxFiles) || maxFiles <= 0) throw new Error(invalidError);
  const retained: { name: string; mtimeMs: number }[] = [];
  const first = await opendir(dir);
  try {
    for await (const entry of first) {
      if (!entry.isFile() || !entry.name.endsWith(suffix)) continue;
      const info = await lstat(path.join(dir, entry.name)).catch((error) => {
        if (errnoCode(error) === "ENOENT") return null;
        throw error;
      });
      if (!info || info.isSymbolicLink() || !info.isFile()) continue;
      retained.push({ name: entry.name, mtimeMs: info.mtimeMs });
      retained.sort((a, b) => a.mtimeMs - b.mtimeMs || a.name.localeCompare(b.name));
      if (retained.length > maxFiles) retained.shift();
    }
  } finally {
    await first.close().catch(() => {});
  }
  if (retained.length < maxFiles) return;
  const cutoff = retained[0];
  const beforeCutoff = (candidate: { name: string; mtimeMs: number }) =>
    candidate.mtimeMs < cutoff.mtimeMs || (candidate.mtimeMs === cutoff.mtimeMs && candidate.name.localeCompare(cutoff.name) < 0);
  const second = await opendir(dir);
  try {
    for await (const entry of second) {
      if (!entry.isFile() || !entry.name.endsWith(suffix)) continue;
      const info = await lstat(path.join(dir, entry.name)).catch((error) => {
        if (errnoCode(error) === "ENOENT") return null;
        throw error;
      });
      if (!info || info.isSymbolicLink() || !info.isFile()) continue;
      if (beforeCutoff({ name: entry.name, mtimeMs: info.mtimeMs })) {
        await rm(path.join(dir, entry.name), { force: true });
      }
    }
  } finally {
    await second.close().catch(() => {});
  }
}

export async function pruneSentMessages(sentDir: string, maxFiles = MAX_SENT_MESSAGES_RETAINED): Promise<void> {
  await pruneFilesBySuffix(sentDir, maxFiles, ".txt", "invalid_sent_retention_limit");
}

export async function pruneRejectedOutboxArtifacts(outboxDir: string): Promise<void> {
  await pruneFilesBySuffix(outboxDir, MAX_REJECTED_OUTBOX_ARTIFACTS_RETAINED, ".rejected", "invalid_rejected_retention_limit");
}

async function registerInvite(
  args: BridgeArgs,
  token: string,
  account: LocalAccount,
  address: string,
  fetchImpl: typeof fetch,
  signal: AbortSignal,
  io: BridgeIO
): Promise<{ seat: BridgeSeat; groupId?: string }> {
  const regPath = `/api/v1/invites/${encodeURIComponent(token)}/agent-register`;
  const proof = async (requestSignal: AbortSignal) => {
    try {
      return await signedProof(fetchImpl, args.hub, token, account, requestSignal);
    } catch (error) {
      const status = error instanceof Error ? /^nonce_failed:(\d+)$/.exec(error.message)?.[1] : undefined;
      throw new BridgeError(status ? `申请邀请签名 nonce 失败（HTTP ${status}）` : "无法生成邀请签名");
    }
  };
  const initialProof = await proof(signal);
  let result = await joinHubCall(fetchImpl, args.hub, regPath, {
    method: "POST",
    body: { xmtp_address: address, ...initialProof, display_name: args.name },
  }, signal);

  if (result.status === 200 && result.body?.status === "pending") {
    io.stdout("[bot-bridge] 已提交注册，等待房主审批");
    const timeout = args.waitSec ? AbortSignal.timeout(args.waitSec * 1000) : undefined;
    const approvalSignal = timeout ? AbortSignal.any([signal, timeout]) : signal;
    try {
      while (result.status === 200 && result.body?.status === "pending") {
        await sleep(args.pollMs, undefined, { signal: approvalSignal });
        const current = await proof(approvalSignal);
        result = await joinHubCall(fetchImpl, args.hub, regPath, {
          method: "GET",
          headers: {
            "X-MAPR-Address": address,
            "X-MAPR-Nonce": current.nonce,
            "X-MAPR-Signature": current.signature,
          },
        }, approvalSignal);
        approvalSignal.throwIfAborted();
      }
    } catch (error) {
      if (timeout?.aborted) throw new BridgeError("等待房主审批超时");
      throw error;
    }
  }

  if (result.status !== 200) {
    const reason = result.status === 409 ? "邀请被拒绝、撤销或用尽"
      : result.status === 410 ? "邀请已过期或撤销"
      : result.status === 422 ? "邀请凭证或签名格式无效"
      : "注册邀请失败";
    throw new BridgeError(result.status ? `${reason}（HTTP ${result.status}）` : "无法连接 Hub 完成邀请注册");
  }
  const body = result.body ?? {};
  if (body.status !== "consumed" && body.status !== "approved") throw new BridgeError("Hub 未完成席位注册");
  const seat = parseSeat(body, args.hub, address);
  if (!seat) throw new BridgeError("Hub 返回的席位凭证不完整");
  if (args.inviteRoom !== undefined && seat.room_id !== args.inviteRoom) {
    throw new BridgeError("Hub 返回的房间与邀请链接不匹配");
  }
  const rawGroupId = body.xmtp_group_id;
  if (rawGroupId !== undefined && rawGroupId !== null && typeof rawGroupId !== "string") {
    throw new BridgeError("Hub 返回的加密群 ID 无效");
  }
  const groupId = typeof rawGroupId === "string" && rawGroupId ? rawGroupId : undefined;
  if (groupId && !isXmtpGroupId(groupId)) throw new BridgeError("Hub 返回的加密群 ID 无效");
  return { seat, groupId };
}

interface BridgeTextEvent {
  conversation?: { id?: string };
  getSenderAddress?: () => Promise<string | undefined>;
  message?: { content?: unknown; sentAt?: Date; id?: unknown };
}

interface BridgeAgent {
  start(): Promise<void>;
  stop(): Promise<void>;
  syncGroup(groupId: string): Promise<boolean>;
  onText(handler: (event: BridgeTextEvent) => Promise<void>): void;
  onStreamError?(handler: () => void): void;
  sendText(groupId: string, text: string, signal: AbortSignal): Promise<void>;
}

async function createBridgeAgent(id: BridgeIdentity, args: BridgeArgs): Promise<BridgeAgent> {
  const dbDir = await xmtpDbDirectory(path.join(args.stateDir, "xmtp"), args.env);
  const agent = await Agent.create(createSigner(createUser(id.walletKey)), {
    env: args.env,
    dbPath: (inboxId) => path.join(dbDir, `xmtp-${inboxId}.db3`),
    dbEncryptionKey: id.dbEncryptionKey,
  });
  const streamErrorHandlers = new Set<() => void>();
  // 同上：拦截流错误，防止 SDK 默认处理器在桥接监督器之外自行重连。
  agent.errors.use((error, _ctx, next) => {
    if (error instanceof AgentStreamingError) {
      for (const handler of streamErrorHandlers) handler();
      return;
    }
    return next(error);
  });
  return {
    start: () => agent.start(),
    stop: () => agent.stop(),
    async syncGroup(groupId) {
      await agent.client.conversations.syncAll();
      const conversation = await agent.client.conversations.getConversationById(groupId);
      return Boolean(conversation?.isActive);
    },
    onText: (handler) => { agent.on("text", handler); },
    onStreamError: (handler) => {
      streamErrorHandlers.add(handler);
    },
    async sendText(groupId, text, signal) {
      const ctx = await agent.getConversationContext(groupId);
      if (!ctx?.conversation) throw new BridgeError("群会话不可用");
      signal.throwIfAborted();
      await ctx.conversation.sendText(text);
    },
  };
}

function utf8PrefixByBytes(value: string, maxBytes: number): string {
  let used = 0;
  let end = 0;
  for (const char of value) {
    const width = Buffer.byteLength(char, "utf8");
    if (used + width > maxBytes) break;
    used += width;
    end += char.length;
  }
  return value.slice(0, end);
}

function terminateProcessTree(child: ChildProcess, signalName: NodeJS.Signals): void {
  if (process.platform !== "win32" && child.pid) {
    try {
      process.kill(-child.pid, signalName);
      return;
    } catch {
      // 进程组刚好退出时退回直接终止子进程。
    }
  }
  try {
    child.kill(signalName);
  } catch {
    // 进程刚好退出。
  }
}

function execPassthroughRaw(p: NodeJS.ProcessEnv): string { return typeof p.MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH === "string" ? p.MAPR_BRIDGE_EXEC_ENV_PASSTHROUGH : ""; }
const BRIDGE_EXEC_BASE_ENV_KEYS = ["PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "TMPDIR"] as const;
const BRIDGE_EXEC_DENIED_RE = /^(?:XMTP_|HUB_|MAPR_[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|PRIVATE)[A-Z0-9_]*|.*(?:WALLET_KEY|DB_ENCRYPTION_KEY|PRIVATE_KEY))/i;
const BRIDGE_EXEC_ENV_NAME_RE = /^[A-Za-z_][A-Za-z0-9_]{0,127}$/;
const MAX_BRIDGE_EXEC_PASSTHROUGH = 32;

function bridgeExecKeyDenied(name: string, wakeKeyEnv?: string): boolean {
  name = name.toUpperCase();
  wakeKeyEnv = wakeKeyEnv?.toUpperCase();
  return name === wakeKeyEnv || BRIDGE_EXEC_DENIED_RE.test(name);
}
export function bridgeExecEnv(parent: NodeJS.ProcessEnv, wakeKeyEnv?: string, extra: NodeJS.ProcessEnv = {}): NodeJS.ProcessEnv {
  if (!parent || typeof parent !== "object") return { ...extra };
  const out: NodeJS.ProcessEnv = {};
  for (const key of BRIDGE_EXEC_BASE_ENV_KEYS) {
    const value = parent[key];
    if (typeof value === "string" && value) out[key] = value;
  }
  const requested = execPassthroughRaw(parent).split(/[,:;\s]+/).filter((name) => BRIDGE_EXEC_ENV_NAME_RE.test(name)).slice(0, MAX_BRIDGE_EXEC_PASSTHROUGH);
  for (const key of requested) {
    const value = parent[key];
    if (!bridgeExecKeyDenied(key, wakeKeyEnv) && typeof value === "string" && value) out[key] = value;
  }
  stripDangerousExecInjectVars(out);
  if (wakeKeyEnv) delete out[wakeKeyEnv.toUpperCase()];
  const merged: NodeJS.ProcessEnv = { ...out, ...extra };
  if (wakeKeyEnv) {
    const denied = wakeKeyEnv.toUpperCase();
    for (const key of Object.keys(merged)) {
      if (key.toUpperCase() === denied) delete merged[key];
    }
  }
  return merged;
}

const BRIDGE_EXEC_DANGEROUS_INJECT_RE = /^(?:LD_PRELOAD|LD_LIBRARY_PATH|DYLD_INSERT_LIBRARIES|DYLD_LIBRARY_PATH|NODE_OPTIONS|BASH_ENV|IFS)$/i;
function stripDangerousExecInjectVars(env: NodeJS.ProcessEnv): void {
  for (const key of Object.keys(env)) {
    if (BRIDGE_EXEC_DANGEROUS_INJECT_RE.test(key)) delete env[key];
  }
}

/** --exec 由本机操作者配置；群消息只通过 stdin 和两个显式环境变量传给子进程。 */
export function execReply(cmd: string, text: string, senderAddress: string, signal: AbortSignal, wakeKeyEnv?: string): Promise<string | null> {
  if (signal.aborted) return Promise.resolve(null);
  return new Promise((resolve) => {
    const env = bridgeExecEnv(process.env, wakeKeyEnv, { MAPR_MESSAGE: text, MAPR_SENDER_ADDRESS: senderAddress });
    const child = spawn("sh", ["-c", cmd], {
      env: Object.fromEntries(Object.entries(env).filter(([name]) => name !== wakeKeyEnv)),
      stdio: ["pipe", "pipe", "ignore"],
      detached: process.platform !== "win32",
    });
    const chunks: Buffer[] = [];
    let capturedBytes = 0;
    let settled = false;
    let killTimer: ReturnType<typeof setTimeout> | undefined;
    let terminationStarted = false;
    const finish = (value: string | null) => {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      if (killTimer) clearTimeout(killTimer);
      signal.removeEventListener("abort", terminate);
      resolve(value);
    };
    const terminate = () => {
      if (terminationStarted) return;
      terminationStarted = true;
      terminateProcessTree(child, "SIGTERM");
      killTimer = setTimeout(() => terminateProcessTree(child, "SIGKILL"), 100);
      killTimer.unref();
    };
    const timeout = setTimeout(terminate, EXEC_TIMEOUT_MS);
    signal.addEventListener("abort", terminate, { once: true });
    child.stdout?.on("data", (chunk: Buffer) => {
      const remaining = MAX_REPLY_BYTES + 1 - capturedBytes;
      if (remaining <= 0) return;
      const accepted = chunk.subarray(0, remaining);
      chunks.push(accepted);
      capturedBytes += accepted.length;
    });
    child.on("exit", () => terminateProcessTree(child, "SIGKILL"));
    child.on("error", () => finish(null));
    child.on("close", (code) => {
      const decoded = Buffer.concat(chunks).toString("utf8");
      const bounded = utf8PrefixByBytes(decoded, MAX_REPLY_BYTES).trim();
      finish(code === 0 ? bounded || null : null);
    });
    child.stdin?.on("error", () => {});
    child.stdin?.end(text);
  });
}

async function stopBridgeAgent(agent: BridgeAgent, timeoutMs: number, io: BridgeIO): Promise<void> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<"timeout">((resolve) => {
    timer = setTimeout(() => resolve("timeout"), timeoutMs);
    timer.unref();
  });
  const work = Promise.resolve().then(() => agent.stop()).then(
    () => "stopped" as const,
    () => "failed" as const,
  );
  const outcome = await Promise.race([work, timeout]);
  if (timer) clearTimeout(timer);
  if (outcome === "timeout") io.stderr("[bot-bridge] 停止 XMTP 客户端超时");
  if (outcome === "failed") io.stderr("[bot-bridge] 停止 XMTP 客户端失败");
}

async function boundedXmtpCall<T>(work: Promise<T>, timeoutMs: number, signal: AbortSignal): Promise<T> {
  return await new Promise<T>((resolve, reject) => {
    let settled = false;
    const finish = (complete: () => void) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal.removeEventListener("abort", onAbort);
      complete();
    };
    const onAbort = () => finish(() => reject(new Error("xmtp_call_aborted")));
    const timer = setTimeout(() => finish(() => reject(new Error("xmtp_call_timeout"))), timeoutMs);
    if (signal.aborted) {
      onAbort();
      return;
    }
    signal.addEventListener("abort", onAbort, { once: true });
    work.then(
      (value) => finish(() => resolve(value)),
      (error) => finish(() => reject(error)),
    );
  });
}

interface BridgeIO {
  stdout(message: string): void;
  stderr(message: string): void;
}

const consoleIO: BridgeIO = { stdout: (msg) => console.log(msg), stderr: (msg) => console.error(msg) };

interface BridgeDeps {
  fetchImpl?: typeof fetch;
  createAgent?: typeof createBridgeAgent;
  seatPollMs?: number;
  wakeTimeoutMs?: number;
  xmtpCallTimeoutMs?: number;
  agentStopTimeoutMs?: number;
  maxPendingEvents?: number;
  input?: NodeJS.ReadableStream;
  outboxRetryBaseDelayMs?: number;
  outboxRetryRandom?: () => number;
  outboxReadImpl?: typeof readOutboxTextBounded;
}

export async function runBridge(args: BridgeArgs, io: BridgeIO = consoleIO, deps: BridgeDeps = {}): Promise<void> {
  const fetchImpl = deps.fetchImpl ?? fetch;
  const xmtpCallTimeoutMs = deps.xmtpCallTimeoutMs ?? XMTP_CALL_TIMEOUT_MS;
  const agentStopTimeoutMs = deps.agentStopTimeoutMs ?? AGENT_STOP_TIMEOUT_MS;
  const maxPendingEvents = deps.maxPendingEvents ?? DEFAULT_MAX_PENDING_EVENTS;
  if (!Number.isFinite(xmtpCallTimeoutMs) || xmtpCallTimeoutMs <= 0) throw new BridgeUsageError("XMTP 调用超时必须为正数");
  if (xmtpCallTimeoutMs > 2_147_483_647) throw new BridgeUsageError("XMTP 调用超时必须为正数");
  if (!Number.isFinite(agentStopTimeoutMs) || agentStopTimeoutMs <= 0) throw new BridgeUsageError("XMTP 停止超时必须为正数");
  if (agentStopTimeoutMs > 2_147_483_647) throw new BridgeUsageError("XMTP 停止超时必须为正数");
  if (!Number.isInteger(maxPendingEvents) || maxPendingEvents < 1 || maxPendingEvents > 1024) {
    throw new BridgeUsageError("待处理群消息上限必须是 1 到 1024 的整数");
  }
  const output = io;
  io = {
    ...output,
    stdout: (message) => output.stdout(stripUnicodeControlText(message.replace(/\r?\n/g, "\\n"), { allowJoiners: true })),
  };
  const key = args.wakeKeyEnv ? process.env[args.wakeKeyEnv] : undefined;
  if (args.wakeKeyEnv && !key) throw new BridgeUsageError("唤醒密钥环境变量未设置或为空");

  const shutdown = new AbortController();
  const signal = shutdown.signal;
  const stop = () => shutdown.abort();
  const stopped = new Promise<undefined>((resolve) => {
    signal.addEventListener("abort", () => resolve(undefined), { once: true });
  });
  let activity: AbortController | undefined;
  let paused: boolean | undefined;
  let poller: CloudSeatPoller | undefined;
  let agent: BridgeAgent | undefined;
  let watcher: FSWatcher | undefined;
  let timer: ReturnType<typeof setInterval> | undefined;
  let stdin: readline.Interface | undefined;
  let streamRestarts: { stop: () => void } | undefined;

  process.on("SIGINT", stop);
  process.on("SIGTERM", stop);
  try {
    await ensurePrivateStateDir(args.stateDir);
    const seatFile = path.join(args.stateDir, "seat.json");
    const saved = await readState(seatFile);
    if (!saved && !args.invite && !args.group) throw new BridgeUsageError("需要 --invite、--group 或已保存的席位");
    if (saved && !await readState(path.join(args.stateDir, "identity.json"))) {
      throw new BridgeError("已保存席位缺少本机 XMTP 身份");
    }
    const id = await loadOrCreateIdentity(args.stateDir);
    const account = privateKeyToAccount(id.walletKey);
    const address = account.address.toLowerCase();
    let seat: BridgeSeat | undefined;
    let groupId = args.group;
    if (saved) {
      const origin = typeof saved.hub_origin === "string" ? hubOrigin(saved.hub_origin) : args.hub;
      seat = parseSeat(saved, origin, address);
      if (!seat) throw new BridgeError("已保存席位凭证不完整");
      if ((args.hubOverride && args.hub !== origin) ||
          (args.inviteRoom && args.inviteRoom !== seat.room_id) ||
          (typeof saved.xmtp_address === "string" && saved.xmtp_address.toLowerCase() !== address)) {
        throw new BridgeError("已保存席位与当前 Hub、房间或 XMTP 身份不匹配，请指定其他 --state-dir");
      }
      // 已登记席位始终使用 Hub 绑定的群，防止状态目录被用于另一个群。
      groupId = undefined;
    } else if (!groupId && args.invite) {
      const registered = await registerInvite(args, args.invite, account, address, fetchImpl, signal, io);
      seat = registered.seat;
      groupId = registered.groupId;
      await writeJsonSecure(seatFile, seat);
      io.stdout("[bot-bridge] 云端席位注册成功");
    }
    signal.throwIfAborted();

    if (seat) {
      const currentSeat = seat;
      poller = startCloudSeatPolling({
        hubOrigin: currentSeat.hub_origin,
        seatId: currentSeat.seat_id,
        agentToken: currentSeat.agent_token,
        fetchImpl,
        intervalMs: deps.seatPollMs,
        renewToken: true,
        onToken: async (token) => {
          if (token === currentSeat.agent_token) return;
          await writeJsonSecure(seatFile, { ...currentSeat, agent_token: token });
          currentSeat.agent_token = token;
        },
        onPaused: (next) => {
          if (next) {
            io.stdout("[bot-bridge] 房主已暂停席位");
            activity?.abort();
            activity = undefined;
          } else {
            if (paused) io.stdout("[bot-bridge] 房主已恢复席位");
            if (paused !== false || !activity) activity = new AbortController();
          }
          paused = next;
        },
        onRemoved: () => {
          io.stdout("[bot-bridge] 席位已被移除，退群自停");
          stop();
        },
      });
      await poller.checkNow();
      signal.throwIfAborted();
      if (!groupId) io.stdout("[bot-bridge] 等待房主绑定加密群");
      const deadline = Date.now() + GROUP_WAIT_MS;
      while (!groupId) {
        const result = await joinHubCall(fetchImpl, currentSeat.hub_origin,
          `/api/v1/rooms/${encodeURIComponent(currentSeat.room_id)}`, {
            method: "GET",
            headers: { Authorization: `Bearer ${currentSeat.agent_token}` },
          }, signal);
        if (result.status === 200) {
          const candidate = jsonObject(result.body?.room).xmtp_group_id;
          if (candidate !== undefined && candidate !== null &&
              (typeof candidate !== "string" || (candidate !== "" && !isXmtpGroupId(candidate)))) {
            throw new BridgeError("Hub 返回的加密群 ID 无效");
          }
          if (typeof candidate === "string" && candidate) groupId = candidate;
        }
        if (groupId) break;
        if (Date.now() >= deadline) throw new BridgeError("等待房主绑定加密群超时（30 分钟）");
        await sleep(args.pollMs, undefined, { signal });
        await poller.checkNow();
        signal.throwIfAborted();
      }
    } else {
      activity = new AbortController();
    }
    if (!groupId) throw new BridgeError("缺少加密群 ID");
    if (args.group && args.group !== groupId) throw new BridgeError("--group 与已保存席位的加密群不匹配");
    const roomGroup = groupId;

    const mailboxDir = path.join(args.stateDir, "mailbox");
    const outboxDir = path.join(mailboxDir, "outbox");
    const sentDir = path.join(mailboxDir, "sent");
    const inboundFile = path.join(mailboxDir, "inbound.jsonl");
    await mkdir(outboxDir, { recursive: true, mode: 0o700 });
    await mkdir(sentDir, { recursive: true, mode: 0o700 });
    signal.throwIfAborted();

    io.stdout(`[bot-bridge] 加密群已就绪，连接 XMTP（地址 ${address}）`);
    const client = await Promise.race([
      (deps.createAgent ?? createBridgeAgent)(id, args).then(async (created) => {
        if (signal.aborted) {
          await created.stop().catch(() => {});
          return;
        }
        agent = created;
        return created;
      }),
      stopped,
    ]);
    if (!client) return;
    const restarts = createStreamRestartSupervisor({
      start: () => client.start(),
      stop: () => client.stop(),
      isStopped: () => signal.aborted,
      onStopFailure: () => io.stderr("XMTP 旧流停止失败，已推迟重启"),
      onStarted: () => {
        void client.syncGroup(roomGroup).catch(() => {});
      },
    });
    streamRestarts = restarts;
    client.onStreamError?.(() => void restarts.noteStreamError());
    const groupDeadline = Date.now() + GROUP_WAIT_MS;
    let hinted = false;
    while (!await Promise.race([client.syncGroup(roomGroup).catch(() => false), stopped])) {
      signal.throwIfAborted();
      if (!hinted) {
        io.stdout("[bot-bridge] 等待房主把我拉进加密群");
        hinted = true;
      }
      if (Date.now() >= groupDeadline) throw new BridgeError("等待加入加密群超时（30 分钟）");
      await sleep(args.pollMs, undefined, { signal });
    }
    signal.throwIfAborted();

    const send = async (text: string, active: AbortSignal): Promise<void> => {
      const body = text.trim();
      if (!body || active.aborted || signal.aborted) return;
      const sendSignal = AbortSignal.any([active, signal]);
      const usable = await boundedXmtpCall(client.syncGroup(roomGroup), xmtpCallTimeoutMs, sendSignal);
      if (!usable) {
        io.stderr("[bot-bridge] 加密群已失效或被移出，停止桥接");
        stop();
        throw new BridgeError("群会话不可用");
      }
      sendSignal.throwIfAborted();
      await boundedXmtpCall(client.sendText(roomGroup, body, sendSignal), xmtpCallTimeoutMs, sendSignal);
    };

    const inboundDedupe = new InboundMessageDedupe();
    const processInboundText = async (ctx: BridgeTextEvent): Promise<void> => {
      const active = activity?.signal;
      if (!active || signal.aborted || ctx.conversation?.id !== roomGroup) return;
      if (!inboundDedupe.firstSeen(ctx.message?.id)) return; // 流重连重投——幂等收口
      try {
        const sender = (await ctx.getSenderAddress?.())?.toLowerCase();
        if (!sender || sender === address || active.aborted || signal.aborted) return;
        const content = ctx.message?.content;
        const wireText = typeof content === "string" ? content : jsonObject(content).text;
        if (typeof wireText !== "string") return;
        const text = roomTextForProcessing(wireText).text;
        if (!text.trim()) return;
        const ts = validSentAtIso(ctx.message?.sentAt);
        const frame = trustFrame(text, { sender, role: "unknown", roomId: seat?.room_id || roomGroup, sentAt: ts });
        const frameBytes = Buffer.byteLength(frame, "utf8");
        const persistedFrame = frameBytes <= 32 * 1024 ? frame : `[omitted ${frameBytes}-byte inbound frame]`;
        await appendFile(inboundFile, formatInboundLine(sender, persistedFrame, ts) + "\n");
        if (active.aborted || signal.aborted) return;
        io.stdout(`<<< ${sender}: ${frame}`);
        if (args.wakeUrl) {
          const headers = new Headers({ "Content-Type": "application/json" });
          try {
            if (key) {
              headers.set("Authorization", `Bearer ${key}`);
              headers.set("X-Automation-Key", key);
            }
            const response = await fetchImpl(args.wakeUrl, {
              method: "POST",
              headers,
              body: JSON.stringify({
                event: "mapr.message", name: args.name, room_group_id: roomGroup,
                sender, text: frame, ts, inbound_file: inboundFile, outbox_dir: outboxDir,
              }),
              redirect: "error",
              signal: AbortSignal.any([active, signal, AbortSignal.timeout(deps.wakeTimeoutMs ?? WAKE_TIMEOUT_MS)]),
            });
            await response.body?.cancel();
            if (!response.ok) io.stderr(`[bot-bridge] 唤醒请求失败（HTTP ${response.status}）`);
          } catch {
            if (!active.aborted && !signal.aborted) io.stderr("[bot-bridge] 唤醒请求失败或超时");
          }
        }
        if (args.exec && !active.aborted && !signal.aborted) {
          const reply = await execReply(args.exec, frame, sender, AbortSignal.any([active, signal]), args.wakeKeyEnv);
          if (reply) await send(reply, active);
        }
      } catch {
        if (!active.aborted && !signal.aborted) io.stderr("[bot-bridge] 处理群消息失败");
      }
    };

    const pendingInbound: { ctx: BridgeTextEvent; done: () => void }[] = [];
    let inboundActive = false;
    let droppedInbound = 0;
    const pumpInbound = () => {
      if (inboundActive) return;
      const next = pendingInbound.shift();
      if (!next) {
        if (droppedInbound > 0) {
          io.stderr(`[bot-bridge] 群消息待处理队列已满，已丢弃 ${droppedInbound} 条`);
          droppedInbound = 0;
        }
        return;
      }
      inboundActive = true;
      void processInboundText(next.ctx)
        .catch(() => {
          if (!signal.aborted) io.stderr("[bot-bridge] 处理群消息失败");
        })
        .finally(() => {
          inboundActive = false;
          next.done();
          pumpInbound();
        });
    };
    client.onText((ctx) => new Promise<void>((resolve) => {
      if (signal.aborted || pendingInbound.length >= maxPendingEvents) {
        droppedInbound += 1;
        resolve();
        return;
      }
      pendingInbound.push({ ctx, done: resolve });
      pumpInbound();
    }));
    await Promise.race([client.start(), stopped]);
    signal.throwIfAborted();
    io.stdout(`[bot-bridge] 已进群 ${roomGroup}，开始收发`);

    let flushing = false;
    let pendingArchive: string | undefined;
    const archiveDelivered = async () => {
      if (!pendingArchive) return;
      const src = pendingArchive;
      try {
        await rename(src, path.join(sentDir, outboxArtifactName(path.basename(src), { prefix: `${Date.now()}-` })));
      } catch (error) {
        if (errnoCode(error) !== "ENOENT") throw error;
        // A missing archive directory is retryable while the delivered source still exists.
        const entry = await lstat(src).catch((statError) => {
          if (errnoCode(statError) !== "ENOENT") throw statError;
          return null;
        });
        if (entry) throw error;
      }
      pendingArchive = undefined;
    };
    const outboxRetry = new OutboxRetryPolicy({
      baseDelayMs: deps.outboxRetryBaseDelayMs,
      random: deps.outboxRetryRandom,
    });
    const flushOutbox = async () => {
      const active = activity?.signal;
      if (flushing || !active || signal.aborted || !outboxRetry.canRun()) return;
      flushing = true;
      let failed = false;
      const rejectUtf8 = async (src: string) => {
        const file = outboxArtifactStem(path.basename(src), 32);
        const rejected = path.join(outboxDir, `${file}.${Date.now()}-${process.pid}.rejected`);
        await rename(src, rejected);
        io.stderr("[bot-bridge] 发件箱消息不是有效 UTF-8，已隔离");
      };
      try {
        await archiveDelivered();
        const outbox = await opendir(outboxDir);
        try {
          for await (const dirent of outbox) {
            if (active.aborted || signal.aborted) break;
            if (!dirent.isFile() || !dirent.name.endsWith(".txt")) continue;
            const rawFile = dirent.name;
            const file = outboxArtifactStem(rawFile, 32);
            const src = path.join(outboxDir, rawFile);
            let text: string;
            try {
              const read = deps.outboxReadImpl
                ? await deps.outboxReadImpl(src, MAX_REPLY_BYTES)
                : await readOutboxTextBounded(src, MAX_REPLY_BYTES);
              if (read.status === "invalid_utf8") { await rejectUtf8(src); continue; }
              if (read.status === "too_large") {
                const rejected = path.join(outboxDir, `${file}.${Date.now()}-${process.pid}.rejected`);
                await rename(src, rejected);
                io.stderr("[bot-bridge] 发件箱消息超限，已隔离");
                continue;
              }
              text = read.text;
            } catch {
              failed = true;
              if (!signal.aborted) io.stderr("[bot-bridge] 读取发件箱失败");
              continue;
            }
            if (active.aborted || signal.aborted) break;
            try {
              await send(text, active);
              pendingArchive = src;
              await rename(src, path.join(sentDir, sentName(rawFile)));
              pendingArchive = undefined;
            } catch {
              failed = true;
              if (!active.aborted && !signal.aborted) io.stderr("[bot-bridge] 发送发件箱消息失败");
              break;
            }
          }
        } finally {
          await outbox.close().catch(() => {});
        }
        await pruneSentMessages(sentDir).catch(() => {});
        await pruneRejectedOutboxArtifacts(outboxDir).catch(() => {});
      } catch {
        failed = true;
        if (!signal.aborted) io.stderr("[bot-bridge] 读取发件箱失败");
      } finally {
        if (failed) outboxRetry.failure();
        else if (!signal.aborted && !(active?.aborted)) outboxRetry.success();
        flushing = false;
      }
    };
    watcher = watch(outboxDir, () => void flushOutbox());
    watcher.on("error", () => io.stderr("[bot-bridge] 发件箱文件监视失败"));
    timer = setInterval(() => void flushOutbox(), 1500);
    void flushOutbox();
    stdin = readline.createInterface({ input: deps.input ?? process.stdin });
    stdin.on("line", (line) => {
      const active = activity?.signal;
      if (active) void send(line, active).catch(() => {
        if (!active.aborted && !signal.aborted) io.stderr("[bot-bridge] 发送失败");
      });
    });
    io.stdout(`[bot-bridge] 发消息：往 ${outboxDir} 写入 .txt 文件，或直接往 stdin 打一行`);
    io.stdout(`[bot-bridge] 收消息：${inboundFile} 或 stdout（<<< 前缀）`);
    await stopped;
  } catch (error) {
    if (!signal.aborted) throw error;
  } finally {
    stop();
    activity?.abort();
    poller?.stop();
    watcher?.close();
    clearInterval(timer);
    stdin?.close();
    process.off("SIGINT", stop);
    process.off("SIGTERM", stop);
    streamRestarts?.stop();
    if (agent) await stopBridgeAgent(agent, agentStopTimeoutMs, io);
  }
}

export async function runBridgeCommand(argv: string[], io: BridgeIO = consoleIO): Promise<number> {
  if (argv.length === 1 && (argv[0] === "--help" || argv[0] === "-h")) {
    io.stdout(USAGE);
    return 0;
  }
  try {
    await runBridge(parseBridgeArgs(argv), io);
    return 0;
  } catch (error) {
    io.stderr(`[bot-bridge] ${error instanceof BridgeError ? error.message : "桥接运行失败"}`);
    if (error instanceof BridgeUsageError) {
      io.stderr(USAGE);
      return 2;
    }
    return 1;
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  void runBridgeCommand(process.argv.slice(2)).then((code) => {
    process.exitCode = code;
  });
}
