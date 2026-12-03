import { useEffect, useId, useRef, useState } from "react";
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
import type { RoomChecklistController } from "../../hooks/room/useRoomChecklist";
import {
  roomChecklistActionLabel,
  roomChecklistStatusLabel,
  sortRoomChecklistItems,
  type RoomChecklistItem,
  type RoomChecklistStatus,
} from "../../lib/domain/roomChecklist";
import { IconButton } from "../ui/IconButton";
import { ROOM_CHECKLIST_FOCUS_EVENT } from "./roomChecklistFocus";
import "./RoomChecklistCard.css";

function StatusIcon({ status }: { status: RoomChecklistStatus }) {
  if (status === "done") return <CircleCheck size={13} strokeWidth={2.1} />;
  if (status === "needs_review") return <CheckCheck size={13} strokeWidth={2.1} />;
  return <Clock3 size={13} strokeWidth={2.1} />;
}

function summaryText(items: readonly RoomChecklistItem[]): string {
  if (items.length === 0) return "聊天里交代的事，可以记在这里";
  const counts = new Map<RoomChecklistStatus, number>();
  for (const item of items) counts.set(item.status, (counts.get(item.status) ?? 0) + 1);
  return (["doing", "needs_review", "done"] as const)
    .filter((status) => counts.get(status))
    .map((status) => `${counts.get(status)} ${roomChecklistStatusLabel[status]}`)
    .join(" · ");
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

  const items = sortRoomChecklistItems(checklist.items);
  const open = openChoice ?? (items.length > 0 || manualOpen || editingId !== null);

  const startManual = () => {
    setManualOpen(true);
    setOpenChoice(true);
  };

  const saveManual = () => {
    const item = checklist.addItem({ title: manualTitle, assigneeLabel: currentUserLabel });
    if (!item) return;
    setManualTitle("");
    setManualOpen(false);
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

  return <section ref={sectionRef} tabIndex={-1} className="wb-checklist-card" aria-label="核对清单">
    <div className="wb-checklist-card__head">
      <button type="button" className="wb-checklist-card__summary" aria-expanded={open} aria-controls={bodyId}
        onClick={() => setOpenChoice(!open)}>
        <ClipboardCheck size={16} strokeWidth={1.9} />
        <span className="wb-checklist-card__title-wrap">
          <strong>核对清单</strong>
          <small>{summaryText(items)}{checklist.sharedAvailable ? " · 同房共见" : " · 仅本机"}</small>
        </span>
        {open ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
      </button>
      <button type="button" className="wb-checklist-card__add" onClick={startManual}>
        <ClipboardPlus size={14} strokeWidth={2} />
        <span>记一笔</span>
      </button>
    </div>

    {open && <div className="wb-checklist-card__body" id={bodyId}>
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

      {items.length > 0 && <ul className="wb-checklist-card__list">
        {items.map((item) => {
          const editing = editingId === item.id;
          const action = roomChecklistActionLabel(item.status);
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
                <div className="wb-checklist-item__main">
                  <span className={`wb-checklist-status wb-checklist-status--${item.status}`}>
                    <StatusIcon status={item.status} />{roomChecklistStatusLabel[item.status]}
                  </span>
                  <strong>{item.title}</strong>
                  <small>交给 {item.assigneeLabel}{item.origin === "local" ? " · 仅本机" : ""}</small>
                </div>
                <div className="wb-checklist-item__actions">
                  <button type="button" className="wb-checklist-item__action" aria-label={`${action}：${item.title}`}
                    onClick={() => checklist.advanceItem(item.id)}>{action}</button>
                  <IconButton label={`编辑这条待办：${item.title}`} size="sm" onClick={() => startEdit(item)}><Pencil size={14} /></IconButton>
                  <IconButton label={`删除这条待办：${item.title}`} size="sm" onClick={() => checklist.removeItem(item.id)}><Trash2 size={14} /></IconButton>
                </div>
              </>
            )}
          </li>;
        })}
      </ul>}

      {checklist.persistenceFailed && <p className="wb-checklist-card__save-error" role="alert">
        这台浏览器暂时无法保存，刷新后可能看不到最新改动。
      </p>}
    </div>}
  </section>;
}
