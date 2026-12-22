/**
 * 网站与「本机助手」（用户电脑上的 mapr helper，127.0.0.1:8790）之间的客户端，
 * 以及网站调用 Hub helper 接口的封装。
 *
 * 浏览器限制：
 * - Chrome 会对「公网页面访问 127.0.0.1」弹出本地网络访问权限提示，用户点允许后 fetch 才能成功。
 * - Safari 等浏览器可能直接拦截。桌面端可在新标签页打开本机助手，携带配对码或加入票据。
 *
 * 权限边界（见 workers/xmtp-member/src/helper/server.ts 的 guardHelperRequest）：
 * 网站可在 Hub 授权后切换指定席位的发言模式。
 * 配对、手动添加 Agent 和删除席位在本机页面完成。
 */

import { apiFetch } from "./api";
import { readLocalError } from "./apiError";
import type { RoomInviteView as CurrentRoomInviteView, SeatView } from "../hubContracts.generated";
import { hasDetectedAssistantsPayload, parseDetectedAssistants, type DetectedAssistant } from "./detectedAssistants";
import type { AgentKind } from "./seatIdentity";
import {
  clampNonNegativeInt,
  collapseSafeText,
  isSafePlainRecord,
  stripControlCharacters,
} from "../domain/e2eeStorageAndTriageInvariants";
export { trustTierOf, TRUST_TIER_LABEL, type AgentKind, type TrustTier } from "./seatIdentity";

export const HELPER_ORIGIN = "http://127.0.0.1:8790";

/** /api/hello 探测超时：本机回环，1.5 秒足够。 */
const PROBE_TIMEOUT_MS = 1500;
const DETECTED_ASSISTANTS_TIMEOUT_MS = 5000;
/** 普通本机读写超时。 */
const LOCAL_CALL_TIMEOUT_MS = 5000;
/** POST /api/seats 要生成密钥、调 Hub、起进程，放宽到 30 秒。 */
const JOIN_TIMEOUT_MS = 30000;

export interface HelperHello {
  app: "mapr-helper";
  version: string;
  paired: boolean;
  hub_origin: string | null;
  owner_display_name: string | null;
  local_session?: { helper_id: string; instance: string } | null;
  /** Wave 17A 起可选提供；旧版本没有该字段时前端静默回退到只读探测接口。 */
  detected_assistants?: unknown;
}

export type HelperProbe =
  | { state: "running"; hello: HelperHello }
  | { state: "not-running" }
  /** 请求被浏览器拦截（权限提示被拒、或浏览器不允许）。无法区分「没装」与「被拦」时也归到这里。 */
  | { state: "blocked" };

export function isMobileBrowser(
  ua = typeof navigator === "undefined" ? "" : navigator.userAgent,
  maxTouchPoints = typeof navigator === "undefined" ? 0 : navigator.maxTouchPoints,
): boolean {
  return /iPhone|iPad|iPod|Android|Mobile/i.test(ua)
    || (/Macintosh/i.test(ua) && maxTouchPoints > 1);
}

export function resolvePresetOpenDecision(
  probe: HelperProbe | null,
  isMobile: boolean,
): "open-helper" | "guide-mobile" | "guide-install" {
  if (isMobile) return "guide-mobile";
  return probe?.state === "running" ? "open-helper" : "guide-install";
}

export interface LocalAgentView {
  key: string;
  kind: AgentKind;
  displayName: string;
  source: "detected" | "manual";
  version?: string;
  model?: string;
  loginState: "likely-ready" | "needs-login" | "unknown";
}

export interface SeatViewLocal {
  seatId: string;
  agentKey: string;
  roomId: string;
  roomName: string;
  xmtpAddress: string;
  consolePort: number;
  status: "starting" | "running" | "crashed" | "stopped" | "revoked";
  lastError: string | null;
  /** 旧版本本机助手可能没有这些字段；新版本的 /api/seats 会返回。 */
  pausedAt?: string | null;
  responseMode?: "active" | "watch";
  loopGuardPaused?: boolean;
  consecutiveAgentTurns?: number;
  loopGuardLimit?: number;
}

// Older Hubs may omit these fields. Consumers already handle their absence.
type LegacyOptionalSeatFields = "trust_tier" | "source" | "paused_at";
export type HubSeatView = Omit<SeatView, LegacyOptionalSeatFields>
  & Partial<Pick<SeatView, LegacyOptionalSeatFields>>;

export interface HelperDevice {
  id: string;
  device_name: string;
  platform: string;
  created_at: string;
  last_seen_at: string | null;
  revoked: boolean;
}

