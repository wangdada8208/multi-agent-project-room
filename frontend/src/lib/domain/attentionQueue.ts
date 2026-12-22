import type { HomePendingRedemption, HomeSummaryResponse } from "../api";
import {
  compareTextStable,
  isDangerousPrototypeKey,
  normalizeSafeTimestampMs,
  safeRecordLookup,
  safeStringField,
} from "../../domain/coreDomainAndClientGuards";

export type RoomAttentionKind = "decide" | "review" | "blocked" | "working" | "idle";

interface AttentionItemBase {
  id: string;
  roomId: string;
  roomName: string;
  title: string;
  detail?: string;
  /** 首页一行里的「谁」和「做什么」；缺省时整行显示 title。 */
  actor?: { name: string; kind: "human" | "agent" };
  action?: string;
  createdAt?: string | null;
  priority: number;
  href: string;
}

export type AttentionItemVm = AttentionItemBase & (
  | { kind: "approval"; primaryLabel: "去拍板"; redemptionId: string }
  | { kind: "blocked"; primaryLabel: "看看" }
  | { kind: "needsReview"; primaryLabel: "去验收" }
);

export type AttentionDecision = "approve" | "deny";
export type AttentionDecisionState =
  | { status: "waiting"; decision: AttentionDecision }
  | { status: "submitting"; decision: AttentionDecision }
  | { status: "failed"; decision: AttentionDecision; message: string };

export const ATTENTION_SNOOZE_MS = 30 * 60 * 1000;

export interface AttentionSnoozeRecord {
  itemId: string;
  roomId: string;
  snoozedAtMs: number;
  restoreAtMs: number;
}

export type AttentionSnoozeMap = Readonly<Record<string, AttentionSnoozeRecord>>;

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

function roomHref(roomId: string, params: Record<string, string>): string {
  const query = new URLSearchParams(params).toString();
  return `/rooms/${encodeURIComponent(roomId)}${query ? `?${query}` : ""}`;
}

function approvalHref(roomId: string, redemptionId: string): string {
  return roomHref(roomId, { panel: "members", focus: "approval", redemption: redemptionId });
}

function blockedHref(roomId: string, seatId: string): string {
  return roomHref(roomId, { focus: "assistant", seat: seatId });
}

function reviewHref(roomId: string): string {
  return roomHref(roomId, { focus: "review" });
}

function cleanName(value: unknown): string | null {
  return safeStringField(value);
}

function applicantNameFrom(redemption: HomePendingRedemption): string {
  return cleanName(redemption.redeemer_display_name)
    ?? cleanName(redemption.redeemer_username)
    ?? (redemption.kind === "agent" ? "云端助手" : "协作者");
}

function timeMs(value: string | null | undefined): number | null {
  return normalizeSafeTimestampMs(value);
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
    redemptionId: redemption.id,
    roomId,
    roomName,
    title: `${applicant}${isAgent ? "想接入" : "想进入"}「${roomName}」`,
    detail: "通过邀请链接 · 等你决定",
    actor: { name: applicant, kind: isAgent ? "agent" : "human" },
    action: isAgent ? "想接入" : "想加入",
    createdAt: redemption.created_at,
    priority: 0,
    href: approvalHref(roomId, redemption.id),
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
    || compareTextStable(left.id, right.id, "en"),
  );
}

export function createAttentionSnooze(item: AttentionItemVm, nowMs: number): AttentionSnoozeRecord | null {
  if (item.kind === "approval") return null;
  return {
    itemId: item.id,
    roomId: item.roomId,
    snoozedAtMs: nowMs,
    restoreAtMs: nowMs + ATTENTION_SNOOZE_MS,
  };
}

function cleanSnoozeRecord(value: unknown, nowMs: number): AttentionSnoozeRecord | null {
  if (typeof value !== "object" || value === null) return null;
  const candidate = value as Record<string, unknown>;
  if (typeof candidate.itemId !== "string" || !candidate.itemId || candidate.itemId.length > 256) return null;
  if (isDangerousPrototypeKey(candidate.itemId)) return null;
  if (typeof candidate.roomId !== "string" || !candidate.roomId || candidate.roomId.length > 256) return null;
  if (typeof candidate.snoozedAtMs !== "number" || !Number.isFinite(candidate.snoozedAtMs)) return null;
  if (typeof candidate.restoreAtMs !== "number" || !Number.isFinite(candidate.restoreAtMs)) return null;
  if (candidate.restoreAtMs <= nowMs || candidate.restoreAtMs < candidate.snoozedAtMs) return null;
  return {
    itemId: candidate.itemId,
    roomId: candidate.roomId,
    snoozedAtMs: candidate.snoozedAtMs,
    restoreAtMs: candidate.restoreAtMs,
  };
}

