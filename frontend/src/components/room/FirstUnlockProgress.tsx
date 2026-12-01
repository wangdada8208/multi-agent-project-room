import type { XmtpUnlockProgressStage } from "../../lib/xmtpUnlockSession";

const STEPS: Array<{ id: XmtpUnlockProgressStage; label: string }> = [
  { id: "opening", label: "打开本地锁" },
  { id: "connecting", label: "连接私密房间" },
  { id: "syncing", label: "同步历史消息" },
  { id: "ready", label: "准备就绪，可以发消息" },
];

export function firstUnlockStepIndex(stage: XmtpUnlockProgressStage): number {
  return STEPS.findIndex((step) => step.id === stage);
}

export function FirstUnlockProgress({ stage, slow }: {
  stage: XmtpUnlockProgressStage;
  slow?: boolean;
}) {
  const activeIndex = firstUnlockStepIndex(stage);
  return (
    <div className="first-unlock-progress">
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
      {slow && <p className="unlock-help">网络有点慢。还在继续努力；如果一直没有完成，可以重试或取消返回。</p>}
    </div>
  );
}