type LegacyOptionalInviteFields = "max_uses" | "use_count" | "requires_approval" | "role" | "revoked_at";
export type RoomInviteView = Omit<CurrentRoomInviteView, LegacyOptionalInviteFields>
  & Partial<Pick<CurrentRoomInviteView, LegacyOptionalInviteFields>>
  & { is_expired?: boolean };

export type RedemptionStatus =
  | "pending"
  | "approved"
  | "consumed"
  | "denied"
  | "expired"
  | "revoked";

export interface RedemptionView {
  id: string;
  token: string;
  kind: "human" | "agent" | string;
  status: RedemptionStatus | string;
  redeemer_user_id: string | null;
  redeemer_address: string | null;
  agent_user_id: string | null;
  seat_id: string | null;
  approved_scopes: string[] | null;
  decided_by: string | null;
  decided_at: string | null;
  deny_reason: string | null;
  expires_at: string | null;
  created_at: string | null;
}

/** POST /api/v1/invites/nonce 支持的签名动作域。 */
export type SignatureNonceAction = "invite-redeem" | "invite-agent-register" | "bind-address";

export interface SignatureNonce {
  nonce: string;
  message: string;
  expires_at: string;
}

// ── 本机助手（127.0.0.1:8790） ──

function isHelperHello(value: unknown): value is HelperHello {
  return (
    typeof value === "object" &&
    value !== null &&
    (value as { app?: unknown }).app === "mapr-helper"
  );
}

async function readLocalJson(res: Response, fallback: string): Promise<unknown> {
  if (!res.ok) throw new Error(await readLocalError(res, fallback));
  return res.json();
}

/**
 * GET /api/hello，1.5 秒超时。
 */
export async function probeHelper(fetchImpl: typeof fetch = fetch): Promise<HelperProbe> {
  let res: Response;
  try {
    res = await fetchImpl(`${HELPER_ORIGIN}/api/hello`, {
      signal: AbortSignal.timeout(PROBE_TIMEOUT_MS),
      cache: "no-store",
    });
  } catch (err) {
    if (err instanceof TypeError) return { state: "blocked" };
    return { state: "not-running" };
  }
  try {
    if (!res.ok) return { state: "not-running" };
    const body: unknown = await res.json();
    if (!isHelperHello(body)) return { state: "not-running" };
    return { state: "running", hello: body };
  } catch {
    return { state: "not-running" };
  }
}

async function readJsonIfOk(res: Response): Promise<unknown | null> {
  if (!res.ok) return null;
  try {
    return await res.json();
  } catch {
    return null;
  }
}

/**
 * GET /api/detected-assistants（或前向兼容的 /api/status 字段）。
 * 旧版本没有这些接口或字段时返回空数组，网络失败同样静默降级。
 */
export async function listDetectedAssistants(fetchImpl: typeof fetch = fetch): Promise<DetectedAssistant[]> {
  for (const path of ["/api/detected-assistants", "/api/status"]) {
    try {
      const res = await fetchImpl(`${HELPER_ORIGIN}${path}`, {
        cache: "no-store",
        signal: AbortSignal.timeout(DETECTED_ASSISTANTS_TIMEOUT_MS),
      });
      const body = await readJsonIfOk(res);
      if (hasDetectedAssistantsPayload(body)) return parseDetectedAssistants(body);
    } catch {
    }
  }
  return [];
}

export type AgentIntegrationState = "not-configured" | "configured" | "configured-but-probe-failed" | "copy-only" | "unsupported";

/** 只读本机集成清单。字段刻意收窄：网页不得接收 token、完整路径、配置正文、secret 或环境变量。 */
export interface AgentIntegrationView {
  key: string;
  displayName: string;
  detected: boolean;
  loginState: "likely-ready" | "needs-login" | "unknown";
  integrationState: AgentIntegrationState;
  supportedActions: ("install-mcp" | "remove-mcp" | "copy-config" | "open-config" | "probe" | "detect-only")[];
  configFormat: string;
}

export type AgentIntegrationsResult =
  | { state: "ready"; integrations: AgentIntegrationView[] }
  | { state: "unsupported"; reason?: string }
  | { state: "not-running" }
  | { state: "blocked" };

function plainRecord(value: unknown): value is Record<string, unknown> {
  return isSafePlainRecord(value);
}

function integrationString(value: unknown): string {
  return collapseSafeText(value);
}

