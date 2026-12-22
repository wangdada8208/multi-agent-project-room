import { StatusDot } from "../ui/StatusDot";
import { useEffect, useLayoutEffect, useRef, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { LockKeyhole, LockKeyholeOpen, X } from "lucide-react";
import { useViewportWidth } from "../../hooks/useViewportWidth";
import { useRestoreFocus } from "../ui/useRestoreFocus";
import {
  assistantActivitySummaryText,
  assistantHealthLabel,
  assistantWorkStateActionLabel,
  inspectorAssistantWorkStateLabel,
  checklistSummaryText,
  type AssistantStatusRow,
  type ChecklistSummary,
  type InspectorLevel,
} from "../../lib/domain/streamItems";
import {
  buildEncryptionReassurance,
  summarizeAutonomyMatrix,
} from "../../lib/domain/agentSteeringAutonomyTrust";
import { summarizeInspectorTabs } from "../../lib/domain/messageReadingFlow";
import { useTactileLock, type EncryptionDetailsProps } from "./E2eeBadge";
import { Drawer } from "../ui/Drawer";
import { IconButton } from "../ui/IconButton";
import { Sheet } from "../ui/Sheet";

import { useAssistantActivityRows } from "./AssistantStatusStrip";
import { ReassuranceCard, type ReassuranceMember } from "./ReassuranceCard";
import "./RoomInspector.css";

const tabs = [
  { id: "members", label: "成员" }, { id: "invite", label: "邀请" },
  { id: "rules", label: "规则" }, { id: "activity", label: "动态" },
  { id: "tasks", label: "任务" }, { id: "knowledge", label: "资料" },
] as const;
export type InspectorTab = (typeof tabs)[number]["id"];

type TabCounts = Readonly<Partial<Record<InspectorTab, number | string>>>;

export function inspectorTab(value: string | null): InspectorTab | undefined {
  return tabs.find(({ id }) => id === value)?.id;
}

export interface InspectorPeekModel {
  pendingCount: number;
  pendingNames: readonly string[];
  assistantRows: readonly AssistantStatusRow[];
  checklist: ChecklistSummary | null;
  onlineMembers: readonly string[];
}

export function InspectorStatusPill({ text, onOpen }: { text: string | null; onOpen: () => void }) {
  if (!text) return null;
  return <span className="wb-inspector-status-pill-wrap">
    <button type="button" className="wb-inspector-status-pill" onClick={onOpen}
      aria-label={`${text}，打开现在概览`}>
      <span className="wb-inspector-status-pill__mark" aria-hidden="true" />
      <span>{text}</span>
    </button>
  </span>;
}

function cleanText(value: string | null | undefined): string {
  return (value ?? "").replace(/\s+/gu, " ").trim();
}

function setComposerText(text: string): HTMLTextAreaElement | null {
  const input = document.querySelector<HTMLTextAreaElement>(".wb-composer__input");
  if (!input || input.disabled) return null;
  const descriptor = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value");
  const next = input.value.trim() ? `${input.value}\n${text}` : text;
  descriptor?.set?.call(input, next);
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.focus();
  return input;
}

function switchComposerToHandoff(): void {
  document.querySelector<HTMLButtonElement>(".composer-intent button[data-intent=\"handoff\"]")?.click();
}

function prefillAssistantCommand(row: AssistantStatusRow): boolean {
  const input = setComposerText(`@${row.label} `);
  if (!input) return false;
  switchComposerToHandoff();
  return true;
}

function nextUiTask(): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, 0));
}

function checklistPassButton(label: string): HTMLButtonElement | null {
  const wanted = cleanText(label);
  for (const item of document.querySelectorAll<HTMLElement>(".wb-checklist-item--needs_review")) {
    const assignee = cleanText(item.dataset.checklistAssignee);
    if (assignee !== wanted) continue;
    const button = item.querySelector<HTMLButtonElement>("[data-checklist-action=\"advance\"]");
    if (button) return button;
  }
  return null;
}

