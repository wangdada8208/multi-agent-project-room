import { useEffect, useState } from "react";
import { Check, CheckCircle2, Circle, ShieldCheck } from "lucide-react";
import {
  recoveryPassedDateLabel,
  resolveRecoveryDrillState,
  type RecoveryDrillStep,
} from "../lib/domain/roomHeaderTrust";
import { describeRecoveryDrillRhythm } from "../domain/roomWorkstreamAndAttachmentUx";
import { unencryptedMaterialForIdentity } from "../lib/secureLocalText";
import { Button } from "./ui/Button";
import { StepCheckIcon } from "./motion/StepCheckIcon";
import "./RecoveryDrill.css";

const RECOVERY_BADGE_PENDING = "就差一步";
const RECOVERY_SAVED_LABEL = "我已保存";
const RECOVERY_TRY_LABEL = "我试过了，能打开";
const RECOVERY_FAMILY_LABEL = "我告诉家人了";

export type RecoveryStep = RecoveryDrillStep;

export function recoveryStepAfterSaved(): RecoveryStep {
  return "try";
}

export function recoveryBadge(step: RecoveryStep, passedAtMs: number | null): string {
  if (step === "passed" && passedAtMs) return recoveryPassedDateLabel(passedAtMs);
  return RECOVERY_BADGE_PENDING;
}

/**
 * 恢复演练清单（P0-3 · 1Password / Wave 194C）：①写下来 → ②试一次 → ③告诉家人。
 * 状态机硬约束：未点「我已保存」不能进②，②未通过不能盖章。
 * 口令绝不在本组件输入框中出现，②通过走既有解锁路径在别处完成，这里只回填确认。
 */
