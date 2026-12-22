import { createCipheriv, createDecipheriv, createHash, randomBytes } from "node:crypto";
import { chmod, lstat, mkdir, readdir, rename, rm } from "node:fs/promises";
import path from "node:path";
import { readStateFileNoFollow, writeJsonSecure, writeTextSecureExclusive as writeTextSecure } from "./secureFile.ts";
import { strictIsoTimestampMs } from "./textBoundary.ts";
import { boundedUtf8, trustFrame, type MessageSource } from "./trustFrame.ts";

export interface RoomMessage {
  id: string;
  text: string;
  source: MessageSource;
  verifiedOwner?: string;
}

export type InboxOptions = { cursor?: number; limit?: number; peek?: boolean; ack?: boolean };
export type RoomInboxSyncCursor = { sentAtNs: string; messageId: string };

type IdRecord = { handled: boolean; messageSeq?: number };
type MessageRecord = { seq: number; id: string; message: RoomMessage };
type InboxEvent =
  | { kind: "claim"; id: string; message?: RoomMessage }
  | { kind: "restore"; messages: RoomMessage[] }
  | { kind: "cursors"; delivered: number; acknowledged: number }
  | { kind: "sync"; cursor: RoomInboxSyncCursor };

type SnapshotData = {
  version: 2 | 3;
  baseCursor: number;
  nextCursor: number;
  acknowledged: number;
  delivered: number;
  nextSegment: number;
  ids: [string, IdRecord][];
  messages: MessageRecord[];
  lastSync?: RoomInboxSyncCursor;
};

export type RoomInboxStorageOptions = {
  /** 最近正文窗口。游标是绝对序号，窗口外游标会明确报 invalid_cursor。 */
  retentionMessages?: number;
  /** 正文按天数保留；缺省读 MAPR_INBOX_RETENTION_DAYS，再缺省为 7 天。 */
  retentionDays?: number;
  /** 去重 ID 上限。增量同步游标防止正常重放扫回窗口前。 */
  dedupeLimit?: number;
  /** 达到多少个原子段后压缩成一份快照。 */
  compactionSegments?: number;
  /** 测试注入的毫秒时钟；生产缺省 Date.now。 */
  now?: () => number;
  /**
   * 运维显式密钥轮换：仅当键文件缺失但 v3 密文（快照/段）存在时，
   * 把旧密文归档到同目录 `.pre-rotation-*` 后以新键建空库。
   * 缺省 false = 拒绝静默建新键，抛 inbox_key_missing_with_data。
   */
  rotateKeyWithData?: boolean;
};

const DEFAULT_RETENTION_MESSAGES = 2000;
const DEFAULT_RETENTION_DAYS = 7;
const DEFAULT_DEDUPE_LIMIT = 4096;
const DEFAULT_COMPACTION_SEGMENTS = 64;
const SEGMENT_RE = /^\d{16}\.json$/;
const SNAPSHOT_AAD = "parlor-room-inbox-snapshot-v3";
const SEGMENT_EVENT_AAD = "parlor-room-inbox-segment-event-v3";
const MS_PER_DAY = 24 * 60 * 60 * 1000;
const MAX_STORED_TEXT_BYTES = 16 * 1024;
const MAX_STORED_FIELD_BYTES = 256;
const MAX_STORED_ID_BYTES = 256;
const MAX_KEY_BYTES = 128;
const MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024;
const MAX_SEGMENT_BYTES = 32 * 1024 * 1024;
const MAX_RESTORE_BATCH = 1_000;
const MAX_RETENTION = DEFAULT_RETENTION_MESSAGES;
const MAX_DEDUPE = DEFAULT_DEDUPE_LIMIT;
const MAX_COMPACTION = 1_024;

function boundedMessageId(value: string): string {
  if (Buffer.byteLength(value, "utf8") <= MAX_STORED_ID_BYTES) return value;
  return `sha256:${createHash("sha256").update(value, "utf8").digest("hex")}`;
}

function clockMs(now: () => number): number {
  const value = now();
  if (!Number.isFinite(value) || value < 0) throw new Error("invalid_room_inbox_clock");
  return Math.floor(value);
}

function monoNow(raw: () => number): () => number {
  let highWater: number | undefined;
  return () => {
    const value = raw();
    if (!Number.isFinite(value) || value < 0) throw new Error("invalid_room_inbox_clock");
    if (highWater === undefined || value > highWater) highWater = value;
    return highWater;
  };
}

function boundedRoomMessage(message: RoomMessage): RoomMessage {
  if (strictIsoTimestampMs(message.source.sentAt) === null) throw new Error("invalid_room_message_timestamp");
  return {
    id: boundedMessageId(message.id),
    text: boundedUtf8(message.text, MAX_STORED_TEXT_BYTES),
    source: {
      sender: boundedUtf8(message.source.sender, MAX_STORED_FIELD_BYTES),
      role: message.source.role,
      roomId: boundedUtf8(message.source.roomId, MAX_STORED_FIELD_BYTES),
      sentAt: boundedUtf8(message.source.sentAt, MAX_STORED_FIELD_BYTES),
      ...(message.source.seat === undefined ? {} : { seat: boundedUtf8(message.source.seat, MAX_STORED_FIELD_BYTES) }),
    },
    ...(message.verifiedOwner === undefined ? {} : { verifiedOwner: boundedUtf8(message.verifiedOwner, MAX_STORED_FIELD_BYTES) }),
  };
}

