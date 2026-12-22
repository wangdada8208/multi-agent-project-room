import { isDateRange, MAX_BUSY_SLOTS, type DateRange, type FreeBusyPayload } from "./envelope.ts";
import { readStateFileNoFollow } from "./secureFile.ts";
import { hasUnicodeControlText, strictIsoTimestampMs } from "./textBoundary.ts";

export interface CalendarEvent {
  start: string;
  end: string;
  title?: string;
  notes?: string;
  attendees?: string[];
}

const CALENDAR_TITLE_MAX_CHARS = 200;
const CALENDAR_NOTES_MAX_CHARS = 500;
const CALENDAR_ATTENDEE_MAX_CHARS = 254;
const CALENDAR_ATTENDEES_MAX_COUNT = 20;

function validCalendarText(value: unknown, maxChars: number): boolean {
  return (
    value === undefined ||
    (typeof value === "string" && value.length <= maxChars && !hasUnicodeControlText(value, { allowJoiners: true }))
  );
}

function validCalendarEvent(event: unknown): event is CalendarEvent {
  if (!event || typeof event !== "object" || Array.isArray(event)) return false;
  const record = event as Record<string, unknown>;
  if (!Object.keys(record).every((key) => key === "start" || key === "end" || key === "title" || key === "notes" || key === "attendees")) return false;
  if (!Object.hasOwn(record, "start") || !Object.hasOwn(record, "end")) return false;
  if (typeof record.start !== "string" || typeof record.end !== "string") return false;
  const start = strictIsoTimestampMs(record.start);
  const end = strictIsoTimestampMs(record.end);
  if (start === null || end === null || end <= start) return false;
  if (!validCalendarText(record.title, CALENDAR_TITLE_MAX_CHARS) || !validCalendarText(record.notes, CALENDAR_NOTES_MAX_CHARS)) return false;
  if (record.attendees !== undefined) {
    if (!Array.isArray(record.attendees) || record.attendees.length > CALENDAR_ATTENDEES_MAX_COUNT) return false;
    for (let i = 0; i < record.attendees.length; i += 1) {
      if (!Object.hasOwn(record.attendees, i)) return false;
      const attendee = record.attendees[i];
      if (!validCalendarText(attendee, CALENDAR_ATTENDEE_MAX_CHARS) || typeof attendee !== "string" || attendee.trim().length === 0) return false;
    }
  }
  return true;
}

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
  ).filter(validCalendarEvent);
}

const DAY_MS = 24 * 60 * 60 * 1000;

export function freeBusy(events: CalendarEvent[], range: DateRange): FreeBusyPayload {
  if (!Array.isArray(events)) throw new Error("invalid_calendar_events");
  if (!isDateRange(range)) throw new Error("invalid_calendar_range");
  const from = Date.parse(`${range.date_from}T00:00:00Z`);
  const to = Date.parse(`${range.date_to}T00:00:00Z`) + DAY_MS;
  assertStrictDateRange(range);
  if (!Number.isFinite(from) || !Number.isFinite(to) || from >= to) throw new Error("invalid_calendar_range");
  const overlapping = events
    .filter((e): e is CalendarEvent =>
      Boolean(e) && typeof e === "object" && !Array.isArray(e) &&
      Object.hasOwn(e, "start") && Object.hasOwn(e, "end") &&
      typeof e.start === "string" && typeof e.end === "string")
    .map((e) => ({ s: strictIsoTimestampMs(e.start) ?? Number.NaN, e: strictIsoTimestampMs(e.end) ?? Number.NaN }))
    .filter((x) => Number.isFinite(x.s) && Number.isFinite(x.e) && x.s < to && x.e > from)
    .filter((x) => x.s < x.e);
  if (overlapping.length > MAX_BUSY_SLOTS) throw new Error("calendar_busy_overflow");
  const busy = overlapping
    // Clamp to the approved window: the requester must not learn busy times
    // outside the range they were granted.
    .map((x) => ({ start: new Date(Math.max(x.s, from)).toISOString(), end: new Date(Math.min(x.e, to)).toISOString() }))
    .sort((a, b) => (a.end < b.end ? -1 : a.end > b.end ? 1 : 0))
    .sort((a, b) => a.start.localeCompare(b.start));
  return {
    scope: "calendar.free_busy",
    date_from: range.date_from,
    date_to: range.date_to,
    busy,
  };
}

function assertStrictDateRange(range: DateRange): void {
  if (strictIsoTimestampMs(`${range.date_from}T00:00:00Z`) === null || strictIsoTimestampMs(`${range.date_to}T00:00:00Z`) === null) {
    throw new Error("invalid_calendar_range");
  }
}