export function RecoveryDrill({ identityAddress, passedAtMs, onPassedAtChange, onSaved, onTryPassed, onFamilyConfirmed }: {
  identityAddress?: string | null;
  passedAtMs: number | null;
  onPassedAtChange?: (atMs: number) => void;
  onSaved: () => void;
  onTryPassed: () => void;
  onFamilyConfirmed: () => void;
}) {
  const [saved, setSaved] = useState(false);
  const [persistedPassedAt, setPersistedPassedAt] = useState<number | null>(passedAtMs);
  const [tried, setTried] = useState(false);
  const [family, setFamily] = useState(false);

  useEffect(() => {
    if (!identityAddress) return;
    let cancelled = false;
    void (async () => {
      const material = await unencryptedMaterialForIdentity(identityAddress);
      const prefs = await import("../lib/localPrefs");
      const records = await prefs.getLocalPrefs({ roomId: "__settings__", identityAddress }, material);
      if (cancelled) return;
      const passed = records.find((record) => record.kind === "recovery");
      if (passed?.dueAt) {
        setPersistedPassedAt(passed.dueAt);
        onPassedAtChange?.(passed.dueAt);
      }
    })();
    return () => { cancelled = true; };
  }, [identityAddress]);

  const persistPassed = async () => {
    if (!identityAddress) { onFamilyConfirmed(); return; }
    const passedAt = Date.now();
    const material = await unencryptedMaterialForIdentity(identityAddress);
    const prefs = await import("../lib/localPrefs");
    const scope = { roomId: "__settings__", identityAddress };
    const existing = await prefs.getLocalPrefs(scope, material);
    const records: Awaited<ReturnType<(typeof prefs)["getLocalPrefs"]>> = [
      ...existing.filter((record) => record.kind !== "recovery"),
      { v: 1, kind: "recovery", roomId: "__settings__", dueAt: passedAt, at: passedAt },
    ];
    await prefs.putLocalPref(scope, material, records);
    setPersistedPassedAt(passedAt);
    onPassedAtChange?.(passedAt);
    onFamilyConfirmed();
  };

  const drill = resolveRecoveryDrillState({
    saved,
    tried,
    family,
    persistedPassedAt,
    passedAtMs,
  });
  const step: RecoveryStep = drill.step;
  const rhythm = describeRecoveryDrillRhythm({
    saved: drill.effectiveSaved,
    tried: drill.effectiveTried,
    family: drill.effectiveFamily,
    hasPassedRecord: drill.passed,
  });
  const badge = recoveryBadge(step === "passed" ? "passed" : "write", persistedPassedAt ?? passedAtMs ?? (step === "passed" ? Date.now() : null));

  function markSaved() {
    setSaved(true);
    onSaved();
  }

  function markTried() {
    if (!saved) return;
    setTried(true);
    onTryPassed();
  }

  function markFamily() {
    if (!tried) return;
    setFamily(true);
    void persistPassed();
  }

  const segments: readonly ("done" | "current" | "idle")[] = [
    drill.effectiveSaved ? "done" : "current",
    drill.effectiveTried ? "done" : drill.effectiveSaved ? "current" : "idle",
    drill.effectiveFamily ? "done" : drill.effectiveTried ? "current" : "idle",
  ];

  return (
    <section
      className="wb-recovery-drill pd-card"
      aria-labelledby="recovery-drill-title"
      data-step={drill.step}
      data-percent={rhythm.percent}
      data-progress-label={rhythm.progressLabel}
    >
      <div className="wb-recovery-drill__head">
        <div className="wb-recovery-drill__title-wrap">
          <span className={`wb-recovery-drill__shield${drill.passed ? " wb-recovery-drill__shield--passed" : ""}`} aria-hidden="true">
            <ShieldCheck size={16} strokeWidth={2} />
          </span>
          <div>
            <h3 id="recovery-drill-title">恢复演练清单</h3>
            <p className="wb-recovery-drill__subtitle">{rhythm.reassuranceLine}</p>
          </div>
        </div>
        <span className={`wb-recovery-drill__badge${drill.passed ? " wb-recovery-drill__badge--passed" : ""}`} role="status">
          {drill.passed ? <CheckCircle2 size={14} aria-hidden="true" /> : <Circle size={14} aria-hidden="true" />}
          {badge}
        </span>
      </div>

      <div className="wb-recovery-drill__progress" aria-hidden="true">
        {segments.map((state, index) => (
          <span key={index} className={`wb-recovery-drill__segment wb-recovery-drill__segment--${state}`} />
        ))}
      </div>

      <ol className="wb-recovery-drill__steps">
        <li data-state={drill.effectiveSaved ? "done" : "current"}>
          <span className="wb-recovery-drill__mark" aria-hidden="true">
            <StepCheckIcon done={drill.effectiveSaved} size={14} idleSlot="1" />
          </span>
          <div>
            <strong>① 写下来</strong>
            <p>把房间锁口令写在纸上，放在家里安全的地方。建议打印下面这一页备份，手机没电时纸还能用。</p>
            {!drill.effectiveSaved ? (
              <Button variant="secondary" size="sm" onClick={markSaved}>{RECOVERY_SAVED_LABEL}</Button>
            ) : (
              <p className="wb-recovery-drill__done-text" role="status"><Check size={14} aria-hidden="true" /> 已保存，可以进行下一步。</p>
            )}
          </div>
        </li>
        <li data-state={drill.effectiveTried ? "done" : drill.effectiveSaved ? "current" : "locked"} aria-disabled={!drill.effectiveSaved}>
          <span className="wb-recovery-drill__mark" aria-hidden="true">
            <StepCheckIcon done={drill.effectiveTried} size={14} idleSlot="2" />
          </span>
          <div>
            <strong>② {RECOVERY_TRY_LABEL}</strong>
            <p>在无痕（隐私）窗口里，用纸上的口令解锁任意一个房间。能打开就说明备份真的可用——口令请在解锁页面输入，不要在这里输入。</p>
            {!drill.effectiveTried ? (
              <Button variant="secondary" size="sm" disabled={!drill.effectiveSaved} onClick={markTried}>
                {drill.effectiveSaved ? "我已经用纸上口令解锁成功" : "先完成第 ① 步"}
              </Button>
            ) : (
              <p className="wb-recovery-drill__done-text" role="status"><Check size={14} aria-hidden="true" /> 已验证，备份可用。</p>
            )}
          </div>
        </li>
        <li data-state={drill.effectiveFamily ? "done" : drill.effectiveTried ? "current" : "locked"} aria-disabled={!drill.effectiveTried}>
          <span className="wb-recovery-drill__mark" aria-hidden="true">
            <StepCheckIcon done={drill.effectiveFamily} size={14} idleSlot="3" />
          </span>
          <div>
            <strong>③ {RECOVERY_FAMILY_LABEL}</strong>
            <p>告诉一位家人备份放在哪里、什么情况下可以拿出来用。不用把口令说给他们，自己知道位置就好。</p>
            {!drill.effectiveFamily ? (
              <Button variant="secondary" size="sm" disabled={!drill.effectiveTried} onClick={markFamily}>
                {drill.effectiveTried ? "我已经告诉家人了" : "先完成第 ② 步"}
              </Button>
            ) : (
              <p className="wb-recovery-drill__done-text" role="status"><Check size={14} aria-hidden="true" /> 已告知家人，演练完成。</p>
            )}
          </div>
        </li>
      </ol>
      {drill.passed && (
        <p className="wb-recovery-drill__passed" role="status">
          <CheckCircle2 size={16} aria-hidden="true" />
          演练通过。丢手机那天，照纸上的口令在新设备上重新设置就能继续，不用慌。
        </p>
      )}
    </section>
  );
}
