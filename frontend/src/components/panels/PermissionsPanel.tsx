import { LockKeyhole } from "lucide-react";
import type { RoomPermissionMember as RoomMember } from "../../hooks/room/useRoomData";
import { summarizeAutonomyMatrix } from "../../lib/domain/agentSteeringAutonomyTrust";
import { ENCRYPTION_TRUST_COPY } from "../../lib/domain/roomPermissionsMembers";
import type { RoomRevocationView } from "../../lib/seatGroupSync";
import {
  apiFetchWithTimeout,
  inviteLinkSummary,
  planMemberRemoval,
  type MemberRemovalWiring,
} from "./permissionsPanelShared";
import type { PermissionsPanelProps } from "./permissionsPanelTypes";
import { PermissionsInviteSection } from "./PermissionsInviteSection";
import { PermissionsMembersSection } from "./PermissionsMembersSection";
import { PermissionsRedemptionsSection } from "./PermissionsRedemptionsSection";
import { PermissionsRulesSection } from "./PermissionsRulesSection";
import { usePermissionsPanelController } from "./usePermissionsPanelController";
import "./PermissionsPanel.css";

function createMemberRemovalHandler({
  roomId,
  isEncrypted,
  confirmRemoveId,
  setConfirmRemoveId,
  setRemovingId,
  setRemoveError,
  setMessage,
  writeRevocationUi,
  fetchPermissions,
  onPermissionsChanged,
  refreshRevocations,
  settleRevocations,
}: MemberRemovalWiring) {
  return async function handleRemove(member: RoomMember) {
    const name = member.display_name || member.username || member.user_id;
    const plan = planMemberRemoval(member, isEncrypted);

    if (plan === "needs-confirm" && confirmRemoveId !== member.user_id) {
      setConfirmRemoveId(member.user_id);
      setRemoveError("");
      return;
    }

    setRemovingId(member.user_id);
    setRemoveError("");
    writeRevocationUi(member.user_id, {
      state: "working",
      phase: "hub",
      message: "正在收回房间权限",
    });
    try {
      const res = await apiFetchWithTimeout(
        `/api/v1/rooms/${roomId}/members/${member.user_id}`,
        {
          method: "DELETE",
        },
        8_000,
      );
      if (!res.ok) {
        const data = await res.json().catch(() => ({ detail: "移除失败" }));
        const text = typeof data.detail === "string" ? data.detail : "移除成员失败";
        writeRevocationUi(member.user_id, { state: "retry", message: text });
        setRemoveError(text);
        return false;
      }
      const data = (await res.json().catch(() => ({}))) as { revocations?: RoomRevocationView[] };
      const created = (data.revocations ?? []).filter((row) => row.status === "revoking");
      void fetchPermissions();
      onPermissionsChanged?.();
      await refreshRevocations();
      if (created.length === 0) {
        writeRevocationUi(member.user_id, { state: "done", message: `已移出 ${name}` });
        setMessage(`已移出 ${name}`);
        setConfirmRemoveId(null);
        return true;
      }
      const settled = await settleRevocations(created);
      if (settled) {
        writeRevocationUi(member.user_id, { state: "done", message: `已移出 ${name}，并确认对方不在加密群` });
        setMessage(`已移出 ${name}，加密群核对完成`);
      } else {
        setRemoveError(`${name} 的房间权限已收回，但加密群核对还没完成。请在下方撤权状态里点「重新核对并移出」。`);
      }
      setConfirmRemoveId(null);
      return true;
    } catch (error) {
      const text =
        error instanceof DOMException && error.name === "AbortError"
          ? "收回房间权限超时，请检查网络后重试"
          : "网络错误，移除失败";
      writeRevocationUi(member.user_id, { state: "retry", message: text });
      setRemoveError(text);
      return false;
    } finally {
      setRemovingId(null);
    }
  };
}

export type { PermissionsPanelProps } from "./permissionsPanelTypes";
export { inviteLinkSummary, planMemberRemoval };

export function PermissionsPanel(props: PermissionsPanelProps) {
  const controller = usePermissionsPanelController(props, createMemberRemovalHandler);
  const { section, isEncrypted, effectiveIsOwner, redemptions } = controller;

  return (
    <div className="panel-section permissions-panel">
      {/* ── 加密保护白话信任条（Signal 级直白安心提示） ── */}
      {isEncrypted && (!section || section === "invite" || section === "members") && (
        <aside className="permissions-trust-banner" aria-label={ENCRYPTION_TRUST_COPY.title}>
          <LockKeyhole className="permissions-trust-banner__icon" size={16} strokeWidth={1.9} aria-hidden="true" />
          <div className="permissions-trust-banner__copy">
            <div className="permissions-trust-banner__title-row">
              <strong className="permissions-trust-banner__title">{ENCRYPTION_TRUST_COPY.title}</strong>
              <span className="permissions-trust-banner__badge">{ENCRYPTION_TRUST_COPY.badge}</span>
            </div>
            <p className="permissions-trust-banner__body">{ENCRYPTION_TRUST_COPY.body}</p>
          </div>
        </aside>
      )}

      {/* ── 可复用加密入群邀请（加密房间房主首选） ── */}
      {(!section || section === "invite") && isEncrypted && effectiveIsOwner && (
        <PermissionsInviteSection {...controller} />
      )}

      {/* ── 房主待审批的入群申请 ── */}
      {!section && effectiveIsOwner && redemptions.length > 0 && <PermissionsRedemptionsSection {...controller} />}

      {/* ── 按用户名管理房间角色 ── */}
      {(!section || section === "members") && <PermissionsMembersSection {...controller} />}

      {/* ── 房间规则建议（house_rules：只是建议，本机规则才是权威） ── */}
      {(!section || section === "rules") && (
        <section className="permissions-section-card" aria-label="助手自主权分层说明">
          <div className="permissions-section-card__header">
            <strong className="permissions-section-card__heading">助手做事的分寸</strong>
            <span className="permissions-section-card__meta">按影响面 × 能否撤回</span>
          </div>
          {summarizeAutonomyMatrix().map((row) => {
            const pillTone = row.tier === "auto_quiet" ? "ok" : row.tier === "ask_first" ? "warn" : row.tier === "strict_confirm" ? "danger" : "neutral";
            return (
              <div key={row.id} className="permission-row">
                <div className="permission-row__info">
                  <strong>{row.title}</strong>
                  <small>{row.summary}</small>
                </div>
                <span className={`permissions-pill permissions-pill--${pillTone}`}>{row.badgeLabel}</span>
              </div>
            );
          })}
        </section>
      )}
      {(!section || section === "rules") && effectiveIsOwner && <PermissionsRulesSection {...controller} />}
    </div>
  );
}
