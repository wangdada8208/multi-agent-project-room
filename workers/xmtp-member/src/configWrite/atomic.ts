import { randomUUID } from "node:crypto";
import { constants, type Stats } from "node:fs";
import { lstat, mkdir, open, rename, rm, type FileHandle } from "node:fs/promises";
import path from "node:path";
import { ConfigWriteError } from "./types.ts";

export const MAX_CONFIG_BYTES = 1024 * 1024;
const writeChains = new Map<string, Promise<void>>();

async function validateRegular(file: string): Promise<import("node:fs").Stats | null> {
  let st;
  try { st = await lstat(file); } catch (err: any) {
    if (err?.code === "ENOENT") return null;
    throw new ConfigWriteError("config_stat_failed");
  }
  if (st.isSymbolicLink()) throw new ConfigWriteError("config_symlink_rejected");
  if (!st.isFile()) throw new ConfigWriteError("config_not_regular_file");
  if (st.nlink !== 1) throw new ConfigWriteError("config_hardlink_rejected");
  if (st.size > MAX_CONFIG_BYTES) throw new ConfigWriteError("config_too_large");
  return st;
}

async function validateParentDirectory(dir: string): Promise<import("node:fs").Stats | null> {
  let st;
  try { st = await lstat(dir); } catch (err: any) {
    if (err?.code === "ENOENT") return null;
    throw new ConfigWriteError("config_stat_failed");
  }
  if (st.isSymbolicLink()) throw new ConfigWriteError("config_symlink_rejected");
  if (!st.isDirectory()) throw new ConfigWriteError("config_parent_invalid");
  return st;
}

