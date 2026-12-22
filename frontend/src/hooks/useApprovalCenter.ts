import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  fetchRooms,
  getGlobalApprovals,
  getHomeSummary,
  roomsFromGlobalApprovals,
  roomsFromHomeSummary,
  type GlobalApprovalRedemption,
  type GlobalApprovalsResponse,
  type HomePendingRedemption,
  type HomeSummaryResponse,
} from "../lib/api";
import { cloudInviteName } from "../lib/domain/cloudInvite";
import { dedupeBatchApprovalItems, isForbiddenObjectKey } from "../lib/domain/approvalsAndWorkspaceHooks";
import {
  APPROVAL_UNDO_WINDOW_MS,
  type ApprovalActorKind,
  type ApprovalDecisionAction,
} from "../lib/domain/pendingRequests";
import {
  approveRedemption,
  denyRedemption,
  listRoomRedemptions,
  type RedemptionView,
} from "../lib/localHelper";
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";
import { redemptionsKey } from "./room/usePendingRequests";
import { roomPermissionsKey, roomSeatsKey } from "./room/useRoomData";
import { scheduleAfterFirstInteraction } from "../lib/deferNonCritical";

export type ApprovalRequestKind = ApprovalActorKind;

export interface ApprovalCenterItem {
  id: string;
  roomId: string;
  kind: ApprovalRequestKind;
  displayName: string;
  username: string | null;
  actionLabel: "想加入房间" | "申请接入助手";
  createdAt: string | null;
  redemption: RedemptionView;
}

export interface RedemptionApplicantFields {
  redeemer_display_name?: string | null;
  redeemer_username?: string | null;
}

export type RedemptionWithApplicantIdentity = RedemptionView & RedemptionApplicantFields;

export interface ApplicantIdentity {
  name: string | null;
  username: string | null;
}

export interface ApprovalCenterGroup {
  room: Room;
  items: ApprovalCenterItem[];
}

export interface ApprovalDecisionInput {
  roomId: string;
  redemptionId: string;
  approved: boolean;
}

export interface ApprovalDecisionEntry {
  item: ApprovalCenterItem;
  action: ApprovalDecisionAction;
  batchId: string;
  status: "undo" | "submitting" | "succeeded";
}

interface ApprovalDecisionPlan {
  item: ApprovalCenterItem;
  action: ApprovalDecisionAction;
}

const APPROVAL_SUCCESS_EXIT_MS = 420;
const APPROVAL_DECISION_FAILURE_COPY = "刚才的处理没有成功，这条申请已放回列表。请检查网络后重试。";

export const GLOBAL_APPROVALS_QUERY_KEY = ["global-approvals"] as const;

export const ApprovalCenterFeedContext = createContext<"legacy" | "global">("legacy");

function isApprovalRequestKind(kind: string): kind is ApprovalRequestKind {
  return kind === "human" || kind === "agent";
}

function cleanIdentityText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const cleaned = value.trim();
  return cleaned || null;
}

function isHomeSummaryResponse(value: unknown): value is HomeSummaryResponse {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as { rooms?: unknown; room_summaries?: unknown };
  return Array.isArray(candidate.rooms)
    && typeof candidate.room_summaries === "object"
    && candidate.room_summaries !== null;
}

function redemptionFromSummary(row: HomePendingRedemption): RedemptionWithApplicantIdentity {
  return {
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
  };
}

export function applicantIdentityFrom(redemption: RedemptionView): ApplicantIdentity {
  const displayName = cleanIdentityText(
    "redeemer_display_name" in redemption ? redemption.redeemer_display_name : null,
  );
  const username = cleanIdentityText(
    "redeemer_username" in redemption ? redemption.redeemer_username : null,
  );
  return { name: displayName ?? username, username };
}

export function approvalCenterItemFrom(
  redemption: RedemptionView,
  roomId: string,
): ApprovalCenterItem | null {
  if (redemption.status !== "pending" || !isApprovalRequestKind(redemption.kind)) return null;
  const rememberedName = redemption.kind === "agent" ? cloudInviteName(redemption.token)?.trim() : "";
  const applicant = redemption.kind === "human" ? applicantIdentityFrom(redemption) : null;
  const displayName = rememberedName || applicant?.name || (redemption.kind === "agent" ? "智能助手" : "协作者");
  return {
    id: redemption.id,
    roomId,
    kind: redemption.kind,
    displayName,
    username: applicant?.username ?? null,
    actionLabel: redemption.kind === "agent" ? "申请接入助手" : "想加入房间",
    createdAt: redemption.created_at,
    redemption,
  };
}

