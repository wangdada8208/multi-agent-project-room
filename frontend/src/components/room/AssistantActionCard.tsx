import { useId, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import {
  ACTION_CARD_DEFAULT_DETAIL_LINES,
  clipActionDetail,
  extractAssistantActionCard,
  formatActionCardMeta,
  type ActionCardData,
  type ActionStepStatus,
} from "../../lib/domain/actionCards";
import {
  classifyActionCardRisk,
  summarizeActionCardProgress,
} from "../../lib/domain/commandPaletteAndPermissions";
import { StatusDot, type StatusKind } from "../ui/StatusDot";
import { TextShimmer } from "../ui/TextShimmer";
import "./AssistantActionCard.css";

const STEP_DOT_KIND: Record<ActionStepStatus, StatusKind> = {
  done: "done",
  running: "working",
  attention: "attention",
  pending: "idle",
};

const STEP_STATUS_LABEL: Record<ActionStepStatus, string> = {
  done: "已完成",
  running: "进行中",
  attention: "需你留意",
  pending: "待处理",
};

export interface AssistantActionCardProps {
  card: ActionCardData;
  defaultOpen?: boolean;
  maxDetailLines?: number;
}

export interface AssistantMessageBodyProps {
  text: string;
  renderMarkdown: (text: string) => ReactNode;
}

export function AssistantMessageBody({ text, renderMarkdown }: AssistantMessageBodyProps) {
  const actionCard = extractAssistantActionCard(text);
  if (!actionCard) return <>{renderMarkdown(text)}</>;
  return (
    <>
      <AssistantActionCard card={actionCard.card} />
      {actionCard.remainderText && renderMarkdown(actionCard.remainderText)}
    </>
  );
}

export function AssistantActionCard({
  card,
  defaultOpen = false,
  maxDetailLines = ACTION_CARD_DEFAULT_DETAIL_LINES,
}: AssistantActionCardProps) {
  const [open, setOpen] = useState(defaultOpen);
  const [showFullDetail, setShowFullDetail] = useState(false);
  const panelId = useId();
  const detailId = useId();
  const meta = formatActionCardMeta(card);
  const clippedDetail = card.rawDetail ? clipActionDetail(card.rawDetail, maxDetailLines) : null;
  const visibleDetail = clippedDetail ? (showFullDetail ? card.rawDetail! : clippedDetail.visible) : "";

  return (
    <section
      className={`wb-action-card wb-action-card--${card.status}${open ? " wb-action-card--open" : ""}`}
      data-stream-kind="action-card"
      data-status={card.status}
      data-risk={classifyActionCardRisk(card).level}
      aria-label={`${card.title}，${meta.statusLabel}，${meta.countLabel}`}
    >
      <button
        type="button"
        className="wb-action-card__summary"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((current) => !current)}
      >
        <StatusDot kind={STEP_DOT_KIND[card.status]} />
        <strong className="wb-action-card__title">{card.title}</strong>
        <span className="wb-action-card__brief">
          {card.status === "running" ? <TextShimmer text={meta.compactSummary} active /> : meta.compactSummary}
        </span>
        <span className={`wb-action-card__badge wb-action-card__badge--${card.status}`}>
          {meta.statusLabel} · {meta.countLabel}
        </span>
        <span className="wb-action-card__chevron" aria-hidden="true">
          <ChevronDown size={15} strokeWidth={2} className="wb-action-card__chevron-icon" />
        </span>
      </button>

      <div
        id={panelId}
        className="wb-action-card__panel"
        data-open={open ? "true" : "false"}
        aria-hidden={!open}
        inert={!open}
      >
        <div className="wb-action-card__panel-inner">
          <div className="wb-action-card__panel-content">
            <ActionCardRiskBar card={card} />
            <ol className="wb-action-card__steps" aria-label="步骤详情">
              {card.steps.map((step) => (
                <li
                  key={step.id}
                  className={`wb-action-card__step wb-action-card__step--${step.status}`}
                  data-step-status={step.status}
                >
                  <span className="wb-action-card__step-dot" aria-hidden="true">
                    <StatusDot kind={STEP_DOT_KIND[step.status]} />
                  </span>
                  <div className="wb-action-card__step-body">
                    <div className="wb-action-card__step-row">
                      <span className="wb-action-card__step-label">
                        {step.status === "running" ? <TextShimmer text={step.label} active /> : step.label}
                      </span>
                      <span className="wb-action-card__step-state">{STEP_STATUS_LABEL[step.status]}</span>
                    </div>
                    {step.detail && <p className="wb-action-card__step-detail">{step.detail}</p>}
                  </div>
                </li>
              ))}
            </ol>

            {clippedDetail && (
              <div className="wb-action-card__detail-wrap">
                <pre id={detailId} className="wb-action-card__detail" tabIndex={0}>
                  <code>{visibleDetail}</code>
                </pre>
                {clippedDetail.clipped && (
                  <button
                    type="button"
                    className="wb-action-card__detail-toggle"
                    aria-expanded={showFullDetail}
                    aria-controls={detailId}
                    onClick={() => setShowFullDetail((current) => !current)}
                  >
                    {showFullDetail ? "收起多余记录" : `展开其余 ${clippedDetail.hiddenLineCount} 行`}
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function ActionCardRiskBar({ card }: { card: ActionCardData }) {
  const risk = classifyActionCardRisk(card);
  if (risk.level === "low") return null;
  const progress = summarizeActionCardProgress(card.steps);
  return (
    <div className={`wb-action-card__risk-bar wb-action-card__risk-bar--${risk.level}`} role="note">
      <strong className="wb-action-card__risk-badge">{risk.badgeLabel}</strong>
      <span>{risk.confirmationHint}</span>
      <span className="wb-action-card__progress-summary">{progress.plainLabel}</span>
    </div>
  );
}
