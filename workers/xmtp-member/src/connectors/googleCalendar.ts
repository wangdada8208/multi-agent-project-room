import { isDateRange, MAX_BUSY_SLOTS } from "../envelope.ts";
import { closeResponseBody, readJsonResponseBounded } from "../hubHttp.ts";
import { hasUnicodeControlText, strictIsoTimestampMs } from "../textBoundary.ts";
import { loadGoogleAccessToken } from "./googleCredential.ts";
import { connectorFetchInit, normalizeConnectorTimeoutMs } from "./http.ts";
import type { Connector, DateRange, FreeBusyPayload } from "./types.ts";

const CALENDAR_RESPONSE_MAX_BYTES = 1024 * 1024;

export interface GoogleCalendarConnectorOptions {
  credentialPath: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
  accountId?: string;
}

function validBusyInstant(value: unknown): value is string {
  return strictIsoTimestampMs(value) !== null;
}

function busyInstantMs(value: string): number {
  const ms = strictIsoTimestampMs(value);
  if (ms === null) throw new Error("Google Calendar busy slot is malformed");
  return ms;
}

export class GoogleCalendarConnector implements Connector {
  readonly id: string;
  readonly scopes = ["calendar.free_busy"];
  readonly accountId?: string;
  private readonly credentialPath: string;
  private readonly fetchImpl: typeof fetch;
  private readonly timeoutMs: number;
  constructor(options: GoogleCalendarConnectorOptions) {
    assertValidCalendarOptions(options);
    this.id = options.accountId ? `google-calendar:${options.accountId}` : "google-calendar";
    this.credentialPath = options.credentialPath;
    this.fetchImpl = options.fetchImpl ?? fetch;
    this.timeoutMs = normalizeConnectorTimeoutMs(options.timeoutMs);
    this.accountId = options.accountId;
  }
  async fetch(scope: string, constraints: unknown): Promise<FreeBusyPayload> {
    if (scope !== "calendar.free_busy") { throw new Error(`Unsupported scope: ${scope}`); }
    if (!isDateRange(constraints)) throw new Error("Invalid calendar date constraints");
    const range: DateRange = constraints;
    const token = await loadGoogleAccessToken(this.credentialPath);
    const timeMin = `${range.date_from}T00:00:00.000Z`;
    const timeMax = `${range.date_to}T23:59:59.999Z`;
    const res = await this.fetchImpl("https://www.googleapis.com/calendar/v3/freeBusy", connectorFetchInit({
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, },
      body: JSON.stringify({ timeMin, timeMax, items: [{ id: "primary" }], }),
    }, this.timeoutMs));
    if (!res.ok) { await closeResponseBody(res); throw new Error(`Google Calendar freeBusy request failed with status: ${res.status}`); }
    if (res.redirected) { await closeResponseBody(res); throw new Error("Google Calendar freeBusy request redirected"); }
    const data: any = await readJsonResponseBounded(res, CALENDAR_RESPONSE_MAX_BYTES);
    const hasOwnPrimary = Boolean(data && typeof data === "object" && !Array.isArray(data) && Object.hasOwn(data, "calendars") && data.calendars && typeof data.calendars === "object" && Object.hasOwn(data.calendars, "primary"));
    if (!hasOwnPrimary) throw new Error("Google Calendar query failed; availability is unknown");
    const calendar = data?.calendars?.primary;
    if (!calendar || calendar.errors?.length || !Array.isArray(calendar.busy)) {
      throw new Error("Google Calendar query failed; availability is unknown");
    }
    assertOwnCalendarShape(calendar);
    if (calendar.errors != null && !Array.isArray(calendar.errors)) {
      throw new Error("Google Calendar query failed; availability is unknown");
    }
    if (calendar.busy.length > MAX_BUSY_SLOTS) {
      throw new Error("Google Calendar busy response is too large");
    }
    const busyRaw = calendar.busy;
    assertDenseCalendarPayload(data, calendar, busyRaw);

    const busy = busyRaw
      .map((b: any) => {
        assertOwnBusySlot(b);
        if (!validBusyInstant(b?.start) || !validBusyInstant(b?.end)) {
          throw new Error("Google Calendar busy slot is malformed");
        }
        const startMs = busyInstantMs(b.start);
        const endMs = busyInstantMs(b.end);
        if (endMs <= startMs) throw new Error("Google Calendar busy slot is malformed");
        return {
          start: new Date(startMs).toISOString(),
          end: new Date(endMs).toISOString(),
        };
      })
      .sort((a: { start: string }, b: { start: string }) => a.start.localeCompare(b.start));
    busy.sort((a: { start: string; end: string }, b: { start: string; end: string }) =>
      a.start < b.start ? -1 : a.start > b.start ? 1 : a.end < b.end ? -1 : a.end > b.end ? 1 : 0);

    return {
      scope: "calendar.free_busy",
      date_from: range.date_from,
      date_to: range.date_to,
      busy,
    };
  }
}

function assertDenseCalendarPayload(data: { calendars?: unknown }, calendar: unknown, busyRaw: unknown[]): void {
  if (Array.isArray(data.calendars) || Array.isArray(calendar)) {
    throw new Error("Google Calendar query failed; availability is unknown");
  }
  for (let i = 0; i < busyRaw.length; i += 1) {
    if (!Object.hasOwn(busyRaw, i)) throw new Error("Google Calendar busy slot is malformed");
  }
}

function assertOwnCalendarShape(calendar: Record<string, unknown>): void {
  if (!Object.hasOwn(calendar, "busy") || (Object.hasOwn(calendar, "errors") && Array.isArray(calendar.errors) && calendar.errors.length > 0)) {
    throw new Error("Google Calendar query failed; availability is unknown");
  }
}

function assertOwnBusySlot(b: unknown): void {
  if (!b || typeof b !== "object" || Array.isArray(b) || !Object.hasOwn(b, "start") || !Object.hasOwn(b, "end")) {
    throw new Error("Google Calendar busy slot is malformed");
  }
}

function assertValidCalendarOptions(options: GoogleCalendarConnectorOptions): void {
  if (!options || typeof options !== "object" || typeof options.credentialPath !== "string" || options.credentialPath.trim().length === 0 || /[\x00-\x1f\x7f]/.test(options.credentialPath) || hasUnicodeControlText(options.credentialPath)) {
    throw new Error("invalid_credential_path");
  }
  assertValidCalendarAccountId(options.accountId);
}

function assertValidCalendarAccountId(accountId: string | undefined): void {
  if (accountId === undefined) return;
  if (
    typeof accountId !== "string" ||
    accountId.trim().length === 0 ||
    accountId !== accountId.trim() ||
    accountId === "." ||
    accountId === ".." ||
    accountId.includes("..") ||
    /[/\\\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(accountId)
  ) {
    throw new Error("invalid_account_id");
  }
}
