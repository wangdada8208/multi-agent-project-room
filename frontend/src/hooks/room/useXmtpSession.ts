import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { bindXmtpGroup } from "../../lib/api";
import { lockedXmtpSession, xmtpSessionReducer, type XmtpSession } from "../../lib/domain/xmtpSession";
import {
  clearUnlockedXmtpKey,
  createLocalXmtpClient,
  createLocalXmtpClientTask,
  currentUnlockedXmtpKey,
  inboxAddress,
  lockXmtpIdentity,
  setUnlockedXmtpKey,
  XMTP_CLIENT_CREATE_TIMEOUT_MS,
} from "../../lib/xmtpLocalIdentity";
import {
  clearFirstUnlockDraft,
  currentUnlockedXmtpIdentity,
  subscribeSessionInvalidation,
  type XmtpUnlockHandoff,
  type XmtpUnlockHandoffResult,
  type XmtpUnlockHandoffStage,
} from "../../lib/xmtpUnlockSession";
import {
  activateWaitingDraftRoom,
  clearWaitingDraftRoomSlots,
  deactivateWaitingDraftRoom,
  preserveWaitingDraftBeforeRelock,
  restoreWaitingDraftAfterRelock,
} from "./waitingDraftRoomSlots";
import { isPlainRecord, isValidGroupId, remainingDeadlineMs } from "../../domain/xmtpE2eeAndSeatSyncGuards";

export type RoomXmtpClient = Awaited<ReturnType<typeof createLocalXmtpClient>>;
export const XMTP_SYNC_TIMEOUT_MS = 15_000;

export class XmtpTimeoutError extends Error {
  constructor() {
    super("xmtp operation timed out");
    this.name = "XmtpTimeoutError";
  }
}

export interface XmtpDeadline {
  remainingMs: () => number;
}

type ActiveUnlockHandoff = {
  settled: boolean;
  stage: XmtpUnlockHandoffStage;
  interactive: boolean;
  listeners: Set<(stage: XmtpUnlockHandoffStage) => void>;
  resolve: (result: XmtpUnlockHandoffResult) => void;
};

export function createXmtpDeadline(timeoutMs = XMTP_SYNC_TIMEOUT_MS): XmtpDeadline {
  const end = performance.now() + timeoutMs;
  return { remainingMs: () => end - performance.now() };
}

