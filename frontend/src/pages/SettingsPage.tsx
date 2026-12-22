import { useEffect, useRef, useState, type FormEvent } from "react";
import { Check, KeyRound, Lock, MonitorSmartphone, ShieldCheck, ShieldAlert } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { AppQueryProvider } from "../lib/appQueryClient";
import { SignOutOtherBrowsersDialog } from "../components/layout/SignOutOtherBrowsersDialog";
import { lazy, Suspense } from "react";
const RecoveryDrill = lazy(() => import("../components/RecoveryDrill").then((m) => ({ default: m.RecoveryDrill })));
const PairedDevices = lazy(() => import("../components/agents/PairedDevices").then((m) => ({ default: m.PairedDevices })));
import { Avatar } from "../components/ui/Avatar";
import { Button, type ButtonStatus } from "../components/ui/Button";
import { FormFieldError, fieldErrorProps, useErrorShake } from "../components/ui/formErrors";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { changePassword } from "../lib/api";
import { setThemePreference, useThemePreference, type ThemePreference } from "../lib/theme";
import {
  hasEncryptedVault,
  hasUnlockedXmtpKey,
  resetLocalXmtpIdentity,
} from "../lib/xmtpLocalIdentity";
import { useAuthStore } from "../stores/authStore";
import { buildEncryptionReassurance } from "../lib/domain/agentSteeringAutonomyTrust";
import {
  classifyPasswordChangeError,
  deriveEncryptionPosture,
  formatRecoveryTimestampLabel,
  PRIVACY_GUARANTEES,
  SETTINGS_SECTIONS,
  type PasswordChangeErrors,
  type PasswordChangeField,
} from "../lib/domain/privacySettings";
import "./SettingsPage.css";

const RESET_WORD = "重设";

const themeChoices: readonly { value: ThemePreference; label: string; help: string }[] = [
  { value: "system", label: "跟随系统", help: "随系统自动切换" },
  { value: "light", label: "浅色", help: "明亮纸面" },
  { value: "dark", label: "深色", help: "柔和暗色" },
];

type PasswordFieldName = PasswordChangeField;
type PasswordErrors = PasswordChangeErrors;

const passwordInputIds: Record<PasswordFieldName, string> = {
  current: "settings-current-password",
  next: "settings-new-password",
  confirm: "settings-confirm-password",
};

function firstPasswordError(errors: PasswordErrors): PasswordFieldName | null {
  return (["current", "next", "confirm"] as const).find((field) => errors[field]) ?? null;
}

