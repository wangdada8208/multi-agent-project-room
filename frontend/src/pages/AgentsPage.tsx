import { AppQueryProvider } from "../lib/appQueryClient";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type RefObject } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { AssistantBrand } from "../components/agents/CloudAgentCard";
import { CloudAgentSection } from "../components/agents/CloudAgentSection";
import { LocalAgentSectionView, PersonalAgentCatalogSection } from "../components/agents/LocalAgentSection";
import { RemoteMcpSection } from "../components/agents/remote/RemoteMcpSection";
import { lazy, Suspense } from "react";
const PairedDevices = lazy(() => import("../components/agents/PairedDevices").then((m) => ({ default: m.PairedDevices })));
import { CreateTargetRoom, TargetRoomPicker } from "../components/agents/TargetRoomPicker";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { StatusDot, StatusHalo } from "../components/ui/StatusDot";
import { Drawer } from "../components/ui/Drawer";
import { Check, Pause, Play, Search } from "lucide-react";
import { hasOpenModalLayer, isEditableShortcutTarget } from "../hooks/useGlobalShortcuts";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useViewportWidth } from "../hooks/useViewportWidth";
import { useLocalAgents } from "../hooks/agents/useLocalAgents";
import { useTargetRoom } from "../hooks/agents/useTargetRoom";
import { findAgentPreset } from "../lib/agentPresets";
import { apiUrl, getHomeSummary, type HomeSummaryResponse } from "../lib/api";
import { HOME_SUMMARY_QUERY_KEY } from "../hooks/useWorkspaceAttention";
import { helperPackageUrl, isMobileBrowser, pauseRoomSeat, resumeRoomSeat } from "../lib/localHelper";
import {
  buildAssistantOnboardingSteps,
  extractLatestOutcomeSummary,
  fleetPauseActionCopy,
  summarizeAssistantHubCounts,
} from "../lib/domain/assistantsHub";
import { assistantHealthLabel } from "../lib/domain/streamItems";
import { computeAgentOnboardingProgress, sanitizeStoredShortcutFlag } from "../lib/domain/approvalsAndWorkspaceHooks";
import { KeyboardHintBar } from "../components/layout/ShellSidebar";
import "../components/agents/Agents.css";
import "./AgentsPage.css";


export type FleetState = "working" | "blocked" | "needs_review" | "paused" | "idle";

type FleetSource = "local" | "cloud";

export interface FleetRow {
  key: string;
  roomId: string;
  roomName: string;
  name: string;
  state: FleetState;
  source: FleetSource;
  /** 最近一次状态更新时间（既有 workStates 时间戳），无则不展示健康微条。 */
  healthAt?: string | null;
  /** 最近一句已净化的白话成果摘要（来自房间既有动态摘要）。 */
  latestSummary?: string | null;
}

const fleetStateOrder: Record<FleetState, number> = {
  blocked: 0,
  needs_review: 1,
  working: 2,
  paused: 3,
  idle: 4,
};

const fleetSummaryOrder: readonly FleetState[] = ["blocked", "needs_review", "working", "paused", "idle"];

const fleetStateCopy: Record<FleetState, string> = {
  blocked: "卡住了等你",
  needs_review: "做完了等你验收",
  working: "正在干活",
  paused: "已暂停",
  idle: "空闲",
};

const fleetStateDetailCopy: Record<FleetState, string> = {
  blocked: "先去看它需要你决定什么",
  needs_review: "做完了，等你验收",
  working: "可以进去看进度",
  paused: "已暂停，恢复后才会继续",
  idle: "可以派新活",
};

const fleetSourceCopy: Record<FleetSource, string> = {
  local: "电脑端助手",
  cloud: "云端助手",
};

const fleetSourceDetailCopy: Record<FleetSource, string> = {
  local: "在你自己的电脑上运行",
  cloud: "由云端服务接入房间",
};

