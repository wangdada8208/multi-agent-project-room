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

  return {
    roomId,
    section,
    isEncrypted,
    xmtpClient,
    xmtpGroupId,
    inviteRole,
    setInviteRole,
    ...membership,
    ...invites,
    ...rules,
  };
}

export type PermissionsPanelController = ReturnType<typeof usePermissionsPanelController>;
