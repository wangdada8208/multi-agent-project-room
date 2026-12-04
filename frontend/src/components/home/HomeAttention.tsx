import "../ui/glisseCompat";
import { Glass } from "glisse";
import { AlertCircle, ArrowRight, Check, ChevronDown, ClipboardCheck, Hand, RotateCcw, X } from "lucide-react";
import { m } from "motion/react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { AttentionDecisionState, AttentionItemVm } from "../../lib/domain/attentionQueue";
import { formatRelativeTime } from "../rooms/templateMeta";
import { MorphingSurface, SpringPresence, SPRING_GENTLE, SPRING_SNAPPY, WorkspaceMotion } from "../motion";
import { homeAttentionItemCopy, homeAttentionItemStatus } from "./plainStatus";
import { Button } from "../ui/Button";
import "../rooms/AttentionStrip.css";
import "./HomeAttention.css";

const itemIcons = {
  approval: Hand,
  blocked: AlertCircle,
  needsReview: ClipboardCheck,
} as const;

const EMPTY_DECISIONS: ReadonlyMap<string, AttentionDecisionState> = new Map();
const EMPTY_IDS: ReadonlySet<string> = new Set();
const EMPTY_BATCH_SIZES: ReadonlyMap<string, number> = new Map();
function noop() {}

function decisionName(state: AttentionDecisionState): "同意" | "拒绝" {
  return state.decision === "approve" ? "同意" : "拒绝";
}

function attentionKindLabel(item: AttentionItemVm): string {
  if (item.kind === "approval") return "入房申请";
  if (item.kind === "blocked") return "助手停下";
  return "等待验收";
}

function attentionNextStep(item: AttentionItemVm): string {
  if (item.kind === "approval") return "同意、拒绝，或进房看清情况";
  if (item.kind === "blocked") return "进房看停在哪里，再决定怎么处理";
  return "进房验收已经完成的内容";
}

function attentionContextRows(item: AttentionItemVm): Array<{ label: string; value: string }> {
  return [
    { label: "房间", value: item.roomName },
    { label: "事项", value: attentionKindLabel(item) },
    { label: "时间", value: formatRelativeTime(item.createdAt) || "时间还没有同步" },
    { label: "下一步", value: attentionNextStep(item) },
  ];
}

