import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import {
  isPlainObject,
  mergeChecklistOutbox,
  sanitizeChecklistDedupeKey,
} from "../../domain/roomHooksAndApiResilience";
import {
  bindRoomChecklistEvent,
  eventForChecklistItem,
  materializeRoomChecklistItems,
  mergeRoomChecklistEvents,
  nextRoomChecklistStatus,
  normalizeChecklistTitle,
  sortRoomChecklistItems,
  upsertRoomChecklistEvent,
  type RoomChecklistDraft,
  type RoomChecklistEvent,
  type RoomChecklistEventProvenance,
  type RoomChecklistItem,
} from "../../lib/domain/roomChecklist";
import {
  loadEncryptedRoomChecklist,
  publishRoomChecklistEvent,
  roomChecklistTransportAvailable,
  saveEncryptedRoomChecklist,
  subscribeRoomChecklistEvents,
  ROOM_CHECKLIST_TRANSPORT_READY_EVENT,
} from "../../lib/encryptedRoomChecklist";

export type RoomChecklistViewState = "unavailable" | "locked" | "loading" | "ready";
export type RoomChecklistSyncState = "idle" | "syncing" | "failed";

export interface RoomChecklistPublishDecision {
  canPublish: boolean;
  reason?: string;
}

export type RoomChecklistPublishGuard = () => Promise<boolean | RoomChecklistPublishDecision>;

export interface RoomChecklistPublishGate {
  state?: string;
  check: RoomChecklistPublishGuard;
}

interface ReadyChecklistState {
  kind: "ready";
  items: readonly RoomChecklistItem[];
  persistenceFailed: boolean;
  syncState: RoomChecklistSyncState;
  syncBlockReason: string | null;
  legacyCount: number;
}

type SharedChecklistState =
  | { kind: "locked" }
  | { kind: "loading" }
  | ReadyChecklistState;

export interface RoomChecklistController {
  state: RoomChecklistViewState;
  items: readonly RoomChecklistItem[];
  persistenceFailed: boolean;
  syncState: RoomChecklistSyncState;
  syncBlockReason: string | null;
  legacyCount: number;
  sharedAvailable: boolean;
  addItem: (draft: RoomChecklistDraft) => RoomChecklistItem | null;
  renameItem: (id: string, title: string) => boolean;
  advanceItem: (id: string) => boolean;
  removeItem: (id: string) => boolean;
  syncLegacyItems: () => Promise<boolean>;
  retrySync: () => void;
}

interface ChecklistScope {
  roomId: string;
  identityAddress: string;
}

interface PendingIncomingEvent {
  event: RoomChecklistEvent;
  provenance: RoomChecklistEventProvenance;
}

