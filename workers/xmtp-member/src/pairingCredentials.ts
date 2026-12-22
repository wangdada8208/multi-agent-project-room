import { createHash, randomUUID } from "node:crypto";
import { constants as fsConstants } from "node:fs";
import { lstat, open, rename, unlink } from "node:fs/promises";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { readStateFileNoFollow, writeJsonSecure } from "./secureFile.ts";
import { isPrintableAsciiText } from "./textBoundary.ts";

const ownershipFile = "pairing-keys.json";
const MAX_PAIRING_OWNERSHIP_BYTES = 16 * 1024;
const MAX_PAIRING_ENV_BYTES = 64 * 1024;
const ownedKeys = ["XMTP_WALLET_KEY", "XMTP_DB_ENCRYPTION_KEY"];
const digest = (value: string) => createHash("sha256").update(value).digest("hex");

type EnvLine = { line: string; key?: string; value?: string };

function parseEnvLines(contents: string): EnvLine[] {
  return contents.split(/(?<=\n)/).map((line) => {
    const assignment = /^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/.exec(line);
    return { line, key: assignment?.[1], value: assignment?.[2] };
  });
}

function envValues(lines: EnvLine[]): Map<string, string> {
  const values = new Map<string, string>();
  for (const { key, value } of lines) if (key && value !== undefined) values.set(key, value);
  return values;
}

function assertSecurePairingEnvInfo(info: { isFile(): boolean; mode: number; size: number }): void {
  if (!info.isFile() || (info.mode & 0o077)) throw new Error("insecure_pairing_file");
  if (info.size > MAX_PAIRING_ENV_BYTES) throw new Error("pairing_file_too_large");
}

async function readSecureEnvFile(envFile: string): Promise<{ contents: string } | null> {
  const handle = await open(envFile, fsConstants.O_RDONLY | fsConstants.O_NOFOLLOW).catch((error: NodeJS.ErrnoException) => {
    if (error.code === "ENOENT") return null;
    throw error;
  });
  if (!handle) return null;
  try {
    const info = await handle.stat();
    assertSecurePairingEnvInfo(info);
    const contents = await handle.readFile("utf8");
    if (Buffer.byteLength(contents, "utf8") > MAX_PAIRING_ENV_BYTES) throw new Error("pairing_file_too_large");
    if (contents.includes("\ufffd")) throw new Error("invalid_pairing_file_encoding");
    return { contents };
  } finally {
    await handle.close();
  }
}

async function readFile(envFile: string, _encoding: "utf8"): Promise<string> {
  const current = await readSecureEnvFile(envFile);
  if (!current) throw new Error("pairing_changed");
  return current.contents;
}

async function replaceEnvFileAtomic(envFile: string, original: string, contents: string): Promise<void> {
  if (Buffer.byteLength(contents, "utf8") > MAX_PAIRING_ENV_BYTES) throw new Error("pairing_file_too_large");
  const tmp = path.join(path.dirname(envFile), `.mapr-env-${randomUUID()}`);
  const handle = await open(tmp, "wx", 0o600);
  try {
    try {
      await handle.writeFile(contents);
      await handle.sync();
    } finally {
      await handle.close();
    }
    if (await readFile(envFile, "utf8") !== original) throw new Error("pairing_changed");
    await rename(tmp, envFile);
    const dirHandle = await open(path.dirname(envFile), "r");
    try {
      await dirHandle.sync();
    } finally {
      await dirHandle.close();
    }
  } finally {
    await unlink(tmp).catch(() => {});
  }
}

const PAIRING_MAGIC_KEYS = new Set(["__proto__", "constructor", "prototype"]);

