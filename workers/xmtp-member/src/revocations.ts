import type { ConsentQueue } from "./consentQueue.ts";
import type { Policy } from "./policy.ts";
import { DEFAULT_STATE_FILE_MAX_BYTES, readStateFileNoFollow as readStateFileNoFollowWithLimit, writeJsonSecure } from "./secureFile.ts";
import { hasUnicodeControlText } from "./textBoundary.ts";

/**
 * member_revoked 是不可信输入：只能当「重新核实群成员」的提示。
 * 本模块实现真实的安全判定——
 * 1. 只有本房 active group 会话里的广播才有意义；DM/其它群一律 ignored_context，绝不清授权。
 * 2. 核实前先 sync()，再读 members()；目标仍在 → unconfirmed（不清）。
 * 3. 确认缺席才写该 conversation 的撤销记录，并取消同会话尚未执行的审批；
 *    DM 授权、其它会话审批和全局白名单不受群成员变化影响。
 * 4. 只核实有可撤销状态的目标；全局限速、有界持久队列，重试突发耗尽后转低频复查。
 */

export type MemberRevokedOutcome =
  | "applied"           // 核实缺席且已清理并持久化
  | "already_revoked"   // 早前已确认撤销——幂等，不再拉成员表
  | "duplicate"         // 同一 request_id 重复广播
  | "rate_limited"      // 地址或全局核实过于频繁，交给有界重试
  | "unconfirmed"       // 核实失败或目标仍在群里——不清，排有界重试
  | "no_revocable_state" // 无授权、白名单或未执行审批——不核实、不写撤销
  | "ignored_context";  // 私聊或非本房群的广播——不核实、不清、不重试

export interface RevokedEntry {
  address: string;
  at: string;
  sender: string;
  conversation_id: string;
}

function readStateFileNoFollow(file: string, label: string): Promise<string | null> {
  return readStateFileNoFollowWithLimit(file, label, DEFAULT_STATE_FILE_MAX_BYTES);
}

/** 群会话作用域的撤销名单；不会撤销同一地址在 DM 或其它会话里的授权。 */
const DEFAULT_MAX_REVOCATION_ENTRIES = 4_096;
const MAX_OVERFLOW_CONVERSATIONS = 64;
const OVERFLOW_ALL = "*";

type OverflowMarker = { revocation_overflow: true; conversation_id: string; at: string };

function isOverflowMarker(raw: any): raw is OverflowMarker {
  return raw?.revocation_overflow === true && typeof raw.conversation_id === "string" && raw.conversation_id.length > 0;
}

export class RevocationStore {
  private entries = new Map<string, RevokedEntry>();
  private overflowConversations = new Map<string, string>();
  private overflowAll: string | null = null;
  private readonly file: string;
  private readonly maxEntries: number;
  private operations: Promise<void> = Promise.resolve();

  constructor(file: string, options: { maxEntries?: number } = {}) {
    this.file = file;
    this.maxEntries = options.maxEntries ?? DEFAULT_MAX_REVOCATION_ENTRIES;
    if (!Number.isInteger(this.maxEntries) || this.maxEntries <= 0) throw new Error("invalid_revocation_store_max_entries");
  }

  private enqueue<T>(operation: () => Promise<T>): Promise<T> {
    const run = this.operations.then(operation);
    this.operations = run.then(
      () => undefined,
      () => undefined
    );
    return run;
  }

  private snapshotState(): {
    entries: Map<string, RevokedEntry>;
    overflowConversations: Map<string, string>;
    overflowAll: string | null;
  } {
    return {
      entries: new Map(this.entries),
      overflowConversations: new Map(this.overflowConversations),
      overflowAll: this.overflowAll,
    };
  }

  private restoreState(snapshot: {
    entries: Map<string, RevokedEntry>;
    overflowConversations: Map<string, string>;
    overflowAll: string | null;
  }): void {
    this.entries = snapshot.entries;
    this.overflowConversations = snapshot.overflowConversations;
    this.overflowAll = snapshot.overflowAll;
  }

  private key(address: string, conversationId: string): string {
    return `${conversationId}:${address.toLowerCase()}`;
  }

