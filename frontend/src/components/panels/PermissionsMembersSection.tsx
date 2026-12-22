import { useMemo, useRef, useState } from "react";
import { ShieldCheck, UserPlus, Users, X } from "lucide-react";
import { describeMemberAccessInPlainLanguage } from "../../lib/domain/commandPaletteAndPermissions";
import {
  formatTechnicalAddressPreview,
  presentRoomMember,
  sortRoomMembers,
  summarizeMemberCounts,
} from "../../lib/domain/roomPermissionsMembers";
import { hasUnlockedXmtpKey } from "../../lib/xmtpLocalIdentity";
import { planMemberRemoval, revocationTargetLabel, ROLE_LABELS } from "./permissionsPanelShared";
import { ConfirmInline } from "../ui/ConfirmInline";
import type { PermissionsPanelController } from "./usePermissionsPanelController";

type PendingRoleChange = { userId: string; role: string; name: string };
type PendingRemoval = { userId: string; name: string };

type PermissionsMembersSectionProps = PermissionsPanelController;

export function PermissionsMembersSection({
  section,
  effectiveIsOwner,
  inviteUsername,
  setInviteUsername,
  inviteRole,
  setInviteRole,
  loading,
  loadError,
  message,
  removeError,
  isEncrypted,
  activeRevocations,
  revocationUi,
  revocationBusyId,
  removingId,
  members,
  myMember,
  boundAddress,
  addressMismatch,
  bindingAddress,
  bindFeedback,
  confirmRemoveId,
  setConfirmRemoveId,
  handleInvite,
  settleOneRevocation,
  refreshRevocations,
  handleBindAddress,
  handleRoleChange,
  handleRemove,
}: PermissionsMembersSectionProps) {
  const [pendingRoleChange, setPendingRoleChange] = useState<PendingRoleChange | null>(null);
  const [roleChangeBusy, setRoleChangeBusy] = useState(false);
  const [pendingRemoval, setPendingRemoval] = useState<PendingRemoval | null>(null);
  const roleSelectRefs = useRef(new Map<string, HTMLSelectElement>());
  const removeButtonRefs = useRef(new Map<string, HTMLButtonElement>());

  const sortedMembers = useMemo(() => sortRoomMembers(members), [members]);
  const memberCounts = useMemo(() => summarizeMemberCounts(members, isEncrypted), [members, isEncrypted]);
  const boundPreview = formatTechnicalAddressPreview(boundAddress);

  const focusRoleSelect = (userId: string) => {
    window.requestAnimationFrame(() => roleSelectRefs.current.get(userId)?.focus({ preventScroll: true }));
  };

  const focusRemoveButton = (userId: string) => {
    window.requestAnimationFrame(() => removeButtonRefs.current.get(userId)?.focus({ preventScroll: true }));
  };

  const confirmRoleChange = async () => {
    if (!pendingRoleChange || roleChangeBusy) return;
    setRoleChangeBusy(true);
    const changed = await handleRoleChange(pendingRoleChange.userId, pendingRoleChange.role);
    setRoleChangeBusy(false);
    if (changed) {
      const userId = pendingRoleChange.userId;
      setPendingRoleChange(null);
      focusRoleSelect(userId);
    }
  };

  return (
    <section className="permissions-section-card permissions-members" aria-labelledby="permissions-members-heading">
      <div className="permissions-section-card__header">
        <span id="permissions-members-heading" className="permissions-section-card__heading">
          <Users size={15} strokeWidth={1.9} aria-hidden="true" />
          <span>房间成员</span>
        </span>
        <span className="permissions-section-card__meta">{memberCounts.headline}</span>
      </div>

      {(!section || effectiveIsOwner) && (
        <div className="field">
          <label className="permissions-add-member__label">
            <UserPlus size={14} strokeWidth={1.8} aria-hidden="true" />
            <span>按用户名添加成员</span>
          </label>
          <div className="permissions-add-member__controls">
            <input
              className="input"
              value={inviteUsername}
              onChange={(e) => setInviteUsername(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void handleInvite()}
              placeholder="输入对方用户名…"
              aria-label="对方用户名"
            />
            <select
              className="role-select"
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value as typeof inviteRole)}
              aria-label="新成员角色"
            >
              <option value="member">成员</option>
              <option value="viewer">观察者</option>
            </select>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => void handleInvite()}
              disabled={!inviteUsername.trim() || loading}
            >
              添加
            </button>
          </div>
        </div>
      )}

      {loadError && <p className="panel-error permissions-feedback-text">{loadError}</p>}
      {message && <p className="ok-text permissions-feedback-text">{message}</p>}
      {removeError && <p className="panel-error permissions-feedback-text">{removeError}</p>}

      {isEncrypted && activeRevocations.length > 0 && (
        <div role="status" className="permissions-revocation-banner">
          <strong className="permissions-revocation-banner__title">权限收回还没有完成</strong>
          <span className="permissions-revocation-banner__body">
            房间权限已经收回。加密群核对完成前，房间会暂停向旧群发送新消息。
          </span>
          {activeRevocations.map((revocation) => {
            const ui = revocationUi[revocation.id];
            const canRetry = Boolean(revocation.target_xmtp_address) && revocationBusyId !== revocation.id;
            return (
              <div key={revocation.id} className="permissions-revocation-banner__row">
                <span className="permissions-revocation-banner__label">
                  {revocationTargetLabel(revocation, members)}：{ui?.message ?? "等待重新核对加密群成员"}
                </span>
                {revocation.target_xmtp_address && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm permissions-revocation-banner__retry"
                    disabled={!canRetry || Boolean(removingId)}
                    onClick={() => void settleOneRevocation(revocation).then(() => refreshRevocations())}
                  >
                    {revocationBusyId === revocation.id ? "正在核对…" : "重新核对并移出"}
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}

      {loading && members.length === 0 && <p className="panel-empty">加载中…</p>}
      {!loading && members.length === 0 && !loadError && <p className="panel-empty">暂无成员</p>}

      {/* ── 我的设备加密状态 ── */}
      {isEncrypted && myMember && (
        <div className="permissions-binding-card">
          <div className="permissions-binding-card__row">
            <span
              className={`permissions-binding-card__status${boundAddress ? "" : " permissions-binding-card__status--pending"}`}
            >
              <ShieldCheck size={14} strokeWidth={1.9} aria-hidden="true" />
              <span>{boundAddress ? "已绑定这台设备的加密身份" : "当前设备尚未绑定加密身份"}</span>
            </span>
            {addressMismatch && (
              <button
                type="button"
                className="btn btn-ghost btn-sm permissions-binding-card__action"
                disabled={bindingAddress || !hasUnlockedXmtpKey()}
                onClick={() => void handleBindAddress()}
                title={hasUnlockedXmtpKey() ? "用本机身份签名后绑定" : "请先在聊天区解锁加密身份"}
              >
                {bindingAddress ? "签名绑定中…" : "绑定这台设备"}
              </button>
            )}
          </div>
          {bindFeedback && (
            <span className={bindFeedback.kind === "ok" ? "ok-text" : "panel-error"}>
              {bindFeedback.text}
            </span>
          )}
          {boundPreview && (
            <details className="permissions-tech-details">
              <summary className="permissions-tech-details__summary">技术详情</summary>
              <div className="permissions-tech-details__body">
                <span>
                  设备加密地址：<code>{boundPreview}</code>
                </span>
              </div>
            </details>
          )}
        </div>
      )}

      {sortedMembers.length > 0 && (
        <div className="permissions-members-list">
          {sortedMembers.map((m) => {
            const view = presentRoomMember(m, isEncrypted);
            const fallbackName = m.display_name || m.username || m.user_id;
            return (
              <div key={m.user_id} className="permissions-member-item">
                <div className="permission-row pd-row">
                  <span
                    className={`permissions-member-avatar${view.isAssistant ? " permissions-member-avatar--assistant" : ""}`}
                    aria-hidden="true"
                  >
                    {view.avatarChar}
                  </span>
                  <div className="permission-row__info">
                    <div className="permissions-member-name-row">
                      <strong>{view.displayName}</strong>
                      {view.isAssistant && (
                        <span className="permissions-pill permissions-pill--neutral">助手</span>
                      )}
                      {view.category === "owner" && (
                        <span className="permissions-pill permissions-pill--ok">房主</span>
                      )}
                    </div>
                    <small>
                      {view.handle && <span>{view.handle}</span>}
                      {view.encryptionLabel && (
                        <span
                          className={`permissions-address-state${view.encryptionStatus === "pending" ? " permissions-address-state--pending" : ""}`}
                        >
                          {view.handle ? "· " : ""}
                          {view.encryptionLabel}
                        </span>
                      )}
                    </small>
                  </div>
                  <select
                    ref={(element) => {
                      if (element) roleSelectRefs.current.set(m.user_id, element);
                      else roleSelectRefs.current.delete(m.user_id);
                    }}
                    value={pendingRoleChange?.userId === m.user_id ? pendingRoleChange.role : m.role}
                    onChange={(event) => {
                      const nextRole = event.target.value;
                      if (nextRole === m.role) return;
                      setPendingRemoval(null);
                      setPendingRoleChange({
                        userId: m.user_id,
                        role: nextRole,
                        name: fallbackName,
                      });
                    }}
                    className="role-select"
                    aria-label={`${view.displayName}的角色`}
                    title={describeMemberAccessInPlainLanguage({ role: m.role, isAssistant: view.isAssistant, isEncrypted, hasEncryptionAddress: view.hasEncryptionAddress })}
                    disabled={!effectiveIsOwner || roleChangeBusy}
                  >
                    <option value="owner">{ROLE_LABELS.owner}</option>
                    <option value="member">{ROLE_LABELS.member}</option>
                    <option value="viewer">{ROLE_LABELS.viewer}</option>
                  </select>
                  {effectiveIsOwner && m.role !== "owner" && (
                    <button
                      type="button"
                      ref={(element) => {
                        if (element) removeButtonRefs.current.set(m.user_id, element);
                        else removeButtonRefs.current.delete(m.user_id);
                      }}
                      className="icon-btn permissions-member-remove"
                      aria-label={`移除 ${fallbackName}`}
                      disabled={removingId === m.user_id || revocationBusyId !== null}
                      onClick={() => {
                        setPendingRoleChange(null);
                        const name = fallbackName;
                        if (planMemberRemoval(m, isEncrypted) === "direct") setPendingRemoval({ userId: m.user_id, name });
                        else void handleRemove(m);
                      }}
                      title="移除成员"
                    >
                      <X size={15} strokeWidth={1.9} aria-hidden="true" />
                    </button>
                  )}
                </div>
                {pendingRoleChange?.userId === m.user_id && (
                  <ConfirmInline
                    loading={roleChangeBusy}
                    confirmLabel="确认修改"
                    confirmVariant="primary"
                    onCancel={() => {
                      setPendingRoleChange(null);
                      focusRoleSelect(m.user_id);
                    }}
                    onConfirm={() => void confirmRoleChange()}
                  >
                    要把 {pendingRoleChange.name} 改为{ROLE_LABELS[pendingRoleChange.role] ?? pendingRoleChange.role}吗？这会马上改变对方在房间里能做的事。
                  </ConfirmInline>
                )}
                {pendingRemoval?.userId === m.user_id && (
                  <ConfirmInline
                    loading={removingId === m.user_id}
                    confirmLabel="确认移出"
                    onCancel={() => {
                      setPendingRemoval(null);
                      focusRemoveButton(m.user_id);
                    }}
                    onConfirm={() => {
                      void handleRemove(m).then((removed) => {
                        if (removed) setPendingRemoval(null);
                      });
                    }}
                  >
                    要把 {pendingRemoval.name} 移出房间吗？对方会马上失去房间权限；加密房间还会继续核对其加密群访问。
                  </ConfirmInline>
                )}
                {revocationUi[m.user_id] && (
                  <div
                    role="status"
                    className={`permissions-revocation-status${revocationUi[m.user_id].state === "done" ? " permissions-revocation-status--done" : ""}`}
                  >
                    {revocationUi[m.user_id].message}
                  </div>
                )}
                {confirmRemoveId === m.user_id && (
                  <div className="permissions-missing-addr-confirm">
                    <span className="permissions-missing-addr-confirm__text">
                      该成员未登记加密地址。删除后房间权限会立刻收回，但系统无法自动核实
                      对方是否仍在加密群；核对完成前，房间会暂停向旧群发送新消息。
                    </span>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm permissions-missing-addr-confirm__btn"
                      onClick={() => void handleRemove(m)}
                    >
                      仍要移出并记录
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm permissions-missing-addr-confirm__btn"
                      onClick={() => {
                        setConfirmRemoveId(null);
                        focusRemoveButton(m.user_id);
                      }}
                    >
                      取消
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
