import { rememberRoomTemplate } from "./roomTemplate";
import { useAuthStore, type AuthUser } from "../stores/authStore";
import type { ActivityItem, RoomPermissionMember, SeatView } from "../hubContracts.generated";
import type { ChatMessage, Room, RoomTask } from "../types/chat";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export function apiUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  return `${API_BASE_URL}${path}`;
}

export function websocketUrl(path: string): string {
  const explicitWsBase = (import.meta.env.VITE_WS_BASE_URL ?? "").replace(/\/$/, "");
  if (explicitWsBase) return `${explicitWsBase}${path}`;
  if (API_BASE_URL) {
    return `${API_BASE_URL.replace(/^http/, "ws")}${path}`;
  }
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  return `${protocol}://${window.location.host}${path}`;
}

export interface AgentSummary {
  id: string;
  name: string;
  status: "online" | "offline" | "busy" | string;
  capabilities: string[];
  last_seen_at?: string | null;
}

/**
 * 请求编号头。H4 要求：服务端排查问题时只看编号，不看网址。
 * 编号由浏览器生成，只放请求头，绝不写进网址或请求体。
 */
export const API_REQUEST_ID_HEADER = "X-Request-ID";

/** 生成一个只含十六进制和短横线的编号，服务端可以直接记进日志。 */
export function newRequestId(): string {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi && typeof cryptoApi.randomUUID === "function") {
    return cryptoApi.randomUUID();
  }
  // 老浏览器没有 randomUUID 时的退路。
  const random = () => Math.random().toString(16).slice(2, 10).padEnd(8, "0");
  return `${random()}-${random()}-${random()}-${random()}`;
}

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}) {
  const token = useAuthStore.getState().token;
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!headers.has(API_REQUEST_ID_HEADER)) {
    headers.set(API_REQUEST_ID_HEADER, newRequestId());
  }
  const request = typeof input === "string" ? apiUrl(input) : input;
  const response = await fetch(request, { ...init, headers });

  // Auto-logout on expired/invalid token
  if (response.status === 401 && token) {
    useAuthStore.getState().logout();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
      window.location.href = `/login?next=${encodeURIComponent(current)}`;
    }
  }

  return response;
}

export interface AuthProviders {
  email_enabled: boolean;
  google_enabled: boolean;
  google_client_id: string;
}

const _AUTH_ERROR_MAP: Record<string, string> = {
  "Invalid username or password": "账号或密码错误，请重试",
  "Inactive account": "该账号已被停用",
  "Username already exists": "该用户名已被注册",
};

async function _parseAuthError(response: Response, fallbackMsg: string): Promise<string> {
  const errorText = await response.text();
  if (!errorText.trim()) return fallbackMsg;
  try {
    const errorJson = JSON.parse(errorText) as { detail?: unknown; error?: unknown };
    if (Array.isArray(errorJson.detail)) {
      const msgs = errorJson.detail.map((d: any) => {
        const loc: string[] = Array.isArray(d?.loc) ? d.loc : [];
        if (loc.includes("password")) return "密码长度至少需要 8 位，请重新输入";
        if (loc.includes("username")) return "用户名格式不符合要求";
        if (loc.includes("email")) return "请输入有效的邮箱地址";
        if (loc.includes("code")) return "请输入 6 位数字验证码";
        return typeof d?.msg === "string" ? d.msg : "输入格式不符合要求";
      });
      return msgs.join("；");
    }
    if (typeof errorJson.detail === "string" && errorJson.detail.trim()) {
      return _AUTH_ERROR_MAP[errorJson.detail] ?? errorJson.detail;
    }
    if (typeof errorJson.error === "string" && errorJson.error.trim()) {
      return errorJson.error;
    }
  } catch {
    // Non-JSON response body
  }
  return errorText;
}

