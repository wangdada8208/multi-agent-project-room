import { projectHubActivityEvent, projectHubCheckpoint, type SignedLedgerCheckpoint } from "../activity.ts";
import type { HubActivityIngestResult, HubSafeActivityEvent } from "../hubContracts.generated.ts";
import { explicitRevocation } from "../pairingCredentials.ts";
import { closeResponseBody, hubRequestInit, readJsonResponseBounded } from "../hubHttp.ts";
import { isPrintableAsciiText } from "../textBoundary.ts";
import { HubError } from "./hubError.ts";
import type {
  CreateSeatRequest,
  HeartbeatResponse,
  HubRoom,
  PairResponse,
  SeatGrant,
  SeatStatus,
} from "./types.ts";

/**
 * 本机助手访问 Hub 的唯一出口。除 pair 外，全部带 `Authorization: Bearer <helperToken>`。
 * 端点定义见 backend/app/helper/routes.py。
 * 失败时抛 HubError(status)，错误信息不得包含令牌、配对码或响应原文：
 * FastAPI 的 422 详情会照抄请求字段，直接回显可能带出敏感值。
 */
export { HubError };

export type LeaseState = "online" | "stale_lease" | "paused" | "revoked";

export const SEAT_POLL_INTERVAL_MS = 30_000;
// One missed verification cannot extend authorization. Use a monotonic clock
// so changing the system time cannot resurrect a deadline.
export const SEAT_LEASE_MS = 45_000;

export function createSeatLease({
  now = () => performance.now(),
  onState,
}: { now?: () => number; onState?: (state: LeaseState) => void } = {}) {
  let state: LeaseState = "stale_lease";
  let deadline = 0;
  let controller = new AbortController();
  let expiry: ReturnType<typeof setTimeout> | undefined;
  controller.abort(new DOMException(state, "AbortError"));

  function suspend(next: Exclude<LeaseState, "online">) {
    if (state === "revoked") return;
    clearTimeout(expiry);
    deadline = 0;
    if (state === next) return;
    state = next;
    controller.abort(new DOMException(next, "AbortError"));
    onState?.(next);
  }

  function expire() {
    if (state === "online" && !Number.isFinite(now())) suspend("stale_lease");
    if (state === "online" && now() >= deadline) suspend("stale_lease");
  }

  return {
    verify(verifiedAt: number) {
      expire();
      const current = now();
      if (!Number.isFinite(verifiedAt) || !Number.isFinite(current)) return;
      if (state === "revoked" || verifiedAt > current || verifiedAt + SEAT_LEASE_MS <= current) return;
      if (state !== "online" && verifiedAt + SEAT_LEASE_MS <= deadline) deadline = verifiedAt - 1;
      if (verifiedAt + SEAT_LEASE_MS <= deadline) return;
      deadline = verifiedAt + SEAT_LEASE_MS;
      clearTimeout(expiry);
      expiry = setTimeout(expire, Math.max(0, Math.ceil(deadline - now())));
      expiry.unref();
      if (state === "online") return;
      controller = new AbortController();
      state = "online";
      onState?.(state);
    },
    suspend,
    state() {
      expire();
      return state;
    },
    signal() {
      expire();
      return controller.signal;
    },
  };
}

export interface HubClient {
  /** POST /api/v1/helpers/pair（无登录，配对码本身就是授权） */
  pair(code: string, deviceName: string, platform: string): Promise<PairResponse>;
  /** GET /api/v1/helpers/me/rooms：主人能看到的房间，供本机页面选择 */
  listRooms(): Promise<HubRoom[]>;
  /** POST /api/v1/helpers/me/seats */
  createSeat(req: CreateSeatRequest): Promise<SeatGrant>;
  /** GET /api/v1/helpers/me/seats/{seatId}：刷新 xmtp_group_id（房主晚于入座才建群时） */
  getSeat(seatId: string): Promise<{ xmtp_group_id: string | null; group_status: "pending" | "added" | "removed" }>;
  /** POST /api/v1/helpers/me/seats/{seatId}/token：换一张新的 Agent 访问令牌 */
  refreshAgentToken(seatId: string): Promise<{ agent_token: string }>;
  /** DELETE /api/v1/helpers/me/seats/{seatId} */
  deleteSeat(seatId: string): Promise<void>;
  /** POST /api/v1/helpers/me/heartbeat，每 30 秒一次 */
  heartbeat(body: {
    agents: { key: string; kind: string; version?: string }[];
    seats: { seat_id: string; status: SeatStatus }[];
  }): Promise<HeartbeatResponse>;
  /** POST /api/v1/helpers/me/activity：批量上报仅元数据活动事件（WP4） */
  reportActivity(events: HubSafeActivityEvent[]): Promise<HubActivityIngestResult>;
  /** POST /api/v1/helpers/me/activity/checkpoints：上报 EIP-191 签名账本锚点（WP4） */
  reportCheckpoints(checkpoints: SignedLedgerCheckpoint[]): Promise<HubActivityIngestResult>;
}

