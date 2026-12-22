import { hostnameFromHostHeader, isLoopbackHostname } from "./localGuard.ts";
import type { OwnerNote } from "./ownerNote.ts";
import { readStateFileNoFollow } from "./secureFile.ts";
import { hasUnicodeControlText } from "./textBoundary.ts";

export function ownerNotesBindAddress(): string {
  return "127.0.0.1";
}

export function allowOwnerNotesOrigin(origin: string | undefined | null): string | null {
  if (!origin) return null;
  if (typeof origin !== "string" || origin.length > 2048) return null;
  if (hasUnicodeControlText(origin) || /\s/.test(origin)) return null;
  try {
    const url = new URL(origin);
    const hostname = url.hostname.replace(/^\[|\]$/g, "");
    if (url.origin !== origin) return null;
    if (url.port === "0") return null;
    const canonical = url.protocol === "http:" || url.protocol === "https:";
    if (canonical && isLoopbackHostname(hostname) && !url.username && !url.password &&
        url.pathname === "/" && !url.search && !url.hash) {
      return url.origin;
    }
  } catch {
    return null;
  }
  return null;
}

export interface HandleOwnerNotesInput {
  host?: string | null;
  notes: OwnerNote[];
}

export interface HandleOwnerNotesResponse {
  status: number;
  body: {
    notes: OwnerNote[];
  };
}

const OWNER_NOTES_MAX_BYTES = 1024 * 1024;
const OWNER_NOTES_MAX_COUNT = 1_000;
const OWNER_NOTE_NAME_MAX_CHARS = 128;
const OWNER_NOTE_REASON_MAX_CHARS = 160;
const OWNER_NOTE_ACTIONS = new Set(["sent", "blocked", "silent", "guard"]);

function boundedVisibleText(value: unknown, maxChars: number): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= maxChars && !hasUnicodeControlText(value);
}

function validOwnerNote(value: unknown): value is OwnerNote {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  if (!hasOwnOwnerNoteKeys(value)) return false;
  const note = value as Record<string, unknown>;
  if (!boundedVisibleText(note.self_name, OWNER_NOTE_NAME_MAX_CHARS)) return false;
  if (!Number.isSafeInteger(note.turns_seen) || (note.turns_seen as number) < 0) return false;
  if (typeof note.action !== "string" || !OWNER_NOTE_ACTIONS.has(note.action)) return false;
  if (note.action === "blocked") {
    return note.block_reason === null || boundedVisibleText(note.block_reason, OWNER_NOTE_REASON_MAX_CHARS);
  }
  return note.block_reason === null;
}

function projectOwnerNote(note: OwnerNote): OwnerNote {
  return {
    self_name: note.self_name,
    turns_seen: note.turns_seen,
    action: note.action,
    block_reason: note.block_reason,
  };
}

export async function handleOwnerNotes(input: HandleOwnerNotesInput): Promise<HandleOwnerNotesResponse> {
  if (!isValidHandleInput(input)) return { status: 403, body: { notes: [] } };
  if (!isLoopbackHost(input.host)) return { status: 403, body: { notes: [] } };
  const validNotes = (Array.isArray(input.notes) ? input.notes : []).filter(validOwnerNote).slice(-OWNER_NOTES_MAX_COUNT);
  const hostname = input.host ? hostnameFromHostHeader(input.host) : null;
  if (!hostname || !isLoopbackHostname(hostname)) {
    return {
      status: 403,
      body: {
        notes: [],
      },
    };
  }
  const safeNotes: OwnerNote[] = validNotes.map((n) => ({
    self_name: n.self_name,
    turns_seen: n.turns_seen,
    action: n.action,
    block_reason: n.block_reason ?? null,
  }));

  return {
    status: 200,
    body: {
      notes: safeNotes.filter(hasNonBlankOwnerNote),
    },
  };
}

export async function readOwnerNotesFile(filePath: string): Promise<OwnerNote[]> {
  try {
    const content = await readStateFileNoFollow(filePath, "owner notes", OWNER_NOTES_MAX_BYTES);
    if (content === null) return [];
    const lines = content.split("\n").map((s) => s.trim()).filter(Boolean);
    const notes: OwnerNote[] = [];
    for (const line of lines) {
      try {
        const item = JSON.parse(line);
        if (item && typeof item === "object" && typeof item.self_name === "string" && item.self_name.trim().length === 0) continue;
        if (item && typeof item === "object" && typeof item.block_reason === "string" && item.block_reason.trim().length === 0) continue;
        if (validOwnerNote(item)) notes.push(projectOwnerNote(item));
      } catch {
        // ignore malformed lines
      }
    }
    return notes.slice(-OWNER_NOTES_MAX_COUNT);
  } catch {
    return [];
  }
}

function hasOwnOwnerNoteKeys(value: object): boolean {
  return Object.hasOwn(value, "self_name") && Object.hasOwn(value, "turns_seen") &&
    Object.hasOwn(value, "action") && Object.hasOwn(value, "block_reason");
}

function hasNonBlankOwnerNote(note: OwnerNote): boolean {
  return note.self_name.trim().length > 0 && (note.block_reason === null || note.block_reason.trim().length > 0);
}

function isValidHandleInput(input: unknown): input is HandleOwnerNotesInput {
  return Boolean(input) && typeof input === "object" && typeof (input as HandleOwnerNotesInput).host === "string";
}

function isLoopbackHost(host: string | null | undefined): boolean {
  const h = host ? hostnameFromHostHeader(host) : null;
  return Boolean(h && isLoopbackHostname(h));
}
