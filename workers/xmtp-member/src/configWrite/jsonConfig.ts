import { hasConfigControlChars } from "./controlChars.ts";
import { ConfigWriteError } from "./types.ts";

type JsonNode = { type: string; start: number; end: number };
type ObjectNode = JsonNode & { type: "object"; properties: PropertyNode[]; closeStart: number };
type PropertyNode = { key: string; start: number; keyEnd: number; value: JsonNode; end: number; commaAfter?: { start: number; end: number } };

class Parser {
  pos = 0;
  readonly text: string;
  constructor(text: string) { this.text = text; }
  fail(): never { throw new ConfigWriteError("invalid_json"); }
  skipWs(): void {
    for (;;) {
      while (this.pos < this.text.length && (this.text[this.pos] === " " || this.text[this.pos] === "\t" || this.text[this.pos] === "\n" || this.text[this.pos] === "\r")) this.pos++;
      if (this.text.startsWith("//", this.pos)) {
        const nl = this.text.indexOf("\n", this.pos + 2);
        if (nl < 0) { this.pos = this.text.length; continue; }
        this.pos = nl + 1; continue;
      }
      if (this.text.startsWith("/*", this.pos)) {
        const end = this.text.indexOf("*/", this.pos + 2);
        if (end < 0) this.fail();
        this.pos = end + 2; continue;
      }
      return;
    }
  }
  string(): { value: string; start: number; end: number } {
    const start = this.pos;
    if (this.text[this.pos] !== '"') this.fail();
    this.pos++;
    let escaped = false;
    while (this.pos < this.text.length) {
      const ch = this.text[this.pos];
      if (!escaped && ch === '"') {
        this.pos++;
        const raw = this.text.slice(start, this.pos);
        try { return { value: JSON.parse(raw), start, end: this.pos }; } catch { this.fail(); }
      }
      if (!escaped && ch < " ") this.fail();
      if (!escaped && ch === "\\") escaped = true;
      else escaped = false;
      this.pos++;
    }
    this.fail();
  }
  value(depth = 0): JsonNode {
    if (depth > 128) this.fail();
    this.skipWs();
    const start = this.pos;
    const ch = this.text[this.pos];
    if (ch === "{") return this.object(depth);
    if (ch === "[") return this.array(depth);
    if (ch === '"') {
      const s = this.string();
      return { type: "string", start: s.start, end: s.end };
    }
    for (const [lit, type] of [["true", "boolean"], ["false", "boolean"], ["null", "null"]] as const) {
      if (this.text.startsWith(lit, this.pos)) { this.pos += lit.length; return { type, start, end: this.pos }; }
    }
    const m = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(this.text.slice(this.pos));
    if (m) { this.pos += m[0].length; return { type: "number", start, end: this.pos }; }
    this.fail();
  }
  object(depth: number): ObjectNode {
    const start = this.pos;
    this.pos++;
    const properties: PropertyNode[] = [];
    const keys = new Set<string>();
    this.skipWs();
    if (this.text[this.pos] === "}") return { type: "object", start, end: ++this.pos, properties, closeStart: this.pos - 1 };
    for (;;) {
      this.skipWs();
      const keyStart = this.pos;
      const key = this.string();
      if (keys.has(key.value)) this.fail();
      keys.add(key.value);
      this.skipWs();
      if (this.text[this.pos] !== ":") this.fail();
      this.pos++;
      const value = this.value(depth + 1);
      const prop: PropertyNode = { key: key.value, start: keyStart, keyEnd: key.end, value, end: value.end };
      properties.push(prop);
      this.skipWs();
      if (this.text[this.pos] === ",") {
        const commaStart = this.pos;
        this.pos++;
        prop.commaAfter = { start: commaStart, end: this.pos };
        this.skipWs();
        if (this.text[this.pos] === "}") {
          const closeStart = this.pos;
          this.pos++;
          return { type: "object", start, end: this.pos, properties, closeStart };
        }
        continue;
      }
      if (this.text[this.pos] === "}") {
        const closeStart = this.pos;
        this.pos++;
        return { type: "object", start, end: this.pos, properties, closeStart };
      }
      this.fail();
    }
  }
  array(depth: number): JsonNode {
    const start = this.pos;
    this.pos++;
    this.skipWs();
    if (this.text[this.pos] === "]") return { type: "array", start, end: ++this.pos };
    for (;;) {
      this.value(depth + 1);
      this.skipWs();
      if (this.text[this.pos] === ",") { this.pos++; this.skipWs(); if (this.text[this.pos] === "]") return { type: "array", start, end: ++this.pos }; continue; }
      if (this.text[this.pos] === "]") return { type: "array", start, end: ++this.pos };
      this.fail();
    }
  }
}

