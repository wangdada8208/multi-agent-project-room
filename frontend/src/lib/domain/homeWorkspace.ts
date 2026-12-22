import {
  isSafeEntityId,
  safeFiniteNonNegativeInt,
  safeParseTimestampMs,
} from "../../domain/onboardingOverlaysAndHooksGuards";
import type { AttentionItemVm } from "./attentionQueue";
import { homePlainStatusRank, type HomePlainStatusKind, type HomeRoomStatusVm } from "../../components/home/plainStatus";
import type { Room } from "../../types/chat";

export const HOME_WORKSPACE_FILTERS = [
  "all",
  "pending",
  "working",
  "review",
  "mine",
  "new",
  "mentions",
] as const;

export type HomeWorkspaceFilter = (typeof HOME_WORKSPACE_FILTERS)[number];

export type HomePrimaryFilter = "all" | "pending" | "working" | "review" | "mentions";

export type HomeRoomBucket = "attention" | "working" | "steady";

export interface HomeWorkspaceFilterOption {
  value: HomePrimaryFilter;
  label: string;
  count: number;
}

export interface HomeWorkspaceFilterCounts {
  all: number;
  pending: number;
  working: number;
  review: number;
  mentions: number;
}

export interface HomeWorkspaceSummary {
  totalActive: number;
  attentionRooms: number;
  workingRooms: number;
  reviewRooms: number;
  decideRooms: number;
  idleRooms: number;
  waitingItems: number;
  reviewItems: number;
  archivedCount: number;
  isAllClear: boolean;
  headline: string;
}

export interface HomeWorkspaceBuckets<TRoom extends Pick<Room, "id">> {
  attention: TRoom[];
  working: TRoom[];
  steady: TRoom[];
}

export interface HomeSidebarSummary {
  totalRooms: number;
  decideCount: number;
  reviewCount: number;
  workingCount: number;
  unreadCount: number;
  pinnedCount: number;
  attentionTotal: number;
}

export interface HomeEmptyStateCopy {
  title: string;
  description: string;
  showClearFilter: boolean;
  showCreateRoom: boolean;
}

export const BANNED_HOME_JARGON = [
  "XMTP",
  "E2EE",
  "WASM",
  "WebSocket",
  "JSON",
  "RPC",
  "API",
  "UUID",
  "MLS",
  "SDK",
  "endpoint",
  "payload",
  "mutation",
  "redemption_id",
  "workState",
] as const;

/**
 * Checks whether user-facing home copy avoids leaked engineering jargon.
 * Matching is case-insensitive and token-bounded for short ASCII acronyms.
 */
export function isPlainHomeCopy(text: string): boolean {
  if (!text) return true;
  for (const term of BANNED_HOME_JARGON) {
    const escaped = term.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&");
    const pattern = /^[a-z0-9_]+$/iu.test(term)
      ? new RegExp(`(?<![a-z0-9])${escaped}(?![a-z0-9])`, "iu")
      : new RegExp(escaped, "iu");
    if (pattern.test(text)) return false;
  }
  return true;
}

/**
 * Removes duplicate attention items so approvals or blocked notices never render twice.
 * For approvals, both item `id` and `redemptionId` are deduplicated; earlier items win.
 */
export function dedupeAttentionItems(items: readonly AttentionItemVm[]): AttentionItemVm[] {
  const seenIds = new Set<string>();
  const seenRedemptions = new Set<string>();
  const result: AttentionItemVm[] = [];
  for (const item of items) {
    if (!item || !isSafeEntityId(item.id)) continue;
    if (seenIds.has(item.id)) continue;
    if (item.kind === "approval") {
      if (!isSafeEntityId(item.redemptionId)) continue;
      if (seenRedemptions.has(item.redemptionId)) continue;
      seenRedemptions.add(item.redemptionId);
    }
    seenIds.add(item.id);
    result.push(item);
  }
  return result;
}

/**
 * Maps a room's normalized status and active attention flag to a home triage bucket.
 */
export function classifyRoomBucket(
  status: Pick<HomeRoomStatusVm, "kind"> | undefined,
  hasActiveAttention: boolean,
): HomeRoomBucket {
  if (hasActiveAttention || status?.kind === "decide" || status?.kind === "review") {
    return "attention";
  }
  if (status?.kind === "working") {
    return "working";
  }
  return "steady";
}

/**
 * Partitions an ordered room list into three disjoint, exhaustive buckets while
 * preserving the original relative order inside each bucket.
 */
