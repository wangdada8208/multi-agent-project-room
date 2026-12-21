import { safeFiniteNonNegativeInt, safeParseTimestampMs } from "../../domain/onboardingOverlaysAndHooksGuards";
import type { HubActivityFeed } from "../activityApi";
import type { HubSeatView } from "../localHelper";
import type { Room } from "../../types/chat";

export interface HomeStatusSummary {
  totalRooms: number;
  activeRooms: number;
  assistantCount: number;
  activeAssistantCount: number;
  pendingAssistantCount: number;
  pausedAssistantCount: number;
  workingAssistantCount: number;
  blockedAssistantCount: number;
  needsReviewCount: number;
  pendingApprovals: number;
  issueEventCount: number;
  waitingCount: number;
  firstAttentionRoomId: string | null;
  waitingDetail: string;
  activeRoomsDetail: string;
  assistantsDetail: string;
}

export interface HomeWorkStateSummaryInput {
  working: number;
  blocked: number;
  needsReview: number;
}

const ISSUE_STATUSES = new Set(["failed", "uncertain"]);
const ACTIVE_WINDOW_MS = 24 * 60 * 60 * 1000;

function isPaused(seat: HubSeatView): boolean {
  return typeof seat.paused_at === "string" && seat.paused_at.length > 0;
}

function isLiveSeat(seat: HubSeatView): boolean {
  return seat.group_status !== "removed";
}

function detail(parts: string[], empty: string): string {
  return parts.length > 0 ? parts.join(" · ") : empty;
}

export function summarizeHomeStatus({
  rooms,
  seatsByRoom,
  activityByRoom,
  pendingApprovals,
  workStateSummary,
  nowMs = Date.now(),
}: {
  rooms: readonly Room[];
  seatsByRoom: ReadonlyMap<string, readonly HubSeatView[] | undefined>;
  activityByRoom: ReadonlyMap<string, HubActivityFeed | null | undefined>;
  pendingApprovals: number;
  workStateSummary?: HomeWorkStateSummaryInput;
  nowMs?: number;
}): HomeStatusSummary {
  let activeRooms = 0;
  let assistantCount = 0;
  let activeAssistantCount = 0;
  let pendingAssistantCount = 0;
  let pausedAssistantCount = 0;
  let issueEventCount = 0;
  let firstAttentionRoomId: string | null = null;

  const safeNowMs = Number.isFinite(nowMs) ? nowMs : Date.now();
  const safePendingApprovals = safeFiniteNonNegativeInt(pendingApprovals, 0);

  for (const room of rooms) {
    const items = activityByRoom.get(room.id)?.items ?? [];
    const latestAt = items[0]?.created_at ?? room.created_at;
    const latestMs = safeParseTimestampMs(latestAt);
    if (latestMs !== null && safeNowMs - latestMs <= ACTIVE_WINDOW_MS) activeRooms += 1;

    const roomIssues = items.filter((item) => item.status && ISSUE_STATUSES.has(item.status)).length;
    issueEventCount += roomIssues;
    if (!firstAttentionRoomId && roomIssues > 0) firstAttentionRoomId = room.id;

    for (const seat of seatsByRoom.get(room.id) ?? []) {
      if (!isLiveSeat(seat)) continue;
      assistantCount += 1;
      if (isPaused(seat)) {
        pausedAssistantCount += 1;
        if (!firstAttentionRoomId) firstAttentionRoomId = room.id;
      } else if (seat.group_status === "added") {
        activeAssistantCount += 1;
      } else if (seat.group_status === "pending") {
        pendingAssistantCount += 1;
      }
    }
  }

  if (workStateSummary) {
    workStateSummary = {
      working: safeFiniteNonNegativeInt(workStateSummary.working, 0),
      blocked: safeFiniteNonNegativeInt(workStateSummary.blocked, 0),
      needsReview: safeFiniteNonNegativeInt(workStateSummary.needsReview, 0),
    };
  }
  pendingApprovals = safePendingApprovals;
  const workingAssistantCount = workStateSummary?.working ?? 0;
  const blockedAssistantCount = workStateSummary?.blocked ?? 0;
  const needsReviewCount = workStateSummary?.needsReview ?? 0;
  const waitingCount = pendingApprovals + pausedAssistantCount + issueEventCount + blockedAssistantCount + needsReviewCount;
  const waitingDetail = detail([
    safePendingApprovals ? `${safePendingApprovals} 条审批` : "",
    blockedAssistantCount ? `${blockedAssistantCount} 位卡住` : "",
    needsReviewCount ? `${needsReviewCount} 项待验收` : "",
    pausedAssistantCount ? `${pausedAssistantCount} 位暂停` : "",
    issueEventCount ? `${issueEventCount} 条异常` : "",
  ].filter(Boolean), "现在没有等你处理的事");

  const assistantsDetail = detail([
    activeAssistantCount ? `${activeAssistantCount} 位在协作` : "",
    workingAssistantCount ? `${workingAssistantCount} 位正在干活` : "",
    pendingAssistantCount ? `${pendingAssistantCount} 位等待连接` : "",
    pausedAssistantCount ? `${pausedAssistantCount} 位已暂停` : "",
  ].filter(Boolean), "还没有助手接入");

  return {
    totalRooms: rooms.length,
    activeRooms,
    assistantCount,
    activeAssistantCount,
    pendingAssistantCount,
    pausedAssistantCount,
    workingAssistantCount,
    blockedAssistantCount,
    needsReviewCount,
    pendingApprovals: safePendingApprovals,
    issueEventCount,
    waitingCount,
    firstAttentionRoomId,
    waitingDetail,
    activeRoomsDetail: activeRooms ? "24 小时内有动静" : "最近 24 小时较安静",
    assistantsDetail,
  };
}
