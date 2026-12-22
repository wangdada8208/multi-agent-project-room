import "../ui/DockCard.css";
import "./PermissionsPanel.css";
import { HelperLink } from "../HelperLink";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ExternalLink, ShieldCheck } from "lucide-react";
import {
  isApprovalActionDisabled,
  summarizeApprovalPanelSections,
} from "../../lib/domain/panelShellAndCloudConnect";
import {
  OWNER_APPROVAL_EMPTY_COPY,
  plainConsentScopeLabel,
  plainRuleHitLabel,
  summarizeOwnerConsents,
} from "../../lib/domain/roomPermissionsMembers";
import {
  decideOwnerConsent,
  fetchConsentDetail,
  fetchOwnerConsoleState,
  type OwnerConsentDetail,
  type OwnerConsentSummary,
  type OwnerDecisionAction,
} from "../../lib/ownerConsole";
import { listLocalSeats, type SeatViewLocal } from "../../lib/localHelper";

const STATUS_LABEL: Record<string, string> = {
  pending: "待审批",
  approved: "已批准",
  executing: "执行中",
  awaiting_receipt: "回执待送达",
  completed: "已完成",
  denied: "已拒绝",
  expired: "已过期",
  uncertain: "结果不明",
};

const RESULT_STATUS_LABEL: Record<string, string> = {
  executed: "已执行",
  failed: "执行失败",
  uncertain: "结果不明",
};

function statusLabel(status: string): string {
  return STATUS_LABEL[status] ?? status;
}

function formatTime(iso?: string): string {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  return new Date(ts).toLocaleString();
}

function isExpired(consent: { status: string; expires_at?: string }): boolean {
  if (consent.status !== "pending" || !consent.expires_at) return false;
  const ts = Date.parse(consent.expires_at);
  return Number.isFinite(ts) && ts <= Date.now();
}

