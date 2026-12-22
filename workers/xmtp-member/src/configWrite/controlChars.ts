const CONFIG_CONTROL_CHARS = /[\p{Cc}\p{Cs}]/u;
const CONFIG_INVISIBLE_FORMAT_OR_SEPARATOR_CHARS = /[\p{Cf}\p{Zl}\p{Zp}]/u;
const CONFIG_HIDDEN_FILLER_CHARS = /[\u034f\u115f\u1160\u17b4\u17b5\u3164\uffa0]/;

/** JSON/YAML/TOML 的换行与制表符是结构空白；其余 Unicode 控制、隐形格式字符、不可见填充符与孤立代理一律拒绝。 */
export function hasConfigControlChars(text: string): boolean {
  if (typeof text !== "string") return true;
  for (const ch of text) {
    if (ch === "\t" || ch === "\n" || ch === "\r") continue;
    if (CONFIG_CONTROL_CHARS.test(ch)) return true;
    if (CONFIG_INVISIBLE_FORMAT_OR_SEPARATOR_CHARS.test(ch)) return true;
    if (CONFIG_HIDDEN_FILLER_CHARS.test(ch)) return true;
  }
  return false;
}
