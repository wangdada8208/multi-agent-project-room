import type { HomePendingRedemption } from "../api";
import type { ApprovalCenterItem } from "../../hooks/useApprovalCenter";
import {
  createAttentionSnooze,
  type AttentionItemVm,
  type AttentionSnoozeRecord,
} from "./attentionQueue";
import {
  clampNonNegativeInt,
  isDangerousPrototypeKey,
  safeRecordLookup,
  safeStringField,
} from "../../domain/coreDomainAndClientGuards";

export const COMMAND_PALETTE_LATER_STORAGE_KEY = "mapr-command-palette-later-v1";
export const COMMAND_PALETTE_LATER_UNDO_MS = 5000;

export type CommandPaletteBatchAction = "approve" | "reject" | "later";

export interface CommandPaletteBatch {
  id: string;
  action: CommandPaletteBatchAction;
  itemIds: readonly string[];
  undoableUntilMs: number | null;
}

export interface CommandPaletteBatchCounts {
  processed: number;
  failed: number;
  undoable: number;
  inProgress: number;
}

export interface CommandPaletteDecisionEntryLike {
  status: "undo" | "submitting" | "succeeded";
}

export interface CommandPaletteFooterHint {
  key: string;
  label: string;
}

export interface CommandPaletteFooterModel {
  hints: CommandPaletteFooterHint[];
  consequence: string | null;
}

export type CommandPaletteFooterSubject =
  | { kind: "approval" }
  | { kind: "attention" }
  | { kind: "navigation" };

function cleanIdentityText(value: unknown): string | null {
  return safeStringField(value);
}

export function approvalCenterItemFromHomeRedemption(
  row: HomePendingRedemption,
  roomId: string,
): ApprovalCenterItem | null {
  const kind = row.kind === "human" ? "human" : row.kind === "agent" ? "agent" : null;
  if (!kind || row.status !== "pending") return null;
  const displayName = cleanIdentityText(row.redeemer_display_name)
    ?? cleanIdentityText(row.redeemer_username)
    ?? (kind === "agent" ? "智能助手" : "协作者");
  const username = kind === "human" ? cleanIdentityText(row.redeemer_username) : null;
  return {
    id: row.id,
    roomId,
    kind,
    displayName,
    username,
    actionLabel: kind === "agent" ? "申请接入助手" : "想加入房间",
    createdAt: row.created_at,
    redemption: {
      ...row,
      token: "",
    },
  };
}

export function approvalCenterItemForAttention(
  item: Extract<AttentionItemVm, { kind: "approval" }>,
  pendingRedemptions: readonly HomePendingRedemption[],
): ApprovalCenterItem | null {
  const row = pendingRedemptions.find((candidate) => candidate.id === item.redemptionId);
  return row ? approvalCenterItemFromHomeRedemption(row, item.roomId) : null;
}

export function createCommandPaletteLaterRecord(
  item: AttentionItemVm,
  nowMs: number,
): AttentionSnoozeRecord | null {
  return createAttentionSnooze(item, nowMs);
}

function countOneBatch(
  batch: CommandPaletteBatch,
  ownedItemIds: ReadonlySet<string>,
  decisionEntries: Readonly<Record<string, CommandPaletteDecisionEntryLike | undefined>>,
  decisionErrors: Readonly<Record<string, string | undefined>>,
  nowMs: number,
): CommandPaletteBatchCounts {
  const counts: CommandPaletteBatchCounts = { processed: 0, failed: 0, undoable: 0, inProgress: 0 };
  for (const itemId of new Set(batch.itemIds)) {
    if (!ownedItemIds.has(itemId)) continue;
    if (batch.action === "later") {
      if (batch.undoableUntilMs !== null && nowMs < batch.undoableUntilMs) counts.undoable += 1;
      else counts.processed += 1;
      continue;
    }
    if (isDangerousPrototypeKey(itemId) || (itemId in decisionErrors && !safeRecordLookup(decisionErrors, itemId))) {
      const entry = safeRecordLookup(decisionEntries, itemId);
      if (entry?.status === "undo") counts.undoable += 1;
      else if (entry?.status === "submitting") counts.inProgress += 1;
      else if (entry?.status === "succeeded") counts.processed += 1;
      else if (batch.undoableUntilMs !== null && nowMs < batch.undoableUntilMs) counts.undoable += 1;
      else counts.processed += 1;
      continue;
    }
    if (decisionErrors[itemId]) {
      counts.failed += 1;
      continue;
    }
    const entry = safeRecordLookup(decisionEntries, itemId);
    if (entry?.status === "undo") counts.undoable += 1;
    else if (entry?.status === "submitting") counts.inProgress += 1;
    else if (entry?.status === "succeeded") counts.processed += 1;
    else if (batch.undoableUntilMs !== null && nowMs < batch.undoableUntilMs) counts.undoable += 1;
    else counts.processed += 1;
  }
  return counts;
}

