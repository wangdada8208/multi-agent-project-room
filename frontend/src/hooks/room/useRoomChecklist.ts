import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import {
  nextRoomChecklistStatus,
  normalizeChecklistTitle,
  type RoomChecklistDraft,
  type RoomChecklistItem,
} from "../../lib/domain/roomChecklist";
import { loadEncryptedRoomChecklist, saveEncryptedRoomChecklist } from "../../lib/encryptedRoomChecklist";

export type RoomChecklistViewState = "unavailable" | "locked" | "loading" | "ready";

interface ReadyChecklistState {
  kind: "ready";
  items: readonly RoomChecklistItem[];
  persistenceFailed: boolean;
}

type SharedChecklistState =
  | { kind: "locked" }
  | { kind: "loading" }
  | ReadyChecklistState;

export interface RoomChecklistController {
  state: RoomChecklistViewState;
  items: readonly RoomChecklistItem[];
  persistenceFailed: boolean;
  addItem: (draft: RoomChecklistDraft) => RoomChecklistItem | null;
  renameItem: (id: string, title: string) => boolean;
  advanceItem: (id: string) => boolean;
  removeItem: (id: string) => boolean;
}

interface ChecklistScope {
  roomId: string;
  identityAddress: string;
}

interface ScopeRecord {
  state: SharedChecklistState;
  listeners: Set<() => void>;
  generation: number;
  writeVersion: number;
  keyMaterial: string | null;
}

const LOCKED_STATE: SharedChecklistState = { kind: "locked" };
const LOADING_STATE: SharedChecklistState = { kind: "loading" };
const EMPTY_ITEMS: readonly RoomChecklistItem[] = [];
const records = new Map<string, ScopeRecord>();

function checklistScopeKey(roomId: string, identityAddress: string): string {
  if (!roomId || !identityAddress) return "";
  return `${roomId}\n${identityAddress.toLowerCase()}`;
}

function getRecord(scopeKey: string): ScopeRecord {
  const existing = records.get(scopeKey);
  if (existing) return existing;
  const created: ScopeRecord = {
    state: LOADING_STATE,
    listeners: new Set(),
    generation: 0,
    writeVersion: 0,
    keyMaterial: null,
  };
  records.set(scopeKey, created);
  return created;
}

function notify(record: ScopeRecord): void {
  for (const listener of [...record.listeners]) listener();
}

function replaceState(record: ScopeRecord, state: SharedChecklistState): void {
  if (record.state === state) return;
  record.state = state;
  notify(record);
}

function subscribeScope(scopeKey: string, listener: () => void): () => void {
  if (!scopeKey) return () => {};
  const record = getRecord(scopeKey);
  record.listeners.add(listener);
  return () => {
    record.listeners.delete(listener);
    if (record.listeners.size > 0) return;
    record.generation += 1;
    record.keyMaterial = null;
    if (records.get(scopeKey) === record) records.delete(scopeKey);
  };
}

function snapshotScope(scopeKey: string): SharedChecklistState {
  if (!scopeKey) return LOADING_STATE;
  return records.get(scopeKey)?.state ?? LOADING_STATE;
}

function scopeKeyMaterialMatches(scopeKey: string, keyMaterial: string): boolean {
  return Boolean(scopeKey) && records.get(scopeKey)?.keyMaterial === keyMaterial;
}

function lockScope(scopeKey: string): void {
  const record = records.get(scopeKey);
  if (!record) return;
  record.generation += 1;
  record.keyMaterial = null;
  replaceState(record, LOCKED_STATE);
}

function isCurrentLoad(record: ScopeRecord, scopeKey: string, generation: number, keyMaterial: string): boolean {
  return records.get(scopeKey) === record
    && record.generation === generation
    && record.keyMaterial === keyMaterial;
}

