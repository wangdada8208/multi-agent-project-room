import { cleanDisplayName } from "./helper/displayName.ts";

export type OwnerNoteAction = "sent" | "blocked" | "silent" | "guard";

export interface BuildOwnerNoteInput {
  selfName: string;
  turnsSeen: number;
  action: OwnerNoteAction;
  blockReason?: string | null;
  inbound?: string;
  modelText?: string | null;
}

export interface OwnerNote {
  self_name: string;
  turns_seen: number;
  action: OwnerNoteAction;
  block_reason: string | null;
}

export function buildOwnerNote(rawInput: BuildOwnerNoteInput): OwnerNote {
  const input = normalizeOwnerNoteInput(rawInput);
  return {
    self_name: input.selfName,
    turns_seen: input.turnsSeen,
    action: input.action,
    block_reason: input.action === "blocked" ? (input.blockReason ?? null) : null,
  };
}

const OWNER_NOTE_ACTIONS: readonly string[] = ["sent", "blocked", "silent", "guard"];
const OWNER_NOTE_NAME_MAX_CHARS = 128;
const OWNER_NOTE_REASON_MAX_CHARS = 160;

function boundedTurnsSeen(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return 0;
  return Math.min(Number.MAX_SAFE_INTEGER, Math.max(0, Math.floor(value)));
}

function normalizeOwnerNoteInput(rawInput: BuildOwnerNoteInput): BuildOwnerNoteInput {
  const note = {
    selfName: cleanDisplayName(rawInput?.selfName, OWNER_NOTE_NAME_MAX_CHARS) ?? "member",
    turnsSeen: boundedTurnsSeen(rawInput?.turnsSeen),
    action: OWNER_NOTE_ACTIONS.includes(String(rawInput?.action)) ? rawInput.action : "silent",
    blockReason: rawInput?.blockReason == null ? null : cleanDisplayName(rawInput.blockReason, OWNER_NOTE_REASON_MAX_CHARS),
  };
  if (typeof note.action !== "string" || !OWNER_NOTE_ACTIONS.includes(note.action)) note.action = "silent";
  return note;
}

export function buildOwnerNoteStrict(rawInput: unknown): OwnerNote {
  if (!rawInput || typeof rawInput !== "object" || Array.isArray(rawInput)) {
    return buildOwnerNote({ selfName: "member", turnsSeen: 0, action: "silent", blockReason: null });
  }
  const obj = rawInput as Record<string, unknown>;
  const ownAction = Object.hasOwn(obj, "action") && typeof obj.action === "string" ? obj.action : "silent";
  return buildOwnerNote({
    selfName: (Object.hasOwn(obj, "selfName") ? obj.selfName : undefined) as string,
    turnsSeen: (Object.hasOwn(obj, "turnsSeen") ? obj.turnsSeen : undefined) as number,
    action: ownAction as OwnerNoteAction,
    blockReason: Object.hasOwn(obj, "blockReason") ? (obj.blockReason as string | null | undefined) : null,
  });
}
