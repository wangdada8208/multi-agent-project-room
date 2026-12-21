import { constants } from "node:fs";
import { lstat, open, realpath, unlink, type FileHandle } from "node:fs/promises";
import path from "node:path";
import { assertNoSymlinkedPathComponents, errnoCode, readStateFileNoFollow as readStateFileNoFollowWithLimit, writeJsonSecure } from "./secureFile.ts";

/**
 * 多外部账户登记（WP7）：.state/accounts.json 只保存账户元数据
 * {id, service, label, cred_path}——绝不存 token/secret，凭据本体在
 * credentials/ 目录下的独立 0600 JSON 文件里。
 */

const ACCOUNT_ID_RE = /^[a-zA-Z0-9._-]{1,64}$/;
const ACCOUNT_SERVICES = ["gmail", "google_calendar"] as const;
export type AccountService = (typeof ACCOUNT_SERVICES)[number];

export interface AccountEntry {
  id: string;
  service: AccountService;
  /** 给人看的账户名（如 "工作邮箱"），审批卡上展示。 */
  label: string;
  /** 凭据文件名——只允许相对凭据目录的纯文件名，绝不存绝对路径。 */
  cred_path: string;
}

const MAGIC_ACCOUNT_IDS = new Set([".", "..", "__proto__", "constructor", "prototype"]);

export function isAccountId(value: unknown): value is string {
  if (typeof value === "string" && MAGIC_ACCOUNT_IDS.has(value)) return false;
  return typeof value === "string" && ACCOUNT_ID_RE.test(value);
}

function isAccountService(value: unknown): value is AccountService {
  return typeof value === "string" && (ACCOUNT_SERVICES as readonly string[]).includes(value);
}

/** 凭据文件名字形：纯文件名 + .json，杜绝 ../、绝对路径与目录穿越。 */
export const CRED_FILE_RE = /^[a-zA-Z0-9._-]{1,128}\.json$/;

const LABEL_MAX = 64;
const LABEL_CONTROL_CHARS = /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u;
const CREDENTIAL_FILE_MAX_BYTES = 64 * 1024;
const CREDENTIAL_READ_CHUNK_BYTES = 8192;
const ACCOUNTS_STORE_MAX_BYTES = 8 * 1024 * 1024;

function readStateFileNoFollow(file: string, label: string): Promise<string | null> {
  return readStateFileNoFollowWithLimit(file, label, ACCOUNTS_STORE_MAX_BYTES);
}

function normalizeEntry(raw: any): AccountEntry | null {
  if (!okAcct(raw)) return null;
  if (!isAccountId(raw.id) || !isAccountService(raw.service)) return null;
  if (
    typeof raw.label !== "string" ||
    raw.label.length < 1 ||
    raw.label.length > LABEL_MAX ||
    LABEL_CONTROL_CHARS.test(raw.label)
  ) {
    return null;
  }
  if (typeof raw.cred_path !== "string" || !CRED_FILE_RE.test(raw.cred_path)) return null;
  // 只保留白名单四字段——就算有人往 accounts.json 里塞 token，load/add 都会把它剥掉。
  return { id: raw.id, service: raw.service, label: raw.label, cred_path: raw.cred_path };
}

const ACCOUNT_METADATA_KEYS = new Set(["id", "service", "label", "cred_path"]);

/**
 * cred_path 的安全解析：resolve 后必须严格落在 credDir 内；
 * 调用方已先过 CRED_FILE_RE（纯文件名），这里是纵深防御。
 */
export function resolveCredentialPath(credDir: string, credPath: string): string {
  if (typeof credDir !== "string" || credDir.trim().length === 0 || credDir.includes("\0")) {
    throw new Error("invalid_cred_dir");
  }
  if (typeof credPath !== "string" || !CRED_FILE_RE.test(credPath)) {
    throw new Error("invalid_cred_path");
  }
  const root = path.resolve(credDir);
  const resolved = path.resolve(root, credPath);
  if (resolved !== path.join(root, path.basename(credPath)) || !resolved.startsWith(root + path.sep)) {
    throw new Error("cred_path_escapes_root");
  }
  return resolved;
}

/**
 * 用已打开 fd 做全部凭据文件校验：最终路径不是 symlink、必须是 regular file、
 * 权限精确 0600、只有一个硬链接且尺寸有界。校验发生在 fstat 上，
 * 后续读取固定在同一 inode 上，消除 stat→read 的替换竞态。
 */