export function HomeAttention({
  items,
  snoozedItems,
  highlightedItemId,
  decisionStates = EMPTY_DECISIONS,
  selectionMode = false,
  selectedIds = EMPTY_IDS,
  selectableIds = EMPTY_IDS,
  decisionBatchSizes = EMPTY_BATCH_SIZES,
  onHighlight,
  onDecide,
  onSnooze,
  onRestoreSnoozed,
  onRestoreAllSnoozed,
  onUndo,
  onToggleSelection = noop,
  onSelectionModeChange = noop,
}: {
  items: readonly AttentionItemVm[];
  snoozedItems: readonly AttentionItemVm[];
  highlightedItemId: string | null;
  decisionStates?: ReadonlyMap<string, AttentionDecisionState>;
  selectionMode?: boolean;
  selectedIds?: ReadonlySet<string>;
  selectableIds?: ReadonlySet<string>;
  decisionBatchSizes?: ReadonlyMap<string, number>;
  onHighlight: (itemId: string) => void;
  onDecide: (item: Extract<AttentionItemVm, { kind: "approval" }>, decision: "approve" | "deny") => void;
  onSnooze: (item: AttentionItemVm) => void;
  onRestoreSnoozed: (item: AttentionItemVm) => void;
  onRestoreAllSnoozed: () => void;
  onUndo: () => void;
  onToggleSelection?: (item: AttentionItemVm) => void;
  onSelectionModeChange?: (enabled: boolean) => void;
}) {
  const [snoozeShelfOpen, setSnoozeShelfOpen] = useState(false);
  const [expandedItemId, setExpandedItemId] = useState<string | null>(null);

  useEffect(() => {
    if (snoozedItems.length === 0) setSnoozeShelfOpen(false);
  }, [snoozedItems.length]);

  useEffect(() => {
    if (expandedItemId && !items.some((item) => item.id === expandedItemId)) {
      setExpandedItemId(null);
    }
  }, [expandedItemId, items]);

  useEffect(() => {
    if (selectionMode) setExpandedItemId(null);
  }, [selectionMode]);

  if (items.length === 0 && snoozedItems.length === 0) return null;

  return (
    <WorkspaceMotion>
      <section className={`wb-attention${selectionMode ? " wb-attention--selection" : ""}`} aria-label="等你处理">
        <Glass variant="regular" className="wb-glass-bg" aria-hidden="true" />
        <div className="wb-attention__head">
          <div className="wb-attention__titleline">
            <strong>等你处理</strong>
            <span>{items.length > 0 ? `${items.length} 件` : "已清空"}</span>
          </div>
          {items.length >= 2 && (
            <Button
              variant={selectionMode ? "secondary" : "ghost"}
              size="sm"
              className="wb-attention__batch-toggle"
              aria-pressed={selectionMode}
              onClick={() => onSelectionModeChange(!selectionMode)}
            >
              {selectionMode ? "退出批量" : "批量处理"}
            </Button>
          )}
          {snoozedItems.length > 0 && (
            <Button
              variant="ghost"
              size="sm"
              className="wb-attention__snooze-capsule"
              aria-expanded={snoozeShelfOpen}
              aria-controls="home-snoozed-list"
              onClick={() => setSnoozeShelfOpen((open) => !open)}
            >
              <span>已暂缓 {snoozedItems.length} 项</span>
              <small>{snoozeShelfOpen ? "收起" : "查看/恢复"}</small>
            </Button>
          )}
          {items.length > 0 && (
            <p className="wb-attention__keys" aria-label="键盘操作提示">
              <kbd>J</kbd>/<kbd>K</kbd> 选择 · <kbd>X</kbd> 多选 · <kbd>A</kbd>/<kbd>R</kbd> 拍板 · <kbd>S</kbd> 稍后 · <kbd>U</kbd> 撤销
            </p>
          )}
        </div>

        {snoozeShelfOpen && snoozedItems.length > 0 && (
          <div className="wb-attention__snooze-panel" id="home-snoozed-list">
            <div className="wb-attention__snooze-panel-head">
              <span>这些提醒约 30 分钟后回来</span>
              <Button variant="secondary" size="sm" onClick={onRestoreAllSnoozed}>
                恢复全部
              </Button>
            </div>
            <ul>
              {snoozedItems.map((item) => (
                <li key={item.id}>
                  <span>{item.title}</span>
                  <Button variant="ghost" size="sm" onClick={() => onRestoreSnoozed(item)}>
                    恢复
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {items.length > 0 && (
          <ul className="wb-attention__list">
            <SpringPresence>
              {items.map((item) => {
                const Icon = itemIcons[item.kind];
                const decisionState = decisionStates.get(item.id);
                const decisionBatchSize = decisionBatchSizes.get(item.id) ?? 1;
                const highlighted = item.id === highlightedItemId;
                const selected = selectedIds.has(item.id);
                const selectable = selectableIds.has(item.id);
                const expanded = expandedItemId === item.id;
                const copy = homeAttentionItemCopy(item);
                const status = homeAttentionItemStatus(item);
                const detailId = `attention-detail-${item.id.replace(/[^a-zA-Z0-9_-]/g, "-")}`;
                const decisionActionsVisible = item.kind === "approval" && (!decisionState || decisionState.status === "failed") && !selectionMode;
                return (
                  <m.li
                    className={`wb-attention__item wb-attention__item--${item.kind}${highlighted ? " wb-attention__item--active" : ""}${selectionMode ? " wb-attention__item--selection" : ""}${selected ? " wb-attention__item--selected" : ""}${expanded ? " wb-attention__item--expanded" : ""}`}
                    key={item.id}
                    data-attention-item-id={item.id}
                    aria-current={highlighted ? "true" : undefined}
                    aria-selected={selectionMode ? selected : undefined}
                    layout="position"
                    initial={false}
                    exit={{
                      opacity: 0,
                      height: 0,
                      minHeight: 0,
                      paddingTop: 0,
                      paddingBottom: 0,
                    }}
                    transition={SPRING_GENTLE}
                    onClick={(event) => {
                      if (event.target instanceof HTMLElement && event.target.closest("button, a, input, label, summary")) return;
                      if (selectionMode && selectable) {
                        onToggleSelection(item);
                      } else {
                        onHighlight(item.id);
                        setExpandedItemId((current) => current === item.id ? null : item.id);
                      }
                    }}
                  >
                    {selectionMode && (
                      <label className="wb-attention__select" onClick={(event) => event.stopPropagation()}>
                        <input
                          type="checkbox"
                          checked={selected}
                          disabled={!selectable}
                          aria-label={`选择${copy.title}`}
                          onChange={() => onToggleSelection(item)}
                        />
                        <span className="wb-attention__box" aria-hidden="true">
                          <Check size={12} strokeWidth={2.8} />
                        </span>
                      </label>
                    )}
                    <span className="wb-attention__mark" aria-hidden="true">
                      <Icon size={16} strokeWidth={1.9} />
                    </span>
                    <div className="wb-attention__text">
                      <p>{copy.title}</p>
                      {copy.detail && <small>{copy.detail}</small>}
                    </div>
                    <span className={`wb-attention__state wb-attention__state--${status.kind} wb-attention__state--${item.kind}`}>{status.label}</span>
                    <div className={`wb-attention__actions${decisionActionsVisible ? " wb-attention__actions--approval-decisions" : ""}`}>
                      {!selectionMode && (
                        <button
                          type="button"
                          className="wb-attention__expand"
                          aria-label={`${copy.title}，${expanded ? "收起上下文" : "展开上下文"}`}
                          aria-expanded={expanded}
                          aria-controls={detailId}
                          onClick={(event) => {
                            event.stopPropagation();
                            onHighlight(item.id);
                            setExpandedItemId((current) => current === item.id ? null : item.id);
                          }}
                        >
                          <ChevronDown size={15} strokeWidth={2} aria-hidden="true" />
                        </button>
                      )}
                      {item.kind === "approval" ? (
                        <>
                          {decisionState?.status === "waiting" && (
                            <div className="wb-attention__pending" role="status">
                              <span>
                                {decisionBatchSize > 1
                                  ? `已加入批量处理 · 将${decisionName(decisionState)}`
                                  : `已选好「${decisionName(decisionState)}」· 5 秒内可撤销`}
                              </span>
                              {decisionBatchSize === 1 && (
                                <Button variant="ghost" size="sm" onClick={onUndo}>
                                  <RotateCcw size={14} strokeWidth={1.9} aria-hidden="true" />
                                  撤销
                                </Button>
                              )}
                            </div>
                          )}
                          {decisionState?.status === "submitting" && (
                            <div className="wb-attention__pending" role="status">
                              <span>正在提交「{decisionName(decisionState)}」…</span>
                            </div>
                          )}
                          {decisionActionsVisible && (
                            <>
                              <Button
                                variant="primary"
                                size="sm"
                                className="wb-attention__decide wb-attention__decide--approve"
                                aria-label={`${copy.title}，同意`}
                                onClick={() => onDecide(item, "approve")}
                              >
                                <Check size={14} strokeWidth={2} aria-hidden="true" />
                                同意
                              </Button>
                              <Button
                                variant="secondary"
                                size="sm"
                                className="wb-attention__decide wb-attention__decide--deny"
                                aria-label={`${copy.title}，拒绝`}
                                onClick={() => onDecide(item, "deny")}
                              >
                                <X size={14} strokeWidth={2} aria-hidden="true" />
                                拒绝
                              </Button>
                            </>
                          )}
                          <Link className="ui-button ui-button--ghost ui-button--sm wb-attention__action" to={item.href}>
                            进房看
                            <ArrowRight size={14} strokeWidth={1.9} aria-hidden="true" />
                          </Link>
                        </>
                      ) : (
                        <>
                          <Link className="ui-button ui-button--secondary ui-button--sm wb-attention__action" to={item.href}>
                            {item.primaryLabel}
                            <ArrowRight size={14} strokeWidth={1.9} aria-hidden="true" />
                          </Link>
                          {!selectionMode && (
                            <Button
                              variant="ghost"
                              size="sm"
                              className="wb-attention__snooze"
                              aria-label={`${copy.title}，稍后提醒`}
                              onClick={() => onSnooze(item)}
                            >
                              稍后
                            </Button>
                          )}
                        </>
                      )}
                    </div>
                    {decisionState?.status === "failed" && (
                      <div className="wb-attention__error" role="alert">{decisionState.message}</div>
                    )}
                    <SpringPresence>
                      {expanded && (
                        <MorphingSurface
                          key="details"
                          className="wb-attention__details"
                          id={detailId}
                          initial={{ height: 0, opacity: 0 }}
                          animate={{ height: "auto", opacity: 1 }}
                          exit={{ height: 0, opacity: 0 }}
                          transition={SPRING_SNAPPY}
                        >
                          <div className="wb-attention__details-inner">
                            {item.detail && <p>{item.detail}</p>}
                            <dl>
                              {attentionContextRows(item).map((row) => (
                                <div key={row.label}>
                                  <dt>{row.label}</dt>
                                  <dd>{row.value}</dd>
                                </div>
                              ))}
                            </dl>
                          </div>
                        </MorphingSurface>
                      )}
                    </SpringPresence>
                  </m.li>
                );
              })}
            </SpringPresence>
          </ul>
        )}
      </section>
    </WorkspaceMotion>
  );
}
