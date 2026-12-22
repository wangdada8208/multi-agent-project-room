import { AtSign, Info, Pause, Play, Trash2, X } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  countRoomMembersByRole,
  sortDrawerAssistants,
  sortDrawerHumans,
} from "../../lib/domain/roomHeaderTrust";
import type { SeatWorkState } from "../../lib/seatWorkStates";
import { Avatar } from "../ui/Avatar";
import { IconButton } from "../ui/IconButton";
import { Tag } from "../ui/Tag";
import { renderBodyPortal } from "./roomOverlayPortal";
import "./RoomMembersDrawer.css";

/**
 * 房间成员与助手抽屉（Wave 184C · 对标 Slack 成员列表 + Linear 极简面板）。
 * 只讲白话：真人成员在线/离线、助手空闲/干活/等验收/已暂停；
 * 不出现加密协议名、地址或内部状态词。纯展示组件，数据由 RoomPage 映射。
 */
export interface RoomDrawerHuman {
  id: string;
  name: string;
  /** 房主 / 协作者 / 观察者；未知时不显示。 */
  roleLabel?: string;
  isOwner?: boolean;
  isMe?: boolean;
  online: boolean;
}

export interface RoomDrawerAssistant {
  id: string;
  name: string;
  origin: "cloud" | "local";
  originLabel: string;
  workState: SeatWorkState;
  paused: boolean;
  /** 还没进入加密房间时为 true。 */
  pending?: boolean;
  activitySummary?: string;
  activityLocked?: boolean;
  loopGuardPaused?: boolean;
  editable: boolean;
}

export type AssistantWorkTone = "ok" | "warn" | "neutral" | "paused";

export function assistantWorkLabel(workState: SeatWorkState, paused: boolean): string {
  if (paused) return "已暂停";
  switch (workState) {
    case "working": return "正在干活";
    case "blocked": return "等你拍板";
    case "needs_review": return "等你验收";
    case "idle": return "空闲";
    default: return "空闲";
  }
}

export function assistantWorkHint(workState: SeatWorkState, paused: boolean): string {
  if (paused) return "已经停下，不会再发言；点恢复后才会继续。";
  switch (workState) {
    case "working": return "正在处理你交代的事，好了会回到房间。";
    case "blocked": return "遇到需要你决定的事，先停在这里等你。";
    case "needs_review": return "已经交回结果，等你看一眼验收。";
    case "idle": return "现在没在忙，点名后就会回应。";
    default: return "现在没在忙，点名后就会回应。";
  }
}

export function assistantWorkTone(workState: SeatWorkState, paused: boolean): AssistantWorkTone {
  if (paused) return "paused";
  if (workState === "needs_review") return "ok";
  if (workState === "blocked") return "warn";
  return "neutral";
}

/** 点名时填进输入框的文字：@名字 + 一个空格。空白名字退回「助手」。 */
export function mentionText(name: string): string {
  const trimmed = name.trim().replace(/\s+/gu, " ");
  return `@${trimmed || "助手"} `;
}

/** 暂停或还没入房的助手点名没有意义，直接不让点。 */
export function canMentionAssistant(assistant: Pick<RoomDrawerAssistant, "paused" | "pending">): boolean {
  return !assistant.paused && !assistant.pending;
}

export interface RoomMembersSummary {
  humans: number;
  assistants: number;
  working: number;
  needsAttention: number;
  paused: number;
}

export function roomMembersSummary(humans: readonly RoomDrawerHuman[], assistants: readonly RoomDrawerAssistant[]): RoomMembersSummary {
  return {
    humans: humans.length,
    assistants: assistants.length,
    working: assistants.filter((a) => !a.paused && a.workState === "working").length,
    needsAttention: assistants.filter((a) => !a.paused && (a.workState === "blocked" || a.workState === "needs_review")).length,
    paused: assistants.filter((a) => a.paused).length,
  };
}

const DRAWER_EXIT_MS = 350;

