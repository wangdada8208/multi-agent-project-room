export interface KbdProps {
  keys: string[];
  className?: string;
}

function displayKey(key: string): string {
  if (key === "mod") {
    const isApple = typeof navigator !== "undefined" && /Mac|iPhone|iPad/u.test(navigator.platform ?? navigator.userAgent ?? "");
    return isApple ? "⌘" : "Ctrl";
  }
  return key;
}

export function Kbd({ keys, className = "" }: KbdProps) {
  return (
    <span className="pd-kbd-group">
      {keys.map((key, index) => (
        <kbd key={`${key}-${index}`} className={`pd-kbd ${className}`}>{displayKey(key)}</kbd>
      ))}
    </span>
  );
}
