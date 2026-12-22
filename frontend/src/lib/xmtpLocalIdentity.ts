import { bytesToHex, hexToBytes } from "viem";
import { generatePrivateKey, privateKeyToAccount } from "viem/accounts";
import type { Client, IdentifierKind, Signer } from "@xmtp/browser-sdk";
import { xmtpEnvFromVite } from "./xmtpEnv";
import {
  isPlainRecord,
  isValidHexPrefixed,
  isValidPbkdf2Iterations,
  isValidPrivateKeyHex,
} from "../domain/xmtpE2eeAndSeatSyncGuards";
import { currentUnlockedXmtpKey, finishLegacyXmtpMigration, hasLegacyXmtpMigration, legacyXmtpKeyForMigration, LEGACY_STORAGE_KEY, lockXmtpIdentity } from "./xmtpUnlockSession";

export {
  clearUnlockedXmtpKey,
  currentUnlockedXmtpKey,
  hasUnlockedXmtpKey,
  lockXmtpIdentity,
  LEGACY_STORAGE_KEY,
  SESSION_UNLOCK_STORAGE_KEY,
  setUnlockedXmtpKey,
} from "./xmtpUnlockSession";

export const VAULT_STORAGE_KEY = "mapr-xmtp-vault";
export const DEFAULT_PBKDF2_ITERATIONS = 310000;
export const XMTP_NETWORK_ERROR_MESSAGE = "暂时连不上加密网络，请稍后重试。";
export const XMTP_CLIENT_CREATE_TIMEOUT_MS = 15_000;

const identityErrorMessages = {
  "incorrect-password": "口令不对，请检查大小写后重试，或点下方重设这把房间锁",
  "missing-vault": "没有找到本机加密身份，请设置新口令",
  "unsupported-vault": "这台设备上的房间锁版本不受支持，请重设这把房间锁",
  "password-too-short": "新口令至少需要 10 个字符",
  "legacy-migration-interrupted": "请回到最先打开的标签页保存口令，或使用备份恢复原来的身份。若无法恢复，可重设这把房间锁",
  "invalid-legacy-identity": "原加密身份已损坏，请先恢复备份，不能自动替换身份",
  "identity-save-failed": "无法把加密身份保存到当前浏览器，请检查浏览器存储设置后重试",
} as const;

export type XmtpIdentityErrorCode = keyof typeof identityErrorMessages;

export class XmtpIdentityError extends Error {
  readonly code: XmtpIdentityErrorCode;

  constructor(code: XmtpIdentityErrorCode) {
    super(identityErrorMessages[code]);
    this.name = "XmtpIdentityError";
    this.code = code;
  }
}

export function xmtpIdentityErrorMessage(error: unknown): string {
  if (error instanceof XmtpIdentityError) return error.message;
  return "无法解锁本机加密身份，请稍后重试";
}

export interface EncryptedKeyVault {
  version: 1;
  salt: string;
  iv: string;
  ciphertext: string;
  iterations: number;
}

export async function unlockOrCreateInboxKey(
  password: string,
  storage: Pick<Storage, "getItem" | "setItem" | "removeItem"> = localStorage,
  iterations = DEFAULT_PBKDF2_ITERATIONS,
): Promise<string> {
  if (!isValidPbkdf2Iterations(iterations)) throw new XmtpIdentityError("identity-save-failed");
  const legacy = legacyXmtpKeyForMigration(storage);
  if (loadEncryptedVault(storage)) {
    finishLegacyXmtpMigration(storage);
    return unlockPrivateKey(password, storage);
  }
  if (password.length < 10) throw new XmtpIdentityError("password-too-short");
  if (legacy && !/^0x[0-9a-fA-F]{64}$/.test(legacy)) {
    throw new XmtpIdentityError("invalid-legacy-identity");
  }
  if (!legacy && hasLegacyXmtpMigration(storage)) throw new XmtpIdentityError("legacy-migration-interrupted");
  const key = legacy || generatePrivateKey();
  // Validate the legacy identity before changing storage.
  try {
    inboxAddress(key);
  } catch {
    throw new XmtpIdentityError("invalid-legacy-identity");
  }
  try {
    await storeEncryptedKey(key, password, storage, iterations);
    const confirmed = await unlockPrivateKey(password, storage);
    if (confirmed !== key) throw new XmtpIdentityError("identity-save-failed");
    finishLegacyXmtpMigration(storage);
    return confirmed;
  } catch (error) {
    if (error instanceof XmtpIdentityError && error.code !== "incorrect-password") throw error;
    throw new XmtpIdentityError("identity-save-failed");
  }
}

