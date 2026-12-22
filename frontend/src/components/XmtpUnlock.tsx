import { lazy, Suspense, useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Eye, EyeOff, KeyRound, Lock, ShieldCheck } from "lucide-react";
import { IconSwap } from "./ui/IconSwap";
import "./ui/surfaces.css";
import "./XmtpUnlock.css";
import { generatePrivateKey } from "viem/accounts";
import {
  encryptPrivateKey,
  hasEncryptedVault,
  inboxAddress,
  loadEncryptedVault,
  resetLocalXmtpIdentity,
  unlockPrivateKey,
  VAULT_STORAGE_KEY,
  XmtpIdentityError,
  xmtpIdentityErrorMessage,
} from "../lib/xmtpLocalIdentity";
import {
  clearFirstUnlockDraft,
  currentFirstUnlockDraft,
  finishLegacyXmtpMigration,
  hasLegacyXmtpMigration,
  hasPendingLegacyXmtpKey,
  legacyXmtpKeyForMigration,
  rememberFirstUnlockDraft,
  setUnlockedXmtpKey,
  subscribeSessionInvalidation,
  type XmtpUnlockHandoff,
  type XmtpUnlockHandoffResult,
  type XmtpUnlockHandoffStage,
} from "../lib/xmtpUnlockSession";
import {
  beginXmtpUnlockTiming,
  finishXmtpUnlockTiming,
  formatXmtpUnlockDiagnosticText,
  markXmtpUnlockStage,
  prewarmXmtpModuleForIntent,
  readXmtpNetworkSignal,
  xmtpUnlockTimingSnapshot,
  type XmtpPrewarmIntent,
  type XmtpUnlockProgressStage,
} from "../lib/xmtpModulePrewarm";
import { openEncryptedDraft } from "../lib/encryptedDrafts";
import { FirstUnlockProgress } from "./room/FirstUnlockProgress";
import { Button } from "./ui/Button";
import { describeUnlockSecurityState } from "../lib/domain/commandPaletteAndPermissions";
import { useErrorShake } from "./ui/formErrors";
import { assessPassphraseStrength } from "../lib/domain/privacySettings";

const AtmosphereWallpaper = lazy(() => import("./ui/AtmosphereWallpaper").then(
  ({ AtmosphereWallpaper }) => ({ default: AtmosphereWallpaper }),
));

type UnlockFailureStage = "opening" | XmtpUnlockHandoffStage;
type UnlockFailureReason = "failure" | "timeout";

type UnlockWorkState =
  | { kind: "idle" }
  | { kind: "working"; stage: XmtpUnlockProgressStage; offerRecovery: boolean }
  | { kind: "failed"; stage: UnlockFailureStage; reason: UnlockFailureReason; message: string };

type UnlockHandoffWait =
  | { kind: "settled"; result: XmtpUnlockHandoffResult }
  | { kind: "timeout" };

function isXmtpUnlockHandoff(value: unknown): value is XmtpUnlockHandoff {
  if (!value || typeof value !== "object") return false;
  if (!("done" in value) || !("cancel" in value) || !("subscribeStage" in value)) return false;
  const done = value.done;
  const cancel = value.cancel;
  const subscribeStage = value.subscribeStage;
  return Boolean(
    done
    && typeof done === "object"
    && "then" in done
    && typeof done.then === "function"
    && typeof cancel === "function"
    && typeof subscribeStage === "function",
  );
}

const RESET_CONFIRMATION_WORD = "重设";

const LOCAL_UNLOCK_TIMEOUT_MS = 3_000;
const HANDOFF_RECOVERY_HINT_MS = 8_000;
const HANDOFF_TIMEOUT_MS = 20_000;
const LOCAL_UNLOCK_TIMEOUT_MESSAGE = "这台浏览器处理口令超时。已保存的加密内容还在。请重新尝试，或取消并返回锁屏。";
const HANDOFF_FAILURE_MESSAGE = "这次连接没有完成。你的口令和已加密的草稿还在。可以重新尝试，或取消并返回锁屏。";
const UNLOCK_CANCELLED_MESSAGE = "已取消。口令仍只留在这台设备；要进入房间，请再次解锁。";