function ensureScopeLoaded(scopeKey: string, scope: ChecklistScope, keyMaterial: string): void {
  const record = getRecord(scopeKey);
  if (record.keyMaterial === keyMaterial && record.state.kind !== "locked") return;
  const generation = record.generation + 1;
  record.generation = generation;
  record.keyMaterial = keyMaterial;
  replaceState(record, LOADING_STATE);
  void loadEncryptedRoomChecklist({ ...scope, keyMaterial })
    .then((items) => {
      if (!isCurrentLoad(record, scopeKey, generation, keyMaterial)) return;
      replaceState(record, { kind: "ready", items: items ?? [], persistenceFailed: false });
    })
    .catch(() => {
      if (!isCurrentLoad(record, scopeKey, generation, keyMaterial)) return;
      replaceState(record, { kind: "ready", items: [], persistenceFailed: false });
    });
}

function persistReadyItems(input: {
  scopeKey: string;
  scope: ChecklistScope;
  record: ScopeRecord;
  keyMaterial: string;
  items: readonly RoomChecklistItem[];
}): void {
  const { scopeKey, scope, record, keyMaterial, items } = input;
  const generation = record.generation;
  const writeVersion = record.writeVersion + 1;
  record.writeVersion = writeVersion;
  void saveEncryptedRoomChecklist({ ...scope, keyMaterial, items }).then((saved) => {
    if (!isCurrentLoad(record, scopeKey, generation, keyMaterial)) return;
    if (record.writeVersion !== writeVersion || record.state.kind !== "ready") return;
    const persistenceFailed = !saved;
    if (record.state.persistenceFailed === persistenceFailed) return;
    replaceState(record, { ...record.state, persistenceFailed });
  });
}

function mutateScope(input: {
  scopeKey: string;
  scope: ChecklistScope;
  keyMaterial: string;
  update: (items: readonly RoomChecklistItem[]) => readonly RoomChecklistItem[];
}): boolean {
  const record = records.get(input.scopeKey);
  if (!record || record.keyMaterial !== input.keyMaterial) return false;
  const current = record.state;
  if (current.kind !== "ready") return false;
  const items = input.update(current.items);
  if (items === current.items) return true;
  replaceState(record, { ...current, items });
  persistReadyItems({
    scopeKey: input.scopeKey,
    scope: input.scope,
    record,
    keyMaterial: input.keyMaterial,
    items,
  });
  return true;
}

function createChecklistItem(draft: RoomChecklistDraft): RoomChecklistItem | null {
  const title = normalizeChecklistTitle(draft.title);
  if (!title) return null;
  const now = new Date().toISOString();
  return {
    id: newItemId(),
    title,
    assigneeLabel: draft.assigneeLabel.trim().slice(0, 40) || "我",
    status: "doing",
    createdAt: now,
    updatedAt: now,
  };
}

function sameChecklistEntry(item: RoomChecklistItem, draft: RoomChecklistDraft): boolean {
  const title = normalizeChecklistTitle(draft.title);
  const assignee = draft.assigneeLabel.trim().slice(0, 40) || "我";
  return normalizeChecklistTitle(item.title).toLocaleLowerCase() === title.toLocaleLowerCase()
    && item.assigneeLabel.toLocaleLowerCase() === assignee.toLocaleLowerCase();
}

export type ActiveRoomChecklistWrite =
  | { kind: "added"; item: RoomChecklistItem }
  | { kind: "existing"; item: RoomChecklistItem };

function attachmentChecklistItemId(dedupeKey: string): string | null {
  const compact = dedupeKey.replace(/[^a-zA-Z0-9_-]/gu, "").slice(0, 80);
  return compact ? `attachment-${compact}` : null;
}