function paramPreview(value: unknown): string {
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

/** 单条审批卡（纯渲染组件，便于测试）。 */
export function ConsentCard({
  consent,
  detail,
  expanded,
  busy,
  onToggleDetail,
  onDecide,
}: {
  consent: OwnerConsentSummary;
  detail?: OwnerConsentDetail | "loading" | { error: string };
  expanded: boolean;
  busy: boolean;
  onToggleDetail: () => void;
  onDecide: (action: OwnerDecisionAction) => void;
}) {
  const expired = isExpired(consent);
  const canDecide = consent.status === "pending" && !expired;
  const canDeny = canDecide || consent.status === "approved";
  const canResend = consent.status === "awaiting_receipt";
  const actionDisabled = (action: "approve" | "deny" | "resend") =>
    isApprovalActionDisabled(action, consent.status, expired, busy);
  const preview = detail && detail !== "loading" && !("error" in detail) ? detail.params : undefined;
  const previewError =
    detail && detail !== "loading" && "error" in detail ? detail.error : undefined;

  const plainTitle = plainConsentScopeLabel(consent.scope);
  const plainRuleHit = plainRuleHitLabel(consent.rule_hit);
  const toneClass =
    consent.status === "completed"
      ? "permissions-pill--ok"
      : consent.status === "denied" || expired || consent.status === "uncertain"
        ? "permissions-pill--danger"
        : "permissions-pill--warn";

  return (
    <article
      className={`owner-approval-card${canDecide ? " owner-approval-card--pending" : ""}`}
      data-beam={canDecide}
    >
      <div className="owner-approval-card__top">
        <strong className="owner-approval-card__title">{plainTitle}</strong>
        {consent.kind === "action" && (
          <span className="permissions-pill permissions-pill--neutral">外部动作</span>
        )}
        {consent.source === "trigger" && (
          <span
            className="permissions-pill permissions-pill--neutral"
            title="由本机触发器自动发起，不是群内请示"
          >
            触发器发起
          </span>
        )}
        <span className={`permissions-pill ${toneClass}`}>
          {expired ? "已过期" : statusLabel(consent.status)}
        </span>
        <button
          type="button"
          className="btn btn-ghost btn-sm owner-approval-card__toggle"
          onClick={onToggleDetail}
          aria-expanded={expanded}
          aria-label={expanded ? `收起 ${plainTitle} 详情` : `展开 ${plainTitle} 详情`}
        >
          {expanded ? "收起" : "详情"}
        </button>
      </div>

      <div className="owner-approval-card__purpose">{consent.purpose || "（无说明）"}</div>

      <div className="owner-approval-card__meta">
        <span>发起方：{consent.requester}</span>
        {plainRuleHit && <span>{plainRuleHit}</span>}
        {consent.account_id && <span>账户：{consent.account_id}</span>}
        {consent.expires_at && formatTime(consent.expires_at) && (
          <span>到期：{formatTime(consent.expires_at)}</span>
        )}
      </div>

      {consent.result_status && (
        <div className="owner-approval-card__meta">
          <span>执行结果：{RESULT_STATUS_LABEL[consent.result_status] ?? consent.result_status}</span>
          {consent.result_receipt && (
            <span>
              回执：<code>{consent.result_receipt}</code>
            </span>
          )}
          {(consent.resend_count ?? 0) > 0 && <span>已重发 {consent.resend_count} 次</span>}
        </div>
      )}
      {consent.result_summary && (
        <div className="owner-approval-card__meta">{consent.result_summary}</div>
      )}

      {expanded && (
        <div className="owner-approval-card__detail">
          {detail === "loading" && <span className="owner-approval-card__meta">读取动作详情…</span>}
          {previewError && <span className="panel-error">{previewError}</span>}
          {preview &&
            (Object.keys(preview).length === 0 ? (
              <span className="owner-approval-card__meta">该请求没有附加执行参数。</span>
            ) : (
              Object.entries(preview).map(([key, value]) => (
                <div key={key} className="owner-approval-card__param-row">
                  <code className="owner-approval-card__param-key">{key}:</code>
                  <span className="owner-approval-card__param-val">{paramPreview(value)}</span>
                </div>
              ))
            ))}
          {consent.params_hash && (
            <span className="owner-approval-card__hash">
              参数哈希：<code>{consent.params_hash.slice(0, 16)}…</code>
            </span>
          )}
        </div>
      )}

      {(canDecide || canDeny || canResend || consent.status === "uncertain") && (
        <div className="owner-approval-card__actions">
          {canDecide && (
            <button
              type="button"
              className="btn btn-primary btn-sm owner-approval-card__btn"
              disabled={actionDisabled("approve")}
              onClick={() => onDecide("approve")}
            >
              批准
            </button>
          )}
          {canDeny && (
            <button
              type="button"
              className="btn btn-ghost btn-sm owner-approval-card__btn"
              disabled={actionDisabled("deny")}
              onClick={() => onDecide("deny")}
            >
              拒绝
            </button>
          )}
          {canResend && (
            <button
              type="button"
              className="btn btn-ghost btn-sm owner-approval-card__btn"
              disabled={actionDisabled("resend")}
              onClick={() => onDecide("resend")}
              title="重发已签名的回执信封；不会重新执行外部动作"
            >
              重发回执
            </button>
          )}
          {consent.status === "uncertain" && (
            <span className="owner-approval-card__uncertain">
              该动作结果不明，需人工对账确认——不会自动重试。
            </span>
          )}
        </div>
      )}

      <details className="permissions-tech-details">
        <summary className="permissions-tech-details__summary">技术详情</summary>
        <div className="permissions-tech-details__body">
          <span>
            操作标识：<code>{consent.scope}</code>
          </span>
          {consent.rule_hit && (
            <span>
              命中规则：<code>{consent.rule_hit}</code>
            </span>
          )}
        </div>
      </details>
    </article>
  );
}

interface ConsoleSection {
  seat: SeatViewLocal;
  status: "loading" | "ok" | "unreachable";
  error?: string;
  role?: string;
  consents: OwnerConsentSummary[];
}

export interface OwnerApprovalPanelProps {
  roomId: string;
  fetchImpl?: typeof fetch;
  listSeats?: (fetchImpl: typeof fetch) => Promise<SeatViewLocal[]>;
  pollMs?: number;
}

/**
 * WP2 房主审批面板：只连各席位在本机的审批控制台（127.0.0.1:{consolePort}，
 * X-MAPR-Owner 头），动作参数不经过 Hub。
 * 浏览器若无法直接访问（控制台仅允许回环来源），面板如实提示并给出控制台地址。
 */
export function OwnerApprovalPanel({
  roomId,
  fetchImpl = fetch,
  listSeats = listLocalSeats,
  pollMs = 5000,
}: OwnerApprovalPanelProps) {
  const [helperDown, setHelperDown] = useState(false);
  const [sections, setSections] = useState<ConsoleSection[]>([]);
  const [details, setDetails] = useState<Record<string, OwnerConsentDetail | "loading" | { error: string }>>({});
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const mountedRef = useRef(true);
  const decideInFlightRef = useRef<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const consentSummary = useMemo(
    () => summarizeOwnerConsents(sections.flatMap((section) => section.consents)),
    [sections],
  );
  const sectionSummary = useMemo(() => summarizeApprovalPanelSections(sections), [sections]);

  const refresh = useCallback(async () => {
    let seats: SeatViewLocal[];
    try {
      seats = await listSeats(fetchImpl);
    } catch {
      if (!mountedRef.current) return;
      setHelperDown(true);
      setSections([]);
      return;
    }
    if (!mountedRef.current) return;
    setHelperDown(false);
    const roomSeats = seats.filter((s) => s.roomId === roomId && s.consolePort > 0);
    const unique = new Map<number, SeatViewLocal>();
    for (const s of roomSeats) unique.set(s.consolePort, s);

    const next: ConsoleSection[] = await Promise.all(
      [...unique.values()].map(async (seat) => {
        try {
          const state = await fetchOwnerConsoleState(seat.consolePort, fetchImpl);
          return {
            seat,
            status: "ok" as const,
            role: state.role,
            consents: state.consents ?? [],
          };
        } catch (err) {
          return {
            seat,
            status: "unreachable" as const,
            error: err instanceof Error ? err.message : "无法访问本机审批控制台",
            consents: [],
          };
        }
      }),
    );
    if (mountedRef.current) setSections(next);
  }, [fetchImpl, listSeats, roomId]);

  useEffect(() => {
    void refresh();
    if (pollMs <= 0) return;
    const timer = setInterval(() => void refresh(), pollMs);
    return () => clearInterval(timer);
  }, [refresh, pollMs]);

  async function toggleDetail(port: number, requestId: string) {
    if (expandedId === requestId) {
      setExpandedId(null);
      return;
    }
    setExpandedId(requestId);
    setDetails((prev) => (prev[requestId] ? prev : { ...prev, [requestId]: "loading" }));
    try {
      const detail = await fetchConsentDetail(port, requestId, fetchImpl);
      setDetails((prev) => ({ ...prev, [requestId]: detail }));
    } catch (err) {
      setDetails((prev) => ({
        ...prev,
        [requestId]: { error: err instanceof Error ? err.message : "读取动作详情失败" },
      }));
    }
  }

  async function decide(port: number, consent: OwnerConsentSummary, action: OwnerDecisionAction) {
    if (decideInFlightRef.current === consent.request_id) return;
    decideInFlightRef.current = consent.request_id;
    setBusyId(consent.request_id);
    setActionFeedback(null);
    try {
      const result = await decideOwnerConsent(port, consent.request_id, action, fetchImpl);
      if (!mountedRef.current) return;
      if (result.ok) {
        setActionFeedback({
          kind: "ok",
          text:
            action === "approve" ? "已批准" : action === "deny" ? "已拒绝" : "已请求重发回执",
        });
        void refresh();
      } else {
        setActionFeedback({ kind: "err", text: result.reason ?? "操作未完成" });
      }
    } catch (err) {
      if (mountedRef.current) {
        setActionFeedback({
          kind: "err",
          text: err instanceof Error ? err.message : "操作失败，请重试",
        });
      }
    } finally {
      decideInFlightRef.current = null;
      if (mountedRef.current) setBusyId(null);
    }
  }

  return (
    <div className="panel-section owner-approval-panel">
      <p className="owner-approval-panel__intro">
        <ShieldCheck size={15} strokeWidth={1.9} aria-hidden="true" />
        <span>审批只在你本机助手的控制台完成；动作参数（收件人、正文等）不经过 Hub。</span>
      </p>

      {!helperDown && sections.length > 0 && (
        <div className="owner-approval-panel__summary" role="status" aria-live="polite">
          <span>{sectionSummary.headline}</span>
          <span className={`permissions-pill${consentSummary.pending > 0 ? " permissions-pill--warn" : " permissions-pill--ok"}`}>
            {consentSummary.headline}
          </span>
        </div>
      )}

      {helperDown && (
        <div className="owner-approval-panel__empty">
          {OWNER_APPROVAL_EMPTY_COPY.helperDown}
        </div>
      )}

      {!helperDown && sections.length === 0 && (
        <div className="owner-approval-panel__empty">
          {OWNER_APPROVAL_EMPTY_COPY.noSeats}
        </div>
      )}

      {sections.map((section) => (
        <section key={section.seat.seatId} className="owner-approval-panel__section">
          <div className="owner-approval-panel__section-head">
            <strong className="owner-approval-panel__agent">{section.seat.agentKey}</strong>
            {section.role === "observer" && (
              <span className="permissions-pill permissions-pill--neutral">只读</span>
            )}
          </div>

          {section.status === "unreachable" && (
            <div className="owner-approval-panel__empty owner-approval-panel__unreachable">
              <span>{section.error}。</span>
              <span>
                如需审批，请在运行该助手的电脑上打开
                <HelperLink
                  action={{ approvalPort: section.seat.consolePort }}
                  rel="noreferrer"
                  className="owner-approval-panel__link"
                >
                  本机审批控制台
                  <ExternalLink size={12} aria-hidden="true" />
                </HelperLink>
              </span>
            </div>
          )}

          {section.status === "ok" && section.consents.length === 0 && (
            <div className="owner-approval-panel__empty">
              {OWNER_APPROVAL_EMPTY_COPY.noConsents}
            </div>
          )}

          {section.consents.map((consent) => (
            <ConsentCard
              key={consent.request_id}
              consent={consent}
              detail={details[consent.request_id]}
              expanded={expandedId === consent.request_id}
              busy={busyId === consent.request_id}
              onToggleDetail={() =>
                void toggleDetail(section.seat.consolePort, consent.request_id)
              }
              onDecide={(action) => void decide(section.seat.consolePort, consent, action)}
            />
          ))}
        </section>
      ))}

      {actionFeedback && (
        <p role={actionFeedback.kind === "ok" ? "status" : "alert"} aria-live="polite"
          className={`${actionFeedback.kind === "ok" ? "ok-text" : "panel-error"} permissions-feedback-text`}>
          {actionFeedback.text}
        </p>
      )}
    </div>
  );
}
