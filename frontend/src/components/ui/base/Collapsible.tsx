import { Collapsible as BaseCollapsible } from "@base-ui/react/collapsible";
import type { ReactNode } from "react";
import "./base.css";

export interface CollapsibleProps {
  trigger: ReactNode;
  children: ReactNode;
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  className?: string;
  panelClassName?: string;
}

function Chevron() {
  return (
    <svg className="pd-collapsible__chevron" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

export function Collapsible({ trigger, children, open, defaultOpen, onOpenChange, className = "", panelClassName = "" }: CollapsibleProps) {
  return (
    <BaseCollapsible.Root className={`pd-collapsible ${className}`} open={open} defaultOpen={defaultOpen} onOpenChange={onOpenChange ? (next) => onOpenChange(next) : undefined}>
      <BaseCollapsible.Trigger className="pd-collapsible__trigger">
        {trigger}
        <Chevron />
      </BaseCollapsible.Trigger>
      <BaseCollapsible.Panel className={`pd-collapsible__panel ${panelClassName}`}>
        {children}
      </BaseCollapsible.Panel>
    </BaseCollapsible.Root>
  );
}