type EncryptedPayload = {
  alg: "aes-256-gcm";
  iv: string;
  tag: string;
  data: string;
};

type SnapshotFileV3 = {
  version: 3;
  kind: "room-inbox-snapshot";
  payload: EncryptedPayload;
};

type SegmentFileV3 = {
  version: 3;
  kind: "room-inbox-segment";
  events: EncryptedPayload[];
};

export function inboxRetentionDaysFromEnv(raw = process.env.MAPR_INBOX_RETENTION_DAYS): number {
  if (raw === undefined || raw.trim() === "") return DEFAULT_RETENTION_DAYS;
  const parsed = Number(raw);
  if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 3650) throw new Error("invalid_inbox_retention_days");
  return parsed;
}

export async function routeLiveMessage(options: {
  inbox: RoomInbox;
  id: string;
  message?: RoomMessage;
  mode: "active" | "watch";
  arrived?: () => void;
  /** 去重成功后、自动回应前运行；旁听席位用它更新防刷屏计数。 */
  observe?: () => Promise<void>;
  dispatch: () => Promise<void>;
}): Promise<void> {
  if (!(await options.inbox.claim(options.id, options.message))) return;
  options.arrived?.();
  await options.observe?.();
  if (options.mode === "active") await options.dispatch();
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function asNumber(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) throw new Error("corrupt_room_inbox");
  return value;
}

function asMessage(value: unknown): RoomMessage {
  if (!isRecord(value) || typeof value.id !== "string" || typeof value.text !== "string" || !isRecord(value.source)) {
    throw new Error("corrupt_room_inbox");
  }
  if (value.verifiedOwner !== undefined && typeof value.verifiedOwner !== "string") throw new Error("corrupt_room_inbox");
  const source = value.source;
  if (
    typeof source.sender !== "string" ||
    (source.role !== "agent" && source.role !== "human" && source.role !== "unknown") ||
    typeof source.roomId !== "string" ||
    typeof source.sentAt !== "string" ||
    strictIsoTimestampMs(source.sentAt) === null ||
    (source.seat !== undefined && typeof source.seat !== "string")
  ) {
    throw new Error("corrupt_room_inbox");
  }
  return boundedRoomMessage({
    id: value.id,
    text: value.text,
    source: {
      sender: source.sender,
      role: source.role,
      roomId: source.roomId,
      sentAt: source.sentAt,
      ...(source.seat === undefined ? {} : { seat: source.seat }),
    },
    ...(value.verifiedOwner === undefined ? {} : { verifiedOwner: value.verifiedOwner }),
  });
}

function asSyncCursor(value: unknown): RoomInboxSyncCursor | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value) || typeof value.sentAtNs !== "string" || !/^\d{1,32}$/.test(value.sentAtNs) ||
      typeof value.messageId !== "string" || !value.messageId || Buffer.byteLength(value.messageId, "utf8") > MAX_STORED_ID_BYTES) {
    throw new Error("corrupt_room_inbox");
  }
  return { sentAtNs: value.sentAtNs, messageId: value.messageId };
}

function asInboxEvent(value: unknown): InboxEvent {
  if (!isRecord(value) || typeof value.kind !== "string") throw new Error("corrupt_room_inbox");
  if (value.kind === "claim") {
    if (!okId(value.id)) throw new Error("corrupt_room_inbox");
    return {
      kind: "claim",
      id: boundedMessageId(value.id),
      ...(value.message === undefined ? {} : { message: asMessage(value.message) }),
    };
  }
  if (value.kind === "restore") {
    if (!Array.isArray(value.messages)) throw new Error("corrupt_room_inbox");
    return { kind: "restore", messages: value.messages.map(asMessage) };
  }
  if (value.kind === "cursors") {
    return { kind: "cursors", delivered: asNumber(value.delivered), acknowledged: asNumber(value.acknowledged) };
  }
  if (value.kind === "sync") {
    const cursor = asSyncCursor(value.cursor);
    if (!cursor) throw new Error("corrupt_room_inbox");
    return { kind: "sync", cursor };
  }
  throw new Error("corrupt_room_inbox");
}

function decodeBase64(value: string): Buffer {
  if (!/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(value)) {
    throw new Error("invalid_base64");
  }
  return Buffer.from(value, "base64");
}

