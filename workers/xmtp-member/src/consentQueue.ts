import { isAccountId } from "./accounts.ts";
import { jsonUtf8Bytes, MAX_PARAM_BYTES, paramsShapeOk } from "./canonical.ts";
import { isBoundedText, isDateRange, type DateRange } from "./envelope.ts";
import { readStateFileNoFollow as readStateFileNoFollowWithLimit, writeJsonSecure } from "./secureFile.ts";
import { hasUnicodeControlText, strictIsoTimestampMs } from "./textBoundary.ts";

/**
 * 可判别状态机——每个阶段互斥，非法状态不可到达：
 *   pending          待批（唯一可被 claim 的入口）
 *   approved         已批准、未开始执行（重启不自动重放，由人工/过期处理）
 *   executing        执行中（attempt_at 已落盘；重启看到它 ⇒ 结果不明）
 *   awaiting_receipt 已执行/回执已签名持久化，发送未确认（只重发 outbox，绝不重新执行）
 *   completed        回执已送达（终态）
 *   denied           （终态）
 *   expired          （终态）
 *   uncertain        外部副作用结果不明，需人工对账（终态，绝不自动重放）
 */
export type ConsentStatus =
  | "pending"
  | "approved"
  | "executing"
  | "awaiting_receipt"
  | "completed"
  | "denied"
  | "expired"
  | "uncertain";

/** data=私有数据披露（默认），action=写动作执行。 */
export type ConsentKind = "data" | "action";

const DATA_CONSENT_TTL_MS = 10 * 60 * 1000;
const ACTION_CONSENT_TTL_MS = 24 * 60 * 60 * 1000;

export function consentTtl(kind: ConsentKind): number {
  return kind === "action" ? ACTION_CONSENT_TTL_MS : DATA_CONSENT_TTL_MS;
}

const MAX_DATE_UNIX_MS = 8.64e15;

function addMsClamped(base: number, delta: number): number {
  const sum = base + delta;
  if (sum > MAX_DATE_UNIX_MS) return MAX_DATE_UNIX_MS;
  if (sum < -MAX_DATE_UNIX_MS) return -MAX_DATE_UNIX_MS;
  return sum;
}

function normalizeExpiry(raw: unknown, createdMs: number, kind: ConsentKind): string {
  const latest = addMsClamped(createdMs, consentTtl(kind));
  const parsed = typeof raw === "string" ? Date.parse(raw) : NaN;
  const chosen = Number.isFinite(parsed) ? Math.min(parsed, latest) : latest;
  return new Date(chosen).toISOString();
}

const STATUSES: readonly ConsentStatus[] = [
  "pending", "approved", "executing", "awaiting_receipt",
  "completed", "denied", "expired", "uncertain",
];

/** 合法迁移表；terminal 状态无出边。 */
const TRANSITIONS: Record<ConsentStatus, readonly ConsentStatus[]> = {
  pending: ["approved", "denied", "expired"],
  approved: ["executing", "awaiting_receipt", "completed", "pending", "denied", "expired", "uncertain"],
  executing: ["awaiting_receipt", "completed", "uncertain"],
  // 自迁移只为 resend_count 补丁落盘（重发计数），不表示状态前进。
  awaiting_receipt: ["awaiting_receipt", "completed", "uncertain"],
  completed: [],
  denied: [],
  expired: [],
  uncertain: [],
};

export const MAX_QUEUE_ITEMS = 1000;
export const MAX_RECEIPT_RESEND_COUNT = 10;
export const MAX_PENDING_ITEMS = 200;
export const MAX_PENDING_PER_REQUESTER = 50;
/** 持久化文件读取上限：正常队列远低于此，超限文件按损坏拒载，不把内存交给无界输入。 */
export const MAX_CONSENT_QUEUE_BYTES = 16 * 1024 * 1024;

function readStateFileNoFollow(file: string, label: string): Promise<string | null> {
  return readStateFileNoFollowWithLimit(file, label, MAX_CONSENT_QUEUE_BYTES);
}

