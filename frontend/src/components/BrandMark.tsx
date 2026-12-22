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

/** 方案 C 品牌徽记：深墨圆底 + 白色 P 字，侧栏、落地页、登录页共用。 */
export function ParlorBadge({ size = 24, className = "" }: { size?: number; className?: string }) {
  const safeSize = Number.isFinite(size) && size >= 12 ? Math.round(size) : 24;
  const iconSize = Math.max(8, Math.round(safeSize * 0.58));
  return (
    <span className={`pd-badge ${className}`.trim()} style={{ width: safeSize, height: safeSize }} aria-hidden="true">
      <svg viewBox="0 0 16 16" width={iconSize} height={iconSize} focusable="false">
        <path d="M5 12.5V3.5h3.6a2.8 2.8 0 0 1 0 5.6H5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" />
      </svg>
    </span>
  );
}