export function homeSummaryWithoutDecisions(
  summary: HomeSummaryResponse,
  decisions: readonly ApprovalDecisionInput[],
): HomeSummaryResponse {
  const idsByRoom = new Map<string, Set<string>>();
  for (const decision of decisions) {
    const ids = idsByRoom.get(decision.roomId) ?? new Set<string>();
    ids.add(decision.redemptionId);
    idsByRoom.set(decision.roomId, ids);
  }

  let changed = false;
  const roomSummaries = { ...summary.room_summaries };
  for (const [roomId, ids] of idsByRoom) {
    if (isForbiddenObjectKey(roomId)) continue;
    if (!Object.prototype.hasOwnProperty.call(roomSummaries, roomId)) continue;
    const roomSummary = roomSummaries[roomId];
    if (!roomSummary) continue;
    const remaining = roomSummary.pending_redemptions.filter((redemption) => !ids.has(redemption.id));
    if (remaining.length === roomSummary.pending_redemptions.length) continue;
    changed = true;
    roomSummaries[roomId] = {
      ...roomSummary,
      pending_redemptions: remaining,
      pending_redemption_count: remaining.length,
    };
  }
  return changed ? { ...summary, room_summaries: roomSummaries } : summary;
}

export function globalApprovalsWithoutDecisions(
  approvals: GlobalApprovalsResponse,
  decisions: readonly ApprovalDecisionInput[],
): GlobalApprovalsResponse {
  const idsByRoom = new Map<string, Set<string>>();
  for (const decision of decisions) {
    const ids = idsByRoom.get(decision.roomId) ?? new Set<string>();
    ids.add(decision.redemptionId);
    idsByRoom.set(decision.roomId, ids);
  }

  const remaining = approvals.redemptions.filter((redemption) => {
    const ids = idsByRoom.get(redemption.room_id);
    return !ids?.has(redemption.id);
  });
  if (remaining.length === approvals.redemptions.length) return approvals;
  return { ...approvals, redemptions: remaining, count: remaining.length };
}

