/**
 * 云端席位自查（WP5/WP6）：没有本机 helper 的云端 Agent 周期性向 Hub 查询
 * 自己席位的生命周期。通知可能丢失，自查是兜底；被撤即 fail-closed 停跑。
 *
 *   GET  /api/v1/agent-seats/{seat_id}        → {seat_id, room_id, source, group_status, paused_at, removed_at}
 *   POST /api/v1/agent-seats/{seat_id}/token  → {agent_token}
 *
 * 状态映射：
 *   removed_at 非空 / group_status === "removed" / HTTP 403 / HTTP 404 → "removed"（一律按被撤处理）
 *   paused_at 非空                                                   → "paused"
 *   其余 200                                                         → "active"
 *   网络错误 / 5xx / 401 / 响应解析失败                               → "unknown"（下次再查，不误停）
 *
 * 令牌只在 "active" 时续约；续约失败不改判状态，旧令牌原样返回。
 * 任何返回值/错误都不带令牌、签名或响应原文。
 */
import { explicitRevocation } from "../pairingCredentials.ts";
import { strictIsoTimestampMs } from "../textBoundary.ts";
import { hubRequestInit, readJsonResponseBounded } from "../hubHttp.ts";
import { createSeatLease, SEAT_POLL_INTERVAL_MS, type LeaseState } from "./hubClient.ts";
import { SEAT_ID_RE } from "./seats.ts";

export type CloudSeatState = "active" | "paused" | "removed" | "unknown";

export interface CloudSeatCheck {
  state: CloudSeatState;
  /** Credentials are safe to clear only after an explicit response from the seat API. */
  confirmedRemoval?: true;
  /** Hub 回传的暂停/撤除时间戳（ISO 字符串），无则 null。 */
  pausedAt: string | null;
  removedAt: string | null;
  /** 续约成功时是新令牌，否则与调用方传入的一致。 */
  agentToken: string;
  tokenRenewed: boolean;
  /** 最后一次状态查询的 HTTP 状态码；网络层失败为 0。 */
  httpStatus: number;
}

export interface CloudSeatClientOptions {
  hubOrigin: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
  signal?: AbortSignal;
}

const REQUEST_TIMEOUT_MS = 15_000;
const PRINTABLE_ASCII_RE = /^[\x21-\x7E]+$/;

function validAgentTokenText(value: unknown): value is string {
  return typeof value === "string" && value.length <= 2048 && PRINTABLE_ASCII_RE.test(value);
}

function validSeatTimestamp(value: unknown): value is string {
  return (
    typeof value === "string" &&
    value.length <= 64 &&
    strictIsoTimestampMs(value) !== null
  );
}

interface ApiResult {
  status: number;
  body: unknown | null;
}

async function callSeatApi(
  base: string,
  method: "GET" | "POST",
  apiPath: string,
  agentToken: string,
  fetchImpl: typeof fetch,
  timeoutMs: number,
  signal?: AbortSignal,
): Promise<ApiResult> {
  let res: Response;
  try {
    res = await fetchImpl(`${base}${apiPath}`, hubRequestInit({
      method,
      headers: { Authorization: `Bearer ${agentToken}` },
    }, timeoutMs, signal));
  } catch {
    return { status: 0, body: null };
  }
  if (res.status === 204) return { status: res.status, body: null };
  try {
    return { status: res.status, body: await readJsonResponseBounded(res) };
  } catch {
    return { status: res.status, body: null };
  }
}

