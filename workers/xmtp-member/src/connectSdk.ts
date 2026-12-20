import { hasUnicodeControlText, HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";

export function validConnectRedirect(raw: unknown): boolean {
  if (raw === undefined || raw === "") return true;
  if (typeof raw !== "string" || raw.length > 2048 || raw !== raw.trim() || hasUnicodeControlText(raw)) return false;
  if (HIDDEN_IDENTIFIER_RE.test(raw)) return false;
  if (!/^https?:\/\/[^/\\@?#\s]+(?:[/?]|$)/i.test(raw) || /[#\\\s]/u.test(raw)) return false;
  try {
    const url = new URL(raw);
    if (url.port === "0") return false;
    return !url.username && !url.password && !url.hash &&
      (url.protocol === "https:" || (url.protocol === "http:" &&
       ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)));
  } catch { return false; }
}