export function useApprovalCenter({ currentRoomId, currentRoomPendingCount, metadataOnly = false, deferHomeSummaryUntilReady = false, homeSummaryReady = false }: {
  currentRoomId?: string;
  currentRoomPendingCount?: number;
  metadataOnly?: boolean;
  /** 房间页：外壳房间列表不是房间首屏必需，延后释放（见下）。其他页面不传，保持立即加载。 */
  deferHomeSummaryUntilReady?: boolean;
  /** 房间真正可用（可发送）后由外壳传入 true，开始「首次操作或兜底超时」计时。 */
  homeSummaryReady?: boolean;
} = {}) {
  const userId = useAuthStore((state) => state.user?.id);
  const feed = useContext(ApprovalCenterFeedContext);
  const useGlobalFeed = !metadataOnly && feed === "global";
  // Wave 141C 入场瘦身：从首页等页面进房间时 home-summary 已在缓存（30s 新鲜），
  // 直接复用不重发；冷进房间时把这次列表请求延后到房间可用后的第一次操作，
  // 兜底由挂载 20 秒定时器释放（防止 WS/解锁迟迟不到场时侧栏一直空着）。
  const deferSummary = metadataOnly && deferHomeSummaryUntilReady;
  const [summaryReleased, setSummaryReleased] = useState(!deferSummary);
  useEffect(() => {
    if (!deferSummary || summaryReleased) return undefined;
    const safety = window.setTimeout(() => setSummaryReleased(true), 20_000);
    if (!homeSummaryReady) {
      return () => window.clearTimeout(safety);
    }
    const handle = scheduleAfterFirstInteraction(() => setSummaryReleased(true), 20_000);
    return () => {
      window.clearTimeout(safety);
      handle.cancel();
    };
  }, [deferSummary, homeSummaryReady, summaryReleased]);
  const homeSummaryQuery = useQuery({
    queryKey: ["home-summary"],
    queryFn: getHomeSummary,
    enabled: metadataOnly && summaryReleased,
    staleTime: 30_000,
    refetchInterval: currentRoomId ? false : 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const globalApprovalsQuery = useQuery({
    queryKey: GLOBAL_APPROVALS_QUERY_KEY,
    queryFn: getGlobalApprovals,
    enabled: useGlobalFeed,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const rawHomeSummary = metadataOnly ? homeSummaryQuery.data : undefined;
  const homeSummary = isHomeSummaryResponse(rawHomeSummary) ? rawHomeSummary : undefined;
  const useSummary = Boolean(homeSummary);
  const globalApprovals = useGlobalFeed ? globalApprovalsQuery.data : undefined;
  const useGlobal = Boolean(globalApprovals);
  const useLegacy = metadataOnly
    ? rawHomeSummary !== undefined && !useSummary
    : !useGlobalFeed || globalApprovals === null;
  const roomsQuery = useQuery({
    queryKey: ["rooms"],
    queryFn: fetchRooms,
    enabled: useLegacy,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const rooms = useSummary && homeSummary
    ? roomsFromHomeSummary(homeSummary)
    : useGlobal && globalApprovals
      ? roomsFromGlobalApprovals(globalApprovals)
      : roomsQuery.data ?? [];
  const ownedRooms = rooms.filter((room) => Boolean(userId && room.created_by === userId));
  const redemptionQueries = useQueries({
    queries: ownedRooms.map((room) => ({
      queryKey: [...redemptionsKey(room.id), "pending"],
      queryFn: () => listRoomRedemptions(room.id, "pending"),
      enabled: useLegacy,
      staleTime: 30_000,
      refetchInterval: 30_000,
      refetchIntervalInBackground: false,
      retry: false,
    })),
  });

  const globalRowsByRoom = new Map<string, GlobalApprovalRedemption[]>();
  if (useGlobal && globalApprovals) {
    for (const redemption of globalApprovals.redemptions) {
      const rows = globalRowsByRoom.get(redemption.room_id) ?? [];
      rows.push(redemption);
      globalRowsByRoom.set(redemption.room_id, rows);
    }
  }

  const rowsByRoom = new Map(ownedRooms.map((room, index) => {
    const rows = useSummary && homeSummary
      ? (homeSummary.room_summaries[room.id]?.pending_redemptions ?? []).map(redemptionFromSummary)
      : useGlobal
        ? globalRowsByRoom.get(room.id) ?? []
        : redemptionQueries[index]?.data ?? [];
    return [room.id, rows] as const;
  }));

  const groups: ApprovalCenterGroup[] = ownedRooms.map((room) => {
    const rows = rowsByRoom.get(room.id) ?? [];
    const items = rows
      .map((row) => approvalCenterItemFrom(row, room.id))
      .filter((item): item is ApprovalCenterItem => item !== null);
    return { room, items };
  }).filter((group) => group.items.length > 0);

  const countByRoom = new Map(ownedRooms.map((room) => [
    room.id,
    (rowsByRoom.get(room.id) ?? []).filter((row) =>
      row.status === "pending" && isApprovalRequestKind(row.kind),
    ).length,
  ]));
  const fetchedCount = [...countByRoom.values()].reduce((total, count) => total + count, 0);
  const totalCount = currentRoomId && currentRoomPendingCount !== undefined
    ? Math.max(0, fetchedCount - (countByRoom.get(currentRoomId) ?? 0) + currentRoomPendingCount)
    : fetchedCount;

  const legacyPending = roomsQuery.isPending || redemptionQueries.some((query) => query.isPending);
  const legacyError = roomsQuery.isError || redemptionQueries.some((query) => query.isError);
  // 列表是否已真正加载完成：home-summary 被延后释放尚未触发、或仍在加载时为 false。
  // 左栏据此 suppress「还没有房间」空状态（房间直达时不得误报没有房间）。
  const roomsReady = useSummary
    ? homeSummaryQuery.isSuccess
    : useLegacy
      ? roomsQuery.isSuccess
      : useGlobal
        ? globalApprovalsQuery.isSuccess
        : false;

  return {
    rooms,
    roomsReady,
    groups,
    totalCount,
    isPending: metadataOnly
      ? homeSummaryQuery.isPending || (useLegacy && legacyPending)
      : (useGlobalFeed && globalApprovalsQuery.isPending) || (useLegacy && legacyPending),
    isError: metadataOnly
      ? homeSummaryQuery.isError || (useLegacy && legacyError)
      : (useGlobalFeed && globalApprovalsQuery.isError) || (useLegacy && legacyError),
    reload: async () => {
      if (metadataOnly) await homeSummaryQuery.refetch();
      if (useGlobalFeed) await globalApprovalsQuery.refetch();
      if (useLegacy) {
        await roomsQuery.refetch();
        await Promise.all(redemptionQueries.map((query) => query.refetch()));
      }
    },
  };
}

async function submitApprovalDecision(input: ApprovalDecisionInput): Promise<RedemptionView> {
  return input.approved
    ? approveRedemption(input.roomId, input.redemptionId)
    : denyRedemption(input.roomId, input.redemptionId);
}

export function useApprovalDecision() {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: (input: ApprovalDecisionInput) => submitApprovalDecision(input),
    onSettled: async (_data, _error, input) => {
      if (!input) return;
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: redemptionsKey(input.roomId) }),
        queryClient.invalidateQueries({ queryKey: roomSeatsKey(input.roomId) }),
        queryClient.invalidateQueries({ queryKey: roomPermissionsKey(input.roomId) }),
        queryClient.invalidateQueries({ queryKey: GLOBAL_APPROVALS_QUERY_KEY }),
      ]);
    },
  });

  const decideMany = useCallback(async (inputs: readonly ApprovalDecisionInput[]) => {
    const results = await Promise.allSettled(inputs.map((input) => submitApprovalDecision(input)));
    const succeeded = inputs.filter((_input, index) => results[index]?.status === "fulfilled");
    if (succeeded.length === 0) return results;

    queryClient.setQueryData(["home-summary"], (current: unknown) => (
      isHomeSummaryResponse(current) ? homeSummaryWithoutDecisions(current, succeeded) : current
    ));
    queryClient.setQueryData<GlobalApprovalsResponse | null>(GLOBAL_APPROVALS_QUERY_KEY, (current) => (
      current ? globalApprovalsWithoutDecisions(current, succeeded) : current
    ));
    await Promise.all([
      ...succeeded.flatMap((input) => [
        queryClient.invalidateQueries({ queryKey: redemptionsKey(input.roomId) }),
        queryClient.invalidateQueries({ queryKey: roomSeatsKey(input.roomId) }),
        queryClient.invalidateQueries({ queryKey: roomPermissionsKey(input.roomId) }),
      ]),
      queryClient.invalidateQueries({ queryKey: ["home-summary"] }),
      queryClient.invalidateQueries({ queryKey: GLOBAL_APPROVALS_QUERY_KEY }),
    ]);
    return results;
  }, [queryClient]);

  return { ...mutation, decideMany };
}

