import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Eye, EyeOff, KeyRound, Lock, ShieldCheck } from "lucide-react";
import {
  hasEncryptedVault,
  LEGACY_STORAGE_KEY,
  rememberUnlockedXmtpKey,
  resetLocalXmtpIdentity,
  prewarmXmtpModule,
  unlockOrCreateInboxKey,
  xmtpIdentityErrorMessage,
} from "../lib/xmtpLocalIdentity";
import {
  isXmtpUnlockHandoff,
  type XmtpUnlockHandoff,
  type XmtpUnlockHandoffResult,
} from "../lib/xmtpUnlockSession";
import { Button } from "./ui/Button";

type UnlockStage = "unlocking" | "connecting" | "syncing";
type UnlockWorkState =
  | { kind: "idle" }
  | { kind: "working"; stage: UnlockStage; offerRecovery: boolean }
  | { kind: "failed"; stage: UnlockStage; message: string };

type UnlockHandoffWait =
  | { kind: "settled"; result: XmtpUnlockHandoffResult }
  | { kind: "timeout" };

const RESET_CONFIRMATION_WORD = "重设";

const UNLOCK_STAGES: Array<{ id: UnlockStage; label: string }> = [
  { id: "unlocking", label: "正在解开本机锁" },
  { id: "connecting", label: "正在连接加密通道" },
  { id: "syncing", label: "正在把错过的消息带到这台设备" },
];

const KEEP_UNLOCKED_HELP = "已勾选：本标签页内刷新不用重输口令；关闭标签页、退出登录或手动上锁后会立即清除。";
const MEMORY_ONLY_HELP = "不勾选：刷新页面或关闭标签页后需要重新输入口令。";
const LOCAL_UNLOCK_TIMEOUT_MS = 3_000;
const HANDOFF_RECOVERY_HINT_MS = 8_000;
const HANDOFF_TIMEOUT_MS = 10_000;
const LOCAL_UNLOCK_TIMEOUT_MESSAGE = "这台浏览器处理口令超时。已保存的加密内容还在。请重新尝试，或取消并返回锁屏。";
const HANDOFF_TIMEOUT_MESSAGE = "这次连接没有及时完成。你的口令和已加密的草稿还在。可以重新尝试，或取消并返回锁屏。";
const HANDOFF_FAILURE_MESSAGE = "这次连接没有完成。你的口令和已加密的草稿还在。可以重新尝试，或取消并返回锁屏。";
const UNLOCK_CANCELLED_MESSAGE = "已取消。口令仍只留在这台设备；要进入房间，请再次解锁。";

class LocalUnlockTimeoutError extends Error {
  constructor() {
    super("local unlock timed out");
    this.name = "LocalUnlockTimeoutError";
  }
}