const fleetActionCopy: Record<FleetState, string> = {
  blocked: "去处理",
  needs_review: "去验收",
  working: "看进度",
  paused: "进房间",
  idle: "进房间",
};

function fleetHref(row: FleetRow): string {
  const base = `/rooms/${encodeURIComponent(row.roomId)}`;
  if (row.state === "needs_review") return `${base}?focus=review`;
  if (row.state === "blocked" || row.state === "working") {
    return `${base}?focus=assistant&seat=${encodeURIComponent(row.key)}`;
  }
  return base;
}

const AGENT_FLEET_RETURN_KEY = "parlor-agent-fleet-return-v1";
const AGENT_SHORTCUTS_OFF_KEY = "parlor:agent-shortcuts-off";

function fleetRowsMatchingSearch(rows: readonly FleetRow[], search: string): FleetRow[] {
  const term = search.trim().toLocaleLowerCase();
  return rows.filter((row) => [row.name, row.roomName, fleetStateCopy[row.state]].some((value) => value.toLocaleLowerCase().includes(term)));
}

function fleetRowsFrom(summary: HomeSummaryResponse | null | undefined): FleetRow[] {
  if (!summary) return [];
  return summary.rooms.flatMap((room) => {
    const roomSummary = summary.room_summaries[room.id];
    if (!roomSummary) return [];
    const stateBySeat = new Map((roomSummary.workStates ?? []).map((row) => [row.seatId, row.workState]));
    const updatedAtBySeat = new Map((roomSummary.workStates ?? []).map((row) => [row.seatId, row.updatedAt]));
    return roomSummary.seats
      .filter((seat) => seat.group_status !== "removed")
      .map((seat) => ({
        key: seat.seat_id,
        roomId: room.id,
        roomName: room.name,
        name: seat.agent_display_name,
        state: seat.paused_at ? "paused" as const : stateBySeat.get(seat.seat_id) ?? "idle" as const,
        source: seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" as const : "local" as const,
        healthAt: updatedAtBySeat.get(seat.seat_id) ?? null,
        latestSummary: extractLatestOutcomeSummary(seat, roomSummary.activity_summary?.items),
      }));
  }).sort((left, right) => fleetStateOrder[left.state] - fleetStateOrder[right.state] || left.name.localeCompare(right.name, "zh-CN"));
}

function fleetGroupsFrom(rows: readonly FleetRow[]): Array<{ source: FleetSource; rows: FleetRow[] }> {
  return (["local", "cloud"] as const).map((source) => ({
    source,
    rows: rows.filter((row) => row.source === source),
  }));
}

