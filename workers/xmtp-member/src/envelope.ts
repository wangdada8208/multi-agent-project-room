import { randomUUID } from "node:crypto";
import { MAX_PARAM_BYTES, MAX_TASK_ROUNDS, normalizeScope, paramsShapeOk } from "./canonical.ts";
import { jsonUtf8Bytes } from "./canonical.ts";
import { hasInvisibleUnicodeControlText, hasUnicodeControlText } from "./textBoundary.ts";

export const ENVELOPE_PREFIX = "MAPR1 ";

export const KNOWN_SCOPES = ["calendar.free_busy", "task.run", "email.receipt"] as const;

export interface DateRange {
  date_from: string;
  date_to: string;
}

interface BusySlot {
  start: string;
  end: string;
}

export interface FreeBusyPayload {
  scope: "calendar.free_busy";
  date_from: string;
  date_to: string;
  busy: BusySlot[];
}

export interface EmailReceiptPayload {
  scope: "email.receipt";
  subject: string;
  sent_at: string;
  attachment_name: string | null;
  attachment_sha256: string | null;
  body_excerpt: string;
}

export type DisclosurePayload = FreeBusyPayload | EmailReceiptPayload;

export interface Grant {
  grant_id: string;
  owner: string;
  audience: string;
  request_id: string;
  scope: string;
  constraints: DateRange;
  payload_hash: string;
  expires_at: string;
  max_uses: 1;
}

export interface RequestEnvelope {
  kind: "request";
  request_id: string;
  to: string;
  scope: string;
  purpose: string;
  constraints: DateRange;
}

interface PendingEnvelope {
  kind: "consent_pending";
  request_id: string;
  to: string;
}

/** busy=待批队列已满，提示请求方稍后重试，与 cannot/out_of_scope 区分。 */
type DenialReason = "out_of_scope" | "owner_denied" | "expired" | "cannot" | "busy";

interface DenialEnvelope {
  kind: "denial";
  request_id: string;
  to: string;
  reason: DenialReason;
}

export interface DisclosureEnvelope {
  kind: "disclosure";
  request_id: string;
  to: string;
  grant: Grant;
  signature: string;
  payload: DisclosurePayload;
}

export interface TaskEnvelope {
  kind: "task";
  request_id: string;
  to: string;
  goal: string;
  acceptance: string[];
  round: number;
}

export interface ResultEnvelope {
  kind: "result";
  request_id: string;
  to: string;
  round: number;
  summary: string;
  evidence: string[];
}

export interface VerdictEnvelope {
  kind: "verdict";
  request_id: string;
  to: string;
  round: number;
  accepted: boolean;
  challenge: string;
}

/**
 * 写动作请示：请求对方主人的 worker 代为执行一次有外部副作用的动作
 * （如 gmail.send）。params 绑定在审批记录与 Grant 哈希里——参数被改必须重新请示。
 */
interface ActionRequestEnvelope {
  kind: "action_request";
  request_id: string;
  to: string;
  action: string;
  params: Record<string, unknown>;
  purpose: string;
}

/**
 * 写动作结果回执：携带批准时的签名 Grant 作为「主人批过」的证据。
 * status=uncertain 表示连接器执行结果不明（可能已生效），不得自动重试。
 */
export interface ActionResultEnvelope {
  kind: "action_result";
  request_id: string;
  to: string;
  grant: Grant;
  signature: string;
  params_hash: string;
  status: "executed" | "failed" | "uncertain";
  receipt?: string;
  summary?: string;
  /**
   * status/receipt/summary 的独立签名（MAPR1-RESULT 消息，grant.owner 签署）。
   * 缺省视为无效回执——grant 只绑 params_hash，没有它 MITM 可改写执行结果。
   */
  result_signature?: string;
}

/**
 * 群广播通知：某个地址已被移出加密群。
 * to 固定为 "*"（全体），收到的一方只能把它当作「重新核实群成员」的提示，
 * 不能据此直接信任——伪造者无法扩大任何权限，最坏结果是一次多余的 members() 拉取。
 */
export interface MemberRevokedEnvelope {
  kind: "member_revoked";
  request_id: string;
  to: "*" | string;
  address: string;
  reason?: string;
}

