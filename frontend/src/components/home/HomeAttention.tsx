import { m } from "motion/react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { AttentionDecisionState, AttentionItemVm } from "../../lib/domain/attentionQueue";
import type { HomeCompletionItem, HomeWorkingAssistantItem } from "../../lib/domain/homeTriage";
import { formatRelativeTime } from "../rooms/templateMeta";
import { MorphingSurface, SpringPresence, SPRING_GENTLE, SPRING_SNAPPY } from "../motion";
import {
  attentionToneForKind,
  summarizeTriageLanes,
  truncateCardSummary,
} from "../../lib/domain/homeAttentionTriage";
import { dedupeAttentionItems } from "../../lib/domain/homeWorkspace";
import { HOME_STATUS_LABELS, homeAttentionItemCopy } from "./plainStatus";
import { Avatar } from "../ui/Avatar";
import { Button } from "../ui/Button";
import { PaperIcon } from "../ui/PaperIcon";
import { StatusDot } from "../ui/StatusDot";
import "./HomeAttention.css";

const EMPTY_DECISIONS: ReadonlyMap<string, AttentionDecisionState> = new Map();
const EMPTY_IDS: ReadonlySet<string> = new Set();
const EMPTY_BATCH_SIZES: ReadonlyMap<string, number> = new Map();
const EMPTY_WORKING_ITEMS: readonly HomeWorkingAssistantItem[] = [];
const EMPTY_COMPLETION_ITEMS: readonly HomeCompletionItem[] = [];
function noop() {}

function decisionName(state: AttentionDecisionState): "同意" | "拒绝" {
  return state.decision === "approve" ? "同意" : "拒绝";
}

function attentionFacts(item: AttentionItemVm): Array<{ label: string; value: string }> {
  if (item.kind === "approval") {
    return item.actor?.kind === "agent"
      ? [{ label: "身份", value: "助手，可以在房间里接活" }, { label: "同意后", value: "它会按房间规则做事，做完回到清单等你验收" }]
      : [{ label: "身份", value: "协作者，可以阅读和发言" }, { label: "同意后", value: "能看到之后的对话，看不到以前的" }];
  }
  if (item.kind === "blocked") return [{ label: "房间", value: item.roomName }, { label: "现在", value: "它停下来了，需要你给个说法" }];
  return [{ label: "房间", value: item.roomName }, { label: "现在", value: "做完了，等你确认结果" }];
}

function attentionHint(item: AttentionItemVm): string {
  if (item.kind === "approval") return "同意后 5 秒内可以撤销";
  if (item.kind === "blocked") return "进房看停在哪里，再决定怎么处理";
  return "验收后会记进清单";
}

