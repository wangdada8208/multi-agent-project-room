// 自包含本地加密存储核心（Wave 121C 预算拆分）：只依赖 noble/viem 密码原语，
// 不引用会话/身份模块。encryptedDrafts 复用同一核心保证草稿落盘格式不变；
// localPrefs 与恢复演练只依赖本核心，避免把整份草稿模块拉进设置页预加载图。
import { gcm } from "@noble/ciphers/aes";
import { hkdf } from "@noble/hashes/hkdf";
import { sha256 } from "@noble/hashes/sha256";
import { bytesToHex, hexToBytes } from "viem";
import {
  isPlainRecord,
  isSafeNonNegativeInt,
  isValidDraftRecordVersion,
  isValidHexPrefixed,
  isValidRoomStorageKey,
} from "../domain/xmtpE2eeAndSeatSyncGuards";

const encoder = new TextEncoder();
const decoder = new TextDecoder();

export interface SecureTextScope {
  roomId: string;
  identityAddress: string;
}

export interface SecureTextHandle {
  text: string;
  conflicted: boolean;
  save(nextText: string): void;
  close(): void;
}

export type SecureTextStorage = Pick<Storage, "getItem" | "setItem" | "removeItem" | "key" | "length">;

export function secureTextStorage(storage?: SecureTextStorage): SecureTextStorage | undefined {
  if (storage) return storage;
  try {
    return globalThis.localStorage;
  } catch {
    return undefined;
  }
}

function isHex(value: unknown): value is `0x${string}` {
  return typeof value === "string" && /^0x(?:[0-9a-f]{2})+$/i.test(value);
}

function decryptSecureText(raw: string, key: Uint8Array): string {
  const parsed: unknown = JSON.parse(raw);
  const validGeneration = !parsed || typeof parsed !== "object" || !("g" in parsed)
    || (typeof parsed.g === "number" && Number.isSafeInteger(parsed.g) && parsed.g >= 0);
  if (!parsed || typeof parsed !== "object" || !("v" in parsed) || (parsed.v !== 1 && parsed.v !== 2)
    || !("iv" in parsed) || !isHex(parsed.iv) || !("ct" in parsed) || !isHex(parsed.ct) || !validGeneration) {
    throw new Error("Invalid secure text record");
  }
  if (!isPlainRecord(parsed) || !isValidDraftRecordVersion(parsed.v)
    || !isValidHexPrefixed(parsed.iv) || !isValidHexPrefixed(parsed.ct)
    || ("g" in parsed && !isSafeNonNegativeInt(parsed.g))) {
    throw new Error("Invalid secure text record");
  }
  return decoder.decode(gcm(key, hexToBytes(parsed.iv)).decrypt(hexToBytes(parsed.ct)));
}

/**
 * 打开一段本地加密文本（多修订合并、冲突标记、代际过滤与草稿同源）。
 * generation 由调用方所属模块提供：草稿链路传会话代际，偏好链路传 0。
 */