export function RoomMembersDrawer({ open, humans, assistants, busyAssistantId = null, error = "", onClose, onMention, onTogglePause, onRemove }: {
  open: boolean;
  humans: readonly RoomDrawerHuman[];
  assistants: readonly RoomDrawerAssistant[];
  busyAssistantId?: string | null;
  error?: string;
  onClose: () => void;
  onMention?: (text: string) => void;
  onTogglePause?: (assistant: RoomDrawerAssistant) => void;
  onRemove?: (assistant: RoomDrawerAssistant) => void;
}) {
  const headingId = useId();
  const panelRef = useRef<HTMLElement | null>(null);
  const [rendered, setRendered] = useState(open);
  if (open && !rendered) setRendered(true);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const roleCounts = useMemo(() => countRoomMembersByRole(humans, assistants), [humans, assistants]);
  const orderedHumans = useMemo(() => sortDrawerHumans(humans), [humans]);
  const orderedAssistants = useMemo(() => sortDrawerAssistants(assistants), [assistants]);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return undefined;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setExpandedId(null);
    setConfirmingId(null);
    document.body.style.overflow = "hidden";
    const frame = requestAnimationFrame(() => panelRef.current?.querySelector<HTMLButtonElement>('[aria-label="关闭成员列表"]')?.focus({ preventScroll: true }));
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.keyCode === 229) return;
      if (event.key === "Escape" && !event.isComposing) {
        event.preventDefault();
        onCloseRef.current();
      }
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      cancelAnimationFrame(frame);
      document.body.style.overflow = "";
      document.removeEventListener("keydown", onKeyDown, true);
      const restoreTarget = document.querySelector<HTMLButtonElement>('button[aria-label="打开成员"]')
        ?? (opener && opener.isConnected ? opener : null)
        ?? document.querySelector<HTMLButtonElement>('button[aria-label="更多房间功能"]');
      restoreTarget?.focus({ preventScroll: true });
    };
  }, [open]);

  useEffect(() => {
    if (open || !rendered) return undefined;
    if (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
      setRendered(false);
      return undefined;
    }
    const timer = window.setTimeout(() => setRendered(false), DRAWER_EXIT_MS);
    return () => window.clearTimeout(timer);
  }, [open, rendered]);

  if (!rendered) return null;

  const state = open ? "open" : "closed";
  const summary = roomMembersSummary(humans, assistants);
  const summaryText = `${summary.humans} 位真人 · ${summary.assistants} 位助手`
    + (summary.working > 0 ? ` · ${summary.working} 位正在干活` : "")
    + (summary.needsAttention > 0 ? ` · ${summary.needsAttention} 件等你处理` : "");

  return renderBodyPortal(<div className="wb-members-drawer__overlay" data-state={state} data-testid="room-members-overlay" onPointerDown={(event) => { if (event.target === event.currentTarget && open) onClose(); }}>
    <section className="wb-members-drawer" data-state={state} role="dialog" aria-modal="true" aria-labelledby={headingId} ref={panelRef} onAnimationEnd={(event) => { if (event.target === event.currentTarget && !open) setRendered(false); }}>
      <div className="wb-members-drawer__header">
        <div className="wb-members-drawer__head-copy"><h2 id={headingId}>房间成员与助手</h2><p className="wb-members-drawer__summary" aria-live="polite">{summaryText}</p><DrawerSummaryPills counts={roleCounts} /></div>
        <IconButton label="关闭成员列表" className="wb-members-drawer__close" onClick={onClose}><X size={17} aria-hidden="true" /></IconButton>
      </div>
      <div className="wb-members-drawer__body">
        {error && <p className="wb-members-drawer__error" role="alert">{error}</p>}
        <section aria-label="真人成员">
          <h3>真人成员 <span>{humans.length}</span></h3>
          {orderedHumans.length === 0 && <p className="wb-members-drawer__empty">暂无成员信息</p>}
          {orderedHumans.map((human) => <DrawerHumanRow key={human.id} human={human} />)}
        </section>
        <section aria-label="房间助手">
          <h3>房间助手 <span>{assistants.length}</span></h3>
          {orderedAssistants.length === 0 && <p className="wb-members-drawer__empty">还没有助手，邀请后会在这里显示。</p>}
          {orderedAssistants.map((assistant) => {
            const label = assistantWorkLabel(assistant.workState, assistant.paused);
            const tone = assistantWorkTone(assistant.workState, assistant.paused);
            const expanded = expandedId === assistant.id;
            const confirming = confirmingId === assistant.id;
            const busy = busyAssistantId === assistant.id;
            const mentionable = canMentionAssistant(assistant) && Boolean(onMention);
            const activityText = assistant.activityLocked
              ? "解锁后查看最近摘要"
              : assistant.activitySummary ?? "还没有看到回复";
            return (
              <article className="wb-members-drawer__row wb-members-drawer__row--assistant" key={assistant.id}
                data-work-state={assistant.workState} data-paused={assistant.paused ? "true" : undefined}>
                <Avatar actor={assistant.origin} name={assistant.name} size="sm"
                  presence={assistant.paused ? "paused" : assistant.pending ? "pending" : undefined} />
                <div className="wb-members-drawer__info">
                  <strong title={assistant.name}>
                    {assistant.name}
                    <span className={`wb-members-drawer__status wb-members-drawer__status--${tone}`}
                      data-status-label={label}>{label}</span>
                  </strong>
                  <small>{assistant.originLabel}{assistant.pending ? " · 待入房" : ""}</small>
                  <small className="wb-members-drawer__activity">最近：{activityText}</small>
                  {expanded && (
                    <p className="wb-members-drawer__detail" id={`wb-members-detail-${assistant.id}`}>
                      {assistantWorkHint(assistant.workState, assistant.paused)}
                      {assistant.loopGuardPaused ? " 这位助手刚才连续接话太多，已自动停下，你发消息后会恢复。" : ""}
                    </p>
                  )}
                  {confirming ? (
                    <div className="wb-members-drawer__confirm" role="group" aria-label={`确认移出 ${assistant.name}`}>
                      <span>移出后，{assistant.name} 就不能再看新消息了。</span>
                      <span className="wb-members-drawer__confirm-actions">
                        <button type="button" className="wb-members-drawer__action wb-members-drawer__action--danger"
                          disabled={busy} onClick={() => { onRemove?.(assistant); setConfirmingId(null); }}>
                          {busy ? "移出中…" : "移出房间"}
                        </button>
                        <button type="button" className="wb-members-drawer__action"
                          onClick={() => setConfirmingId(null)}>留下</button>
                      </span>
                    </div>
                  ) : (
                    <div className="wb-members-drawer__actions">
                      <button type="button" className="wb-members-drawer__action"
                        disabled={!mentionable} aria-disabled={!mentionable}
                        title={assistant.paused ? "已暂停，先恢复再点名" : assistant.pending ? "还没进入房间" : undefined}
                        aria-label={`点名 ${assistant.name}`}
                        onClick={() => onMention?.(mentionText(assistant.name))}>
                        <AtSign size={14} aria-hidden="true" />点名
                      </button>
                      <button type="button" className="wb-members-drawer__action"
                        aria-expanded={expanded}
                        aria-controls={`wb-members-detail-${assistant.id}`}
                        aria-label={expanded ? `收起 ${assistant.name} 的说明` : `查看 ${assistant.name} 的说明`}
                        onClick={() => setExpandedId(expanded ? null : assistant.id)}>
                        <Info size={14} aria-hidden="true" />查看说明
                      </button>
                      {assistant.editable && onTogglePause && (
                        <button type="button" className="wb-members-drawer__action" disabled={busy}
                          aria-label={assistant.paused ? `恢复 ${assistant.name}` : `暂停 ${assistant.name}`}
                          onClick={() => onTogglePause(assistant)}>
                          {assistant.paused ? <Play size={14} aria-hidden="true" /> : <Pause size={14} aria-hidden="true" />}
                          {busy ? "更新中…" : assistant.paused ? "恢复" : "暂停"}
                        </button>
                      )}
                      {assistant.editable && onRemove && (
                        <button type="button" className="wb-members-drawer__action wb-members-drawer__action--danger" disabled={busy}
                          aria-label={`移出 ${assistant.name}`}
                          onClick={() => setConfirmingId(assistant.id)}>
                          <Trash2 size={14} aria-hidden="true" />移出
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </article>
            );
          })}
        </section>
      </div>
      <p className="wb-members-drawer__foot">只有这里列出的成员和已批准的助手能看到房间里的消息。</p>
    </section>
  </div>);
}

function DrawerSummaryPills({ counts }: { counts: ReturnType<typeof countRoomMembersByRole> }) {
  if (!(counts.onlineHumans > 0 || counts.needsAttention > 0 || counts.pendingEntry > 0 || counts.paused > 0)) {
    return null;
  }
  return (
    <div className="wb-members-drawer__pills" aria-hidden="true">
      {counts.onlineHumans > 0 && <span className="wb-members-drawer__pill wb-members-drawer__pill--jade">{counts.onlineHumans} 人在线</span>}
      {counts.needsAttention > 0 && <span className="wb-members-drawer__pill wb-members-drawer__pill--amber">{counts.needsAttention} 件待处理</span>}
      {counts.pendingEntry > 0 && <span className="wb-members-drawer__pill">{counts.pendingEntry} 位待入房</span>}
      {counts.paused > 0 && <span className="wb-members-drawer__pill wb-members-drawer__pill--muted">{counts.paused} 位已暂停</span>}
    </div>
  );
}

function DrawerHumanRow({ human }: { human: RoomDrawerHuman }) {
  return (
    <article className="wb-members-drawer__row">
      <Avatar actor={human.isMe ? "me" : "human"} name={human.name} size="sm"
        presence={human.online || human.isMe ? "online" : undefined} />
      <div className="wb-members-drawer__info">
        <strong title={human.name}>
          {human.name}
          {human.isOwner && <Tag tone="owner">房主</Tag>}
          {human.isMe && <small className="wb-members-drawer__me">你</small>}
        </strong>
        <small>
          <i className={`wb-members-drawer__presence wb-members-drawer__presence--${human.online || human.isMe ? "online" : "offline"}`} aria-hidden="true" />
          {human.online || human.isMe ? "在线" : "离线"}
          {human.roleLabel ? ` · ${human.roleLabel}` : ""}
        </small>
      </div>
    </article>
  );
}