interface ScopeRecord {
  state: SharedChecklistState;
  listeners: Set<() => void>;
  generation: number;
  writeVersion: number;
  keyMaterial: string | null;
  winners: Map<string, RoomChecklistEvent>;
  legacyItems: RoomChecklistItem[];
  incomingEvents: PendingIncomingEvent[];
  outbox: RoomChecklistEvent[];
  flushing: boolean;
  xmtpGroupId: string | null;
  publishGuard: RoomChecklistPublishGuard | null;
  unsubscribeEvents: (() => void) | null;
  scope: ChecklistScope | null;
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
    winners: new Map(),
    legacyItems: [],
    incomingEvents: [],
    outbox: [],
    flushing: false,
    xmtpGroupId: null,
    publishGuard: null,
    unsubscribeEvents: null,
    scope: null,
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

function visibleItems(record: ScopeRecord): RoomChecklistItem[] {
  return sortRoomChecklistItems([...materializeRoomChecklistItems(record.winners), ...record.legacyItems]);
}

function readyState(record: ScopeRecord, previous?: ReadyChecklistState): ReadyChecklistState {
  return {
    kind: "ready",
    items: visibleItems(record),
    persistenceFailed: previous?.kind === "ready" ? previous.persistenceFailed : false,
    syncState: previous?.kind === "ready" ? previous.syncState : "idle",
    syncBlockReason: previous?.kind === "ready" ? previous.syncBlockReason : null,
    legacyCount: record.legacyItems.length,
  };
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
    record.winners.clear();
    record.legacyItems = [];
    record.incomingEvents = [];
    record.outbox = [];
    record.publishGuard = null;
    record.unsubscribeEvents?.();
    record.unsubscribeEvents = null;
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
  record.winners.clear();
  record.legacyItems = [];
  record.incomingEvents = [];
  record.outbox = [];
  replaceState(record, LOCKED_STATE);
}

function isCurrentLoad(record: ScopeRecord, scopeKey: string, generation: number, keyMaterial: string): boolean {
  return records.get(scopeKey) === record
    && record.generation === generation
    && record.keyMaterial === keyMaterial;
}

function applyEventToRecord(record: ScopeRecord, event: RoomChecklistEvent): boolean {
  const merged = upsertRoomChecklistEvent(record.winners, event);
  record.winners = merged.winners;
  return merged.changed;
}

function persistRecord(scopeKey: string, record: ScopeRecord, keyMaterial: string): void {
  if (!record.scope || record.state.kind !== "ready") return;
  const generation = record.generation;
  const writeVersion = record.writeVersion + 1;
  record.writeVersion = writeVersion;
  const items = record.state.items;
  const sharedEvents = [...record.winners.values()];
  const pendingEvents = [...record.outbox];
  void saveEncryptedRoomChecklist({ ...record.scope, keyMaterial, items, sharedEvents, pendingEvents }).then((saved) => {
    if (!isCurrentLoad(record, scopeKey, generation, keyMaterial)) return;
    if (record.writeVersion !== writeVersion || record.state.kind !== "ready") return;
    const persistenceFailed = !saved;
    if (record.state.persistenceFailed === persistenceFailed) return;
    replaceState(record, { ...record.state, persistenceFailed });
  });
}

function refreshReady(record: ScopeRecord, patch: Partial<Pick<ReadyChecklistState, "syncState" | "syncBlockReason">> = {}): void {
  if (record.state.kind !== "ready") return;
  replaceState(record, { ...record.state, ...patch, items: visibleItems(record), legacyCount: record.legacyItems.length });
}

function bindIncomingEvent(record: ScopeRecord, event: RoomChecklistEvent, provenance: RoomChecklistEventProvenance): RoomChecklistEvent | null {
  if (!record.scope) return null;
  return bindRoomChecklistEvent(event, provenance, {
    roomId: record.scope.roomId,
    xmtpGroupId: record.xmtpGroupId,
  });
}

function applyIncomingEvent(scopeKey: string, event: RoomChecklistEvent, provenance: RoomChecklistEventProvenance): void {
  const record = records.get(scopeKey);
  if (!record || !record.keyMaterial) return;
  if (record.state.kind === "loading") {
    record.incomingEvents.push({ event, provenance });
    return;
  }
  if (record.state.kind !== "ready") return;
  const bound = bindIncomingEvent(record, event, provenance);
  if (!bound) return;
  if (applyEventToRecord(record, bound)) {
    refreshReady(record);
    persistRecord(scopeKey, record, record.keyMaterial);
  }
}

class ChecklistPublishBlocked extends Error {
  constructor(readonly reason: string) {
    super(reason);
    this.name = "ChecklistPublishBlocked";
  }
}

const MISSING_PUBLISH_GUARD_REASON = "清单安全核对还没有准备好。为保护聊天内容，这条更新已保存在本机。";

async function missingPublishGuard(): Promise<RoomChecklistPublishDecision> {
  return { canPublish: false, reason: MISSING_PUBLISH_GUARD_REASON };
}

function publishDecision(value: boolean | RoomChecklistPublishDecision | undefined): RoomChecklistPublishDecision {
  if (typeof value === "boolean") return { canPublish: value };
  if (value && typeof value.canPublish === "boolean") return value;
  return { canPublish: false, reason: "发送前安全核对没有完成，这条清单更新已保存在本机。" };
}

async function publishWithGuard(record: ScopeRecord, groupId: string, event: RoomChecklistEvent): Promise<void> {
  if (record.publishGuard) {
    let decision: RoomChecklistPublishDecision;
    try {
      decision = publishDecision(await record.publishGuard());
    } catch {
      decision = { canPublish: false, reason: "发送前安全核对没有完成，这条清单更新已保存在本机。" };
    }
    if (!decision.canPublish) {
      throw new ChecklistPublishBlocked(decision.reason ?? "发送前安全核对没有完成，这条清单更新已保存在本机。");
    }
  }
  await publishRoomChecklistEvent(groupId, event);
}

function flushOutbox(scopeKey: string): void {
  const record = records.get(scopeKey);
  if (!record || record.flushing || record.state.kind !== "ready" || !record.keyMaterial) return;
  const event = record.outbox[0];
  if (!event) {
    if (record.state.syncState === "syncing") refreshReady(record, { syncState: "idle", syncBlockReason: null });
    return;
  }
  const groupId = record.xmtpGroupId;
  if (!groupId || !roomChecklistTransportAvailable(groupId)) {
    refreshReady(record, { syncState: "failed", syncBlockReason: null });
    return;
  }
  record.flushing = true;
  refreshReady(record, { syncState: "syncing", syncBlockReason: null });
  void publishWithGuard(record, groupId, event).then(() => {
    record.flushing = false;
    if (records.get(scopeKey) !== record || !record.keyMaterial) return;
    if (record.outbox[0]?.eventId === event.eventId) record.outbox.shift();
    if (record.outbox.length) {
      persistRecord(scopeKey, record, record.keyMaterial);
      flushOutbox(scopeKey);
    } else if (record.state.kind === "ready") {
      refreshReady(record, { syncState: "idle", syncBlockReason: null });
      persistRecord(scopeKey, record, record.keyMaterial);
    }
  }).catch((error) => {
    record.flushing = false;
    if (records.get(scopeKey) !== record || record.state.kind !== "ready") return;
    refreshReady(record, {
      syncState: "failed",
      syncBlockReason: error instanceof ChecklistPublishBlocked ? error.reason : null,
    });
  });
}

function commitSharedEvent(scopeKey: string, event: RoomChecklistEvent): boolean {
  const record = records.get(scopeKey);
  if (!record?.keyMaterial || record.state.kind !== "ready") return false;
  if (!applyEventToRecord(record, event)) return true;
  if (!record.outbox.some((pending) => pending.eventId === event.eventId)) record.outbox.push(event);
  refreshReady(record, { syncState: "syncing", syncBlockReason: null });
  persistRecord(scopeKey, record, record.keyMaterial);
  flushOutbox(scopeKey);
  return true;
}

function mutateLegacyItems(scopeKey: string, update: (items: readonly RoomChecklistItem[]) => readonly RoomChecklistItem[]): boolean {
  const record = records.get(scopeKey);
  if (!record?.keyMaterial || record.state.kind !== "ready") return false;
  const next = update(record.legacyItems);
  if (next === record.legacyItems) return true;
  record.legacyItems = [...next];
  refreshReady(record);
  persistRecord(scopeKey, record, record.keyMaterial);
  return true;
}

function ensureScopeLoaded(scopeKey: string, scope: ChecklistScope, keyMaterial: string): void {
  const record = getRecord(scopeKey);
  record.scope = scope;
  if (!record.unsubscribeEvents) {
    record.unsubscribeEvents = subscribeRoomChecklistEvents(scope.roomId, (event, provenance) => applyIncomingEvent(scopeKey, event, provenance));
  }
  if (record.keyMaterial === keyMaterial && record.state.kind !== "locked") return;
  const generation = record.generation + 1;
  record.generation = generation;
  record.keyMaterial = keyMaterial;
  replaceState(record, LOADING_STATE);
  void loadEncryptedRoomChecklist({ ...scope, keyMaterial })
    .then((snapshot) => {
      if (!isCurrentLoad(record, scopeKey, generation, keyMaterial)) return;
      const events = snapshot?.sharedEvents ?? [];
      const pendingEvents = mergeChecklistOutbox([], snapshot?.pendingEvents ?? [], scope.roomId);
      record.outbox = pendingEvents;
      record.winners = mergeRoomChecklistEvents([...events, ...pendingEvents]);
      record.legacyItems = (snapshot?.items ?? [])
        .filter((item) => item.origin === "local" || !record.winners.has(item.id))
        .map((item) => ({ ...item, origin: "local" as const }));
      for (const pending of record.incomingEvents.splice(0)) {
        const bound = bindIncomingEvent(record, pending.event, pending.provenance);
        if (bound) applyEventToRecord(record, bound);
      }
      replaceState(record, readyState(record));
      flushOutbox(scopeKey);
    })
    .catch(() => {
      if (!isCurrentLoad(record, scopeKey, generation, keyMaterial)) return;
      record.winners = new Map();
      record.legacyItems = [];
      replaceState(record, readyState(record));
    });
}

function createChecklistItem(draft: RoomChecklistDraft, shared: boolean): RoomChecklistItem | null {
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
    version: 1,
    actor: "我",
    sourceMessageId: draft.sourceMessageId ?? null,
    origin: shared ? "shared" : "local",
  };
}

