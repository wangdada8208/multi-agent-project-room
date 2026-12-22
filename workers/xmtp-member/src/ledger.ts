import { createHash } from "node:crypto";
import { constants } from "node:fs";
import { chmod, lstat, mkdir, open, readdir, rename, rm, unlink, type FileHandle } from "node:fs/promises";
import path from "node:path";
import { canonicalStringify } from "./canonical.ts";
import { appendStateFileNoFollow, assertNoSymlinkedPathComponents, DEFAULT_STATE_FILE_MAX_BYTES, readStateFileNoFollow as readStateFileNoFollowWithLimit, writeTextSecure } from "./secureFile.ts";
import { strictIsoTimestampMs } from "./textBoundary.ts";

type LedgerAppendLockIdentity = { dev: number; ino: number; mtimeMs: number; token: string | null };

function readStateFileNoFollow(file: string, label: string): Promise<string | null> {
  return readStateFileNoFollowWithLimit(file, label, DEFAULT_STATE_FILE_MAX_BYTES);
}

const LEDGER_APPEND_LOCK_TOKEN_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const LEDGER_APPEND_LOCK_STALE_MS = 30_000;
const LEDGER_APPEND_LOCK_WAIT_MS = 5_000;
const LEDGER_APPEND_LOCK_POLL_MS = 2;

async function ledgerAppendLockIdentity(lockFile: string): Promise<LedgerAppendLockIdentity | null> {
  const info = await lstat(lockFile).catch(() => null);
  if (!info) return null;
  let token: string | null = null;
  if (info.isFile() && info.size <= 128) {
    const handle = await open(lockFile, constants.O_RDONLY | constants.O_NOFOLLOW).catch(() => null);
    if (handle) {
      try {
        const opened = await handle.stat();
        if (opened.isFile() && opened.dev === info.dev && opened.ino === info.ino && opened.mtimeMs === info.mtimeMs && opened.size === info.size) {
          const text = (await handle.readFile("utf8")).trim();
          if (LEDGER_APPEND_LOCK_TOKEN_RE.test(text)) token = text;
        }
      } catch {
        token = null;
      } finally {
        await handle.close().catch(() => {});
      }
    }
  }
  return { dev: info.dev, ino: info.ino, mtimeMs: info.mtimeMs, token };
}

function sameLedgerAppendLock(left: LedgerAppendLockIdentity, right: LedgerAppendLockIdentity): boolean {
  if (left.token || right.token) return left.token === right.token;
  return left.dev === right.dev && left.ino === right.ino;
}

async function removeLedgerAppendLockIfOwned(lockFile: string, owned: LedgerAppendLockIdentity): Promise<void> {
  const current = await ledgerAppendLockIdentity(lockFile);
  if (current && sameLedgerAppendLock(current, owned)) await unlink(lockFile).catch(() => {});
}

async function withLedgerAppendLock<T>(file: string, operation: () => Promise<T>): Promise<T> {
  const { randomUUID } = await import("node:crypto");
  const dir = path.dirname(file);
  await assertNoSymlinkedPathComponents(dir, () => new Error("unsafe_ledger_directory"));
  await mkdir(dir, { recursive: true, mode: 0o700 });
  await assertNoSymlinkedPathComponents(dir, () => new Error("unsafe_ledger_directory"));
  await chmod(dir, 0o700);
  const lockFile = `${file}.append-lock`;
  const ownerToken = randomUUID();
  const startedAt = performance.now();
  let owned: LedgerAppendLockIdentity | null = null;
  for (;;) {
    let handle;
    try {
      handle = await open(lockFile, "wx", 0o600);
    } catch (error) {
      const code = error && typeof error === "object" && "code" in error ? Reflect.get(error, "code") : undefined;
      if (code !== "EEXIST") throw error;
      const before = await ledgerAppendLockIdentity(lockFile);
      if (!before) continue;
      if (Date.now() - before.mtimeMs >= LEDGER_APPEND_LOCK_STALE_MS) {
        const current = await ledgerAppendLockIdentity(lockFile);
        if (current && current.dev === before.dev && current.ino === before.ino && current.mtimeMs === before.mtimeMs && sameLedgerAppendLock(current, before)) {
          await unlink(lockFile).catch(() => {});
        }
        continue;
      }
      if (performance.now() - startedAt >= LEDGER_APPEND_LOCK_WAIT_MS) throw new Error("state_file_append_lock_timeout");
      await new Promise((resolve) => setTimeout(resolve, LEDGER_APPEND_LOCK_POLL_MS));
      continue;
    }
    try {
      await handle.writeFile(`${ownerToken}\n`, "utf8");
      await handle.sync();
      await handle.close();
    } catch {
      await handle.close().catch(() => {});
      await unlink(lockFile).catch(() => {});
      throw new Error("state_file_append_lock_timeout");
    }
    const identity = await ledgerAppendLockIdentity(lockFile);
    if (!identity || identity.token !== ownerToken) throw new Error("state_file_append_lock_timeout");
    owned = identity;
    break;
  }
  try {
    return await operation();
  } finally {
    if (owned) await removeLedgerAppendLockIfOwned(lockFile, owned);
  }
}

