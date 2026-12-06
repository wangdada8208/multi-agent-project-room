import { ConfigWriteError } from "./types.ts";

type Line = { start: number; end: number; text: string; blank: boolean; comment: boolean };
function linesOf(text: string): Line[] {
  const out: Line[] = [];
  let pos = 0;
  while (pos < text.length) {
    const start = pos;
    while (pos < text.length && text[pos] !== "\n" && text[pos] !== "\r") pos++;
    const contentEnd = pos;
    if (text[pos] === "\r" && text[pos + 1] === "\n") pos += 2;
    else if (pos < text.length) pos++;
    const raw = text.slice(start, contentEnd);
    const trim = raw.trim();
    out.push({ start, end: pos, text: raw, blank: trim === "", comment: trim.startsWith("#") });
  }
  return out;
}
const structural = (line: Line) => !line.blank && !line.comment;
function headerOf(line: Line): { name: string; array: boolean } | null {
  const t = line.text.trim();
  const m = /^(\[\[?)([A-Za-z0-9_.-]+)(\]\]?)(?:\s*#.*)?$/.exec(t);
  if (!m) return null;
  const array = m[1] === "[[";
  if ((array && m[3] !== "]]") || (!array && m[3] !== "]")) throw new ConfigWriteError("invalid_toml");
  return { name: m[2], array };
}
function validate(text: string): Line[] {
  const lines = linesOf(text);
  const tables = new Set<string>();
  let keys = new Set<string>();
  for (const line of lines) {
    if (!structural(line)) continue;
    const header = headerOf(line);
    if (header) {
      if (!header.array) {
        if (tables.has(header.name)) throw new ConfigWriteError("duplicate_toml_table");
        tables.add(header.name);
      }
      keys = new Set();
      continue;
    }
    const key = /^[ \t]*([A-Za-z0-9_-]+)\s*=/.exec(line.text)?.[1];
    if (!key) throw new ConfigWriteError("invalid_toml");
    if (keys.has(key)) throw new ConfigWriteError("duplicate_toml_key");
    keys.add(key);
  }
  return lines;
}
function eolOf(text: string): string { return text.includes("\r\n") ? "\r\n" : "\n"; }
function findTable(lines: Line[], name: string, arrayEntryName: string | null): { start: number; end: number }[] {
  const found: { start: number; end: number }[] = [];
  for (let i = 0; i < lines.length; i++) {
    const h = headerOf(lines[i]);
    if (!h || h.name !== name) continue;
    let end = lines.length;
    let body = "";
    for (let j = i + 1; j < lines.length; j++) {
      if (structural(lines[j]) && headerOf(lines[j])) { end = j; break; }
      body += lines[j].text + "\n";
    }
    if (arrayEntryName !== null && !new RegExp(`^name\\s*=\\s*"${arrayEntryName}"\\s*(?:#.*)?$`, "m").test(body)) continue;
    found.push({ start: i, end });
  }
  return found;
}
function checked(text: string): string { validate(text); return text; }
function appendBlock(current: string, block: string, eol: string): string {
  const sep = current && !current.endsWith("\n") && !current.endsWith("\r") ? eol : "";
  const gap = current && (current.endsWith("\n\n") || current.endsWith("\r\n\r\n")) ? "" : current ? eol : "";
  return current + sep + gap + block;
}

export function upsertTomlServer(current: string | null, style: "codex-table" | "zeroclaw-array", serverName: string, fields: readonly string[]): string {
  if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError("invalid_server_name");
  const eol = current ? eolOf(current) : "\n";
  const header = style === "codex-table" ? `[mcp_servers.${serverName}]` : "[[mcp.servers]]";
  const block = header + eol + fields.join(eol) + eol;
  if (!current || current.trim() === "") return checked(block);
  const lines = validate(current);
  const tableName = style === "codex-table" ? `mcp_servers.${serverName}` : "mcp.servers";
  const found = findTable(lines, tableName, style === "zeroclaw-array" ? serverName : null);
  if (found.length > 1) throw new ConfigWriteError("duplicate_toml_table");
  if (found.length) {
    const range = found[0];
    return checked(current.slice(0, lines[range.start].start) + block + current.slice((range.end < lines.length ? lines[range.end].start : current.length)));
  }
  return checked(appendBlock(current, block, eol));
}

export function removeTomlServer(current: string | null, style: "codex-table" | "zeroclaw-array", serverName: string): string {
  if (!current) return "";
  const lines = validate(current);
  const tableName = style === "codex-table" ? `mcp_servers.${serverName}` : "mcp.servers";
  const found = findTable(lines, tableName, style === "zeroclaw-array" ? serverName : null);
  if (found.length > 1) throw new ConfigWriteError("duplicate_toml_table");
  if (!found.length) return current;
  const range = found[0];
  return checked(current.slice(0, lines[range.start].start) + current.slice((range.end < lines.length ? lines[range.end].start : current.length)));
}

export function tomlHasManagedServer(current: string | null, style: "codex-table" | "zeroclaw-array"): boolean {
  if (!current) return false;
  try {
    validate(current);
    return style === "codex-table" ? /^\[mcp_servers\.parlor-[A-Za-z0-9_-]+\]\s*(?:#.*)?$/m.test(current) : /^name\s*=\s*"parlor-[A-Za-z0-9_-]+"\s*(?:#.*)?$/m.test(current);
  } catch { return false; }
}
