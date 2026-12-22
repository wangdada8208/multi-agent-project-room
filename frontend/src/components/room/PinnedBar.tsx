import { Pin } from "lucide-react";
import {
  formatPinnedSummary,
  PINNED_BAR_HINT,
  PINNED_BAR_LABEL,
  PINNED_BAR_TAG,
} from "../../lib/domain/roomHeaderTrust";
import { truncatePinnedSummaryText } from "../../domain/roomStreamAndCreationUx";
import "./PinnedBar.css";

/**
 * 房顶钉条（P0-5 / Wave 194C）：单条、只对我。摘录在渲染时由已解密消息按编号现取，
 * 本组件只收已拼好的显示行，绝不把正文字段写入本地偏好。锁定态调用方不得渲染本条。
 */
export function PinnedBar({ sender, excerpt, onJump, onUnpin }: {
  sender: string;
  excerpt: string;
  onJump: () => void;
  onUnpin: () => void;
}) {
  const summary = formatPinnedSummary(sender, excerpt);
  const safeSender = truncatePinnedSummaryText(summary.sender, 24) || "房间成员";
  const safeExcerpt = truncatePinnedSummaryText(summary.excerpt, 84) || "已钉住的消息";
  return (
    <div className="wb-pinned-bar" role="region" aria-label={`${PINNED_BAR_LABEL}，${PINNED_BAR_HINT}`}>
      <button type="button" className="wb-pinned-bar__jump" onClick={onJump}>
        <span className="wb-pinned-bar__icon" aria-hidden="true">
          <Pin size={14} strokeWidth={2} />
        </span>
        <span className="wb-pinned-bar__copy">
          <strong>{safeSender}</strong>
          <span className="wb-pinned-bar__excerpt">：{safeExcerpt}</span>
        </span>
        <span className="wb-pinned-bar__tag" aria-hidden="true">{PINNED_BAR_TAG}</span>
      </button>
      <button type="button" className="wb-pinned-bar__unpin" onClick={onUnpin} aria-label="取消钉住">
        取消钉住
      </button>
    </div>
  );
}