  async load(): Promise<void> {
    return this.enqueue(async () => {
      const text = await readStateFileNoFollow(this.file, "Revocation store");
      if (text === null) return;
      let raw: any;
      try {
        raw = JSON.parse(text);
      } catch {
        throw new Error("Revocation store is corrupt; refusing to load");
      }
      if (!Array.isArray(raw)) throw new Error("Revocation store is corrupt; refusing to load");
      const entries = new Map<string, RevokedEntry>();
      const overflow = new Map<string, string>();
      let overflowAll: string | null = null;
      for (const e of raw) {
        if (isOverflowMarker(e)) {
          if (e.conversation_id === OVERFLOW_ALL) overflowAll = typeof e.at === "string" ? e.at : "";
          else overflow.set(e.conversation_id, typeof e.at === "string" ? e.at : "");
          continue;
        }
        if (!e || typeof e.address !== "string" || !/^0x[0-9a-f]{40}$/.test(e.address)
          || typeof e.conversation_id !== "string" || e.conversation_id.length === 0) {
          throw new Error("Revocation store is corrupt; refusing to load");
        }
        if (Array.isArray(e) || Object.hasOwn(e, "__proto__") || Object.hasOwn(e, "constructor") || Object.hasOwn(e, "prototype")) {
          throw new Error("Revocation store is corrupt; refusing to load");
        }
        const entry = {
          address: e.address,
          at: typeof e.at === "string" ? e.at : "",
          sender: typeof e.sender === "string" ? e.sender : "",
          conversation_id: e.conversation_id,
        };
        const key = this.key(entry.address, entry.conversation_id);
        if (entries.has(key)) throw new Error("Revocation store is corrupt; refusing to load");
        entries.set(key, entry);
      }
      this.entries = entries;
      this.overflowConversations = overflow;
      this.overflowAll = overflowAll;
      const beforeTrim = this.entries.size;
      this.evictExactEntries(false);
      if (beforeTrim > this.maxEntries || raw.length !== this.persisted().length) await writeJsonSecure(this.file, this.persisted());
    });
  }

  private markOverflow(conversationId: string): void {
    if (this.overflowAll !== null || this.overflowConversations.has(conversationId)) return;
    const at = new Date().toISOString();
    if (this.overflowConversations.size >= MAX_OVERFLOW_CONVERSATIONS) {
      this.overflowAll = at;
      this.overflowConversations.clear();
      return;
    }
    this.overflowConversations.set(conversationId, at);
  }

  private evictExactEntries(forInsert = true): void {
    while (forInsert ? this.entries.size >= this.maxEntries : this.entries.size > this.maxEntries) {
      const oldestKey = this.entries.keys().next().value as string | undefined;
      if (oldestKey === undefined) break;
      const oldest = this.entries.get(oldestKey);
      this.entries.delete(oldestKey);
      if (oldest) this.markOverflow(oldest.conversation_id);
    }
  }

  private persisted(): Array<RevokedEntry | OverflowMarker> {
    const out: Array<RevokedEntry | OverflowMarker> = [...this.entries.values()];
    if (this.overflowAll !== null) out.push({ revocation_overflow: true, conversation_id: OVERFLOW_ALL, at: this.overflowAll });
    else for (const [conversation_id, at] of this.overflowConversations) out.push({ revocation_overflow: true, conversation_id, at });
    return out;
  }

  has(address: string, conversationId: string): boolean {
    if (this.overflowAll === null && (typeof address !== "string" || typeof conversationId !== "string")) return false;
    return this.overflowAll !== null
      || this.overflowConversations.has(conversationId)
      || this.entries.has(this.key(address, conversationId));
  }

  list(): RevokedEntry[] {
    return [...this.entries.values()];
  }

  async add(entry: RevokedEntry): Promise<void> {
    return this.enqueue(async () => {
      if (
        !entry ||
        typeof entry !== "object" ||
        !revocationAddressText(entry.address) ||
        !revocationAddressText(entry.sender) ||
        !boundedRevocationIdText(entry.conversation_id) ||
        typeof entry.at !== "string" || entry.at.length > 64 || hasUnicodeControlText(entry.at)
      ) {
        throw new Error("invalid_revocation_entry");
      }
      const previous = this.snapshotState();
      const normalized: RevokedEntry = {
        address: entry.address.toLowerCase(),
        at: entry.at,
        sender: entry.sender.toLowerCase(),
        conversation_id: entry.conversation_id,
      };
      const key = this.key(normalized.address, normalized.conversation_id);
      if (!this.entries.has(key)) this.evictExactEntries();
      this.entries.set(key, normalized);
      try {
        await writeJsonSecure(this.file, this.persisted());
      } catch (error) {
        this.restoreState(previous);
        throw error;
      }
    });
  }

