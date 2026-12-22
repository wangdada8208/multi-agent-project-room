import { hasConfigControlChars } from "./controlChars.ts";
import { ConfigWriteError } from "./types.ts";

type Line = { start: number; end: number; text: string; blank: boolean; comment: boolean };
type Marker = { phase: "begin" | "end"; name: string };
type MarkedRange = { start: number; end: number };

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

function markerOf(line: Line): Marker | "malformed" | null {
  const text = line.text.trim();
  if (!text.startsWith("# mapr-managed-")) return null;
  let match = /^# mapr-managed-begin ([A-Za-z0-9_-]+)$/.exec(text);
  if (match) return { phase: "begin", name: match[1] };
  match = /^# mapr-managed-end ([A-Za-z0-9_-]+)$/.exec(text);
  if (match) return { phase: "end", name: match[1] };
  return "malformed";
}

function validateMarkers(lines: readonly Line[]): void {
  const stack: Marker[] = [];
  for (const line of lines) {
    const marker = markerOf(line);
    if (!marker) continue;
    if (marker === "malformed") throw new ConfigWriteError("ambiguous_managed_markers");
    if (marker.phase === "begin") stack.push(marker);
    else {
      const open = stack.pop();
      if (!open || open.name !== marker.name) throw new ConfigWriteError("ambiguous_managed_markers");
    }
  }
  if (stack.length) throw new ConfigWriteError("ambiguous_managed_markers");
}

