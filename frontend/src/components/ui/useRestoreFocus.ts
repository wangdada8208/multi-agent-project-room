import { useEffect, useLayoutEffect, useRef } from "react";

export function useRestoreFocus(open: boolean) {
  const restoreFocusRef = useRef<HTMLElement | null>(null);

  useLayoutEffect(() => {
    if (!open || restoreFocusRef.current) return;
    if (document.activeElement instanceof HTMLElement) restoreFocusRef.current = document.activeElement;
  }, [open]);

  useEffect(() => {
    if (!open) return;
    return () => {
      const target = restoreFocusRef.current;
      restoreFocusRef.current = null;
      if (target?.isConnected) target.focus({ preventScroll: true });
    };
  }, [open]);
}
