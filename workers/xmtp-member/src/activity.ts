import { createHash, randomUUID } from "node:crypto";
import { canonicalStringify } from "./canonical.ts";
import { isAddress } from "./envelope.ts";
import { hasUnicodeControlText, strictIsoTimestampMs } from "./textBoundary.ts";
import {
  HubSafeActivityEventFields,
  HubSignedCheckpointFields,
  type HubSafeActivityEvent,
  type HubSignedCheckpoint,
} from "./hubContracts.generated.ts";
import {
  verifyLedgerEntries,
  type LedgerAnchor,
  type LedgerEntry,
  type LedgerKind,
  type LedgerVerifyResult,
} from "./ledger.ts";

/**
 * 签名账本检查点：Hub 只锚定链头（head_seq/head_hash），不接触正文。
 * 校验签名用 verifyLedgerCheckpoint；校验链本身用 verifyLedger。
 */
export type SignedLedgerCheckpoint = HubSignedCheckpoint;
export type LedgerCheckpointPayload = Omit<SignedLedgerCheckpoint, "signer" | "signature">;

function projectFields<T>(record: T, fields: readonly (keyof T)[]) {
  return Object.fromEntries(fields.map((key) => [key, record[key]]));
}

export function projectHubActivityEvent(event: HubSafeActivityEvent) {
  return projectFields(event, HubSafeActivityEventFields);
}

export function projectHubCheckpoint(checkpoint: SignedLedgerCheckpoint) {
  return projectFields(checkpoint, HubSignedCheckpointFields);
}

const CHECKPOINT_PREFIX = "MAPR1-LEDGER-CHECKPOINT ";

export function ledgerCheckpointMessage(payload: LedgerCheckpointPayload): string {
  return CHECKPOINT_PREFIX + canonicalStringify(payload);
}

/** PostgreSQL integer upper bound used by the Hub activity/checkpoint schema. */
export const HUB_POSTGRES_INTEGER_MAX = 2_147_483_647;

function checkpointTextValid(value: unknown, maxChars: number): value is string {
  return (
    typeof value === "string" &&
    value.length > 0 &&
    value.length <= maxChars &&
    !hasUnicodeControlText(value)
  );
}

function checkpointIntegerValid(value: unknown): value is number {
  return Number.isInteger(value) && (value as number) >= 0 && (value as number) <= HUB_POSTGRES_INTEGER_MAX;
}

function checkpointTimestampValid(value: unknown): value is string {
  return checkpointTextValid(value, 64) && strictIsoTimestampMs(value) !== null;
}

function checkpointPayloadInputValid(input: {
  room_id: string;
  stream_id: string;
  head_seq: number;
  head_hash: string;
  entry_count: number;
  now?: Date;
}): boolean {
  return (
    (input.now === undefined || (input.now instanceof Date && Number.isFinite(input.now.getTime()))) &&
    checkpointTextValid(input.room_id, 36) &&
    checkpointTextValid(input.stream_id, 64) &&
    checkpointIntegerValid(input.head_seq) &&
    /^[0-9a-f]{64}$/.test(input.head_hash) &&
    checkpointIntegerValid(input.entry_count)
  );
}

export async function signLedgerCheckpoint(
  input: {
    room_id: string;
    stream_id: string;
    head_seq: number;
    head_hash: string;
    entry_count: number;
    now?: Date;
  },
  privateKey: string,
): Promise<SignedLedgerCheckpoint> {
  if (!checkpointPayloadInputValid(input)) throw new Error("invalid_checkpoint_payload");
  const { privateKeyToAccount } = await import("viem/accounts");
  const account = privateKeyToAccount(privateKey as `0x${string}`);
  const payload: LedgerCheckpointPayload = {
    version: 1,
    room_id: input.room_id,
    stream_id: input.stream_id,
    head_seq: input.head_seq,
    head_hash: input.head_hash,
    entry_count: input.entry_count,
    created_at: (input.now ?? new Date()).toISOString(),
  };
  const signature = await account.signMessage({ message: ledgerCheckpointMessage(payload) });
  return { ...payload, signer: account.address.toLowerCase(), signature };
}

function isPlainCheckpointObject(value: unknown): value is Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

