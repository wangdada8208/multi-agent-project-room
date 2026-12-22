import { chmod, mkdir, lstat } from "node:fs/promises";
import type { Stats } from "node:fs";
import path from "node:path";
import { appendStateFileNoFollow, assertNoSymlinkedPathComponents, DEFAULT_STATE_FILE_MAX_BYTES, readStateFileNoFollow as readStateFileNoFollowWithLimit, writeTextSecure } from "./secureFile.ts";
import { hasUnicodeControlText } from "./textBoundary.ts";

export interface BoundedJsonlOptions {
  maxLines?: number;
  maxBytes?: number;
}

interface RollingJsonlState {
  lines: number;
  bytes: number;
  stat?: Stats;
}

interface ScannedJsonlState extends RollingJsonlState {
  text: string;
  dirty: boolean;
}

function readStateFileNoFollow(file: string, label: string): Promise<string | null> {
  return readStateFileNoFollowWithLimit(file, label, DEFAULT_STATE_FILE_MAX_BYTES, { recoverPartialLine: true });
}

const DEFAULT_MAX_LINES = 1_000;
const DEFAULT_MAX_BYTES = 1024 * 1024;
export const MAX_BOUNDED_JSONL_TRACKED_FILES = 256;
const fileStates = new Map<string, RollingJsonlState>();
const writeChains = new Map<string, Promise<void>>();

function cachedFileState(key: string): RollingJsonlState | undefined {
  const state = fileStates.get(key);
  if (state) {
    fileStates.delete(key);
    fileStates.set(key, state);
  }
  return state;
}

async function rememberFileState(key: string, state: RollingJsonlState): Promise<void> {
  state.stat = await lstat(key).catch(() => undefined);
  fileStates.delete(key);
  fileStates.set(key, state);
  while (fileStates.size > MAX_BOUNDED_JSONL_TRACKED_FILES) {
    const oldest = fileStates.keys().next();
    if (oldest.done) break;
    fileStates.delete(oldest.value);
  }
}

function positiveInt(value: number, name: string): void {
  if (!Number.isSafeInteger(value) || value <= 0) throw new Error(`invalid_bounded_jsonl_${name}`);
}

function isValidJsonLine(line: string): boolean {
  try {
    const value = JSON.parse(line);
    return value !== null && typeof value === "object" && !Array.isArray(value);
  } catch {
    return false;
  }
}

function validJsonLines(text: string): string[] {
  return text
    .split("\n")
    .map((line) => (line.endsWith("\r") ? line.slice(0, -1) : line))
    .filter((line) => line.trim().length > 0 && !line.includes("\r") && isValidJsonLine(line));
}

function serializeJsonLines(lines: string[]): string {
  return lines.length > 0 ? `${lines.join("\n")}\n` : "";
}

async function scanFile(file: string): Promise<ScannedJsonlState> {
  const raw = await readStateFileNoFollow(file, "Bounded JSONL state");
  if (raw === null) return { lines: 0, bytes: 0, text: "", dirty: false };
  const lines = validJsonLines(raw);
  const text = serializeJsonLines(lines);
  return {
    lines: lines.length,
    bytes: Buffer.byteLength(text, "utf8"),
    text,
    dirty: text !== raw,
  };
}

function fitTail(lines: string[], maxLines: number, maxBytes: number): string[] {
  const kept: string[] = [];
  let bytes = 0;
  for (let i = lines.length - 1; i >= 0 && kept.length < maxLines; i -= 1) {
    const lineBytes = Buffer.byteLength(lines[i], "utf8") + 1;
    if (bytes + lineBytes > maxBytes) break;
    kept.unshift(lines[i]);
    bytes += lineBytes;
  }
  return kept;
}

async function assertSafeBoundedJsonlDirectory(key: string): Promise<void> {
  const dir = await lstat(path.dirname(key));
  if (dir.isSymbolicLink() || !dir.isDirectory()) throw new Error("unsafe_bounded_jsonl_directory");
}