/** 单次席位自查；renewToken=true 且席位 active 时顺带续约。 */
export async function checkCloudSeat(
  options: CloudSeatClientOptions & { seatId: string; agentToken: string; renewToken?: boolean }
): Promise<CloudSeatCheck> {
  if (!SEAT_ID_RE.test(options.seatId) || !validAgentTokenText(options.agentToken)) {
    throw new Error("invalid_cloud_seat_input");
  }
  if (!validHubOrigin(options.hubOrigin)) {
    throw new Error("invalid_cloud_seat_input");
  }
  validTimeoutMs(options.timeoutMs);
  if (!validHubOrigin(options.hubOrigin)) {
    throw new Error("invalid_cloud_seat_input");
  }
  const base = options.hubOrigin.replace(/\/+$/, "");
  const fetchImpl = options.fetchImpl ?? fetch;
  const timeoutMs = validTimeoutMs(options.timeoutMs);
  const seatPath = `/api/v1/agent-seats/${encodeURIComponent(options.seatId)}`;
  const fail = (state: "removed" | "unknown" | "paused", httpStatus: number): CloudSeatCheck => ({
    state,
    pausedAt: null,
    removedAt: null,
    agentToken: options.agentToken,
    tokenRenewed: false,
    httpStatus,
  });

  const res = await callSeatApi(base, "GET", seatPath, options.agentToken, fetchImpl, timeoutMs, options.signal);
  const detail = ownDetail(res.body);
  if (explicitRevocation(res.status, res.body) ||
      (res.status === 403 && detail === "Agent account required") ||
      (res.status === 404 && detail === "Seat not found")) {
    return { ...fail("removed", res.status), confirmedRemoval: true };
  }
  // Preserve fail-closed on ambiguous 403/404 responses without deleting local credentials.
  if (res.status === 403 || res.status === 404) return fail("removed", res.status);
  if (Array.isArray(res.body)) return fail("unknown", res.status);
  if (res.status !== 200 || !res.body || typeof res.body !== "object") {
    return fail("unknown", res.status);
  }

  const body = res.body as Record<string, unknown>;
  const invalidTimestamp = (body.paused_at != null && !validSeatTimestamp(body.paused_at)) ||
    (body.removed_at != null && !validSeatTimestamp(body.removed_at));
  if (invalidTimestamp && body.seat_id === options.seatId && body.group_status === "removed") {
    return { ...fail("removed", res.status), confirmedRemoval: true };
  }
  if (body.seat_id !== options.seatId ||
      (body.group_status !== "pending" && body.group_status !== "added" && body.group_status !== "removed") ||
      invalidTimestamp) {
    return fail("unknown", res.status);
  }
  const pausedAt = typeof body.paused_at === "string" ? body.paused_at : null;
  const removedAt = typeof body.removed_at === "string" ? body.removed_at : null;
  if (removedAt || body.group_status === "removed") {
    return { ...fail("removed", res.status), pausedAt, removedAt, confirmedRemoval: true };
  }
  if (pausedAt) {
    return { ...fail("paused", res.status), pausedAt };
  }

  let agentToken = options.agentToken;
  let tokenRenewed = false;
  if (options.renewToken) {
    const renew = await callSeatApi(base, "POST", `${seatPath}/token`, options.agentToken, fetchImpl, timeoutMs, options.signal);
    if (noDetail(renew)) return okNoRenew(agentToken, res.status);
    if (explicitRevocation(renew.status, renew.body) || (renew.status === 409 && renew.body && typeof renew.body === "object" && "detail" in renew.body && renew.body.detail === "Seat removed")) return { ...fail("removed", renew.status), confirmedRemoval: true };
    if (renew.status === 409 && renew.body && typeof renew.body === "object" && "detail" in renew.body && renew.body.detail === "Seat paused") {
      return fail("paused", renew.status);
    }
    const tok = hasOwnRenewField(renew.body, "agent_token") ? (renew.body as Record<string, unknown>).agent_token : null;
    if (renew.status === 200 && validAgentTokenText(tok)) {
      agentToken = tok;
      tokenRenewed = true;
    }
  }
  return { state: "active", pausedAt: null, removedAt: null, agentToken, tokenRenewed, httpStatus: res.status };
}

export interface CloudSeatPoller {
  /** 停止轮询（幂等）。 */
  stop(): void;
  /** 立即自查，并复用正在进行的自查。 */
  checkNow(): Promise<void>;
  state(): LeaseState;
  signal(): AbortSignal;
}

/**
 * 周期性自查席位状态，给云端 Agent 的 index.ts 十行接线用。
 * 首次 tick 立即执行，之后按 intervalMs。
 * - removed：触发一次 onRemoved 后自动停止轮询（席位被撤即终点）；
 * - 首次确认暂停状态及后续切换：onPaused(true/false)；
 * - 续约成功：onToken(newToken)。
 * 定时器 unref，不阻止进程退出。
 */