function asEncryptedPayload(value: unknown): EncryptedPayload {
  if (!isRecord(value)) throw new Error("invalid_encrypted_payload");
  const alg = value.alg;
  if (alg !== "aes-256-gcm" || typeof value.iv !== "string" || typeof value.tag !== "string" || typeof value.data !== "string") {
    throw new Error("invalid_encrypted_payload");
  }
  const iv = decodeBase64(value.iv);
  const tag = decodeBase64(value.tag);
  const data = decodeBase64(value.data);
  if (iv.length !== 12 || tag.length !== 16 || data.length === 0) throw new Error("invalid_encrypted_payload");
  return { alg, iv: value.iv, tag: value.tag, data: value.data };
}

function payloadShapeValid(raw: unknown): boolean {
  try {
    asEncryptedPayload(raw);
    return true;
  } catch {
    return false;
  }
}

/**
 * 是否存在依赖既有密钥的 v3 密文。明文 v2/旧版不算（可新建密钥迁移）；
 * 形状无法证明为明文的工件按密文处理（fail-closed）。仅键缺失时调用。
 */
async function encryptedInboxDataPresent(file: string): Promise<boolean> {
  const plaintextSnapshot = (raw: unknown): boolean =>
    isRecord(raw) && (raw.version === 2 || Array.isArray(raw.entries));
  try {
    const st = await lstat(file);
    if (!st.isSymbolicLink() && st.isFile()) {
      const text = await readStateFileNoFollow(file, "inbox", MAX_SNAPSHOT_BYTES, { requirePrivate: true });
      if (text !== null) {
        let raw: unknown;
        try {
          raw = JSON.parse(text) as unknown;
        } catch {
          return true;
        }
        if (!plaintextSnapshot(raw)) return true;
      }
    } else {
      return true;
    }
  } catch (error) {
    if (!isEnoent(error)) return true;
  }
  const segmentDir = `${file}.segments`;
  let entries;
  try {
    entries = await readdir(segmentDir, { withFileTypes: true });
  } catch {
    return false;
  }
  for (const entry of entries) {
    if (!entry.isFile() || !SEGMENT_RE.test(entry.name)) continue;
    const text = await readStateFileNoFollow(path.join(segmentDir, entry.name), "inbox segment", MAX_SEGMENT_BYTES, { requirePrivate: true }).catch(() => null);
    if (text === null) return true;
    let raw: unknown;
    try {
      raw = JSON.parse(text) as unknown;
    } catch {
      return true;
    }
    if (!(isRecord(raw) && raw.version === 2)) return true;
  }
  return false;
}

async function renameAside(source: string, stamp: string): Promise<void> {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    const target = attempt === 0 ? `${source}.pre-rotation-${stamp}` : `${source}.pre-rotation-${stamp}-${attempt + 1}`;
    try {
      await rename(source, target);
      return;
    } catch (error) {
      if (isEnoent(error)) return;
      const code = error && typeof error === "object" && "code" in error ? String(error.code) : "";
      if (code !== "EEXIST" && code !== "ENOTEMPTY") throw error;
    }
  }
  throw new Error("inbox_key_rotation_archive_failed");
}

/** 显式轮换时归档旧密文工件（保留字节供取证），不删除。 */
async function archiveEncryptedInbox(file: string, now: () => number): Promise<void> {
  const stamp = String(clockMs(now));
  await renameAside(file, stamp);
  await renameAside(`${file}.segments`, stamp);
}

/**
 * 开库密钥三态（wave132d P0-1）：键存在用既有键；键缺失且无 v3 密文新建；
 * 键缺失但有 v3 密文拒绝静默建新键，显式 rotateKeyWithData 才归档并建空库。
 */
async function loadKeyForOpen(file: string, options: RoomInboxStorageOptions): Promise<{ key: Buffer; rotated: boolean }> {
  const existing = await readInboxKey(`${file}.key`);
  if (existing) return { key: existing, rotated: false };
  if (!(await encryptedInboxDataPresent(file))) {
    return { key: await loadOrCreateInboxKey(file), rotated: false };
  }
  if (!options.rotateKeyWithData) throw new Error("inbox_key_missing_with_data");
  await archiveEncryptedInbox(file, options.now ?? Date.now);
  return { key: await loadOrCreateInboxKey(file), rotated: true };
}

function encryptJson(key: Buffer, aad: string, value: unknown): EncryptedPayload {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  cipher.setAAD(Buffer.from(aad, "utf8"));
  const plaintext = Buffer.from(JSON.stringify(value), "utf8");
  const data = Buffer.concat([cipher.update(plaintext), cipher.final()]);
  return {
    alg: "aes-256-gcm",
    iv: iv.toString("base64"),
    tag: cipher.getAuthTag().toString("base64"),
    data: data.toString("base64"),
  };
}

function decryptJson(key: Buffer, aad: string, raw: unknown, errorCode: string): unknown {
  try {
    const payload = asEncryptedPayload(raw);
    const decipher = createDecipheriv("aes-256-gcm", key, decodeBase64(payload.iv));
    decipher.setAAD(Buffer.from(aad, "utf8"));
    decipher.setAuthTag(decodeBase64(payload.tag));
    const plaintext = Buffer.concat([decipher.update(decodeBase64(payload.data)), decipher.final()]).toString("utf8");
    return JSON.parse(plaintext) as unknown;
  } catch {
    throw new Error(errorCode);
  }
}

