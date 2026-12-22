import { useEffect, useId, useMemo, useRef, useState } from "react";
import { KeyRound, Link2, Shield } from "lucide-react";
import {
  classifyInviteHealth,
} from "../../lib/domain/commandPaletteAndPermissions";
import {
  countActiveInvites,
  plainScopeLabel,
  summarizeInvite,
} from "../../lib/domain/roomPermissionsMembers";
import type { RoomInviteView } from "../../lib/localHelper";
import { CopyButton } from "../CopyButton";
import { Button, type ButtonStatus } from "../ui/Button";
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
  const directAddressId = useId();
  const inviteCounts = useMemo(() => countActiveInvites(invites), [invites]);
  const [generateSucceeded, setGenerateSucceeded] = useState(false);
  const wasCreatingRef = useRef(false);
  useEffect(() => {
    if (wasCreatingRef.current && !creatingLink && generatedInvite && !linkError) {
      setGenerateSucceeded(true);
    } else if (creatingLink) {
      setGenerateSucceeded(false);
    }
    wasCreatingRef.current = creatingLink;
  }, [creatingLink, generatedInvite, linkError]);

  const generateStatus: ButtonStatus = creatingLink ? "loading" : generateSucceeded ? "success" : linkError ? "error" : "idle";
  const directStatus: ButtonStatus = addingDirect
    ? "loading"
    : directFeedback?.kind === "ok"
      ? "success"
      : directFeedback?.kind === "err"
        ? "error"
        : "idle";

  function inviteStatusLabel(inv: RoomInviteView): string {
    if (inv.revoked_at) return "已吊销";
    const remaining = (inv.max_uses ?? 1) - (inv.use_count ?? 0);
    if (remaining <= 0) return "已用完";
    if (inv.is_expired) return "已过期";
    return `剩余 ${remaining} 次`;
  }

  return (
    <section className="permissions-invite permissions-invite-card" aria-labelledby="permissions-invite-heading">
      <div className="permissions-invite__heading-row permissions-invite__heading-row--split">
        <span className="permissions-invite__heading-left">
          <Shield className="permissions-invite__heading-icon" size={15} strokeWidth={1.9} aria-hidden="true" />
          <strong id="permissions-invite-heading">创建邀请链接</strong>
        </span>
        {invites.length > 0 && (
          <span className="permissions-section-card__meta">{inviteCounts.headline}</span>
        )}
      </div>
      <p className="permissions-invite__intro">对方打开链接、登录后即可加入，随时可以撤销。</p>

      <div role="radiogroup" aria-label="受邀人角色" className="permissions-invite__roles">
        <span className="permissions-invite__label">受邀人可以做什么</span>
        <label className={`permissions-choice permissions-invite__role${inviteRole === "member" ? " permissions-invite__role--active" : ""}`}>
          <input
            type="radio"
            name={`invite-role-${roomId}`}
            checked={inviteRole === "member"}
            onChange={() => setInviteRole("member")}
          />
          <span className="permissions-invite__role-copy">
            <strong>可以一起聊并带自己的助手</strong>
            <small>适合一起工作的成员</small>
          </span>
        </label>
        <label className={`permissions-choice permissions-invite__role${inviteRole === "viewer" ? " permissions-invite__role--active" : ""}`}>
          <input
            type="radio"
            name={`invite-role-${roomId}`}
            checked={inviteRole === "viewer"}
            onChange={() => setInviteRole("viewer")}
          />
          <span className="permissions-invite__role-copy">
            <strong>只能看</strong>
            <small>适合只需要阅读进度的人</small>
          </span>
        </label>
        <span className="permissions-invite__fine-print">只有房主可以管理房间；邀请链接不会交出管理权。</span>
      </div>

      <label className="permissions-approval-check permissions-invite__approval">
        <input
          type="checkbox"
          checked={invRequiresApproval}
          onChange={(e) => setInvRequiresApproval(e.target.checked)}
        />
        需要房主批准后才能加入
      </label>

      <Button
        type="button"
        variant="primary"
        size="sm"
        className="permissions-invite__generate"
        onClick={() => void handleGenerateInviteLink()}
        status={generateStatus}
        loadingLabel="正在生成…"
      >
        <Link2 size={14} strokeWidth={2} aria-hidden="true" />
        <span>生成并复制邀请链接</span>
      </Button>

      {linkError && <p className="panel-error permissions-feedback-text t-alert-reveal" role="alert">{linkError}</p>}

      {generatedInvite && (
        <div className={`permissions-generated permissions-invite__generated${generatedInvite.copyState === "copied" ? " permissions-invite__generated--copied" : ""}`}>
          <div className="permissions-invite__generated-copy">
            <strong>专属邀请链接已生成</strong>
            <span className={`permissions-invite__copy-state${generatedInvite.copyState === "copied" ? " permissions-invite__copy-state--copied" : ""}`} role="status">
              {generatedInvite.copyState === "copied" ? "邀请链接已复制，可直接发给对方" : "复制后可直接发给对方"}
            </span>
            <small>{inviteLinkSummary(generatedInvite.url)}</small>
          </div>
          <button
            type="button"
            className="btn btn-primary btn-sm permissions-invite__copy-action"
            onClick={() => void handleCopyGeneratedInvite()}
          >
            {generatedInvite.copyState === "copied" ? "再次复制" : "复制邀请链接"}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm permissions-invite__reveal"
            aria-expanded={showGeneratedInviteUrl}
            onClick={() => setShowGeneratedInviteUrl((current) => !current)}
          >
            {showGeneratedInviteUrl ? "收起完整链接" : "查看完整链接"}
          </button>
          {showGeneratedInviteUrl && (
            <code className="permissions-invite__full-link">{generatedInvite.url}</code>
          )}
        </div>
      )}

      {invites.length > 0 && (
        <div className="permissions-invite__existing">
          <span className="permissions-invite__label">已有邀请</span>
          <div className="permissions-invite__existing-list">
            {invites.map((inv) => {
              const summary = summarizeInvite(inv);
              const health = classifyInviteHealth({
                maxUses: inv.max_uses,
                useCount: inv.use_count,
                expiresAt: inv.expires_at,
                isExpired: inv.is_expired,
                revokedAt: inv.revoked_at,
              });
              return (
                <div key={inv.token} className="permissions-invite__existing-card" data-invite-health={health.kind}>
                  <div className="permissions-invite__existing-info">
                    <div className="permissions-invite__existing-top">
                      <span
                        className={`permissions-pill permissions-pill--${summary.tone}`}
                        title={inviteStatusLabel(inv)}
                      >
                        {summary.badgeLabel}
                      </span>
                      <span className="permissions-pill permissions-pill--neutral">{summary.roleLabel}</span>
                      {summary.needsApprovalLabel && (
                        <span className="permissions-pill permissions-pill--warn">{summary.needsApprovalLabel}</span>
                      )}
                      <span className="permissions-invite__existing-mask">{summary.tokenMask}</span>
                    </div>
                    <span className="permissions-invite__existing-detail" title={health.detail}>{summary.detailText}</span>
                  </div>
                  {summary.canRevoke && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="permissions-invite__revoke"
                      status={revokingToken === inv.token ? "loading" : "idle"}
                      loadingLabel="撤销中…"
                      onClick={() => void handleRevokeInvite(inv.token)}
                    >
                      撤销
                    </Button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      <details className="permissions-invite__advanced">
        <summary className="permissions-advanced-summary">高级选项</summary>
        <div className="permissions-invite__advanced-body">
          <label className="permissions-invite__uses">
            可用次数
            <input
              className="input"
              type="number"
              min={1}
              max={32}
              value={invMaxUses}
              onChange={(e) => setInvMaxUses(Number(e.target.value))}
            />
          </label>

          <div className="permissions-invite__scopes">
            <span>
              给助手的建议事项（只是建议；真正能不能做，由每台电脑上的主人规则决定）：
            </span>
            <div className="permissions-invite__scope-list">
              {KNOWN_SCOPE_OPTIONS.map((scope) => (
                <label key={scope} className="permissions-invite__scope">
                  <input
                    type="checkbox"
                    checked={invScopeChecks.includes(scope)}
                    onChange={(e) =>
                      setInvScopeChecks((prev) =>
                        e.target.checked ? [...prev, scope] : prev.filter((s) => s !== scope),
                      )
                    }
                  />
                  <span>{plainScopeLabel(scope)}</span>
                  <code>{scope}</code>
                </label>
              ))}
            </div>
            <input
              className="input permissions-invite__custom-scope"
              aria-label="自定义建议事项"
              value={invCustomScope}
              onChange={(e) => setInvCustomScope(e.target.value)}
              placeholder="自定义事项（空格或逗号分隔；支付/凭据类会被自动忽略）"
            />
          </div>

          <div className="permissions-invite__direct">
            <label htmlFor={directAddressId} className="permissions-invite__label permissions-invite__direct-label">
              <KeyRound size={13} strokeWidth={1.8} aria-hidden="true" />
              <span>按加密地址直接拉人入群</span>
            </label>
            <div className="permissions-direct-add">
              <input
                id={directAddressId}
                className="input permissions-invite__direct-input"
                value={directAddress}
                onChange={(e) => setDirectAddress(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && directAddress.trim() && void handleDirectAdd()}
                placeholder="0x 开头的 42 位加密地址"
              />
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="permissions-direct-add__button"
                status={directStatus}
                loadingLabel="加入中…"
                disabled={!directAddress.trim() || !xmtpClient || !xmtpGroupId}
                onClick={() => void handleDirectAdd()}
              >
                直接加入
              </Button>
            </div>
            {!xmtpClient && (
              <span className="permissions-invite__fine-print">
                请先在聊天区解锁你的本机加密身份以启用直接拉群。
              </span>
            )}
            {directFeedback && (
              <p className={`permissions-invite__direct-feedback ${directFeedback.kind === "ok" ? "ok-text" : "panel-error"}`}>
                {directFeedback.text}
              </p>
            )}
          </div>

          <div className="permissions-invite__address">
            <span className="permissions-invite__label">复制房间地址</span>
            <span className="permissions-invite__fine-print">
              房间地址本身不授予入房权限，只适合发给已经获得授权的成员。
            </span>
            <CopyButton text={`${window.location.origin}/rooms/${encodeURIComponent(roomId)}`} label="复制房间地址" />
          </div>
        </div>
      </details>
    </section>
  );
}
