/** Shared Unicode text-boundary helpers for identifiers and operator-facing output. */

const CONTROL_OR_SEPARATOR_RE = /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u;
const MEANINGFUL_JOINERS = new Set(["\u200c", "\u200d"]);

/**
 * True for Unicode control, invisible-format, lone-surrogate, or line/paragraph-separator text.
 * ZWNJ/ZWJ can optionally be allowed because they carry meaning in emoji and some writing systems.
 */
export function hasUnicodeControlText(value: string, options: { allowJoiners?: boolean } = {}): boolean {
  if (typeof value !== "string") return true;
  options = safeJoinerOpts(options);
  for (const char of value) {
    if (!CONTROL_OR_SEPARATOR_RE.test(char)) continue;
    if (options.allowJoiners && MEANINGFUL_JOINERS.has(char)) continue;
    return true;
  }
  return false;
}

function safeJoinerOpts(options: unknown): { allowJoiners?: boolean } {
  return options && typeof options === "object" ? (options as { allowJoiners?: boolean }) : {};
}

export function hasInvisibleUnicodeControlText(value: string, options: { allowJoiners?: boolean } = {}): boolean {
  if (typeof value !== "string") return true;
  return hasUnicodeControlText(value.replace(/[\t\n\r]/g, ""), options);
}

/** Characters that can hide or split an identifier without a visible delimiter. */
export const HIDDEN_IDENTIFIER_RE = /[\p{Default_Ignorable_Code_Point}\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u;

/** Remove unsafe Unicode control text while optionally preserving meaningful ZWNJ/ZWJ joiners. */
export function stripUnicodeControlText(value: string, options: { allowJoiners?: boolean } = {}): string {
  if (typeof value !== "string") return "";
  options = options && typeof options === "object" ? options : {};
  let out = "";
  for (const char of value) {
    if (CONTROL_OR_SEPARATOR_RE.test(char) && !(options.allowJoiners && MEANINGFUL_JOINERS.has(char))) continue;
    out += char;
  }
  return out;
}

/** Remove hidden Unicode control text while preserving ordinary tab/newline whitespace. */
export function stripInvisibleUnicodeControlText(value: string, options: { allowJoiners?: boolean } = {}): string {
  if (typeof value !== "string") return "";
  options = options && typeof options === "object" ? options : {};
  let out = "";
  for (const char of value) {
    if (
      CONTROL_OR_SEPARATOR_RE.test(char) &&
      char !== "\t" && char !== "\n" && char !== "\r" &&
      !(options.allowJoiners && MEANINGFUL_JOINERS.has(char))
    ) continue;
    out += char;
  }
  return out;
}

/** UTF-16 length cap that never leaves half of a surrogate pair behind. */
export function truncateUtf16PreserveSurrogate(value: string, maxLength: number): string {
  if (typeof value !== "string") throw new Error("invalid_text_truncation_value");
  if (!Number.isSafeInteger(maxLength)) throw new Error("invalid_text_truncation_limit");
  if (!Number.isInteger(maxLength) || maxLength < 0) throw new Error("invalid_text_truncation_limit");
  if (value.length <= maxLength) return value;
  const cut = value.slice(0, maxLength);
  return /[\uD800-\uDBFF]$/.test(cut) ? cut.slice(0, -1) : cut;
}

const PRINTABLE_ASCII_TEXT_RE = /^[\x21-\x7E]+$/;

/** True only for non-empty printable ASCII without whitespace or Unicode; suitable for bearer tokens. */
export function isPrintableAsciiText(value: unknown, maxLength = 2048): value is string {
  if (!Number.isSafeInteger(maxLength) || maxLength < 0) return false;
  return typeof value === "string" && value.length <= maxLength && PRINTABLE_ASCII_TEXT_RE.test(value);
}

const ISO_TIMESTAMP_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$/;

/** Strict RFC3339/ISO timestamp parser: rejects impossible calendar dates instead of Date.parse rollover. */
export function strictIsoTimestampMs(value: unknown): number | null {
  if (typeof value !== "string" || value.length > 64) return null;
  const match = ISO_TIMESTAMP_RE.exec(value);
  if (!match) return null;
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map(Number);
  if (hour > 23 || minute > 59 || second > 59) return null;
  const zone = match[7];
  if (zone !== "Z") {
    const [zoneHour, zoneMinute] = zone.slice(1).split(":").map(Number);
    if (zoneHour > 23 || zoneMinute > 59) return null;
  }
  const calendar = new Date(Date.UTC(year, month - 1, day));
  calendar.setUTCFullYear(year);
  if (calendar.getUTCFullYear() !== year || calendar.getUTCMonth() !== month - 1 || calendar.getUTCDate() !== day) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}