export async function deriveKey(
  password: string,
  salt: Uint8Array,
  iterations = DEFAULT_PBKDF2_ITERATIONS,
): Promise<CryptoKey> {
  const enc = new TextEncoder();
  const baseKey = await crypto.subtle.importKey(
    "raw",
    enc.encode(password),
    "PBKDF2",
    false,
    ["deriveKey"],
  );
  return crypto.subtle.deriveKey(
    {
      name: "PBKDF2",
      salt: salt as unknown as BufferSource,
      iterations,
      hash: "SHA-256",
    },
    baseKey,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}

export async function encryptPrivateKey(
  privateKey: string,
  password: string,
  iterations = DEFAULT_PBKDF2_ITERATIONS,
): Promise<EncryptedKeyVault> {
  const salt = new Uint8Array(16);
  crypto.getRandomValues(salt);
  const iv = new Uint8Array(12);
  crypto.getRandomValues(iv);

  const derivedKey = await deriveKey(password, salt, iterations);
  const enc = new TextEncoder();
  const ciphertextBuffer = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: iv as unknown as BufferSource },
    derivedKey,
    enc.encode(privateKey),
  );

  return {
    version: 1,
    salt: bytesToHex(salt),
    iv: bytesToHex(iv),
    ciphertext: bytesToHex(new Uint8Array(ciphertextBuffer)),
    iterations,
  };
}

function assertValidVaultCrypto(vault: EncryptedKeyVault): void {
  if (!isValidHexPrefixed(vault.salt) || !isValidHexPrefixed(vault.iv)
    || !isValidHexPrefixed(vault.ciphertext) || !isValidPbkdf2Iterations(vault.iterations)) {
    throw new XmtpIdentityError("unsupported-vault");
  }
}

export async function decryptPrivateKey(
  vault: EncryptedKeyVault,
  password: string,
): Promise<string> {
  if (vault.version !== 1) {
    throw new XmtpIdentityError("unsupported-vault");
  }
  assertValidVaultCrypto(vault);
  const salt = hexToBytes(vault.salt as `0x${string}`);
  const iv = hexToBytes(vault.iv as `0x${string}`);
  const ciphertext = hexToBytes(vault.ciphertext as `0x${string}`);

  const derivedKey = await deriveKey(password, salt, vault.iterations);
  try {
    const decryptedBuffer = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: iv as unknown as BufferSource },
      derivedKey,
      ciphertext as unknown as BufferSource,
    );
    const dec = new TextDecoder();
    return dec.decode(decryptedBuffer);
  } catch {
    throw new XmtpIdentityError("incorrect-password");
  }
}

export function saveEncryptedVault(
  vault: EncryptedKeyVault,
  storage?: Pick<Storage, "setItem">,
): void {
  const s = storage ?? (typeof localStorage !== "undefined" ? localStorage : undefined);
  s?.setItem(VAULT_STORAGE_KEY, JSON.stringify(vault));
}

