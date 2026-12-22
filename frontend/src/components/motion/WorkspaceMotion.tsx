import { LazyMotion, MotionConfig } from "motion/react";
import type { ReactNode } from "react";
import {
  DAMPED_SPRING_DRAWER,
  DAMPED_SPRING_GENTLE,
  DAMPED_SPRING_SNAPPY,
  resolveTransitionForMotion,
} from "../../lib/domain/roomDecisionAndMotion";

export const SPRING_SNAPPY = { type: "spring", ...DAMPED_SPRING_SNAPPY } as const;
export const SPRING_GENTLE = { type: "spring", ...DAMPED_SPRING_GENTLE } as const;
export const SPRING_DRAWER = { type: "spring", ...DAMPED_SPRING_DRAWER } as const;

const loadMotionFeatures = () => import("./motionFeatures").then((mod) => mod.default);

export function resolveMotionTransition<T extends object>(transition: T, reducedMotion: boolean) {
  return resolveTransitionForMotion(transition, reducedMotion);
}

export function WorkspaceMotion({ children }: { children: ReactNode }) {
  return (
    <MotionConfig reducedMotion="user">
      <LazyMotion features={loadMotionFeatures} strict>
        {children}
      </LazyMotion>
    </MotionConfig>
  );
}

export default WorkspaceMotion;
