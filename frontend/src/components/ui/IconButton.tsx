import { Button, type ButtonProps } from "./Button";

export function IconButton({ label, pressed, variant = "ghost", className = "", children, ...props }: ButtonProps & {
  label: string;
  pressed?: boolean;
}) {
  return (
    <Button
      {...props}
      variant={variant}
      title={label}
      aria-label={label}
      aria-pressed={pressed}
      icon={children}
      className={`ui-icon-button ${className}`}
    />
  );
}
