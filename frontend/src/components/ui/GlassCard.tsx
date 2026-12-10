import { Glass } from "glisse";
import type { ComponentPropsWithoutRef } from "react";
import "./glisseCompat";
import "./GlassCard.css";

export function GlassCard({ className = "", children, ...props }: ComponentPropsWithoutRef<"section">) {
  return (
    <section {...props} className={`ui-card ${className}`}>
      <Glass variant="regular" className="ui-card__glass" aria-hidden="true" />
      {children}
    </section>
  );
}
