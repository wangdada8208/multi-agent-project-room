import { StatusDot, type StatusKind } from "../ui/StatusDot";
import { TextShimmer } from "../ui/TextShimmer";
import {
  assistantWorkstreamLaneView,
  rhythmStripLanes,
  workstreamOverviewText,
  type AssistantWorkstream as AssistantWorkstreamRow,
} from "../../lib/domain/assistantWorkstream";
import "./AssistantWorkstream.css";
import { StalledRecoveryCard } from "./StalledRecoveryCard";

const workstreamStatus = {
  blocked: "attention",
  review: "attention",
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
    <div className="wb-assistant-workstream__content">
      <header className="wb-assistant-workstream__head">
        <span className="wb-assistant-workstream__eyebrow">助手进度</span>
        <strong>{workstreamOverviewText(activeLanes)}</strong>
      </header>
      <div className="wb-assistant-workstream__lanes">
        {visible.map((lane) => {
          const view = assistantWorkstreamLaneView(lane, nowMs);
          const directive = view.blockedHelpText ?? `下一步：${view.nextStepText}`;
          const canAsk = lane.workState === "blocked" || lane.workState === "working";
          const ctaLabel = canAsk ? "去问一句" : view.ctaLabel;
          const ariaLabel = [
            `${view.seatName}，${view.stateLabel}`,
            `正在做：${view.currentActionText}`,
            directive,
            view.relativeUpdatedAt,
            view.collapsedText,
            ctaLabel,
          ].filter(Boolean).join("，");
          return <button key={lane.seatId} type="button"
            className={`pd-logrow wb-assistant-workstream__lane wb-assistant-workstream__lane--${lane.workState}`}
            data-state={lane.workState} data-importance={view.importance} data-assistant-seat-id={lane.seatId}
            aria-label={ariaLabel}
            onClick={() => canAsk && onAskLane ? onAskLane(lane) : onOpenLane(lane)}>
            <span className="wb-assistant-workstream__topline">
              <StatusDot kind={workstreamStatus[lane.workState]} />
              <strong className="wb-assistant-workstream__name">{view.seatName}</strong>
              <span className="wb-assistant-workstream__state"><TextShimmer text={view.stateLabel} active={lane.workState === "working"} /></span>
              {view.phaseLabel !== view.stateLabel && <span className="wb-assistant-workstream__phase">{view.phaseLabel}</span>}
              <span className="wb-assistant-workstream__time">{view.relativeUpdatedAt}</span>
            </span>
            <span className="wb-assistant-workstream__action">正在做：{view.currentActionText}</span>
            <span className="wb-assistant-workstream__nextline">
              <span className="wb-assistant-workstream__directive">{directive}</span>
              {view.collapsedText && <span className="wb-assistant-workstream__collapsed">{view.collapsedText}</span>}
              <span className="wb-assistant-workstream__cta">{ctaLabel} ›</span>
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
        aria-label={`还有 ${hidden.length} 位助手，打开现在概览`}
        onClick={() => onOpenLane(hidden[0] ?? activeLanes[0])}>
        还有 {hidden.length} 位
      </button>}
    </div>
  </section>;
}
