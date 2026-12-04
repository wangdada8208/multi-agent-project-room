import { domMax, LazyMotion, MotionConfig } from "motion/react";
import type { ReactNode } from "react";

export const SPRING_SNAPPY = { type: "spring", stiffness: 420, damping: 34, mass: 0.8 } as const;
export const SPRING_GENTLE = { type: "spring", stiffness: 300, damping: 30 } as const;


export function WorkspaceMotion({ children }: { children: ReactNode }) {
  return (
    <MotionConfig reducedMotion="user">
      <LazyMotion features={domMax} strict>
        {children}
      </LazyMotion>
    </MotionConfig>
  );
}
