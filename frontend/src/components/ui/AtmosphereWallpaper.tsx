import { useEffect, useId, useRef, useState, type CSSProperties } from "react";
import { ATMO_BLOBS, ATMO_PHASES, ATMO_SLOT_ORDERS, atmoSeed } from "./atmospherePhases";
import "./AtmosphereWallpaper.css";

export type AtmosphereMode = "stage" | "landing" | "auth" | "quiet";

export interface AtmosphereWallpaperProps {
  mode?: AtmosphereMode;
  seed?: string;
  pulse?: number | string;
  dormant?: boolean;
  className?: string;
}

const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia(REDUCED_MOTION_QUERY).matches
    : false;
}

/**
 * Usage: place as the first child of a `data-glisse-backdrop` container;
 * the container needs `position: relative`. Colour comes only from
 * `--atmo-*` tokens, so Glisse's SVG sampling picks it up after clone.
 */
export function AtmosphereWallpaper({ mode = "stage", seed, pulse, dormant = false, className = "" }: AtmosphereWallpaperProps) {
  const uid = useId().replace(/:/gu, "");
  const [step, setStep] = useState(0);
  const previousPulse = useRef(pulse);

  useEffect(() => {
    if (previousPulse.current === pulse) return;
    previousPulse.current = pulse;
    setStep((value) => value + 1);
  }, [pulse]);

  useEffect(() => {
    if (dormant || prefersReducedMotion()) return;
    if (mode !== "stage" && mode !== "landing") return;
    const timer = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      setStep((value) => value + 1);
    }, 24_000);
    return () => clearInterval(timer);
  }, [dormant, mode]);

  const seedText = seed ?? "parlor";
  const base = atmoSeed(seedText) % 8;
  const phase = ATMO_PHASES[(base + step) % 8];
  const slots = ATMO_SLOT_ORDERS[atmoSeed(seedText) % 4];

  return (
    <div className={`pd-atmo ${className}`} data-atmo-mode={mode} aria-hidden="true">
      <svg className="pd-atmo__svg" viewBox="0 0 1000 1000" preserveAspectRatio="xMidYMid slice" focusable="false" aria-hidden="true">
        <defs>
          <filter id={`pd-atmo-soften-${uid}`} x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="90" />
          </filter>
          <filter id={`pd-atmo-grain-${uid}`}>
            <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="3" stitchTiles="stitch" />
            <feColorMatrix type="saturate" values="0" />
          </filter>
        </defs>
        {!dormant ? (
          <g filter={`url(#pd-atmo-soften-${uid})`}>
            {ATMO_BLOBS.map((blob, index) => {
              const point = phase[index];
              return (
                <ellipse
                  key={index}
                  className={`pd-atmo__blob pd-atmo__blob--${slots[index]}`}
                  style={{ cx: point[0], cy: point[1] } as CSSProperties}
                  rx={blob.rx}
                  ry={blob.ry}
                />
              );
            })}
          </g>
        ) : null}
        <rect className="pd-atmo__grain" width="1000" height="1000" filter={`url(#pd-atmo-grain-${uid})`} />
      </svg>
    </div>
  );
}
