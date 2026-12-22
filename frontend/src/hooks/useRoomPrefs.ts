import { useCallback, useEffect, useRef, useState } from "react";
import { sanitizePrefId, sanitizePrefTimestamp } from "../lib/domain/approvalsAndWorkspaceHooks";
import type { LocalPrefRecord } from "../lib/localPrefs";

const LOCAL_PREFS_CHANGED_EVENT = "parlor:local-prefs-changed";
type LocalPrefsModule = typeof import("../lib/localPrefs");
let localPrefsPromise: Promise<LocalPrefsModule> | null = null;
function loadLocalPrefs(): Promise<LocalPrefsModule> {
  if (!localPrefsPromise) localPrefsPromise = import("../lib/localPrefs");
  return localPrefsPromise;
}

export interface RoomPrefsScope {
  roomId: string;
  identityAddress: string;
  material: string | null;
}

export interface RoomPrefs {
  records: LocalPrefRecord[];
  locked: boolean;
  pin: LocalPrefRecord | null;
  later: LocalPrefRecord[];
  unreadMessageIds: ReadonlySet<string>;
  quietUntil: number | null;
  homePinned: boolean;
  done: boolean;
  setPin: (messageId: string | null) => Promise<void>;
  addLater: (messageId: string, dueAt: number) => Promise<void>;
  clearLater: (messageId: string) => Promise<void>;
  toggleUnread: (messageId: string) => Promise<void>;
  setQuietUntil: (until: number | null) => Promise<void>;
  setHomePinned: (pinned: boolean) => Promise<void>;
  setDone: (done: boolean) => Promise<void>;
  refresh: () => Promise<void>;
}

function derive(records: readonly LocalPrefRecord[], roomId: string): RoomPrefs {
  const pin = records.find((r) => r.kind === "pin" && r.roomId === roomId) ?? null;
  const later = records.filter((r) => r.kind === "later" && r.roomId === roomId);
  const unread = new Set(records.filter((r) => r.kind === "unread" && r.roomId === roomId && r.messageId).map((r) => r.messageId as string));
  const quiet = records.find((r) => r.kind === "quiet" && r.roomId === roomId);
  return {
    records: [...records],
    locked: false,
    pin,
    later,
    unreadMessageIds: unread,
    quietUntil: quiet?.dueAt ?? null,
    homePinned: records.some((r) => r.kind === "homePin" && r.roomId === roomId),
    done: records.some((r) => r.kind === "done" && r.roomId === roomId),
    setPin: async () => undefined,
    addLater: async () => undefined,
    clearLater: async () => undefined,
    toggleUnread: async () => undefined,
    setQuietUntil: async () => undefined,
    setHomePinned: async () => undefined,
    setDone: async () => undefined,
    refresh: async () => undefined,
  };
}

/**
 * 房间本地偏好 hook（P0-5 地基）：全部走 §1.0 本地加密偏好，只存编号/时间/种类。
 * 未解锁时 records 为空、locked=true，调用方只能渲染元数据占位，绝不渲染正文。
 */
export function useRoomPrefs(scope: RoomPrefsScope): RoomPrefs {
  const [records, setRecords] = useState<LocalPrefRecord[]>([]);
  const recordsRef = useRef<LocalPrefRecord[]>(records);
  const { roomId, identityAddress, material } = scope;

  const commitRecords = useCallback((next: LocalPrefRecord[]) => {
    recordsRef.current = next;
    setRecords(next);
  }, []);

  const refresh = useCallback(async () => {
    if (!material) {
      commitRecords([]);
      return;
    }
    const prefs = await loadLocalPrefs();
    const next = await prefs.getLocalPrefs({ roomId, identityAddress }, material);
    commitRecords(next);
  }, [roomId, identityAddress, material, commitRecords]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    const onChange = (event: Event) => {
      const detail = (event as CustomEvent<{ roomId?: string }>).detail;
      if (!detail || detail.roomId === roomId) void refresh();
    };
    window.addEventListener(LOCAL_PREFS_CHANGED_EVENT, onChange);
    return () => window.removeEventListener(LOCAL_PREFS_CHANGED_EVENT, onChange);
  }, [refresh, roomId]);

  const persist = useCallback(async (next: LocalPrefRecord[]) => {
    if (!material) return;
    commitRecords(next);
    const prefs = await loadLocalPrefs();
    await prefs.putLocalPref({ roomId, identityAddress }, material, next);
  }, [roomId, identityAddress, material, commitRecords]);

  const mutate = useCallback(async (fn: (current: LocalPrefRecord[]) => LocalPrefRecord[]) => {
    const next = fn(recordsRef.current);
    await persist(next);
  }, [persist]);

  const base = derive(records, roomId);
  return {
    ...base,
    locked: !material,
    setPin: (messageId) => mutate((current) => {
      const rest = current.filter((r) => !(r.kind === "pin" && r.roomId === roomId));
      const cleanId = messageId ? sanitizePrefId(messageId) : null;
      return cleanId ? [...rest, { v: 1, kind: "pin", roomId, messageId: cleanId, at: Date.now() }] : rest;
    }),
    addLater: (messageId, dueAt) => mutate((current) => {
      const cleanId = sanitizePrefId(messageId);
      const safeDue = sanitizePrefTimestamp(dueAt);
      if (!cleanId || safeDue === null) return current;
      return [
        ...current.filter((r) => !(r.kind === "later" && r.roomId === roomId && r.messageId === cleanId)),
        { v: 1, kind: "later", roomId, messageId: cleanId, dueAt: safeDue, at: Date.now() },
      ];
    }),
    clearLater: (messageId) => mutate((current) => {
      const cleanId = sanitizePrefId(messageId);
      if (!cleanId) return current;
      return current.filter((r) => !(r.kind === "later" && r.roomId === roomId && r.messageId === cleanId));
    }),
    toggleUnread: (messageId) => mutate((current) => {
      const cleanId = sanitizePrefId(messageId);
      if (!cleanId) return current;
      const exists = current.some((r) => r.kind === "unread" && r.roomId === roomId && r.messageId === cleanId);
      if (exists) return current.filter((r) => !(r.kind === "unread" && r.roomId === roomId && r.messageId === cleanId));
      return [...current, { v: 1, kind: "unread", roomId, messageId: cleanId, at: Date.now() }];
    }),
    setQuietUntil: (until) => mutate((current) => {
      const rest = current.filter((r) => !(r.kind === "quiet" && r.roomId === roomId));
      const safeUntil = until === null ? null : sanitizePrefTimestamp(until);
      return safeUntil ? [...rest, { v: 1, kind: "quiet", roomId, dueAt: safeUntil, at: Date.now() }] : rest;
    }),
    setHomePinned: (pinned) => mutate((current) => {
      const rest = current.filter((r) => !(r.kind === "homePin" && r.roomId === roomId));
      return pinned ? [...rest, { v: 1, kind: "homePin", roomId, at: Date.now() }] : rest;
    }),
    setDone: (done) => mutate((current) => {
      const rest = current.filter((r) => !(r.kind === "done" && r.roomId === roomId));
      return done ? [...rest, { v: 1, kind: "done", roomId, at: Date.now() }] : rest;
    }),
    refresh,
  };
}

export function clearRoomPrefs(scope: RoomPrefsScope): void {
  void loadLocalPrefs().then((prefs) => prefs.clearLocalPref({ roomId: scope.roomId, identityAddress: scope.identityAddress }));
}
