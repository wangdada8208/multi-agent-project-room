import { subscribeSessionInvalidation } from "../../lib/xmtpUnlockSession";
import { isPlainRecord, normalizeSearchQuery } from "../../domain/xmtpE2eeAndSeatSyncGuards";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useWebSocket } from "../useWebSocket";
import { useNotification } from "../useNotification";
import { useLocalHelper } from "../useLocalHelper";
import { useAnalytics } from "../useAnalytics";
import { scheduleAfterFirstInteraction } from "../../lib/deferNonCritical";
import { useRoomData } from "./useRoomData";
import { useInviteFlow, useInviteRedemption } from "./useInviteFlow";
import { useXmtpSession } from "./useXmtpSession";
import { useXmtpMessages } from "./useXmtpMessages";
import { useGroupSync } from "./useGroupSync";
import { useMessageSearch } from "./useMessageSearch";
import { usePendingRequests } from "./usePendingRequests";
import { useRoomRequestDecisions } from "./useRoomRequestDecisions";
import { useSeatActions } from "./useSeatActions";
import { useRoomChecklist } from "./useRoomChecklist";
import { deriveDisplayMessages } from "../../lib/domain/displayMessages";
import { mentionCandidatesFrom } from "../../lib/domain/mentions";
import { extractComposerCommand, isStandaloneComposerCommand, type ComposerCommand } from "../../lib/domain/composerCommands";
import { roomTemplateKey } from "../../lib/roomTemplate";
import { roomStatusView } from "../../lib/domain/roomStatusView";
import { fetchMessages, fetchAgents, fetchTasks, fetchTemplates } from "../../lib/api";
import {
  assertRevocationGateClear,
  REVOCATION_SEND_BLOCK_MESSAGE,
  REVOCATION_SNAPSHOT_FRESH_MS,
  revocationGateMessage,
  revocationGateSnapshot,
  sendXmtpMessage,
  sendXmtpReply,
  type RevocationGateSnapshot,
} from "../../lib/xmtpSend";
import { listRoomRevocations, unclosedRevocations, type RoomRevocationView } from "../../lib/seatGroupSync";
import { clearEncryptedAttachmentMessages, parseEncryptedAttachmentMessage } from "../../lib/xmtp/attachmentMessages";
import {
  clearChunkedAttachmentTransferState,
  hasOutboundChunkedAttachment,
  ingestChunkedAttachmentFrames,
  sendOutboundChunkedAttachment,
  type ChunkedAttachmentSendPart,
} from "../../lib/encryptedAttachmentChunks";
import { listLocalSeats, type HubSeatView } from "../../lib/localHelper";
import { retireUnencryptedDraftIdentity, unencryptedDraftKeyMaterialForIdentity } from "../../lib/encryptedDrafts";
import { useAuthStore } from "../../stores/authStore";
import { useChatStore } from "../../stores/chatStore";
import type { SenderType } from "../../types/chat";
import type { ReplyTargetInfo } from "../../components/room/Composer";
import { toast } from "../../components/ui/Toast";

export type RoomCommandEventDetail =
  | { type: "room.lock" }
  | { type: "room.search"; query?: string }
  | { type: "room.invite" };

function parseRoomCommandEventDetail(detail: unknown): RoomCommandEventDetail | null {
  if (!detail || typeof detail !== "object") return null;
  if (!isPlainRecord(detail)) return null;
  const candidate = detail as { type?: unknown; query?: unknown };
  if (candidate.type === "room.lock") return { type: "room.lock" };
  if (candidate.type === "room.invite") return { type: "room.invite" };
  if (candidate.type === "room.search") {
    const normalized = normalizeSearchQuery(candidate.query);
    if (normalized !== (typeof candidate.query === "string" ? candidate.query.trim() : "")) {
      return normalized ? { type: "room.search", query: normalized } : { type: "room.search" };
    }
    return typeof candidate.query === "string" && candidate.query.trim()
      ? { type: "room.search", query: candidate.query.trim() }
      : { type: "room.search" };
  }
  return null;
}

const emptySeats: HubSeatView[] = [];