function SettingsPageContent() {
  useDocumentTitle("设置 · Parlor");
  const user = useAuthStore((state) => state.user);
  const logout = useAuthStore((state) => state.logout);
  const theme = useThemePreference();
  const name = user?.display_name || user?.username || "我的账号";

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordStatus, setPasswordStatus] = useState<ButtonStatus>("idle");
  const [passwordErrors, setPasswordErrors] = useState<PasswordErrors>({});
  const [passwordShakeKey, setPasswordShakeKey] = useState(0);
  const [passwordFormError, setPasswordFormError] = useState("");
  const [passwordDone, setPasswordDone] = useState(false);
  const [otherBrowsersOpen, setOtherBrowsersOpen] = useState(false);
  const [confirmingLogout, setConfirmingLogout] = useState(false);
  const [confirmingReset, setConfirmingReset] = useState(false);
  const [resetConfirmation, setResetConfirmation] = useState("");
  const [resetConfirmationError, setResetConfirmationError] = useState("");
  const [resetShakeKey, setResetShakeKey] = useState(0);
  const resetInputWrapRef = useErrorShake(Boolean(resetConfirmationError), resetShakeKey);
  const [vaultExists, setVaultExists] = useState(() => hasEncryptedVault());
  const [recoveryPassedAt, setRecoveryPassedAt] = useState<number | null>(null);
  const [unlocked, setUnlocked] = useState(() => hasUnlockedXmtpKey());
  const pendingFocusField = useRef<PasswordFieldName | null>(null);

  useEffect(() => {
    if (passwordBusy || !pendingFocusField.current) return;
    const field = pendingFocusField.current;
    pendingFocusField.current = null;
    document.getElementById(passwordInputIds[field])?.focus();
  }, [passwordBusy, passwordErrors]);

  useEffect(() => {
    if (!confirmingReset) return;
    document.getElementById("settings-reset-confirmation")?.focus();
  }, [confirmingReset]);

  const posture = deriveEncryptionPosture({ vaultExists, unlocked });
  const recoverySummary = formatRecoveryTimestampLabel(recoveryPassedAt);
  const trustReassurance = buildEncryptionReassurance({
    encrypted: true,
    ready: unlocked,
    vaultMissing: !vaultExists,
    hasBackupDrill: recoveryPassedAt !== null,
  });

  function clearPasswordError(field: PasswordFieldName) {
    setPasswordErrors((errors) => {
      if (!errors[field]) return errors;
      const next = { ...errors };
      delete next[field];
      return next;
    });
    setPasswordFormError("");
    setPasswordDone(false);
    setPasswordStatus("idle");
  }

  function focusPasswordField(field: PasswordFieldName) {
    pendingFocusField.current = field;
    const target = document.getElementById(passwordInputIds[field]) as HTMLInputElement | null;
    if (target && !target.disabled) {
      pendingFocusField.current = null;
      target.focus();
    }
  }

  function validatePasswordForm(): PasswordErrors {
    const errors: PasswordErrors = {};
    if (!currentPassword) errors.current = "请输入当前密码。";
    if (!newPassword) errors.next = "请输入新密码。";
    else if (newPassword.length < 8) errors.next = "新密码至少需要 8 位字符。";
    if (!confirmPassword) errors.confirm = "请再输入一次新密码。";
    else if (newPassword && newPassword !== confirmPassword) errors.confirm = "两次输入的新密码不一致。";
    return errors;
  }

  async function submitPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPasswordDone(false);
    setPasswordFormError("");
    const errors = validatePasswordForm();
    const firstError = firstPasswordError(errors);
    if (firstError) {
      setPasswordErrors(errors);
      setPasswordShakeKey((count) => count + 1);
      setPasswordStatus("error");
      focusPasswordField(firstError);
      return;
    }
    setPasswordErrors({});
    setPasswordBusy(true);
    setPasswordStatus("loading");
    try {
      await changePassword({ current_password: currentPassword, new_password: newPassword });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPasswordDone(true);
      setPasswordStatus("success");
    } catch (error) {
      const message = classifyPasswordChangeError(error instanceof Error ? error.message : "").message;
      setPasswordStatus("error");
      setPasswordShakeKey((count) => count + 1);
      if (message.includes("当前密码")) {
        setPasswordErrors({ current: message });
        focusPasswordField("current");
      } else if (message.includes("密码长度") || message.includes("至少")) {
        setPasswordErrors({ next: message });
        focusPasswordField("next");
      } else {
        setPasswordFormError(message);
      }
    } finally {
      setPasswordBusy(false);
    }
  }

  function closeResetPanel() {
    setConfirmingReset(false);
    setResetConfirmation("");
    setResetConfirmationError("");
    window.setTimeout(() => document.getElementById("settings-reset-trigger")?.focus(), 0);
  }

  function confirmReset() {
    if (resetConfirmation !== RESET_WORD) {
      setResetConfirmationError(`请一字不差输入「${RESET_WORD}」。`);
      setResetShakeKey((count) => count + 1);
      document.getElementById("settings-reset-confirmation")?.focus();
      return;
    }
    resetLocalXmtpIdentity();
    setVaultExists(hasEncryptedVault());
    setUnlocked(hasUnlockedXmtpKey());
    closeResetPanel();
  }

  return (
    <AppShell mobileTopbarTitle="设置">
      <div className="settings-page">
        <header className="settings-page__head">
          <div className="settings-page__head-copy">
            <h1>设置</h1>
            <p>管理账号、外观和房间锁。</p>
          </div>
          <nav className="settings-section-nav" aria-label="设置分组">
            {SETTINGS_SECTIONS.map((item) => (
              <a key={item.id} className="settings-section-nav__link" href={`#${item.targetId}`}>
                {item.label}
              </a>
            ))}
          </nav>
        </header>

        <SettingsPostureCard posture={posture} recoverySummary={recoverySummary} />
        <SettingsHealingGuide trustReassurance={trustReassurance} />

        <div className="settings-layout">
          <div className="settings-layout__identity">
            <section id="settings-profile-section" className="settings-card settings-profile pd-card" aria-labelledby="settings-profile-title">
              <Avatar actor="me" name={name} size="lg" />
              <div className="settings-profile__copy">
                <span className="settings-profile__kicker">当前账号</span>
                <h2 id="settings-profile-title">{name}</h2>
                <p>账号名：{user?.username || "未知"}</p>
                {user?.email ? <p>邮箱：{user.email}</p> : <p>未绑定邮箱</p>}
              </div>
            </section>

            <section id="settings-theme-section" className="settings-card pd-card" aria-labelledby="settings-theme-title">
              <div className="settings-card__head">
                <div>
                  <h2 id="settings-theme-title">外观</h2>
                  <p>选择 Parlor 在这台设备上的颜色。</p>
                </div>
              </div>
              <div className="settings-theme-grid" role="radiogroup" aria-label="外观颜色">
                {themeChoices.map((choice) => (
                  <label key={choice.value} className={`settings-theme-choice${theme === choice.value ? " settings-theme-choice--selected" : ""}`}>
                    <input
                      type="radio"
                      name="settings-theme"
                      value={choice.value}
                      checked={theme === choice.value}
                      onChange={() => setThemePreference(choice.value)}
                    />
                    <span className="settings-theme-choice__copy">
                      <span>{choice.label}</span>
                      <small>{choice.help}</small>
                    </span>
                    {theme === choice.value ? <Check size={15} strokeWidth={2.2} aria-hidden="true" /> : null}
                  </label>
                ))}
              </div>
            </section>
          </div>

          <div className="settings-layout__security">
            <section id="settings-password-section" className="settings-card settings-password-card pd-card" aria-labelledby="settings-password-title">
              <div className="settings-card__head">
                <div>
                  <h2 id="settings-password-title"><Lock size={17} aria-hidden="true" />登录密码</h2>
                  <p>改密码后，其他电脑和手机会退出登录；这台浏览器保持登录。</p>
                </div>
              </div>
              <form className="settings-form" noValidate onSubmit={(event) => void submitPassword(event)}>
                <PasswordField
                  id={passwordInputIds.current}
                  label="当前密码"
                  value={currentPassword}
                  error={passwordErrors.current}
                  shakeKey={passwordShakeKey}
                  placeholder="输入现在使用的密码"
                  autoComplete="current-password"
                  disabled={passwordBusy}
                  onChange={(value) => { setCurrentPassword(value); clearPasswordError("current"); }}
                />
                <PasswordField
                  id={passwordInputIds.next}
                  label="新密码"
                  value={newPassword}
                  error={passwordErrors.next}
                  shakeKey={passwordShakeKey}
                  hint="至少 8 位。不要用其他网站已经用过的密码。"
                  placeholder="输入新密码"
                  autoComplete="new-password"
                  disabled={passwordBusy}
                  onChange={(value) => { setNewPassword(value); clearPasswordError("next"); }}
                />
                <PasswordField
                  id={passwordInputIds.confirm}
                  label="再输入一次新密码"
                  value={confirmPassword}
                  error={passwordErrors.confirm}
                  shakeKey={passwordShakeKey}
                  placeholder="再输入一次新密码"
                  autoComplete="new-password"
                  disabled={passwordBusy}
                  onChange={(value) => { setConfirmPassword(value); clearPasswordError("confirm"); }}
                />
                {passwordFormError ? <p className="settings-error t-alert-reveal" role="alert">{passwordFormError}</p> : null}
                {passwordDone ? <p className="settings-success t-alert-reveal" role="status">密码已修改，其他浏览器已退出。</p> : null}
                <div className="settings-actions">
                  <Button type="submit" status={passwordStatus} successLabel="已保存">保存新密码</Button>
                </div>
              </form>
            </section>

            <div className="settings-security-stack">
              <section id="settings-encryption-section" className="settings-card pd-card" aria-labelledby="settings-encryption-title">
                <div className="settings-card__head">
                  <div>
                    <h2 id="settings-encryption-title"><KeyRound size={17} aria-hidden="true" />加密恢复</h2>
                    <p>房间锁保护这台设备上的聊天。把口令备份在安全的地方，忘记口令时平台无法替你找回。</p>
                  </div>
                </div>
                <div className="settings-fact-list">
                  <div><span>这台设备的房间锁</span><strong>{posture.deviceLockValue}</strong></div>
                  <div><span>当前状态</span><strong>{posture.sessionStateValue}</strong></div>
                </div>
                <Suspense fallback={null}><RecoveryDrill identityAddress={user?.id ?? null} passedAtMs={recoveryPassedAt} onPassedAtChange={setRecoveryPassedAt} onSaved={() => undefined} onTryPassed={() => undefined} onFamilyConfirmed={() => undefined} /></Suspense>
                <div className="settings-reset-preview" aria-label="重设前先看清楚">
                  <h3>重设前先看清楚</h3>
                  <dl>
                    <div><dt>会失去</dt><dd>这台设备上没有备份的旧聊天。</dd></div>
                    <div><dt>不会影响</dt><dd>其他设备和之后的新消息照常可用。</dd></div>
                  </dl>
                </div>
                {!confirmingReset ? (
                  <div className="settings-actions">
                    <Button id="settings-reset-trigger" variant="secondary" onClick={() => setConfirmingReset(true)}>忘记口令，重设房间锁</Button>
                  </div>
                ) : (
                  <div className="settings-danger-panel">
                    <h3>高危操作：重设这台设备的房间锁？</h3>
                    <p>重设后，这台设备上旧的加密聊天记录无法找回。其他设备不受影响。</p>
                    <label htmlFor="settings-reset-confirmation">输入「{RESET_WORD}」确认你已明白</label>
                    <div ref={resetInputWrapRef} className="t-error-shake">
                      <input
                        id="settings-reset-confirmation"
                        className="input"
                        value={resetConfirmation}
                        {...fieldErrorProps("settings-reset-confirmation", resetConfirmationError, "settings-reset-confirmation-hint")}
                        onChange={(event) => {
                          setResetConfirmation(event.target.value);
                          setResetConfirmationError("");
                        }}
                        onKeyDown={(event) => {
                          if (event.key !== "Enter" || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
                          event.preventDefault();
                          confirmReset();
                        }}
                        placeholder={RESET_WORD}
                        autoComplete="off"
                      />
                    </div>
                    <p className="settings-hint" id="settings-reset-confirmation-hint">需要一字不差输入「{RESET_WORD}」，按钮才会亮起。</p>
                    <FormFieldError inputId="settings-reset-confirmation" message={resetConfirmationError} className="settings-field-error" />
                    <div className="settings-actions">
                      <Button variant="secondary" onClick={closeResetPanel}>取消</Button>
                      <Button variant="danger" onClick={confirmReset} disabled={resetConfirmation !== RESET_WORD}>确认重设</Button>
                    </div>
                  </div>
                )}
              </section>

              <section id="settings-sessions-section" className="settings-card pd-card" aria-labelledby="settings-sessions-title">
                <div className="settings-card__head">
                  <div>
                    <h2 id="settings-sessions-title"><MonitorSmartphone size={17} aria-hidden="true" />登录设备</h2>
                    <p>查看已连接的电脑，或让已登录的浏览器退出。</p>
                  </div>
                </div>
                <Suspense fallback={null}><PairedDevices /></Suspense>
                <div className="settings-actions settings-actions--split">
                  <Button variant="secondary" onClick={() => setOtherBrowsersOpen(true)}>退出其他浏览器</Button>
                  {!confirmingLogout ? (
                    <Button variant="ghost" onClick={() => setConfirmingLogout(true)}>退出当前浏览器</Button>
                  ) : (
                    <span className="settings-inline-confirm">
                      <span>确定退出当前浏览器？</span>
                      <Button variant="secondary" size="sm" onClick={() => setConfirmingLogout(false)}>取消</Button>
                      <Button variant="danger" size="sm" onClick={logout}>确认退出</Button>
                    </span>
                  )}
                </div>
              </section>
            </div>
          </div>
        </div>

        <details className="settings-advanced">
          <summary>更多关于房间锁的说明</summary>
          <div>
            <p><ShieldCheck size={14} aria-hidden="true" />房间锁只保存在这台设备上；口令只用于在这台设备解开本地内容。</p>
            <p>如果换浏览器或清除网站数据，需要在新设备上重新设置房间口令。</p>
          </div>
        </details>

        <SignOutOtherBrowsersDialog open={otherBrowsersOpen} onClose={() => setOtherBrowsersOpen(false)} />
      </div>
    </AppShell>
  );
}