async function readConfigBytesIfSafe(file: string): Promise<Buffer> {
  let handle: FileHandle;
  try {
    handle = await open(file, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  } catch (err: any) {
    if (err?.code === "ELOOP") throw new ConfigWriteError("config_symlink_rejected");
    throw new ConfigWriteError("config_stat_failed");
  }
  try {
    const opened = await handle.stat();
    if (!opened.isFile()) throw new ConfigWriteError("config_not_regular_file");
    if (opened.nlink !== 1) throw new ConfigWriteError("config_hardlink_rejected");
    if (opened.size > MAX_CONFIG_BYTES) throw new ConfigWriteError("config_too_large");
    try { return await readConfigHandleBounded(handle, MAX_CONFIG_BYTES); } catch (err) { if (err instanceof ConfigWriteError) throw err; throw new ConfigWriteError("config_stat_failed"); }
  } finally {
    await handle.close().catch(() => {});
  }
}

const readFile = readConfigBytesIfSafe;
const utf8 = new TextDecoder("utf-8", { fatal: true });

export async function readConfigTextIfSafe(file: string): Promise<string | null> {
  if (typeof file !== "string" || !file || file.includes("\0")) throw new ConfigWriteError("unsafe_config_path");
  const st = await validateRegular(file);
  if (!st) return null;
  try { return utf8.decode(await readFile(file)); } catch (err) { if (err instanceof ConfigWriteError) throw err; throw new ConfigWriteError("config_invalid_utf8"); }
}

export async function readConfigHandleBounded(handle: FileHandle, maxBytes = MAX_CONFIG_BYTES): Promise<Buffer> {
  if (!Number.isSafeInteger(maxBytes) || maxBytes < 0 || maxBytes > MAX_CONFIG_BYTES) {
    throw new ConfigWriteError("config_too_large");
  }
  const chunks: Buffer[] = [];
  let total = 0;
  const chunk = Buffer.allocUnsafe(Math.min(64 * 1024, maxBytes + 1));
  for (;;) {
    const remaining = maxBytes + 1 - total;
    const { bytesRead } = await handle.read(chunk, 0, Math.min(chunk.length, remaining), null);
    if (bytesRead === 0) break;
    total += bytesRead;
    if (total > maxBytes) throw new ConfigWriteError("config_too_large");
    chunks.push(Buffer.from(chunk.subarray(0, bytesRead)));
  }
  return Buffer.concat(chunks, total);
}

async function fsyncDir(dir: string): Promise<void> {
  const handle = await open(dir, "r");
  try { await handle.sync(); } finally { await handle.close(); }
}

async function writeTempRename(file: string, text: string, mode: number): Promise<void> {
  const dir = path.dirname(file);
  const tmp = path.join(dir, `.mapr-write-${randomUUID()}.tmp`);
  const handle = await open(tmp, "wx", 0o600);
  try {
    try { await handle.writeFile(text, "utf8"); await handle.chmod(mode); await handle.sync(); } finally { await handle.close(); }
    await rename(tmp, file);
  } catch (err) {
    await rm(tmp, { force: true }).catch(() => {});
    throw err;
  }
  await fsyncDir(dir);
}

function backupName(file: string, index: number): string {
  return `${file}.mapr-backup.${index}`;
}

async function backupEntryIsSafe(file: string): Promise<boolean> {
  let st;
  try { st = await lstat(file); } catch (err: any) {
    if (err?.code === "ENOENT") return false;
    throw new ConfigWriteError("config_backup_failed");
  }
  if (st.isSymbolicLink() || !st.isFile() || st.nlink !== 1 || st.size > MAX_CONFIG_BYTES) {
    throw new ConfigWriteError("config_backup_failed");
  }
  return true;
}

async function chmod(file: string, mode: number): Promise<void> {
  let handle: FileHandle;
  try {
    handle = await open(file, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  } catch {
    throw new ConfigWriteError("config_backup_failed");
  }
  try {
    const st = await handle.stat();
    if (!st.isFile() || st.nlink !== 1) throw new ConfigWriteError("config_backup_failed");
    await handle.chmod(mode);
  } catch (err) {
    if (err instanceof ConfigWriteError) throw err;
    throw new ConfigWriteError("config_backup_failed");
  } finally {
    await handle.close().catch(() => {});
  }
}

async function rotateBackups(file: string): Promise<void> {
  const backupText = await readConfigTextIfSafe(file);
  if (backupText === null) throw new ConfigWriteError("config_backup_failed");
  await rm(backupName(file, 5), { force: true }).catch(() => {});
  for (let i = 4; i >= 1; i -= 1) {
    const source = backupName(file, i);
    if (!await backupEntryIsSafe(source)) continue;
    const destination = backupName(file, i + 1);
    await rename(source, destination).catch((err: any) => {
      if (err?.code !== "ENOENT") throw new ConfigWriteError("config_backup_failed");
    });
    await chmod(destination, 0o600);
  }
  await writeTempRename(backupName(file, 1), backupText, 0o600).catch(() => { throw new ConfigWriteError("config_backup_failed"); });
  await chmod(backupName(file, 1), 0o600);
}

async function restoreBackup(file: string, mode: number): Promise<void> {
  try {
    const backup = await readConfigTextIfSafe(backupName(file, 1));
    if (backup !== null) await writeTempRename(file, backup, mode);
  } catch {
    // 原文件多数情况下还未被替换；恢复失败时保留原始错误，不伪装成功。
  }
}


/** 白名单根目录内部任一已存在祖先都不能是符号链接；否则路径虽然字面上在家目录内，实际写入会逃逸。 */
async function chkA(root: string, rel: string): Promise<void> {
  let cur = root;
  for (const part of rel.split(path.sep).slice(0, -1)) {
    cur = path.join(cur, part);
    try {
      const st = await lstat(cur);
      if (st.isSymbolicLink()) throw new ConfigWriteError("config_symlink_rejected");
      if (!st.isDirectory()) throw new ConfigWriteError("config_parent_invalid");
    } catch (err: any) {
      if (err instanceof ConfigWriteError) throw err;
      if (err?.code === "ENOENT") return;
      throw new ConfigWriteError("config_stat_failed");
    }
  }
}

export async function assertNoSymlinkWithin(rootDir: string, file: string): Promise<void> {
  if (
    typeof rootDir !== "string" || typeof file !== "string" ||
    !rootDir || !file || rootDir.includes("\0") || file.includes("\0")
  ) {
    throw new ConfigWriteError("unsafe_config_path");
  }
  const root = path.resolve(rootDir);
  const target = path.resolve(file);
  const rel = path.relative(root, target);
  if (rel.startsWith("..") && rel !== ".." && !rel.startsWith(`..${path.sep}`)) return chkA(root, rel);
  if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) throw new ConfigWriteError("unsafe_config_path");
  let cur = root;
  for (const part of rel.split(path.sep).slice(0, -1)) {
    cur = path.join(cur, part);
    try {
      const st = await lstat(cur);
      if (st.isSymbolicLink()) throw new ConfigWriteError("config_symlink_rejected");
      if (!st.isDirectory()) throw new ConfigWriteError("config_parent_invalid");
    } catch (err: any) {
      if (err instanceof ConfigWriteError) throw err;
      if (err?.code === "ENOENT") return;
      throw new ConfigWriteError("config_stat_failed");
    }
  }
}

type AtomicEditDecision = { action: "noop" } | { action: "write"; text: string };
interface AtomicEditOptions {
  purgeBackupsAfterSuccess?: boolean;
}

async function purgeConfigBackups(file: string): Promise<void> {
  for (let index = 1; index <= 5; index += 1) {
    await rm(backupName(file, index), { force: true }).catch(() => { throw new ConfigWriteError("config_backup_failed"); });
  }
}

function sameFileVersion(before: Stats | null, after: Stats | null): boolean {
  if (!before || !after) return before === after;
  return before.dev === after.dev && before.ino === after.ino && before.size === after.size &&
    before.mtimeMs === after.mtimeMs && before.ctimeMs === after.ctimeMs;
}

async function atomicEditUnlocked(
  file: string,
  editor: (current: string | null) => Promise<AtomicEditDecision> | AtomicEditDecision,
  options: AtomicEditOptions = {}
): Promise<boolean> {
  const dir = path.dirname(file);
  const parentBefore = await validateParentDirectory(dir);
  const st = await validateRegular(file);
  const current = st ? await readConfigTextIfSafe(file) : null;
  const decision = await editor(current);
  if (st && !(await validateParentDirectory(dir))) throw new ConfigWriteError("config_parent_invalid");
  if (!sameFileVersion(st, await validateRegular(file))) throw new ConfigWriteError("config_changed");
  if (!decision || typeof decision !== "object" || (decision.action !== "noop" && decision.action !== "write")) {
    throw new ConfigWriteError("config_write_failed");
  }
  if (decision.action === "noop") {
    if (options.purgeBackupsAfterSuccess) await purgeConfigBackups(file);
    return false;
  }
  if (typeof decision.text !== "string") throw new ConfigWriteError("config_write_failed");
  if (Buffer.byteLength(decision.text, "utf8") > MAX_CONFIG_BYTES) throw new ConfigWriteError("config_too_large");
  if (!st) {
    if (!parentBefore) await mkdir(dir, { recursive: true, mode: 0o700 });
    const parentAfter = await validateParentDirectory(dir);
    if (!parentAfter) throw new ConfigWriteError("config_parent_invalid");
  }
  const mode = 0o600;
  if (st) await rotateBackups(file);
  try {
    await writeTempRename(file, decision.text, mode);
  } catch (err) {
    if (st) await restoreBackup(file, mode);
    throw err instanceof ConfigWriteError ? err : new ConfigWriteError("config_write_failed");
  }
  if (options.purgeBackupsAfterSuccess) await purgeConfigBackups(file);
  return true;
}

/** 同目录临时文件 + fsync + rename；同进程按规范化路径串行。失败时不把部分内容留在目标文件。 */
export async function atomicEditTextFile(
  file: string,
  editor: (current: string | null) => Promise<AtomicEditDecision> | AtomicEditDecision,
  options: AtomicEditOptions = {}
): Promise<{ changed: boolean }> {
  if (typeof file !== "string" || !file || file.includes("\0")) throw new ConfigWriteError("unsafe_config_path");
  const key = path.resolve(file);
  const previous = writeChains.get(key) ?? Promise.resolve();
  let changed = false;
  const run = previous.then(async () => { changed = await atomicEditUnlocked(key, editor, options); });
  const tail = run.catch(() => {});
  writeChains.set(key, tail);
  try { await run; } finally { if (writeChains.get(key) === tail) writeChains.delete(key); }
  return { changed };
}