const STAGE_RECOVERY: Record<UnlockFailureStage, Record<UnlockFailureReason, { message: string; retryLabel: string }>> = {
  opening: {
    failure: {
      message: "这台浏览器没有打开房间锁。已保存的加密内容还在。请重新尝试，或取消并返回锁屏。",
      retryLabel: "重新尝试",
    },
    timeout: {
      message: LOCAL_UNLOCK_TIMEOUT_MESSAGE,
      retryLabel: "重新尝试",
    },
  },
  connecting: {
    failure: {
      message: "这次连接没有完成。还没有连上私密房间；你的口令和已加密的草稿还在。检查网络后可以重新尝试连接，或取消并返回锁屏。",
      retryLabel: "重新尝试连接",
    },
    timeout: {
      message: "这次连接没有及时完成。还没有连上私密房间；你的口令和已加密的草稿还在。可以重新尝试连接，或取消并返回锁屏。",
      retryLabel: "重新尝试连接",
    },
  },
  syncing: {
    failure: {
      message: "这次连接没有完成。已经连上私密房间，但历史消息还没有同步完；你的口令和已加密的草稿还在。可以重新尝试同步，或取消并返回锁屏。",
      retryLabel: "重新尝试同步",
    },
    timeout: {
      message: "这次连接没有及时完成。已经连上私密房间，但历史消息还没有同步完；你的口令和已加密的草稿还在。可以重新尝试同步，或取消并返回锁屏。",
      retryLabel: "重新尝试同步",
    },
  },
};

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

async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (!navigator.clipboard?.writeText) return false;
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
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

function roomIdFromLocation(): string | null {
  if (typeof window === "undefined") return null;
  const match = /^\/rooms\/([^/]+)/.exec(window.location.pathname);
  if (!match) return null;
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1];
  }
}

export async function persistFirstUnlockDraft(privateKey: string, text: string): Promise<boolean> {
  if (!text.trim()) return true;
  const roomId = roomIdFromLocation();
  if (!roomId) return false;
  const draft = openEncryptedDraft({ roomId, identityAddress: inboxAddress(privateKey) }, privateKey);
  if (!draft) return false;
  try {
    draft.save([...new Set([draft.text, text].filter(Boolean))].join("\n\n"));
    return true;
  } catch {
    return false;
  } finally {
    draft.close();
  }
}

export async function unlockOrCreateInboxKeySinglePass(
  password: string,
  storage: Pick<Storage, "getItem" | "setItem" | "removeItem"> = localStorage,
): Promise<string> {
  const legacy = legacyXmtpKeyForMigration(storage);
  if (loadEncryptedVault(storage)) {
    finishLegacyXmtpMigration(storage);
    return unlockPrivateKey(password, storage);
  }
  if (password.length < 10) throw new XmtpIdentityError("password-too-short");
  if (legacy && !/^0x[0-9a-fA-F]{64}$/.test(legacy)) {
    throw new XmtpIdentityError("invalid-legacy-identity");
  }
  if (!legacy && hasLegacyXmtpMigration(storage)) throw new XmtpIdentityError("legacy-migration-interrupted");
  const key = legacy || generatePrivateKey();
  try {
    inboxAddress(key);
  } catch {
    throw new XmtpIdentityError("invalid-legacy-identity");
  }
  try {
    const vault = await encryptPrivateKey(key, password);
    const serialized = JSON.stringify(vault);
    storage.setItem(VAULT_STORAGE_KEY, serialized);
    if (storage.getItem(VAULT_STORAGE_KEY) !== serialized) throw new XmtpIdentityError("identity-save-failed");
    finishLegacyXmtpMigration(storage);
    return key;
  } catch (error) {
    if (error instanceof XmtpIdentityError && error.code !== "incorrect-password") throw error;
    throw new XmtpIdentityError("identity-save-failed");
  }
}