function isEnoent(error: unknown): boolean {
  return Boolean(error && typeof error === "object" && "code" in error && error.code === "ENOENT");
}

function syncCursorIsAdvance(current: RoomInboxSyncCursor | undefined, next: RoomInboxSyncCursor): boolean {
  return !current || BigInt(next.sentAtNs) > BigInt(current.sentAtNs);
}

async function readInboxKey(keyFile: string): Promise<Buffer | null> {
  try {
    const st = await lstat(keyFile);
    if (st.isSymbolicLink() || !st.isFile()) throw new Error("insecure_room_inbox_key_symlink");
    if (st.mode & 0o077) throw new Error("insecure_room_inbox_key");
    const encoded = (await readStateFileNoFollow(keyFile, "inbox", MAX_KEY_BYTES, { requirePrivate: true }))?.trim();
    if (encoded === undefined) return null;
    let key: Buffer;
    try {
      key = decodeBase64(encoded);
    } catch {
      throw new Error("corrupt_room_inbox_key");
    }
    if (key.length !== 32) throw new Error("corrupt_room_inbox_key");
    return key;
  } catch (e) { if (isEnoent(e)) return null; throw e; }
}

async function loadOrCreateInboxKey(file: string): Promise<Buffer> {
  const keyFile = `${file}.key`;
  const ex = await readInboxKey(keyFile);
  if (ex) return ex;
  const key = randomBytes(32);
  try { await writeTextSecure(keyFile, `${key.toString("base64")}\n`); return key; } catch (error) {
    if (!(error instanceof Error && "code" in error && error.code === "EEXIST")) throw error;
    const winner = await readInboxKey(keyFile);
    if (winner) return winner;
    throw new Error("corrupt_room_inbox_key");
  }
}

export class RoomInbox {
  private writes: Promise<unknown> = Promise.resolve();
  private listeners = new Set<() => void>();
  private ids = new Map<string, IdRecord>();
  private messages: MessageRecord[] = [];
  private file: string;
  private segmentDir: string;
  private baseCursor = 0;
  private nextCursor = 0;
  private acknowledged = 0;
  private delivered = 0;
  private nextSegment = 1;
  private segments: string[] = [];
  private retentionPruned = false;
  private lastSync?: RoomInboxSyncCursor;
  private readonly retentionMessages: number;
  private readonly retentionDays: number;
  private readonly dedupeLimit: number;
  private readonly compactionSegments: number;
  private readonly now: () => number;
  private readonly key: Buffer;

  private constructor(file: string, options: RoomInboxStorageOptions, key: Buffer) {
    this.file = file;
    this.segmentDir = `${file}.segments`;
    this.retentionMessages = options.retentionMessages ?? DEFAULT_RETENTION_MESSAGES;
    this.retentionDays = options.retentionDays ?? inboxRetentionDaysFromEnv();
    this.dedupeLimit = options.dedupeLimit ?? DEFAULT_DEDUPE_LIMIT;
    this.compactionSegments = options.compactionSegments ?? DEFAULT_COMPACTION_SEGMENTS;
    this.now = monoNow(options.now ?? Date.now);
    this.key = key;
    if (!Number.isSafeInteger(this.retentionMessages) || this.retentionMessages < 1 || this.retentionMessages > MAX_RETENTION) throw new Error("invalid_room_inbox_options");
    if (!Number.isSafeInteger(this.dedupeLimit) || this.dedupeLimit < 1 || this.dedupeLimit > MAX_DEDUPE) throw new Error("invalid_room_inbox_options");
    if (!Number.isSafeInteger(this.compactionSegments) || this.compactionSegments < 1 || this.compactionSegments > MAX_COMPACTION) throw new Error("invalid_room_inbox_options");
    if (!Number.isFinite(this.retentionDays) || this.retentionDays <= 0 || this.retentionDays > 3650) throw new Error("invalid_room_inbox_options");
  }

