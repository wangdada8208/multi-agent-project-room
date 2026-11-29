import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { AgentPromptSetupPicker } from "../components/AgentPromptSetupPicker";
import { CloudAgentSection } from "../components/agents/CloudAgentSection";
import { LocalAgentSection } from "../components/agents/LocalAgentSection";
import { PairedDevices } from "../components/agents/PairedDevices";
import { CreateTargetRoom, TargetRoomPicker } from "../components/agents/TargetRoomPicker";
import { Drawer } from "../components/ui/Drawer";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useViewportWidth } from "../hooks/useViewportWidth";
import { useLocalHelper } from "../hooks/useLocalHelper";
import { PairingCodeContext, usePairingCode } from "../hooks/agents/useLocalAgents";
import { useTargetRoom } from "../hooks/agents/useTargetRoom";
import { findAgentPreset } from "../lib/agentPresets";
import { apiUrl } from "../lib/api";
import { isMobileBrowser, listRoomRedemptions } from "../lib/localHelper";
import "../components/agents/Agents.css";

export { AgentJoinSection, type AgentJoinSectionProps } from "../components/agents/AgentJoinSection";

export function AgentsPage() {
  useDocumentTitle("接入助手 · Parlor");
  const [params, setParams] = useSearchParams();
  const [managing, setManaging] = useState(false);
  const phone = useViewportWidth() < 768 || isMobileBrowser();
  const { probe } = useLocalHelper(!phone);
  const paired = !phone && probe?.state === "running" && probe.hello.paired;
  const pairing = usePairingCode();
  const preset = findAgentPreset(params.get("agent") ?? "");
  const target = useTargetRoom({ selectedRoomId: params.get("room") ?? undefined, onSelect: (id) => setParam("room", id) });
  const hubOrigin = new URL(apiUrl(""), window.location.href).origin;
  const targetRoomName = target.rooms.find(({ id }) => id === target.roomId)?.name;
  const pendingCloudApprovals = useQuery({
    queryKey: ["rooms", target.roomId, "redemptions", "pending"],
    queryFn: () => listRoomRedemptions(target.roomId, "pending"),
    enabled: Boolean(target.roomId),
    refetchInterval: 10000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const catalogAttention = {
    pairedHelper: Boolean(paired),
    pendingCloudApprovals: pendingCloudApprovals.data?.filter((request) => request.kind === "agent").length ?? 0,
    selectedCloudPreset: preset?.mode === "cloud-agent",
  };
  const [catalogChoice, setCatalogChoice] = useState<boolean>();
  const autoOpenCatalog = catalogAttention.pairedHelper || catalogAttention.pendingCloudApprovals > 0 || catalogAttention.selectedCloudPreset;
  const catalogOpen = catalogChoice ?? autoOpenCatalog;
  const catalogHints = [
    catalogAttention.pairedHelper ? "检测到已配对电脑助手" : "",
    catalogAttention.pendingCloudApprovals ? `${catalogAttention.pendingCloudApprovals} 个云端接入待审批` : "",
  ].filter(Boolean).join(" · ");

  function setParam(key: string, value?: string) {
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });
  }

  return <AppShell>
    <div className="wb-agents-page">
      <header className="wb-agents-head">
        <div>
          <h1>接入助手</h1>
          <p>选择你正在用的助手，复制一段话发给它；它会按说明自己连进房间。</p>
        </div>
        <TargetRoomPicker target={target} />
      </header>
      <CreateTargetRoom target={target} />
      <AgentPromptSetupPicker key={phone ? "phone" : "desktop"} compact mobile={phone}
        defaultClient={phone ? "cloud-webhook" : "claude-code"} roomId={target.roomId || undefined}
        roomName={targetRoomName} hubOrigin={hubOrigin} webOrigin={window.location.origin}
        localPaired={paired} pairing={phone ? undefined : pairing} />
      <details className="wb-local-detail" open={catalogOpen} onToggle={(event) => setCatalogChoice(event.currentTarget.open)}>
        <summary style={{ cursor: "pointer" }}>
          <strong>更多方式：手动配置与已连接助手管理</strong> <small>{catalogHints || "需要手动配置或管理已连接助手时展开"}</small>
        </summary>
        <CloudAgentSection selected={preset?.mode === "cloud-agent" ? preset : undefined} onSelect={(selected) => setParam("agent", selected?.id)}
          roomId={target.roomId} roomName={targetRoomName}
          roomsLoaded={target.roomsLoaded} hubOrigin={hubOrigin} />
        {!phone && <PairingCodeContext.Provider value={pairing}>
          <LocalAgentSection roomId={target.roomId} hubOrigin={hubOrigin} onManage={() => setManaging(true)} />
          {managing && <Drawer open title="管理设备" onClose={() => setManaging(false)}><PairedDevices /></Drawer>}
        </PairingCodeContext.Provider>}
      </details>
    </div>
  </AppShell>;
}