export function HomeTriagePulse({
  waitingCount,
  waitingTitle,
  workingItems = EMPTY_WORKING_ITEMS,
  completedItems = EMPTY_COMPLETION_ITEMS,
}: {
  waitingCount: number;
  waitingTitle?: string | null;
  workingItems?: readonly HomeWorkingAssistantItem[];
  completedItems?: readonly HomeCompletionItem[];
}) {
  if (waitingCount === 0 && workingItems.length === 0 && completedItems.length === 0) return null;
  const roomActivityItems = completedItems;
  const laneSummary = summarizeTriageLanes(waitingCount, workingItems.length, roomActivityItems.length);
  return (
    <section className="wb-attention-pulse" aria-label="首页态势总览">
      <div className="wb-attention-triage">
        <section
          className="wb-attention-triage__lane wb-attention-triage__lane--waiting pd-card"
          data-empty={laneSummary.waitingHasUrgency ? "false" : "true"}
          aria-label="等你拍板"
        >
          <div className="wb-attention-triage__lane-head"><span className="wb-attention-triage__lane-label"><StatusDot kind={laneSummary.waitingHasUrgency ? "attention" : "idle"} />等你拍板</span><strong>{laneSummary.waitingCount}</strong></div>
          <p>{waitingTitle ? truncateCardSummary(waitingTitle, 64) : "现在没有等你拍板的事。"}</p>
        </section>
        <section
          className="wb-attention-triage__lane wb-attention-triage__lane--working pd-card"
          data-empty={laneSummary.workingHasActive ? "false" : "true"}
          aria-label="正在处理的助手"
        >
          <div className="wb-attention-triage__lane-head"><span className="wb-attention-triage__lane-label"><StatusDot kind={workingItems.length ? "working" : "idle"} />{HOME_STATUS_LABELS.working}</span><strong>{workingItems.length}</strong></div>
          {workingItems.length === 0 ? <p>目前没有助手在处理事项。</p> : (
            <ul>
              {workingItems.slice(0, 2).map((item) => (
                <li key={item.id}>
                  <Link to={item.href} aria-label={`${item.name}，在${item.roomName}，进房查看`}>
                    <b>{item.name}</b><span>在「{item.roomName}」</span>
                    {formatRelativeTime(item.updatedAt) && <small>{formatRelativeTime(item.updatedAt)}</small>}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section
          className="wb-attention-triage__lane wb-attention-triage__lane--done pd-card"
          data-empty={laneSummary.completedHasItems ? "false" : "true"}
          aria-label="近期房间动态"
        >
          <div className="wb-attention-triage__lane-head"><span className="wb-attention-triage__lane-label"><StatusDot kind={laneSummary.completedHasItems ? "done" : "idle"} />近期房间动态</span><strong>{laneSummary.completedCount}</strong></div>
          {roomActivityItems.length === 0 ? <p>还没有可显示的房间动态。</p> : (
            <ul>
              {roomActivityItems.slice(0, 2).map((item) => (
                <li key={item.id}>
                  <Link to={item.href} aria-label={`${item.roomName}，${item.actorName}${item.text}，进房查看`}>
                    <b>{item.roomName}</b><span>{item.actorName} · {truncateCardSummary(item.text, 56)}</span>
                    {formatRelativeTime(item.createdAt) && <small>{formatRelativeTime(item.createdAt)}</small>}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </section>
  );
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
  const visibleItems = dedupeAttentionItems(items);

  return (
      <section className={`wb-attention${selectionMode ? " wb-attention--selection" : ""}`} aria-label="等你处理">
        <div className="wb-section-head wb-attention__head">
          <h2>等你处理</h2>
          <span className="wb-section-head__count">{visibleItems.length > 0 ? visibleItems.length : "已清空"}</span>
          <div className="wb-section-head__right">
            {snoozedItems.length > 0 && (
              <button
                type="button"
                className="wb-quiet-tab wb-attention__snooze-capsule"
                aria-expanded={snoozeShelfOpen}
                aria-controls="home-snoozed-list"
                onClick={() => setSnoozeShelfOpen((open) => !open)}
              >
                已暂缓 {snoozedItems.length} 项 · {snoozeShelfOpen ? "收起" : "查看"}
              </button>
            )}
            {items.length >= 2 && (
              <button
                type="button"
                className={`wb-quiet-tab wb-attention__batch-toggle${selectionMode ? " wb-quiet-tab--on" : ""}`}
                aria-pressed={selectionMode}
                onClick={() => onSelectionModeChange(!selectionMode)}
              >
                {selectionMode ? "退出批量" : "批量处理"}
              </button>
            )}
          </div>
        </div>

        {snoozeShelfOpen && snoozedItems.length > 0 && (
          <div className="wb-attention__snooze-panel" id="home-snoozed-list">
            <div className="wb-attention__snooze-panel-head">
              <span>这些提醒约 30 分钟后回来</span>
              <Button variant="ghost" size="sm" onClick={onRestoreAllSnoozed}>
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
              {visibleItems.map((item) => {
                const decisionState = decisionStates.get(item.id);
                const decisionBatchSize = decisionBatchSizes.get(item.id) ?? 1;
                const highlighted = item.id === highlightedItemId;
                const selected = selectedIds.has(item.id);
                const selectable = selectableIds.has(item.id);
                const expanded = expandedItemId === item.id && !selectionMode;
                const tone = attentionToneForKind(item.kind);
                const copy = homeAttentionItemCopy(item);
                const detailId = `attention-detail-${item.id.replace(/[^a-zA-Z0-9_-]/g, "-")}`;
                const decisionActionsVisible = item.kind === "approval" && (!decisionState || decisionState.status === "failed");
                const time = formatRelativeTime(item.createdAt);
                const toggle = () => {
                  onHighlight(item.id);
                  setExpandedItemId((current) => current === item.id ? null : item.id);
                };
                return (
                  <m.li
                    className={`wb-attention__item wb-attention__item--${item.kind}${highlighted ? " wb-attention__item--active" : ""}${selectionMode ? " wb-attention__item--selection" : ""}${selected ? " wb-attention__item--selected" : ""}${expanded ? " wb-attention__item--expanded" : ""}`}
                    key={item.id}
                    data-attention-item-id={item.id}
                    aria-current={highlighted ? "true" : undefined}
                    aria-selected={selectionMode ? selected : undefined}
                    layout="position"
                    initial={false}
                    exit={{ opacity: 0, height: 0, minHeight: 0, marginTop: 0, marginBottom: 0 }}
                    transition={SPRING_GENTLE}
                  >
                    <div
                      className="wb-attention__row pd-row"
                      onClick={(event) => {
                        if (event.target instanceof Element && event.target.closest("button, a, input, label, summary")) return;
                        if (selectionMode && selectable) onToggleSelection(item);
                        else if (!selectionMode) toggle();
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
                            <PaperIcon name="tick" size={11} />
                          </span>
                        </label>
                      )}
                      <Avatar actor={item.actor?.kind === "agent" ? "cloud" : "human"} name={item.actor?.name ?? item.roomName} />
                      <StatusDot kind={item.kind === "needsReview" ? "done" : "attention"} className="wb-attention__status-dot" />
                      <div className="wb-attention__text">
                        <p>
                          {item.actor && item.action ? (
                            <><b>{item.actor.name}</b> {item.action} <span className="wb-attention__where">{item.roomName}</span></>
                          ) : copy.title}
                        </p>
                        {decisionState?.status === "waiting" ? (
                          <div className="wb-attention__pending" role="status">
                            <span>
                              {decisionBatchSize > 1
                                ? `已加入批量处理 · 将${decisionName(decisionState)}`
                                : `已选好「${decisionName(decisionState)}」· 5 秒内可撤销`}
                            </span>
                            {decisionBatchSize === 1 && (
                              <button type="button" className="wb-text-button" onClick={onUndo}>撤销</button>
                            )}
                          </div>
                        ) : decisionState?.status === "submitting" ? (
                          <div className="wb-attention__pending" role="status">
                            <span>正在提交「{decisionName(decisionState)}」…</span>
                          </div>
                        ) : (
                          <small className="wb-attention__meta">
                            <span
                              className="wb-attention__kind-chip"
                              data-tone={tone}
                            >
                              {tone === "review" ? "等你验收" : "等你拍板"}
                            </span>
                            {copy.detail && <span className="wb-attention__detail">{copy.detail}</span>}
                          </small>
                        )}
                      </div>
                      {time && <span className="wb-attention__time">{time}</span>}
                      {!selectionMode && item.kind !== "approval" && (
                        <button
                          type="button"
                          className="wb-attention__snooze wb-text-button"
                          aria-label={`${copy.title}，稍后提醒`}
                          onClick={() => onSnooze(item)}
                        >
                          稍后
                        </button>
                      )}
                      {!selectionMode && (
                        <button
                          type="button"
                          className="wb-attention__expand"
                          aria-label={`${copy.title}，${expanded ? "收起" : "展开"}`}
                          aria-expanded={expanded}
                          aria-controls={detailId}
                          onClick={(event) => {
                            event.stopPropagation();
                            toggle();
                          }}
                        >
                          <PaperIcon name="chev" size={14} />
                        </button>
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
                            <dl className="wb-attention__facts">
                              {attentionFacts(item).map((row) => (
                                <div key={row.label}>
                                  <dt>{row.label}</dt>
                                  <dd>{row.value}</dd>
                                </div>
                              ))}
                            </dl>
                            <div className="wb-attention__actions">
                              <span className="wb-attention__hint">{attentionHint(item)}</span>
                              {item.kind === "approval" ? (
                                <>
                                  <Link className="ui-button ui-button--ghost ui-button--sm wb-attention__action" to={item.href}>进房看</Link>
                                  {decisionActionsVisible && (
                                    <>
                                      <Button
                                        variant="ghost"
                                        size="sm"
                                        className="wb-attention__decide wb-attention__decide--deny"
                                        aria-label={`${copy.title}，拒绝`}
                                        onClick={() => onDecide(item, "deny")}
                                      >
                                        拒绝
                                      </Button>
                                      <Button
                                        variant="primary"
                                        size="sm"
                                        className="wb-attention__decide wb-attention__decide--approve"
                                        aria-label={`${copy.title}，同意`}
                                        onClick={() => onDecide(item, "approve")}
                                      >
                                        {item.actor?.kind === "agent" ? "同意接入" : "同意加入"}
                                      </Button>
                                    </>
                                  )}
                                </>
                              ) : (
                                <Link className="ui-button ui-button--primary ui-button--sm wb-attention__action" to={item.href}>
                                  {item.primaryLabel}
                                </Link>
                              )}
                            </div>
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
  );
}