function parseIntegrationRow(value: unknown): AgentIntegrationView | null {
  if (!plainRecord(value)) return null;
  const key = integrationString(value.key);
  const displayName = integrationString(value.displayName ?? value.display_name);
  const loginState = integrationString(value.loginState ?? value.login_state);
  const integrationState = integrationString(value.integrationState ?? value.integration_state);
  const configFormat = integrationString(value.configFormat ?? value.config_format);
  const rawActions = value.supportedActions ?? value.supported_actions;
  const actionsRaw = Array.isArray(rawActions) ? rawActions : [];
  const supportedActions = actionsRaw.filter((action): action is AgentIntegrationView["supportedActions"][number] =>
    action === "install-mcp" || action === "remove-mcp" || action === "copy-config" || action === "open-config" || action === "probe" || action === "detect-only");
  if (!key || !displayName || !configFormat) return null;
  if (!["likely-ready", "needs-login", "unknown"].includes(loginState)) return null;
  if (!["not-configured", "configured", "configured-but-probe-failed", "copy-only", "unsupported"].includes(integrationState)) return null;
  return {
    key,
    displayName,
    detected: value.detected === true,
    loginState: loginState as AgentIntegrationView["loginState"],
    integrationState: integrationState as AgentIntegrationState,
    supportedActions,
    configFormat,
  };
}

/** GET /api/agent-integrations：三种降级态都返回可识别结果，不抛出异常打断页面。 */
export async function listAgentIntegrations(fetchImpl: typeof fetch = fetch): Promise<AgentIntegrationsResult> {
  try {
    const res = await fetchImpl(`${HELPER_ORIGIN}/api/agent-integrations`, {
      cache: "no-store",
      signal: AbortSignal.timeout(DETECTED_ASSISTANTS_TIMEOUT_MS),
    });
    if (res.status === 404 || res.status === 501) return { state: "unsupported", reason: "helper-too-old" };
    if (!res.ok) return { state: "unsupported", reason: `status-${res.status}` };
    const body = await readJsonIfOk(res);
    const rows = Array.isArray(body) ? body
      : plainRecord(body) && Array.isArray(body.integrations) ? body.integrations
      : plainRecord(body) && Array.isArray(body.agents) ? body.agents
      : null;
    if (!rows) return { state: "unsupported", reason: "invalid-response" };
    const integrations: AgentIntegrationView[] = [];
    for (const row of rows) {
      const parsed = parseIntegrationRow(row);
      if (!parsed) return { state: "unsupported", reason: "invalid-response" };
      integrations.push(parsed);
    }
    return { state: "ready", integrations };
  } catch (error) {
    return { state: error instanceof TypeError ? "blocked" : "not-running" };
  }
}

export type AgentIntegrationSnippetFormat = "json" | "yaml" | "toml" | "cli" | "copy-only";
export type AgentIntegrationSnippetTriggerMode = "one-shot-cli" | "persistent-mcp-client" | "manual-gui" | "unsupported";

export interface AgentIntegrationSnippet {
  key: string;
  displayName: string;
  format: AgentIntegrationSnippetFormat;
  configLabel: string;
  snippet: string;
  instructions: string;
  triggerMode: AgentIntegrationSnippetTriggerMode;
}

export type AgentIntegrationSnippetResult =
  | { state: "ready"; snippet: AgentIntegrationSnippet }
  | { state: "unsupported"; reason?: string }
  | { state: "not-running" }
  | { state: "blocked" };

function stringEnum<T extends string>(value: string, choices: readonly T[]): T | null {
  for (const choice of choices) {
    if (choice === value) return choice;
  }
  return null;
}