export function isSignedLedgerCheckpoint(value: unknown): value is SignedLedgerCheckpoint {
  if (!isPlainCheckpointObject(value)) return false;
  const v = value as Record<string, unknown>;
  return (
    Object.keys(v).length === HubSignedCheckpointFields.length &&
    HubSignedCheckpointFields.every((key) => Object.prototype.hasOwnProperty.call(v, key)) &&
    v.version === 1 &&
    typeof v.room_id === "string" &&
    typeof v.stream_id === "string" &&
    Number.isInteger(v.head_seq) &&
    (v.head_seq as number) >= 0 &&
    typeof v.head_hash === "string" &&
    /^[0-9a-f]{64}$/.test(v.head_hash) &&
    Number.isInteger(v.entry_count) &&
    (v.entry_count as number) >= 0 &&
    typeof v.created_at === "string" &&
    isAddress(v.signer) &&
    typeof v.signature === "string" &&
    /^0x[0-9a-fA-F]{130}$/.test(v.signature) &&
    checkpointTextValid(v.room_id, 36) &&
    checkpointTextValid(v.stream_id, 64) &&
    checkpointIntegerValid(v.head_seq) &&
    checkpointIntegerValid(v.entry_count) &&
    checkpointTimestampValid(v.created_at)
  );
}

export type CheckpointVerifyResult =
  | { ok: true; signer: string }
  | { ok: false; reason: "malformed" | "wrong_signer" | "bad_signature" };

export async function verifyLedgerCheckpoint(
  checkpoint: unknown,
  expectedSigner?: string,
): Promise<CheckpointVerifyResult> {
  if (!isSignedLedgerCheckpoint(checkpoint)) return { ok: false, reason: "malformed" };
  if (expectedSigner && checkpoint.signer !== expectedSigner.toLowerCase()) {
    return { ok: false, reason: "wrong_signer" };
  }
  const payload: LedgerCheckpointPayload = {
    version: checkpoint.version,
    room_id: checkpoint.room_id,
    stream_id: checkpoint.stream_id,
    head_seq: checkpoint.head_seq,
    head_hash: checkpoint.head_hash,
    entry_count: checkpoint.entry_count,
    created_at: checkpoint.created_at,
  };
  let valid = false;
  try {
    const { verifyMessage } = await import("viem");
    valid = await verifyMessage({
      address: checkpoint.signer as `0x${string}`,
      message: ledgerCheckpointMessage(payload),
      signature: checkpoint.signature as `0x${string}`,
    });
  } catch {
    valid = false;
  }
  return valid ? { ok: true, signer: checkpoint.signer } : { ok: false, reason: "bad_signature" };
}

/** 用 verify 结果生成待签名的 checkpoint 输入（entry_count 取链上+遗留的全部已解析行）。 */
export function checkpointFromVerification(
  result: LedgerVerifyResult,
  ids: { room_id: string; stream_id: string },
): { room_id: string; stream_id: string; head_seq: number; head_hash: string; entry_count: number } {
  return {
    room_id: ids.room_id,
    stream_id: ids.stream_id,
    head_seq: result.head?.seq ?? 0,
    head_hash: result.head?.entry_hash ?? "",
    entry_count: result.chained_entries + result.legacy_unverified_entries,
  };
}

export type ActivityActorKind = HubSafeActivityEvent["actor_kind"];

/**
 * 可上报 Hub 的安全元数据事件：白名单字段，永远不含正文。
 * Hub 红线：不出现 payload/content/params/params_hash，也不出现邮件正文或收件人。
 */
type SafeActivityEvent = HubSafeActivityEvent & {
  subject_id: string | null;
  status: string;
};

/** Existing Hub idempotency key, scoped to the seat's chained ledger entry. */
export function activityEventId(seatId: string, seq: number, entryHash: string): string {
  return createHash("sha256").update(`${seatId}:${seq}:${entryHash}`).digest("hex").slice(0, 36);
}

/** 输入里出现这些键一律拒绝——宁可报错也不让正文参数混进元数据管道。 */
const FORBIDDEN_ACTIVITY_KEYS = new Set([
  "payload",
  "payload_hash",
  "content",
  "params",
  "params_hash",
  "digest",
  "body",
  "to",
  "from",
  "cc",
  "bcc",
  "subject",
  "text",
  "html",
  "recipients",
  "raw",
  "message",
]);

const ACTOR_KINDS = new Set<ActivityActorKind>(["human", "agent", "helper", "system"]);

function clampString(value: unknown, max: number, name: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new Error(`activity event ${name} must be a non-empty string`);
  }
  if (value.length > max) throw new Error(`activity event ${name} exceeds ${max} chars`);
  if (hasUnicodeControlText(value)) throw new Error(`activity event ${name} contains control characters`);
  return value;
}

