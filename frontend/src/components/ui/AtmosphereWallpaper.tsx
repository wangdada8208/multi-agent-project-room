import { useEffect, useRef, useState } from "react";
import { ATMO_PHASES, atmoSeed } from "./atmospherePhases";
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
 * 方案 C 的页面底：一层纯色暖白（--bg-window），不画任何渐变或色块。
 * 相位只写进 data-atmo-phase，供测试与调试观察节奏；放在 position: relative 容器的第一个子元素。
 */
export function AtmosphereWallpaper({ mode = "stage", seed, pulse, dormant = false, className = "" }: AtmosphereWallpaperProps) {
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

  return (
    <div className={`pd-atmo ${className}`} data-atmo-mode={mode} data-atmo-phase={dormant ? undefined : phase} aria-hidden="true" />
  );
}
