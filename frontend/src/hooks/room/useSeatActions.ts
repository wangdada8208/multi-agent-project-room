import { useRef, useState } from "react";
import {
  buildSeatLockKey,
  createIdempotentActionLock,
  formatPlainErrorMessage,
  mergeUniqueRevocations,
  runWithActionLock,
} from "../../domain/roomHooksAndApiResilience";
import { pauseRoomSeat, removeRoomSeat, resumeRoomSeat, setLocalSeatMode, type HubSeatView } from "../../lib/localHelper";
import {
  executeRevocationIntent,
  listRoomRevocations,
  type RoomRevocationView,
  type XmtpClientLike,
} from "../../lib/seatGroupSync";

export interface SeatRemovalOutcome {
  hubRemoved: boolean;
  fullyRevoked: boolean;
  pendingRevocations: RoomRevocationView[];
  message: string;
}

/** Hub-first seat removal: authorization ends immediately, then durable revoking
 * intents are settled client-side with bounded phases.  A missing/unlocked XMTP
 * client never means the Hub row survived; it means the outcome is explicitly pending.
 */
export async function removeSeatFromRoom(
  seat: HubSeatView,
  client?: XmtpClientLike | null,
  _groupId?: string | null,
): Promise<SeatRemovalOutcome> {
  await removeRoomSeat(seat.room_id, seat.seat_id);
  const revocations = mergeUniqueRevocations<RoomRevocationView>(
    await listRoomRevocations(seat.room_id),
    seat.seat_id,
    seat.agent_user_id,
  );
  if (revocations.length === 0) {
    return { hubRemoved: true, fullyRevoked: true, pendingRevocations: [], message: "席位已移出" };
  }
  const pending: RoomRevocationView[] = [];
  for (const revocation of revocations) {
    try {
      const outcome = await executeRevocationIntent({ client, revocation });
      if (outcome !== "revoked") pending.push(revocation);
    } catch {
      pending.push(revocation);
    }
  }
  return {
    hubRemoved: true,
    fullyRevoked: pending.length === 0,
    pendingRevocations: pending,
    message: pending.length === 0
      ? "席位已移出，加密群核对完成"
      : "席位权限已收回，但加密群核对还没完成。请到成员面板点「重新核对并移出」。",
  };
}

export function useSeatActions(client?: XmtpClientLike | null, groupId?: string | null, onChanged?: () => void) {
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [removeError, setRemoveError] = useState("");
  const [pausingId, setPausingId] = useState<string | null>(null);
  const [pauseError, setPauseError] = useState("");
  const [modeChangingId, setModeChangingId] = useState<string | null>(null);
  const [modeError, setModeError] = useState("");
  const busy = useRef(false);
  const actionLock = useRef(createIdempotentActionLock());

  async function handleRemoveSeat(seat: HubSeatView) {
    if (busy.current) return;
    await runWithActionLock(actionLock.current, buildSeatLockKey(seat.room_id, seat.seat_id, "remove"), async () => {
      busy.current = true;
      setRemovingId(seat.seat_id);
      setRemoveError("");
      try {
        const outcome = await removeSeatFromRoom(seat, client, groupId);
        if (!outcome.fullyRevoked) setRemoveError(outcome.message);
        onChanged?.();
      } catch (err) {
        setRemoveError(formatPlainErrorMessage(err, "移出席位失败，请重试。"));
      } finally {
        busy.current = false;
        setRemovingId(null);
      }
    });
  }

  async function handleSetPaused(seat: HubSeatView, paused: boolean) {
    if (busy.current) return;
    await runWithActionLock(actionLock.current, buildSeatLockKey(seat.room_id, seat.seat_id, "pause"), async () => {
      busy.current = true;
      setPausingId(seat.seat_id);
      setPauseError("");
      try {
        await (paused ? pauseRoomSeat : resumeRoomSeat)(seat.room_id, seat.seat_id);
        onChanged?.();
      } catch (err) {
        setPauseError(formatPlainErrorMessage(err, "更新席位状态失败，请重试。"));
      } finally {
        busy.current = false;
        setPausingId(null);
      }
    });
  }


  async function handleSetResponseMode(seat: HubSeatView, mode: "active" | "watch") {
    if (busy.current) return;
    await runWithActionLock(actionLock.current, buildSeatLockKey(seat.room_id, seat.seat_id, "mode"), async () => {
      busy.current = true;
      setModeChangingId(seat.seat_id);
      setModeError("");
      try {
        await setLocalSeatMode(seat.seat_id, mode);
        onChanged?.();
      } catch (err) {
        setModeError(formatPlainErrorMessage(err, "切换助手发言状态失败，请重试。"));
      } finally {
        busy.current = false;
        setModeChangingId(null);
      }
    });
  }

  return { removingId, removeError, pausingId, pauseError, modeChangingId, modeError, handleRemoveSeat, handleSetPaused, handleSetResponseMode };
}
