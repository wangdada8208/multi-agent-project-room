import { AppQueryProvider } from "../lib/appQueryClient";
import { subscribeSessionInvalidation } from "../lib/xmtpUnlockSession";
import { useCallback, useEffect, useEffectEvent, useId, useRef, useState, type CSSProperties } from "react";
import { roomShortcut } from "../lib/domain/roomShortcuts";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { AlertCircle, Clock3, RefreshCw, X } from "lucide-react";
import { ParlorMark } from "../components/BrandMark";
import { HelperLink } from "../components/HelperLink";
import { toast } from "../components/ui/Toast";
import { IconButton } from "../components/ui/IconButton";
import { Composer, type ComposerShortcuts } from "../components/room/Composer";
import { MessageList, MESSAGE_LIST_SCROLL_TO_EVENT } from "../components/room/MessageList";
import { useRoomPrefs } from "../hooks/useRoomPrefs";
import {
  isRoomQuietActive,
  ROOM_QUIET_UNTIL_OPEN_SENTINEL,
  shouldClearRoomQuietOnOpen,
} from "../lib/domain/roomQuiet";
import { PinnedBar } from "../components/room/PinnedBar";
import "../components/room/PinnedBar.css";
import { MobileCommandDeck, type MobileCommandDeckAction } from "../components/room/MobileCommandDeck";
import { RoomHeader } from "../components/room/RoomHeader";
import { RoomMembersDrawer, type RoomDrawerAssistant, type RoomDrawerHuman } from "../components/room/RoomMembersDrawer";
import { inspectorTab, InspectorStatusPill, RoomInspector, type InspectorTab } from "../components/room/RoomInspector";
import { openRoomChecklist } from "../components/room/roomChecklistFocus";
import { RoomChecklistCard, useRoomChecklistEditorState } from "../components/room/RoomChecklistCard";
import { AssistantStatusStrip } from "../components/room/AssistantStatusStrip";
import { RoomSearch } from "../components/room/RoomSearch";
import { SeatGuardNotice } from "../components/room/SeatGuardNotice";
import { RoomShell } from "../components/room/RoomShell";
import { RoomQuickstart, RoomStatusCard } from "../components/room/RoomStatusCard";
import { KnowledgePanel, useRoomKnowledge } from "../components/panels/KnowledgePanel";
import { TasksPanel } from "../components/panels/TasksPanel";
import { ActivityTab } from "../components/room/tabs/ActivityTab";
import { InviteTab } from "../components/room/tabs/InviteTab";
import { MembersTab } from "../components/room/tabs/MembersTab";
import { RulesTab } from "../components/room/tabs/RulesTab";
import type { AvatarProps } from "../components/ui/Avatar";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useViewportWidth } from "../hooks/useViewportWidth";
import { useRoomChecklist } from "../hooks/room/useRoomChecklist";
import { useRoomWorkspace } from "../hooks/room/useRoomWorkspace";
import { redemptionsKey } from "../hooks/room/usePendingRequests";
import { useSeatWorkStates } from "../hooks/room/useSeatWorkStates";
import { apiJson } from "../lib/apiError";
import type { RedemptionView } from "../lib/localHelper";
import type { PendingRequest } from "../lib/domain/pendingRequests";
import { buildMidTaskSteeringDraft } from "../lib/domain/agentSteeringAutonomyTrust";
import { checklistDraftFromMessage } from "../lib/domain/roomChecklist";
import {
  activeAssistantStatusRows,
  assistantActivityForSeat,
  assistantRowsWithActivity,
  checklistSummaryFrom,
  inspectorStatusText,
  latestAssistantActivities,
  mergeMessagesByCreatedAt,
  redemptionRequestKey,
  streamItemsWithDecisions,
  type InspectorLevel,
} from "../lib/domain/streamItems";
import type { DisplayMessage } from "../lib/domain/displayMessages";

const waitingPageStyle: CSSProperties = {
  minHeight: "100dvh",
  margin: 0,
  maxWidth: "none",
  padding: 0,
  overflowX: "hidden",
  display: "flex",
  flexDirection: "column",
  background: "var(--bg-canvas)",
  color: "var(--text-1)",
  textAlign: "left",
};

const waitingHeaderStyle: CSSProperties = {
  height: 64,
  flex: "none",
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  paddingInline: "clamp(18px, 4vw, 48px)",
  borderBottom: "1px solid var(--border-1)",
  background: "color-mix(in srgb, var(--bg-canvas) 88%, transparent)",
  backdropFilter: "blur(16px)",
  WebkitBackdropFilter: "blur(16px)",
};

const waitingBrandStyle: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 9,
  color: "var(--text-1)",
  fontSize: 15,
  fontWeight: 650,
  letterSpacing: "-0.01em",
  textDecoration: "none",
};

const waitingMarkStyle: CSSProperties = {
  width: 26,
  height: 26,
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  borderRadius: 8,
  background: "var(--accent)",
  color: "var(--accent-fg)",
};

const waitingMainStyle: CSSProperties = {
  flex: 1,
  display: "grid",
  placeItems: "center",
  padding: "48px 20px 64px",
  background: "var(--bg-canvas)",
};

const waitingIconStyle: CSSProperties = {
  width: 38,
  height: 38,
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  borderRadius: "50%",
  background: "var(--bg-subtle)",
  color: "var(--text-1)",
};

function useOwnedDomCallbacks() {
  const timeoutIds = useRef(new Set<ReturnType<typeof window.setTimeout>>());
  const frameIds = useRef(new Set<ReturnType<typeof window.requestAnimationFrame>>());

  useEffect(() => () => {
    for (const id of timeoutIds.current) window.clearTimeout(id);
    timeoutIds.current.clear();
    for (const id of frameIds.current) window.cancelAnimationFrame(id);
    frameIds.current.clear();
  }, []);

  const timeout = useCallback((callback: () => void, delayMs: number) => {
    const id = window.setTimeout(() => {
      timeoutIds.current.delete(id);
      callback();
    }, delayMs);
    timeoutIds.current.add(id);
  }, []);

  const frame = useCallback((callback: () => void) => {
    const id = window.requestAnimationFrame(() => {
      frameIds.current.delete(id);
      callback();
    });
    frameIds.current.add(id);
  }, []);

  return { timeout, frame };
}

