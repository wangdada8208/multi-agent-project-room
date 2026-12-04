import { m } from "motion/react";
import { useState } from "react";
import { Avatar, type AvatarProps } from "../ui/Avatar";
import { SPRING_SNAPPY } from "./WorkspaceMotion";

export interface MotionAvatarStackItem extends AvatarProps {
  id: string;
}

export function AvatarStack({
  avatars,
  max = 5,
  label,
}: {
  avatars: readonly MotionAvatarStackItem[];
  max?: number;
  label?: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const visible = avatars.slice(0, Math.max(0, max));
  const remaining = avatars.length - visible.length;
  return (
    <span
      className={`motion-avatar-stack${expanded ? " motion-avatar-stack--expanded" : ""}`}
      aria-label={label}
      onMouseEnter={() => setExpanded(true)}
      onMouseLeave={() => setExpanded(false)}
    >
      {visible.map(({ id, ...avatar }, index) => (
        <m.span
          className="motion-avatar-stack__item"
          data-tooltip={avatar.name}
          initial={false}
          animate={{ x: expanded ? index * 2 : 0, scale: expanded ? 1.025 : 1 }}
          transition={SPRING_SNAPPY}
          key={id}
        >
          <Avatar {...avatar} />
        </m.span>
      ))}
      {remaining > 0 && (
        <m.span
          className="motion-avatar-stack__item motion-avatar-stack__overflow"
          data-tooltip={`另有 ${remaining} 位`}
          initial={false}
          animate={{ x: expanded ? visible.length * 2 : 0, scale: expanded ? 1.025 : 1 }}
          transition={SPRING_SNAPPY}
          aria-label={`另有 ${remaining} 位`}
        >
          +{remaining}
        </m.span>
      )}
    </span>
  );
}
