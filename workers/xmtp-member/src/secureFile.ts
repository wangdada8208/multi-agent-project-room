import { randomUUID } from "node:crypto";
import { constants } from "node:fs";
import { chmod, link, lstat, mkdir, open, readdir, rename, rm } from "node:fs/promises";
import path from "node:path";

const writeChains = new Map<string, Promise<void>>();

/** Default ceiling for local JSON state reads when a caller does not need a tighter format-specific bound. */
export const DEFAULT_STATE_FILE_MAX_BYTES = 32 * 1024 * 1024;

function normalizedExclusiveWriteError(error: unknown): Error {
  const failure = new Error("command_failed") as Error & { code?: string };
  if (error && typeof error === "object" && Reflect.get(error, "code") === "EEXIST") failure.code = "EEXIST";
  if (!failure.code) throw new Error("command_failed");
  return failure;
}

async function linkExclusive(tmp: string, file: string): Promise<void> {
  const tmpStat = await lstat(tmp);
  try {
    await link(tmp, file);
  } catch (error) {
    if (error && typeof error === "object" && Reflect.get(error, "code") === "EEXIST") {
      throw normalizedExclusiveWriteError(error);
    }
    throw error;
  }

  // 发布后必须尽力回到“无临时副本”状态。短暂占用可能让第一次 unlink 失败；
  // 重试仍失败时，只有确认目标仍是同一个 inode 才回滚目标，绝不误删被别人替换的文件。
  let cleanupError: unknown;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      await rm(tmp, { force: true });
      cleanupError = undefined;
      break;
    } catch (error) {
      cleanupError = error;
      if (attempt < 2) await new Promise((resolve) => setTimeout(resolve, 25 * (attempt + 1)));
    }
  }
  if (cleanupError !== undefined) {
    const published = await lstat(file).catch(() => null);
    if (published && published.dev === tmpStat.dev && published.ino === tmpStat.ino) {
      await rm(file, { force: true }).catch(() => {});
    }
    throw new Error("command_failed");
  }
}

const STALE_WRITE_TMP_MS = 24 * 60 * 60 * 1000;

/**
 * Best-effort cleanup for crash leftovers. Only files clearly older than a day are removed:
 * a live writer's temp file is orders of magnitude younger, while clock skew cannot make an
 * active temp look stale unless the local clock itself is already untrustworthy.
 */
async function cleanupStaleWriteTemps(dir: string, basename: string, now = Date.now()): Promise<void> {
  const prefix = `.${basename}.`;
  let names: string[] = [];
  try {
    names = await readdir(dir);
  } catch {
    return;
  }
  await Promise.all(names.map(async (name) => {
    if (!name.startsWith(prefix) || !name.endsWith(".tmp")) return;
    const full = path.join(dir, name);
    const info = await lstat(full).catch(() => null);
    if (!info || (!info.isFile() && !info.isSymbolicLink())) return;
    if (now - info.mtimeMs >= STALE_WRITE_TMP_MS) await rm(full, { force: true }).catch(() => {});
  }));
}

interface SecureWriteOptions {
  tightenDirectory?: boolean;
}

export async function assertNoSymlinkedPathComponents(dir: string, failure: () => Error): Promise<void> {
  let current = path.resolve(dir);
  for (;;) {
    const st = await lstat(current).catch((error) => {
      if (errnoCode(error) === "ENOENT") return null;
      throw error;
    });
    if (st?.isSymbolicLink() || (st && !st.isDirectory())) throw failure();
    const parent = path.dirname(current);
    if (parent === current) break;
    current = parent;
  }
}

async function prepareWriteDirectory(dir: string, options: SecureWriteOptions): Promise<void> {
  const unsafe = () => new Error("unsafe_write_directory");
  await assertNoSymlinkedPathComponents(dir, unsafe);
  await mkdir(dir, { recursive: true, mode: 0o700 });
  await assertNoSymlinkedPathComponents(dir, unsafe);
  const st = await lstat(dir);
  if (st.isSymbolicLink() || !st.isDirectory()) throw new Error("unsafe_write_directory");
  if (options.tightenDirectory !== false) { await chmod(dir, 0o700); return; }
  if (st.mode & 0o022) throw new Error("unsafe_write_directory");
}

