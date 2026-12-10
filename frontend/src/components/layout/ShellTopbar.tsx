import { Menu } from "lucide-react";
import { Glass } from "glisse";
import type { ReactNode, Ref } from "react";

export interface ShellTopbarProps {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  onOpenNav?: () => void;
}

export function ShellNavButton({ onClick, buttonRef, open }: {
  onClick: () => void;
  buttonRef?: Ref<HTMLButtonElement>;
  open?: boolean;
}) {
  return (
    <button ref={buttonRef} type="button" className="pd-topbar__nav" aria-label="打开导航" aria-haspopup="dialog"
      aria-expanded={open} onClick={onClick}>
      <Menu size={19} aria-hidden="true" />
    </button>
  );
}

export function ShellTopbar({ title, subtitle, actions, onOpenNav, navButton }: ShellTopbarProps & { navButton?: ReactNode }) {
  return (
    <header className="pd-topbar">
      <Glass variant="regular" className="pd-topbar__body" data-glass-scope="chrome">
        {navButton ?? (onOpenNav && <ShellNavButton onClick={onOpenNav} />)}
        <div className="pd-topbar__titles">
          <span className="pd-topbar__title">{title}</span>
          {subtitle && <span className="pd-topbar__subtitle">{subtitle}</span>}
        </div>
        {actions && <div className="pd-topbar__actions">{actions}</div>}
      </Glass>
    </header>
  );
}

export function ShellTopbarSlot(props: ShellTopbarProps & { navButton?: ReactNode }) {
  return <ShellTopbar {...props} />;
}
