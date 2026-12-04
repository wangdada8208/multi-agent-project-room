import { gcm } from "@noble/ciphers/aes";
import { hkdf } from "@noble/hashes/hkdf";
import { sha256 } from "@noble/hashes/sha256";
import { bytesToHex, hexToBytes } from "viem";
import { subscribeSessionInvalidation } from "./xmtpUnlockSession";

const DRAFT_KEY_PREFIX = "mapr-draft-v1";
const DEVICE_DATABASE_NAME = "mapr-draft-device-security";
const DEVICE_STORE_NAME = "device-keys";
const DEVICE_HKDF_KEY_PREFIX = "hkdf-identity-v1";
const encoder = new TextEncoder();
const decoder = new TextDecoder();

export interface DraftScope {
  roomId: string;
  identityAddress: string;
}

interface EncryptedDraftHandle {
  text: string;
  conflicted: boolean;
  save(nextText: string): void;
  close(): void;
}

type DraftStorage = Pick<Storage, "getItem" | "setItem" | "removeItem" | "key" | "length">;

export function draftStorageKey(scope: DraftScope): string {
  return `${DRAFT_KEY_PREFIX}:${scope.roomId}:${scope.identityAddress.toLowerCase()}`;
}

function draftStorage(): Storage | undefined {
  try {
    return globalThis.localStorage;
  } catch {
    return undefined;
  }
}