function AgentFleetOverview({ managing, shortcutsEnabled, onboarding }: {
  managing: boolean; shortcutsEnabled: boolean; onboarding: OnboardingContext;
}) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<FleetStatusFilter>("all");
  const fleetRef = useRef<HTMLElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const summaryQuery = useQuery({
    queryKey: HOME_SUMMARY_QUERY_KEY,
    queryFn: getHomeSummary,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const rows = fleetRowsFrom(summaryQuery.data);
  const hubCounts = summarizeAssistantHubCounts(rows);
  useEffect(() => {
    let wanted: string | null = null;
    try {
      wanted = window.sessionStorage.getItem(AGENT_FLEET_RETURN_KEY);
    } catch {
      return;
    }
    if (!wanted) return;
    const target = Array.from(fleetRef.current?.querySelectorAll<HTMLAnchorElement>("[data-agent-fleet-link]") ?? [])
      .find((link) => link.dataset.agentFleetKey === wanted);
    if (target) {
      target.focus({ preventScroll: true });
      try { window.sessionStorage.removeItem(AGENT_FLEET_RETURN_KEY); } catch { /* storage may be unavailable */ }
    }
  }, [rows.length]);
  const counts = rows.reduce((result, row) => {
    result[row.state === "paused" ? "idle" : row.state] += 1;
    return result;
  }, { working: 0, blocked: 0, needs_review: 0, idle: 0 });
  const fleetDisplayStates = fleetSummaryOrder.map((state) => state === "paused" ? "idle" : state)
    .filter((state, index, all) => all.indexOf(state) === index);
  const fleetGroups = fleetGroupsFrom(visibleFleetRows(rows, search, statusFilter));
  const hasMatches = fleetGroups.some((group) => group.rows.length > 0);

  useEffect(() => {
    if (!shortcutsEnabled) return;
    function handleQuickSearch(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229
        || event.ctrlKey || event.altKey || event.metaKey || managing || hasOpenModalLayer()) return;
      const active = document.activeElement;
      if (isEditableShortcutTarget(event.target) || isEditableShortcutTarget(active)
        || active?.closest('[role="menu"], [role="listbox"], [inert]')) return;

      if (event.key === "/") {
        event.preventDefault();
        searchRef.current?.focus();
      } else if (active === document.body) {
        const key = event.key.toLowerCase();
        if (key !== "j" && key !== "k") return;
        const links = fleetRef.current?.querySelectorAll<HTMLAnchorElement>("[data-agent-fleet-link]");
        const target = key === "j" ? links?.[0] : links?.[links.length - 1];
        if (!target) return;
        event.preventDefault();
        target.focus();
      }
    }

    document.addEventListener("keydown", handleQuickSearch);
    return () => document.removeEventListener("keydown", handleQuickSearch);
  }, [managing, shortcutsEnabled]);

  function handleFleetKeyDown(event: ReactKeyboardEvent<HTMLElement>) {
    if (!(event.target instanceof HTMLElement) || !event.target.matches("[data-agent-fleet-link]")) return;
    if (event.defaultPrevented || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229
      || event.ctrlKey || event.altKey || event.metaKey || managing || hasOpenModalLayer()) return;
    const key = event.key.toLowerCase();
    if (!shortcutsEnabled && (key === "j" || key === "k")) return;
    const links = Array.from(fleetRef.current?.querySelectorAll<HTMLAnchorElement>("[data-agent-fleet-link]") ?? []);
    const index = links.findIndex((link) => link === event.target);
    if (index < 0) return;

    function move(delta: number) {
      const next = key === "j" || key === "k"
        ? Math.max(0, Math.min(links.length - 1, index + delta))
        : (index + delta + links.length) % links.length;
      event.preventDefault();
      links[next]?.focus();
    }

    if (key === "arrowdown" || key === "arrowright" || key === "j") move(1);
    else if (key === "arrowup" || key === "arrowleft" || key === "k") move(-1);
    else if (key === "home" || key === "end") {
      event.preventDefault();
      (key === "home" ? links[0] : links[links.length - 1])?.focus();
    }
  }

  return <section ref={fleetRef} className="agent-fleet pd-card" aria-labelledby="agent-fleet-title">
    <div className="agent-fleet__head">
      <div>
        <h2 id="agent-fleet-title">助手现在怎么样</h2>
        <p>{hubCounts.uniqueRoomCount > 1 ? `跨 ${hubCounts.uniqueRoomCount} 个房间 · 共 ${hubCounts.total} 位助手，` : ""}先看谁需要你，再决定接入新的助手。</p>
      </div>
      {rows.length ? <div className="agent-fleet__counts" aria-label="助手状态汇总">
        {fleetDisplayStates.map((state) => counts[state] ? (
          <span key={state} className={`agent-fleet__count agent-fleet__count--${state}`}>{fleetStateCopy[state]} {counts[state]}</span>
        ) : null)}
      </div> : null}
    </div>
    <AgentFleetControls search={search} searchRef={searchRef} shortcutsEnabled={shortcutsEnabled}
      statusFilter={statusFilter} counts={counts} pausedCount={hubCounts.paused} needsReviewCount={hubCounts.needs_review} total={rows.length} onSearch={setSearch} onFilter={setStatusFilter} />
    {summaryQuery.isError ? <div className="agent-fleet__empty" role="alert"><strong>暂时读不到助手状态。</strong><p>请检查网络后重试；不影响下方接入操作。</p><Button variant="secondary" size="sm" onClick={() => void summaryQuery.refetch()}>重试</Button></div> : summaryQuery.isPending && rows.length === 0 ? <div className="agent-fleet__empty" role="status"><strong>正在读取助手状态…</strong></div> : rows.length === 0 ? <div className="agent-fleet__empty agent-fleet__empty--onboarding"><EmptyState scene="assistants" title="还没有接入助手。" description="按下面 3 步连接电脑端助手，就能在房间里直接 @ 它干活。" /><AssistantOnboardingGuide onboarding={onboarding} /></div> : !hasMatches ? <p className="agent-fleet__empty" role="status">没有找到符合条件的助手。<button type="button" className="agent-fleet__clear" onClick={() => { setSearch(""); setStatusFilter("all"); }}>清空筛选</button></p> : <div className="agent-fleet__groups" onKeyDown={handleFleetKeyDown}>
      {fleetGroups.map((group) => group.rows.length > 0 && (
        <section className="agent-fleet-group" key={group.source} aria-labelledby={`agent-fleet-group-${group.source}`}>
          <div className="agent-fleet-group__head">
            <div>
              <h3 id={`agent-fleet-group-${group.source}`}>{fleetSourceCopy[group.source]}</h3>
              <p>{fleetSourceDetailCopy[group.source]}</p>
            </div>
            <span>{group.rows.length} 位</span>
          </div>
          <ul className="agent-fleet-group__list" aria-label={`${fleetSourceCopy[group.source]}列表`}>
            {group.rows.map((row) => <li key={row.key} className="agent-fleet-card-shell">
              <Link
                to={fleetHref(row)}
                className={`agent-fleet-card agent-fleet-card--${row.state} pd-row`}
                data-agent-fleet-link=""
                data-agent-fleet-key={row.key}
                aria-label={`${row.name}，${fleetStateCopy[row.state]}，在「${row.roomName}」，${fleetActionCopy[row.state]}`}
                onClick={() => {
                  try { window.sessionStorage.setItem(AGENT_FLEET_RETURN_KEY, row.key); } catch { /* storage may be unavailable */ }
                }}
              >
                <span className="agent-fleet-card__brand" aria-hidden="true">
                  {row.state === "working" ? <StatusHalo kind="working"><AssistantBrand name={row.name} /></StatusHalo> : <AssistantBrand name={row.name} />}
                </span>
                <span className="agent-fleet-card__identity">
                  {row.state !== "working" && <StatusDot kind={row.state === "blocked" || row.state === "needs_review" ? "attention" : "idle"} />}
                  <strong>{row.name}</strong>
                </span>
                <span className="agent-fleet-card__state"><strong>{fleetStateCopy[row.state]}</strong></span>
                <span className="agent-fleet-card__action">{fleetActionCopy[row.state]}</span>
                <span className="agent-fleet-card__secondary">
                  <span className="agent-fleet-card__room">在「{row.roomName}」</span>
                  <small className="agent-fleet-card__detail">{fleetStateDetailCopy[row.state]}</small>
                  {row.latestSummary && <small className="agent-fleet-card__summary">{row.latestSummary}</small>}
                  {(row.state === "working" || row.state === "blocked" || row.state === "needs_review") && assistantHealthLabel({ lastActivityAt: row.healthAt }) && (
                    <small className="agent-fleet-card__health">{assistantHealthLabel({ lastActivityAt: row.healthAt })}</small>
                  )}
                </span>
              </Link>
              <FleetPauseFooter row={row} />
            </li>)}
          </ul>
        </section>
      ))}
    </div>}
  </section>;
}