function sameChecklistEntry(item: RoomChecklistItem, draft: RoomChecklistDraft): boolean {
  const title = normalizeChecklistTitle(draft.title);
  const assignee = draft.assigneeLabel.trim().slice(0, 40) || "我";
  return normalizeChecklistTitle(item.title).toLocaleLowerCase() === title.toLocaleLowerCase()
    && item.assigneeLabel.toLocaleLowerCase() === assignee.toLocaleLowerCase();
}

function actorForRecord(record: ScopeRecord): string {
  return record.scope?.identityAddress || "房间成员";
}

function itemEvent(record: ScopeRecord, item: RoomChecklistItem, roomId: string, patch: Partial<RoomChecklistItem>, deleted = false): RoomChecklistEvent {
  const next = { ...item, ...patch, updatedAt: new Date().toISOString() };
  const current = record.winners.get(item.id);
  return eventForChecklistItem({
    item: next,
    roomId,
    eventId: newItemId(),
    actor: actorForRecord(record),
    updatedAt: next.updatedAt,
    deleted,
    version: (current?.version ?? item.version ?? 1) + 1,
  });
}

export type ActiveRoomChecklistWrite =
  | { kind: "added"; item: RoomChecklistItem }
  | { kind: "existing"; item: RoomChecklistItem };

