import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, Fragment, type ComponentProps, type ReactNode } from "react";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import type { StreamItem } from "../../lib/domain/streamItems";
import { Button } from "../ui/Button";
import { groupMessagesForReading, MESSAGE_GROUP_WINDOW_MS } from "../../lib/domain/messageReadingFlow";
import { MessageItem, StreamItemView, type MessageSearchHighlight, type StreamItemDecisionActions } from "./MessageItem";
import { XMTP_LOAD_OLDER_MESSAGES_EVENT } from "../../hooks/room/useXmtpMessages";
import "./MessageStream.css";

const BOTTOM_DISTANCE_PX = 240;
const JUMP_FADE_MS = 180;
const VIRTUALIZE_AFTER = 80;
const ESTIMATED_ROW_HEIGHT = 96;
const ROW_GAP_PX = 3;
const OVERSCAN_PX = 640;
const LOAD_OLDER_DISTANCE_PX = 260;
export const MESSAGE_LIST_SCROLL_TO_EVENT = "parlor:message-list-scroll-to";

function messageStreamItems(messages: readonly DisplayMessage[]): StreamItem[] {
  return messages.map((message) => ({ type: "message", id: message.id, message }));
}

function lowerBound(values: readonly number[], target: number): number {
  let low = 0;
  let high = values.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (values[middle] < target) low = middle + 1;
    else high = middle;
  }
  return low;
}

function setInstantScrollTop(element: HTMLDivElement, top: number): void {
  const previous = element.style.scrollBehavior;
  element.style.scrollBehavior = "auto";
  element.scrollTop = top;
  element.style.scrollBehavior = previous;
}

interface VirtualGeometry {
  starts: number[];
  ends: number[];
  total: number;
}

function measureGeometry(items: readonly StreamItem[], measurements: ReadonlyMap<string, number>): VirtualGeometry {
  const starts: number[] = [];
  const ends: number[] = [];
  let cursor = 0;
  for (const item of items) {
    starts.push(cursor);
    cursor += measurements.get(item.id) ?? ESTIMATED_ROW_HEIGHT;
    ends.push(cursor);
  }
  return { starts, ends, total: cursor };
}

function VirtualRow({ itemId, top, highlighted, onMeasure, children }: {
  itemId: string;
  top: number;
  highlighted: boolean;
  onMeasure: (itemId: string, height: number) => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const measure = useCallback(() => {
    const element = ref.current;
    if (!element) return;
    const height = element.getBoundingClientRect().height;
    if (height > 0) onMeasure(itemId, Math.ceil(height) + ROW_GAP_PX);
  }, [itemId, onMeasure]);
  useLayoutEffect(measure, [measure, children]);
  useEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [measure]);
  return <div ref={ref} className={`wb-stream__virtual-row${highlighted ? " wb-search-hit" : ""}`}
    data-virtual-item-id={itemId} style={{ top }}>{children}</div>;
}

function StaticMessageList({ streamItems, notice, renderItem, decisionCount, jump, scrollToBottom, updateScrollState, refObject }: {
  streamItems: StreamItem[];
  notice?: ReactNode;
  renderItem: (item: StreamItem, index: number, allItems: readonly StreamItem[]) => ReactNode;
  decisionCount: number;
  jump: { away: boolean; unread: number; leaving: boolean };
  scrollToBottom: () => void;
  updateScrollState: (element: HTMLDivElement) => void;
  refObject: React.RefObject<HTMLDivElement | null>;
}) {
  const jumpText = `${jump.unread > 0 ? `${jump.unread} 条新消息 ↓` : "回到最新消息 ↓"}${decisionCount > 0 ? ` · ${decisionCount} 件等你拍板` : ""}`;
  return <div className="wb-stream-shell">
    <div className="wb-stream pd-fade-y" ref={refObject} role="log" aria-label="房间消息" data-glisse-backdrop=""
      onScroll={({ currentTarget: el }) => updateScrollState(el)}>
      <div className="wb-stream__inner" data-rendered-count={streamItems.length}>
        {notice}
        {streamItems.map((item, index) => renderItem(item, index, streamItems))}
      </div>
    </div>
    {(jump.away || jump.leaving) && (
      <Button variant="secondary" size="sm" className={`wb-stream-jump${jump.leaving ? " wb-stream-jump--leaving" : ""}`}
        onClick={scrollToBottom}
        aria-label={`${jumpText}，点按滚动到最新消息`} tabIndex={jump.leaving ? -1 : 0}>
        <span className="wb-stream-jump__text">{jumpText}</span>
      </Button>
    )}
  </div>;
}

