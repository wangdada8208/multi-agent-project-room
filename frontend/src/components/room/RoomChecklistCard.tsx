import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Check, Pencil, Trash2, X } from "lucide-react";
import { Avatar, type AvatarProps } from "../ui/Avatar";
import { PaperIcon } from "../ui/PaperIcon";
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
import { computeChecklistProgress } from "../../domain/roomStreamAndCreationUx";
import "./RoomChecklistCard.css";

const statuses = ["doing", "needs_review", "done"] satisfies RoomChecklistStatus[];

export function useRoomChecklistEditorState(roomId: string) {
  const [manualOpen, setManualOpen] = useState(false);
  const [manualTitle, setManualTitle] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");

  useEffect(() => {
    setManualOpen(false);
    setManualTitle("");
    setEditingId(null);
    setEditingTitle("");
  }, [roomId]);

  return useMemo(() => ({
    manualOpen,
    setManualOpen,
    manualTitle,
    setManualTitle,
    editingId,
    setEditingId,
    editingTitle,
    setEditingTitle,
  }), [manualOpen, manualTitle, editingId, editingTitle]);
}

export function RoomChecklistCard({ roomId, checklist, currentUserLabel, editor, onOpen, onClose, assignees = [] }: {
  roomId: string;
  checklist: RoomChecklistController;
  currentUserLabel: string;
  editor: ReturnType<typeof useRoomChecklistEditorState>;
  onOpen?: () => void;
  onClose?: () => void;
  assignees?: readonly AvatarProps[];
}) {
  const sectionRef = useRef<HTMLElement>(null);
  const manualInputRef = useRef<HTMLInputElement>(null);
  const editInputRef = useRef<HTMLInputElement>(null);
  const {
    manualOpen,
    setManualOpen,
    manualTitle,
    setManualTitle,
    editingId,
    setEditingId,
    editingTitle,
    setEditingTitle,
  } = editor;
  const [highlightedId, setHighlightedId] = useState<string | null>(null);
  const imeEnterRef = useRef(false);

  const noteImeEnter = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key !== "Enter") return;
    if (!event.nativeEvent.isComposing && event.nativeEvent.keyCode !== 229) {
      imeEnterRef.current = false;
      return;
    }
    imeEnterRef.current = true;
    window.setTimeout(() => {
      imeEnterRef.current = false;
    }, 0);
  };

  const ignoreImeEnterSubmit = () => {
    const ignore = imeEnterRef.current;
    imeEnterRef.current = false;
    return ignore;
  };

  useEffect(() => {
    if (manualOpen) manualInputRef.current?.focus();
  }, [manualOpen]);

  useEffect(() => {
    if (editingId) editInputRef.current?.focus();
  }, [editingId]);

  useEffect(() => {
    let frame = 0;
    let clearHighlight = 0;
    const onFocusItem = (event: Event) => {
      if (!(event instanceof CustomEvent) || event.detail?.roomId !== roomId) return;
      const itemId = typeof event.detail.itemId === "string" ? event.detail.itemId : null;
      onOpen?.();
      setHighlightedId(itemId);
      window.cancelAnimationFrame(frame);
      window.clearTimeout(clearHighlight);
      frame = window.requestAnimationFrame(() => {
        const element = sectionRef.current;
        const item = Array.from(element?.querySelectorAll<HTMLElement>("[data-checklist-item-id]") ?? [])
          .find((row) => row.dataset.checklistItemId === itemId);
        const group = item?.closest("details");
        if (group) group.open = true;
        (item ?? element)?.scrollIntoView?.({ block: "nearest" });
        element?.focus({ preventScroll: true });
      });
      clearHighlight = window.setTimeout(() => setHighlightedId(null), 2400);
    };
    window.addEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onFocusItem);
    return () => {
      window.removeEventListener(ROOM_CHECKLIST_FOCUS_EVENT, onFocusItem);
      window.cancelAnimationFrame(frame);
      window.clearTimeout(clearHighlight);
    };
  }, [roomId, onOpen]);

  if (checklist.state === "unavailable" || checklist.state === "loading") return null;

  const items = checklist.state === "ready" ? sortRoomChecklistItems(checklist.items) : [];
  const done = items.filter((item) => item.status === "done").length;
  const completionPercent = items.length === 0 ? 0 : Math.round((done / items.length) * 100);
  const progress = computeChecklistProgress(items);
  const locked = checklist.state === "locked";

  const startManual = () => {
    setManualOpen(true);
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
  };

  const saveEdit = (id: string) => {
    if (!checklist.renameItem(id, editingTitle)) return;
    setEditingId(null);
    setEditingTitle("");
  };

  return <section ref={sectionRef} tabIndex={-1} className="wb-checklist-card" aria-label="核对清单">
    <header className="wb-checklist-card__head" data-complete={progress.isComplete ? "true" : undefined} data-progress-summary={progress.label}>
      <h2>核对清单</h2>
      {!locked && <span className="wb-checklist-card__count">{items.length === 0 ? "0 项" : `${done}/${items.length} · ${completionPercent}%`}</span>}
      {onClose && <IconButton label="关闭清单" onClick={onClose}><PaperIcon name="close" size={15} /></IconButton>}
      {!locked && <progress aria-label="清单完成进度" value={done} max={Math.max(1, items.length)} />}
    </header>
    {locked ? <p className="wb-checklist-card__empty">解锁后可见</p> : <>
      <div className="wb-checklist-card__body">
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
          <form className="wb-checklist-card__editor" onSubmit={(event) => { event.preventDefault(); if (!ignoreImeEnterSubmit()) saveManual(); }}>
            <input ref={manualInputRef} value={manualTitle} maxLength={96} aria-label="新待办内容"
              placeholder="要写哪件事？" onChange={(event) => setManualTitle(event.currentTarget.value)} onKeyDown={noteImeEnter} />
            <button type="submit" className="wb-checklist-card__primary" disabled={!manualTitle.trim()}><Check size={14} />记下</button>
            <button type="button" className="wb-checklist-card__secondary" onClick={() => { setManualOpen(false); setManualTitle(""); }}>
              <X size={14} />取消
            </button>
          </form>
        )}

        {items.length === 0 && !manualOpen && <p className="wb-checklist-card__empty">
          还没有待办。点「记一笔」，或在一条消息的操作里点「记为待办」。
        </p>}

        {statuses.map((status) => {
          const group = items.filter((item) => item.status === status);
          if (group.length === 0) return null;
          return <details open key={status} className="wb-checklist-group">
            <summary>
              {roomChecklistStatusLabel[status]} <span>{group.length}</span>
              <PaperIcon name="chev" size={13} />
            </summary>
            <ul className="wb-checklist-card__list">{group.map((item) => {
              const editing = editingId === item.id;
              const action = roomChecklistActionLabel(item.status);
              const assignee = assignees.find((avatar) => avatar.name === item.assigneeLabel);
              return <li key={item.id} className={`wb-checklist-item wb-checklist-item--${item.status}${highlightedId === item.id ? " wb-checklist-item--highlighted" : ""}`}
                  data-checklist-item-id={item.id} data-checklist-assignee={item.assigneeLabel}>
                {editing ? (
                  <form className="wb-checklist-card__editor wb-checklist-card__editor--row" onSubmit={(event) => { event.preventDefault(); if (!ignoreImeEnterSubmit()) saveEdit(item.id); }}>
                    <input ref={editInputRef} value={editingTitle} maxLength={96} aria-label="编辑待办内容"
                      onChange={(event) => setEditingTitle(event.currentTarget.value)} onKeyDown={noteImeEnter} />
                    <button type="submit" className="wb-checklist-card__primary" disabled={!editingTitle.trim()}><Check size={14} />保存</button>
                    <button type="button" className="wb-checklist-card__secondary" onClick={() => setEditingId(null)}><X size={14} />取消</button>
                  </form>
                ) : (
                  <>
                    <button type="button" className="wb-checklist-item__action" data-checklist-action="advance" aria-label={`${action}：${item.title}`}
                      onClick={() => checklist.advanceItem(item.id)}>
                      {item.status === "done" && <PaperIcon name="tick" size={13} />}
                      {item.status === "needs_review" && <PaperIcon name="chev" size={12} />}
                    </button>
                    <div className="wb-checklist-item__main">
                      <strong>{item.title}</strong>
                      <small>交给 {item.assigneeLabel}{item.origin === "local" ? " · 仅本机" : ""}</small>
                    </div>
                    <Avatar name={item.assigneeLabel} actor={assignee?.actor ?? "human"} size="sm" />
                    <div className="wb-checklist-item__actions">
                      <IconButton label={`编辑这条待办：${item.title}`} size="sm" onClick={() => startEdit(item)}><Pencil size={14} /></IconButton>
                      <IconButton label={`删除这条待办：${item.title}`} size="sm" onClick={() => checklist.removeItem(item.id)}><Trash2 size={14} /></IconButton>
                    </div>
                  </>
                )}
              </li>;
            })}</ul>
          </details>;
        })}

        {checklist.persistenceFailed && <p className="wb-checklist-card__save-error" role="alert">
          这台浏览器暂时无法保存，刷新后可能看不到最新改动。
        </p>}
      </div>
      <footer className="wb-checklist-card__foot">
        <button type="button" className="wb-checklist-card__add" onClick={startManual}>
          <PaperIcon name="plus" size={15} />记一笔
        </button>
      </footer>
    </>}
  </section>;
}