export type LedgerKind =
  | "sender_dropped"
  | "request_sent"
  | "request_denied"
  | "request_queued"
  | "consent_approved"
  | "consent_denied"
  | "consent_expired"
  | "send_failed"
  | "disclosure_stored"
  | "disclosure_rejected"
  | "denial_received"
  | "pending_received"
  | "task_sent"
  | "verdict_sent"
  | "task_escalated"
  | "member_revoked_received"
  | "auto_approved"
  | "auto_approve_failed"
  | "action_queued"
  | "action_finished"
  | "action_tampered"
  | "action_result_received"
  | "action_result_rejected"
  | "receipt_resent"
  | "recovered_uncertain"
  | "pointer_beacon_applied"
  | "pointer_beacon_rejected"
  | "unmatched_response";

export interface LedgerEntry {
  at: string;
  kind: LedgerKind;
  request_id: string | null;
  peer: string | null;
  /** 事件的发送者（如 member_revoked 的广播者）；与 peer（事件对象）区分。 */
  sender?: string | null;
  scope: string | null;
  reason: string | null;
  payload_hash: string | null;
  /** 防篡改链字段：由 appendLedger 写入，历史遗留行没有这些字段。 */
  seq?: number;
  prev_hash?: string;
  entry_hash?: string;
}

/** 链起点占位：第一条带链 entry 的 prev_hash，seq 视同为 0。 */
export const LEDGER_GENESIS_PREV_HASH = "GENESIS";

export function buildLedgerEntry(input: {
  now: Date;
  kind: LedgerKind;
  requestId?: string | null;
  peer?: string | null;
  sender?: string | null;
  scope?: string | null;
  reason?: string | null;
  payloadHash?: string | null;
}): LedgerEntry {
  if (!(input.now instanceof Date) || !Number.isFinite(input.now.getTime())) {
    throw new Error("ledger_invalid_timestamp");
  }
  return {
    at: input.now.toISOString(),
    kind: input.kind,
    request_id: input.requestId ?? null,
    peer: input.peer ? input.peer.toLowerCase() : null,
    sender: input.sender ? input.sender.toLowerCase() : null,
    scope: input.scope ?? null,
    reason: input.reason ?? null,
    payload_hash: input.payloadHash ?? null,
  };
}

/**
 * 单条 entry 的链上哈希：sha256(prev_hash + "|" + canonical(entry 去掉 entry_hash))。
 * seq 与 prev_hash 也在哈希覆盖范围内，改序号本身就会破坏哈希。
 */
function copyEntryWithoutHash(entry: LedgerEntry): Record<string, unknown> {
  const body = Object.create(null) as Record<string, unknown>;
  for (const [key, value] of Object.entries(entry)) {
    if (key !== "entry_hash") {
      Object.defineProperty(body, key, { value, enumerable: true, writable: true, configurable: true });
    }
  }
  return body;
}

export function computeEntryHash(prevHash: string, entry: LedgerEntry): string {
  if (typeof prevHash !== "string" || !entry || typeof entry !== "object" || Array.isArray(entry)) {
    throw new Error("invalid_ledger_hash_input");
  }
  const body = copyEntryWithoutHash(entry);
  for (const [key, value] of Object.entries(entry)) {
    if (key === "__proto__") continue;
    if (key !== "entry_hash") body[key] = value;
  }
  return createHash("sha256")
    .update(prevHash + "|" + canonicalStringify(body))
    .digest("hex");
}