function isValidVaultRecord(parsed: unknown): parsed is EncryptedKeyVault {
  return isPlainRecord(parsed)
    && parsed.version === 1
    && typeof parsed.salt === "string" && parsed.salt.length > 0
    && typeof parsed.iv === "string" && parsed.iv.length > 0
    && typeof parsed.ciphertext === "string" && parsed.ciphertext.length > 0
    && (parsed.iterations === undefined || isValidPbkdf2Iterations(parsed.iterations));
}

export function loadEncryptedVault(
  storage?: Pick<Storage, "getItem">,
): EncryptedKeyVault | null {
  const s = storage ?? (typeof localStorage !== "undefined" ? localStorage : undefined);
  const raw = s?.getItem(VAULT_STORAGE_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    if (parsed && parsed.version === 1 && parsed.ciphertext && parsed.salt && parsed.iv) {
      return isValidVaultRecord(parsed) ? parsed : null;
    }
    return null;
  } catch {
    return null;
  }
}

export function hasEncryptedVault(storage?: Pick<Storage, "getItem">): boolean {
  return loadEncryptedVault(storage) !== null;
}

export async function storeEncryptedKey(
  privateKey: string,
  password: string,
  storage?: Pick<Storage, "getItem" | "setItem">,
  iterations = DEFAULT_PBKDF2_ITERATIONS,
): Promise<void> {
  const vault = await encryptPrivateKey(privateKey, password, iterations);
  saveEncryptedVault(vault, storage);
}

export async function unlockPrivateKey(
  password: string,
  storage?: Pick<Storage, "getItem">,
): Promise<string> {
  const vault = loadEncryptedVault(storage);
  if (!vault) {
    throw new XmtpIdentityError("missing-vault");
  }
  return decryptPrivateKey(vault, password);
}

export function createBrowserSigner(privateKey: string): Signer {
  const account = privateKeyToAccount(privateKey as `0x${string}`);
  return {
    type: "EOA",
    getIdentifier: () => ({
      identifier: account.address,
      identifierKind: 0 as IdentifierKind,
    }),
    signMessage: async (message: string) => {
      const signature = await account.signMessage({ message });
      return hexToBytes(signature);
    },
  };
}

export function inboxAddress(privateKey: string): string {
  if (!isValidPrivateKeyHex(privateKey)) {
    throw new XmtpIdentityError("invalid-legacy-identity");
  }
  return privateKeyToAccount(privateKey as `0x${string}`).address.toLowerCase();
}

export interface XmtpClientCreationTask {
  promise: Promise<Client<any>>;
  cancel: () => void;
}

type XmtpClientFactory = (
  privateKey: string,
  captureWorker?: (worker: Worker) => void,
) => Promise<Client<any>>;

function createWithCapturedWorker<T>(create: () => Promise<T>, capture?: (worker: Worker) => void): Promise<T> {
  if (!capture) return create();
  const NativeWorker = globalThis.Worker;
  if (typeof NativeWorker !== "function") return create();
  const TrackedWorker = function (this: unknown, url: string | URL, options?: WorkerOptions) {
    const worker = new NativeWorker(url, options);
    capture(worker);
    return worker;
  } as unknown as typeof Worker;

  let patched = false;
  try {
    globalThis.Worker = TrackedWorker;
    patched = globalThis.Worker === TrackedWorker;
  } catch {
    patched = false;
  }
  if (!patched) return create();
  try {
    return create();
  } finally {
    globalThis.Worker = NativeWorker;
  }
}

export async function createLocalXmtpClient(
  privateKey: string,
  captureWorker?: (worker: Worker) => void,
): Promise<Client<any>> {
  const signer = createBrowserSigner(privateKey);
  const env = xmtpEnvFromVite(import.meta.env.VITE_XMTP_ENV as string | undefined);
  const { Client } = await import("@xmtp/browser-sdk");
  return createWithCapturedWorker(
    () => Client.create(signer, { env } as any),
    captureWorker,
  );
}

