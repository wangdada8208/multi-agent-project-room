import { AppQueryProvider } from "../lib/appQueryClient";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import type { Client } from "@xmtp/browser-sdk";
import { ArrowLeft, ArrowRight, CheckCircle2, Lock, XCircle } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Button } from "../components/ui/Button";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { apiFetch, bindXmtpGroup } from "../lib/api";
import { deriveSetupPassphraseChecklist } from "../lib/domain/quickCommandConnect";
import { classifySetupStageStates } from "../lib/domain/approvalsAndWorkspaceHooks";
import {
  createLocalXmtpClient,
  hasEncryptedVault,
  unlockOrCreateInboxKey,
  XmtpIdentityError,
} from "../lib/xmtpLocalIdentity";
import type { Room } from "../types/chat";
import "../components/rooms/Rooms.css";
import "./SetupPage.css";

type StepState = "idle" | "running" | "done" | "failed";

function SetupPageContent() {
  const { roomId } = useParams();
  const navigate = useNavigate();

  const roomQuery = useQuery({
    queryKey: ["setup-room", roomId],
    queryFn: async () => {
      const res = await apiFetch(`/api/v1/rooms/${encodeURIComponent(roomId ?? "")}`);
      if (!res.ok) throw new Error("房间不存在或没有访问权限。");
      return (await res.json()).room as Room;
    },
    enabled: Boolean(roomId),
    retry: false,
  });

  const room = roomQuery.data ?? null;
  useDocumentTitle(room ? `${room.name} 设置 · Parlor` : "房间设置 · Parlor");
  const settingPassphrase = !hasEncryptedVault();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const passphraseCheck = deriveSetupPassphraseChecklist({
    password,
    isNewPassphrase: settingPassphrase,
  });
  const [stages, setStages] = useState<{ label: string; state: StepState }[]>([
    { label: "检查这台设备的口令", state: "idle" },
    { label: "给房间上锁", state: "idle" },
    { label: "准备进入房间", state: "idle" },
  ]);
  const stageSummary = classifySetupStageStates(stages);

  function setStage(idx: number, state: StepState) {
    setStages((prev) => prev.map((item, i) => (i === idx ? { ...item, state } : item)));
  }

  async function handleActivate() {
    if (!room || busy || !password || (settingPassphrase && password.length < 10)) return;
    setBusy(true);
    setError("");
    let client: Client<any> | null = null;
    try {
      setStage(0, "running");
      const key = await unlockOrCreateInboxKey(password);
      client = await createLocalXmtpClient(key);
      setStage(0, "done");

      if (!room.xmtp_group_id) {
        setStage(1, "running");
        const group = await client.conversations.createGroup([]);
        setStage(1, "done");

        setStage(2, "running");
        await bindXmtpGroup(room.id, group.id);
        setStage(2, "done");
      } else {
        setStage(1, "done");
        setStage(2, "done");
      }

      client.close();
      client = null;
      navigate(`/rooms/${encodeURIComponent(room.id)}`, { replace: true });
    } catch (err) {
      setError(
        err instanceof XmtpIdentityError && err.code === "incorrect-password"
          ? "口令不对，请检查后再试。"
          : "房间还没准备好，请稍后再试。",
      );
      setStages((prev) =>
        prev.map((item) => (item.state === "running" ? { ...item, state: "failed" } : item)),
      );
    } finally {
      client?.close();
      setBusy(false);
    }
  }

  return (
    <AppShell>
      <div className="wb-setup-page" data-glisse-backdrop="">
        <div>
          <Link to="/home" className="ui-button ui-button--ghost ui-button--sm">
            <ArrowLeft size={14} strokeWidth={1.9} />
            <span>返回房间</span>
          </Link>
        </div>

        {roomQuery.isLoading && (
          <div className="wb-rooms-state">
            <span className="ui-spinner" aria-hidden="true" />
            <p>正在加载房间信息…</p>
          </div>
        )}

        {roomQuery.isError && (
          <div className="wb-setup-card pd-card" role="alert">
            <h1>无法打开此房间</h1>
            <p>房间不存在或你没有访问权限。</p>
            <div className="wb-setup-actions">
              <Link to="/home" className="ui-button ui-button--primary ui-button--md">
                回到房间
              </Link>
            </div>
          </div>
        )}

        {room && (
          <section className="wb-setup-card pd-card">
            <h1>
              <Lock size={20} strokeWidth={1.9} aria-hidden="true" />
              <span>{room.xmtp_group_id ? "房间已准备好" : settingPassphrase ? "给房间上把锁" : "打开这台设备的房间锁"}</span>
            </h1>
            <p className="wb-setup-room-name">{room.name}</p>

            {room.xmtp_group_id ? (
              <div className="wb-setup-actions">
                <Button
                  variant="primary"
                  onClick={() => navigate(`/rooms/${encodeURIComponent(room.id)}`)}
                >
                  <span>进入房间</span>
                  <ArrowRight size={15} strokeWidth={2} />
                </Button>
              </div>
            ) : (
              <form className="wb-setup-form" onSubmit={(event) => {
                event.preventDefault();
                void handleActivate();
              }}>
                <div className="wb-setup-explainer" id="wb-setup-passphrase-help">
                  <p>聊天只在成员设备上解开，平台看不到内容。</p>
                  <p>口令不会发给服务器，只在这台设备使用。忘记口令无法找回，请记在安全的地方。</p>
                </div>
                <div className="wb-create-drawer__field">
                  <label className="wb-create-drawer__label" htmlFor="wb-setup-passphrase">
                    {settingPassphrase ? "设置口令" : "房间口令"}
                  </label>
                  <input
                    id="wb-setup-passphrase"
                    className="wb-create-drawer__input"
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={settingPassphrase ? "至少 10 个字符" : "输入房间口令"}
                    aria-describedby="wb-setup-passphrase-help wb-setup-passphrase-status"
                    autoComplete={settingPassphrase ? "new-password" : "current-password"}
                    minLength={settingPassphrase ? 10 : undefined}
                    required
                    disabled={busy}
                  />
                  <span
                    id="wb-setup-passphrase-status"
                    className={`wb-setup-field-hint${passphraseCheck.lengthOk && password ? " wb-setup-field-hint--ok" : ""}`}
                    role="status"
                  >
                    {passphraseCheck.hint}
                  </span>
                </div>

                {stages.some((s) => s.state !== "idle") && (
                  <div className="wb-setup-steps" aria-live="polite">
                    <p className="wb-setup-steps__summary">{stageSummary.summaryLabel}</p>
                    {stages.map((stage) => (
                      <div
                        key={stage.label}
                        className={`wb-setup-step ${
                          stage.state === "done"
                            ? "wb-setup-step--done"
                            : stage.state === "failed"
                              ? "wb-setup-step--failed"
                              : ""
                        }`}
                      >
                        {stage.state === "running" && <span className="ui-spinner" aria-hidden="true" />}
                        {stage.state === "done" && <CheckCircle2 size={15} strokeWidth={2} />}
                        {stage.state === "failed" && <XCircle size={15} strokeWidth={2} />}
                        <span>{stage.label}</span>
                      </div>
                    ))}
                  </div>
                )}

                {error && (
                  <div className="wb-create-drawer__error" role="alert">
                    {error}
                  </div>
                )}

                <div className="wb-setup-actions">
                  <Button
                    variant="primary"
                    loading={busy}
                    disabled={!password || (settingPassphrase && password.length < 10)}
                    type="submit"
                  >
                    <span>{settingPassphrase ? "保存并进入" : "解锁并进入"}</span>
                    <ArrowRight size={15} strokeWidth={2} />
                  </Button>
                  <Link
                    to={`/rooms/${encodeURIComponent(room.id)}`}
                    className="ui-button ui-button--ghost ui-button--md"
                  >
                    直接进入房间
                  </Link>
                </div>
              </form>
            )}
          </section>
        )}
      </div>
    </AppShell>
  );
}

export function SetupPage() {
  return <AppQueryProvider><SetupPageContent /></AppQueryProvider>;
}

export default SetupPage;
