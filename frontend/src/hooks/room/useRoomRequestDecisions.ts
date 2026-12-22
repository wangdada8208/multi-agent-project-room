import { useRef, useState } from "react";
import {
  buildDecisionLockKey,
  createIdempotentActionLock,
  dedupeByIdStable,
  formatPlainErrorMessage,
  isScopedStateMatch,
} from "../../domain/roomHooksAndApiResilience";
import type { PendingRequest } from "../../lib/domain/pendingRequests";
import type { usePendingRequests } from "./usePendingRequests";

type ScopedError = { roomId: string; text: string };
type ScopedRequest = { roomId: string; request: PendingRequest };

export function useRoomRequestDecisions(
  decide: ReturnType<typeof usePendingRequests>["decide"],
  addresses: Record<string, string>,
  encrypted: boolean,
  roomId: string,
) {
  const [approved, setApproved] = useState<ScopedRequest[]>([]);
  const [scopedError, setScopedError] = useState<ScopedError | null>(null);
  const busyRooms = useRef(new Set<string>());
  const actionLock = useRef(createIdempotentActionLock());
  const groupAddresses = new Set(Object.values(addresses).map((addr) => addr.toLowerCase()));
  const roomApproved = dedupeByIdStable(
    approved.filter((entry) => isScopedStateMatch(entry.roomId, roomId)).map((entry) => entry.request),
    (req) => req.id,
    { prefer: "last" },
  );
  const syncingRequest = roomApproved.find(({ redeemer_address }) => redeemer_address && !groupAddresses.has(redeemer_address.toLowerCase()));
  const joined = roomApproved.filter(({ redeemer_address }) => redeemer_address && groupAddresses.has(redeemer_address.toLowerCase()));

  async function onDecide(request: PendingRequest, allow: boolean) {
    const decisionRoomId = roomId;
    const lockKey = buildDecisionLockKey(decisionRoomId, request.id, allow ? "approve" : "deny");
    if (busyRooms.current.has(decisionRoomId)) return;
    if (!actionLock.current.tryAcquire(lockKey)) return;
    busyRooms.current.add(decisionRoomId);
    setScopedError((current) => (current?.roomId === decisionRoomId ? null : current));
    try {
      await decide.mutateAsync({ id: request.id, approved: allow });
      if (allow && encrypted && request.redeemer_address) {
        setApproved((previous) => [...previous, { roomId: decisionRoomId, request }]);
      }
    } catch (err) {
      setScopedError({
        roomId: decisionRoomId,
        text: formatPlainErrorMessage(err, "更新入房申请失败，请重试。"),
      });
    } finally {
      busyRooms.current.delete(decisionRoomId);
      actionLock.current.release(lockKey);
    }
  }

  return {
    onDecide,
    error: scopedError?.roomId === roomId ? scopedError.text : "",
    busy: decide.isPending,
    syncing: syncingRequest?.displayName,
    syncingRequest,
    joined,
  };
}