function parseJsonc(text: string): ObjectNode {
  if (hasConfigControlChars(text)) throw new ConfigWriteError("invalid_json");
  const p = new Parser(text);
  const node = p.value();
  p.skipWs();
  if (p.pos !== text.length || node.type !== "object") throw new ConfigWriteError("invalid_json");
  return node as ObjectNode;
}

const unit = "  ";
function pretty(value: unknown, depth: number): string {
  let rendered: string | undefined;
  try { rendered = JSON.stringify(value, null, 2); } catch { throw new ConfigWriteError("invalid_json_value"); }
  if (rendered === undefined) throw new ConfigWriteError("invalid_json_value");
  return rendered.split("\n").map((line, i) => i === 0 ? line : unit.repeat(depth) + line).join("\n");
}
function insertProperty(text: string, obj: ObjectNode, key: string, value: unknown, objectDepth: number): string {
  const propDepth = objectDepth + 1;
  const indent = unit.repeat(propDepth);
  const rendered = `${JSON.stringify(key)}: ${pretty(value, propDepth)}`;
  if (obj.properties.length === 0) {
    const out = `\n${indent}${rendered}\n${unit.repeat(objectDepth)}`;
    return text.slice(0, obj.closeStart) + out + text.slice(obj.closeStart);
  }
  const last = obj.properties[obj.properties.length - 1];
  let insertPos = last.end;
  let prefix = `,\n${indent}${rendered}`;
  if (last.commaAfter) {
    const between = text.slice(last.commaAfter.end, obj.closeStart);
    if (!between.includes('"')) { insertPos = last.commaAfter.end; prefix = `\n${indent}${rendered}`; }
  }
  return text.slice(0, insertPos) + prefix + text.slice(insertPos);
}
const UNSAFE_JSON_KEYS = new Set(["__proto__", "constructor", "prototype"]);
function assertSafeJsonKey(key: string): void {
  if (UNSAFE_JSON_KEYS.has(key)) throw new ConfigWriteError("invalid_json_key");
  chkKeyCtl(key);
}
function nestedValue(path: readonly string[], serverName: string, entry: unknown): unknown {
  chkJson(entry);
  if (JSON.stringify(entry) === undefined) throw new ConfigWriteError("invalid_json_value");
  if (path.length === 0) {
    assertSafeJsonKey(serverName);
    return { [serverName]: entry };
  }
  assertSafeJsonKey(path[0]);
  return { [path[0]]: nestedValue(path.slice(1), serverName, entry) };
}
function upsertAtPath(text: string, obj: ObjectNode, path: readonly string[], serverName: string, entry: unknown, depth: number): string {
  if (path.length === 0) {
    assertSafeJsonKey(serverName);
    const existing = obj.properties.find((p) => p.key === serverName);
    if (existing) return text.slice(0, existing.value.start) + pretty(entry, depth + 1) + text.slice(existing.value.end);
    return insertProperty(text, obj, serverName, entry, depth);
  }
  const key = path[0];
  assertSafeJsonKey(key);
  const child = obj.properties.find((p) => p.key === key);
  if (!child) return insertProperty(text, obj, key, nestedValue(path.slice(1), serverName, entry), depth);
  if (child.value.type !== "object") throw new ConfigWriteError("invalid_json_shape");
  return upsertAtPath(text, child.value as ObjectNode, path.slice(1), serverName, entry, depth + 1);
}
function checked(text: string): string {
  parseJsonc(text);
  return text;
}
export function upsertJsonServer(current: string | null, serverPath: readonly string[], serverName: string, entry: unknown): string {
  assertValidJsonPath(serverPath, serverName);
  if (current === null || current.trim() === "") {
    return checked(JSON.stringify(nestedValue(serverPath, serverName, entry), null, 2) + "\n");
  }
  const root = parseJsonc(current);
  return checked(upsertAtPath(current, root, serverPath, serverName, entry, 0));
}

