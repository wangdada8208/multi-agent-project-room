import { spawn } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { access, chmod, constants as fsConstants, lstat, mkdir, readdir, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { memberAccess, type MemberAccess } from "../capabilities.ts";
import { ConsentQueue } from "../consentQueue.ts";
import type { EngineConfig, ReplyEngine } from "../engines/types.ts";
import { readStateFileNoFollow, writeJsonSecure } from "../secureFile.ts";
import { closeResponseBody } from "../hubHttp.ts";
import { redactSensitiveText } from "../diagnostics.ts";
import { isAllowedHttpsOrLoopbackHttpUrl } from "../engines/httpUrlPolicy.ts";
import { hasUnicodeControlText, strictIsoTimestampMs } from "../textBoundary.ts";
import { MAX_HUB_ROOM_SETTINGS_BYTES, normalizeHubRoomSettings } from "../rulesEngine.ts";
import { HubError } from "./hubError.ts";
import { createHubClient, createSeatLease, SEAT_POLL_INTERVAL_MS, type HubClient, type LeaseState } from "./hubClient.ts";
import {
  defaultAssistantDetectDeps,
  detectAssistants,
  formatDetectedAssistantsForCli,
  type AssistantDetectDeps,
} from "./detectedAssistants.ts";
import {
  defaultAssistantDiscoveryDeps,
  discoverAssistants,
  type AssistantDiscoveryDeps,
} from "./discoverAssistants.ts";
import { syncSeatActivityToHub, type ActivitySyncProgress } from "./activitySync.ts";
import { createAgentScanCache } from "./agentScanCache.ts";
import { defaultInstallDir, resolveInstallArtifact } from "./pairingInstall.ts";
import { normalizeDisplayName } from "./displayName.ts";
import { defaultDetectDeps, detectLocalAgents, type DetectDeps } from "./knownAgents.ts";
import { createAgentIntegrationService } from "./agentIntegrations.ts";
import { serializedSeatLifecycle } from "./seatLifecycleLock.ts";
import {
  createSeatStore,
  createSeatSupervisor,
  SEAT_ID_RE,
  type SeatStore,
  type SeatSupervisor,
} from "./seats.ts";
import {
  createHelperServer,
  HelperHttpError,
  HELPER_BIND,
  HELPER_PORT,
  type AgentTestResult,
  type HelperServerDeps,
} from "./server.ts";
import type { HeartbeatRoom, HelperConfig, LocalAgent, ManualAgent, SeatRecord } from "./types.ts";
import { createWorkStateReporter, type WorkStateReporter } from "./workStateReporter.ts";
import {
  createWorkstreamHeartbeatReporter,
  type WorkstreamHeartbeatReporter,
} from "./workstreamHeartbeatReporter.ts";

/**
 * `mapr up` 的入口：一条命令启动本机助手。
 *
 *   npx -y <包名或仓库地址> up --hub https://hub.wangdada8208.xyz [--pair <配对码>]
 *
 * 启动顺序：
 * 1. 读 ~/.mapr/helper.json；没有且给了 --pair 时立即配对；都没有就以「未配对」状态启动，
 *    本机页面会提示去网站拿配对码。
 * 2. 探测本机 Agent。
 * 3. 在 127.0.0.1:8790 启动本机接口（端口被占用时报错退出，不换端口，因为网站只认 8790）。
 * 4. 恢复所有未被吊销的席位进程。
 * 5. 每 30 秒向 Hub 发心跳；Hub 返回 revoked=true 时停止全部席位并删除 helper.json 中的令牌。
 * 6. 首次启动时用系统默认浏览器打开 http://127.0.0.1:8790/。
 * SIGINT/SIGTERM：停止全部席位进程后退出。
 */
export interface UpOptions {
  hubOrigin: string;
  pairCode?: string;
  rootDir: string;
  openBrowser: boolean;
  access?: MemberAccess;
}

export interface HelperRuntimeOptions {
  hubOrigin: string;
  pairCode?: string;
  rootDir: string;
  access?: MemberAccess;
  detectDeps?: DetectDeps;
  /** 测试注入：个人代理配置写入所使用的用户主目录。 */
  homeDir?: string;
  assistantDetectDeps?: AssistantDetectDeps;
  assistantDiscoveryDeps?: AssistantDiscoveryDeps;
  fetchImpl?: typeof fetch;
  platform?: NodeJS.Platform;
  checkExecutable?: (filePath: string) => Promise<boolean>;
  hubClientFactory?: (origin: string, token: string | null) => HubClient;
  /** 测试注入：默认由本模块创建真实进程管理器。 */
  supervisor?: SeatSupervisor;
}

export interface HelperRuntime {
  deps: HelperServerDeps;
  store: SeatStore;
  supervisor: SeatSupervisor;
  heartbeat: () => Promise<void>;
  leaseState: () => LeaseState;
  stopHubRequests: () => void;
  workStateReporter: WorkStateReporter;
  workstreamHeartbeatReporter: WorkstreamHeartbeatReporter;
}

export const DEFAULT_HUB_ORIGIN = "https://hub.wangdada8208.xyz";
const TOKEN_REFRESH_MARGIN_MS = 10 * 60_000;
/** 成员进程单次回复的默认超时，与 engines/index.ts 的 DEFAULT_TIMEOUT_MS 一致。 */
const ENGINE_TIMEOUT_MS = 120_000;
/** 连通性测试探针超时（15 秒）。 */
const TEST_PROBE_TIMEOUT_MS = 15_000;
const HELPER_JSON_MAX_BYTES = 64 * 1024;
/** 版本号写死在这里而不是读 package.json：发布包可能不含完整 package.json。 */
const HELPER_VERSION = "0.1.0";
/** 房间元数据本机副本的文件名，位于 <rootDir>/seats/<seatId>/state/ 下。 */
export const ROOM_SETTINGS_FILENAME = "hub-room-settings.json";

function tokenNeedsRenewal(token: string): boolean {
  const [, payload] = token.split(".");
  if (!payload) return false;
  try {
    const claims: unknown = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
    return Boolean(claims && typeof claims === "object" && "exp" in claims && typeof claims.exp === "number" &&
      claims.exp * 1000 <= Date.now() + TOKEN_REFRESH_MARGIN_MS);
  } catch {
    return false;
  }
}

/**
 * 把心跳下发的房间安全元数据写进每个本机席位的 state 目录。
 * 只在 settings_version 严格前进时重写（防止旧心跳回滚）；
 * 经 secureFile.ts 原子落盘（0600）。数据始终是建议性质，本机规则优先。
 */
async function syncRoomSettings(rootDir: string, store: SeatStore, rooms: HeartbeatRoom[]): Promise<void> {
  if (rooms.length === 0) return;
  const seats = await store.list();
  for (const room of rooms) {
    if (!room || typeof room.id !== "string" || !Number.isInteger(room.settings_version) || room.settings_version < 0 || room.settings_version > 2147483647) continue;
    for (const seat of seats) {
      if (seat.roomId !== room.id || !SEAT_ID_RE.test(seat.seatId)) continue;
      const file = path.join(rootDir, "seats", seat.seatId, "state", ROOM_SETTINGS_FILENAME);
      const currentVersion = await readRoomSettingsVersion(file);
      if (currentVersion >= room.settings_version) continue;
      try {
        await writeJsonSecure(file, boundedRoomSettingsPayload(room.settings_version, room.settings_json));
      } catch (error) {
        console.warn(`[helper] room settings sync failed for seat ${seat.seatId}: ${messageOf(error)}`);
      }
    }
  }
}

export async function readRoomSettingsVersion(file: string): Promise<number> {
  try {
    const text = await readStateFileNoFollow(file, "hub room settings", MAX_HUB_ROOM_SETTINGS_BYTES, { requirePrivate: true });
    if (text === null) return -1;
    const current: unknown = JSON.parse(text);
    if (current && typeof current === "object" && "settings_version" in current &&
        typeof current.settings_version === "number" && Number.isInteger(current.settings_version) &&
        current.settings_version >= 0 && current.settings_version <= 2147483647) {
      return current.settings_version;
    }
  } catch {
    // Missing or unreadable settings are fetched on the next heartbeat.
  }
  return -1;
}

function normalizeHubOrigin(raw: string, reason = "invalid_hub_origin"): string {
  if (typeof raw !== "string") throw new Error(reason);
  const trimmed = raw.trim();
  if (hasUnicodeControlText(trimmed)) throw new Error(reason);
  if (!/^https?:\/\/[^\/?#\s]+\/?$/i.test(trimmed)) throw new Error(reason);
  if (trimmed.includes("\\")) throw new Error(reason);
  let url: URL;
  try {
    url = new URL(trimmed.endsWith("/") ? trimmed.slice(0, -1) : trimmed);
  } catch {
    throw new Error(reason);
  }
  if (url.username || url.password || url.pathname !== "/" || url.search || url.hash) throw new Error(reason);
  return url.origin;
}

export function parseUpArgs(flags: Record<string, string>, env: NodeJS.ProcessEnv, homeDir: string): UpOptions {
  const hubOrigin = normalizeHubOrigin(flags.hub || env.MAPR_HUB_ORIGIN || DEFAULT_HUB_ORIGIN, "--hub must be an http(s) origin");  const pairCode = (flags.pair || "").trim() || undefined;
  if (pairCode && hasUnicodeControlText(pairCode)) throw new Error("invalid_pair_code");
  const rootDir = (flags.dir || env.MAPR_DIR || path.join(homeDir, ".mapr")).trim();
  if (!rootDir || hasUnicodeControlText(rootDir)) throw new Error("invalid_root_dir");
  const openBrowser = flags["no-browser"] === undefined && flags.browser !== "false";
  const caps = flags.cap ?? env.MAPR_CAPS;
  const mode = flags.mode ?? env.MAPR_RESPONSE_MODE;
  return { hubOrigin, pairCode, rootDir, openBrowser,
    ...(caps !== undefined || mode !== undefined ? { access: memberAccess(caps, mode) } : {}) };
}

function secretFileFor(rootDir: string, agentKey: string): string {
  // key 里带 "manual:" 前缀，':' 在 Windows 文件名里非法，统一替换成 '-'。
  return path.join(rootDir, "agents", `${agentKey.replace(/[^A-Za-z0-9-]/g, "-")}.secret`);
}

/** ~/.mapr 下凡是带密钥的文件都遵守同一套权限：文件 0600、目录 0700（S5）。 */
async function readJsonSecure(file: string, maxBytes = HELPER_JSON_MAX_BYTES): Promise<unknown | null> {
  let st;
  try {
    st = await lstat(file);
  } catch {
    return null;
  }
  if (st.isSymbolicLink()) throw new Error("helper_config_symlink_unsafe");
  if (!st.isFile()) return null;
  if (st.mode & 0o077) throw new Error("helper_config_unsafe_permissions");
  let text: string | null;
  try {
    text = await readStateFileNoFollow(file, "helper config", maxBytes, { requirePrivate: true });
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    if (message.includes("symlink")) throw new Error("helper_config_symlink_unsafe");
    if (message.includes("permissions")) throw new Error("helper_config_unsafe_permissions");
    if (message.includes("too large") || message.includes("not a regular file")) throw new Error("helper_config_malformed");
    throw error;
  }
  if (text === null) return null;
  try {
    return JSON.parse(text);
  } catch {
    throw new Error("helper_config_malformed");
  }
}

function roomSettingsStorageBytes(payload: unknown): number {
  return Buffer.byteLength(`${JSON.stringify(payload, null, 2)}\n`, "utf8");
}

/**
 * 心跳里的 settings_json 是跨边界数据。小副本原样保留；超出本地读取上限时，
 * 只保留成员实际消费的规范化安全字段，仍装不下就以 null 失败关闭。
 */
function normalizedRoomSettingsProjection(settingsVersion: number, settingsJson: unknown): Record<string, unknown> | null {
  if (!settingsJson || typeof settingsJson !== "object" || Array.isArray(settingsJson)) return null;
  const normalized = normalizeHubRoomSettings({ settings_version: settingsVersion, settings_json: settingsJson });
  if (!normalized) return null;
  const source = settingsJson as Record<string, unknown>;
  const projected: Record<string, unknown> = {};
  if (normalized.templateKey !== undefined) projected.template_key = normalized.templateKey;
  if (source.house_rules && typeof source.house_rules === "object" && !Array.isArray(source.house_rules)) {
    const sourceRules = source.house_rules as Record<string, unknown>;
    const rules: Record<string, unknown> = {};
    if ("scopes" in sourceRules) rules.scopes = normalized.houseRules.scopes;
    if ("notes" in sourceRules) rules.notes = normalized.houseRules.notes;
    projected.house_rules = rules;
  }
  if (normalized.teamConfigMarkdown !== undefined) projected.team_config_markdown = normalized.teamConfigMarkdown;
  if (normalized.defaultMaxRounds !== undefined) projected.default_max_rounds = normalized.defaultMaxRounds;
  return Object.keys(projected).length > 0 ? projected : null;
}

function boundedRoomSettingsPayload(settingsVersion: number, settingsJson: Record<string, unknown> | null): {
  settings_version: number;
  settings_json: Record<string, unknown> | null;
} {
  const verbatim = { settings_version: settingsVersion, settings_json: settingsJson ?? null };
  if (roomSettingsStorageBytes(verbatim) <= MAX_HUB_ROOM_SETTINGS_BYTES) return verbatim;
  const projected = normalizedRoomSettingsProjection(settingsVersion, settingsJson);
  const bounded = { settings_version: settingsVersion, settings_json: projected };
  if (roomSettingsStorageBytes(bounded) <= MAX_HUB_ROOM_SETTINGS_BYTES) return bounded;
  return { settings_version: settingsVersion, settings_json: null };
}

/**
 * helper 启动时恢复席位进程。显式暂停（pausedAt 非空）的席位保持停止：
 * 「暂停」语义是保留数据但进程不跑，重启机器或 helper 也不应把它拉起来。
 */
export async function restoreSeats(
  store: SeatStore,
  supervisor: SeatSupervisor,
  log: (msg: string) => void = (m) => console.error(m)
): Promise<void> {
  let seats: SeatRecord[];
  try {
    seats = await store.list();
  } catch {
    log("[helper] seat records are unreadable; leaving seats stopped");
    return;
  }
  for (const seat of seats) {
    if (seat.pausedAt) {
      log(`[helper] seat ${seat.seatId} is paused; leaving stopped`);
      continue;
    }
    try {
      await supervisor.start(seat.seatId);
    } catch (err) {
      // 单个席位起不来不阻塞其余席位；状态在 views() 里如实可见。
      log(`[helper] seat ${seat.seatId} failed to start: ${scrubSecrets(messageOf(err), [
        seat.agentToken,
        seat.xmtpWalletKey,
        seat.xmtpDbEncryptionKey,
      ])}`);
    }
  }
}

async function storedSeatIds(rootDir: string): Promise<string[]> {
  try {
    return (await readdir(path.join(rootDir, "seats"), { withFileTypes: true }))
      .filter((entry) => entry.isDirectory() && SEAT_ID_RE.test(entry.name))
      .map((entry) => entry.name)
      .sort();
  } catch {
    return [];
  }
}

function boundedConfigText(value: unknown, maxLength: number, allowEmpty = false): value is string {
  if (typeof value === "string" && hasUnicodeControlText(value)) return false;
  return typeof value === "string" && (allowEmpty || value.length > 0) && value.length <= maxLength && !/[\u0000-\u001f\u007f]/.test(value);
}

function hasMagicObjectKey(value: object): boolean {
  return ["__proto__", "constructor", "prototype"].some((key) => Object.prototype.hasOwnProperty.call(value, key));
}

function validManualAgent(value: unknown): value is ManualAgent {
  if (!value || typeof value !== "object" || Array.isArray(value) || hasMagicObjectKey(value)) return false;
  const input = value as Record<string, unknown>;
  const allowed = new Set(["key", "kind", "displayName", "baseUrl", "model", "url"]);
  if (Object.keys(input).some((key) => !allowed.has(key))) return false;
  if (!/^manual:[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/.test(typeof input.key === "string" ? input.key : "")) return false;
  if (input.kind !== "openai-compatible" && input.kind !== "webhook") return false;
  if (!boundedConfigText(input.displayName, 64)) return false;
  if (input.kind === "openai-compatible") {
    return boundedConfigText(input.baseUrl, 2048) && boundedConfigText(input.model, 256) &&
      isAllowedHttpsOrLoopbackHttpUrl(input.baseUrl) && input.url === undefined;
  }
  return boundedConfigText(input.url, 2048) && isAllowedHttpsOrLoopbackHttpUrl(input.url) &&
    input.baseUrl === undefined && input.model === undefined;
}

function validateHelperConfig(raw: unknown): HelperConfig {
  if (!raw || typeof raw !== "object" || Array.isArray(raw) || hasMagicObjectKey(raw)) throw new Error("helper_config_malformed");
  const c = raw as Record<string, unknown>;
  if (!boundedConfigText(c.helperId, 256, true) || !boundedConfigText(c.helperToken, 4096, true) ||
      !boundedConfigText(c.hubOrigin, 2048) || !boundedConfigText(c.deviceName, 256) ||
      !boundedConfigText(c.ownerUserId, 256) || !boundedConfigText(c.ownerDisplayName, 256) ||
      !Array.isArray(c.manualAgents) || c.manualAgents.length > 64 || !c.manualAgents.every(validManualAgent)) {
    throw new Error("helper_config_malformed");
  }
  c.hubOrigin = normalizeHubOrigin(c.hubOrigin, "helper_config_malformed");
  return {
    hubOrigin: c.hubOrigin as string,
    helperId: c.helperId,
    helperToken: c.helperToken,
    deviceName: c.deviceName,
    ownerUserId: c.ownerUserId,
    ownerDisplayName: c.ownerDisplayName,
    manualAgents: c.manualAgents,
  };
}

function messageOf(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  return redactSensitiveText(raw).replace(/[\u0000-\u001f\u007f]+/g, " ").trim().slice(0, 500);
}

function scrubSecrets(text: string, secrets: readonly string[]): string {
  let out = text;
  for (const s of secrets) {
    if (s && s.length >= 3) {
      out = out.split(s).join("[REDACTED]");
    }
  }
  out = out.replace(/Bearer\s+[^\s"']+/gi, "Bearer [REDACTED]");
  return out;
}

async function defaultCheckExecutable(filePath: string): Promise<boolean> {
  try {
    await access(filePath, fsConstants.X_OK);
    return true;
  } catch {
    return false;
  }
}

/** 打开系统默认浏览器；失败不致命（无图形界面的机器上 xdg-open 会报错）。 */
function openBrowser(url: string): void {
  try {
    const cmd = process.platform === "darwin" ? "open" : process.platform === "win32" ? "cmd" : "xdg-open";
    const args = process.platform === "win32" ? ["/c", "start", "", url] : [url];
    const child = spawn(cmd, args, { detached: true, stdio: "ignore" });
    child.on("error", () => {});
    child.unref();
  } catch {
    // 打不开浏览器只是少了一次便利跳转，不影响助手本身。
  }
}

export async function createHelperRuntime(options: HelperRuntimeOptions): Promise<HelperRuntime> {
  const rootDir = options.rootDir;
  const runtimePlatform = options.platform ?? process.platform;
  const fetchImpl = options.fetchImpl ?? fetch;
  const lifetime = new AbortController();
  const newDeviceLease = () => createSeatLease({
    onState: (state) => console.info(`[helper] authorization lease: ${state}`),
  });
  let deviceLease = newDeviceLease();
  const isExecutable = options.checkExecutable ?? defaultCheckExecutable;
  const makeHub = async (origin: string, token: string | null): Promise<HubClient> => {
    if (options.hubClientFactory) return options.hubClientFactory(origin, token);
    return createHubClient(origin, token, fetchImpl, lifetime.signal);
  };

  await mkdir(rootDir, { recursive: true, mode: 0o700 });
  await chmod(rootDir, 0o700);

  // ── 1. 配置与配对 ──
  const configPath = path.join(rootDir, "helper.json");
  let config: HelperConfig | null = null;
  const raw = await readJsonSecure(configPath);
  if (raw !== null) config = validateHelperConfig(raw);

  let hub: HubClient | null = config?.helperToken ? await makeHub(config.hubOrigin, config.helperToken) : null;
  const homeDir = options.homeDir ?? os.homedir();
  const detectDeps = options.detectDeps ?? defaultDetectDeps(homeDir);
  const agentScanCache = createAgentScanCache({
    scan: () => detectLocalAgents(detectDeps, config),
    onScan: (event) => {
      console.log(
        `[helper] agent-scan status=${event.status} generation=${event.generation} ` +
          `duration_ms=${Math.round(event.durationMs)} agents=${event.agentCount ?? 0}`
      );
    },
  });
  const agents = (): Promise<LocalAgent[]> => agentScanCache.read();
  const rescan = (): Promise<LocalAgent[]> => agentScanCache.refresh();

  const writeConfig = async (cfg: HelperConfig): Promise<void> => {
    await writeJsonSecure(configPath, cfg);
    config = cfg;
    agentScanCache.invalidate();
  };

  const pairDeviceLabelSlot: { value?: string } = { value: undefined };
  const doPair = async (code: string): Promise<HelperConfig> => {
    const deviceLabel = pairDeviceLabelSlot.value;
    pairDeviceLabelSlot.value = undefined;
    // 配对这一步本身不带令牌：配对码就是授权。device_label（Wave 133D P0-4）是用户给
    // 这台电脑起的白话名：落入既有 deviceName 列（helper.json），同时作为 Hub 侧
    // device_name 上报；未传则沿用主机名。
    const deviceName = deviceLabel?.trim() ? deviceLabel.trim() : os.hostname() || "mapr-helper";
    const res = await (await makeHub(options.hubOrigin, null)).pair(
      code,
      deviceName,
      runtimePlatform
    );
    const next: HelperConfig = {
      hubOrigin: options.hubOrigin,
      helperId: res.helper_id,
      helperToken: res.helper_token,
      deviceName,
      ownerUserId: res.owner_user_id,
      ownerDisplayName: res.owner_display_name,
      // 重配对（旧令牌被吊销后换个码再来）保留已登记的手动 Agent。
      manualAgents: config?.manualAgents ?? [],
    };
    await writeConfig(next);
    deviceLease.suspend("revoked");
    deviceLease = newDeviceLease();
    hub = await makeHub(next.hubOrigin, next.helperToken);
    return next;
  };

  if (options.pairCode) {
    const paired = await doPair(options.pairCode);
    console.log(`[helper] paired as ${paired.ownerDisplayName}`);
  } else if (config?.helperToken) {
    console.log(`[helper] loaded pairing for ${config.ownerDisplayName}`);
  } else {
    console.log("[helper] not paired; open http://127.0.0.1:8790/ after fetching a pairing code");
  }

  // ── 2. 席位存储与进程管理 ──
  const store = createSeatStore(rootDir);
  const xmtpEnv = (process.env.MAPR_XMTP_ENV || "production").trim();
  const memberEntry = path.resolve(import.meta.dirname, "..", "index.ts");

  const engineFor = async (agent: LocalAgent, seat: SeatRecord): Promise<EngineConfig> => {
    if (agent.kind === "claude-code" || agent.kind === "codex" || agent.kind === "gemini-cli") {
      if (!agent.binaryPath) throw new Error(`${agent.displayName} has no resolved binary path`);
      return {
        kind: agent.kind,
        binaryPath: agent.binaryPath,
        // 每个席位一个空白沙箱：命令行 Agent 的工作目录与主人的项目、家目录无关（S1）。
        sandboxDir: path.join(rootDir, "sandbox", seat.seatId),
        timeoutMs: ENGINE_TIMEOUT_MS,
      };
    }
    if (agent.kind === "cli-agent") {
      if (!agent.binaryPath) throw new Error(`${agent.displayName} has no resolved binary path`);
      return {
        kind: "cli-agent",
        agentKey: agent.key,
        binaryPath: agent.binaryPath,
        sandboxDir: path.join(rootDir, "sandbox", seat.seatId),
        timeoutMs: ENGINE_TIMEOUT_MS,
      };
    }
    // Magpie 托管探测项：模型经本机 Magpie 网关应答，回环免密钥，密钥位用占位值。
    if (agent.kind === "openai-compatible" && agent.source === "detected") {
      if (!agent.baseUrl || !agent.model) throw new Error(`${agent.displayName} missing gateway url/model`);
      return { kind: "openai-compatible", baseUrl: agent.baseUrl, apiKey: "mapr-magpie-local", model: agent.model, timeoutMs: ENGINE_TIMEOUT_MS };
    }
    // 手动云端/本地网关 Agent：元数据在 helper.json，密钥只在 ~/.mapr/agents/<key>.secret。
    const manual = config?.manualAgents.find((m) => m.key === agent.key);
    if (!manual) throw new Error(`manual agent ${agent.key} missing from helper config`);
    const secretPath = secretFileFor(rootDir, agent.key);
    const secret = (await readJsonSecure(secretPath)) as Record<string, unknown> | null;
    if (!secret) throw new Error(`secret file for ${agent.key} missing`);
    if (manual.kind === "openai-compatible") {
      if (!manual.baseUrl || !manual.model) throw new Error(`manual agent ${agent.key} missing baseUrl/model`);
      if (typeof secret.apiKey !== "string" || !secret.apiKey) throw new Error(`secret file for ${agent.key} missing apiKey`);
      return { kind: "openai-compatible", baseUrl: manual.baseUrl, apiKey: secret.apiKey, model: manual.model, timeoutMs: ENGINE_TIMEOUT_MS };
    }
    if (!manual.url) throw new Error(`manual agent ${agent.key} missing url`);
    if (typeof secret.secret !== "string" || !secret.secret) throw new Error(`secret file for ${agent.key} missing secret`);
    return { kind: "webhook", url: manual.url, secret: secret.secret, timeoutMs: ENGINE_TIMEOUT_MS };
  };

  const workStateReporter = createWorkStateReporter({
    credentials: () => config?.helperToken
      ? { hubOrigin: config.hubOrigin, helperToken: config.helperToken }
      : null,
    fetchImpl,
  });
  const workstreamHeartbeatReporter = createWorkstreamHeartbeatReporter({
    credentials: () => config?.helperToken
      ? { hubOrigin: config.hubOrigin, helperToken: config.helperToken }
      : null,
    fetchImpl,
  });

  const supervisor: SeatSupervisor = options.supervisor ?? createSeatSupervisor({
    store,
    helper: () => {
      if (!config?.helperToken) throw new Error("helper not paired");
      return config;
    },
    agents,
    engineFor,
    memberEntry,
    rootDir,
    xmtpEnv,
    access: options.access,
    workStateReporter,
    workstreamHeartbeatReporter,
  });

  const activityProgress: ActivitySyncProgress = {
    checkpointSeq: new Map(),
    activitySeq: new Map(),
  };

  /** 停进程、删 seat.json、删沙箱：三种「移除席位」的路径共用一个收口。 */
  const removeSeatFully = async (seatId: string): Promise<void> => {
    if (!SEAT_ID_RE.test(seatId)) return;
    const record = await store.get(seatId).catch(() => null);
    await supervisor.stop(seatId);
    const queue = new ConsentQueue(path.join(rootDir, "seats", seatId, "state", "consents.json"));
    let queueUnreadable = false;
    try {
      await queue.load();
    } catch {
      queueUnreadable = true;
    }
    const uncertain = queueUnreadable
      ? [{ request_id: "consent-queue-unreadable", scope: "unknown", attempt_at: undefined, status: "uncertain" as const }]
      : queue.list().filter((item) =>
        item.kind === "action" &&
        (item.status === "executing" || item.status === "uncertain" || item.result_status === "uncertain")
      ).map((item) => ({
        request_id: item.request_id,
        scope: item.scope,
        attempt_at: item.attempt_at,
        status: "uncertain" as const,
      }));
    if (uncertain.length) {
      const report = path.join(rootDir, `uncertain-${seatId}.json`);
      await writeJsonSecure(report, uncertain);
      console.warn(`[helper] review uncertain external actions in ${report}`);
    }
    await store.remove(seatId);
    if (record) {
      workStateReporter.forget?.({ roomId: record.roomId, seatId });
      workstreamHeartbeatReporter.forget?.({ roomId: record.roomId, seatId });
    }
    activityProgress.checkpointSeq.delete(seatId);
    activityProgress.activitySeq.delete(seatId);
    await supervisor.forget?.(seatId);
    await rm(path.join(rootDir, "sandbox", seatId), { recursive: true, force: true });
  };

  const addManualAgent = async (input: unknown): Promise<LocalAgent> => {
    const { isAllowedOpenAiBaseUrl } = await import("../engines/httpEngines.ts");
    const cfg = config;
    if (!cfg?.helperToken) throw new HelperHttpError(409, "not_paired");
    if (!input || typeof input !== "object" || Array.isArray(input) || hasMagicObjectKey(input)) {
      throw new HelperHttpError(400, "invalid_manual_agent");
    }
    const b = input as Record<string, unknown>;
    const kind = b.kind;
    if (kind !== "openai-compatible" && kind !== "webhook") throw new HelperHttpError(400, "invalid_kind");
    const displayName = normalizeDisplayName(b.displayName);

    if (cfg.manualAgents.length >= 64) throw new HelperHttpError(409, "manual_agent_limit_reached");
    const key = `manual:${randomUUID()}`;
    let manual: ManualAgent;
    let secretBody: Record<string, string>;
    if (kind === "openai-compatible") {
      const baseUrl = typeof b.baseUrl === "string" ? b.baseUrl.trim().replace(/\/+$/, "") : "";
      const model = typeof b.model === "string" ? b.model.trim() : "";
      const apiKey = typeof b.apiKey === "string" ? b.apiKey.trim() : "";
      // 公网地址强制要求 https，同时允许本机回环 http（Ollama、vLLM、Muse 本地网关等）。
      if (!isAllowedOpenAiBaseUrl(baseUrl)) {
        throw new HelperHttpError(400, "base_url_must_be_https_or_loopback");
      }
      if (!model) throw new HelperHttpError(400, "model_required");
      if (!apiKey) throw new HelperHttpError(400, "api_key_required");
      manual = { key, kind, displayName, baseUrl, model };
      secretBody = { apiKey };
    } else {
      const url = typeof b.url === "string" ? b.url.trim() : "";
      const secret = typeof b.secret === "string" ? b.secret.trim() : "";
      // Webhook 允许回环 http（本机自建的接入端），公网仍要求 https。
      if (!isAllowedHttpsOrLoopbackHttpUrl(url)) {
        throw new HelperHttpError(400, "url_must_be_https_or_loopback");
      }
      if (!secret) throw new HelperHttpError(400, "secret_required");
      manual = { key, kind, displayName, url };
      secretBody = { secret };
    }
    if (!validManualAgent(manual)) throw new HelperHttpError(400, "invalid_manual_agent");

    const agentsDir = path.join(rootDir, "agents");
    await mkdir(agentsDir, { recursive: true, mode: 0o700 });
    await chmod(agentsDir, 0o700);
    const secretFile = secretFileFor(rootDir, key);
    await writeJsonSecure(secretFile, secretBody);
    try {
      await writeConfig({ ...cfg, manualAgents: [...cfg.manualAgents, manual] });
    } catch (error) {
      await rm(secretFile, { force: true }).catch(() => {});
      throw error;
    }
    return {
      key,
      kind,
      displayName,
      source: "manual",
      loginState: "unknown",
      ...(manual.baseUrl ? { baseUrl: manual.baseUrl } : {}),
    };
  };

  const removeManualAgent = async (rawKey: string): Promise<void> => {
    const cfg = config;
    if (!cfg?.helperToken) throw new HelperHttpError(409, "not_paired");
    const key = rawKey.trim();
    if (!key.startsWith("manual:")) throw new HelperHttpError(400, "invalid_agent_key");
    const activeSeats = await store.list();
    if (activeSeats.some((s) => s.agentKey === key)) {
      throw new HelperHttpError(409, "agent_has_active_seats");
    }
    const idx = cfg.manualAgents.findIndex((m) => m.key === key);
    if (idx < 0) throw new HelperHttpError(404, "agent_not_found");
    const manualAgents = cfg.manualAgents.filter((_, index) => index !== idx);
    await writeConfig({ ...cfg, manualAgents });
    await rm(secretFileFor(rootDir, key), { force: true });
  };

  const testAgent = async (rawKey: string): Promise<AgentTestResult> => {
    const key = rawKey.trim();
    const startedAt = Date.now();
    const agent = (await agents()).find((a) => a.key === key);
    if (!agent) throw new HelperHttpError(404, "agent_not_found");

    if (agent.kind === "claude-code" || agent.kind === "codex" || agent.kind === "gemini-cli" || agent.kind === "cli-agent") {
      const binOk = agent.binaryPath ? await isExecutable(agent.binaryPath) : false;
      const latencyMs = Math.max(0, Date.now() - startedAt);
      if (!binOk) {
        return {
          ok: false,
          latencyMs,
          detail: `未找到可执行的 ${agent.displayName} 命令文件`,
        };
      }
      if (agent.loginState === "likely-ready") {
        return {
          ok: true,
          latencyMs,
          detail: `已检测到 ${agent.displayName}${agent.version ? ` (${agent.version})` : ""}，登录态与运行环境就绪`,
        };
      }
      if (agent.loginState === "needs-login") {
        return {
          ok: false,
          latencyMs,
          detail: `已检测到 ${agent.displayName}，但尚未完成终端登录授权`,
        };
      }
      if (agent.kind === "codex") {
        const sandboxHint =
          runtimePlatform === "darwin"
            ? "缺少 macOS sandbox-exec 沙箱环境"
            : "缺少 bubblewrap (bwrap) 沙箱或登录凭证，请确认已安装 bwrap 并完成登录";
        return {
          ok: false,
          latencyMs,
          detail: `已检测到 ${agent.displayName}，但${sandboxHint}`,
        };
      }
      return {
        ok: true,
        latencyMs,
        detail: `已检测到 ${agent.displayName}${agent.version ? ` (${agent.version})` : ""} 可执行文件（登录态待首次调用确认）`,
      };
    }

    const secretsToScrub: string[] = [];
    const probe = async (engine: ReplyEngine): Promise<AgentTestResult> => {
      if (deviceLease.signal().aborted) await heartbeat();
      const authorization = deviceLease.signal();
      authorization.throwIfAborted();
      await engine.reply({
        prompt: "连通性测试：请仅回复 OK",
        signal: AbortSignal.any([authorization, AbortSignal.timeout(TEST_PROBE_TIMEOUT_MS)]),
      });
      const latencyMs = Math.max(0, Date.now() - startedAt);
      return {
        ok: true,
        latencyMs,
        detail: "连接正常",
      };
    };
    const { openAiCompatibleEngine, webhookEngine } = await import("../engines/httpEngines.ts");
    try {
      const dummySeat: SeatRecord = {
        seatId: "test-probe",
        agentKey: agent.key,
        roomId: "probe",
        roomName: "probe",
        agentUsername: "probe",
        xmtpWalletKey: "0x" + "00".repeat(32),
        xmtpDbEncryptionKey: "0x" + "00".repeat(32),
        xmtpAddress: "0x" + "0".repeat(40),
        xmtpGroupId: null,
        allowedSenders: [],
        agentToken: "",
        consolePort: 0,
        createdAt: new Date(0).toISOString(),
      };
      const baseCfg = await engineFor(agent, dummySeat);
      if (baseCfg.kind === "openai-compatible") {
        secretsToScrub.push(baseCfg.apiKey);
        const engine = openAiCompatibleEngine(
          { ...baseCfg, timeoutMs: TEST_PROBE_TIMEOUT_MS },
          fetchImpl
        );
        return await probe(engine);
      }
      if (baseCfg.kind === "webhook") {
        secretsToScrub.push(baseCfg.secret);
        const engine = webhookEngine(
          { ...baseCfg, timeoutMs: TEST_PROBE_TIMEOUT_MS },
          fetchImpl
        );
        return await probe(engine);
      }
      return {
        ok: false,
        latencyMs: Math.max(0, Date.now() - startedAt),
        detail: "不支持的手动 Agent 类型",
      };
    } catch (err) {
      const latencyMs = Math.max(0, Date.now() - startedAt);
      const safeMsg = scrubSecrets(messageOf(err).replace(/\s+/g, " ").trim(), secretsToScrub).slice(0, 160);
      const status = /^(?:openai-compatible|webhook) request failed with status ([45]\d{2})$/.exec(safeMsg)?.[1];
      return {
        ok: false,
        latencyMs,
        detail: status ? `连接测试失败（HTTP ${status}）` : "连接测试失败",
      };
    }
  };

  let unpairing = false;
  const deps: HelperServerDeps = {
    version: HELPER_VERSION,
    config: () => config,
    pair: doPair,
    pendingDeviceLabel: pairDeviceLabelSlot,
    installArtifact: () => resolveInstallArtifact(defaultInstallDir(rootDir)),
    unpair: async () => {
      const client = hub;
      const paired = config;
      if (!client || !paired?.helperToken) throw new HelperHttpError(409, "not_paired");
      unpairing = true;
      deviceLease.suspend("stale_lease");
      try {
        const response = await fetchImpl(`${paired.hubOrigin.replace(/\/+$/, "")}/api/v1/helpers/me`, {
          method: "DELETE",
          headers: { Authorization: `Bearer ${paired.helperToken}` },
          signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(15_000)]),
          redirect: "error",
        });
        void closeResponseBody(response);
        if (!response.ok) throw new HelperHttpError(502, "unpair_unconfirmed");
        await retirePairing(client);
      } catch {
        throw new HelperHttpError(502, "unpair_unconfirmed");
      } finally {
        unpairing = false;
      }
    },
    hub: () => hub,
    agents,
    rescan,
    detectedAssistants: () => detectAssistants(options.assistantDetectDeps ?? defaultAssistantDetectDeps()),
    discoverAssistants: () => discoverAssistants(options.assistantDiscoveryDeps ?? defaultAssistantDiscoveryDeps()),
    agentIntegrations: createAgentIntegrationService({
      rootDir,
      homeDir,
      platform: runtimePlatform,
      detectDeps,
    }),
    store,
    supervisor,
    removeSeat: removeSeatFully,
    addManualAgent,
    removeManualAgent,
    testAgent,
    defaultResponseMode: options.access?.mode ?? "active",
  };
  async function retirePairing(client: HubClient) {
    if (hub !== client || !config) return;
    console.warn("[helper] device pairing revoked; pair this device again");
    deviceLease.suspend("revoked");
    await supervisor.stopAll().catch(() => {
      console.error("[helper] seat shutdown incomplete; continuing revocation cleanup");
    });
    const storedSeats = await store.list()
      .then((seats) => seats.map((seat) => seat.seatId))
      .catch(() => storedSeatIds(rootDir));
    let cleanupIncomplete = false;
    for (const seatId of storedSeats) {
      try {
        await serializedSeatLifecycle(() => removeSeatFully(seatId));
      } catch {
        cleanupIncomplete = true;
        console.error(`[helper] seat ${seatId} cleanup incomplete; retrying`);
      }
    }
    if (cleanupIncomplete) throw new Error("seat_revocation_cleanup_incomplete");
    if (hub !== client || !config) return;
    await writeConfig({ ...config, helperId: "", helperToken: "" });
    hub = null;
  }

  let heartbeatProtocol:
    | { client: HubClient; mode: "incremental"; revocationCursor?: string }
    | { client: HubClient; mode: "legacy"; retryAfter: number }
    | undefined;
  const reconcile = async (): Promise<void> => {
    const client = hub;
    if (!client || !config?.helperToken || unpairing) return;
    try {
      let storeListFailed = false;
      const recordsPromise = store.list().catch((): SeatRecord[] => {
        storeListFailed = true;
        return [];
      });
      const viewsPromise = supervisor.views().catch(() => []);
      const [agentList, views, records] = await Promise.all([agents(), viewsPromise, recordsPromise]);
      const settingsVersions: Record<string, number> = Object.create(null);
      const previous = heartbeatProtocol?.client === client ? heartbeatProtocol : undefined;
      if (previous?.mode === "incremental") {
        for (const seat of records) {
          const file = path.join(rootDir, "seats", seat.seatId, "state", ROOM_SETTINGS_FILENAME);
          const version = await readRoomSettingsVersion(file);
          settingsVersions[seat.roomId] = Math.min(settingsVersions[seat.roomId] ?? version, version);
        }
      }
      const seats = views.map((view) => ({ seat_id: view.seatId, status: view.status }));
      const listedSeats = new Set(seats.map((seat) => seat.seat_id));
      for (const seat of records) {
        if (!listedSeats.has(seat.seatId)) seats.push({ seat_id: seat.seatId, status: "stopped" });
      }
      if (storeListFailed) {
        const fallbackSeats = await storedSeatIds(rootDir);
        for (const seatId of fallbackSeats) {
          if (!listedSeats.has(seatId) && !seats.some((seat) => seat.seat_id === seatId)) {
            seats.push({ seat_id: seatId, status: "stopped" });
          }
        }
      }
      const verifiedAt = performance.now();
      const baseHeartbeat = {
        agents: agentList.map((a) => ({ key: a.key, kind: a.kind, version: a.version })),
        seats,
      };
      const useLegacy = previous?.mode === "legacy" && previous.retryAfter > performance.now();
      const request = previous?.mode === "incremental"
        ? { ...baseHeartbeat, since_revocation_ts: previous.revocationCursor, settings_version: settingsVersions }
        : useLegacy ? baseHeartbeat : { ...baseHeartbeat, settings_version: null };
      let res;
      try {
        res = await client.heartbeat(request);
      } catch (err) {
        if (useLegacy || !(err instanceof HubError) || err.status !== 422) throw err;
        res = await client.heartbeat(baseHeartbeat);
      }
      if (hub !== client || lifetime.signal.aborted || unpairing) return;
      if (res.revoked === true) {
        await retirePairing(client);
        return;
      }
      const validSeatIds = (value: unknown): value is string[] =>
        Array.isArray(value) && value.every((id) => typeof id === "string" && SEAT_ID_RE.test(id));
      if (res.revoked !== false || !validSeatIds(res.seats_to_stop) ||
          (res.seats_to_pause !== undefined && !validSeatIds(res.seats_to_pause))) return;
      if ("revocation_cursor" in res) {
        const cursor = res.revocation_cursor;
        heartbeatProtocol = {
          client,
          mode: "incremental",
          revocationCursor: typeof cursor === "string" && strictIsoTimestampMs(cursor) !== null ? cursor : undefined,
        };
      } else if (!useLegacy) {
        heartbeatProtocol = { client, mode: "legacy", retryAfter: performance.now() + 5 * 60_000 };
      }
      // Initiate every stop before waiting for disk writes or child exit.
      const pauseSet = new Set(res.seats_to_pause ?? []);
      const removed = new Set(res.seats_to_stop);
      for (const seatId of removed) pauseSet.delete(seatId);
      const paused = new Map([...pauseSet].map((seatId) => [seatId, supervisor.stop(seatId)]));
      const removing = [...removed].map(async (seatId) => {
        await serializedSeatLifecycle(() => removeSeatFully(seatId));
        console.warn("[helper] seat revoked; pair this seat again");
      });
      await Promise.all([...removing, ...paused.values()]);
      // WP5：seats_to_pause 只停进程不删数据——绝不复用 seats_to_stop（后者物理删除）。
      // Hub 端恢复 = 席位不再出现在列表里，此时清标记并重启；本机手动暂停（"local"）不受对账影响。
      for (const snapshot of await store.list()) {
        await serializedSeatLifecycle(async () => {
          const rec = await store.get(snapshot.seatId);
          if (!rec) return;
          if (pauseSet.has(rec.seatId)) {
            if (!rec.pausedAt) rec.pausedAt = new Date().toISOString();
            if (rec.pausedSource !== "local") rec.pausedSource = "hub";
            await store.save(rec);
          } else if (rec.pausedAt && rec.pausedSource !== "local") {
            rec.pausedAt = null;
            rec.pausedSource = null;
            await store.save(rec);
            try {
              await supervisor.start(rec.seatId);
            } catch (err) {
              console.error(`[helper] seat ${rec.seatId} failed to resume: ${messageOf(err)}`);
            }
          }
        });
      }
      if (hub !== client || lifetime.signal.aborted || unpairing) return;
      deviceLease.verify(verifiedAt);
      // WP9：房间安全元数据随心跳下发；settings_version 前进才重写，写进席位 state 目录。
      await syncRoomSettings(rootDir, store, Array.isArray(res.rooms) ? res.rooms : []);
      // WP4：增量上报各席位的安全元数据活动事件与签名检查点（不带正文，失败不影响心跳）。
      await syncSeatActivityToHub(rootDir, store, client, activityProgress);
      // 补上晚绑定的群号和即将过期的凭据，成员重启也要能再次通过验权。
      for (const rec of await store.list()) {
        const renew = !rec.pausedAt && tokenNeedsRenewal(rec.agentToken);
        if (rec.xmtpGroupId && !renew) continue;
        try {
          let groupId = rec.xmtpGroupId;
          if (!groupId) {
            const st = await client.getSeat(rec.seatId);
            if (st.group_status === "removed") {
              await serializedSeatLifecycle(() => removeSeatFully(rec.seatId));
              continue;
            }
            groupId = st.xmtp_group_id;
          }
          const nextToken = renew ? (await client.refreshAgentToken(rec.seatId)).agent_token : rec.agentToken;
          if (hub !== client || lifetime.signal.aborted || unpairing || typeof nextToken !== "string" || !nextToken) continue;
          if (groupId === rec.xmtpGroupId && nextToken === rec.agentToken) continue;
          await serializedSeatLifecycle(async () => {
            const current = await store.get(rec.seatId);
            if (!current || current.xmtpAddress !== rec.xmtpAddress) return;
            const mergedGroupId = current.xmtpGroupId ?? groupId;
            const mergedToken = current.agentToken === rec.agentToken ? nextToken : current.agentToken;
            if (mergedGroupId === current.xmtpGroupId && mergedToken === current.agentToken) return;
            await store.save({ ...current, xmtpGroupId: mergedGroupId, agentToken: mergedToken });
            const view = (await supervisor.views()).find((v) => v.seatId === rec.seatId);
            if (!current.pausedAt && view && view.status !== "stopped") {
              await supervisor.stop(rec.seatId);
              if (hub === client && !lifetime.signal.aborted && !unpairing) await supervisor.start(rec.seatId);
            }
          });
        } catch {
          // 单个席位刷新失败，下一次心跳再来。
        }
      }
    } catch (err) {
      if (err instanceof HubError && err.revoked) {
        await retirePairing(client).catch(() => console.error("[helper] could not clear revoked pairing; retrying"));
        return;
      }
      // Hub 抖动不致命；心跳内容只含状态码级信息，天然不带秘密。
      console.error(`[helper] heartbeat failed: ${messageOf(err)}`);
    }
  };
  let reconciling: Promise<void> | undefined;
  const heartbeat = () => reconciling ??= reconcile().finally(() => { reconciling = undefined; });

  return {
    deps, store, supervisor, heartbeat, workStateReporter, workstreamHeartbeatReporter,
    leaseState: () => deviceLease.state(),
    stopHubRequests: () => {
      lifetime.abort();
      deviceLease.suspend("paused");
    },
  };
}

export async function runHelper(options: UpOptions): Promise<number> {
  const rootDir = options.rootDir;
  const { deps, store, supervisor, heartbeat, stopHubRequests, workStateReporter, workstreamHeartbeatReporter } = await createHelperRuntime({
    hubOrigin: options.hubOrigin,
    pairCode: options.pairCode,
    rootDir,
    access: options.access,
  });

  // ── 3. 本机接口 ──
  const localBootstrap = options.openBrowser ? randomBytes(32).toString("base64url") : undefined;
  const server = createHelperServer(deps, localBootstrap);

  try {
    await new Promise<void>((resolve, reject) => {
      server.once("error", reject);
      server.listen(HELPER_PORT, HELPER_BIND, () => {
        server.removeListener("error", reject);
        resolve();
      });
    });
  } catch (err) {
    // 不换端口：网站与页面只认 8790，悄悄换端口等于失联。
    console.error(`[helper] ${HELPER_BIND}:${HELPER_PORT} unavailable: ${messageOf(err)}`);
    return 1;
  }
  console.log(`[helper] listening on http://${HELPER_BIND}:${HELPER_PORT}/`);
  void deps.rescan().catch(() => {});
  try {
    console.log(`[helper] ${formatDetectedAssistantsForCli(await deps.detectedAssistants())}`);
  } catch {
    console.log("[helper] 助手自动探测暂时不可用");
  }

  // ── 4. 恢复席位（已暂停的跳过，不自动拉起） ──
  await heartbeat();
  await restoreSeats(store, supervisor);

  // ── 5. 心跳 ──
  const heartbeatTimer = setInterval(() => {
    void heartbeat();
  }, SEAT_POLL_INTERVAL_MS);
  heartbeatTimer.unref();

  // The one-time fragment goes straight to the browser and is removed by the page.
  if (localBootstrap) {
    openBrowser(`http://${HELPER_BIND}:${HELPER_PORT}/${deps.config()?.helperToken ? "#local=" + localBootstrap : ""}`);
  }

  // ── 关停：席位是子进程，helper 退出时必须全部带走。 ──
  return await new Promise<number>((resolve) => {
    let shuttingDown = false;
    const finish = async (code: number) => {
      if (shuttingDown) return;
      shuttingDown = true;
      clearInterval(heartbeatTimer);
      stopHubRequests();
      try {
        await supervisor.stopAll();
      } catch {
        // 关停路径尽力而为，不把一个杀不掉的席位变成整个进程退不掉的理由。
      }
      // 停止时先把已入队的 idle 尽量发出去；网络故障最多拖住关停 2 秒。
      const flushTimeout = new Promise<void>((resolve) => {
        const timer = setTimeout(resolve, 2_000);
        timer.unref();
      });
      await Promise.race([
        Promise.all([
          workStateReporter.flush().catch(() => {}),
          workstreamHeartbeatReporter.flush().catch(() => {}),
        ]),
        flushTimeout,
      ]);
      workStateReporter.stop();
      workstreamHeartbeatReporter.stop();
      await new Promise<void>((r) => {
        server.close(() => r());
        server.closeAllConnections();
      });
      resolve(code);
    };
    process.on("SIGINT", () => void finish(0));
    process.on("SIGTERM", () => void finish(0));
  });
}
