import "../ui/glisseCompat";
import { Glass } from "glisse";
import { AlertCircle, ArrowRight, Check, ClipboardCheck, Hand, RotateCcw, X } from "lucide-react";
import { Link } from "react-router-dom";
import type { AttentionDecisionState, AttentionItemVm } from "../../lib/domain/attentionQueue";
import { Button } from "../ui/Button";
import "./AttentionStrip.css";

const itemIcons = {
  approval: Hand,
  blocked: AlertCircle,
  needsReview: ClipboardCheck,
} as const;

const EMPTY_DECISIONS: ReadonlyMap<string, AttentionDecisionState> = new Map();
const EMPTY_SNOOZED: readonly AttentionItemVm[] = [];

function nonEmptyAttentionItems(items: readonly AttentionItemVm[]): readonly AttentionItemVm[] | null {
  if (items.length === 0) return null;
  return items;
}

function decisionName(state: AttentionDecisionState): "同意" | "拒绝" {
  return state.decision === "approve" ? "同意" : "拒绝";
}

export function AttentionStrip({
  items,
  snoozedItems = EMPTY_SNOOZED,
  highlightedItemId,
  decisionStates = EMPTY_DECISIONS,
  undoLabel = null,
  onHighlight,
  onDecide,
  onSnooze,
  onRestoreSnoozed,
  onUndo,
}: {
  items: readonly AttentionItemVm[];
  snoozedItems?: readonly AttentionItemVm[];
  highlightedItemId: string | null;
  decisionStates?: ReadonlyMap<string, AttentionDecisionState>;
  undoLabel?: string | null;
  onHighlight: (itemId: string) => void;
  onDecide: (item: Extract<AttentionItemVm, { kind: "approval" }>, decision: "approve" | "deny") => void;
  onSnooze: (item: AttentionItemVm) => void;
  onRestoreSnoozed: (item: AttentionItemVm) => void;
  onUndo: () => void;
}) {
  const visibleItems = nonEmptyAttentionItems(items);
  const snoozedTray = snoozedItems.length > 0 ? (
    <details className="wb-attention__snoozed">
      <summary>
        <span>稍后提醒 {snoozedItems.length} 件</span>
        <small>30 分钟后回来</small>
      </summary>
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
    </details>
  ) : null;
  if (!visibleItems) return snoozedTray;

  return (
    <>
      <section className="wb-attention" aria-label="等你处理">
      <Glass variant="regular" className="wb-glass-bg" aria-hidden="true" />
      <div className="wb-attention__head">
        <div className="wb-attention__titleline">
          <strong>等你处理</strong>
          <span>{items.length > 0 ? `${items.length} 件` : "已清空"}</span>
        </div>
        {items.length > 0 && (
          <p className="wb-attention__keys" aria-label="键盘操作提示">
            <kbd>J</kbd>/<kbd>K</kbd> 选择 · <kbd>Enter</kbd> 打开 · <kbd>A</kbd>/<kbd>R</kbd> 拍板 · <kbd>S</kbd> 稍后 · <kbd>U</kbd> 撤销
          </p>
        )}
        {undoLabel && (
          <div className="wb-attention__undo" role="status">
            <span>{undoLabel}</span>
            <Button variant="ghost" size="sm" onClick={onUndo}>
              <RotateCcw size={14} strokeWidth={1.9} aria-hidden="true" />
              撤销
            </Button>
          </div>
        )}
      </div>
      {visibleItems && (
        <ul className="wb-attention__list">
          {visibleItems.map((item) => {
            const Icon = itemIcons[item.kind];
            const decisionState = decisionStates.get(item.id);
            const highlighted = item.id === highlightedItemId;
            return (
              <li
                className={`wb-attention__item wb-attention__item--${item.kind}${highlighted ? " wb-attention__item--active" : ""}`}
                key={item.id}
                data-attention-item-id={item.id}
                aria-current={highlighted ? "true" : undefined}
                onClick={(event) => {
                  if (event.target instanceof HTMLElement && event.target.closest("button, a, summary")) return;
                  onHighlight(item.id);
                }}
              >
                <span className="wb-attention__mark" aria-hidden="true">
                  <Icon size={16} strokeWidth={1.9} />
                </span>
                <div className="wb-attention__text">
                  <p>{item.title}</p>
                  {item.detail && <small>{item.detail}</small>}
                </div>
                <div className="wb-attention__actions">
                  {item.kind === "approval" ? (
                    <>
                      {decisionState?.status === "waiting" && (
                        <div className="wb-attention__pending" role="status">
                          <span>已选好「{decisionName(decisionState)}」· 5 秒内可撤销</span>
                          <Button variant="ghost" size="sm" onClick={onUndo}>
                            撤销
                          </Button>
                        </div>
                      )}
                      {decisionState?.status === "submitting" && (
                        <div className="wb-attention__pending" role="status">
                          <span>正在提交「{decisionName(decisionState)}」…</span>
                        </div>
                      )}
                      {(!decisionState || decisionState.status === "failed") && (
                        <>
                          <Button
                            variant="primary"
                            size="sm"
                            className="wb-attention__decide"
                            aria-label={`${item.title}，同意`}
                            onClick={() => onDecide(item, "approve")}
                          >
                            <Check size={14} strokeWidth={2} aria-hidden="true" />
                            同意
                          </Button>
                          <Button
                            variant="secondary"
                            size="sm"
                            className="wb-attention__decide"
                            aria-label={`${item.title}，拒绝`}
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
                      <Button
                        variant="ghost"
                        size="sm"
                        className="wb-attention__snooze"
                        aria-label={`${item.title}，稍后提醒`}
                        onClick={() => onSnooze(item)}
                      >
                        稍后
                      </Button>
                    </>
                  )}
                </div>
                {decisionState?.status === "failed" && (
                  <div className="wb-attention__error" role="alert">{decisionState.message}</div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      </section>
      {snoozedTray}
    </>
  );
}