  async remove(address: string, conversationId: string): Promise<void> {
    if (typeof address !== "string" || typeof conversationId !== "string") return;
    return this.enqueue(async () => {
      const previous = this.snapshotState();
      const key = this.key(address, conversationId);
      const removed = this.entries.get(key);
      if (!removed || !this.entries.delete(key)) return;
      try {
        await writeJsonSecure(this.file, this.persisted());
      } catch (error) {
        if (!this.entries.has(key)) this.entries.set(key, removed);
        this.restoreState(previous);
        throw error;
      }
    });
  }
}

const MAX_REVOCATION_WINDOW_ENTRIES = 100_000;
const MAX_RETRY_DELAY_MS = 7 * 24 * 60 * 60_000;
const MAX_REVOCATION_CLOCK_MS = Number.MAX_SAFE_INTEGER - MAX_RETRY_DELAY_MS;
const MAX_REVOCATION_ID_CHARS = 256;

function validWindowCount(value: number): boolean {
  return Number.isSafeInteger(value) && value > 0 && value <= MAX_REVOCATION_WINDOW_ENTRIES;
}

function validWindowMs(value: number): boolean {
  return Number.isFinite(value) && value >= 0 && value <= Number.MAX_SAFE_INTEGER;
}

function validRevocationClock(now: number): boolean {
  return Number.isFinite(now) && now >= 0 && now <= MAX_REVOCATION_CLOCK_MS;
}

function requireRevocationClock(now: number): void {
  if (!validRevocationClock(now)) throw new Error("invalid_revocation_clock");
}

function boundedRevocationIdText(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= MAX_REVOCATION_ID_CHARS && !hasUnicodeControlText(value);
}

/** 广播去重（request_id 有界集合）+ 每地址与全局核实限速。 */
export class RevocationDedup {
  private readonly maxSeen: number;
  private readonly verifyIntervalMs: number;
  private readonly globalVerifyIntervalMs: number;
  private readonly maxVerifyAddresses: number;
  private seen: string[] = [];
  private seenSet = new Set<string>();
  private lastVerifyAt = new Map<string, number>();
  private lastGlobalVerifyAt: number | null = null;

  constructor(opts: { maxSeen?: number; verifyIntervalMs?: number; globalVerifyIntervalMs?: number; maxVerifyAddresses?: number } = {}) {
    this.maxSeen = opts.maxSeen ?? 1000;
    this.verifyIntervalMs = opts.verifyIntervalMs ?? 15_000;
    this.globalVerifyIntervalMs = opts.globalVerifyIntervalMs ?? 1_000;
    this.maxVerifyAddresses = opts.maxVerifyAddresses ?? 1_000;
    if (!validWindowCount(this.maxSeen) || !validWindowMs(this.verifyIntervalMs)
      || !validWindowMs(this.globalVerifyIntervalMs) || !validWindowCount(this.maxVerifyAddresses)) {
      throw new Error("invalid_revocation_verify_window_limit");
    }
  }

  /** 返回 false = 同 request_id 已见过。 */
  seenOnce(requestId: string): boolean {
    if (typeof requestId !== "string" || requestId.length === 0 || requestId.length > MAX_REVOCATION_ID_CHARS || hasUnicodeControlText(requestId)) {
      return false;
    }
    if (this.seenSet.has(requestId)) return false;
    this.seenSet.add(requestId);
    this.seen.push(requestId);
    while (this.seen.length > this.maxSeen) {
      const oldest = this.seen.shift()!;
      this.seenSet.delete(oldest);
    }
    return true;
  }

  verifyAllowed(address: string, now: number, skipAddressWindow = false): boolean {
    requireRevocationClock(now);
    address = typeof address === "string" ? address.toLowerCase() : "";
    if (this.lastGlobalVerifyAt !== null && now < this.lastGlobalVerifyAt) this.lastGlobalVerifyAt = null;
    if (this.lastGlobalVerifyAt !== null && now - this.lastGlobalVerifyAt < this.globalVerifyIntervalMs) {
      return false;
    }
    if (skipAddressWindow) return true;
    const last = this.lastVerifyAt.get(address);
    if (last !== undefined && now < last) return true;
    return last === undefined || now - last >= this.verifyIntervalMs;
  }

