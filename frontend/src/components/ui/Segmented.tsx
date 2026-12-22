import { SegmentedControl } from "glisse";
import "./glisseCompat";
import { useLayoutEffect, useRef, type ReactNode } from "react";

export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string;
  options: readonly { value: T; label: ReactNode; disabled?: boolean }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const rootRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const buttons = root.querySelectorAll<HTMLButtonElement>(".lg-tab-labels:not(.lg-tab-lensed) > button.lg-tab");
    options.forEach((option, index) => {
      const button = buttons[index];
      if (!button) return;
      const isDisabled = Boolean(option.disabled);
      button.disabled = isDisabled;
      if (isDisabled) {
        button.setAttribute("aria-disabled", "true");
        button.tabIndex = -1;
      } else {
        button.removeAttribute("aria-disabled");
      }
    });
  }, [options, value]);

  return (
    <SegmentedControl
      ref={rootRef}
      aria-label={label}
      className="ui-segmented"
      size="lg"
      items={options.map((option) => ({ value: option.value, label: option.label, disabled: option.disabled }))}
      value={value}
      onValueChange={(next) => {
        if (options.some((option) => option.value === next && option.disabled)) return;
        onChange(next as T);
      }}
    />
  );
}
