import {
  clampCountBadge,
  summarizeSeatCounts,
} from "../../domain/shellPanelsAndPermissionsUx";
import { useState } from "react";
import type { PermissionsPanelProps } from "./permissionsPanelTypes";
import type { CreateMemberRemovalHandler } from "./permissionsPanelShared";
import { usePermissionsHouseRules } from "./usePermissionsHouseRules";
import { usePermissionsInvites } from "./usePermissionsInvites";
import { usePermissionsMembership } from "./usePermissionsMembership";

export function usePermissionsPanelController(
  {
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
  }: PermissionsPanelProps,
  createHandleRemove: CreateMemberRemovalHandler,
) {
  const [inviteRole, setInviteRole] = useState<"member" | "viewer">("member");
  const membership = usePermissionsMembership({
    roomId,
    isEncrypted,
    isOwner,
    xmtpClient,
    myXmtpAddress,
    onPermissionsChanged,
    permissionsQuery,
    inviteRole,
    createHandleRemove,
  });
  const invites = usePermissionsInvites({
    roomId,
    section,
    effectiveIsOwner: membership.effectiveIsOwner,
    inviteRole,
    xmtpClient,
    xmtpGroupId,
    onPermissionsChanged,
    pendingRequests,
  });
  const rules = usePermissionsHouseRules({ roomId, room });
  const seatCounts = summarizeSeatCounts(membership.members);
  const panelSummary = {
    activeRevocationCount: membership.activeRevocations.length,
    pendingRedemptionCount: invites.redemptions.length,
    pendingRedemptionBadge: clampCountBadge(invites.redemptions.length),
    memberCount: seatCounts.humanCount,
    assistantCount: seatCounts.assistantCount,
    lockTone: membership.encryptionLockStatus.tone,
    lockTitle: membership.encryptionLockStatus.title,
  };

  return {
    roomId,
    section,
    isEncrypted,
    xmtpClient,
    xmtpGroupId,
    inviteRole,
    setInviteRole,
    panelSummary,
    ...membership,
    ...invites,
    ...rules,
  };
}

export type PermissionsPanelController = ReturnType<typeof usePermissionsPanelController>;
