import { SegmentedControl } from "glisse";
import { useLayoutEffect, useRef, type KeyboardEvent, type ReactNode } from "react";
import {
  resolveNextRovingIndex,
  resolveRovingTabIndex,
} from "../../domain/uiPrimitivesAndRoomTabsUx";
import "./glisseCompat";

export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string;
  options: readonly { value: T; label: ReactNode; disabled?: boolean }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const activeIndex = Math.max(0, options.findIndex((option) => option.value === value));
  const disabledIndices = options.reduce<number[]>((acc, option, idx) => {
    if (option.disabled) acc.push(idx);
    return acc;
  }, []);

  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const scopedButtons = root.querySelectorAll<HTMLButtonElement>(".lg-tab-labels:not(.lg-tab-lensed) > button.lg-tab");
    const buttons = scopedButtons.length > 0 ? scopedButtons : root.querySelectorAll<HTMLButtonElement>("button");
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
        button.tabIndex = resolveRovingTabIndex(index, activeIndex);
      }
    });
  }, [activeIndex, options, value]);

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const nextIndex = resolveNextRovingIndex({
      currentIndex: activeIndex,
      total: options.length,
      key: event.key,
      disabledIndices,
      orientation: "horizontal",
      isComposing: event.nativeEvent.isComposing,
      keyCode: event.nativeEvent.keyCode,
    });
    if (nextIndex === -1 || nextIndex === activeIndex) return;
    const nextOption = options[nextIndex];
    if (!nextOption || nextOption.disabled) return;
    event.preventDefault();
    onChange(nextOption.value);
    const root = rootRef.current;
    const scopedButtons = root?.querySelectorAll<HTMLButtonElement>(".lg-tab-labels:not(.lg-tab-lensed) > button.lg-tab");
    const buttons = scopedButtons && scopedButtons.length > 0 ? scopedButtons : root?.querySelectorAll<HTMLButtonElement>("button");
    buttons?.[nextIndex]?.focus();
  }

  return (
    <SegmentedControl
      ref={rootRef}
      aria-label={label}
      className="ui-segmented"
      size="lg"
      items={options.map((option) => ({ value: option.value, label: option.label, disabled: option.disabled }))}
      value={value}
      onKeyDown={handleKeyDown}
      onValueChange={(next) => {
        const match = options.find((option) => option.value === next);
        if (match?.disabled) return;
        onChange(next as T);
      }}
    />
  );
}