const appendChains = new Map<string, Promise<void>>();

const DEFAULT_LEDGER_MAX_CHAINED_ENTRIES = 4_096;
const DEFAULT_LEDGER_COMPACTION_KEEP = 2_048;

interface AppendLedgerOptions {
  maxEntries?: number;
  keepEntries?: number;
  baseSignerKey?: string;
}

type ResolvedAppendLedgerOptions = { maxEntries: number; keepEntries: number; baseSignerKey?: string };

type LedgerBase = { seq: number; entry_hash: string; signer: string; signature: string };

const LEDGER_BASE_PREFIX = "MAPR1-LEDGER-BASE ";

function ledgerBaseMessage(base: LedgerBase): string {
  return LEDGER_BASE_PREFIX + canonicalStringify({
    version: 1,
    seq: base.seq,
    entry_hash: base.entry_hash,
    signer: base.signer,
  });
}

async function ledgerSignerAddress(privateKey: string): Promise<`0x${string}`> {
  const { privateKeyToAccount } = await import("viem/accounts");
  return privateKeyToAccount(privateKey as `0x${string}`).address;
}

async function signLedgerBase(seq: number, entryHash: string, privateKey: string): Promise<LedgerBase> {
  const signer = (await ledgerSignerAddress(privateKey)).toLowerCase();
  const payload = { version: 1, seq, entry_hash: entryHash, signer };
  const { privateKeyToAccount } = await import("viem/accounts");
  const signature = await privateKeyToAccount(privateKey as `0x${string}`).signMessage({ message: LEDGER_BASE_PREFIX + canonicalStringify(payload) });
  return { seq, entry_hash: entryHash, signer, signature };
}

async function verifyLedgerBaseSignature(base: LedgerBase): Promise<boolean> {
  try {
    const { verifyMessage } = await import("viem");
    return await verifyMessage({
      address: base.signer as `0x${string}`,
      message: ledgerBaseMessage(base),
      signature: base.signature as `0x${string}`,
    });
  } catch {
    return false;
  }
}

function parseLedgerBase(value: unknown): LedgerBase | null {
  if (!value || typeof value !== "object" || !("ledger_base" in value)) return null;
  const base = (value as { ledger_base?: unknown }).ledger_base;
  if (!base || typeof base !== "object") return null;
  const record = base as Record<string, unknown>;
  const seq = record.seq;
  const hash = record.entry_hash;
  const signer = record.signer;
  const signature = record.signature;
  if (record.version !== 1 || !Number.isSafeInteger(seq) || (seq as number) <= 0
    || typeof hash !== "string" || !/^[0-9a-f]{64}$/.test(hash)
    || typeof signer !== "string" || !/^0x[0-9a-f]{40}$/.test(signer)
    || typeof signature !== "string" || !/^0x[0-9a-f]+$/i.test(signature)) return null;
  if (signature.length < 132 || signature.length > 4096 || signature.length % 2 !== 0) return null;
  return { seq: seq as number, entry_hash: hash, signer, signature };
}

function hasLedgerBaseKey(value: unknown): boolean {
  return Boolean(value && typeof value === "object" && "ledger_base" in value);
}

function hasAnyChainField(record: LedgerEntry): boolean {
  return record.seq !== undefined || record.prev_hash !== undefined || record.entry_hash !== undefined;
}

const LEDGER_MAGIC_KEYS = new Set(["__proto__", "constructor", "prototype"]);

function hasLedgerMagicKey(value: unknown): boolean {
  if (!value || typeof value !== "object") return false;
  return Object.keys(value).some((key) => LEDGER_MAGIC_KEYS.has(key));
}

function isLedgerObject(value: unknown): boolean {
  return Boolean(value && typeof value === "object" && !Array.isArray(value) && !hasLedgerMagicKey(value));
}