async function approveAssistantInPlace(row: AssistantStatusRow): Promise<void> {
  let pass = checklistPassButton(row.label);
  if (!pass) {
    const summary = document.querySelector<HTMLButtonElement>(".wb-checklist-card__summary");
    if (summary && summary.getAttribute("aria-expanded") !== "true") {
      summary.click();
      await nextUiTask();
      pass = checklistPassButton(row.label);
    }
  }
  if (pass) {
    pass.click();
    return;
  }

  if (!setComposerText(`@${row.label} 结果已通过。`)) return;
  await nextUiTask();
  const send = document.querySelector<HTMLButtonElement>(".wb-send");
  if (send && !send.disabled) send.click();
}

function locateAssistantMessage(row: AssistantStatusRow): boolean {
  const messageId = row.activity?.messageId;
  if (!messageId) return false;
  const target = [...document.querySelectorAll<HTMLElement>("[data-message-id]")]
    .find((element) => element.dataset.messageId === messageId);
  if (!target) return false;
  document.querySelectorAll(".wb-search-hit").forEach((node) => node.classList.remove("wb-search-hit"));
  if (typeof target.scrollIntoView === "function") {
    target.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  target.classList.add("wb-search-hit");
  window.setTimeout(() => target.classList.remove("wb-search-hit"), 1500);
  return true;
}

function openAssistantDefault(row: AssistantStatusRow, onTab: (tab: InspectorTab) => void, onChecklist?: () => void): void {
  if (row.workState === "needs_review" && onChecklist) {
    onChecklist();
    return;
  }
  onTab("members");
}

function AssistantPeekItem({ row, locked, onTab, onChecklist }: {
  row: AssistantStatusRow;
  locked: boolean;
  onTab: (tab: InspectorTab) => void;
  onChecklist?: () => void;
}) {
  const stateLabel = inspectorAssistantWorkStateLabel[row.workState];
  const actionLabel = assistantWorkStateActionLabel[row.workState];
  const summary = assistantActivitySummaryText(row, locked);
  const health = locked ? "" : assistantHealthLabel({ lastActivityAt: row.activity?.createdAt ?? row.updatedAt });
  const review = row.workState === "needs_review";
  const blocked = row.workState === "blocked";

  return <article className={`wb-peek-assistant wb-peek-assistant--${row.workState}`} data-assistant-seat={row.seatId}>
    <button type="button" className="wb-peek-assistant__main pd-row"
      onClick={() => openAssistantDefault(row, onTab, onChecklist)}
      aria-label={`${row.label} ${stateLabel}，${summary}，${actionLabel}`}>
      <span className="wb-peek-assistant__mark" aria-hidden="true" />
      <span className="wb-peek-assistant__name">{row.label}</span>
      <span className="wb-peek-assistant__state">{stateLabel}</span>
    </button>
    <p className="wb-peek-assistant__summary">{summary}</p>
    {health && <p className="wb-peek-assistant__health">{health}</p>}
    {(review || blocked) && <div className="wb-peek-assistant__actions">
      {review && <>
        <button type="button" className="wb-peek-assistant__action wb-peek-assistant__action--primary"
          data-assistant-action="pass" disabled={locked}
          onClick={() => void approveAssistantInPlace(row)}>通过</button>
        <button type="button" className="wb-peek-assistant__action"
          data-assistant-action="return" disabled={locked}
          onClick={() => prefillAssistantCommand(row)}>打回补充</button>
      </>}
      {blocked && <>
        <button type="button" className="wb-peek-assistant__action"
          data-assistant-action="locate" disabled={locked || !row.activity}
          onClick={() => locateAssistantMessage(row)}>定位到最后一条</button>
        <button type="button" className="wb-peek-assistant__action wb-peek-assistant__action--primary"
          data-assistant-action="takeover" disabled={locked}
          onClick={() => prefillAssistantCommand(row)}>发指令接手</button>
      </>}
    </div>}
  </article>;
}

function InspectorEncryptionCard({ encryption, onUnlock, onShowDetails }: {
  encryption: EncryptionDetailsProps;
  onUnlock?: () => void;
  onShowDetails: () => void;
}) {
  const { beginLock, sealing } = useTactileLock(encryption.onLock, encryption.address);
  const state = encryption.ready ? "unlocked" : encryption.connecting ? "connecting" : "locked";
  const assurance = buildEncryptionReassurance({
    encrypted: true,
    ready: encryption.ready,
    connecting: encryption.connecting,
  });
  const title = encryption.ready ? "房间锁已解锁" : encryption.connecting ? "房间锁正在连接" : "房间锁已锁定";
  const copy = encryption.ready
    ? "消息只在你和成员设备上解开，服务器看不见内容。"
    : assurance.detail;
  return <section className={`wb-lock-card wb-lock-card--${state}`} aria-label={title} data-state={state}>
    <span className="wb-lock-card__icon" aria-hidden="true">{encryption.ready ? <LockKeyholeOpen size={17} /> : <LockKeyhole size={17} />}
      <StatusDot kind={state === "unlocked" ? "done" : state === "connecting" ? "working" : "idle"} />
    </span>
    <div className="wb-lock-card__copy">
      <strong>{title}</strong>
      <p>{copy}</p>
    </div>
    <div className="wb-lock-card__actions">
      {state === "locked" && onUnlock && <button type="button" className="wb-lock-card__action wb-lock-card__action--primary" onClick={onUnlock}>去解锁</button>}
      {encryption.onLock && <button type="button" className="wb-lock-card__action" disabled={sealing} onClick={beginLock}>{sealing ? "正在锁定" : "立即锁定"}</button>}
      {state !== "locked" && <button type="button" className="wb-lock-card__action" onClick={onShowDetails}>加密细节</button>}
    </div>
  </section>;
}

const workTabs = tabs.filter(({ id }) => id === "tasks" || id === "knowledge" || id === "activity");

function InspectorShortcuts({ counts, onTab }: { counts: TabCounts; onTab: (tab: InspectorTab) => void }) {
  return <nav className="wb-inspector__shortcuts" aria-label="房间工作">
      {workTabs.map(({ id, label }) => <button key={id} type="button" onClick={() => onTab(id)}>
        {label}{counts[id] !== undefined && <span className="wb-inspector__count">{counts[id]}</span>}
      </button>)}
    </nav>;
}

function InspectorHealthBanner({ health }: { health: ReturnType<typeof summarizeInspectorTabs> }) {
  return <p className={`wb-inspector__health wb-inspector__health--${health.tone}`} data-tone={health.tone} role="status">
    <StatusDot kind={health.tone === "attn" ? "attention" : health.tone === "working" ? "working" : "done"} />
    <span>{health.headline}</span>
  </p>;
}

function PeekContent({ model, security, onTab, onChecklist, reassurance, counts }: {
  counts: TabCounts;
  model: InspectorPeekModel;
  security?: ReactNode;
  onTab: (tab: InspectorTab) => void;
  onChecklist?: () => void;
  reassurance?: { ready: boolean; members: readonly ReassuranceMember[]; checkedAtLabel?: string | null } | null;
}) {
  const health = summarizeInspectorTabs({
    pendingCount: model.pendingCount,
    assistantRows: model.assistantRows,
    checklist: model.checklist,
    counts,
  });
  const activity = useAssistantActivityRows(model.assistantRows);
  const assistantRows = activity.rows.slice(0, 3);
  const hiddenAssistants = activity.rows.length - assistantRows.length;
  const checklistText = model.checklist ? checklistSummaryText(model.checklist) : "";
  const empty = model.pendingCount === 0 && model.assistantRows.length === 0 && (!model.checklist || model.checklist.total === 0);

  return <div className="wb-inspector-peek">
    <InspectorHealthBanner health={health} />
    <InspectorShortcuts counts={health.badges} onTab={onTab} />
    {security}
    {reassurance ? <ReassuranceCard ready={reassurance.ready} members={reassurance.members} checkedAtLabel={reassurance.checkedAtLabel} /> : null}
    {empty && <section className="wb-peek-card wb-peek-card--empty">
      <h3>现在</h3>
      <p>现在没有要你马上处理的事。这里的空间和注意力都留给对话。</p>
      <div className="wb-peek-empty-actions">
        <button type="button" onClick={() => onTab("invite")}>邀请成员或助手</button>
        <button type="button" onClick={() => onTab("members")}>看看成员</button>
      </div>
    </section>}

    {model.pendingCount > 0 && <section className="wb-peek-card">
      <h3>等你拍板</h3>
      <strong>{model.pendingCount} 件加入申请</strong>
      {model.pendingNames.length > 0 && <p>{model.pendingNames.slice(0, 3).join("、")}{model.pendingCount > 3 ? ` 等 ${model.pendingCount} 位` : ""}</p>}
      <button type="button" onClick={() => onTab("members")}>去拍板</button>
    </section>}

    {assistantRows.length > 0 && <section className="wb-peek-card wb-peek-card--assistants">
      <h3>助手状态</h3>
      <div className="wb-peek-assistant-list">
        {assistantRows.map((row) => <AssistantPeekItem key={row.seatId} row={row}
          locked={activity.summariesLocked} onTab={onTab} onChecklist={onChecklist} />)}
      </div>
      {hiddenAssistants > 0 && <p>还有 {hiddenAssistants} 位助手。</p>}
    </section>}

    {model.checklist && model.checklist.total > 0 && <section className="wb-peek-card">
      <h3>核对清单</h3>
      <strong>{checklistText}</strong>
      {onChecklist && <button type="button" onClick={onChecklist}>打开核对清单</button>}
    </section>}

    <section className="wb-peek-card wb-peek-card--quiet">
      <h3>在线成员</h3>
      <p>{model.onlineMembers.length > 0
        ? `${model.onlineMembers.length} 位在线：${model.onlineMembers.slice(0, 3).join("、")}${model.onlineMembers.length > 3 ? " 等" : ""}`
        : "暂时没有看到在线成员。"}</p>
    </section>

    <section className="wb-peek-card wb-peek-card--quiet" aria-label="助手自主权分层">
      <h3>助手权限边界</h3>
      <p>{summarizeAutonomyMatrix().filter((row) => row.tier === "auto_quiet" || row.tier === "ask_first").map((row) => row.title).join("；")}。</p>
      <button type="button" onClick={() => onTab("rules")}>查看完整规则</button>
    </section>

    <nav className="wb-peek-manage" aria-label="完整管理">
      <span>完整管理</span>
      <div>
        {tabs.slice(0, 3).map(({ id, label }) => <button key={id} type="button" onClick={() => onTab(id)}>{label}</button>)}
      </div>
    </nav>
  </div>;
}

function InspectorSections({ tab, pending, counts, onTab, onSelect, security, children }: {
  tab: InspectorTab;
  pending: number;
  counts: TabCounts;
  onTab: (tab: InspectorTab) => void;
  onSelect: (tab: InspectorTab) => void;
  security: ReactNode;
  children: ReactNode;
}) {
  function onTabKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>, index: number) {
    const delta = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!delta && event.key !== "Home" && event.key !== "End") return;
    event.preventDefault();
    if (event.key === "Home" || event.key === "End") {
      onSelect(tabs[event.key === "Home" ? 0 : tabs.length - 1].id);
      return;
    }
    const next = tabs[(index + delta + tabs.length) % tabs.length].id;
    onTab(next);
    window.requestAnimationFrame(() => document.getElementById(`wb-inspector-tab-${next}`)?.focus({ preventScroll: true }));
  }

  const health = summarizeInspectorTabs({ pendingCount: pending, assistantRows: [], checklist: null, counts });

  return <>
    <nav className="wb-inspector__tabs" aria-label="房间信息" role="tablist">
      {tabs.map(({ id, label }, index) => (
        <button key={id} type="button" role="tab" id={`wb-inspector-tab-${id}`}
          aria-selected={tab === id} aria-controls="wb-inspector-panel" tabIndex={tab === id ? 0 : -1}
          onKeyDown={(event) => onTabKeyDown(event, index)} onClick={() => onTab(id)}>
          {label}
          {health.badges[id] !== undefined && <span className="wb-inspector__count">{health.badges[id]}</span>}
          {id === "members" && pending > 0 && <span className="sr-only">，{pending} 个加入申请</span>}
        </button>
      ))}
    </nav>
    <div key={tab} className="wb-inspector__body" role="tabpanel" tabIndex={0} id="wb-inspector-panel" aria-labelledby={`wb-inspector-tab-${tab}`}>
      {security}{children}
    </div>
  </>;
}

