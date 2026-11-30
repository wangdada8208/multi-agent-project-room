import type { HomePendingRedemption, HomeSummaryResponse } from "../api";

export type RoomAttentionKind = "decide" | "review" | "blocked" | "working" | "idle";

export interface AttentionItemVm {
  id: string;
  kind: "approval" | "blocked" | "needsReview";
  roomId: string;
  roomName: string;
  title: string;
  detail?: string;
  createdAt?: string | null;
  priority: number;
  href: string;
  primaryLabel: "去拍板" | "看看" | "去验收";
}

export interface RoomAttentionVm {
  roomId: string;
  kind: RoomAttentionKind;
  label: "等你拍板" | "待验收" | "卡住了" | "正在干活" | null;
  count: number;
}

export interface WorkspaceAttention {
  items: AttentionItemVm[];
  byRoomId: ReadonlyMap<string, RoomAttentionVm>;
}

function roomHref(roomId: string): string {
  return `/rooms/${encodeURIComponent(roomId)}?panel=members`;
}

function cleanName(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const cleaned = value.trim();
  return cleaned || null;
}

function applicantNameFrom(redemption: HomePendingRedemption): string {
  return cleanName(redemption.redeemer_display_name)
    ?? cleanName(redemption.redeemer_username)
    ?? (redemption.kind === "agent" ? "云端助手" : "协作者");
}

function timeMs(value: string | null | undefined): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function compareOldestFirst(left: string | null | undefined, right: string | null | undefined): number {
  const leftMs = timeMs(left);
  const rightMs = timeMs(right);
  if (leftMs === null && rightMs === null) return 0;
  if (leftMs === null) return 1;
  if (rightMs === null) return -1;
  return leftMs - rightMs;
}

function latestTime(values: readonly (string | null)[]): string | null {
  let latest: string | null = null;
  let latestMs: number | null = null;
  for (const value of values) {
    const parsed = timeMs(value);
    if (parsed === null) continue;
    if (latestMs === null || parsed > latestMs) {
      latest = value;
      latestMs = parsed;
    }
  }
  return latest;
}

export function approvalAttentionItem({
  redemption,
  roomId,
  roomName,
  applicantName,
}: {
  redemption: Pick<HomePendingRedemption, "id" | "kind" | "created_at">;
  roomId: string;
  roomName: string;
  applicantName?: string | null;
}): AttentionItemVm {
  const isAgent = redemption.kind === "agent";
  const applicant = cleanName(applicantName) ?? (isAgent ? "云端助手" : "协作者");
  return {
    id: `approval:${redemption.id}`,
    kind: "approval",
    roomId,
    roomName,
    title: `${applicant}${isAgent ? "想接入" : "想进入"}「${roomName}」`,
    detail: "通过邀请链接 · 等你决定",
    createdAt: redemption.created_at,
    priority: 0,
    href: roomHref(roomId),
    primaryLabel: "去拍板",
  };
}

export function roomAttentionRank(kind: RoomAttentionKind): number {
  switch (kind) {
    case "decide": return 0;
    case "blocked": return 1;
    case "review": return 2;
    case "working": return 3;
    case "idle": return 4;
  }
}

function roomAttentionFromCounts(roomId: string, counts: {
  decide: number;
  blocked: number;
  review: number;
  working: number;
}): RoomAttentionVm {
  if (counts.decide > 0) return { roomId, kind: "decide", label: "等你拍板", count: counts.decide };
  if (counts.blocked > 0) return { roomId, kind: "blocked", label: "卡住了", count: counts.blocked };
  if (counts.review > 0) return { roomId, kind: "review", label: "待验收", count: counts.review };
  if (counts.working > 0) return { roomId, kind: "working", label: "正在干活", count: counts.working };
  return { roomId, kind: "idle", label: null, count: 0 };
}

function sortAttentionItems(items: readonly AttentionItemVm[]): AttentionItemVm[] {
  return [...items].sort((left, right) =>
    left.priority - right.priority
    || compareOldestFirst(left.createdAt, right.createdAt)
    || left.id.localeCompare(right.id),
  );
}

export function buildWorkspaceAttention(summary: HomeSummaryResponse): WorkspaceAttention {
  const items: AttentionItemVm[] = [];
  const byRoomId = new Map<string, RoomAttentionVm>();

  for (const room of summary.rooms) {
    const roomSummary = summary.room_summaries[room.id];
    if (!roomSummary) {
      byRoomId.set(room.id, roomAttentionFromCounts(room.id, { decide: 0, blocked: 0, review: 0, working: 0 }));
      continue;
    }

    const pendingApprovals = roomSummary.role === "owner"
      ? roomSummary.pending_redemptions.filter((redemption) =>
        redemption.status === "pending" && (redemption.kind === "human" || redemption.kind === "agent"),
      )
      : [];
    for (const redemption of pendingApprovals) {
      items.push(approvalAttentionItem({
        redemption,
        roomId: room.id,
        roomName: room.name,
        applicantName: applicantNameFrom(redemption),
      }));
    }

    const workStates = roomSummary.role === "viewer" ? [] : roomSummary.workStates ?? [];
    const seatNameById = new Map(roomSummary.seats.map((seat) => [seat.seat_id, seat.agent_display_name]));
    const blockedStates = workStates.filter((state) => state.workState === "blocked");
    const reviewStates = workStates.filter((state) => state.workState === "needs_review");
    const workingCount = workStates.filter((state) => state.workState === "working").length;

    for (const state of blockedStates) {
      const seatName = cleanName(seatNameById.get(state.seatId)) ?? "一位助手";
      items.push({
        id: `blocked:${state.seatId}`,
        kind: "blocked",
        roomId: room.id,
        roomName: room.name,
        title: `「${room.name}」里的${seatName}卡住了`,
        detail: "先去看看哪里停下来",
        createdAt: state.updatedAt,
        priority: 1,
        href: roomHref(room.id),
        primaryLabel: "看看",
      });
    }

    if (reviewStates.length > 0) {
      items.push({
        id: `review:${room.id}`,
        kind: "needsReview",
        roomId: room.id,
        roomName: room.name,
        title: `「${room.name}」里有 ${reviewStates.length} 项等你验收`,
        detail: "做完了，等你确认",
        createdAt: latestTime(reviewStates.map((state) => state.updatedAt)),
        priority: 2,
        href: roomHref(room.id),
        primaryLabel: "去验收",
      });
    }

    byRoomId.set(room.id, roomAttentionFromCounts(room.id, {
      decide: pendingApprovals.length,
      blocked: blockedStates.length,
      review: reviewStates.length,
      working: workingCount,
    }));
  }

  return { items: sortAttentionItems(items), byRoomId };
}