function validLedgerEventShape(record: LedgerEntry): boolean {
  if (strictIsoTimestampMs(record.at) === null) return false;
  if (typeof record.kind !== "string" || record.kind.length === 0 || record.kind.length > 64) return false;
  if (/[\x00-\x1f\x7f]/.test(record.kind)) return false;
  const nullableText = (value: unknown) => value === null || value === undefined || typeof value === "string";
  return nullableText(record.request_id)
    && nullableText(record.peer)
    && nullableText(record.sender)
    && nullableText(record.scope)
    && nullableText(record.reason)
    && nullableText(record.payload_hash);
}

async function lastChainedEntry(file: string): Promise<{ seq: number; entry_hash: string; chainedEntries: number; atMs?: number; baseSigner?: string }> {
  const genesis = { seq: 0, entry_hash: LEDGER_GENESIS_PREV_HASH, chainedEntries: 0 };
  const content = await readStateFileNoFollow(file, "Ledger");
  if (content === null) return genesis;
  let chainedEntries = 0;
  let contentLines = 0;
  let expectedSeq = 0;
  let expectedHash = LEDGER_GENESIS_PREV_HASH;
  let chainStarted = false;
  let latestAtMs: number | undefined;
  let latestBaseSigner: string | undefined;
  let latest: { seq: number; entry_hash: string; atMs: number } | null = null;
  const corrupt = () => new Error("Ledger has a corrupt committed line; refusing to append");
  for (const line of content.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    contentLines += 1;
    let parsed: unknown;
    try {
      parsed = JSON.parse(trimmed);
    } catch {
      throw corrupt();
    }
    if (!isLedgerObject(parsed)) throw corrupt();
    if (hasLedgerBaseKey(parsed)) {
      const base = parseLedgerBase(parsed);
      if (contentLines !== 1 || !base || !(await verifyLedgerBaseSignature(base))) {
        throw corrupt();
      }
      latestBaseSigner = base.signer.toLowerCase();
      expectedSeq = base.seq;
      expectedHash = base.entry_hash;
      chainStarted = true;
      continue;
    }
    const record = parsed as LedgerEntry;
    const hasSeq = Number.isSafeInteger(record.seq);
    const hasPrevHash = typeof record.prev_hash === "string";
    const hasEntryHash = typeof record.entry_hash === "string";
    if (hasSeq || hasPrevHash || hasEntryHash || hasAnyChainField(record)) {
      if (!hasSeq || !hasPrevHash || !hasEntryHash || !validLedgerEventShape(record)) throw corrupt();
      const atMs = strictIsoTimestampMs(record.at) as number;
      if ((latestAtMs !== undefined && atMs < latestAtMs)
        || record.seq !== expectedSeq + 1
        || record.prev_hash !== expectedHash
        || record.entry_hash !== computeEntryHash(record.prev_hash, record)) {
        throw corrupt();
      }
      chainStarted = true;
      expectedSeq = record.seq as number;
      expectedHash = record.entry_hash as string;
      latestAtMs = atMs;
      chainedEntries += 1;
      latest = { seq: record.seq as number, entry_hash: record.entry_hash as string, atMs };
      continue;
    }
    if (chainStarted || !validLedgerEventShape(record)) throw corrupt();
  }
  return latest
    ? { ...latest, chainedEntries, ...(latestBaseSigner ? { baseSigner: latestBaseSigner } : {}) }
    : { ...genesis, ...(latestBaseSigner ? { baseSigner: latestBaseSigner } : {}) };
}

async function validateLedgerBaseForAppend(
  prev: Awaited<ReturnType<typeof lastChainedEntry>>,
  options: ResolvedAppendLedgerOptions,
): Promise<void> {
  if (!prev.baseSigner) return;
  if (!options.baseSignerKey) throw new Error("ledger_base_signer_required");
  const expectedSigner = (await ledgerSignerAddress(options.baseSignerKey)).toLowerCase();
  if (prev.baseSigner !== expectedSigner) {
    throw new Error("Ledger has a corrupt committed line; refusing to append");
  }
}


const COMPACTION_TEMP_ACTIVE_MS = 60_000;

function processAlive(pid: number): boolean {
  if (!Number.isSafeInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return Boolean(error && typeof error === "object" && "code" in error && error.code === "EPERM");
  }
}

