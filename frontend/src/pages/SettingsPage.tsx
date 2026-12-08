import { useState, type FormEvent } from "react";
import { Check, KeyRound, Lock, MonitorSmartphone, ShieldCheck } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { AgentGlassBackdrop } from "../components/agents/GlassBackdrop";
import { AppQueryProvider } from "../lib/appQueryClient";
import { SignOutOtherBrowsersDialog } from "../components/layout/SignOutOtherBrowsersDialog";
import { Avatar } from "../components/ui/Avatar";
import { Button } from "../components/ui/Button";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { changePassword } from "../lib/api";
import { setThemePreference, useThemePreference, type ThemePreference } from "../lib/theme";
import {
  hasEncryptedVault,
  hasUnlockedXmtpKey,
  resetLocalXmtpIdentity,
} from "../lib/xmtpLocalIdentity";
import { useAuthStore } from "../stores/authStore";
import "../styles-workspace.css";
import "./SettingsPage.css";

const RESET_WORD = "重设";

const themeChoices: readonly { value: ThemePreference; label: string; help: string }[] = [
  { value: "system", label: "跟随系统", help: "手机或电脑换色时一起换" },
  { value: "light", label: "浅色", help: "明亮纸面" },
  { value: "dark", label: "深色", help: "柔和暗色" },
];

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
  const [passwordError, setPasswordError] = useState("");
  const [passwordDone, setPasswordDone] = useState(false);
  const [otherBrowsersOpen, setOtherBrowsersOpen] = useState(false);
  const [confirmingLogout, setConfirmingLogout] = useState(false);
  const [confirmingReset, setConfirmingReset] = useState(false);
  const [resetConfirmation, setResetConfirmation] = useState("");
  const [vaultExists, setVaultExists] = useState(() => hasEncryptedVault());
  const [unlocked, setUnlocked] = useState(() => hasUnlockedXmtpKey());

  async function submitPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPasswordError("");
    setPasswordDone(false);
    if (newPassword.length < 8) {
      setPasswordError("新密码至少需要 8 位字符。");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError("两次输入的新密码不一致。");
      return;
    }
    setPasswordBusy(true);
    try {
      await changePassword({ current_password: currentPassword, new_password: newPassword });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPasswordDone(true);
    } catch (error) {
      setPasswordError(error instanceof Error && error.message ? error.message : "修改密码失败，请重试。");
    } finally {
      setPasswordBusy(false);
    }
  }

  function cancelReset() {
    setConfirmingReset(false);
    setResetConfirmation("");
  }

  function confirmReset() {
    if (resetConfirmation.trim() !== RESET_WORD) return;
    resetLocalXmtpIdentity();
    setVaultExists(hasEncryptedVault());
    setUnlocked(hasUnlockedXmtpKey());
    cancelReset();
  }

  return (
    <AppShell>
      <div className="settings-page">
        <header className="settings-page__head">
          <div>
            <h1>设置</h1>
            <p>账号、外观和这台设备上的加密恢复，都集中在这里。</p>
          </div>
        </header>

        <section className="settings-card settings-profile" aria-labelledby="settings-profile-title">
          <AgentGlassBackdrop />
          <Avatar actor="me" name={name} size="lg" />
          <div>
            <h2 id="settings-profile-title">{name}</h2>
            <p>账号名：{user?.username || "未知"}</p>
            {user?.email ? <p>邮箱：{user.email}</p> : <p>未绑定邮箱</p>}
          </div>
        </section>

        <section className="settings-card" aria-labelledby="settings-theme-title">
          <AgentGlassBackdrop />
          <div className="settings-card__head">
            <div>
              <h2 id="settings-theme-title">外观</h2>
              <p>选择 Parlor 在这台设备上的颜色。</p>
            </div>
          </div>
          <div className="settings-theme-grid" role="group" aria-label="外观">
            {themeChoices.map((choice) => (
              <button
                key={choice.value}
                type="button"
                className="settings-theme-choice"
                aria-pressed={theme === choice.value}
                onClick={() => setThemePreference(choice.value)}
              >
                <span>{choice.label}</span>
                <small>{choice.help}</small>
                {theme === choice.value ? <Check size={15} strokeWidth={2.2} aria-hidden="true" /> : null}
              </button>
            ))}
          </div>
        </section>

        <section className="settings-card" aria-labelledby="settings-password-title">
          <AgentGlassBackdrop />
          <div className="settings-card__head">
            <div>
              <h2 id="settings-password-title"><Lock size={17} aria-hidden="true" />登录密码</h2>
              <p>改密码后，其他电脑和手机会退出登录；这台浏览器保持登录。</p>
            </div>
          </div>
          <form className="settings-form" onSubmit={(event) => void submitPassword(event)}>
            <label>
              当前密码
              <input className="input" type="password" value={currentPassword} autoComplete="current-password" required
                onChange={(event) => setCurrentPassword(event.target.value)} disabled={passwordBusy} />
            </label>
            <label>
              新密码
              <input className="input" type="password" value={newPassword} autoComplete="new-password" minLength={8} required
                onChange={(event) => setNewPassword(event.target.value)} disabled={passwordBusy} />
            </label>
            <label>
              再输入一次新密码
              <input className="input" type="password" value={confirmPassword} autoComplete="new-password" minLength={8} required
                onChange={(event) => setConfirmPassword(event.target.value)} disabled={passwordBusy} />
            </label>
            {passwordError ? <p className="settings-error" role="alert">{passwordError}</p> : null}
            {passwordDone ? <p className="settings-success" role="status">密码已修改，其他浏览器已退出。</p> : null}
            <div className="settings-actions">
              <Button type="submit" loading={passwordBusy} disabled={!currentPassword || !newPassword || !confirmPassword}>保存新密码</Button>
            </div>
          </form>
        </section>

        <section className="settings-card" aria-labelledby="settings-encryption-title">
          <AgentGlassBackdrop />
          <div className="settings-card__head">
            <div>
              <h2 id="settings-encryption-title"><KeyRound size={17} aria-hidden="true" />加密恢复</h2>
              <p>房间口令只保存在这台设备上。忘记口令时，平台无法替你找回。</p>
            </div>
          </div>
          <div className="settings-fact-list">
            <div><span>这台设备的房间锁</span><strong>{vaultExists ? "已设置" : "还没有设置"}</strong></div>
            <div><span>当前状态</span><strong>{unlocked ? "本页已解开" : "未解开"}</strong></div>
          </div>
          {!confirmingReset ? (
            <div className="settings-actions">
              <Button variant="secondary" onClick={() => setConfirmingReset(true)}>忘记口令，重设房间锁</Button>
            </div>
          ) : (
            <div className="settings-danger-panel">
              <h3>高危操作：重设这台设备的房间锁？</h3>
              <p>重设后，这台设备上旧的加密聊天记录无法找回。其他设备不受影响。</p>
              <label htmlFor="settings-reset-confirmation">输入「{RESET_WORD}」确认你已明白</label>
              <input
                id="settings-reset-confirmation"
                className="input"
                value={resetConfirmation}
                onChange={(event) => setResetConfirmation(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key !== "Enter" || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
                  event.preventDefault();
                  confirmReset();
                }}
                placeholder={RESET_WORD}
                autoComplete="off"
              />
              <div className="settings-actions">
                <Button variant="secondary" onClick={cancelReset}>取消</Button>
                <Button variant="danger" onClick={confirmReset} disabled={resetConfirmation.trim() !== RESET_WORD}>确认重设</Button>
              </div>
            </div>
          )}
        </section>

        <section className="settings-card" aria-labelledby="settings-sessions-title">
          <AgentGlassBackdrop />
          <div className="settings-card__head">
            <div>
              <h2 id="settings-sessions-title"><MonitorSmartphone size={17} aria-hidden="true" />登录设备</h2>
              <p>看不到设备清单时，也可以先让其他浏览器失效。</p>
            </div>
          </div>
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

        <details className="settings-advanced">
          <summary>更多说明</summary>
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

export function SettingsPage() {
  return <AppQueryProvider><SettingsPageContent /></AppQueryProvider>;
}

export default SettingsPage;