function InviteWaitingPage({ roomName, compact, onRefresh }: { roomName: string; compact: boolean; onRefresh: () => void }) {
  const cardStyle: CSSProperties = {
    width: "min(640px, 100%)",
    padding: compact ? "30px 22px" : "44px 52px",
    border: "1px solid var(--border-1)",
    borderRadius: compact ? 22 : 28,
    background: "var(--bg-surface)",
    boxShadow: "var(--sh-lift)",
  };
  const actionStyle: CSSProperties = {
    display: "flex",
    flexDirection: compact ? "column" : "row",
    gap: 10,
    marginTop: 26,
  };

  return (
    <div className="page-error" style={waitingPageStyle}>
      <header style={waitingHeaderStyle}>
        <Link to="/" style={waitingBrandStyle} aria-label="Parlor 首页">
          <span style={waitingMarkStyle} aria-hidden="true"><ParlorMark size={15} strokeWidth={2.1} /></span>
          <span>Parlor</span>
        </Link>
        <Link to="/home" style={{ color: "var(--text-2)", fontSize: 13 }}>回到我的房间</Link>
      </header>

      <main style={waitingMainStyle}>
        <section style={cardStyle} aria-labelledby="invite-waiting-title">
          <div style={{ display: "flex", alignItems: "center", gap: 12, color: "var(--text-2)", fontSize: 13 }}>
            <span style={waitingIconStyle} aria-hidden="true"><Clock3 size={18} strokeWidth={1.9} /></span>
            <span>正在等待房主批准</span>
          </div>

          <h1 id="invite-waiting-title" style={{ margin: "22px 0 0", fontSize: compact ? 27 : 32, letterSpacing: "-0.025em" }}>
            已提交加入申请
          </h1>
          <p style={{ margin: "12px 0 0", color: "var(--text-1)", fontSize: 16, lineHeight: 1.65 }}>
            {roomName ? `房间「${roomName}」的房主批准后会自动允许进入。` : "房主批准后会自动允许进入。"}
            批准后本页会自动继续，不需要重新打开邀请链接。
          </p>

          <div style={{ marginTop: 24, paddingTop: 20, borderTop: "1px solid var(--border-1)" }}>
            <h2 style={{ margin: 0, fontSize: 15 }}>为什么需要房主确认？</h2>
            <p style={{ margin: "8px 0 0", color: "var(--text-2)", lineHeight: 1.7 }}>
              房间里的对话和资料只对成员开放。房主确认受邀人后，才会开放进入权限。
            </p>
          </div>

          <div role="status" style={{
            display: "flex", alignItems: "center", gap: 10, marginTop: 22, padding: "12px 14px",
            border: "1px solid var(--border-1)", borderRadius: 14, background: "var(--bg-subtle)", color: "var(--text-2)",
          }}>
            <span className="spinner" aria-hidden="true" />
            <span><strong style={{ color: "var(--text-1)" }}>正在自动检查状态</strong><br />每 5 秒检查一次，你也可以立即检查。</span>
          </div>

          <div style={actionStyle}>
            <button type="button" className="btn btn-primary" style={{ minHeight: 44, justifyContent: "center" }} onClick={onRefresh}>
              <RefreshCw size={15} strokeWidth={2} aria-hidden="true" />
              立即检查
            </button>
            <Link to="/home" className="btn btn-secondary" style={{ minHeight: 44, justifyContent: "center" }}>
              回到我的房间
            </Link>
          </div>

          <p style={{ margin: "18px 0 0", color: "var(--text-3)", fontSize: 13, lineHeight: 1.6 }}>
            你可以安全离开。稍后可从邀请链接或「我的房间」继续。
          </p>
        </section>
      </main>
    </div>
  );
}

