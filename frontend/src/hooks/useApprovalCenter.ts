import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchRooms } from "../lib/api";
import { cloudInviteName } from "../lib/domain/cloudInvite";
import {
  approveRedemption,
  denyRedemption,
  listRoomRedemptions,
  type RedemptionView,
} from "../lib/localHelper";
import { useAuthStore } from "../stores/authStore";
import type { Room } from "../types/chat";
import { redemptionsKey } from "./room/usePendingRequests";
import { roomPermissionsKey, roomSeatsKey } from "./room/useRoomData";

export type ApprovalRequestKind = "human" | "agent";

export interface ApprovalCenterItem {
  id: string;
  roomId: string;
  kind: ApprovalRequestKind;
  displayName: string;
  username: string | null;
  actionLabel: "想加入房间" | "申请接入助手";
  createdAt: string | null;
  redemption: RedemptionView;
}

export interface RedemptionApplicantFields {
  redeemer_display_name?: string | null;
  redeemer_username?: string | null;
}

export type RedemptionWithApplicantIdentity = RedemptionView & RedemptionApplicantFields;

export interface ApplicantIdentity {
  name: string | null;
  username: string | null;
}

export interface ApprovalCenterGroup {
  room: Room;
  items: ApprovalCenterItem[];
}

function isApprovalRequestKind(kind: string): kind is ApprovalRequestKind {
  return kind === "human" || kind === "agent";
}

function cleanIdentityText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const cleaned = value.trim();
  return cleaned || null;
}

export function applicantIdentityFrom(redemption: RedemptionView): ApplicantIdentity {
  const displayName = cleanIdentityText(
    "redeemer_display_name" in redemption ? redemption.redeemer_display_name : null,
  );
  const username = cleanIdentityText(
    "redeemer_username" in redemption ? redemption.redeemer_username : null,
  );
  return { name: displayName ?? username, username };
}

export function approvalCenterItemFrom(
  redemption: RedemptionView,
  roomId: string,
): ApprovalCenterItem | null {
  if (redemption.status !== "pending" || !isApprovalRequestKind(redemption.kind)) return null;
  const rememberedName = redemption.kind === "agent" ? cloudInviteName(redemption.token)?.trim() : "";
  const applicant = redemption.kind === "human" ? applicantIdentityFrom(redemption) : null;
  const displayName = rememberedName || applicant?.name || (redemption.kind === "agent" ? "智能助手" : "协作者");
  return {
    id: redemption.id,
    roomId,
    kind: redemption.kind,
    displayName,
    username: applicant?.username ?? null,
    actionLabel: redemption.kind === "agent" ? "申请接入助手" : "想加入房间",
    createdAt: redemption.created_at,
    redemption,
  };
}

export function useApprovalCenter({ currentRoomId, currentRoomPendingCount }: {
  currentRoomId?: string;
  currentRoomPendingCount?: number;
} = {}) {
  const userId = useAuthStore((state) => state.user?.id);
  const roomsQuery = useQuery({
    queryKey: ["rooms"],
    queryFn: fetchRooms,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const rooms = roomsQuery.data ?? [];
  const ownedRooms = rooms.filter((room) => Boolean(userId && room.created_by === userId));
  const redemptionQueries = useQueries({
    queries: ownedRooms.map((room) => ({
      queryKey: [...redemptionsKey(room.id), "pending"],
      queryFn: () => listRoomRedemptions(room.id, "pending"),
      staleTime: 30_000,
      refetchInterval: 30_000,
      refetchIntervalInBackground: false,
      retry: false,
    })),
  });

  const groups: ApprovalCenterGroup[] = ownedRooms.map((room, index) => {
    const rows = redemptionQueries[index]?.data ?? [];
    const items = rows
      .map((row) => approvalCenterItemFrom(row, room.id))
      .filter((item): item is ApprovalCenterItem => item !== null);
    return { room, items };
  }).filter((group) => group.items.length > 0);

  const countByRoom = new Map(ownedRooms.map((room, index) => [
    room.id,
    redemptionQueries[index]?.data?.filter((row) =>
      row.status === "pending" && isApprovalRequestKind(row.kind),
    ).length ?? 0,
  ]));
  const fetchedCount = [...countByRoom.values()].reduce((total, count) => total + count, 0);
  const totalCount = currentRoomId && currentRoomPendingCount !== undefined
    ? Math.max(0, fetchedCount - (countByRoom.get(currentRoomId) ?? 0) + currentRoomPendingCount)
    : fetchedCount;

  return {
    rooms,
    groups,
    totalCount,
    isPending: roomsQuery.isPending || redemptionQueries.some((query) => query.isPending),
    isError: roomsQuery.isError || redemptionQueries.some((query) => query.isError),
    reload: async () => {
      await roomsQuery.refetch();
      await Promise.all(redemptionQueries.map((query) => query.refetch()));
    },
  };
}

export function useApprovalDecision() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { roomId: string; redemptionId: string; approved: boolean }) =>
      input.approved
        ? approveRedemption(input.roomId, input.redemptionId)
        : denyRedemption(input.roomId, input.redemptionId),
    onSettled: async (_data, _error, input) => {
      if (!input) return;
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: redemptionsKey(input.roomId) }),
        queryClient.invalidateQueries({ queryKey: roomSeatsKey(input.roomId) }),
        queryClient.invalidateQueries({ queryKey: roomPermissionsKey(input.roomId) }),
      ]);
    },
  });
}
