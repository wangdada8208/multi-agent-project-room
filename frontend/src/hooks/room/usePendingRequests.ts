import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { dedupeByIdStable } from "../../domain/roomHooksAndApiResilience";
import { cloudInviteName } from "../../lib/domain/cloudInvite";
import { pendingRequestsFrom } from "../../lib/domain/pendingRequests";
import { approveRedemption, denyRedemption, listRoomRedemptions } from "../../lib/localHelper";
import { redemptionsKey, roomPermissionsKey, roomSeatsKey, ROOM_BOOTSTRAP_CACHE_STALE_MS } from "./useRoomData";

export { redemptionsKey } from "./useRoomData";

export function usePendingRequests(roomId: string, isOwner: boolean, refetchInterval = 4000) {
  const client = useQueryClient();
  const queryKey = [...redemptionsKey(roomId), "pending"];
  const query = useQuery({
    queryKey,
    queryFn: () => listRoomRedemptions(roomId, "pending"),
    enabled: Boolean(roomId && isOwner),
    staleTime: ROOM_BOOTSTRAP_CACHE_STALE_MS,
    refetchOnMount: false,
    refetchInterval,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const decide = useMutation({
    mutationFn: (input: { id: string; approved: boolean; options?: Parameters<typeof approveRedemption>[2]; reason?: string }) =>
      input.approved
        ? approveRedemption(roomId, input.id, ...(input.options ? [input.options] : []))
        : denyRedemption(roomId, input.id, ...(input.reason ? [input.reason] : [])),
    onSettled: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: redemptionsKey(roomId) }),
        client.invalidateQueries({ queryKey: roomSeatsKey(roomId) }),
        client.invalidateQueries({ queryKey: roomPermissionsKey(roomId) }),
      ]);
    },
  });
  const requests = pendingRequestsFrom(query.data ?? [], (token) => cloudInviteName(token));
  return { query, requests: dedupeByIdStable(requests, (row) => row.id, { prefer: "last" }), decide };
}