  markVerify(address: string, now: number): void {
    requireRevocationClock(now);
    address = typeof address === "string" ? address.toLowerCase() : "";
    if (this.lastVerifyAt.has(address)) this.lastVerifyAt.delete(address);
    while (this.lastVerifyAt.size >= this.maxVerifyAddresses) {
      this.lastVerifyAt.delete(this.lastVerifyAt.keys().next().value as string);
    }
    this.lastVerifyAt.set(address, now);
    this.lastGlobalVerifyAt = now;
  }

  verificationWindowSize(): number {
    return this.lastVerifyAt.size;
  }
}

/** 未确认的撤销提示：有界持久队列 + 退避重核；一轮失败后转低频复查。 */
export interface PendingRevocation {
  address: string;
  conversationId: string;
  sender: string;
  requestId: string;
  attempts: number;
  nextAttemptAt: number;
}

function lowerIfString(value: unknown): unknown {
  return typeof value === "string" ? value.toLowerCase() : value;
}

function revocationAddressText(value: unknown): value is string {
  return typeof value === "string" && /^0x[0-9a-fA-F]{40}$/.test(value);
}

function validRetryEntryInput(value: unknown): value is Omit<PendingRevocation, "attempts" | "nextAttemptAt"> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const entry = value as Record<string, unknown>;
  return revocationAddressText(entry.address)
    && revocationAddressText(entry.sender)
    && boundedRevocationIdText(entry.conversationId)
    && boundedRevocationIdText(entry.requestId);
}

export class RevocationRetries {
  private readonly maxAttempts: number;
  private readonly baseDelayMs: number;
  private readonly stalledDelayMs: number;
  private readonly maxPending: number;
  private readonly file?: string;
  private pending = new Map<string, PendingRevocation>();
  private operations: Promise<void> = Promise.resolve();

  constructor(opts: {
    maxAttempts?: number;
    baseDelayMs?: number;
    stalledDelayMs?: number;
    maxPending?: number;
    file?: string;
  } = {}) {
    this.maxAttempts = opts.maxAttempts ?? 5;
    this.baseDelayMs = opts.baseDelayMs ?? 60_000;
    this.stalledDelayMs = opts.stalledDelayMs ?? 60 * 60_000;
    this.maxPending = opts.maxPending ?? 100;
    if (!Number.isSafeInteger(this.maxAttempts) || this.maxAttempts < 1 || this.maxAttempts > 1_024
      || !validWindowMs(this.baseDelayMs) || this.baseDelayMs > MAX_RETRY_DELAY_MS
      || !validWindowMs(this.stalledDelayMs) || this.stalledDelayMs > MAX_RETRY_DELAY_MS
      || !Number.isSafeInteger(this.maxPending) || this.maxPending < 1 || this.maxPending > 4_096) {
      throw new Error("invalid_revocation_retry_options");
    }
    this.file = opts.file;
  }

  private key(address: string, conversationId: string): string {
    return `${conversationId}:${address.toLowerCase()}`;
  }

  private enqueue<T>(operation: () => Promise<T>): Promise<T> {
    const run = this.operations.then(operation);
    this.operations = run.then(
      () => undefined,
      () => undefined
    );
    return run;
  }

  async idle(): Promise<void> {
    await this.operations;
  }

  async load(): Promise<void> {
    if (!this.file) return;
    return this.enqueue(async () => {
      if (!this.file) return;
      const text = await readStateFileNoFollow(this.file, "Pending revocation store");
      if (text === null) return;
      let raw: unknown;
      try {
        raw = JSON.parse(text);
      } catch {
        throw new Error("Pending revocation store is corrupt; refusing to load");
      }
      if (!Array.isArray(raw) || raw.length > this.maxPending) {
        throw new Error("Pending revocation store is corrupt; refusing to load");
      }
      const restored = new Map<string, PendingRevocation>();
      let migratedCase = false;
      for (const value of raw) {
        // wave132d P1-2：旧文件可能存校验和大写地址；先归一大小写再走 isPending
        // 小写校验，两份规约（RevocationStore / RevocationRetries）自此同键。
        if (!value || typeof value !== "object" || Array.isArray(value) || typeof value.address !== "string") throw new Error("Pending revocation store corrupt");
        if (Object.hasOwn(value, "__proto__") || Object.hasOwn(value, "constructor") || Object.hasOwn(value, "prototype")) {
          throw new Error("Pending revocation store corrupt");
        }
        if (typeof value.conversationId !== "string") throw new Error("Pending revocation store corrupt");
        const entry = { ...value, address: value.address.toLowerCase(), sender: lowerIfString(value.sender) };
        const key = this.key(entry.address, entry.conversationId);
        if (restored.has(key)) throw new Error("Pending revocation store is corrupt; refusing to load");
        if (!this.isPending(entry)) throw new Error("Pending revocation store corrupt");
        restored.set(key, entry);
        if (entry.address !== value.address || entry.sender !== value.sender) migratedCase = true;
      }
      this.pending = restored;
      if (migratedCase) await this.save();
    });
  }