export function useApprovalDecisionQueue() {
  const decision = useApprovalDecision();
  const decideMany = decision.decideMany;
  const [entries, setEntriesState] = useState<Record<string, ApprovalDecisionEntry>>({});
  const [errors, setErrorsState] = useState<Record<string, string>>({});
  const entriesRef = useRef(entries);
  const errorsRef = useRef(errors);
  const plansRef = useRef(new Map<string, ApprovalDecisionPlan[]>());
  const timersRef = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const successTimersRef = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const submittingBatchesRef = useRef(new Set<string>());
  const batchCounterRef = useRef(0);
  const flushBatchRef = useRef<(batchId: string) => void>(() => {});

  const commitEntries = useCallback((next: Record<string, ApprovalDecisionEntry>) => {
    entriesRef.current = next;
    setEntriesState(next);
  }, []);

  const patchEntries = useCallback((patch: (next: Record<string, ApprovalDecisionEntry>) => void) => {
    const next = { ...entriesRef.current };
    patch(next);
    commitEntries(next);
  }, [commitEntries]);

  const commitErrors = useCallback((next: Record<string, string>) => {
    errorsRef.current = next;
    setErrorsState(next);
  }, []);

  const patchErrors = useCallback((patch: (next: Record<string, string>) => void) => {
    const next = { ...errorsRef.current };
    patch(next);
    commitErrors(next);
  }, [commitErrors]);

  const finishSucceeded = useCallback((itemIds: readonly string[]) => {
    for (const itemId of itemIds) {
      const existing = successTimersRef.current.get(itemId);
      if (existing) clearTimeout(existing);
      successTimersRef.current.set(itemId, setTimeout(() => {
        successTimersRef.current.delete(itemId);
        patchEntries((next) => {
          if (next[itemId]?.status === "succeeded") delete next[itemId];
        });
      }, APPROVAL_SUCCESS_EXIT_MS));
    }
  }, [patchEntries]);

  const submitBatch = useCallback(async (batchId: string, plans: readonly ApprovalDecisionPlan[]) => {
    try {
      const results = await decideMany(plans.map((plan) => ({
        roomId: plan.item.roomId,
        redemptionId: plan.item.id,
        approved: plan.action === "approve",
      })));
      const succeededIds: string[] = [];
      const failedIds: string[] = [];
      results.forEach((result, index) => {
        const itemId = plans[index]?.item.id;
        if (!itemId) return;
        if (result.status === "fulfilled") succeededIds.push(itemId);
        else failedIds.push(itemId);
      });

      patchEntries((next) => {
        for (const itemId of succeededIds) {
          const entry = next[itemId];
          if (entry?.batchId === batchId) next[itemId] = { ...entry, status: "succeeded" };
        }
        for (const itemId of failedIds) {
          if (next[itemId]?.batchId === batchId) delete next[itemId];
        }
      });
      if (failedIds.length > 0) {
        patchErrors((next) => {
          for (const itemId of failedIds) next[itemId] = APPROVAL_DECISION_FAILURE_COPY;
        });
      }
      finishSucceeded(succeededIds);
    } finally {
      plansRef.current.delete(batchId);
      submittingBatchesRef.current.delete(batchId);
    }
  }, [decideMany, finishSucceeded, patchEntries, patchErrors]);

  const flushBatch = useCallback((batchId: string) => {
    if (submittingBatchesRef.current.has(batchId)) return;
    const plans = plansRef.current.get(batchId);
    if (!plans?.length) return;
    const timer = timersRef.current.get(batchId);
    if (timer) clearTimeout(timer);
    timersRef.current.delete(batchId);
    submittingBatchesRef.current.add(batchId);
    patchEntries((next) => {
      for (const plan of plans) {
        const entry = next[plan.item.id];
        if (entry?.batchId === batchId && entry.status === "undo") {
          next[plan.item.id] = { ...entry, status: "submitting" };
        }
      }
    });
    void submitBatch(batchId, plans);
  }, [patchEntries, submitBatch]);

  useEffect(() => {
    flushBatchRef.current = flushBatch;
  }, [flushBatch]);

  const scheduleMany = useCallback((items: readonly ApprovalCenterItem[], action: ApprovalDecisionAction) => {
    const freshItems = items.filter((item) => !entriesRef.current[item.id]);
    if (freshItems.length === 0) return null;
    const uniqueFreshItems = dedupeBatchApprovalItems(freshItems, entriesRef.current).fresh;
    if (uniqueFreshItems.length === 0) return null;
    batchCounterRef.current += 1;
    const batchId = `approval-batch-${batchCounterRef.current}`;
    plansRef.current.set(batchId, uniqueFreshItems.map((item) => ({ item, action })));
    patchEntries((next) => {
      for (const item of uniqueFreshItems) {
        next[item.id] = { item, action, batchId, status: "undo" };
      }
    });
    patchErrors((next) => {
      for (const item of uniqueFreshItems) delete next[item.id];
    });
    const timer = setTimeout(() => flushBatchRef.current(batchId), APPROVAL_UNDO_WINDOW_MS);
    timersRef.current.set(batchId, timer);
    return batchId;
  }, [patchEntries, patchErrors]);

  const schedule = useCallback((item: ApprovalCenterItem, action: ApprovalDecisionAction) => (
    scheduleMany([item], action)
  ), [scheduleMany]);

  const undo = useCallback((batchId: string) => {
    if (submittingBatchesRef.current.has(batchId)) return;
    const plans = plansRef.current.get(batchId);
    if (!plans) return;
    const timer = timersRef.current.get(batchId);
    if (timer) clearTimeout(timer);
    timersRef.current.delete(batchId);
    plansRef.current.delete(batchId);
    patchEntries((next) => {
      for (const plan of plans) {
        if (next[plan.item.id]?.batchId === batchId && next[plan.item.id]?.status === "undo") {
          delete next[plan.item.id];
        }
      }
    });
  }, [patchEntries]);

  useEffect(() => {
    const warnBeforeUnload = (event: BeforeUnloadEvent) => {
      if (timersRef.current.size === 0) return;
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warnBeforeUnload);
    return () => window.removeEventListener("beforeunload", warnBeforeUnload);
  }, []);

  useEffect(() => () => {
    const batchIds = [...plansRef.current.keys()].filter((batchId) => !submittingBatchesRef.current.has(batchId));
    for (const timer of timersRef.current.values()) clearTimeout(timer);
    timersRef.current.clear();
    for (const batchId of batchIds) flushBatchRef.current(batchId);
    for (const timer of successTimersRef.current.values()) clearTimeout(timer);
    successTimersRef.current.clear();
  }, []);

  return {
    entries,
    errors,
    schedule,
    scheduleMany,
    undo,
    flush: flushBatch,
    undoWindowMs: APPROVAL_UNDO_WINDOW_MS,
  };
}