function latestBatchOwnership(batches: readonly CommandPaletteBatch[]): ReadonlyMap<string, string> {
  const ownerByItemId = new Map<string, string>();
  for (const batch of batches) {
    for (const itemId of new Set(batch.itemIds)) ownerByItemId.set(itemId, batch.id);
  }
  return ownerByItemId;
}

export function summarizeCommandPaletteBatches(
  batches: readonly CommandPaletteBatch[],
  decisionEntries: Readonly<Record<string, CommandPaletteDecisionEntryLike | undefined>>,
  decisionErrors: Readonly<Record<string, string | undefined>>,
  nowMs: number,
): CommandPaletteBatchCounts {
  nowMs = Number.isFinite(nowMs) ? nowMs : 0;
  const ownerByItemId = latestBatchOwnership(batches);
  const total: CommandPaletteBatchCounts = { processed: 0, failed: 0, undoable: 0, inProgress: 0 };
  for (const batch of batches) {
    const ownedItemIds = new Set(
      batch.itemIds.filter((itemId) => ownerByItemId.get(itemId) === batch.id),
    );
    const counts = countOneBatch(batch, ownedItemIds, decisionEntries, decisionErrors, nowMs);
    total.processed += counts.processed;
    total.failed += counts.failed;
    total.undoable += counts.undoable;
    total.inProgress += counts.inProgress;
  }
  return total;
}

export function undoableCommandPaletteBatchIds(
  batches: readonly CommandPaletteBatch[],
  decisionEntries: Readonly<Record<string, CommandPaletteDecisionEntryLike | undefined>>,
  nowMs: number,
): string[] {
  nowMs = Number.isFinite(nowMs) ? nowMs : 0;
  return batches
    .filter((batch) => {
      const itemIds = new Set(batch.itemIds);
      if (batch.action === "later") {
        return batch.undoableUntilMs !== null && nowMs < batch.undoableUntilMs && itemIds.size > 0;
      }
      return [...itemIds].some((itemId) => {
        const entry = safeRecordLookup(decisionEntries, itemId);
        return entry?.status === "undo" || (!entry && batch.undoableUntilMs !== null && nowMs < batch.undoableUntilMs);
      });
    })
    .map((batch) => batch.id);
}

export function commandPaletteFooterModel({
  subject,
  selectedCount: rawSelectedCount,
  selectedApprovalCount: rawSelectedApprovalCount,
  selectedLaterCount: rawSelectedLaterCount,
  quickKeysAvailable,
}: {
  subject: CommandPaletteFooterSubject;
  selectedCount: number;
  selectedApprovalCount: number;
  selectedLaterCount: number;
  quickKeysAvailable: boolean;
}): CommandPaletteFooterModel {
  const selectedCount = clampNonNegativeInt(rawSelectedCount);
  const selectedApprovalCount = clampNonNegativeInt(rawSelectedApprovalCount);
  const selectedLaterCount = clampNonNegativeInt(rawSelectedLaterCount);
  const hints: CommandPaletteFooterHint[] = [{ key: "↑↓", label: "选择" }];
  let consequence: string | null = null;

  if (subject.kind === "approval" || selectedApprovalCount > 0) {
    const approvalCount = selectedApprovalCount > 0 ? selectedApprovalCount : 1;
    if (quickKeysAvailable) {
      hints.push(
        { key: "A", label: selectedApprovalCount > 0 ? `同意 ${approvalCount} 条` : "同意" },
        { key: "R", label: selectedApprovalCount > 0 ? `拒绝 ${approvalCount} 条` : "拒绝" },
      );
    }
    consequence = "同意或拒绝后，5 秒内可以撤销";
  }

  const activeItemCanWait = subject.kind === "attention";
  const laterCount = selectedLaterCount > 0 ? selectedLaterCount : activeItemCanWait ? 1 : 0;
  if (subject.kind !== "navigation") {
    if (quickKeysAvailable && laterCount > 0) {
      hints.push({ key: "S", label: selectedLaterCount > 0 ? `稍后 ${laterCount} 条` : "稍后" });
    }
    hints.push({ key: "*", label: selectedCount > 0 ? "调整多选" : "多选" });
    if (!consequence && laterCount > 0) consequence = "稍后会先从命令面板收起，Enter 可以打开详情";
  } else {
    consequence = null;
  }
  if (!quickKeysAvailable && subject.kind !== "navigation") {
    consequence = consequence
      ? `${consequence}；输入时字母先用于搜索，按方向键后可快速处理`
      : "输入时字母先用于搜索，按方向键后可快速处理";
  }

  hints.push(
    { key: "Enter", label: subject.kind === "navigation" ? "打开" : "打开详情" },
    { key: "Esc", label: "关闭" },
  );
  return { hints, consequence };
}
