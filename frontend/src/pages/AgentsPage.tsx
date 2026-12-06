import { AppQueryProvider } from "../lib/appQueryClient";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { CloudAgentSection } from "../components/agents/CloudAgentSection";
import { LocalAgentSectionView, PersonalAgentCatalogSection } from "../components/agents/LocalAgentSection";
import { RemoteMcpSection } from "../components/agents/remote/RemoteMcpSection";
import { PairedDevices } from "../components/agents/PairedDevices";
import { CreateTargetRoom, TargetRoomPicker } from "../components/agents/TargetRoomPicker";
import { Button } from "../components/ui/Button";
import { Drawer } from "../components/ui/Drawer";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useViewportWidth } from "../hooks/useViewportWidth";
import { useLocalAgents } from "../hooks/agents/useLocalAgents";
import { useTargetRoom } from "../hooks/agents/useTargetRoom";
import { findAgentPreset } from "../lib/agentPresets";
import { apiUrl } from "../lib/api";
import { isMobileBrowser } from "../lib/localHelper";
import "../components/agents/Agents.css";
import "./AgentsPage.css";
import "../styles-workspace.css";

function AgentsPageContent() {
  useDocumentTitle("接入助手 · Parlor");
  const [params, setParams] = useSearchParams();
  const [managing, setManaging] = useState(false);
  const phone = useViewportWidth() < 768 || isMobileBrowser();
  const preset = findAgentPreset(params.get("agent") ?? (phone ? "grok" : ""));
  const target = useTargetRoom({
    selectedRoomId: params.get("room") ?? undefined,
    onSelect: (id) => setParam("room", id),
  });
  const room = target.rooms.find(({ id }) => id === target.roomId);
  const hubOrigin = new URL(apiUrl(""), window.location.href).origin;
  const local = useLocalAgents({ roomId: target.roomId, hubOrigin, mobile: phone });

  function setParam(key: string, value: string) {
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      next.set(key, value);
      return next;
    }, { replace: true });
  }

  const cloud = <CloudAgentSection selected={preset?.mode === "cloud-agent" ? preset : undefined}
    onSelect={(selected) => setParam("agent", selected?.id ?? "")}
    roomId={target.roomId} roomName={room?.name} roomsLoaded={target.roomsLoaded} hubOrigin={hubOrigin}
    wizard={phone} />;
  const remote = <RemoteMcpSection roomId={target.roomId} room={room} hubOrigin={hubOrigin} />;
  const desktop = <div className="wb-local-group">
    <PersonalAgentCatalogSection local={local} />
    <LocalAgentSectionView local={local} room={room} hubOrigin={hubOrigin} />
  </div>;

  return <AppShell>
    <div className="wb-agents-page">
      <header className="wb-agents-head">
        <div>
          <h1>接入助手</h1>
          <p>选一个房间，确认助手能收到消息并回复。</p>
        </div>
        <TargetRoomPicker target={target} />
      </header>
      <CreateTargetRoom target={target} />
      <div className="wb-setup-paths">
        {remote}
        {desktop}
        {cloud}
      </div>
      <Button variant="secondary" onClick={() => setManaging(true)}>管理已配对电脑</Button>
      {managing && <Drawer open title="管理设备" onClose={() => setManaging(false)}><PairedDevices /></Drawer>}
    </div>
  </AppShell>;
}

export function AgentsPage() {
  return <AppQueryProvider><AgentsPageContent /></AppQueryProvider>;
}
