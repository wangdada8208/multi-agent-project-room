import { AppQueryProvider } from "../lib/appQueryClient";
import "../components/ui/glisseCompat";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { PaperIcon } from "../components/ui/PaperIcon";
import { AppShell } from "../components/layout/AppShell";
import { HomeAttention, HomeTriagePulse } from "../components/home/HomeAttention";
import { HomeRoomCard } from "../components/home/HomeRoomCard";
import { KeyboardHintBar } from "../components/layout/ShellSidebar";
import { buildEncryptionReassurance } from "../lib/domain/agentSteeringAutonomyTrust";
import { partitionRoomsByDone, withRoomDone } from "../lib/domain/homeArchive";
import { readDoneRoomIds, writeRoomDone } from "../lib/roomArchivePrefs";
import { HomeStartCard } from "../components/home/HomeStartCard";
import { HomeSnoozeUndoBar, type HomeTriageSelectionState, type SnoozeUndoState } from "../components/home/HomeSnoozeUndoBar";
import { roomMatchesSearch } from "../components/home/roomSearch";
import { EmptyState } from "../components/ui/EmptyState";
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
import {
  planTriageBatch,
  pruneTriageSelection,
  summarizeTriageSelection,
  toggleTriageSelection,
  triageSelectionBreakdown,
  triageSelectionConsequence,
  TRIAGE_UNDO_WINDOW_MS,
  type TriageBatchAction,
} from "../lib/domain/triageActions";
import { summarizeHomeStatus, type HomeWorkStateSummaryInput } from "../lib/domain/homeStatus";
import { buildHomeRoomPulseItems, buildWorkingAssistantItems } from "../lib/domain/homeTriage";
import {
  dedupeAttentionItems,
  deriveHomeWorkspaceView,
  homeBucketMeta,
  matchesHomeFilter,
  sortHomeRooms,
  type HomePrimaryFilter,
  type HomeRoomBucket,
  type HomeWorkspaceFilter,
} from "../lib/domain/homeWorkspace";
import { homeRoomStatusFrom, type HomeRoomStatusVm } from "../components/home/plainStatus";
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


type RoomFilter = HomeWorkspaceFilter;

type RoomPermissionsResponse = {
  members?: Array<Pick<RoomPermissionMember, "user_id" | "user_type">>;
};

type ApprovalAttentionItem = Extract<AttentionItemVm, { kind: "approval" }>;

type UndoableTriageAction = {
  type: "decision" | "snooze";
  batchId: string;
  action: TriageBatchAction;
  itemIds: readonly string[];
  undoableUntilMs: number;
};

type AttentionDecisionBatch = {
  id: string;
  decision: AttentionDecision;
  items: ApprovalAttentionItem[];
  timer: number | null;
  status: "waiting" | "submitting";
};

const ATTENTION_SNOOZE_STORAGE_KEY = "mapr-home-attention-snoozes-v1";
const LEGACY_DETAIL_ROOM_BUDGET = 8;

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

const UNREAD_LOCAL_RULE = "标为未读只影响这台设备";