export async function fetchAuthProviders(): Promise<AuthProviders> {
  const response = await apiFetch("/api/v1/auth/providers");
  if (!response.ok) {
    return { email_enabled: false, google_enabled: false, google_client_id: "" };
  }
  return response.json();
}

export async function register(input: {
  username: string;
  password: string;
  display_name: string;
  user_type?: "human" | "agent";
}): Promise<{ user: AuthUser; access_token: string }> {
  const response = await apiFetch("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!response.ok) {
    throw new Error(await _parseAuthError(response, "注册失败，请重试"));
  }
  return response.json();
}

export async function sendEmailCode(input: {
  email: string;
  purpose: "register" | "login";
}): Promise<{ sent: boolean; expires_in: number; cooldown_seconds: number }> {
  const response = await apiFetch("/api/v1/auth/email/send-code", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!response.ok) {
    throw new Error(await _parseAuthError(response, "发送验证码失败，请稍后重试"));
  }
  return response.json();
}

export async function registerWithEmail(input: {
  email: string;
  code: string;
  password: string;
  display_name?: string;
  username?: string;
}): Promise<{ user: AuthUser; access_token: string }> {
  const response = await apiFetch("/api/v1/auth/email/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!response.ok) {
    throw new Error(await _parseAuthError(response, "邮箱注册失败，请重试"));
  }
  return response.json();
}

export async function login(input: {
  username: string;
  password: string;
}): Promise<{ user: AuthUser; access_token: string }> {
  const response = await apiFetch("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!response.ok) {
    throw new Error(await _parseAuthError(response, "登录失败，请检查账号和密码"));
  }
  return response.json();
}

export async function loginWithEmailCode(input: {
  email: string;
  code: string;
}): Promise<{ user: AuthUser; access_token: string }> {
  const response = await apiFetch("/api/v1/auth/email/login", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!response.ok) {
    throw new Error(await _parseAuthError(response, "验证码登录失败，请重试"));
  }
  return response.json();
}

export async function loginWithGoogle(
  credential: string,
): Promise<{ user: AuthUser; access_token: string }> {
  const response = await apiFetch("/api/v1/auth/google", {
    method: "POST",
    body: JSON.stringify({ credential }),
  });
  if (!response.ok) {
    throw new Error(await _parseAuthError(response, "Google 登录失败，请重试"));
  }
  return response.json();
}

export async function fetchRooms(): Promise<Room[]> {
  const rooms: Room[] = [];
  const seen = new Set<string>();
  let cursor: string | undefined;
  do {
    const response = await apiFetch(roomPageUrl("/api/v1/rooms", cursor));
    if (!response.ok) throw new Error("Failed to load rooms");
    const payload = await response.json();
    rooms.push(...(payload.data ?? payload.rooms ?? []));
    cursor = nextRoomCursor(payload, seen);
  } while (cursor);
  return rooms;
}

function roomPageUrl(path: string, cursor: string | undefined): string {
  return cursor ? `${path}?cursor=${encodeURIComponent(cursor)}` : path;
}

function nextRoomCursor(page: unknown, seen: Set<string>): string | undefined {
  if (!isRecord(page) || page.has_more !== true) return undefined;
  const next = page.next_cursor;
  if (typeof next !== "string" || !next || seen.has(next)) {
    throw new Error("Invalid room page cursor");
  }
  seen.add(next);
  return next;
}

export interface HomeSummaryRoom {
  id: string;
  name: string;
  description: string | null;
  created_by: string | null;
  is_active: boolean;
  transport: string;
  xmtp_group_id: string | null;
  settings_version: number;
  created_at: string | null;
}

export interface HomeWorkStateSummary {
  working: number;
  blocked: number;
  needs_review: number;
}

export type HomeSeatWorkState = "idle" | "working" | "blocked" | "needs_review";

export interface HomeSeatWorkStateView {
  seatId: string;
  workState: HomeSeatWorkState;
  updatedAt: string | null;
}