export function XmtpUnlock({ onUnlock, prewarm = prewarmXmtpModuleForIntent, unlock = unlockOrCreateInboxKeySinglePass }: {
  onUnlock: (key: string) => void | XmtpUnlockHandoff;
  prewarm?: (intent: Exclude<XmtpPrewarmIntent, "none">) => Promise<void> | null;
  unlock?: (password: string) => Promise<string>;
}) {
  const [vaultExists, setVaultExists] = useState(() => hasEncryptedVault());
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [confirmingReset, setConfirmingReset] = useState(false);
  const [resetConfirmation, setResetConfirmation] = useState("");
  const [resetError, setResetError] = useState("");
  const [workState, setWorkState] = useState<UnlockWorkState>({ kind: "idle" });
  const [error, setError] = useState("");
  const [passwordError, setPasswordError] = useState("");
  const [confirmationError, setConfirmationError] = useState("");
  const [passwordShakeKey, setPasswordShakeKey] = useState(0);
  const [confirmShakeKey, setConfirmShakeKey] = useState(0);
  const [resetShakeKey, setResetShakeKey] = useState(0);
  const passwordShakeRef = useErrorShake(Boolean(passwordError), passwordShakeKey);
  const confirmShakeRef = useErrorShake(Boolean(confirmationError), confirmShakeKey);
  const resetShakeRef = useErrorShake(Boolean(resetError), resetShakeKey);
  const [notice, setNotice] = useState("");
  const [copyStatus, setCopyStatus] = useState<"idle" | "copied" | "failed">("idle");
  const [draftPreserved] = useState(() => hasEncryptedDraftCiphertext());
  const [waitingDraft, setWaitingDraft] = useState(() => currentFirstUnlockDraft());
  const creating = !vaultExists;
  const migrating = creating && hasPendingLegacyXmtpKey();
  const interruptedMigration = creating && !migrating && hasLegacyXmtpMigration();
  const canReset = vaultExists || interruptedMigration;
  const pending = workState.kind === "working";
  const failureMessage = workState.kind === "failed" ? workState.message : "";
  const showRecoveryActions = (workState.kind === "working" && workState.offerRecovery) || workState.kind === "failed";

  const prewarmStarted = useRef(false);
  const unlockAttempt = useRef<UnlockAttempt | null>(null);
  const unlockInFlight = useRef(false);
  const attemptSequence = useRef(0);
  const activeHandoff = useRef<XmtpUnlockHandoff | null>(null);
  const passwordInputRef = useRef<HTMLInputElement | null>(null);
  const confirmationInputRef = useRef<HTMLInputElement | null>(null);
  const resetLinkRef = useRef<HTMLButtonElement | null>(null);
  const resetInputRef = useRef<HTMLInputElement | null>(null);
  const startPrewarm = useCallback((intent: Exclude<XmtpPrewarmIntent, "none">) => {
    if (prewarmStarted.current) return;
    let request: Promise<void> | null = null;
    try {
      request = prewarm(intent);
    } catch {
      return;
    }
    if (!request) return;
    prewarmStarted.current = true;
    void request.catch(() => undefined);
  }, [prewarm]);

  useEffect(() => () => {
    attemptSequence.current += 1;
    const handoff = activeHandoff.current;
    (handoff?.detach ?? handoff?.cancel)?.();
    activeHandoff.current = null;
  }, []);

  useEffect(() => subscribeSessionInvalidation(() => {
    attemptSequence.current += 1;
    unlockAttempt.current = null;
    unlockInFlight.current = false;
    activeHandoff.current = null;
    setPassword("");
    setConfirmation("");
    setPasswordError("");
    setConfirmationError("");
    setWaitingDraft("");
    setWorkState({ kind: "idle" });
  }), []);

  useEffect(() => {
    if (!confirmingReset && workState.kind === "idle") return undefined;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;
      event.preventDefault();
      event.stopPropagation();
      if (confirmingReset) {
        cancelReset();
        return;
      }
      cancelUnlock();
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [confirmingReset, workState]);

  useEffect(() => {
    const currentVisibleError = error || (workState.kind === "failed" ? workState.message : "");
    if (!currentVisibleError) return;
    focusInput(passwordInputRef.current);
  }, [error, workState]);

  useEffect(() => {
    if (!confirmingReset) return;
    const frame = window.requestAnimationFrame(() => resetInputRef.current?.focus({ preventScroll: true }));
    return () => window.cancelAnimationFrame(frame);
  }, [confirmingReset]);

  function focusInput(input: HTMLInputElement | null, select = false) {
    window.setTimeout(() => {
      input?.focus({ preventScroll: true });
      if (select) input?.select();
    }, 0);
  }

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

  function updateWaitingDraft(text: string) {
    setWaitingDraft(text);
    rememberFirstUnlockDraft(text);
  }

  async function handoffFirstDraft(key: string): Promise<void> {
    const draft = currentFirstUnlockDraft();
    if (!draft.trim()) return;
    const saved = await persistFirstUnlockDraft(key, draft);
    if (!saved) return;
    clearFirstUnlockDraft();
    setWaitingDraft("");
  }

  async function performUnlock({ force = false }: { force?: boolean } = {}) {
    if (unlockInFlight.current && !force) return;
    unlockInFlight.current = true;
    const attemptId = attemptSequence.current + 1;
    attemptSequence.current = attemptId;
    const isCurrent = () => attemptSequence.current === attemptId;
    let handoffStarted = false;
    setNotice("");
    setError("");
    setPasswordError("");
    setConfirmationError("");
    setCopyStatus("idle");
    beginXmtpUnlockTiming();
    setWorkState({ kind: "working", stage: "opening", offerRecovery: false });
    startPrewarm("submit");
    try {
      await Promise.resolve();
      const key = await withLocalUnlockTimeout(beginUnlockAttempt(password));
      if (!isCurrent()) return;
      setUnlockedXmtpKey(key);
      markXmtpUnlockStage("connecting");
      setWorkState({ kind: "working", stage: "connecting", offerRecovery: false });
      handoffStarted = true;
      const handoff = onUnlock(key);
      if (!isCurrent()) return;
      if (!isXmtpUnlockHandoff(handoff)) {
        markXmtpUnlockStage("ready");
        await handoffFirstDraft(key);
        if (!isCurrent()) return;
        setPassword("");
        setConfirmation("");
        setWorkState({ kind: "idle" });
        return;
      }

      let handoffStage: XmtpUnlockHandoffStage = "connecting";
      activeHandoff.current = handoff;
      const unsubscribe = handoff.subscribeStage((stage) => {
        handoffStage = stage;
        markXmtpUnlockStage(stage);
        if (!isCurrent()) return;
        setWorkState((current) => current.kind === "working" ? { ...current, stage } : current);
      });
      const wait = await waitForUnlockHandoff(handoff, () => {
        if (!isCurrent()) return;
        setWorkState((current) => current.kind === "working" ? { ...current, offerRecovery: true } : current);
      });
      unsubscribe();
      activeHandoff.current = null;
      if (!isCurrent()) return;

      if (wait.kind === "timeout") {
        handoff.cancel();
        finishXmtpUnlockTiming(handoffStage, "timeout");
        setWorkState({ kind: "failed", stage: handoffStage, reason: "timeout", message: STAGE_RECOVERY[handoffStage].timeout.message });
        return;
      }
      if (wait.result.kind === "ready") {
        markXmtpUnlockStage("ready");
        setWorkState({ kind: "working", stage: "ready", offerRecovery: false });
        await handoffFirstDraft(key);
        if (!isCurrent()) return;
        setPassword("");
        setConfirmation("");
        setWorkState({ kind: "idle" });
        return;
      }
      if (wait.result.kind === "cancelled") {
        finishXmtpUnlockTiming(handoffStage, "cancelled");
        setWorkState({ kind: "idle" });
        setNotice(UNLOCK_CANCELLED_MESSAGE);
        return;
      }
      finishXmtpUnlockTiming(handoffStage, "failed");
      setWorkState({ kind: "failed", stage: handoffStage, reason: "failure", message: STAGE_RECOVERY[handoffStage].failure.message });
    } catch (err) {
      if (!isCurrent()) return;
      activeHandoff.current?.cancel();
      activeHandoff.current = null;
      if (err instanceof LocalUnlockTimeoutError) {
        finishXmtpUnlockTiming("opening", "timeout");
        setWorkState({ kind: "failed", stage: "opening", reason: "timeout", message: STAGE_RECOVERY.opening.timeout.message });
        return;
      }
      if (handoffStarted) {
        finishXmtpUnlockTiming("connecting", "failed");
        setWorkState({ kind: "failed", stage: "connecting", reason: "failure", message: STAGE_RECOVERY.connecting.failure.message });
        return;
      }
      finishXmtpUnlockTiming("opening", "failed");
      const message = xmtpIdentityErrorMessage(err);
      if (err instanceof XmtpIdentityError && (err.code === "incorrect-password" || err.code === "password-too-short")) {
        setPasswordError(message);
        setPasswordShakeKey((count) => count + 1);
        focusInput(passwordInputRef.current, true);
      } else {
        setError(message);
      }
      setWorkState({ kind: "idle" });
    } finally {
      if (isCurrent()) unlockInFlight.current = false;
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    startPrewarm("submit");
    if (pending) return;
    setPasswordError("");
    setConfirmationError("");
    if (creating && password.length < 10) {
      setPasswordError("新口令至少需要 10 个字符");
      setPasswordShakeKey((count) => count + 1);
      focusInput(passwordInputRef.current, true);
      return;
    }
    if (creating && password !== confirmation) {
      setConfirmationError("两次输入的口令不一致，请重新输入");
      setConfirmShakeKey((count) => count + 1);
      focusInput(confirmationInputRef.current, true);
      return;
    }
    void performUnlock();
  }

  function retryUnlock() {
    activeHandoff.current?.cancel();
    activeHandoff.current = null;
    void performUnlock({ force: true });
  }

  function cancelUnlock() {
    if (workState.kind === "working") finishXmtpUnlockTiming(workState.stage, "cancelled");
    attemptSequence.current += 1;
    unlockInFlight.current = false;
    activeHandoff.current?.cancel();
    activeHandoff.current = null;
    setError("");
    setCopyStatus("idle");
    setWorkState({ kind: "idle" });
    setNotice(UNLOCK_CANCELLED_MESSAGE);
  }

  async function copyDiagnostics() {
    const snapshot = xmtpUnlockTimingSnapshot();
    if (!snapshot) {
      setCopyStatus("failed");
      return;
    }
    const copied = await copyTextToClipboard(formatXmtpUnlockDiagnosticText(snapshot, readXmtpNetworkSignal()));
    setCopyStatus(copied ? "copied" : "failed");
  }

  function cancelReset() {
    setConfirmingReset(false);
    setResetConfirmation("");
    setResetError("");
    window.setTimeout(() => resetLinkRef.current?.focus({ preventScroll: true }), 0);
  }

  function handleReset() {
    if (resetConfirmation.trim() !== RESET_CONFIRMATION_WORD) {
      setResetError(`先输入「${RESET_CONFIRMATION_WORD}」确认。`);
      setResetShakeKey((count) => count + 1);
      focusInput(resetInputRef.current);
      return;
    }
    setResetError("");
    resetLocalXmtpIdentity();
    clearFirstUnlockDraft();
    setWaitingDraft("");
    setVaultExists(false);
    setConfirmingReset(false);
    setResetConfirmation("");
    setResetError("");
    setPassword("");
    setConfirmation("");
    setPasswordError("");
    setConfirmationError("");
    setError("");
    setNotice("已重设这台设备的房间锁。请设置新口令。");
    focusInput(passwordInputRef.current);
  }

  const passwordType = showPassword ? "text" : "password";
  const activeStage = workState.kind === "working" ? workState.stage : null;
  const visibleError = error || failureMessage;
  const showFirstDraft = pending || waitingDraft.length > 0;
  const strength = creating ? assessPassphraseStrength(password) : null;
  const recoveryCopy = workState.kind === "failed"
    ? STAGE_RECOVERY[workState.stage][workState.reason]
    : workState.kind === "working" && workState.stage !== "ready"
      ? STAGE_RECOVERY[workState.stage].timeout
      : null;

  return (
    <div className="unlock-wrap" data-unlock-revealed={pending ? "true" : "false"}>
      <Suspense fallback={null}>
        <AtmosphereWallpaper mode="auth" seed={roomIdFromLocation() ?? "parlor-lock"} dormant={!pending} />
      </Suspense>
      <section className="unlock-card unlock-card--paper pd-paper-lift" aria-labelledby="xmtp-unlock-title">
        <div className="unlock-card__head">
          <span className="unlock-card__icon" aria-hidden="true">
            {creating ? (
              <KeyRound size={18} strokeWidth={1.9} />
            ) : (
              <Lock size={18} strokeWidth={1.9} />
            )}
          </span>
          <h3 id="xmtp-unlock-title">
            <span>{creating ? "给你的私密房间上把锁" : "输入口令，打开房间锁"}</span>
          </h3>
        </div>
        {!pending && (
          <div id="unlock-passphrase-help" className="unlock-desc">
            <p>输入口令后只在这台设备上解锁，平台看不到聊天内容。</p>
            <p>口令不会发给服务器。忘记口令无法找回，请记在安全的地方。</p>
            {migrating && <p>请先保存口令，再刷新或退出，以保留原来的房间身份。</p>}
          </div>
        )}
        {!creating && draftPreserved && <p className="unlock-draft-cue">草稿已安全保留</p>}
        <form onSubmit={(event) => void handleSubmit(event)}>
          <div className="unlock-field">
            <label htmlFor="xmtp-unlock-password">{creating ? "设置口令" : "加密口令"}</label>
            <div ref={passwordShakeRef} className="unlock-password-row t-error-shake">
              <input
                id="xmtp-unlock-password"
                ref={passwordInputRef}
                className="input"
                type={passwordType}
                value={password}
                onChange={(e) => {
                  if (e.target.value) startPrewarm("type");
                  setPassword(e.target.value);
                }}
                placeholder={creating ? "至少 10 个字符" : "输入加密口令"}
                aria-label={creating ? "设置口令" : "加密口令"}
                aria-describedby={[pending ? null : "unlock-passphrase-help", passwordError ? "xmtp-unlock-password-error" : null].filter(Boolean).join(" ") || undefined}
                aria-invalid={passwordError ? true : undefined}
                autoComplete={creating ? "new-password" : "current-password"}
                minLength={creating ? 10 : undefined}
                required
                disabled={pending}
                onFocus={() => startPrewarm("focus")}
              />
              <button
                type="button"
                className="unlock-eye"
                aria-label={showPassword ? "隐藏口令" : "显示口令"}
                aria-pressed={showPassword}
                onClick={() => setShowPassword((value) => !value)}
              >
                <IconSwap
                  swapped={showPassword}
                  first={<Eye size={16} strokeWidth={1.9} aria-hidden="true" />}
                  second={<EyeOff size={16} strokeWidth={1.9} aria-hidden="true" />}
                />
              </button>
            </div>
            {passwordError && <p className="error-text t-alert-reveal" id="xmtp-unlock-password-error" role="alert">{passwordError}</p>}
            {creating && strength && password.length > 0 && (
              <div className={`unlock-strength unlock-strength--${strength.tone}`} role="status" aria-live="polite">
                <div className="unlock-strength__bars" aria-hidden="true">
                  {[1, 2, 3, 4].map((level) => (
                    <span key={level} className={strength.score >= level ? "is-on" : ""} />
                  ))}
                </div>
                <span className="unlock-strength__meta">
                  <strong>{strength.label}</strong>
                  <span>{strength.hint}</span>
                </span>
              </div>
            )}
            {!creating && <p className="unlock-local-mark"><ShieldCheck size={13} strokeWidth={2} aria-hidden="true" />只在这台设备解开</p>}
          </div>

          {creating && (
            <div className="unlock-field">
              <label htmlFor="xmtp-unlock-confirm">确认口令</label>
              <div ref={confirmShakeRef} className="t-error-shake">
                <input
                  id="xmtp-unlock-confirm"
                  ref={confirmationInputRef}
                  className="input"
                  type={passwordType}
                  value={confirmation}
                  onChange={(e) => setConfirmation(e.target.value)}
                  placeholder="再输入一次"
                  aria-label="确认口令"
                  aria-describedby={confirmationError ? "xmtp-unlock-confirm-error" : undefined}
                  aria-invalid={confirmationError ? true : undefined}
                  autoComplete="new-password"
                  minLength={10}
                  required
                  disabled={pending}
                />
              </div>
              {confirmationError && <p className="error-text t-alert-reveal" id="xmtp-unlock-confirm-error" role="alert">{confirmationError}</p>}
            </div>
          )}

          {!pending && <p className="unlock-help">刷新页面后需要重新输入口令。</p>}

          {workState.kind === "working" && activeStage && (
            <FirstUnlockProgress stage={activeStage} slow={workState.offerRecovery} />
          )}

          {showFirstDraft && (
            <div className="unlock-field unlock-first-draft">
              <label htmlFor="xmtp-first-draft">等待时先写第一句话</label>
              <textarea
                id="xmtp-first-draft"
                className="input"
                rows={2}
                value={waitingDraft}
                onChange={(event) => updateWaitingDraft(event.target.value)}
                placeholder="房间准备好后会自动放进输入框"
                aria-label="等待时先写第一句话"
              />
              <p className="unlock-help">只保存在这台设备，不会发给平台。</p>
            </div>
          )}

          {visibleError && (
            <p className="error-text t-alert-reveal" id="xmtp-unlock-general-error" role="alert">
              {visibleError}
            </p>
          )}
          {notice && !visibleError && (
            <p className="unlock-desc" role="status">
              {notice}
            </p>
          )}
          {showRecoveryActions && (
            <div className="unlock-recovery">
              <div className="ui-confirm__actions">
                <Button variant="secondary" size="sm" onClick={retryUnlock}>{recoveryCopy?.retryLabel ?? "重新尝试"}</Button>
                <Button variant="ghost" size="sm" onClick={cancelUnlock}>取消并返回锁屏</Button>
                <Button variant="ghost" size="sm" onClick={() => void copyDiagnostics()}>复制脱敏诊断信息</Button>
              </div>
              {copyStatus === "copied" && (
                <p className="unlock-copy-status" role="status">已复制。只含阶段、时长和粗略网络状态。</p>
              )}
              {copyStatus === "failed" && (
                <p className="unlock-copy-status" role="status">浏览器暂时不允许复制；摘要没有离开这台设备。</p>
              )}
            </div>
          )}

          {canReset && !confirmingReset && (
            <button type="button" ref={resetLinkRef} className="unlock-reset-link" onClick={() => setConfirmingReset(true)}>
              {interruptedMigration ? "无法恢复旧身份？重设这把房间锁" : "忘记口令？重设这把房间锁"}
            </button>
          )}
          {canReset && confirmingReset && (
            <div className="unlock-reset-panel">
              <div className="ui-confirm">
                <div>
                  <strong>高危操作：重设这把房间锁？</strong>
                  <p>重设后，这台设备上旧的加密聊天记录无法找回。</p>
                  <p>如果你是房间里唯一成员且没有其他已登录设备，重设后将无法重新进入原有加密对话，需要新建一个房间继续。</p>
                  <label htmlFor="xmtp-reset-confirmation">输入「重设」确认你已明白</label>
                  <div ref={resetShakeRef} className="t-error-shake">
                    <input
                      id="xmtp-reset-confirmation"
                      ref={resetInputRef}
                      className="input"
                      type="text"
                      value={resetConfirmation}
                      onChange={(event) => {
                        setResetConfirmation(event.target.value);
                        if (event.target.value.trim() === RESET_CONFIRMATION_WORD) setResetError("");
                      }}
                      onKeyDown={(event) => {
                        if (event.key !== "Enter" || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
                        event.preventDefault();
                        handleReset();
                      }}
                      placeholder="重设"
                      aria-describedby={resetError ? "xmtp-reset-confirm-error" : undefined}
                      aria-invalid={resetError ? true : undefined}
                      aria-label="输入重设确认"
                      autoComplete="off"
                      disabled={pending}
                    />
                  </div>
                  {resetError && <p className="error-text t-alert-reveal" id="xmtp-reset-confirm-error" role="alert">{resetError}</p>}
                </div>
                <div className="ui-confirm__actions">
                  <Button variant="secondary" size="sm" onClick={cancelReset}>取消</Button>
                  <Button variant="danger" size="sm" onClick={handleReset} disabled={resetConfirmation.trim() !== RESET_CONFIRMATION_WORD}>确认重设</Button>
                </div>
              </div>
            </div>
          )}

          <Button
            type="submit"
            variant="primary"
            className="unlock-submit"
            status={pending ? "loading" : "idle"}
            loadingLabel="正在进入…"
          >
            {creating ? "保存并进入" : "解锁"}
          </Button>
        </form>
        <ul className="unlock-trust-strip" aria-label="隐私保障" title={describeUnlockSecurityState(creating, draftPreserved)}>
          <li><ShieldCheck size={13} strokeWidth={2} aria-hidden="true" /><span>本地加密解锁</span></li>
          <li><Lock size={13} strokeWidth={2} aria-hidden="true" /><span>服务器不保存口令</span></li>
        </ul>
      </section>
    </div>
  );
}