function RoomPageContent() {
  const roomId = useParams().roomId ?? "";
  const width = useViewportWidth();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const workspace = useRoomWorkspace(roomId);
  const roomPrefsIdentity = workspace.isEncrypted
    ? (workspace.myXmtpAddress || workspace.permissionsQuery?.data?.members?.find((m) => m.user_id === workspace.user?.id)?.xmtp_address || null)
    : (workspace.user?.id ?? null);
  const roomPrefsMaterial = workspace.isEncrypted ? workspace.draftKeyMaterial : workspace.unencryptedDraftKeyMaterial;
  const roomPrefs = useRoomPrefs({ roomId, identityAddress: roomPrefsIdentity ?? "", material: roomPrefsIdentity ? roomPrefsMaterial : null });
  // 安静到我打开它：本次挂载时刻之前写入的哨兵记录，在这次进房时自动清除（只清一次）。
  const roomMountedAtRef = useRef(Date.now());
  const quietOpenClearedRef = useRef(false);
  useEffect(() => {
    if (quietOpenClearedRef.current || roomPrefs.locked) return;
    const quietRecord = roomPrefs.records.find((record) => record.kind === "quiet" && record.roomId === roomId);
    if (shouldClearRoomQuietOnOpen({
      quietUntil: roomPrefs.quietUntil,
      quietRecordAt: quietRecord?.at ?? null,
      mountedAtMs: roomMountedAtRef.current,
    })) {
      quietOpenClearedRef.current = true;
      void roomPrefs.setQuietUntil(null);
    }
  }, [roomPrefs.locked, roomPrefs.quietUntil, roomPrefs.records, roomId, roomPrefs.setQuietUntil]);
  const quietActive = isRoomQuietActive(roomPrefs.quietUntil, Date.now());
  function handleQuietUntilChange(until: number | null) {
    void roomPrefs.setQuietUntil(until);
    if (until === null) {
      toast("这个房间恢复提醒了。", "ok");
    } else if (until === ROOM_QUIET_UNTIL_OPEN_SENTINEL) {
      toast("这个房间安静到你下次打开它。等你拍板的高风险事项仍会提醒。", "ok");
    } else {
      toast("这个房间安静 1 小时。等你拍板的高风险事项仍会提醒。", "ok");
    }
  }
  const unlockedChecklistIdentity = workspace.isEncrypted
    ? workspace.myXmtpAddress
      || workspace.permissionsQuery.data?.members?.find((member) => member.user_id === workspace.user?.id)?.xmtp_address
      || null
    : null;
  const [rememberedChecklistIdentity, setRememberedChecklistIdentity] = useState<string | null>(null);
  useEffect(() => {
    if (unlockedChecklistIdentity) setRememberedChecklistIdentity(unlockedChecklistIdentity);
  }, [unlockedChecklistIdentity]);
  const checklistIdentity = workspace.isEncrypted
    ? workspace.draftKeyMaterial ? unlockedChecklistIdentity : rememberedChecklistIdentity
    : workspace.user?.id ?? null;
  const checklist = useRoomChecklist({
    roomId,
    identityAddress: checklistIdentity,
    keyMaterial: workspace.isEncrypted ? workspace.draftKeyMaterial : workspace.unencryptedDraftKeyMaterial,
    xmtpGroupId: workspace.isEncrypted ? workspace.room?.xmtp_group_id : null,
    publishGate: workspace.checklistPublishGate,
  });
  const checklistEditor = useRoomChecklistEditorState(roomId);
  const checklistLocked = workspace.isEncrypted && !workspace.draftKeyMaterial;
  useDocumentTitle(workspace.room?.name ? `${workspace.room.name} · Parlor` : "房间 · Parlor");
  const { room, user, isEncrypted, myXmtpAddress, seats, pending, requests, search, statusView } = workspace;
  const isOwner = workspace.myRoomRole === "owner";
  const [scopedPrefill, setScopedPrefill] = useState<{ roomId: string; text: string }>();
  const prefill = scopedPrefill?.roomId === roomId ? scopedPrefill : undefined;
  const setPrefill = (value: { text: string }) => setScopedPrefill({ roomId, text: value.text });
  useEffect(() => setScopedPrefill(undefined), [roomId]);
  const composerSlot = useRef<HTMLDivElement>(null);
  const composerShortcuts = useRef<ComposerShortcuts>(null);
  const ownedDomCallbacks = useOwnedDomCallbacks();
  const visibleSearch = search.showSearch && (!isEncrypted || workspace.xmtpPlaintextVisible);
  const [searchHighlight, setSearchHighlight] = useState<{ roomId: string; messageId: string; query: string } | null>(null);
  useEffect(() => {
    if (!visibleSearch) setSearchHighlight(null);
  }, [visibleSearch]);
  useEffect(() => subscribeSessionInvalidation(() => setScopedPrefill(undefined)), []);
  const lockRoom = workspace.lock;
  const focusComposer = useCallback(() => {
    composerSlot.current?.querySelector<HTMLTextAreaElement>(".wb-composer__input")?.focus();
  }, []);

  const closeRoomSearch = useCallback(() => {
    search.closeSearch();
    ownedDomCallbacks.frame(() => {
      document.querySelector<HTMLButtonElement>("[data-room-search-trigger]")?.focus({ preventScroll: true });
    });
  }, [search.closeSearch, ownedDomCallbacks]);

  const workStates = useSeatWorkStates(roomId, workspace.roomLoaded);
  const [peekRoomId, setPeekRoomId] = useState<string | null>(null);
  const [membersDrawerOpen, setMembersDrawerOpen] = useState(false);
  useEffect(() => { setMembersDrawerOpen(false); }, [roomId]);
  const [checklistChoice, setChecklistChoice] = useState<{ roomId: string; open: boolean }>();
  const checklistId = useId();
  const checklistDrawer = width < 1100;
  const checklistVisible = (!checklistLocked || checklist.state === "locked")
    && (checklist.state === "ready" || checklist.state === "locked");
  const checklistRequested = checklistChoice?.roomId === roomId
    ? checklistChoice.open
    : !checklistDrawer && checklist.state === "ready" && checklist.items.length > 0;
  const setChecklistOpen = useCallback((open: boolean) => setChecklistChoice({ roomId, open }), [roomId]);
  const revealChecklist = useCallback(() => setChecklistOpen(true), [setChecklistOpen]);
  function closeChecklist() {
    setChecklistOpen(false);
    ownedDomCallbacks.frame(() => document.querySelector<HTMLButtonElement>(".wb-checklist-toggle")?.focus({ preventScroll: true }));
  }
  const tabParam = params.get("panel");
  const panel = inspectorTab(tabParam);
  const tab = panel ?? "members";
  const peekOpen = peekRoomId === roomId;
  const inspectorLevel: InspectorLevel = panel ? "focus" : peekOpen ? "peek" : "status";
  useEffect(() => {
    if (peekRoomId && (panel || peekRoomId !== roomId)) setPeekRoomId(null);
  }, [panel, peekRoomId, roomId]);
  const showInspector = inspectorLevel !== "status";
  const checklistOpen = checklistRequested && !showInspector;
  const focusComposerAfterClose = useRef(false);
  useEffect(() => {
    if (showInspector || !focusComposerAfterClose.current) return;
    focusComposerAfterClose.current = false;
    ownedDomCallbacks.frame(focusComposer);
  }, [showInspector, ownedDomCallbacks, focusComposer]);
  const knowledge = useRoomKnowledge(roomId, user?.id, Boolean(showInspector && workspace.roomLoaded && !isEncrypted));
  const knowledgeCount = knowledge.data
    ? new Set(knowledge.data.pages.flatMap((page) => page.docs.map((doc) => doc.id))).size : undefined;

  function openFocus(next: InspectorTab) {
    setParams((previous) => {
      const url = new URLSearchParams(previous);
      url.set("panel", next);
      return url;
    }, { replace: true });
  }

  function openPeek() {
    setPeekRoomId(roomId);
    setParams((previous) => {
      const url = new URLSearchParams(previous);
      url.delete("panel");
      return url;
    }, { replace: true });
  }

  function closeInspector(restoreFocus = true) {
    setPeekRoomId(null);
    setParams((previous) => {
      const url = new URLSearchParams(previous);
      url.set("panel", "closed");
      return url;
    }, { replace: true });
    if (!restoreFocus) return;
    const restoreTriggerFocus = () => {
      const active = document.activeElement;
      if (active instanceof HTMLElement && active !== document.body && active.isConnected) return;
      const selectors = tab === "invite"
        ? ['button[aria-label="邀请成员或助手"]']
        : tab === "members"
          ? ['button[aria-label="打开成员"]', 'button[aria-label="更多房间操作"]']
          : ['button[aria-label="更多房间操作"]'];
      const trigger = selectors
        .flatMap((selector) => [...document.querySelectorAll<HTMLButtonElement>(selector)])
        .find((button) => button.checkVisibility());
      trigger?.focus({ preventScroll: true });
    };
    ownedDomCallbacks.frame(() => ownedDomCallbacks.frame(() => {
      restoreTriggerFocus();
      ownedDomCallbacks.timeout(restoreTriggerFocus, 80);
    }));
  }

  const handleRoomKey = useEffectEvent((event: KeyboardEvent) => {
    if (event.key !== "/" && event.key !== "@" && event.key !== ".") return;
    if (!room || workspace.inviteAccepting || workspace.pendingApproval || workspace.roomError) return;
    const target = event.composedPath()[0];
    const active = target instanceof Element ? target : document.activeElement;
    const editable = active?.closest("[contenteditable]");
    const action = roomShortcut(event, {
      editing: Boolean(active?.closest('input, textarea, select, form, [role="textbox"], [role="combobox"], [role="listbox"]')
        || (editable && editable.getAttribute("contenteditable") !== "false")),
      overlayOpen: [...document.querySelectorAll('dialog[open], :is([role="dialog"], [role="alertdialog"], [role="menu"]):not(dialog)')]
        .some((overlay) => !overlay.closest('[hidden], [inert], [aria-hidden="true"], details:not([open])')),
      canCompose: workspace.canSendNow && !workspace.isObserver,
    });
    if (!action) return;
    if (action === "inspector") {
      event.preventDefault();
      if (showInspector) closeInspector();
      else openPeek();
    } else if (composerShortcuts.current?.open(action)) {
      event.preventDefault();
    }
  });
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => handleRoomKey(event);
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  function focusChecklist() {
    closeInspector(false);
    openRoomChecklist(roomId);
  }

  const deleteRoom = useMutation({
    mutationFn: () => apiJson(`/api/v1/rooms/${encodeURIComponent(roomId)}`, { method: "DELETE" }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["rooms"], exact: true });
      navigate("/home");
    },
  });

  const focusDeepLinkHandledRef = useRef("");
  const focusDeepLinkKey = [
    roomId,
    params.get("focus") ?? "",
    params.get("seat") ?? "",
    params.get("redemption") ?? "",
  ].join("|");

  useEffect(() => {
    const intent = params.get("focus");
    if (!intent || focusDeepLinkHandledRef.current === focusDeepLinkKey || !workspace.roomLoaded) return;

    if (intent === "review") {
      focusChecklist();
      focusDeepLinkHandledRef.current = focusDeepLinkKey;
      return;
    }

    if (intent === "assistant") {
      const seatId = params.get("seat") ?? "";
      const row = activeAssistantStatusRows(seats, workStates.states).find((candidate) => candidate.seatId === seatId);
      if (!row) return;
      if (row.workState === "needs_review") focusChecklist();
      else openPeek();
      ownedDomCallbacks.frame(() => ownedDomCallbacks.frame(() => {
        const target = [...document.querySelectorAll<HTMLElement>("[data-assistant-seat-id]")]
          .find((element) => element.dataset.assistantSeatId === seatId);
        target?.scrollIntoView({ behavior: "smooth", block: "center" });
        target?.focus({ preventScroll: true });
      }));
      focusDeepLinkHandledRef.current = focusDeepLinkKey;
      return;
    }

    if (intent === "approval") {
      const redemptionId = params.get("redemption") ?? "";
      const request = pending.find((candidate) => candidate.id === redemptionId || redemptionRequestKey(candidate) === redemptionId);
      if (!request) return;
      focusDecision(request);
      focusDeepLinkHandledRef.current = focusDeepLinkKey;
    }
  }, [focusDeepLinkKey, params, workspace.roomLoaded, seats, workStates.states, pending, ownedDomCallbacks]);

  useEffect(() => {
    if (!workspace.pendingApproval) return;
    const refresh = () => {
      void workspace.roomQuery.refetch();
      void workspace.permissionsQuery.refetch();
    };
    const recoverWhenVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    const timer = window.setInterval(refresh, 5000);
    document.addEventListener("visibilitychange", recoverWhenVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", recoverWhenVisible);
    };
  }, [workspace.pendingApproval, workspace.roomQuery, workspace.permissionsQuery]);

  if (workspace.inviteAccepting) return <div className="loading-center" role="status">正在验证入群邀请并开通房间权限…</div>;
  if (workspace.pendingApproval) return <InviteWaitingPage
    roomName={room?.name?.trim() ?? ""}
    compact={width < 640}
    onRefresh={() => {
      void workspace.roomQuery.refetch();
      void workspace.permissionsQuery.refetch();
    }}
  />;
  if (workspace.roomError || (workspace.roomLoaded && !room)) return <div className="page-error card">
    <p>{workspace.inviteAcceptError ?? workspace.roomError?.message ?? "房间不存在或没有访问权限。"}</p>
    <div className="wb-actions">
      <button type="button" className="btn btn-primary" onClick={() => {
        void workspace.roomQuery.refetch();
        void workspace.permissionsQuery.refetch();
      }}>重新加载</button>
      <Link to="/home" className="btn btn-secondary">回到房间</Link>
    </div>
  </div>;

  const members = workspace.permissionsQuery.data?.members ?? [];
  const tasks = workspace.tasks.filter((task) => task.room_id === roomId);
  const roomNames = new Map(members.map((member) => [member.user_id, member.display_name || member.username]));
  for (const seat of seats) {
    roomNames.set(seat.seat_id, seat.agent_display_name);
    if (seat.agent_user_id) roomNames.set(seat.agent_user_id, seat.agent_display_name);
  }
  const humans = members.filter((member) => member.user_type !== "agent");
  const hasOtherMembers = humans.some((member) => member.user_id !== user?.id);
  const agents = seats.filter((seat) => seat.group_status !== "removed");
  const avatars: (AvatarProps & { id: string })[] = [
    ...humans.map((member): AvatarProps & { id: string } => ({
      id: member.user_id, name: member.display_name || member.username || member.user_id,
      actor: member.user_id === user?.id ? "me" : "human", size: "sm",
    })),
    ...agents.map((seat): AvatarProps & { id: string } => ({
      id: seat.seat_id, name: seat.agent_display_name, actor: seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" : "local", size: "sm",
    })),
  ];
  const encryptionState = workspace.session.kind === "ready"
    ? { ready: true as const }
    : { ready: false as const, connecting: workspace.session.kind === "connecting" };
  const encryption = isEncrypted ? {
    ...encryptionState, groupId: room?.xmtp_group_id, address: myXmtpAddress, onLock: lockRoom,
  } : undefined;
  let composerNotice = "正在连接房间…";
  if (isEncrypted) {
    if (workspace.revocationSendBlocked) composerNotice = workspace.revocationSendBlockMessage;
    else if (workspace.session.kind === "connecting") composerNotice = "正在准备加密连接…";
    else if (workspace.session.kind === "locked") composerNotice = "解锁这把房间锁后就能发消息";
    else composerNotice = "等待加密连接就绪…";
  }
  const permissions = {
    roomId, room, isEncrypted, isOwner, myXmtpAddress, xmtpClient: workspace.xmtpClient,
    xmtpGroupId: room?.xmtp_group_id, permissionsQuery: workspace.permissionsQuery,
  };
  const onPrefill = workspace.canSendNow ? (text: string) => {
    setPrefill({ text });
    focusComposer();
  } : undefined;
  const onStalledAction = (lane: { seatName: string }, action: "continue" | "retry" | "switch" | "answer" | "later") => { if (action === "later") toast("先放一放，30 分钟后我再提醒你。", "ok"); else if (action === "continue") onPrefill?.(buildMidTaskSteeringDraft({ assistantName: lane.seatName, action: "continue" })); else if (action === "retry") onPrefill?.(buildMidTaskSteeringDraft({ assistantName: lane.seatName, action: "retry" })); else if (action === "answer") onPrefill?.(buildMidTaskSteeringDraft({ assistantName: lane.seatName, action: "steer" })); };
  const canWriteRoom = workspace.myRoomRole === "owner" || workspace.myRoomRole === "member";
  const returnToComposer = workspace.canSendNow ? (text?: string) => {
    if (text) setPrefill({ text });
    if (width < 1024) {
      focusComposerAfterClose.current = true;
      closeInspector(false);
    } else {
      ownedDomCallbacks.frame(focusComposer);
    }
  } : undefined;
  const onAddToChecklist = (message: DisplayMessage) => {
    const added = checklist.addItem(checklistDraftFromMessage(message));
    if (added) {
      setChecklistOpen(true);
      toast("已记入验收清单。", "ok");
    }
    else toast("清单还没有准备好，请稍后再试。", "danger");
  };
  const approvedMessages = requests.joined.map((request) => ({
    id: `joined-${request.id}`, room_id: roomId, sender_id: "system",
    content: `${request.displayName} 已加入房间`, sender_type: "system" as const, msg_type: "system" as const,
    actor: "human" as const, sourceSubtitle: "", created_at: request.decided_at || new Date().toISOString(),
  }));
  const renderedMessages = mergeMessagesByCreatedAt(workspace.displayMessages, approvedMessages);
  const syncingRequest = requests.syncingRequest;
  const streamItems = streamItemsWithDecisions({
    messages: renderedMessages,
    requests: pending,
    canDecide: isOwner,
    ...(requests.syncing ? { syncingName: requests.syncing } : {}),
    ...(syncingRequest ? { syncingRequest } : {}),
  });
  const assistantActivities = latestAssistantActivities(renderedMessages);
  const assistantRows = assistantRowsWithActivity(activeAssistantStatusRows(seats, workStates.states), assistantActivities);
  const assistantActivityLocked = isEncrypted && workspace.session.kind !== "ready";
  const checklistSummary = checklist.state === "ready" ? checklistSummaryFrom(checklist.items) : null;
  const onlineMembers = [...new Set(workspace.participants
    .filter((participant) => participant.sender_type === "human")
    .map((participant) => participant.sender_name.trim() || participant.sender_id.slice(0, 8)))];
  const statusText = inspectorStatusText({ pendingCount: pending.length, assistantRows });
  const peekModel = {
    pendingCount: pending.length,
    pendingNames: pending.map((request) => request.displayName),
    assistantRows,
    checklist: checklistSummary,
    onlineMembers,
  };
  const reassuranceMembers: { id: string; name: string; kind: "human" | "agent" }[] = (workspace.permissionsQuery?.data?.members ?? []).map((member) => ({
    id: member.user_id,
    name: member.display_name?.trim() || member.username?.trim() || member.user_id.slice(0, 8),
    kind: member.user_type === "agent" ? "agent" : "human",
  }));
  const reassurance = reassuranceMembers.length > 0
    ? { ready: !workspace.isEncrypted || workspace.session.kind === "ready", members: reassuranceMembers }
    : null;

  // Wave 184C 成员抽屉数据：与 MembersTab 同源（权限成员 + 座位 + 工作状态），只做白话投影。
  const drawerOnline = new Set(workspace.participants.map((participant) => participant.sender_id));
  const drawerHumans: RoomDrawerHuman[] = humans.map((member) => ({
    id: member.user_id,
    name: member.display_name || member.username || member.user_id,
    roleLabel: member.role === "owner" ? undefined : member.role === "viewer" ? "观察者" : "协作者",
    isOwner: member.role === "owner",
    isMe: member.user_id === user?.id,
    online: drawerOnline.has(member.user_id),
  }));
  const drawerAssistants: RoomDrawerAssistant[] = agents.map((seat) => {
    const localSeat = workspace.localSeats.find((local) => local.seatId === seat.seat_id);
    const activity = assistantActivityForSeat(seat, assistantActivities);
    return {
      id: seat.seat_id,
      name: seat.agent_display_name,
      origin: seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" : "local",
      originLabel: seat.source === "invite" || seat.kind === "cloud-agent" ? "云端助手" : "电脑端助手",
      workState: workStates.bySeatId.get(seat.seat_id)?.workState ?? "idle",
      paused: Boolean(seat.paused_at || localSeat?.pausedAt),
      pending: seat.group_status === "pending",
      activitySummary: activity?.summary,
      activityLocked: assistantActivityLocked,
      loopGuardPaused: Boolean(localSeat?.loopGuardPaused),
      editable: Boolean(isOwner || seat.owner_user_id === user?.id),
    };
  });
  const drawerSeatById = new Map(agents.map((seat) => [seat.seat_id, seat]));

  function handleAssistantStatusSelect(row: (typeof assistantRows)[number]) {
    if (row.workState === "needs_review") focusChecklist();
    else openPeek();
  }

  function jumpToMessage(messageId: string, query = "") {
    if (!renderedMessages.some((message) => message.id === messageId)) return;
    setSearchHighlight(query.trim() ? { roomId, messageId, query: query.trim() } : null);
    const inner = document.querySelector<HTMLElement>(".wb-stream__inner");
    const target = inner ? [...inner.querySelectorAll<HTMLElement>("[data-message-id]")]
      .find((element) => element.dataset.messageId === messageId) : undefined;
    if (!target) {
      window.dispatchEvent(new CustomEvent(MESSAGE_LIST_SCROLL_TO_EVENT, { detail: { messageId } }));
      return;
    }
    document.querySelectorAll(".wb-search-hit").forEach((node) => node.classList.remove("wb-search-hit"));
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.classList.add("wb-search-hit");
    ownedDomCallbacks.timeout(() => target.classList.remove("wb-search-hit"), 1500);
  }

  function focusDecision(request: PendingRequest) {
    const key = redemptionRequestKey(request);
    const card = [...document.querySelectorAll<HTMLElement>(".wb-decision-card")]
      .find((element) => element.dataset.redemptionKey === key);
    if (!card) {
      openFocus("members");
      return;
    }
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    ownedDomCallbacks.timeout(() => card.querySelector<HTMLButtonElement>(".wb-decision-card__actions button")?.focus(), 180);
  }

  function focusUnlock() {
    document.querySelector<HTMLInputElement>("#xmtp-unlock-password")?.focus();
  }

  function decideRequest(request: PendingRequest, allow: boolean) {
    window.setTimeout(() => {
      const key = [...redemptionsKey(roomId), "pending"];
      client.setQueryData<RedemptionView[]>(key, (current) => current?.filter((row) => row.id !== request.id) ?? current);
      void requests.onDecide(request, allow);
    }, 0);
  }

  const requestActions = { ...requests, onDecide: decideRequest };
  const reviewRows = assistantRows.filter((row) => row.workState === "needs_review");
  const blockedRows = assistantRows.filter((row) => row.workState === "blocked");
  const mobileCommands: MobileCommandDeckAction[] = [];
  if (isEncrypted && statusView?.kind === "locked") {
    mobileCommands.push({
      id: "unlock-room",
      kind: "unlock",
      label: "解锁房间",
      hint: "输入口令后才能阅读加密聊天",
      onPress: focusUnlock,
    });
  }
  for (const row of reviewRows) {
    const activityId = row.activity?.messageId;
    mobileCommands.push({
      id: `review-${row.seatId}`,
      kind: "review",
      label: "验收成果",
      hint: `${row.label} 的结果等你验收`,
      onPress: focusChecklist,
      ...(activityId ? {
        secondary: {
          label: "看成果",
          ariaLabel: `查看 ${row.label} 的最新成果`,
          onPress: () => jumpToMessage(activityId),
        },
      } : {}),
    });
  }
  for (const row of blockedRows) {
    const activityId = row.activity?.messageId;
    mobileCommands.push({
      id: `blocked-${row.seatId}`,
      kind: "blocked",
      label: "查看卡住助手",
      hint: `${row.label} 需要帮忙`,
      onPress: () => handleAssistantStatusSelect(row),
      ...(activityId ? {
        secondary: {
          label: "看回复",
          ariaLabel: `查看 ${row.label} 的最近回复`,
          onPress: () => jumpToMessage(activityId),
        },
      } : {}),
    });
  }
  return (
    <RoomShell roomId={roomId} pendingCount={pending.length} shellReady={workspace.canSendNow} searchOpen={visibleSearch} mobileDeck={<MobileCommandDeck key={roomId} actions={mobileCommands} />}
      header={<div className="wb-room-head-wrap">
        <RoomHeader name={room?.name ?? "加载中…"}
          checklist={checklistVisible ? { id: checklistId, open: checklistOpen,
            done: checklistSummary?.done, total: checklistSummary?.total, onToggle: () => {
              if (showInspector) closeInspector();
              setChecklistOpen(!checklistOpen);
            },
          } : undefined}
          encryption={encryption}
          avatars={avatars} pending={pending.length} inspector={showInspector} searchOpen={search.showSearch} notifications={workspace.notifEnabled}
          searchEnabled={!isEncrypted || workspace.xmtpPlaintextVisible}
          onSearch={() => search.showSearch ? closeRoomSearch() : search.setShowSearch(true)}
          onNotify={() => void workspace.toggleNotifications().catch(() => toast("无法更新通知设置。", "danger"))}
          onInvite={() => openFocus("invite")} onMembers={() => setMembersDrawerOpen(true)} membersOpen={membersDrawerOpen}
          quietUntil={roomPrefs.quietUntil} onQuietUntilChange={roomPrefs.locked ? undefined : handleQuietUntilChange}
          onInspector={() => showInspector ? closeInspector() : openPeek()} />
        <InspectorStatusPill text={statusView || quietActive ? null : statusText} onOpen={openPeek} />
        <RoomMembersDrawer open={membersDrawerOpen} humans={drawerHumans} assistants={drawerAssistants}
          busyAssistantId={workspace.seatActions.removingId || workspace.seatActions.pausingId}
          error={workspace.seatActions.removeError || workspace.seatActions.pauseError}
          onClose={() => setMembersDrawerOpen(false)}
          onMention={onPrefill ? (text) => { setMembersDrawerOpen(false); onPrefill(text); } : undefined}
          onTogglePause={(assistant) => { const seat = drawerSeatById.get(assistant.id); if (seat) void workspace.seatActions.handleSetPaused(seat, !assistant.paused); }}
          onRemove={(assistant) => { const seat = drawerSeatById.get(assistant.id); if (seat) void workspace.seatActions.handleRemoveSeat(seat); }} />
      </div>}
      checklist={checklistVisible ? {
        id: checklistId, open: checklistOpen, drawer: checklistDrawer, close: closeChecklist,
        content: <RoomChecklistCard roomId={roomId} checklist={checklist} currentUserLabel={user?.display_name || user?.username || "我"}
          editor={checklistEditor} onOpen={revealChecklist} onClose={closeChecklist} assignees={avatars} />,
      } : undefined}
      search={!isEncrypted || workspace.xmtpPlaintextVisible
        ? <RoomSearch search={search} encrypted={isEncrypted} onSelectMessage={jumpToMessage} onClose={closeRoomSearch} />
        : null}
      messages={<MessageList roomId={roomId} messages={renderedMessages} items={streamItems} byId={workspace.displayMessageById} owner={isOwner} candidates={workspace.candidates}
        searchHighlight={visibleSearch && searchHighlight?.roomId === roomId ? { messageId: searchHighlight.messageId, query: searchHighlight.query } : undefined}
        decisionActions={{ busy: requestActions.busy, encrypted: isEncrypted, error: requestActions.error, onDecide: requestActions.onDecide }}
        onAssistantStatusSelect={handleAssistantStatusSelect}
        onPrefill={onPrefill} onAddToChecklist={onAddToChecklist} onPin={(message) => {
          if (roomPrefs.pin && roomPrefs.pin.messageId !== message.id) {
            const oldMsg = workspace.displayMessageById.get(roomPrefs.pin.messageId ?? "");
            const oldLine = oldMsg ? `${oldMsg.sender_name || "一位成员"}：${(oldMsg.content ?? "").replace(/\s+/gu, " ").slice(0, 40)}` : "之前钉住的那条";
            toast(`已换成这条。之前钉住的是「${oldLine}」，已取消钉住。`, "ok");
          }
          void roomPrefs.setPin(message.id);
        }} onLater={(message, dueAt) => { void roomPrefs.addLater(message.id, dueAt); toast("已记到稍后清单，到时间会浮出来。", "ok"); }} onReply={isEncrypted && !workspace.isObserver ? (message) => {
          focusComposer();
          workspace.setReplyTarget({
            id: message.id, senderInboxId: message.xmtpSenderInboxId,
            senderName: message.sender_name || message.sender_id.slice(0, 8),
            excerpt: message.content.replace(/\s+/gu, " ").slice(0, 60),
          });
        } : undefined}
        notice={<>
          {(!isEncrypted || workspace.xmtpPlaintextVisible) && roomPrefs.pin && workspace.displayMessageById.get(roomPrefs.pin.messageId ?? "") && (
            <PinnedBar
              sender={workspace.displayMessageById.get(roomPrefs.pin.messageId ?? "")?.sender_name || "一位成员"}
              excerpt={(workspace.displayMessageById.get(roomPrefs.pin.messageId ?? "")?.content ?? "").replace(/\s+/gu, " ").slice(0, 60)}
              onJump={() => { const id = roomPrefs.pin?.messageId; if (id) jumpToMessage(id); }}
              onUnpin={() => void roomPrefs.setPin(null)}
            />
          )}
          {roomPrefs.later.filter((r) => (r.dueAt ?? 0) <= Date.now()).slice(0, 3).map((r) => (
            <div key={`${r.roomId}:${r.messageId}`} className="wb-room-later-due" role="status">
              <span>到时间再看这条了</span>
              <button type="button" className="ui-button ui-button--secondary ui-button--sm" onClick={() => { if (r.messageId) jumpToMessage(r.messageId); }}>去看</button>
              <button type="button" className="ui-button ui-button--ghost ui-button--sm" onClick={() => { if (r.messageId) void roomPrefs.addLater(r.messageId, Date.now() + 30 * 60 * 1000); }}>再稍后 30 分钟</button>
              <button type="button" className="ui-button ui-button--ghost ui-button--sm" onClick={() => { if (r.messageId) void roomPrefs.clearLater(r.messageId); }}>完成</button>
            </div>
          ))}
          {workspace.guardedLocalSeats.length > 0 && <SeatGuardNotice seats={workspace.guardedLocalSeats}
            onWriteMessage={workspace.canSendNow ? focusComposer : undefined} />}
          {workspace.showCrashBanner && <div className="wb-notice">
            <AlertCircle size={17} /><span>电脑助手（{workspace.crashedLocalSeats.map((seat) => seat.agentKey).join("、")}）异常退出。</span>
            <HelperLink className="ui-button ui-button--secondary ui-button--sm" action="console">打开本机助手查看</HelperLink>
            <IconButton label="关闭提示" size="sm" onClick={workspace.dismissCrash}><X size={14} /></IconButton>
          </div>}
                    {statusView && <RoomStatusCard view={statusView} roomId={roomId} address={myXmtpAddress} isOwner={isOwner} hasOtherMembers={hasOtherMembers}
            accepted={workspace.invite.kind === "accepted"} binding={workspace.bindingGroup} canBind={Boolean(workspace.xmtpClient)}
            onUnlock={workspace.setUnlockedKey} onBind={() => void workspace.handleQuickBindGroup()} onReconnect={workspace.reconnect}
            onRetryInvite={workspace.invite.kind === "redeemFailed" && workspace.invite.retryable ? workspace.retryInvite : undefined}
            inviteRelay={{
              approvalPassed: workspace.invite.kind === "redeemed" || statusView.kind === "awaitingAdd" || Boolean(workspace.myRoomRole),
              deviceKeyRegistered: Boolean(myXmtpAddress && workspace.xmtpClient),
              groupConfirmed: workspace.session.kind === "ready",
              checking: workspace.groupSync.checking,
              lastError: workspace.groupSync.lastError,
              onCheckNow: workspace.groupSync.checkNow,
            }}
            onInvite={() => openFocus("invite")} starters={workspace.starterChips} onStarter={onPrefill} />}
          {!isEncrypted && workspace.messagesQuery.isLoading && <p className="wb-status" role="status">加载消息…</p>}
          {!isEncrypted && workspace.messagesQuery.isError && <div className="wb-status wb-error" role="alert">
            <span>消息加载失败，请检查网络后重试。</span>
            <div className="wb-actions">
              <button type="button" className="btn btn-secondary" onClick={() => void workspace.messagesQuery.refetch()}>重新加载</button>
            </div>
          </div>}
          {!isEncrypted && workspace.messagesQuery.isSuccess && !workspace.messagesQuery.isError
            && !workspace.displayMessages.length && (
              onPrefill ? <RoomQuickstart roomId={roomId} onInvite={() => openFocus("invite")}
                starters={workspace.starterChips.length ? workspace.starterChips : undefined} onStarter={onPrefill} />
                : <p className="wb-status wb-welcome__plain">对话已就绪</p>
            )}
        </>} />}
      status={<AssistantStatusStrip rows={assistantRows} onSelect={handleAssistantStatusSelect} onStalledAction={onStalledAction} />}
      composer={workspace.isObserver ? <div className="wb-composer-notice">当前为只读观察者模式，仅可旁听工作过程。</div>
        : <div className="wb-composer-slot">
          {!workspace.canSendNow && <div className="wb-composer-notice">
            <span>{composerNotice}</span>
            {isEncrypted && workspace.revocationGateState !== "clear" && <button
              type="button"
              className="btn btn-secondary"
              style={{ minHeight: 44, marginInlineStart: 10 }}
              onClick={() => void workspace.recheckRevocations()}
            >重新核对</button>}
          </div>}
          {(workspace.canSendNow || !isEncrypted) && <div ref={composerSlot} hidden={!workspace.canSendNow}>
            <Composer disabled={!workspace.canSendNow} ref={composerShortcuts} candidates={workspace.candidates} seatWorkStates={workStates.bySeatId} onlineAgents={workspace.onlineAgentNames}
              encrypted={isEncrypted} onSend={workspace.handleSend} roomId={roomId} prefill={prefill}
              identityAddress={isEncrypted ? myXmtpAddress || null : user?.id}
              draftKeyMaterial={isEncrypted ? workspace.draftKeyMaterial : workspace.unencryptedDraftKeyMaterial} onRequestFocus={focusComposer}
              replyTarget={workspace.replyTarget} onCancelReply={() => workspace.setReplyTarget(null)} />
          </div>}
        </div>}
      inspector={<RoomInspector level={inspectorLevel} tab={tab} pending={pending.length} peek={peekModel} encryption={encryption} reassurance={reassurance}
        counts={{ tasks: tasks.length, members: humans.length + agents.length,
          knowledge: knowledgeCount === undefined ? undefined : knowledge.hasNextPage ? `${knowledgeCount}+` : knowledgeCount }}
        onTab={openFocus} onClose={closeInspector} onChecklist={focusChecklist} onUnlock={focusUnlock}>
        {tab === "members" && <MembersTab requests={isOwner ? pending : []} requestActions={requestActions}
          seats={seats} localSeats={workspace.localSeats} seatActions={workspace.seatActions} permissions={permissions} currentUserId={user?.id}
          online={new Set(workspace.participants.map((participant) => participant.sender_id))} onInvite={() => openFocus("invite")}
          seatWorkStates={workStates.bySeatId} updatingWorkSeatId={workStates.updatingSeatId} workStateError={workStates.updateError}
          onMarkWorkIdle={(seatId) => void workStates.markSeatIdle(seatId)} onPrefill={onPrefill}
          assistantActivities={assistantActivities} activityLocked={assistantActivityLocked} />}
        {tab === "invite" && <InviteTab permissions={permissions} />}
        {tab === "rules" && <RulesTab permissions={permissions} encryption={encryption} seats={seats} onLeave={() => navigate("/home")}
          onDelete={() => deleteRoom.mutate()} deleting={deleteRoom.isPending} error={deleteRoom.error?.message ?? ""} />}
        {tab === "tasks" && <TasksPanel key={roomId} roomId={roomId} userId={user?.id}
          tasks={isEncrypted ? tasks.map((task) => ({ ...task, query: "" })) : tasks}
          names={roomNames} canApprove={!isEncrypted && canWriteRoom && user?.user_type === "human"} onFollow={returnToComposer} onStart={returnToComposer} />}
        {tab === "knowledge" && <KnowledgePanel key={`${roomId}:${user?.id}`} roomId={roomId} userId={user?.id} knowledge={knowledge}
          encrypted={isEncrypted} canCreate={!isEncrypted && canWriteRoom} names={roomNames} onQuote={returnToComposer} />}
        {tab === "activity" && room && <ActivityTab roomId={roomId} encrypted={isEncrypted}
          agents={workspace.onlineAgentNames}
          attachmentMessages={workspace.xmtpPlaintextVisible ? workspace.displayMessages : undefined} />}
      </RoomInspector>}
    />
  );
}

export function RoomPage() {
  return <AppQueryProvider><RoomPageContent /></AppQueryProvider>;
}

export default RoomPage;
