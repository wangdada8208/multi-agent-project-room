import "../ui/glisseCompat";
import { Glass } from "glisse";
import { Bot, Check, Lock, Plus, X } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "../ui/Button";
import "./HomeStartCard.css";

export function HomeStartCard({
  roomStepDone,
  onCreateRoom,
  onDismiss,
  compact = false,
  eyebrow = "两步开始",
}: {
  roomStepDone: boolean;
  onCreateRoom: () => void;
  onDismiss?: () => void;
  compact?: boolean;
  eyebrow?: string;
}) {
  return (
    <section className={`wb-home-start${compact ? " wb-home-start--compact" : ""}`} aria-label="两步上手">
      <Glass variant="regular" className="wb-glass-bg" aria-hidden="true" />
      <div className="wb-home-start__head">
        <div>
          <span className="wb-home-start__eyebrow">{eyebrow}</span>
          <h2>{roomStepDone ? "房间开好了，下一步接助手" : "先开房间，再接助手"}</h2>
          <p>一个人可以带多个助手。之后也可以邀请同事进同一间房。</p>
        </div>
        {onDismiss && (
          <Button variant="ghost" size="sm" className="wb-home-start__dismiss" aria-label="收起上手卡" onClick={onDismiss}>
            <X size={15} strokeWidth={1.9} aria-hidden="true" />
          </Button>
        )}
      </div>
      <ol className="wb-home-start__steps">
        <li className={roomStepDone ? "is-done" : "is-current"}>
          <span className="wb-home-start__index" aria-hidden="true">
            {roomStepDone ? <Check size={14} strokeWidth={2.4} /> : "1"}
          </span>
          <div className="wb-home-start__copy">
            <strong>新建端到端加密房间</strong>
            <small>选一个模板，或从空白房间开始。</small>
          </div>
          {!roomStepDone && (
            <Button variant="primary" size="md" className="wb-home-start__action" onClick={onCreateRoom}>
              <Plus size={16} strokeWidth={2} aria-hidden="true" />
              新建加密房间
            </Button>
          )}
        </li>
        <li className={roomStepDone ? "is-current" : ""}>
          <span className="wb-home-start__index" aria-hidden="true">2</span>
          <div className="wb-home-start__copy">
            <strong>接入电脑端或云端助手</strong>
            <small>让助手进房干活，你随时验收结果。</small>
          </div>
          <Link to="/agents" className="ui-button ui-button--secondary ui-button--md wb-home-start__action">
            <Bot size={16} strokeWidth={1.9} aria-hidden="true" />
            接入助手
          </Link>
        </li>
      </ol>
      <p className="wb-home-start__note">
        <Lock size={13} strokeWidth={2} aria-hidden="true" />
        房间内容只在成员和已授权助手的设备上解开。
      </p>
    </section>
  );
}
