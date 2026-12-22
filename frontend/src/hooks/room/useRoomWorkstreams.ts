import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { dedupeByIdStable } from "../../domain/roomHooksAndApiResilience";
import {
  listAssistantWorkstreams,
  sortAssistantWorkstreams,
  type AssistantWorkstream,
  type AssistantWorkstreamFeed,
} from "../../lib/domain/assistantWorkstream";

export const ROOM_WORKSTREAMS_STALE_MS = 10_000;
export const ROOM_WORKSTREAMS_REFETCH_MS = 5_000;
export const ROOM_WORKSTREAMS_GC_MS = 5 * 60_000;

const EMPTY_WORKSTREAMS: readonly AssistantWorkstream[] = [];

export function roomWorkstreamsQueryKey(roomId: string): readonly ["rooms", string, "workstreams"] {
  return ["rooms", roomId, "workstreams"] as const;
}

export const ROOM_WORKSTREAMS_FIRST_FETCH_DELAY_MS = import.meta.env.MODE === "test" ? 0 : 900;

export function useRoomWorkstreams(roomId: string | null, enabled: boolean, immediate = false): {
  query: UseQueryResult<AssistantWorkstreamFeed | null, Error>;
  feed: AssistantWorkstreamFeed | null;
  workstreams: readonly AssistantWorkstream[];
} {
  const queryClient = useQueryClient();
  const key = roomWorkstreamsQueryKey(roomId ?? "missing-room");
  const [settled, setSettled] = useState(() => immediate || Boolean(roomId && queryClient.getQueryData(key)));
  useEffect(() => {
    if (!enabled || !roomId) {
      setSettled(false);
      return undefined;
    }
    if (immediate || queryClient.getQueryData(key) || ROOM_WORKSTREAMS_FIRST_FETCH_DELAY_MS === 0) {
      setSettled(true);
      return undefined;
    }
    const timer = window.setTimeout(() => setSettled(true), ROOM_WORKSTREAMS_FIRST_FETCH_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [enabled, immediate, key, queryClient, roomId]);
  const query = useQuery({
    queryKey: key,
    queryFn: async () => {
      const result = await listAssistantWorkstreams(roomId ?? "");
      if (!result) return null;
      const deduped = dedupeByIdStable(result.workstreams, (item) => item.seatId, { prefer: "last" });
      return { ...result, workstreams: deduped, count: deduped.length };
    },
    enabled: Boolean(roomId) && enabled && settled,
    staleTime: ROOM_WORKSTREAMS_STALE_MS,
    gcTime: ROOM_WORKSTREAMS_GC_MS,
    refetchInterval: ROOM_WORKSTREAMS_REFETCH_MS,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: false,
    retry: false,
  });
  const workstreams = useMemo(
    () => query.data?.workstreams ? sortAssistantWorkstreams(query.data.workstreams) : EMPTY_WORKSTREAMS,
    [query.data],
  );
  return { query, feed: query.data ?? null, workstreams };
}