  static async open(file: string, options: RoomInboxStorageOptions = {}): Promise<RoomInbox> {
    const { key, rotated } = await loadKeyForOpen(file, options);
    const inbox = new RoomInbox(file, options, key);
    let plaintextMigration = false;
    let snapshotPresent = false;
    try {
      const st = await lstat(file);
      if (st.isSymbolicLink() || !st.isFile()) throw new Error("insecure_room_inbox_symlink");
      if (st.mode & 0o077) throw new Error("insecure_room_inbox");
      const raw = JSON.parse((await readStateFileNoFollow(file, "inbox", MAX_SNAPSHOT_BYTES, { requirePrivate: true }))!) as unknown;
      snapshotPresent = true;
      if (isRecord(raw) && raw.version === 3 && raw.kind === "room-inbox-snapshot") {
        let payload: unknown;
        try { payload = decryptJson(key, SNAPSHOT_AAD, raw.payload, "corrupt_room_inbox"); } catch { throw new Error(payloadShapeValid(raw.payload) ? "inbox_key_mismatch" : "corrupt_room_inbox"); }
        inbox.loadSnapshotData(payload);
      } else if (isRecord(raw) && raw.version === 2) {
        plaintextMigration = true;
        inbox.loadSnapshotData(raw);
      } else if (isRecord(raw) && Array.isArray(raw.entries)) {
        plaintextMigration = true;
        inbox.loadLegacySnapshot(raw);
      } else {
        throw new Error("corrupt_room_inbox");
      }
    } catch (error) {
      if (!isEnoent(error)) throw error;
    }
    if (rotated) inbox.keyRotations = 1;

    await mkdir(inbox.segmentDir, { recursive: true, mode: 0o700 });
    const segmentDirStat = await lstat(inbox.segmentDir);
    if (segmentDirStat.isSymbolicLink() || !segmentDirStat.isDirectory()) {
      throw new Error("insecure_room_inbox_segment_dir_symlink");
    }
    await chmod(inbox.segmentDir, 0o700);
    const names = (await readdir(inbox.segmentDir, { withFileTypes: true }).catch(() => []))
      .filter((entry) => entry.isFile() && SEGMENT_RE.test(entry.name))
      .map((entry) => entry.name)
      .sort();
    for (const name of names) {
      const full = path.join(inbox.segmentDir, name);
      const st = await lstat(full);
      if (st.isSymbolicLink() || !st.isFile()) throw new Error("insecure_room_inbox_segment_symlink");
      if (st.mode & 0o077) throw new Error("insecure_room_inbox_segment");
      let raw: unknown;
      try {
        const text = await readStateFileNoFollow(full, "inbox segment", MAX_SEGMENT_BYTES, { requirePrivate: true });
        if (text === null) throw new Error("missing_room_inbox_segment");
        raw = JSON.parse(text) as unknown;
      } catch {
        throw new Error("corrupt_room_inbox_segment");
      }
      let events: InboxEvent[];
      try {
        if (isRecord(raw) && raw.version === 2 && Array.isArray(raw.events)) {
          plaintextMigration = true;
          events = raw.events.map(asInboxEvent);
        } else if (isRecord(raw) && raw.version === 3 && raw.kind === "room-inbox-segment" && Array.isArray(raw.events)) {
          events = raw.events.map((payload, index) => asInboxEvent(
            decryptJson(key, `${SEGMENT_EVENT_AAD}:${name}:${index}`, payload, "corrupt_room_inbox_segment")
          ));
        } else {
          throw new Error("corrupt_room_inbox_segment");
        }
      } catch {
        throw new Error("corrupt_room_inbox_segment");
      }
      inbox.applyEvents(events);
      inbox.segments.push(name);
      inbox.nextSegment = Math.max(inbox.nextSegment, Number.parseInt(name.slice(0, 16), 10) + 1);
    }
    // 首次运行立即建立私有密文主快照；旧版明文 JSON/追加段一次性并入密文快照后删除。
    // 快照先写、段后删，崩溃重放也是幂等的；启动时发现超期正文也在此处裁剪重写。
    const pruned = inbox.trimRetention() || inbox.retentionPruned;
    if (plaintextMigration || !snapshotPresent || pruned) await inbox.compact();
    return inbox;
  }

  private loadSnapshotData(raw: unknown): void {
    if (!isRecord(raw) || (raw.version !== 2 && raw.version !== 3)) throw new Error("corrupt_room_inbox");
    this.baseCursor = asNumber(raw.baseCursor);
    this.nextCursor = asNumber(raw.nextCursor);
    this.acknowledged = asNumber(raw.acknowledged);
    this.delivered = asNumber(raw.delivered);
    this.nextSegment = Math.max(1, asNumber(raw.nextSegment));
    if (this.baseCursor > this.nextCursor || this.acknowledged > this.delivered || this.delivered > this.nextCursor) {
      throw new Error("corrupt_room_inbox");
    }
    if (!Array.isArray(raw.ids) || !Array.isArray(raw.messages)) throw new Error("corrupt_room_inbox");
    const seenIds = new Set<string>();
    this.ids = new Map(raw.ids.map((entry) => {
      if (!Array.isArray(entry) || entry.length !== 2) throw new Error("corrupt_room_inbox");
      const [id, record] = entry;
      if (typeof id !== "string" || !isRecord(record) || typeof record.handled !== "boolean") throw new Error("corrupt_room_inbox");
      const boundedId = boundedMessageId(id);
      if (seenIds.has(boundedId)) throw new Error("corrupt_room_inbox");
      seenIds.add(boundedId);
      return [boundedMessageId(id), { handled: record.handled, ...(record.messageSeq === undefined ? {} : { messageSeq: asNumber(record.messageSeq) }) }];
    }));
    this.messages = raw.messages.map((item) => {
      if (!isRecord(item) || typeof item.id !== "string") throw new Error("corrupt_room_inbox");
      return { seq: asNumber(item.seq), id: boundedMessageId(item.id), message: asMessage(item.message) };
    });
    const messageSeqs = new Set<number>();
    const messageIds = new Set<string>();
    let previousSeq = this.baseCursor - 1;
    for (const item of this.messages) {
      const outsideWindowOrDuplicateSeq = item.seq < this.baseCursor || item.seq >= this.nextCursor || messageSeqs.has(item.seq);
      if (
        outsideWindowOrDuplicateSeq || item.seq <= previousSeq || messageIds.has(item.id) ||
        item.id !== item.message.id
      ) throw new Error("corrupt_room_inbox");
      const idRecord = this.ids.get(item.id);
      if (!idRecord || idRecord.messageSeq !== item.seq) throw new Error("corrupt_room_inbox");
      messageSeqs.add(item.seq);
      messageIds.add(item.id);
      previousSeq = item.seq;
    }
    this.lastSync = asSyncCursor(raw.lastSync);
  }