function isHex(value: unknown): value is `0x${string}` {
  return typeof value === "string" && /^0x(?:[0-9a-f]{2})+$/i.test(value);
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

function deviceHkdfKeyId(identityAddress: string): string {
  return `${DEVICE_HKDF_KEY_PREFIX}:${identityAddress}`;
}

async function readDeviceKey(database: IDBDatabase, identityAddress: string): Promise<CryptoKey | null> {
  const transaction = database.transaction(DEVICE_STORE_NAME, "readonly");
  const stored = await idbRequest<unknown>(transaction.objectStore(DEVICE_STORE_NAME).get(deviceHkdfKeyId(identityAddress)));
  return isCryptoKey(stored) ? stored : null;
}

async function persistDeviceKeyIfFirst(database: IDBDatabase, identityAddress: string, key: CryptoKey): Promise<CryptoKey> {
  const transaction = database.transaction(DEVICE_STORE_NAME, "readwrite");
  try {
    transaction.objectStore(DEVICE_STORE_NAME).add(key, deviceHkdfKeyId(identityAddress));
    await idbTransactionDone(transaction);
    return key;
  } catch {
    try {
      return await readDeviceKey(database, identityAddress) ?? key;
    } catch {
      return key;
    }
  }
}

async function deletePersistedDeviceKey(identityAddress: string): Promise<boolean> {
  const database = await openDeviceDatabase();
  if (!database) return true;
  try {
    const transaction = database.transaction(DEVICE_STORE_NAME, "readwrite");
    transaction.objectStore(DEVICE_STORE_NAME).delete(deviceHkdfKeyId(identityAddress));
    await idbTransactionDone(transaction);
    return true;
  } catch {
    return false;
  } finally {
    database.close();
  }
}

async function loadPersistedDeviceKey(identityAddress: string): Promise<CryptoKey | null> {
  const database = await openDeviceDatabase();
  if (!database) return null;
  try {
    const existing = await readDeviceKey(database, identityAddress);
    if (existing) return existing;
    const generated = await generateDeviceHkdfKey();
    return generated ? persistDeviceKeyIfFirst(database, identityAddress, generated) : null;
  } catch {
    return null;
  } finally {
    database.close();
  }
}

const identityDeviceKeys = new Map<string, CryptoKey>();
const identityDeviceKeyPromises = new Map<string, Promise<CryptoKey | null>>();
const identityDeviceKeyDeletions = new Map<string, Promise<boolean>>();
const identityDeviceKeyGenerations = new Map<string, number>();

function queueDeviceKeyDeletion(identityAddress: string): void {
  const previous = identityDeviceKeyDeletions.get(identityAddress) ?? Promise.resolve(true);
  const deletion = previous.catch(() => false).then((deleted) => deleted ? deletePersistedDeviceKey(identityAddress) : false);
  identityDeviceKeyDeletions.set(identityAddress, deletion);
  void deletion.finally(() => {
    if (identityDeviceKeyDeletions.get(identityAddress) === deletion) identityDeviceKeyDeletions.delete(identityAddress);
  });
}

function currentDeviceKey(identityAddress: string): Promise<CryptoKey | null> {
  const cached = identityDeviceKeys.get(identityAddress);
  if (cached) return Promise.resolve(cached);
  const existing = identityDeviceKeyPromises.get(identityAddress);
  if (existing) return existing;
  const generation = identityDeviceKeyGenerations.get(identityAddress) ?? 0;
  const promise = (async () => {
    const deletion = identityDeviceKeyDeletions.get(identityAddress);
    if (deletion && !await deletion.catch(() => false)) return null;
    const key = await loadPersistedDeviceKey(identityAddress) ?? await generateDeviceHkdfKey();
    const currentGeneration = identityDeviceKeyGenerations.get(identityAddress) ?? 0;
    if (!key || generation !== currentGeneration || !activeUnencryptedIdentities.has(identityAddress)) return null;
    identityDeviceKeys.set(identityAddress, key);
    return key;
  })().finally(() => {
    if (identityDeviceKeyPromises.get(identityAddress) === promise) identityDeviceKeyPromises.delete(identityAddress);
  });
  identityDeviceKeyPromises.set(identityAddress, promise);
  return promise;
}

async function deriveMaterialForIdentity(key: CryptoKey, identityAddress: string): Promise<string | null> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return null;
  try {
    const bits = await subtle.deriveBits({
      name: "HKDF",
      hash: "SHA-256",
      salt: encoder.encode("mapr-draft-device-v1"),
      info: encoder.encode(`identity:${identityAddress.toLowerCase()}`),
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

const identityMaterialPromises = new Map<string, Promise<string | null>>();
const fallbackIdentityMaterials = new Map<string, string>();
const activeUnencryptedIdentities = new Set<string>();

function fallbackMaterialForIdentity(identityAddress: string): string | null {
  const normalized = identityAddress.toLowerCase();
  const existing = fallbackIdentityMaterials.get(normalized);
  if (existing) return existing;
  if (!globalThis.crypto?.getRandomValues) return null;
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  try {
    const material = bytesToHex(bytes);
    fallbackIdentityMaterials.set(normalized, material);
    return material;
  } finally {
    bytes.fill(0);
  }
}

export function unencryptedDraftKeyMaterialForIdentity(identityAddress: string): Promise<string | null> {
  const normalized = identityAddress.trim().toLowerCase();
  if (!normalized) return Promise.resolve(null);
  activeUnencryptedIdentities.add(normalized);
  const existing = identityMaterialPromises.get(normalized);
  if (existing) return existing;
  const generation = identityDeviceKeyGenerations.get(normalized) ?? 0;
  const promise = (async () => {
    const key = await currentDeviceKey(normalized);
    if ((identityDeviceKeyGenerations.get(normalized) ?? 0) !== generation || !activeUnencryptedIdentities.has(normalized)) return null;
    const derived = key ? await deriveMaterialForIdentity(key, normalized) : null;
    if ((identityDeviceKeyGenerations.get(normalized) ?? 0) !== generation || !activeUnencryptedIdentities.has(normalized)) return null;
    return derived ?? fallbackMaterialForIdentity(normalized);
  })();
  identityMaterialPromises.set(normalized, promise);
  return promise;
}

function draftKeyBelongsToIdentity(key: string, identityAddress: string): boolean {
  if (!key.startsWith(`${DRAFT_KEY_PREFIX}:`)) return false;
  const revisionMarker = key.search(/:revision:\d+-[0-9a-f-]{36}$/i);
  const baseKey = revisionMarker === -1 ? key : key.slice(0, revisionMarker);
  return baseKey.endsWith(`:${identityAddress.toLowerCase()}`);
}

export function purgeDraftsForIdentity(identityAddress: string, storage: DraftStorage | undefined = draftStorage()): number {
  if (!storage) return 0;
  const keys: string[] = [];
  for (let index = 0; index < storage.length; index += 1) {
    const key = storage.key(index);
    if (key && draftKeyBelongsToIdentity(key, identityAddress)) keys.push(key);
  }
  for (const key of keys) storage.removeItem(key);
  return keys.length;
}

const activeDraftHandles = new Map<string, Set<EncryptedDraftHandle>>();

function trackDraftHandle(identityAddress: string, handle: EncryptedDraftHandle): Set<EncryptedDraftHandle> {
  let handles = activeDraftHandles.get(identityAddress);
  if (!handles) {
    handles = new Set();
    activeDraftHandles.set(identityAddress, handles);
  }
  handles.add(handle);
  return handles;
}

function untrackDraftHandle(identityAddress: string, handles: Set<EncryptedDraftHandle>, handle: EncryptedDraftHandle): void {
  handles.delete(handle);
  if (handles.size === 0 && activeDraftHandles.get(identityAddress) === handles) activeDraftHandles.delete(identityAddress);
}

export function retireUnencryptedDraftIdentity(identityAddress: string, storage: DraftStorage | undefined = draftStorage()): number {
  const normalized = identityAddress.trim().toLowerCase();
  for (const handle of [...activeDraftHandles.get(normalized) ?? []]) handle.close();
  activeDraftHandles.delete(normalized);
  identityMaterialPromises.delete(normalized);
  fallbackIdentityMaterials.delete(normalized);
  identityDeviceKeys.delete(normalized);
  identityDeviceKeyPromises.delete(normalized);
  identityDeviceKeyGenerations.set(normalized, (identityDeviceKeyGenerations.get(normalized) ?? 0) + 1);
  queueDeviceKeyDeletion(normalized);
  activeUnencryptedIdentities.delete(normalized);
  return purgeDraftsForIdentity(normalized, storage);
}

function identityFromStoredAuthUser(raw: string | null): string | null {
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || !("id" in parsed) || typeof parsed.id !== "string") return null;
    return parsed.id.toLowerCase();
  } catch {
    return null;
  }
}

function retireInactiveUnencryptedIdentities(activeIdentity: string | null): void {
  for (const identity of [...activeUnencryptedIdentities]) {
    if (identity !== activeIdentity) retireUnencryptedDraftIdentity(identity);
  }
}

subscribeSessionInvalidation((reason) => {
  if (reason !== "logout") return;
  retireInactiveUnencryptedIdentities(null);
});

if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === "mapr-auth-user") retireInactiveUnencryptedIdentities(identityFromStoredAuthUser(event.newValue));
  });
}

