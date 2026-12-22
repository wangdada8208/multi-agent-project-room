import { AppQueryProvider } from "../lib/appQueryClient";
import { Check, Clock3, LoaderCircle } from "lucide-react";
import { SegmentedControl } from "glisse";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { formatRelativeTime } from "../components/rooms/templateMeta";
import { Avatar } from "../components/ui/Avatar";
import { StatusDot } from "../components/ui/StatusDot";
import { PeekDrawer, isSpacePeekKey } from "../components/PeekDrawer";
import { riskTierLabel, riskTierOf } from "../lib/domain/riskTier";
import { Button } from "../components/ui/Button";
import { Tag } from "../components/ui/Tag";
import "../components/ui/glisseCompat";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { isEditableShortcutTarget } from "../hooks/useGlobalShortcuts";
import {
  ApprovalCenterFeedContext,
  useApprovalCenter,
  useApprovalDecisionQueue,
  type ApprovalCenterGroup,
  type ApprovalCenterItem,
  type ApprovalDecisionEntry,
} from "../hooks/useApprovalCenter";
import {
  approvalDecisionActionLabel,
  approvalDecisionAnswers,
  type ApprovalDecisionAction,
} from "../lib/domain/pendingRequests";
import {
  approvalRoomOptions,
  approvalsClearStateCopy,
  dedupeApprovalGroups,
  filterApprovalGroups,
  normalizeApprovalRoomFilter,
  type ApprovalsEmptyCopy,
} from "../lib/domain/approvalsInbox";
import {
  groupEntriesByBatchId,
} from "../lib/domain/approvalsAndWorkspaceHooks";
import "./ApprovalsPage.css";


type ApprovalFilter = "all" | "human" | "agent";

type ApprovalTriageState =
  | { mode: "browse"; itemId: string | null }
  | { mode: "confirm-reject"; itemId: string };

function escapeAttributeValue(value: string): string {
  return value.replace(/\\/g, "\\\\").replace(/"/g, "\\\"");
}

function approvalCardElement(itemId: string): HTMLElement | null {
  return document.querySelector<HTMLElement>(`[data-approval-item-id="${escapeAttributeValue(itemId)}"]`);
}

function rejectConfirmationElement(itemId: string): HTMLElement | null {
  return document.querySelector<HTMLElement>(`[data-reject-confirm-for="${escapeAttributeValue(itemId)}"]`);
}

function reducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return true;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function focusApprovalCard(itemId: string): void {
  const card = approvalCardElement(itemId);
  if (!card) return;
  card.scrollIntoView?.({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
  card.focus({ preventScroll: true });
}

function focusRejectConfirmation(itemId: string): void {
  const confirmation = rejectConfirmationElement(itemId);
  if (!confirmation) return;
  confirmation.scrollIntoView?.({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
  confirmation.focus({ preventScroll: true });
}

function hasOpenModalLayer(): boolean {
  return Boolean(document.querySelector('dialog[open], [role="dialog"][aria-modal="true"]'));
}

function isInteractiveApprovalTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return Boolean(target.closest('button, a, input, select, textarea, summary, [role="button"], [role="radio"], [role="tab"], [role="menuitem"]'));
}

function approvalBatchItemIds(entries: Record<string, ApprovalDecisionEntry>, batchId: string): string[] {
  return Object.values(entries).filter((entry) => entry.batchId === batchId).map((entry) => entry.item.id);
}

function ApprovalTrustSteps({ compact = false }: { compact?: boolean }) {
  return (
    <ol className={compact ? "approval-trust approval-trust--compact" : "approval-trust"} aria-label="同意后的三步进度">
      <li data-state="done"><span><Check size={11} strokeWidth={2.5} /></span>已同意</li>
      <li data-state="current"><span><Clock3 size={11} strokeWidth={2.2} /></span>房主设备正在确认加密群</li>
      <li data-state="next"><span>3</span>对方可读</li>
    </ol>
  );
}

function LoadingSkeleton() {
  return (
    <div className="approvals-loading" role="status" aria-label="正在读取审批">
      <span className="sr-only">正在读取审批…</span>
      {[0, 1].map((group) => (
        <section className="approvals-skeleton-group" key={group} aria-hidden="true">
          <div className="approvals-skeleton approvals-skeleton--heading" />
          {[0, 1].map((row) => (
            <div className="approvals-skeleton-row" key={row}>
              <div className="approvals-skeleton approvals-skeleton--avatar" />
              <div className="approvals-skeleton-row__lines">
                <div className="approvals-skeleton approvals-skeleton--line" />
                <div className="approvals-skeleton approvals-skeleton--line approvals-skeleton--short" />
              </div>
              <div className="approvals-skeleton approvals-skeleton--button" />
            </div>
          ))}
        </section>
      ))}
    </div>
  );
}

function isEncryptedRoom(room: ApprovalCenterGroup["room"]): boolean {
  return room.transport === "xmtp" || Boolean(room.xmtp_group_id);
}

function fallbackRoom(item: ApprovalCenterItem): ApprovalCenterGroup["room"] {
  return {
    id: item.roomId,
    name: "房间",
    description: "",
    created_at: "",
  };
}

function UndoControls({ action, batchId, compact = false, onUndo, onFlush }: {
  action: ApprovalDecisionAction;
  batchId: string;
  compact?: boolean;
  onUndo: (batchId: string) => void;
  onFlush: (batchId: string) => void;
}) {
  const label = approvalDecisionActionLabel(action);
  return (
    <div className={compact ? "approval-undo approval-undo--inline" : "approval-undo"} role="status">
      <span className="approval-undo__copy">
        <strong>即将{label}</strong>
        <small>5 秒内可撤销；现在离开会立即提交。</small>
      </span>
      <span className="approval-undo__actions">
        <Button variant="ghost" size="sm" onClick={() => onUndo(batchId)}>撤销</Button>
        <Button variant="secondary" size="sm" onClick={() => onFlush(batchId)}>立即执行</Button>
      </span>
      <span className="approval-undo__timer" aria-hidden="true" />
    </div>
  );
}

export type ApprovalExpiryTone = "calm" | "soon" | "expired";

export function approvalExpiryLabel(expiresAt: string | null | undefined, nowMs = Date.now()): { text: string; tone: ApprovalExpiryTone } | null {
  if (!expiresAt) return null;
  const parsed = Date.parse(expiresAt);
  if (!Number.isFinite(parsed)) return null;
  const remaining = parsed - nowMs;
  if (remaining <= 0) return { text: "邀请已过期", tone: "expired" };
  const hours = Math.ceil(remaining / 3_600_000);
  if (hours < 24) return { text: `${hours} 小时内到期`, tone: "soon" };
  const days = Math.ceil(remaining / 86_400_000);
  if (days > 7) return null;
  return { text: `${days} 天后到期`, tone: "calm" };
}

function ApprovalRow({
  item,
  roomName,
  encrypted,
  entry,
  error,
  batchMode,
  selected,
  batchSize,
  keyboardActive,
  rejectConfirming,
  onToggleSelect,
  onDecide,
  onConfirmReject,
  onCancelReject,
  onUndo,
  onFlush,
}: {
  item: ApprovalCenterItem;
  roomName: string;
  encrypted: boolean;
  entry: ApprovalDecisionEntry | undefined;
  error: string | undefined;
  batchMode: boolean;
  selected: boolean;
  batchSize: number;
  keyboardActive: boolean;
  rejectConfirming: boolean;
  onToggleSelect: (item: ApprovalCenterItem) => void;
  onDecide: (item: ApprovalCenterItem, action: ApprovalDecisionAction) => void;
  onConfirmReject: (item: ApprovalCenterItem) => void;
  onCancelReject: (item: ApprovalCenterItem) => void;
  onUndo: (batchId: string) => void;
  onFlush: (batchId: string) => void;
}) {
  const displayName = item.displayName === "智能助手" ? "云端助手" : item.displayName;
  const when = formatRelativeTime(item.createdAt);
  const roomPath = `/rooms/${encodeURIComponent(item.roomId)}?panel=members`;
  const answers = approvalDecisionAnswers({ kind: item.kind, displayName, encrypted });
  const actionWord = item.kind === "agent" ? "接入" : "加入";
  const inlineUndo = entry?.status === "undo" && batchSize === 1;
  const batchUndo = entry?.status === "undo" && batchSize > 1;
  const decisionLabel = entry ? approvalDecisionActionLabel(entry.action) : "";
  const expiry = approvalExpiryLabel(item.redemption.expires_at);
  const isLeaving = entry?.status === "succeeded";
  const classes = [
    "approval-item",
    batchMode ? "approval-item--selectable" : "",
    keyboardActive ? "approval-item--keyboard-active" : "",
    isLeaving ? "approval-item--leaving" : "",
    entry?.status === "submitting" ? "approval-item--busy" : "",
  ].filter(Boolean).join(" ");

  return (
    <div className={`approval-item-slot${isLeaving ? " approval-item-slot--leaving" : ""}`} data-leaving={isLeaving ? "true" : undefined}>
      <div className="approval-item-slot__inner">
        <article
          className={classes}
          aria-labelledby={`approval-${item.id}-name`}
          aria-describedby={`approval-${item.id}-facts`}
          tabIndex={-1}
          data-approval-item-id={item.id}
          data-triage-active={keyboardActive ? "true" : undefined}
        >
      {batchMode && (
        <label className="approval-item__select">
          <input
            type="checkbox"
            className="approval-item__checkbox"
            checked={selected}
            disabled={Boolean(entry)}
            aria-label={`选择${displayName}的申请`}
            onChange={() => onToggleSelect(item)}
          />
          <span className="approval-item__box" aria-hidden="true"><Check size={12} strokeWidth={2.8} /></span>
        </label>
      )}
      <span className="approval-item__identity">
        <StatusDot kind="attention" />
        <Avatar actor={item.kind === "agent" ? "cloud" : "human"} name={item.displayName} size="sm" />
      </span>
      <div className="approval-item__copy">
        <div className="approval-item__titleline" data-triage-level="status">
          <strong id={`approval-${item.id}-name`}>{displayName}</strong>
          {!entry && <span className="approval-item__state">等你拍板</span>}
          <Tag tone={item.kind === "agent" ? "cloud" : "neutral"} className="approval-item__kind">{item.kind === "agent" ? "云端助手" : "协作者"}</Tag>
        </div>
        <small>
          {item.actionLabel}
          {' '}· 在<span className="approval-item__room-name">「{roomName}」</span>
          {item.username ? <> · <span className="approval-item__username">@{item.username}</span></> : null}
          {when ? ` · ${when}` : ""}
        </small>
      </div>
      <div className="approval-scan" data-triage-level="scan">
        <span className="approval-scan__label" aria-hidden="true">速览</span>
        <dl className="approval-facts" id={`approval-${item.id}-facts`}>
          <div>
            <dt>谁要来</dt>
            <dd>{answers.who}</dd>
          </div>
          <div>
            <dt>同意后</dt>
            <dd>{answers.approve}</dd>
          </div>
          <div>
            <dt>拒绝后</dt>
            <dd>{answers.reject}</dd>
          </div>
        </dl>
      </div>
      <div className="approval-item__context" data-triage-level="focus">
        <Link className="approval-item__room-link" to={roomPath}>进入房间查看</Link>
        <span className="approval-item__peek-hint">空格键速览</span>
        <details className="approval-item__details">
          <summary>做决定前看一眼</summary>
          <p>{answers.detail}</p>
        </details>
      </div>
      <div className="approval-item__actions" data-triage-level="decision">
        <span className="approval-item__actions-label" aria-hidden="true">专注处理</span>
        {expiry && <span className={`approval-item__expiry approval-item__expiry--${expiry.tone}`}>{expiry.text}</span>}
        {!entry && (
          <>
            <Button variant="ghost" className="approval-item__reject" aria-label={`拒绝${displayName}${actionWord}`} aria-keyshortcuts="r 2" onClick={() => onDecide(item, "reject")}>拒绝</Button>
            <Button variant="primary" className="approval-item__approve" aria-label={`同意${displayName}${actionWord}`} aria-keyshortcuts="a 1" onClick={() => onDecide(item, "approve")}>同意</Button>
          </>
        )}
        {inlineUndo && entry && (
          <UndoControls action={entry.action} batchId={entry.batchId} compact onUndo={onUndo} onFlush={onFlush} />
        )}
        {batchUndo && (
          <span className="approval-item__queued" role="status">已加入批量处理 · 将{decisionLabel}</span>
        )}
        {entry?.status === "submitting" && (
          <span className="approval-item__status" role="status">
            <LoaderCircle className="approval-spin" size={15} aria-hidden="true" />
            正在提交…
          </span>
        )}
        {entry?.status === "succeeded" && (
          <span className="approval-item__status approval-item__status--done" role="status">
            <span>已{decisionLabel}</span>
            {entry.action === "approve" && <>
              <ApprovalTrustSteps compact />
              <Link className="approval-item__open-room" to={`/rooms/${encodeURIComponent(item.roomId)}`}>打开并解锁房间</Link>
            </>}
          </span>
        )}
      </div>
      {rejectConfirming && !entry && (
        <div
          className="approval-item__reject-confirm"
          role="group"
          aria-label={`确认拒绝${displayName}`}
          tabIndex={-1}
          data-reject-confirm-for={item.id}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              if (event.target !== event.currentTarget) return;
              event.preventDefault();
              if (!event.repeat) onConfirmReject(item);
            } else if (event.key === "Escape") {
              event.preventDefault();
              event.stopPropagation();
              onCancelReject(item);
            }
          }}
        >
          <span className="approval-item__reject-copy">
            <strong>确认拒绝？</strong>
            <small>{answers.reject}</small>
            <small>Enter 确认 · Esc 返回</small>
          </span>
          <span className="approval-item__reject-actions">
            <Button variant="ghost" size="sm" onClick={() => onCancelReject(item)}>取消</Button>
            <Button variant="danger" size="sm" onClick={() => onConfirmReject(item)}>确认拒绝</Button>
          </span>
        </div>
      )}
      {error && !entry && <p className="approval-item__error" role="alert">{error}</p>}
        </article>
      </div>
    </div>
  );
}