/** 所有 Hub 调用共用的超时；本机助手不能被一个卡住的 Hub 拖死。 */
const REQUEST_TIMEOUT_MS = 15_000;

type Validator<T> = (value: unknown) => T | null;

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

const own = (r: Record<string, unknown>, ...k: string[]) => k.every((x) => Object.hasOwn(r, x));

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

const CONTROL_CHARS = /[\p{Cc}\p{Cs}]/u;
const SEAT_ID_WIRE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
const XMTP_ADDRESS_WIRE_RE = /^0x[0-9a-fA-F]{40}$/;

function boundedWireString(value: unknown, maxChars: number): value is string {
  return typeof value === "string" && value.length <= maxChars && !CONTROL_CHARS.test(value);
}

function boundedNullableWireString(value: unknown, maxChars: number): value is string | null {
  return value === null || boundedWireString(value, maxChars);
}

function validSeatIdList(value: unknown): value is string[] {
  return isStringArray(value) && value.length <= 1024 && value.every((entry) => SEAT_ID_WIRE_RE.test(entry));
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((entry) => typeof entry === "string");
}

function validPairResponse(value: unknown): PairResponse | null {
  if (!isRecord(value)) return null;
  const helperId = value.helper_id;
  const helperToken = value.helper_token;
  const ownerUserId = value.owner_user_id;
  const ownerDisplayName = value.owner_display_name;
  if (!isNonEmptyString(helperId) || !isNonEmptyString(helperToken) || !isNonEmptyString(ownerUserId) || !isNonEmptyString(ownerDisplayName)) return null;
  if (!boundedWireString(helperId, 256) || !boundedWireString(helperToken, 4096) ||
      !isPrintableAsciiText(helperToken, 4096) ||
      !boundedWireString(ownerUserId, 256) || !boundedWireString(ownerDisplayName, 256)) return null;
  return {
    helper_id: helperId,
    helper_token: helperToken,
    owner_user_id: ownerUserId,
    owner_display_name: ownerDisplayName,
  };
}

function validRooms(value: unknown): HubRoom[] | null {
  if (!Array.isArray(value)) return null;
  const rooms: HubRoom[] = [];
  if (value.length > 1024) return null;
  for (const entry of value) {
    if (!isRecord(entry) || !isNonEmptyString(entry.id) || typeof entry.name !== "string" || !boundedNullableWireString(entry.xmtp_group_id, 512)) return null;
    if (!boundedWireString(entry.id, 128) || !boundedWireString(entry.name, 4096)) return null;
    if (entry.role !== "owner" && entry.role !== "member" && entry.role !== "viewer") return null;
    rooms.push({ id: entry.id, name: entry.name, xmtp_group_id: entry.xmtp_group_id, role: entry.role });
  }
  return rooms;
}

function validSeatGrant(value: unknown): SeatGrant | null {
  if (!isRecord(value)) return null;
  const seatId = value.seat_id;
  const roomId = value.room_id;
  const roomName = value.room_name;
  const agentUserId = value.agent_user_id;
  const agentUsername = value.agent_username;
  const agentToken = value.agent_token;
  if (!isNonEmptyString(seatId) || !isNonEmptyString(roomId) || !isNonEmptyString(roomName)) return null;
  if (!isNonEmptyString(agentUserId) || !isNonEmptyString(agentUsername) || !isNonEmptyString(agentToken)) return null;
  if (!boundedNullableWireString(value.xmtp_group_id, 512) || !isStringArray(value.allowed_senders)) return null;
  if (!SEAT_ID_WIRE_RE.test(seatId) || !boundedWireString(roomId, 128) || !boundedWireString(roomName, 4096) ||
      !boundedWireString(agentUserId, 256) || !boundedWireString(agentUsername, 256) ||
      !boundedWireString(agentToken, 4096) || !isPrintableAsciiText(agentToken, 4096) ||
      value.allowed_senders.length > 1024 || !value.allowed_senders.every((sender) => XMTP_ADDRESS_WIRE_RE.test(sender))) return null;
  return {
    seat_id: seatId,
    room_id: roomId,
    room_name: roomName,
    agent_user_id: agentUserId,
    agent_username: agentUsername,
    agent_token: agentToken,
    xmtp_group_id: value.xmtp_group_id,
    allowed_senders: [...value.allowed_senders],
  };
}