export function parseAttentionSnoozeRecords(value: unknown, nowMs: number): AttentionSnoozeMap {
  if (typeof value !== "object" || value === null) return {};
  const payload = value as { v?: unknown; items?: unknown };
  if (payload.v !== 1 || !Array.isArray(payload.items)) return {};
  const records: Record<string, AttentionSnoozeRecord> = {};
  for (const row of payload.items) {
    const record = cleanSnoozeRecord(row, nowMs);
    if (record) records[record.itemId] = record;
  }
  return records;
}

export function serializeAttentionSnoozeRecords(records: AttentionSnoozeMap): string {
  return JSON.stringify({
    v: 1,
    items: Object.values(records).map((record) => ({
      itemId: record.itemId,
      roomId: record.roomId,
      snoozedAtMs: record.snoozedAtMs,
      restoreAtMs: record.restoreAtMs,
    })),
  });
}

export function pruneAttentionSnoozes(records: AttentionSnoozeMap, nowMs: number): AttentionSnoozeMap {
  const next: Record<string, AttentionSnoozeRecord> = {};
  let changed = false;
  for (const [itemId, record] of Object.entries(records)) {
    if (!isDangerousPrototypeKey(itemId) && record.itemId === itemId && record.restoreAtMs > nowMs) {
      next[itemId] = record;
    } else {
      changed = true;
    }
  }
  return changed ? next : records;
}

export function splitAttentionItems(
  items: readonly AttentionItemVm[],
  snoozes: AttentionSnoozeMap,
  nowMs: number,
): { activeItems: AttentionItemVm[]; snoozedItems: AttentionItemVm[] } {
  const activeSnoozes = pruneAttentionSnoozes(snoozes, nowMs);
  const activeItems: AttentionItemVm[] = [];
  const snoozedItems: AttentionItemVm[] = [];
  for (const item of items) {
    if (safeRecordLookup(activeSnoozes, item.id)) snoozedItems.push(item);
    else activeItems.push(item);
  }
  return { activeItems, snoozedItems };
}

export function removeApprovalFromHomeSummary(
  summary: HomeSummaryResponse,
  roomId: string,
  redemptionId: string,
): HomeSummaryResponse {
  const roomSummary = safeRecordLookup(summary.room_summaries, roomId);
  if (!roomSummary) return summary;
  const before = roomSummary.pending_redemptions.length;
  const pendingRedemptions = roomSummary.pending_redemptions.filter(
    (redemption) => redemption.id !== redemptionId,
  );
  const removed = before - pendingRedemptions.length;
  if (removed === 0) return summary;
  return {
    ...summary,
    room_summaries: {
      ...summary.room_summaries,
      [roomId]: {
        ...roomSummary,
        pending_redemptions: pendingRedemptions,
        pending_redemption_count: Math.max(0, roomSummary.pending_redemption_count - removed),
      },
    },
  };
}

export function restoreApprovalToHomeSummary(
  summary: HomeSummaryResponse,
  roomId: string,
  redemption: HomePendingRedemption,
): HomeSummaryResponse {
  const roomSummary = safeRecordLookup(summary.room_summaries, roomId);
  if (!roomSummary || roomSummary.pending_redemptions.some((row) => row.id === redemption.id)) {
    return summary;
  }
  return {
    ...summary,
    room_summaries: {
      ...summary.room_summaries,
      [roomId]: {
        ...roomSummary,
        pending_redemptions: [...roomSummary.pending_redemptions, redemption],
        pending_redemption_count: roomSummary.pending_redemption_count + 1,
      },
    },
  };
}

export function buildWorkspaceAttention(summary: HomeSummaryResponse): WorkspaceAttention {
  const items: AttentionItemVm[] = [];
  const byRoomId = new Map<string, RoomAttentionVm>();

  for (const room of summary.rooms) {
    const roomSummary = safeRecordLookup(summary.room_summaries, room.id);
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
        actor: { name: seatName, kind: "agent" },
        action: "停下来了，等你拍板",
        createdAt: state.updatedAt,
        priority: 1,
        href: blockedHref(room.id, state.seatId),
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
        actor: reviewStates.length === 1
          ? { name: cleanName(seatNameById.get(reviewStates[0].seatId)) ?? "助手", kind: "agent" }
          : { name: "助手", kind: "agent" },
        action: `交来了 ${reviewStates.length} 项成果，等你验收`,
        createdAt: latestTime(reviewStates.map((state) => state.updatedAt)),
        priority: 2,
        href: reviewHref(room.id),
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