export async function prepareUserStateDirectory(dir: string): Promise<void> {
  await prepareWriteDirectory(dir, { tightenDirectory: false });
}

async function writeSnapshot(file: string, serialized: string, exclusive = false, options: SecureWriteOptions = {}): Promise<void> {
  assertValidWritePath(file);
  if (!file || file.includes("\0") || path.basename(file) === "." || path.basename(file) === "..") {
    throw new Error("unsafe_write_path");
  }
  const dir = path.dirname(file);
  await prepareWriteDirectory(dir, options);
  await cleanupStaleWriteTemps(dir, path.basename(file));
  const tmp = path.join(dir, `.${path.basename(file)}.${randomUUID()}.tmp`);
  const handle = await open(tmp, "wx", 0o600);
  try {
    try { await handle.writeFile(serialized, "utf8"); await handle.sync(); } finally { await handle.close(); }
    if (!exclusive) await rename(tmp, file);
    else await linkExclusive(tmp, file);
  } catch (error) {
    await rm(tmp, { force: true }).catch(() => {});
    throw error;
  }
  const dirHandle = await open(dir, "r");
  try { await dirHandle.sync(); } finally { await dirHandle.close(); }
}

function assertValidWritePath(file: string): void {
  if (typeof file !== "string" || !file || file.includes("\0") || file.endsWith(path.sep)) {
    throw new Error("unsafe_write_path");
  }
}

async function writeTextSerialized(file: string, text: string, exclusive = false, opts: SecureWriteOptions = {}): Promise<void> {
  assertValidWritePath(file);
  const key = path.resolve(file);
  const previous = writeChains.get(key) ?? Promise.resolve();
  const run = previous.then(() => writeSnapshot(file, text, exclusive, opts));
  const tail = run.catch(() => {});
  writeChains.set(key, tail);
  try {
    await run;
  } finally {
    if (writeChains.get(key) === tail) writeChains.delete(key);
  }
}

/** 0700/0600 + 原子 rename + file/dir fsync；同文件串行写。 */
export async function writeTextSecure(file: string, text: string, options: SecureWriteOptions = {}): Promise<void> {
  await writeTextSerialized(file, text, false, options);
}


/** Same atomic serialized write, but fail closed if the destination already exists. */
export async function writeTextSecureExclusive(file: string, text: string): Promise<void> {
  await writeTextSerialized(file, text, true);
}

/** 0700/0600 + 原子 rename + file/dir fsync；同文件串行写并在调用时快照。 */
export async function writeJsonSecure(file: string, value: unknown): Promise<void> {
  const serialized = JSON.stringify(value, null, 2) + "\n";
  await writeTextSerialized(file, serialized);
}

export function errnoCode(error: unknown): string | undefined {
  if (!error || typeof error !== "object" || !("code" in error)) return undefined;
  const code = Reflect.get(error, "code");
  return typeof code === "string" ? code : undefined;
}


/** Append one record without following a replaced symlink; permission repair uses fchmod on the opened inode. */
export async function appendStateFileNoFollow(file: string, text: string): Promise<void> {
  if (typeof file !== "string" || !file || file.includes("\0") || file.endsWith(path.sep) || path.basename(file) === "." || path.basename(file) === "..") {
    throw new Error("unsafe_write_path");
  }
  await assertNoSymlinkedPathComponents(
    path.dirname(file),
    () => new Error("state directory contains a symlink; refusing to append"),
  );
  const handle = await open(file, constants.O_WRONLY | constants.O_CREAT | constants.O_APPEND | constants.O_NOFOLLOW, 0o600);
  try {
    const st = await handle.stat();
    if (!st.isFile()) throw new Error("state file is not a regular file; refusing to append");
    if (st.nlink !== 1) throw new Error("hardlink");
    await handle.writeFile(text, "utf8");
    await handle.sync();
    await handle.chmod(0o600);
  } finally {
    await handle.close();
  }
}

/** 循环填满缓冲直至 EOF，单次 read 的短读不算截断；返回实际读到的字节数。 */
async function readHandleFully(handle: Awaited<ReturnType<typeof open>>, bytes: Buffer): Promise<number> {
  let total = 0;
  while (total < bytes.length) {
    const { bytesRead } = await handle.read(bytes, total, bytes.length - total, total);
    if (bytesRead === 0) break;
    if (!Number.isInteger(bytesRead) || bytesRead < 0) throw new Error("invalid_read_result");
    total += bytesRead;
  }
  return total;
}

