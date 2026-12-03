import type { AttentionItemVm, RoomAttentionVm } from "../../lib/domain/attentionQueue";
import type { HomeStatusSummary } from "../../lib/domain/homeStatus";

export const HOME_STATUS_LABELS = {
  decide: "等你拍板",
  review: "等你验收",
  working: "干活中",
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

export function homeAttentionItemStatus(item: AttentionItemVm): {
  kind: "decide" | "review";
  label: typeof HOME_STATUS_LABELS.decide | typeof HOME_STATUS_LABELS.review;
} {
  return item.kind === "needsReview"
    ? { kind: "review", label: HOME_STATUS_LABELS.review }
    : { kind: "decide", label: HOME_STATUS_LABELS.decide };
}

export function homeAttentionItemCopy(item: AttentionItemVm): { title: string; detail?: string } {
  if (item.kind === "approval") {
    return {
      title: item.title.replace(/([A-Za-z0-9_.-])(想进入|想接入)/gu, "$1 $2"),
      detail: "通过邀请链接",
    };
  }
  if (item.kind === "blocked") {
    return {
      title: item.title
        .replace(/卡住了\s*$/u, "需要你拍板")
        .replace(/里的([A-Za-z0-9])/gu, "里的 $1")
        .replace(/([A-Za-z0-9_.-])(需要你拍板)$/u, "$1 $2"),
      detail: "它停下来了，需要你给个说法",
    };
  }
  return { title: item.title, detail: "做完了，等你确认" };
}

export function homeWaitingDetail(summary: HomeStatusSummary): string {
  const decideCount = summary.pendingApprovals
    + summary.blockedAssistantCount
    + summary.pausedAssistantCount
    + summary.issueEventCount;
  const parts = [
    decideCount > 0 ? `${decideCount} 件等你拍板` : "",
    summary.needsReviewCount > 0 ? `${summary.needsReviewCount} 项等你验收` : "",
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : "现在没有等你处理的事";
}

export function homeAssistantsDetail(summary: HomeStatusSummary): string {
  const parts = [
    summary.workingAssistantCount > 0 ? `${summary.workingAssistantCount} 位干活中` : "",
    summary.blockedAssistantCount > 0 ? `${summary.blockedAssistantCount} 位等你拍板` : "",
    summary.needsReviewCount > 0 ? `${summary.needsReviewCount} 项等你验收` : "",
  ].filter(Boolean);
  if (parts.length > 0) return parts.join(" · ");
  if (summary.assistantCount === 0) return "还没有助手接入";
  if (summary.activeAssistantCount > 0) return "接入的助手现在空闲";
  return "助手已接入，还没有开始干活";
}