export function RoomInspector({ level, tab, pending, peek, encryption, children, onTab, onClose, onChecklist, onUnlock, reassurance, counts = {} }: {
  counts?: TabCounts;
  level: InspectorLevel;
  tab: InspectorTab;
  pending: number;
  peek: InspectorPeekModel;
  encryption?: EncryptionDetailsProps;
  children: ReactNode;
  onTab: (tab: InspectorTab) => void;
  onClose: () => void;
  onChecklist?: () => void;
  onUnlock?: () => void;
  reassurance?: { ready: boolean; members: readonly ReassuranceMember[]; checkedAtLabel?: string | null } | null;
}) {
  const width = useViewportWidth();
  const desktop = width >= 1024;
  const rootRef = useRef<HTMLElement | null>(null);
  const moveFocusToTab = useRef(false);
  useLayoutEffect(() => {
    if (level === "status") moveFocusToTab.current = false;
    if (level !== "focus" || !moveFocusToTab.current) return;
    moveFocusToTab.current = false;
    document.getElementById(`wb-inspector-tab-${tab}`)?.focus({ preventScroll: true });
  }, [level, tab]);
  const open = level !== "status";
  useRestoreFocus(desktop && open);

  useEffect(() => {
    if (!desktop || !open) return;
    const frame = window.requestAnimationFrame(() => {
      const inspector = rootRef.current;
      if (!inspector?.contains(document.activeElement)) {
        inspector?.querySelector<HTMLButtonElement>(".wb-inspector__close")?.focus({ preventScroll: true });
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [desktop, open]);

  useEffect(() => {
    if (!open) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing || event.keyCode === 229) return;
      if (event.defaultPrevented) return;
      const active = document.activeElement;
      if (!(active instanceof HTMLElement) || !active.closest(".wb-inspector, .wb-inspector-dialog")) return;
      event.preventDefault();
      onClose();
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [open, onClose]);

  if (level === "status") return null;

  const security = encryption && (level === "peek" || tab === "members" || tab === "invite" || tab === "activity")
    ? <InspectorEncryptionCard encryption={encryption} onUnlock={onUnlock} onShowDetails={() => onTab("rules")} />
    : null;
  const content = level === "peek" ? <PeekContent model={peek} security={security} onTab={selectTab} onChecklist={onChecklist} reassurance={reassurance} counts={counts} /> : <InspectorSections tab={tab} pending={pending} counts={counts} onTab={onTab} onSelect={selectTab} security={security}>
    {children}
  </InspectorSections>;
  function selectTab(next: InspectorTab) {
    if (level === "peek") moveFocusToTab.current = true;
    else document.getElementById(`wb-inspector-tab-${next}`)?.focus({ preventScroll: true });
    onTab(next);
  }
  const title = level === "peek" ? "现在" : "房间信息";

  if (desktop) {
    const closeLabel = level === "peek" ? "关闭现在概览" : "关闭房间信息";
    return <aside ref={rootRef} className={`wb-inspector wb-inspector--${level}`} aria-label={title}>
      <header className="wb-inspector-peek__head">
        <h2>{title}</h2>
        <IconButton className="wb-inspector__close" label={closeLabel} size="sm" onClick={onClose}><X size={15} /></IconButton>
      </header>
      {content}
    </aside>;
  }
  const Panel = width < 768 ? Sheet : Drawer;
  return <Panel open onClose={onClose} title={title} className={`wb-inspector-dialog wb-inspector-dialog--${level}`}>
    {content}
  </Panel>;
}