export function removeJsonServer(current: string | null, serverPath: readonly string[], serverName: string): string {
  assertValidJsonPath(serverPath, serverName);
  if (current === null || current.trim() === "") return current ?? "";
  const root = parseJsonc(current);
  let obj: ObjectNode = root;
  for (const key of serverPath) {
    const child = obj.properties.find((p) => p.key === key);
    if (!child) return current;
    if (child.value.type !== "object") throw new ConfigWriteError("invalid_json_shape");
    obj = child.value as ObjectNode;
  }
  const index = obj.properties.findIndex((p) => p.key === serverName);
  if (index < 0) return current;
  const prop = obj.properties[index];
  const hasNext = index < obj.properties.length - 1;
  let start = prop.start;
  let end = prop.end;
  if (!hasNext && index === 0) {
    const onlyEnd = prop.commaAfter?.end ?? prop.end;
    const before = current.slice(obj.start + 1, prop.start);
    const after = current.slice(onlyEnd, obj.closeStart);
    if (before.trim() === "" && after.trim() === "") {
      return checked(current.slice(0, obj.start + 1) + current.slice(obj.closeStart));
    }
  }
  if (hasNext && prop.commaAfter) end = prop.commaAfter.end;
  else if (index > 0 && obj.properties[index - 1].commaAfter) {
    start = obj.properties[index - 1].commaAfter!.start;
    if (prop.commaAfter) end = prop.commaAfter.end;
  } else if (prop.commaAfter) end = prop.commaAfter.end;
  return checked(current.slice(0, start) + current.slice(end));
}

export function jsonHasManagedServer(current: string | null, serverPath: readonly string[]): boolean {
  if (!current || !Array.isArray(serverPath) || serverPath.length > MAX_JSON_SERVER_PATH_DEPTH) return false;
  if (serverPath.some((key) => typeof key !== "string" || !key || UNSAFE_JSON_KEYS.has(key))) return false;
  try {
    let obj = parseJsonc(current);
    for (const key of serverPath) {
      const child = obj.properties.find((p) => p.key === key);
      if (!child || child.value.type !== "object") return false;
      obj = child.value as ObjectNode;
    }
    return obj.properties.some((p) => p.key.startsWith("parlor-"));
  } catch { return false; }
}

const MAX_JSON_SERVER_PATH_DEPTH = 16;
function chkKeyCtl(key: string): void {
  if (typeof key !== "string" || !key || /[\x00-\x1f\x7f]/.test(key) || hasConfigControlChars(key)) {
    throw new ConfigWriteError("invalid_json_key");
  }
}
function assertValidJsonPath(serverPath: readonly string[], serverName: string): void {
  if (!Array.isArray(serverPath) || serverPath.length > MAX_JSON_SERVER_PATH_DEPTH) {
    throw new ConfigWriteError("invalid_json_key");
  }
  for (const segment of serverPath) assertSafeJsonKey(segment);
  assertSafeJsonKey(serverName);
}
function chkJson(entry: unknown): void {
  try {
    JSON.stringify(entry);
  } catch {
    throw new ConfigWriteError("invalid_json_value");
  }
}