  private isPending(value: unknown): value is PendingRevocation {
    if (!value || typeof value !== "object") return false;
    if (!("address" in value) || !("conversationId" in value) || !("sender" in value)
      || !("requestId" in value) || !("attempts" in value) || !("nextAttemptAt" in value)) return false;
    return typeof value.address === "string" && /^0x[0-9a-f]{40}$/.test(value.address)
      && boundedRevocationIdText(value.conversationId)
      && typeof value.sender === "string" && /^0x[0-9a-f]{40}$/.test(value.sender)
      && boundedRevocationIdText(value.requestId)
      && typeof value.attempts === "number" && Number.isInteger(value.attempts)
      && value.attempts >= 0 && value.attempts < this.maxAttempts
      && typeof value.nextAttemptAt === "number" && Number.isFinite(value.nextAttemptAt)
      && value.nextAttemptAt >= 0;
  }

  list(): PendingRevocation[] {
    return [...this.pending.values()].map((entry) => ({ ...entry }));
  }

  private async save(): Promise<void> {
    if (this.file) await writeJsonSecure(this.file, this.list());
  }

  schedule(entry: Omit<PendingRevocation, "attempts" | "nextAttemptAt">, now: number): Promise<boolean> {
    return this.enqueue(async () => {
      if (!validRetryEntryInput(entry)) throw new Error("invalid_revocation_retry_entry");
      requireRevocationClock(now);
      const key = this.key(entry.address, entry.conversationId);
      if (this.pending.has(key)) return true;
      if (this.pending.size >= this.maxPending) return false;
      const pending = { ...entry, address: entry.address.toLowerCase(), sender: entry.sender.toLowerCase(), attempts: 0, nextAttemptAt: now };
      this.pending.set(key, pending);
      try {
        await this.save();
        return true;
      } catch (error) {
        this.pending.delete(key);
        throw error;
      }
    });
  }

  due(now: number): PendingRevocation[] {
    requireRevocationClock(now);
    return this.list().filter((entry) => entry.nextAttemptAt <= now);
  }

  /** 每轮重试有界；耗尽后保留待核记录并降低频率，而不是永久失去复查机会。 */
  fail(entry: PendingRevocation, now: number): Promise<boolean> {
    return this.enqueue(async () => {
      requireRevocationClock(now);
      const key = this.key(entry.address, entry.conversationId);
      const current = this.pending.get(key);
      if (!current) return false;
      const previous = { ...current };
      current.attempts += 1;
      const stalled = current.attempts >= this.maxAttempts;
      current.nextAttemptAt = stalled
        ? now + this.stalledDelayMs
        : now + this.baseDelayMs * current.attempts;
      if (stalled) current.attempts = 0;
      try {
        await this.save();
        return !stalled;
      } catch (error) {
        this.pending.set(key, previous);
        throw error;
      }
    });
  }

  done(entry: PendingRevocation): Promise<void> {
    return this.enqueue(async () => {
      const key = this.key(entry.address, entry.conversationId);
      const current = this.pending.get(key);
      if (!current) return;
      this.pending.delete(key);
      try {
        await this.save();
      } catch (error) {
        this.pending.set(key, current);
        throw error;
      }
    });
  }