function validSeatGroup(value: unknown): { xmtp_group_id: string | null; group_status: "pending" | "added" | "removed" } | null {
  if (!isRecord(value) || !boundedNullableWireString(value.xmtp_group_id, 512)) return null;
  if (value.group_status !== "pending" && value.group_status !== "added" && value.group_status !== "removed") return null;
  return { xmtp_group_id: value.xmtp_group_id, group_status: value.group_status };
}

function validAgentToken(value: unknown): { agent_token: string } | null {
  if (!isRecord(value) || !isNonEmptyString(value.agent_token) ||
      !boundedWireString(value.agent_token, 4096) || !isPrintableAsciiText(value.agent_token, 4096)) return null;
  return { agent_token: value.agent_token };
}

function validHeartbeat(value: unknown): HeartbeatResponse | null {
  if (!isRecord(value) || typeof value.revoked !== "boolean" || !isStringArray(value.seats_to_stop)) return null;
  if (!own(value, "revoked", "seats_to_stop")) return null;
  if (!validSeatIdList(value.seats_to_stop)) return null;
  if (value.seats_to_pause !== undefined && !validSeatIdList(value.seats_to_pause)) return null;
  if (value.revocation_cursor !== undefined && !boundedNullableWireString(value.revocation_cursor, 256)) return null;
  const out: HeartbeatResponse = { revoked: value.revoked, seats_to_stop: [...value.seats_to_stop] };
  if (value.seats_to_pause !== undefined) out.seats_to_pause = [...value.seats_to_pause];
  if (value.revocation_cursor !== undefined) out.revocation_cursor = value.revocation_cursor as string | null;
  if (value.rooms !== undefined) {
    if (!Array.isArray(value.rooms) || value.rooms.length > 1024) return null;
    const rooms: NonNullable<HeartbeatResponse["rooms"]> = [];
    for (const entry of value.rooms) {
      if (!isRecord(entry) || !isNonEmptyString(entry.id) || !Number.isInteger(entry.settings_version)) return null;
      if (!boundedWireString(entry.id, 128) || (entry.settings_version as number) < 0 || (entry.settings_version as number) > 2147483647) return null;
      if (entry.settings_json !== null && !isRecord(entry.settings_json)) return null;
      rooms.push({
        id: entry.id,
        settings_version: entry.settings_version as number,
        settings_json: entry.settings_json as Record<string, unknown> | null,
      });
    }
    out.rooms = rooms;
  }
  return out;
}

function validActivityIngest(value: unknown): HubActivityIngestResult | null {
  if (!isRecord(value) || !Number.isSafeInteger(value.accepted) || !Number.isSafeInteger(value.duplicates)) return null;
  if ((value.accepted as number) < 0 || (value.duplicates as number) < 0) return null;
  return { accepted: value.accepted as number, duplicates: value.duplicates as number };
}

function ownGuard<T>(validator: Validator<T>, keys: readonly string[]): Validator<T> {
  return (value: unknown) => {
    if (Array.isArray(value)) return value.every((e) => isRecord(e) && own(e, ...keys)) ? validator(value) : null;
    return isRecord(value) && own(value, ...keys) ? validator(value) : null;
  };
}

