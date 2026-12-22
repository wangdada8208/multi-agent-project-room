import {
  plainEncryptionLockStatus,
  plainPermissionErrorMessage,
  summarizeSeatCounts,
} from "../../domain/shellPanelsAndPermissionsUx";
import { useCallback, useEffect, useState } from "react";
import type { RoomPermissionMember as RoomMember } from "../../hooks/room/useRoomData";
import { ApiError } from "../../lib/apiError";
import { apiFetch } from "../../lib/api";
import { bindMyXmtpAddress, issueSignatureNonce } from "../../lib/localHelper";
import {
  executeRevocationIntent,
  listRoomRevocations,
  unclosedRevocations,
  type RoomRevocationView,
  type XmtpClientLike,
} from "../../lib/seatGroupSync";
import { signXmtpMessage } from "../../lib/xmtpLocalIdentity";
import { isEthAddress } from "../../lib/xmtpGroup";
import { useAuthStore } from "../../stores/authStore";
import type { PermissionsPanelProps } from "./permissionsPanelTypes";
import {
  REVOCATION_PHASE_LABEL,
  ROLE_LABELS,
  type RevocationUiState,
  type CreateMemberRemovalHandler,
} from "./permissionsPanelShared";

interface PermissionsMembershipInput {
  roomId: string;
  isEncrypted: boolean;
  isOwner?: boolean;
  xmtpClient?: XmtpClientLike | null;
  myXmtpAddress?: string | null;
  onPermissionsChanged?: () => void;
  permissionsQuery?: PermissionsPanelProps["permissionsQuery"];
  inviteRole: "member" | "viewer";
  createHandleRemove: CreateMemberRemovalHandler;
}

export function usePermissionsMembership({
  roomId,
  isEncrypted,
  isOwner,
  xmtpClient,
  myXmtpAddress,
  onPermissionsChanged,
  permissionsQuery,
  inviteRole,
  createHandleRemove,
}: PermissionsMembershipInput) {
  const currentUser = useAuthStore((s) => s.user);
  const [standaloneMembers, setMembers] = useState<RoomMember[]>([]);
  const [inviteUsername, setInviteUsername] = useState("");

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
  const loadError =
    error ||
    (permissionsError
      ? permissionsError instanceof ApiError && permissionsError.status === 403
        ? "无权限查看成员列表"
        : "加载失败"
      : "");
  const members = permissionsQuery ? (permissionsQuery.data?.members ?? []) : standaloneMembers;

  const effectiveIsOwner = isOwner ?? members.some((m) => m.user_id === currentUser?.id && m.role === "owner");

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

  async function handleRoleChange(userId: string, newRole: string): Promise<boolean> {
    setError("");
    setMessage("");
    try {
      const res = await apiFetch(`/api/v1/rooms/${roomId}/role`, {
        method: "PUT",
        body: JSON.stringify({ user_id: userId, role: newRole }),
      });
      if (res.ok) {
        const target = members.find((member) => member.user_id === userId);
        const targetName = target?.display_name || target?.username || "这位成员";
        setMessage(`已把 ${targetName} 改为${ROLE_LABELS[newRole] ?? newRole}`);
        void fetchPermissions();
        onPermissionsChanged?.();
        return true;
      }
      const data = await res.json().catch(() => ({ detail: "角色没有改成功" }));
      setError(data.detail ?? "角色没有改成功");
      return false;
    } catch {
      setError("网络错误，角色没有改成功");
      return false;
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
        onPhase: (phase) =>
          writeRevocationUi(revocation.id, {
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

  const handleRemove = createHandleRemove({
    roomId,
    isEncrypted,
    confirmRemoveId,
    setConfirmRemoveId,
    setRemovingId,
    setRemoveError,
    writeRevocationUi,
    fetchPermissions,
    onPermissionsChanged,
    refreshRevocations,
    settleRevocations,
    setMessage,
  });

  // ── 绑定我的加密地址（EIP-191 nonce → sign → PUT） ──
  const myMember = members.find((m) => m.user_id === currentUser?.id);
  const boundAddress = myMember?.xmtp_address ?? null;
  const unlockedAddress = myXmtpAddress ?? null;
  const addressMismatch = Boolean(
    unlockedAddress && (!boundAddress || boundAddress.toLowerCase() !== unlockedAddress.toLowerCase()),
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
        text: err instanceof Error ? err.message : plainPermissionErrorMessage(null, "绑定加密地址失败，请重试"),
      });
    } finally {
      setBindingAddress(false);
    }
  }

  const encryptionLockStatus = plainEncryptionLockStatus({
    isEncrypted,
    boundAddress,
    unlockedAddress,
  });
  const seatSummary = summarizeSeatCounts(members);

  return {
    inviteUsername,
    setInviteUsername,
    loading,
    loadError,
    message,
    removeError,
    members,
    seatSummary,
    encryptionLockStatus,
    effectiveIsOwner,
    activeRevocations,
    revocationUi,
    revocationBusyId,
    removingId,
    confirmRemoveId,
    setConfirmRemoveId,
    myMember,
    boundAddress,
    unlockedAddress,
    addressMismatch,
    bindingAddress,
    bindFeedback,
    fetchPermissions,
    refreshRevocations,
    settleOneRevocation,
    handleInvite,
    handleRoleChange,
    handleRemove,
    handleBindAddress,
  };
}