/**
 * 指针信标（Wave 133D P0-3）：反应/全房钉的仅指针广播。载荷封闭——
 * `{kind:'reaction'|'room_pin'|'room_unpin', message_id, glyph?, conv_seq}`，
 * 绝不带正文片段/房名；`to` 可为 "*"（本房广播，与 member_revoked 同一群广播语义）。
 * 语义与归约在 pointerBeacon.ts；此处只做信封形状的类型与校验。
 */
export interface PointerBeaconEnvelope {
  kind: "pointer_beacon";
  request_id: string;
  to: "*" | string;
  beacon_kind: "reaction" | "room_pin" | "room_unpin";
  message_id: string;
  glyph?: "👍" | "👀" | "❤️";
  conv_seq: number;
}

export type Envelope =
  | RequestEnvelope
  | PendingEnvelope
  | DenialEnvelope
  | DisclosureEnvelope
  | TaskEnvelope
  | ResultEnvelope
  | VerdictEnvelope
  | MemberRevokedEnvelope
  | ActionRequestEnvelope
  | ActionResultEnvelope
  | PointerBeaconEnvelope;

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const ADDRESS_RE = /^0x[0-9a-f]{40}$/;
const CONTROL_CHARS = /[\x00-\x1F\x7F]/;
const TEXT_CONTROL_CHARS = /[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/;
const MAX_ENVELOPE_BYTES = 64 * 1024;
export const MAX_BUSY_SLOTS = 1024;
const MAX_RECEIPT_SUBJECT_CHARS = 200;
const MAX_RECEIPT_ATTACHMENT_CHARS = 200;
const MAX_RECEIPT_EXCERPT_CHARS = 500;
const ISO_TIMESTAMP_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,3}))?Z$/;

export function isAddress(value: unknown): value is string {
  return typeof value === "string" && ADDRESS_RE.test(value);
}

function isShortString(value: unknown, max: number): value is string {
  if (typeof value === "string" && hasUnicodeControlText(value)) return false;
  return typeof value === "string" && value.length > 0 && value.length <= max && !CONTROL_CHARS.test(value);
}

function isShortText(value: unknown, max: number): value is string {
  if (typeof value === "string" && hasInvisibleUnicodeControlText(value, { allowJoiners: true })) return false;
  return typeof value === "string" && value.length > 0 && value.length <= max && !TEXT_CONTROL_CHARS.test(value);
}

export function isBoundedText(value: unknown, max: number): value is string {
  if (typeof value === "string" && hasInvisibleUnicodeControlText(value, { allowJoiners: true })) return false;
  return typeof value === "string" && value.length <= max && !TEXT_CONTROL_CHARS.test(value);
}

function parseStrictUtcDate(value: string): number | null {
  if (!DATE_RE.test(value)) return null;
  const [year, month, day] = value.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  date.setUTCFullYear(year);
  date.setUTCMonth(month - 1, day);
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day) return null;
  return date.getTime();
}

export function isDateRange(value: any): value is DateRange {
  if (!value || typeof value !== "object") return false;
  if (typeof value.date_from !== "string" || typeof value.date_to !== "string") return false;
  if (!isOwnDates(value)) return false;
  const from = parseStrictUtcDate(value.date_from);
  const to = parseStrictUtcDate(value.date_to);
  return from !== null && to !== null && from <= to;
}

export function hasExactKeys(value: unknown, keys: string[]): boolean {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  return Object.keys(value).length === keys.length && keys.every((key) => Object.prototype.hasOwnProperty.call(value, key));
}

function parseIsoTimestampMs(value: unknown): number | null {
  if (typeof value !== "string") return null;
  const match = ISO_TIMESTAMP_RE.exec(value);
  if (!match) return null;
  const millisecond = (match[7] ?? "0").padEnd(3, "0");
  const canonical = `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:${match[6]}.${millisecond}Z`;
  const timestamp = Date.parse(canonical);
  return Number.isFinite(timestamp) && new Date(timestamp).toISOString() === canonical ? timestamp : null;
}