async function openCredentialFileNoFollow(file: string): Promise<FileHandle> {
  let precheck;
  try {
    precheck = await lstat(file);
  } catch (error) {
    if (errnoCode(error) === "ENOENT") throw new Error("cred_not_file");
    throw error;
  }
  if (precheck.isSymbolicLink()) throw new Error("cred_symlink");
  if (!precheck.isFile()) throw new Error("cred_not_file");
  let handle: FileHandle;
  try {
    handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW);
  } catch (error) {
    const code = errnoCode(error);
    if (code === "ELOOP") throw new Error("cred_symlink");
    if (code === "ENOENT") throw new Error("cred_not_file");
    throw error;
  }
  try {
    const st = await handle.stat();
    if (!st.isFile()) throw new Error("cred_not_file");
    if ((st.mode & 0o777) !== 0o600) throw new Error("cred_insecure_mode");
    if (st.nlink !== 1) throw new Error("cred_hardlink");
    if (st.size > CREDENTIAL_FILE_MAX_BYTES) throw new Error("cred_too_large");
    return handle;
  } catch (error) {
    await handle.close().catch(() => {});
    throw error;
  }
}

async function readOpenCredentialFile(handle: FileHandle): Promise<string> {
  const chunks: Buffer[] = [];
  let total = 0;
  for (;;) {
    const remaining = CREDENTIAL_FILE_MAX_BYTES + 1 - total;
    if (remaining <= 0) throw new Error("cred_too_large");
    const buffer = Buffer.alloc(Math.min(CREDENTIAL_READ_CHUNK_BYTES, remaining));
    const { bytesRead } = await handle.read(buffer, 0, buffer.length, total);
    if (bytesRead === 0) break;
    total += bytesRead;
    if (total > CREDENTIAL_FILE_MAX_BYTES) throw new Error("cred_too_large");
    chunks.push(buffer.subarray(0, bytesRead));
  }
  const bytes = Buffer.concat(chunks);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    throw new Error("cred_invalid_utf8");
  }
}

/** 读取单个 0600 凭据文件；用于已经由账户路由解析出的绝对路径。 */
export async function readCredentialFileNoFollow(file: string): Promise<string> {
  const handle = await openCredentialFileNoFollow(file);
  try {
    return await readOpenCredentialFile(handle);
  } finally {
    await handle.close();
  }
}

async function openVerifiedCredential(credDir: string, credPath: string): Promise<{ resolved: string; handle: FileHandle }> {
  const resolved = resolveCredentialPath(credDir, credPath);
  await assertNoSymlinkedPathComponents(path.resolve(credDir), () => new Error("cred_symlinked_root"));
  const rootReal = await realpath(path.resolve(credDir));
  const real = await realpath(resolved); // 文件不存在时此处先抛 ENOENT
  if (!real.startsWith(rootReal + path.sep)) throw new Error("cred_symlink_escapes_root");
  const handle = await openCredentialFileNoFollow(resolved);
  return { resolved, handle };
}

/** 读账户凭据 JSON（已过全部路径/权限校验）。返回的是 secret 材料——绝不写日志。 */
export async function readAccountCredentials(
  credDir: string,
  credPath: string
): Promise<Record<string, unknown>> {
  const { handle } = await openVerifiedCredential(credDir, credPath);
  let text: string;
  try {
    text = await readOpenCredentialFile(handle);
  } finally {
    await handle.close();
  }
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new Error("cred_malformed");
  }
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("cred_malformed");
  return raw as Record<string, unknown>;
}

export type AccountAddResult = "added" | "duplicate" | "invalid" | "full";
const DEFAULT_MAX_ACCOUNTS = 64;

export class AccountStore {
  private items: AccountEntry[] = [];
  private readonly file: string;
  private readonly maxAccounts: number;
  private operations: Promise<void> = Promise.resolve();

  constructor(file: string, options: { maxAccounts?: number } = {}) {
    this.file = file;
    this.maxAccounts = options.maxAccounts ?? DEFAULT_MAX_ACCOUNTS;
    if (!Number.isSafeInteger(this.maxAccounts) || this.maxAccounts <= 0) throw new Error("invalid_account_store_limit");
  }

