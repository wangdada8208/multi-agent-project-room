import { redactSensitiveText } from "../diagnostics.ts";

const MAX_ERROR_MESSAGE_CHARS = 240;

export function boundedHttpErrorStatus(status: unknown, options: { allowZero?: boolean } = {}): number {
  if (options.allowZero) {
    return Number.isSafeInteger(status) && (status as number) >= 0 && (status as number) <= 599 ? status as number : 0;
  }
  return Number.isSafeInteger(status) && (status as number) >= 400 && (status as number) <= 599 ? status as number : 500;
}

export function boundedHttpErrorMessage(message: unknown, fallback: string): string {
  const raw = typeof message === "string" && message.trim() ? message : fallback;
  const cleaned = redactSensitiveText(raw).replace(/[\p{C}\p{Zl}\p{Zp}]+/gu, " ").replace(/\s+/gu, " ").trim();
  const bounded = [...cleaned].slice(0, MAX_ERROR_MESSAGE_CHARS).join("");
  return bounded || fallback;
}

const INVISIBLE_FORMAT_RE = /\p{Cf}/u;
const CONTROL_OR_SEPARATOR_RE = /[\p{C}\p{Zl}\p{Zp}]+/gu;
const PEM_KEY_BLOCK_RE = /-----BEGIN [A-Z0-9_ -]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9_ -]*PRIVATE KEY-----|$)/gi;

function countRedactions(value: string): number {
  return value.match(/\[redacted[^\]]*\]/gi)?.length ?? 0;
}

function sanitizeErrorSegment(segment: string): string {
  if (!INVISIBLE_FORMAT_RE.test(segment)) return segment;
  const spaced = redactSensitiveText(segment.replace(CONTROL_OR_SEPARATOR_RE, " "));
  const joined = redactSensitiveText(segment.replace(/\p{Cf}+/gu, ""));
  const spacedCount = countRedactions(spaced);
  const joinedCount = countRedactions(joined);
  if (joinedCount > spacedCount) return joined;
  if (spacedCount > joinedCount) return spaced;
  return joined.length < spaced.length ? joined : spaced;
}

function sanitizeErrorText(text: string): string {
  const withoutPem = text.replace(PEM_KEY_BLOCK_RE, "[redacted-private-key-pem]");
  const segmentPass = INVISIBLE_FORMAT_RE.test(withoutPem)
    ? withoutPem
      .split(/(\s+)/)
      .map((part) => (/\s/.test(part) ? part : sanitizeErrorSegment(part)))
      .join("")
    : withoutPem;
  const finalPass = redactSensitiveText(segmentPass)
    .replace(CONTROL_OR_SEPARATOR_RE, " ")
    .replace(/\s+/gu, " ")
    .trim();
  return [...finalPass].slice(0, MAX_ERROR_MESSAGE_CHARS).join("");
}

/**
 * Hardened error message sanitizer that closes invisible-separator bypasses
 * (e.g. Bearer/sk- split by U+200B/bidi format characters) and sanitizes fallbacks.
 */
export function sanitizeHttpErrorMessage(message: unknown, fallback: string): string {
  const safeFallback = typeof fallback === "string" && fallback.trim() ? sanitizeErrorText(fallback) || "error" : "error";
  if (typeof message !== "string" || !message.trim()) return safeFallback;
  return sanitizeErrorText(message) || safeFallback;
}
