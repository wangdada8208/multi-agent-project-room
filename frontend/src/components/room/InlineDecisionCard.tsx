import { useEffect, useId, useState } from "react";
import { CheckCircle2, Clock, LoaderCircle, XCircle } from "lucide-react";
import { m, useReducedMotion } from "motion/react";
import { DURATION_FAST_S, EASE_PANEL } from "../motion/curves";
import "../ui/DockCard.css";
import "../ui/glisseCompat";
import {
  decisionImpactSummary,
  formatDecisionReceipt,
  type DecisionResolution,
} from "../../lib/domain/decisionStream";
import type { PendingRequest } from "../../lib/domain/pendingRequests";
import {
  clearApprovedDecisionKey,
  decisionSyncingMatches,
  redemptionRequestKey,
  rememberApprovedDecisionKey,
} from "../../lib/domain/streamItems";
import { Avatar } from "../ui/Avatar";
import { Button } from "../ui/Button";
import "./InlineDecisionCard.css";

export interface InlineDecisionCardProps {
  request: PendingRequest;
  canDecide: boolean;
  busy: boolean;
  encrypted: boolean;
  syncingName?: string;
  variant?: "timeline" | "dock";
  error?: string;
  resolution?: DecisionResolution;
  onDecide: (request: PendingRequest, allow: boolean) => void;
}

function receiptIcon(outcome: DecisionResolution["outcome"]) {
  if (outcome === "approved") return CheckCircle2;
  if (outcome === "denied") return XCircle;
  return Clock;
}

export function InlineDecisionCard({ request, canDecide, busy, encrypted, syncingName, error = "", resolution, onDecide, variant = "timeline" }: InlineDecisionCardProps) {
  const syncing = decisionSyncingMatches(request, syncingName);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const detailsId = useId();
  const reducedMotion = useReducedMotion();
  const dock = variant === "dock";

  useEffect(() => {
    if (!syncing) clearApprovedDecisionKey(request);
  }, [request, syncing]);

  const decide = (allow: boolean) => {
    if (busy || syncing) return;
    if (allow) rememberApprovedDecisionKey(request);
    else clearApprovedDecisionKey(request);
    onDecide(request, allow);
  };
  const summary = decisionImpactSummary(request, encrypted, canDecide);

  if (resolution && !syncing) {
    const receipt = formatDecisionReceipt(resolution, request);
    const ReceiptIcon = receiptIcon(receipt.outcome);
    return (
      <section
        className={`wb-decision-card wb-decision-card--resolved wb-decision-card--${receipt.outcome} ${dock ? "wb-decision-card--dock pd-dock" : "wb-decision-card--timeline strip"}`}
        data-stream-kind="decision-receipt"
        data-decision-outcome={receipt.outcome}
        data-redemption-key={redemptionRequestKey(request)}
        aria-label={`${receipt.outcomeLabel}：${receipt.headline}`}
      >
        <div className="wb-decision-card__main">
          <span className={`wb-decision-card__receipt-icon wb-decision-card__receipt-icon--${receipt.outcome}`} aria-hidden="true">
            <ReceiptIcon size={18} strokeWidth={2} />
          </span>
          <div className="wb-decision-card__copy">
            <strong className="wb-decision-card__receipt-headline">
              <span>{receipt.headline}</span>
              <span className={`wb-decision-card__outcome-pill wb-decision-card__outcome-pill--${receipt.outcome}`}>
                {receipt.outcomeLabel}
              </span>
            </strong>
            <p className="wb-decision-card__receipt-meta">{receipt.detailLine}</p>
            <button
              type="button"
              className="wb-decision-card__details-toggle"
              aria-expanded={detailsOpen}
              aria-controls={detailsId}
              onClick={() => setDetailsOpen((open) => !open)}
            >
              {detailsOpen ? "收起详情" : "看详情"}
            </button>
            {detailsOpen ? (
              <p className="wb-decision-card__details" id={detailsId}>
                {summary.facts.map(([term, description]) => (
                  <span className="wb-decision-card__fact" key={term}>
                    <span className="wb-decision-card__fact-term">{term}</span>
                    <span className="wb-decision-card__fact-copy">{description}</span>
                  </span>
                ))}
              </p>
            ) : null}
          </div>
        </div>
      </section>
    );
  }

  return <section className={`wb-decision-card${syncing ? " wb-decision-card--syncing" : ""} ${dock ? "wb-decision-card--dock pd-dock pd-dock--attention" : "wb-decision-card--timeline strip"}`}
    role={dock ? "region" : undefined} data-beam={dock && canDecide && !syncing}
    data-glass-scope={dock ? "chrome" : undefined}
    aria-busy={busy || syncing || undefined}
    data-reduced-motion={reducedMotion ? "true" : undefined}
    aria-label={dock ? "等你拍板" : `${summary.applicantName}的加入申请`} data-stream-kind="decision" data-redemption-key={redemptionRequestKey(request)}>
    <div className="wb-decision-card__main">
      <Avatar actor={request.kind === "agent" ? "cloud" : "human"} name={summary.applicantName} />
      <div className="wb-decision-card__copy">
        <div className="wb-decision-card__eyebrow">{syncing ? "正在同步" : summary.eyebrow}</div>
        {syncing ? (
          <>
            <strong className="wb-decision-card__status" role="status">
              <LoaderCircle size={16} className="wb-spin" aria-hidden="true" />
              正在让对方进入加密房间…
            </strong>
            <p>为 {syncingName} 准备好后，这张卡片会自动消失。</p>
          </>
        ) : (
          <>
            <strong>{summary.actionTitle}</strong>
            <p>{summary.impactLine}</p>
            <small>{summary.applicantKind} · 通过邀请链接</small>
            <m.div layoutId={reducedMotion || !detailsOpen ? undefined : `wb-decision-detail-${redemptionRequestKey(request)}`}
              layout={reducedMotion ? undefined : "size"}
              transition={{ duration: reducedMotion ? 0 : DURATION_FAST_S, ease: EASE_PANEL }}>
              <button
                type="button"
                className="wb-decision-card__details-toggle"
                aria-expanded={detailsOpen}
                aria-controls={detailsId}
                onClick={() => setDetailsOpen((open) => !open)}
              >
                {detailsOpen ? "收起详情" : "看详情"}
              </button>
              {detailsOpen ? <p className="wb-decision-card__details" id={detailsId}>
                  {summary.facts.map(([term, description]) => (
                    <span className="wb-decision-card__fact" key={term}>
                      <span className="wb-decision-card__fact-term">{term}</span>
                      <span className="wb-decision-card__fact-copy">{description}</span>
                    </span>
                  ))}
                </p> : null}
            </m.div>
          </>
        )}
      </div>
    </div>

    {!syncing && (canDecide ? (
      <div className="wb-decision-card__actions">
        <Button variant="ghost" size="sm" disabled={busy} aria-label={`拒绝${request.displayName}加入`} onClick={() => decide(false)}>拒绝</Button>
        <Button size="sm" disabled={busy} aria-label={`同意${request.displayName}加入`} onClick={() => decide(true)}>同意</Button>
      </div>
    ) : <p className="wb-decision-card__waiting" role="status">正在等房主处理</p>)}

    {error && <p className="wb-decision-card__error" role="alert">{error}</p>}
  </section>;
}
