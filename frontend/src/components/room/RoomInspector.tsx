import type { ReactNode } from "react";
import { X } from "lucide-react";
import { useViewportWidth } from "../../hooks/useViewportWidth";
import {
  assistantWorkStateLabel,
  checklistSummaryText,
  type AssistantStatusRow,
  type ChecklistSummary,
  type InspectorFocusTab,
  type InspectorLevel,
} from "../../lib/domain/streamItems";
import { Drawer } from "../ui/Drawer";
import { IconButton } from "../ui/IconButton";
import { Sheet } from "../ui/Sheet";

const tabs = [
  { id: "members", label: "成员" }, { id: "invite", label: "邀请" },
  { id: "rules", label: "规则" }, { id: "activity", label: "动态" },
] as const;
export type InspectorTab = (typeof tabs)[number]["id"];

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
  return <button type="button" className="wb-inspector-status-pill" onClick={onOpen}
    aria-label={`${text}，打开现在概览`}>
    <span className="wb-inspector-status-pill__mark" aria-hidden="true" />
    <span>{text}</span>
  </button>;
}

function PeekContent({ model, onTab, onChecklist }: {
  model: InspectorPeekModel;
  onTab: (tab: InspectorTab) => void;
  onChecklist?: () => void;
}) {
  const assistantRows = model.assistantRows.slice(0, 3);
  const hiddenAssistants = model.assistantRows.length - assistantRows.length;
  const checklistText = model.checklist ? checklistSummaryText(model.checklist) : "";
  const empty = model.pendingCount === 0 && model.assistantRows.length === 0 && (!model.checklist || model.checklist.total === 0);

  return <div className="wb-inspector-peek">
    {empty && <section className="wb-peek-card wb-peek-card--empty">
      <h3>现在</h3>
      <p>现在没有要你马上处理的事。这里的空间和注意力都留给对话。</p>
    </section>}

    {model.pendingCount > 0 && <section className="wb-peek-card">
      <h3>等你拍板</h3>
      <strong>{model.pendingCount} 件加入申请</strong>
      {model.pendingNames.length > 0 && <p>{model.pendingNames.slice(0, 3).join("、")}{model.pendingCount > 3 ? ` 等 ${model.pendingCount} 位` : ""}</p>}
      <button type="button" onClick={() => onTab("members")}>去拍板</button>
    </section>}

    {assistantRows.length > 0 && <section className="wb-peek-card">
      <h3>助手状态</h3>
      <div className="wb-peek-assistant-list">
        {assistantRows.map((row) => {
          const stateLabel = assistantWorkStateLabel[row.workState];
          const review = row.workState === "needs_review";
          return <button key={row.seatId} type="button" className={`wb-peek-assistant wb-peek-assistant--${row.workState}`}
            onClick={() => review && onChecklist ? onChecklist() : onTab("members")}
            aria-label={`${row.label} ${stateLabel}，${review ? "去看验收" : "查看成员"}`}>
            <span className="wb-peek-assistant__mark" aria-hidden="true" />
            <span className="wb-peek-assistant__name">{row.label}</span>
            <span className="wb-peek-assistant__state">{stateLabel}</span>
          </button>;
        })}
      </div>
      {hiddenAssistants > 0 && <p>还有 {hiddenAssistants} 位助手。</p>}
    </section>}

    {model.checklist && model.checklist.total > 0 && <section className="wb-peek-card">
      <h3>验收清单</h3>
      <strong>{checklistText}</strong>
      {onChecklist && <button type="button" onClick={onChecklist}>打开验收清单</button>}
    </section>}

    <section className="wb-peek-card wb-peek-card--quiet">
      <h3>在线成员</h3>
      <p>{model.onlineMembers.length > 0
        ? `${model.onlineMembers.length} 位在线：${model.onlineMembers.slice(0, 3).join("、")}${model.onlineMembers.length > 3 ? " 等" : ""}`
        : "暂时没有看到在线成员。"}</p>
    </section>

    <nav className="wb-peek-manage" aria-label="完整管理">
      <span>完整管理</span>
      <div>
        {tabs.map(({ id, label }) => <button key={id} type="button" onClick={() => onTab(id)}>{label}</button>)}
      </div>
    </nav>
  </div>;
}

export function RoomInspector({ level, tab, pending, peek, children, onTab, onClose, onChecklist }: {
  level: InspectorLevel;
  tab: InspectorFocusTab;
  pending: number;
  peek: InspectorPeekModel;
  children: ReactNode;
  onTab: (tab: InspectorTab) => void;
  onClose: () => void;
  onChecklist?: () => void;
}) {
  const width = useViewportWidth();
  if (level === "status") return null;

  const focusContent = <>
    <nav className="wb-inspector__tabs" aria-label="房间信息">
      {tabs.map(({ id, label }) => (
        <button key={id} type="button" aria-pressed={tab === id} onClick={() => onTab(id)}>
          {label}{id === "members" && pending > 0 && <span className="workbench-count">{pending}</span>}
        </button>
      ))}
    </nav>
    <div className="wb-inspector__body">{children}</div>
  </>;
  const content = level === "peek" ? <PeekContent model={peek} onTab={onTab} onChecklist={onChecklist} /> : focusContent;
  const title = level === "peek" ? "现在" : "房间信息";

  if (width >= 1024) {
    return <aside className={`wb-inspector wb-inspector--${level}`} aria-label={title}>
      {level === "peek" && <header className="wb-inspector-peek__head">
        <h2>{title}</h2>
        <IconButton label="关闭现在概览" size="sm" onClick={onClose}><X size={15} /></IconButton>
      </header>}
      {content}
    </aside>;
  }
  const Panel = width < 768 ? Sheet : Drawer;
  return <Panel open onClose={onClose} title={title} className={`wb-inspector-dialog wb-inspector-dialog--${level}`}>
    {content}
  </Panel>;
}