export function addItemToActiveRoomChecklist(roomId: string, draft: RoomChecklistDraft, options: { dedupeKey?: string } = {}): ActiveRoomChecklistWrite | null {
  const prefix = `${roomId}\n`;
  for (const [scopeKey, record] of records) {
    if (!scopeKey.startsWith(prefix) || !record.keyMaterial || record.state.kind !== "ready") continue;
    const title = normalizeChecklistTitle(draft.title);
    if (!title) return null;
    const dedupeId = options.dedupeKey ? attachmentChecklistItemId(options.dedupeKey) : null;
    const existing = dedupeId
      ? record.state.items.find((item) => item.id === dedupeId)
      : record.state.items.find((item) => sameChecklistEntry(item, draft));
    if (existing) return { kind: "existing", item: existing };
    const item = createChecklistItem(draft);
    if (!item) return null;
    if (dedupeId) item.id = dedupeId;
    const identityAddress = scopeKey.slice(prefix.length);
    const added = mutateScope({
      scopeKey,
      scope: { roomId, identityAddress },
      keyMaterial: record.keyMaterial,
      update: (items) => [item, ...items],
    });
    if (added) return { kind: "added", item };
  }
  return null;
}

function newItemId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = new Uint8Array(12);
  if (typeof crypto !== "undefined") crypto.getRandomValues(bytes);
  return `item-${Date.now().toString(36)}-${[...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("")}`;
}

export function useRoomChecklist({ roomId, identityAddress, keyMaterial }: {
  roomId: string;
  identityAddress?: string | null;
  keyMaterial?: string | null;
}): RoomChecklistController {
  const identity = identityAddress?.trim() ?? "";
  const scopeKey = useMemo(() => checklistScopeKey(roomId, identity), [roomId, identity]);
  const subscribe = useCallback((listener: () => void) => subscribeScope(scopeKey, listener), [scopeKey]);
  const getSnapshot = useCallback(() => snapshotScope(scopeKey), [scopeKey]);
  const storeState = useSyncExternalStore(subscribe, getSnapshot, () => LOADING_STATE);

  useEffect(() => {
    if (!scopeKey) return;
    if (!keyMaterial) {
      lockScope(scopeKey);
      return;
    }
    ensureScopeLoaded(scopeKey, { roomId, identityAddress: identity }, keyMaterial);
  }, [scopeKey, roomId, identity, keyMaterial]);

  const unlockedScope = Boolean(keyMaterial) && scopeKeyMaterialMatches(scopeKey, keyMaterial ?? "");
  const state: RoomChecklistViewState = !roomId || !identity
    ? "unavailable"
    : !keyMaterial
      ? "locked"
      : !unlockedScope
        ? "loading"
        : storeState.kind;
  const ready = state === "ready" && storeState.kind === "ready" && Boolean(keyMaterial);

  const commitItems = useCallback((update: (items: readonly RoomChecklistItem[]) => readonly RoomChecklistItem[]): boolean => {
    if (!ready || !keyMaterial) return false;
    return mutateScope({
      scopeKey,
      scope: { roomId, identityAddress: identity },
      keyMaterial,
      update,
    });
  }, [ready, keyMaterial, scopeKey, roomId, identity]);

  const addItem = useCallback((draft: RoomChecklistDraft): RoomChecklistItem | null => {
    if (!ready) return null;
    const item = createChecklistItem(draft);
    if (!item) return null;
    return commitItems((items) => [item, ...items]) ? item : null;
  }, [commitItems, ready]);

  const renameItem = useCallback((id: string, title: string): boolean => {
    const normalized = normalizeChecklistTitle(title);
    if (!normalized) return false;
    const now = new Date().toISOString();
    return commitItems((items) => items.map((item) => (
      item.id === id ? { ...item, title: normalized, updatedAt: now } : item
    )));
  }, [commitItems]);

  const advanceItem = useCallback((id: string): boolean => {
    const now = new Date().toISOString();
    return commitItems((items) => items.map((item) => (
      item.id === id ? { ...item, status: nextRoomChecklistStatus(item.status), updatedAt: now } : item
    )));
  }, [commitItems]);

  const removeItem = useCallback((id: string): boolean => (
    commitItems((items) => items.filter((item) => item.id !== id))
  ), [commitItems]);

  return {
    state,
    items: ready && storeState.kind === "ready" ? storeState.items : EMPTY_ITEMS,
    persistenceFailed: ready && storeState.kind === "ready" ? storeState.persistenceFailed : false,
    addItem,
    renameItem,
    advanceItem,
    removeItem,
  };
}