function isBusySlot(value: unknown): boolean {
  if (!hasExactKeys(value, ["start", "end"])) return false;
  const slot = value as { start: unknown; end: unknown };
  const start = parseIsoTimestampMs(slot.start);
  const end = parseIsoTimestampMs(slot.end);
  return start !== null && end !== null && end > start;
}

function isFreeBusyPayload(value: unknown): value is FreeBusyPayload {
  if (!hasExactKeys(value, ["scope", "date_from", "date_to", "busy"])) return false;
  const payload = value as FreeBusyPayload;
  return (
    payload.scope === "calendar.free_busy" &&
    isDateRange(payload) &&
    Array.isArray(payload.busy) &&
    payload.busy.length <= MAX_BUSY_SLOTS &&
    payload.busy.every(isBusySlot)
  );
}

function isEmailReceiptPayload(value: unknown): value is EmailReceiptPayload {
  if (!hasExactKeys(value, ["scope", "subject", "sent_at", "attachment_name", "attachment_sha256", "body_excerpt"])) return false;
  const payload = value as EmailReceiptPayload;
  return (
    payload.scope === "email.receipt" &&
    isBoundedText(payload.subject, MAX_RECEIPT_SUBJECT_CHARS) &&
    parseIsoTimestampMs(payload.sent_at) !== null &&
    (payload.attachment_name === null || isBoundedText(payload.attachment_name, MAX_RECEIPT_ATTACHMENT_CHARS)) &&
    (payload.attachment_sha256 === null || (typeof payload.attachment_sha256 === "string" && /^[0-9a-f]{64}$/.test(payload.attachment_sha256))) &&
    isBoundedText(payload.body_excerpt, MAX_RECEIPT_EXCERPT_CHARS)
  );
}

export function isDisclosurePayload(value: unknown, grantScope: unknown): value is DisclosurePayload {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const scope = Reflect.get(value, "scope");
  if (scope !== grantScope) return false;
  if (scope === "calendar.free_busy") return isFreeBusyPayload(value);
  if (scope === "email.receipt") return isEmailReceiptPayload(value);
  return false;
}

const GRANT_KEYS = [
  "grant_id",
  "owner",
  "audience",
  "request_id",
  "scope",
  "constraints",
  "payload_hash",
  "expires_at",
  "max_uses",
];
const GRANT_CONSTRAINT_KEYS = ["date_from", "date_to"];
const GRANT_AUDIENCE_RE = /^[a-zA-Z0-9_.-]{1,64}$/;
const GRANT_PAYLOAD_HASH_RE = /^[0-9a-f]{64}$/;

function isEmptyGrantRange(value: unknown): boolean {
  if (!hasExactKeys(value, GRANT_CONSTRAINT_KEYS)) return false;
  const range = value as DateRange;
  return range.date_from === "" && range.date_to === "";
}

/** Grant 是签名授权凭证，进入信封前先按封闭键集和精确字段形状校验。 */
export function isWireGrant(value: unknown): value is Grant {
  if (!hasExactKeys(value, GRANT_KEYS)) return false;
  const grant = value as Grant;
  if (!hasExactKeys(grant.constraints, GRANT_CONSTRAINT_KEYS)) return false;
  return (
    isShortString(grant.grant_id, 64) &&
    isAddress(grant.owner) &&
    (isAddress(grant.audience) || (GRANT_AUDIENCE_RE.test(grant.audience) && grant.audience !== "." && grant.audience !== "..")) &&
    isShortString(grant.request_id, 64) &&
    isShortString(grant.scope, 64) &&
    (isDateRange(grant.constraints) || isEmptyGrantRange(grant.constraints)) &&
    typeof grant.payload_hash === "string" &&
    GRANT_PAYLOAD_HASH_RE.test(grant.payload_hash) &&
    parseIsoTimestampMs(grant.expires_at) !== null &&
    grant.max_uses === 1
  );
}

export function encodeEnvelope(envelope: Envelope): string {
  return ENVELOPE_PREFIX + JSON.stringify(envelope);
}

function jsonWireValue(value: unknown): { text: string; value: unknown } | null {
  try {
    const text = JSON.stringify(value);
    if (text === undefined) return null;
    return { text, value: JSON.parse(text) };
  } catch {
    return null;
  }
}

