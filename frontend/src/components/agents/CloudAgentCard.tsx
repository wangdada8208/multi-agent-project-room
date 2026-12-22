import { Bot, ChevronDown, ChevronUp, type LucideIcon } from "lucide-react";
import { BrandGlyph } from "../ui/brand/BrandGlyph";
import { brandIdForAssistantName } from "./brandForAssistant";
import type { CloudAgentPreset } from "../../lib/agentPresets";

export function CloudAgentCard({ preset, expanded, controls, onToggle }: {
  preset: CloudAgentPreset;
  expanded: boolean;
  controls: string;
  onToggle: () => void;
}) {
  return <button
    type="button"
    className="wb-cloud-card agents-preset-card pd-row"
    aria-expanded={expanded}
    aria-controls={controls}
    aria-label={`${expanded ? "收起" : "接入"} ${preset.title}：${preset.subtitle}`}
    onClick={onToggle}
  >
    <AssistantBrand name={preset.title} />
    <span className="wb-cloud-card__copy"><strong>{preset.title}</strong><small>{preset.subtitle}</small></span>
    <span className="wb-cloud-card__action">{expanded ? "收起" : "接入"}{expanded ? <ChevronUp size={15} aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />}</span>
  </button>;
}

export function AssistantBrand({ name, size = 32, fallback: Fallback = Bot }: {
  name: string;
  size?: number;
  fallback?: LucideIcon;
}) {
  const brand = brandIdForAssistantName(name);
  return brand ? <BrandGlyph brand={brand} size={size} /> : (
    <span className="agent-brand-fallback" style={{ width: size, height: size }} aria-hidden="true">
      <Fallback size={Math.round(size * 0.6)} />
    </span>
  );
}
