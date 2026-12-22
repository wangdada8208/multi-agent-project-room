import { useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  dedupeByIdStable,
  formatPlainErrorMessage,
  normalizeSeatWorkStatePatch,
} from "../../domain/roomHooksAndApiResilience";
import {
  listSeatWorkStates,
  setSeatWorkState,
  type SeatWorkStateView,
} from "../../lib/seatWorkStates";

const EMPTY_STATES: SeatWorkStateView[] = [];

export const seatWorkStatesKey = (roomId: string) => ["rooms", roomId, "seat-work-states"] as const;
export const seatWorkStateSummaryKey = ["seat-work-states", "summary"] as const;

export function useSeatWorkStates(roomId: string, enabled: boolean) {
  const queryClient = useQueryClient();
  const [updating, setUpdating] = useState<{ roomId: string; seatId: string } | null>(null);
  const [error, setError] = useState<{ roomId: string; text: string } | null>(null);
  const busyRooms = useRef(new Set<string>());
  const query = useQuery({
    queryKey: seatWorkStatesKey(roomId),
    queryFn: () => listSeatWorkStates(roomId),
    enabled: enabled && Boolean(roomId),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const states = useMemo(
    () => dedupeByIdStable(query.data ?? EMPTY_STATES, (state) => state.seatId, { prefer: "last" }),
    [query.data],
  );
  const bySeatId = useMemo(() => new Map(states.map((state) => [state.seatId, state])), [states]);

  async function markSeatIdle(seatId: string) {
    const operationRoomId = roomId;
    if (busyRooms.current.has(operationRoomId)) return;
    busyRooms.current.add(operationRoomId);
    setUpdating({ roomId: operationRoomId, seatId });
    setError(null);
    const key = seatWorkStatesKey(operationRoomId);
    const previous = queryClient.getQueryData<SeatWorkStateView[]>(key);
    if (previous) {
      queryClient.setQueryData(key, normalizeSeatWorkStatePatch(previous, seatId, "idle"));
    }
    try {
      await setSeatWorkState(operationRoomId, seatId, "idle");
      void queryClient.invalidateQueries({ queryKey: seatWorkStateSummaryKey });
    } catch (cause) {
      if (previous) queryClient.setQueryData(key, previous);
      setError({ roomId: operationRoomId, text: formatPlainErrorMessage(cause, "更新助手状态失败，请重试。") });
    } finally {
      busyRooms.current.delete(operationRoomId);
      setUpdating((current) => current?.roomId === operationRoomId ? null : current);
    }
  }

  const updatingSeatId = updating?.roomId === roomId ? updating.seatId : null;
  const updateError = error?.roomId === roomId ? error.text : "";

  return { states, bySeatId, updatingSeatId, updateError, markSeatIdle, query };
}
