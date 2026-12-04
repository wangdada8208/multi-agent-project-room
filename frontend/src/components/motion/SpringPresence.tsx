import { AnimatePresence, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";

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
