import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import type { OwnerNote } from "./ownerNote.ts";

export function ownerNotesBindAddress(): string {
  return "127.0.0.1";
}

export function allowOwnerNotesOrigin(origin: string | undefined | null): string | null {
  if (!origin) return null;
  try {
    const url = new URL(origin);
    const loopback = url.hostname === "127.0.0.1" || url.hostname === "localhost";
    if ((url.protocol === "http:" || url.protocol === "https:") && loopback) {
      return origin;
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

export async function handleOwnerNotes(input: HandleOwnerNotesInput): Promise<HandleOwnerNotesResponse> {
  const rawHost = input.host ?? "";
  const host = rawHost.split(":")[0].trim().toLowerCase();
  const isLoopback = host === "127.0.0.1" || host === "localhost";
  if (!isLoopback) {
    return {
      status: 403,
      body: {
        notes: [],
      },
    };
  }

  const safeNotes: OwnerNote[] = (input.notes || []).map((n) => ({
    self_name: n.self_name,
    turns_seen: n.turns_seen,
    action: n.action,
    block_reason: n.block_reason ?? null,
  }));

  return {
    status: 200,
    body: {
      notes: safeNotes,
    },
  };
}

export async function readOwnerNotesFile(filePath: string): Promise<OwnerNote[]> {
  if (!existsSync(filePath)) {
    return [];
  }
  try {
    const content = await readFile(filePath, "utf8");
    const lines = content.split("\n").map((s) => s.trim()).filter(Boolean);
    const notes: OwnerNote[] = [];
    for (const line of lines) {
      try {
        const item = JSON.parse(line);
        notes.push(item);
      } catch {
        // ignore malformed lines
      }
    }
    return notes;
  } catch {
    return [];
  }
}