async function withLocalUnlockTimeout<T>(work: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => reject(new LocalUnlockTimeoutError()), LOCAL_UNLOCK_TIMEOUT_MS);
  });
  try {
    return await Promise.race([work, timeout]);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

type UnlockAttempt = {
  promise: Promise<string>;
  settled: boolean;
};

function waitForUnlockHandoff(handoff: XmtpUnlockHandoff, onSlow: () => void): Promise<UnlockHandoffWait> {
  return new Promise((resolve) => {
    let finished = false;
    const slowTimer = window.setTimeout(() => {
      if (!finished) onSlow();
    }, HANDOFF_RECOVERY_HINT_MS);
    const timeoutTimer = window.setTimeout(() => finish({ kind: "timeout" }), HANDOFF_TIMEOUT_MS);
    function finish(result: UnlockHandoffWait) {
      if (finished) return;
      finished = true;
      window.clearTimeout(slowTimer);
      window.clearTimeout(timeoutTimer);
      resolve(result);
    }
    handoff.done.then(
      (result) => finish({ kind: "settled", result }),
      () => finish({ kind: "settled", result: { kind: "failed", message: HANDOFF_FAILURE_MESSAGE } }),
    );
  });
}

function hasEncryptedDraftCiphertext(): boolean {
  try {
    for (let index = 0; index < localStorage.length; index += 1) {
      if (localStorage.key(index)?.startsWith("mapr-draft-v1:")) return true;
    }
  } catch {
    return false;
  }
  return false;
}

export function XmtpUnlock({ onUnlock, prewarm = prewarmXmtpModule, unlock = unlockOrCreateInboxKey }: {
  onUnlock: (key: string) => void | XmtpUnlockHandoff;
  prewarm?: () => Promise<void>;
  unlock?: (password: string) => Promise<string>;
}) {
  const [vaultExists, setVaultExists] = useState(() => hasEncryptedVault());
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [keepUnlocked, setKeepUnlocked] = useState(false);
  const [confirmingReset, setConfirmingReset] = useState(false);
  const [resetConfirmation, setResetConfirmation] = useState("");
  const [workState, setWorkState] = useState<UnlockWorkState>({ kind: "idle" });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [draftPreserved] = useState(() => hasEncryptedDraftCiphertext());
  const creating = !vaultExists;
  const migrating = creating && Boolean(localStorage.getItem(LEGACY_STORAGE_KEY));
  const pending = workState.kind === "working";
  const failureMessage = workState.kind === "failed" ? workState.message : "";
  const showRecoveryActions = (workState.kind === "working" && workState.offerRecovery) || workState.kind === "failed";

  const prewarmStarted = useRef(false);
  const unlockAttempt = useRef<UnlockAttempt | null>(null);
  const attemptSequence = useRef(0);
  const activeHandoffCancel = useRef<(() => void) | null>(null);
  const startPrewarm = useCallback(() => {
    if (prewarmStarted.current) return;
    prewarmStarted.current = true;
    try {
      void prewarm().catch(() => undefined);
    } catch {
      return;
    }
  }, [prewarm]);

  useEffect(() => {
    let timeoutId: number | undefined;
    let idleId: number | undefined;
    timeoutId = window.setTimeout(() => {
      timeoutId = undefined;
      if (typeof window.requestIdleCallback === "function") {
        idleId = window.requestIdleCallback(() => startPrewarm(), { timeout: 2500 });
      } else {
        startPrewarm();
      }
    }, 1200);
    return () => {
      if (idleId !== undefined && typeof window.cancelIdleCallback === "function") window.cancelIdleCallback(idleId);
      if (timeoutId !== undefined) window.clearTimeout(timeoutId);
    };
  }, [startPrewarm]);

  useEffect(() => () => {
    attemptSequence.current += 1;
    activeHandoffCancel.current?.();
    activeHandoffCancel.current = null;
  }, []);

  function beginUnlockAttempt(secret: string): Promise<string> {
    const existing = unlockAttempt.current;
    if (existing && !existing.settled) return existing.promise;
    const attempt: UnlockAttempt = {
      promise: Promise.resolve().then(() => unlock(secret)),
      settled: false,
    };
    attempt.promise.then(
      () => { attempt.settled = true; },
      () => { attempt.settled = true; },
    );
    unlockAttempt.current = attempt;
    return attempt.promise;
  }

  async function performUnlock() {
    const attemptId = attemptSequence.current + 1;
    attemptSequence.current = attemptId;
    const isCurrent = () => attemptSequence.current === attemptId;
    let handoffStarted = false;
    setNotice("");
    setError("");
    setWorkState({ kind: "working", stage: "unlocking", offerRecovery: false });
    startPrewarm();
    try {
      await Promise.resolve();
      const key = await withLocalUnlockTimeout(beginUnlockAttempt(password));
      if (!isCurrent()) return;
      rememberUnlockedXmtpKey(key, keepUnlocked);
      setWorkState({ kind: "working", stage: "connecting", offerRecovery: false });
      handoffStarted = true;
      const handoff = onUnlock(key);
      if (!isCurrent()) return;
      if (!isXmtpUnlockHandoff(handoff)) {
        setPassword("");
        setConfirmation("");
        setWorkState({ kind: "idle" });
        return;
      }

      let handoffStage: UnlockStage = "connecting";
      activeHandoffCancel.current = handoff.cancel;
      const unsubscribe = handoff.subscribeStage((stage) => {
        handoffStage = stage;
        if (!isCurrent()) return;
        setWorkState((current) => current.kind === "working" ? { ...current, stage } : current);
      });
      const wait = await waitForUnlockHandoff(handoff, () => {
        if (!isCurrent()) return;
        setWorkState((current) => current.kind === "working" ? { ...current, offerRecovery: true } : current);
      });
      unsubscribe();
      activeHandoffCancel.current = null;
      if (!isCurrent()) return;

      if (wait.kind === "timeout") {
        handoff.cancel();
        setWorkState({ kind: "failed", stage: handoffStage, message: HANDOFF_TIMEOUT_MESSAGE });
        return;
      }
      if (wait.result.kind === "ready") {
        setPassword("");
        setConfirmation("");
        setWorkState({ kind: "idle" });
        return;
      }
      if (wait.result.kind === "cancelled") {
        setWorkState({ kind: "idle" });
        setNotice(UNLOCK_CANCELLED_MESSAGE);
        return;
      }
      setWorkState({ kind: "failed", stage: handoffStage, message: HANDOFF_FAILURE_MESSAGE });
    } catch (err) {
      if (!isCurrent()) return;
      activeHandoffCancel.current?.();
      activeHandoffCancel.current = null;
      if (err instanceof LocalUnlockTimeoutError) {
        setWorkState({ kind: "failed", stage: "unlocking", message: LOCAL_UNLOCK_TIMEOUT_MESSAGE });
        return;
      }
      if (handoffStarted) {
        setWorkState({ kind: "failed", stage: "connecting", message: HANDOFF_FAILURE_MESSAGE });
        return;
      }
      setError(xmtpIdentityErrorMessage(err));
      setWorkState({ kind: "idle" });
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    if (creating && password.length < 10) {
      setError("新口令至少需要 10 个字符");
      return;
    }
    if (creating && password !== confirmation) {
      setError("两次输入的口令不一致，请重新输入");
      return;
    }
    void performUnlock();
  }

  function retryUnlock() {
    activeHandoffCancel.current?.();
    activeHandoffCancel.current = null;
    void performUnlock();
  }

  function cancelUnlock() {
    attemptSequence.current += 1;
    activeHandoffCancel.current?.();
    activeHandoffCancel.current = null;
    setError("");
    setWorkState({ kind: "idle" });
    setNotice(UNLOCK_CANCELLED_MESSAGE);
  }

  function cancelReset() {
    setConfirmingReset(false);
    setResetConfirmation("");
  }

  function handleReset() {
    if (resetConfirmation.trim() !== RESET_CONFIRMATION_WORD) return;
    resetLocalXmtpIdentity();
    setVaultExists(false);
    setConfirmingReset(false);
    setResetConfirmation("");
    setPassword("");
    setConfirmation("");
    setError("");
  }

  const passwordType = showPassword ? "text" : "password";
  const activeStage = workState.kind === "working" ? workState.stage : null;
  const visibleError = error || failureMessage;

  return (
    <div className="card unlock-card">
      <h3>
        {creating ? (
          <KeyRound size={18} strokeWidth={1.9} />
        ) : (
          <Lock size={18} strokeWidth={1.9} />
        )}
        <span>{creating ? "给你的私密房间上把锁" : "这个房间已在本机上锁"}</span>
      </h3>
      <p className="unlock-desc">
        {migrating
          ? "现有房间锁会安全迁移，你仍能打开原来的房间。口令只留在当前浏览器，平台看不到你的聊天内容。"
          : creating
            ? "这把锁保护房间里的私密聊天。口令只留在当前浏览器，平台看不到，也不能替你找回。"
            : "输入口令后只在这台设备解开。"}
      </p>
      {!creating && draftPreserved && <p className="unlock-draft-cue">草稿已安全保留</p>}
      <form onSubmit={(event) => void handleSubmit(event)} onMouseEnter={startPrewarm} onTouchStart={startPrewarm}>
        <div className="unlock-field">
          <label htmlFor="xmtp-unlock-password">{creating ? "设置口令" : "加密口令"}</label>
          <div className="unlock-password-row">
            <input
              id="xmtp-unlock-password"
              className="input"
              type={passwordType}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={creating ? "至少 10 位" : "输入加密口令"}
              aria-label={creating ? "设置口令" : "加密口令"}
              autoComplete={creating ? "new-password" : "current-password"}
              minLength={creating ? 10 : undefined}
              required
              disabled={pending}
              onFocus={startPrewarm}
            />
            <button
              type="button"
              className="unlock-eye"
              aria-label={showPassword ? "隐藏口令" : "显示口令"}
              onClick={() => setShowPassword((value) => !value)}
            >
              {showPassword ? <EyeOff size={16} strokeWidth={1.9} /> : <Eye size={16} strokeWidth={1.9} />}
            </button>
          </div>
          {!creating && <p className="unlock-local-mark"><ShieldCheck size={13} strokeWidth={2} aria-hidden="true" />只在这台设备解开</p>}
        </div>

        {creating && (
          <div className="unlock-field">
            <label htmlFor="xmtp-unlock-confirm">确认口令</label>
            <input
              id="xmtp-unlock-confirm"
              className="input"
              type={passwordType}
              value={confirmation}
              onChange={(e) => setConfirmation(e.target.value)}
              placeholder="再输入一次"
              aria-label="确认口令"
              autoComplete="new-password"
              minLength={10}
              required
              disabled={pending}
            />
          </div>
        )}

        <label className="unlock-keep">
          <input
            type="checkbox"
            checked={keepUnlocked}
            onChange={(event) => setKeepUnlocked(event.target.checked)}
            disabled={pending}
          />
          <span>本标签页内保持打开（关闭此标签页后自动上锁）</span>
        </label>
        <p className="unlock-help">{keepUnlocked ? KEEP_UNLOCKED_HELP : MEMORY_ONLY_HELP}</p>

        {workState.kind === "working" && activeStage && (
          <ol className="unlock-progress" aria-live="polite">
            {UNLOCK_STAGES.map((item) => {
              const current = item.id === activeStage;
              const done = UNLOCK_STAGES.findIndex((candidate) => candidate.id === item.id) < UNLOCK_STAGES.findIndex((candidate) => candidate.id === activeStage);
              return (
                <li key={item.id} aria-current={current ? "step" : undefined} className={done ? "unlock-progress__done" : current ? "unlock-progress__current" : undefined}>
                  {done ? "✓ " : current ? "● " : "○ "}{item.label}
                </li>
              );
            })}
          </ol>
        )}

        {visibleError && (
          <p className="error-text" role="alert">
            {visibleError}
          </p>
        )}
        {notice && !visibleError && (
          <p className="unlock-desc" role="status">
            {notice}
          </p>
        )}
        {showRecoveryActions && (
          <div className="ui-confirm__actions">
            <Button variant="secondary" size="sm" onClick={retryUnlock}>重新尝试</Button>
            <Button variant="ghost" size="sm" onClick={cancelUnlock}>取消并返回锁屏</Button>
          </div>
        )}

        {!creating && !confirmingReset && (
          <button type="button" className="unlock-reset-link" onClick={() => setConfirmingReset(true)}>
            忘记口令？重设这把房间锁
          </button>
        )}
        {!creating && confirmingReset && (
          <div className="unlock-reset-panel">
            <div className="ui-confirm">
              <div>
                <strong>高危操作：重设这把房间锁？</strong>
                <p>重设后，这台设备上旧的加密聊天记录无法找回。</p>
                <p>如果你是房间里唯一成员且没有其他已登录设备，重设后将无法重新进入原有加密对话，需要新建一个房间继续。</p>
                <label htmlFor="xmtp-reset-confirmation">输入「重设」确认你已明白</label>
                <input
                  id="xmtp-reset-confirmation"
                  className="input"
                  type="text"
                  value={resetConfirmation}
                  onChange={(event) => setResetConfirmation(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key !== "Enter") return;
                    event.preventDefault();
                    handleReset();
                  }}
                  placeholder="重设"
                  aria-label="输入重设确认"
                  autoComplete="off"
                  disabled={pending}
                />
              </div>
              <div className="ui-confirm__actions">
                <Button variant="secondary" size="sm" onClick={cancelReset}>取消</Button>
                <Button variant="danger" size="sm" onClick={handleReset} disabled={resetConfirmation.trim() !== RESET_CONFIRMATION_WORD}>确认重设</Button>
              </div>
            </div>
          </div>
        )}

        <button type="submit" className="btn btn-primary" disabled={pending}>
          {pending ? (activeStage ? UNLOCK_STAGES.find((item) => item.id === activeStage)?.label : creating ? "正在保存…" : "正在解锁…") : creating ? "保存并进入" : "解锁"}
        </button>
      </form>
    </div>
  );
}
