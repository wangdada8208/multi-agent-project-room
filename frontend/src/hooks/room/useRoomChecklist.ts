import { useCallback, useEffect, useMemo, useState } from "react";
import {
  nextRoomChecklistStatus,
  normalizeChecklistTitle,
  type RoomChecklistDraft,
  type RoomChecklistItem,
} from "../../lib/domain/roomChecklist";
import { loadEncryptedRoomChecklist, saveEncryptedRoomChecklist } from "../../lib/encryptedRoomChecklist";

export type RoomChecklistViewState = "unavailable" | "locked" | "loading" | "ready";

type ChecklistState =
  | { kind: "unavailable" }
  | { kind: "locked" }
  | { kind: "loading" }
  | { kind: "ready"; scopeKey: string; items: RoomChecklistItem[] };

export interface RoomChecklistController {
  state: RoomChecklistViewState;
  items: RoomChecklistItem[];
  persistenceFailed: boolean;
  addItem: (draft: RoomChecklistDraft) => RoomChecklistItem | null;
  renameItem: (id: string, title: string) => boolean;
  advanceItem: (id: string) => boolean;
  removeItem: (id: string) => boolean;
}

function checklistScopeKey(roomId: string, identityAddress: string): string {
  return `${roomId}\n${identityAddress.toLowerCase()}`;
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
  const [checklist, setChecklist] = useState<ChecklistState>({ kind: "loading" });
  const [persistenceFailed, setPersistenceFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setPersistenceFailed(false);
    if (!roomId || !identity) {
      setChecklist({ kind: "unavailable" });
      return () => { cancelled = true; };
    }
    if (!keyMaterial) {
      setChecklist({ kind: "locked" });
      return () => { cancelled = true; };
    }
    setChecklist({ kind: "loading" });
    void loadEncryptedRoomChecklist({ roomId, identityAddress: identity, keyMaterial })
      .then((items) => {
        if (!cancelled) setChecklist({ kind: "ready", scopeKey, items: items ?? [] });
      })
      .catch(() => {
        if (!cancelled) setChecklist({ kind: "ready", scopeKey, items: [] });
      });
    return () => { cancelled = true; };
  }, [roomId, identity, keyMaterial, scopeKey]);

  const ready = checklist.kind === "ready" && checklist.scopeKey === scopeKey;

  useEffect(() => {
    if (!ready || checklist.kind !== "ready" || !identity || !keyMaterial) return;
    let active = true;
    void saveEncryptedRoomChecklist({
      roomId,
      identityAddress: identity,
      keyMaterial,
      items: checklist.items,
    }).then((saved) => {
      if (active) setPersistenceFailed(!saved);
    });
    return () => { active = false; };
  }, [ready, checklist, roomId, identity, keyMaterial]);

  const commitItems = useCallback((update: (items: readonly RoomChecklistItem[]) => RoomChecklistItem[]): boolean => {
    if (!ready) return false;
    setChecklist((current) => {
      if (current.kind !== "ready" || current.scopeKey !== scopeKey) return current;
      const items = update(current.items);
      return items === current.items ? current : { ...current, items };
    });
    return true;
  }, [ready, scopeKey]);

  const addItem = useCallback((draft: RoomChecklistDraft): RoomChecklistItem | null => {
    const title = normalizeChecklistTitle(draft.title);
    if (!title || !ready) return null;
    const now = new Date().toISOString();
    const item: RoomChecklistItem = {
      id: newItemId(),
      title,
      assigneeLabel: draft.assigneeLabel.trim().slice(0, 40) || "我",
      status: "doing",
      createdAt: now,
      updatedAt: now,
    };
    commitItems((items) => [item, ...items]);
    return item;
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
    state: checklist.kind === "ready" ? (ready ? "ready" : "loading") : checklist.kind,
    items: ready && checklist.kind === "ready" ? checklist.items : [],
    persistenceFailed,
    addItem,
    renameItem,
    advanceItem,
    removeItem,
  };
}
