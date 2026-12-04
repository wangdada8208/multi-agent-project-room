import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  Check,
  CheckCheck,
  ChevronDown,
  ChevronUp,
  CircleCheck,
  ClipboardCheck,
  ClipboardPlus,
  Clock3,
  Pencil,
  Trash2,
  X,
} from "lucide-react";
import { m } from "motion/react";
import type { RoomChecklistController } from "../../hooks/room/useRoomChecklist";
import {
  roomChecklistActionLabel,
  roomChecklistStatusLabel,
  sortRoomChecklistItems,
  type RoomChecklistItem,
  type RoomChecklistStatus,
} from "../../lib/domain/roomChecklist";
import { AvatarStack, MorphingSurface, SlidingNumber, SpringPresence, SPRING_GENTLE, SPRING_SNAPPY, WorkspaceMotion } from "../motion";
import { IconButton } from "../ui/IconButton";
import type { ActorKind } from "../../lib/domain/displayMessages";
import { ROOM_CHECKLIST_FOCUS_EVENT } from "./roomChecklistFocus";
import "./RoomChecklistCard.css";

const STATUS_ORDER = ["doing", "needs_review", "done"] as const satisfies readonly RoomChecklistStatus[];

function StatusIcon({ status }: { status: RoomChecklistStatus }) {
  if (status === "done") return <CircleCheck size={13} strokeWidth={2.1} />;
  if (status === "needs_review") return <CheckCheck size={13} strokeWidth={2.1} />;
  return <Clock3 size={13} strokeWidth={2.1} />;
}

function summaryText(items: readonly RoomChecklistItem[]): string {
  if (items.length === 0) return "聊天里交代的事，可以记在这里";
  const counts = new Map<RoomChecklistStatus, number>();
  for (const item of items) counts.set(item.status, (counts.get(item.status) ?? 0) + 1);
  return STATUS_ORDER
    .filter((status) => counts.get(status))
    .map((status) => `${counts.get(status)} ${roomChecklistStatusLabel[status]}`)
    .join(" · ");
}

function actorForAssignee(label: string, currentUserLabel: string): ActorKind {
  if (label === currentUserLabel) return "me";
  return /claude|codex|gemini|grok|devin|muse|ollama|助手/iu.test(label) ? "local" : "human";
}

function assigneeAvatars(items: readonly RoomChecklistItem[], currentUserLabel: string) {
  const seen = new Set<string>();
  const avatars: Array<{ id: string; actor: ActorKind; name: string; size: "sm" }> = [];
  for (const item of items) {
    const name = item.assigneeLabel.trim() || "我";
    if (seen.has(name)) continue;
    seen.add(name);
    avatars.push({ id: `assignee-${name}`, actor: actorForAssignee(name, currentUserLabel), name, size: "sm" });
    if (avatars.length >= 4) break;
  }
  return avatars;
}

function groupedItems(items: readonly RoomChecklistItem[]) {
  return STATUS_ORDER
    .map((status) => ({ status, items: items.filter((item) => item.status === status) }))
    .filter((group) => group.items.length > 0);
}

function ChecklistAdvanceButton({ item, onAdvance }: { item: RoomChecklistItem; onAdvance: () => void }) {
  const action = roomChecklistActionLabel(item.status);
  const checked = item.status === "done" ? "true" : item.status === "needs_review" ? "mixed" : "false";
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={checked}
      className={`wb-checklist-item__action wb-checklist-item__action--${item.status}`}
      aria-label={`${action}：${item.title}`}
      onClick={onAdvance}
    >
      <span className="wb-checklist-item__box" aria-hidden="true">
        <Check size={13} strokeWidth={3} />
      </span>
      <span className="wb-checklist-item__action-label">{action}</span>
    </button>
  );
}