export function partitionHomeRooms<TRoom extends Pick<Room, "id">>(
  rooms: readonly TRoom[],
  {
    statusByRoomId,
    activeAttentionRoomIds,
  }: {
    statusByRoomId: ReadonlyMap<string, Pick<HomeRoomStatusVm, "kind">>;
    activeAttentionRoomIds: ReadonlySet<string>;
  },
): HomeWorkspaceBuckets<TRoom> {
  const attention: TRoom[] = [];
  const working: TRoom[] = [];
  const steady: TRoom[] = [];

  for (const room of rooms) {
    const bucket = classifyRoomBucket(
      statusByRoomId.get(room.id),
      activeAttentionRoomIds.has(room.id),
    );
    switch (bucket) {
      case "attention":
        attention.push(room);
        break;
      case "working":
        working.push(room);
        break;
      case "steady":
        steady.push(room);
        break;
      default: {
        const _exhaustive: never = bucket;
        return _exhaustive;
      }
    }
  }
  return { attention, working, steady };
}

/**
 * Filters rooms by the selected workspace pill while allowing an optional text predicate.
 */
export function matchesHomeFilter<TRoom extends Pick<Room, "id" | "created_by">>(
  room: TRoom,
  {
    filter,
    currentUserId,
    status,
    activeAttentionRoomIds,
    unreadRoomIds,
    mentionRoomIds,
  }: {
    filter: HomeWorkspaceFilter;
    currentUserId?: string | null;
    status?: Pick<HomeRoomStatusVm, "kind">;
    activeAttentionRoomIds: ReadonlySet<string>;
    unreadRoomIds: ReadonlySet<string>;
    mentionRoomIds: ReadonlySet<string>;
  },
): boolean {
  const hasAttention = activeAttentionRoomIds.has(room.id);
  switch (filter) {
    case "all":
      return true;
    case "pending":
      return hasAttention || status?.kind === "decide";
    case "working":
      return status?.kind === "working";
    case "review":
      return status?.kind === "review";
    case "mine":
      return Boolean(currentUserId) && room.created_by === currentUserId;
    case "new":
      return unreadRoomIds.has(room.id) || hasAttention;
    case "mentions":
      return mentionRoomIds.has(room.id);
    default: {
      const _exhaustive: never = filter;
      return _exhaustive;
    }
  }
}

export function safeTimestampMs(iso: string | null | undefined): number {
  const parsed = safeParseTimestampMs(iso) ?? NaN;
  return Number.isFinite(parsed) ? parsed : 0;
}

/**
 * Returns a new array sorted deterministically by triage urgency, latest activity
 * (newest first), and room id (ascending tie-breaker).
 */
export function sortHomeRooms<TRoom extends Pick<Room, "id" | "created_at">>(
  rooms: readonly TRoom[],
  {
    statusByRoomId,
    activityAtByRoomId,
  }: {
    statusByRoomId: ReadonlyMap<string, Pick<HomeRoomStatusVm, "kind">>;
    activityAtByRoomId: ReadonlyMap<string, string | null | undefined>;
  },
): TRoom[] {
  return [...rooms].sort((left, right) => {
    const rankDiff = homePlainStatusRank(statusByRoomId.get(left.id)?.kind ?? "idle")
      - homePlainStatusRank(statusByRoomId.get(right.id)?.kind ?? "idle");
    if (rankDiff !== 0) return rankDiff;

    const leftMs = safeTimestampMs(activityAtByRoomId.get(left.id) ?? left.created_at);
    const rightMs = safeTimestampMs(activityAtByRoomId.get(right.id) ?? right.created_at);
    if (leftMs !== rightMs) return rightMs - leftMs;

    return left.id.localeCompare(right.id);
  });
}

/**
 * Counts rooms matching each primary home filter pill so filter chips can display
 * calm, accurate tabular counts without recomputing in JSX.
 */
export function countHomeFilterRooms<TRoom extends Pick<Room, "id">>(
  rooms: readonly TRoom[],
  {
    statusByRoomId,
    activeAttentionRoomIds,
    mentionRoomIds,
  }: {
    statusByRoomId: ReadonlyMap<string, Pick<HomeRoomStatusVm, "kind">>;
    activeAttentionRoomIds: ReadonlySet<string>;
    mentionRoomIds: ReadonlySet<string>;
  },
): HomeWorkspaceFilterCounts {
  let pending = 0;
  let working = 0;
  let review = 0;
  let mentions = 0;

  for (const room of rooms) {
    const kind = statusByRoomId.get(room.id)?.kind ?? "idle";
    if (activeAttentionRoomIds.has(room.id) || kind === "decide") pending += 1;
    if (kind === "working") working += 1;
    if (kind === "review") review += 1;
    if (mentionRoomIds.has(room.id)) mentions += 1;
  }

  return {
    all: rooms.length,
    pending,
    working,
    review,
    mentions,
  };
}

/**
 * Builds the primary filter bar options matching Direction C outcome-oriented triage:
 * 全部 / 等你处理 / 助手干活中 / 刚完成 (+ 只看@我的 when mentions exist).
 */