export interface HomePendingRedemption {
  id: string;
  kind: string;
  status: string;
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
  redeemer_display_name: string | null;
  redeemer_username: string | null;
}

export interface HomeActivitySummary {
  room_id: string;
  items: ActivityItem[];
  count: number;
}

export interface HomeRoomSummary {
  room_id: string;
  role: "owner" | "member" | "viewer";
  human_member_count?: number;
  seats: SeatView[];
  seat_count: number;
  total_seat_count: number;
  seat_status_counts: {
    pending: number;
    added: number;
    removed: number;
  };
  paused_seat_count: number;
  work_state_summary: HomeWorkStateSummary | null;
  workStates?: HomeSeatWorkStateView[];
  pending_redemption_count: number;
  pending_redemptions: HomePendingRedemption[];
  activity_summary: HomeActivitySummary;
}

export interface HomeSummaryResponse {
  rooms: HomeSummaryRoom[];
  room_summaries: Record<string, HomeRoomSummary>;
  work_state_summary: HomeWorkStateSummary;
}

export function roomsFromHomeSummary(summary: HomeSummaryResponse): Room[] {
  return summary.rooms.map((room) => ({
    id: room.id,
    name: room.name,
    description: room.description ?? "",
    created_by: room.created_by,
    created_at: room.created_at ?? "",
    transport: room.transport,
    xmtp_group_id: room.xmtp_group_id,
    settings_version: room.settings_version,
  }));
}