function normalizedHubBase(hubOrigin: string): string | null {
  if (typeof hubOrigin !== "string" || hubOrigin.length === 0 || hubOrigin.length > 2048) return null;
  if (/[\s\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(hubOrigin)) return null;
  try {
    const parsed = new URL(hubOrigin);
    if ((parsed.protocol !== "http:" && parsed.protocol !== "https:") || parsed.username || parsed.password || parsed.search || parsed.hash) {
      return null;
    }
    return parsed.href.replace(/\/+$/, "");
  } catch {
    return null;
  }
}

export function createHubClient(
  hubOrigin: string,
  helperToken: string | null,
  fetchImpl: typeof fetch = fetch,
  lifetime?: AbortSignal,
): HubClient {
  const base = normalizedHubBase(hubOrigin);

  async function call<T>(method: string, apiPath: string, body?: unknown, authed = true, validate?: Validator<T>): Promise<T> {
    if (!base || !apiPath.startsWith("/api/") || apiPath.startsWith("//") || /[\x00-\x1f\x7f\\]/.test(apiPath)) {
      throw new HubError(0, `hub request failed: ${method} invalid target`);
    }
    const headers: Record<string, string> = {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (authed) {
      if (!helperToken) throw new HubError(401, `hub request failed: ${method} ${apiPath} not paired`);
      if (typeof helperToken !== "string" || /[\x00-\x1f\x7f]/.test(helperToken)) {
        throw new HubError(401, `hub request failed: ${method} ${apiPath} not paired`);
      }
      if (helperToken.length > 4096 || !isPrintableAsciiText(helperToken, 4096)) {
        throw new HubError(401, `hub request failed: ${method} ${apiPath} not paired`);
      }
      headers.Authorization = `Bearer ${helperToken}`;
    }
    let res: Response;
    try {
      res = await fetchImpl(`${base}${apiPath}`, hubRequestInit({
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      }, REQUEST_TIMEOUT_MS, lifetime));
    } catch {
      // 网络层错误统一收敛成 HubError(0)，不把底层异常文本（可能含 URL/代理细节）带出去。
      throw new HubError(0, `hub request failed: ${method} ${apiPath} network error`);
    }
    if (!res.ok) {
      // 只带状态码与路径：响应原文可能照抄请求内容（422），令牌与票据不外泄。
      const revocationBodyExpected = apiPath === "/api/v1/helpers/me/heartbeat" &&
        (res.status === 401 || res.status === 403);
      const errorBody = revocationBodyExpected ? await readJsonResponseBounded(res).catch(() => null) : null;
      if (!revocationBodyExpected) void closeResponseBody(res);
      const revoked = revocationBodyExpected && explicitRevocation(res.status, errorBody);
      throw new HubError(res.status, `hub request failed: ${method} ${apiPath} -> ${res.status}`, revoked);
    }
    if (res.status === 204) return undefined as T;
    try {
      const parsed = await readJsonResponseBounded(res);
      if (!validate) return parsed as T;
      const valid = validate(parsed);
      if (valid === null) throw new Error("hub_response_schema");
      return valid;
    } catch {
      throw new HubError(res.status, `hub request failed: ${method} ${apiPath} bad response`);
    }
  }

  return {
    pair: (code, deviceName, platform) =>
      call<PairResponse>("POST", "/api/v1/helpers/pair", { code, device_name: deviceName, platform }, false, ownGuard(validPairResponse, ["helper_id", "helper_token", "owner_user_id", "owner_display_name"])),
    listRooms: () => call<HubRoom[]>("GET", "/api/v1/helpers/me/rooms", undefined, true, ownGuard(validRooms, ["id", "name", "xmtp_group_id", "role"])),
    createSeat: (req) => call<SeatGrant>("POST", "/api/v1/helpers/me/seats", req, true, ownGuard(validSeatGrant, ["seat_id", "room_id", "room_name", "agent_user_id", "agent_username", "agent_token", "xmtp_group_id", "allowed_senders"])),
    getSeat: (seatId) =>
      call<{ xmtp_group_id: string | null; group_status: "pending" | "added" | "removed" }>(
        "GET",
        `/api/v1/helpers/me/seats/${encodeURIComponent(seatId)}`,
        undefined,
        true,
        ownGuard(validSeatGroup, ["xmtp_group_id", "group_status"])
      ),
    refreshAgentToken: (seatId) =>
      call<{ agent_token: string }>("POST", `/api/v1/helpers/me/seats/${encodeURIComponent(seatId)}/token`, undefined, true, ownGuard(validAgentToken, ["agent_token"])),
    deleteSeat: (seatId) => call<void>("DELETE", `/api/v1/helpers/me/seats/${encodeURIComponent(seatId)}`),
    heartbeat: (body) => call<HeartbeatResponse>("POST", "/api/v1/helpers/me/heartbeat", body, true, validHeartbeat),
    reportActivity: (events) =>
      call<HubActivityIngestResult>("POST", "/api/v1/helpers/me/activity", {
        events: events.map(projectHubActivityEvent),
      }, true, ownGuard(validActivityIngest, ["accepted", "duplicates"])),
    reportCheckpoints: (checkpoints) =>
      call<HubActivityIngestResult>("POST", "/api/v1/helpers/me/activity/checkpoints", {
        checkpoints: checkpoints.map(projectHubCheckpoint),
      }, true, ownGuard(validActivityIngest, ["accepted", "duplicates"])),
  };
}
