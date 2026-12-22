import { AnimatePresence, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";

export const SPRING_PRESENCE_DEFAULTS = {
  durationMs: 180,
  easing: "cubic-bezier(0.22, 0.9, 0.24, 1)",
} as const;

export function SpringPresence({
  children,
  initial = false,
  mode = "sync",
}: {
  children: ReactNode;
  initial?: boolean;
  mode?: "sync" | "popLayout" | "wait";
}) {
  const reduceMotion = useReducedMotion();
  if (reduceMotion) return <>{children}</>;
  return <AnimatePresence initial={initial} mode={mode}>{children}</AnimatePresence>;
}