function attachmentChecklistItemId(dedupeKey: string): string | null {
  const compact = sanitizeChecklistDedupeKey(dedupeKey);
  return compact ? `attachment-${compact}` : null;
}

function commitItem(scopeKey: string, roomId: string, item: RoomChecklistItem): boolean {
  const record = records.get(scopeKey);
  if (!record?.keyMaterial || record.state.kind !== "ready") return false;
  if (record.xmtpGroupId) {
    return commitSharedEvent(scopeKey, eventForChecklistItem({
      item,
      roomId,
      eventId: newItemId(),
      actor: actorForRecord(record),
      updatedAt: item.updatedAt,
      version: 1,
    }));
  }
  return mutateLegacyItems(scopeKey, (items) => [{ ...item, origin: "local" }, ...items]);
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
    const item = createChecklistItem(draft, Boolean(record.xmtpGroupId));
    if (!item) return null;
    if (dedupeId) item.id = dedupeId;
    if (commitItem(scopeKey, roomId, item)) return { kind: "added", item };
  }
  return null;
}

function newItemId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = new Uint8Array(12);
  if (typeof crypto !== "undefined") crypto.getRandomValues(bytes);
  return `item-${Date.now().toString(36)}-${[...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("")}`;
}

export function useRoomChecklist({ roomId, identityAddress, keyMaterial, xmtpGroupId, publishGate }: {
  roomId: string;
  identityAddress?: string | null;
  keyMaterial?: string | null;
  xmtpGroupId?: string | null;
  publishGate?: RoomChecklistPublishGate;
}): RoomChecklistController {
  const identity = identityAddress?.trim() ?? "";
  const scopeKey = useMemo(() => checklistScopeKey(roomId, identity), [roomId, identity]);
  const subscribe = useCallback((listener: () => void) => subscribeScope(scopeKey, listener), [scopeKey]);
  const getSnapshot = useCallback(() => snapshotScope(scopeKey), [scopeKey]);
  const storeState = useSyncExternalStore(subscribe, getSnapshot, () => LOADING_STATE);

  useEffect(() => {
    if (!scopeKey) return;
    const onTransportReady = (event: Event) => {
      const detail = (event as CustomEvent<unknown>).detail;
      const groupId = isPlainObject(detail) && typeof detail.groupId === "string" ? detail.groupId : null;
      if (groupId && groupId === records.get(scopeKey)?.xmtpGroupId) flushOutbox(scopeKey);
    };
    const onOnline = () => flushOutbox(scopeKey);
    window.addEventListener(ROOM_CHECKLIST_TRANSPORT_READY_EVENT, onTransportReady);
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener(ROOM_CHECKLIST_TRANSPORT_READY_EVENT, onTransportReady);
      window.removeEventListener("online", onOnline);
    };
  }, [scopeKey]);

  useEffect(() => {
    if (!scopeKey) return;
    const record = getRecord(scopeKey);
    if (publishGate?.check) record.publishGuard = publishGate.check;
    else if (xmtpGroupId && !record.publishGuard) record.publishGuard = missingPublishGuard;
    if (!keyMaterial) {
      lockScope(scopeKey);
      return;
    }
    if (xmtpGroupId !== undefined) record.xmtpGroupId = xmtpGroupId;
    ensureScopeLoaded(scopeKey, { roomId, identityAddress: identity }, keyMaterial);
    if (record.state.kind === "ready") flushOutbox(scopeKey);
  }, [scopeKey, roomId, identity, keyMaterial, xmtpGroupId, publishGate]);

  const unlockedScope = Boolean(keyMaterial) && scopeKeyMaterialMatches(scopeKey, keyMaterial ?? "");
  const state: RoomChecklistViewState = !roomId || !identity
    ? "unavailable"
    : !keyMaterial
      ? "locked"
      : !unlockedScope
        ? "loading"
        : storeState.kind;
  const ready = state === "ready" && storeState.kind === "ready" && Boolean(keyMaterial);
  const currentRecord = useCallback(() => records.get(scopeKey), [scopeKey]);

  const addItem = useCallback((draft: RoomChecklistDraft): RoomChecklistItem | null => {
    if (!ready) return null;
    const record = currentRecord();
    const item = createChecklistItem(draft, Boolean(record?.xmtpGroupId));
    if (!item) return null;
    return commitItem(scopeKey, roomId, item) ? item : null;
  }, [currentRecord, ready, scopeKey, roomId]);

  const renameItem = useCallback((id: string, title: string): boolean => {
    const normalized = normalizeChecklistTitle(title);
    const record = currentRecord();
    const item = record?.state.kind === "ready" ? record.state.items.find((entry) => entry.id === id) : null;
    if (!normalized || !record || !item) return false;
    if (item.origin === "local") {
      const now = new Date().toISOString();
      return mutateLegacyItems(scopeKey, (items) => items.map((entry) => entry.id === id ? { ...entry, title: normalized, updatedAt: now } : entry));
    }
    return commitSharedEvent(scopeKey, itemEvent(record, item, roomId, { title: normalized }));
  }, [currentRecord, scopeKey, roomId]);

  const advanceItem = useCallback((id: string): boolean => {
    const record = currentRecord();
    const item = record?.state.kind === "ready" ? record.state.items.find((entry) => entry.id === id) : null;
    if (!record || !item) return false;
    const status = nextRoomChecklistStatus(item.status);
    if (item.origin === "local") {
      const now = new Date().toISOString();
      return mutateLegacyItems(scopeKey, (items) => items.map((entry) => entry.id === id ? { ...entry, status, updatedAt: now } : entry));
    }
    return commitSharedEvent(scopeKey, itemEvent(record, item, roomId, { status }));
  }, [currentRecord, scopeKey, roomId]);

  const removeItem = useCallback((id: string): boolean => {
    const record = currentRecord();
    const item = record?.state.kind === "ready" ? record.state.items.find((entry) => entry.id === id) : null;
    if (!record || !item) return false;
    if (item.origin === "local") return mutateLegacyItems(scopeKey, (items) => items.filter((entry) => entry.id !== id));
    return commitSharedEvent(scopeKey, itemEvent(record, item, roomId, {}, true));
  }, [currentRecord, scopeKey, roomId]);

  const syncLegacyItems = useCallback(async (): Promise<boolean> => {
    const record = currentRecord();
    if (!record?.keyMaterial || record.state.kind !== "ready") return false;
    if (!record.legacyItems.length) return true;
    refreshReady(record, { syncState: "syncing" });
    for (const legacy of record.legacyItems) {
      const event = eventForChecklistItem({
        item: { ...legacy, origin: "shared" },
        roomId,
        eventId: newItemId(),
        actor: actorForRecord(record),
        updatedAt: new Date().toISOString(),
        version: Math.max(1, legacy.version ?? 1),
      });
      applyEventToRecord(record, event);
      if (!record.outbox.some((pending) => pending.eventId === event.eventId)) record.outbox.push(event);
    }
    record.legacyItems = [];
    refreshReady(record, { syncState: "syncing", syncBlockReason: null });
    persistRecord(scopeKey, record, record.keyMaterial);
    flushOutbox(scopeKey);
    return true;
  }, [currentRecord, roomId, scopeKey]);

  const retrySync = useCallback(() => flushOutbox(scopeKey), [scopeKey]);

  const readyControllerState = ready && storeState.kind === "ready" ? storeState : null;
  return {
    state,
    items: readyControllerState?.items ?? EMPTY_ITEMS,
    persistenceFailed: readyControllerState?.persistenceFailed ?? false,
    syncState: readyControllerState?.syncState ?? "idle",
    syncBlockReason: readyControllerState?.syncBlockReason ?? null,
    legacyCount: readyControllerState?.legacyCount ?? 0,
    sharedAvailable: Boolean(xmtpGroupId),
    addItem,
    renameItem,
    advanceItem,
    removeItem,
    syncLegacyItems,
    retrySync,
  };
}