  defer(entry: PendingRevocation, now: number, delayMs = 1_500): Promise<void> {
    return this.enqueue(async () => {
      requireRevocationClock(now);
      if (!validWindowMs(delayMs) || delayMs > MAX_RETRY_DELAY_MS) throw new Error("invalid_revocation_retry_delay");
      const key = this.key(entry.address, entry.conversationId);
      const current = this.pending.get(key);
      if (!current) return;
      const previous = { ...current };
      current.nextAttemptAt = Math.max(current.nextAttemptAt, now + delayMs);
      try {
        await this.save();
      } catch (error) {
        this.pending.set(key, previous);
        throw error;
      }
    });
  }

  size(): number {
    return this.pending.size;
  }
}

export interface RevokeConversationLike {
  isGroup?(): boolean;
  conversation?: {
    id?: string;
    sync?(): Promise<unknown>;
    members?(): Promise<{ accountIdentifiers?: { identifier?: string }[] }[]>;
  };
}

export interface ApplyRevokedDeps {
  /** 本房 active group id；非该会话的广播一律 ignored_context。 */
  activeGroupId: () => string | null;
  getConversation: (id: string) => Promise<RevokeConversationLike | null>;
  syncAll: () => Promise<void>;
  policy: Policy;
  allowedSenders: string[];
  revoked: RevocationStore;
  dedup: RevocationDedup;
  queue?: ConsentQueue;
  /** 为 true 时只跳过每地址限速；全局限速仍生效。 */
  fromRetry?: boolean;
  now: () => Date;
}

export interface ApplyRevokedResult {
  outcome: MemberRevokedOutcome;
  /** 已通过 sync+members 确认目标仍在群内；区别于成员表读取失败。 */
  subjectPresent?: boolean;
  /** 被清理的 pending consent request_id 列表（记账本用）。 */
  deniedRequestIds: string[];
}

async function verifyAbsent(
  address: string,
  conversationId: string,
  deps: ApplyRevokedDeps
): Promise<"absent" | "present" | "unknown" | "ignored_context"> {
  let ctx: RevokeConversationLike | null;
  try {
    ctx = await deps.getConversation(conversationId);
    if (!ctx) {
      await deps.syncAll();
      ctx = await deps.getConversation(conversationId);
    }
  } catch {
    return "unknown";
  }
  if (!ctx) return "unknown";
  if (ctx.isGroup?.() !== true) return "ignored_context";
  const conv = ctx.conversation;
  if (conv?.id !== conversationId || typeof conv.members !== "function") return "ignored_context";
  try {
    await conv.sync?.();
  } catch {
    return "unknown";
  }
  let present: Set<string>;
  try {
    const members = await conv.members();
    if (members.length === 0) return "unknown";
    present = new Set<string>();
    for (const member of members) {
      if (!Array.isArray(member.accountIdentifiers) || member.accountIdentifiers.length === 0) {
        return "unknown";
      }
      for (const identifier of member.accountIdentifiers) {
        const address = identifier.identifier?.toLowerCase() ?? "";
        if (!/^0x[0-9a-f]{40}$/.test(address)) return "unknown";
        present.add(address);
      }
    }
  } catch {
    return "unknown";
  }
  return present.has(address) ? "present" : "absent";
}

/**
 * 处理一条 member_revoked 广播：上下文与目标状态校验 → 去重/限速 → sync+members 核实 → 清理并持久化。
 * 返回 outcome；unconfirmed 由调用方决定是否 schedule 进 RevocationRetries。
 */
function assertRevocableTargetInput(input: { address: string; sender: string; conversationId: string; requestId: string }): boolean {
  return Boolean(input && typeof input === "object" && typeof input.address === "string"
    && typeof input.sender === "string" && typeof input.conversationId === "string" && typeof input.requestId === "string");
}

function ownPolicyForRevocation(policy: Policy): Policy {
  const allow = Object.create(null) as Record<string, string[]>;
  if (policy.allow && typeof policy.allow === "object") {
    for (const [k, v] of Object.entries(policy.allow)) allow[k] = v;
  }
  const actors = policy.rules?.actors
    ? Object.assign(Object.create(null), Object.fromEntries(Object.entries(policy.rules.actors)))
    : undefined;
  return {
    ...policy,
    allow,
    ...(policy.rules ? { rules: { ...policy.rules, actors: actors ?? Object.create(null) } } : {}),
  };
}

