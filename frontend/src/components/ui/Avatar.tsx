import type { ActorKind } from "../../lib/domain/displayMessages";
import {
  avatarToneIndex,
  extractSafeInitial,
  formatAvatarAriaLabel,
  resolveAvatarIconSize,
  type AvatarPresenceKind,
} from "../../domain/uiPrimitivesAndRoomTabsUx";
import { NamedBrandIcon } from "./BrandIcon";
import "./Avatar.css";

export interface AvatarProps {
  actor: ActorKind;
  name: string;
  size?: "sm" | "md" | "lg";
  presence?: AvatarPresenceKind;
  src?: string;
}

export function Avatar({ actor, name, size = "md", presence, src }: AvatarProps) {
  const label = formatAvatarAriaLabel({ name, actor, presence });
  const initial = extractSafeInitial(name);
  const toneIndex = avatarToneIndex(name);
  const iconSize = resolveAvatarIconSize(size);
  const isAgent = actor === "cloud" || actor === "local";
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      data-tone={toneIndex}
      className={`ui-avatar ui-avatar--${actor} ui-avatar--${size}`}
    >
      {src ? <img src={src} alt="" /> : isAgent ? (
        <NamedBrandIcon name={name} fallback={actor === "cloud" ? "cloud" : "terminal"} size={iconSize} strokeWidth={1.75} />
      ) : <span aria-hidden="true">{initial}</span>}
      {presence && <span className={`ui-avatar__presence ui-avatar__presence--${presence}`} aria-hidden="true" />}
    </span>
  );
}