interface OnboardingContext {
  hasHelper: boolean;
  hasPaired: boolean;
  roomId?: string;
  roomName?: string;
  isMobile: boolean;
  rescanning: boolean;
  onRescan: () => void;
}

function FleetPauseFooter({ row }: { row: FleetRow }) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pauseCopy = fleetPauseActionCopy(row.state);

  async function handleToggle() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (pauseCopy.action === "pause") await pauseRoomSeat(row.roomId, row.key);
      else await resumeRoomSeat(row.roomId, row.key);
      await queryClient.invalidateQueries({ queryKey: HOME_SUMMARY_QUERY_KEY });
    } catch {
      setError(pauseCopy.errorMessage);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="agent-fleet-card__footer">
      <span className="agent-fleet-card__footer-hint">
        {row.state === "paused" ? "已暂停 · 恢复后继续工作" : "运行中 · 可随时暂停"}
      </span>
      <button
        type="button"
        className={`agent-fleet-pause-btn${row.state === "paused" ? " agent-fleet-pause-btn--resume" : ""}`}
        aria-label={`${pauseCopy.ariaVerb}${row.name}`}
        disabled={busy}
        onClick={() => void handleToggle()}
      >
        {pauseCopy.action === "pause"
          ? <Pause size={13} strokeWidth={2.2} aria-hidden="true" />
          : <Play size={13} strokeWidth={2.2} aria-hidden="true" />}
        <span>{busy ? pauseCopy.pendingLabel : pauseCopy.label}</span>
      </button>
      {error && <span className="agent-fleet-card__error" role="alert">{error}</span>}
    </div>
  );
}