export function openSecureText(
  scope: SecureTextScope,
  material: string | null,
  options: {
    keyPrefix: string;
    generation: number;
    generationForRecord?: (raw: string) => number | null;
    storage?: SecureTextStorage;
    onGenerationStale?: () => boolean;
  },
): SecureTextHandle | null {
  const storage = options.storage ?? secureTextStorage();
  if (!material || !storage) return null;
  if (!isValidRoomStorageKey(scope.roomId) || !isValidRoomStorageKey(scope.identityAddress)
    || !isValidRoomStorageKey(options.keyPrefix) || !isSafeNonNegativeInt(options.generation)) {
    return null;
  }
  const normalizedIdentity = scope.identityAddress.toLowerCase();
  const generation = options.generation;
  const key = hkdf(sha256, encoder.encode(material),
    encoder.encode(`mapr-draft:${normalizedIdentity}`), encoder.encode(`room:${scope.roomId}`), 32);
  const baseKey = `${options.keyPrefix}:${scope.roomId}:${normalizedIdentity}`;
  const revisionPrefix = `${baseKey}:revision:`;
  const candidates = [baseKey];
  for (let index = 0; index < storage.length; index += 1) {
    const candidate = storage.key(index);
    if (candidate?.startsWith(revisionPrefix)) candidates.push(candidate);
  }

  const recordGenerationOf = options.generationForRecord ?? (() => generation);
  let observed = new Map<string, string>();
  const recovered = new Set<string>();
  for (const candidate of candidates.sort()) {
    const raw = storage.getItem(candidate);
    if (raw === null) continue;
    const recordGeneration = recordGenerationOf(raw);
    if (recordGeneration === null || recordGeneration < generation) {
      if (storage.getItem(candidate) === raw) storage.removeItem(candidate);
      continue;
    }
    if (recordGeneration !== generation) continue;
    try {
      recovered.add(decryptSecureText(raw, key));
      observed.set(candidate, raw);
    } catch {
      if (storage.getItem(candidate) === raw) storage.removeItem(candidate);
    }
  }

  const text = [...recovered].join("\n\n");
  let lastText = text;
  let closed = false;
  const handle: SecureTextHandle = {
    text,
    conflicted: recovered.size > 1,
    save(nextText: string) {
      if (closed || nextText === lastText) return;
      if (options.onGenerationStale?.()) return;
      const next = new Map<string, string>();
      if (nextText) {
        const revision = `${Date.now()}-${crypto.randomUUID()}`;
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const ct = gcm(key, iv).encrypt(encoder.encode(nextText));
        const raw = JSON.stringify({ v: 2, g: generation, iv: bytesToHex(iv), ct: bytesToHex(ct) });
        const revisionKey = revisionPrefix + revision;
        storage.setItem(revisionKey, raw);
        next.set(revisionKey, raw);
      }
      for (const [revisionKey, raw] of observed) {
        if (storage.getItem(revisionKey) === raw) storage.removeItem(revisionKey);
      }
      observed = next;
      lastText = nextText;
    },
    close() {
      if (closed) return;
      closed = true;
      key.fill(0);
    },
  };
  return handle;
}

// ---- 本机未加密身份材料派生（原 encryptedDrafts 的 WebCrypto HKDF 路径，语义不变） ----
const DEVICE_DATABASE_NAME = "mapr-draft-device-security";
const DEVICE_STORE_NAME = "device-keys";
const DEVICE_HKDF_KEY_PREFIX = "hkdf-identity-v1";
const DRAFT_GENERATION_PREFIX = "mapr-draft-generation-v1";

function generationStorageKey(identityAddress: string): string {
  return `${DRAFT_GENERATION_PREFIX}:${encodeURIComponent(identityAddress.toLowerCase())}`;
}

function readGeneration(storage: SecureTextStorage | undefined, identityAddress: string): number {
  const target = storage ?? secureTextStorage();
  if (!target) return 0;
  try {
    const raw = target.getItem(generationStorageKey(identityAddress));
    if (!raw) return 0;
    const generation = Number(raw);
    return Number.isSafeInteger(generation) && generation >= 0 ? generation : 0;
  } catch {
    return 0;
  }
}

function isCryptoKey(value: unknown): value is CryptoKey {
  return Boolean(value && typeof value === "object" && "algorithm" in value && "type" in value && "usages" in value);
}

function idbRequest<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("IndexedDB request failed"));
  });
}

function idbTransactionDone(transaction: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(transaction.error ?? new Error("IndexedDB transaction failed"));
    transaction.onabort = () => reject(transaction.error ?? new Error("IndexedDB transaction aborted"));
  });
}