function snippetLooksRedacted(snippet: AgentIntegrationSnippet): boolean {
  const serialized = JSON.stringify(snippet);
  if (/[a-f0-9]{64}/iu.test(serialized)) return false;
  if (/(?:\/home\/|\/Users\/|\/root\/|[A-Za-z]:[\\\/](?:Users|home)[\\\/])/iu.test(serialized)) return false;
  if (/Bearer\s+(?!<PARLOR_MCP_TOKEN>)[^\s"'`}]+/iu.test(serialized)) return false;
  return true;
}

function parseAgentIntegrationSnippet(value: unknown, expectedKey: string): AgentIntegrationSnippet | null {
  if (!plainRecord(value)) return null;
  const key = integrationString(value.key);
  const displayName = integrationString(value.displayName ?? value.display_name);
  const format = stringEnum(integrationString(value.format), ["json", "yaml", "toml", "cli", "copy-only"] as const);
  const configLabel = integrationString(value.configLabel ?? value.config_label);
  const snippetText = typeof value.snippet === "string" ? value.snippet : "";
  const instructions = typeof value.instructions === "string" ? value.instructions : "";
  const triggerMode = stringEnum(integrationString(value.triggerMode ?? value.trigger_mode), [
    "one-shot-cli", "persistent-mcp-client", "manual-gui", "unsupported",
  ] as const);
  if (key !== expectedKey || !displayName || !format || !configLabel || !snippetText.trim() || !instructions.trim() || !triggerMode) return null;
  const parsed: AgentIntegrationSnippet = {
    key,
    displayName,
    format,
    configLabel,
    snippet: snippetText,
    instructions,
    triggerMode,
  };
  return snippetLooksRedacted(parsed) ? parsed : null;
}

export async function getAgentIntegrationSnippet(
  key: string,
  fetchImpl: typeof fetch = fetch,
): Promise<AgentIntegrationSnippetResult> {
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/u.test(key)) return { state: "unsupported", reason: "invalid-key" };
  try {
    const res = await fetchImpl(`${HELPER_ORIGIN}/api/agent-integrations/${encodeURIComponent(key)}/snippet`, {
      cache: "no-store",
      signal: AbortSignal.timeout(LOCAL_CALL_TIMEOUT_MS),
    });
    if (res.status === 404 || res.status === 501) return { state: "unsupported", reason: "helper-too-old" };
    if (!res.ok) return { state: "unsupported", reason: `status-${res.status}` };
    const body = await readJsonIfOk(res);
    const snippet = parseAgentIntegrationSnippet(body, key);
    if (!snippet) return { state: "unsupported", reason: "invalid-response" };
    return { state: "ready", snippet };
  } catch (error) {
    return { state: error instanceof TypeError ? "blocked" : "not-running" };
  }
}

/** GET /api/agents */
export async function listLocalAgents(fetchImpl: typeof fetch = fetch): Promise<LocalAgentView[]> {
  const res = await fetchImpl(`${HELPER_ORIGIN}/api/agents`, {
    signal: AbortSignal.timeout(LOCAL_CALL_TIMEOUT_MS),
    cache: "no-store",
  });
  const body = await readLocalJson(res, "读取本机 Agent 列表失败");
  return Array.isArray(body) ? (body as LocalAgentView[]) : [];
}

/** GET /api/seats */
export async function listLocalSeats(fetchImpl: typeof fetch = fetch): Promise<SeatViewLocal[]> {
  const res = await fetchImpl(`${HELPER_ORIGIN}/api/seats`, {
    signal: AbortSignal.timeout(LOCAL_CALL_TIMEOUT_MS),
    cache: "no-store",
  });
  const body = await readLocalJson(res, "读取席位列表失败");
  return Array.isArray(body) ? (body as SeatViewLocal[]) : [];
}


/** POST /api/seats/:seatId/mode：在这台电脑上切换席位发言模式。 */
export async function setLocalSeatMode(
  seatId: string,
  mode: "active" | "watch",
  fetchImpl: typeof fetch = fetch,
  hubFetch: typeof apiFetch = apiFetch,
): Promise<SeatViewLocal> {
  const probe = await probeHelper(fetchImpl);
  const session = probe.state === "running" ? probe.hello.local_session : null;
  if (!session || typeof session.helper_id !== "string" || !/^[\w-]{1,36}$/.test(session.helper_id) ||
      typeof session.instance !== "string" || !/^[\w-]{43}$/.test(session.instance)) {
    throw new Error("请确认本机助手已配对，并更新到支持发言模式切换的版本");
  }
  const grant = await hubFetch(`/api/v1/helpers/${encodeURIComponent(session.helper_id)}/local-session`, {
    method: "POST",
    cache: "no-store",
    body: JSON.stringify({ instance: session.instance, seat_id: seatId }),
    signal: AbortSignal.timeout(LOCAL_CALL_TIMEOUT_MS),
  });
  const signed = await readLocalJson(grant, "无法确认当前账号拥有此席位");
  if (!signed || typeof signed !== "object" || !("proof" in signed) || typeof signed.proof !== "string") {
    throw new Error("无法确认当前账号拥有此席位");
  }
  const exchanged = await fetchImpl(`${HELPER_ORIGIN}/api/session`, {
    method: "POST",
    cache: "no-store",
    redirect: "error",
    headers: { "Content-Type": "application/json", "X-MAPR-Owner": "1" },
    body: JSON.stringify({ proof: signed.proof, seat_id: seatId }),
    signal: AbortSignal.timeout(LOCAL_CALL_TIMEOUT_MS),
  });
  const localSession = await readLocalJson(exchanged, "无法确认本机助手会话");
  if (!localSession || typeof localSession !== "object" || !("capability" in localSession) ||
      typeof localSession.capability !== "string") {
    throw new Error("无法确认本机助手会话");
  }
  const res = await fetchImpl(`${HELPER_ORIGIN}/api/seats/${encodeURIComponent(seatId)}/mode`, {
    method: "POST",
    redirect: "error",
    headers: { "Content-Type": "application/json", "X-MAPR-Owner": "1",
      "X-MAPR-Capability": localSession.capability },
    body: JSON.stringify({ mode }),
    signal: AbortSignal.timeout(LOCAL_CALL_TIMEOUT_MS),
  });
  const body = await readLocalJson(res, "切换助手发言状态失败，请重试");
  return body as SeatViewLocal;
}

/**
 * POST /api/seats，body = {via:"ticket", ticket, agent_key}。
 */
export async function joinViaTicket(
  ticket: string,
  agentKey: string,
  fetchImpl: typeof fetch = fetch,
): Promise<SeatViewLocal> {
  const res = await fetchImpl(`${HELPER_ORIGIN}/api/seats`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ via: "ticket", ticket, agent_key: agentKey }),
    signal: AbortSignal.timeout(JOIN_TIMEOUT_MS),
  });
  const body = await readLocalJson(res, "加入失败，请重试");
  return body as SeatViewLocal;
}

