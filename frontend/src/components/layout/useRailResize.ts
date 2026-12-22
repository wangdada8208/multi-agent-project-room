import { useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import {
  clampRailWidth,
  computeDraggedRailWidth,
  formatRailResizeAnnouncement,
  parseStoredRailWidth,
  RAIL_DEFAULT_WIDTH,
  RAIL_MAX_WIDTH,
  RAIL_MIN_WIDTH,
  RAIL_STORAGE_KEY,
  serializeRailWidth,
  stepRailWidthByKey,
} from "../../lib/domain/roomKeyboardAccessibility";

function readWidth() {
  try {
    return parseStoredRailWidth(localStorage.getItem(RAIL_STORAGE_KEY));
  } catch {
    return RAIL_DEFAULT_WIDTH;
  }
}

function saveWidth(width: number) {
  try {
    const serialized = serializeRailWidth(width);
    if (serialized === null) localStorage.removeItem(RAIL_STORAGE_KEY);
    else localStorage.setItem(RAIL_STORAGE_KEY, serialized);
  } catch {
  }
}

export function useRailResize() {
  const [width, setWidth] = useState(readWidth);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ pointerId: number; start: number; width: number } | null>(null);
  const safeWidth = clampRailWidth(width);
  const style: CSSProperties & { "--pd-rail-w": string } = { "--pd-rail-w": `${safeWidth}px` };

  function commit(next: number) {
    const clamped = clampRailWidth(next);
    setWidth(clamped);
    saveWidth(clamped);
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || drag.current || !Number.isFinite(event.clientX)) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { pointerId: event.pointerId, start: event.clientX, width: safeWidth };
    setDragging(true);
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (current?.pointerId === event.pointerId) {
      setWidth(computeDraggedRailWidth(current.width, current.start, event.clientX));
    }
  }

  function finish(event: PointerEvent<HTMLDivElement>, cancelled = false) {
    const current = drag.current;
    if (current?.pointerId !== event.pointerId) return;
    drag.current = null;
    setDragging(false);
    if (cancelled) setWidth(current.width);
    else commit(computeDraggedRailWidth(current.width, current.start, event.clientX));
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const result = stepRailWidthByKey(safeWidth, event.key, {
      altKey: event.altKey,
      ctrlKey: event.ctrlKey,
      metaKey: event.metaKey,
      shiftKey: event.shiftKey,
      isComposing: event.nativeEvent.isComposing,
      keyCode: event.keyCode,
    });
    if (!result.handled) return;
    event.preventDefault();
    commit(result.width);
  }

  return {
    style,
    dragging,
    separator: {
      "aria-valuemin": RAIL_MIN_WIDTH,
      "aria-valuemax": RAIL_MAX_WIDTH,
      "aria-valuenow": safeWidth,
      "aria-valuetext": formatRailResizeAnnouncement(safeWidth),
      onPointerDown,
      onPointerMove,
      onPointerUp: (event: PointerEvent<HTMLDivElement>) => finish(event),
      onPointerCancel: (event: PointerEvent<HTMLDivElement>) => finish(event, true),
      onLostPointerCapture: (event: PointerEvent<HTMLDivElement>) => finish(event, true),
      onDoubleClick: () => commit(RAIL_DEFAULT_WIDTH),
      onKeyDown,
    },
  };
}
