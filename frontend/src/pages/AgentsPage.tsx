import { AppQueryProvider } from "../lib/appQueryClient";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { Avatar } from "../components/ui/Avatar";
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
import { apiUrl, getHomeSummary, type HomeSummaryResponse } from "../lib/api";
import { HOME_SUMMARY_QUERY_KEY } from "../hooks/useWorkspaceAttention";
import { isMobileBrowser } from "../lib/localHelper";
import "../components/agents/Agents.css";
import "./AgentsPage.css";
import "../styles-workspace.css";


type FleetState = "working" | "blocked" | "needs_review" | "idle";

interface FleetRow {
  key: string;
  roomId: string;
  roomName: string;
  name: string;
  state: FleetState;
  cloud: boolean;
}

const fleetStateOrder: Record<FleetState, number> = {
  blocked: 0,
  needs_review: 1,
  working: 2,
  idle: 3,
};

const fleetStateCopy: Record<FleetState, string> = {
  blocked: "卡住了等你",
  needs_review: "做完了等你验收",
  working: "正在干活",
  idle: "空闲",
};

function fleetRowsFrom(summary: HomeSummaryResponse | null | undefined): FleetRow[] {
  if (!summary) return [];
  return summary.rooms.flatMap((room) => {
    const roomSummary = summary.room_summaries[room.id];
    if (!roomSummary) return [];
    const stateBySeat = new Map((roomSummary.workStates ?? []).map((row) => [row.seatId, row.workState]));
    return roomSummary.seats
      .filter((seat) => seat.group_status !== "removed")
      .map((seat) => ({
        key: seat.seat_id,
        roomId: room.id,
        roomName: room.name,
        name: seat.agent_display_name,
        state: seat.paused_at ? "idle" as const : stateBySeat.get(seat.seat_id) ?? "idle" as const,
        cloud: seat.source === "invite" || seat.kind === "cloud-agent",
      }));
  }).sort((left, right) => fleetStateOrder[left.state] - fleetStateOrder[right.state] || left.name.localeCompare(right.name, "zh-CN"));
}

function AgentFleetOverview() {
  const summaryQuery = useQuery({
    queryKey: HOME_SUMMARY_QUERY_KEY,
    queryFn: getHomeSummary,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const rows = fleetRowsFrom(summaryQuery.data);
  const counts = rows.reduce((result, row) => ({ ...result, [row.state]: result[row.state] + 1 }), {
    working: 0,
    blocked: 0,
    needs_review: 0,
    idle: 0,
  } as Record<FleetState, number>);

  return <section className="agent-fleet" aria-labelledby="agent-fleet-title">
    <div className="agent-fleet__head">
      <div>
        <h2 id="agent-fleet-title">助手现在怎么样</h2>
        <p>先看谁需要你，再决定接入新的助手。</p>
      </div>
      {rows.length ? <div className="agent-fleet__counts" aria-label="助手状态汇总">
        {(Object.keys(fleetStateCopy) as FleetState[]).map((state) => counts[state] ? (
          <span key={state} className={`agent-fleet__count agent-fleet__count--${state}`}>{fleetStateCopy[state]} {counts[state]}</span>
        ) : null)}
      </div> : null}
    </div>
    {summaryQuery.isError ? <div className="agent-fleet__empty" role="alert">
      <strong>暂时读不到助手状态。</strong>
      <p>请检查网络后重试；不影响下方接入操作。</p>
      <Button variant="secondary" size="sm" onClick={() => void summaryQuery.refetch()}>重试</Button>
    </div> : summaryQuery.isPending && rows.length === 0 ? <div className="agent-fleet__empty" role="status">
      <strong>正在读取助手状态…</strong>
    </div> : rows.length === 0 ? <div className="agent-fleet__empty">
      <strong>还没有接入助手。</strong>
      <p>从下面选择电脑端或云端助手，接入后会在这里看到进度。</p>
    </div> : <ul className="agent-fleet__list">
      {rows.map((row) => <li key={row.key} className={`agent-fleet-card agent-fleet-card--${row.state}`}>
        <Avatar actor={row.cloud ? "cloud" : "local"} name={row.name} size="md" />
        <div className="agent-fleet-card__copy">
          <strong>{row.name}</strong>
          <span>在「{row.roomName}」</span>
        </div>
        <span className="agent-fleet-card__state">{fleetStateCopy[row.state]}</span>
        <a href={`/rooms/${encodeURIComponent(row.roomId)}`}>查看</a>
      </li>)}
    </ul>}
  </section>;
}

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
      <AgentFleetOverview />
      <div className="wb-setup-paths">
        {cloud}
        {desktop}
        <details className="wb-remote-advanced">
          <summary onFocus={(event) => { if (event.currentTarget.matches(":focus-visible")) {
            (event.currentTarget.parentElement as HTMLDetailsElement).open = true;
          } }}>高级：更多云端助手接入方式</summary>
          <p>只在明确需要远程云端助手时展开。电脑端助手更私密，也更适合加密房间。</p>
          {remote}
        </details>
      </div>
      <Button variant="secondary" onClick={() => setManaging(true)}>管理已配对电脑</Button>
      {managing && <Drawer open title="管理设备" onClose={() => setManaging(false)}><PairedDevices /></Drawer>}
    </div>
  </AppShell>;
}

export function AgentsPage() {
  return <AppQueryProvider><AgentsPageContent /></AppQueryProvider>;
}
