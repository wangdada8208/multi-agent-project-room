const INVISIBLE_OR_CONTROL_CHAR = /[\p{Cc}\p{Cf}\p{Cs}]/u;
const EXTENDED_INVISIBLE_OR_CONTROL_CHAR = /[\p{C}\p{Zl}\p{Zp}]/u;

export function cleanDisplayName(value: unknown, maxLength = 64): string | null {
  if (typeof value !== "string") return null;
  // 界限归一化：NaN/≤0 上限此前经 slice 语义回空串或丢尾字符，破坏「非 null 必非空」不变量。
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
