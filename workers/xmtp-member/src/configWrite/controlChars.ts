const CONFIG_CONTROL_CHARS = /[\p{Cc}\p{Cs}]/u;

/** JSON/YAML/TOML 的换行与制表符是结构空白；其余 Unicode 控制字符与孤立代理一律拒绝。 */
export function hasConfigControlChars(text: string): boolean {
  for (const ch of text) {
    if (ch === "\t" || ch === "\n" || ch === "\r") continue;
    if (CONFIG_CONTROL_CHARS.test(ch)) return true;
  }
  return false;
}
