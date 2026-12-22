import { useRef } from "react";
import { Avatar, type AvatarProps } from "./Avatar";
import "./AvatarStack.css";

export function AvatarStack({ avatars, max = 4 }: { avatars: readonly (AvatarProps & { id: string })[]; max?: number }) {
  const visible = avatars.slice(0, Math.max(0, max));
  const remaining = avatars.length - visible.length;
  const itemRefs = useRef<(HTMLSpanElement | null)[]>([]);

  const applyHover = (activeIndex: number | null) => {
    const timing = activeIndex === null ? "var(--ease-bounce-strong)" : "var(--ease-smooth-out)";
    itemRefs.current.forEach((node, index) => {
      if (!node) return;
      node.style.transitionTimingFunction = timing;
      if (activeIndex === null) {
        node.style.setProperty("--avatar-shift", "0px");
        node.style.setProperty("--avatar-scale", "1");
        node.style.zIndex = "1";
        return;
      }
      const distance = Math.abs(index - activeIndex);
      if (distance === 0) {
        node.style.setProperty("--avatar-shift", "-6px");
        node.style.setProperty("--avatar-scale", "1.08");
        node.style.zIndex = "3";
      } else if (distance === 1) {
        node.style.setProperty("--avatar-shift", "-3px");
        node.style.setProperty("--avatar-scale", "1.03");
        node.style.zIndex = "2";
      } else {
        node.style.setProperty("--avatar-shift", "0px");
        node.style.setProperty("--avatar-scale", "1");
        node.style.zIndex = "1";
      }
    });
  };

  return (
    <div className="ui-avatar-stack" onPointerLeave={() => applyHover(null)}>
      {visible.map(({ id, ...avatar }, index) => (
        <span
          key={id}
          ref={(el) => { itemRefs.current[index] = el; }}
          className="ui-avatar-stack__item"
          onPointerEnter={() => applyHover(index)}
        >
          <Avatar {...avatar} />
        </span>
      ))}
      {remaining > 0 && (
        <span
          ref={(el) => { itemRefs.current[visible.length] = el; }}
          className="ui-avatar-stack__item"
          onPointerEnter={() => applyHover(visible.length)}
        >
          <span className="ui-avatar-stack__overflow" aria-label={`另有 ${remaining} 人`}>+{remaining}</span>
        </span>
      )}
    </div>
  );
}