export function buildSafeActivityEvent(input: {
  room_id: string;
  actor_kind: ActivityActorKind;
  actor_id: string;
  kind: string;
  status: string;
  subject_id?: string | null;
  id?: string;
  now?: Date;
}): SafeActivityEvent {
  assertNoExtraForbiddenKeys(input as unknown as Record<string, unknown>);
  for (const key of Object.keys(input)) {
    if (FORBIDDEN_ACTIVITY_KEYS.has(key)) {
      throw new Error(`activity event field "${key}" is forbidden by Hub metadata redlines`);
    }
  }
  if (!ACTOR_KINDS.has(input.actor_kind)) {
    throw new Error(`activity event actor_kind must be one of ${[...ACTOR_KINDS].join("/")}`);
  }
  const now = input.now ?? new Date();
  if (!(now instanceof Date) || !Number.isFinite(now.getTime())) throw new Error("activity event created_at is invalid");
  const event: SafeActivityEvent = {
    id: clampString(input.id ?? randomUUID(), HUB_ACTIVITY_TEXT_LIMITS.id, "id"),
    room_id: clampString(input.room_id, 64, "room_id"),
    actor_kind: input.actor_kind,
    actor_id: clampString(input.actor_id, 128, "actor_id"),
    kind: clampString(input.kind, 48, "kind"),
    subject_id: input.subject_id == null ? null : clampString(input.subject_id, 64, "subject_id"),
    status: clampString(input.status, 32, "status"),
    created_at: now.toISOString(),
  };
  assertHubSafeActivityBounds(event);
  return event;
}

const HUB_ACTIVITY_TEXT_LIMITS = {
  id: 36,
  room_id: 36,
  actor_id: 128,
  kind: 48,
  subject_id: 64,
  status: 24,
} as const;

function assertHubSafeActivityBounds(event: SafeActivityEvent): void {
  if (
    event.id.length > HUB_ACTIVITY_TEXT_LIMITS.id ||
    event.room_id.length > HUB_ACTIVITY_TEXT_LIMITS.room_id ||
    event.actor_id.length > HUB_ACTIVITY_TEXT_LIMITS.actor_id ||
    event.kind.length > HUB_ACTIVITY_TEXT_LIMITS.kind ||
    (event.subject_id !== null && event.subject_id.length > HUB_ACTIVITY_TEXT_LIMITS.subject_id) ||
    event.status.length > HUB_ACTIVITY_TEXT_LIMITS.status
  ) {
    throw new Error("activity event exceeds Hub metadata bounds");
  }
}

/** 本地活动条目的粗粒度状态，仅用于筛选展示；权威细节仍是 kind 本身。 */
export type ActivityStatus = "pending" | "ok" | "denied" | "failed" | "expired" | "uncertain";

const STATUS_BY_KIND: Record<LedgerKind, ActivityStatus> = {
  sender_dropped: "denied",
  request_sent: "ok",
  request_denied: "denied",
  request_queued: "pending",
  consent_approved: "ok",
  consent_denied: "denied",
  consent_expired: "expired",
  send_failed: "failed",
  disclosure_stored: "ok",
  disclosure_rejected: "denied",
  denial_received: "ok",
  pending_received: "pending",
  task_sent: "ok",
  verdict_sent: "ok",
  task_escalated: "pending",
  member_revoked_received: "ok",
  auto_approved: "ok",
  auto_approve_failed: "failed",
  action_queued: "pending",
  action_finished: "ok",
  action_tampered: "failed",
  action_result_received: "ok",
  action_result_rejected: "denied",
  receipt_resent: "ok",
  recovered_uncertain: "uncertain",
  pointer_beacon_applied: "ok",
  pointer_beacon_rejected: "denied",
  unmatched_response: "uncertain",
};

export function ledgerEntryStatus(entry: LedgerEntry): ActivityStatus {
  if (!entry || typeof entry !== "object" || typeof entry.kind !== "string") return "uncertain";
  if (!Object.hasOwn(STATUS_BY_KIND, entry.kind)) return "uncertain";
  return STATUS_BY_KIND[entry.kind];
}

export interface LocalActivityFilter {
  /** 匹配 peer 或 sender（不区分大小写）。 */
  actor?: string;
  kind?: LedgerKind | LedgerKind[];
  status?: ActivityStatus | ActivityStatus[];
  /** ISO 时间，含边界。 */
  since?: string;
  until?: string;
  /** 取最近的 N 条匹配（返回时仍按时间先后排序）。 */
  limit?: number;
}

export interface LocalActivityQueryResult {
  entries: LedgerEntry[];
  /** 过滤前的总条数。 */
  total: number;
  /** 账本完整性摘要；文件级校验（含损坏行）请直接用 verifyLedger。 */
  integrity: LedgerVerifyResult;
}

