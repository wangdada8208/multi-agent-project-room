import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { AgentPromptSetupPicker, type AgentPromptClientId } from "../components/AgentPromptSetupPicker";
import { CloudAgentSection } from "../components/agents/CloudAgentSection";
import { DetectedAssistantsCard } from "../components/agents/DetectedAssistantsCard";
import { LocalAgentSectionView } from "../components/agents/LocalAgentSection";
import { LocalAssistantDiscoveryNotice, LocalAssistantDiscoveryScope, RescanComputerButton } from "../components/agents/LocalAssistantDiscoveryScope";
import { installedLocalAssistants, promptClientForLocalAssistant } from "../components/agents/localAssistantDiscovery";
import { useLocalAssistantDiscovery } from "../components/agents/useLocalAssistantDiscovery";
import { PairedDevices } from "../components/agents/PairedDevices";
import { CreateTargetRoom, TargetRoomPicker } from "../components/agents/TargetRoomPicker";
import { Drawer } from "../components/ui/Drawer";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useViewportWidth } from "../hooks/useViewportWidth";
import { PairingCodeContext, useLocalAgents, usePairingCode } from "../hooks/agents/useLocalAgents";
import { useTargetRoom } from "../hooks/agents/useTargetRoom";
import { findAgentPreset } from "../lib/agentPresets";
import { apiUrl, getHomeSummary } from "../lib/api";
import { parseDetectedAssistants } from "../lib/detectedAssistants";
import { isMobileBrowser, listDetectedAssistants } from "../lib/localHelper";
import "../components/agents/Agents.css";
import "./AgentsPage.css";

export function AgentsPage() {
  const pairing = usePairingCode();
  return (
    <PairingCodeContext.Provider value={pairing}>
      <AgentsPageContent pairing={pairing} />
    </PairingCodeContext.Provider>
  );
}

