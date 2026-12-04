import "../ui/glisseCompat";
import { Glass } from "glisse";
import { RotateCcw } from "lucide-react";
import { m } from "motion/react";
import { SPRING_SNAPPY } from "../motion";
import { Button } from "../ui/Button";
import {
  triageBatchButtonLabel,
  triageUndoMessage,
  type TriageBatchAction,
} from "../../lib/domain/triageActions";
import "./HomeAttention.css";

export interface SnoozeUndoState {
  batchId: string;
  action: TriageBatchAction;
  count: number;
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
  onUndo,
  onBatchAction,
  onExitSelection,
}: {
  undo: SnoozeUndoState | null;
  selection?: HomeTriageSelectionState | null;
  onUndo: () => void;
  onBatchAction?: (action: TriageBatchAction) => void;
  onExitSelection?: () => void;
}) {
  if (!undo && !selection) return null;
  return (
    <m.div
      className="wb-home-snooze-undo wb-home-triage-dock"
      role="region"
      aria-label="批量处理与撤销"
      initial={{ opacity: 0, y: 14, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={SPRING_SNAPPY}
    >
      <Glass variant="regular" className="wb-home-snooze-undo__glass" aria-hidden="true" />
      {undo && (
        <div className="wb-home-triage-dock__undo">
          <span role="status">{triageUndoMessage(undo.action, undo.count)}</span>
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
    </m.div>
  );
}