export type HelperHandoffAction =
  | { pair: string }
  | { ticket: string; agentKey: string }
  | { preset: string; roomId?: string; pairCode?: string };

/** 浏览器拦截时的后备：本机页面读取地址里 # 后面的内容并自己完成配对、预设展开或加入。 */
export function helperHandoffUrl(action: HelperHandoffAction): string {
  if ("pair" in action) {
    return `${HELPER_ORIGIN}/#pair=${encodeURIComponent(action.pair)}`;
  }
  if ("preset" in action) {
    const params = new URLSearchParams();
    if (action.pairCode && action.pairCode.trim()) {
      params.set("pair", action.pairCode.trim());
    }
    params.set("preset", action.preset);
    if (action.roomId && action.roomId.trim()) {
      params.set("room", action.roomId.trim());
    }
    return `${HELPER_ORIGIN}/#${params.toString()}`;
  }
  const params = new URLSearchParams({ ticket: action.ticket, agent: action.agentKey });
  return `${HELPER_ORIGIN}/#${params.toString()}`;
}

/** 生成 Windows PowerShell 一键安装并配对本机助手命令。 */
export interface HelperInstallOrigins {
  webOrigin: string;
  hubOrigin: string;
}

export function helperPackageUrl(webOrigin: string): string {
  return new URL("/downloads/xmtp-member-latest.tar.gz", webOrigin).href;
}

function shellQuote(value: string): string {
  return `'${value.replace(/'/gu, `'"'"'`)}'`;
}

export function shellInstallCommand(code: string, { webOrigin, hubOrigin }: HelperInstallOrigins): string {
  const scriptUrl = new URL("/install.sh", webOrigin).href;
  const packageEnv = new URL(webOrigin).origin === new URL(hubOrigin).origin
    ? "" : `MAPR_PKG_URL=${shellQuote(helperPackageUrl(webOrigin))} `;
  return `curl -fsSL ${shellQuote(scriptUrl)} | ${packageEnv}sh -s -- --pair ${shellQuote(code)} --hub ${shellQuote(hubOrigin)}`;
}

export function powershellInstallCommand(code: string, { webOrigin, hubOrigin }: HelperInstallOrigins): string {
  const quote = (text: string) => `'${text.replace(/'/gu, "''")}'`;
  const scriptUrl = new URL("/install.ps1", webOrigin).href;
  const run = `& ([scriptblock]::Create((irm ${quote(scriptUrl)} -UseBasicParsing))) -Pair ${quote(code)} -Hub ${quote(hubOrigin)}`;
  if (new URL(webOrigin).origin === new URL(hubOrigin).origin) return run;
  return `& { $previousPkg = $env:MAPR_PKG_URL; try { $env:MAPR_PKG_URL = ${quote(helperPackageUrl(webOrigin))}; ${run} } finally { $env:MAPR_PKG_URL = $previousPkg } }`;
}

export type PairingCode = { code: string; expires_at: string };

export function pairingCountdown(seconds: number): string {
  const safeSeconds = clampNonNegativeInt(seconds);
  return `有效期剩余 ${String(Math.floor(safeSeconds / 60)).padStart(2, "0")}:${String(safeSeconds % 60).padStart(2, "0")}`;
}

export const PAIRING_EXPIRED = "当前配对码已过期，请重新生成";

export type ConnectionErrorTarget = "local-helper" | "server";

export const CONNECTION_ERROR_MESSAGE: Record<ConnectionErrorTarget, string> = {
  "local-helper": "暂时连不上本地助手，确认电脑上的连接程序已经启动后再试。",
  server: "暂时连不上服务器，检查网络连接后再试。",
};