function decryptDraft(raw: string, key: Uint8Array): string {
  const parsed: unknown = JSON.parse(raw);
  if (!parsed || typeof parsed !== "object" || !("v" in parsed) || (parsed.v !== 1 && parsed.v !== 2)
    || !("iv" in parsed) || !isHex(parsed.iv) || !("ct" in parsed) || !isHex(parsed.ct)) {
    throw new Error("Invalid draft record");
  }
  return decoder.decode(gcm(key, hexToBytes(parsed.iv)).decrypt(hexToBytes(parsed.ct)));
}

export function openEncryptedDraft(scope: DraftScope, material: string | null, storage: DraftStorage | undefined = draftStorage()) {
  if (!material || !storage) return null;
  const key = hkdf(sha256, encoder.encode(material),
    encoder.encode(`mapr-draft:${scope.identityAddress.toLowerCase()}`), encoder.encode(`room:${scope.roomId}`), 32);
  const baseKey = draftStorageKey(scope);
  const revisionPrefix = `${baseKey}:revision:`;
  const candidates = [baseKey];
  for (let index = 0; index < storage.length; index += 1) {
    const candidate = storage.key(index);
    if (candidate?.startsWith(revisionPrefix)) candidates.push(candidate);
  }

  let observed = new Map<string, string>();
  const recovered = new Set<string>();
  for (const candidate of candidates.sort()) {
    const raw = storage.getItem(candidate);
    if (raw === null) continue;
    try {
      recovered.add(decryptDraft(raw, key));
      observed.set(candidate, raw);
    } catch {
      if (storage.getItem(candidate) === raw) storage.removeItem(candidate);
    }
  }

  const text = [...recovered].join("\n\n");
  let lastText = text;
  let closed = false;
  const normalizedIdentity = scope.identityAddress.toLowerCase();
  let registeredHandles: Set<EncryptedDraftHandle> | null = null;
  const handle: EncryptedDraftHandle = {
    text,
    conflicted: recovered.size > 1,
    save(nextText: string) {
      if (closed || nextText === lastText) return;
      const next = new Map<string, string>();
      if (nextText) {
        const revision = `${Date.now()}-${crypto.randomUUID()}`;
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const ct = gcm(key, iv).encrypt(encoder.encode(nextText));
        const raw = JSON.stringify({ v: 2, iv: bytesToHex(iv), ct: bytesToHex(ct) });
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
      if (registeredHandles) untrackDraftHandle(normalizedIdentity, registeredHandles, handle);
    },
  };
  registeredHandles = trackDraftHandle(normalizedIdentity, handle);
  return handle;
}
