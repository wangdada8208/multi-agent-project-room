import { hasConfigControlChars } from "./controlChars.ts";
import { ConfigWriteError } from "./types.ts";

type Line = { start: number; end: number; text: string; indent: number; blank: boolean; comment: boolean };
type Marker = { family: "server" | "root"; phase: "begin" | "end"; name: string };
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

function sequenceInfo(line: Line): { key: string | null; contentIndent: number } | null {
  if (line.text[line.indent] !== "-") return null;
  const afterDash = line.text.slice(line.indent + 1);
  if (afterDash && !/^[ \t]/.test(afterDash)) return { key: null, contentIndent: line.indent + 2 };
  const padding = /^[ \t]*/.exec(afterDash)?.[0].length ?? 0;
  const content = afterDash.slice(padding);
  const key = /^([A-Za-z0-9_-]+):(?:\s|$)/.exec(content)?.[1] ?? null;
  return { key, contentIndent: line.indent + 1 + padding };
}

function markerOf(line: Line): Marker | "malformed" | null {
  const text = line.text.trim();
  if (!text.startsWith("# mapr-")) return null;
  let match = /^# mapr-managed-begin ([A-Za-z0-9_-]+)$/.exec(text);
  if (match) return { family: "server", phase: "begin", name: match[1] };
  match = /^# mapr-managed-end ([A-Za-z0-9_-]+)$/.exec(text);
  if (match) return { family: "server", phase: "end", name: match[1] };
  match = /^# mapr-root-begin ([A-Za-z0-9_-]+)$/.exec(text);
  if (match) return { family: "root", phase: "begin", name: match[1] };
  match = /^# mapr-root-end ([A-Za-z0-9_-]+)$/.exec(text);
  if (match) return { family: "root", phase: "end", name: match[1] };
  return "malformed";
}

function validateMarkers(lines: readonly Line[]): void {
  const stack: Marker[] = [];
  for (const line of lines) {
    const marker = markerOf(line);
    if (!marker) continue;
    if (marker === "malformed") throw new ConfigWriteError("ambiguous_managed_markers");
    if (marker.phase === "begin") {
      if (stack.some((open) => open.family === marker.family && open.name === marker.name)) {
        throw new ConfigWriteError("ambiguous_managed_markers");
      }
      stack.push(marker);
      continue;
    }
    const open = stack.pop();
    if (!open || open.family !== marker.family || open.name !== marker.name) throw new ConfigWriteError("ambiguous_managed_markers");
  }
  if (stack.length) throw new ConfigWriteError("ambiguous_managed_markers");
}

