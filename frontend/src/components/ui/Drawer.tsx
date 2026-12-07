import { Modal, Sheet } from "glisse";
import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { IconButton } from "./IconButton";
import "./glisseCompat";

export interface DrawerProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  side?: "right" | "bottom";
  className?: string;
}

function useRestoreFocus(open: boolean) {
  const restoreFocusRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!open) return;
    if (!restoreFocusRef.current && document.activeElement instanceof HTMLElement) restoreFocusRef.current = document.activeElement;
    return () => {
      const target = restoreFocusRef.current;
      restoreFocusRef.current = null;
      if (target?.isConnected) target.focus({ preventScroll: true });
    };
  }, [open]);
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

export function Drawer({ open, onClose, title, children, side = "right", className = "" }: DrawerProps) {
  useRestoreFocus(open);
  useCloseFocus(open);
  const headingId = useId();
  const close = <Modal.Close aria-label="关闭" data-parlor-close="" />;
  const classes = `ui-drawer ui-glisse-drawer ui-drawer--${side} ${className}`;
  if (side === "bottom") {
    return (
      <Sheet open={open} onOpenChange={(next) => { if (!next) onClose(); }} aria-labelledby={headingId} closeButton={false} className={classes}>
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
    <Modal open={open} onOpenChange={(next) => { if (!next) onClose(); }} className={classes} size="lg">
      <Modal.Header className="ui-drawer__header">
        <Modal.Title>{title}</Modal.Title>
        {close}
      </Modal.Header>
      <Modal.Body className="ui-drawer__body">{children}</Modal.Body>
    </Modal>
  );
}
