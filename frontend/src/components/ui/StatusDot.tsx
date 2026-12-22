import "./StatusDot.css";

export type StatusKind = "working" | "attention" | "idle" | "done" | "offline";

export function StatusDot({ kind, className = "" }: { kind: StatusKind; className?: string }) {
  return <span className={`pd-status-dot pd-status-dot--${kind} ${className}`} data-kind={kind} aria-hidden="true" />;
}

export function StatusHalo({ kind, className = "", children }: { kind: StatusKind; className?: string; children: React.ReactNode }) {
  return (
    <span className={`pd-status-halo ${className}`} data-kind={kind}>
      {children}
    </span>
  );
}