function headerOf(line: Line): { name: string; array: boolean } | null {
  const t = line.text.trim();
  const m = /^(\[\[?)([A-Za-z0-9_.-]+)(\]\]?)(?:\s*#.*)?$/.exec(t);
  if (!m) return null;
  const array = m[1] === "[[";
  if ((array && m[3] !== "]]") || (!array && m[3] !== "]")) throw new ConfigWriteError("invalid_toml");
  chkHdr(m[2]);
  return { name: m[2], array };
}

function validateValueShape(line: string): void {
  const value = (/^[ \t]*[A-Za-z0-9_-]+\s*=\s*(.*)$/.exec(line)?.[1] ?? "").trim();
  if (!value) throw new ConfigWriteError("invalid_toml");
  if (!/^[0-9+\-[{"'tfni]/.test(value)) throw new ConfigWriteError("invalid_toml");
  chkLit(value);
  let quote: '"' | "'" | null = null;
  let escaped = false;
  let squareDepth = 0;
  let curlyDepth = 0;
  let expectEnd = false;
  for (const ch of value) {
    if (quote === '"') {
      if (escaped) escaped = false;
      else if (ch === "\\") escaped = true;
      else if (ch === '"') { quote = null; if (squareDepth === 0 && curlyDepth === 0) expectEnd = true; }
      continue;
    }
    if (quote === "'") {
      if (ch === "'") { quote = null; if (squareDepth === 0 && curlyDepth === 0) expectEnd = true; }
      continue;
    }
    if (ch === "#") break;
    if (expectEnd) { if (ch === " " || ch === "\t") continue; throw new ConfigWriteError("invalid_toml"); }
    if (ch === '"' || ch === "'") { quote = ch; continue; }
    if (ch === "[") squareDepth += 1;
    else if (ch === "]") {
      squareDepth -= 1; if (squareDepth < 0) throw new ConfigWriteError("invalid_toml");
      if (squareDepth === 0 && curlyDepth === 0) expectEnd = true;
    } else if (ch === "{") curlyDepth += 1;
    else if (ch === "}") {
      curlyDepth -= 1; if (curlyDepth < 0) throw new ConfigWriteError("invalid_toml");
      if (squareDepth === 0 && curlyDepth === 0) expectEnd = true;
    }
  }
  if (quote || escaped || squareDepth !== 0 || curlyDepth !== 0) throw new ConfigWriteError("invalid_toml");
}

function validate(text: string): Line[] {
  if (text.length > 0 && !text.endsWith("\n") && !text.endsWith("\r")) throw new ConfigWriteError("toml_missing_final_newline");
  const lines = linesOf(text);
  validateMarkers(lines);
  let keys = new Set<string>();
  const tables = new Map<string, "table" | "array">();
  for (const line of lines) {
    if (/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(line.text) || hasConfigControlChars(line.text)) throw new ConfigWriteError("invalid_toml_control");
    if (!structural(line)) continue;
    const header = headerOf(line);
    if (header) {
      const prior = tables.get(header.name);
      if (header.array) {
        if (prior === "table") throw new ConfigWriteError("duplicate_toml_table");
        tables.set(header.name, "array");
      } else {
        if (prior) throw new ConfigWriteError("duplicate_toml_table");
        tables.set(header.name, "table");
      }
      keys = new Set();
      continue;
    }
    const key = /^[ \t]*([A-Za-z0-9_-]+)\s*=/.exec(line.text)?.[1];
    if (!key) throw new ConfigWriteError("invalid_toml");
    validateValueShape(line.text);
    if (keys.has(key)) throw new ConfigWriteError("duplicate_toml_key");
    keys.add(key);
  }
  return lines;
}

function validateFields(fields: readonly string[]): void {
  for (const field of fields) {
    if (/[\x00-\x1f\x7f]/.test(field) || hasConfigControlChars(field)) throw new ConfigWriteError("toml_field_injection");
    try {
      validateValueShape(field);
    } catch {
      throw new ConfigWriteError("toml_field_injection");
    }
  }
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
    if (arrayEntryName !== null && !new RegExp(`^\\s*name\\s*=\\s*"${arrayEntryName}"\\s*(?:#.*)?$`, "m").test(body)) continue;
    while (end > i + 1 && !structural(lines[end - 1])) end -= 1;
    found.push({ start: i, end });
  }
  return found;
}

function markedRanges(lines: readonly Line[], serverName: string): MarkedRange[] {
  const out: MarkedRange[] = [];
  let open: number | null = null;
  for (let index = 0; index < lines.length; index += 1) {
    const marker = markerOf(lines[index]);
    if (!marker || marker === "malformed" || marker.name !== serverName) continue;
    if (marker.phase === "begin") open = index;
    else if (open !== null) {
      out.push({ start: open, end: index });
      open = null;
    }
  }
  if (out.length > 1) throw new ConfigWriteError("duplicate_toml_table");
  return out;
}

function serverBlock(style: "codex-table" | "zeroclaw-array", serverName: string, fields: readonly string[], eol: string): string {
  const header = style === "codex-table" ? `[mcp_servers.${serverName}]` : "[[mcp.servers]]";
  return [
    `# mapr-managed-begin ${serverName}`,
    header,
    ...fields,
    `# mapr-managed-end ${serverName}`,
  ].join(eol) + eol;
}

function checked(text: string): string { validate(text); return text; }

export function upsertTomlServer(current: string | null, style: "codex-table" | "zeroclaw-array", serverName: string, fields: readonly string[]): string {
  if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError("invalid_server_name");
  validateFields(fields);
  if (serverName.length > 128) throw new ConfigWriteError("invalid_server_name");
  const eol = current ? eolOf(current) : "\n";
  const block = serverBlock(style, serverName, fields, eol);
  if (!current || current.trim() === "") return checked(block);
  const lines = validate(current);
  assertNoNestedTomlMarkers(lines);
  const tableName = style === "codex-table" ? `mcp_servers.${serverName}` : "mcp.servers";
  const found = findTable(lines, tableName, style === "zeroclaw-array" ? serverName : null);
  if (found.length > 1) throw new ConfigWriteError("duplicate_toml_table");
  if (found.length) {
    const marked = markedRanges(lines, serverName);
    const range = marked.length ? { start: marked[0].start, end: marked[0].end + 1 } : found[0];
    return checked(current.slice(0, lines[range.start].start) + block + current.slice((range.end < lines.length ? lines[range.end].start : current.length)));
  }
  return checked(current + block);
}

export function removeTomlServer(current: string | null, style: "codex-table" | "zeroclaw-array", serverName: string): string {
  if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError("invalid_server_name");
  if (serverName.length > 128) throw new ConfigWriteError("invalid_server_name");
  if (!current) return "";
  const lines = validate(current);
  assertNoNestedTomlMarkers(lines);
  const marked = markedRanges(lines, serverName);
  if (marked.length) {
    const range = marked[0];
    return checked(current.slice(0, lines[range.start].start) + current.slice(lines[range.end].end));
  }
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
    const lines = validate(current);
    assertNoNestedTomlMarkers(lines);
    if (style === "codex-table") {
      return lines.some((line) => {
        if (!structural(line)) return false;
        const header = headerOf(line);
        return Boolean(header && !header.array && /^mcp_servers\.parlor-[A-Za-z0-9_-]+$/.test(header.name));
      });
    }
    const tables = findTable(lines, "mcp.servers", null);
    for (const range of tables) {
      for (let i = range.start + 1; i < range.end; i += 1) {
        if (structural(lines[i]) && /^\s*name\s*=\s*"parlor-[A-Za-z0-9_-]+"\s*(?:#.*)?$/.test(lines[i].text)) {
          return true;
        }
      }
    }
    return false;
  } catch { return false; }
}

function assertNoNestedTomlMarkers(lines: readonly Line[]): void {
  const active = new Set<string>();
  for (const line of lines) {
    const marker = markerOf(line);
    if (!marker || marker === "malformed") continue;
    if (marker.phase === "begin") {
      if (active.has(marker.name)) throw new ConfigWriteError("ambiguous_managed_markers");
      active.add(marker.name);
    } else active.delete(marker.name);
  }
}

const TOML_BARE_LITERAL_RE = /^(?:true|false|[-+]?(?:inf|nan|\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][-+]?\d[\d_]*)?|0x[0-9a-fA-F_]+|0o[0-7_]+|0b[01_]+)|\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?|\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)(?:\s*#.*)?$/;

function chkHdr(name: string): void {
  if (name.split(".").some((s) => !s)) throw new ConfigWriteError("invalid_toml");
}
function chkLit(value: string): void {
  if (!/^[\[{"']/.test(value) && !TOML_BARE_LITERAL_RE.test(value)) throw new ConfigWriteError("invalid_toml");
}