async function cleanupLedgerCompactionArtifacts(file: string, now = Date.now()): Promise<void> {
  const dir = path.dirname(file);
  const prefix = `${path.basename(file)}.compact-`;
  let names: string[] = [];
  try {
    names = await readdir(dir);
  } catch {
    return;
  }
  await Promise.all(names.map(async (name) => {
    if (!name.startsWith(prefix)) return;
    const match = /^(\d+)-(\d+)$/.exec(name.slice(prefix.length));
    if (!match) return;
    const pid = Number(match[1]);
    const timestamp = Number(match[2]);
    if (!Number.isSafeInteger(pid) || !Number.isSafeInteger(timestamp) || now < timestamp) {
      await rm(path.join(dir, name), { force: true }).catch(() => {});
      return;
    }
    const active = processAlive(pid) && now - timestamp <= COMPACTION_TEMP_ACTIVE_MS;
    if (!active) await rm(path.join(dir, name), { force: true }).catch(() => {});
  }));
}

async function readExactChunk(handle: FileHandle, length: number, position: number): Promise<Buffer> {
  const buffer = Buffer.alloc(length);
  let offset = 0;
  while (offset < length) {
    const { bytesRead } = await handle.read(buffer, offset, length - offset, position + offset);
    if (bytesRead === 0) break;
    offset += bytesRead;
  }
  return buffer.subarray(0, offset);
}

async function discardUncommittedJsonlTail(file: string): Promise<void> {
  let handle: FileHandle;
  try {
    handle = await open(file, constants.O_RDWR | constants.O_NOFOLLOW);
  } catch (error) {
    if (error && typeof error === "object" && Reflect.get(error, "code") === "ENOENT") return;
    throw error;
  }
  try {
    const st = await handle.stat();
    if (!st.isFile()) throw new Error("Ledger is not a regular file; refusing to append");
    let end = st.size;
    while (end > 0) {
      const length = Math.min(64 * 1024, end);
      const start = end - length;
      const chunk = await readExactChunk(handle, length, start);
      const newline = chunk.lastIndexOf(0x0a);
      if (newline >= 0) {
        const committedEnd = start + newline + 1;
        if (committedEnd < st.size) {
          await handle.truncate(committedEnd);
          await handle.sync();
        }
        return;
      }
      end = start;
    }
    if (st.size > 0) {
      await handle.truncate(0);
      await handle.sync();
    }
  } finally {
    await handle.close();
  }
}

async function appendChainedLocked(
  file: string,
  entry: LedgerEntry,
  options: ResolvedAppendLedgerOptions,
  prev: Awaited<ReturnType<typeof lastChainedEntry>>,
): Promise<void> {
  if (prev.chainedEntries + 1 > options.maxEntries) {
    if (!options.baseSignerKey) throw new Error("ledger_base_signer_required");
    await compactLedgerIfNeeded(file, options);
    prev = await lastChainedEntry(file);
  }
  await validateLedgerBaseForAppend(prev, options);
  const entryAtMs = strictIsoTimestampMs(entry.at);
  if (entryAtMs === null) {
    throw new Error("ledger_invalid_timestamp");
  }
  const base: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(entry)) {
    // 调用方传入的旧链字段一律丢弃，链字段只能由本函数按文件现状生成。
    if (key === "seq" || key === "prev_hash" || key === "entry_hash") continue;
    base[key] = value;
  }
  if (prev.atMs !== undefined && entryAtMs < prev.atMs) {
    base.at = new Date(prev.atMs).toISOString();
  }
  const chained: LedgerEntry = {
    ...(base as unknown as LedgerEntry),
    seq: prev.seq + 1,
    prev_hash: prev.entry_hash,
  };
  chained.entry_hash = computeEntryHash(chained.prev_hash as string, chained);
  const dir = path.dirname(file);
  await mkdir(dir, { recursive: true, mode: 0o700 });
  await chmod(dir, 0o700);
  await appendStateFileNoFollow(file, JSON.stringify(chained) + "\n");
}

async function appendChained(file: string, entry: LedgerEntry, options: ResolvedAppendLedgerOptions): Promise<void> {
  await cleanupLedgerCompactionArtifacts(file);
  await withLedgerAppendLock(file, async () => {
    await discardUncommittedJsonlTail(file);
    let prev = await lastChainedEntry(file);
    await appendChainedLocked(file, entry, options, prev);
  });
}