export function RoomChecklistCard({ roomId, checklist, currentUserLabel, focusSignal = 0 }: {
  roomId: string;
  checklist: RoomChecklistController;
  currentUserLabel: string;
  focusSignal?: number;
}) {
  const bodyId = useId();
  const sectionRef = useRef<HTMLElement>(null);
  const manualInputRef = useRef<HTMLInputElement>(null);
  const editInputRef = useRef<HTMLInputElement>(null);
  const [openChoice, setOpenChoice] = useState<boolean | null>(null);
  const [manualOpen, setManualOpen] = useState(false);
  const [manualTitle, setManualTitle] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  useEffect(() => {
    setOpenChoice(null);
    setManualOpen(false);
    setManualTitle("");
    setEditingId(null);
    setEditingTitle("");
  }, [roomId]);

  useEffect(() => {
    if (manualOpen) manualInputRef.current?.focus();
  }, [manualOpen]);

  useEffect(() => {
    if (editingId) editInputRef.current?.focus();
  }, [editingId]);

  useEffect(() => {
    const onFocusItem = (event: Event) => {
      const detail = (event as CustomEvent<{ roomId?: string; itemId?: string }>).detail;
      if (detail?.roomId !== roomId) return;
      setOpenChoice(true);
      if (detail.itemId) setHighlightedId(detail.itemId);
      const element = sectionRef.current;
      if (element && typeof element.scrollIntoView === "function") {
        element.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      element?.focus({ preventScroll: true });
      if (detail.itemId) {
        window.setTimeout(() => setHighlightedId((current) => current === detail.itemId ? null : current), 2400);
      }
    };
    window.addEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onFocusItem);
    return () => window.removeEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onFocusItem);
  }, [roomId]);

  useEffect(() => {
    if (!focusSignal) return;
    setOpenChoice(true);
    const frame = window.requestAnimationFrame(() => {
      const element = sectionRef.current;
      if (!element) return;
      const reducedMotion = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (typeof element.scrollIntoView === "function") {
        element.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
      }
      element.focus({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [focusSignal]);

  const items = useMemo(() => checklist.state === "ready" ? sortRoomChecklistItems(checklist.items) : [], [checklist.state, checklist.items]);
  const open = openChoice ?? (items.length > 0 || manualOpen || editingId !== null);
  const doneCount = items.filter((item) => item.status === "done").length;
  const groups = useMemo(() => groupedItems(items), [items]);
  const avatars = useMemo(() => assigneeAvatars(items, currentUserLabel), [items, currentUserLabel]);

  if (checklist.state === "unavailable" || checklist.state === "loading") return null;

  if (checklist.state === "locked") {
    return <section ref={sectionRef} tabIndex={-1} className="wb-checklist-card wb-checklist-card--quiet" aria-label="核对清单">
      <div className="wb-checklist-card__head">
        <div className="wb-checklist-card__summary wb-checklist-card__summary--static">
          <ClipboardCheck size={16} strokeWidth={1.9} />
          <span className="wb-checklist-card__title-wrap">
            <strong>核对清单</strong>
            <small>解锁后可见</small>
          </span>
        </div>
      </div>
    </section>;
  }

  const startManual = () => {
    setManualOpen(true);
    setOpenChoice(true);
  };

  const saveManual = () => {
    const item = checklist.addItem({ title: manualTitle, assigneeLabel: currentUserLabel });
    if (!item) return;
    setManualTitle("");
    setManualOpen(false);
    setOpenChoice(true);
  };

  const startEdit = (item: RoomChecklistItem) => {
    setEditingId(item.id);
    setEditingTitle(item.title);
    setOpenChoice(true);
  };

  const saveEdit = (id: string) => {
    if (!checklist.renameItem(id, editingTitle)) return;
    setEditingId(null);
    setEditingTitle("");
  };

  const summary = summaryText(items);

  return (
    <WorkspaceMotion>
      <m.section
        ref={sectionRef}
        layout
        transition={SPRING_GENTLE}
        animate={{ borderRadius: open ? 18 : 999 }}
        tabIndex={-1}
        className={`wb-checklist-card${open ? " wb-checklist-card--open" : " wb-checklist-card--closed"}`}
        aria-label="核对清单"
      >
        <div className="wb-checklist-card__head">
          <button type="button" className="wb-checklist-card__summary" aria-expanded={open} aria-controls={bodyId}
            onClick={() => setOpenChoice(!open)}>
            <span className="wb-checklist-card__mark" aria-hidden="true"><ClipboardCheck size={15} strokeWidth={2} /></span>
            <span className="wb-checklist-card__title-wrap">
              <strong>核对清单</strong>
              <small>{summary}{checklist.sharedAvailable ? " · 同房共见" : " · 仅本机"}</small>
            </span>
            <span className="wb-checklist-card__count" aria-label={`已完成 ${doneCount} 项，共 ${items.length} 项`}>
              <SlidingNumber value={doneCount} /><span className="wb-checklist-card__count-sep">/</span><SlidingNumber value={items.length} />
            </span>
            {avatars.length > 0 && <AvatarStack avatars={avatars} max={3} label="待办负责人" />}
            {open ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          </button>
          <button type="button" className="wb-checklist-card__add" onClick={startManual}>
            <ClipboardPlus size={14} strokeWidth={2} />
            <span>记一笔</span>
          </button>
        </div>

        <SpringPresence initial={false}>
          {open && <MorphingSurface className="wb-checklist-card__body" id={bodyId} key="checklist-body"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={SPRING_SNAPPY}>
            {(checklist.legacyCount > 0 || checklist.syncState === "failed") && (
              <div className="wb-checklist-card__sync" role={checklist.syncState === "failed" ? "alert" : "note"}>
                {checklist.legacyCount > 0 ? (
                  <>
                    <span>{checklist.legacyCount} 条旧待办只在这台设备上。</span>
                    <button type="button" className="wb-checklist-card__primary" disabled={checklist.syncState === "syncing"}
                      onClick={() => void checklist.syncLegacyItems()}>
                      {checklist.syncState === "syncing" ? "同步中…" : "同步到房间"}
                    </button>
                  </>
                ) : <span>{checklist.syncBlockReason ?? "房间同步暂时没有成功。"}</span>}
                {checklist.syncState === "failed" && <button type="button" className="wb-checklist-card__secondary" onClick={checklist.retrySync}>
                  {checklist.syncBlockReason ? "重新核对" : "重试"}
                </button>}
              </div>
            )}

            {manualOpen && (
              <form className="wb-checklist-card__editor" onSubmit={(event) => { event.preventDefault(); saveManual(); }}>
                <input ref={manualInputRef} value={manualTitle} maxLength={96} aria-label="新待办内容"
                  placeholder="要写哪件事？" onChange={(event) => setManualTitle(event.currentTarget.value)} />
                <button type="submit" className="wb-checklist-card__primary" disabled={!manualTitle.trim()}><Check size={14} />记下</button>
                <button type="button" className="wb-checklist-card__secondary" onClick={() => { setManualOpen(false); setManualTitle(""); }}>
                  <X size={14} />取消
                </button>
              </form>
            )}

            {items.length === 0 && !manualOpen && <p className="wb-checklist-card__empty">
              还没有待办。点「记一笔」，或在一条消息的操作里点「记为待办」。
            </p>}

            {groups.length > 0 && <div className="wb-checklist-card__groups">
              {groups.map((group) => (
                <section className="wb-checklist-group" key={group.status} aria-label={roomChecklistStatusLabel[group.status]}>
                  <h3 className={`wb-checklist-group__title wb-checklist-group__title--${group.status}`}>
                    <StatusIcon status={group.status} />
                    <span>{roomChecklistStatusLabel[group.status]}</span>
                    <small>{group.items.length}</small>
                  </h3>
                  <ul className="wb-checklist-card__list">
                    {group.items.map((item) => {
                      const editing = editingId === item.id;
                      return <li key={item.id} className={`wb-checklist-item wb-checklist-item--${item.status}${highlightedId === item.id ? " wb-checklist-item--highlighted" : ""}`} data-checklist-item-id={item.id}>
                        {editing ? (
                          <form className="wb-checklist-card__editor wb-checklist-card__editor--row" onSubmit={(event) => { event.preventDefault(); saveEdit(item.id); }}>
                            <input ref={editInputRef} value={editingTitle} maxLength={96} aria-label="编辑待办内容"
                              onChange={(event) => setEditingTitle(event.currentTarget.value)} />
                            <button type="submit" className="wb-checklist-card__primary" disabled={!editingTitle.trim()}><Check size={14} />保存</button>
                            <button type="button" className="wb-checklist-card__secondary" onClick={() => setEditingId(null)}><X size={14} />取消</button>
                          </form>
                        ) : (
                          <>
                            <ChecklistAdvanceButton item={item} onAdvance={() => checklist.advanceItem(item.id)} />
                            <div className="wb-checklist-item__main">
                              <strong>{item.title}</strong>
                              <small>交给 {item.assigneeLabel}{item.origin === "local" ? " · 仅本机" : ""}</small>
                            </div>
                            <div className="wb-checklist-item__tools">
                              <IconButton label={`编辑这条待办：${item.title}`} size="sm" onClick={() => startEdit(item)}><Pencil size={14} /></IconButton>
                              <IconButton label={`删除这条待办：${item.title}`} size="sm" onClick={() => checklist.removeItem(item.id)}><Trash2 size={14} /></IconButton>
                            </div>
                          </>
                        )}
                      </li>;
                    })}
                  </ul>
                </section>
              ))}
            </div>}

            {checklist.persistenceFailed && <p className="wb-checklist-card__save-error" role="alert">
              这台浏览器暂时无法保存，刷新后可能看不到最新改动。
            </p>}
          </MorphingSurface>}
        </SpringPresence>
      </m.section>
    </WorkspaceMotion>
  );
}