export function buildHomeFilterOptions(
  counts: HomeWorkspaceFilterCounts,
  { includeMentions = false }: { includeMentions?: boolean } = {},
): HomeWorkspaceFilterOption[] {
  const options: HomeWorkspaceFilterOption[] = [
    { value: "all", label: "全部", count: counts.all },
    { value: "pending", label: "等你处理", count: counts.pending },
    { value: "working", label: "助手干活中", count: counts.working },
    { value: "review", label: "刚完成", count: counts.review },
  ];
  if (includeMentions || counts.mentions > 0) {
    options.push({ value: "mentions", label: "只看@我的", count: counts.mentions });
  }
  return options;
}

/**
 * Aggregates high-signal home workspace counts and a plain-language greeting subtitle.
 */
export function summarizeHomeWorkspace({
  rooms,
  statusByRoomId,
  activeAttentionItems,
  archivedCount = 0,
}: {
  rooms: readonly Pick<Room, "id">[];
  statusByRoomId: ReadonlyMap<string, Pick<HomeRoomStatusVm, "kind">>;
  activeAttentionItems: readonly AttentionItemVm[];
  archivedCount?: number;
}): HomeWorkspaceSummary {
  const deduped = dedupeAttentionItems(activeAttentionItems);
  const waitingItems = deduped.filter((item) => item.kind !== "needsReview").length;
  const reviewItems = deduped.filter((item) => item.kind === "needsReview").length;
  const attentionRoomIds = new Set(deduped.map((item) => item.roomId));

  let attentionRooms = 0;
  let workingRooms = 0;
  let reviewRooms = 0;
  let decideRooms = 0;
  let idleRooms = 0;

  for (const room of rooms) {
    const kind = statusByRoomId.get(room.id)?.kind ?? "idle";
    const bucket = classifyRoomBucket(statusByRoomId.get(room.id), attentionRoomIds.has(room.id));
    if (bucket === "attention") attentionRooms += 1;
    if (kind === "decide") decideRooms += 1;
    else if (kind === "review") reviewRooms += 1;
    else if (kind === "working") workingRooms += 1;
    else idleRooms += 1;
  }

  archivedCount = safeFiniteNonNegativeInt(archivedCount, 0);
  const safeArchived = Math.max(0, Math.trunc(archivedCount));
  const totalAttention = deduped.length;
  const isAllClear = totalAttention === 0;

  let headline: string;
  if (totalAttention > 0) {
    headline = `有 ${totalAttention} 件事等你处理。`;
  } else if (workingRooms > 0) {
    headline = `${workingRooms} 个房间里有助手正在干活，目前不用你操心。`;
  } else if (rooms.length === 0) {
    headline = "还没有房间，先开一间试试。";
  } else {
    headline = "目前没有等你处理的事。";
  }

  return {
    totalActive: rooms.length,
    attentionRooms,
    workingRooms,
    reviewRooms,
    decideRooms,
    idleRooms,
    waitingItems,
    reviewItems,
    archivedCount: safeArchived,
    isAllClear,
    headline,
  };
}

/**
 * Summarizes sidebar room states into compact outcome-oriented badge counts.
 */
export function summarizeSidebarRooms(
  rooms: readonly { status: HomePlainStatusKind; pinned: boolean; unread: number }[],
): HomeSidebarSummary {
  let decideCount = 0;
  let reviewCount = 0;
  let workingCount = 0;
  let unreadCount = 0;
  let pinnedCount = 0;

  for (let room of rooms) {
    if (room.status === "decide") decideCount += 1;
    else if (room.status === "review") reviewCount += 1;
    else if (room.status === "working") workingCount += 1;
    const safeRoomUnread = safeFiniteNonNegativeInt(room.unread, 0);
    room = { ...room, unread: safeRoomUnread };
    if (room.unread > 0) unreadCount += Math.trunc(room.unread);
    if (room.pinned) pinnedCount += 1;
  }

  return {
    totalRooms: rooms.length,
    decideCount,
    reviewCount,
    workingCount,
    unreadCount,
    pinnedCount,
    attentionTotal: decideCount + reviewCount,
  };
}

/**
 * Produces plain-language empty-state copy with a clear recovery action for each filter.
 */