export async function recordPairingKeys(stateDir: string, seatId: string, values: ReadonlyMap<string, string>,
  generated: readonly string[]) {
  if (typeof stateDir !== "string" || !stateDir || stateDir.includes("\0") || typeof seatId !== "string" || !seatId || /[\r\n\0]/.test(seatId)) {
    throw new Error("invalid_pairing_keys");
  }
  if (!Array.isArray(generated) || generated.some((key) => typeof key !== "string" || PAIRING_MAGIC_KEYS.has(key))) {
    throw new Error("invalid_pairing_keys");
  }
  const keys = Object.fromEntries(generated.map((key) => [key, digest(values.get(key) || "")]));
  await writeJsonSecure(path.join(stateDir, ownershipFile), { seatId, keys });
}

const PAIRING_ENV_LOCK_STALE_MS = 30_000;
const PAIRING_ENV_LOCK_WAIT_MS = 5_000;

function errorCode(error: unknown): string | undefined {
  if (!error || typeof error !== "object" || !("code" in error)) return undefined;
  const code = Reflect.get(error, "code");
  return typeof code === "string" ? code : undefined;
}

type PairingEnvLockIdentity = { dev: number; ino: number; mtimeMs: number; token: string | null };

const PAIRING_ENV_LOCK_TOKEN_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

async function pairingEnvLockIdentity(lockFile: string): Promise<PairingEnvLockIdentity | null> {
  const info = await lstat(lockFile).catch(() => null);
  if (!info) return null;
  let token: string | null = null;
  if (info.isFile() && info.size <= 128) {
    const handle = await open(lockFile, fsConstants.O_RDONLY | fsConstants.O_NOFOLLOW).catch(() => null);
    if (handle) {
      try {
        const opened = await handle.stat();
        if (
          opened.isFile() && opened.dev === info.dev && opened.ino === info.ino &&
          opened.mtimeMs === info.mtimeMs && opened.size === info.size
        ) {
          const text = (await handle.readFile("utf8")).trim();
          if (PAIRING_ENV_LOCK_TOKEN_RE.test(text)) token = text;
        }
      } catch {
        token = null;
      } finally {
        await handle.close().catch(() => {});
      }
    }
  }
  return { dev: info.dev, ino: info.ino, mtimeMs: info.mtimeMs, token };
}

function samePairingEnvLock(left: PairingEnvLockIdentity, right: PairingEnvLockIdentity): boolean {
  if (left.token || right.token) return left.token === right.token;
  return left.dev === right.dev && left.ino === right.ino;
}

async function removePairingEnvLockIfOwned(lockFile: string, owned: PairingEnvLockIdentity): Promise<void> {
  const current = await pairingEnvLockIdentity(lockFile);
  if (current && samePairingEnvLock(current, owned)) await unlink(lockFile).catch(() => {});
}

export async function acquirePairingEnvLock(envFile: string): Promise<() => Promise<void>> {
  const lockFile = `${envFile}.rotate-lock`;
  const started = performance.now();
  for (;;) {
    let handle;
    try {
      handle = await open(lockFile, "wx", 0o600);
    } catch (error) {
      if (errorCode(error) !== "EEXIST") throw error;
      const before = await pairingEnvLockIdentity(lockFile);
      if (!before) continue;
      if (Date.now() - before.mtimeMs >= PAIRING_ENV_LOCK_STALE_MS) {
        const current = await pairingEnvLockIdentity(lockFile);
        if (current && current.dev === before.dev && current.ino === before.ino && current.mtimeMs === before.mtimeMs) {
          if (samePairingEnvLock(current, before)) await unlink(lockFile).catch(() => {});
          if (!(await pairingEnvLockIdentity(lockFile))) continue;
        }
      }
      if (performance.now() - started >= PAIRING_ENV_LOCK_WAIT_MS) throw new Error("pairing_rotation_locked");
      await sleep(5);
      continue;
    }
    const ownerToken = randomUUID();
    try {
      await handle.writeFile(`${ownerToken}\n`, "utf8");
      await handle.close();
    } catch {
      await handle.close().catch(() => {});
      await unlink(lockFile).catch(() => {});
      throw new Error("pairing_rotation_locked");
    }
    const owned = await pairingEnvLockIdentity(lockFile);
    if (!owned) throw new Error("pairing_rotation_locked");
    if (owned.token !== ownerToken) throw new Error("pairing_rotation_locked");
    return () => removePairingEnvLockIfOwned(lockFile, owned);
  }
}