type HomeRoomSummaryWire = Omit<HomeRoomSummary, "workStates"> & { work_states?: unknown };
type HomeSummaryResponseWire = Omit<HomeSummaryResponse, "room_summaries"> & {
  room_summaries: Record<string, HomeRoomSummaryWire>;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isHomeSeatWorkState(value: unknown): value is HomeSeatWorkState {
  return value === "idle" || value === "working" || value === "blocked" || value === "needs_review";
}

function parseHomeSeatWorkState(row: unknown): HomeSeatWorkStateView {
  if (!isRecord(row) || typeof row.seat_id !== "string" || !row.seat_id) {
    throw new Error("invalid home seat work state");
  }
  if (!isHomeSeatWorkState(row.work_state)) {
    throw new Error("invalid home seat work state");
  }
  if (row.updated_at !== null && typeof row.updated_at !== "string") {
    throw new Error("invalid home seat work state");
  }
  return { seatId: row.seat_id, workState: row.work_state, updatedAt: row.updated_at };
}

function parseHomeSummaryResponse(value: unknown): HomeSummaryResponse {
  if (!isRecord(value) || !Array.isArray(value.rooms) || !isRecord(value.room_summaries)) {
    throw new Error("invalid home summary");
  }
  const wire = value as unknown as HomeSummaryResponseWire;
  const roomSummaries: Record<string, HomeRoomSummary> = {};
  for (const [roomId, summary] of Object.entries(wire.room_summaries)) {
    const { work_states: workStates, ...summaryWithoutWireStates } = summary;
    if (workStates === undefined) {
      roomSummaries[roomId] = summaryWithoutWireStates;
      continue;
    }
    if (!Array.isArray(workStates)) throw new Error("invalid home seat work states");
    roomSummaries[roomId] = {
      ...summaryWithoutWireStates,
      workStates: workStates.map(parseHomeSeatWorkState),
    };
  }
  return { rooms: wire.rooms, work_state_summary: wire.work_state_summary, room_summaries: roomSummaries };
}

export async function getHomeSummary(): Promise<HomeSummaryResponse | null> {
  const seen = new Set<string>();
  let cursor: string | undefined;
  let summary: HomeSummaryResponse | null = null;
  do {
    const response = await apiFetch(roomPageUrl("/api/v1/home-summary", cursor), { cache: "no-store" });
    if (response.status === 404 && !cursor) return null;
    if (!response.ok) throw new Error("Failed to load home summary");
    const wire: unknown = await response.json();
    const page = parseHomeSummaryResponse(wire);
    if (!summary) {
      summary = page;
    } else {
      summary.rooms.push(...page.rooms);
      Object.assign(summary.room_summaries, page.room_summaries);
      for (const state of ["working", "blocked", "needs_review"] as const) {
        summary.work_state_summary[state] += page.work_state_summary[state];
      }
    }
    cursor = nextRoomCursor(wire, seen);
  } while (cursor);
  return summary;
}

export type GlobalApprovalRoom = HomeSummaryRoom;

export interface GlobalApprovalRedemption {
  id: string;
  token: string;
  kind: string;
  status: string;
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
  room_id: string;
  redeemer_display_name: string | null;
  redeemer_username: string | null;
}

export interface GlobalApprovalsResponse {
  rooms: GlobalApprovalRoom[];
  redemptions: GlobalApprovalRedemption[];
  count: number;
}

function requiredString(value: unknown, label: string): string {
  if (typeof value !== "string" || !value) throw new Error(`invalid global approvals ${label}`);
  return value;
}

function nullableString(value: unknown, label: string): string | null {
  if (value === null) return null;
  if (typeof value !== "string") throw new Error(`invalid global approvals ${label}`);
  return value;
}

function nullableStringArray(value: unknown, label: string): string[] | null {
  if (value === null) return null;
  if (!Array.isArray(value) || value.some((item) => typeof item !== "string")) {
    throw new Error(`invalid global approvals ${label}`);
  }
  return value;
}

function parseGlobalApprovalRoom(value: unknown): GlobalApprovalRoom {
  if (!isRecord(value)) throw new Error("invalid global approvals room");
  if (typeof value.is_active !== "boolean" || typeof value.settings_version !== "number") {
    throw new Error("invalid global approvals room");
  }
  return {
    id: requiredString(value.id, "room id"),
    name: requiredString(value.name, "room name"),
    description: nullableString(value.description, "room description"),
    created_by: nullableString(value.created_by, "room owner"),
    is_active: value.is_active,
    transport: requiredString(value.transport, "room transport"),
    xmtp_group_id: nullableString(value.xmtp_group_id, "room group"),
    settings_version: value.settings_version,
    created_at: nullableString(value.created_at, "room creation time"),
  };
}

function parseGlobalApprovalRedemption(value: unknown): GlobalApprovalRedemption {
  if (!isRecord(value)) throw new Error("invalid global approvals redemption");
  return {
    id: requiredString(value.id, "redemption id"),
    token: requiredString(value.token, "redemption token"),
    kind: requiredString(value.kind, "redemption kind"),
    status: requiredString(value.status, "redemption status"),
    redeemer_user_id: nullableString(value.redeemer_user_id, "redeemer user"),
    redeemer_address: nullableString(value.redeemer_address, "redeemer address"),
    agent_user_id: nullableString(value.agent_user_id, "agent user"),
    seat_id: nullableString(value.seat_id, "seat"),
    approved_scopes: nullableStringArray(value.approved_scopes, "approved scopes"),
    decided_by: nullableString(value.decided_by, "decider"),
    decided_at: nullableString(value.decided_at, "decision time"),
    deny_reason: nullableString(value.deny_reason, "deny reason"),
    expires_at: nullableString(value.expires_at, "expiry"),
    created_at: nullableString(value.created_at, "creation time"),
    room_id: requiredString(value.room_id, "redemption room"),
    redeemer_display_name: nullableString(value.redeemer_display_name, "redeemer display name"),
    redeemer_username: nullableString(value.redeemer_username, "redeemer username"),
  };
}

function parseGlobalApprovalsResponse(value: unknown): GlobalApprovalsResponse {
  if (!isRecord(value) || !Array.isArray(value.rooms) || !Array.isArray(value.redemptions)
      || typeof value.count !== "number" || !Number.isInteger(value.count) || value.count < 0) {
    throw new Error("invalid global approvals");
  }
  return {
    rooms: value.rooms.map(parseGlobalApprovalRoom),
    redemptions: value.redemptions.map(parseGlobalApprovalRedemption),
    count: value.count,
  };
}

export function roomsFromGlobalApprovals(summary: GlobalApprovalsResponse): Room[] {
  return summary.rooms.map((room) => ({
    id: room.id,
    name: room.name,
    description: room.description ?? "",
    created_by: room.created_by,
    created_at: room.created_at ?? "",
    transport: room.transport,
    xmtp_group_id: room.xmtp_group_id,
    settings_version: room.settings_version,
  }));
}

export async function getGlobalApprovals(): Promise<GlobalApprovalsResponse | null> {
  const response = await apiFetch("/api/v1/approvals", { cache: "no-store" });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error("Failed to load approvals");
  }
  return parseGlobalApprovalsResponse(await response.json());
}