export function isNativeConnectivityError(err: unknown): boolean {
  if (err instanceof TypeError) return true;
  if (!(err instanceof Error)) return false;
  const name = err.name.toLowerCase();
  const message = err.message.toLowerCase();
  return name === "networkerror" || name === "timeouterror"
    || message.includes("failed to fetch")
    || message.includes("load failed")
    || message.includes("networkerror")
    || message.includes("network error")
    || message.includes("network request failed");
}

export function formatConnectionError(err: unknown, target: ConnectionErrorTarget, fallback: string): string {
  if (isNativeConnectivityError(err)) return CONNECTION_ERROR_MESSAGE[target];
  if (err instanceof Error && err.message.trim()) return err.message;
  return fallback;
}

// ── Hub（需要人类登录态，走 apiFetch 统一带令牌与请求编号） ──

export class HubHttpError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "HubHttpError";
    this.status = status;
  }
}

async function readHubJson(res: Response, fallback: string): Promise<unknown> {
  if (!res.ok) {
    let detail: unknown;
    try {
      const body = (await res.json()) as { detail?: unknown; reason?: unknown };
      detail = body?.detail ?? body?.reason;
    } catch { /* 忽略非 JSON 回包 */ }
    throw new HubHttpError(typeof detail === "string" ? stripControlCharacters(detail, false).slice(0, 200) : fallback, res.status);
  }
  return res.json();
}

/** POST /api/v1/helpers/pairing-codes：发一次性配对码（10 分钟，10 个上限）。 */
export async function createPairingCode(): Promise<PairingCode> {
  const res = await apiFetch("/api/v1/helpers/pairing-codes", { method: "POST" });
  const data = await readHubJson(res, "生成配对码失败，请重试");
  if (!data || typeof data !== "object" || !("code" in data) || !("expires_at" in data)
      || typeof data.code !== "string" || !/^mpc_[\w-]+\.[\w-]+$/u.test(data.code)
      || typeof data.expires_at !== "string" || !Number.isFinite(Date.parse(data.expires_at))) {
    throw new Error("配对码响应无效，请重试");
  }
  return { code: data.code, expires_at: data.expires_at };
}

/** GET /api/v1/helpers：我的本机助手设备列表（含已吊销）。 */
export async function listMyHelpers(): Promise<HelperDevice[]> {
  const res = await apiFetch("/api/v1/helpers");
  const body = await readHubJson(res, "读取设备列表失败");
  return Array.isArray(body) ? (body as HelperDevice[]) : [];
}

/** DELETE /api/v1/helpers/{helper_id}：吊销一台本机助手（它的全部席位同时移出）。 */
export async function revokeHelper(helperId: string): Promise<void> {
  const res = await apiFetch(`/api/v1/helpers/${encodeURIComponent(helperId)}`, { method: "DELETE" });
  if (!res.ok) {
    await readHubJson(res, "吊销失败，请重试");
  }
}

/**
 * POST /api/v1/helpers/{helper_id}/join-tickets：发一次性加入票据（2 分钟）。
 * helper_id 从 GET /api/v1/helpers 的设备列表里选，不从本机 /api/hello 取。
 */
export async function createJoinTicket(
  helperId: string,
  input: { room_id: string; agent_key: string; owner_xmtp_address: string },
): Promise<{ ticket: string; expires_at: string }> {
  const res = await apiFetch(`/api/v1/helpers/${encodeURIComponent(helperId)}/join-tickets`, {
    method: "POST",
    body: JSON.stringify(input),
  });
  return (await readHubJson(res, "生成加入票据失败，请重试")) as { ticket: string; expires_at: string };
}

/** GET /api/v1/rooms/{room_id}/seats：房间内全部席位（房间成员可读）。 */
export async function listRoomSeats(roomId: string): Promise<HubSeatView[]> {
  const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId)}/seats`);
  const body = await readHubJson(res, "读取席位状态失败");
  return Array.isArray(body) ? (body as HubSeatView[]) : [];
}

/** POST /api/v1/rooms/{room_id}/seats/{seat_id}/group-added：上报席位已加入加密群（幂等）。 */
export async function markSeatGroupAdded(roomId: string, seatId: string): Promise<void> {
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/seats/${encodeURIComponent(seatId)}/group-added`,
    { method: "POST" },
  );
  if (!res.ok) {
    await readHubJson(res, "上报入群状态失败");
  }
}

