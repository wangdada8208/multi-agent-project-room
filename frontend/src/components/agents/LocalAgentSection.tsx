import { Check } from "lucide-react";
import { AssistantBrand } from "./CloudAgentCard";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { roomSeatsKey } from "../../hooks/room/useRoomData";
import type { useLocalAgents } from "../../hooks/agents/useLocalAgents";
import { AGENT_PRESETS } from "../../lib/agentPresets";
import { summarizeLocalAgentCatalog } from "../../lib/domain/panelShellAndCloudConnect";
import { buildPersonalAgentCopyText, matchPersonalAgentIntegration, PERSONAL_AGENT_CATALOG, personalAgentSupport, type PersonalAgentCatalogEntry, type PersonalAgentIntegrationLike } from "../../lib/personalAgentCatalog";
import { getAgentIntegrationSnippet, helperPackageUrl, listAgentIntegrations, listRoomSeats, type AgentIntegrationSnippet, type AgentIntegrationView } from "../../lib/localHelper";
import { useAuthStore } from "../../stores/authStore";
import type { Room } from "../../types/chat";
import { CopyButton } from "../CopyButton";
import { HelperLink } from "../HelperLink";
import { XmtpUnlock } from "../XmtpUnlock";
import { Button } from "../ui/Button";
import { PairingGuide } from "./PairingGuide";
import { FirstAssistantReply } from "./FirstAssistantReply";

function SetupStep({ number, title, status, done, current = false, children }: {
  number: number;
  title: string;
  status: string;
  done: boolean;
  current?: boolean;
  children?: ReactNode;
}) {
  const stepState = done ? "done" : current ? "current" : "upcoming";
  return <li className="wb-setup-step" data-step-state={stepState}>
    <span className="wb-setup-step__number" aria-hidden="true">{done ? <Check size={15} strokeWidth={2.2} /> : number}</span>
    <div className="wb-setup-step__content">
      <h3>{title}</h3>
      <p role="status">{status}</p>
      {children}
    </div>
  </li>;
}

function ActiveSetupStep(props: {
  number: number;
  title: string;
  status: string;
  done: boolean;
  children?: ReactNode;
}) {
  return <SetupStep {...props} current />;
}

function integrationNotice(state: string): string {
  if (state === "mobile") return "当前是手机或平板浏览器。你仍可查看目录；自动配置请在电脑浏览器打开本页。";
  if (state === "probing") return "正在检查本机助手…";
  if (state === "not-running") return "没有检测到本机助手。你仍可查看目录；自动配置请在电脑的本机管理入口完成。";
  if (state === "blocked") return "浏览器拦截了本机状态读取。你仍可查看目录；请打开本机管理入口继续。";
  if (state === "unsupported") return "这台电脑的本机助手版本较旧，还不能回报接入状态。目录仍可查看，请在本机管理入口完成配置。";
  return "";
}

type SnippetPanelState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ready"; snippet: AgentIntegrationSnippet }
  | { kind: "unavailable" };

const SNIPPET_UNAVAILABLE_MESSAGE = "请先启动或更新最新版桌面小助手后再查看示例。如果它已经启动，请在浏览器允许读取本机状态。";