export type PairingTokenRotation = "rotated" | "already_rotated" | "not_applicable";

/** Atomically rotate the durable copy of one seat's hub/agent token in the pairing env file. */
export async function rotatePairingToken(options: {
  envFile: string;
  seatId: string;
  previousToken: string;
  nextToken: string;
}): Promise<PairingTokenRotation> {
  const { envFile, seatId, previousToken, nextToken } = options;
  if (typeof envFile !== "string" || !envFile || envFile.includes("\0")) throw new Error("invalid_pairing_token_rotation");
  if (typeof seatId !== "string" || typeof previousToken !== "string" || typeof nextToken !== "string") throw new Error("invalid_pairing_token_rotation");
  if (!seatId || !previousToken || !nextToken || /[\r\n\0]/.test(nextToken)) throw new Error("invalid_pairing_token_rotation");
  if (/[\r\n\0]/.test(previousToken)) throw new Error("invalid_pairing_token_rotation");
  if (!isPrintableAsciiText(nextToken, 4096)) throw new Error("invalid_pairing_token_rotation");
  if (/['"`#]/.test(nextToken)) throw new Error("invalid_pairing_token_rotation");
  let release: () => Promise<void>;
  try {
    release = await acquirePairingEnvLock(envFile);
  } catch (error) {
    if (errorCode(error) === "ENOENT") return "not_applicable";
    throw error;
  }
  try {
    const stored = await readSecureEnvFile(envFile);
    if (!stored) return "not_applicable";
    const lines = parseEnvLines(stored.contents);
    const values = envValues(lines);
    const seatIds = lines.filter((l) => l.key === "MAPR_SEAT_ID" && l.value !== undefined).map((l) => l.value);
    if (seatIds.length !== 1) return "not_applicable";
    if (values.get("MAPR_SEAT_ID") !== seatId) return "not_applicable";

    const tokenKeys = new Set(["MAPR_AGENT_TOKEN", "HUB_TOKEN"]);
    const currentTokens = lines
      .filter((l) => l.key !== undefined && tokenKeys.has(l.key) && Boolean(l.value))
      .map((l) => l.value as string);
    if (currentTokens.length > 0 && currentTokens.every((value) => value === nextToken)) return "already_rotated";
    if (!currentTokens.includes(previousToken)) return "not_applicable";

    let replaced = false;
    const contents = lines.map(({ line, key, value }) => {
      if (!key || !tokenKeys.has(key) || value !== previousToken) return line;
      replaced = true;
      const valueIndex = line.indexOf(value, line.indexOf("=") + 1);
      return valueIndex >= 0 ? `${line.slice(0, valueIndex)}${nextToken}${line.slice(valueIndex + value.length)}` : line;
    }).join("");
    if (!replaced) return "not_applicable";
    await replaceEnvFileAtomic(envFile, stored.contents, contents);
    return "rotated";
  } finally {
    await release();
  }
}

async function readPairingOwnershipText(file: string): Promise<string> {
  try {
    const text = await readStateFileNoFollow(file, "Pairing key ownership", MAX_PAIRING_OWNERSHIP_BYTES, { requirePrivate: true });
    return text ?? "";
  } catch {
    return "";
  }
}

export async function clearRevokedPairing(options: { envFile: string; stateDir: string; seatId: string; token: string }) {
  const { envFile, stateDir, seatId, token } = options;
  if (!validClearPairingArgs(envFile, stateDir, seatId, token)) return;
  let release: () => Promise<void>;
  try { release = await acquirePairingEnvLock(envFile); } catch (error) {
    if (errorCode(error) === "ENOENT") return;
    throw error;
  }
  try {
    const ownership = path.join(stateDir, ownershipFile);
    let recorded: unknown;
    try { const st = await lstat(ownership); if (st.isFile() && !(st.mode & 0o077)) recorded = JSON.parse(await readPairingOwnershipText(ownership)); } catch {}
    const owned = ownedKeysFromRecord(recorded, seatId);
    const stored = await readSecureEnvFile(envFile);
    if (!stored) return;
    const lines = parseEnvLines(stored.contents);
    const values = envValues(lines);
    if (!hasSingleSeatId(lines)) return;
    const valueOf = (key: string) => values.get(key);
    if (!seatId || !token || valueOf("MAPR_SEAT_ID") !== seatId ||
        (valueOf("MAPR_AGENT_TOKEN") !== token && valueOf("HUB_TOKEN") !== token)) return;
    const contents = lines.filter(({ key, value }) => {
      if (!key || !value) return true;
      if (key === "MAPR_SEAT_ID" && value === seatId) return false;
      if ((key === "MAPR_AGENT_TOKEN" || key === "HUB_TOKEN") && value === token) return false;
      if (key === "HUB_ROOM_ID" || key === "XMTP_GROUP_ID" || key === "XMTP_ALLOW_GROUP_MEMBERS") return false;
      const ownedHash = Object.getOwnPropertyDescriptor(owned, key)?.value;
      return !ownedKeys.includes(key) || ownedHash !== digest(value);
    }).filter(({ key }) =>
      key !== "MAPR_SEAT_ID" && key !== "MAPR_AGENT_TOKEN" && key !== "HUB_TOKEN"
    ).map(({ line }) => line).join("");
    await replaceEnvFileAtomic(envFile, stored.contents, contents);
    if (recorded && typeof recorded === "object" && "seatId" in recorded && recorded.seatId === seatId) {
      await unlink(ownership).catch(() => {});
    }
  } finally {
    await release();
  }
}

export function explicitRevocation(status: number, body: unknown): boolean {
  if ((status !== 401 && status !== 403) || !body || typeof body !== "object" || Array.isArray(body) || !("detail" in body)) return false;
  if (!Object.hasOwn(body, "detail")) return false;
  const detail = body.detail;
  if (typeof detail === "string") {
    return ["Helper token invalid", "Invalid token", "Inactive account", "User not found", "Account type mismatch",
      "revoked", "invalidated"].includes(detail);
  }
  if (!detail || typeof detail !== "object" || Array.isArray(detail) || !Object.hasOwn(detail, "code")) return false;
  return Boolean(detail && typeof detail === "object" && "code" in detail &&
    (detail.code === "revoked" || detail.code === "invalidated"));
}

function hasSingleSeatId(lines: EnvLine[]): boolean {
  return lines.filter((l) => l.key === "MAPR_SEAT_ID" && l.value !== undefined).length === 1;
}

function validClearPairingArgs(envFile: string, stateDir: string, seatId: string, token: string): boolean {
  return typeof envFile === "string" && envFile.length > 0 && !envFile.includes("\0")
    && typeof stateDir === "string" && stateDir.length > 0 && !stateDir.includes("\0")
    && typeof seatId === "string" && seatId.length > 0 && !/[\r\n\0]/.test(seatId)
    && typeof token === "string" && token.length > 0 && !/[\r\n\0]/.test(token);
}

function ownedKeysFromRecord(recorded: unknown, seatId: string): object {
  return recorded && typeof recorded === "object" && !Array.isArray(recorded) &&
    !Object.hasOwn(recorded, "__proto__") && "seatId" in recorded && Object.hasOwn(recorded, "seatId") && recorded.seatId === seatId &&
    "keys" in recorded && Object.hasOwn(recorded, "keys") && recorded.keys && typeof recorded.keys === "object" && !Array.isArray(recorded.keys)
    ? recorded.keys
    : {};
}
