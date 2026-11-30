import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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
    name: room.name,
    description: room.description || null,
    created_by: room.created_by ?? null,
    is_active: true,
    transport: room.transport ?? "xmtp",
    xmtp_group_id: room.xmtp_group_id ?? null,
    settings_version: room.settings_version ?? 0,
    created_at: room.created_at || null,
  };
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
  const roomId = fixedRoomId ?? (rooms.some((room) => room.id === requested) ? requested : rooms[0]?.id ?? "");
  const pendingAgentApprovalCount = useSummary && homeSummary && roomId
    ? (homeSummary.room_summaries[roomId]?.pending_redemptions ?? []).filter((row) => row.kind === "agent").length
    : 0;
  function selectRoom(id: string) {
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
  const roomsLoaded = Boolean(fixedRoomId || useSummary || roomsQuery.isSuccess);
  const error = useLegacyRooms ? roomsQuery.error : useSummary ? null : homeSummaryQuery.error;
  return { roomId, rooms, roomsLoaded, error, create, selectRoom, pendingAgentApprovalCount };
}
