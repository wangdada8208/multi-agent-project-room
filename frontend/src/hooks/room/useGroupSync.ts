import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { formatPlainErrorMessage } from "../../domain/roomHooksAndApiResilience";
import { listRoomInvites, listRoomRedemptions, listRoomSeats, markSeatGroupAdded } from "../../lib/localHelper";
import { collectGroupSyncAddresses, syncPendingSeatsToGroup, syncRedeemedInvitesToGroup } from "../../lib/seatGroupSync";
import type { XmtpMemberLike } from "../../lib/roomIdentity";
import { createXmtpDeadline, withXmtpDeadline, syncXmtpConversationList, xmtpGroupStartupSyncedAt, type RoomXmtpClient } from "./useXmtpSession";
import { redemptionsKey } from "./usePendingRequests";
import { roomSeatsKey } from "./useRoomData";

export function useGroupSync({ client, groupId, roomId, userId, role, phase, permissionMembers, restartListener, updateInboxMap, refetchSeats }: {
  client: RoomXmtpClient | null;
  groupId?: string | null;
  roomId: string;
  userId?: string;
  role?: string;
  phase: "ready" | "notInGroup" | null;
  permissionMembers?: { xmtp_address?: string | null; user_type?: string }[];
  restartListener: () => void;
  updateInboxMap: (members: XmtpMemberLike[]) => void;
  refetchSeats: () => Promise<unknown>;
}) {
  const queryClient = useQueryClient();
  const membersRef = useRef(permissionMembers);
  const tickRef = useRef<(() => Promise<void>) | null>(null);
  const [syncHealth, setSyncHealth] = useState({
    checking: false,
    attempts: 0,
    lastAttemptAt: null as number | null,
    lastSuccessAt: null as number | null,
    lastError: null as string | null,
  });
  useEffect(() => { membersRef.current = permissionMembers; }, [permissionMembers]);

  useEffect(() => {
    if (!client || !groupId || !userId || !role || !phase) return;
    let cancelled = false;
    let running = false;
    const isOwner = role === "owner";
    const staleTime = 4500;

    const tick = async () => {
      if (cancelled || running || document.visibilityState === "hidden") return;
      running = true;
      const deadline = createXmtpDeadline();
      let failedMessage: string | null = null;
      setSyncHealth((previous) => ({
        ...previous,
        checking: true,
        attempts: previous.attempts + 1,
        lastAttemptAt: Date.now(),
      }));
      try {
        if (phase === "notInGroup") {
          await withXmtpDeadline(syncXmtpConversationList(client), deadline);
          const found = await withXmtpDeadline(client.conversations.getConversationById(groupId), deadline);
          if (found && !cancelled) restartListener();
          return;
        }
        const group = await withXmtpDeadline(client.conversations.getConversationById(groupId), deadline);
        if (!group || cancelled) return;
        const startupSyncedAt = xmtpGroupStartupSyncedAt(client, groupId);
        const skipStartupRefresh = startupSyncedAt !== null && Date.now() - startupSyncedAt < staleTime;
        if (!skipStartupRefresh) {
          await withXmtpDeadline(group.sync(), deadline);
          const members = typeof group.members === "function" ? await withXmtpDeadline(group.members(), deadline) : [];
          if (cancelled) return;
          updateInboxMap(members);
        }

        const seatOutcome = await syncPendingSeatsToGroup({
          client, roomId, groupId, currentUserId: userId, isRoomOwner: isOwner,
          deps: {
            listSeats: (id) => queryClient.fetchQuery({ queryKey: roomSeatsKey(id), queryFn: () => listRoomSeats(id), staleTime })
              .then((seats) => cancelled ? [] : seats),
            markAdded: markSeatGroupAdded,
          },
          isActive: () => !cancelled,
        });
        if (cancelled) return;
        if (seatOutcome.reported.length) void refetchSeats();

        let collaborators = 0;
        if (isOwner) {
          const result = await syncRedeemedInvitesToGroup({
            client, roomId, groupId,
            listAddresses: async (id) => {
              const [invites, redemptions] = await Promise.all([
                queryClient.fetchQuery({ queryKey: ["rooms", id, "invites"], queryFn: () => listRoomInvites(id), staleTime }).catch(() => []),
                queryClient.fetchQuery({ queryKey: redemptionsKey(id), queryFn: () => listRoomRedemptions(id), staleTime }),
              ]);
              if (cancelled) return [];
              return collectGroupSyncAddresses({ invites, redemptions, members: membersRef.current });
            },
            isActive: () => !cancelled,
          });
          collaborators = result.addedAddresses.length;
        }
        if (!cancelled && (seatOutcome.added.length || collaborators)) {
          await group.sync();
          const updated = typeof group.members === "function" ? await group.members() : [];
          if (!cancelled) updateInboxMap(updated);
        }
      } catch (error) {
        failedMessage = formatPlainErrorMessage(error, "加密消息同步暂时中断，稍后会自动重试。");
        if (!cancelled) {
          setSyncHealth((previous) => ({ ...previous, lastError: failedMessage }));
        }
      } finally {
        running = false;
        if (!cancelled) {
          setSyncHealth((previous) => ({
            ...previous,
            checking: false,
            lastSuccessAt: failedMessage ? previous.lastSuccessAt : Date.now(),
            lastError: failedMessage,
          }));
        }
      }
    };

    tickRef.current = tick;
    void tick();
    const timer = window.setInterval(tick, 5000);
    const recoverWhenVisible = () => {
      if (document.visibilityState === "visible") void tick();
    };
    document.addEventListener("visibilitychange", recoverWhenVisible);
    return () => {
      cancelled = true;
      tickRef.current = null;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", recoverWhenVisible);
    };
  }, [client, groupId, roomId, userId, role, phase, restartListener, updateInboxMap, refetchSeats, queryClient]);

  const checkNow = useCallback(() => {
    void tickRef.current?.();
  }, []);

  return { ...syncHealth, checkNow };
}
