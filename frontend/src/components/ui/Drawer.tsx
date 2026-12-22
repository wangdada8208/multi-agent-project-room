import { Modal, Sheet } from "glisse";
import { X } from "lucide-react";
import { useEffect, useId, type ReactNode } from "react";
import {
  resolveFocusTrapTarget,
  shouldDismissOnEscape,
} from "../../domain/uiPrimitivesAndRoomTabsUx";
import { IconButton } from "./IconButton";
import { useRestoreFocus } from "./useRestoreFocus";
import "./glisseCompat";
import "./Drawer.css";

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export interface DrawerProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  side?: "right" | "bottom";
  dismissible?: boolean;
  className?: string;
}

function useCloseFocus(open: boolean) {
  useEffect(() => {
    if (!open) return;
    const frame = requestAnimationFrame(() => {
      document.querySelector<HTMLElement>(".ui-drawer[open] [data-parlor-close]")?.focus();
    });
    return () => cancelAnimationFrame(frame);
  }, [open]);
}

function useDrawerKeyboard(open: boolean, dismissible: boolean, onClose: () => void) {
  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      const dialog = document.querySelector<HTMLElement>(".ui-drawer[open]");
      if (!dialog) return;
      if (shouldDismissOnEscape(event, dismissible)) {
        event.preventDefault();
        event.stopPropagation();
        onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const focusables = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
        (el) => el.getAttribute("aria-hidden") !== "true" && el.tabIndex !== -1,
      );
      if (focusables.length === 0) return;
      const currentIndex = focusables.indexOf(document.activeElement as HTMLElement);
      const nextIndex = resolveFocusTrapTarget({
        currentIndex,
        total: focusables.length,
        shiftKey: event.shiftKey,
      });
      if (nextIndex !== null) {
        event.preventDefault();
        focusables[nextIndex]?.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown, true);
    return () => document.removeEventListener("keydown", handleKeyDown, true);
  }, [dismissible, onClose, open]);
}

export function Drawer({ open, onClose, title, children, side = "right", dismissible = true, className = "" }: DrawerProps) {
  useRestoreFocus(open);
  useCloseFocus(open);
  useDrawerKeyboard(open, dismissible, onClose);
  const headingId = useId();
  const close = <Modal.Close aria-label="关闭" data-parlor-close="" />;
  const classes = `ui-drawer ui-glisse-drawer ui-drawer--${side} ${className}`;
  if (side === "bottom") {
    return (
      <Sheet
        open={open}
        dismissible={dismissible}
        onOpenChange={(next) => { if (!next && dismissible) onClose(); }}
        aria-labelledby={headingId}
        closeButton={false}
        className={classes}
      >
        <div className="ui-drawer__body">
          <div className="ui-drawer__header">
            <h2 id={headingId}>{title}</h2>
            <IconButton label="关闭" data-parlor-close="" onClick={onClose}>
              <X size={15} strokeWidth={1.9} aria-hidden="true" />
            </IconButton>
          </div>
          {children}
        </div>
      </Sheet>
    );
  }
  return (
    <Modal open={open} dismissible={dismissible} onOpenChange={(next) => { if (!next && dismissible) onClose(); }} className={classes} size="lg">
      <Modal.Header className="ui-drawer__header">
        <Modal.Title>{title}</Modal.Title>
        {close}
      </Modal.Header>
      <Modal.Body className="ui-drawer__body">{children}</Modal.Body>
    </Modal>
  );
}
