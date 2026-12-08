import { KeyRound, Link2, Shield } from "lucide-react";
import type { RoomInviteView } from "../../lib/localHelper";
import { CopyButton } from "../CopyButton";
import { inviteLinkSummary, KNOWN_SCOPE_OPTIONS } from "./permissionsPanelShared";
import type { PermissionsPanelController } from "./usePermissionsPanelController";

type PermissionsInviteSectionProps = PermissionsPanelController;

export function PermissionsInviteSection({
  roomId,
  inviteRole,
  setInviteRole,
  invRequiresApproval,
  setInvRequiresApproval,
  creatingLink,
  linkError,
  generatedInvite,
  showGeneratedInviteUrl,
  setShowGeneratedInviteUrl,
  invMaxUses,
  setInvMaxUses,
  invScopeChecks,
  setInvScopeChecks,
  invCustomScope,
  setInvCustomScope,
  invites,
  revokingToken,
  directAddress,
  setDirectAddress,
  addingDirect,
  directFeedback,
  xmtpClient,
  xmtpGroupId,
  handleGenerateInviteLink,
  handleCopyGeneratedInvite,
  handleRevokeInvite,
  handleDirectAdd,
}: PermissionsInviteSectionProps) {
  function inviteStatusLabel(inv: RoomInviteView): string {
    if (inv.revoked_at) return "已吊销";
    const remaining = (inv.max_uses ?? 1) - (inv.use_count ?? 0);
    if (remaining <= 0) return "已用完";
    if (inv.is_expired) return "已过期";
    return `剩余 ${remaining} 次`;
  }

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: 12,
        padding: "12px",
        borderRadius: 12,
        background: "var(--bg-canvas)",
        border: "1px solid var(--border-1)",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
        <Shield size={14} strokeWidth={1.9} style={{ color: "var(--info)" }} />
        <strong style={{ fontSize: 13, color: "var(--text-1)" }}>创建邀请链接</strong>
      </div>
      <p style={{ fontSize: 12, color: "var(--text-2)", lineHeight: 1.5 }}>对方打开链接、登录后即可加入。</p>

      <div role="radiogroup" aria-label="受邀人角色" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text-1)" }}>受邀人可以做什么</span>
        <label
          style={{
            display: "flex",
            alignItems: "flex-start",
            gap: 8,
            padding: "8px 10px",
            borderRadius: 9,
            border: "1px solid var(--border-1)",
            background: inviteRole === "member" ? "var(--bg-surface)" : "transparent",
            cursor: "pointer",
          }}
        >
          <input
            type="radio"
            name={`invite-role-${roomId}`}
            checked={inviteRole === "member"}
            onChange={() => setInviteRole("member")}
          />
          <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <strong style={{ fontSize: 12.5, color: "var(--text-1)" }}>可以一起聊并带自己的助手</strong>
            <small style={{ fontSize: 11.5, color: "var(--text-2)" }}>适合一起工作的成员</small>
          </span>
        </label>
        <label
          style={{
            display: "flex",
            alignItems: "flex-start",
            gap: 8,
            padding: "8px 10px",
            borderRadius: 9,
            border: "1px solid var(--border-1)",
            background: inviteRole === "viewer" ? "var(--bg-surface)" : "transparent",
            cursor: "pointer",
          }}
        >
          <input
            type="radio"
            name={`invite-role-${roomId}`}
            checked={inviteRole === "viewer"}
            onChange={() => setInviteRole("viewer")}
          />
          <span style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <strong style={{ fontSize: 12.5, color: "var(--text-1)" }}>只能看</strong>
            <small style={{ fontSize: 11.5, color: "var(--text-2)" }}>适合只需要阅读进度的人</small>
          </span>
        </label>
        <span style={{ fontSize: 11.5, color: "var(--text-3)", lineHeight: 1.45 }}>
          只有房主可以管理房间；邀请链接不会交出管理权。
        </span>
      </div>

      <label style={{ fontSize: 12.5, color: "var(--text-1)", display: "flex", alignItems: "center", gap: 6 }}>
        <input
          type="checkbox"
          checked={invRequiresApproval}
          onChange={(e) => setInvRequiresApproval(e.target.checked)}
        />
        需要房主批准后才能加入
      </label>

      <button
        type="button"
        className="btn btn-primary btn-sm"
        onClick={() => void handleGenerateInviteLink()}
        disabled={creatingLink}
        style={{ width: "100%", justifyContent: "center" }}
      >
        <Link2 size={14} strokeWidth={2} />
        <span>{creatingLink ? "正在生成…" : "生成并复制邀请链接"}</span>
      </button>

      {linkError && <p className="panel-error">{linkError}</p>}

      {generatedInvite && (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 8,
            padding: "10px",
            borderRadius: 10,
            background: "var(--bg-surface)",
            border: generatedInvite.copyState === "copied" ? "1px solid var(--ok-border)" : "1px solid var(--border-1)",
          }}
        >
          <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <strong style={{ fontSize: 12.5, color: "var(--text-1)" }}>专属邀请链接已生成</strong>
            <span
              style={{
                fontSize: 12,
                fontWeight: generatedInvite.copyState === "copied" ? 600 : 500,
                color: generatedInvite.copyState === "copied" ? "var(--ok)" : "var(--text-2)",
              }}
            >
              {generatedInvite.copyState === "copied" ? "邀请链接已复制，可直接发给对方" : "复制后可直接发给对方"}
            </span>
            <small style={{ fontSize: 11.5, color: "var(--text-3)" }}>{inviteLinkSummary(generatedInvite.url)}</small>
          </div>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => void handleCopyGeneratedInvite()}
            style={{ width: "100%", fontSize: 11.5, padding: "5px 10px" }}
          >
            {generatedInvite.copyState === "copied" ? "再次复制" : "复制邀请链接"}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            aria-expanded={showGeneratedInviteUrl}
            onClick={() => setShowGeneratedInviteUrl((current) => !current)}
            style={{ alignSelf: "flex-start", fontSize: 11, padding: "2px 6px" }}
          >
            {showGeneratedInviteUrl ? "收起完整链接" : "查看完整链接"}
          </button>
          {showGeneratedInviteUrl && (
            <code
              style={{
                fontSize: 11.5,
                color: "var(--text-1)",
                overflowWrap: "anywhere",
                lineHeight: 1.45,
                padding: "7px 8px",
                borderRadius: 7,
                background: "var(--bg-canvas)",
                border: "1px solid var(--border-1)",
              }}
            >
              {generatedInvite.url}
            </code>
          )}
        </div>
      )}

      <details style={{ borderTop: "1px solid var(--border-1)", paddingTop: 10 }}>
        <summary style={{ cursor: "pointer", fontSize: 12, fontWeight: 600, color: "var(--text-1)" }}>高级选项</summary>
        <div style={{ display: "flex", flexDirection: "column", gap: 12, marginTop: 10 }}>
          <label style={{ fontSize: 12, color: "var(--text-1)", display: "flex", alignItems: "center", gap: 4 }}>
            可用次数
            <input
              className="input"
              type="number"
              min={1}
              max={32}
              value={invMaxUses}
              onChange={(e) => setInvMaxUses(Number(e.target.value))}
              style={{ width: 64, fontSize: 12.5 }}
            />
          </label>

          <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
            <span style={{ fontSize: 12, color: "var(--text-2)" }}>
              给助手的建议事项（只是建议；真正能不能做，由每台电脑上的主人规则决定）：
            </span>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {KNOWN_SCOPE_OPTIONS.map((scope) => (
                <label
                  key={scope}
                  style={{ fontSize: 12, color: "var(--text-1)", display: "flex", alignItems: "center", gap: 3 }}
                >
                  <input
                    type="checkbox"
                    checked={invScopeChecks.includes(scope)}
                    onChange={(e) =>
                      setInvScopeChecks((prev) =>
                        e.target.checked ? [...prev, scope] : prev.filter((s) => s !== scope),
                      )
                    }
                  />
                  <code style={{ fontSize: 11 }}>{scope}</code>
                </label>
              ))}
            </div>
            <input
              className="input"
              value={invCustomScope}
              onChange={(e) => setInvCustomScope(e.target.value)}
              placeholder="自定义范围（空格或逗号分隔；支付/凭据类范围会被自动忽略）"
              style={{ fontSize: 12, fontFamily: "var(--font-mono-compact)" }}
            />
          </div>

          {invites.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text-1)" }}>已有邀请</span>
              {invites.map((inv) => {
                const canRevoke = !inv.revoked_at && !inv.is_expired && (inv.use_count ?? 0) < (inv.max_uses ?? 1);
                return (
                  <div
                    key={inv.token}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 6,
                      fontSize: 11.5,
                      color: "var(--text-2)",
                      padding: "4px 0",
                    }}
                  >
                    <code
                      style={{
                        fontFamily: "var(--font-mono-compact)",
                        flex: 1,
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                      }}
                    >
                      {inv.token.slice(0, 10)}…
                    </code>
                    <span>{inviteStatusLabel(inv)}</span>
                    {inv.requires_approval && <span>· 需批准</span>}
                    {inv.role === "viewer" && <span>· 观察者</span>}
                    {canRevoke && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        disabled={revokingToken === inv.token}
                        onClick={() => void handleRevokeInvite(inv.token)}
                        style={{ fontSize: 11, padding: "2px 8px" }}
                      >
                        {revokingToken === inv.token ? "吊销中…" : "吊销"}
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          <div
            style={{
              paddingTop: 10,
              borderTop: "1px solid var(--border-1)",
              display: "flex",
              flexDirection: "column",
              gap: 6,
            }}
          >
            <label
              style={{
                fontSize: 12,
                fontWeight: 600,
                color: "var(--text-1)",
                display: "inline-flex",
                alignItems: "center",
                gap: 5,
              }}
            >
              <KeyRound size={13} strokeWidth={1.8} style={{ color: "var(--text-2)" }} />
              <span>按加密地址直接拉人入群</span>
            </label>
            <div style={{ display: "flex", gap: 6 }}>
              <input
                className="input"
                value={directAddress}
                onChange={(e) => setDirectAddress(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && directAddress.trim() && void handleDirectAdd()}
                placeholder="0x 开头的 42 位加密地址"
                style={{ fontSize: 12.5, fontFamily: "var(--font-mono-compact)" }}
              />
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={addingDirect || !directAddress.trim() || !xmtpClient || !xmtpGroupId}
                onClick={() => void handleDirectAdd()}
              >
                {addingDirect ? "加入中…" : "直接加入"}
              </button>
            </div>
            {!xmtpClient && (
              <span style={{ fontSize: 11.5, color: "var(--text-2)" }}>
                请先在聊天区解锁你的本机加密身份以启用直接拉群。
              </span>
            )}
            {directFeedback && (
              <p className={directFeedback.kind === "ok" ? "ok-text" : "panel-error"} style={{ fontSize: 12 }}>
                {directFeedback.text}
              </p>
            )}
          </div>

          <div
            style={{
              paddingTop: 10,
              borderTop: "1px solid var(--border-1)",
              display: "flex",
              flexDirection: "column",
              gap: 6,
              alignItems: "flex-start",
            }}
          >
            <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text-1)" }}>复制房间地址</span>
            <span style={{ fontSize: 11.5, color: "var(--text-2)", lineHeight: 1.45 }}>
              房间地址本身不授予入房权限，只适合发给已经获得授权的成员。
            </span>
            <CopyButton text={`${window.location.origin}/rooms/${encodeURIComponent(roomId)}`} label="复制房间地址" />
          </div>
        </div>
      </details>
    </div>
  );
}
