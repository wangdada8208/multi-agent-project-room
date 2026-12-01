import "../ui/glisseCompat";
import { Glass } from "glisse";
import { RotateCcw } from "lucide-react";
import { Button } from "../ui/Button";
import "./HomeAttention.css";

export interface SnoozeUndoState {
  itemId: string;
}

export function HomeSnoozeUndoBar({
  undo,
  onUndo,
}: {
  undo: SnoozeUndoState | null;
  onUndo: () => void;
}) {
  if (!undo) return null;
  return (
    <div className="wb-home-snooze-undo" role="status">
      <Glass variant="regular" className="wb-home-snooze-undo__glass" aria-hidden="true" />
      <span>已暂缓这项提醒</span>
      <Button variant="ghost" size="sm" onClick={onUndo}>
        <RotateCcw size={14} strokeWidth={1.9} aria-hidden="true" />
        撤销
      </Button>
    </div>
  );
}