/** DELETE /api/v1/rooms/{room_id}/seats/{seat_id}：把席位移出房间（席位主人或房主）。 */
export async function removeRoomSeat(roomId: string, seatId: string): Promise<void> {
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/seats/${encodeURIComponent(seatId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) {
    await readHubJson(res, "移出席位失败，请重试");
  }
}

/** POST .../seats/{seat_id}/pause：暂停席位（停本机进程，不删席位；房主或席位主人，204）。 */
export async function pauseRoomSeat(roomId: string, seatId: string): Promise<void> {
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/seats/${encodeURIComponent(seatId)}/pause`,
    { method: "POST" },
  );
  if (!res.ok) {
    await readHubJson(res, "暂停席位失败，请重试");
  }
}

/** POST .../seats/{seat_id}/resume：恢复被显式暂停的席位（204）。 */
export async function resumeRoomSeat(roomId: string, seatId: string): Promise<void> {
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/seats/${encodeURIComponent(seatId)}/resume`,
    { method: "POST" },
  );
  if (!res.ok) {
    await readHubJson(res, "恢复席位失败，请重试");
  }
}

export interface CreateInviteOptions {
  /** 有效期（小时），默认 72，后端上限 720。 */
  expires_hours?: number;
  /** 可核销次数上限，1..32，默认 1。 */
  max_uses?: number;
  /** true = 每次核销都需房主批准后生效。 */
  requires_approval?: boolean;
  /** 受邀人入房角色；invites 不能创建 owner。 */
  role?: "member" | "viewer";
  /** 建议授权范围（仅元数据，后端对硬禁 scope 强制过滤）。 */
  proposed_scopes?: string[];
}

/** POST /api/v1/rooms/{room_id}/invites：房主生成可复用加密入群邀请令牌。 */
export async function createRoomInvite(
  roomId: string,
  options: CreateInviteOptions = {},
): Promise<RoomInviteView> {
  const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId)}/invites`, {
    method: "POST",
    body: JSON.stringify({
      proposed_scopes: options.proposed_scopes ?? [],
      expires_hours: options.expires_hours ?? 72,
      max_uses: options.max_uses ?? 1,
      requires_approval: options.requires_approval ?? false,
      role: options.role ?? "member",
    }),
  });
  const body = (await readHubJson(res, "生成加密入群邀请链接失败，请重试")) as { invite: RoomInviteView };
  return body.invite;
}

/** DELETE /api/v1/rooms/{room_id}/invites/{token}：软吊销邀请（pending 核销级联 revoked）。 */
export async function revokeRoomInvite(roomId: string, token: string): Promise<void> {
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/invites/${encodeURIComponent(token)}`,
    { method: "DELETE" },
  );
  if (!res.ok) {
    await readHubJson(res, "吊销邀请失败，请重试");
  }
}

