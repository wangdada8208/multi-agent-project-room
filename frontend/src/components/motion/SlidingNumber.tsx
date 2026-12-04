import { m } from "motion/react";
import { SPRING_SNAPPY } from "./WorkspaceMotion";

const NUMERALS = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"] as const;

function SlidingDigit({ digit }: { digit: number }) {
  return (
    <span className="motion-sliding-number__window">
      <m.span
        className="motion-sliding-number__strip"
        animate={{ y: `${-digit}em` }}
        transition={SPRING_SNAPPY}
      >
        {NUMERALS.map((numeral) => <span key={numeral}>{numeral}</span>)}
      </m.span>
    </span>
  );
}

export function SlidingNumber({
  value,
  className = "",
}: {
  value: number;
  className?: string;
}) {
  const safeValue = Number.isFinite(value) ? Math.max(0, Math.round(value)) : 0;
  const text = String(safeValue);
  const length = text.length;
  return (
    <span className={`motion-sliding-number ${className}`}>
      <span className="sr-only">{text}</span>
      <span className="motion-sliding-number__digits" aria-hidden="true">
        {Array.from(text, (char, index) => {
          const positionFromRight = length - index;
          const digit = char.charCodeAt(0) - 48;
          return digit >= 0 && digit <= 9
            ? <SlidingDigit key={positionFromRight} digit={digit} />
            : <span key={positionFromRight}>{char}</span>;
        })}
      </span>
    </span>
  );
}
