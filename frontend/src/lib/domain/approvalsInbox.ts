import {
  clampNonNegativeInt,
  compareTextStable,
  safeStringField,
} from "../../domain/coreDomainAndClientGuards";

export type ApprovalInboxActorFilter = "all" | "human" | "agent";

export interface ApprovalInboxItemLike {
  id: string;
  roomId: string;
  kind: "human" | "agent";
}

export interface ApprovalInboxGroupLike<TItem extends ApprovalInboxItemLike = ApprovalInboxItemLike> {
  room: {
    id: string;
    name: string;
  };
  items: TItem[];
}

export interface ApprovalRoomFilterOption {
  roomId: string;
  roomName: string;
  count: number;
}

export interface ApprovalsEmptyCopy {
  kind: "zero-inbox" | "filtered-empty";
  title: string;
  description: string;
  showResetFilter: boolean;
}

export function dedupeApprovalGroups<TGroup extends ApprovalInboxGroupLike>(
  groups: readonly TGroup[],
): TGroup[] {
  const seen = new Set<string>();
  const result: TGroup[] = [];
  for (const group of groups) {
    if (!safeStringField(group.room.id)) continue;
    const uniqueItems: TGroup["items"] = [];
    for (const item of group.items) {
      if (!safeStringField(item.id)) continue;
      const key = `${group.room.id}\u0000${item.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      uniqueItems.push(item);
    }
    if (uniqueItems.length === 0) continue;
    result.push(uniqueItems.length === group.items.length ? group : { ...group, items: uniqueItems });
  }
  return result;
}

export function approvalRoomOptions<TGroup extends ApprovalInboxGroupLike>(
  groups: readonly TGroup[],
): ApprovalRoomFilterOption[] {
  const byRoom = new Map<string, ApprovalRoomFilterOption>();
  for (const group of groups) {
    if (group.items.length === 0) continue;
    const existing = byRoom.get(group.room.id);
    if (existing) {
      existing.count += group.items.length;
    } else {
      byRoom.set(group.room.id, {
        roomId: group.room.id,
        roomName: group.room.name,
        count: group.items.length,
      });
    }
  }
  return [...byRoom.values()].sort(
    (left, right) => right.count - left.count || left.roomName.localeCompare(right.roomName, "zh-CN"),
  ).sort((l, r) => (r.count - l.count) || compareTextStable(l.roomName, r.roomName, "zh-CN") || compareTextStable(l.roomId, r.roomId, "en"));
}

export function normalizeApprovalRoomFilter<TGroup extends ApprovalInboxGroupLike>(
  roomFilter: string,
  groups: readonly TGroup[],
): string {
  const cleanedFilter = safeStringField(roomFilter);
  if (!cleanedFilter) return "all";
  roomFilter = cleanedFilter;
  if (roomFilter === "all") return "all";
  return groups.some((group) => group.room.id === roomFilter && group.items.length > 0) ? roomFilter : "all";
}

export function filterApprovalGroups<TGroup extends ApprovalInboxGroupLike>(
  groups: readonly TGroup[],
  options: {
    actorFilter: ApprovalInboxActorFilter;
    roomFilter: string;
  },
): TGroup[] {
  const { actorFilter, roomFilter } = options;
  const activeRoom = normalizeApprovalRoomFilter(roomFilter, groups);
  const result: TGroup[] = [];
  for (const group of groups) {
    if (activeRoom !== "all" && group.room.id !== activeRoom) continue;
    const items = actorFilter === "all"
      ? group.items
      : group.items.filter((item) => item.kind === actorFilter);
    if (items.length === 0) continue;
    result.push(items.length === group.items.length ? group : { ...group, items });
  }
  return result;
}

export function approvalsClearStateCopy(options: {
  totalVisible: number;
  actorFilter: ApprovalInboxActorFilter;
  roomFilter: string;
}): ApprovalsEmptyCopy {
  const { actorFilter, roomFilter } = options;
  const totalVisible = clampNonNegativeInt(options.totalVisible);
  if (totalVisible > 0 && (actorFilter !== "all" || roomFilter !== "all")) {
    return {
      kind: "filtered-empty",
      title: "当前筛选下没有待处理事项",
      description: "其他类型或房间仍有申请等你确认，可以清空筛选查看全部。",
      showResetFilter: true,
    };
  }
  return {
    kind: "zero-inbox",
    title: "目前没有等你拍板的事项",
    description: "全部清零，放心回到房间继续协作。",
    showResetFilter: false,
  };
}
