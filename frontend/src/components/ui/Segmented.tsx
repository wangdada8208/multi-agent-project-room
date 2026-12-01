import { SegmentedControl } from "glisse";
import "./glisseCompat";
import type { ReactNode } from "react";

export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string;
  options: readonly { value: T; label: ReactNode; disabled?: boolean }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <SegmentedControl
      aria-label={label}
      className="ui-segmented"
      size="lg"
      items={options.map((option) => ({ value: option.value, label: option.label }))}
      value={value}
      onValueChange={(next) => onChange(next as T)}
    />
  );
}
