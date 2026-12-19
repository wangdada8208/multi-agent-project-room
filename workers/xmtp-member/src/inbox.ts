import path from "node:path";
import { isAddress, isDisclosurePayload, type DisclosurePayload } from "./envelope.ts";
import { DEFAULT_STATE_FILE_MAX_BYTES, readStateFileNoFollow as readStateFileNoFollowWithLimit, writeJsonSecure } from "./secureFile.ts";
import { hasInvisibleUnicodeControlText, hasUnicodeControlText, strictIsoTimestampMs } from "./textBoundary.ts";

export interface ActionResultRecord {
  kind: "action_result";
  status: "executed" | "failed" | "uncertain";
  receipt?: string;
  summary?: string;
}

function readStateFileNoFollow(file: string, label: string): Promise<string | null> {
  return readStateFileNoFollowWithLimit(file, label, DEFAULT_STATE_FILE_MAX_BYTES);
}

export interface InboxEntry {
  received_at: string;
  from: string;
  request_id: string;
  grant_id: string;
  payload: DisclosurePayload | ActionResultRecord;
}

function hasOnlyKeys(value: Record<string, unknown>, keys: string[]): boolean {
  return Object.keys(value).length === keys.length && keys.every((key) => Object.prototype.hasOwnProperty.call(value, key));
}

function isBoundedIdText(value: unknown, maxChars: number): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= maxChars && !hasUnicodeControlText(value);
}

function normalizeActionResultPayload(value: unknown): ActionResultRecord | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const raw = value as Record<string, unknown>;
  if (!hasOnlyKeys(raw, ["kind", "status", "receipt", "summary"])
    && !hasOnlyKeys(raw, ["kind", "status", "receipt"])
    && !hasOnlyKeys(raw, ["kind", "status", "summary"])
    && !hasOnlyKeys(raw, ["kind", "status"])) return null;
  if (typeof raw.status !== "string") return null;
  if (raw.kind !== "action_result" || !["executed", "failed", "uncertain"].includes(String(raw.status))) return null;
  const out: ActionResultRecord = { kind: "action_result", status: raw.status as ActionResultRecord["status"] };
  if (raw.receipt !== undefined) {
    if (!isBoundedIdText(raw.receipt, 200)) return null;
    out.receipt = raw.receipt;
  }
  if (raw.summary !== undefined) {
    if (typeof raw.summary !== "string" || raw.summary.length === 0 || raw.summary.length > 500
      || hasInvisibleUnicodeControlText(raw.summary, { allowJoiners: true })) return null;
    out.summary = raw.summary;
  }
  return out;
}

function hasInboxRequiredFields(entry: Record<string, unknown>): entry is Record<string, unknown> & {
  received_at: string;
  from: string;
  request_id: string;
  grant_id: string;
} {
  return typeof entry.received_at === "string"
    && typeof entry.from === "string"
    && typeof entry.request_id === "string"
    && typeof entry.grant_id === "string";
}

function normalizeInboxEntry(value: unknown): InboxEntry | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const entry = value as Record<string, unknown>;
  if (!hasInboxRequiredFields(entry) || !hasOnlyKeys(entry, ["received_at", "from", "request_id", "grant_id", "payload"])) return null;
  if (strictIsoTimestampMs(entry.received_at) === null || !isAddress(entry.from)
    || !isBoundedIdText(entry.request_id, 64) || !isBoundedIdText(entry.grant_id, 256)) return null;

  const payload = entry.payload;
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) return null;
  if (Reflect.get(payload, "kind") === "action_result") {
    const actionResult = normalizeActionResultPayload(payload);
    if (!actionResult) return null;
    return {
      received_at: entry.received_at,
      from: entry.from,
      request_id: entry.request_id,
      grant_id: entry.grant_id,
      payload: actionResult,
    };
  }
  const scope = Reflect.get(payload, "scope");
  if (!isDisclosurePayload(payload, scope)) return null;
  return {
    received_at: entry.received_at,
    from: entry.from,
    request_id: entry.request_id,
    grant_id: entry.grant_id,
    payload,
  };
}

function isInboxEntry(value: unknown): value is InboxEntry {
  return normalizeInboxEntry(value) !== null;
}

export async function readInbox(file: string): Promise<InboxEntry[]> {
  const text = await readStateFileNoFollow(file, "Inbox");
  if (text === null) return [];
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new Error("Inbox is corrupt; refusing to load");
  }
  if (!Array.isArray(raw) || raw.some((entry) => !isInboxEntry(entry))) {
    throw new Error("Inbox is corrupt; refusing to load");
  }
  const grantIds = new Set<string>();
  for (const entry of raw as InboxEntry[]) {
    if (grantIds.has(entry.grant_id)) throw new Error("Inbox is corrupt; refusing to load");
    grantIds.add(entry.grant_id);
  }
  return raw;
}

const appendChains = new Map<string, Promise<void>>();

const DEFAULT_MAX_INBOX_ENTRIES = 1_000;

export async function appendInboxOnce(
  file: string,
  entry: InboxEntry,
  options: { maxEntries?: number } = {},
): Promise<boolean> {
  const maxEntries = options.maxEntries ?? DEFAULT_MAX_INBOX_ENTRIES;
  if (!Number.isInteger(maxEntries) || maxEntries <= 0) throw new Error("invalid_inbox_max_entries");
  if (maxEntries > DEFAULT_MAX_INBOX_ENTRIES) throw new Error("invalid_inbox_max_entries");
  const normalizedEntry = normalizeInboxEntry(entry);
  if (!normalizedEntry) throw new Error("invalid_inbox_entry");
  entry = normalizedEntry;
  const key = path.resolve(file);
  const previous = appendChains.get(key) ?? Promise.resolve();
  const run = previous.then(async () => {
    const all = await readInbox(file);
    if (all.some((e) => e.grant_id === entry.grant_id)) return false;
    all.push(entry);
    await writeJsonSecure(file, all.slice(-maxEntries));
    return true;
  });
  const tail = run.then(
    () => undefined,
    () => undefined
  );
  appendChains.set(key, tail);
  try {
    return await run;
  } finally {
    if (appendChains.get(key) === tail) appendChains.delete(key);
  }
}