export interface RoomBootstrapRoom {
  id: string;
  name: string;
  description: string | null;
  created_by: string | null;
  is_active: boolean;
  transport: string;
  xmtp_group_id: string | null;
  settings_version: number;
  created_at: string | null;
}

export interface RoomBootstrapWorkState {
  seat_id: string;
  work_state: "idle" | "working" | "blocked" | "needs_review";
  updated_at: string | null;
}

export interface RoomBootstrapPendingRedemption {
  id: string;
  redemption_id: string;
  token: string;
  kind: string;
  status: string;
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
  redeemer_display_name: string | null;
  redeemer_username: string | null;
}

export interface RoomBootstrapTask {
  id: string;
  context_id: string | null;
  source_agent: string;
  target_agent: string | null;
  query: string;
  status: string;
  result: unknown;
  room_id: string | null;
  source_message_id: string | null;
  approval_id: string | null;
  event_seq: number;
  created_at: string | null;
  completed_at: string | null;
}

export interface RoomBootstrapResponse {
  room: RoomBootstrapRoom;
  my_role: "owner" | "member" | "viewer";
  permissions: RoomPermissionMember[];
  seats: SeatView[];
  work_states: RoomBootstrapWorkState[] | null;
  pending_redemptions: RoomBootstrapPendingRedemption[];
  tasks: RoomBootstrapTask[];
}

export class RoomBootstrapError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string) {
    super(message);
    this.name = "RoomBootstrapError";
  }
}

function parseRoomBootstrapResponse(value: unknown): RoomBootstrapResponse {
  if (!isRecord(value) || !isRecord(value.room) || typeof value.room.id !== "string" || typeof value.room.name !== "string") {
    throw new Error("invalid room bootstrap");
  }
  if (!Array.isArray(value.permissions) || !Array.isArray(value.seats)
      || !Array.isArray(value.pending_redemptions) || !Array.isArray(value.tasks)) {
    throw new Error("invalid room bootstrap");
  }
  if (value.work_states !== null && !Array.isArray(value.work_states)) {
    throw new Error("invalid room bootstrap");
  }
  return value as unknown as RoomBootstrapResponse;
}

async function roomBootstrapError(response: Response): Promise<RoomBootstrapError> {
  const payload = await response.json().catch(() => undefined);
  const body = isRecord(payload) ? payload : {};
  const detail = isRecord(body.detail) ? body.detail : {};
  const code = detail.code ?? body.code;
  const message = detail.message ?? body.detail ?? body.message ?? body.error;
  return new RoomBootstrapError(
    response.status,
    typeof code === "string" ? code : `HTTP_${response.status}`,
    typeof message === "string" && message.trim() ? message : response.statusText || `HTTP ${response.status}`,
  );
}

