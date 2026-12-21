import {
  formatShortcutAriaLabel,
  normalizeShortcutKeys,
} from "../../domain/uiPrimitivesAndRoomTabsUx";

export interface KbdProps {
  keys: readonly string[];
  className?: string;
}

export function Kbd({ keys, className = "" }: KbdProps) {
  const normalized = normalizeShortcutKeys(keys);
  const ariaLabel = formatShortcutAriaLabel(keys);
  if (normalized.length === 0) return null;
  return (
    <span className="pd-kbd-group" role="img" aria-label={ariaLabel}>
      {normalized.map((key, index) => (
        <kbd key={`${key}-${index}`} className={`pd-kbd ${className}`} aria-hidden="true">{key}</kbd>
      ))}
    </span>
  );
}