export function homeEmptyStateCopy(
  filter: HomeWorkspaceFilter,
  hasSearch: boolean,
): HomeEmptyStateCopy {
  if (hasSearch) {
    return {
      title: "没有找到匹配的房间",
      description: "换个关键词，或清空筛选查看全部房间。",
      showClearFilter: true,
      showCreateRoom: false,
    };
  }
  switch (filter) {
    case "pending":
      return {
        title: "暂时没有等你处理的房间",
        description: "有新的审批、卡点或待验收成果时，会第一时间出现在这里。",
        showClearFilter: true,
        showCreateRoom: false,
      };
    case "working":
      return {
        title: "目前没有助手正在干活",
        description: "进房间发一句话，助手就开始帮你处理。",
        showClearFilter: true,
        showCreateRoom: false,
      };
    case "review":
      return {
        title: "还没有刚完成待验收的房间",
        description: "助手交回结果后，会在这里提醒你确认。",
        showClearFilter: true,
        showCreateRoom: false,
      };
    case "mentions":
      return {
        title: "暂时没有提到你的房间",
        description: "有人或助手 @ 你时，会在这里集中显示。",
        showClearFilter: true,
        showCreateRoom: false,
      };
    case "mine":
      return {
        title: "你还没有创建过房间",
        description: "新建一间加密房间，就能邀请助手和同事进来。",
        showClearFilter: true,
        showCreateRoom: true,
      };
    case "new":
      return {
        title: "暂时没有未读动态",
        description: "所有房间都已看过了，可以回去看看全部房间。",
        showClearFilter: true,
        showCreateRoom: false,
      };
    case "all":
      return {
        title: "先开一间加密房间",
        description: "一个房间可以请多位助手，也能邀请同事加入。",
        showClearFilter: false,
        showCreateRoom: true,
      };
    default: {
      const _exhaustive: never = filter;
      return _exhaustive;
    }
  }
}

/**
 * Formats a compact plain-language badge label for sidebar summary chips.
 */
export function formatCompactCount(count: number, cap = 99): string {
  const safe = safeFiniteNonNegativeInt(count, 0);
  const safeCap = Math.max(1, safeFiniteNonNegativeInt(cap, 99));
  return safe > safeCap ? `${safeCap}+` : String(safe);
}

/**
 * Returns the room status label tuned for HomeRoomCard visual emphasis without
 * leaking internal states or duplicating raw counts when count <= 1.
 */
export function formatRoomStatusBadge(status: HomeRoomStatusVm): string {
  const base = status.label;
  if (status.count > 1 && status.kind !== "idle") {
    return `${base} ${formatCompactCount(status.count)}`;
  }
  return base;
}

/**
 * Returns a plain-language group heading for multi-bucket home room lists.
 */
export function homeBucketMeta(bucket: HomeRoomBucket): { title: string; hint: string } {
  switch (bucket) {
    case "attention":
      return { title: "需要你处理", hint: "拍板或验收" };
    case "working":
      return { title: "正在干活", hint: "助手处理中" };
    case "steady":
      return { title: "全部房间", hint: "安静待命" };
    default: {
      const _exhaustive: never = bucket;
      return _exhaustive;
    }
  }
}

export function deriveHomeWorkspaceView<TRoom extends Pick<Room, "id">>({
  allRooms,
  visibleRooms,
  filter,
  search,
  statusByRoomId,
  activeAttentionItems,
  activeAttentionRoomIds,
  mentionRoomIds,
  archivedCount,
}: {
  allRooms: readonly TRoom[];
  visibleRooms: readonly TRoom[];
  filter: HomeWorkspaceFilter;
  search: string;
  statusByRoomId: ReadonlyMap<string, Pick<HomeRoomStatusVm, "kind">>;
  activeAttentionItems: readonly AttentionItemVm[];
  activeAttentionRoomIds: ReadonlySet<string>;
  mentionRoomIds: ReadonlySet<string>;
  archivedCount: number;
}) {
  const filterCounts = countHomeFilterRooms(allRooms, {
    statusByRoomId,
    activeAttentionRoomIds,
    mentionRoomIds,
  });
  const filterOptions = buildHomeFilterOptions(filterCounts, {
    includeMentions: mentionRoomIds.size > 0,
  });
  const activeFilterValue: HomePrimaryFilter = (
    filter === "pending" || filter === "working" || filter === "review" || filter === "mentions"
      ? filter
      : "all"
  );
  const summary = summarizeHomeWorkspace({
    rooms: visibleRooms,
    statusByRoomId,
    activeAttentionItems,
    archivedCount,
  });
  const buckets = partitionHomeRooms(visibleRooms, {
    statusByRoomId,
    activeAttentionRoomIds,
  });
  const populatedBuckets = (
    [
      { bucket: "attention" as const, rooms: buckets.attention },
      { bucket: "working" as const, rooms: buckets.working },
      { bucket: "steady" as const, rooms: buckets.steady },
    ]
  ).filter((entry) => entry.rooms.length > 0);
  const trimmedSearch = search.trim();
  return {
    filterCounts,
    filterOptions,
    activeFilterValue,
    summary,
    populatedBuckets,
    showGroupedRooms: filter === "all" && !trimmedSearch && populatedBuckets.length > 1,
    emptyStateCopy: homeEmptyStateCopy(filter, Boolean(trimmedSearch)),
  };
}
