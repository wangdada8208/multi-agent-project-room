import { Button as GlisseButton } from "glisse";
import { resolveButtonAriaBusy } from "../../domain/uiPrimitivesAndRoomTabsUx";
import "./glisseCompat";
import "./ButtonAsync.css";
import { useEffect, useLayoutEffect, useRef, useState, type ComponentPropsWithRef, type ReactNode } from "react";

export type ButtonStatus = "idle" | "loading" | "success" | "error";

type VisualPhase = "idle" | "pending-quiet" | "spinner" | "success";

export type ButtonProps = ComponentPropsWithRef<"button"> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  status?: ButtonStatus;
  spinnerDelayMs?: number;
  minSpinnerMs?: number;
  successHoldMs?: number;
  loadingLabel?: string;
  successLabel?: string;
  icon?: ReactNode;
};

function SuccessCheckMark() {
  const pathRef = useRef<SVGPathElement | null>(null);
  const [length, setLength] = useState(24);
  useLayoutEffect(() => {
    const path = pathRef.current;
    if (!path || typeof path.getTotalLength !== "function") return;
    setLength(Math.ceil(path.getTotalLength()) + 1);
  }, []);
  return (
    <svg className="t-success-check" viewBox="0 0 20 20" aria-hidden="true">
      <path
        ref={pathRef}
        className="t-success-check__path"
        d="M4.5 10.5 L8.2 14.2 L15.5 6.5"
        strokeDasharray={length}
        strokeDashoffset={length}
      />
    </svg>
  );
}

export function Button({
  variant = "primary",
  size = "md",
  loading,
  status,
  spinnerDelayMs = 150,
  minSpinnerMs = 300,
  successHoldMs = 1200,
  loadingLabel,
  successLabel,
  disabled,
  className = "",
  children,
  type = "button",
  icon,
  ref,
  ...props
}: ButtonProps) {
  const effectiveStatus: ButtonStatus = status ?? (loading ? "loading" : "idle");
  const [phase, setPhase] = useState<VisualPhase>(() => {
    if (effectiveStatus === "loading") return spinnerDelayMs <= 0 ? "spinner" : "pending-quiet";
    if (effectiveStatus === "success") return "success";
    return "idle";
  });

  const phaseRef = useRef<VisualPhase>(phase);
  phaseRef.current = phase;
  const spinnerShownAtRef = useRef<number | null>(phase === "spinner" ? Date.now() : null);

  useEffect(() => {
    let delayTimer: number | undefined;
    let holdTimer: number | undefined;
    let successTimer: number | undefined;

    const enterTarget = (target: ButtonStatus) => {
      spinnerShownAtRef.current = null;
      if (target === "success") {
        setPhase("success");
        if (successHoldMs > 0) {
          successTimer = window.setTimeout(() => {
            setPhase((current) => (current === "success" ? "idle" : current));
          }, successHoldMs);
        }
      } else {
        setPhase("idle");
      }
    };

    if (effectiveStatus === "loading") {
      if (phaseRef.current === "spinner") {
        // Already showing spinner; stay in spinner.
      } else if (spinnerDelayMs <= 0) {
        spinnerShownAtRef.current = Date.now();
        setPhase("spinner");
      } else {
        setPhase("pending-quiet");
        delayTimer = window.setTimeout(() => {
          spinnerShownAtRef.current = Date.now();
          setPhase("spinner");
        }, spinnerDelayMs);
      }
    } else if (phaseRef.current === "spinner" && spinnerShownAtRef.current !== null) {
      const elapsed = Date.now() - spinnerShownAtRef.current;
      const remaining = Math.max(0, minSpinnerMs - elapsed);
      if (remaining > 0) {
        holdTimer = window.setTimeout(() => enterTarget(effectiveStatus), remaining);
      } else {
        enterTarget(effectiveStatus);
      }
    } else {
      enterTarget(effectiveStatus);
    }

    return () => {
      if (delayTimer !== undefined) window.clearTimeout(delayTimer);
      if (holdTimer !== undefined) window.clearTimeout(holdTimer);
      if (successTimer !== undefined) window.clearTimeout(successTimer);
    };
  }, [effectiveStatus, spinnerDelayMs, minSpinnerMs, successHoldMs]);

  const isBusy = effectiveStatus === "loading" || phase === "spinner";
  const showingSpinner = phase === "spinner";
  const showingSuccess = phase === "success";
  const hidingLabel = showingSpinner || showingSuccess;
  const classes = `ui-glisse-button ui-button ui-button--${variant} ui-button--${size} ${className}`;

  const content = (
    <span className="ui-button__content">
      <span className="ui-button__label" aria-hidden={hidingLabel || undefined}>
        {icon}
        {children}
      </span>
      {showingSpinner && (
        <span className="ui-button__overlay ui-button__overlay--spinner" aria-hidden="true">
          <span className="ui-spinner" />
        </span>
      )}
      {showingSuccess && (
        <span className="ui-button__overlay ui-button__overlay--success" aria-hidden="true">
          <SuccessCheckMark />
          {successLabel ? <span className="ui-button__success-label">{successLabel}</span> : null}
        </span>
      )}
      {isBusy && loadingLabel ? <span className="ui-button__sr">{loadingLabel}</span> : null}
      {showingSuccess && successLabel ? <span className="ui-button__sr">{successLabel}</span> : null}
    </span>
  );

  if (import.meta.env.MODE === "test") {
    return (
      <button
        {...props}
        ref={ref}
        type={type}
        disabled={disabled || isBusy}
        aria-busy={resolveButtonAriaBusy(isBusy)}
        data-status={effectiveStatus}
        data-phase={phase}
        className={classes}
      >
        {content}
      </button>
    );
  }
  return (
    <GlisseButton
      {...props}
      ref={ref}
      type={type}
      variant={variant === "primary" ? "filled" : "glass"}
      destructive={variant === "danger"}
      loading={false}
      disabled={disabled || isBusy}
      aria-busy={resolveButtonAriaBusy(isBusy)}
      data-loading={isBusy ? "" : undefined}
      data-status={effectiveStatus}
      data-phase={phase}
      size="lg"
      className={classes}
    >
      {content}
    </GlisseButton>
  );
}
