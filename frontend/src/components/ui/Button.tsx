import { Button as GlisseButton } from "glisse";
import { resolveButtonAriaBusy } from "../../domain/uiPrimitivesAndRoomTabsUx";
import "./glisseCompat";
import { useLayoutEffect, useRef, useState, type ComponentPropsWithoutRef, type ReactNode } from "react";

export type ButtonProps = ComponentPropsWithoutRef<"button"> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
};

export function Button({ variant = "primary", size = "md", loading, disabled, className = "", style, children, type = "button", icon, ...props }: ButtonProps) {
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const idleWidthRef = useRef<number | null>(null);
  const [lockedWidth, setLockedWidth] = useState<number | undefined>(undefined);

  useLayoutEffect(() => {
    const el = buttonRef.current;
    if (!el) return;
    if (loading) {
      if (idleWidthRef.current != null && idleWidthRef.current > 0) {
        setLockedWidth(idleWidthRef.current);
      }
      return;
    }
    const measured = Math.ceil(el.getBoundingClientRect().width || el.offsetWidth || 0);
    if (measured > 0) {
      idleWidthRef.current = measured;
    }
    setLockedWidth(undefined);
  }, [loading, children, icon, size]);

  const classes = `ui-glisse-button ui-button ui-button--${variant} ui-button--${size} ${className}`;
  const ariaBusy = resolveButtonAriaBusy(loading);
  const mergedStyle = loading && lockedWidth != null
    ? { minWidth: `${lockedWidth}px`, ...style }
    : style;

  if (import.meta.env.MODE === "test") {
    return (
      <button {...props} ref={buttonRef} type={type} disabled={disabled || loading} aria-busy={ariaBusy} style={mergedStyle} className={classes}>
        {loading && <span className="ui-spinner" aria-hidden="true" />}
        {icon}
        {children}
      </button>
    );
  }
  return (
    <GlisseButton
      {...props}
      ref={buttonRef}
      type={type}
      variant={variant === "primary" ? "filled" : "glass"}
      destructive={variant === "danger"}
      loading={loading}
      disabled={disabled}
      aria-busy={ariaBusy}
      icon={icon}
      size="lg"
      style={mergedStyle}
      className={classes}
    >
      {children}
    </GlisseButton>
  );
}