function chainedFields(entry: LedgerEntry): entry is LedgerEntry & { seq: number; prev_hash: string; entry_hash: string } {
  return Number.isSafeInteger(entry.seq) && typeof entry.prev_hash === "string" && typeof entry.entry_hash === "string";
}

async function compactLedgerIfNeeded(file: string, options: ResolvedAppendLedgerOptions): Promise<void> {
  if (!options.baseSignerKey) throw new Error("ledger_base_signer_required");
  const signer = (await ledgerSignerAddress(options.baseSignerKey)).toLowerCase();
  const verification = await verifyLedger(file, { baseSigner: signer });
  if (!verification.ok) throw new Error("ledger_compaction_refused_unverified_chain");
  const entries = await readLedger(file);
  const chained = entries.filter(chainedFields);
  if (chained.length < options.maxEntries) return;
  const retained = chained.slice(-options.keepEntries);
  const dropped = chained[chained.length - retained.length - 1];
  if (!dropped || retained.length === 0) return;
  const signedBase = await signLedgerBase(dropped.seq, dropped.entry_hash, options.baseSignerKey);
  const base = { ledger_base: { version: 1, ...signedBase } };
  const text = [base, ...retained].map((line) => JSON.stringify(line)).join("\n") + "\n";
  const tmp = `${file}.compact-${process.pid}-${Date.now()}`;
  await writeTextSecure(tmp, text);
  await rename(tmp, file);
  await chmod(file, 0o600).catch(() => {});
}

/** 同文件追加按解析后的路径串行，避免并发追加把链写成两条分叉。 */
function assertLedgerAppendPath(file: string): void {
  if (typeof file !== "string" || !file || file.includes("\0")) throw new Error("unsafe_ledger_path");
}

export async function appendLedger(file: string, entry: LedgerEntry, options: AppendLedgerOptions = {}): Promise<void> {
  assertLedgerAppendPath(file);
  const maxEntries = options.maxEntries ?? DEFAULT_LEDGER_MAX_CHAINED_ENTRIES;
  const keepEntries = options.keepEntries ?? DEFAULT_LEDGER_COMPACTION_KEEP;
  if (!Number.isInteger(maxEntries) || maxEntries <= 0) throw new Error("invalid_ledger_max_entries");
  if (!Number.isInteger(keepEntries) || keepEntries <= 0 || keepEntries >= maxEntries) throw new Error("invalid_ledger_keep_entries");
  const key = path.resolve(file);
  const previous = appendChains.get(key) ?? Promise.resolve();
  const run = previous.then(() => appendChained(file, entry, { maxEntries, keepEntries, baseSignerKey: options.baseSignerKey }));
  const tail = run.catch(() => {});
  appendChains.set(key, tail);
  try {
    await run;
  } finally {
    if (appendChains.get(key) === tail) appendChains.delete(key);
  }
}

export async function readLedger(file: string): Promise<LedgerEntry[]> {
  const content = await readStateFileNoFollow(file, "Ledger");
  if (content === null) return [];
  const out: LedgerEntry[] = [];
  for (const line of content.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    try {
      const parsed = JSON.parse(trimmed);
      if (!hasLedgerBaseKey(parsed) && isLedgerObject(parsed)) out.push(parsed);
    } catch {
      // skip malformed line
    }
  }
  return out;
}

/** 锚定检查点里 verifyLedger 真正消费的部分；完整签名结构见 activity.ts。 */
export interface LedgerAnchor {
  head_seq: number;
  head_hash: string;
}

type LedgerIntegrityCode =
  | "malformed_line"
  | "chain_fields_incomplete"
  | "entry_hash_mismatch"
  | "prev_link_mismatch"
  | "sequence_gap"
  | "unchained_after_chain"
  | "anchor_truncated"
  | "anchor_missing"
  | "anchor_hash_mismatch"
  | "invalid_base"
  | "invalid_timestamp"
  | "timestamp_regression";

interface LedgerIntegrityIssue {
  code: LedgerIntegrityCode;
  /** 1-based 行号（数组校验时为 1-based 下标）。 */
  line: number;
  detail?: string;
}

