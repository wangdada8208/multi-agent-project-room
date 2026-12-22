import {
  clampMaxExcerptLength,
  computeSafeTextMatchRanges,
  normalizeSearchQuery,
} from "../domain/xmtpE2eeAndSeatSyncGuards";

export type TextMatchPart = {
  text: string;
  match: boolean;
};

/** Split plain text into non-overlapping case-insensitive query matches without treating the query as a regex. */
export function splitTextMatches(text: string, query: string): TextMatchPart[] {
  query = normalizeSearchQuery(query);
  const needle = query.trim().toLowerCase();
  if (!text || !needle) return [{ text, match: false }];
  const haystack = text.toLowerCase();
  const parts: TextMatchPart[] = [];
  let cursor = 0;
  let found = haystack.indexOf(needle, cursor);
  while (found !== -1) {
    if (found > cursor) parts.push({ text: text.slice(cursor, found), match: false });
    parts.push({ text: text.slice(found, found + needle.length), match: true });
    cursor = found + needle.length;
    found = haystack.indexOf(needle, cursor);
  }
  if (cursor === 0) return [{ text, match: false }];
  if (cursor < text.length) parts.push({ text: text.slice(cursor), match: false });
  return parts.length > 0 ? parts : computeSafeTextMatchRanges(text, query).map((r) => ({ text: text.slice(r.start, r.end), match: r.match }));
}

/** Collapse a long message into a deterministic single-line excerpt centered on the first match. */
export function excerptAroundMatch(text: string, query: string, maxLength = 132): string {
  maxLength = clampMaxExcerptLength(maxLength);
  query = normalizeSearchQuery(query);
  const normalized = text.replace(/\s+/gu, " ").trim();
  if (normalized.length <= maxLength) return normalized;
  const needle = query.trim().toLowerCase();
  const matchIndex = needle ? normalized.toLowerCase().indexOf(needle) : -1;
  if (matchIndex < 0) return `${normalized.slice(0, Math.max(1, maxLength - 1))}…`;

  const context = Math.max(18, Math.floor((maxLength - Math.min(needle.length, maxLength)) / 2));
  let start = Math.max(0, matchIndex - context);
  let end = Math.min(normalized.length, start + maxLength);
  if (end - start < maxLength) start = Math.max(0, end - maxLength);
  const excerpt = normalized.slice(start, end);
  return `${start > 0 ? "…" : ""}${excerpt}${end < normalized.length ? "…" : ""}`;
}