  private enqueue<T>(operation: () => Promise<T>): Promise<T> {
    const run = this.operations.then(operation);
    this.operations = run.then(
      () => undefined,
      () => undefined
    );
    return run;
  }

  /** 损坏的 accounts.json 一律 fail closed——静默丢账户比报错更危险。 */
  async load(): Promise<void> {
    return this.enqueue(async () => {
      const text = await readStateFileNoFollow(this.file, "Accounts store");
      if (text === null) return;
      let raw: any;
      try {
        raw = JSON.parse(text);
      } catch {
        throw new Error("Accounts store is corrupt; refusing to load");
      }
      if (!Array.isArray(raw)) throw new Error("Accounts store is corrupt; refusing to load");
      let scrub = false;
      const seen = new Set<string>();
      const items = raw.flatMap((e) => {
        const n = normalizeEntry(e);
        if (n && Object.keys(e).some((key) => !ACCOUNT_METADATA_KEYS.has(key))) scrub = true;
        return n ? [n] : [];
      });
      if (items.length !== raw.length) throw new Error("Accounts store is corrupt; refusing to load");
      for (const item of items) {
        if (seen.has(item.id)) throw new Error("Accounts store is corrupt; refusing to load");
        seen.add(item.id);
      }
      const next = items.slice(-this.maxAccounts);
      if (items.length > this.maxAccounts) await writeJsonSecure(this.file, next);
      else if (scrub) await writeJsonSecure(this.file, next);
      this.items = next;
    });
  }

  list(): AccountEntry[] {
    return this.items.map((i) => ({ ...i }));
  }

  get(id: string): AccountEntry | null {
    const found = this.items.find((i) => i.id === id);
    return found ? { ...found } : null;
  }

  /** 同一 cred_path 可能被多个账户行共享——删凭据文件前先确认没人引用。 */
  credPathInUse(credPath: string): boolean {
    return this.items.some((i) => i.cred_path === credPath);
  }

  async add(entry: AccountEntry): Promise<AccountAddResult> {
    return this.enqueue(async () => {
      const normalized = normalizeEntry(entry);
      if (!normalized) return "invalid";
      if (this.items.some((i) => i.id === normalized.id)) return "duplicate";
      if (this.items.length >= this.maxAccounts) return "full";
      const previous = this.items.slice();
      this.items.push(normalized);
      try {
        await writeJsonSecure(this.file, this.items);
        return "added";
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  async remove(id: string): Promise<boolean> {
    if (typeof id !== "string" || id.length === 0) return false;
    return this.enqueue(async () => {
      const idx = this.items.findIndex((i) => i.id === id);
      if (idx === -1) return false;
      const previous = this.items.slice();
      this.items.splice(idx, 1);
      try {
        await writeJsonSecure(this.file, this.items);
        return true;
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }
}

/**
 * 删除账户对应的凭据文件——只在能通过全部路径校验时动手，
 * 文件已被外部挪走/换成目录时如实放弃，不追删。
 */
export async function removeCredentialFile(credDir: string, credPath: string): Promise<void> {
  try {
    const resolved = resolveCredentialPath(credDir, credPath);
    await assertNoSymlinkedPathComponents(path.resolve(credDir), () => new Error("cred_symlinked_root"));
    const rootReal = await realpath(path.resolve(credDir));
    const real = await realpath(resolved).catch(() => null);
    if (real === null || !real.startsWith(rootReal + path.sep)) return;
    await unlink(resolved);
  } catch {
    // 凭据清理是尽力而为：accounts.json 已去掉引用，残留文件由主人手工清。
  }
}

function isPlainAccountRecord(raw: unknown): raw is Record<string, unknown> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return false;
  const proto = Object.getPrototypeOf(raw);
  return proto === Object.prototype || proto === null;
}

function okAcct(raw: unknown): raw is Record<string, unknown> {
  return isPlainAccountRecord(raw) && hasOwnAccountFields(raw) && (typeof raw.label !== "string" || raw.label.trim().length > 0);
}

function hasOwnAccountFields(raw: Record<string, unknown>): boolean {
  return Object.hasOwn(raw, "id") && Object.hasOwn(raw, "service") && Object.hasOwn(raw, "label") && Object.hasOwn(raw, "cred_path");
}
