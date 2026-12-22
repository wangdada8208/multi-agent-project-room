import { Cloud } from "lucide-react";
import { useId } from "react";
import { AGENT_PRESETS, type CloudAgentPreset } from "../../lib/agentPresets";
import { CloudAgentCard } from "./CloudAgentCard";
import { CloudConnectPanel } from "./CloudConnectPanel";

export function CloudAgentSection({ selected, onSelect, roomId, roomName, roomsLoaded, hubOrigin, wizard }: {
  selected?: CloudAgentPreset;
  onSelect: (preset?: CloudAgentPreset) => void;
  roomId: string;
  roomName?: string;
  roomsLoaded: boolean;
  hubOrigin: string;
  wizard?: boolean;
}) {
  const id = useId();
  const headingId = useId();
  const presets = AGENT_PRESETS.filter((item) => item.mode === "cloud-agent");
  return <section className="wb-cloud pd-card" aria-labelledby={headingId}>
    <div className="wb-agents-section-head"><Cloud size={18} aria-hidden="true" /><h2 id={headingId}>云端助手</h2></div>
    {wizard ? <label className="wb-setup-field">云端助手
      <select className="input" value={selected?.id ?? ""} onChange={(event) => onSelect(presets.find((item) => item.id === event.target.value))}>
        <option value="">选择助手</option>
        {presets.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
      </select>
    </label> : <div className="wb-cloud-grid">
      {presets.map((preset) => <CloudAgentCard key={preset.id}
        preset={preset} expanded={selected?.id === preset.id} controls={id} onToggle={() => onSelect(selected?.id === preset.id ? undefined : preset)} />)}
    </div>}
    <div id={id}>
      {selected && <CloudConnectPanel preset={selected} roomId={roomId} roomName={roomName} roomsLoaded={roomsLoaded}
        compact={wizard} wizard={wizard} hubOrigin={hubOrigin} onClose={() => onSelect(undefined)} />}
    </div>
  </section>;
}