function AssistantOnboardingGuide({ onboarding }: { onboarding: OnboardingContext }) {
  const steps = buildAssistantOnboardingSteps({
    hasHelper: onboarding.hasHelper,
    hasPaired: onboarding.hasPaired,
    hasRoom: Boolean(onboarding.roomId),
    roomName: onboarding.roomName,
    isMobile: onboarding.isMobile,
  });
  const roomHref = onboarding.roomId ? `/rooms/${encodeURIComponent(onboarding.roomId)}` : "/home";
  const progress = computeAgentOnboardingProgress(steps);
  const [copiedLink, setCopiedLink] = useState(false);

  async function handleCopyPageLink() {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 2_000);
    } catch {
      setCopiedLink(false);
    }
  }

  return (
    <div className="agent-onboarding" aria-label="三步接入小助手">
      <p className="agent-onboarding__progress" aria-live="polite">{progress.label}</p>
      <ol className="agent-onboarding__steps">
        {steps.map((step) => (
          <li key={step.id} className="agent-onboarding__step" data-state={step.state}>
            <span className="agent-onboarding__num" aria-hidden="true">
              {step.state === "done" ? <Check size={14} strokeWidth={2.4} /> : step.number}
            </span>
            <div className="agent-onboarding__body">
              <strong>{step.title}</strong>
              <p>{step.description}</p>
            </div>
            <div className="agent-onboarding__action">
              {step.id === "download" ? (
                onboarding.isMobile ? (
                  <button
                    type="button"
                    className="ui-button ui-button--secondary agent-onboarding__btn"
                    onClick={() => void handleCopyPageLink()}
                  >
                    {copiedLink ? "已复制链接" : "复制电脑链接"}
                  </button>
                ) : (
                  <a
                    className="ui-button ui-button--primary agent-onboarding__btn"
                    href={helperPackageUrl(window.location.origin)}
                    download
                  >
                    下载小助手
                  </a>
                )
              ) : step.id === "pair" ? (
                <button
                  type="button"
                  className="ui-button ui-button--secondary agent-onboarding__btn"
                  disabled={onboarding.rescanning}
                  onClick={() => {
                    onboarding.onRescan();
                    document.getElementById("wb-setup-computer")?.scrollIntoView?.({ block: "start", behavior: "smooth" });
                  }}
                >
                  {onboarding.rescanning ? "检查中…" : "连一下电脑"}
                </button>
              ) : (
                <Link className="ui-button ui-button--secondary agent-onboarding__btn" to={roomHref}>
                  {onboarding.roomId ? "去房间看看" : "回到房间列表"}
                </Link>
              )}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

export type FleetStatusFilter = "all" | "attention" | "needs_review" | "working" | "idle" | "paused";

export const fleetStatusFilterCopy: Record<FleetStatusFilter, string> = {
  all: "全部",
  attention: "等你处理",
  needs_review: "等你验收",
  working: "正在干活",
  idle: "空闲",
  paused: "已暂停",
};

export function fleetRowMatchesStatusFilter(row: Pick<FleetRow, "state">, filter: FleetStatusFilter): boolean {
  if (filter === "all") return true;
  if (filter === "attention") return row.state === "blocked" || row.state === "needs_review";
  if (filter === "needs_review") return row.state === "needs_review";
  if (filter === "working") return row.state === "working";
  if (filter === "paused") return row.state === "paused";
  return row.state === "idle" || row.state === "paused";
}

export function visibleFleetRows(rows: readonly FleetRow[], search: string, filter: FleetStatusFilter): FleetRow[] {
  return fleetRowsMatchingSearch(rows, search).filter((row) => fleetRowMatchesStatusFilter(row, filter));
}

function AgentFleetControls({ search, searchRef, shortcutsEnabled, statusFilter, counts, pausedCount, needsReviewCount, total, onSearch, onFilter }: {
  search: string;
  searchRef: RefObject<HTMLInputElement | null>;
  shortcutsEnabled: boolean;
  statusFilter: FleetStatusFilter;
  counts: Record<"working" | "blocked" | "needs_review" | "idle", number>;
  pausedCount: number;
  needsReviewCount: number;
  total: number;
  onSearch: (value: string) => void;
  onFilter: (filter: FleetStatusFilter) => void;
}) {
  return <div className="agent-fleet__controls">
    <label className="agent-fleet__search">
      <Search size={16} aria-hidden="true" />
      <input ref={searchRef} type="search" aria-label="搜索助手" aria-keyshortcuts={shortcutsEnabled ? "/" : undefined} placeholder="搜索助手、房间或状态"
        value={search} onChange={(event) => onSearch(event.target.value)} />
    </label>
    <FleetStatusFilterButtons value={statusFilter} counts={counts} pausedCount={pausedCount} needsReviewCount={needsReviewCount} total={total} onChange={onFilter} />
  </div>;
}

function FleetStatusFilterButtons({ value, counts, pausedCount, needsReviewCount, total, onChange }: {
  value: FleetStatusFilter;
  counts: Record<"working" | "blocked" | "needs_review" | "idle", number>;
  pausedCount: number;
  needsReviewCount: number;
  total: number;
  onChange: (filter: FleetStatusFilter) => void;
}) {
  const filterCounts: Record<FleetStatusFilter, number> = {
    all: total,
    attention: counts.blocked + counts.needs_review,
    needs_review: needsReviewCount,
    working: counts.working,
    idle: counts.idle,
    paused: pausedCount,
  };
  return <div className="agent-fleet__filters" role="group" aria-label="按状态筛选助手">
    {(Object.keys(fleetStatusFilterCopy) as FleetStatusFilter[]).map((filter) => <button
      key={filter}
      type="button"
      className={`agent-fleet__filter${value === filter ? " agent-fleet__filter--selected" : ""}`}
      aria-pressed={value === filter}
      onClick={() => onChange(filter)}
    >
      <span>{fleetStatusFilterCopy[filter]}</span>
      <strong>{filterCounts[filter]}</strong>
    </button>)}
  </div>;
}

function AgentPathGuide() {
  return <section className="agent-path-guide" aria-labelledby="agent-path-guide-title">
    <div className="agent-path-guide__head">
      <h2 id="agent-path-guide-title">你适合哪种接法</h2>
      <p>两种方式可以混用；接入后，上方状态卡会一直告诉你谁需要帮忙。</p>
    </div>
    <div className="agent-path-guide__cards">
      <article>
        <strong>一个人带多位助手</strong>
        <p>想让助手马上开工，先选云端助手；更在意私密，就接电脑端助手。状态会告诉你谁正在干活，谁在等你。</p>
      </article>
      <article>
        <strong>和团队一起用</strong>
        <p>先选好团队房间，再邀请同事。每个人的助手进房前，都要房主看清楚并同意。</p>
      </article>
    </div>
  </section>;
}


function AgentsPageContent() {
  useDocumentTitle("接入助手 · Parlor");
  const [params, setParams] = useSearchParams();
  const [managing, setManaging] = useState(false);
  const [shortcutsEnabled, setShortcutsEnabled] = useState(() => {
    try { return sanitizeStoredShortcutFlag(localStorage.getItem(AGENT_SHORTCUTS_OFF_KEY)); } catch { return true; }
  });
  const phone = useViewportWidth() < 768 || isMobileBrowser();
  const preset = findAgentPreset(params.get("agent") ?? (phone ? "grok" : ""));
  const target = useTargetRoom({
    selectedRoomId: params.get("room") ?? undefined,
    onSelect: (id) => setParam("room", id),
  });
  const room = target.rooms.find(({ id }) => id === target.roomId);
  const hubOrigin = new URL(apiUrl(""), window.location.href).origin;
  const local = useLocalAgents({ roomId: target.roomId, hubOrigin, mobile: phone });

  function toggleAssistantShortcuts() {
    const enabled = !shortcutsEnabled;
    setShortcutsEnabled(enabled);
    try { localStorage.setItem(AGENT_SHORTCUTS_OFF_KEY, enabled ? "0" : "1"); } catch { /* storage may be unavailable */ }
  }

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
    <LocalAgentSectionView local={local} room={room} hubOrigin={hubOrigin} />
    <details className="wb-developer-advanced">
      <summary>高级：开发者工具与手动连接</summary>
      <p>只有需要自己维护连接配置时再展开。普通接入用上方的电脑端步骤就够了。</p>
      <PersonalAgentCatalogSection local={local} />
    </details>
  </div>;

  return <AppShell mobileTopbarTitle="助手">
    <div className="wb-agents-page">
      <div className="wb-agents-page__content">
      <header className="wb-agents-head">
        <div>
          <h1>接入助手</h1>
          <p>先看助手状态；要接新助手时，选一个房间并确认它能收到消息、真的回复。</p>
        </div>
        <TargetRoomPicker target={target} />
      </header>
      <CreateTargetRoom target={target} />
      <KeyboardHintBar assistantShortcuts={{ enabled: shortcutsEnabled, onToggle: toggleAssistantShortcuts }} />
      <AgentFleetOverview
        managing={managing}
        shortcutsEnabled={shortcutsEnabled}
        onboarding={{
          hasHelper: local.probe?.state === "running",
          hasPaired: Boolean(local.probe?.state === "running" && local.probe.hello.paired),
          roomId: target.roomId || undefined,
          roomName: room?.name,
          isMobile: phone,
          rescanning: local.rescanning,
          onRescan: () => void local.handleManualRescan(),
        }}
      />
      <AgentPathGuide />
      <div className="wb-setup-paths">
        {cloud}
        {desktop}
        <details className="wb-remote-advanced">
          <summary>高级：更多云端助手接入方式</summary>
          <p>只在明确需要远程云端助手时展开。电脑端助手更私密，也更适合加密房间。</p>
          {remote}
        </details>
      </div>
      <Button variant="secondary" onClick={() => setManaging(true)}>管理已配对电脑</Button>
      {managing && <Drawer open title="管理设备" onClose={() => setManaging(false)}><Suspense fallback={null}><PairedDevices /></Suspense></Drawer>}
      </div>
    </div>
  </AppShell>;
}

export function AgentsPage() {
  return <AppQueryProvider><AgentsPageContent /></AppQueryProvider>;
}

export default AgentsPage;
