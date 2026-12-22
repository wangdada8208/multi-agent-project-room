import { MessageSquareText } from "lucide-react";
import type { SeatViewLocal } from "../../lib/localHelper";
import { formatSeatGuardMessage } from "../../domain/roomStreamAndCreationUx";

export function SeatGuardNotice({ seats, onWriteMessage }: {
  seats: readonly SeatViewLocal[];
  onWriteMessage?: () => void;
}) {
  if (seats.length === 0) return null;
  const copy = formatSeatGuardMessage(seats.map((seat) => seat.agentKey));
  return <div className="wb-loop-guard wb-loop-guard--room" role="status">
    <MessageSquareText size={16} aria-hidden="true" />
    <span><strong>{copy.headline}</strong>{copy.detail}</span>
    {onWriteMessage && <button type="button" onClick={onWriteMessage}>去发消息</button>}
  </div>;
}