export function startCloudSeatPolling(
  options: CloudSeatClientOptions & {
    seatId: string;
    agentToken: string;
    renewToken?: boolean;
    intervalMs?: number;
    now?: () => number;
    onState?: (state: LeaseState) => void;
    onToken?: (agentToken: string) => void | Promise<void>;
    onPaused?: (paused: boolean) => void;
    onRemoved?: (confirmed: boolean) => void | Promise<void>;
  }
): CloudSeatPoller {
  if (!SEAT_ID_RE.test(options.seatId) || !validAgentTokenText(options.agentToken)) {
    throw new Error("invalid_cloud_seat_input");
  }
  if (!validHubOrigin(options.hubOrigin)) {
    throw new Error("invalid_cloud_seat_input");
  }
  validTimeoutMs(options.timeoutMs);
  let stopped = false;
  let lastPaused: boolean | undefined;
  let agentToken = options.agentToken;
  let timer: ReturnType<typeof setInterval> | null = null;
  const lifetime = new AbortController();
  const now = options.now ?? (() => performance.now());
  const publishAvailability = (paused: boolean) => {
    if (lastPaused === paused) return;
    lastPaused = paused;
    options.onPaused?.(paused);
  };
  const lease = createSeatLease({ now, onState: (state) => {
    options.onState?.(state);
    if (!stopped && state !== "revoked") publishAvailability(state !== "online");
  } });

  const tick = async (renewToken: boolean): Promise<void> => {
    if (stopped) return;
    const startedAt = now();
    const res = await checkCloudSeat({
      hubOrigin: options.hubOrigin,
      fetchImpl: options.fetchImpl,
      timeoutMs: options.timeoutMs,
      seatId: options.seatId,
      agentToken,
      renewToken,
      signal: lifetime.signal,
    });
    if (stopped) return;
    if (res.tokenRenewed) {
      await options.onToken?.(res.agentToken);
      if (stopped) return;
      agentToken = res.agentToken;
    }
    if (res.state === "removed") {
      lease.suspend("revoked");
      stopped = true;
      if (timer) clearInterval(timer);
      await options.onRemoved?.(res.confirmedRemoval === true);
      return;
    }
    if (res.state === "unknown") {
      if (lease.state() === "stale_lease") publishAvailability(true);
      return;
    }
    if (res.state === "paused") lease.suspend("paused");
    else lease.verify(startedAt);
  };

  let checking: Promise<void> | undefined;
  const checkNow = (renewToken = false): Promise<void> => {
    checking ??= tick(renewToken).finally(() => { checking = undefined; });
    return checking;
  };
  void checkNow(options.renewToken).catch(() => {});
  const configuredInterval = options.intervalMs ?? SEAT_POLL_INTERVAL_MS;
  const intervalMs = Number.isSafeInteger(configuredInterval) && configuredInterval >= 1 && configuredInterval <= 2_147_483_647
    ? configuredInterval : SEAT_POLL_INTERVAL_MS;
  timer = setInterval(() => void checkNow(options.renewToken).catch(() => {}), intervalMs);
  timer.unref();
  return {
    checkNow: () => checkNow(),
    state: lease.state,
    signal: lease.signal,
    stop() {
      stopped = true;
      lifetime.abort();
      lease.suspend("paused");
      if (timer) clearInterval(timer);
      timer = null;
    },
  };
}

const MAX_REQUEST_TIMEOUT_MS = 60_000;

function validHubOrigin(value: unknown): value is string {
  if (typeof value !== "string" || value.length === 0 || value.length > 2048 || value !== value.trim()) return false;
  if (/[\s\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(value)) return false;
  try {
    const url = new URL(value);
    return (url.protocol === "https:" || url.protocol === "http:") &&
      !url.username && !url.password && !url.search && !url.hash && url.pathname === "/";
  } catch {
    return false;
  }
}

function validTimeoutMs(value: number | undefined): number {
  const timeout = value ?? REQUEST_TIMEOUT_MS;
  if (!Number.isSafeInteger(timeout) || timeout < 1 || timeout > MAX_REQUEST_TIMEOUT_MS) {
    throw new Error("invalid_cloud_seat_input");
  }
  return timeout;
}

function hasOwnRenewField(body: unknown, key: string): boolean {
  return body !== null && typeof body === "object" && !Array.isArray(body) && Object.hasOwn(body, key);
}

function ownDetail(body: unknown): unknown {
  return body && typeof body === "object" && !Array.isArray(body) && Object.hasOwn(body, "detail")
    ? (body as Record<string, unknown>).detail
    : null;
}

function noDetail(res: ApiResult): boolean {
  return res.status === 409 && res.body !== null && typeof res.body === "object" && !Array.isArray(res.body) && !Object.hasOwn(res.body, "detail");
}

function okNoRenew(agentToken: string, httpStatus: number): CloudSeatCheck {
  return { state: "active", pausedAt: null, removedAt: null, agentToken, tokenRenewed: false, httpStatus };
}
