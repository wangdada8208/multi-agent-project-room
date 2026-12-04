import { XMTP_UNLOCK_STEPS, type XmtpUnlockProgressStage } from "../../lib/xmtpModulePrewarm";

const STEPS = XMTP_UNLOCK_STEPS;
const SLOW_GUIDANCE: Record<XmtpUnlockProgressStage, string> = {
  opening: "这台设备还在打开房间锁。可以重试或取消返回。",
  connecting: "正在连接私密房间。网络有点慢；可以重试或取消返回。",
  syncing: "正在同步历史消息。网络有点慢；已经保存在这台设备的内容不会丢。可以重试或取消返回。",
  ready: "正在做最后准备。可以重试或取消返回。",
};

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
  return (
    <div className="first-unlock-progress">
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
        <p className="unlock-progress-count">第 {stepNumber} 步，共 {STEPS.length} 步</p>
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
      {slow && <p className="unlock-help">{SLOW_GUIDANCE[stage]}</p>}
    </div>
  );
}