const MAX_ACTIVITY_FILTER_VALUES = 32;

function activityFilterArrayOk(value: unknown): boolean {
  return !Array.isArray(value) || value.length <= MAX_ACTIVITY_FILTER_VALUES;
}

function activityTimeMs(value: unknown, name: "since" | "until"): number | undefined {
  if (value === undefined) return undefined;
  if (typeof value !== "string") throw new Error(`invalid_${name}`);
  if (value.length === 0 || value.length > 64 || hasUnicodeControlText(value)) throw new Error(`invalid_${name}`);
  const parsed = strictIsoTimestampMs(value);
  if (parsed === null) throw new Error(`invalid_${name}`);
  return parsed;
}

const MAX_ACTIVITY_QUERY_LIMIT = 5000;

export function queryLocalActivity(
  entries: LedgerEntry[],
  filter?: LocalActivityFilter,
  opts?: { anchoredCheckpoint?: LedgerAnchor; verification?: LedgerVerifyResult },
): LocalActivityQueryResult {
  if (!Array.isArray(entries)) throw new Error("invalid_activity_entries");
  const sinceMs = activityTimeMs(filter?.since, "since");
  const untilMs = activityTimeMs(filter?.until, "until");
  if (sinceMs !== undefined && untilMs !== undefined && sinceMs > untilMs) throw new Error("invalid_time_range");
  if (filter?.actor !== undefined) {
    if (
      typeof filter.actor !== "string" ||
      filter.actor.length === 0 ||
      filter.actor.length > 128 ||
      hasUnicodeControlText(filter.actor)
    ) throw new Error("invalid_actor");
  }
  if (
    !activityFilterArrayOk(filter?.kind) ||
    !activityFilterArrayOk(filter?.status) ||
    !activityFilterValuesOk(filter?.kind, LOCAL_ACTIVITY_KINDS) ||
    !activityFilterValuesOk(filter?.status, LOCAL_ACTIVITY_STATUSES)
  ) {
    throw new Error("invalid_activity_filter");
  }
  if (
    filter?.limit !== undefined &&
    (!Number.isInteger(filter.limit) || filter.limit < 0 || filter.limit > MAX_ACTIVITY_QUERY_LIMIT)
  ) throw new Error("invalid_limit");
  const actor = filter?.actor?.toLowerCase();
  const kinds = filter?.kind === undefined ? null : new Set(Array.isArray(filter.kind) ? filter.kind : [filter.kind]);
  const statuses =
    filter?.status === undefined ? null : new Set(Array.isArray(filter.status) ? filter.status : [filter.status]);
  let matched = entries.filter((entry) => {
    if (!entry || typeof entry !== "object") return false;
    if (actor && entry.peer !== actor && entry.sender !== actor) return false;
    if (kinds && !kinds.has(entry.kind)) return false;
    if (statuses && !statuses.has(ledgerEntryStatus(entry))) return false;
    if (sinceMs !== undefined || untilMs !== undefined) {
      const entryMs = strictIsoTimestampMs(entry.at);
      if (entryMs === null) return false;
      if (sinceMs !== undefined && entryMs < sinceMs) return false;
      if (untilMs !== undefined && entryMs > untilMs) return false;
    }
    return true;
  });
  if (filter?.limit !== undefined && matched.length > filter.limit) {
    matched = matched.slice(matched.length - filter.limit);
  }
  const integrity =
    opts?.verification ?? verifyLedgerEntries(entries, { anchoredCheckpoint: opts?.anchoredCheckpoint });
  return { entries: matched, total: entries.length, integrity };
}

const LOCAL_ACTIVITY_KINDS = new Set(Object.keys(STATUS_BY_KIND));
const LOCAL_ACTIVITY_STATUSES = new Set(["pending", "ok", "denied", "failed", "expired", "uncertain"]);

function activityFilterValuesOk(value: unknown, closed: Set<string>): boolean {
  if (value === undefined) return true;
  const values = Array.isArray(value) ? value : [value];
  return values.every((entry) => typeof entry === "string" && closed.has(entry));
}

function assertNoExtraForbiddenKeys(input: Record<string, unknown>): void {
  if (!isPlainCheckpointObject(input)) {
    throw new Error("activity event input must be a plain object");
  }
  for (const key of Object.keys(input)) {
    if (key === "__proto__" || key === "constructor" || key === "prototype" || FORBIDDEN_ACTIVITY_KEYS.has(key.toLowerCase())) {
      throw new Error(`activity event field "${key}" is forbidden by Hub metadata redlines`);
    }
  }
}
