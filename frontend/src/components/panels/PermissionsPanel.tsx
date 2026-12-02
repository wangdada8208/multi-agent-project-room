import type { usePendingRequests } from "../../hooks/room/usePendingRequests";
import type { RoomPermissionMember as RoomMember, useRoomData } from "../../hooks/room/useRoomData";
import { applicantIdentityFrom } from "../../hooks/useApprovalCenter";
import { ApiError } from "../../lib/apiError";
import { useState, useEffect, useCallback } from "react";
import { KeyRound, Link2, Shield, UserPlus, X } from "lucide-react";
import {
  apiFetch,
  sanitizeScopes,
  updateRoomSettings,
  type HouseRuleDecision,
  type HouseRules,
  type RoomSettings,
} from "../../lib/api";
import {
  approveRedemption,
  bindMyXmtpAddress,
  createRoomInvite,
  denyRedemption,
  issueSignatureNonce,
  listRoomInvites,
  listRoomRedemptions,
  revokeRoomInvite,
  type RedemptionView,
  type RoomInviteView,
} from "../../lib/localHelper";
import {
  addAddressToXmtpGroup,
  executeRevocationIntent,
  listRoomRevocations,
  unclosedRevocations,
  type RevocationPhase,
  type RoomRevocationView,
  type XmtpClientLike,
} from "../../lib/seatGroupSync";
import { hasUnlockedXmtpKey, signXmtpMessage } from "../../lib/xmtpLocalIdentity";
import { isEthAddress } from "../../lib/xmtpGroup";
import type { Room } from "../../types/chat";
import { CopyButton } from "../CopyButton";
import { useAuthStore } from "../../stores/authStore";

const ROLE_LABELS: Record<string, string> = {
  owner: "管理员",
  member: "成员",
  viewer: "观察者",
};

/** 已知的授权范围建议（worker 规则引擎注册的 scope；只是建议元数据，不授予任何实际权限）。 */
const KNOWN_SCOPE_OPTIONS = ["gmail.send", "calendar.free_busy", "email.receipt", "task.run"];

const HOUSE_RULE_DECISION_LABEL: Record<HouseRuleDecision, string> = {
  ask: "每次需当场批准",
  cannot: "建议一律禁止",
};

/** 成员的加密地址移除计划（纯函数，可测）。
 *
 * Wave 56A 起 Hub 授权先终止并持久化 revoking 意图；已登记地址不再要求
 * 浏览器先完成群移出。只有地址缺失、无法自动核实时才需要二次确认。
 */
export function planMemberRemoval(
  member: Pick<RoomMember, "xmtp_address">,
  isEncrypted: boolean,
): "direct" | "needs-confirm" {
  if (!isEncrypted) return "direct";
  if (member.xmtp_address && isEthAddress(member.xmtp_address)) return "direct";
  return "needs-confirm";
}

const REVOCATION_PHASE_LABEL: Record<RevocationPhase, string> = {
  sync: "正在同步加密群成员",
  remove: "正在移出加密群",
  verify: "正在重新核对群成员",
  confirm: "正在记录撤权确认",
  notify: "正在通知其他成员刷新",
};

type RevocationUiState = {
  state: "working" | "retry" | "done" | "blocked";
  message: string;
  phase?: RevocationPhase | "hub";
};

function revocationTargetLabel(revocation: RoomRevocationView, members: RoomMember[]): string {
  const member = members.find((item) => item.user_id === revocation.target_user_id);
  if (member) return member.display_name || member.username || member.user_id;
  const address = revocation.target_xmtp_address;
  if (address) return `${address.slice(0, 8)}…${address.slice(-4)}`;
  return revocation.target_type === "seat" ? "一个助手席位" : "一位未登记地址的成员";
}

