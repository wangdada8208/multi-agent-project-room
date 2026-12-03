import "../components/ui/glisseCompat";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, ChevronDown, Plus, Search } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { HomeAttention } from "../components/home/HomeAttention";
import { HomeStartCard } from "../components/home/HomeStartCard";
import { HomeSnoozeUndoBar, type SnoozeUndoState } from "../components/home/HomeSnoozeUndoBar";
import { roomMatchesSearch } from "../components/home/roomSearch";
import { HomeStatusStrip } from "../components/rooms/HomeStatusStrip";
import { RoomCard } from "../components/rooms/RoomCard";
import { Button } from "../components/ui/Button";
import { Segmented } from "../components/ui/Segmented";
import { toast } from "../components/ui/Toast";
import { redemptionsKey } from "../hooks/room/usePendingRequests";
import { roomPermissionsKey, roomSeatsKey } from "../hooks/room/useRoomData";
import { isEditableShortcutTarget } from "../hooks/useGlobalShortcuts";
import type { RoomPermissionMember } from "../hubContracts.generated";
import { applicantIdentityFrom, type RedemptionApplicantFields } from "../hooks/useApprovalCenter";
import { fetchHubActivity, type HubActivityFeed } from "../lib/activityApi";
import {
  apiFetch,
  fetchRooms,
  getHomeSummary,
  roomsFromHomeSummary,
  type HomeActivitySummary,
  type HomePendingRedemption,
  type HomeSummaryResponse,
  type HomeWorkStateSummary,
} from "../lib/api";
import { apiJson } from "../lib/apiError";
import { cloudInviteName } from "../lib/domain/cloudInvite";
import {
  approvalAttentionItem,
  createAttentionSnooze,
  parseAttentionSnoozeRecords,
  pruneAttentionSnoozes,
  removeApprovalFromHomeSummary,
  restoreApprovalToHomeSummary,
  serializeAttentionSnoozeRecords,
  splitAttentionItems,
  type AttentionDecision,
  type AttentionDecisionState,
  type AttentionItemVm,
  type AttentionSnoozeMap,
} from "../lib/domain/attentionQueue";
import { summarizeHomeStatus, type HomeWorkStateSummaryInput } from "../lib/domain/homeStatus";
import { homePlainStatusRank, homeRoomStatusFrom, type HomeRoomStatusVm } from "../components/home/plainStatus";
import { pendingRequestsFrom, type PendingRequest } from "../lib/domain/pendingRequests";
import {
  approveRedemption,
  denyRedemption,
  HubHttpError,
  isNativeConnectivityError,
  listRoomRedemptions,
  listRoomSeats,
  type HubSeatView,
} from "../lib/localHelper";
import { fetchSeatWorkStateSummary } from "../lib/seatWorkStates";
import { seatWorkStateSummaryKey } from "../hooks/room/useSeatWorkStates";
import { useAuthStore } from "../stores/authStore";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { HOME_SUMMARY_QUERY_KEY, useWorkspaceAttention } from "../hooks/useWorkspaceAttention";
import { useWorkspaceUiStore } from "../stores/workspaceUiStore";
import type { Room } from "../types/chat";
import {
  isOnboardingDismissed,
  markOnboardingDismissed,
  OnboardingView,
  onboardingSteps,
  type OnboardingProgress,
} from "./OnboardingPage";
import "../components/rooms/Rooms.css";
import "./HomePage.css";
import "../styles-workspace.css";

type RoomFilter = "all" | "mine" | "pending";

type RoomPermissionsResponse = {
  members?: Array<Pick<RoomPermissionMember, "user_id" | "user_type">>;
};

type ApprovalAttentionItem = Extract<AttentionItemVm, { kind: "approval" }>;
type UndoableTriageAction = { type: "decision" | "snooze"; itemId: string };

const ATTENTION_SNOOZE_STORAGE_KEY = "mapr-home-attention-snoozes-v1";
const ATTENTION_DECISION_UNDO_MS = 5000;

function readStoredAttentionSnoozes(): AttentionSnoozeMap {
  try {
    const raw = window.sessionStorage.getItem(ATTENTION_SNOOZE_STORAGE_KEY);
    if (!raw) return {};
    return parseAttentionSnoozeRecords(JSON.parse(raw), Date.now());
  } catch {
    return {};
  }
}

function homeDialogIsOpen(): boolean {
  return Boolean(document.querySelector('dialog[open], [role="dialog"][aria-modal="true"]'));
}

function interactiveEnterTarget(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && Boolean(
    target.closest('button, a, input, textarea, select, summary, [role="button"], [role="link"]'),
  );
}

function decisionErrorMessage(error: unknown, decision: AttentionDecision): string {
  const label = decision === "approve" ? "同意" : "拒绝";
  if (error instanceof HubHttpError && /[\u3400-\u9fff]/u.test(error.message)) {
    return error.message;
  }
  if (isNativeConnectivityError(error)) {
    return "网络暂时连不上。申请还在，检查网络后再试。";
  }
  return `暂时不能提交「${label}」。申请还在，请稍后再试。`;
}