function validate(text: string): Line[] {
  if (text.length > 0 && !text.endsWith("\n") && !text.endsWith("\r")) throw new ConfigWriteError("yaml_missing_final_newline");
  if (/(^|\n)\s*(---|\.\.\.)(?:\s|$)/.test(text)) throw new ConfigWriteError("ambiguous_yaml_document");
  if (/\r\s*(---|\.\.\.)(?:\s|$)/.test(text)) throw new ConfigWriteError("ambiguous_yaml_document");
  const lines = linesOf(text);
  validateMarkers(lines);
  const frames = [{ indent: 0, keys: new Set<string>() }];
  for (const line of lines) {
    if (/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(line.text) || hasConfigControlChars(line.text)) throw new ConfigWriteError("invalid_yaml_control");
    if (!structural(line)) continue;
    if (/^ *\t/.test(line.text)) throw new ConfigWriteError("invalid_yaml");
    if (line.text.startsWith("\t")) throw new ConfigWriteError("invalid_yaml");
    if (/^[ \t]*<<\s*:/.test(line.text)) throw new ConfigWriteError("ambiguous_yaml");
    const key = keyOf(line);
    const sequence = sequenceInfo(line);
    if (!key && !sequence) throw new ConfigWriteError("invalid_yaml");
    if (/[|>][+-]?\s*(#.*)?$/.test(line.text) || /\s[!&*][A-Za-z0-9_-]+/.test(line.text)) throw new ConfigWriteError("ambiguous_yaml");
    if (!key) {
      while (frames.length > 1 && frames[frames.length - 1].indent >= line.indent) frames.pop();
      const frame = { indent: sequence?.contentIndent ?? line.indent + 2, keys: new Set<string>() };
      if (sequence?.key) frame.keys.add(sequence.key);
      frames.push(frame);
      continue;
    }
    while (frames.length > 1 && frames[frames.length - 1].indent > line.indent) frames.pop();
    let frame = frames[frames.length - 1];
    if (line.indent > frame.indent) { frame = { indent: line.indent, keys: new Set() }; frames.push(frame); }
    if (frame.keys.has(key)) throw new ConfigWriteError("duplicate_yaml_key");
    frame.keys.add(key);
  }
  return lines;
}

function validateFields(fields: readonly string[]): void {
  for (const field of fields) {
    if (/[\x00-\x1f\x7f]/.test(field) || hasConfigControlChars(field)) throw new ConfigWriteError("yaml_field_injection");
    if (field.trimStart().startsWith("# mapr-") || /^(?:---|\.\.\.)(?:\s|$)/.test(field.trimStart())) {
      throw new ConfigWriteError("yaml_field_injection");
    }
  }
}

function topLevel(lines: Line[], rootKey: string): { root: Line; end: number; childIndent: number } | null {
  const roots = lines.filter((l) => {
    if (!structural(l) || l.indent !== 0 || keyOf(l) !== rootKey) return false;
    const trimmed = l.text.trim();
    return trimmed.startsWith(`${rootKey}:`) && /^\s*(?:#.*)?$/.test(trimmed.slice(rootKey.length + 1));
  });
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
    while (end > i + 1 && !structural(lines[end - 1])) end -= 1;
    found.push({ start: i, end });
  }
  if (found.length > 1) throw new ConfigWriteError("duplicate_yaml_key");
  return found;
}

function markedRanges(lines: readonly Line[], family: Marker["family"], name: string, duplicateCode: string): MarkedRange[] {
  const out: MarkedRange[] = [];
  let open: { start: number } | null = null;
  for (let index = 0; index < lines.length; index += 1) {
    const marker = markerOf(lines[index]);
    if (!marker || marker === "malformed" || marker.family !== family || marker.name !== name) continue;
    if (marker.phase === "begin") open = { start: index };
    else if (open) {
      out.push({ start: open.start, end: index });
      open = null;
    }
  }
  if (out.length > 1) throw new ConfigWriteError(duplicateCode);
  return out;
}

function beginMarker(family: Marker["family"], name: string): string {
  const prefix = family === "server" ? "# mapr-managed-begin" : "# mapr-root-begin";
  return `${prefix} ${name}`;
}
function endMarker(family: Marker["family"], name: string): string {
  return family === "server" ? `# mapr-managed-end ${name}` : `# mapr-root-end ${name}`;
}

function serverBlock(serverName: string, fields: readonly string[], childIndent: number, eol: string): string {
  const pad = " ".repeat(childIndent);
  const fieldPad = " ".repeat(childIndent + 2);
  const lines = [
    pad + beginMarker("server", serverName),
    `${pad}${serverName}:`,
    ...fields.map((field) => fieldPad + field),
    pad + endMarker("server", serverName),
  ];
  return lines.join(eol) + eol;
}

function rootBlock(rootKey: string, serverName: string, fields: readonly string[], eol: string): string {
  return [
    beginMarker("root", rootKey),
    `${rootKey}:`,
    serverBlock(serverName, fields, 2, eol).slice(0, -eol.length),
    endMarker("root", rootKey),
  ].join(eol) + eol;
}

function insertFragment(text: string, insertAt: number, fragment: string): string {
  return text.slice(0, insertAt) + fragment + text.slice(insertAt);
}

function removeMarkedRange(text: string, lines: readonly Line[], range: MarkedRange): string {
  return text.slice(0, lines[range.start].start) + text.slice(lines[range.end].end);
}

function cleanupOwnedRoot(text: string, rootKey: string): string {
  const lines = validate(text);
  const ranges = markedRanges(lines, "root", rootKey, "ambiguous_managed_markers");
  if (!ranges.length) return text;
  const range = ranges[0];
  let rootLine = -1;
  for (let index = range.start + 1; index < range.end; index += 1) {
    const line = lines[index];
    if (structural(line) && line.indent === 0 && keyOf(line) === rootKey) rootLine = index;
  }
  if (rootLine < 0) throw new ConfigWriteError("ambiguous_managed_markers");
  for (let index = range.start + 1; index < range.end; index += 1) {
    if (index !== rootLine) return text;
  }
  return removeMarkedRange(text, lines, range);
}

function validateRootKey(rootKey: string): void {
  if (!/^[A-Za-z0-9_-]+$/.test(rootKey)) throw new ConfigWriteError("invalid_root_key");
  if (rootKey.length > 128) throw new ConfigWriteError("invalid_root_key");
}
function checked(text: string): string { validate(text); return text; }
export function upsertYamlServer(current: string | null, rootKey: string, serverName: string, fields: readonly string[]): string {
  validateRootKey(rootKey);
  if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError("invalid_server_name");
  if (serverName.length > 128) throw new ConfigWriteError("invalid_server_name");
  validateFields(fields);
  if (!current || current.trim() === "") return checked(rootBlock(rootKey, serverName, fields, "\n"));
  const lines = validate(current);
  const eol = eolOf(current);
  const top = topLevel(lines, rootKey);
  if (top) {
    const rootIndex = lines.indexOf(top.root);
    const marked = markedRanges(lines, "server", serverName, "duplicate_yaml_key");
    if (marked.length) {
      const range = marked[0];
      const replacement = serverBlock(serverName, fields, top.childIndent, eol);
      return checked(current.slice(0, lines[range.start].start) + replacement + current.slice(lines[range.end].end));
    }
    const found = findServer(lines, rootIndex, top.end, top.childIndent, serverName);
    if (found.length) {
      const range = found[0];
      const replacement = serverBlock(serverName, fields, top.childIndent, eol);
      return checked(current.slice(0, lines[range.start].start) + replacement + current.slice((range.end < lines.length ? lines[range.end].start : current.length)));
    }
    const rootRanges = markedRanges(lines, "root", rootKey, "ambiguous_managed_markers");
    const insertLine = rootRanges.length ? rootRanges[0].end : top.end;
    const insertAt = lines[insertLine]?.start ?? current.length;
    return checked(insertFragment(current, insertAt, serverBlock(serverName, fields, top.childIndent, eol)));
  }
  return checked(insertFragment(current, current.length, rootBlock(rootKey, serverName, fields, eol)));
}

export function removeYamlServer(current: string | null, rootKey: string, serverName: string): string {
  validateRootKey(rootKey);
  if (!/^[A-Za-z0-9_-]+$/.test(serverName) || serverName.length > 128) throw new ConfigWriteError("invalid_server_name");
  if (!current) return "";
  const lines = validate(current);
  const marked = markedRanges(lines, "server", serverName, "duplicate_yaml_key");
  if (marked.length) {
    const without = removeMarkedRange(current, lines, marked[0]);
    return checked(cleanupOwnedRoot(without, rootKey));
  }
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
    validateRootKey(rootKey);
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