export function MessageList({ roomId, messages, byId, notice, items, decisionActions, onAssistantStatusSelect, searchHighlight, ...actions }: Omit<ComponentProps<typeof MessageItem>, "message" | "replyTo" | "continued" | "searchHighlightQuery" | "liveArrival"> & {
  roomId: string;
  messages: DisplayMessage[];
  byId: ReadonlyMap<string, DisplayMessage>;
  notice?: ReactNode;
  items?: StreamItem[];
  decisionActions?: StreamItemDecisionActions;
  onAssistantStatusSelect?: ComponentProps<typeof StreamItemView>["onAssistantStatusSelect"];
  searchHighlight?: MessageSearchHighlight;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const seenLastId = useRef<string | undefined>(undefined);
  const previousFirstId = useRef<string | undefined>(undefined);
  const previousRoomId = useRef(roomId);
  const fadeTimer = useRef<number | undefined>(undefined);
  const highlightTimer = useRef<number | undefined>(undefined);
  const scrollFrame = useRef<number | undefined>(undefined);
  const lastOlderRequest = useRef(0);
  const measurements = useRef(new Map<string, number>());
  const [measurementVersion, setMeasurementVersion] = useState(0);
  const [viewport, setViewport] = useState({ top: 0, height: 760 });
  const [highlightedId, setHighlightedId] = useState<string | null>(null);
  const [jump, setJumpState] = useState({ away: false, unread: 0, leaving: false });
  const jumpRef = useRef(jump);
  const setJump = (update: typeof jump | ((current: typeof jump) => typeof jump)) => {
    const next = typeof update === "function" ? update(jumpRef.current) : update;
    jumpRef.current = next;
    setJumpState(next);
  };
  const dateFadeTimer = useRef<number | undefined>(undefined);
  const clearFadeTimer = () => window.clearTimeout(fadeTimer.current);
  const scheduleJumpRemoval = () => {
    clearFadeTimer();
    fadeTimer.current = window.setTimeout(() => {
      setJump((current) => current.leaving ? { away: false, unread: 0, leaving: false } : current);
    }, JUMP_FADE_MS);
  };
  useEffect(() => () => {
    window.clearTimeout(fadeTimer.current);
    window.clearTimeout(highlightTimer.current);
    window.clearTimeout(dateFadeTimer.current);
    if (scrollFrame.current !== undefined) window.cancelAnimationFrame(scrollFrame.current);
  }, []);
  const lastId = streamItemsLastId(items, messages);
  const fallbackStreamItems = useMemo(() => messageStreamItems(messages), [messages]);
  const streamItems = items ?? fallbackStreamItems;
  const arrivalTrackingRef = useRef<{
    roomId: string;
    initialized: boolean;
    lastMessageId: string | undefined;
    liveIds: Set<string>;
  }>({
    roomId,
    initialized: false,
    lastMessageId: undefined,
    liveIds: new Set<string>(),
  });
  const messageIds = useMemo(
    () => streamItems.flatMap((item) => (item.type === "message" ? [item.message.id] : [])),
    [streamItems],
  );
  const arrivalTracking = arrivalTrackingRef.current;
  if (arrivalTracking.roomId !== roomId) {
    arrivalTracking.roomId = roomId;
    arrivalTracking.initialized = messageIds.length > 0;
    arrivalTracking.lastMessageId = messageIds.at(-1);
    arrivalTracking.liveIds = new Set<string>();
  } else if (!arrivalTracking.initialized) {
    if (messageIds.length > 0) {
      arrivalTracking.initialized = true;
      arrivalTracking.lastMessageId = messageIds.at(-1);
    }
  } else if (messageIds.length > 0) {
    const previousLastIndex = arrivalTracking.lastMessageId ? messageIds.lastIndexOf(arrivalTracking.lastMessageId) : -1;
    if (previousLastIndex >= 0 && previousLastIndex < messageIds.length - 1) {
      for (let idx = previousLastIndex + 1; idx < messageIds.length; idx += 1) {
        arrivalTracking.liveIds.add(messageIds[idx]);
      }
      arrivalTracking.lastMessageId = messageIds.at(-1);
    } else if (previousLastIndex === -1) {
      arrivalTracking.lastMessageId = messageIds.at(-1);
    }
  }
  const groupMetaById = useMemo(() => {
    const messageItems = streamItems.flatMap((item) => (item.type === "message" ? [item.message] : []));
    const metaList = groupMessagesForReading(messageItems, { windowMs: MESSAGE_GROUP_WINDOW_MS });
    return new Map(metaList.map((meta) => [meta.id, meta]));
  }, [streamItems]);
  const renderItem = useCallback((item: StreamItem, index: number, allItems: readonly StreamItem[]) => {
    const previous = allItems[index - 1];
    const next = allItems[index + 1];
    const message = item.type === "message" ? item.message : undefined;
    const meta = message ? groupMetaById.get(message.id) : undefined;
    const dateLabel = meta?.showDateDivider ? meta.dateLabel : undefined;
    const continued = Boolean(message && previous?.type === "message" && meta?.continued);
    const nextContinued = Boolean(message && next?.type === "message" && meta?.nextContinued);
    const liveArrival = Boolean(message && arrivalTrackingRef.current.liveIds.has(message.id));
    return <Fragment key={item.id}>
      {dateLabel && message && <div className="wb-stream-day"><time dateTime={message.created_at}>{dateLabel}</time></div>}
      <StreamItemView item={item}
        continued={continued}
        nextContinued={nextContinued}
        replyTo={message?.replyToId ? byId.get(message.replyToId) : undefined}
        liveArrival={liveArrival}
        decisionActions={decisionActions} onAssistantStatusSelect={onAssistantStatusSelect} searchHighlight={searchHighlight} {...actions} />
    </Fragment>;
  }, [byId, groupMetaById, decisionActions, onAssistantStatusSelect, searchHighlight, actions]);

  const updateViewport = useCallback((el: HTMLDivElement) => {
    setViewport((current) => {
      const next = { top: el.scrollTop, height: el.clientHeight || current.height || 760 };
      return Math.abs(current.top - next.top) < 1 && Math.abs(current.height - next.height) < 1 ? current : next;
    });
  }, []);

  const resetRoomScrollState = useCallback(() => {
    if (previousRoomId.current === roomId) return;
    previousRoomId.current = roomId;
    window.clearTimeout(fadeTimer.current);
    window.clearTimeout(highlightTimer.current);
    atBottom.current = true;
    seenLastId.current = undefined;
    previousFirstId.current = undefined;
    measurements.current.clear();
    setMeasurementVersion((version) => version + 1);
    setHighlightedId(null);
    setJump({ away: false, unread: 0, leaving: false });
    const el = ref.current;
    if (el) {
      setInstantScrollTop(el, el.scrollHeight);
      updateViewport(el);
    }
  }, [roomId, updateViewport]);

  const decisionCount = streamItems.reduce((count, item) => count + (item.type === "decision" ? 1 : 0), 0);
  const virtualized = streamItems.length > VIRTUALIZE_AFTER;
  const geometry = useMemo(() => measureGeometry(streamItems, measurements.current), [streamItems, measurementVersion]);

  const measureItem = useCallback((itemId: string, height: number) => {
    const current = measurements.current.get(itemId) ?? ESTIMATED_ROW_HEIGHT;
    if (Math.abs(current - height) < 1) return;
    measurements.current.set(itemId, height);
    setMeasurementVersion((version) => version + 1);
  }, []);

  useEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (atBottom.current) setInstantScrollTop(element, element.scrollHeight);
      updateViewport(element);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [updateViewport, virtualized]);

  const updateScrollState = useCallback((el: HTMLDivElement) => {
    updateViewport(el);
    if (!virtualized) {
      const shell = el.closest(".wb-stream-shell");
      shell?.classList.add("wb-stream-shell--scrolling");
      window.clearTimeout(dateFadeTimer.current);
      dateFadeTimer.current = window.setTimeout(() => shell?.classList.remove("wb-stream-shell--scrolling"), 160);
    }
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distance <= BOTTOM_DISTANCE_PX;
    atBottom.current = nearBottom;
    if (virtualized && el.scrollTop <= LOAD_OLDER_DISTANCE_PX) {
      const now = performance.now();
      if (now - lastOlderRequest.current > 900) {
        lastOlderRequest.current = now;
        window.dispatchEvent(new Event(XMTP_LOAD_OLDER_MESSAGES_EVENT));
      }
    }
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
  }, [updateViewport, virtualized]);

  const onScroll = useCallback((el: HTMLDivElement) => {
    updateScrollState(el);
  }, [updateScrollState]);

  const scrollToBottom = useCallback(() => {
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
  }, []);

  useLayoutEffect(resetRoomScrollState, [resetRoomScrollState]);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const previousLastId = seenLastId.current;
    const previousIndex = previousLastId ? streamItems.findIndex((item) => item.id === previousLastId) : -1;
    const appended = previousIndex >= 0 ? streamItems.length - previousIndex - 1 : 0;
    if (atBottom.current) {
      setInstantScrollTop(el, el.scrollHeight);
      updateViewport(el);
      setJump((current) => current.unread === 0 ? current : { ...current, unread: 0 });
    } else if (appended > 0) {
      setJump((current) => ({ away: true, unread: current.unread + appended, leaving: false }));
    }
    seenLastId.current = lastId;
  }, [lastId, streamItems, updateViewport]);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || !virtualized || !atBottom.current) return;
    setInstantScrollTop(el, el.scrollHeight);
    updateViewport(el);
  }, [geometry.total, virtualized, updateViewport]);

  useLayoutEffect(() => {
    const el = ref.current;
    const firstId = streamItems[0]?.id;
    if (!el || !virtualized) {
      previousFirstId.current = firstId;
      return;
    }
    const previous = previousFirstId.current;
    if (previous && firstId && previous !== firstId) {
      const index = streamItems.findIndex((item) => item.id === previous);
      if (index > 0) {
        const canvasTop = canvasRef.current?.offsetTop ?? 0;
        setInstantScrollTop(el, canvasTop + geometry.starts[index] - 24);
        updateViewport(el);
      }
    }
    previousFirstId.current = firstId;
  }, [streamItems, virtualized, geometry, updateViewport]);

  useEffect(() => {
    const onScrollTo = (event: Event) => {
      const detail = (event as CustomEvent<{ messageId?: string }>).detail;
      const messageId = detail?.messageId;
      const el = ref.current;
      if (!messageId || !el) return;
      const index = streamItems.findIndex((item) => item.id === messageId);
      if (index < 0) return;
      const canvasTop = canvasRef.current?.offsetTop ?? 0;
      const rowHeight = geometry.ends[index] - geometry.starts[index];
      const top = Math.max(0, canvasTop + geometry.starts[index] - ((el.clientHeight - rowHeight) / 2));
      const reducedMotion = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (typeof el.scrollTo === "function") el.scrollTo({ top, behavior: reducedMotion ? "auto" : "smooth" });
      else el.scrollTop = top;
      setHighlightedId(messageId);
      window.clearTimeout(highlightTimer.current);
      highlightTimer.current = window.setTimeout(() => setHighlightedId((current) => current === messageId ? null : current), 1500);
    };
    window.addEventListener(MESSAGE_LIST_SCROLL_TO_EVENT, onScrollTo);
    return () => window.removeEventListener(MESSAGE_LIST_SCROLL_TO_EVENT, onScrollTo);
  }, [streamItems, geometry]);

  if (typeof window === "undefined" || !virtualized) {
    return <StaticMessageList streamItems={streamItems} notice={notice} renderItem={renderItem}
      decisionCount={decisionCount} jump={jump} scrollToBottom={scrollToBottom} updateScrollState={updateScrollState} refObject={ref} />;
  }

  const canvasTop = canvasRef.current?.offsetTop ?? 0;
  const visibleTop = Math.max(0, viewport.top - canvasTop - OVERSCAN_PX);
  const visibleBottom = viewport.top - canvasTop + viewport.height + OVERSCAN_PX;
  const start = Math.min(streamItems.length - 1, lowerBound(geometry.ends, visibleTop));
  let end = lowerBound(geometry.starts, visibleBottom);
  if (end <= start) end = Math.min(streamItems.length, start + 1);
  const rendered = streamItems.slice(start, end);
  const jumpText = `${jump.unread > 0 ? `${jump.unread} 条新消息 ↓` : "回到最新消息 ↓"}${decisionCount > 0 ? ` · ${decisionCount} 件等你拍板` : ""}`;

  return (
    <div className="wb-stream-shell">
      <div className="wb-stream pd-fade-y" ref={ref} role="log" aria-label="房间消息" data-glisse-backdrop=""
        onScroll={({ currentTarget: el }) => onScroll(el)}>
        <div className="wb-stream__inner wb-stream__inner--virtual">
          {notice}
          <div ref={canvasRef} className="wb-stream__virtual-canvas" data-rendered-count={rendered.length} style={{ height: geometry.total }}>
            {rendered.map((item, offset) => {
              const index = start + offset;
              return <VirtualRow key={item.id} itemId={item.id} top={geometry.starts[index]}
                highlighted={highlightedId === item.id} onMeasure={measureItem}>
                {renderItem(item, index, streamItems)}
              </VirtualRow>;
            })}
          </div>
        </div>
      </div>
      {(jump.away || jump.leaving) && (
        <Button variant="secondary" size="sm" className={`wb-stream-jump${jump.leaving ? " wb-stream-jump--leaving" : ""}`}
          onClick={scrollToBottom}
          aria-label={`${jumpText}，点按滚动到最新消息`} tabIndex={jump.leaving ? -1 : 0}>
          <span className="wb-stream-jump__text">{jumpText}</span>
        </Button>
      )}
    </div>
  );
}

function streamItemsLastId(items: readonly StreamItem[] | undefined, messages: readonly DisplayMessage[]): string | undefined {
  if (items?.length) return items[items.length - 1]?.id;
  return messages.at(-1)?.id;
}
