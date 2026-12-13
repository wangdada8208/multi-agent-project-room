import { isDateRange, MAX_BUSY_SLOTS, type DateRange, type FreeBusyPayload } from "./envelope.ts";
import { readStateFileNoFollow } from "./secureFile.ts";

export interface CalendarEvent {
  start: string;
  end: string;
  title?: string;
  notes?: string;
  attendees?: string[];
}

const DAY_MS = 24 * 60 * 60 * 1000;
const MAX_CALENDAR_FILE_BYTES = 1024 * 1024;

export async function loadCalendar(file: string): Promise<CalendarEvent[]> {
  const text = await readStateFileNoFollow(file, "calendar", MAX_CALENDAR_FILE_BYTES);
  if (text === null) return [];
  const raw = JSON.parse(text);
  if (!Array.isArray(raw)) throw new Error("calendar file must be a JSON array");
  return raw.filter(
    (e: any): e is CalendarEvent =>
      e &&
      typeof e.start === "string" && typeof e.end === "string"
  );
}

export function freeBusy(events: CalendarEvent[], range: DateRange): FreeBusyPayload {
  if (!Array.isArray(events)) throw new Error("invalid_calendar_events");
  if (!isDateRange(range)) throw new Error("invalid_calendar_range");
  const from = Date.parse(`${range.date_from}T00:00:00Z`);
  const to = Date.parse(`${range.date_to}T00:00:00Z`) + DAY_MS;
  const overlapping = events
    .filter((e): e is CalendarEvent => Boolean(e) && typeof e.start === "string" && typeof e.end === "string")
    .map((e) => ({ s: Date.parse(e.start), e: Date.parse(e.end) }))
    .filter((x) => Number.isFinite(x.s) && Number.isFinite(x.e) && x.s < to && x.e > from)
    .filter((x) => x.s < x.e);
  if (overlapping.length > MAX_BUSY_SLOTS) throw new Error("calendar_busy_overflow");
  const busy = overlapping
    // Clamp to the approved window: the requester must not learn busy times
    // outside the range they were granted.
    .map((x) => ({ start: new Date(Math.max(x.s, from)).toISOString(), end: new Date(Math.min(x.e, to)).toISOString() }))
    .sort((a, b) => a.start.localeCompare(b.start));
  return {
    scope: "calendar.free_busy",
    date_from: range.date_from,
    date_to: range.date_to,
    busy,
  };
}
