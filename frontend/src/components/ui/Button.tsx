import { Button as GlisseButton } from "glisse";
import { resolveButtonAriaBusy } from "../../domain/uiPrimitivesAndRoomTabsUx";
import "./glisseCompat";
import type { ComponentPropsWithRef, ReactNode } from "react";

export type ButtonProps = ComponentPropsWithRef<"button"> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
};

export function Button({ variant = "primary", size = "md", loading, disabled, className = "", children, type = "button", icon, ref, ...props }: ButtonProps) {
  const classes = `ui-glisse-button ui-button ui-button--${variant} ui-button--${size} ${className}`;
  const ariaBusy = resolveButtonAriaBusy(loading);
  if (import.meta.env.MODE === "test") {
    return (
      <button {...props} ref={ref} type={type} disabled={disabled || loading} aria-busy={ariaBusy} className={classes}>
        {loading && <span className="ui-spinner" aria-hidden="true" />}
        {icon}
        {children}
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
      loading={loading}
      disabled={disabled}
      aria-busy={ariaBusy}
      icon={icon}
      size="lg"
      className={classes}
    >
      {children}
    </GlisseButton>
  );
}
