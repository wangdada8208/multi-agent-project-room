import { clampCountBadge, stripControlAndZeroWidth } from "../../domain/shellPanelsAndPermissionsUx";
import type { AttentionItemVm, RoomAttentionVm } from "../../lib/domain/attentionQueue";

export const HOME_STATUS_LABELS = {
  decide: "等你拍板",
  review: "已完成",
  working: "正在处理",
  idle: "空闲",
} as const;

export type HomePlainStatusKind = keyof typeof HOME_STATUS_LABELS;
export type HomePlainStatusLabel = (typeof HOME_STATUS_LABELS)[HomePlainStatusKind];

export interface HomeRoomStatusVm {
  roomId: string;
  kind: HomePlainStatusKind;
  sourceKind: RoomAttentionVm["kind"];
  label: HomePlainStatusLabel;
  count: number;
}

export function homeRoomStatusFrom(attention: RoomAttentionVm): HomeRoomStatusVm {
  switch (attention.kind) {
    case "decide":
    case "blocked":
      return {
        roomId: attention.roomId,
        kind: "decide",
        sourceKind: attention.kind,
        label: HOME_STATUS_LABELS.decide,
        count: attention.count,
      };
    case "review":
      return {
        roomId: attention.roomId,
        kind: "review",
        sourceKind: attention.kind,
        label: HOME_STATUS_LABELS.review,
        count: attention.count,
      };
    case "working":
      return {
        roomId: attention.roomId,
        kind: "working",
        sourceKind: attention.kind,
        label: HOME_STATUS_LABELS.working,
        count: attention.count,
      };
    case "idle":
      return {
        roomId: attention.roomId,
        kind: "idle",
        sourceKind: attention.kind,
        label: HOME_STATUS_LABELS.idle,
        count: 0,
      };
  }
}

export function homePlainStatusRank(kind: HomePlainStatusKind): number {
  switch (kind) {
    case "decide": return 0;
    case "review": return 1;
    case "working": return 2;
    case "idle": return 3;
  }
}

export function formatHomeStatusBadge(status: Pick<HomeRoomStatusVm, "label" | "count" | "kind">): string {
  if (status.kind === "idle" || status.kind === "review") return status.label;
  const badge = clampCountBadge(status.count);
  return badge ? `${status.label} ${badge}` : status.label;
}

export function homeAttentionItemCopy(item: AttentionItemVm): { title: string; detail?: string } {
  const safeTitle = stripControlAndZeroWidth(item.title).trim();
  if (item.kind === "approval") {
    return {
      title: safeTitle.replace(/([A-Za-z0-9_.-])(想进入|想接入)/gu, "$1 $2"),
      detail: "通过邀请链接",
    };
  }
  if (item.kind === "blocked") {
    return {
      title: safeTitle
        .replace(/卡住了\s*$/u, "需要你拍板")
        .replace(/里的([A-Za-z0-9])/gu, "里的 $1")
        .replace(/([A-Za-z0-9_.-])(需要你拍板)$/u, "$1 $2"),
      detail: "它停下来了，需要你给个说法",
    };
  }
  return { title: safeTitle, detail: "做完了，等你确认" };
}
