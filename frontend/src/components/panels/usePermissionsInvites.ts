import {
  clampInviteMaxUses,
  plainPermissionErrorMessage,
  summarizeInviteUrlPlain,
} from "../../domain/shellPanelsAndPermissionsUx";
import { useCallback, useEffect, useState } from "react";
import { sanitizeScopes } from "../../lib/api";
import {
  approveRedemption,
  createRoomInvite,
  denyRedemption,
  listRoomInvites,
  listRoomRedemptions,
  revokeRoomInvite,
  type RedemptionView,
  type RoomInviteView,
} from "../../lib/localHelper";
import { addAddressToXmtpGroup, type XmtpClientLike } from "../../lib/seatGroupSync";
import type { PermissionsPanelProps } from "./permissionsPanelTypes";
import type { GeneratedInviteLink } from "./permissionsPanelShared";

interface PermissionsInvitesInput {
  roomId: string;
  section?: PermissionsPanelProps["section"];
  effectiveIsOwner: boolean;
  inviteRole: "member" | "viewer";
  xmtpClient?: XmtpClientLike | null;
  xmtpGroupId?: string | null;
  onPermissionsChanged?: () => void;
  pendingRequests?: PermissionsPanelProps["pendingRequests"];
}

export function usePermissionsInvites({
  roomId,
  section,
  effectiveIsOwner,
  inviteRole,
  xmtpClient,
  xmtpGroupId,
  onPermissionsChanged,
  pendingRequests,
}: PermissionsInvitesInput) {
  // 加密群邀请：可复用表单 + 邀请列表
  const [invMaxUses, setInvMaxUses] = useState(1);
  const [invRequiresApproval, setInvRequiresApproval] = useState(Boolean(section));
  const [invScopeChecks, setInvScopeChecks] = useState<string[]>([]);
  const [invCustomScope, setInvCustomScope] = useState("");
  const [generatedInvite, setGeneratedInvite] = useState<GeneratedInviteLink | null>(null);
  const [showGeneratedInviteUrl, setShowGeneratedInviteUrl] = useState(false);
  const [creatingLink, setCreatingLink] = useState(false);
  const [linkError, setLinkError] = useState("");
  const [invites, setInvites] = useState<RoomInviteView[]>([]);
  const [revokingToken, setRevokingToken] = useState<string | null>(null);

  // 房主待审批核销队列
  const [standaloneRedemptions, setRedemptions] = useState<RedemptionView[]>([]);
  const [redemptionBusyId, setRedemptionBusyId] = useState<string | null>(null);
  const [redemptionError, setRedemptionError] = useState("");

  // 按 0x 地址直接拉人状态
  const [directAddress, setDirectAddress] = useState("");
  const [addingDirect, setAddingDirect] = useState(false);
  const [directFeedback, setDirectFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const redemptions = pendingRequests ? pendingRequests.requests : standaloneRedemptions;

  const refreshInvites = useCallback(async () => {
    if (!effectiveIsOwner || (section && section !== "invite")) return;
    try {
      setInvites(await listRoomInvites(roomId));
    } catch {
      /* 列表读取失败不阻塞面板 */
    }
  }, [effectiveIsOwner, roomId, section]);

  const refetchPending = pendingRequests?.query.refetch;
  const refreshRedemptions = useCallback(async () => {
    if (!effectiveIsOwner) return;
    try {
      if (refetchPending) await refetchPending();
      else setRedemptions(await listRoomRedemptions(roomId, "pending"));
    } catch {
      /* 同上 */
    }
  }, [effectiveIsOwner, roomId, refetchPending]);

  useEffect(() => {
    void refreshInvites();
    if (!section && !refetchPending) void refreshRedemptions();
  }, [refreshInvites, refreshRedemptions, refetchPending, section]);

  // ── 可复用邀请表单 ──
  async function handleGenerateInviteLink() {
    setCreatingLink(true);
    setLinkError("");
    setGeneratedInvite(null);
    setShowGeneratedInviteUrl(false);
    try {
      const { kept, dropped } = sanitizeScopes([...invScopeChecks, ...invCustomScope.split(/[\s,]+/)]);
      const invite = await createRoomInvite(roomId, {
        expires_hours: 72,
        max_uses: Math.min(32, Math.max(1, Math.floor(invMaxUses) || 1)),
        requires_approval: invRequiresApproval,
        role: inviteRole === "viewer" ? "viewer" : "member",
        proposed_scopes: kept,
      });
      const url = `${window.location.origin}/rooms/${encodeURIComponent(roomId)}?invite=${encodeURIComponent(invite.token)}`;
      let copyState: GeneratedInviteLink["copyState"] = "manual";
      try {
        if (typeof navigator !== "undefined" && navigator.clipboard) {
          await navigator.clipboard.writeText(url);
          copyState = "copied";
        }
      } catch {
        copyState = "manual";
      }
      setGeneratedInvite({ url, copyState });
      if (dropped.length > 0) {
        setLinkError(`已忽略不支持的授权范围：${dropped.join("、")}`);
      }
      void refreshInvites();
    } catch (err) {
      setLinkError(err instanceof Error ? err.message : plainPermissionErrorMessage(null, "生成邀请链接失败"));
    } finally {
      setCreatingLink(false);
    }
  }

  async function handleCopyGeneratedInvite() {
    if (!generatedInvite) return;
    try {
      await navigator.clipboard.writeText(generatedInvite.url);
      setGeneratedInvite((current) => (current ? { ...current, copyState: "copied" } : current));
    } catch {
      setGeneratedInvite((current) => (current ? { ...current, copyState: "manual" } : current));
    }
  }

  async function handleRevokeInvite(token: string) {
    setRevokingToken(token);
    setLinkError("");
    try {
      await revokeRoomInvite(roomId, token);
      void refreshInvites();
      void refreshRedemptions();
    } catch (err) {
      setLinkError(err instanceof Error ? err.message : "吊销邀请失败");
    } finally {
      setRevokingToken(null);
    }
  }

  async function handleDecideRedemption(redemption: RedemptionView, action: "approve" | "deny") {
    setRedemptionBusyId(redemption.id);
    setRedemptionError("");
    try {
      if (pendingRequests) {
        await pendingRequests.decide.mutateAsync({ id: redemption.id, approved: action === "approve" });
      } else {
        if (action === "approve") await approveRedemption(roomId, redemption.id, {});
        else await denyRedemption(roomId, redemption.id);
        void refreshRedemptions();
      }
      void refreshInvites();
      onPermissionsChanged?.();
    } catch (err) {
      setRedemptionError(err instanceof Error ? err.message : "操作失败，请重试");
    } finally {
      setRedemptionBusyId(null);
    }
  }

  async function handleDirectAdd() {
    if (!xmtpClient || !xmtpGroupId) {
      setDirectFeedback({ kind: "err", text: "请先在左侧聊天区解锁加密身份并完成建群后再拉人" });
      return;
    }
    setAddingDirect(true);
    setDirectFeedback(null);
    try {
      const result = await addAddressToXmtpGroup(xmtpClient, xmtpGroupId, directAddress);
      if (result === "already-member") {
        setDirectFeedback({ kind: "ok", text: "该加密地址已在当前加密群中" });
      } else {
        setDirectFeedback({ kind: "ok", text: "已让对方直接加入加密房间" });
        setDirectAddress("");
      }
    } catch (err) {
      setDirectFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "直接加入失败，请稍后重试",
      });
    } finally {
      setAddingDirect(false);
    }
  }

  const generatedInviteSummary = generatedInvite ? summarizeInviteUrlPlain(generatedInvite.url) : null;
  const clampedInvMaxUses = clampInviteMaxUses(invMaxUses);

  return {
    invMaxUses,
    clampedInvMaxUses,
    setInvMaxUses,
    invRequiresApproval,
    setInvRequiresApproval,
    invScopeChecks,
    setInvScopeChecks,
    invCustomScope,
    setInvCustomScope,
    generatedInvite,
    generatedInviteSummary,
    showGeneratedInviteUrl,
    setShowGeneratedInviteUrl,
    creatingLink,
    linkError,
    invites,
    revokingToken,
    redemptions,
    redemptionBusyId,
    redemptionError,
    directAddress,
    setDirectAddress,
    addingDirect,
    directFeedback,
    refreshInvites,
    refreshRedemptions,
    handleGenerateInviteLink,
    handleCopyGeneratedInvite,
    handleRevokeInvite,
    handleDecideRedemption,
    handleDirectAdd,
  };
}
