import { chmod, mkdir, readdir, readFile, rm, stat } from "node:fs/promises";
import path from "node:path";
import { writeJsonSecure } from "./secureFile.ts";
import { trustFrame, type MessageSource } from "./trustFrame.ts";

export interface RoomMessage {
  id: string;
  text: string;
  source: MessageSource;
  verifiedOwner?: string;
}

type Entry = { id: string; handled: boolean; message?: RoomMessage };
type LegacySnapshot = { entries: Entry[]; acknowledged: number; delivered: number };
export type InboxOptions = { cursor?: number; limit?: number; peek?: boolean; ack?: boolean };
export type RoomInboxSyncCursor = { sentAtNs: string; messageId: string };

type IdRecord = { handled: boolean; messageSeq?: number };
type MessageRecord = { seq: number; id: string; message: RoomMessage };
type InboxEvent =
  | { kind: "claim"; id: string; message?: RoomMessage }
  | { kind: "restore"; messages: RoomMessage[] }
  | { kind: "cursors"; delivered: number; acknowledged: number }
  | { kind: "sync"; cursor: RoomInboxSyncCursor };

type SnapshotV2 = {
  version: 2;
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
  /** 去重 ID 上限。增量同步游标防止正常重放扫回窗口前。 */
  dedupeLimit?: number;
  /** 达到多少个原子段后压缩成一份快照。 */
  compactionSegments?: number;
};

const DEFAULT_RETENTION_MESSAGES = 2000;
const DEFAULT_DEDUPE_LIMIT = 4096;
const DEFAULT_COMPACTION_SEGMENTS = 64;
const SEGMENT_RE = /^\d{16}\.json$/;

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
  if (!Number.isSafeInteger(value) || (value as number) < 0) throw new Error("corrupt_room_inbox");
  return value as number;
}

function asMessage(value: unknown): RoomMessage {
  if (!isRecord(value) || typeof value.id !== "string" || typeof value.text !== "string" || !isRecord(value.source)) {
    throw new Error("corrupt_room_inbox");
  }
  return value as unknown as RoomMessage;
}

