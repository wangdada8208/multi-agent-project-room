import { useEffect, useId, useState } from "react";
import { LoaderCircle } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import "../ui/DockCard.css";
import "../ui/glisseCompat";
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
  onDecide: (request: PendingRequest, allow: boolean) => void;
}

function glanceText(request: PendingRequest, encrypted: boolean): string {
  if (request.kind === "agent") return "同意后会占用一个助手席位；拒绝后不会进入。";
  if (encrypted) return "同意后可以进房；加密内容要等你这边确认后才可见。拒绝后不会进入。";
  return "同意后可以进房一起协作；拒绝后不会进入。";
}

function detailFacts(request: PendingRequest, encrypted: boolean): Array<[string, string]> {
  if (request.kind === "agent") {
    return [
      ["谁能进来", `${request.displayName} 会使用这个房间的一个助手席位。`],
      ["能做什么", "按你允许的范围在这个房间读取和发言；不能进入其他房间。"],
      ["之后怎么改", "你随时能在成员里暂停或移出这位助手。"],
    ];
  }
  return [
    ["谁能进来", `${request.displayName} 可以加入这个房间一起协作。`],
    ["能看到什么", encrypted ? "房主设备完成确认前，对方看不到加密聊天；确认后只能看到这个房间的内容。" : "对方可以看到这个房间里的协作内容。"],
    ["之后怎么改", "你随时能在成员里调整角色或移出。"],
  ];
}

export function InlineDecisionCard({ request, canDecide, busy, encrypted, syncingName, error = "", onDecide, variant = "timeline" }: InlineDecisionCardProps) {
  const syncing = decisionSyncingMatches(request, syncingName);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const detailsId = useId();
  const reducedMotion = useReducedMotion();
  const dock = variant === "dock";

  useEffect(() => {
    if (!syncing) clearApprovedDecisionKey(request);
  }, [request, syncing]);

  const decide = (allow: boolean) => {
    if (allow) rememberApprovedDecisionKey(request);
    else clearApprovedDecisionKey(request);
    onDecide(request, allow);
  };
  const applicantKind = request.kind === "agent" ? "云端助手" : "协作者";
  const title = request.kind === "agent" ? `${request.displayName} 想使用助手席位` : `${request.displayName} 想加入房间`;

  return <section className={`wb-decision-card${syncing ? " wb-decision-card--syncing" : ""} ${dock ? "wb-decision-card--dock pd-dock pd-dock--attention" : "wb-decision-card--timeline strip"}`}
    role={dock ? "region" : undefined} data-beam={dock && canDecide && !syncing}
    data-glass-scope={dock ? "chrome" : undefined}
    aria-label={dock ? "等你拍板" : `${request.displayName}的加入申请`} data-stream-kind="decision" data-redemption-key={redemptionRequestKey(request)}>
    <div className="wb-decision-card__main">
      <Avatar actor={request.kind === "agent" ? "cloud" : "human"} name={request.displayName} />
      <div className="wb-decision-card__copy">
        <div className="wb-decision-card__eyebrow">{syncing ? "正在同步" : canDecide ? "等你拍板" : "加入申请"}</div>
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
            <strong>{title}</strong>
            <p>{glanceText(request, encrypted)}</p>
            <small>{applicantKind} · 通过邀请链接</small>
            <motion.div layoutId={reducedMotion || !detailsOpen ? undefined : `wb-decision-detail-${redemptionRequestKey(request)}`}
              layout={reducedMotion ? undefined : "size"}
              transition={{ duration: reducedMotion ? 0 : 0.24, ease: [0.32, 0.72, 0, 1] }}>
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
                  {detailFacts(request, encrypted).map(([term, description]) => (
                    <span className="wb-decision-card__fact" key={term}>
                      <span className="wb-decision-card__fact-term">{term}</span>
                      <span className="wb-decision-card__fact-copy">{description}</span>
                    </span>
                  ))}
                </p> : null}
            </motion.div>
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
