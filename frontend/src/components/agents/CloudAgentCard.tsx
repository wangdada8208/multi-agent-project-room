import { ChevronDown, ChevronUp } from "lucide-react";
import { Glass } from "glisse";
import type { CloudAgentPreset } from "../../lib/agentPresets";
import { Avatar } from "../ui/Avatar";
import "../ui/glisseCompat";

export function CloudAgentCard({ preset, expanded, controls, onToggle }: {
  preset: CloudAgentPreset;
  expanded: boolean;
  controls: string;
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
    <Avatar actor="cloud" name={preset.title} size="lg" />
    <span className="wb-cloud-card__copy"><strong>{preset.title}</strong><small>{preset.subtitle}</small></span>
    <span className="wb-cloud-card__action">{expanded ? "收起" : "接入"}{expanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}</span>
  </Glass>;
}
