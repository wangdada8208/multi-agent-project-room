import type { ReactNode } from "react";
import "./DockCard.css";

export interface DockCardProps {
  tone?: "attention" | "neutral";
  icon?: ReactNode;
  eyebrow?: string;
  title: string;
  children?: ReactNode;
  actions?: ReactNode;
  beam?: boolean;
  className?: string;
}

export function DockCard({ tone = "neutral", icon, eyebrow, title, children, actions, beam = false, className = "" }: DockCardProps) {
  return (
    <section className={`pd-dock pd-dock--${tone} ${className}`} data-beam={beam ? "true" : "false"}>
      <div className="pd-dock__head">
        <span className="pd-dock__icon" aria-hidden="true">{icon}</span>
        <div>
          {eyebrow ? <p className="pd-dock__eyebrow">{eyebrow}</p> : null}
          <h3 className="pd-dock__title">{title}</h3>
        </div>
      </div>
      {children ? (
        <div className="pd-dock__body">
          <span aria-hidden="true" />
          <div className="pd-dock__content">{children}</div>
        </div>
      ) : null}
      {actions ? <div className="pd-dock__foot">{actions}</div> : null}
    </section>
  );
}
