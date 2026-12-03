import type { SVGProps } from "react";

export type ParlorMarkProps = SVGProps<SVGSVGElement> & {
  size?: number;
  strokeWidth?: number;
};

/** Architectural chamber mark symbolizing collaborators and assistants converging in a private room. */
export function ParlorMark({ size = 20, strokeWidth = 1.75, className, ...props }: ParlorMarkProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className={className}
      {...props}
    >
      <rect x="3" y="3" width="18" height="18" rx="5.5" />
      <path
        d="M8.75 16.5V9.25C8.75 8.28 9.53 7.5 10.5 7.5H13.15C14.72 7.5 16 8.78 16 10.35C16 11.92 14.72 13.2 13.15 13.2H10.65"
        strokeWidth={Math.max(strokeWidth, 1.85)}
      />
      <circle cx="15.1" cy="15.65" r="1.45" fill="var(--brand-mark-dot, currentColor)" stroke="none" />
    </svg>
  );
}

export const BrandMark = ParlorMark;
