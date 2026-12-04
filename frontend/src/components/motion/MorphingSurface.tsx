import { m, type HTMLMotionProps } from "motion/react";
import { SPRING_GENTLE } from "./WorkspaceMotion";

export function MorphingSurface({
  children,
  layout = "position",
  transition = SPRING_GENTLE,
  ...rest
}: HTMLMotionProps<"div">) {
  return (
    <m.div layout={layout} transition={transition} {...rest}>
      {children}
    </m.div>
  );
}
