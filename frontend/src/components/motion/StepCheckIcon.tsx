import { useLayoutEffect, useRef, type ReactNode } from "react";
import "./StepCheckIcon.css";

interface StepCheckIconProps {
  done: boolean;
  /** Content shown when not done (e.g., step number, active dot, or pending ring). */
  idleSlot: ReactNode;
  /** Visual variant: "circle" draws a circular jade check (Parlor unlock stepper); "plain" draws the checkmark stroke only (RecoveryDrill badge). */
  variant?: "circle" | "plain";
  size?: number;
  className?: string;
}

/**
 * Transitions.dev icon-swap (09) + SVG stroke-draw success-check (10).
 * Measures the SVG path length on mount/completion so stroke-dasharray matches the actual geometry.
 */
export function StepCheckIcon({
  done,
  idleSlot,
  variant = "plain",
  size = 16,
  className,
}: StepCheckIconProps) {
  const pathRef = useRef<SVGPathElement | null>(null);

  useLayoutEffect(() => {
    const path = pathRef.current;
    if (!path) return;
    const len = typeof path.getTotalLength === "function"
      ? Math.ceil(path.getTotalLength()) + 1
      : 24;
    path.style.setProperty("--t-check-len", String(len));
  }, [done, variant]);

  return (
    <span
      className={`t-step-icon-swap${className ? ` ${className}` : ""}`}
      data-done={done ? "true" : "false"}
      aria-hidden="true"
    >
      <span className="t-step-icon-swap__slot t-step-icon-swap__slot--idle">
        {idleSlot}
      </span>
      <span className="t-step-icon-swap__slot t-step-icon-swap__slot--done">
        <svg
          className={`t-success-check${done ? " is-drawn" : ""}`}
          width={size}
          height={size}
          viewBox="0 0 20 20"
          fill="none"
          aria-hidden="true"
        >
          {variant === "circle" && (
            <circle
              className="t-success-check__ring"
              cx="10"
              cy="10"
              r="9"
              fill="currentColor"
              fillOpacity="0.12"
              stroke="currentColor"
              strokeWidth="1.5"
            />
          )}
          <path
            ref={pathRef}
            className="t-success-check__path"
            d="M6.5 10.2L8.8 12.5L13.5 7.5"
            stroke="currentColor"
            strokeWidth={variant === "circle" ? 1.75 : 2.3}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
    </span>
  );
}
