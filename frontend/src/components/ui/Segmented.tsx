import { SegmentedControl, type SegmentedControlItem } from "glisse";
import "./glisseCompat";
import { useLayoutEffect, useRef, type ReactNode } from "react";

type SegmentedItemWithDisabled = SegmentedControlItem & { disabled?: boolean };

export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string;
  options: readonly { value: T; label: ReactNode; disabled?: boolean }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const rootRef = useRef<HTMLDivElement | null>(null);

  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const buttons = root.querySelectorAll<HTMLButtonElement>('[role="radio"]');
    buttons.forEach((button, index) => {
      const isDisabled = Boolean(options[index]?.disabled);
      button.disabled = isDisabled;
      if (isDisabled) {
        button.setAttribute("aria-disabled", "true");
      } else {
        button.removeAttribute("aria-disabled");
      }
    });
  }, [options]);

  const items: SegmentedItemWithDisabled[] = options.map((option) => ({
    value: option.value,
    label: option.label,
    disabled: option.disabled,
  }));

  return (
    <SegmentedControl
      ref={rootRef}
      aria-label={label}
      className="ui-segmented"
      size="lg"
      items={items}
      value={value}
      onValueChange={(next) => {
        const match = options.find((option) => option.value === next);
        if (match?.disabled) return;
        onChange(next as T);
      }}
    />
  );
}