function openDeviceDatabase(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const request = indexedDB.open(DEVICE_DATABASE_NAME, 1);
      request.onupgradeneeded = () => {
        if (!request.result.objectStoreNames.contains(DEVICE_STORE_NAME)) {
          request.result.createObjectStore(DEVICE_STORE_NAME);
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
      request.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

async function generateDeviceHkdfKey(): Promise<CryptoKey | null> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return null;
  const entropy = crypto.getRandomValues(new Uint8Array(32));
  try {
    return await subtle.importKey("raw", entropy, "HKDF", false, ["deriveBits"]);
  } catch {
    return null;
  } finally {
    entropy.fill(0);
  }
}

function deviceKeyId(identityAddress: string, generation: number): string {
  const base = `${DEVICE_HKDF_KEY_PREFIX}:${identityAddress}`;
  return generation === 0 ? base : `${base}:g${generation}`;
}

async function readDeviceKey(database: IDBDatabase, identityAddress: string, generation: number): Promise<CryptoKey | null> {
  const transaction = database.transaction(DEVICE_STORE_NAME, "readonly");
  const stored = await idbRequest<unknown>(transaction.objectStore(DEVICE_STORE_NAME).get(deviceKeyId(identityAddress, generation)));
  return isCryptoKey(stored) ? stored : null;
}

async function persistDeviceKeyIfFirst(database: IDBDatabase, identityAddress: string, generation: number, key: CryptoKey): Promise<CryptoKey> {
  const transaction = database.transaction(DEVICE_STORE_NAME, "readwrite");
  try {
    transaction.objectStore(DEVICE_STORE_NAME).add(key, deviceKeyId(identityAddress, generation));
    await idbTransactionDone(transaction);
    return key;
  } catch {
    try {
      return await readDeviceKey(database, identityAddress, generation) ?? key;
    } catch {
      return key;
    }
  }
}

async function loadPersistedDeviceKey(identityAddress: string, generation: number): Promise<CryptoKey | null> {
  const database = await openDeviceDatabase();
  if (!database) return null;
  try {
    const existing = await readDeviceKey(database, identityAddress, generation);
    if (existing) return existing;
    const generated = await generateDeviceHkdfKey();
    return generated ? persistDeviceKeyIfFirst(database, identityAddress, generation, generated) : null;
  } catch {
    return null;
  } finally {
    database.close();
  }
}

async function deriveMaterial(key: CryptoKey, identityAddress: string, generation: number): Promise<string | null> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return null;
  try {
    const bits = await subtle.deriveBits({
      name: "HKDF",
      hash: "SHA-256",
      salt: encoder.encode("mapr-draft-device-v1"),
      info: encoder.encode(`identity:${identityAddress.toLowerCase()}:generation:${generation}`),
    }, key, 256);
    const bytes = new Uint8Array(bits);
    try {
      return bytesToHex(bytes);
    } finally {
      bytes.fill(0);
    }
  } catch {
    return null;
  }
}

const deviceKeys = new Map<string, CryptoKey>();
const deviceKeyPromises = new Map<string, Promise<CryptoKey | null>>();
const fallbackMaterials = new Map<string, string>();

function fallbackMaterial(identityAddress: string, generation: number): string | null {
  const normalized = identityAddress.toLowerCase();
  const key = `${normalized}:g${generation}`;
  const existing = fallbackMaterials.get(key);
  if (existing) return existing;
  if (!globalThis.crypto?.getRandomValues) return null;
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  try {
    const material = bytesToHex(bytes);
    fallbackMaterials.set(key, material);
    return material;
  } finally {
    bytes.fill(0);
  }
}

export function unencryptedMaterialForIdentity(identityAddress: string): Promise<string | null> {
  const normalized = identityAddress.trim().toLowerCase();
  if (!normalized) return Promise.resolve(null);
  const generation = readGeneration(undefined, normalized);
  return (async () => {
    const cached = deviceKeys.get(normalized);
    let key = cached ?? null;
    if (!key) {
      let pending = deviceKeyPromises.get(normalized);
      if (!pending) {
        pending = (async () => {
          const loaded = await loadPersistedDeviceKey(normalized, generation);
          return loaded ?? await generateDeviceHkdfKey();
        })().finally(() => {
          if (deviceKeyPromises.get(normalized) === pending) deviceKeyPromises.delete(normalized);
        });
        deviceKeyPromises.set(normalized, pending);
      }
      key = await pending;
      if (key) deviceKeys.set(normalized, key);
    }
    const derived = key ? await deriveMaterial(key, normalized, generation) : null;
    return derived ?? fallbackMaterial(normalized, generation);
  })();
}