function PasswordField({ id, label, value, error, shakeKey, hint, placeholder, autoComplete, disabled, onChange }: {
  id: string;
  label: string;
  value: string;
  error?: string;
  shakeKey: number;
  hint?: string;
  placeholder: string;
  autoComplete: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const hintId = hint ? `${id}-hint` : "";
  const shakeRef = useErrorShake(Boolean(error), shakeKey);
  return (
    <div className="settings-field">
      <label htmlFor={id}>{label}</label>
      <div ref={shakeRef} className="t-error-shake">
        <input
          id={id}
          className="input"
          type="password"
          value={value}
          placeholder={placeholder}
          autoComplete={autoComplete}
          minLength={autoComplete === "new-password" ? 8 : undefined}
          required
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
          {...fieldErrorProps(id, error ?? "", hintId)}
        />
      </div>
      {hint ? <p className="settings-hint" id={hintId}>{hint}</p> : null}
      <FormFieldError inputId={id} message={error ?? ""} className="settings-field-error" />
    </div>
  );
}

function SettingsPostureCard({ posture, recoverySummary }: {
  posture: ReturnType<typeof deriveEncryptionPosture>;
  recoverySummary: string;
}) {
  return (
    <section
      className={`settings-posture settings-posture--${posture.tone}`}
      aria-labelledby="settings-posture-title"
      data-posture={posture.level}
    >
      <div className="settings-posture__main">
        <span className="settings-posture__icon" aria-hidden="true">
          {posture.tone === "ok" ? <ShieldCheck size={20} strokeWidth={1.9} /> : <ShieldAlert size={20} strokeWidth={1.9} />}
        </span>
        <div className="settings-posture__copy">
          <div className="settings-posture__title-row">
            <span className={`settings-posture__badge settings-posture__badge--${posture.tone}`}>
              {posture.badgeLabel}
            </span>
            <h2 id="settings-posture-title">{posture.headline}</h2>
          </div>
          <p>{posture.detail}</p>
        </div>
      </div>
      <dl className="settings-posture__metrics">
        <div>
          <dt>房间锁</dt>
          <dd>{posture.deviceLockValue}</dd>
        </div>
        <div>
          <dt>当前会话</dt>
          <dd>{posture.sessionStateValue}</dd>
        </div>
        <div>
          <dt>恢复演练</dt>
          <dd>{recoverySummary}</dd>
        </div>
      </dl>
      <ul className="settings-posture__promises" aria-label="隐私承诺">
        {PRIVACY_GUARANTEES.map((item) => (
          <li key={item.id}>
            <Check size={14} strokeWidth={2.2} aria-hidden="true" />
            <span>{item.title}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function SettingsHealingGuide({ trustReassurance }: {
  trustReassurance: ReturnType<typeof buildEncryptionReassurance>;
}) {
  return (
    <section className="settings-healing-guide" aria-label="换锁换钥匙自愈指引" data-trust-state={trustReassurance.state}>
      <div className="settings-healing-guide__head">
        <h2>{trustReassurance.headline}</h2>
        <span className={`settings-posture__badge settings-posture__badge--${trustReassurance.tone === "ok" ? "ok" : "attn"}`}>
          {trustReassurance.badgeLabel}
        </span>
      </div>
      <p className="settings-healing-guide__metaphor">{trustReassurance.metaphor}</p>
      <ol className="settings-healing-guide__steps">
        {trustReassurance.recoverySteps.map((step) => (
          <li key={step.step}>
            <span className="settings-healing-guide__num" aria-hidden="true">{step.step}</span>
            <div>
              <strong>{step.title}</strong>
              <small>{step.detail}</small>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function SettingsPage() {
  return <AppQueryProvider><SettingsPageContent /></AppQueryProvider>;
}

export default SettingsPage;
