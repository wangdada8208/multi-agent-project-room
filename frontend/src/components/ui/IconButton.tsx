import { resolveIconButtonLabel } from "../../domain/uiPrimitivesAndRoomTabsUx";
import { Button, type ButtonProps } from "./Button";

export function IconButton({ label, pressed, variant = "ghost", className = "", children, ...props }: ButtonProps & {
  label: string;
  pressed?: boolean;
}) {
  const safeLabel = resolveIconButtonLabel(label);
  return (
    <Button
      {...props}
      variant={variant}
      title={safeLabel}
      aria-label={safeLabel}
      aria-pressed={pressed}
      icon={children}
      className={`ui-icon-button ${className}`}
    />
  );
}