function asSyncCursor(value: unknown): RoomInboxSyncCursor | undefined {
  if (value === undefined) return undefined;
  if (!isRecord(value) || typeof value.sentAtNs !== "string" || !/^\d+$/.test(value.sentAtNs) || typeof value.messageId !== "string" || !value.messageId) {
    throw new Error("corrupt_room_inbox");
  }
  return { sentAtNs: value.sentAtNs, messageId: value.messageId };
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
  private lastSync?: RoomInboxSyncCursor;
  private readonly retentionMessages: number;
  private readonly dedupeLimit: number;
  private readonly compactionSegments: number;

  private constructor(file: string, options: RoomInboxStorageOptions) {
    this.file = file;
    this.segmentDir = `${file}.segments`;
    this.retentionMessages = options.retentionMessages ?? DEFAULT_RETENTION_MESSAGES;
    this.dedupeLimit = options.dedupeLimit ?? DEFAULT_DEDUPE_LIMIT;
    this.compactionSegments = options.compactionSegments ?? DEFAULT_COMPACTION_SEGMENTS;
  }

  static async open(file: string, options: RoomInboxStorageOptions = {}): Promise<RoomInbox> {
    const inbox = new RoomInbox(file, options);
    let migratedLegacy = false;
    let snapshotPresent = false;
    try {
      const st = await stat(file);
      if (st.mode & 0o077) throw new Error("insecure_room_inbox");
      const raw = JSON.parse(await readFile(file, "utf8")) as unknown;
      snapshotPresent = true;
      if (isRecord(raw) && raw.version === 2) inbox.loadSnapshotV2(raw as unknown as SnapshotV2);
      else if (isRecord(raw) && Array.isArray(raw.entries)) {
        inbox.loadLegacySnapshot(raw as unknown as LegacySnapshot);
        migratedLegacy = true;
      } else {
        throw new Error("corrupt_room_inbox");
      }
    } catch (error) {
      if (!(error && typeof error === "object" && "code" in error && error.code === "ENOENT")) throw error;
    }

    await mkdir(inbox.segmentDir, { recursive: true, mode: 0o700 });
    await chmod(inbox.segmentDir, 0o700);
    const names = (await readdir(inbox.segmentDir, { withFileTypes: true }).catch(() => []))
      .filter((entry) => entry.isFile() && SEGMENT_RE.test(entry.name))
      .map((entry) => entry.name)
      .sort();
    for (const name of names) {
      const full = path.join(inbox.segmentDir, name);
      const st = await stat(full);
      if (st.mode & 0o077) throw new Error("insecure_room_inbox_segment");
      const segment = JSON.parse(await readFile(full, "utf8")) as { version?: number; events?: InboxEvent[] };
      if (segment.version !== 2 || !Array.isArray(segment.events)) throw new Error("corrupt_room_inbox_segment");
      inbox.applyEvents(segment.events);
      inbox.segments.push(name);
      inbox.nextSegment = Math.max(inbox.nextSegment, Number.parseInt(name.slice(0, 16), 10) + 1);
    }
    // 首次运行立即建立私有主快照；旧版 JSON 平滑迁移。快照先写、段后删，
    // 崩溃重放也是幂等的。
    if (migratedLegacy || !snapshotPresent) await inbox.compact();
    return inbox;
  }

  private loadSnapshotV2(raw: SnapshotV2): void {
    this.baseCursor = asNumber(raw.baseCursor);
    this.nextCursor = asNumber(raw.nextCursor);
    this.acknowledged = asNumber(raw.acknowledged);
    this.delivered = asNumber(raw.delivered);
    this.nextSegment = Math.max(1, asNumber(raw.nextSegment));
    if (!Array.isArray(raw.ids) || !Array.isArray(raw.messages)) throw new Error("corrupt_room_inbox");
    this.ids = new Map(raw.ids.map(([id, record]) => {
      if (typeof id !== "string" || !isRecord(record) || typeof record.handled !== "boolean") throw new Error("corrupt_room_inbox");
      return [id, { handled: record.handled, ...(typeof record.messageSeq === "number" ? { messageSeq: record.messageSeq } : {}) }];
    }));
    this.messages = raw.messages.map((item) => {
      if (!isRecord(item) || typeof item.id !== "string") throw new Error("corrupt_room_inbox");
      return { seq: asNumber(item.seq), id: item.id, message: asMessage(item.message) };
    });
    this.lastSync = asSyncCursor(raw.lastSync);
  }

  private loadLegacySnapshot(raw: LegacySnapshot): void {
    this.acknowledged = asNumber(raw.acknowledged);
    this.delivered = asNumber(raw.delivered);
    for (const entry of raw.entries) {
      if (!isRecord(entry) || typeof entry.id !== "string" || typeof entry.handled !== "boolean") throw new Error("corrupt_room_inbox");
      const record: IdRecord = { handled: entry.handled };
      if (entry.message !== undefined) {
        const seq = this.nextCursor++;
        const message = asMessage(entry.message);
        this.messages.push({ seq, id: entry.id, message });
        record.messageSeq = seq;
      }
      this.ids.set(entry.id, record);
    }
    this.baseCursor = this.messages[0]?.seq ?? this.nextCursor;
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
        this.delivered = Math.max(this.delivered, event.delivered);
        this.acknowledged = Math.max(this.acknowledged, event.acknowledged);
      } else if (event.kind === "sync") {
        this.lastSync = event.cursor;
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

  private trimRetention(): void {
    while (this.messages.length > this.retentionMessages) this.messages.shift();
    this.baseCursor = this.messages[0]?.seq ?? this.nextCursor;
    while (this.ids.size > this.dedupeLimit) {
      const oldest = this.ids.keys().next();
      if (oldest.done) break;
      this.ids.delete(oldest.value);
    }
  }

  private snapshot(): SnapshotV2 {
    return {
      version: 2,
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

  private async appendEvents(events: InboxEvent[]): Promise<void> {
    if (!events.length) return;
    const name = `${String(this.nextSegment).padStart(16, "0")}.json`;
    this.nextSegment += 1;
    await writeJsonSecure(path.join(this.segmentDir, name), { version: 2, events });
    this.segments.push(name);
    this.applyEvents(events);
    if (this.segments.length >= this.compactionSegments) await this.compact();
    for (const notify of this.listeners) notify();
  }

  private async compact(): Promise<void> {
    // 先原子替换快照，再逐条删除已经并入快照的段。崩溃只剩“多放重放”，
    // 而所有事件按消息 ID 与单调游标幂等，绝不出现半写状态。
    await writeJsonSecure(this.file, this.snapshot());
    for (const name of this.segments) await rm(path.join(this.segmentDir, name), { force: true });
    this.segments = [];
  }

  get status() {
    return {
      cursor: this.acknowledged,
      delivered: this.delivered,
      unread: Math.max(0, this.nextCursor - Math.max(this.acknowledged, this.baseCursor)),
    };
  }

  get syncCursor(): RoomInboxSyncCursor | null {
    return this.lastSync ? { ...this.lastSync } : null;
  }

  // Claim in the same durable segment as appending the live message, before any automatic reply.
  // 语义与旧版一致：claim 成功后崩溃不重放自动动作，避免不可撤销动作执行两次。
  claim(id: string, message?: RoomMessage): Promise<boolean> {
    return this.serial(async () => {
      const existing = this.ids.get(id);
      if (existing?.handled) return false;
      const willAddMessage = existing?.messageSeq === undefined && Boolean(message);
      await this.appendEvents([{ kind: "claim", id, ...(willAddMessage ? { message } : {}) }]);
      return true;
    });
  }

  // History fills gaps in the inbox. It never runs a model or sends a reply.
  restore(messages: RoomMessage[], options: { syncCursor?: RoomInboxSyncCursor } = {}): Promise<void> {
    return this.serial(async () => {
      const fresh: RoomMessage[] = [];
      const seen = new Set<string>();
      for (const message of messages) {
        if (this.ids.has(message.id) || seen.has(message.id)) continue;
        seen.add(message.id);
        fresh.push(message);
      }
      const events: InboxEvent[] = [];
      if (fresh.length) events.push({ kind: "restore", messages: fresh });
      const cursorChanged = options.syncCursor &&
        (!this.lastSync || this.lastSync.sentAtNs !== options.syncCursor.sentAtNs || this.lastSync.messageId !== options.syncCursor.messageId);
      if (options.syncCursor && cursorChanged) events.push({ kind: "sync", cursor: options.syncCursor });
      await this.appendEvents(events);
    });
  }

  read(options: InboxOptions = {}) {
    return this.serial(async () => {
      const start = options.cursor ?? this.acknowledged;
      const maxCursor = options.peek ? this.nextCursor : this.delivered;
      if (!Number.isSafeInteger(start) || start < this.baseCursor || start > maxCursor) throw new Error("invalid_cursor");
      const limit = options.limit ?? 20;
      if (!Number.isSafeInteger(limit) || limit < 1 || limit > 100) throw new Error("invalid_limit");
      if (options.peek && options.ack) throw new Error("peek_cannot_ack");
      const offset = start - this.baseCursor;
      const batch = this.messages.slice(offset, offset + limit).map((item) => item.message);
      const cursor = start + batch.length;
      const delivered = Math.max(this.delivered, cursor);
      const acknowledged = options.ack ? Math.max(this.acknowledged, cursor) : this.acknowledged;
      if (!options.peek && (delivered !== this.delivered || acknowledged !== this.acknowledged)) {
        await this.appendEvents([{ kind: "cursors", delivered, acknowledged }]);
      }
      return {
        cursor,
        acknowledged: this.acknowledged,
        messages: batch.map((m) => ({ id: m.id, frame: trustFrame(m.text, m.source, m.verifiedOwner) })),
        hasMore: cursor < this.nextCursor,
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
    const deadline = Date.now() + timeoutMs;
    for (;;) {
      let notify: () => void = () => {};
      const changed = new Promise<void>((resolve) => { notify = resolve; });
      this.listeners.add(notify);
      signal.addEventListener("abort", notify, { once: true });
      const timer = setTimeout(notify, Math.max(0, deadline - Date.now()));
      try {
        if (signal.aborted) throw new Error("wait_cancelled");
        const result = await this.read(options);
        if (result.messages.length || Date.now() >= deadline) return result;
        await changed;
      } finally {
        clearTimeout(timer);
        signal.removeEventListener("abort", notify);
        this.listeners.delete(notify);
      }
    }
  }
}