function decodeStateFileUtf8(bytes: Buffer, label: string, recoverPartialLine: boolean | undefined): string {
  const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
  try {
    return decoder.decode(bytes);
  } catch {
    if (recoverPartialLine && bytes.at(-1) !== 0x0a) {
      try {
        // The invalid final record also needs to be removed on the next rewrite.
        return decoder.decode(bytes.subarray(0, bytes.lastIndexOf(0x0a) + 1)) + "\ufffd";
      } catch { /* The corruption is in a complete line. */ }
    }
    throw new Error(`${label} has invalid UTF-8; refusing to load`);
  }
}

/**
 * Reject a symlink or non-regular final component before the no-follow open so a
 * FIFO cannot block it. A missing file stays on the caller's original path below.
 */
async function precheckStateFile(file: string, label: string): Promise<void> {
  let st;
  try {
    st = await lstat(file);
  } catch (error) {
    if (errnoCode(error) === "ENOENT") return;
    throw error;
  }
  if (st.isSymbolicLink()) throw new Error(`${label} is a symlink; refusing to load`);
  if (!st.isFile()) throw new Error(`${label} is not a regular file; refusing to load`);
}

/** Read a local state file and validate the opened inode before reading its contents. */
export async function readStateFileNoFollow(
  file: string,
  label: string,
  maxBytes?: number,
  options: { requirePrivate?: boolean; recoverPartialLine?: boolean; rejectHardlink?: boolean } = {},
): Promise<string | null> {
  if (typeof file !== "string" || !file || file.includes("\0")) {
    throw new Error("unsafe_read_path");
  }
  await assertNoSymlinkedPathComponents(
    path.dirname(file),
    () => new Error(`${label} path contains a symlink; refusing to load`),
  );
  await precheckStateFile(file, label);
  if (maxBytes !== undefined && !Number.isSafeInteger(maxBytes)) throw new Error("invalid_state_file_max_bytes");
  if (maxBytes !== undefined && (!Number.isInteger(maxBytes) || maxBytes < 1)) throw new Error("invalid_state_file_max_bytes");
  if (options.requirePrivate && maxBytes === undefined) throw new Error("invalid_state_file_max_bytes");
  let handle;
  try {
    handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW);
  } catch (error) {
    const code = errnoCode(error);
    if (code === "ENOENT") return null;
    if (code === "ELOOP") throw new Error(`${label} is a symlink; refusing to load`);
    throw error;
  }
  try {
    if ((await lstat(path.dirname(file))).isSymbolicLink()) throw new Error("state directory is a symlink");
    const st = await handle.stat();
    if (!st.isFile()) throw new Error(`${label} is not a regular file; refusing to load`);
    hl(options,st,label);
    if (maxBytes === undefined) return await handle.readFile("utf8");
    if (st.size > maxBytes) throw new Error(`${label} is too large; refusing to load`);
    if (options.requirePrivate && (st.mode & 0o077)) throw new Error(`${label} permissions are too open; refusing to load`);
    const bytes = Buffer.alloc(Math.min(st.size + 1, maxBytes + 1));
    const bytesRead = await readHandleFully(handle, bytes);
    if (bytesRead > maxBytes || bytesRead > st.size) {
      const grown = Buffer.alloc(maxBytes + 1);
      const grownTotal = await readHandleFully(handle, grown);
      if (grownTotal > maxBytes || (st.size > 0 && grownTotal > st.size) || grownTotal < st.size) throw new Error(`${label} is too large; refusing to load`);
      return decodeStateFileUtf8(grown.subarray(0, grownTotal), label, options.recoverPartialLine);
    }
    if (bytesRead < st.size) throw new Error(`${label} is too large; refusing to load`);
    return decodeStateFileUtf8(bytes.subarray(0, bytesRead), label, options.recoverPartialLine);
  } finally {
    await handle.close();
  }
}

function hl(o: { rejectHardlink?: boolean }, st: { nlink: number }, label: string): void {
  if (o.rejectHardlink && st.nlink !== 1) throw new Error(`${label} is a hardlink; refusing to load`);
}
