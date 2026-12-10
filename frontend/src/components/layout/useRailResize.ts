import { useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";

const min = 184;
const max = 360;
const defaultWidth = 256;
const storageKey = "parlor-rail-w";

function clamp(width: number) {
  return Math.round(Math.min(max, Math.max(min, width)));
}

function readWidth() {
  try {
    const saved = localStorage.getItem(storageKey)?.trim();
    const width = saved ? Number(saved) : NaN;
    return Number.isFinite(width) ? clamp(width) : defaultWidth;
  } catch {
    return defaultWidth;
  }
}

function saveWidth(width: number) {
  try {
    if (width === defaultWidth) localStorage.removeItem(storageKey);
    else localStorage.setItem(storageKey, String(width));
  } catch {
  }
}

export function useRailResize() {
  const [width, setWidth] = useState(readWidth);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ pointerId: number; start: number; width: number } | null>(null);
  const style: CSSProperties & { "--pd-rail-w": string } = { "--pd-rail-w": `${width}px` };

  function commit(next: number) {
    setWidth(next);
    saveWidth(next);
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || drag.current) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { pointerId: event.pointerId, start: event.clientX, width };
    setDragging(true);
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (current?.pointerId === event.pointerId) setWidth(clamp(current.width + event.clientX - current.start));
  }

  function finish(event: PointerEvent<HTMLDivElement>, cancelled = false) {
    const current = drag.current;
    if (current?.pointerId !== event.pointerId) return;
    drag.current = null;
    setDragging(false);
    if (cancelled) setWidth(current.width);
    else commit(clamp(current.width + event.clientX - current.start));
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Home") {
      event.preventDefault();
      commit(defaultWidth);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      commit(clamp(width + (event.key === "ArrowLeft" ? -1 : 1) * (event.altKey ? 1 : 8)));
    }
  }

  return {
    style,
    dragging,
    separator: {
      "aria-valuemin": min,
      "aria-valuemax": max,
      "aria-valuenow": width,
      onPointerDown,
      onPointerMove,
      onPointerUp: (event: PointerEvent<HTMLDivElement>) => finish(event),
      onPointerCancel: (event: PointerEvent<HTMLDivElement>) => finish(event, true),
      onLostPointerCapture: (event: PointerEvent<HTMLDivElement>) => finish(event, true),
      onDoubleClick: () => commit(defaultWidth),
      onKeyDown,
    },
  };
}