export interface PendingConsent {
  request_id: string;
  requester: string;
  conversation_id: string;
  scope: string;
  purpose: string;
  constraints: DateRange;
  created_at: string;
  status: ConsentStatus;
  /** 旧文件无此字段，load 时归一化为 data。 */
  kind: ConsentKind;
  /** action 的执行参数与哈希——只存本机，不外发；批准时按哈希校验未被手改。 */
  params?: Record<string, unknown>;
  params_hash?: string;
  /** 命中规则（如 house:gmail.send=ask），审批卡里展示触发原因。 */
  rule_hit?: string;
  /** 到期时间。旧文件没有此字段，load 时按 created_at+TTL 补齐。 */
  expires_at: string;
  decided_at?: string;
  /** connector.execute 被调用前落盘的执行标记；重启见 executing+attempt_at ⇒ uncertain。 */
  attempt_at?: string;
  /** 已签名待/已发送的回执信封原文（disclosure 或 action_result）。重发只发它，不重建。 */
  outbox?: string;
  outbox_at?: string;
  /** outbox 已重发次数（有界，防无限重发）。 */
  resend_count?: number;
  receipt_retry_at?: string;
  /** 终态时的外部回执状态。 */
  result_status?: "executed" | "failed" | "uncertain";
  /** 终态时的外部回执 id（如 gmail messageId），审批卡/人工对账用。 */
  result_receipt?: string;
  /** 终态时连接器的一行结果说明（如 sent/auth_required），不含敏感正文。 */
  result_summary?: string;
  /**
   * 来源：envelope=群内请示（默认/旧数据）；trigger=本机触发器发起的候选（WP7）。
   * 旧文件无此字段，load 时归一化为 undefined（等价 envelope）。
   */
  source?: "envelope" | "trigger";
  /** 批准时绑定的外部账户 id（如 gmail 账户），路由到对应凭据；须与 params.account 一致。 */
  account_id?: string;
}

export type AddResult = "added" | "duplicate" | "full";

function copy(item: PendingConsent): PendingConsent {
  return {
    ...item,
    constraints: { ...item.constraints },
    params: item.params ? structuredClone(item.params) : undefined,
  };
}

function normalizeStatus(raw: any, kind: ConsentKind): ConsentStatus {
  if (typeof raw === "string" && (STATUSES as readonly string[]).includes(raw)) return raw as ConsentStatus;
  // 状态字段损坏：action 绝不悄悄回到可重放轨道；data 无外部副作用可安全回到待批。
  return kind === "action" ? "uncertain" : "pending";
}

function normalize(raw: any): PendingConsent | null {
  if (!validConsentShape(raw)) return null;
  const kind: ConsentKind = raw.kind === "action" ? "action" : "data";
  // 损坏的 created_at 不得让启动崩——落 epoch。
  const createdParsed =
    typeof raw.created_at === "string" ? Date.parse(raw.created_at) : NaN;
  const createdMs = Number.isFinite(createdParsed) ? createdParsed : 0;
  const created = new Date(createdMs).toISOString();
  const status = normalizeStatus(raw.status, kind);
  const validOptionalTime = validStrictOptionalTime;
  if (
    (raw.outbox !== undefined && typeof raw.outbox !== "string") ||
    !validOptionalTime(raw.outbox_at) ||
    !validOptionalTime(raw.receipt_retry_at) ||
    (raw.resend_count !== undefined &&
      (!Number.isInteger(raw.resend_count) || raw.resend_count < 0 || raw.resend_count > MAX_RECEIPT_RESEND_COUNT))
  ) {
    return null;
  }
  return {
    ...raw,
    kind,
    status,
    created_at: created,
    expires_at: normalizeExpiry(raw.expires_at, createdMs, kind),
    source: raw.source === "envelope" || raw.source === "trigger" ? raw.source : undefined,
    account_id:
      typeof raw.account_id === "string" && isAccountId(raw.account_id)
        ? raw.account_id
        : undefined,
  };
}

export class ConsentQueue {
  private items: PendingConsent[] = [];
  private readonly file: string;

  private operations: Promise<void> = Promise.resolve();

  constructor(file: string) {
    this.file = file;
  }

  private enqueue<T>(operation: () => Promise<T>): Promise<T> {
    const run = this.operations.then(operation);
    this.operations = run.then(
      () => undefined,
      () => undefined
    );
    return run;
  }

  private snapshot(): PendingConsent[] {
    return this.items.map(copy);
  }

