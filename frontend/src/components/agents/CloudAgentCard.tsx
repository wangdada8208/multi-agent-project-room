import { ChevronDown, ChevronUp } from "lucide-react";
import { Glass } from "glisse";
import type { CloudAgentPreset } from "../../lib/agentPresets";
import { AvatarStack } from "../motion";
import { Avatar } from "../ui/Avatar";
import "../ui/glisseCompat";

export function CloudAgentCard({ preset, expanded, controls, roomName, onToggle }: {
  preset: CloudAgentPreset;
  expanded: boolean;
  controls: string;
  roomName?: string;
  onToggle: () => void;
}) {
  return <Glass
    interactive
    role="button"
    tabIndex={0}
    className="wb-cloud-card agents-preset-card"
    aria-expanded={expanded}
    aria-controls={controls}
    onClick={onToggle}
    onKeyDown={(event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        onToggle();
      }
    }}
  >
    <span className="wb-cloud-card__avatar-wrap">
      <Avatar actor="cloud" name={preset.title} size="lg" presence={expanded ? "online" : undefined} />
      <span className="wb-cloud-card__pulse" aria-hidden="true" />
    </span>
    <span className="wb-cloud-card__copy">
      <strong>{preset.title}</strong>
      <small>{preset.subtitle}</small>
      <span className="wb-cloud-card__room">
        <AvatarStack label={roomName ? `接入 ${roomName}` : "先选择房间"} max={2} avatars={[
          { id: `${preset.id}-agent`, actor: "cloud", name: preset.title, size: "sm" },
          { id: `${preset.id}-room`, actor: "human", name: roomName || "未选房间", size: "sm" },
        ]} />
        <span>{roomName ? `接入 ${roomName}` : "先选择房间"}</span>
      </span>
    </span>
    <span className="wb-cloud-card__action">{expanded ? "收起" : "接入"}{expanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}</span>
  </Glass>;
}
