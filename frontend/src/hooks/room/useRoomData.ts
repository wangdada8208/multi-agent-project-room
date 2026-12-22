import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import {
  dedupeByIdStable,
  encodePathSegment,
  isRetryableHttpStatus,
} from "../../domain/roomHooksAndApiResilience";
import { fetchRoomBootstrap, type RoomBootstrapResponse } from "../../lib/api";
import { ApiError, apiJson } from "../../lib/apiError";
import { listRoomSeats } from "../../lib/localHelper";
import { seatWorkStatesKey } from "./useSeatWorkStates";
import type { RoomPermissionMember as HubPermissionMember } from "../../hubContracts.generated";
import type { Room, RoomTask } from "../../types/chat";

export type RoomPermissionMember = Pick<HubPermissionMember,
  "user_id" | "role" | "username" | "display_name" | "avatar_url" | "user_type"
> & Partial<Pick<HubPermissionMember, "xmtp_address">>;

interface RoomPermissions {
  members?: RoomPermissionMember[];
}

const roomErrors: Record<number, string> = {
  403: "你没有这个房间的访问权限。",
  404: "房间不存在或已删除。",
  410: "邀请已过期，请联系房主获取新的邀请。",
};

export const ROOM_BOOTSTRAP_CACHE_STALE_MS = 5_000;
export const roomBootstrapKey = (roomId: string) => ["rooms", roomId, "bootstrap"];
export const roomPermissionsKey = (roomId: string) => ["rooms", roomId, "permissions"];
export const roomSeatsKey = (roomId: string) => ["rooms", roomId, "seats"];
export const redemptionsKey = (roomId: string) => ["rooms", roomId, "redemptions"];
export const roomTasksKey = (roomId: string) => ["rooms", roomId, "tasks"];

function roomFromBootstrap(room: RoomBootstrapResponse["room"]): Room {
  return {
    id: room.id,
    name: room.name,
    description: room.description ?? "",
    created_by: room.created_by,
    created_at: room.created_at ?? "",
    transport: room.transport,
    xmtp_group_id: room.xmtp_group_id,
    settings_version: room.settings_version,
  };
}

function tasksFromBootstrap(tasks: RoomBootstrapResponse["tasks"]): RoomTask[] {
  return tasks.map((task) => ({
    id: task.id,
    source_agent: task.source_agent,
    target_agent: task.target_agent,
    query: task.query,
    status: task.status,
    result: task.result,
    room_id: task.room_id,
    source_message_id: task.source_message_id,
    approval_id: task.approval_id,
    event_seq: task.event_seq,
    created_at: task.created_at ?? "",
    completed_at: task.completed_at,
  }));
}

export function hydrateRoomBootstrapCache(queryClient: QueryClient, roomId: string, bootstrap: RoomBootstrapResponse) {
  queryClient.setQueryDefaults(seatWorkStatesKey(roomId), {
    staleTime: ROOM_BOOTSTRAP_CACHE_STALE_MS,
    refetchOnMount: false,
  });
  queryClient.setQueryData(["rooms", roomId], roomFromBootstrap(bootstrap.room));
  queryClient.setQueryData(roomPermissionsKey(roomId), { members: bootstrap.permissions });
  queryClient.setQueryData(roomSeatsKey(roomId), dedupeByIdStable(bootstrap.seats, (seat) => seat.seat_id, { prefer: "last" }));
  queryClient.setQueryData(seatWorkStatesKey(roomId), (bootstrap.work_states ?? []).map((state) => ({
    seatId: state.seat_id,
    workState: state.work_state,
    updatedAt: state.updated_at,
  })));
  queryClient.setQueryData([...redemptionsKey(roomId), "pending"], dedupeByIdStable(bootstrap.pending_redemptions, (row) => row.id, { prefer: "last" }));
  queryClient.setQueryData(roomTasksKey(roomId), dedupeByIdStable(tasksFromBootstrap(bootstrap.tasks), (task) => task.id, { prefer: "last" }));
}

export function useRoomBootstrap(roomId: string, enabled: boolean) {
  const queryClient = useQueryClient();
  queryClient.setQueryDefaults(["home-summary"], { staleTime: 30_000 });
  return useQuery({
    queryKey: roomBootstrapKey(roomId),
    queryFn: async () => {
      const bootstrap = await fetchRoomBootstrap(roomId);
      hydrateRoomBootstrapCache(queryClient, roomId, bootstrap);
      return bootstrap;
    },
    enabled: enabled && Boolean(roomId),
    staleTime: ROOM_BOOTSTRAP_CACHE_STALE_MS,
    retry: false,
  });
}

export function useRoomData(roomId: string, userId: string | undefined, enabled: boolean) {
  const bootstrapQuery = useRoomBootstrap(roomId, enabled);
  const bootstrapFresh = bootstrapQuery.isSuccess
    && Date.now() - bootstrapQuery.dataUpdatedAt < ROOM_BOOTSTRAP_CACHE_STALE_MS;
  const roomBootstrapSettled = !bootstrapQuery.isFetching && (bootstrapFresh || bootstrapQuery.isError);
  const childQueriesEnabled = enabled && roomBootstrapSettled;
  const roomQuery = useQuery({
    queryKey: ["rooms", roomId],
    queryFn: async () => (await apiJson<{ room: Room }>(`/api/v1/rooms/${encodePathSegment(roomId, "房间编号")}`)).room,
    enabled: childQueriesEnabled,
    staleTime: ROOM_BOOTSTRAP_CACHE_STALE_MS,
    retry: (count, error) => (error instanceof ApiError ? isRetryableHttpStatus(error.status) : true) && count < 3,
  });
  const permissionsQuery = useQuery({
    queryKey: roomPermissionsKey(roomId),
    queryFn: () => apiJson<RoomPermissions>(`/api/v1/rooms/${encodePathSegment(roomId, "房间编号")}/permissions`),
    enabled: childQueriesEnabled,
    staleTime: ROOM_BOOTSTRAP_CACHE_STALE_MS,
    retry: false,
  });
  const myRoomRole = userId ? permissionsQuery.data?.members?.find((member) => member.user_id === userId)?.role : undefined;
  const roomSeatsQuery = useQuery({
    queryKey: roomSeatsKey(roomId),
    queryFn: () => listRoomSeats(roomId),
    enabled: childQueriesEnabled,
    staleTime: ROOM_BOOTSTRAP_CACHE_STALE_MS,
    refetchInterval: myRoomRole === "owner" ? 5000 : 15000,
    refetchIntervalInBackground: false,
  });
  const status = roomQuery.error instanceof ApiError ? roomQuery.error.status : undefined;
  const roomError = roomQuery.isError ? {
    status,
    message: (status && roomErrors[status]) || "房间不存在或没有访问权限。",
  } : null;
  return {
    roomQuery, permissionsQuery, roomSeatsQuery, myRoomRole, roomError, roomBootstrapSettled,
    pendingApproval: roomQuery.error instanceof ApiError && roomQuery.error.status === 403 && roomQuery.error.code === "pending_approval",
    isObserver: myRoomRole === "viewer" || myRoomRole === "observer",
  };
}
