import { bytesToHex, hexToBytes } from "viem";
import {
  parseRoomChecklistEvent,
  type RoomChecklistEvent,
  type RoomChecklistItem,
  type RoomChecklistStatus,
  type RoomChecklistEventProvenance,
  serializeRoomChecklistEvent,
} from "./domain/roomChecklist";
import {
  isSafePlainRecord,
  parseSafeJsonObject,
  safeStorageGetItem,
  safeStorageRemoveItem,
} from "../domain/e2eeStorageAndTriageInvariants";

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

export interface RoomChecklistSnapshot {
  items: RoomChecklistItem[];
  sharedEvents: RoomChecklistEvent[];
  pendingEvents: RoomChecklistEvent[];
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

function parseItem(value: unknown, fallbackOrigin: "shared" | "local"): RoomChecklistItem | null {
  if (!value || typeof value !== "object") return null;
  if (!isSafePlainRecord(value)) return null;
  const candidate = value;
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
    version: typeof candidate.version === "number" && Number.isSafeInteger(candidate.version) && candidate.version >= 1 ? candidate.version : 1,
    actor: typeof candidate.actor === "string" && candidate.actor ? candidate.actor.slice(0, 80) : "本机旧条目",
    sourceMessageId: typeof candidate.sourceMessageId === "string" ? candidate.sourceMessageId : null,
    origin: candidate.origin === "shared" || candidate.origin === "local" ? candidate.origin : fallbackOrigin,
  };
}

function parseSnapshot(plaintext: string): RoomChecklistSnapshot {
  const parsed = parseSafeJsonObject(plaintext, 16);
  if (!parsed) throw new Error("bad checklist payload");
  const container = parsed as { v?: unknown; items?: unknown; sharedEvents?: unknown; pendingEvents?: unknown };
  if ((container.v !== 1 && container.v !== 2 && container.v !== 3) || !Array.isArray(container.items)) throw new Error("bad checklist payload");
  const items: RoomChecklistItem[] = [];
  for (const value of container.items) {
    const item = parseItem(value, container.v === 1 ? "local" : "shared");
    if (!item) throw new Error("bad checklist item");
    items.push(item);
  }
  const sharedEvents = container.v !== 1 && Array.isArray(container.sharedEvents)
    ? container.sharedEvents.map(parseRoomChecklistEvent).filter((event): event is RoomChecklistEvent => event !== null)
    : [];
  const pendingEvents = container.v === 3 && Array.isArray(container.pendingEvents)
    ? container.pendingEvents.map(parseRoomChecklistEvent).filter((event): event is RoomChecklistEvent => event !== null)
    : [];
  return { items, sharedEvents, pendingEvents };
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
  sharedEvents?: readonly RoomChecklistEvent[];
  pendingEvents?: readonly RoomChecklistEvent[];
  storage?: ChecklistStorage;
}): Promise<boolean> {
  const storage = resolveStorage(input.storage);
  const keyMaterial = input.keyMaterial;
  if (!storage || !keyMaterial || !subtleCryptoAvailable()) return false;
  const storageKey = roomChecklistStorageKey(input);
  try {
    return await enqueueWrite(storageKey, async () => {
      if (input.items.length === 0 && !input.sharedEvents?.length && !input.pendingEvents?.length) {
        storage.removeItem(storageKey);
        return true;
      }
      const key = await deriveChecklistKey(input, keyMaterial);
      const iv = new Uint8Array(12);
      crypto.getRandomValues(iv);
      const ciphertext = await crypto.subtle.encrypt(
        { name: "AES-GCM", iv: iv as unknown as BufferSource },
        key,
        new TextEncoder().encode(JSON.stringify({
          v: 3,
          items: input.items,
          sharedEvents: input.sharedEvents ?? [],
          pendingEvents: input.pendingEvents ?? [],
        })),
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
}): Promise<RoomChecklistSnapshot | null> {
  const storage = resolveStorage(input.storage);
  const keyMaterial = input.keyMaterial;
  if (!storage || !keyMaterial || !subtleCryptoAvailable()) return null;
  const storageKey = roomChecklistStorageKey(input);
  let raw: string | null;
  try {
    await writeTails.get(storageKey);
    raw = safeStorageGetItem(storage, storageKey);
  } catch {
    return null;
  }
  if (!raw) return null;
  try {
    const parsedObj = parseSafeJsonObject(raw, 4);
    if (!parsedObj) throw new Error("bad checklist record");
    const parsed = parsedObj as unknown as StoredChecklistRecord;
    if (parsed?.v !== 1 || typeof parsed.iv !== "string" || typeof parsed.ct !== "string") {
      throw new Error("bad checklist record");
    }
    const key = await deriveChecklistKey(input, keyMaterial);
    const plaintext = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: checkedHexToBytes(parsed.iv) as unknown as BufferSource },
      key,
      checkedHexToBytes(parsed.ct) as unknown as BufferSource,
    );
    return parseSnapshot(new TextDecoder().decode(plaintext));
  } catch {
    try {
      storage.removeItem(storageKey);
    } catch {
      safeStorageRemoveItem(storage, storageKey);
    }
    return null;
  }
}

interface ChecklistConversationLike {
  sendText(content: string, options?: { idempotencyKey?: string }): Promise<unknown>;
}

export const ROOM_CHECKLIST_TRANSPORT_READY_EVENT = "parlor:room-checklist-transport-ready";

const transports = new Map<string, ChecklistConversationLike>();
const listenersByRoom = new Map<string, Set<(event: RoomChecklistEvent, provenance: RoomChecklistEventProvenance) => void>>();

export function registerRoomChecklistTransport(groupId: string, conversation: ChecklistConversationLike): () => void {
  transports.set(groupId, conversation);
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(ROOM_CHECKLIST_TRANSPORT_READY_EVENT, { detail: { groupId } }));
  }
  return () => {
    if (transports.get(groupId) === conversation) transports.delete(groupId);
  };
}

export function roomChecklistTransportAvailable(groupId: string | null | undefined): boolean {
  return Boolean(groupId && transports.has(groupId));
}

export async function publishRoomChecklistEvent(groupId: string, event: RoomChecklistEvent): Promise<void> {
  const conversation = transports.get(groupId);
  if (!conversation) throw new Error("加密房间还没有准备好，稍后再试");
  await conversation.sendText(serializeRoomChecklistEvent(event), { idempotencyKey: `room-checklist-${event.eventId}` });
}

export function subscribeRoomChecklistEvents(
  roomId: string,
  listener: (event: RoomChecklistEvent, provenance: RoomChecklistEventProvenance) => void,
): () => void {
  let listeners = listenersByRoom.get(roomId);
  if (!listeners) {
    listeners = new Set();
    listenersByRoom.set(roomId, listeners);
  }
  listeners.add(listener);
  return () => {
    const current = listenersByRoom.get(roomId);
    current?.delete(listener);
    if (!current?.size) listenersByRoom.delete(roomId);
  };
}

export function receiveRoomChecklistEvent(event: RoomChecklistEvent, provenance: RoomChecklistEventProvenance): void {
  for (const listener of [...(listenersByRoom.get(event.roomId) ?? [])]) listener(event, provenance);
}