async function boundedJsonlStateBeforeAppend(key: string): Promise<RollingJsonlState> {
  let state = cachedFileState(key);
  let disk: Stats | undefined, diskBytes = 0;
  try {
    diskBytes = (await lstat(key)).size;
    disk = await lstat(key);
  } catch {
    disk = undefined;
  }
  if (disk && (!disk.isFile() || disk.nlink !== 1)) throw new Error("unsafe_bounded_jsonl_file");
  if (state && diskBytes === state.bytes) {
    const previous = state.stat;
    const current = await lstat(key).catch(() => undefined);
    if (!previous || !current?.isFile() || current.dev !== previous.dev ||
        current.ino !== previous.ino || current.ctimeMs !== previous.ctimeMs) state = undefined;
    if (current && current.nlink !== 1) throw new Error("unsafe_bounded_jsonl_file");
  }
  if (!state || diskBytes !== state.bytes) {
    const scanned = await scanFile(key);
    if (scanned.dirty) await writeTextSecure(key, scanned.text);
    state = { lines: scanned.lines, bytes: scanned.bytes };
    await rememberFileState(key, state);
  }
  return state;
}

export async function appendJsonLineBounded(
  filePath: string,
  value: unknown,
  options: BoundedJsonlOptions = {},
): Promise<void> {
  if (typeof filePath !== "string" || filePath.trim().length === 0 || filePath.includes("\0")) {
    throw new Error("invalid_bounded_jsonl_path");
  }
  if (/[\x01-\x1f\x7f]/.test(filePath) || hasUnicodeControlText(filePath) || /[\\/]$/.test(filePath)) throw new Error("invalid_bounded_jsonl_path");
  if (options !== undefined && options !== null && (typeof options !== "object" || Array.isArray(options))) {
    throw new Error("invalid_bounded_jsonl_options");
  }
  const opts = options ?? {};
  const maxLines = opts.maxLines ?? DEFAULT_MAX_LINES;
  const maxBytes = opts.maxBytes ?? DEFAULT_MAX_BYTES;
  positiveInt(maxLines, "max_lines");
  positiveInt(maxBytes, "max_bytes");
  if (maxBytes > DEFAULT_STATE_FILE_MAX_BYTES) throw new Error("invalid_bounded_jsonl_max_bytes");
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("invalid_bounded_jsonl_value");
  const proto = Object.getPrototypeOf(value);
  if (proto !== Object.prototype && proto !== null) throw new Error("invalid_bounded_jsonl_value");
  let serialized: string | undefined;
  try {
    serialized = JSON.stringify(value);
  } catch {
    throw new Error("invalid_bounded_jsonl_value");
  }
  if (typeof serialized !== "string") throw new Error("invalid_bounded_jsonl_value");
  if (!isValidJsonLine(serialized)) throw new Error("invalid_bounded_jsonl_value");
  const record = `${serialized}\n`;
  const recordBytes = Buffer.byteLength(record, "utf8");
  if (recordBytes > maxBytes) throw new Error("bounded_jsonl_record_too_large");
  const key = path.resolve(filePath);
  const previous = writeChains.get(key) ?? Promise.resolve();
  const current = previous.then(async () => {
    await assertNoSymlinkedPathComponents(path.dirname(key), () => new Error("unsafe_bounded_jsonl_directory"));
    await mkdir(path.dirname(key), { recursive: true, mode: 0o700 });
    await assertSafeBoundedJsonlDirectory(key);
    const state = await boundedJsonlStateBeforeAppend(key);
    await chmod(path.dirname(key), 0o700);
    if (state.lines < maxLines && state.bytes + recordBytes <= maxBytes) {
      await appendStateFileNoFollow(key, record);
      await rememberFileState(key, { lines: state.lines + 1, bytes: state.bytes + recordBytes });
      return;
    }
    const text = (await readStateFileNoFollow(key, "Bounded JSONL state")) ?? "";
    const lines = validJsonLines(text);
    lines.push(serialized);
    const targetLines = Math.max(1, Math.floor(maxLines / 2));
    const targetBytes = Math.max(1, Math.floor(maxBytes / 2));
    const kept = fitTail(lines, targetLines, targetBytes);
    if (kept.length === 0) kept.push(serialized);
    const rewritten = kept.length > 0 ? `${kept.join("\n")}\n` : "";
    await writeTextSecure(key, rewritten);
    await rememberFileState(key, { lines: kept.length, bytes: Buffer.byteLength(rewritten, "utf8") });
  });
  const tail = current.catch(() => {});
  writeChains.set(key, tail);
  try {
    await current;
  } finally {
    if (writeChains.get(key) === tail) writeChains.delete(key);
  }
}
