import path from "node:path";
import type { DisclosurePayload } from "./envelope.ts";
import { readStateFileNoFollow, writeJsonSecure } from "./secureFile.ts";

export interface ActionResultRecord {
  kind: "action_result";
  status: "executed" | "failed" | "uncertain";
  receipt?: string;
  summary?: string;
}

export interface InboxEntry {
  received_at: string;
  from: string;
  request_id: string;
  grant_id: string;
  payload: DisclosurePayload | ActionResultRecord;
}

function isInboxEntry(value: unknown): value is InboxEntry {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const entry = value as Record<string, unknown>;
  return typeof entry.received_at === "string"
    && typeof entry.from === "string"
    && typeof entry.request_id === "string"
    && typeof entry.grant_id === "string"
    && Boolean(entry.payload)
    && typeof entry.payload === "object"
    && !Array.isArray(entry.payload);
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
  return raw;
}

const appendChains = new Map<string, Promise<void>>();

export const DEFAULT_MAX_INBOX_ENTRIES = 1_000;

export async function appendInboxOnce(
  file: string,
  entry: InboxEntry,
  options: { maxEntries?: number } = {},
): Promise<boolean> {
  const maxEntries = options.maxEntries ?? DEFAULT_MAX_INBOX_ENTRIES;
  if (!Number.isInteger(maxEntries) || maxEntries <= 0) throw new Error("invalid_inbox_max_entries");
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