  private loadLegacySnapshot(raw: unknown): void {
    if (!isRecord(raw) || !Array.isArray(raw.entries)) throw new Error("corrupt_room_inbox");
    this.acknowledged = asNumber(raw.acknowledged);
    this.delivered = asNumber(raw.delivered);
    for (const entry of raw.entries) {
      if (!isRecord(entry) || typeof entry.id !== "string" || typeof entry.handled !== "boolean") throw new Error("corrupt_room_inbox");
      const id = boundedMessageId(entry.id);
      const record: IdRecord = { handled: entry.handled };
      if (this.ids.has(id)) throw new Error("corrupt_room_inbox");
      if (entry.message !== undefined) {
        const seq = this.nextCursor++;
        const message = asMessage(entry.message);
        if (message.id !== id) throw new Error("corrupt_room_inbox");
        this.messages.push({ seq, id, message });
        record.messageSeq = seq;
      }
      this.ids.set(id, record);
    }
    this.baseCursor = this.messages[0]?.seq ?? this.nextCursor;
    if (this.acknowledged > this.delivered || this.delivered > this.nextCursor) throw new Error("corrupt_room_inbox");
    this.trimRetention();
  }

  private serial<T>(operation: () => Promise<T>): Promise<T> {
    const next = this.writes.then(operation);
    this.writes = next.catch(() => {});
    return next;
  }

  private applyEvents(events: InboxEvent[]): void {
    for (const event of events) {
      if (event.kind === "claim") this.applyClaim(event.id, event.message);
      else if (event.kind === "restore") this.applyRestore(event.messages);
      else if (event.kind === "cursors") {
        if (event.acknowledged > event.delivered || event.delivered > this.nextCursor) {
          throw new Error("corrupt_room_inbox_segment");
        }
        this.delivered = Math.max(this.delivered, event.delivered);
        this.acknowledged = Math.max(this.acknowledged, event.acknowledged);
      } else if (event.kind === "sync") {
        if (syncCursorIsAdvance(this.lastSync, event.cursor)) this.lastSync = event.cursor;
      }
    }
    this.trimRetention();
  }

  private applyClaim(id: string, message?: RoomMessage): boolean {
    const existing = this.ids.get(id);
    if (existing?.handled) return false;
    const record = existing ?? { handled: true };
    record.handled = true;
    if (record.messageSeq === undefined && message) {
      const seq = this.nextCursor++;
      this.messages.push({ seq, id, message });
      record.messageSeq = seq;
    }
    if (!existing) this.ids.set(id, record);
    return true;
  }

  private applyRestore(messages: RoomMessage[]): RoomMessage[] {
    const fresh: RoomMessage[] = [];
    for (const message of messages) {
      if (this.ids.has(message.id)) continue;
      const seq = this.nextCursor++;
      this.messages.push({ seq, id: message.id, message });
      this.ids.set(message.id, { handled: false, messageSeq: seq });
      fresh.push(message);
    }
    return fresh;
  }

  private trimRetention(): boolean {
    const beforeMessages = this.messages.length;
    const beforeIds = this.ids.size;
    const cutoff = this.now() - this.retentionDays * MS_PER_DAY;
    this.messages = this.messages.filter((item) => {
      const sentAt = Date.parse(item.message.source.sentAt);
      return Number.isFinite(sentAt) && sentAt >= cutoff;
    });
    const messageLimit = Math.min(this.retentionMessages, this.dedupeLimit);
    while (this.messages.length > messageLimit) this.messages.shift();
    this.baseCursor = this.messages[0]?.seq ?? this.nextCursor;
    if (this.ids.size > this.dedupeLimit) {
      const retainedIds = new Set(this.messages.map(({ id }) => id));
      for (const id of this.ids.keys()) {
        if (!retainedIds.has(id)) this.ids.delete(id);
        if (this.ids.size <= this.dedupeLimit) break;
      }
    }
    const changed = this.messages.length !== beforeMessages || this.ids.size !== beforeIds;
    if (changed) this.retentionPruned = true;
    return changed;
  }