function ApprovalsPageContent() {
  useDocumentTitle("待你拍板 · Parlor");
  const center = useApprovalCenter({ metadataOnly: false });
  const decisionQueue = useApprovalDecisionQueue();
  const [notice, setNotice] = useState<{ text: string } | null>(null);
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<string>>(() => new Set());
  const [filter, setFilter] = useState<ApprovalFilter>("all");
  const [roomFilter, setRoomFilter] = useState<string>("all");
  const [triage, setTriage] = useState<ApprovalTriageState>({ mode: "browse", itemId: null });
  const [peekItem, setPeekItem] = useState<ApprovalCenterItem | null>(null);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 3500);
    return () => clearTimeout(timer);
  }, [notice]);

  const [trustReceipts, setTrustReceipts] = useState<ReadonlyMap<string, ApprovalCenterItem>>(() => new Map());
  const trustTimersRef = useRef(new Map<string, ReturnType<typeof setTimeout>>());

  useEffect(() => {
    for (const entry of Object.values(decisionQueue.entries)) {
      if (entry.status !== "succeeded" || entry.action !== "approve" || trustTimersRef.current.has(entry.item.id)) continue;
      setTrustReceipts((current) => new Map(current).set(entry.item.id, entry.item));
      trustTimersRef.current.set(entry.item.id, setTimeout(() => {
        trustTimersRef.current.delete(entry.item.id);
        setTrustReceipts((current) => {
          if (!current.has(entry.item.id)) return current;
          const next = new Map(current);
          next.delete(entry.item.id);
          return next;
        });
      }, 12_000));
    }
  }, [decisionQueue.entries]);

  useEffect(() => () => {
    for (const timer of trustTimersRef.current.values()) clearTimeout(timer);
    trustTimersRef.current.clear();
  }, []);

  const visibleGroups = useMemo<ApprovalCenterGroup[]>(() => {
    const succeeded = Object.values(decisionQueue.entries).filter((entry) => entry.status === "succeeded");
    const groupsWithAdditions = center.groups.map((group) => {
      const additions = succeeded
        .filter(({ item }) => item.roomId === group.room.id && !group.items.some((existing) => existing.id === item.id))
        .map(({ item }) => item);
      return additions.length ? { ...group, items: [...group.items, ...additions] } : group;
    });
    const visibleIds = new Set(groupsWithAdditions.flatMap((group) => group.items.map((item) => item.id)));
    const extraGroups = new Map<string, ApprovalCenterGroup>();
    for (const entry of succeeded) {
      if (visibleIds.has(entry.item.id)) continue;
      const room = center.rooms.find(({ id }) => id === entry.item.roomId) ?? fallbackRoom(entry.item);
      const group = extraGroups.get(room.id) ?? { room, items: [] };
      group.items.push(entry.item);
      extraGroups.set(room.id, group);
    }
    return [...groupsWithAdditions, ...extraGroups.values()];
  }, [center.groups, center.rooms, decisionQueue.entries]);

  const { visibleItems, roomOptions, activeRoomFilter, displayedGroups, filteredItems, emptyCopy } =
    computeApprovalsInboxView(visibleGroups, filter, roomFilter);
  const filterCounts = useMemo(() => ({
    all: visibleItems.length,
    human: visibleItems.filter((item) => item.kind === "human").length,
    agent: visibleItems.filter((item) => item.kind === "agent").length,
  }), [visibleItems]);
  const filteredGroups = useMemo(() => {
    if (filter === "all") return visibleGroups;
    return visibleGroups
      .map((group) => ({ ...group, items: group.items.filter((item) => item.kind === filter) }))
      .filter((group) => group.items.length > 0);
  }, [filter, visibleGroups]);
  void filteredGroups;
  const activeTriageIndex = triage.itemId ? filteredItems.findIndex((item) => item.id === triage.itemId) : -1;

  useEffect(() => {
    setTriage((current) => {
      if (filteredItems.length === 0) {
        return current.itemId === null ? current : { mode: "browse", itemId: null };
      }
      if (current.itemId && filteredItems.some((item) => item.id === current.itemId)) return current;
      return { mode: "browse", itemId: filteredItems[0].id };
    });
  }, [filteredItems]);

  useEffect(() => {
    if (triage.mode === "confirm-reject") focusRejectConfirmation(triage.itemId);
  }, [triage]);
  const previousItemIdsRef = useRef<string[]>([]);
  useEffect(() => {
    const currentIds = filteredItems.map((item) => item.id);
    const removedItem = previousItemIdsRef.current.some((id) => !currentIds.includes(id));
    previousItemIdsRef.current = currentIds;
    if (!removedItem) return;
    const active = document.activeElement;
    const focusStillInsidePage = active instanceof HTMLElement && Boolean(active.closest(".approvals-page")) && active !== document.body;
    if (focusStillInsidePage) return;
    const nextId = triage.itemId && currentIds.includes(triage.itemId) ? triage.itemId : currentIds[0];
    if (nextId) focusApprovalCard(nextId);
    else document.querySelector<HTMLElement>(".approvals-empty")?.focus({ preventScroll: true });
  }, [filteredItems, triage.itemId]);


  const selectableItems = useMemo(() => filteredItems.filter((item) => (
    !decisionQueue.entries[item.id]
  )), [decisionQueue.entries, filteredItems]);
  const batchMode = selectableItems.length >= 2;
  const selectedItems = useMemo(() => selectableItems.filter((item) => selectedIds.has(item.id)), [selectableItems, selectedIds]);

  useEffect(() => {
    const selectableIds = new Set(selectableItems.map((item) => item.id));
    setSelectedIds((current) => {
      if (!batchMode) return current.size === 0 ? current : new Set();
      const next = new Set([...current].filter((id) => selectableIds.has(id)));
      return next.size === current.size ? current : next;
    });
  }, [batchMode, selectableItems]);

  const undoBatches = useMemo(() => {
    const undoEntries = Object.values(decisionQueue.entries).filter((entry) => entry.status === "undo");
    const grouped = groupEntriesByBatchId(undoEntries);
    return [...grouped.entries()].map(([batchId, entries]) => ({
      batchId,
      action: entries[0].action,
      items: entries.map((entry) => entry.item),
    }));
  }, [decisionQueue.entries]);
  const batchSizes = useMemo(() => new Map(undoBatches.map((batch) => [batch.batchId, batch.items.length])), [undoBatches]);
  const multiUndoBatches = undoBatches.filter((batch) => batch.items.length > 1);

  function handleDecide(item: ApprovalCenterItem, action: ApprovalDecisionAction) {
    if (!decisionQueue.schedule(item, action)) return;
    setNotice({ text: `已选择${approvalDecisionActionLabel(action)}，5 秒内可撤销` });
    moveToNextActionableAfter(item.id);
  }

  function itemById(itemId: string | null): ApprovalCenterItem | undefined {
    return itemId ? filteredItems.find((item) => item.id === itemId) : undefined;
  }

  function moveTriage(delta: -1 | 1) {
    if (selectableItems.length === 0) return;
    const currentIndex = triage.itemId
      ? selectableItems.findIndex((item) => item.id === triage.itemId)
      : -1;
    const nextIndex = currentIndex >= 0
      ? (currentIndex + delta + selectableItems.length) % selectableItems.length
      : delta === 1 ? 0 : selectableItems.length - 1;
    const next = selectableItems[nextIndex];
    setTriage({ mode: "browse", itemId: next.id });
    focusApprovalCard(next.id);
  }

  function moveToNextActionableAfter(itemId: string) {
    const currentIndex = filteredItems.findIndex((item) => item.id === itemId);
    if (currentIndex < 0) return;
    const candidates = [
      ...filteredItems.slice(currentIndex + 1),
      ...filteredItems.slice(0, currentIndex),
    ];
    const next = candidates.find((item) => !decisionQueue.entries[item.id]);
    if (!next) {
      setTriage({ mode: "browse", itemId });
      focusApprovalCard(itemId);
      return;
    }
    setTriage({ mode: "browse", itemId: next.id });
    focusApprovalCard(next.id);
  }

  function approveCurrent() {
    if (triage.mode !== "browse") return;
    const item = itemById(triage.itemId);
    if (!item || decisionQueue.entries[item.id]) return;
    handleDecide(item, "approve");
  }

  function confirmRejectCurrent() {
    if (triage.mode !== "confirm-reject") return;
    const item = itemById(triage.itemId);
    if (!item || decisionQueue.entries[item.id]) return;
    handleDecide(item, "reject");
  }

  function cancelRejectPreview(itemId?: string) {
    if (triage.mode !== "confirm-reject") return;
    const nextId = itemId ?? triage.itemId;
    setTriage({ mode: "browse", itemId: nextId });
    focusApprovalCard(nextId);
  }

  function requestRejectCurrent() {
    if (triage.mode === "confirm-reject") {
      confirmRejectCurrent();
      return;
    }
    const item = itemById(triage.itemId);
    if (!item || decisionQueue.entries[item.id]) return;
    setTriage({ mode: "confirm-reject", itemId: item.id });
  }

  useEffect(() => {
    function swallow(event: KeyboardEvent) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.isComposing || event.keyCode === 229 || isEditableShortcutTarget(event.target) || hasOpenModalLayer()) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (isInteractiveApprovalTarget(event.target)) return;
      const key = event.key.toLowerCase();
      if (event.repeat && ["a", "r", "1", "2"].includes(key)) {
        swallow(event);
        return;
      }
      if (triage.mode === "confirm-reject" && (key === "j" || key === "k" || key === "arrowdown" || key === "arrowup" || key === "a")) {
        swallow(event);
        return;
      }
      if (event.key === " " && isSpacePeekKey(event, event.target)) {
        const current = itemById(triage.itemId);
        if (current) {
          swallow(event);
          setPeekItem(current);
          return;
        }
      }
      if (key === "j" || key === "arrowdown") {
        swallow(event);
        moveTriage(1);
      } else if (key === "k" || key === "arrowup") {
        swallow(event);
        moveTriage(-1);
      } else if (key === "a") {
        swallow(event);
        approveCurrent();
      } else if (key === "r") {
        swallow(event);
        requestRejectCurrent();
      } else if (key === "1" || key === "2") {
        swallow(event);
        const current = itemById(triage.itemId);
        if (triage.mode === "browse" && current) handleDecide(current, key === "1" ? "approve" : "reject");
      } else if (event.key === "Escape" && triage.mode === "confirm-reject") {
        swallow(event);
        cancelRejectPreview();
      }
    }

    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  });

  function focusRestoredApproval(ids: readonly string[]) {
    const focusId = ids.find((id) => filteredItems.some((item) => item.id === id));
    if (focusId) {
      setTriage({ mode: "browse", itemId: focusId });
      focusApprovalCard(focusId);
    }
  }

  function handleUndo(batchId: string, count: number) {
    const ids = approvalBatchItemIds(decisionQueue.entries, batchId);
    decisionQueue.undo(batchId);
    setNotice({ text: count === 1 ? "已撤销，未处理这条申请" : `已撤销，未处理这 ${count} 条申请` });
    focusRestoredApproval(ids);
  }

  function handleBatchDecision(action: ApprovalDecisionAction) {
    if (selectedItems.length === 0) return;
    const processedIds = new Set(selectedItems.map((item) => item.id));
    const nextFocusItem = filteredItems.find((item) => !processedIds.has(item.id) && !decisionQueue.entries[item.id])
      ?? selectedItems[0];
    const batchId = decisionQueue.scheduleMany(selectedItems, action);
    if (batchId) setSelectedIds(new Set());
    if (batchId && nextFocusItem) {
      setTriage({ mode: "browse", itemId: nextFocusItem.id });
      focusApprovalCard(nextFocusItem.id);
    }
  }

  function toggleSelect(item: ApprovalCenterItem) {
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(item.id)) next.delete(item.id);
      else next.add(item.id);
      return next;
    });
  }

  function toggleSelectAll() {
    const allSelected = selectableItems.length > 0 && selectableItems.every((item) => selectedIds.has(item.id));
    setSelectedIds(allSelected ? new Set() : new Set(selectableItems.map((item) => item.id)));
  }

  function toggleSelectRoom(group: ApprovalCenterGroup) {
    const roomItems = group.items.filter((item) => selectableItems.some((selectable) => selectable.id === item.id));
    if (roomItems.length === 0) return;
    const allSelected = roomItems.every((item) => selectedIds.has(item.id));
    setSelectedIds((current) => {
      const next = new Set(current);
      for (const item of roomItems) {
        if (allSelected) next.delete(item.id);
        else next.add(item.id);
      }
      return next;
    });
  }

  return (
    <AppShell>
      <div className="approvals-page">
        <header className="approvals-head">
          <div>
            <h1>待你拍板</h1>
            <p>先看清楚谁想进哪个房间、同意后会发生什么，再做决定。短时间内可以撤销误点。</p>
          </div>
          {!center.isPending && !center.isError && center.totalCount > 0 && (
            <span className="approvals-head__count">{center.totalCount} 条待处理</span>
          )}
        </header>

        {!center.isPending && !center.isError && visibleItems.length > 0 && (
          <p className="approvals-kbd-hints" aria-label="审批键盘提示">
            <kbd>J</kbd> / <kbd>K</kbd> 切换 · <kbd>A</kbd> / <kbd>1</kbd> 同意 · <kbd>R</kbd> / <kbd>2</kbd> 拒绝 · <kbd>空格</kbd> 速览 · <kbd>?</kbd> 快捷键
            {activeTriageIndex >= 0 && <span className="approvals-kbd-hints__position" aria-live="polite">第 {activeTriageIndex + 1} / {filteredItems.length} 条</span>}
          </p>
        )}

        {!center.isPending && !center.isError && visibleItems.length > 0 && (
          <div className="approvals-filter-row">
            <SegmentedControl
              aria-label="筛选审批"
              size="lg"
              items={[
                { value: "all", label: `全部 ${filterCounts.all}` },
                { value: "human", label: `协作者 ${filterCounts.human}` },
                { value: "agent", label: `云端助手 ${filterCounts.agent}` },
              ]}
              value={filter}
              onValueChange={(value) => setFilter(value as ApprovalFilter)}
            />
            {roomOptions.length >= 2 && (
              <div className="approvals-room-filters" role="group" aria-label="按房间筛选审批">
                <button
                  type="button"
                  className={`approvals-room-chip${activeRoomFilter === "all" ? " approvals-room-chip--selected" : ""}`}
                  aria-pressed={activeRoomFilter === "all"}
                  onClick={() => setRoomFilter("all")}
                >
                  <span>全部房间</span>
                  <strong>{visibleItems.length}</strong>
                </button>
                {roomOptions.map((option) => (
                  <button
                    key={option.roomId}
                    type="button"
                    className={`approvals-room-chip${activeRoomFilter === option.roomId ? " approvals-room-chip--selected" : ""}`}
                    aria-pressed={activeRoomFilter === option.roomId}
                    onClick={() => setRoomFilter(option.roomId)}
                  >
                    <span>{option.roomName}</span>
                    <strong>{option.count}</strong>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {trustReceipts.size > 0 && (
          <section className="approvals-trust-panel pd-card" aria-label="同意后的进度">
            <div className="approvals-trust-panel__copy">
              <strong>已同意，后半段正在自动接力</strong>
              <span>你已经完成拍板；这台已解锁设备会自动把对方加入加密群，对方确认入群后就能阅读允许查看的内容。</span>
              <ApprovalTrustSteps />
              <span className="approvals-trust-panel__links">
                {[...trustReceipts.values()].map((item) => (
                  <Link key={item.id} className="ui-button ui-button--primary ui-button--sm" to={`/rooms/${encodeURIComponent(item.roomId)}`}>
                    打开并解锁房间
                  </Link>
                ))}
              </span>
            </div>
          </section>
        )}

        {batchMode && (
          <section className="approvals-batch pd-card" aria-label="批量处理">
            <div className="approvals-batch__copy">
              <strong>批量处理</strong>
              <span aria-live="polite" aria-atomic="true">已选 {selectedItems.length} 条，共 {selectableItems.length} 条可选择</span>
            </div>
            <div className="approvals-batch__actions">
              <Button variant="ghost" size="sm" onClick={toggleSelectAll}>
                {selectableItems.every((item) => selectedIds.has(item.id)) ? "清空选择" : `全选 ${selectableItems.length} 条`}
              </Button>
              <Button variant="ghost" size="sm" disabled={selectedItems.length === 0} onClick={() => handleBatchDecision("reject")}>
                拒绝所选（{selectedItems.length} 条）
              </Button>
              <Button size="sm" disabled={selectedItems.length === 0} onClick={() => handleBatchDecision("approve")}>
                同意所选（{selectedItems.length} 条）
              </Button>
            </div>
          </section>
        )}

        {multiUndoBatches.map((batch) => (
          <section className="approvals-undo-batch pd-card" key={batch.batchId} aria-label="批量处理撤销">
            <div className="approvals-undo-batch__copy">
              <strong>即将{approvalDecisionActionLabel(batch.action)} {batch.items.length} 条申请</strong>
              <span>5 秒内可撤销；现在离开会立即提交。</span>
            </div>
            <div className="approvals-undo-batch__actions">
              <Button variant="ghost" size="sm" onClick={() => handleUndo(batch.batchId, batch.items.length)}>撤销</Button>
              <Button variant="secondary" size="sm" onClick={() => decisionQueue.flush(batch.batchId)}>立即执行</Button>
            </div>
            <span className="approval-undo__timer" aria-hidden="true" />
          </section>
        ))}

        <div className="approvals-reveal" data-loading={center.isPending ? "true" : "false"}>
          {center.isPending ? <LoadingSkeleton /> : (
            <div className="approvals-reveal__content">
              {center.isError ? (
                <section className="approvals-error-state pd-card">
                  <h2>暂时没能读取审批列表</h2>
                  <p>检查网络连接后再试。</p>
                  <Button variant="secondary" onClick={() => void center.reload()}>重新加载</Button>
                </section>
              ) : displayedGroups.length === 0 ? (
                <EmptyState
                  copy={emptyCopy}
                  onResetFilter={() => {
                    setFilter("all");
                    setRoomFilter("all");
                  }}
                />
              ) : (
                <div className="approvals-list">
            {displayedGroups.map((group) => {
              const encrypted = isEncryptedRoom(group.room);
              const roomSelectable = group.items.filter((item) => selectableItems.some((selectable) => selectable.id === item.id));
              const roomAllSelected = roomSelectable.length > 0 && roomSelectable.every((item) => selectedIds.has(item.id));
              return (
                <section className="approvals-room" key={group.room.id} aria-labelledby={`approvals-room-${group.room.id}`}>
                  <header className="approvals-room__head">
                    <h2 id={`approvals-room-${group.room.id}`}>{group.room.name}</h2>
                    <div className="approvals-room__meta">
                      {batchMode && roomSelectable.length >= 2 && (
                        <Button className="approvals-room__select" variant="ghost" size="sm" onClick={() => toggleSelectRoom(group)}>
                          {roomAllSelected ? "取消本房间" : "选本房间"} · {roomSelectable.length} 条
                        </Button>
                      )}
                      <span>{group.items.length} 条</span>
                    </div>
                  </header>
                  {group.items.map((item) => {
                    const entry = decisionQueue.entries[item.id];
                    return (
                      <ApprovalRow
                        key={item.id}
                        item={item}
                        roomName={group.room.name}
                        encrypted={encrypted}
                        entry={entry}
                        error={decisionQueue.errors[item.id]}
                        batchMode={batchMode}
                        selected={selectedIds.has(item.id)}
                        batchSize={entry ? batchSizes.get(entry.batchId) ?? 1 : 1}
                        keyboardActive={triage.itemId === item.id}
                        rejectConfirming={triage.mode === "confirm-reject" && triage.itemId === item.id}
                        onToggleSelect={toggleSelect}
                        onDecide={handleDecide}
                        onConfirmReject={() => confirmRejectCurrent()}
                        onCancelReject={(target) => cancelRejectPreview(target.id)}
                        onUndo={(batchId) => handleUndo(batchId, 1)}
                        onFlush={decisionQueue.flush}
                      />
                    );
                  })}
                </section>
              );
            })}
                </div>
              )}
            </div>
          )}
        </div>
        <p className="approvals-notice" role="status">{notice?.text}</p>
      </div>
      <PeekDrawer
        open={Boolean(peekItem)}
        item={peekItem ? {
          id: peekItem.id,
          who: peekItem.displayName === "智能助手" ? "云端助手" : peekItem.displayName,
          what: peekItem.actionLabel,
          when: formatRelativeTime(peekItem.createdAt) || "刚刚",
          summary: approvalDecisionAnswers({ kind: peekItem.kind, displayName: peekItem.displayName, encrypted: true }).approve,
          riskLabel: (() => {
            const rawLevel = (peekItem.redemption as { risk_level?: unknown } | undefined)?.risk_level
              ?? (peekItem as { riskLevel?: unknown }).riskLevel;
            return rawLevel === undefined ? undefined : riskTierLabel(riskTierOf(rawLevel));
          })(),
        } : null}
        onClose={() => setPeekItem(null)}
        onApprove={(item) => { const found = filteredItems.find((i) => i.id === item.id); if (found) handleDecide(found, "approve"); setPeekItem(null); }}
        onReject={(item) => { const found = filteredItems.find((i) => i.id === item.id); if (found) handleDecide(found, "reject"); setPeekItem(null); }}
        onLater={() => setPeekItem(null)}
      />
    </AppShell>
  );
}

export function ApprovalsPage() {
  return (
    <AppQueryProvider>
      <ApprovalCenterFeedContext.Provider value="global">
        <ApprovalsPageContent />
      </ApprovalCenterFeedContext.Provider>
    </AppQueryProvider>
  );
}

function computeApprovalsInboxView(
  visibleGroups: ApprovalCenterGroup[],
  filter: ApprovalFilter,
  roomFilter: string,
) {
  const dedupedVisibleGroups = dedupeApprovalGroups(visibleGroups);
  const visibleItems = dedupedVisibleGroups.flatMap((group) => group.items);
  const roomOptions = approvalRoomOptions(dedupedVisibleGroups);
  const activeRoomFilter = normalizeApprovalRoomFilter(roomFilter, dedupedVisibleGroups);
  const displayedGroups = filterApprovalGroups(dedupedVisibleGroups, {
    actorFilter: filter,
    roomFilter: activeRoomFilter,
  });
  const filteredItems = displayedGroups.flatMap((group) => group.items);
  const emptyCopy = approvalsClearStateCopy({
    totalVisible: visibleItems.length,
    actorFilter: filter,
    roomFilter: activeRoomFilter,
  });
  return { visibleItems, roomOptions, activeRoomFilter, displayedGroups, filteredItems, emptyCopy };
}

function EmptyState({ copy, onResetFilter }: {
  copy?: ApprovalsEmptyCopy;
  onResetFilter?: () => void;
}) {
  const resolved = copy ?? approvalsClearStateCopy({ totalVisible: 0, actorFilter: "all", roomFilter: "all" });
  return (
    <section className={`approvals-empty${resolved.kind === "zero-inbox" ? " approvals-empty--clear" : ""}`} tabIndex={-1}>
      {resolved.kind === "zero-inbox" && (
        <span className="approvals-empty__check" aria-hidden="true">
          <Check size={22} strokeWidth={2.2} />
        </span>
      )}
      <h2>{resolved.title}</h2>
      <p className="approvals-empty__desc">{resolved.description}</p>
      <div className="approvals-empty__actions">
        {resolved.showResetFilter && onResetFilter ? (
          <Button variant="primary" onClick={onResetFilter}>清空筛选</Button>
        ) : (
          <>
            <Link className="ui-button ui-button--primary" to="/home">回到首页看房间</Link>
            <Link className="ui-button ui-button--secondary" to="/agents">去接助手</Link>
          </>
        )}
      </div>
    </section>
  );
}

export default ApprovalsPage;