export async function applyMemberRevoked(
  input: { address: string; conversationId: string; sender: string; requestId: string },
  deps: ApplyRevokedDeps
): Promise<ApplyRevokedResult> {
  const none = { deniedRequestIds: [] };
  if (!assertRevocableTargetInput(input)) return { outcome: "ignored_context", ...none };
  deps = { ...deps, policy: ownPolicyForRevocation(deps.policy) };
  const target = input.address.toLowerCase();
  const now = deps.now().getTime();
  requireRevocationClock(now);

  // 只有本房 active group 的广播才可能触发核实；DM/其它群到此为止。
  if (!deps.activeGroupId() || input.conversationId !== deps.activeGroupId()) {
    return { outcome: "ignored_context", ...none };
  }
  if (deps.revoked.has(target, input.conversationId)) return { outcome: "already_revoked", ...none };
  const hasRevocableState = deps.policy.allow[target] !== undefined
    || deps.policy.rules?.actors?.[target] !== undefined
    || deps.allowedSenders.includes(target)
    || deps.queue?.hasRevocableWork(target, input.conversationId) === true;
  if (!hasRevocableState) return { outcome: "no_revocable_state", ...none };
  if (!deps.fromRetry && !deps.dedup.seenOnce(input.requestId)) return { outcome: "duplicate", ...none };
  if (!deps.dedup.verifyAllowed(target, now, deps.fromRetry === true)) {
    return { outcome: "rate_limited", ...none };
  }
  deps.dedup.markVerify(target, now);

  const verdict = await verifyAbsent(target, input.conversationId, deps);
  if (verdict === "present") return { outcome: "unconfirmed", subjectPresent: true, ...none };
  if (verdict !== "absent") {
    return { outcome: verdict === "ignored_context" ? "ignored_context" : "unconfirmed", ...none };
  }

  // 两个调用都在首个 await 前置内存状态：撤销名单和未执行审批立即生效，再并行落盘。
  const revokedPersist = deps.revoked.add({
    address: target,
    at: deps.now().toISOString(),
    sender: input.sender.toLowerCase(),
    conversation_id: input.conversationId,
  });
  const deniedPersist = deps.queue
    ? deps.queue.denyAllPendingForRequester(target, input.conversationId, deps.now())
    : Promise.resolve<string[]>([]);
  const [, deniedRequestIds] = await Promise.all([revokedPersist, deniedPersist]);
  return { outcome: "applied", deniedRequestIds };
}

export interface RevocationProbeInput {
  address: string;
  conversationId: string;
  sender: string;
  requestId: string;
}

export interface RevocationReconcilerDeps {
  retries: RevocationRetries;
  probe: (input: RevocationProbeInput) => Promise<ApplyRevokedResult>;
  onApplied?: (pending: PendingRevocation) => Promise<void>;
  onStalled?: (pending: PendingRevocation) => Promise<void>;
  onError: (error: unknown) => void;
}

/** 持久化撤销提示的后台 single-flight 对账；不参与 DM 或全局发送者门禁。 */
export class RevocationReconciler {
  private readonly deps: RevocationReconcilerDeps;
  private inFlight: Promise<void> | null = null;

  constructor(deps: RevocationReconcilerDeps) {
    this.deps = deps;
  }

  start(): void {
    void this.reconcile().catch(this.deps.onError);
  }

  reconcile(): Promise<void> {
    if (this.inFlight) return this.inFlight;
    this.inFlight = this.run().finally(() => {
      this.inFlight = null;
    });
    return this.inFlight;
  }

  private async run(): Promise<void> {
    await this.deps.retries.idle();
    const now = Date.now();
    for (const pending of this.deps.retries.due(now)) {
      let result: ApplyRevokedResult;
      try {
        result = await this.deps.probe(pending);
      } catch (error) {
        this.deps.onError(error);
        result = { outcome: "unconfirmed", deniedRequestIds: [] };
      }
      const settled = result.subjectPresent === true
        || result.outcome === "applied"
        || result.outcome === "already_revoked"
        || result.outcome === "ignored_context"
        || result.outcome === "no_revocable_state";
      if (settled) {
        await this.deps.retries.done(pending);
        if (result.outcome === "applied") await this.deps.onApplied?.(pending);
        continue;
      }
      if (result.outcome === "rate_limited") {
        await this.deps.retries.defer(pending, now);
        continue;
      }
      if (!(await this.deps.retries.fail(pending, now))) await this.deps.onStalled?.(pending);
    }
  }
}
