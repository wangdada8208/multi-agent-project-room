import { useLayoutEffect, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";

/**
 * Render an overlay into document.body when a DOM document is available,
 * falling back to inline rendering during static/server markup rendering.
 */
export function renderBodyPortal(node: ReactNode): ReactNode {
  return typeof document !== "undefined" ? createPortal(node, document.body) : node;
}

/**
 * Keep a fixed portaled overlay aligned to an anchor element by syncing CSS
 * custom properties directly on the overlay element (avoiding inline JSX style).
 */
export function useAnchoredOverlay(
  active: boolean,
  anchorRef: RefObject<HTMLElement | null> | undefined,
  overlayRef: RefObject<HTMLElement | null>,
  sync: (anchor: HTMLElement, overlay: HTMLElement) => void,
) {
  useLayoutEffect(() => {
    if (!active || typeof window === "undefined") return undefined;
    const anchor = anchorRef?.current;
    const overlay = overlayRef.current;
    if (!anchor || !overlay) return undefined;

    const update = () => {
      const currentAnchor = anchorRef?.current;
      const currentOverlay = overlayRef.current;
      if (!currentAnchor || !currentOverlay) return;
      sync(currentAnchor, currentOverlay);
    };

    update();
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    const viewport = window.visualViewport;
    viewport?.addEventListener("resize", update);
    viewport?.addEventListener("scroll", update);

    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(update);
      observer.observe(anchor);
    }

    return () => {
      window.removeEventListener("resize", update);
      window.removeEventListener("scroll", update, true);
      viewport?.removeEventListener("resize", update);
      viewport?.removeEventListener("scroll", update);
      observer?.disconnect();
    };
  }, [active, anchorRef, overlayRef, sync]);
}
