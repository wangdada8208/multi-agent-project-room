import { Suspense } from "react";
import { BRAND_COLOR, BRAND_MONO, type BrandId } from "./brandIcons";
import "./BrandGlyph.css";

export interface BrandGlyphProps {
  brand: BrandId;
  variant?: "mono" | "color";
  size?: number;
  className?: string;
}

export function BrandGlyph({ brand, variant = "mono", size = 32, className = "" }: BrandGlyphProps) {
  const Icon = (variant === "color" ? BRAND_COLOR : BRAND_MONO)[brand];
  return (
    <span
      className={`pd-brand ${variant === "color" ? "pd-brand--color" : ""} ${className}`}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <Suspense fallback={<span className="pd-brand pd-brand--pending" style={{ width: size, height: size }} aria-hidden="true" />}>
        <Icon size={Math.round(size * 0.6)} aria-hidden="true" />
      </Suspense>
    </span>
  );
}
