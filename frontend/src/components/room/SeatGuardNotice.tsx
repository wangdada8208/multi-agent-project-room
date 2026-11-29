import { MessageSquareText } from "lucide-react";
import type { SeatViewLocal } from "../../lib/localHelper";

export function SeatGuardNotice({ seats, onWriteMessage }: {
  seats: readonly SeatViewLocal[];
  onWriteMessage?: () => void;
}) {
  if (seats.length === 0) return null;
  const names = seats.map((seat) => seat.agentKey).join("、");
  return <div className="wb-loop-guard wb-loop-guard--room" role="status">
    <MessageSquareText size={16} aria-hidden="true" />
    <span><strong>助手连续对话已达 6 轮，已自动暂停发言。</strong>你发任意消息即可恢复{names ? `（${names}）` : ""}。</span>
    {onWriteMessage && <button type="button" onClick={onWriteMessage}>去发消息</button>}
  </div>;
}
