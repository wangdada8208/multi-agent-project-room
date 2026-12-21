import { Drawer } from "vaul";
import { useEffect, type ReactNode } from "react";
import {
  clampNavDrawerWidth,
  shouldDismissOnEscape,
} from "../../domain/uiPrimitivesAndRoomTabsUx";
import { useRestoreFocus } from "./useRestoreFocus";
import "./vaul-structure.css";
import "./NavDrawer.css";

export interface NavDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  children: ReactNode;
  className?: string;
}

export function NavDrawer({ open, onOpenChange, title, children, className = "" }: NavDrawerProps) {
  useRestoreFocus(open);
  const maxWidthPx = clampNavDrawerWidth(typeof window === "undefined" ? 1440 : window.innerWidth);

  useEffect(() => {
    if (!open) return;
    document.querySelector(".pd-navdrawer__surface")?.setAttribute("data-max-width", String(maxWidthPx));
    const onKeyDown = (event: KeyboardEvent) => {
      if (shouldDismissOnEscape(event)) {
        event.preventDefault();
        onOpenChange(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [maxWidthPx, onOpenChange, open]);

  return (
    <Drawer.Root direction="left" open={open} onOpenChange={onOpenChange} autoFocus>
      <Drawer.Portal>
        <Drawer.Overlay className="pd-navdrawer__overlay" />
        <Drawer.Content className={`pd-navdrawer__content pd-navdrawer__surface ${className}`} aria-label={title}>
          <Drawer.Title className="pd-navdrawer__title">{title}</Drawer.Title>
          {children}
        </Drawer.Content>
      </Drawer.Portal>
    </Drawer.Root>
  );
}
