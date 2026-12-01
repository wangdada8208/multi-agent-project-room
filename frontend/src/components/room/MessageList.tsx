import { ArrowDown } from "lucide-react";
import { useLayoutEffect, useRef, useState, type ComponentProps, type ReactNode } from "react";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import type { StreamItem } from "../../lib/domain/streamItems";
import { MessageItem, StreamItemView, type StreamItemDecisionActions } from "./MessageItem";
import "./MessageStream.css";

const GROUP_WINDOW_MS = 5 * 60 * 1000;
const BOTTOM_DISTANCE_PX = 120;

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
  const [jump, setJump] = useState({ away: false, unread: 0 });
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
      setJump((current) => ({ away: true, unread: current.unread + appended }));
    }
    seenLastId.current = lastId;
  }, [lastId, messages, streamSignature]);

  const updateScrollState = (el: HTMLDivElement) => {
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distance <= BOTTOM_DISTANCE_PX;
    atBottom.current = nearBottom;
    setJump((current) => {
      const unread = nearBottom ? 0 : current.unread;
      const away = !nearBottom;
      return current.away === away && current.unread === unread ? current : { away, unread };
    });
  };

  const scrollToBottom = () => {
    const el = ref.current;
    if (!el) return;
    atBottom.current = true;
    setJump({ away: false, unread: 0 });
    const reducedMotion = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const top = el.scrollHeight;
    if (typeof el.scrollTo === "function") {
      try {
        el.scrollTo({ top, behavior: reducedMotion ? "auto" : "smooth" });
        return;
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

  const jumpText = `${jump.unread > 0 ? `有 ${jump.unread} 条新消息` : "回到底部"}${decisionCount > 0 ? ` · ${decisionCount} 件等你拍板` : ""}`;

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
      {jump.away && (
        <button type="button" className="wb-stream-jump" onClick={scrollToBottom}
          aria-label={`${jumpText}${jump.unread > 0 ? "，回到底部" : ""}`}>
          <ArrowDown size={14} strokeWidth={2} />
          <span>{jumpText}</span>
        </button>
      )}
    </div>
  );
}