function PersonalAgentCatalogRow({ agent, integration }: {
  agent: PersonalAgentCatalogEntry;
  integration?: PersonalAgentIntegrationLike;
}) {
  const support = personalAgentSupport(agent, integration);
  const detected = integration ? integration.detected ? "已检测到" : "未检测到" : "等待本机状态";
  const panelId = useId();
  const mountedRef = useRef(true);
  const requestVersionRef = useRef(0);
  const [open, setOpen] = useState(false);
  const [snippetState, setSnippetState] = useState<SnippetPanelState>({ kind: "idle" });

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      requestVersionRef.current += 1;
    };
  }, []);

  async function loadSnippet() {
    const version = ++requestVersionRef.current;
    setSnippetState({ kind: "loading" });
    const result = await getAgentIntegrationSnippet(agent.key);
    if (!mountedRef.current || version !== requestVersionRef.current) return;
    setSnippetState(result.state === "ready"
      ? { kind: "ready", snippet: result.snippet }
      : { kind: "unavailable" });
  }

  function toggleSnippet() {
    const nextOpen = !open;
    setOpen(nextOpen);
    if (nextOpen && snippetState.kind === "idle") void loadSnippet();
  }

  return <li className="agent-catalog-entry pd-row" data-support={support.kind} data-login-state={integration?.loginState}>
    <div className="agent-catalog-entry__main">
      <AssistantBrand name={agent.displayName} />
      <strong>{agent.displayName}</strong>
      <span>{agent.family}</span>
      <p>{agent.description}</p>
      {agent.guiNote ? <p className="agent-catalog-entry__gui">{agent.guiNote}</p> : null}
      {integration?.loginState === "needs-login" ? <p className="agent-catalog-entry__gui">需要先登录这个工具</p> : null}
    </div>
    <div className="agent-catalog-entry__status">
      <span className="agent-catalog-entry__pill">{support.label}</span>
      <span>{detected}</span>
    </div>
    <div className="agent-catalog-entry__actions">
      {integration?.detected && support.kind !== "configured" && (
        <HelperLink action="console" className="ui-button ui-button--primary ui-button--sm"
          aria-label={`一键启用 ${agent.displayName}（在本机页面完成）`}>一键启用</HelperLink>
      )}
      {support.kind === "auto-configure" || support.kind === "configured" || support.kind === "needs-check"
        ? <HelperLink action="console" className="ui-button ui-button--secondary ui-button--sm">在本机页面配置</HelperLink>
        : support.kind === "copy-config" ? <CopyButton text={buildPersonalAgentCopyText(agent)} label="复制配置说明" /> : null}
      <button type="button" className="ui-button ui-button--secondary ui-button--sm agent-catalog-entry__snippet-toggle"
        aria-expanded={open} aria-controls={panelId} onClick={toggleSnippet}>查看脱敏示例</button>
    </div>
    {open ? <div className="agent-catalog-entry__snippet" id={panelId}>
      <p className="agent-catalog-entry__snippet-note">示例不含真实密钥与电脑路径，仅用于手动粘贴参考。</p>
      {snippetState.kind === "loading" ? <p role="status">正在读取脱敏示例…</p> : null}
      {snippetState.kind === "unavailable" ? <div className="agent-catalog-entry__snippet-error" role="status">
        <p>{SNIPPET_UNAVAILABLE_MESSAGE}</p>
        <button type="button" className="ui-button ui-button--secondary ui-button--sm" onClick={() => void loadSnippet()}>重试</button>
      </div> : null}
      {snippetState.kind === "ready" ? <div className="agent-catalog-snippet">
        <div className="agent-catalog-snippet__head">
          <strong>{snippetState.snippet.configLabel}</strong>
          <CopyButton text={snippetState.snippet.snippet} label="复制示例" />
        </div>
        <pre tabIndex={0} aria-label={`${agent.displayName} 脱敏配置示例`}><code>{snippetState.snippet.snippet}</code></pre>
        <p className="agent-catalog-snippet__instructions">{snippetState.snippet.instructions}</p>
      </div> : null}
    </div> : null}
  </li>;
}

export function PersonalAgentCatalogSection({ local }: {
  local: ReturnType<typeof useLocalAgents>;
}) {
  const probeState = local.probe?.state ?? "probing";
  const enabled = probeState === "running";
  const helperVersion = local.probe?.state === "running" ? local.probe.hello.version : "off";
  const query = useQuery({
    queryKey: ["helper-agent-integrations", helperVersion],
    queryFn: () => listAgentIntegrations(),
    enabled,
    retry: false,
    staleTime: 10_000,
    refetchInterval: (queryState) => queryState.state.data?.state === "unsupported" ? false : 15_000,
  });
  const result = enabled ? query.data : undefined;
  const resultState = local.isMobile ? "mobile" : enabled ? result?.state ?? "probing" : probeState;
  const integrations: AgentIntegrationView[] = result?.state === "ready" ? result.integrations : [];
  const notice = integrationNotice(resultState);
  const catalogSummary = summarizeLocalAgentCatalog(PERSONAL_AGENT_CATALOG.length, integrations);

  return <section className="agent-catalog" aria-labelledby="agent-catalog-title">
    <div className="agent-catalog__head">
      <div>
        <h2 id="agent-catalog-title">本机个人代理与开发者工具</h2>
        <p>网页只读取状态；写入配置始终在本机管理入口完成。{catalogSummary.headline}</p>
      </div>
      <HelperLink action="console" className="ui-button ui-button--secondary ui-button--sm">打开本机管理入口</HelperLink>
    </div>
    {notice ? <p className="agent-catalog__notice" role="status">{notice}</p> : null}
    <ul className="agent-catalog__list">
      {PERSONAL_AGENT_CATALOG.map((agent) => {
        const integration = matchPersonalAgentIntegration(agent, integrations);
        return <PersonalAgentCatalogRow key={agent.key} agent={agent} integration={integration} />;
      })}
    </ul>
  </section>;
}

