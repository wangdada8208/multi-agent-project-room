import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isSafeEntityId, sanitizeHelperDisplayLabel } from "../../domain/onboardingOverlaysAndHooksGuards";
import {
  createRoom,
  fetchRooms,
  getHomeSummary,
  roomsFromHomeSummary,
  type HomeSummaryResponse,
  type HomeSummaryRoom,
} from "../../lib/api";
import type { Room } from "../../types/chat";

function isHomeSummaryResponse(value: unknown): value is HomeSummaryResponse {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as { rooms?: unknown; room_summaries?: unknown };
  return Array.isArray(candidate.rooms)
    && typeof candidate.room_summaries === "object"
    && candidate.room_summaries !== null;
}

function homeSummaryRoomFrom(room: Room): HomeSummaryRoom {
  return {
    id: room.id,
    name: sanitizeHelperDisplayLabel(room.name, "未命名房间", 80),
    description: room.description || null,
    created_by: room.created_by ?? null,
    is_active: true,
    transport: room.transport ?? "xmtp",
    xmtp_group_id: room.xmtp_group_id ?? null,
    settings_version: room.settings_version ?? 0,
    created_at: room.created_at || null,
  };
}

export type TargetRoomSelectionState =
  | { kind: "loading" }
  | { kind: "empty" }
  | { kind: "selected"; roomId: string; automatic: boolean }
  | { kind: "needs-selection" };

/** 把“目标房间”收敛成一个状态机：只有一个房间才自动选；多个房间必须等人明确选择。 */
export function resolveTargetRoomSelection({
  fixedRoomId,
  requestedRoomId,
  rooms,
  roomsLoaded,
}: {
  fixedRoomId?: string;
  requestedRoomId?: string;
  rooms: readonly Pick<Room, "id">[];
  roomsLoaded: boolean;
}): TargetRoomSelectionState {
  if (fixedRoomId) return { kind: "selected", roomId: fixedRoomId, automatic: false };
  if (!roomsLoaded) return { kind: "loading" };
  if (rooms.length === 0) return { kind: "empty" };
  if (requestedRoomId && rooms.some((room) => room.id === requestedRoomId)) {
    return { kind: "selected", roomId: requestedRoomId, automatic: false };
  }
  if (rooms.length === 1) return { kind: "selected", roomId: rooms[0].id, automatic: true };
  return { kind: "needs-selection" };
}

export function useTargetRoom({ fixedRoomId, selectedRoomId, onSelect }: {
  fixedRoomId?: string;
  selectedRoomId?: string;
  onSelect?: (id: string) => void;
}) {
  const [localPick, setLocalPick] = useState("");
  const client = useQueryClient();
  const homeSummaryQuery = useQuery({
    queryKey: ["home-summary"],
    queryFn: getHomeSummary,
    enabled: !fixedRoomId,
    retry: false,
  });
  const homeSummary = isHomeSummaryResponse(homeSummaryQuery.data) ? homeSummaryQuery.data : undefined;
  const useSummary = Boolean(homeSummary);
  const useLegacyRooms = !fixedRoomId && homeSummaryQuery.isSuccess && !useSummary;
  const roomsQuery = useQuery({
    queryKey: ["rooms"],
    queryFn: fetchRooms,
    enabled: useLegacyRooms,
  });
  const rooms = useSummary && homeSummary ? roomsFromHomeSummary(homeSummary) : roomsQuery.data ?? [];
  const requested = selectedRoomId || localPick;
  const roomsLoaded = Boolean(fixedRoomId || useSummary || roomsQuery.isSuccess);
  const selection = resolveTargetRoomSelection({ fixedRoomId, requestedRoomId: requested, rooms, roomsLoaded });
  const roomId = selection.kind === "selected" ? selection.roomId : "";
  function selectRoom(id: string) {
    if (id && !isSafeEntityId(id)) return;
    setLocalPick(id);
    onSelect?.(id);
  }
  const create = useMutation({
    mutationFn: (name: string) => createRoom(name),
    onSuccess: (room) => {
      client.setQueryData(["rooms"], [room, ...rooms.filter(({ id }) => id !== room.id)]);
      client.setQueryData<HomeSummaryResponse | null>(["home-summary"], (current) => {
        if (!isHomeSummaryResponse(current)) return current;
        return {
          ...current,
          rooms: [homeSummaryRoomFrom(room), ...current.rooms.filter(({ id }) => id !== room.id)],
        };
      });
      void client.invalidateQueries({ queryKey: ["home-summary"] });
      selectRoom(room.id);
    },
  });
  const error = useLegacyRooms ? roomsQuery.error : useSummary ? null : homeSummaryQuery.error;
  return { roomId, rooms, roomsLoaded, selection, error, create, selectRoom };
}
