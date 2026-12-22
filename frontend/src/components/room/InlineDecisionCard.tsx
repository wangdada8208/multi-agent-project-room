import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Clock, LoaderCircle, XCircle } from "lucide-react";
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

export function InlineDecisionCard({ request, canDecide, busy, encrypted, syncingName, error = "", resolution, onDecide, variant = "timeline" }: InlineDecisionCardProps) {
  const syncing = decisionSyncingMatches(request, syncingName);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const detailsId = useId();
  const checkPathRef = useRef<SVGPathElement>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const dock = variant === "dock";
  const isResolved = Boolean(resolution && !syncing);
  const receipt = isResolved && resolution ? formatDecisionReceipt(resolution, request) : null;

  useEffect(() => {
    if (!syncing) clearApprovedDecisionKey(request);
  }, [request, syncing]);

  useLayoutEffect(() => {
    if (receipt?.outcome !== "approved") return;
    const path = checkPathRef.current;
    if (!path || typeof path.getTotalLength !== "function") return;
    const length = Math.ceil(path.getTotalLength()) + 1;
    path.setAttribute("stroke-dasharray", String(length));
    path.setAttribute("stroke-dashoffset", String(length));
  }, [receipt?.outcome]);

  useEffect(() => {
    const el = errorRef.current;
    if (!error || !el) return;
    el.classList.remove("is-shaking");
    void el.offsetWidth;
    el.classList.add("is-shaking");
    const timer = window.setTimeout(() => {
      el.classList.remove("is-shaking");
    }, 420);
    return () => window.clearTimeout(timer);
  }, [error]);

  const decide = (allow: boolean) => {
    if (busy || syncing) return;
    if (allow) rememberApprovedDecisionKey(request);
    else clearApprovedDecisionKey(request);
    onDecide(request, allow);
  };
  const summary = decisionImpactSummary(request, encrypted, canDecide);

  const sectionClassName = isResolved && receipt
    ? `wb-decision-card wb-decision-card--resolved wb-decision-card--${receipt.outcome} ${dock ? "wb-decision-card--dock pd-dock" : "wb-decision-card--timeline strip"}`
    : `wb-decision-card${syncing ? " wb-decision-card--syncing" : ""} ${dock ? "wb-decision-card--dock pd-dock pd-dock--attention" : "wb-decision-card--timeline strip"}`;

  return (
    <section
      className={sectionClassName}
      role={!isResolved && dock ? "region" : undefined}
      data-beam={isResolved ? undefined : dock && canDecide && !syncing}
      data-glass-scope={!isResolved && dock ? "chrome" : undefined}
      aria-busy={!isResolved && (busy || syncing) ? true : undefined}
      data-stream-kind={isResolved ? "decision-receipt" : "decision"}
      data-decision-outcome={receipt?.outcome}
      data-redemption-key={redemptionRequestKey(request)}
      aria-label={isResolved && receipt ? `${receipt.outcomeLabel}：${receipt.headline}` : (dock ? "等你拍板" : `${summary.applicantName}的加入申请`)}
    >
      {isResolved && receipt ? (
        <div className="wb-decision-card__main">
          <span
            className={`wb-decision-card__receipt-icon wb-decision-card__receipt-icon--${receipt.outcome}${receipt.outcome === "approved" ? " t-check" : ""}`}
            aria-hidden="true"
          >
            {receipt.outcome === "approved" ? (
              <svg className="wb-decision-card__check-svg" width="18" height="18" viewBox="0 0 20 20" fill="none">
                <path
                  ref={checkPathRef}
                  className="t-check__path"
                  d="M4.5 10.5l3.5 3.5 7.5-8"
                  stroke="currentColor"
                  strokeWidth="2.2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            ) : receipt.outcome === "denied" ? (
              <XCircle size={18} strokeWidth={2} />
            ) : (
              <Clock size={18} strokeWidth={2} />
            )}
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
      ) : (
        <>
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
                  <div className="wb-decision-card__details-wrap">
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

          {error && <p ref={errorRef} className="wb-decision-card__error is-error" role="alert">{error}</p>}
        </>
      )}
    </section>
  );
}