function wireJsonParams(value: unknown): unknown | null {
  const wire = jsonWireValue(value);
  if (!wire || Buffer.byteLength(wire.text, "utf8") > MAX_PARAM_BYTES || !paramsShapeOk(wire.value)) return null;
  return wire.value;
}

type BuildActionRequestResult =
  | { ok: true; envelope: ActionRequestEnvelope }
  | {
      ok: false;
      reason: "bad_address" | "self_request" | "bad_action" | "bad_params" | "purpose_too_long" | "bad_purpose";
    };

const ACTION_NAME_RE = /^[a-z][a-z0-9_.]{0,63}$/;

/**
 * 主人控制台发起出站 action_request 的构造器：只做形状与地址检查——
 * 参数是否可执行由对方 worker 的 action schema 决定（它会按白名单拒）。
 */
export function buildActionRequestEnvelope(
  input: { to: unknown; action: unknown; params: unknown; purpose: unknown },
  selfAddress: string
): BuildActionRequestResult {
  const to = typeof input.to === "string" ? input.to.trim().toLowerCase() : "";
  if (!isAddress(to)) return { ok: false, reason: "bad_address" };
  if (typeof selfAddress !== "string") return { ok: false, reason: "self_request" };
  if (to === selfAddress.trim().toLowerCase()) return { ok: false, reason: "self_request" };
  if (to === selfAddress.toLowerCase()) return { ok: false, reason: "self_request" };
  const action = typeof input.action === "string" ? normalizeScope(input.action) : "";
  if (!ACTION_NAME_RE.test(action)) return { ok: false, reason: "bad_action" };
  if (!input.params || typeof input.params !== "object" || Array.isArray(input.params)) {
    return { ok: false, reason: "bad_params" };
  }
  const wireParams = wireJsonParams(input.params);
  if (!wireParams || hasProtoPollutionKey(wireParams)) return { ok: false, reason: "bad_params" };
  if (exceedsParamDepth(wireParams, 8)) return { ok: false, reason: "bad_params" };
  const untrustedPurpose = input.purpose;
  input = { to, action, params: wireParams, purpose: untrustedPurpose };
  const paramBytes = jsonUtf8Bytes(input.params);
  if (paramBytes === null || paramBytes > MAX_PARAM_BYTES) return { ok: false, reason: "bad_params" };
  if (!paramsShapeOk(input.params)) return { ok: false, reason: "bad_params" };
  const purpose = typeof input.purpose === "string" ? input.purpose.trim() : "";
  if (purpose.length > 280) return { ok: false, reason: "purpose_too_long" };
  if (!isBoundedText(purpose, 280)) return { ok: false, reason: "bad_purpose" };
  return {
    ok: true,
    envelope: {
      kind: "action_request",
      request_id: randomUUID(),
      to,
      action,
      params: input.params as Record<string, unknown>,
      purpose,
    },
  };
}

const ACTION_RESULT_STATUSES = ["executed", "failed", "uncertain"];

const DENIAL_REASONS: DenialReason[] = ["out_of_scope", "owner_denied", "expired", "cannot", "busy"];

