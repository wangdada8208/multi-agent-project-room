import { useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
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
  const [updatingSeatId, setUpdatingSeatId] = useState<string | null>(null);
  const [updateError, setUpdateError] = useState("");
  const busy = useRef(false);
  const query = useQuery({
    queryKey: seatWorkStatesKey(roomId),
    queryFn: () => listSeatWorkStates(roomId),
    enabled: enabled && Boolean(roomId),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const states = query.data ?? EMPTY_STATES;
  const bySeatId = useMemo(() => new Map(states.map((state) => [state.seatId, state])), [states]);

  async function markSeatIdle(seatId: string) {
    if (busy.current) return;
    busy.current = true;
    setUpdatingSeatId(seatId);
    setUpdateError("");
    const key = seatWorkStatesKey(roomId);
    const previous = queryClient.getQueryData<SeatWorkStateView[]>(key);
    if (previous) {
      queryClient.setQueryData(key, previous.map((state) => (
        state.seatId === seatId ? { ...state, workState: "idle" as const } : state
      )));
    }
    try {
      await setSeatWorkState(roomId, seatId, "idle");
      void queryClient.invalidateQueries({ queryKey: seatWorkStateSummaryKey });
    } catch (error) {
      if (previous) queryClient.setQueryData(key, previous);
      setUpdateError(error instanceof Error ? error.message : "更新助手状态失败，请重试");
    } finally {
      busy.current = false;
      setUpdatingSeatId(null);
    }
  }

  return { states, bySeatId, updatingSeatId, updateError, markSeatIdle, query };
}