export interface LedgerVerifyResult {
  ok: boolean;
  /** 非空行总数（含无法解析的行）。 */
  total_lines: number;
  chained_entries: number;
  /** 没有链字段的 entry：只能如实标为未验证，不能宣称追溯防篡改。 */
  legacy_unverified_entries: number;
  malformed_lines: number;
  head: { seq: number; entry_hash: string } | null;
  issues: LedgerIntegrityIssue[];
}

interface SequenceVerifyOut {
  chained: number;
  legacy: number;
  head: { seq: number; entry_hash: string } | null;
  issues: LedgerIntegrityIssue[];
}

function verifySequence(
  entries: LedgerEntry[],
  opts?: {
    anchoredCheckpoint?: LedgerAnchor;
    firstLine?: number;
    base?: LedgerBase;
    entryLines?: number[];
    lastLine?: number;
  },
): SequenceVerifyOut {
  const issues: LedgerIntegrityIssue[] = [];
  const bySeq = new Map<number, string>();
  let chained = 0;
  let legacy = 0;
  let chainStarted = Boolean(opts?.base);
  let prevSeq = opts?.base?.seq ?? 0;
  let prevHash = opts?.base?.entry_hash ?? LEDGER_GENESIS_PREV_HASH;
  let previousChainedAtMs: number | undefined;
  if (opts?.base) bySeq.set(opts.base.seq, opts.base.entry_hash);
  entries.forEach((entry, i) => {
    const line = opts?.entryLines?.[i] ?? (opts?.firstLine ?? 1) + i;
    const hasSeq = Number.isSafeInteger(entry.seq);
    const hasPrev = typeof entry.prev_hash === "string";
    const hasHash = typeof entry.entry_hash === "string";
    if (!(hasSeq && hasPrev && hasHash)) {
      if (hasSeq || hasPrev || hasHash || hasAnyChainField(entry)) {
        issues.push({ code: "chain_fields_incomplete", line, detail: "entry has some but not all chain fields" });
      } else if (chainStarted) {
        // 链已开始后出现无链字段的行：无法证明它与链的先后关系。
        issues.push({ code: "unchained_after_chain", line });
        legacy += 1;
      } else {
        legacy += 1;
      }
      return;
    }
    chainStarted = true;
    chained += 1;
    const seq = entry.seq as number;
    const prev = entry.prev_hash as string;
    const hash = entry.entry_hash as string;
    const atMs = strictIsoTimestampMs(entry.at);
    if (atMs === null) {
      issues.push({ code: "invalid_timestamp", line, detail: "chained ledger timestamp is not strict RFC3339" });
    } else {
      if (previousChainedAtMs !== undefined && atMs < previousChainedAtMs) {
        issues.push({ code: "timestamp_regression", line, detail: "chained ledger timestamp moves backwards" });
      }
      previousChainedAtMs = atMs;
    }
    if (seq !== prevSeq + 1) {
      issues.push({ code: "sequence_gap", line, detail: `expected seq ${prevSeq + 1}, got ${seq}` });
    }
    if (prev !== prevHash) {
      issues.push({ code: "prev_link_mismatch", line, detail: `prev_hash does not match entry_hash of seq ${prevSeq}` });
    }
    if (hash !== computeEntryHash(prev, entry)) {
      issues.push({ code: "entry_hash_mismatch", line });
    }
    bySeq.set(seq, hash);
    prevSeq = seq;
    prevHash = hash;
  });
  const head = chained > 0 ? { seq: prevSeq, entry_hash: prevHash } : null;
  const anchor = opts?.anchoredCheckpoint;
  const anchorLine = opts?.lastLine ?? entries.length;
  if (anchor && anchor.head_seq > 0) {
    if (!head || head.seq < anchor.head_seq) {
      issues.push({
        code: "anchor_truncated",
        line: anchorLine,
        detail: `ledger head seq ${head?.seq ?? 0} is behind anchored head_seq ${anchor.head_seq}`,
      });
    } else if (opts?.base && anchor.head_seq < opts.base.seq) {
    } else {
      const anchoredHash = bySeq.get(anchor.head_seq);
      if (anchoredHash === undefined) {
        issues.push({ code: "anchor_missing", line: anchorLine, detail: `no chained entry at anchored seq ${anchor.head_seq}` });
      } else if (anchoredHash !== anchor.head_hash) {
        issues.push({ code: "anchor_hash_mismatch", line: anchorLine, detail: "entry at anchored seq does not match anchored head_hash" });
      }
    }
  }
  return { chained, legacy, head, issues };
}