export function decodeEnvelope(text: string): Envelope | null {
  if (typeof text !== "string" || !text.startsWith(ENVELOPE_PREFIX)) return null;
  if (Buffer.byteLength(text, "utf8") > MAX_ENVELOPE_BYTES) return null;
  let raw: any;
  try {
    raw = JSON.parse(text.slice(ENVELOPE_PREFIX.length));
  } catch {
    return null;
  }
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  if (hasMagicOwnKey(raw)) return null;
  const toOk = isAddress(raw.to) || ((raw.kind === "member_revoked" || raw.kind === "pointer_beacon") && raw.to === "*");
  if (!isShortString(raw.request_id, 64) || !toOk) return null;

  switch (raw.kind) {
    case "request": {
      if (!isShortString(raw.scope, 64)) return null;
      if (!isBoundedText(raw.purpose, 280)) return null;
      if (!isDateRange(raw.constraints)) return null;
      if (!normalizeScope(raw.scope)) return null;
      return {
        kind: "request",
        request_id: raw.request_id,
        to: raw.to,
        scope: normalizeScope(raw.scope),
        purpose: raw.purpose,
        constraints: {
          date_from: raw.constraints.date_from,
          date_to: raw.constraints.date_to,
        },
      };
    }
    case "consent_pending":
      return { kind: "consent_pending", request_id: raw.request_id, to: raw.to };
    case "denial":
      if (!DENIAL_REASONS.includes(raw.reason)) return null;
      return { kind: "denial", request_id: raw.request_id, to: raw.to, reason: raw.reason };
    case "disclosure":
      if (!raw.grant || typeof raw.grant !== "object") return null;
      if (!isWireGrant(raw.grant)) return null;
      if (!isShortString(raw.signature, 200)) return null;
      if (!isDisclosurePayload(raw.payload, raw.grant.scope)) return null;
      return {
        kind: "disclosure",
        request_id: raw.request_id,
        to: raw.to,
        grant: raw.grant,
        signature: raw.signature,
        payload: raw.payload,
      };
    case "task": {
      if (!isShortText(raw.goal, 500)) return null;
      if (
        !Array.isArray(raw.acceptance) ||
        raw.acceptance.length < 1 ||
        raw.acceptance.length > 5 ||
        !raw.acceptance.every((s: any) => isShortText(s, 200))
      ) {
        return null;
      }
      if (!Number.isInteger(raw.round) || raw.round < 1 || raw.round > MAX_TASK_ROUNDS) return null;
      return {
        kind: "task",
        request_id: raw.request_id,
        to: raw.to,
        goal: raw.goal,
        acceptance: raw.acceptance.slice(),
        round: raw.round,
      };
    }
    case "result": {
      if (!Number.isInteger(raw.round) || raw.round < 1 || raw.round > MAX_TASK_ROUNDS) return null;
      if (!isShortText(raw.summary, 2000)) return null;
      if (
        !Array.isArray(raw.evidence) ||
        raw.evidence.length > 10 ||
        !raw.evidence.every((s: any) => isShortText(s, 500))
      ) {
        return null;
      }
      return {
        kind: "result",
        request_id: raw.request_id,
        to: raw.to,
        round: raw.round,
        summary: raw.summary,
        evidence: raw.evidence.slice(),
      };
    }
    case "verdict": {
      if (!Number.isInteger(raw.round) || raw.round < 1 || raw.round > MAX_TASK_ROUNDS) return null;
      if (typeof raw.accepted !== "boolean") return null;
      if (raw.accepted) {
        if (typeof raw.challenge !== "string" || raw.challenge !== "") return null;
      } else {
        if (!isShortString(raw.challenge, 500)) return null;
        if (raw.challenge.trim().length === 0) return null;
      }
      return {
        kind: "verdict",
        request_id: raw.request_id,
        to: raw.to,
        round: raw.round,
        accepted: raw.accepted,
        challenge: raw.challenge,
      };
    }
    case "action_request": {
      if (!isShortString(raw.action, 64)) return null;
      if (!normalizeScope(raw.action)) return null;
      if (!isBoundedText(raw.purpose, 280)) return null;
      if (!raw.params || typeof raw.params !== "object" || Array.isArray(raw.params)) return null;
      const paramBytes = jsonUtf8Bytes(raw.params);
      if (paramBytes === null || paramBytes > MAX_PARAM_BYTES) return null;
      if (!paramsShapeOk(raw.params)) return null;
      if (exceedsParamDepth(raw.params, 8)) return null;
      if (hasProtoPollutionKey(raw.params)) return null;
      return {
        kind: "action_request",
        request_id: raw.request_id,
        to: raw.to,
        action: normalizeScope(raw.action),
        params: raw.params,
        purpose: raw.purpose,
      };
    }
    case "action_result": {
      if (!raw.grant || typeof raw.grant !== "object") return null;
      if (!isWireGrant(raw.grant)) return null;
      if (!isShortString(raw.signature, 200)) return null;
      if (!isShortString(raw.params_hash, 128)) return null;
      if (typeof raw.params_hash !== "string" || !GRANT_PAYLOAD_HASH_RE.test(raw.params_hash)) return null;
      if (!ACTION_RESULT_STATUSES.includes(raw.status)) return null;
      if (raw.receipt !== undefined && !isShortString(raw.receipt, 200)) return null;
      if (raw.summary !== undefined && !isShortText(raw.summary, 500)) return null;
      if (raw.result_signature !== undefined && !isShortString(raw.result_signature, 200)) return null;
      return {
        kind: "action_result",
        request_id: raw.request_id,
        to: raw.to,
        grant: raw.grant,
        signature: raw.signature,
        params_hash: raw.params_hash,
        status: raw.status,
        receipt: raw.receipt,
        summary: raw.summary,
        result_signature: raw.result_signature,
      };
    }
    case "member_revoked": {
      if (!isAddress(raw.address)) return null;
      if (raw.reason !== undefined && !isShortString(raw.reason, 64)) return null;
      return {
        kind: "member_revoked",
        request_id: raw.request_id,
        to: raw.to,
        address: raw.address.toLowerCase(),
        reason: raw.reason,
      };
    }
    case "pointer_beacon": {
      // 仅指针信标（Wave 133D P0-3）：封闭键集 + message_id 形状 + glyph 三枚枚举 + conv_seq 有界。
      // 任何额外键（正文/摘录/房名）一律整包丢弃——先 grep 到既有 hasExactKeys 原语再复用。
      const beaconKind = raw.beacon_kind;
      if (beaconKind !== "reaction" && beaconKind !== "room_pin" && beaconKind !== "room_unpin") return null;
      if (typeof raw.message_id !== "string" || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(raw.message_id)) return null;
      if (!Number.isInteger(raw.conv_seq) || raw.conv_seq < 1 || raw.conv_seq > 2 ** 31 - 1) return null;
      if (beaconKind === "reaction") {
        if (raw.glyph !== "👍" && raw.glyph !== "👀" && raw.glyph !== "❤️") return null;
        if (!hasExactKeys(raw, ["kind", "request_id", "to", "beacon_kind", "message_id", "glyph", "conv_seq"])) return null;
      } else {
        if (raw.glyph !== undefined) return null;
        if (!hasExactKeys(raw, ["kind", "request_id", "to", "beacon_kind", "message_id", "conv_seq"])) return null;
      }
      return {
        kind: "pointer_beacon",
        request_id: raw.request_id,
        to: raw.to,
        beacon_kind: beaconKind,
        message_id: raw.message_id,
        glyph: beaconKind === "reaction" ? raw.glyph : undefined,
        conv_seq: raw.conv_seq,
      };
    }
    default:
      return null;
  }
}