function HomePageContent() {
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
  const [triageUndo, setTriageUndo] = useState<SnoozeUndoState | null>(null);
  const [attentionSelectionMode, setAttentionSelectionMode] = useState(false);
  const [selectedAttentionIds, setSelectedAttentionIds] = useState<readonly string[]>([]);
  const [unreadRoomIds, setUnreadRoomIds] = useState<ReadonlySet<string>>(() => new Set());
  const [mentionRoomIds, setMentionRoomIds] = useState<ReadonlySet<string>>(() => new Set());
  const [doneRoomIds, setDoneRoomIds] = useState<ReadonlySet<string>>(() => new Set());
  const [laterEntries, setLaterEntries] = useState<readonly { roomId: string; roomName: string; messageId: string }[]>([]);
  const attentionDecisionBatchesRef = useRef(new Map<string, AttentionDecisionBatch>());
  const decisionBatchIdByItemRef = useRef(new Map<string, string>());
  const triageBatchCounterRef = useRef(0);
  const triageUndoTimerRef = useRef<number | null>(null);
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
    staleTime: 30_000,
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

  // 已完成归档只读本机加密偏好（done 记录），不发任何请求；偏好变化事件触发重读。
  useEffect(() => {
    if (!user?.id || rooms.length === 0) {
      setDoneRoomIds(new Set());
      return undefined;
    }
    let alive = true;
    const loadDone = () => {
      void readDoneRoomIds(rooms, user.id).then((ids) => {
        if (alive) setDoneRoomIds(ids);
      }).catch(() => {});
    };
    loadDone();
    window.addEventListener("parlor:local-prefs-changed", loadDone);
    return () => {
      alive = false;
      window.removeEventListener("parlor:local-prefs-changed", loadDone);
    };
  }, [rooms, user?.id]);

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
  const legacyDetailRooms = useMemo(
    () => rooms.slice(0, LEGACY_DETAIL_ROOM_BUDGET),
    [rooms],
  );
  const legacyDetailOwnedRooms = useMemo(() => {
    const detailIds = new Set(legacyDetailRooms.map((room) => room.id));
    return ownedRooms.filter((room) => detailIds.has(room.id));
  }, [legacyDetailRooms, ownedRooms]);
  const legacyDetailIndexByRoomId = useMemo(
    () => new Map(legacyDetailRooms.map((room, index) => [room.id, index])),
    [legacyDetailRooms],
  );
  const legacyOwnedIndexByRoomId = useMemo(
    () => new Map(legacyDetailOwnedRooms.map((room, index) => [room.id, index])),
    [legacyDetailOwnedRooms],
  );

  // §8.4: 看板每 30 秒轮询待审批申请，页面隐藏时暂停；与 AppShell 共享 queryKey 自动去重
  const pendingQueries = useQueries({
    queries: legacyDetailOwnedRooms.map((room) => ({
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
    queries: legacyDetailRooms.map((room) => ({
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
    queries: legacyDetailRooms.map((room) => ({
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
    queries: legacyDetailRooms.map((room) => ({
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
    ownedRooms.forEach((room) => {
      if (homeSummary) {
        map.set(room.id, pendingRequestsFromHome(
          homeSummary.room_summaries[room.id]?.pending_redemptions ?? [],
        ));
      } else {
        const queryIndex = legacyOwnedIndexByRoomId.get(room.id);
        const rows = queryIndex === undefined ? [] : pendingQueries[queryIndex]?.data ?? [];
        map.set(
          room.id,
          pendingRequestsFrom(rows, (token) => cloudInviteName(token)).map(withRealApplicantName),
        );
      }
    });
    return map;
  }, [ownedRooms, pendingQueries, homeSummary, legacyOwnedIndexByRoomId]);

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

  const attentionItems = useMemo(
    () => dedupeAttentionItems(homeSummary ? workspaceAttention.items : legacyAttentionItems),
    [homeSummary, workspaceAttention.items, legacyAttentionItems],
  );
  const attentionTriage = useMemo(
    () => splitAttentionItems(attentionItems, attentionSnoozes, Date.now()),
    [attentionItems, attentionSnoozes],
  );
  const activeAttentionItems = attentionTriage.activeItems;
  const waitingAttentionItems = activeAttentionItems.filter((item) => item.kind !== "needsReview");
  const snoozedAttentionItems = attentionTriage.snoozedItems;
  const workingAssistantItems = useMemo(() => buildWorkingAssistantItems(homeSummary), [homeSummary]);
  const recentRoomActivityItems = useMemo(() => buildHomeRoomPulseItems(homeSummary), [homeSummary]);
  const attentionSelectableItems = useMemo(() => activeAttentionItems.filter((item) => {
    if (item.kind !== "approval") return true;
    const state = attentionDecisionStates.get(item.id);
    return state?.status !== "waiting" && state?.status !== "submitting";
  }), [activeAttentionItems, attentionDecisionStates]);
  const selectableAttentionIds = useMemo(
    () => new Set(attentionSelectableItems.map((item) => item.id)),
    [attentionSelectableItems],
  );
  const selectedAttentionIdSet = useMemo(() => new Set(selectedAttentionIds), [selectedAttentionIds]);
  const attentionSelectionSummary = useMemo(
    () => summarizeTriageSelection(activeAttentionItems, selectedAttentionIds),
    [activeAttentionItems, selectedAttentionIds],
  );
  const attentionDecisionBatchSizes = useMemo(() => {
    const sizes = new Map<string, number>();
    for (const batch of attentionDecisionBatchesRef.current.values()) {
      for (const item of batch.items) sizes.set(item.id, batch.items.length);
    }
    return sizes;
  }, [attentionDecisionStates]);
  const attentionSelectionDock: HomeTriageSelectionState | null = attentionSelectionMode
    ? {
      ...attentionSelectionSummary,
      breakdown: triageSelectionBreakdown(attentionSelectionSummary),
      consequence: triageSelectionConsequence(attentionSelectionSummary),
    }
    : null;

  function removeUndoAction(batchId: string) {
    undoStackRef.current = undoStackRef.current.filter((action) => action.batchId !== batchId);
  }

  function clearTriageUndo(batchId?: string) {
    if (batchId && triageUndo?.batchId !== batchId) return;
    if (triageUndoTimerRef.current !== null) {
      window.clearTimeout(triageUndoTimerRef.current);
      triageUndoTimerRef.current = null;
    }
    setTriageUndo(null);
  }

  function showTriageUndo(batchId: string, action: TriageBatchAction, count: number) {
    if (triageUndoTimerRef.current !== null) window.clearTimeout(triageUndoTimerRef.current);
    setTriageUndo({ batchId, action, count });
    triageUndoTimerRef.current = window.setTimeout(() => {
      triageUndoTimerRef.current = null;
      setTriageUndo((current) => current?.batchId === batchId ? null : current);
    }, TRIAGE_UNDO_WINDOW_MS);
  }

  function pushUndoAction(type: UndoableTriageAction["type"], batchId: string, action: TriageBatchAction, itemIds: readonly string[]) {
    removeUndoAction(batchId);
    undoStackRef.current.push({
      type,
      batchId,
      action,
      itemIds,
      undoableUntilMs: Date.now() + TRIAGE_UNDO_WINDOW_MS,
    });
    showTriageUndo(batchId, action, itemIds.length);
  }

  function setDecisionState(itemId: string, state: AttentionDecisionState | null) {
    setAttentionDecisionStates((current) => {
      const next = new Map(current);
      if (state) next.set(itemId, state);
      else next.delete(itemId);
      return next;
    });
  }

  function updateDecisionUndoOwnership(batch: AttentionDecisionBatch) {
    const itemIds = batch.items.map((item) => item.id);
    undoStackRef.current = undoStackRef.current.map((action) => (
      action.type === "decision" && action.batchId === batch.id
        ? { ...action, itemIds }
        : action
    ));
    setTriageUndo((current) => (
      current?.batchId === batch.id ? { ...current, count: itemIds.length } : current
    ));
  }

  function detachWaitingDecisionItem(itemId: string) {
    const batchId = decisionBatchIdByItemRef.current.get(itemId);
    if (!batchId) return;
    const batch = attentionDecisionBatchesRef.current.get(batchId);
    decisionBatchIdByItemRef.current.delete(itemId);
    if (!batch || batch.status !== "waiting") return;
    batch.items = batch.items.filter((item) => item.id !== itemId);
    if (batch.items.length === 0) {
      if (batch.timer !== null) window.clearTimeout(batch.timer);
      attentionDecisionBatchesRef.current.delete(batchId);
      removeUndoAction(batchId);
      clearTriageUndo(batchId);
      return;
    }
    updateDecisionUndoOwnership(batch);
  }

  function cancelDecisionBatch(batchId: string): boolean {
    const batch = attentionDecisionBatchesRef.current.get(batchId);
    if (!batch || batch.status !== "waiting") return false;
    if (batch.timer !== null) window.clearTimeout(batch.timer);
    batch.timer = null;
    for (const item of batch.items) {
      decisionBatchIdByItemRef.current.delete(item.id);
      setDecisionState(item.id, null);
    }
    attentionDecisionBatchesRef.current.delete(batchId);
    removeUndoAction(batchId);
    clearTriageUndo(batchId);
    return true;
  }

  function restoreSnoozedItems(itemIds: readonly string[]): boolean {
    const restorable = itemIds.filter((itemId) => Boolean(attentionSnoozes[itemId]));
    if (restorable.length === 0) return false;
    const restorableSet = new Set(restorable);
    setAttentionSnoozes((current) => {
      const next = { ...current };
      for (const itemId of restorableSet) delete next[itemId];
      return next;
    });
    return true;
  }

  function restoreSnoozedItem(itemId: string): boolean {
    const restored = restoreSnoozedItems([itemId]);
    if (restored && triageUndo?.action === "snooze") clearTriageUndo(triageUndo.batchId);
    return restored;
  }

  function restoreAllSnoozedItems() {
    if (snoozedAttentionItems.length === 0) return;
    setAttentionSnoozes({});
    undoStackRef.current = undoStackRef.current.filter((action) => action.type !== "snooze");
    if (triageUndo?.action === "snooze") clearTriageUndo(triageUndo.batchId);
  }

  function undoLatestTriageAction(): boolean {
    while (undoStackRef.current.length > 0) {
      const action = undoStackRef.current[undoStackRef.current.length - 1];
      if (action.undoableUntilMs <= Date.now()) {
        undoStackRef.current.pop();
        continue;
      }
      if (action.type === "decision" && cancelDecisionBatch(action.batchId)) return true;
      if (action.type === "snooze" && restoreSnoozedItems(action.itemIds)) {
        removeUndoAction(action.batchId);
        clearTriageUndo(action.batchId);
        return true;
      }
      undoStackRef.current.pop();
    }
    return false;
  }

  async function submitAttentionDecisionBatch(batchId: string) {
    const batch = attentionDecisionBatchesRef.current.get(batchId);
    if (!batch || batch.status !== "waiting") return;
    if (batch.timer !== null) window.clearTimeout(batch.timer);
    batch.timer = null;
    batch.status = "submitting";
    removeUndoAction(batchId);
    clearTriageUndo(batchId);
    for (const item of batch.items) setDecisionState(item.id, { status: "submitting", decision: batch.decision });

    await queryClient.cancelQueries({ queryKey: HOME_SUMMARY_QUERY_KEY });
    const previousSummary = queryClient.getQueryData<HomeSummaryResponse | null>(HOME_SUMMARY_QUERY_KEY);
    const redemptionSnapshots = new Map<string, HomePendingRedemption>();
    for (const item of batch.items) {
      const snapshot = previousSummary?.room_summaries[item.roomId]?.pending_redemptions.find(
        (redemption) => redemption.id === item.redemptionId,
      );
      if (snapshot) redemptionSnapshots.set(item.id, snapshot);
    }
    if (previousSummary) {
      let optimisticSummary = previousSummary;
      for (const item of batch.items) {
        optimisticSummary = removeApprovalFromHomeSummary(optimisticSummary, item.roomId, item.redemptionId);
      }
      queryClient.setQueryData(HOME_SUMMARY_QUERY_KEY, optimisticSummary);
    }

    const results = await Promise.allSettled(batch.items.map((item) => (
      batch.decision === "approve"
        ? approveRedemption(item.roomId, item.redemptionId)
        : denyRedemption(item.roomId, item.redemptionId)
    )));
    const failures: Array<{ item: ApprovalAttentionItem; error: unknown }> = [];
    results.forEach((result, index) => {
      const item = batch.items[index];
      if (!item) return;
      if (result.status === "fulfilled") setDecisionState(item.id, null);
      else failures.push({ item, error: result.reason });
    });

    if (failures.length > 0) {
      queryClient.setQueryData<HomeSummaryResponse | null>(HOME_SUMMARY_QUERY_KEY, (current) => {
        if (!current) return current;
        let restored = current;
        for (const failure of failures) {
          const snapshot = redemptionSnapshots.get(failure.item.id);
          if (snapshot) {
            restored = restoreApprovalToHomeSummary(restored, failure.item.roomId, snapshot);
          }
        }
        return restored;
      });
      for (const failure of failures) {
        setDecisionState(failure.item.id, {
          status: "failed",
          decision: batch.decision,
          message: decisionErrorMessage(failure.error, batch.decision),
        });
      }
    }

    const roomIds = [...new Set(batch.items.map((item) => item.roomId))];
    await Promise.all(roomIds.flatMap((roomId) => [
      queryClient.invalidateQueries({ queryKey: redemptionsKey(roomId) }),
      queryClient.invalidateQueries({ queryKey: roomSeatsKey(roomId) }),
      queryClient.invalidateQueries({ queryKey: roomPermissionsKey(roomId) }),
    ]));
    try {
      await queryClient.refetchQueries({ queryKey: HOME_SUMMARY_QUERY_KEY, type: "active" });
    } catch {
      void queryClient.invalidateQueries({ queryKey: HOME_SUMMARY_QUERY_KEY });
    }
    for (const item of batch.items) decisionBatchIdByItemRef.current.delete(item.id);
    attentionDecisionBatchesRef.current.delete(batchId);
  }

  function nextTriageBatchId(prefix: string): string {
    triageBatchCounterRef.current += 1;
    return `home-${prefix}-${triageBatchCounterRef.current}`;
  }

  function scheduleAttentionDecisionBatch(items: readonly ApprovalAttentionItem[], decision: AttentionDecision): string | null {
    const candidates: ApprovalAttentionItem[] = [];
    for (const item of items) {
      const state = attentionDecisionStates.get(item.id);
      if (state?.status === "submitting") continue;
      if (state?.status === "waiting") detachWaitingDecisionItem(item.id);
      candidates.push(item);
    }
    if (candidates.length === 0) return null;
    const batchId = nextTriageBatchId(decision);
    const timer = window.setTimeout(() => {
      void submitAttentionDecisionBatch(batchId);
    }, TRIAGE_UNDO_WINDOW_MS);
    const batch: AttentionDecisionBatch = {
      id: batchId,
      decision,
      items: [...candidates],
      timer,
      status: "waiting",
    };
    attentionDecisionBatchesRef.current.set(batchId, batch);
    for (const item of candidates) decisionBatchIdByItemRef.current.set(item.id, batchId);
    setAttentionDecisionStates((current) => {
      const next = new Map(current);
      for (const item of candidates) {
        next.delete(item.id);
        next.set(item.id, { status: "waiting", decision });
      }
      return next;
    });
    pushUndoAction("decision", batchId, decision, candidates.map((item) => item.id));
    return batchId;
  }

  function queueAttentionDecision(item: ApprovalAttentionItem, decision: AttentionDecision) {
    scheduleAttentionDecisionBatch([item], decision);
  }

  function snoozeAttentionItems(items: readonly AttentionItemVm[]): string | null {
    const nowMs = Date.now();
    const rows = items.flatMap((item) => {
      const record = createAttentionSnooze(item, nowMs);
      return record ? [{ item, record }] : [];
    });
    if (rows.length === 0) return null;
    setAttentionSnoozes((current) => {
      const next = { ...current };
      for (const row of rows) next[row.item.id] = row.record;
      return next;
    });
    const batchId = nextTriageBatchId("snooze");
    pushUndoAction("snooze", batchId, "snooze", rows.map((row) => row.item.id));
    return batchId;
  }

  function snoozeAttentionItem(item: AttentionItemVm) {
    snoozeAttentionItems([item]);
  }

  function toggleAttentionSelection(item: AttentionItemVm) {
    if (!selectableAttentionIds.has(item.id)) return;
    setHighlightedRoomId(null);
    setHighlightedAttentionId(item.id);
    setAttentionSelectionMode(true);
    setSelectedAttentionIds((current) => toggleTriageSelection(current, item.id));
  }

  function changeAttentionSelectionMode(enabled: boolean) {
    setAttentionSelectionMode(enabled);
    if (!enabled) setSelectedAttentionIds([]);
  }

  function executeTriageBatchAction(action: TriageBatchAction): boolean {
    const plan = planTriageBatch(activeAttentionItems, selectedAttentionIds, action);
    if (plan.kind !== "ready") return false;
    let batchId: string | null = null;
    if (action === "snooze") {
      batchId = snoozeAttentionItems(plan.items);
    } else {
      const approvalItems = plan.items.filter((item): item is ApprovalAttentionItem => item.kind === "approval");
      if (approvalItems.length !== plan.items.length) return false;
      batchId = scheduleAttentionDecisionBatch(approvalItems, action);
    }
    if (!batchId) return false;
    const actedIds = new Set(plan.items.map((item) => item.id));
    setSelectedAttentionIds((current) => current.filter((itemId) => !actedIds.has(itemId)));
    return true;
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


  useEffect(() => {
    setSelectedAttentionIds((current) => {
      const next = pruneTriageSelection(attentionSelectableItems, current);
      if (next.length === current.length && next.every((itemId, index) => itemId === current[index])) return current;
      return next;
    });
  }, [attentionSelectableItems]);

  useEffect(() => {
    if (attentionSelectionMode && activeAttentionItems.length === 0) changeAttentionSelectionMode(false);
  }, [attentionSelectionMode, activeAttentionItems.length]);

  useEffect(() => () => {
    for (const batch of attentionDecisionBatchesRef.current.values()) {
      if (batch.timer !== null) window.clearTimeout(batch.timer);
    }
    attentionDecisionBatchesRef.current.clear();
    decisionBatchIdByItemRef.current.clear();
    if (triageUndoTimerRef.current !== null) window.clearTimeout(triageUndoTimerRef.current);
  }, []);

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
    rooms.forEach((room) => {
      const queryIndex = legacyDetailIndexByRoomId.get(room.id);
      map.set(
        room.id,
        homeSummary
          ? homeSummary.room_summaries[room.id]?.seats ?? []
          : queryIndex === undefined ? undefined : seatQueries[queryIndex]?.data,
      );
    });
    return map;
  }, [rooms, seatQueries, homeSummary, legacyDetailIndexByRoomId]);

  const activityByRoom = useMemo(() => {
    const map = new Map<string, HubActivityFeed | null | undefined>();
    rooms.forEach((room) => {
      const summary = homeSummary?.room_summaries[room.id]?.activity_summary;
      const queryIndex = legacyDetailIndexByRoomId.get(room.id);
      map.set(
        room.id,
        summary ? activityFeedFromSummary(summary) : queryIndex === undefined ? undefined : activityQueries[queryIndex]?.data,
      );
    });
    return map;
  }, [rooms, activityQueries, homeSummary, legacyDetailIndexByRoomId]);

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

  const activeAttentionRoomIds = useMemo(
    () => new Set(activeAttentionItems.map((item) => item.roomId)),
    [activeAttentionItems],
  );
  const activityAtByRoomId = useMemo(
    () => new Map(rooms.map((room) => [room.id, activityByRoom.get(room.id)?.items?.[0]?.created_at ?? room.created_at])),
    [rooms, activityByRoom],
  );
  const filteredRoomsWithDone = useMemo(() => {
    const q = search.trim().toLowerCase();
    return sortHomeRooms(rooms.filter((room) => (
      matchesHomeFilter(room, { filter, currentUserId: user?.id, status: roomAttentionById.get(room.id), activeAttentionRoomIds, unreadRoomIds, mentionRoomIds })
      && (!q || roomMatchesSearch({
        room,
        seats: seatsByRoom.get(room.id) ?? [],
        attention: roomAttentionById.get(room.id),
        workStates: homeSummary?.room_summaries[room.id]?.workStates ?? [],
        pendingCount: pendingByRoom.get(room.id)?.length ?? 0,
      }, q))
    )), { statusByRoomId: roomAttentionById, activityAtByRoomId });
  }, [rooms, filter, search, user?.id, pendingByRoom, activityAtByRoomId, roomAttentionById, seatsByRoom, homeSummary, activeAttentionRoomIds, unreadRoomIds, mentionRoomIds]);
  const { activeRooms: filteredRooms, archivedRooms } = useMemo(
    () => partitionRoomsByDone(filteredRoomsWithDone, doneRoomIds),
    [filteredRoomsWithDone, doneRoomIds],
  );
  const {
    filterOptions,
    activeFilterValue,
    summary: workspaceSummary,
    populatedBuckets,
    showGroupedRooms,
    emptyStateCopy,
  } = useMemo(() => deriveHomeWorkspaceView({
    allRooms: rooms,
    visibleRooms: filteredRooms,
    filter,
    search,
    statusByRoomId: roomAttentionById,
    activeAttentionItems,
    activeAttentionRoomIds,
    mentionRoomIds,
    archivedCount: archivedRooms.length,
  }), [rooms, filteredRooms, filter, search, roomAttentionById, activeAttentionItems, activeAttentionRoomIds, mentionRoomIds, archivedRooms.length]);

  async function handleToggleRoomDone(room: Room, done: boolean) {
    const previous = doneRoomIds;
    setDoneRoomIds(withRoomDone(previous, room.id, done));
    const saved = await writeRoomDone(room, user?.id, done);
    if (!saved) {
      setDoneRoomIds(previous);
      toast("还没解锁，暂时无法更改已完成状态。", "danger");
      return;
    }
    toast(done ? "已收进已完成，随时可以恢复，不会删除。" : "已恢复到房间列表。", "ok");
  }

  useEffect(() => {
    function moveAttentionHighlight(delta: 1 | -1) {
      if (activeAttentionItems.length === 0) return;
      const currentIndex = activeAttentionItems.findIndex((item) => item.id === highlightedAttentionId);
      const nextIndex = currentIndex === -1
        ? (delta === 1 ? 0 : activeAttentionItems.length - 1)
        : (currentIndex + delta + activeAttentionItems.length) % activeAttentionItems.length;
      setHighlightedAttentionId(activeAttentionItems[nextIndex].id);
    }

    function moveRoomHighlight(delta: 1 | -1, currentRoomId = highlightedRoomId) {
      if (filteredRooms.length === 0) return;
      const currentIndex = filteredRooms.findIndex((room) => room.id === currentRoomId);
      const nextIndex = currentIndex === -1
        ? (delta === 1 ? 0 : filteredRooms.length - 1)
        : (currentIndex + delta + filteredRooms.length) % filteredRooms.length;
      const nextRoomId = filteredRooms[nextIndex].id;
      const shell = roomCardShellRefs.current.get(nextRoomId);
      setHighlightedRoomId(nextRoomId);
      shell?.scrollIntoView?.({ block: "nearest" });
      shell?.querySelector<HTMLAnchorElement>(".wb-room-card__row")?.focus({ preventScroll: true });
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
      const focusedRoomId = event.target instanceof HTMLElement
        ? event.target.closest(".wb-room-card__row")?.closest<HTMLElement>("[data-room-card-shell]")?.dataset.roomCardShell
        : undefined;
      if (key === "escape" && attentionSelectionMode) {
        markHandled(event);
        changeAttentionSelectionMode(false);
        return;
      }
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
        if (mentionRoomIds.size > 0) {
          markHandled(event);
          setFilter((current) => (current === "mentions" ? "all" : "mentions"));
          return;
        }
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
        if (filteredRooms.length === 0) return;
        markHandled(event);
        moveRoomHighlight(key === "arrowdown" ? 1 : -1, focusedRoomId);
        return;
      }
      if (key === "j" || key === "k") {
        markHandled(event);
        const delta = key === "j" ? 1 : -1;
        if (focusedRoomId || highlightedRoomId || activeAttentionItems.length === 0) moveRoomHighlight(delta, focusedRoomId);
        else moveAttentionHighlight(delta);
        return;
      }
      if (highlightedRoomId || activeAttentionItems.length === 0) return;
      const item = activeAttentionItems.find((candidate) => candidate.id === highlightedAttentionId)
        ?? activeAttentionItems[0];
      if (key === "x") {
        markHandled(event);
        toggleAttentionSelection(item);
        return;
      }
      if ((attentionSelectionMode || selectedAttentionIds.length > 0) && (key === "a" || key === "r" || key === "s")) {
        markHandled(event);
        executeTriageBatchAction(key === "a" ? "approve" : key === "r" ? "deny" : "snooze");
        return;
      }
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
  }, [activeAttentionItems, highlightedAttentionId, highlightedRoomId, filteredRooms, attentionDecisionStates, attentionSnoozes, attentionSelectionMode, selectedAttentionIds, navigate, openCreateRoom]);

  useEffect(() => {
    setHighlightedRoomId((current) => (
      current && filteredRooms.some((room) => room.id === current) ? current : null
    ));
  }, [filteredRooms]);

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

  const today = new Date();
  const hour = today.getHours();
  const greeting = hour < 12 ? "上午好" : hour < 18 ? "下午好" : "晚上好";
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
            <time className="wb-rooms-head__date">{new Intl.DateTimeFormat("zh-CN", {
              month: "long", day: "numeric", weekday: "long",
            }).format(today)}</time>
            <h1>{greeting}，{userName}</h1>
            <p>{roomsLoading ? "正在查看房间动态…" : workspaceSummary.headline}</p>
          </div>
          {!showFirstTimeOnboarding && <button type="button" className="wb-home-ask" onClick={() => openCreateRoom()}>
            <PaperIcon name="plus" size={16} />新建房间
          </button>}
        </header>

        <HomeTriagePulse
          waitingCount={waitingAttentionItems.length}
          waitingTitle={waitingAttentionItems[0]?.title ?? null}
          workingItems={workingAssistantItems}
          completedItems={recentRoomActivityItems}
        />
        <HomeAttention
          items={activeAttentionItems}
          snoozedItems={snoozedAttentionItems}
          highlightedItemId={highlightedAttentionId}
          decisionStates={attentionDecisionStates}
          selectionMode={attentionSelectionMode}
          selectedIds={selectedAttentionIdSet}
          selectableIds={selectableAttentionIds}
          decisionBatchSizes={attentionDecisionBatchSizes}
          onHighlight={(itemId) => {
            setHighlightedRoomId(null);
            setHighlightedAttentionId(itemId);
          }}
          onDecide={queueAttentionDecision}
          onSnooze={snoozeAttentionItem}
          onRestoreSnoozed={(item) => restoreSnoozedItem(item.id)}
          onRestoreAllSnoozed={restoreAllSnoozedItems}
          onUndo={undoLatestTriageAction}
          onToggleSelection={toggleAttentionSelection}
          onSelectionModeChange={changeAttentionSelectionMode}
        />
        {useLegacyHome && !roomsLoading && !roomsError && (
          <div className="wb-home-legacy-notice" role="status">
            <span>这里只显示部分房间动态。打开房间即可查看详情。</span>
          </div>
        )}

        {actionError && (
          <div className="wb-rooms-alert" role="alert">
            {actionError}
          </div>
        )}

        <div className="wb-rooms-reveal" data-loading={roomsLoading ? "true" : "false"}>
          {roomsLoading && <RoomsLoadingSkeleton />}

          {roomsError && (
            <div className="wb-rooms-state wb-rooms-reveal__content" role="alert">
              <p>加载房间列表失败，请重试。</p>
              <Button variant="secondary" size="sm" onClick={() => void refetchHome()}>
                重试
              </Button>
            </div>
          )}

          {!roomsLoading && !roomsError && rooms.length === 0 && (
            <div className="wb-rooms-reveal__content">
              <HomeStartCard roomStepDone={false} onCreateRoom={openCreateRoom} onDismiss={showFirstTimeOnboarding ? dismissOnboarding : undefined} />
            </div>
          )}

          {!roomsLoading && !roomsError && rooms.length > 0 && (
            <div className="wb-rooms-reveal__content">
            {showOnboarding && (shouldCollapseOnboarding ? (
              <details className="wb-onb-collapsible">
                <summary>
                  <span className="wb-onb-collapsible__title">继续完成新手设置</span>
                  <span className="wb-onb-collapsible__meta">{onboardingDoneCount}/3 已完成</span>
                  <ChevronDown size={15} strokeWidth={2} aria-hidden="true" />
                </summary>
                {needsAssistantStart ? (
                  <HomeStartCard compact roomStepDone onCreateRoom={openCreateRoom} onDismiss={dismissOnboarding} />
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
              <HomeStartCard compact roomStepDone onCreateRoom={openCreateRoom} onDismiss={dismissOnboarding} />
            ) : (
              <OnboardingView
                embedded
                progress={onboardingProgress}
                onStartTemplate={openCreateRoom}
                onDismiss={dismissOnboarding}
              />
            ))}
            <div className="wb-rooms-toolbar wb-section-head">
              <h2>房间</h2>
              <span className="wb-section-head__count">{filteredRooms.length}</span>
              <label className="wb-rooms-search">
                <PaperIcon name="search" size={15} className="wb-rooms-search__icon" />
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
              <Segmented<HomePrimaryFilter>
                label="筛选房间"
                value={activeFilterValue}
                onChange={setFilter}
                options={filterOptions.map((option) => ({
                  value: option.value,
                  label: option.value !== "all" && option.count > 0
                    ? `${option.label} ${option.count}`
                    : option.label,
                }))}
              />
            </div>

            <p className="wb-home-local-rule">{UNREAD_LOCAL_RULE}，刷新或换设备都不会跟着走。</p>
            <p className="wb-home-trust-note">{buildEncryptionReassurance({ encrypted: true, ready: true }).calmFooter} · 助手干活中途可随时 @ 调整方向</p>
            <KeyboardHintBar roomNavigation />
            {laterEntries.length > 0 && (
              <section className="wb-home-later" aria-label="稍后清单">
                <h3>稍后清单</h3>
                <ul>
                  {laterEntries.map((entry) => (
                    <li key={`${entry.roomId}:${entry.messageId}`}>
                      <button type="button" onClick={() => navigate(`/rooms/${encodeURIComponent(entry.roomId)}?message=${encodeURIComponent(entry.messageId)}`)}>
                        「{entry.roomName}」里稍后再看的那条
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {filteredRooms.length === 0 && archivedRooms.length === 0 ? (
              <EmptyState
                className="wb-rooms-state wb-rooms-state--empty"
                scene="search"
                title={emptyStateCopy.title}
                description={emptyStateCopy.description}
                action={(
                  <>
                    {emptyStateCopy.showClearFilter && (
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
                    )}
                    {emptyStateCopy.showCreateRoom && (
                      <Button
                        variant="primary"
                        size="sm"
                        onClick={() => openCreateRoom()}
                      >
                        新建房间
                      </Button>
                    )}
                  </>
                )}
              />
            ) : (
              <HomeRoomCollection
                rooms={filteredRooms}
                showGrouped={showGroupedRooms}
                buckets={populatedBuckets}
                highlightedRoomId={highlightedRoomId}
                roomCardShellRefs={roomCardShellRefs}
                currentUserId={user?.id}
                currentUserName={userName}
                pendingByRoom={pendingByRoom}
                roomAttentionById={roomAttentionById}
                seatsByRoom={seatsByRoom}
                activityByRoom={activityByRoom}
                confirmDeleteId={confirmDeleteId}
                deletingId={deletingId}
                onRequestDelete={setConfirmDeleteId}
                onCancelDelete={() => setConfirmDeleteId(null)}
                onConfirmDelete={(room) => void handleDeleteRoom(room)}
                onToggleArchived={(room) => void handleToggleRoomDone(room, true)}
              />
            )}
            {archivedRooms.length > 0 && (
              <section className="wb-home-archive" aria-label="已完成的房间">
                <details>
                  <summary className="wb-home-archive__summary">
                    <span className="wb-home-archive__summary-text">已完成（{archivedRooms.length}）· 收进这里不会删除，随时可以恢复</span>
                    <ChevronDown size={15} strokeWidth={2} aria-hidden="true" />
                  </summary>
                  <div className="wb-rooms-grid wb-home-archive__grid">
                    {archivedRooms.map((room) => (
                      <HomeRoomCard
                        key={room.id}
                        room={room}
                        currentUserId={user?.id}
                        currentUserName={userName}
                        pendingCount={pendingByRoom.get(room.id)?.length ?? 0}
                        attention={roomAttentionById.get(room.id)}
                        seats={seatsByRoom.get(room.id) ?? []}
                        activity={activityByRoom.get(room.id) ?? null}
                        confirmingDelete={confirmDeleteId === room.id}
                        deleting={deletingId === room.id}
                        onRequestDelete={() => setConfirmDeleteId(room.id)}
                        onCancelDelete={() => setConfirmDeleteId(null)}
                        onConfirmDelete={() => void handleDeleteRoom(room)}
                        archived
                        onToggleArchived={() => void handleToggleRoomDone(room, false)}
                      />
                    ))}
                  </div>
                </details>
              </section>
            )}
            </div>
          )}
        </div>

      </div>
      <HomeSnoozeUndoBar
        undo={triageUndo}
        selection={attentionSelectionDock}
        onUndo={undoLatestTriageAction}
        onBatchAction={executeTriageBatchAction}
        onExitSelection={() => changeAttentionSelectionMode(false)}
      />
    </AppShell>
  );
}

export function HomePage() {
  return <AppQueryProvider><HomePageContent /></AppQueryProvider>;
}

function HomeRoomCollection({
  rooms,
  showGrouped,
  buckets,
  highlightedRoomId,
  roomCardShellRefs,
  currentUserId,
  currentUserName,
  pendingByRoom,
  roomAttentionById,
  seatsByRoom,
  activityByRoom,
  confirmDeleteId,
  deletingId,
  onRequestDelete,
  onCancelDelete,
  onConfirmDelete,
  onToggleArchived,
}: {
  rooms: readonly Room[];
  showGrouped: boolean;
  buckets: ReadonlyArray<{ bucket: HomeRoomBucket; rooms: Room[] }>;
  highlightedRoomId: string | null;
  roomCardShellRefs: React.MutableRefObject<Map<string, HTMLDivElement>>;
  currentUserId?: string;
  currentUserName: string;
  pendingByRoom: ReadonlyMap<string, PendingRequest[]>;
  roomAttentionById: ReadonlyMap<string, HomeRoomStatusVm>;
  seatsByRoom: ReadonlyMap<string, readonly HubSeatView[] | undefined>;
  activityByRoom: ReadonlyMap<string, HubActivityFeed | null | undefined>;
  confirmDeleteId: string | null;
  deletingId: string | null;
  onRequestDelete: (roomId: string) => void;
  onCancelDelete: () => void;
  onConfirmDelete: (room: Room) => void;
  onToggleArchived: (room: Room) => void;
}) {
  const renderCard = (room: Room) => {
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
        <HomeRoomCard
          room={room}
          currentUserId={currentUserId}
          currentUserName={currentUserName}
          pendingCount={pendingByRoom.get(room.id)?.length ?? 0}
          attention={roomAttentionById.get(room.id)}
          seats={seatsByRoom.get(room.id) ?? []}
          activity={activityByRoom.get(room.id) ?? null}
          confirmingDelete={confirmDeleteId === room.id}
          deleting={deletingId === room.id}
          onRequestDelete={() => onRequestDelete(room.id)}
          onCancelDelete={onCancelDelete}
          onConfirmDelete={() => onConfirmDelete(room)}
          onToggleArchived={() => onToggleArchived(room)}
        />
      </div>
    );
  };

  if (!showGrouped) {
    return <div className="wb-rooms-grid">{rooms.map(renderCard)}</div>;
  }

  return (
    <div className="wb-rooms-groups">
      {buckets.map(({ bucket, rooms: groupRooms }) => {
        const meta = homeBucketMeta(bucket);
        return (
          <section
            key={bucket}
            className={`wb-rooms-group wb-rooms-group--${bucket}`}
            aria-label={meta.title}
          >
            <div className="wb-rooms-group__head">
              <span className={`wb-rooms-group__dot wb-rooms-group__dot--${bucket}`} aria-hidden="true" />
              <h3>{meta.title}</h3>
              <span className="wb-rooms-group__count">{groupRooms.length}</span>
              <span className="wb-rooms-group__hint">{meta.hint}</span>
            </div>
            <div className="wb-rooms-grid">
              {groupRooms.map(renderCard)}
            </div>
          </section>
        );
      })}
    </div>
  );
}

export default HomePage;
