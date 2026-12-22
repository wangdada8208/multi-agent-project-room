import { m, useReducedMotion, type HTMLMotionProps } from "motion/react";
import { resolveLayoutMode, resolveTransitionForMotion } from "../../lib/domain/roomDecisionAndMotion";
import { SPRING_GENTLE } from "./WorkspaceMotion";

export function MorphingSurface({
  children,
  layout = "position",
  transition = SPRING_GENTLE,
  ...rest
}: HTMLMotionProps<"div">) {
  const reducedMotion = Boolean(useReducedMotion());
  const effectiveLayout = resolveLayoutMode(layout, reducedMotion);
  const effectiveTransition = transition
    ? resolveTransitionForMotion(transition, reducedMotion)
    : undefined;
  return (
    <m.div layout={effectiveLayout} transition={effectiveTransition} {...rest}>
      {children}
    </m.div>
  );
}
