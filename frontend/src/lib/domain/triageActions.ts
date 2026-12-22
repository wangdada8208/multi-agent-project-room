import type { AttentionDecision, AttentionItemVm } from "./attentionQueue";
import {
  clampNonNegativeInt,
  dedupePreservingOrder,
} from "../../domain/e2eeStorageAndTriageInvariants";

export const TRIAGE_UNDO_WINDOW_MS = 5000;

export type TriageBatchAction = AttentionDecision | "snooze";

export interface TriageSelectionSummary {
  selectedCount: number;
  approvalCount: number;
  deferrableCount: number;
}

export type TriageBatchPlan =
  | { kind: "empty"; action: TriageBatchAction; selectedCount: number; skippedCount: number }
  | { kind: "ready"; action: TriageBatchAction; items: AttentionItemVm[]; selectedCount: number; skippedCount: number };

export function triageActionSupportsItem(action: TriageBatchAction, item: AttentionItemVm): boolean {
  if (action === "snooze") return item.kind !== "approval";
  return item.kind === "approval";
}

export function toggleTriageSelection(selectedIds: readonly string[], itemId: string): string[] {
  selectedIds = dedupePreservingOrder(selectedIds);
  if (selectedIds.includes(itemId)) return selectedIds.filter((id) => id !== itemId);
  return [...selectedIds, itemId];
}

export function orderedTriageSelection(
  items: readonly AttentionItemVm[],
  selectedIds: readonly string[],
): AttentionItemVm[] {
  const wanted = new Set(selectedIds);
  return items.filter((item) => wanted.has(item.id));
}

export function pruneTriageSelection(
  items: readonly AttentionItemVm[],
  selectedIds: readonly string[],
): string[] {
  return orderedTriageSelection(items, selectedIds).map((item) => item.id);
}

export function summarizeTriageSelection(
  items: readonly AttentionItemVm[],
  selectedIds: readonly string[],
): TriageSelectionSummary {
  const selected = orderedTriageSelection(items, selectedIds);
  return {
    selectedCount: selected.length,
    approvalCount: selected.filter((item) => item.kind === "approval").length,
    deferrableCount: selected.filter((item) => item.kind !== "approval").length,
  };
}

export function planTriageBatch(
  items: readonly AttentionItemVm[],
  selectedIds: readonly string[],
  action: TriageBatchAction,
): TriageBatchPlan {
  const selected = orderedTriageSelection(items, selectedIds);
  const eligible = selected.filter((item) => triageActionSupportsItem(action, item));
  const skippedCount = selected.length - eligible.length;
  if (eligible.length === 0) {
    return { kind: "empty", action, selectedCount: selected.length, skippedCount };
  }
  return { kind: "ready", action, items: eligible, selectedCount: selected.length, skippedCount };
}

export function triageSelectionBreakdown(summary: TriageSelectionSummary): string {
  if (summary.selectedCount === 0) return "尚未选择";
  const parts: string[] = [];
  if (summary.approvalCount > 0) parts.push(`${summary.approvalCount} 条可拍板`);
  if (summary.deferrableCount > 0) parts.push(`${summary.deferrableCount} 条可稍后`);
  return parts.join(" · ");
}

export function triageSelectionConsequence(summary: TriageSelectionSummary): string {
  if (summary.selectedCount === 0) {
    return "勾选多条后，可以一次同意、拒绝或稍后。";
  }
  if (summary.approvalCount > 0 && summary.deferrableCount > 0) {
    return `同意或拒绝只作用于 ${summary.approvalCount} 条申请；稍后只作用于 ${summary.deferrableCount} 条提醒。5 秒内可撤销。`;
  }
  if (summary.approvalCount > 0) {
    return "同意后对方才能进房；拒绝后这次申请不会通过。5 秒内可撤销。";
  }
  return "稍后会先从首页收起，约 30 分钟后回来。5 秒内可撤销。";
}

export function triageBatchButtonLabel(action: TriageBatchAction, count: number): string {
  count = clampNonNegativeInt(count);
  const noun = count > 0 ? ` ${count} 条` : "";
  if (action === "approve") return `同意${noun}`;
  if (action === "deny") return `拒绝${noun}`;
  return `稍后${noun}`;
}

export function triageUndoMessage(action: TriageBatchAction, count: number): string {
  const safeCount = clampNonNegativeInt(count);
  if (action === "snooze") {
    return safeCount === 1
      ? "已暂缓这项提醒 · 5 秒内可撤销"
      : `已暂缓 ${safeCount} 条提醒 · 5 秒内可撤销`;
  }
  const decision = action === "approve" ? "同意" : "拒绝";
  return safeCount === 1
    ? `已选好「${decision}」· 5 秒内可撤销`
    : `已选好「${decision}」· 将处理 ${safeCount} 条 · 5 秒内可撤销`;
}
