import { XMTP_UNLOCK_STEPS, type XmtpUnlockProgressStage } from "../../lib/xmtpModulePrewarm";
import { describeFirstUnlockStage } from "../../lib/domain/workstreamOnboardingFlow";
import { describeUnlockMilestone } from "../../domain/roomWorkstreamAndAttachmentUx";

const STEPS = XMTP_UNLOCK_STEPS;

export function firstUnlockStepIndex(stage: XmtpUnlockProgressStage): number {
  return STEPS.findIndex((step) => step.id === stage);
}

export function FirstUnlockProgress({ stage, slow }: {
  stage: XmtpUnlockProgressStage;
  slow?: boolean;
}) {
  const activeIndex = firstUnlockStepIndex(stage);
  const stepNumber = activeIndex + 1;
  const currentLabel = STEPS.find((step) => step.id === stage)?.label ?? "";
  const detail = describeFirstUnlockStage(stage, slow);
  const milestone = describeUnlockMilestone(stage, { slow });
  return (
    <div
      className="first-unlock-progress"
      data-stage={stage}
      data-percent={detail.percent}
      data-retryable={String(milestone.retryable)}
      data-calm-note={milestone.calmNote}
    >
      <div className="unlock-progress-heading">
        <div
          className={`unlock-progress-meter unlock-progress-meter--step-${stepNumber}`}
          role="progressbar"
          aria-label="进入私密房间进度"
          aria-valuemin={1}
          aria-valuemax={STEPS.length}
          aria-valuenow={stepNumber}
          aria-valuetext={`正在进行第 ${stepNumber} 步，共 ${STEPS.length} 步：${currentLabel}`}
        >
          <span />
        </div>
        <p className="unlock-progress-count">第 {stepNumber} 步，共 {STEPS.length} 步 · {detail.percent}%</p>
      </div>
      <ol className="unlock-progress" aria-live="polite" aria-label="进入私密房间进度">
        {STEPS.map((step, index) => {
          const current = index === activeIndex;
          const done = index < activeIndex;
          return (
            <li
              key={step.id}
              aria-current={current ? "step" : undefined}
              className={done ? "unlock-progress__done" : current ? "unlock-progress__current" : undefined}
            >
              {done ? "✓ " : current ? "● " : "○ "}{step.label}
            </li>
          );
        })}
      </ol>
      <p className={slow ? "unlock-help" : "unlock-progress-count"} role={slow ? "status" : undefined}>
        {slow ? detail.slowGuidance : `${detail.headline}。${detail.activeGuidance}`}
      </p>
    </div>
  );
}