  private snapshot(): SnapshotData {
    return {
      version: 3,
      baseCursor: this.baseCursor,
      nextCursor: this.nextCursor,
      acknowledged: this.acknowledged,
      delivered: this.delivered,
      nextSegment: this.nextSegment,
      ids: [...this.ids],
      messages: this.messages,
      ...(this.lastSync ? { lastSync: this.lastSync } : {}),
    };
  }

  private snapshotFile(): SnapshotFileV3 {
    return {
      version: 3,
      kind: "room-inbox-snapshot",
      payload: encryptJson(this.key, SNAPSHOT_AAD, this.snapshot()),
    };
  }

  private async appendEvents(events: InboxEvent[]): Promise<void> {
    if (!events.length) return;
    assertEventsValid(events);
    const name = `${String(this.nextSegment).padStart(16, "0")}.json`;
    this.nextSegment += 1;
    const encryptedEvents = events.map((event, index) => encryptJson(
      this.key,
      `${SEGMENT_EVENT_AAD}:${name}:${index}`,
      event
    ));
    const segment: SegmentFileV3 = { version: 3, kind: "room-inbox-segment", events: encryptedEvents };
    await writeJsonSecure(path.join(this.segmentDir, name), segment);
    this.segments.push(name);
    this.applyEvents(events);
    if (this.segments.length >= this.compactionSegments) await this.compact();
    for (const notify of this.listeners) notify();
  }

  private async compact(): Promise<void> {
    // 先原子替换快照，再逐条删除已经并入快照的段。崩溃只剩“多放重放”，
    // 而所有事件按消息 ID 与单调游标幂等，绝不出现半写状态。
    this.trimRetention();
    await writeJsonSecure(this.file, this.snapshotFile());
    for (const name of this.segments) await rm(path.join(this.segmentDir, name), { force: true });
    this.segments = [];
    this.retentionPruned = false;
  }

  get status() {
    const start = Math.max(this.acknowledged, this.baseCursor);
    return {
      cursor: this.acknowledged,
      delivered: this.delivered,
      unread: this.messages.reduce((count, item) => item.seq >= start ? count + 1 : count, 0),
    };
  }

  get syncCursor(): RoomInboxSyncCursor | null {
    return this.lastSync ? { ...this.lastSync } : null;
  }

  private keyRotations = 0;

  /** 本实例开库时是否经运维显式轮换归档旧密文并以新键建库（审计计数，不含正文/密钥材料）。 */
  get keyRotationRecoveries(): number {
    return this.keyRotations;
  }

  // Claim in the same durable segment as appending the live message, before any automatic reply.
  // 语义与旧版一致：claim 成功后崩溃不重放自动动作，避免不可撤销动作执行两次。
  claim(id: string, message?: RoomMessage): Promise<boolean> {
    return this.serial(async () => {
      const boundedId = boundedMessageId(id);
      const boundedMessage = message ? boundedRoomMessage(message) : undefined;
      if (boundedMessage && boundedMessage.id !== boundedId) throw new Error("invalid_room_message_id");
      const existing = this.ids.get(boundedId);
      if (existing?.handled) return false;
      const willAddMessage = existing?.messageSeq === undefined && Boolean(boundedMessage);
      await this.appendEvents([{ kind: "claim", id: boundedId, ...(willAddMessage ? { message: boundedMessage } : {}) }]);
      return true;
    });
  }

  // History fills gaps in the inbox. It never runs a model or sends a reply.
  restore(messages: RoomMessage[], options: { syncCursor?: RoomInboxSyncCursor } = {}): Promise<void> {
    return this.serial(async () => {
      assertPlainRoomMessages(messages);
      if (messages.length > MAX_RESTORE_BATCH) throw new Error("invalid_room_inbox_restore_batch");
      const fresh: RoomMessage[] = [];
      const seen = new Set<string>();
      for (const rawMessage of messages) {
        const message = boundedRoomMessage(rawMessage);
        if (this.ids.has(message.id) || seen.has(message.id)) continue;
        seen.add(message.id);
        fresh.push(message);
      }
      const events: InboxEvent[] = [];
      if (fresh.length) events.push({ kind: "restore", messages: fresh });
      const syncCursor = asSyncCursor(options.syncCursor);
      if (syncCursor && syncCursorIsAdvance(this.lastSync, syncCursor)) events.push({ kind: "sync", cursor: syncCursor });
      await this.appendEvents(events);
    });
  }