export function useRoomWorkspace(roomId: string) {
  const [searchParams, setSearchParams] = useSearchParams();
  const inviteTokenFromUrl = searchParams.get("invite") ?? "";
  const { invite, dispatch: dispatchInvite, accepting: inviteAccepting } = useInviteFlow(inviteTokenFromUrl);
  const inviteAcceptError = invite.kind === "acceptFailed" ? invite.message : null;
  const roomReadyForQueries = Boolean(roomId) && !inviteAccepting;
  const user = useAuthStore((state) => state.user);
  const { roomQuery, permissionsQuery, roomSeatsQuery, myRoomRole, roomError, isObserver, pendingApproval, roomBootstrapSettled } =
    useRoomData(roomId, user?.id, roomReadyForQueries);
  const roomBootstrapReady = roomBootstrapSettled ?? true;
  const room = roomQuery.data;
  const isEncrypted = room?.transport === "xmtp";
  const [localDraftKey, setLocalDraftKey] = useState<{ identity: string; material: string } | null>(null);
  const draftIdentityRef = useRef<string | null>(null);

  useEffect(() => {
    const identity = user?.id ?? null;
    const previous = draftIdentityRef.current;
    if (previous && previous !== identity) retireUnencryptedDraftIdentity(previous);
    draftIdentityRef.current = identity;
    if (isEncrypted || !identity) {
      setLocalDraftKey(null);
      return;
    }
    let active = true;
    void unencryptedDraftKeyMaterialForIdentity(identity)
      .then((material) => {
        if (active) setLocalDraftKey(material ? { identity, material } : null);
      })
      .catch(() => {
        if (active) setLocalDraftKey(null);
      });
    return () => {
      active = false;
    };
  }, [isEncrypted, user?.id]);

  useEffect(() => () => {
    const identity = draftIdentityRef.current;
    if (identity && useAuthStore.getState().user?.id !== identity) retireUnencryptedDraftIdentity(identity);
  }, []);

  const unencryptedDraftKeyMaterial = !isEncrypted && user?.id && localDraftKey?.identity === user.id
    ? localDraftKey.material
    : null;
  const templateKey = roomTemplateKey(room);
  const templates = useQuery({ queryKey: ["templates"], queryFn: fetchTemplates, enabled: Boolean(templateKey), retry: false });
  const template = templates.data?.find((entry) => entry.key === templateKey)?.name ?? templateKey;
  const { sendMessage } = useWebSocket(roomId, room?.transport, roomReadyForQueries && (!inviteAcceptError || Boolean(room)));
  const { track } = useAnalytics();

  const { session, xmtpClient, setUnlockedKey, lock: lockXmtpSession, listenRetry, dispatch, restartListener, reconnect, myXmtpAddress, draftKeyMaterial,
    bindingGroup, bindGroup: handleQuickBindGroup } = useXmtpSession({
      roomId, userId: user?.id, groupId: room?.xmtp_group_id, enabled: isEncrypted && !permissionsQuery.isPending, refreshRoom: roomQuery.refetch,
      autoBind: myRoomRole === "owner",
    });
  const xmtpPlaintextVisible = Boolean(isEncrypted && xmtpClient && draftKeyMaterial && session.kind === "ready");
  const { rawXmtpMessages, inboxAddresses, updateInboxMap, clear: clearXmtpMessages } = useXmtpMessages({
    client: xmtpClient,
    groupId: room?.xmtp_group_id,
    retry: listenRetry,
    dispatch,
    identityUnlocked: Boolean(draftKeyMaterial),
    plaintextVisible: xmtpPlaintextVisible,
  });
  const chunkedAttachmentSplit = useMemo(() => ingestChunkedAttachmentFrames(rawXmtpMessages), [rawXmtpMessages]);
  const visibleRawXmtpMessages = chunkedAttachmentSplit.visibleMessages;
  const { refetch: refetchSeats, data: seats = emptySeats } = roomSeatsQuery;
  const { refetch: refetchPermissions } = permissionsQuery;
  const pendingRequests = usePendingRequests(roomId, myRoomRole === "owner");
  const groupSync = useGroupSync({
    client: xmtpClient, groupId: room?.xmtp_group_id, roomId, userId: user?.id, role: myRoomRole,
    phase: session.kind === "ready" || session.kind === "notInGroup" ? session.kind : null,
    permissionMembers: permissionsQuery.data?.members, restartListener, updateInboxMap, refetchSeats,
  });
  const finishInvite = useCallback((token: string, refresh: boolean) => {
    setSearchParams((previous) => {
      const next = new URLSearchParams(previous);
      if (next.get("invite") === token) next.delete("invite");
      return next;
    }, { replace: true });
    if (refresh) void refetchPermissions();
  }, [setSearchParams, refetchPermissions]);
  const openInvitePanel = useCallback(() => {
    setSearchParams((previous) => {
      const next = new URLSearchParams(previous);
      next.set("panel", "invite");
      return next;
    }, { replace: true });
  }, [setSearchParams]);
  const retryInvite = useInviteRedemption({
    invite, urlToken: inviteTokenFromUrl, address: myXmtpAddress, dispatch: dispatchInvite, finish: finishInvite,
  });
  const revocationsQuery = useQuery({
    queryKey: ["rooms", roomId, "revocations"],
    queryFn: () => listRoomRevocations(roomId),
    enabled: roomReadyForQueries && isEncrypted && roomBootstrapReady,
    staleTime: 2_000,
    refetchInterval: 5_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const pendingRevocations = useMemo(() => unclosedRevocations(revocationsQuery.data), [revocationsQuery.data]);
  const revocationGate = useMemo<RevocationGateSnapshot>(() => {
    if (!isEncrypted) return { state: "clear", revocations: [] };
    return revocationGateSnapshot({
      isPending: revocationsQuery.isPending,
      isError: revocationsQuery.isError,
      revocations: revocationsQuery.data,
    });
  }, [isEncrypted, revocationsQuery.isPending, revocationsQuery.isError, revocationsQuery.data]);
  const revocationLiveRef = useRef<{
    snapshot: RevocationGateSnapshot;
    dataUpdatedAt: number;
    refetch: () => Promise<{ isPending?: boolean; isError?: boolean; data?: readonly RoomRevocationView[] }>;
  } | null>(null);
  revocationLiveRef.current = {
    snapshot: revocationGate,
    dataUpdatedAt: revocationsQuery.dataUpdatedAt,
    refetch: revocationsQuery.refetch,
  };
  const evaluateRevocationGate = useCallback(async (): Promise<RevocationGateSnapshot> => {
    if (!isEncrypted) return { state: "clear", revocations: [] };
    const live = revocationLiveRef.current;
    if (!live) return { state: "loading", revocations: [] };
    if (live.snapshot.state !== "clear") return live.snapshot;
    const fresh = live.dataUpdatedAt > 0 && Date.now() - live.dataUpdatedAt <= REVOCATION_SNAPSHOT_FRESH_MS;
    if (fresh) return live.snapshot;
    const refreshed = await live.refetch();
    return revocationGateSnapshot({
      isPending: refreshed.isPending,
      isError: refreshed.isError,
      revocations: refreshed.data,
    });
  }, [isEncrypted]);
  const recheckRevocations = useCallback(async (): Promise<void> => {
    const live = revocationLiveRef.current;
    if (live) await live.refetch();
  }, []);
  const revocationSendBlocked = isEncrypted && revocationGate.state !== "clear";
  const revocationSendBlockMessage = revocationGateMessage(revocationGate.state) || REVOCATION_SEND_BLOCK_MESSAGE;
  const checklistPublishGate = useMemo(() => ({
    state: revocationGate.state,
    check: async () => {
      const gate = await evaluateRevocationGate();
      return gate.state === "clear"
        ? { canPublish: true }
        : { canPublish: false, reason: revocationGateMessage(gate.state) };
    },
  }), [revocationGate.state, evaluateRevocationGate]);

  const xmtpConnected = session.kind === "ready";
  const xmtpConnecting = session.kind === "connecting";
  const xmtpLoading = isEncrypted && (session.kind === "locked" || xmtpConnecting);

  const unlockedChecklistIdentity = isEncrypted
    ? myXmtpAddress
      || permissionsQuery.data?.members?.find((member) => member.user_id === user?.id)?.xmtp_address
      || null
    : null;
  const [rememberedChecklistIdentity, setRememberedChecklistIdentity] = useState<string | null>(null);
  useEffect(() => {
    if (unlockedChecklistIdentity) setRememberedChecklistIdentity(unlockedChecklistIdentity);
  }, [unlockedChecklistIdentity]);
  const checklistIdentity = isEncrypted
    ? draftKeyMaterial ? unlockedChecklistIdentity : rememberedChecklistIdentity
    : user?.id ?? null;
  const checklist = useRoomChecklist({
    roomId,
    identityAddress: checklistIdentity,
    keyMaterial: isEncrypted ? draftKeyMaterial : unencryptedDraftKeyMaterial,
    xmtpGroupId: isEncrypted ? room?.xmtp_group_id : null,
    publishGate: checklistPublishGate,
  });

  const storedMessages = useChatStore((state) => state.messages);
  const setMessages = useChatStore((state) => state.setMessages);
  const connectionStatus = useChatStore((state) => state.connectionStatus);
  const participants = useChatStore((state) => state.participants);
  const tasks = useChatStore((state) => state.tasks);
  const setTasks = useChatStore((state) => state.setTasks);

  const [scopedReplyTarget, setScopedReplyTarget] = useState<{ roomId: string; target: ReplyTargetInfo } | null>(null);
  const replyTarget = scopedReplyTarget?.roomId === roomId ? scopedReplyTarget.target : null;
  const setReplyTarget = useCallback((target: ReplyTargetInfo | null) => {
    setScopedReplyTarget(target ? { roomId, target } : null);
  }, [roomId]);
  const [dismissedCrashKey, setDismissedCrashKey] = useState("");

  const messagesQuery = useQuery({
    queryKey: ["rooms", roomId, "messages"],
    queryFn: () => fetchMessages(roomId),
    enabled: !!room && !isEncrypted,
  });
  useEffect(() => {
    if (messagesQuery.data) setMessages(messagesQuery.data, roomId);
  }, [messagesQuery.data, setMessages, roomId]);

  const helper = useLocalHelper(roomReadyForQueries && isEncrypted);
  const localSeatsQuery = useQuery({
    queryKey: ["local-helper-room-seats", roomId],
    queryFn: () => listLocalSeats(),
    enabled: roomReadyForQueries && isEncrypted && helper.probe?.state === "running" && helper.probe.hello.paired,
    refetchInterval: 5000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const localSeats = useMemo(
    () => (localSeatsQuery.data ?? []).filter((seat) => seat.roomId === roomId),
    [localSeatsQuery.data, roomId],
  );
  const guardedLocalSeats = useMemo(
    () => localSeats.filter((seat) => seat.loopGuardPaused),
    [localSeats],
  );
  const crashedLocalSeats = useMemo(
    () => localSeats.filter((seat) => seat.status === "crashed"),
    [localSeats],
  );
  const crashKey = crashedLocalSeats.map((seat) => seat.seatId).sort().join(",");
  const showCrashBanner = helper.reason !== "mobile" && crashedLocalSeats.length > 0 && dismissedCrashKey !== crashKey;

  const humanNames = useMemo(() => new Map((permissionsQuery.data?.members ?? [])
    .filter((member) => member.user_type !== "agent" && member.xmtp_address)
    .map((member) => [member.xmtp_address?.toLowerCase() ?? "", member.display_name || member.username])),
    [permissionsQuery.data]);
  const memberNames = useMemo(() => new Map((permissionsQuery.data?.members ?? [])
    .map((member) => [member.user_id, member.display_name || member.username])), [permissionsQuery.data]);

  const displayMessages = useMemo(() => {
    if (isEncrypted) {
      if (!xmtpPlaintextVisible) return [];
      return deriveDisplayMessages({
        transport: "xmtp", messages: visibleRawXmtpMessages, inboxAddresses, seats, roomId, humanNames, memberNames,
        myInboxId: xmtpClient?.inboxId ?? "", myUsername: user?.display_name || user?.username || "我", userId: user?.id,
      });
    }
    return deriveDisplayMessages({
      transport: "hub", messages: storedMessages.filter((message) => message.room_id === roomId), seats, userId: user?.id,
    });
  }, [isEncrypted, xmtpPlaintextVisible, visibleRawXmtpMessages, inboxAddresses, seats, roomId, xmtpClient?.inboxId, user, storedMessages, humanNames, memberNames]);
  const displayMessageById = useMemo(() => new Map(displayMessages.map((message) => [message.id, message])), [displayMessages]);
  const statusView = isEncrypted ? roomStatusView(session, invite, myRoomRole, displayMessages.length > 0) : null;

  const { enabled: notifEnabled, toggle: toggleNotifications } = useNotification(
    displayMessages,
    { ready: !isEncrypted ? !messagesQuery.isLoading : !xmtpLoading, scopeKey: roomId },
  );

  const tasksQuery = useQuery({
    queryKey: ["rooms", roomId, "tasks"],
    queryFn: () => fetchTasks(roomId),
    enabled: roomReadyForQueries && roomBootstrapReady,
    staleTime: 5_000,
    refetchInterval: 15000,
    refetchIntervalInBackground: false,
  });
  useEffect(() => {
    if (tasksQuery.data) setTasks(tasksQuery.data);
  }, [tasksQuery.data, setTasks]);

  const agentsQuery = useQuery({
    queryKey: ["agents"],
    queryFn: fetchAgents,
    enabled: !!room && !isEncrypted && roomReadyForQueries,
    refetchInterval: 30000,
  });

  const candidates = useMemo(() => {
    const humans = (permissionsQuery.data?.members ?? [])
      .filter((member) => member.user_type !== "agent")
      .map((member) => ({ sender_id: member.user_id, sender_name: member.display_name || member.username,
        sender_type: "human" as const, joined_at: "", last_seen_at: "" }));
    const listed = mentionCandidatesFrom(seats, [...humans, ...participants]);
    if (!isEncrypted && !listed.some((item) => item.actor === "local" && !item.disabled)) {
      for (const agent of agentsQuery.data ?? []) {
        const name = agent.name.trim();
        if (name && !listed.some((item) => item.name === name)) listed.push({ id: name, name, actor: "local", disabled: false });
      }
    }
    return listed.map((candidate) => {
      const seat = seats.find((item) => item.seat_id === candidate.id);
      return seat ? { ...candidate, status: seat.group_status === "added" ? "已入群" as const : "待入群" as const } : candidate;
    });
  }, [seats, participants, permissionsQuery.data, isEncrypted, agentsQuery.data]);
  const onlineAgentNames = useMemo(() => candidates
    .filter((candidate) => !candidate.disabled && (candidate.actor === "cloud" || candidate.actor === "local"))
    .map((candidate) => candidate.name), [candidates]);

  const starterChips = useMemo(() => {
    if (onlineAgentNames.length === 0) return [];
    if (onlineAgentNames.length >= 2) {
      return [
        "@全体 请各自用两句话介绍你们擅长的分工",
        `@${onlineAgentNames[0]} 请先梳理当前任务的关键步骤`,
        `@${onlineAgentNames[1]} 请补充需要注意的边界条件与风险`,
      ];
    }
    const agent = onlineAgentNames[0];
    return [
      `@${agent} 你好，请先介绍一下你能协助的工作`,
      `@${agent} 帮我拆解接下来的推进计划`,
    ];
  }, [onlineAgentNames]);

  const search = useMessageSearch({
      roomId,
      transport: room ? (isEncrypted && !xmtpPlaintextVisible ? undefined : room.transport ?? "hub") : undefined,
      groupId: room?.xmtp_group_id,
      rawMessages: visibleRawXmtpMessages, displayById: displayMessageById,
    });

  const clearRoomPlaintext = useCallback(() => {
    clearChunkedAttachmentTransferState();
    clearEncryptedAttachmentMessages();
    clearXmtpMessages();
    setReplyTarget(null);
    search.closeSearch();
  }, [clearXmtpMessages, search.closeSearch]);
  useEffect(() => subscribeSessionInvalidation(clearRoomPlaintext), [clearRoomPlaintext]);

  const lock = useCallback(() => {
    clearRoomPlaintext();
    lockXmtpSession();
  }, [clearRoomPlaintext, lockXmtpSession]);

  const openRoomSearch = useCallback((query?: string) => {
    if (isEncrypted && !xmtpPlaintextVisible) return;
    search.setSearchQuery(normalizeSearchQuery(query));
    search.setShowSearch(true);
  }, [isEncrypted, xmtpPlaintextVisible, search]);

  const focusChecklistEntry = useCallback(() => {
    window.setTimeout(() => {
      const add = document.querySelector<HTMLButtonElement>(".wb-checklist-card__add");
      if (add) {
        add.click();
        return;
      }
      document.querySelector<HTMLInputElement>('input[aria-label="新待办内容"]')?.focus();
    }, 0);
  }, []);

  const runRoomCommand = useCallback((command: Exclude<ComposerCommand, { type: "send" }>): boolean => {
    switch (command.type) {
      case "checklist.add": {
        if (!command.title) {
          focusChecklistEntry();
          return true;
        }
        const added = checklist.addItem({
          title: command.title,
          assigneeLabel: command.assignee ?? user?.display_name ?? user?.username ?? "我",
        });
        toast(added ? "已记入核对清单。" : "清单还没有准备好，请稍后再试。", added ? "ok" : "danger");
        return true;
      }
      case "room.search":
        openRoomSearch(command.query);
        return true;
      case "room.invite":
        openInvitePanel();
        return true;
      case "room.lock":
        lock();
        toast("已上锁。这台设备上的聊天内容已清空。", "ok");
        return true;
      case "intent.handoff":
        return true;
    }
  }, [checklist, user, focusChecklistEntry, openRoomSearch, openInvitePanel, lock]);

  useEffect(() => {
    const listener = (event: Event) => {
      const detail = parseRoomCommandEventDetail((event as CustomEvent<unknown>).detail);
      if (detail) runRoomCommand(detail);
    };
    window.addEventListener("parlor:room-command", listener);
    return () => window.removeEventListener("parlor:room-command", listener);
  }, [runRoomCommand]);

  const canSendNow = !isObserver && !revocationSendBlocked && (isEncrypted ? xmtpConnected : connectionStatus === "open");

  // 入场统计不是首屏必需：房间真正可用后，延后到第一次操作（或兜底超时）再上报，
  // 不与 bootstrap / 撤权核对 / WS 票据争抢首屏请求（Wave 141C 入场瘦身）。
  const roomEnterTrackedRef = useRef<string | null>(null);
  const unlockInputSeenRef = useRef<string | null>(null);
  useEffect(() => {
    if (!roomId || !canSendNow || roomEnterTrackedRef.current === roomId) return undefined;
    const handle = scheduleAfterFirstInteraction(() => {
      if (roomEnterTrackedRef.current === roomId) return;
      roomEnterTrackedRef.current = roomId;
      void track("room_enter", roomId);
    });
    return () => handle.cancel();
  }, [roomId, track, canSendNow]);
  // 已可用时 1.5 秒补报（与旧行为一致）；锁着闲置时 2 秒兜底补报（赶在 5 秒缓存过期
  // 引出的后台轮询之前）；解锁进行中（连接中，或已看到口令输入）不抢报，由上面的
  // 正常路径在可用后接管，ref 防重。
  useEffect(() => {
    if (!roomId || !room || roomEnterTrackedRef.current === roomId) return undefined;
    const delay = canSendNow ? 1_500 : session.kind === "locked" ? 2_000 : null;
    if (delay === null) return undefined;
    const onInput = () => { unlockInputSeenRef.current = roomId; };
    if (!canSendNow) window.addEventListener("input", onInput);
    const timer = window.setTimeout(() => {
      if (roomEnterTrackedRef.current === roomId) return;
      if (!canSendNow && unlockInputSeenRef.current === roomId) return;
      roomEnterTrackedRef.current = roomId;
      void track("room_enter", roomId);
    }, delay);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("input", onInput);
    };
  }, [roomId, room, canSendNow, session.kind, track]);
  const handleSend = (content: string, senderType: SenderType = "human") => {
    const commandMatch = extractComposerCommand(content);
    if (commandMatch && isStandaloneComposerCommand(content, commandMatch)) {
      return runRoomCommand(commandMatch.command);
    }
    if (!room || !canSendNow) return false;
    track("message_send", roomId, { sender_type: senderType });
    const target = isEncrypted ? replyTarget : null;
    const delivered = sendMessage({
      content,
      transport: room?.transport,
      xmtpGroupId: room?.xmtp_group_id,
      sendToXmtp: xmtpClient
        ? async (groupId, text) => {
            const deliverWire = async (content: string, part: ChunkedAttachmentSendPart) => {
              const freshGate = await evaluateRevocationGate();
              const cachedGate = revocationGateSnapshot({ revocations: revocationsQuery.data });
              const sendGate = freshGate.state === "clear" && cachedGate.state !== "clear" ? cachedGate : freshGate;
              assertRevocationGateClear(sendGate);
              const common = {
                groupId,
                content,
                client: xmtpClient,
                revocations: sendGate.revocations,
                revocationGate: sendGate,
              };
              if (target && part.kind === "manifest") {
                await sendXmtpReply({
                  ...common,
                  referenceId: target.id,
                  referenceInboxId: target.senderInboxId,
                  fallbackQuote: `↩ ${target.senderName}：${target.excerpt}`,
                });
                return;
              }
              await sendXmtpMessage(common);
            };
            const parsedAttachment = parseEncryptedAttachmentMessage(text);
            const chunkedAttachmentId = parsedAttachment.kind === "attachment" ? parsedAttachment.message.attachment.id : null;
            if (chunkedAttachmentId && hasOutboundChunkedAttachment(chunkedAttachmentId)) {
              await sendOutboundChunkedAttachment({
                attachmentId: chunkedAttachmentId,
                manifestContent: text,
                send: deliverWire,
              });
              return;
            }
            await deliverWire(text, { kind: "manifest" });
          }
        : undefined,
    });
    void Promise.resolve(delivered).then((ok) => {
      if (ok && target) setReplyTarget(null);
    }, () => {});
    return delivered;
  };


  const requests = useRoomRequestDecisions(pendingRequests.decide, inboxAddresses, isEncrypted, roomId);
  const seatActions = useSeatActions(xmtpClient, room?.xmtp_group_id, () => {
    void refetchSeats();
    void localSeatsQuery.refetch();
    void revocationsQuery.refetch();
  });

  return {
    room, user, template, isEncrypted, roomError, roomLoaded: roomQuery.isSuccess, isObserver, myRoomRole, permissionsQuery, roomQuery, pendingApproval,
    invite, inviteAccepting, inviteAcceptError, retryInvite, session, xmtpClient, setUnlockedKey, lock, reconnect,
    myXmtpAddress, draftKeyMaterial, unencryptedDraftKeyMaterial, bindingGroup, handleQuickBindGroup, seats, participants, tasks,
    search, displayMessages, displayMessageById, statusView, candidates, onlineAgentNames, starterChips, xmtpPlaintextVisible,
    checklist, openRoomSearch, openInvitePanel, runRoomCommand,
    notifEnabled, toggleNotifications,
    requests, pending: pendingRequests.requests, seatActions, replyTarget, setReplyTarget, handleSend, canSendNow,
    revocationsQuery, pendingRevocations, revocationSendBlocked, revocationSendBlockMessage,
    revocationGateState: revocationGate.state, recheckRevocations, checklistPublishGate, groupSync,
    messagesQuery, showCrashBanner, crashedLocalSeats, localSeats, guardedLocalSeats, dismissCrash: () => setDismissedCrashKey(crashKey),
  };
}