async function apiFetchWithTimeout(input: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await apiFetch(input, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

interface RuleScopeDraft {
  scope: string;
  decision: HouseRuleDecision;
}

type GeneratedInviteLink = {
  url: string;
  copyState: "copied" | "manual";
};

export function inviteLinkSummary(url: string): string {
  try {
    const parsed = new URL(url);
    const token = parsed.searchParams.get("invite");
    const tail = (token ?? parsed.pathname).slice(-4);
    return tail ? `${parsed.host} · 链接尾号 ${tail}` : parsed.host;
  } catch {
    return "邀请链接已生成";
  }
}

function houseRulesFromDraft(scopes: RuleScopeDraft[], notes: string): HouseRules {
  const scopeMap: Record<string, HouseRuleDecision> = {};
  for (const row of scopes) {
    const key = row.scope.trim().toLowerCase();
    if (key) scopeMap[key] = row.decision;
  }
  const noteList = notes
    .split("\n")
    .map((n) => n.trim())
    .filter(Boolean);
  return { scopes: scopeMap, notes: noteList };
}

function draftFromHouseRules(rules: HouseRules | undefined | null): {
  scopes: RuleScopeDraft[];
  notes: string;
} {
  return {
    scopes: Object.entries(rules?.scopes ?? {}).map(([scope, decision]) => ({
      scope,
      decision: decision === "cannot" ? "cannot" : "ask",
    })),
    notes: (rules?.notes ?? []).join("\n"),
  };
}

export interface PermissionsPanelProps {
  roomId: string;
  section?: "members" | "invite" | "rules";
  isEncrypted?: boolean;
  isOwner?: boolean;
  xmtpClient?: XmtpClientLike | null;
  xmtpGroupId?: string | null;
  /** 当前用户已解锁的本机加密地址（RoomPage 传入；用于「绑定我的加密地址」）。 */
  myXmtpAddress?: string | null;
  /** 房间对象；settings_json 仅在模板建房回包或本次会话 PATCH 后可得。 */
  room?: Room | null;
  onPermissionsChanged?: () => void;
  pendingRequests?: ReturnType<typeof usePendingRequests>;
  permissionsQuery?: ReturnType<typeof useRoomData>["permissionsQuery"];
}

export function PermissionsPanel({
  roomId,
  section,
  isEncrypted = true,
  isOwner,
  xmtpClient,
  xmtpGroupId,
  myXmtpAddress,
  room,
  onPermissionsChanged,
  pendingRequests,
  permissionsQuery,
}: PermissionsPanelProps) {
  const currentUser = useAuthStore((s) => s.user);
  const [standaloneMembers, setMembers] = useState<RoomMember[]>([]);
  const [inviteUsername, setInviteUsername] = useState("");
  const [inviteRole, setInviteRole] = useState<"member" | "viewer">("member");
  const [busy, setLoading] = useState(!permissionsQuery);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  // 成员移除：Hub 立即终止授权，XMTP 域由持久 revoking 意图收口。
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [removeError, setRemoveError] = useState("");
  const [confirmRemoveId, setConfirmRemoveId] = useState<string | null>(null);
  const [revocations, setRevocations] = useState<RoomRevocationView[]>([]);
  const [revocationUi, setRevocationUi] = useState<Record<string, RevocationUiState>>({});
  const [revocationBusyId, setRevocationBusyId] = useState<string | null>(null);

  // 绑定本人加密地址（EIP-191 nonce 签名）
  const [bindingAddress, setBindingAddress] = useState(false);
  const [bindFeedback, setBindFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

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

  // 房间规则建议（house_rules 元数据，只是建议；本机规则与主人决定才是权威）
  const [savedSettings, setSavedSettings] = useState<Record<string, unknown> | null>(
    (room?.settings_json as Record<string, unknown> | undefined) ?? null,
  );
  const [settingsVersion, setSettingsVersion] = useState<number | undefined>(room?.settings_version);
  const [hrScopes, setHrScopes] = useState<RuleScopeDraft[]>(() =>
    draftFromHouseRules((room?.settings_json as RoomSettings | undefined)?.house_rules).scopes,
  );
  const [hrNotes, setHrNotes] = useState(() =>
    draftFromHouseRules((room?.settings_json as RoomSettings | undefined)?.house_rules).notes,
  );
  const [savingRules, setSavingRules] = useState(false);
  const [rulesFeedback, setRulesFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const parentRefetch = permissionsQuery?.refetch;
  const fetchPermissions = useCallback(async () => {
    try {
      if (parentRefetch) {
        const result = await parentRefetch();
        if (result.isError) {
          setError(result.error instanceof ApiError && result.error.status === 403 ? "无权限查看成员列表" : "加载失败");
        } else {
          setError("");
        }
        return;
      }
      const res = await apiFetch(`/api/v1/rooms/${roomId}/permissions`);
      if (res.ok) {
        const data = await res.json();
        setMembers(data.members ?? []);
        setError("");
      } else if (res.status === 403) {
        setError("无权限查看成员列表");
      }
    } catch {
      setError("加载失败");
    } finally {
      setLoading(false);
    }
  }, [roomId, parentRefetch]);

  useEffect(() => {
    if (!parentRefetch) void fetchPermissions();
  }, [fetchPermissions, parentRefetch]);

  const loading = Boolean(busy || permissionsQuery?.isPending);
  const permissionsError = permissionsQuery?.error;
  const loadError = error || (permissionsError ? permissionsError instanceof ApiError && permissionsError.status === 403
    ? "无权限查看成员列表" : "加载失败" : "");
  const members = permissionsQuery ? permissionsQuery.data?.members ?? [] : standaloneMembers;
  const redemptions = pendingRequests ? pendingRequests.requests : standaloneRedemptions;

  const effectiveIsOwner =
    isOwner ?? members.some((m) => m.user_id === currentUser?.id && m.role === "owner");

  const refreshRevocations = useCallback(async () => {
    if (!isEncrypted) {
      setRevocations([]);
      return;
    }
    try {
      setRevocations(await listRoomRevocations(roomId));
    } catch {
      // 读取失败时房间输入门禁会失败关闭；这里保留上一次可见状态。
    }
  }, [isEncrypted, roomId]);

  useEffect(() => {
    void refreshRevocations();
    if (!isEncrypted) return undefined;
    const timer = window.setInterval(() => void refreshRevocations(), 5_000);
    return () => window.clearInterval(timer);
  }, [refreshRevocations, isEncrypted]);

  const activeRevocations = unclosedRevocations(revocations);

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

  async function handleInvite() {
    if (!inviteUsername.trim()) return;
    const targetName = inviteUsername.trim();
    setLoading(true);
    setError("");
    setMessage("");
    try {
      const res = await apiFetch(`/api/v1/rooms/${roomId}/invite`, {
        method: "POST",
        body: JSON.stringify({ username: targetName, role: inviteRole }),
      });
      if (res.ok) {
        setMessage(`已添加 ${targetName} 为${ROLE_LABELS[inviteRole]}`);
        setInviteUsername("");
        void fetchPermissions();
        onPermissionsChanged?.();
      } else {
        const data = await res.json().catch(() => ({ detail: "邀请失败" }));
        setError(data.detail ?? "邀请失败");
      }
    } catch {
      setError("网络错误");
    } finally {
      setLoading(false);
    }
  }

  async function handleRoleChange(userId: string, newRole: string) {
    try {
      const res = await apiFetch(`/api/v1/rooms/${roomId}/role`, {
        method: "PUT",
        body: JSON.stringify({ user_id: userId, role: newRole }),
      });
      if (res.ok) {
        void fetchPermissions();
        onPermissionsChanged?.();
      }
    } catch {
      /* 静默 */
    }
  }

  function writeRevocationUi(key: string, value: RevocationUiState) {
    setRevocationUi((previous) => ({ ...previous, [key]: value }));
  }

  async function settleOneRevocation(revocation: RoomRevocationView): Promise<boolean> {
    if (revocation.status !== "revoking") return true;
    setRevocationBusyId(revocation.id);
    writeRevocationUi(revocation.id, {
      state: "working",
      phase: "sync",
      message: REVOCATION_PHASE_LABEL.sync,
    });
    try {
      const outcome = await executeRevocationIntent({
        client: xmtpClient,
        revocation,
        onPhase: (phase) => writeRevocationUi(revocation.id, {
          state: "working",
          phase,
          message: REVOCATION_PHASE_LABEL[phase],
        }),
      });
      if (outcome === "revoked") {
        writeRevocationUi(revocation.id, { state: "done", message: "已确认对方不在加密群，撤权完成" });
        return true;
      }
      if (outcome === "missing-address") {
        writeRevocationUi(revocation.id, {
          state: "blocked",
          message: "这条撤权缺少加密地址，无法自动核对。房间权限已收回；为保护内容，旧群已暂停发送新消息。",
        });
        return false;
      }
      writeRevocationUi(revocation.id, {
        state: "retry",
        message: "对方仍显示在加密群里。房间权限已收回，请点「重新核对并移出」。",
      });
      return false;
    } catch (error) {
      writeRevocationUi(revocation.id, {
        state: "retry",
        message: error instanceof Error ? error.message : "网络中断，撤权还没有核对完成，请重试",
      });
      return false;
    } finally {
      setRevocationBusyId(null);
    }
  }

  async function settleRevocations(rows: RoomRevocationView[]): Promise<boolean> {
    let settled = true;
    for (const row of rows) {
      if (row.status !== "revoking") continue;
      const ok = await settleOneRevocation(row);
      settled = settled && ok;
    }
    await refreshRevocations();
    return settled;
  }

  async function handleRemove(member: RoomMember) {
    const name = member.display_name || member.username || member.user_id;
    const plan = planMemberRemoval(member, isEncrypted);

    if (plan === "needs-confirm" && confirmRemoveId !== member.user_id) {
      setConfirmRemoveId(member.user_id);
      setRemoveError("");
      return;
    }
    setConfirmRemoveId(null);

    setRemovingId(member.user_id);
    setRemoveError("");
    writeRevocationUi(member.user_id, {
      state: "working",
      phase: "hub",
      message: "正在收回房间权限",
    });
    try {
      const res = await apiFetchWithTimeout(`/api/v1/rooms/${roomId}/members/${member.user_id}`, {
        method: "DELETE",
      }, 8_000);
      if (!res.ok) {
        const data = await res.json().catch(() => ({ detail: "移除失败" }));
        const text = typeof data.detail === "string" ? data.detail : "移除成员失败";
        writeRevocationUi(member.user_id, { state: "retry", message: text });
        setRemoveError(text);
        return;
      }
      const data = await res.json().catch(() => ({})) as { revocations?: RoomRevocationView[] };
      const created = (data.revocations ?? []).filter((row) => row.status === "revoking");
      void fetchPermissions();
      onPermissionsChanged?.();
      await refreshRevocations();
      if (created.length === 0) {
        writeRevocationUi(member.user_id, { state: "done", message: `已移出 ${name}` });
        setMessage(`已移出 ${name}`);
        return;
      }
      const settled = await settleRevocations(created);
      if (settled) {
        writeRevocationUi(member.user_id, { state: "done", message: `已移出 ${name}，并确认对方不在加密群` });
        setMessage(`已移出 ${name}，加密群核对完成`);
      } else {
        setRemoveError(`${name} 的房间权限已收回，但加密群核对还没完成。请在下方撤权状态里点「重新核对并移出」。`);
      }
    } catch (error) {
      const text = error instanceof DOMException && error.name === "AbortError"
        ? "收回房间权限超时，请检查网络后重试"
        : "网络错误，移除失败";
      writeRevocationUi(member.user_id, { state: "retry", message: text });
      setRemoveError(text);
    } finally {
      setRemovingId(null);
    }
  }


  // ── 绑定我的加密地址（EIP-191 nonce → sign → PUT） ──
  const myMember = members.find((m) => m.user_id === currentUser?.id);
  const boundAddress = myMember?.xmtp_address ?? null;
  const unlockedAddress = myXmtpAddress ?? null;
  const addressMismatch = Boolean(
    unlockedAddress &&
      (!boundAddress || boundAddress.toLowerCase() !== unlockedAddress.toLowerCase()),
  );

  async function handleBindAddress() {
    if (!unlockedAddress || !isEthAddress(unlockedAddress)) return;
    setBindingAddress(true);
    setBindFeedback(null);
    try {
      const challenge = await issueSignatureNonce({
        action: "bind-address",
        resource: roomId,
        address: unlockedAddress,
      });
      const signature = await signXmtpMessage(challenge.message);
      await bindMyXmtpAddress(roomId, {
        xmtp_address: unlockedAddress,
        nonce: challenge.nonce,
        signature,
      });
      setBindFeedback({ kind: "ok", text: "已绑定你的加密地址" });
      void fetchPermissions();
    } catch (err) {
      setBindFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "绑定加密地址失败，请重试",
      });
    } finally {
      setBindingAddress(false);
    }
  }

  // ── 可复用邀请表单 ──
  async function handleGenerateInviteLink() {
    setCreatingLink(true);
    setLinkError("");
    setGeneratedInvite(null);
    setShowGeneratedInviteUrl(false);
    try {
      const { kept, dropped } = sanitizeScopes([
        ...invScopeChecks,
        ...invCustomScope.split(/[\s,]+/),
      ]);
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
      setLinkError(err instanceof Error ? err.message : "生成邀请链接失败");
    } finally {
      setCreatingLink(false);
    }
  }

  async function handleCopyGeneratedInvite() {
    if (!generatedInvite) return;
    try {
      await navigator.clipboard.writeText(generatedInvite.url);
      setGeneratedInvite((current) => current ? { ...current, copyState: "copied" } : current);
    } catch {
      setGeneratedInvite((current) => current ? { ...current, copyState: "manual" } : current);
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
        setDirectFeedback({ kind: "ok", text: "已成功将该协作者拉入加密群" });
        setDirectAddress("");
      }
    } catch (err) {
      setDirectFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "拉入加密群失败，请稍后重试",
      });
    } finally {
      setAddingDirect(false);
    }
  }

  // ── 房间规则建议 ──
  async function handleSaveHouseRules() {
    setSavingRules(true);
    setRulesFeedback(null);
    try {
      const base = (savedSettings ?? (room?.settings_json as Record<string, unknown> | undefined)) ?? {};
      const next: Record<string, unknown> = {
        ...base,
        house_rules: houseRulesFromDraft(hrScopes, hrNotes),
      };
      const result = await updateRoomSettings(roomId, next);
      setSavedSettings(result.settings_json);
      setSettingsVersion(result.settings_version);
      setRulesFeedback({ kind: "ok", text: "已保存规则建议" });
    } catch (err) {
      setRulesFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "保存规则建议失败",
      });
    } finally {
      setSavingRules(false);
    }
  }

  function inviteStatusLabel(inv: RoomInviteView): string {
    if (inv.revoked_at) return "已吊销";
    const remaining = (inv.max_uses ?? 1) - (inv.use_count ?? 0);
    if (remaining <= 0) return "已用完";
    if (inv.is_expired) return "已过期";
    return `剩余 ${remaining} 次`;
  }

  return (
    <div className="panel-section" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* ── 可复用加密入群邀请（加密房间房主首选） ── */}
      {(!section || section === "invite") && isEncrypted && effectiveIsOwner && (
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
          <p style={{ fontSize: 12, color: "var(--text-2)", lineHeight: 1.5 }}>
            对方打开链接、登录后即可加入。
          </p>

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
                <small style={{ fontSize: 11.5, color: "var(--text-3)" }}>
                  {inviteLinkSummary(generatedInvite.url)}
                </small>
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
            <summary style={{ cursor: "pointer", fontSize: 12, fontWeight: 600, color: "var(--text-1)" }}>
              高级选项
            </summary>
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
                  建议授权范围（仅元数据建议，不授予实际权限；本机规则才是权威）：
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
                    const canRevoke =
                      !inv.revoked_at && !inv.is_expired && (inv.use_count ?? 0) < (inv.max_uses ?? 1);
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
                        <code style={{ fontFamily: "var(--font-mono-compact)", flex: 1, overflow: "hidden", textOverflow: "ellipsis" }}>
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
                    {addingDirect ? "拉群中…" : "拉入加密群"}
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
      )}


      {/* ── 房主待审批的入群申请 ── */}
      {!section && effectiveIsOwner && redemptions.length > 0 && (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 8,
            padding: "12px",
            borderRadius: 12,
            background: "var(--warn-bg)",
            border: "1px solid var(--border-1)",
          }}
        >
          <strong style={{ fontSize: 13, color: "var(--text-1)" }}>
            待审批的入群申请 ({redemptions.length})
          </strong>
          {redemptions.map((red) => {
            const applicant = red.kind === "human" ? applicantIdentityFrom(red) : null;
            const applicantName = red.kind === "agent" && "displayName" in red && typeof red.displayName === "string"
              ? red.displayName
              : red.kind === "agent" ? "云端助手" : applicant?.name ?? "协作者";
            return (
              <div
                key={red.id}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  fontSize: 12,
                  color: "var(--text-1)",
                  flexWrap: "wrap",
                }}
              >
                <span
                  className="trust-badge"
                  style={{ marginLeft: 0, border: "1px solid var(--border-2)" }}
                >
                  {red.kind === "agent" ? "云端助手" : "真人"}
                </span>
                <span style={{ fontSize: 12, fontWeight: 600 }}>
                  {applicantName}
                </span>
                {applicant?.username && (
                  <span style={{ color: "var(--text-2)", fontSize: 11 }}>
                    @{applicant.username}
                  </span>
                )}
                <span style={{ color: "var(--text-2)", fontSize: 11 }}>
                  {red.created_at ? new Date(red.created_at).toLocaleString() : ""}
                </span>
                <div style={{ display: "flex", gap: 6, marginLeft: "auto" }}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={redemptionBusyId === red.id}
                    onClick={() => void handleDecideRedemption(red, "approve")}
                    style={{ fontSize: 11, padding: "2px 10px" }}
                  >
                    批准
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    disabled={redemptionBusyId === red.id}
                    onClick={() => void handleDecideRedemption(red, "deny")}
                    style={{ fontSize: 11, padding: "2px 10px" }}
                  >
                    拒绝
                  </button>
                </div>
              </div>
            );
          })}
          {redemptionError && <p className="panel-error">{redemptionError}</p>}
        </div>
      )}

      {/* ── 按用户名管理房间角色 ── */}
      {(!section || section === "members") && <>
      {(!section || effectiveIsOwner) && <div className="field">
        <label style={{ display: "inline-flex", alignItems: "center", gap: 5, color: "var(--text-1)" }}>
          <UserPlus size={14} strokeWidth={1.8} />
          <span>按用户名添加房间成员权限</span>
        </label>
        <div style={{ display: "flex", gap: 6 }}>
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
      </div>}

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
          <strong style={{ fontSize: 13 }}>撤权还未完全收口</strong>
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
            <span>
              已绑定加密地址 <code style={{ fontFamily: "var(--font-mono-compact)" }}>{boundAddress.slice(0, 10)}…</code>
            </span>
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
              {bindingAddress ? "签名绑定中…" : `绑定我的地址 ${unlockedAddress?.slice(0, 8)}…`}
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
            <div className="permission-row">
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
                  {m.xmtp_address && (
                    <code style={{ fontFamily: "var(--font-mono-compact)", marginLeft: 6 }}>
                      {m.xmtp_address.slice(0, 6)}…{m.xmtp_address.slice(-4)}
                    </code>
                  )}
                </small>
              </div>
              <select
                value={m.role}
                onChange={(e) => void handleRoleChange(m.user_id, e.target.value)}
                className="role-select"
                disabled={!effectiveIsOwner}
              >
                <option value="owner">{ROLE_LABELS.owner}</option>
                <option value="member">{ROLE_LABELS.member}</option>
                <option value="viewer">{ROLE_LABELS.viewer}</option>
              </select>
              {effectiveIsOwner && m.role !== "owner" && (
                <button
                  type="button"
                  className="icon-btn"
                  style={{ width: 44, height: 44, minWidth: 44, minHeight: 44 }}
                  disabled={removingId === m.user_id || revocationBusyId !== null}
                  onClick={() => void handleRemove(m)}
                  title="移除成员（先收回房间权限，再核对加密群）"
                >
                  <X size={14} strokeWidth={1.9} />
                </button>
              )}
            </div>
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
                  仍要移出并记录撤权
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ fontSize: 11, padding: "2px 8px" }}
                  onClick={() => setConfirmRemoveId(null)}
                >
                  取消
                </button>
              </div>
            )}
          </div>
        ))}
      </div>

      </>}

      {/* ── 房间规则建议（house_rules：只是建议，本机规则才是权威） ── */}
      {(!section || section === "rules") && effectiveIsOwner && (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 8,
            padding: "12px",
            borderRadius: 12,
            background: "var(--bg-canvas)",
            border: "1px solid var(--border-1)",
          }}
        >
          <strong style={{ fontSize: 13, color: "var(--text-1)" }}>
            房间规则建议
          </strong>
          <p style={{ fontSize: 11.5, color: "var(--text-2)", lineHeight: 1.5 }}>
            这里只是发给各个助手的建议；你的本机规则和当场决定才是权威，平台不能放大任何人的权限。
            保存会整体覆盖当前建议。
          </p>
          {savedSettings == null && (
            <p style={{ fontSize: 11.5, color: "var(--warn)", lineHeight: 1.5 }}>
              服务器暂不提供现有建议内容的回读，这里无法预填房间已有的模板配置；
              保存后现有建议会被你填写的内容整体替换。
            </p>
          )}
          {hrScopes.map((row, idx) => (
            <div key={idx} style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <input
                className="input"
                value={row.scope}
                onChange={(e) =>
                  setHrScopes((prev) =>
                    prev.map((r, i) => (i === idx ? { ...r, scope: e.target.value } : r)),
                  )
                }
                placeholder="授权范围，例如 gmail.send"
                style={{ fontSize: 12, fontFamily: "var(--font-mono-compact)", flex: 1 }}
              />
              <select
                className="role-select"
                value={row.decision}
                onChange={(e) =>
                  setHrScopes((prev) =>
                    prev.map((r, i) =>
                      i === idx ? { ...r, decision: e.target.value as HouseRuleDecision } : r,
                    ),
                  )
                }
              >
                <option value="ask">{HOUSE_RULE_DECISION_LABEL.ask}</option>
                <option value="cannot">{HOUSE_RULE_DECISION_LABEL.cannot}</option>
              </select>
              <button
                type="button"
                className="icon-btn"
                style={{ width: 24, height: 24 }}
                onClick={() => setHrScopes((prev) => prev.filter((_, i) => i !== idx))}
                title="删除此条建议"
              >
                <X size={12} strokeWidth={1.9} />
              </button>
            </div>
          ))}
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setHrScopes((prev) => [...prev, { scope: "", decision: "ask" }])}
            style={{ alignSelf: "flex-start", fontSize: 11.5 }}
          >
            + 添加范围建议
          </button>
          <textarea
            className="input"
            value={hrNotes}
            onChange={(e) => setHrNotes(e.target.value)}
            placeholder="备注（每行一条，纯建议文字）"
            rows={2}
            style={{ fontSize: 12 }}
          />
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={savingRules}
            onClick={() => void handleSaveHouseRules()}
            style={{ alignSelf: "flex-start" }}
          >
            {savingRules ? "保存中…" : "保存规则建议"}
          </button>
          {rulesFeedback && (
            <p className={rulesFeedback.kind === "ok" ? "ok-text" : "panel-error"} style={{ fontSize: 12 }}>
              {rulesFeedback.text}
            </p>
          )}
          {settingsVersion != null && (
            <details style={{ fontSize: 11.5, color: "var(--text-2)" }}>
              <summary style={{ cursor: "pointer" }}>技术详情</summary>
              <p style={{ margin: "4px 0 0" }}>规则格式版本 v{settingsVersion}；平台服务不能放大任何人的权限。</p>
            </details>
          )}
        </div>
      )}
    </div>
  );
}
