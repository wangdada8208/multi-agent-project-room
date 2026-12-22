import { resolveAvatarStack } from "../../domain/uiPrimitivesAndRoomTabsUx";
import { Avatar, type AvatarProps } from "./Avatar";

export function AvatarStack({ avatars, max = 4 }: { avatars: readonly (AvatarProps & { id: string })[]; max?: number }) {
  const { visible, remaining, overflowLabel } = resolveAvatarStack(avatars, max);
  return (
    <div className="ui-avatar-stack" role="group" aria-label={`共 ${avatars.length} 位参与者`}>
      {visible.map(({ id, ...avatar }) => <Avatar key={id} {...avatar} />)}
      {remaining > 0 && overflowLabel && (
        <span className="ui-avatar-stack__overflow" aria-label={overflowLabel} title={overflowLabel}>+{remaining}</span>
      )}
    </div>
  );
}
