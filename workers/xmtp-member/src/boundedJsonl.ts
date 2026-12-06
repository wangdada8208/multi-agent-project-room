import { chmod, mkdir, open, readFile, stat } from "node:fs/promises";
import path from "node:path";
import { writeTextSecure } from "./secureFile.ts";

export interface BoundedJsonlOptions {
  maxLines?: number;
  maxBytes?: number;
}

interface RollingJsonlState {
  lines: number;
  bytes: number;
}

const DEFAULT_MAX_LINES = 1_000;
const DEFAULT_MAX_BYTES = 1024 * 1024;
const fileStates = new Map<string, RollingJsonlState>();
const writeChains = new Map<string, Promise<void>>();

function positiveInt(value: number, name: string): void {
  if (!Number.isInteger(value) || value <= 0) throw new Error(`invalid_bounded_jsonl_${name}`);
}

async function scanFile(file: string): Promise<RollingJsonlState> {
  try {
    const text = await readFile(file, "utf8");
    const lines = text.split("\n").filter((line) => line.trim().length > 0).length;
    return { lines, bytes: (await stat(file)).size };
  } catch {
    return { lines: 0, bytes: 0 };
  }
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

export async function appendJsonLineBounded(
  filePath: string,
  value: unknown,
  options: BoundedJsonlOptions = {},
): Promise<void> {
  const maxLines = options.maxLines ?? DEFAULT_MAX_LINES;
  const maxBytes = options.maxBytes ?? DEFAULT_MAX_BYTES;
  positiveInt(maxLines, "max_lines");
  positiveInt(maxBytes, "max_bytes");
  const serialized = JSON.stringify(value);
  if (typeof serialized !== "string") throw new Error("invalid_bounded_jsonl_value");
  const record = `${serialized}\n`;
  const recordBytes = Buffer.byteLength(record, "utf8");
  const key = path.resolve(filePath);
  const previous = writeChains.get(key) ?? Promise.resolve();
  const current = previous.then(async () => {
    if (!fileStates.has(key)) fileStates.set(key, await scanFile(key));
    await mkdir(path.dirname(key), { recursive: true, mode: 0o700 });
    await chmod(path.dirname(key), 0o700).catch(() => {});
    const handle = await open(key, "a", 0o600);
    try {
      await chmod(key, 0o600).catch(() => {});
      await handle.writeFile(record, "utf8");
      await handle.sync();
    } finally {
      await handle.close();
    }
    const state = fileStates.get(key)!;
    state.lines += 1;
    state.bytes += recordBytes;

    if (state.lines <= maxLines && state.bytes <= maxBytes) return;
    const text = await readFile(key, "utf8");
    const lines = text.split("\n").filter((line) => line.trim().length > 0);
    const targetLines = Math.max(1, Math.floor(maxLines / 2));
    const targetBytes = Math.max(1, Math.floor(maxBytes / 2));
    const kept = fitTail(lines, targetLines, targetBytes);
    const rewritten = kept.length > 0 ? `${kept.join("\n")}\n` : "";
    await writeTextSecure(key, rewritten);
    fileStates.set(key, { lines: kept.length, bytes: Buffer.byteLength(rewritten, "utf8") });
  });
  const tail = current.catch(() => {});
  writeChains.set(key, tail);
  try {
    await current;
  } finally {
    if (writeChains.get(key) === tail) writeChains.delete(key);
  }
}
