import { Pin } from "lucide-react";
const LOCAL_ONLY_PIN_LABEL = "钉在房顶（只对我）";
const LOCAL_ONLY_HINT = "只保存在这台设备上，别人看不到。";
import "./PinnedBar.css";

/**
 * 房顶钉条（P0-5）：单条、只对我。摘录在渲染时由已解密消息按编号现取，本组件只收已拼好的显示行，
 * 绝不把正文字段写入本地偏好。锁定态调用方不得渲染本条（只渲染元数据占位）。
 */
export function PinnedBar({ sender, excerpt, onJump, onUnpin }: {
  sender: string;
  excerpt: string;
  onJump: () => void;
  onUnpin: () => void;
}) {
  return (
    <div className="wb-pinned-bar" role="region" aria-label={`${LOCAL_ONLY_PIN_LABEL}，${LOCAL_ONLY_HINT}`}>
      <button type="button" className="wb-pinned-bar__jump" onClick={onJump}>
        <Pin size={14} aria-hidden="true" />
        <span>
          <strong>{sender}</strong>
          <span className="wb-pinned-bar__excerpt">：{excerpt}</span>
        </span>
      </button>
      <button type="button" className="wb-pinned-bar__unpin" onClick={onUnpin} aria-label="取消钉住">
        取消钉住
      </button>
    </div>
  );
}
