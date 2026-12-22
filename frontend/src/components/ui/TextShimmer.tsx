import type { CSSProperties } from "react";

export interface TextShimmerProps {
  text: string;
  active: boolean;
  className?: string;
}

export function TextShimmer({ text, active, className = "" }: TextShimmerProps) {
  if (!active) return <span className={`pd-shimmer pd-shimmer--idle ${className}`}>{text}</span>;
  return (
    <span className={`pd-shimmer ${className}`} aria-label={text}>
      {Array.from(text, (char, index) => (
        <span key={index} className="pd-shimmer__char" style={{ "--i": index } as CSSProperties}>
          <span className="pd-shimmer__top" aria-hidden="true">{char}</span>
          {char}
        </span>
      ))}
    </span>
  );
}