export function LocalAgentSectionView({ room, hubOrigin, local }: {
  room?: Room;
  hubOrigin: string;
  local: ReturnType<typeof useLocalAgents>;
}) {
  const user = useAuthStore((state) => state.user);
  const hello = local.probe?.state === "running" ? local.probe.hello : undefined;
  const compatiblePairing = Boolean(hello?.paired && hello.hub_origin === hubOrigin && local.helpers.length &&
    hello.owner_display_name === user?.display_name);
  const [selectedKey, setSelectedKey] = useState("");
  const [confirmLeave, setConfirmLeave] = useState(false);
  const seats = useQuery({
    queryKey: roomSeatsKey(room?.id ?? ""),
    queryFn: () => room ? listRoomSeats(room.id) : Promise.resolve([]),
    enabled: Boolean(room && hello?.paired),
    refetchInterval: 5_000,
    retry: false,
  });
  const localSeats = local.activeSeatsForDisplay.filter((seat) => seat.roomId === room?.id);
  function hubSeat(localSeat: (typeof localSeats)[number]) {
    return seats.data?.find((seat) => seat.seat_id === localSeat.seatId &&
      seat.owner_user_id === user?.id && seat.group_status !== "removed");
  }
  const ownedLocalSeat = localSeats.some((seat) => hubSeat(seat));
  const canJoin = Boolean(hello && (compatiblePairing || (hello.hub_origin === hubOrigin && ownedLocalSeat)));
  const joinedThisSession = local.joinedSeat?.roomId === room?.id ? local.joinedSeat : null;
  const selectedAgent = local.agents.find((agent) => agent.key === selectedKey) ?? local.agents[0];
  const selectedJoin = joinedThisSession?.agentKey === selectedAgent?.key ? joinedThisSession : null;
  const localSeat = localSeats.find((seat) => seat.agentKey === selectedAgent?.key && hubSeat(seat));
  const seat = localSeat && hubSeat(localSeat);
  const joined = seat?.group_status === "added";
  const stopped = localSeat?.status === "stopped" || localSeat?.status === "crashed";
  const paused = Boolean(seat?.paused_at || localSeat?.pausedAt);
  const usableCode = local.pairing && local.pairing.remainingSeconds > 0 ? local.pairing.code : undefined;
  const roomPath = room && `/rooms/${encodeURIComponent(room.id)}`;
  const guide = {
    mobile: local.isMobile,
    pairing: local.pairing,
    error: local.pairingError,
    hubOrigin,
    onGenerate: () => local.ensurePairing(true),
  };

  const step1Done = Boolean(hello);
  const step2Done = Boolean(hello && (ownedLocalSeat || joinedThisSession));
  const step3Done = joined;
  const currentStep = !step1Done ? 1 : !canJoin && !step2Done ? 2 : !step3Done ? 3 : 4;

  return <section className="wb-setup-local pd-card" aria-labelledby="wb-setup-computer">
    <div className="wb-setup-heading"><h2 id="wb-setup-computer">在电脑上接入</h2></div>
    <ol className="wb-setup-steps" aria-label="核验电脑助手接入">
      <SetupStep number={1} title="电脑在线" done={step1Done} current={currentStep === 1}
        status={hello ? "已检测到这台电脑的助手。" : local.isMobile ? "在电脑浏览器打开此页面后检查。" :
          !local.probe ? "正在检查这台电脑…" : "尚未连接。启动电脑助手后重新检查。"}>
        {(!hello || !local.isMobile) && <div className="wb-actions">
          {local.isMobile ? <CopyButton text={window.location.href} label="复制页面链接到电脑" /> : <>
            <a className="ui-button ui-button--secondary" href={helperPackageUrl(window.location.origin)} download>下载电脑助手</a>
            <Button variant="secondary" loading={local.rescanning} data-command-rescan-assistants="" onClick={() => void local.handleManualRescan()}>重新检查</Button>
          </>}
        </div>}
      </SetupStep>
      <SetupStep number={2} title="已绑定此账号" done={step2Done} current={currentStep === 2}
        status={!hello ? "等待电脑在线。" : ownedLocalSeat || joinedThisSession ? "已通过此账号的房间席位核验。" :
          canJoin ? "此账号已有配对设备。加入房间时将核验这台电脑。" :
          hello.paired ? "当前配对无法与此账号核对，请重新配对。" : "电脑已在线，可以完成配对。"}>
        {hello && !canJoin && (usableCode
          ? <HelperLink className="ui-button ui-button--primary" action={{ pair: usableCode }}>完成配对</HelperLink>
          : <Button onClick={() => local.ensurePairing(true)}>生成新的配对链接</Button>)}
        {canJoin && local.helpers.length > 1 && <label className="wb-setup-field">配对设备
          <select className="input" value={local.helperPick} onChange={(event) => local.setHelperPick(event.target.value)}>
            {local.helpers.map((helper) => <option value={helper.id} key={helper.id}>{helper.device_name || helper.id}</option>)}
          </select>
        </label>}
        {hello && local.pairingError && <p className="wb-error" role="alert">{local.pairingError}</p>}
        {local.isMobile || !ownedLocalSeat ? <details className="wb-setup-details" id="install-pair-section" ref={local.pairingSectionRef}>
          <summary onClick={() => local.ensurePairing(false)}>高级详情 · 安装命令与配对码</summary>
          <PairingGuide {...guide} running={Boolean(hello)} secondary />
        </details> : null}
      </SetupStep>
      <SetupStep number={3} title="助手已入房" done={step3Done} current={currentStep === 3}
        status={!hello || !canJoin ? "等待电脑配对。" : !room ? "请先选择房间。" :
          paused ? "助手已暂停，请在房间内恢复。" :
          joined && stopped ? "助手已入房，电脑上的助手进程需要重新启动。" :
          joined ? `${seat.agent_display_name} 已加入「${room.name}」的加密聊天。` :
          seat || selectedJoin ? "席位已建立，等待完成加密加入。" :
          local.listError ? "暂时无法读取电脑上的助手。" :
          local.agents.length ? "选择这台电脑上的助手加入房间。" : "这台电脑暂未检测到可接入的助手。"}>
        {canJoin && <div className="wb-actions">
          {local.agents.length > 1 && <label className="wb-setup-field">运行助手
            <select className="input" value={selectedAgent?.key ?? ""} onChange={(event) => {
              setSelectedKey(event.target.value);
              setConfirmLeave(false);
            }}>
              {local.agents.map((agent) => <option key={agent.key} value={agent.key}>{agent.displayName}</option>)}
            </select>
          </label>}
          {roomPath && (seat || selectedJoin) ? <Link className="ui-button ui-button--secondary" to={roomPath}>
            {joined || paused ? "打开房间" : "打开房间并完成加密加入"}
          </Link> : selectedAgent && room && <Button loading={Boolean(local.joiningKey)}
            disabled={selectedAgent.loginState === "needs-login" || Boolean(local.pendingJoin)}
            onClick={() => local.startJoin(selectedAgent.key)}>加入房间</Button>}
          {stopped && !paused && <HelperLink className="ui-button ui-button--secondary" action="console">打开电脑助手重启</HelperLink>}
          {!joined && <Button variant="secondary" loading={local.rescanning} data-command-rescan-assistants="" onClick={() => {
            void local.handleManualRescan();
            if (room) void seats.refetch();
          }}>重新扫描助手</Button>}
        </div>}
        {canJoin && !seat && selectedAgent?.loginState === "needs-login" && <p>请在电脑登录 {selectedAgent.displayName}，再重新扫描。</p>}
        {canJoin && !local.agents.length && <HelperLink className="ui-button ui-button--secondary" action="console">在电脑助手中添加</HelperLink>}
        {local.pendingJoin && <div>
          <XmtpUnlock onUnlock={local.unlockForJoin} />
          <Button variant="secondary" onClick={local.cancelJoin}>取消加入</Button>
        </div>}
        {(local.joinError || local.listError || seats.isError) && <p className="wb-error" role="alert">
          {local.joinError || local.listError || "暂时无法核验入房结果，请重新检查。"}
        </p>}
      </SetupStep>
      <FirstAssistantReply key={`${room?.id}:${seat?.seat_id}`} room={room} seat={hello && joined && !paused && !stopped ? seat : undefined}
        step={currentStep === 4 ? ActiveSetupStep : SetupStep} />
    </ol>
    {!local.isMobile && canJoin && <details className="wb-setup-details">
      <summary>其他电脑助手配置</summary>
      <div className="wb-actions">
        {AGENT_PRESETS.filter((item) => item.mode === "helper-preset").map((item) =>
          <Button key={item.id} variant="secondary" onClick={() => local.openPresetConfig(item.helperPreset, item.title)}>{item.title}</Button>)}
        {localSeat && <Button variant="secondary" onClick={() => {
          if (confirmLeave) void local.leaveSeat(localSeat).finally(() => {
            setConfirmLeave(false);
            void seats.refetch();
          });
          else setConfirmLeave(true);
        }}>{confirmLeave ? "确认移出当前助手" : "移出当前助手"}</Button>}
      </div>
    </details>}
  </section>;
}