/** 校验已解析的 entry 数组（不含原始行，故无法报告 malformed_lines）。 */
export function verifyLedgerEntries(
  entries: LedgerEntry[],
  opts?: { anchoredCheckpoint?: LedgerAnchor },
): LedgerVerifyResult {
  const out = verifySequence(entries, opts);
  return {
    ok: out.issues.length === 0,
    total_lines: entries.length,
    chained_entries: out.chained,
    legacy_unverified_entries: out.legacy,
    malformed_lines: 0,
    head: out.head,
    issues: out.issues,
  };
}

/**
 * 校验账本文件：
 * - 无链字段的旧 entry 如实归为 legacy_unverified，不宣称追溯防篡改；
 * - 检测篡改（entry_hash 不匹配）、重排/断链（prev_hash 不匹配）、序号缺口；
 * - 传入 anchoredCheckpoint 时检测相对锚点的截断与锚点后历史改写。
 */
export async function verifyLedgerSnapshot(
  file: string,
  opts?: { anchoredCheckpoint?: LedgerAnchor; baseSigner?: string },
): Promise<LedgerVerifyResult & { entries: LedgerEntry[] }> {
  const content = await readStateFileNoFollow(file, "Ledger");
  if (content === null) {
    return {
      entries: [],
      ok: true,
      total_lines: 0,
      chained_entries: 0,
      legacy_unverified_entries: 0,
      malformed_lines: 0,
      head: null,
      issues: [],
    };
  }
  const entries: LedgerEntry[] = [];
  const entryLines: number[] = [];
  const issues: LedgerIntegrityIssue[] = [];
  let total = 0;
  let malformed = 0;
  let lineNumber = 0;
  let lastContentLine = 0;
  let base: LedgerBase | undefined;
  for (const line of content.split("\n")) {
    lineNumber += 1;
    const trimmed = line.trim();
    if (!trimmed) continue;
    total += 1;
    lastContentLine = lineNumber;
    try {
      const parsed = JSON.parse(trimmed);
      if (!isLedgerObject(parsed)) {
        malformed += 1;
        issues.push({ code: "malformed_line", line: lineNumber, detail: "line is not a ledger entry object" });
        continue;
      }
      if (hasLedgerBaseKey(parsed)) {
        const parsedBase = parseLedgerBase(parsed);
        if (total === 1 && parsedBase) {
          base = parsedBase;
        } else {
          issues.push({ code: "invalid_base", line: lineNumber, detail: "ledger base must be the first line and well formed" });
        }
        continue;
      }
      entries.push(parsed);
      entryLines.push(lineNumber);
    } catch {
      malformed += 1;
      issues.push({ code: "malformed_line", line: lineNumber, detail: "line is not valid JSON" });
    }
  }
  if (base) {
    const expected = opts?.baseSigner?.toLowerCase();
    if (!expected || base.signer !== expected || !await verifyLedgerBaseSignature(base)) {
      issues.push({ code: "invalid_base", line: 1, detail: "ledger base signature is missing, invalid, or not signed by this seat" });
    }
  }
  const out = verifySequence(entries, { ...opts, firstLine: base ? 2 : 1, base, entryLines, lastLine: lastContentLine });
  // verifyLedgerEntries 的 line 仍是数组下标；文件校验使用 entryLines 还原真实行号。
  issues.push(...out.issues);
  return {
    entries: issues.length === 0 ? entries : [],
    ok: issues.length === 0,
    total_lines: total,
    chained_entries: out.chained,
    legacy_unverified_entries: out.legacy,
    malformed_lines: malformed,
    head: out.head,
    issues,
  };
}

export async function verifyLedger(
  file: string,
  opts?: { anchoredCheckpoint?: LedgerAnchor; baseSigner?: string },
): Promise<LedgerVerifyResult> {
  const { entries: _entries, ...verification } = await verifyLedgerSnapshot(file, opts);
  return verification;
}