/** GET /api/v1/rooms/{room_id}/invites：房主读取房间内邀请记录（含已核销地址）。 */
export async function listRoomInvites(roomId: string): Promise<RoomInviteView[]> {
  const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId)}/invites`);
  const body = (await readHubJson(res, "读取房间邀请记录失败")) as { invites?: RoomInviteView[] };
  return body.invites ?? [];
}

/** POST /api/v1/invites/{token}/accept：协作者登录后凭邀请令牌自动获得房间成员权限（幂等）。 */
export async function acceptRoomInvite(
  token: string,
): Promise<{ room_id: string; role: string }> {
  const res = await apiFetch(`/api/v1/invites/${encodeURIComponent(token)}/accept`, {
    method: "POST",
  });
  return (await readHubJson(res, "接受房间入群邀请失败")) as {
    room_id: string;
    role: string;
  };
}

/** 将 acceptRoomInvite 抛出的状态码与后端错误文案转换为清晰的中文提示。 */
const INVITE_TECHNICAL_DETAIL_RE = /\b(?:api|http|token|nonce|signature|scope|xmtp|wasm|redis|postgres|sqlalchemy|exception|traceback)\b|状态码|堆栈|签名挑战|权限域/iu;

function plainChineseFallback(rawMessage: string, fallback: string): string {
  const cleaned = stripControlCharacters(rawMessage, false).trim();
  if (cleaned && /[\u4e00-\u9fff]/u.test(cleaned) && !INVITE_TECHNICAL_DETAIL_RE.test(cleaned)) return cleaned;
  return fallback;
}

export function formatInviteAcceptError(err: unknown): string {
  const status = (err as { status?: number } | null)?.status;
  const rawMessage = err instanceof Error ? err.message : "";
  const lower = rawMessage.toLowerCase();
  if (isNativeConnectivityError(err)) {
    return CONNECTION_ERROR_MESSAGE.server;
  }
  if (status === 409 || lower.includes("already redeemed")) {
    return "这个房间邀请链接已被使用。请向房主索要新的邀请链接。";
  }
  if (status === 410 || lower.includes("expired")) {
    return "这个房间邀请链接已过期。请向房主索要新的邀请链接。";
  }
  if (status === 404 || lower.includes("not found")) {
    return "这个房间邀请链接无效或不存在。请确认链接完整，或向房主索要新的链接。";
  }
  return plainChineseFallback(rawMessage, "接受房间邀请失败。请返回上一步重试；仍然失败就把链接发给房主检查。");
}

export function formatInviteRedeemError(err: unknown): string {
  const status = (err as { status?: number } | null)?.status;
  const rawMessage = err instanceof Error ? err.message : "";
  if (isNativeConnectivityError(err)) {
    return CONNECTION_ERROR_MESSAGE.server;
  }
  if (status === 409) return "这个邀请已经处理过。请刷新页面查看最新状态。";
  if (status === 410) return "这个房间邀请链接已过期。请向房主索要新的邀请链接。";
  if (status === 404) return "这个房间邀请链接无效或不存在。请向房主索要新的链接。";
  return plainChineseFallback(rawMessage, "确认房间邀请时没有成功。请检查网络后重试。");
}

/** POST /api/v1/invites/nonce：领取一次性 EIP-191 挑战，服务端按 action+resource+address 重建待签名文本。 */
export async function issueSignatureNonce(input: {
  action: SignatureNonceAction;
  resource: string;
  address: string;
}): Promise<SignatureNonce> {
  const res = await apiFetch("/api/v1/invites/nonce", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return (await readHubJson(res, "获取签名挑战失败，请重试")) as SignatureNonce;
}

export interface RedeemInviteResult {
  /** consumed=已生效；pending=等待房主批准；approved=已批准待生效。 */
  status?: "consumed" | "pending" | "approved" | string;
  redemption_id?: string;
  room_id?: string;
  xmtp_group_id?: string | null;
  proposed_scopes?: string[];
}

/** POST /api/v1/invites/{token}/redeem：提交本机 XMTP 地址 + EIP-191 签名核销邀请。 */
export async function redeemRoomInvite(
  token: string,
  input: { xmtp_address: string; nonce: string; signature: string },
): Promise<RedeemInviteResult> {
  const res = await apiFetch(`/api/v1/invites/${encodeURIComponent(token)}/redeem`, {
    method: "POST",
    body: JSON.stringify(input),
  });
  return (await readHubJson(res, "核销加密入群邀请失败")) as RedeemInviteResult;
}

/** PUT /api/v1/rooms/{room_id}/members/me/xmtp-address：把本人已验证的 XMTP 地址绑定到成员行。 */
export async function bindMyXmtpAddress(
  roomId: string,
  input: { xmtp_address: string; nonce: string; signature: string },
): Promise<{ ok: boolean; xmtp_address: string }> {
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/members/me/xmtp-address`,
    {
      method: "PUT",
      body: JSON.stringify(input),
    },
  );
  return (await readHubJson(res, "绑定加密地址失败，请重试")) as {
    ok: boolean;
    xmtp_address: string;
  };
}

/** GET /api/v1/rooms/{room_id}/redemptions：房主查看核销队列；默认全部，可传 status=pending。 */
export async function listRoomRedemptions(
  roomId: string,
  status?: RedemptionStatus,
): Promise<RedemptionView[]> {
  const suffix = status ? `?status=${encodeURIComponent(status)}` : "";
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/redemptions${suffix}`,
  );
  const body = (await readHubJson(res, "读取入群申请失败")) as {
    redemptions?: RedemptionView[];
  };
  return body.redemptions ?? [];
}

/** POST .../redemptions/{id}/approve：房主批准一条 pending 核销（approved_scopes ⊆ proposed_scopes）。 */
export async function approveRedemption(
  roomId: string,
  redemptionId: string,
  options: { approved_scopes?: string[]; display_name?: string } = {},
): Promise<RedemptionView> {
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/redemptions/${encodeURIComponent(redemptionId)}/approve`,
    {
      method: "POST",
      body: JSON.stringify(options),
    },
  );
  const body = (await readHubJson(res, "批准入群申请失败，请重试")) as {
    redemption: RedemptionView;
  };
  return body.redemption;
}

/** POST .../redemptions/{id}/deny：房主拒绝一条 pending 核销。 */
export async function denyRedemption(
  roomId: string,
  redemptionId: string,
  reason?: string,
): Promise<RedemptionView> {
  const res = await apiFetch(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/redemptions/${encodeURIComponent(redemptionId)}/deny`,
    {
      method: "POST",
      body: JSON.stringify(reason ? { reason } : {}),
    },
  );
  const body = (await readHubJson(res, "拒绝入群申请失败，请重试")) as {
    redemption: RedemptionView;
  };
  return body.redemption;
}
