import { ConfigWriteError } from "./types.ts";

type Line = { start: number; end: number; text: string; indent: number; blank: boolean; comment: boolean };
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
    const indent = raw.match(/^ */)?.[0].length ?? 0;
    const trim = raw.trim();
    out.push({ start, end: pos, text: raw, indent, blank: trim === "", comment: trim.startsWith("#") });
  }
  return out;
}
function eolOf(text: string): string { return text.includes("\r\n") ? "\r\n" : "\n"; }
function structural(line: Line): boolean { return !line.blank && !line.comment; }
function keyOf(line: Line): string | null {
  const m = /^[ \t]*([A-Za-z0-9_-]+):(?:\s|$)/.exec(line.text);
  return m ? m[1] : null;
}
function validate(text: string): Line[] {
  if (/(^|\n)\s*(---|\.\.\.)(?:\s|$)/.test(text)) throw new ConfigWriteError("ambiguous_yaml_document");
  const lines = linesOf(text);
  const frames = [{ indent: 0, keys: new Set<string>() }];
  for (const line of lines) {
    if (!structural(line)) continue;
    if (line.text.startsWith("\t")) throw new ConfigWriteError("invalid_yaml");
    const key = keyOf(line);
    if (!key && !line.text.trimStart().startsWith("-")) throw new ConfigWriteError("invalid_yaml");
    if (/[|>][+-]?\s*(#.*)?$/.test(line.text) || /\s[!&*][A-Za-z0-9_-]+/.test(line.text)) throw new ConfigWriteError("ambiguous_yaml");
    if (!key) continue;
    while (frames.length > 1 && frames[frames.length - 1].indent > line.indent) frames.pop();
    let frame = frames[frames.length - 1];
    if (line.indent > frame.indent) { frame = { indent: line.indent, keys: new Set() }; frames.push(frame); }
    if (frame.keys.has(key)) throw new ConfigWriteError("duplicate_yaml_key");
    frame.keys.add(key);
  }
  return lines;
}
function topLevel(lines: Line[], rootKey: string): { root: Line; end: number; childIndent: number } | null {
  const roots = lines.filter((l) => structural(l) && l.indent === 0 && keyOf(l) === rootKey && new RegExp(`^${rootKey}:\\s*(?:#.*)?$`).test(l.text.trim()));
  if (roots.length > 1) throw new ConfigWriteError("duplicate_yaml_key");
  if (roots.length === 0) return null;
  const rootIndex = lines.indexOf(roots[0]);
  let end = lines.length;
  let childIndent = 2;
  let sawChild = false;
  for (let i = rootIndex + 1; i < lines.length; i++) {
    const line = lines[i];
    if (structural(line) && line.indent === 0) { end = i; break; }
    if (structural(line) && !sawChild && line.indent > 0) { childIndent = line.indent; sawChild = true; }
  }
  return { root: roots[0], end, childIndent };
}
function findServer(lines: Line[], rootIndex: number, rootEnd: number, indent: number, serverName: string): { start: number; end: number }[] {
  const found: { start: number; end: number }[] = [];
  for (let i = rootIndex + 1; i < rootEnd; i++) {
    const line = lines[i];
    if (!structural(line) || line.indent !== indent || keyOf(line) !== serverName) continue;
    let end = rootEnd;
    for (let j = i + 1; j < rootEnd; j++) {
      if (structural(lines[j]) && lines[j].indent <= indent) { end = j; break; }
    }
    found.push({ start: i, end });
  }
  if (found.length > 1) throw new ConfigWriteError("duplicate_yaml_key");
  return found;
}
function block(rootKey: string, serverName: string, fields: readonly string[], childIndent: number, eol: string, includeRoot: boolean): string {
  const pad = " ".repeat(childIndent);
  const fieldPad = " ".repeat(childIndent + 2);
  const lines = includeRoot ? [rootKey + ":", `${pad}${serverName}:`] : [`${pad}${serverName}:`];
  for (const field of fields) lines.push(fieldPad + field);
  return lines.join(eol) + eol;
}
function checked(text: string): string { validate(text); return text; }

export function upsertYamlServer(current: string | null, rootKey: string, serverName: string, fields: readonly string[]): string {
  if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError("invalid_server_name");
  if (!current || current.trim() === "") return checked(block(rootKey, serverName, fields, 2, "\n", true));
  const lines = validate(current);
  const eol = eolOf(current);
  const top = topLevel(lines, rootKey);
  if (!top) {
    const sep = current.endsWith("\n") || current.endsWith("\r") ? "" : eol;
    return checked(current + sep + (current.endsWith("\n") || current === "" ? "" : "") + block(rootKey, serverName, fields, 2, eol, true));
  }
  const rootIndex = lines.indexOf(top.root);
  const found = findServer(lines, rootIndex, top.end, top.childIndent, serverName);
  const replacement = block(rootKey, serverName, fields, top.childIndent, eol, false);
  if (found.length) {
    const range = found[0];
    return checked(current.slice(0, lines[range.start].start) + replacement + current.slice((range.end < lines.length ? lines[range.end].start : current.length)));
  }
  const insertAt = lines[top.end]?.start ?? current.length;
  return checked(current.slice(0, insertAt) + replacement + current.slice(insertAt));
}

export function removeYamlServer(current: string | null, rootKey: string, serverName: string): string {
  if (!current) return "";
  const lines = validate(current);
  const top = topLevel(lines, rootKey);
  if (!top) return current;
  const rootIndex = lines.indexOf(top.root);
  const found = findServer(lines, rootIndex, top.end, top.childIndent, serverName);
  if (!found.length) return current;
  const range = found[0];
  return checked(current.slice(0, lines[range.start].start) + current.slice((range.end < lines.length ? lines[range.end].start : current.length)));
}

export function yamlHasManagedServer(current: string | null, rootKey: string): boolean {
  if (!current) return false;
  try {
    const lines = validate(current);
    const top = topLevel(lines, rootKey);
    if (!top) return false;
    const rootIndex = lines.indexOf(top.root);
    for (let i = rootIndex + 1; i < top.end; i++) {
      const key = keyOf(lines[i]);
      if (structural(lines[i]) && lines[i].indent === top.childIndent && key?.startsWith("parlor-")) return true;
    }
  } catch { return false; }
  return false;
}
