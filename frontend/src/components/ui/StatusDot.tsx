import {
  formatStatusDotAriaLabel,
  type StatusDotKind,
} from "../../domain/uiPrimitivesAndRoomTabsUx";
import "./StatusDot.css";

export type StatusKind = StatusDotKind;

export function StatusDot({ kind, label, className = "" }: { kind: StatusKind; label?: string; className?: string }) {
  const safeLabel = label ? formatStatusDotAriaLabel(kind, label) : undefined;
  return (
    <span
      className={`pd-status-dot pd-status-dot--${kind} ${className}`}
      data-kind={kind}
      role={safeLabel ? "img" : undefined}
      aria-label={safeLabel}
      aria-hidden={safeLabel ? undefined : "true"}
    />
  );
}

export function StatusHalo({ kind, className = "", children }: { kind: StatusKind; className?: string; children: React.ReactNode }) {
  return (
    <span
      className={`pd-status-halo ${className}`}
      data-kind={kind}
      data-status-label={formatStatusDotAriaLabel(kind)}
    >
      {children}
    </span>
  );
}