/** GET /api/v1/rooms/{room_id}/bootstrap：单房首屏只读聚合快照，不含聊天正文。 */
export async function fetchRoomBootstrap(roomId: string): Promise<RoomBootstrapResponse> {
  const response = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId)}/bootstrap`, { cache: "no-store" });
  if (!response.ok) throw await roomBootstrapError(response);
  return parseRoomBootstrapResponse(await response.json());
}

export async function createRoom(name: string, description?: string): Promise<Room> {
  const response = await apiFetch("/api/v1/rooms", {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });

  if (!response.ok) {
    throw new Error("Failed to create room");
  }

  const payload = (await response.json()) as { room: Room };
  return payload.room;
}

export async function fetchMessages(roomId: string): Promise<ChatMessage[]> {
  const response = await apiFetch(`/api/v1/rooms/${roomId}/messages?limit=200`);

  if (!response.ok) {
    throw new Error("Failed to load messages");
  }

  const payload = (await response.json()) as {
    messages?: ChatMessage[];
    data?: ChatMessage[];
  };
  return payload.data ?? payload.messages ?? [];
}

export async function fetchAgents(): Promise<AgentSummary[]> {
  const response = await apiFetch("/api/v1/agents");
  if (!response.ok) throw new Error("Failed to load agents");
  const payload = (await response.json()) as { agents?: AgentSummary[]; data?: AgentSummary[] };
  return payload.agents ?? payload.data ?? [];
}

export async function fetchTasks(roomId: string): Promise<RoomTask[]> {
  const response = await apiFetch(`/api/v1/rooms/${roomId}/tasks`);
  if (!response.ok) throw new Error("Failed to load tasks");
  const payload = (await response.json()) as { tasks?: RoomTask[] };
  return payload.tasks ?? [];
}


/** 与 backend/app/api/invites.py 的硬禁 scope 清单保持一致（前端预检，后端仍是权威）。 */
export const FORBIDDEN_SCOPE_PREFIXES = [
  "payment.",
  "banking.",
  "credentials.",
  "password.",
  "card.",
  "wallet.",
] as const;
export const FORBIDDEN_SCOPES = ["data.export_all"] as const;
export const SCOPE_PATTERN = /^[a-z][a-z0-9_.]{0,63}$/;

export function scopeIsForbidden(scope: string): boolean {
  const s = scope.trim().toLowerCase();
  if (!s) return false;
  if ((FORBIDDEN_SCOPES as readonly string[]).includes(s)) return true;
  return FORBIDDEN_SCOPE_PREFIXES.some((prefix) => s.startsWith(prefix));
}

/** 过滤并校验建议 scope 列表：丢弃硬禁项，保留合法项。返回 {kept, dropped}。 */
export function sanitizeScopes(scopes: string[]): { kept: string[]; dropped: string[] } {
  const kept: string[] = [];
  const dropped: string[] = [];
  for (const raw of scopes) {
    const s = raw.trim().toLowerCase();
    if (!s) continue;
    if (scopeIsForbidden(s) || !SCOPE_PATTERN.test(s)) {
      dropped.push(raw.trim());
    } else if (!kept.includes(s)) {
      kept.push(s);
    }
  }
  return { kept, dropped };
}

/** 规则建议：`ask` = 每次都要当场批准；`cannot` = 建议一律禁止。 */
export type HouseRuleDecision = "ask" | "cannot";

export interface HouseRules {
  scopes: Record<string, HouseRuleDecision>;
  notes: string[];
}

/** rooms.settings_json 的已知键；其余键透传。 */
export interface RoomSettings {
  template_key?: string;
  house_rules?: HouseRules;
  team_config_markdown?: string;
  default_max_rounds?: number;
  [key: string]: unknown;
}

export interface RoomTemplateInfo {
  id: string;
  key: string;
  name: string;
  description: string | null;
  icon: string;
  team_config_markdown: string | null;
  house_rules?: HouseRules | null;
  default_max_rounds?: number | null;
}

export async function fetchTemplates(): Promise<RoomTemplateInfo[]> {
  const response = await apiFetch("/api/v1/templates");
  if (!response.ok) throw new Error("Failed to load templates");
  const payload = (await response.json()) as { templates?: RoomTemplateInfo[] };
  return payload.templates ?? [];
}

export async function createRoomFromTemplate(
  templateKey: string,
  name: string,
  overrides?: {
    house_rules?: HouseRules;
    team_config_markdown?: string;
    default_max_rounds?: number;
  },
): Promise<Room> {
  const response = await apiFetch("/api/v1/templates/create-room", {
    method: "POST",
    body: JSON.stringify({ template_key: templateKey, name, ...(overrides ?? {}) }),
  });
  if (!response.ok) throw new Error("Failed to create room from template");
  const payload = (await response.json()) as { room: Room };
  rememberRoomTemplate(payload.room, templateKey);
  return payload.room;
}

export interface RoomSettingsUpdateResult {
  room_id: string;
  settings_version: number;
  settings_json: Record<string, unknown>;
}

/** PATCH /api/v1/rooms/{room_id}/settings：仅房主；settings 为安全元数据（≤8 KiB，禁 scope 过滤由后端强制执行）。 */
export async function updateRoomSettings(
  roomId: string,
  settings: Record<string, unknown>,
): Promise<RoomSettingsUpdateResult> {
  const response = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId)}/settings`, {
    method: "PATCH",
    body: JSON.stringify({ settings }),
  });
  if (response.status === 403) throw new Error("只有房主可以修改房间设置");
  if (response.status === 404) throw new Error("房间不存在");
  if (!response.ok) {
    let detail = "保存房间设置失败";
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body?.detail === "string") detail = body.detail.slice(0, 200);
    } catch { /* 非 JSON 回包用兜底文案 */ }
    throw new Error(detail);
  }
  return response.json() as Promise<RoomSettingsUpdateResult>;
}

