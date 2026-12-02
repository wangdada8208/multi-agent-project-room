import { ArrowDown } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ComponentProps, type ReactNode } from "react";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import type { StreamItem } from "../../lib/domain/streamItems";
import { Button } from "../ui/Button";
import { MessageItem, StreamItemView, type StreamItemDecisionActions } from "./MessageItem";
import "./MessageStream.css";

const GROUP_WINDOW_MS = 5 * 60 * 1000;
const BOTTOM_DISTANCE_PX = 240;
const JUMP_FADE_MS = 180;

function isContinuation(message: DisplayMessage, previous: DisplayMessage | undefined) {
  if (!previous || message.msg_type === "system" || previous.msg_type === "system") return false;
  if (message.sender_id !== previous.sender_id || message.actor !== previous.actor) return false;
  const currentTime = Date.parse(message.created_at);
  const previousTime = Date.parse(previous.created_at);
  if (Number.isNaN(currentTime) || Number.isNaN(previousTime)) return false;
  const elapsed = currentTime - previousTime;
  return elapsed >= 0 && elapsed <= GROUP_WINDOW_MS;
}

function messageStreamItems(messages: readonly DisplayMessage[]): StreamItem[] {
  return messages.map((message) => ({ type: "message", id: message.id, message }));
}

export function MessageList({ messages, byId, notice, items, decisionActions, onAssistantStatusSelect, ...actions }: Omit<ComponentProps<typeof MessageItem>, "message" | "replyTo" | "continued"> & {
  messages: DisplayMessage[];
  byId: ReadonlyMap<string, DisplayMessage>;
  notice?: ReactNode;
  items?: StreamItem[];
  decisionActions?: StreamItemDecisionActions;
  onAssistantStatusSelect?: ComponentProps<typeof StreamItemView>["onAssistantStatusSelect"];
}) {
  const ref = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const seenLastId = useRef<string | undefined>(undefined);
  const fadeTimer = useRef<number | undefined>(undefined);
  const [jump, setJumpState] = useState({ away: false, unread: 0, leaving: false });
  const jumpRef = useRef(jump);
  const setJump = (update: typeof jump | ((current: typeof jump) => typeof jump)) => {
    const next = typeof update === "function" ? update(jumpRef.current) : update;
    jumpRef.current = next;
    setJumpState(next);
  };
  const clearFadeTimer = () => window.clearTimeout(fadeTimer.current);
  const scheduleJumpRemoval = () => {
    clearFadeTimer();
    fadeTimer.current = window.setTimeout(() => {
      setJump((current) => current.leaving ? { away: false, unread: 0, leaving: false } : current);
    }, JUMP_FADE_MS);
  };
  useEffect(() => () => window.clearTimeout(fadeTimer.current), []);
  const lastId = messages.at(-1)?.id;
  const streamItems = items ?? messageStreamItems(messages);
  const streamSignature = streamItems.map((item) => item.id).join("\n");
  const decisionCount = streamItems.reduce((count, item) => count + (item.type === "decision" ? 1 : 0), 0);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const previousLastId = seenLastId.current;
    const previousIndex = previousLastId ? messages.findIndex((message) => message.id === previousLastId) : -1;
    const appended = previousIndex >= 0 ? messages.length - previousIndex - 1 : 0;
    if (atBottom.current) {
      el.scrollTop = el.scrollHeight;
      setJump((current) => current.unread === 0 ? current : { ...current, unread: 0 });
    } else if (appended > 0) {
      setJump((current) => ({ away: true, unread: current.unread + appended, leaving: false }));
    }
    seenLastId.current = lastId;
  }, [lastId, messages, streamSignature]);

  const updateScrollState = (el: HTMLDivElement) => {
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distance <= BOTTOM_DISTANCE_PX;
    atBottom.current = nearBottom;
    const current = jumpRef.current;
    if (nearBottom) {
      if (current.away) {
        setJump({ away: false, unread: 0, leaving: true });
        scheduleJumpRemoval();
      } else if (!current.leaving && current.unread !== 0) {
        setJump({ away: false, unread: 0, leaving: false });
      }
      return;
    }
    clearFadeTimer();
    if (!current.away || current.leaving) setJump({ away: true, unread: current.unread, leaving: false });
  };

  const scrollToBottom = () => {
    const el = ref.current;
    if (!el) return;
    atBottom.current = true;
    setJump((current) => ({ ...current, unread: 0 }));
    const reducedMotion = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const top = el.scrollHeight;
    if (typeof el.scrollTo === "function") {
      try {
        el.scrollTo({ top, behavior: reducedMotion ? "auto" : "smooth" });
      } catch {
        el.scrollTop = top;
      }
    } else {
      el.scrollTop = top;
    }
  };

  const renderItem = (item: StreamItem, index: number, allItems: readonly StreamItem[]) => {
    const previous = allItems[index - 1];
    const previousMessage = item.type === "message" && previous?.type === "message" ? previous.message : undefined;
    const message = item.type === "message" ? item.message : undefined;
    return <StreamItemView key={item.id} item={item}
      continued={Boolean(message && previousMessage && isContinuation(message, previousMessage))}
      replyTo={message?.replyToId ? byId.get(message.replyToId) : undefined}
      decisionActions={decisionActions} onAssistantStatusSelect={onAssistantStatusSelect} {...actions} />;
  };

  const jumpText = `${jump.unread > 0 ? `${jump.unread} 条新消息 ↓` : "回到最新消息 ↓"}${decisionCount > 0 ? ` · ${decisionCount} 件等你拍板` : ""}`;

  return (
    <div className="wb-stream-shell">
      <div className="wb-stream" ref={ref} role="log" aria-label="房间消息" data-glisse-backdrop=""
        onScroll={({ currentTarget: el }) => updateScrollState(el)}>
        <div className="wb-stream__inner">
          {notice}
          {items
            ? streamItems.map((item, index) => renderItem(item, index, streamItems))
            : <>
              {messages.map((message, index) => renderItem({ type: "message", id: message.id, message }, index, streamItems))}
            </>}
        </div>
      </div>
      {(jump.away || jump.leaving) && (
        <Button variant="secondary" size="sm" className={`wb-stream-jump${jump.leaving ? " wb-stream-jump--leaving" : ""}`}
          icon={<ArrowDown aria-hidden="true" />} onClick={scrollToBottom}
          aria-label={`${jumpText}，点按滚动到最新消息`} tabIndex={jump.leaving ? -1 : 0}>
          <span className="wb-stream-jump__text">{jumpText}</span>
        </Button>
      )}
    </div>
  );
}