  async load(): Promise<void> {
    return this.enqueue(async () => {
      const text = await readStateFileNoFollow(this.file, "Consent queue");
      if (text === null) return;
      let raw: any;
      try {
        raw = JSON.parse(text);
      } catch {
        throw new Error("Consent queue is corrupt; refusing to load");
      }
      if (!Array.isArray(raw)) throw new Error("Consent queue is corrupt; refusing to load");
      const items = raw.flatMap((i) => {
        const n = normalize(i);
        return n ? [n] : [];
      });
      if (items.length !== raw.length) throw new Error("Consent queue is corrupt; refusing to load");
      if (items.length > MAX_QUEUE_ITEMS) throw new Error("Consent queue is corrupt; refusing to load");
      if (new Set(items.map((item) => item.request_id)).size !== items.length) {
        throw new Error("Consent queue is corrupt; refusing to load");
      }
      this.items = items;
    });
  }

  list(): PendingConsent[] {
    return this.items.map(copy);
  }

  get(requestId: string): PendingConsent | null {
    const found = this.items.find((i) => i.request_id === requestId);
    return found ? copy(found) : null;
  }

  pendingCount(requester?: string): number {
    return this.items.filter(
      (i) => i.status === "pending" && (requester === undefined || i.requester === requester)
    ).length;
  }

  hasRevocableWork(requester: string, conversationId: string): boolean {
    return this.items.some(
      (item) => item.requester === requester && item.conversation_id === conversationId
        && (item.status === "pending" || item.status === "approved"
          || item.status === "executing" || item.status === "awaiting_receipt")
    );
  }

