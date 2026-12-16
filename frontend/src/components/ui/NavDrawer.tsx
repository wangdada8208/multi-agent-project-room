import { Drawer } from "vaul";
import type { ReactNode } from "react";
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
