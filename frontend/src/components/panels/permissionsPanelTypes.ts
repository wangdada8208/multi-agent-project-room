import type { usePendingRequests } from "../../hooks/room/usePendingRequests";
import type { useRoomData } from "../../hooks/room/useRoomData";
import type { XmtpClientLike } from "../../lib/seatGroupSync";
import type { Room } from "../../types/chat";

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