  async add(
    item: Omit<PendingConsent, "status" | "kind" | "expires_at"> & { kind?: ConsentKind; expires_at?: string }
  ): Promise<AddResult> {
    return this.enqueue(async () => {
      if (!validConsentShape(item)) throw new Error("invalid_consent_item");
      if (this.items.some((i) => i.request_id === item.request_id)) return "duplicate";
      if (this.pendingCount() >= MAX_PENDING_ITEMS) return "full";
      if (this.pendingCount(item.requester) >= MAX_PENDING_PER_REQUESTER) return "full";
      const previous = this.snapshot();
      if (!this.makeRoom()) return "full";
      const kind = item.kind ?? "data";
      const createdMs = Date.parse(item.created_at);
      const safeCreatedMs = Number.isFinite(createdMs) ? createdMs : 0;
      const candidate = newConsentCandidate(item, kind, safeCreatedMs);
      if (!validConsentShape(candidate)) throw new Error("invalid_consent_item");
      this.items.push(candidate);
      try {
        await this.save();
        return "added";
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  /**
   * 受限迁移：目标状态必须在 TRANSITIONS 里可达，否则返回 null。
   * 置位发生在首个 await 之前——两个并发调用方不可能同时 claim 同一条 pending。
   */
  async transition(
    requestId: string,
    to: ConsentStatus,
    now: Date = new Date(),
    patch?: Partial<Pick<PendingConsent, "attempt_at" | "outbox" | "outbox_at" | "resend_count" | "result_status" | "result_receipt" | "result_summary">>
  ): Promise<PendingConsent | null> {
    return this.enqueue(async () => {
      if (patch && !validConsentPatch(patch)) throw new Error("invalid_consent_patch");
      const found = this.items.find((i) => i.request_id === requestId);
      if (!found || !TRANSITIONS[found.status].includes(to)) return null;
      const previous = this.snapshot();
      const decidedAt = now.toISOString();
      found.status = to;
      found.decided_at = decidedAt;
      if (patch) {
        for (const [key, value] of Object.entries(patch)) {
          if (value === undefined) delete (found as any)[key];
          else (found as any)[key] = value;
        }
        if ((patch.resend_count ?? 0) > 0) found.receipt_retry_at = now.toISOString();
      }
      try {
        await this.save();
        return copy(found);
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  // Status changes synchronously before the first await, so two concurrent
  // callers can never both claim the same pending item.
  // 目标状态按 TRANSITIONS 判定：pending→approved 之外，还允许把
  // approved（已批准未开始）的条目取消成 denied/expired——主人随时能收回尚未执行的决定。
  async claim(
    requestId: string,
    status: "approved" | "denied" | "expired",
    now: Date = new Date()
  ): Promise<PendingConsent | null> {
    return this.enqueue(async () => {
      const found = this.items.find((i) => i.request_id === requestId);
      if (!found || !TRANSITIONS[found.status].includes(status)) return null;
      const previous = this.snapshot();
      const decidedAt = now.toISOString();
      found.status = status;
      found.decided_at = decidedAt;
      try {
        await this.save();
        return copy(found);
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  // Only release before transport is attempted: an ambiguous send must not be replayed.
  async releaseApproval(requestId: string): Promise<void> {
    await this.enqueue(async () => {
      const found = this.items.find(i => i.request_id === requestId);
      if (found?.status !== "approved") return;
      const previous = this.snapshot();
      found.status = "pending";
      found.decided_at = undefined;
      try {
        await this.save();
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  dueForExpiry(now: Date): PendingConsent[] {
    const nowMs = now instanceof Date ? now.getTime() : Number.NaN;
    if (!Number.isFinite(nowMs)) throw new RangeError("Invalid time value");
    return this.items
      .filter(
        (i) =>
          (i.status === "pending" || i.status === "approved") &&
          (!Number.isFinite(Date.parse(i.expires_at)) || Date.parse(i.expires_at) <= nowMs)
      )
      .map(copy);
  }

  /**
   * 已构建回执但发送未确认的条目——重发口。
   * 不变量：outbox 非空 ⟺ 签名回执已落盘但送达未被确认（送达即清 outbox）。
   * 覆盖两种来源：awaiting_receipt（正常执行路径）与 uncertain+outbox
   * （崩溃恢复补签的 uncertain 回执——状态保持终态，只补发不重回执行轨道）。
   */
  pendingReceipts(): PendingConsent[] {
    return this.items
      .filter(
        (i) =>
          typeof i.outbox === "string" &&
          (i.status === "awaiting_receipt" || i.status === "uncertain")
      )
      .map(copy);
  }

  /**
   * uncertain 终态条目的回执补丁口：只允许写回执相关字段，status 永不被改——
   * 崩溃恢复补签的 action_result 靠它落盘 outbox，送达后靠它清 outbox。
   * 非 uncertain 条目一律返回 null，不给任何回到可重放轨道的缝。
   */
  async patchUncertainReceipt(
    requestId: string,
    patch: Partial<
      Pick<
        PendingConsent,
        "outbox" | "outbox_at" | "resend_count" | "result_status" | "result_receipt" | "result_summary"
      >
    >,
    now: Date = new Date()
  ): Promise<PendingConsent | null> {
    return this.enqueue(async () => {
      if (!validConsentPatch(patch)) throw new Error("invalid_consent_patch");
      const found = this.items.find((i) => i.request_id === requestId);
      if (!found || found.status !== "uncertain") return null;
      assertValidConsentClock(now);
      const previous = this.snapshot();
      for (const [key, value] of Object.entries(patch)) {
        if (value === undefined) delete (found as any)[key];
        else (found as any)[key] = value;
      }
      if ((patch.resend_count ?? 0) > 0) found.receipt_retry_at = now.toISOString();
      try {
        await this.save();
        return copy(found);
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  /** 群撤销只取消同会话尚未开始执行的审批；执行中与待回执项保留真实状态。 */
  async denyAllPendingForRequester(requester: string, conversationId: string, now: Date): Promise<string[]> {
    if (typeof requester !== "string" || typeof conversationId !== "string") return [];
    return this.enqueue(async () => {
      const ids: string[] = [];
      const previous = this.snapshot();
      const decidedAt = now.toISOString();
      for (const item of this.items) {
        if ((item.status === "pending" || item.status === "approved")
          && item.requester === requester && item.conversation_id === conversationId) {
          item.status = "denied";
          item.decided_at = decidedAt;
          ids.push(item.request_id);
        }
      }
      if (ids.length === 0) return ids;
      try {
        await this.save();
        return ids;
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  /**
   * 重启对账：executing ⇒ uncertain（执行窗口不明，绝不自动重放）；
   * 返回被改的条目，调用方记账本。awaiting_receipt 保持——由重发路径处理。
   */
  async recoverAfterLoad(): Promise<PendingConsent[]> {
    return this.enqueue(async () => {
      const changed: PendingConsent[] = [];
      const previous = this.snapshot();
      for (const item of this.items) {
        if (item.status === "executing") {
          item.status = "uncertain";
          item.decided_at = new Date().toISOString();
          changed.push(copy(item));
        }
      }
      if (changed.length === 0) return changed;
      try {
        await this.save();
        return changed;
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  private makeRoom(): boolean {
    const TERMINAL: ConsentStatus[] = ["completed", "denied", "expired", "uncertain"];
    while (this.items.length >= MAX_QUEUE_ITEMS) {
      const idx = this.items.findIndex((i) => TERMINAL.includes(i.status));
      if (idx === -1) return false;
      this.items.splice(idx, 1);
    }
    return true;
  }

  private async save(): Promise<void> {
    await writeJsonSecure(this.file, this.items);
  }
}

function newConsentCandidate(
  item: Omit<PendingConsent, "status" | "kind" | "expires_at"> & { kind?: ConsentKind; expires_at?: string },
  kind: ConsentKind,
  safeCreatedMs: number,
): PendingConsent {
  return {
    ...item,
    kind,
    constraints: { ...item.constraints },
    params: item.params ? structuredClone(item.params) : undefined,
    created_at: new Date(safeCreatedMs).toISOString(),
    expires_at: normalizeExpiry(item.expires_at, safeCreatedMs, kind),
    status: "pending",
  };
}

const CONSENT_REQUEST_TEXT_MAX = 64;
const CONSENT_ACTOR_TEXT_MAX = 128;
const CONVERSATION_ID_MAX_CHARS = 256;
const RULE_HIT_MAX_CHARS = 256;
const RESULT_RECEIPT_MAX_CHARS = 200;
const RESULT_SUMMARY_MAX_CHARS = 500;
const OUTBOX_MAX_BYTES = 64 * 1024;

const CONSENT_KEYS = new Set([
  "request_id",
  "requester",
  "conversation_id",
  "scope",
  "purpose",
  "constraints",
  "created_at",
  "status",
  "kind",
  "params",
  "params_hash",
  "rule_hit",
  "expires_at",
  "decided_at",
  "attempt_at",
  "outbox",
  "outbox_at",
  "resend_count",
  "receipt_retry_at",
  "result_status",
  "result_receipt",
  "result_summary",
  "source",
  "account_id",
]);

function boundedConsentIdentifier(value: unknown, maxChars: number): value is string {
  return (
    typeof value === "string" &&
    value.length > 0 &&
    value.trim().length > 0 &&
    value.length <= maxChars &&
    !hasUnicodeControlText(value)
  );
}

function validConsentConstraints(value: unknown): value is DateRange {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const keys = Object.keys(value);
  if (!keys.every((key) => key === "date_from" || key === "date_to" || key === "query")) return false;
  if (!Object.prototype.hasOwnProperty.call(value, "date_from") || !Object.prototype.hasOwnProperty.call(value, "date_to")) return false;
  const range = value as DateRange & { query?: unknown };
  if (
    range.query !== undefined &&
    (typeof range.query !== "string" || range.query.length === 0 || range.query.length > 200 || hasUnicodeControlText(range.query))
  ) return false;
  if (range.date_from === "" && range.date_to === "") return true;
  return isDateRange(range);
}

function exactJsonValue(value: unknown, seen = new Set<object>()): boolean {
  if (value === null || typeof value === "string" || typeof value === "boolean") return true;
  if (typeof value === "number") return Number.isFinite(value);
  if (!value || typeof value !== "object" || seen.has(value)) return false;
  seen.add(value);
  try {
    if (Array.isArray(value)) {
      if (Object.keys(value).length !== value.length) return false;
      for (let index = 0; index < value.length; index += 1) {
        if (!Object.prototype.hasOwnProperty.call(value, index) || !exactJsonValue(value[index], seen)) return false;
      }
      return true;
    }
    const prototype = Object.getPrototypeOf(value);
    if (prototype !== Object.prototype && prototype !== null) return false;
    return Object.values(value).every((entry) => exactJsonValue(entry, seen));
  } finally {
    seen.delete(value);
  }
}

function validConsentParams(value: unknown): boolean {
  if (value === undefined) return true;
  if (!paramsShapeOk(value) || !exactJsonValue(value)) return false;
  const bytes = jsonUtf8Bytes(value);
  return bytes !== null && bytes <= MAX_PARAM_BYTES;
}

function validStrictOptionalTime(value: unknown): boolean {
  return value === undefined || (typeof value === "string" && strictIsoTimestampMs(value) !== null);
}

function validOutboxText(value: unknown): boolean {
  return (
    typeof value === "string" &&
    Buffer.byteLength(value, "utf8") <= OUTBOX_MAX_BYTES &&
    !hasUnicodeControlText(value, { allowJoiners: true })
  );
}

function validReceiptText(value: unknown, maxChars: number): boolean {
  return (
    typeof value === "string" &&
    value.length > 0 &&
    value.length <= maxChars &&
    !hasUnicodeControlText(value, { allowJoiners: true })
  );
}

function validConsentShape(raw: any): boolean {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return false;
  const proto = Object.getPrototypeOf(raw);
  if (proto !== Object.prototype && proto !== null) return false;
  if (Object.keys(raw).some((key) => !CONSENT_KEYS.has(key))) return false;
  if (raw.kind !== undefined && raw.kind !== "data" && raw.kind !== "action") return false;
  if (!boundedConsentIdentifier(raw.request_id, CONSENT_REQUEST_TEXT_MAX)) return false;
  if (!boundedConsentIdentifier(raw.requester, CONSENT_ACTOR_TEXT_MAX)) return false;
  if (
    typeof raw.conversation_id !== "string" ||
    raw.conversation_id.length > CONVERSATION_ID_MAX_CHARS ||
    hasUnicodeControlText(raw.conversation_id)
  ) return false;
  if (!boundedConsentIdentifier(raw.scope, 64)) return false;
  if (!isBoundedText(raw.purpose, 280)) return false;
  if (!validConsentConstraints(raw.constraints)) return false;
  if (!validConsentParams(raw.params)) return false;
  if (raw.params_hash !== undefined && (typeof raw.params_hash !== "string" || !/^[0-9a-f]{64}$/.test(raw.params_hash))) return false;
  if (raw.rule_hit !== undefined && !validReceiptText(raw.rule_hit, RULE_HIT_MAX_CHARS)) return false;
  if (!validStrictOptionalTime(raw.decided_at) || !validStrictOptionalTime(raw.attempt_at)) return false;
  if (raw.outbox !== undefined && !validOutboxText(raw.outbox)) return false;
  if (raw.result_status !== undefined && raw.result_status !== "executed" && raw.result_status !== "failed" && raw.result_status !== "uncertain") return false;
  if (raw.result_receipt !== undefined && !validReceiptText(raw.result_receipt, RESULT_RECEIPT_MAX_CHARS)) return false;
  if (raw.result_summary !== undefined && !isBoundedText(raw.result_summary, RESULT_SUMMARY_MAX_CHARS)) return false;
  if (raw.source !== undefined && raw.source !== "envelope" && raw.source !== "trigger") return false;
  if (raw.account_id !== undefined && (typeof raw.account_id !== "string" || !/^[a-zA-Z0-9._-]{1,64}$/.test(raw.account_id))) return false;
  if (raw.account_id !== undefined && !isAccountId(raw.account_id)) return false;
  if (!validStrictOptionalTime(raw.outbox_at) || !validStrictOptionalTime(raw.receipt_retry_at)) return false;
  if (raw.resend_count !== undefined && (!Number.isInteger(raw.resend_count) || raw.resend_count < 0 || raw.resend_count > MAX_RECEIPT_RESEND_COUNT)) return false;
  return true;
}

const CONSENT_PATCH_KEYS = new Set(["attempt_at", "outbox", "outbox_at", "resend_count", "result_status", "result_receipt", "result_summary"]);

function assertValidConsentClock(now: Date): void {
  now.toISOString();
}

function validConsentPatch(patch: Record<string, unknown>): boolean {
  if (!patch || typeof patch !== "object" || Array.isArray(patch)) return false;
  const proto = Object.getPrototypeOf(patch);
  if (proto !== Object.prototype && proto !== null) return false;
  for (const [key, value] of Object.entries(patch)) {
    if (!CONSENT_PATCH_KEYS.has(key)) return false;
    if (value === undefined) continue;
    if ((key === "attempt_at" || key === "outbox_at") && !validStrictOptionalTime(value)) return false;
    if (key === "outbox" && !validOutboxText(value)) return false;
    if (key === "resend_count" && (!Number.isInteger(value) || (value as number) < 0 || (value as number) > MAX_RECEIPT_RESEND_COUNT)) return false;
    if (key === "result_status" && value !== "executed" && value !== "failed" && value !== "uncertain") return false;
    if (key === "result_receipt" && !validReceiptText(value, RESULT_RECEIPT_MAX_CHARS)) return false;
    if (key === "result_summary" && !isBoundedText(value, RESULT_SUMMARY_MAX_CHARS)) return false;
  }
  return true;
}
