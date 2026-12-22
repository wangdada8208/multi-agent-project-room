import { useEffect, useRef } from "react";
import { XCircle } from "lucide-react";
import type { AssistantWorkstream as WorkstreamLane } from "../../lib/domain/assistantWorkstream";
import { assistantWorkstreamLaneView } from "../../lib/domain/assistantWorkstream";
import { classifyStallRecovery } from "../../lib/domain/messageStreamPresence";
import { buildStalledRecoverySummary } from "../../domain/roomStreamAndCreationUx";
import { Button } from "../ui/Button";
import "./StalledRecoveryCard.css";

export type StalledAction = "continue" | "retry" | "switch" | "answer" | "later";

/**
 * 停滞恢复卡（P0-6 · Devin/Codex）：最后动作 · 停在哪 · 五动作就地完成。
 * 五钮均只预填/就地（继续/重试=预填并聚焦、换助手=@预填、在这回答=内嵌跟进卡、先放一放=snooze 回调），绝不自动发送。
 */
export function StalledRecoveryCard({ lane, error, elapsedMs, onContinue, onRetry, onSwitch, onAnswer, onLater }: {
  lane: WorkstreamLane;
  error?: string;
  elapsedMs?: number;
  onContinue?: (lane: WorkstreamLane) => void;
  onRetry?: (lane: WorkstreamLane) => void;
  onSwitch?: (lane: WorkstreamLane) => void;
  onAnswer?: (lane: WorkstreamLane) => void;
  onLater?: (lane: WorkstreamLane) => void;
}) {
  const errorRef = useRef<HTMLParagraphElement>(null);
  const view = assistantWorkstreamLaneView(lane);
  const lastAction = view.currentActionText || "刚有了进展";
  const stuckAt = lane.blockerHint ?? view.nextStepText ?? "等你给个说法";
  const advice = classifyStallRecovery(elapsedMs ?? 0, lane.blockerHint);
  const recovery = buildStalledRecoverySummary(elapsedMs ?? 0, lane.blockerHint, Boolean(error));

  useEffect(() => {
    const el = errorRef.current;
    if (!error || !el) return;
    el.classList.remove("is-shaking");
    void el.offsetWidth;
    el.classList.add("is-shaking");
    const timer = window.setTimeout(() => {
      el.classList.remove("is-shaking");
    }, 420);
    return () => window.clearTimeout(timer);
  }, [error]);
  return (
    <section className={`wb-stalled wb-stalled--${advice.severity}`} aria-label={`${view.seatName}停滞恢复`} data-wait-label={recovery.waitLabel}>
      <p className="wb-stalled__headline" data-tone={advice.tone} title={recovery.reassurance}>
        <strong>{advice.headline}</strong>
        <span>{advice.suggestion}</span>
      </p>
      <dl className="wb-stalled__facts">
        <div>
          <dt>最后动作</dt>
          <dd>{lastAction}</dd>
        </div>
        <div>
          <dt>停在哪</dt>
          <dd>{stuckAt}</dd>
        </div>
      </dl>
      {error ? (
        <p ref={errorRef} className="wb-stalled__error is-error" role="alert">
          <XCircle size={15} aria-hidden="true" />
          <span>{error} 下一步：{recovery.nextHint}</span>
        </p>
      ) : null}
      <div className="wb-stalled__actions">
        <div className="wb-stalled__actions-primary">
          <Button variant={advice.primaryAction === "continue" ? "primary" : "secondary"} size="sm" onClick={() => onContinue?.(lane)}>继续</Button>
          <Button variant={advice.primaryAction === "retry" ? "primary" : "secondary"} size="sm" onClick={() => onRetry?.(lane)}>重试这一步</Button>
          <Button variant={advice.primaryAction === "switch" ? "primary" : "secondary"} size="sm" onClick={() => onSwitch?.(lane)}>换一位助手</Button>
        </div>
        <div className="wb-stalled__actions-secondary">
          <Button variant="secondary" size="sm" onClick={() => onAnswer?.(lane)}>在这回答</Button>
          <Button variant="ghost" size="sm" onClick={() => onLater?.(lane)}>先放一放</Button>
        </div>
      </div>
    </section>
  );
}