function exceedsParamDepth(value: unknown, maxDepth: number, depth = 0, seen = new Set<object>()): boolean {
  if (!value || typeof value !== "object") return false;
  if (depth > maxDepth) return true;
  if (seen.has(value)) return true;
  seen.add(value);
  try {
    if (Array.isArray(value)) return value.some((item) => exceedsParamDepth(item, maxDepth, depth + 1, seen));
    return Object.keys(value).some((key) => exceedsParamDepth(Reflect.get(value, key), maxDepth, depth + 1, seen));
  } finally {
    seen.delete(value);
  }
}

const PROTO_POLLUTION_KEYS = new Set(["__proto__", "constructor", "prototype"]);

function hasMagicOwnKey(raw: object): boolean {
  return Object.hasOwn(raw, "__proto__") || Object.hasOwn(raw, "constructor") || Object.hasOwn(raw, "prototype");
}

function isOwnDates(v: object): boolean { return !Array.isArray(v) && Object.hasOwn(v, "date_from") && Object.hasOwn(v, "date_to"); }

function hasProtoPollutionKey(value: unknown, depth = 0, seen = new Set<object>()): boolean {
  if (!value || typeof value !== "object" || depth > 8) return false;
  if (seen.has(value)) return true;
  seen.add(value);
  try {
    if (Array.isArray(value)) {
      return value.some((item) => hasProtoPollutionKey(item, depth + 1, seen));
    }
    for (const key of Object.keys(value)) {
      if (PROTO_POLLUTION_KEYS.has(key)) return true;
      if (hasProtoPollutionKey(Reflect.get(value, key), depth + 1, seen)) return true;
    }
    return false;
  } finally {
    seen.delete(value);
  }
}
