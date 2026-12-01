import { Switch as GlisseSwitch } from "glisse";
import "./glisseCompat";
import type { ComponentPropsWithoutRef } from "react";

export function Switch({ checked, onCheckedChange, label, className = "", ...props }: Omit<ComponentPropsWithoutRef<"input">, "checked" | "type" | "onChange"> & {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label: string;
}) {
  return (
    <label className={`ui-switch ${className}`}>
      <GlisseSwitch
        ref={(element) => {
          if (element) Object.defineProperty(element, "checked", { configurable: true, get: () => checked });
        }}
        aria-label={label}
        checked={checked}
        disabled={props.disabled}
        onCheckedChange={onCheckedChange}
      />
      <span className="ui-switch__label">{label}</span>
    </label>
  );
}
