import { bytesToHex, hexToBytes } from "viem";
import type { RoomChecklistItem, RoomChecklistStatus } from "./domain/roomChecklist";

/**
 * 房间验收清单加密存储：
 * - 清单按 (roomId, identityAddress) 隔离，localStorage 中只存 AES-GCM 密文。
 * - 加密密钥由 HKDF 派生：密钥材料 = 已解锁会话秘密，salt = 身份地址，info = 房间 ID。
 * - 密钥材料只由调用方在内存中传入；身份锁定或退出后无法读取清单明文。
 * - 同一存储键的写入按顺序执行，快速连续改动不会让旧密文覆盖新密文。
 */

const CHECKLIST_KEY_PREFIX = "mapr-room-checklist-v1";

export interface RoomChecklistScope {
  roomId: string;
  identityAddress: string;
}

interface StoredChecklistRecord {
  v: 1;
  iv: string;
  ct: string;
}

type ChecklistStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;

const writeTails = new Map<string, Promise<void>>();

export function roomChecklistStorageKey(scope: RoomChecklistScope): string {
  return `${CHECKLIST_KEY_PREFIX}:${scope.roomId}:${scope.identityAddress.toLowerCase()}`;
}

function resolveStorage(storage?: ChecklistStorage): ChecklistStorage | undefined {
  return storage ?? (typeof localStorage !== "undefined" ? localStorage : undefined);
}

function enqueueWrite<T>(storageKey: string, write: () => Promise<T>): Promise<T> {
  const previous = writeTails.get(storageKey) ?? Promise.resolve();
  const result = previous.then(write, write);
  const tail = result.then(() => undefined, () => undefined);
  writeTails.set(storageKey, tail);
  void tail.then(() => {
    if (writeTails.get(storageKey) === tail) writeTails.delete(storageKey);
  });
  return result;
}

async function deriveChecklistKey(scope: RoomChecklistScope, material: string): Promise<CryptoKey> {
  const enc = new TextEncoder();
  const baseKey = await crypto.subtle.importKey("raw", enc.encode(material), "HKDF", false, [
    "deriveKey",
  ]);
  return crypto.subtle.deriveKey(
    {
      name: "HKDF",
      hash: "SHA-256",
      salt: enc.encode(`mapr-room-checklist:${scope.identityAddress.toLowerCase()}`) as unknown as BufferSource,
      info: enc.encode(`room:${scope.roomId}`) as unknown as BufferSource,
    },
    baseKey,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}

function isStatus(value: unknown): value is RoomChecklistStatus {
  return value === "doing" || value === "needs_review" || value === "done";
}

function parseItem(value: unknown): RoomChecklistItem | null {
  if (!value || typeof value !== "object") return null;
  const candidate = value as Record<string, unknown>;
  if (
    typeof candidate.id !== "string" || !candidate.id
    || typeof candidate.title !== "string" || !candidate.title
    || typeof candidate.assigneeLabel !== "string"
    || !isStatus(candidate.status)
    || typeof candidate.createdAt !== "string" || Number.isNaN(Date.parse(candidate.createdAt))
    || typeof candidate.updatedAt !== "string" || Number.isNaN(Date.parse(candidate.updatedAt))
  ) return null;
  return {
    id: candidate.id,
    title: candidate.title,
    assigneeLabel: candidate.assigneeLabel,
    status: candidate.status,
    createdAt: candidate.createdAt,
    updatedAt: candidate.updatedAt,
  };
}

function parseItems(plaintext: string): RoomChecklistItem[] {
  const parsed: unknown = JSON.parse(plaintext);
  if (!parsed || typeof parsed !== "object") throw new Error("bad checklist payload");
  const container = parsed as { v?: unknown; items?: unknown };
  if (container.v !== 1 || !Array.isArray(container.items)) throw new Error("bad checklist payload");
  const items: RoomChecklistItem[] = [];
  for (const value of container.items) {
    const item = parseItem(value);
    if (!item) throw new Error("bad checklist item");
    items.push(item);
  }
  return items;
}

function subtleCryptoAvailable(): boolean {
  return typeof crypto !== "undefined" && Boolean(crypto.subtle);
}

function checkedHexToBytes(value: string): Uint8Array {
  if (!/^0x(?:[0-9a-fA-F]{2})+$/u.test(value)) throw new Error("bad hex payload");
  return hexToBytes(value as `0x${string}`);
}

export async function saveEncryptedRoomChecklist(input: RoomChecklistScope & {
  keyMaterial: string | null;
  items: readonly RoomChecklistItem[];
  storage?: ChecklistStorage;
}): Promise<boolean> {
  const storage = resolveStorage(input.storage);
  const keyMaterial = input.keyMaterial;
  if (!storage || !keyMaterial || !subtleCryptoAvailable()) return false;
  const storageKey = roomChecklistStorageKey(input);
  try {
    return await enqueueWrite(storageKey, async () => {
      if (input.items.length === 0) {
        storage.removeItem(storageKey);
        return true;
      }
      const key = await deriveChecklistKey(input, keyMaterial);
      const iv = new Uint8Array(12);
      crypto.getRandomValues(iv);
      const ciphertext = await crypto.subtle.encrypt(
        { name: "AES-GCM", iv: iv as unknown as BufferSource },
        key,
        new TextEncoder().encode(JSON.stringify({ v: 1, items: input.items })),
      );
      const record: StoredChecklistRecord = { v: 1, iv: bytesToHex(iv), ct: bytesToHex(new Uint8Array(ciphertext)) };
      storage.setItem(storageKey, JSON.stringify(record));
      return true;
    });
  } catch {
    return false;
  }
}

export async function loadEncryptedRoomChecklist(input: RoomChecklistScope & {
  keyMaterial: string | null;
  storage?: ChecklistStorage;
}): Promise<RoomChecklistItem[] | null> {
  const storage = resolveStorage(input.storage);
  const keyMaterial = input.keyMaterial;
  if (!storage || !keyMaterial || !subtleCryptoAvailable()) return null;
  const storageKey = roomChecklistStorageKey(input);
  let raw: string | null;
  try {
    raw = storage.getItem(storageKey);
  } catch {
    return null;
  }
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as StoredChecklistRecord;
    if (parsed?.v !== 1 || typeof parsed.iv !== "string" || typeof parsed.ct !== "string") {
      throw new Error("bad checklist record");
    }
    const key = await deriveChecklistKey(input, keyMaterial);
    const plaintext = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: checkedHexToBytes(parsed.iv) as unknown as BufferSource },
      key,
      checkedHexToBytes(parsed.ct) as unknown as BufferSource,
    );
    return parseItems(new TextDecoder().decode(plaintext));
  } catch {
    try {
      storage.removeItem(storageKey);
    } catch {
      // 浏览器拒绝写入时，读取失败仍然安全地表现为空清单。
    }
    return null;
  }
}
