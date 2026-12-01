import { useMemo } from "react";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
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

export function useRoomWorkstreams(roomId: string | null, enabled: boolean): {
  query: UseQueryResult<AssistantWorkstreamFeed | null, Error>;
  feed: AssistantWorkstreamFeed | null;
  workstreams: readonly AssistantWorkstream[];
} {
  const query = useQuery({
    queryKey: roomWorkstreamsQueryKey(roomId ?? "missing-room"),
    queryFn: () => listAssistantWorkstreams(roomId ?? ""),
    enabled: Boolean(roomId) && enabled,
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
