import { freeBusy, loadCalendar } from "../calendar.ts";
import { isDateRange } from "../envelope.ts";
import { hasUnicodeControlText } from "../textBoundary.ts";
import type { Connector, DateRange } from "./types.ts";

const ALLOWED_CONSTRAINT_KEYS = new Set(["date_from", "date_to", "query"]);

export class LocalCalendarConnector implements Connector {
  readonly id = "local-calendar";
  readonly scopes = ["calendar.free_busy"];
  private readonly file: string;

  constructor(calendarFile: string) {
    if (typeof calendarFile !== "string" || calendarFile.trim().length === 0 || hasUnicodeControlText(calendarFile)) {
      throw new Error("Invalid calendar file path");
    }
    this.file = calendarFile;
  }

  async fetch(scope: string, constraints: unknown): Promise<unknown> {
    if (scope !== "calendar.free_busy") {
      throw new Error(`Unsupported scope: ${scope}`);
    }
    if (
      !constraints ||
      typeof constraints !== "object" ||
      Array.isArray(constraints) ||
      (Object.getPrototypeOf(constraints) !== Object.prototype && Object.getPrototypeOf(constraints) !== null) ||
      !Object.keys(constraints).every((key) => ALLOWED_CONSTRAINT_KEYS.has(key)) ||
      !isDateRange(constraints)
    ) {
      throw new Error("Invalid calendar date constraints");
    }
    if (Object.hasOwn(constraints, "query")) {
      const q = (constraints as unknown as Record<string, unknown>).query;
      if (q !== undefined && (typeof q !== "string" || q.length > 200 || hasUnicodeControlText(q))) {
        throw new Error("Invalid calendar date constraints");
      }
    }
    const events = await loadCalendar(this.file);
    return freeBusy(events, constraints as DateRange);
  }
}
