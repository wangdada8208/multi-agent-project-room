import "../ui/glisseCompat";
import { RotateCcw } from "lucide-react";
import { Button } from "../ui/Button";
import {
  triageBatchButtonLabel,
  triageUndoMessage,
  type TriageBatchAction,
} from "../../lib/domain/triageActions";
import { computeUndoWindowState, formatUndoRemainingLabel } from "../../lib/domain/homeAttentionTriage";
import "./HomeAttention.css";

export interface SnoozeUndoState {
  batchId: string;
  action: TriageBatchAction;
  count: number;
  startedAtMs?: number;
}

export interface HomeTriageSelectionState {
  selectedCount: number;
  approvalCount: number;
  deferrableCount: number;
  breakdown: string;
  consequence: string;
}

export function HomeSnoozeUndoBar({
  undo,
  selection = null,
  nowMs,
  onUndo,
  onBatchAction,
  onExitSelection,
}: {
  undo: SnoozeUndoState | null;
  selection?: HomeTriageSelectionState | null;
  nowMs?: number;
  onUndo: () => void;
  onBatchAction?: (action: TriageBatchAction) => void;
  onExitSelection?: () => void;
}) {
  if (!undo && !selection) return null;
  const countdown = undo && typeof undo.startedAtMs === "number" && typeof nowMs === "number"
    ? computeUndoWindowState(undo.startedAtMs, nowMs)
    : null;
  return (
    <div
      className="wb-home-snooze-undo wb-home-triage-dock"
      role="region"
      aria-label="批量处理与撤销"
      data-undo-action={undo?.action}
    >
      {undo && (
        <div className="wb-home-triage-dock__undo">
          <span role="status">{triageUndoMessage(undo.action, undo.count)}</span>
          {countdown && (
            <span className="wb-home-snooze-undo__countdown" aria-hidden="true">
              {formatUndoRemainingLabel(countdown.remainingSeconds)}
            </span>
          )}
          <Button variant="ghost" size="sm" onClick={onUndo}>
            <RotateCcw size={14} strokeWidth={1.9} aria-hidden="true" />
            撤销
          </Button>
        </div>
      )}
      {selection && (
        <div className="wb-home-triage-dock__selection">
          <div className="wb-home-triage-dock__copy">
            <strong>已选 {selection.selectedCount} 条</strong>
            <span>{selection.breakdown}</span>
            <small>{selection.consequence}</small>
          </div>
          <div className="wb-home-triage-dock__actions">
            <Button
              variant="ghost"
              size="sm"
              disabled={selection.deferrableCount === 0}
              onClick={() => onBatchAction?.("snooze")}
            >
              {triageBatchButtonLabel("snooze", selection.deferrableCount)}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={selection.approvalCount === 0}
              onClick={() => onBatchAction?.("deny")}
            >
              {triageBatchButtonLabel("deny", selection.approvalCount)}
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={selection.approvalCount === 0}
              onClick={() => onBatchAction?.("approve")}
            >
              {triageBatchButtonLabel("approve", selection.approvalCount)}
            </Button>
            <Button variant="ghost" size="sm" onClick={onExitSelection}>
              退出
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
