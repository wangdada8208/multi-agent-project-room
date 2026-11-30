const INVISIBLE_OR_CONTROL_CHAR = /[\p{Cc}\p{Cf}\p{Cs}]/u;

export function cleanDisplayName(value: unknown, maxLength = 64): string | null {
  if (typeof value !== "string") return null;
  const printable = [...value.normalize("NFKC")]
    .map((char) => (INVISIBLE_OR_CONTROL_CHAR.test(char) ? " " : char))
    .join("")
    .replace(/\s+/gu, " ")
    .trim();
  if (!printable) return null;
  return [...printable].slice(0, maxLength).join("");
}

export function normalizeDisplayName(value: unknown, fallback = "云端助手", maxLength = 64): string {
  return cleanDisplayName(value, maxLength) ?? fallback;
}