export async function withXmtpDeadline<T>(work: Promise<T>, deadline: XmtpDeadline): Promise<T> {
  const remaining = deadline.remainingMs();
  if (remaining <= 0) {
    void work.catch(() => {});
    throw new XmtpTimeoutError();
  }
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => reject(new XmtpTimeoutError()), remaining);
  });
  try {
    const result = await Promise.race([work, timeout]);
    if (deadline.remainingMs() <= 0) throw new XmtpTimeoutError();
    return result;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

const identityConnectionDeadlines = new WeakMap<object, Map<string, XmtpDeadline>>();

function connectionBudget(identity: object, userId: string, fresh = false): XmtpDeadline {
  let deadlines = identityConnectionDeadlines.get(identity);
  if (!deadlines) {
    deadlines = new Map();
    identityConnectionDeadlines.set(identity, deadlines);
  }
  const existing = deadlines.get(userId);
  if (existing && !fresh) return existing;
  const deadline = createXmtpDeadline();
  deadlines.set(userId, deadline);
  return deadline;
}

const xmtpClientDeadlines = new WeakMap<RoomXmtpClient, XmtpDeadline>();
const closedXmtpClients = new WeakSet<RoomXmtpClient>();
const locallyCreatedXmtpGroups = new WeakMap<RoomXmtpClient, Set<string>>();
const startupSyncedXmtpGroups = new WeakMap<RoomXmtpClient, Map<string, number>>();

export function markXmtpGroupCreatedLocally(client: RoomXmtpClient, groupId: string): void {
  const groups = locallyCreatedXmtpGroups.get(client) ?? new Set<string>();
  groups.add(groupId);
  locallyCreatedXmtpGroups.set(client, groups);
}

export function wasXmtpGroupCreatedLocally(client: RoomXmtpClient, groupId: string): boolean {
  return locallyCreatedXmtpGroups.get(client)?.has(groupId) ?? false;
}

export function markXmtpGroupStartupSynced(client: RoomXmtpClient, groupId: string): void {
  const groups = startupSyncedXmtpGroups.get(client) ?? new Map<string, number>();
  groups.set(groupId, Date.now());
  startupSyncedXmtpGroups.set(client, groups);
}

export function xmtpGroupStartupSyncedAt(client: RoomXmtpClient, groupId: string): number | null {
  return startupSyncedXmtpGroups.get(client)?.get(groupId) ?? null;
}

function rememberXmtpClientDeadline(client: RoomXmtpClient, deadline: XmtpDeadline): void {
  xmtpClientDeadlines.set(client, deadline);
}

function forgetXmtpClientDeadline(client: RoomXmtpClient): void {
  xmtpClientDeadlines.delete(client);
}

export function closeXmtpClientOnce(client: RoomXmtpClient): void {
  if (closedXmtpClients.has(client)) return;
  closedXmtpClients.add(client);
  forgetXmtpClientDeadline(client);
  client.close();
}

export function xmtpDeadlineForClient(client: RoomXmtpClient): XmtpDeadline | null {
  return xmtpClientDeadlines.get(client) ?? null;
}

export function syncXmtpConversationList(client: RoomXmtpClient): Promise<unknown> {
  return typeof client.conversations.sync === "function"
    ? client.conversations.sync()
    : client.conversations.syncAll();
}

function connectionFailureMessage(hasExistingGroup: boolean, timedOut: boolean): string {
  const action = hasExistingGroup ? "重新打开这间房间的加密连接" : "第一次准备这间房间的加密连接";
  if (timedOut) {
    return `加密网络没有及时回应，${action}超时。你的口令和本机数据还在。请点“重试连接”；如果需要退出，点页面顶部的“立即锁定”。`;
  }
  return `加密网络连接不上或连接中断，${action}没有成功。你的口令和本机数据还在。请点“重试连接”；如果需要退出，点页面顶部的“立即锁定”。`;
}

function bindFailureMessage(error: unknown): string {
  if (error instanceof XmtpTimeoutError) {
    return "第一次开启端到端加密超时。加密网络或房间保存服务没有及时回应；你的口令和本机数据还在。请点“重试开启”；如果需要退出，点页面顶部的“立即锁定”。";
  }
  return "第一次开启端到端加密没有成功。你的口令和本机数据还在。请点“重试开启”；如果需要退出，点页面顶部的“立即锁定”。";
}

function refreshedGroupId(result: unknown): string | null {
  if (!result || typeof result !== "object") return null;
  const container = result as { data?: unknown; xmtp_group_id?: unknown };
  const data = isPlainRecord(container.data) ? container.data as { xmtp_group_id?: unknown } : container;
  return typeof data.xmtp_group_id === "string" && isValidGroupId(data.xmtp_group_id) ? data.xmtp_group_id : null;
}

export function useXmtpSession({ roomId, userId = "", groupId, enabled, refreshRoom, autoBind = false }: {
  roomId: string;
  userId?: string;
  groupId: string | null | undefined;
  enabled: boolean;
  refreshRoom: () => Promise<unknown>;
  autoBind?: boolean;
}) {
  activateWaitingDraftRoom(roomId);
  const [key, setKeyState] = useState<string | null>(() => enabled ? currentUnlockedXmtpKey() : null);
  const [client, setClient] = useState<RoomXmtpClient | null>(null);
  const [state, dispatch] = useReducer(xmtpSessionReducer, lockedXmtpSession);
  const [clientRetry, setClientRetry] = useState(0);
  const deadlineTimer = useRef<number | undefined>(undefined);
  const cancelClientCreation = useRef<(() => void) | null>(null);
  const [listenRetry, setListenRetry] = useState(0);
  const binding = useRef(false);
  const lockVersion = useRef(0);
  const connectionDeadline = useRef<XmtpDeadline | null>(null);
  const stateRef = useRef(state);
  const clientRef = useRef<RoomXmtpClient | null>(null);
  const groupIdRef = useRef(groupId);
  const autoBindAttempt = useRef<{ roomId: string; client: RoomXmtpClient } | null>(null);
  const unlockHandoffRef = useRef<ActiveUnlockHandoff | null>(null);
  const unlockHandoffVisibilityOwner = useRef<ActiveUnlockHandoff | null>(null);
  const [unlockHandoffActive, setUnlockHandoffActive] = useState(false);
  const [bindingGroup, setBindingGroup] = useState(false);

  useEffect(() => {
    if (!enabled || key) return;
    const restored = currentUnlockedXmtpKey();
    if (restored) setKeyState(restored);
  }, [enabled, key]);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    clientRef.current = client;
  }, [client]);

  useEffect(() => {
    groupIdRef.current = groupId;
  }, [groupId]);

  useEffect(() => () => deactivateWaitingDraftRoom(roomId), [roomId]);

  useEffect(() => () => window.clearTimeout(deadlineTimer.current), []);

  const armConnectionDeadline = (deadline: XmtpDeadline) => {
    window.clearTimeout(deadlineTimer.current);
    const remaining = deadline.remainingMs();
    if (remaining <= 0) return;
    deadlineTimer.current = window.setTimeout(() => {
      if (connectionDeadline.current !== deadline || stateRef.current.kind !== "connecting") return;
      const activeClient = clientRef.current;
      if (activeClient) closeXmtpClientOnce(activeClient);
      dispatch({ type: "failed", message: connectionFailureMessage(Boolean(groupIdRef.current), true), reason: "connect" });
    }, Math.max(1, Math.ceil(remaining)));
  };

  const settleUnlockHandoff = useCallback((active: ActiveUnlockHandoff, result: XmtpUnlockHandoffResult) => {
    if (unlockHandoffRef.current !== active || active.settled) return;
    active.settled = true;
    unlockHandoffRef.current = null;
    active.listeners.clear();
    active.resolve(result);
    if (unlockHandoffVisibilityOwner.current === active) {
      window.setTimeout(() => {
        if (unlockHandoffVisibilityOwner.current !== active) return;
        unlockHandoffVisibilityOwner.current = null;
        setUnlockHandoffActive(false);
      }, 0);
    }
  }, []);

  const rollbackUnlockHandoff = useCallback((active: ActiveUnlockHandoff, result: XmtpUnlockHandoffResult) => {
    if (unlockHandoffRef.current !== active || active.settled) return;
    preserveWaitingDraftBeforeRelock();
    lockVersion.current += 1;
    const activeClient = clientRef.current;
    if (activeClient) closeXmtpClientOnce(activeClient);
    setClient(null);
    clearUnlockedXmtpKey();
    clearFirstUnlockDraft();
    restoreWaitingDraftAfterRelock();
    setKeyState(null);
    dispatch({ type: "lock" });
    settleUnlockHandoff(active, result);
  }, [settleUnlockHandoff]);

  const emitUnlockHandoffStage = useCallback((active: ActiveUnlockHandoff, stage: XmtpUnlockHandoffStage) => {
    if (unlockHandoffRef.current !== active || active.settled || active.stage === stage) return;
    active.stage = stage;
    for (const listener of active.listeners) listener(stage);
  }, []);

  const setUnlockedKey = useCallback((nextKey: string): XmtpUnlockHandoff => {
    const previous = unlockHandoffRef.current;
    if (previous) rollbackUnlockHandoff(previous, { kind: "cancelled" });
    const listeners = new Set<(stage: XmtpUnlockHandoffStage) => void>();
    let resolveDone!: (result: XmtpUnlockHandoffResult) => void;
    const done = new Promise<XmtpUnlockHandoffResult>((resolve) => {
      resolveDone = resolve;
    });
    const active: ActiveUnlockHandoff = {
      settled: false,
      stage: "connecting",
      interactive: false,
      listeners,
      resolve: resolveDone,
    };
    unlockHandoffRef.current = active;
    setUnlockedXmtpKey(nextKey);
    setKeyState(nextKey);
    return {
      done,
      cancel: () => rollbackUnlockHandoff(active, { kind: "cancelled" }),
      detach: () => settleUnlockHandoff(active, { kind: "cancelled" }),
      subscribeStage: (listener) => {
        if (unlockHandoffRef.current !== active || active.settled) return () => {};
        active.listeners.add(listener);
        active.interactive = true;
        unlockHandoffVisibilityOwner.current = active;
        setUnlockHandoffActive(true);
        listener(active.stage);
        return () => {
          active.listeners.delete(listener);
        };
      },
    };
  }, [rollbackUnlockHandoff, settleUnlockHandoff]);

  const clearSession = useCallback(() => {
    const activeUnlock = unlockHandoffRef.current;
    lockVersion.current += 1;
    cancelClientCreation.current?.();
    window.clearTimeout(deadlineTimer.current);
    if (clientRef.current) closeXmtpClientOnce(clientRef.current);
    setClient(null);
    clearWaitingDraftRoomSlots();
    setKeyState(null);
    dispatch({ type: "lock" });
    if (activeUnlock) settleUnlockHandoff(activeUnlock, { kind: "cancelled" });
  }, [settleUnlockHandoff]);

  useEffect(() => subscribeSessionInvalidation(clearSession), [clearSession]);
  const lock = useCallback(() => lockXmtpIdentity(), []);

  useEffect(() => {
    const identity = currentUnlockedXmtpIdentity();
    if (!enabled || !key || !identity) return;
    let active = true;
    let finished = false;
    let opened: RoomXmtpClient | undefined;
    const deadline = connectionBudget(identity, userId);
    connectionDeadline.current = deadline;
    dispatch({ type: "connect" });
    if (deadline.remainingMs() <= 0) {
      dispatch({ type: "failed", message: connectionFailureMessage(Boolean(groupId), true), reason: "connect" });
      return;
    }
    armConnectionDeadline(deadline);
    const creationTimeout = Math.min(XMTP_CLIENT_CREATE_TIMEOUT_MS, Math.max(1, Math.ceil(remainingDeadlineMs(performance.now() + deadline.remainingMs(), performance.now()))));
    const creation = createLocalXmtpClientTask(key, creationTimeout, createLocalXmtpClient);
    const cancelCreation = () => {
      finished = true;
      creation.cancel();
    };
    cancelClientCreation.current = cancelCreation;
    const timer = window.setTimeout(() => {
      if (!active || finished) return;
      finished = true;
      creation.cancel();
      dispatch({ type: "failed", message: connectionFailureMessage(Boolean(groupId), true), reason: "connect" });
    }, creationTimeout);
    void creation.promise.then((result) => {
      if (!active || finished || deadline.remainingMs() <= 0) {
        closeXmtpClientOnce(result);
        return;
      }
      finished = true;
      opened = result;
      rememberXmtpClientDeadline(result, deadline);
      setClient(result);
    }, () => {
      if (!active || finished) return;
      finished = true;
      creation.cancel();
      dispatch({ type: "failed", message: connectionFailureMessage(Boolean(groupId), deadline.remainingMs() <= 0), reason: "connect" });
    });
    return () => {
      active = false;
      window.clearTimeout(timer);
      creation.cancel();
      if (cancelClientCreation.current === cancelCreation) cancelClientCreation.current = null;
      if (opened) closeXmtpClientOnce(opened);
      if (connectionDeadline.current === deadline) connectionDeadline.current = null;
      setClient(null);
    };
  }, [enabled, key, clientRetry, userId]);

  useEffect(() => {
    if (client && !groupId) dispatch({ type: "groupMissing" });
  }, [client, groupId]);

  useEffect(() => {
    const active = unlockHandoffRef.current;
    if (!active || !client) return;
    emitUnlockHandoffStage(active, "syncing");
  }, [client, emitUnlockHandoffStage]);

  useEffect(() => {
    const active = unlockHandoffRef.current;
    if (!active) return;
    if (state.kind === "ready" || state.kind === "notInGroup" || state.kind === "noGroup") {
      settleUnlockHandoff(active, { kind: "ready" });
      return;
    }
    if (state.kind === "error") {
      if (active.interactive) rollbackUnlockHandoff(active, { kind: "failed", message: state.message });
      else settleUnlockHandoff(active, { kind: "failed", message: state.message });
    }
  }, [state, settleUnlockHandoff, rollbackUnlockHandoff]);

  useEffect(() => {
    const identity = currentUnlockedXmtpIdentity();
    if (!identity || !connectionDeadline.current) return;
    if (state.kind === "ready" || state.kind === "notInGroup" || (state.kind === "noGroup" && !autoBind)) {
      const deadlines = identityConnectionDeadlines.get(identity);
      if (deadlines?.get(userId) === connectionDeadline.current) deadlines.delete(userId);
    }
  }, [state.kind, autoBind, userId]);

  const restartListener = useCallback(() => {
    const identity = currentUnlockedXmtpIdentity();
    if (client && identity) {
      const deadline = connectionBudget(identity, userId, true);
      connectionDeadline.current = deadline;
      rememberXmtpClientDeadline(client, deadline);
      armConnectionDeadline(deadline);
    }
    dispatch({ type: "connect" });
    setListenRetry((n) => n + 1);
  }, [client, userId]);
  const reconnect = () => {
    const identity = currentUnlockedXmtpIdentity();
    if (identity) connectionBudget(identity, userId, true);
    if (client) {
      closeXmtpClientOnce(client);
      setClient(null);
    }
    dispatch({ type: "connect" });
    setClientRetry((n) => n + 1);
  };

  const runBind = useCallback(async (freshBudget: boolean) => {
    if (!client || groupId || binding.current) return;
    const version = lockVersion.current;
    let deadline = connectionDeadline.current;
    const identity = currentUnlockedXmtpIdentity();
    if (!identity) return;
    if (freshBudget || !deadline) {
      deadline = connectionBudget(identity, userId, freshBudget);
      connectionDeadline.current = deadline;
      armConnectionDeadline(deadline);
    }
    rememberXmtpClientDeadline(client, deadline);
    binding.current = true;
    setBindingGroup(true);
    dispatch({ type: "groupMissing" });
    try {
      const alreadyBound = refreshedGroupId(await withXmtpDeadline(refreshRoom(), deadline));
      if (lockVersion.current !== version) return;
      if (!alreadyBound) {
        const group = await withXmtpDeadline(client.conversations.createGroup([]), deadline);
        if (lockVersion.current !== version) return;
        markXmtpGroupCreatedLocally(client, group.id);
        await withXmtpDeadline(bindXmtpGroup(roomId, group.id), deadline);
        if (lockVersion.current !== version) return;
        await withXmtpDeadline(refreshRoom(), deadline);
      }
    } catch (error) {
      let recovered: string | null = null;
      try {
        recovered = refreshedGroupId(await withXmtpDeadline(refreshRoom(), deadline));
      } catch {
        recovered = null;
      }
      if (lockVersion.current === version && !recovered) {
        dispatch({ type: "failed", message: bindFailureMessage(error), reason: "bind" });
      }
    } finally {
      binding.current = false;
      setBindingGroup(false);
    }
  }, [client, groupId, roomId, refreshRoom, userId]);

  const bindGroup = useCallback(() => runBind(true), [runBind]);

  useEffect(() => {
    if (!autoBind || !enabled || !key || !client || groupId || binding.current) return;
    const attempted = autoBindAttempt.current;
    if (attempted?.roomId === roomId && attempted.client === client) return;
    autoBindAttempt.current = { roomId, client };
    void runBind(false);
  }, [autoBind, enabled, key, client, groupId, roomId, runBind]);

  let session: XmtpSession = state;
  if (!key || !enabled) session = lockedXmtpSession;
  else if (state.kind === "locked" || ("groupId" in state && state.groupId !== groupId)) session = { kind: "connecting" };
  if (enabled && client && !groupId && session.kind !== "error") session = { kind: "noGroup" };
  if (unlockHandoffActive) session = lockedXmtpSession;

  const myXmtpAddress = useMemo(() => enabled && key ? inboxAddress(key) : "", [enabled, key]);
  return {
    session, xmtpClient: enabled && key ? client : null, setUnlockedKey, lock, listenRetry, dispatch, restartListener, reconnect,
    myXmtpAddress, draftKeyMaterial: enabled ? key : null, bindingGroup, bindGroup,
  };
}
