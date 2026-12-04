import { isRecord } from "./io";

export function roomPageUrl(path: string, cursor: string | undefined): string {
  return cursor ? `${path}?cursor=${encodeURIComponent(cursor)}` : path;
}

export function nextRoomCursor(page: unknown, seen: Set<string>): string | undefined {
  if (!isRecord(page) || page.has_more !== true) return undefined;
  const next = page.next_cursor;
  if (typeof next !== "string" || !next || seen.has(next)) {
    throw new Error("Invalid room page cursor");
  }
  seen.add(next);
  return next;
}
