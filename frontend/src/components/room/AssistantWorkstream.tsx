import { ChevronDown, ChevronRight } from "lucide-react";
import { StatusDot, type StatusKind } from "../ui/StatusDot";
import {
  assistantWorkstreamLaneView,
  rhythmStripLanes,
  workstreamOverviewText,
  type AssistantWorkstream as AssistantWorkstreamRow,
} from "../../lib/domain/assistantWorkstream";
import {
  formatElapsedDurationMs,
  normalizeWorkstreamStepStage,
  workstreamStageMeta,
} from "../../lib/domain/workstreamOnboardingFlow";
import { summarizeWorkstreamBreadcrumb } from "../../domain/roomWorkstreamAndAttachmentUx";
import "./AssistantWorkstream.css";
import { StalledRecoveryCard } from "./StalledRecoveryCard";

const workstreamStatus = {
  blocked: "attention",
  review: "done",
  working: "working",
  idle: "idle",
} satisfies Record<AssistantWorkstreamRow["workState"], StatusKind>;

const MAX_VISIBLE_LANES = 3;

export function AssistantWorkstream({ lanes, onOpenLane, onAskLane, nowMs, onStalledAction }: {
  lanes: readonly AssistantWorkstreamRow[];
  onOpenLane: (lane: AssistantWorkstreamRow) => void;
  onAskLane?: (lane: AssistantWorkstreamRow) => void;
  nowMs?: number;
  onStalledAction?: (lane: AssistantWorkstreamRow, action: "continue" | "retry" | "switch" | "answer" | "later") => void;
}) {
  const activeLanes = rhythmStripLanes(lanes);
  if (activeLanes.length === 0) return null;
  const visible = activeLanes.slice(0, MAX_VISIBLE_LANES);
  const hidden = activeLanes.slice(MAX_VISIBLE_LANES);

  return <section className="wb-assistant-workstream" aria-label="助手进度">
    <details className="wb-assistant-workstream__content" open>
      <summary className="wb-assistant-workstream__head">
        <strong>助手进度</strong>
        <span>{workstreamOverviewText(activeLanes)}</span>
        <ChevronDown size={16} aria-hidden />
      </summary>
      <div className="wb-assistant-workstream__lanes">
        {visible.map((lane) => {
          const view = assistantWorkstreamLaneView(lane, nowMs);
          const stage = normalizeWorkstreamStepStage({ workState: lane.workState, phaseCode: lane.phaseCode });
          const stageMeta = workstreamStageMeta(stage);
          const elapsedMs = lane.updatedAt && nowMs !== undefined ? nowMs - Date.parse(lane.updatedAt) : Number.NaN;
          const elapsedLabel = Number.isFinite(elapsedMs) && elapsedMs >= 0 ? formatElapsedDurationMs(elapsedMs) : null;
          const breadcrumb = summarizeWorkstreamBreadcrumb({
            seatName: view.seatName,
            workState: lane.workState,
            phaseCode: lane.phaseCode,
            currentAction: view.currentActionText,
            blockerHint: lane.blockerHint,
            elapsedMs,
          });
          const directive = view.blockedHelpText ?? `下一步：${view.nextStepText}`;
          const canAsk = lane.workState === "blocked" || lane.workState === "working";
          const ctaLabel = canAsk && onAskLane ? "去问一句" : view.ctaLabel;
          const ariaLabel = [
            `${view.seatName}，${view.stateLabel}`,
            stageMeta.label !== view.stateLabel && stageMeta.label,
            view.phaseLabel !== view.stateLabel && view.phaseLabel,
            breadcrumb.reversibility.label !== view.stateLabel && breadcrumb.reversibility.label,
            `正在做：${view.currentActionText}`,
            directive,
            view.relativeUpdatedAt,
            view.collapsedText,
            ctaLabel,
          ].filter(Boolean).join("，");
          return <button key={lane.seatId} type="button"
            className={`pd-logrow wb-assistant-workstream__lane wb-assistant-workstream__lane--${lane.workState}`}
            data-state={lane.workState} data-stage={stage} data-reversibility={breadcrumb.reversibility.level} data-importance={view.importance} data-assistant-seat-id={lane.seatId}
            aria-label={ariaLabel}
            onClick={() => canAsk && onAskLane ? onAskLane(lane) : onOpenLane(lane)}>
            <span className="wb-assistant-workstream__topline">
              <StatusDot kind={workstreamStatus[lane.workState]} />
              <strong className="wb-assistant-workstream__name">{view.seatName}</strong>
              <span className="wb-assistant-workstream__state">{view.stateLabel}</span>
              {breadcrumb.reversibility.label !== view.stateLabel && (
                <span className={`wb-assistant-workstream__trust wb-assistant-workstream__trust--${breadcrumb.reversibility.tone}`}>
                  {breadcrumb.reversibility.label}
                </span>
              )}
            </span>
            <span className="wb-assistant-workstream__action">正在做：{view.currentActionText}</span>
            <span className="wb-assistant-workstream__nextline">
              <span className="wb-assistant-workstream__directive">{directive}</span>
              {view.collapsedText && <span className="wb-assistant-workstream__collapsed">{view.collapsedText}</span>}
            </span>
            <span className="wb-assistant-workstream__footer">
              <span className="wb-assistant-workstream__time">
                {view.phaseLabel !== view.stateLabel && `${view.phaseLabel} · `}{view.relativeUpdatedAt}
                {elapsedLabel ? ` · 已 ${elapsedLabel}` : ""}
              </span>
              <span className="wb-assistant-workstream__cta">{ctaLabel}<ChevronRight size={14} aria-hidden /></span>
            </span>
          </button>;
        })}
      </div>
      {onStalledAction && visible.filter((l) => l.workState === "blocked").map((lane) => (
        <StalledRecoveryCard key={`stalled-${lane.seatId}`} lane={lane}
          onContinue={() => onStalledAction(lane, "continue")}
          onRetry={() => onStalledAction(lane, "retry")}
          onSwitch={() => onStalledAction(lane, "switch")}
          onAnswer={() => onStalledAction(lane, "answer")}
          onLater={() => onStalledAction(lane, "later")} />
      ))}
      {hidden.length > 0 && <button type="button" className="wb-assistant-workstream__more"
        aria-label={`还有 ${hidden.length} 位助手，打开进度总览`}
        onClick={() => onOpenLane(hidden[0] ?? activeLanes[0])}>
        还有 {hidden.length} 位
      </button>}
    </details>
  </section>;
}
