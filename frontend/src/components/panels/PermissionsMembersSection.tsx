import { useRef, useState } from "react";
import { UserPlus, X } from "lucide-react";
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
  unlockedAddress,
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
    <div className="permissions-members">
      {(!section || effectiveIsOwner) && (
        <div className="field">
          <label style={{ display: "inline-flex", alignItems: "center", gap: 5, color: "var(--text-1)" }}>
            <UserPlus size={14} strokeWidth={1.8} />
            <span>按用户名添加成员</span>
          </label>
          <div className="permissions-add-member__controls">
            <input
              className="input"
              value={inviteUsername}
              onChange={(e) => setInviteUsername(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void handleInvite()}
              placeholder="输入对方用户名…"
            />
            <select
              className="role-select"
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value as typeof inviteRole)}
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

      {loadError && <p className="panel-error">{loadError}</p>}
      {message && <p className="ok-text">{message}</p>}
      {removeError && <p className="panel-error">{removeError}</p>}

      {isEncrypted && activeRevocations.length > 0 && (
        <div
          role="status"
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 8,
            padding: "10px",
            margin: "8px 0",
            borderRadius: 10,
            border: "1px solid var(--warn)",
            background: "var(--warn-bg)",
            color: "var(--text-1)",
          }}
        >
          <strong style={{ fontSize: 13 }}>权限收回还没有完成</strong>
          <span style={{ fontSize: 12, color: "var(--text-2)" }}>
            房间权限已经收回。加密群核对完成前，房间会暂停向旧群发送新消息。
          </span>
          {activeRevocations.map((revocation) => {
            const ui = revocationUi[revocation.id];
            const canRetry = Boolean(revocation.target_xmtp_address) && revocationBusyId !== revocation.id;
            return (
              <div key={revocation.id} style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <span style={{ flex: 1, minWidth: 210, fontSize: 12 }}>
                  {revocationTargetLabel(revocation, members)}：{ui?.message ?? "等待重新核对加密群成员"}
                </span>
                {revocation.target_xmtp_address && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    style={{ minWidth: 44, minHeight: 44, padding: "8px 12px" }}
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

      {/* ── 我的加密地址绑定 ── */}
      {isEncrypted && myMember && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            fontSize: 12,
            color: "var(--text-2)",
            padding: "8px 10px",
            borderRadius: 9,
            background: "var(--bg-canvas)",
            border: "1px solid var(--border-1)",
            flexWrap: "wrap",
          }}
        >
          {boundAddress ? (
            <span>已绑定这台设备的加密地址</span>
          ) : (
            <span>你的成员行尚未绑定加密地址</span>
          )}
          {addressMismatch && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={bindingAddress || !hasUnlockedXmtpKey()}
              onClick={() => void handleBindAddress()}
              style={{ fontSize: 11.5, padding: "2px 10px" }}
              title={hasUnlockedXmtpKey() ? "用本机身份签名后绑定" : "请先在聊天区解锁加密身份"}
            >
              {bindingAddress ? "签名绑定中…" : "绑定这台设备的加密地址"}
            </button>
          )}
          {bindFeedback && (
            <span className={bindFeedback.kind === "ok" ? "ok-text" : "panel-error"} style={{ fontSize: 11.5 }}>
              {bindFeedback.text}
            </span>
          )}
        </div>
      )}

      <div>
        {members.map((m) => (
          <div key={m.user_id} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <div className="permission-row pd-row">
              <span
                className={`msg__avatar ${m.user_type === "agent" ? "msg__avatar--agent" : ""}`}
                style={{ width: 28, height: 28, fontSize: 12 }}
              >
                {(m.display_name || m.username || m.user_id).charAt(0).toUpperCase()}
              </span>
              <div className="permission-row__info">
                <strong>{m.display_name || m.username || m.user_id}</strong>
                <small>
                  {m.username && `@${m.username}`}
                  {m.xmtp_address && <span className="permissions-address-state"> · 已登记加密地址</span>}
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
                    name: m.display_name || m.username || m.user_id,
                  });
                }}
                className="role-select"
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
                  aria-label={`移除 ${m.display_name || m.username || m.user_id}`}
                  disabled={removingId === m.user_id || revocationBusyId !== null}
                  onClick={() => {
                    setPendingRoleChange(null);
                    const name = m.display_name || m.username || m.user_id;
                    if (planMemberRemoval(m, isEncrypted) === "direct") setPendingRemoval({ userId: m.user_id, name });
                    else void handleRemove(m);
                  }}
                  title="移除成员"
                >
                  <X size={14} strokeWidth={1.9} />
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
                style={{
                  fontSize: 11.5,
                  color: revocationUi[m.user_id].state === "done" ? "var(--ok)" : "var(--warn)",
                  padding: "4px 10px 6px 38px",
                }}
              >
                {revocationUi[m.user_id].message}
              </div>
            )}
            {confirmRemoveId === m.user_id && (
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  fontSize: 11.5,
                  color: "var(--warn)",
                  padding: "6px 10px",
                  borderRadius: 8,
                  background: "var(--warn-bg)",
                  flexWrap: "wrap",
                }}
              >
                <span style={{ flex: 1, minWidth: 200 }}>
                  该成员未登记加密地址。删除后房间权限会立刻收回，但系统无法自动核实
                  对方是否仍在加密群；核对完成前，房间会暂停向旧群发送新消息。
                </span>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ fontSize: 11, padding: "2px 8px" }}
                  onClick={() => void handleRemove(m)}
                >
                  仍要移出并记录
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ fontSize: 11, padding: "2px 8px" }}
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
        ))}
      </div>
    </div>
  );
}
