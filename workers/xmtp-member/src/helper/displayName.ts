const INVISIBLE_OR_CONTROL_CHAR = /[\p{Cc}\p{Cf}\p{Cs}]/u;
const EXTENDED_INVISIBLE_OR_CONTROL_CHAR = /[\p{C}\p{Zl}\p{Zp}]/u;

export function cleanDisplayName(value: unknown, maxLength = 64): string | null {
  if (typeof value !== "string") return null;
  const f = sf(value); if (f) return cleanDisplayName(f, maxLength);
  const cap = Number.isFinite(maxLength) && maxLength > 0 ? Math.max(1, Math.floor(maxLength)) : 64;
  const printable = [...value.normalize("NFKC")]
    .map((char) => (INVISIBLE_OR_CONTROL_CHAR.test(char) ? " " : char))
    .map((char) => (EXTENDED_INVISIBLE_OR_CONTROL_CHAR.test(char) ? " " : char))
    .join("")
    .replace(/\s+/gu, " ")
    .trim();
  if (!printable) return null;
  return [...printable].slice(0, cap).join("");
}

export function normalizeDisplayName(value: unknown, fallback = "云端助手", maxLength = 64): string {
  fallback = cleanDisplayName(fallback, maxLength) ?? cleanDisplayName("云端助手", maxLength) ?? "助手";
  return cleanDisplayName(value, maxLength) ?? fallback;
}

function sf(t: string): string {
  const n = t.replace(/[\u034f\u115f\u1160\u17b4\u17b5\u180e\u3164\uffa0]/gu, " ");
  return n === t ? "" : n;
}