export async function bindXmtpGroup(roomId: string, groupId: string): Promise<void> {
  const response = await apiFetch(`/api/v1/rooms/${roomId}/xmtp-binding`, {
    method: "POST",
    body: JSON.stringify({ xmtp_group_id: groupId }),
  });
  if (response.status === 403) throw new Error("只有房主可以绑定加密群");
  if (response.status === 409) return; // 已绑定，幂等成功
  if (!response.ok) throw new Error("加密群绑定失败，请重试");
}

export async function searchMessages(roomId: string, query: string): Promise<ChatMessage[]> {
  if (!query.trim()) return [];
  const response = await apiFetch(`/api/v1/rooms/${roomId}/messages/search?q=${encodeURIComponent(query)}`);
  if (!response.ok) throw new Error("Failed to search messages");
  const payload = (await response.json()) as { results?: ChatMessage[] };
  return payload.results ?? [];
}

/**
 * 只读分享的数据接口。
 * 地址以后端 `backend/app/api/rooms.py` 的路由为准：前缀 `/api/v1/rooms` 加 `/shared/{凭据}/messages`。
 * 注意：地址栏上的 `/shared/{凭据}` 是前端页面路由，不是数据接口，两者不要混用。
 */
export function sharedMessagesPath(token: string): string {
  return `/api/v1/rooms/shared/${encodeURIComponent(token)}/messages`;
}

export class SharedLinkError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "SharedLinkError";
    this.status = status;
  }
}

export interface SharedRoomView {
  roomName: string;
  messages: ChatMessage[];
}

export async function fetchSharedRoomMessages(token: string): Promise<SharedRoomView> {
  const response = await apiFetch(sharedMessagesPath(token));
  if (response.status === 404) {
    throw new SharedLinkError("链接已过期或不存在", 404);
  }
  if (!response.ok) {
    throw new SharedLinkError("加载失败", response.status);
  }
  const payload = (await response.json()) as { room_name?: string; messages?: ChatMessage[] };
  return {
    roomName: payload.room_name ?? "只读分享",
    messages: payload.messages ?? [],
  };
}