function AgentsPageContent({ pairing }: { pairing: ReturnType<typeof usePairingCode> }) {
  useDocumentTitle("接入助手 · Parlor");
  const [params, setParams] = useSearchParams();
  const [managing, setManaging] = useState(false);
  const phone = useViewportWidth() < 768 || isMobileBrowser();
  const preset = findAgentPreset(params.get("agent") ?? "");
  const target = useTargetRoom({ selectedRoomId: params.get("room") ?? undefined, onSelect: (id) => setParam("room", id) });
  const homeSummaryQuery = useQuery({ queryKey: ["home-summary"], queryFn: getHomeSummary, retry: false });
  const pendingAgentApprovalCount = target.roomId
    ? (homeSummaryQuery.data?.room_summaries?.[target.roomId]?.pending_redemptions ?? []).filter((row) => row.kind === "agent").length
    : 0;
  const hubOrigin = new URL(apiUrl(""), window.location.href).origin;
  const local = useLocalAgents({ roomId: target.roomId, hubOrigin });
  const probe = local.probe;
  const paired = local.isHelperReadyAndPaired;
  const showLocalSetup = !phone || paired;
  const targetRoomName = target.rooms.find(({ id }) => id === target.roomId)?.name;
  const embeddedDetection = probe?.state === "running" && Object.prototype.hasOwnProperty.call(probe.hello, "detected_assistants");
  const embeddedDetectedItems = embeddedDetection && probe?.state === "running"
    ? parseDetectedAssistants(probe.hello.detected_assistants)
    : [];
  const detectedQuery = useQuery({
    queryKey: ["helper", "detected-assistants"],
    queryFn: () => listDetectedAssistants(),
    enabled: showLocalSetup && probe?.state === "running" && !embeddedDetection,
    staleTime: 30_000,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const detectedItems = !showLocalSetup || probe?.state !== "running"
    ? []
    : embeddedDetection ? embeddedDetectedItems : detectedQuery.data ?? [];
  const directJoinHelperState = !probe ? "checking" : probe.state !== "running" ? "offline" : paired ? "paired" : "unpaired";
  const showUnifiedDiscovery = paired && detectedItems.length > 0;
  const discovery = useLocalAssistantDiscovery();
  const [presetPicked, setPresetPicked] = useState(false);
  const [discoveredDefaultClient, setDiscoveredDefaultClient] = useState<AgentPromptClientId | null>(null);
  useEffect(() => {
    if (presetPicked || discoveredDefaultClient) return;
    for (const assistant of installedLocalAssistants(discovery.report)) {
      const client = promptClientForLocalAssistant(assistant.id);
      if (client) {
        setDiscoveredDefaultClient(client);
        break;
      }
    }
  }, [discovery.report, presetPicked, discoveredDefaultClient]);
  const promptDefaultClient = discoveredDefaultClient ?? (phone ? "cloud-webhook" : "claude-code");
  const catalogAttention = {
    pairedHelper: Boolean(paired),
    pendingCloudApprovals: pendingAgentApprovalCount,
    selectedCloudPreset: preset?.mode === "cloud-agent",
  };
  const [catalogChoice, setCatalogChoice] = useState<boolean>();
  const autoOpenCatalog = catalogAttention.pairedHelper
    || catalogAttention.pendingCloudApprovals > 0
    || catalogAttention.selectedCloudPreset
    || Boolean(local.pendingJoin || local.joinedSeat || local.joinError);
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

  function openLocalSetup() {
    setCatalogChoice(true);
    if (!local.isHelperReadyAndPaired) local.ensurePairing(false);
    window.requestAnimationFrame(() => {
      const targetElement = local.pairingSectionRef.current ?? document.querySelector(".wb-local");
      targetElement?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  }

  function rescanThisComputer() {
    discovery.refresh();
    if (probe?.state !== "running") return;
    if (embeddedDetection) void local.refreshProbe?.({ cancelRefetch: false });
    else void detectedQuery.refetch({ cancelRefetch: true });
  }

  function joinDetectedAssistant(key: string) {
    if (!local.isHelperReadyAndPaired) {
      setCatalogChoice(true);
      local.ensurePairing(false);
      window.requestAnimationFrame(() => {
        local.pairingSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
      return;
    }
    setCatalogChoice(undefined);
    local.startJoin(key);
  }

  const rescanButton = <RescanComputerButton
    checking={discovery.checking}
    freshScanning={discovery.freshScanning}
    onRefresh={rescanThisComputer}
  />;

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
      {showLocalSetup && <DetectedAssistantsCard
        items={detectedItems}
        roomSelected={Boolean(target.roomId)}
        joiningKey={local.joiningKey}
        seatedKeys={local.activeSeatKeysInSelectedRoom}
        helperState={directJoinHelperState}
        roomState={target.selection.kind}
        detectionLoading={probe?.state === "running" && !embeddedDetection && detectedQuery.isPending}
        pendingUnlock={Boolean(local.pendingJoin)}
        scanning={!showUnifiedDiscovery && (discovery.freshScanning || detectedQuery.isRefetching)}
        rescanButton={showUnifiedDiscovery ? rescanButton : undefined}
        onOpenLocalSetup={openLocalSetup}
        onJoin={joinDetectedAssistant}
      />}
      {!showUnifiedDiscovery && <LocalAssistantDiscoveryNotice
        report={discovery.report}
        freshScanning={discovery.freshScanning}
        checked={discovery.checked}
        manualUnavailable={discovery.manualUnavailable}
        rescanButton={rescanButton}
      />}
      <LocalAssistantDiscoveryScope
        report={discovery.report}
        onPresetPick={() => setPresetPicked(true)}
      >
        <AgentPromptSetupPicker key={`${phone ? "phone" : "desktop"}:${promptDefaultClient}`} compact mobile={phone}
          defaultClient={promptDefaultClient} roomId={target.roomId || undefined}
          roomName={targetRoomName} hubOrigin={hubOrigin} webOrigin={window.location.origin}
          localPaired={paired} pairing={phone ? undefined : pairing} />
      </LocalAssistantDiscoveryScope>
      <details className="wb-local-detail" open={catalogOpen} onToggle={(event) => setCatalogChoice(event.currentTarget.open)}>
        <summary style={{ cursor: "pointer" }}>
          <strong>更多方式：手动配置与已连接助手管理</strong> <small>{catalogHints || "需要手动配置或管理已连接助手时展开"}</small>
        </summary>
        <CloudAgentSection selected={preset?.mode === "cloud-agent" ? preset : undefined} onSelect={(selected) => setParam("agent", selected?.id)}
          roomId={target.roomId} roomName={targetRoomName}
          roomsLoaded={target.roomsLoaded} hubOrigin={hubOrigin} />
        {showLocalSetup && <>
          <LocalAgentSectionView local={local} roomId={target.roomId} hubOrigin={hubOrigin} onManage={() => setManaging(true)} />
          {managing && <Drawer open title="管理设备" onClose={() => setManaging(false)}><PairedDevices /></Drawer>}
        </>}
      </details>
    </div>
  </AppShell>;
}