function withRealApplicantName(request: PendingRequest): PendingRequest {
  if (request.kind !== "human") return request;
  const applicantName = applicantIdentityFrom(request).name;
  return applicantName ? { ...request, displayName: applicantName } : request;
}

function activityFeedFromSummary(activity: HomeActivitySummary): HubActivityFeed {
  return {
    room_id: activity.room_id,
    items: activity.items,
    checkpoints: [],
    count: activity.count,
  };
}

function pendingRequestsFromHome(redemptions: readonly HomePendingRedemption[]): PendingRequest[] {
  return redemptions.flatMap((row) => {
    if (row.status !== "pending" || (row.kind !== "human" && row.kind !== "agent")) return [];
    const request: PendingRequest & RedemptionApplicantFields = {
      id: row.id,
      token: "",
      kind: row.kind,
      status: row.status,
      redeemer_user_id: row.redeemer_user_id,
      redeemer_address: row.redeemer_address,
      agent_user_id: row.agent_user_id,
      seat_id: row.seat_id,
      approved_scopes: row.approved_scopes,
      decided_by: row.decided_by,
      decided_at: row.decided_at,
      deny_reason: row.deny_reason,
      expires_at: row.expires_at,
      created_at: row.created_at,
      redeemer_display_name: row.redeemer_display_name,
      redeemer_username: row.redeemer_username,
      displayName: row.kind === "agent" ? "云端助手" : "协作者",
    };
    return [withRealApplicantName(request)];
  });
}

function workStateInputFrom(summary: HomeWorkStateSummary): HomeWorkStateSummaryInput {
  return {
    working: summary.working,
    blocked: summary.blocked,
    needsReview: summary.needs_review,
  };
}

