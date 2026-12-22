import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useSyncExternalStore } from "react";
import type { HomeSummaryResponse } from "../lib/api";
import { buildWorkspaceAttention, type WorkspaceAttention } from "../lib/domain/attentionQueue";

export const HOME_SUMMARY_QUERY_KEY = ["home-summary"] as const;

const EMPTY_WORKSPACE_ATTENTION: WorkspaceAttention = {
  items: [],
  byRoomId: new Map(),
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isHomeSummaryResponse(value: unknown): value is HomeSummaryResponse {
  return isRecord(value) && Array.isArray(value.rooms) && isRecord(value.room_summaries);
}

export function useWorkspaceAttention(): WorkspaceAttention {
  const queryClient = useQueryClient();
  const subscribe = useCallback(
    (onStoreChange: () => void) => queryClient.getQueryCache().subscribe(() => queueMicrotask(onStoreChange)),
    [queryClient],
  );
  const getSnapshot = useCallback(
    () => queryClient.getQueryData<HomeSummaryResponse | null>(HOME_SUMMARY_QUERY_KEY),
    [queryClient],
  );
  const cachedSummary = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);

  return useMemo(
    () => isHomeSummaryResponse(cachedSummary) ? buildWorkspaceAttention(cachedSummary) : EMPTY_WORKSPACE_ATTENTION,
    [cachedSummary],
  );
}