  read(options: InboxOptions = {}) {
    return this.serial(async () => {
      const requested = options.cursor ?? this.acknowledged;
      const start = requested;
      const maxCursor = options.peek ? this.nextCursor : this.delivered;
      // wave132d P1-3：已 ack 段被保留裁剪淘汰后（cursor < baseCursor 且不越上界），
      // 迟到 read 返回空页 + cursor=acknowledged 的幂等成功，不再抛 invalid_cursor；
      // cursor < acknowledged 在此一并归一到 acknowledged。窗内（>= baseCursor）
      // 的重读游标语义不变；上界闸门不放宽。limit/peek 校验在幂等返回前先行。
      const staleAckSegment = Number.isSafeInteger(start) && start >= 0 && start < this.baseCursor && start <= maxCursor;
      if (staleAckSegment) {
        const staleLimit = options.limit ?? 20;
        if (!Number.isSafeInteger(staleLimit) || staleLimit < 1 || staleLimit > 100) throw new Error("invalid_limit");
        if (options.peek && options.ack) throw new Error("peek_cannot_ack");
        return {
          cursor: this.acknowledged,
          acknowledged: this.acknowledged,
          messages: [],
          hasMore: this.messages.some((item) => item.seq >= this.acknowledged),
        };
      }
      if (!Number.isSafeInteger(start) || start < this.baseCursor || start > maxCursor) throw new Error("invalid_cursor");
      const limit = options.limit ?? 20;
      if (!Number.isSafeInteger(limit) || limit < 1 || limit > 100) throw new Error("invalid_limit");
      if (options.peek && options.ack) throw new Error("peek_cannot_ack");
      const records = this.messages.filter((item) => item.seq >= start).slice(0, limit);
      const batch = records.map((item) => item.message);
      const cursor = records.length ? records[records.length - 1].seq + 1 : start;
      const delivered = Math.max(this.delivered, cursor);
      const acknowledged = options.ack ? Math.max(this.acknowledged, cursor) : this.acknowledged;
      if (!options.peek && (delivered !== this.delivered || acknowledged !== this.acknowledged)) {
        await this.appendEvents([{ kind: "cursors", delivered, acknowledged }]);
      }
      return {
        cursor,
        acknowledged: this.acknowledged,
        messages: batch.map((m) => ({ id: m.id, frame: trustFrame(m.text, m.source, m.verifiedOwner) })),
        hasMore: this.messages.some((item) => item.seq >= cursor),
      };
    });
  }

  ack(cursor: number): Promise<number> {
    return this.serial(async () => {
      if (!Number.isSafeInteger(cursor) || cursor < 0 || cursor > this.delivered) throw new Error("invalid_cursor");
      if (cursor > this.acknowledged) {
        await this.appendEvents([{ kind: "cursors", delivered: this.delivered, acknowledged: cursor }]);
      }
      return this.acknowledged;
    });
  }

  summary() {
    return this.messages.slice(-10).map((item) => ({
      id: item.id,
      frame: trustFrame(Array.from(item.message.text).slice(0, 240).join(""), item.message.source, item.message.verifiedOwner),
    }));
  }

  async wait(options: InboxOptions, timeoutMs: number, signal: AbortSignal) {
    if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 0 || timeoutMs > 2_147_483_647) throw new Error("invalid_wait_timeout");
    const started = performance.now();
    for (;;) {
      let notify: () => void = () => {};
      const changed = new Promise<void>((resolve) => { notify = resolve; });
      this.listeners.add(notify);
      signal.addEventListener("abort", notify, { once: true });
      const timer = setTimeout(notify, Math.max(0, timeoutMs - (performance.now() - started)));
      try {
        if (signal.aborted) throw new Error("wait_cancelled");
        const result = await this.read(options);
        if (result.messages.length || performance.now() - started >= timeoutMs) return result;
        await changed;
      } finally {
        clearTimeout(timer);
        signal.removeEventListener("abort", notify);
        this.listeners.delete(notify);
      }
    }
  }
}

function assertPlainRoomMessages(messages: unknown): asserts messages is RoomMessage[] {
  if (!Array.isArray(messages)) throw new Error("invalid_room_inbox_restore_batch");
  if (messages.length > MAX_RESTORE_BATCH) throw new Error("invalid_room_inbox_restore_batch");
  for (const message of messages) {
    assertValidRoomMessage(message as RoomMessage);
  }
}

function assertEventsValid(events: InboxEvent[]): void {
  for (const event of events) {
    if (event.kind === "claim") {
      assertNonEmptyMessageId(event.id);
      if (event.message !== undefined) assertValidRoomMessage(event.message);
    } else if (event.kind === "restore") {
      for (const message of event.messages) assertValidRoomMessage(message);
    }
  }
}

function okId(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

function assertNonEmptyMessageId(value: unknown): asserts value is string {
  if (typeof value !== "string" || value.length === 0) throw new Error("invalid_room_message_id");
}

function assertValidRoomMessage(message: RoomMessage): void {
  if (!isRecord(message) || !isRecord(message.source)) throw new Error("invalid_room_message");
  if (message.source.role !== "agent" && message.source.role !== "human" && message.source.role !== "unknown") {
    throw new Error("invalid_room_message_role");
  }
}