function RoomsLoadingSkeleton() {
  return (
    <div className="wb-rooms-skeleton" role="status" aria-label="正在加载房间">
      <div className="wb-rooms-skeleton__toolbar" aria-hidden="true">
        <span className="wb-rooms-skeleton__search" />
        <span className="wb-rooms-skeleton__filter" />
      </div>
      <div className="wb-rooms-skeleton__grid" aria-hidden="true">
        {Array.from({ length: 6 }, (_, index) => (
          <div className="wb-rooms-skeleton__card" key={index}>
            <span className="wb-rooms-skeleton__line wb-rooms-skeleton__line--title" />
            <span className="wb-rooms-skeleton__line wb-rooms-skeleton__line--meta" />
            <span className="wb-rooms-skeleton__line wb-rooms-skeleton__line--body" />
            <span className="wb-rooms-skeleton__line wb-rooms-skeleton__line--foot" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function HomePage() {
  useDocumentTitle("房间 · Parlor");
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const user = useAuthStore((state) => state.user);

  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<RoomFilter>("all");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");
  const [onboardingDismissed, setOnboardingDismissed] = useState(isOnboardingDismissed);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const openCreateRoom = useWorkspaceUiStore((state) => state.openCreateRoom);
  const [attentionDecisionStates, setAttentionDecisionStates] = useState<ReadonlyMap<string, AttentionDecisionState>>(() => new Map());
  const [attentionSnoozes, setAttentionSnoozes] = useState<AttentionSnoozeMap>(readStoredAttentionSnoozes);
  const [highlightedAttentionId, setHighlightedAttentionId] = useState<string | null>(null);
  const [highlightedRoomId, setHighlightedRoomId] = useState<string | null>(null);
  const [snoozeUndo, setSnoozeUndo] = useState<SnoozeUndoState | null>(null);
  const attentionDecisionTimers = useRef(new Map<string, number>());
  const snoozeUndoTimerRef = useRef<number | null>(null);
  const undoStackRef = useRef<UndoableTriageAction[]>([]);
  const roomCardShellRefs = useRef(new Map<string, HTMLDivElement>());

  useEffect(() => {
    if (searchParams.get("create") === "1") {
      openCreateRoom();
      const next = new URLSearchParams(searchParams);
      next.delete("create");
      setSearchParams(next, { replace: true });
    }
  }, [searchParams, setSearchParams, openCreateRoom]);

  const homeSummaryQuery = useQuery({
    queryKey: ["home-summary"],
    queryFn: getHomeSummary,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const homeSummary = homeSummaryQuery.data;
  const workspaceAttention = useWorkspaceAttention();
  const useLegacyHome = homeSummary === null;

  const legacyRoomsQuery = useQuery({
    queryKey: ["rooms"],
    queryFn: fetchRooms,
    enabled: useLegacyHome,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  });
  const legacyWorkStateSummaryQuery = useQuery({
    queryKey: seatWorkStateSummaryKey,
    queryFn: fetchSeatWorkStateSummary,
    enabled: useLegacyHome,
    staleTime: 10_000,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });

  const rooms: Room[] = useMemo(() => {
    if (homeSummary) return roomsFromHomeSummary(homeSummary);
    return legacyRoomsQuery.data ?? [];
  }, [homeSummary, legacyRoomsQuery.data]);
  const roomsLoading = homeSummaryQuery.isLoading || (useLegacyHome && legacyRoomsQuery.isLoading);
  const roomsError = homeSummaryQuery.isError || (useLegacyHome && legacyRoomsQuery.isError);

  function refetchHome() {
    if (useLegacyHome) {
      void legacyRoomsQuery.refetch();
    } else {
      void homeSummaryQuery.refetch();
    }
  }

  const ownedRooms = useMemo(
    () => rooms.filter((r) => Boolean(user?.id && r.created_by === user.id)),
    [rooms, user?.id],
  );

  // §8.4: 看板每 30 秒轮询待审批申请，页面隐藏时暂停；与 AppShell 共享 queryKey 自动去重
  const pendingQueries = useQueries({
    queries: ownedRooms.map((room) => ({
      queryKey: [...redemptionsKey(room.id), "pending"],
      queryFn: () => listRoomRedemptions(room.id, "pending"),
      enabled: useLegacyHome,
      staleTime: 30_000,
      refetchInterval: 30_000,
      refetchIntervalInBackground: false,
      retry: false,
    })),
  });

  // §11 R4: 席位与安全元数据活动流 30s staleTime，不拉取加密聊天正文（S1）
  const seatQueries = useQueries({
    queries: rooms.map((room) => ({
      queryKey: ["rooms", room.id, "seats"],
      queryFn: () => listRoomSeats(room.id),
      enabled: useLegacyHome,
      staleTime: 30_000,
      refetchInterval: 30_000,
      refetchIntervalInBackground: false,
      retry: false,
    })),
  });

  const activityQueries = useQueries({
    queries: rooms.map((room) => ({
      queryKey: ["rooms", room.id, "activity-summary"],
      queryFn: () => fetchHubActivity(room.id, { limit: 5 }),
      enabled: useLegacyHome,
      staleTime: 30_000,
      refetchInterval: 30_000,
      refetchIntervalInBackground: false,
      retry: false,
    })),
  });

  const legacyPermissionQueries = useQueries({
    queries: rooms.map((room) => ({
      queryKey: ["rooms", room.id, "permissions"],
      queryFn: () => apiJson<RoomPermissionsResponse>(`/api/v1/rooms/${encodeURIComponent(room.id)}/permissions`),
      enabled: useLegacyHome,
      staleTime: 30_000,
      refetchIntervalInBackground: false,
      retry: false,
    })),
  });

  const pendingByRoom = useMemo(() => {
    const map = new Map<string, PendingRequest[]>();
    ownedRooms.forEach((room, idx) => {
      if (homeSummary) {
        map.set(room.id, pendingRequestsFromHome(
          homeSummary.room_summaries[room.id]?.pending_redemptions ?? [],
        ));
      } else {
        const rows = pendingQueries[idx]?.data ?? [];
        map.set(
          room.id,
          pendingRequestsFrom(rows, (token) => cloudInviteName(token)).map(withRealApplicantName),
        );
      }
    });
    return map;
  }, [ownedRooms, pendingQueries, homeSummary]);

  const legacyAttentionItems: AttentionItemVm[] = useMemo(() => {
    const list: AttentionItemVm[] = [];
    for (const room of ownedRooms) {
      const reqs = pendingByRoom.get(room.id) ?? [];
      for (const req of reqs) {
        list.push(approvalAttentionItem({
          redemption: req,
          roomId: room.id,
          roomName: room.name,
          applicantName: req.displayName,
        }));
      }
    }
    return list;
  }, [ownedRooms, pendingByRoom]);

  const attentionItems = homeSummary ? workspaceAttention.items : legacyAttentionItems;
  const attentionTriage = useMemo(
    () => splitAttentionItems(attentionItems, attentionSnoozes, Date.now()),
    [attentionItems, attentionSnoozes],
  );
  const activeAttentionItems = attentionTriage.activeItems;
  const snoozedAttentionItems = attentionTriage.snoozedItems;

  function removeUndoAction(type: UndoableTriageAction["type"], itemId: string) {
    undoStackRef.current = undoStackRef.current.filter(
      (action) => action.type !== type || action.itemId !== itemId,
    );
  }

  function pushUndoAction(type: UndoableTriageAction["type"], itemId: string) {
    removeUndoAction(type, itemId);
    undoStackRef.current.push({ type, itemId });
  }

  function setDecisionState(itemId: string, state: AttentionDecisionState | null) {
    setAttentionDecisionStates((current) => {
      const next = new Map(current);
      if (state) next.set(itemId, state);
      else next.delete(itemId);
      return next;
    });
  }

  function clearDecisionTimer(itemId: string) {
    const timer = attentionDecisionTimers.current.get(itemId);
    if (timer !== undefined) window.clearTimeout(timer);
    attentionDecisionTimers.current.delete(itemId);
  }

  function cancelPendingDecision(itemId: string): boolean {
    if (attentionDecisionStates.get(itemId)?.status !== "waiting") return false;
    clearDecisionTimer(itemId);
    setDecisionState(itemId, null);
    removeUndoAction("decision", itemId);
    return true;
  }

  function clearSnoozeUndo() {
    if (snoozeUndoTimerRef.current !== null) {
      window.clearTimeout(snoozeUndoTimerRef.current);
      snoozeUndoTimerRef.current = null;
    }
    setSnoozeUndo(null);
  }

  function showSnoozeUndo(itemId: string) {
    if (snoozeUndoTimerRef.current !== null) window.clearTimeout(snoozeUndoTimerRef.current);
    setSnoozeUndo({ itemId });
    snoozeUndoTimerRef.current = window.setTimeout(() => {
      snoozeUndoTimerRef.current = null;
      setSnoozeUndo(null);
    }, ATTENTION_DECISION_UNDO_MS);
  }

  function restoreSnoozedItem(itemId: string): boolean {
    if (!attentionSnoozes[itemId]) return false;
    setAttentionSnoozes((current) => {
      if (!current[itemId]) return current;
      const next = { ...current };
      delete next[itemId];
      return next;
    });
    removeUndoAction("snooze", itemId);
    if (snoozeUndo?.itemId === itemId) clearSnoozeUndo();
    return true;
  }

  function restoreAllSnoozedItems() {
    if (snoozedAttentionItems.length === 0) return;
    setAttentionSnoozes({});
    undoStackRef.current = undoStackRef.current.filter((action) => action.type !== "snooze");
    clearSnoozeUndo();
  }

  function undoLatestTriageAction(): boolean {
    while (undoStackRef.current.length > 0) {
      const action = undoStackRef.current[undoStackRef.current.length - 1];
      if (action.type === "decision" && cancelPendingDecision(action.itemId)) return true;
      if (action.type === "snooze" && restoreSnoozedItem(action.itemId)) return true;
      undoStackRef.current.pop();
    }
    return false;
  }

  async function submitAttentionDecision(item: ApprovalAttentionItem, decision: AttentionDecision) {
    attentionDecisionTimers.current.delete(item.id);
    removeUndoAction("decision", item.id);
    setDecisionState(item.id, { status: "submitting", decision });
    await queryClient.cancelQueries({ queryKey: HOME_SUMMARY_QUERY_KEY });
    const previousSummary = queryClient.getQueryData<HomeSummaryResponse | null>(HOME_SUMMARY_QUERY_KEY);
    const redemptionSnapshot = previousSummary?.room_summaries[item.roomId]?.pending_redemptions.find(
      (redemption) => redemption.id === item.redemptionId,
    );
    if (previousSummary) {
      queryClient.setQueryData(
        HOME_SUMMARY_QUERY_KEY,
        removeApprovalFromHomeSummary(previousSummary, item.roomId, item.redemptionId),
      );
    }

    try {
      if (decision === "approve") await approveRedemption(item.roomId, item.redemptionId);
      else await denyRedemption(item.roomId, item.redemptionId);
    } catch (error) {
      if (redemptionSnapshot) {
        queryClient.setQueryData<HomeSummaryResponse | null>(
          HOME_SUMMARY_QUERY_KEY,
          (current) => current ? restoreApprovalToHomeSummary(current, item.roomId, redemptionSnapshot) : current,
        );
      } else if (previousSummary !== undefined) {
        queryClient.setQueryData(HOME_SUMMARY_QUERY_KEY, previousSummary);
      }
      setDecisionState(item.id, {
        status: "failed",
        decision,
        message: decisionErrorMessage(error, decision),
      });
      void queryClient.invalidateQueries({ queryKey: HOME_SUMMARY_QUERY_KEY });
      return;
    }

    setDecisionState(item.id, null);
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: redemptionsKey(item.roomId) }),
      queryClient.invalidateQueries({ queryKey: roomSeatsKey(item.roomId) }),
      queryClient.invalidateQueries({ queryKey: roomPermissionsKey(item.roomId) }),
    ]);
    try {
      await queryClient.refetchQueries({ queryKey: HOME_SUMMARY_QUERY_KEY, type: "active" });
    } catch {
      void queryClient.invalidateQueries({ queryKey: HOME_SUMMARY_QUERY_KEY });
    }
  }

  function queueAttentionDecision(item: ApprovalAttentionItem, decision: AttentionDecision) {
    if (attentionDecisionStates.get(item.id)?.status === "submitting") return;
    clearDecisionTimer(item.id);
    const timer = window.setTimeout(() => {
      void submitAttentionDecision(item, decision);
    }, ATTENTION_DECISION_UNDO_MS);
    attentionDecisionTimers.current.set(item.id, timer);
    setAttentionDecisionStates((current) => {
      const next = new Map(current);
      next.delete(item.id);
      next.set(item.id, { status: "waiting", decision });
      return next;
    });
    pushUndoAction("decision", item.id);
  }

  function snoozeAttentionItem(item: AttentionItemVm) {
    const record = createAttentionSnooze(item, Date.now());
    if (!record) return;
    setAttentionSnoozes((current) => ({ ...current, [item.id]: record }));
    pushUndoAction("snooze", item.id);
    showSnoozeUndo(item.id);
  }

  useEffect(() => {
    try {
      window.sessionStorage.setItem(ATTENTION_SNOOZE_STORAGE_KEY, serializeAttentionSnoozeRecords(attentionSnoozes));
    } catch {
    }
  }, [attentionSnoozes]);

  useEffect(() => {
    const nextRestoreAt = Math.min(...Object.values(attentionSnoozes).map((record) => record.restoreAtMs));
    if (!Number.isFinite(nextRestoreAt)) return;
    const timer = window.setTimeout(() => {
      setAttentionSnoozes((current) => pruneAttentionSnoozes(current, Date.now()));
    }, Math.max(0, nextRestoreAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [attentionSnoozes]);

  useEffect(() => {
    setHighlightedAttentionId((current) => (
      current && activeAttentionItems.some((item) => item.id === current)
        ? current
        : activeAttentionItems[0]?.id ?? null
    ));
  }, [activeAttentionItems]);


  useEffect(() => () => {
    for (const timer of attentionDecisionTimers.current.values()) window.clearTimeout(timer);
    attentionDecisionTimers.current.clear();
    if (snoozeUndoTimerRef.current !== null) window.clearTimeout(snoozeUndoTimerRef.current);
  }, []);

  const latestWaitingDecision = useMemo(() => {
    let latest: { itemId: string; decision: AttentionDecision } | null = null;
    for (const [itemId, state] of attentionDecisionStates) {
      if (state.status === "waiting") latest = { itemId, decision: state.decision };
    }
    return latest;
  }, [attentionDecisionStates]);
  const attentionUndoLabel = latestWaitingDecision
    ? `已选好「${latestWaitingDecision.decision === "approve" ? "同意" : "拒绝"}」· 5 秒内可撤销`
    : null;

  const roomAttentionById = useMemo(() => {
    const map = new Map<string, HomeRoomStatusVm>();
    for (const room of rooms) {
      const pendingCount = pendingByRoom.get(room.id)?.length ?? 0;
      const existing = workspaceAttention.byRoomId.get(room.id);
      const source = pendingCount > 0 && (!existing || existing.kind === "idle")
        ? { roomId: room.id, kind: "decide" as const, label: "等你拍板" as const, count: pendingCount }
        : existing;
      if (source) map.set(room.id, homeRoomStatusFrom(source));
    }
    return map;
  }, [workspaceAttention, rooms, pendingByRoom]);

  const seatsByRoom = useMemo(() => {
    const map = new Map<string, readonly HubSeatView[] | undefined>();
    rooms.forEach((room, idx) => {
      map.set(
        room.id,
        homeSummary
          ? homeSummary.room_summaries[room.id]?.seats ?? []
          : seatQueries[idx]?.data,
      );
    });
    return map;
  }, [rooms, seatQueries, homeSummary]);

  const activityByRoom = useMemo(() => {
    const map = new Map<string, HubActivityFeed | null | undefined>();
    rooms.forEach((room, idx) => {
      const summary = homeSummary?.room_summaries[room.id]?.activity_summary;
      map.set(
        room.id,
        summary ? activityFeedFromSummary(summary) : activityQueries[idx]?.data,
      );
    });
    return map;
  }, [rooms, activityQueries, homeSummary]);

  const homeWorkStateSummary = useMemo(() => {
    if (homeSummary) return workStateInputFrom(homeSummary.work_state_summary);
    return legacyWorkStateSummaryQuery.data;
  }, [homeSummary, legacyWorkStateSummaryQuery.data]);

  const onboardingProgress: OnboardingProgress = useMemo(() => {
    const hasAgentSeat = rooms.some((room) =>
      (seatsByRoom.get(room.id) ?? []).some((seat) => seat.group_status !== "removed"),
    );
    const hasInvitedMember = homeSummary
      ? rooms.some((room) => {
        const summary = homeSummary.room_summaries[room.id];
        if (!summary) return false;
        if (typeof summary.human_member_count === "number") return summary.human_member_count > 1;
        return summary.role !== "owner";
      })
      : legacyPermissionQueries.some((query) => {
        const humans = (query.data?.members ?? []).filter((member) => member.user_type !== "agent");
        return humans.length > 1;
      });
    const detailLoading = useLegacyHome && (
      seatQueries.some((query) => query.isPending) || legacyPermissionQueries.some((query) => query.isPending)
    );
    return {
      roomCount: rooms.length,
      hasAgentSeat,
      hasInvitedMember,
      isLoading: roomsLoading || detailLoading,
      allComplete: rooms.length > 0 && hasAgentSeat && hasInvitedMember,
      firstRoomId: rooms[0]?.id ?? null,
    };
  }, [rooms, seatsByRoom, homeSummary, legacyPermissionQueries, useLegacyHome, seatQueries, roomsLoading]);

  const pendingApprovalCount = attentionItems.filter((item) => item.kind === "approval").length;

  const homeStatusSummary = useMemo(() => summarizeHomeStatus({
    rooms,
    seatsByRoom,
    activityByRoom,
    pendingApprovals: pendingApprovalCount,
    workStateSummary: homeWorkStateSummary,
  }), [rooms, seatsByRoom, activityByRoom, pendingApprovalCount, homeWorkStateSummary]);

  const filteredRooms = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rooms
      .filter((room) => {
        if (filter === "mine" && room.created_by !== user?.id) return false;
        if (filter === "pending" && (pendingByRoom.get(room.id)?.length ?? 0) === 0) return false;
        if (!q) return true;
        return roomMatchesSearch({
          room,
          seats: seatsByRoom.get(room.id) ?? [],
          attention: roomAttentionById.get(room.id),
          workStates: homeSummary?.room_summaries[room.id]?.workStates ?? [],
          pendingCount: pendingByRoom.get(room.id)?.length ?? 0,
        }, q);
      })
      .sort((a, b) => {
        const rankDiff = homePlainStatusRank(roomAttentionById.get(a.id)?.kind ?? "idle")
          - homePlainStatusRank(roomAttentionById.get(b.id)?.kind ?? "idle");
        if (rankDiff !== 0) return rankDiff;
        const aAt = activityByRoom.get(a.id)?.items?.[0]?.created_at ?? a.created_at;
        const bAt = activityByRoom.get(b.id)?.items?.[0]?.created_at ?? b.created_at;
        const activityDiff = Date.parse(bAt) - Date.parse(aAt);
        return activityDiff || a.id.localeCompare(b.id);
      });
  }, [rooms, filter, search, user?.id, pendingByRoom, activityByRoom, roomAttentionById, seatsByRoom]);

  useEffect(() => {
    function moveAttentionHighlight(delta: 1 | -1) {
      if (activeAttentionItems.length === 0) return;
      const currentIndex = activeAttentionItems.findIndex((item) => item.id === highlightedAttentionId);
      const nextIndex = currentIndex === -1
        ? (delta === 1 ? 0 : activeAttentionItems.length - 1)
        : (currentIndex + delta + activeAttentionItems.length) % activeAttentionItems.length;
      setHighlightedAttentionId(activeAttentionItems[nextIndex].id);
    }

    function moveRoomHighlight(delta: 1 | -1) {
      if (filteredRooms.length === 0) return;
      const currentIndex = filteredRooms.findIndex((room) => room.id === highlightedRoomId);
      const nextIndex = currentIndex === -1
        ? (delta === 1 ? 0 : filteredRooms.length - 1)
        : (currentIndex + delta + filteredRooms.length) % filteredRooms.length;
      setHighlightedRoomId(filteredRooms[nextIndex].id);
    }

    function openRoomFromKeyboard() {
      const room = filteredRooms.find((candidate) => candidate.id === highlightedRoomId) ?? filteredRooms[0];
      if (!room) return false;
      navigate(`/rooms/${encodeURIComponent(room.id)}`);
      return true;
    }

    function markHandled(event: KeyboardEvent) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();
      const searchInput = searchInputRef.current;
      if (key === "escape" && event.target === searchInput) {
        markHandled(event);
        setSearch("");
        searchInput?.blur();
        return;
      }
      if (isEditableShortcutTarget(event.target) || homeDialogIsOpen()) return;
      if (event.key === "/") {
        markHandled(event);
        searchInputRef.current?.focus();
        searchInputRef.current?.select();
        return;
      }
      if (key === "n") {
        markHandled(event);
        openCreateRoom();
        return;
      }
      if (key === "u") {
        if (undoLatestTriageAction()) markHandled(event);
        return;
      }
      if (key === "enter") {
        if (interactiveEnterTarget(event.target)) return;
        if (highlightedRoomId) {
          if (openRoomFromKeyboard()) markHandled(event);
          return;
        }
        if (activeAttentionItems.length > 0) {
          const item = activeAttentionItems.find((candidate) => candidate.id === highlightedAttentionId)
            ?? activeAttentionItems[0];
          markHandled(event);
          navigate(item.href);
          return;
        }
        if (openRoomFromKeyboard()) markHandled(event);
        return;
      }
      if (key === "arrowdown" || key === "arrowup") {
        markHandled(event);
        moveRoomHighlight(key === "arrowdown" ? 1 : -1);
        return;
      }
      if (key === "j" || key === "k") {
        markHandled(event);
        const delta = key === "j" ? 1 : -1;
        if (highlightedRoomId || activeAttentionItems.length === 0) moveRoomHighlight(delta);
        else moveAttentionHighlight(delta);
        return;
      }
      if (highlightedRoomId || activeAttentionItems.length === 0) return;
      const item = activeAttentionItems.find((candidate) => candidate.id === highlightedAttentionId)
        ?? activeAttentionItems[0];
      if (item.kind === "approval" && (key === "a" || key === "r")) {
        markHandled(event);
        queueAttentionDecision(item, key === "a" ? "approve" : "deny");
      } else if (item.kind !== "approval" && key === "s") {
        markHandled(event);
        snoozeAttentionItem(item);
      }
    }

    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  }, [activeAttentionItems, highlightedAttentionId, highlightedRoomId, filteredRooms, attentionDecisionStates, attentionSnoozes, navigate, openCreateRoom]);

  useEffect(() => {
    setHighlightedRoomId((current) => (
      current && filteredRooms.some((room) => room.id === current) ? current : null
    ));
  }, [filteredRooms]);

  useEffect(() => {
    if (!highlightedRoomId) return;
    const shell = roomCardShellRefs.current.get(highlightedRoomId);
    if (shell && typeof shell.scrollIntoView === "function") {
      shell.scrollIntoView({ block: "nearest" });
    }
  }, [highlightedRoomId]);

  async function handleDeleteRoom(room: Room) {
    setActionError("");
    setDeletingId(room.id);
    try {
      const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(room.id)}`, {
        method: "DELETE",
      });
      if (res.status === 403) {
        setActionError("只有房主可以删除房间。");
        return;
      }
      if (!res.ok) {
        setActionError("删除房间失败，请稍后重试。");
        return;
      }
      setConfirmDeleteId(null);
      toast(`已删除「${room.name}」`, "ok");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["home-summary"] }),
        queryClient.invalidateQueries({ queryKey: ["rooms"] }),
      ]);
    } catch {
      setActionError("网络异常，删除房间失败。");
    } finally {
      setDeletingId(null);
    }
  }

  const totalPending = pendingApprovalCount;
  const userName = user?.display_name || user?.username || "我";
  const showOnboarding =
    !roomsLoading && !roomsError && !onboardingDismissed && !onboardingProgress.allComplete;
  const showFirstTimeOnboarding = showOnboarding && rooms.length === 0;
  const needsAssistantStart = showOnboarding && rooms.length > 0 && !onboardingProgress.hasAgentSeat;
  const onboardingDoneCount = onboardingSteps(onboardingProgress).filter((step) => step.done).length;
  const shouldCollapseOnboarding = totalPending > 0 || homeStatusSummary.waitingCount > 0 || onboardingDoneCount >= 2;

  function dismissOnboarding() {
    markOnboardingDismissed();
    setOnboardingDismissed(true);
  }

  return (
    <AppShell>
      <div className="wb-rooms-page">
        <header className="wb-rooms-head">
          <div className="wb-rooms-head__copy">
            <h1>房间</h1>
            <p>
              {rooms.length} 个房间
              {totalPending > 0 ? ` · ${totalPending} 条待审批` : ""}
            </p>
          </div>
          {!showFirstTimeOnboarding && (
            <div className="wb-rooms-head__actions">
              <Link to="/agents" className="ui-button ui-button--secondary ui-button--md">
                <Bot size={16} strokeWidth={1.8} />
                <span>接入助手</span>
              </Link>
              <Button variant="primary" size="md" onClick={openCreateRoom}>
                <Plus size={16} strokeWidth={2} />
                <span>新建房间</span>
              </Button>
            </div>
          )}
        </header>

        <HomeAttention
          items={activeAttentionItems}
          snoozedItems={snoozedAttentionItems}
          highlightedItemId={highlightedAttentionId}
          decisionStates={attentionDecisionStates}
          undoLabel={attentionUndoLabel}
          onHighlight={(itemId) => {
            setHighlightedRoomId(null);
            setHighlightedAttentionId(itemId);
          }}
          onDecide={queueAttentionDecision}
          onSnooze={snoozeAttentionItem}
          onRestoreSnoozed={(item) => restoreSnoozedItem(item.id)}
          onRestoreAllSnoozed={restoreAllSnoozedItems}
          onUndo={undoLatestTriageAction}
        />
        {!roomsLoading && !roomsError && <HomeStatusStrip summary={homeStatusSummary} />}

        {actionError && (
          <div className="wb-rooms-alert" role="alert">
            {actionError}
          </div>
        )}

        {roomsLoading && <RoomsLoadingSkeleton />}

        {roomsError && (
          <div className="wb-rooms-state" role="alert">
            <p>加载房间列表失败，请重试。</p>
            <Button variant="secondary" size="sm" onClick={() => void refetchHome()}>
              重试
            </Button>
          </div>
        )}

        {!roomsLoading && !roomsError && rooms.length === 0 && (
          <HomeStartCard roomStepDone={false} onCreateRoom={openCreateRoom} onDismiss={showFirstTimeOnboarding ? dismissOnboarding : undefined} />
        )}

        {!roomsLoading && !roomsError && rooms.length > 0 && (
          <>
            {showOnboarding && (shouldCollapseOnboarding ? (
              <details className="wb-onb-collapsible">
                <summary>
                  <span className="wb-onb-collapsible__title">继续完成新手设置</span>
                  <span className="wb-onb-collapsible__meta">{onboardingDoneCount}/3 已完成</span>
                  <ChevronDown size={15} strokeWidth={2} aria-hidden="true" />
                </summary>
                {needsAssistantStart ? (
                  <HomeStartCard compact roomStepDone eyebrow="继续完成新手设置 · 两步开始" onCreateRoom={openCreateRoom} onDismiss={dismissOnboarding} />
                ) : (
                  <OnboardingView
                    embedded
                    progress={onboardingProgress}
                    onStartTemplate={openCreateRoom}
                    onDismiss={dismissOnboarding}
                  />
                )}
              </details>
            ) : needsAssistantStart ? (
              <HomeStartCard compact roomStepDone eyebrow="继续完成新手设置 · 两步开始" onCreateRoom={openCreateRoom} onDismiss={dismissOnboarding} />
            ) : (
              <OnboardingView
                embedded
                progress={onboardingProgress}
                onStartTemplate={openCreateRoom}
                onDismiss={dismissOnboarding}
              />
            ))}
            <div className="wb-rooms-toolbar">
              <label className="wb-rooms-search">
                <Search size={15} strokeWidth={1.9} className="wb-rooms-search__icon" aria-hidden="true" />
                <input
                  ref={searchInputRef}
                  className="wb-rooms-search__input"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="搜索房间"
                  aria-label="搜索房间"
                  data-shortcut-room-search
                  aria-keyshortcuts="/"
                />
                {search && (
                  <button
                    type="button"
                    className="wb-rooms-search__clear"
                    aria-label="清空搜索"
                    onClick={() => {
                      setSearch("");
                      searchInputRef.current?.focus();
                    }}
                  >
                    <span aria-hidden="true">×</span>
                  </button>
                )}
              </label>
              <Segmented<RoomFilter>
                label="筛选房间"
                value={filter}
                onChange={setFilter}
                options={[
                  { value: "all", label: "全部" },
                  { value: "mine", label: "我创建的" },
                  { value: "pending", label: totalPending > 0 ? `待审批 (${totalPending})` : "待审批" },
                ]}
              />
              <span className="wb-rooms-toolbar__sort">
                <span>先看要你处理的事</span>
                <span className="wb-rooms-toolbar__keys" aria-label="键盘操作提示">
                  <kbd>/</kbd> 搜索 · <kbd>N</kbd> 新建 · <kbd>J</kbd>/<kbd>K</kbd> 选房 · <kbd>Enter</kbd> 进房
                </span>
              </span>
            </div>

            {filteredRooms.length === 0 ? (
              <div className="wb-rooms-state wb-rooms-state--empty">
                <p>没有找到匹配的房间</p>
                <span>换个关键词，或清空筛选查看全部房间。</span>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setSearch("");
                    setFilter("all");
                  }}
                >
                  清空筛选
                </Button>
              </div>
            ) : (
              <div className="wb-rooms-grid">
                {filteredRooms.map((room) => {
                  const keyboardActive = room.id === highlightedRoomId;
                  return (
                    <div
                      key={room.id}
                      ref={(node) => {
                        if (node) roomCardShellRefs.current.set(room.id, node);
                        else roomCardShellRefs.current.delete(room.id);
                      }}
                      className={`wb-room-card-shell${keyboardActive ? " wb-room-card-shell--keyboard-active" : ""}`}
                      data-room-card-shell={room.id}
                      data-keyboard-active={keyboardActive ? "true" : undefined}
                    >
                      <RoomCard
                        room={room}
                        currentUserId={user?.id}
                        currentUserName={userName}
                        pendingCount={pendingByRoom.get(room.id)?.length ?? 0}
                        attention={roomAttentionById.get(room.id)}
                        seats={seatsByRoom.get(room.id) ?? []}
                        activity={activityByRoom.get(room.id) ?? null}
                        confirmingDelete={confirmDeleteId === room.id}
                        deleting={deletingId === room.id}
                        onEnter={() => navigate(`/rooms/${encodeURIComponent(room.id)}`)}
                        onRequestDelete={() => setConfirmDeleteId(room.id)}
                        onCancelDelete={() => setConfirmDeleteId(null)}
                        onConfirmDelete={() => void handleDeleteRoom(room)}
                      />
                    </div>
                  );
                })}
                <button
                  type="button"
                  className="wb-room-card wb-room-card--new"
                  onClick={openCreateRoom}
                >
                  <span className="wb-room-card__plus" aria-hidden="true">
                    <Plus size={18} strokeWidth={2} />
                  </span>
                  <strong>新建房间</strong>
                  <span>选个模板，或建空白房间</span>
                </button>
              </div>
            )}
          </>
        )}

      </div>
      <HomeSnoozeUndoBar undo={snoozeUndo} onUndo={undoLatestTriageAction} />
    </AppShell>
  );
}
