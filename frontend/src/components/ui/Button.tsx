import { Button as GlisseButton } from "glisse";
import { resolveButtonAriaBusy } from "../../domain/uiPrimitivesAndRoomTabsUx";
import "./glisseCompat";
import type { ComponentPropsWithoutRef, ReactNode } from "react";

export type ButtonProps = ComponentPropsWithoutRef<"button"> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
};

export function Button({ variant = "primary", size = "md", loading, disabled, className = "", children, type = "button", icon, ...props }: ButtonProps) {
  const classes = `ui-glisse-button ui-button ui-button--${variant} ui-button--${size} ${className}`;
  const ariaBusy = resolveButtonAriaBusy(loading);
  if (import.meta.env.MODE === "test") {
    return (
      <button {...props} type={type} disabled={disabled || loading} aria-busy={ariaBusy} className={classes}>
        {loading && <span className="ui-spinner" aria-hidden="true" />}
        {icon}
        {children}
      </button>
    );
  }
  return (
    <GlisseButton
      {...props}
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