export function createLocalXmtpClientTask(
  privateKey: string,
  timeoutMs = XMTP_CLIENT_CREATE_TIMEOUT_MS,
  createClient: XmtpClientFactory = createLocalXmtpClient,
): XmtpClientCreationTask {
  const workers = new Set<Worker>();
  let cancelled = false;
  let settled = false;
  let resolvePromise!: (client: Client<any>) => void;
  let rejectPromise!: (error: Error) => void;

  const promise = new Promise<Client<any>>((resolve, reject) => {
    resolvePromise = resolve;
    rejectPromise = reject;
  });

  const terminateWorkers = () => {
    for (const worker of workers) worker.terminate();
  };
  const cancel = (error = new Error(XMTP_NETWORK_ERROR_MESSAGE)) => {
    if (settled) return;
    cancelled = true;
    settled = true;
    window.clearTimeout(timer);
    terminateWorkers();
    rejectPromise(error);
  };
  const timer = window.setTimeout(() => cancel(new Error(XMTP_NETWORK_ERROR_MESSAGE)), timeoutMs);

  void (async () => {
    if (cancelled) throw new Error(XMTP_NETWORK_ERROR_MESSAGE);
    return createClient(privateKey, (worker) => workers.add(worker));
  })().then((client) => {
    if (cancelled || settled) {
      client.close();
      return;
    }
    settled = true;
    window.clearTimeout(timer);
    resolvePromise(client);
  }, (error) => {
    terminateWorkers();
    if (!settled) {
      settled = true;
      window.clearTimeout(timer);
      rejectPromise(error instanceof Error ? error : new Error(XMTP_NETWORK_ERROR_MESSAGE));
    }
  });

  return { promise, cancel: () => cancel() };
}

const XMTP_WASM_URL = new URL(
  "../../node_modules/@xmtp/wasm-bindings/dist/bindings_wasm_bg.wasm",
  import.meta.url,
);

let prewarmPromise: Promise<void> | null = null;

/**
 * 用户明确表达解锁意图后预热加密模块：并行拉取浏览器 SDK 与 WASM 字节。
 * 预热失败只返回失败结果，不影响口令校验；真正的 client 初始化仍会按原路径重试。
 */
export function prewarmXmtpModule(): Promise<void> {
  if (prewarmPromise) return prewarmPromise;
  const sdk = import("@xmtp/browser-sdk").then(() => undefined);
  const wasm = typeof fetch === "undefined"
    ? Promise.resolve()
    : fetch(XMTP_WASM_URL, { cache: "force-cache", credentials: "same-origin" }).then(async (response) => {
        if (!response.ok) throw new Error(`WASM prewarm failed: ${response.status}`);
        await response.arrayBuffer();
      });
  prewarmPromise = Promise.allSettled([sdk, wasm]).then((results) => {
    if (results.some((result) => result.status === "rejected")) prewarmPromise = null;
  });
  return prewarmPromise;
}

// ── 当前页面内存中的已解锁身份 ──────────────

/** 破坏性重设本机加密身份：删除加密 vault、旧明文遗留值与所有解锁态。 */
export function resetLocalXmtpIdentity(
  storage: Pick<Storage, "removeItem"> | undefined = typeof localStorage !== "undefined" ? localStorage : undefined,
): void {
  storage?.removeItem(VAULT_STORAGE_KEY);
  storage?.removeItem(LEGACY_STORAGE_KEY);
  finishLegacyXmtpMigration(storage);
  lockXmtpIdentity();
}

/**
 * 使用已解锁的本机身份对消息做 EIP-191 personal_sign 签名。
 * 仅当本机加密身份已解锁时可用；私钥不离开本模块。
 */
export async function signXmtpMessage(message: string): Promise<string> {
  const privateKey = currentUnlockedXmtpKey();
  if (!privateKey) {
    throw new Error("加密身份未解锁：请先在聊天区输入口令解锁本机加密身份");
  }
  const account = privateKeyToAccount(privateKey as `0x${string}`);
  return account.signMessage({ message });
}
