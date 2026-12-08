import { useEffect, useId, useState } from "react";
import { LoaderCircle } from "lucide-react";
import { Glass } from "glisse";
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
  error?: string;
  onDecide: (request: PendingRequest, allow: boolean) => void;
}

function glanceText(request: PendingRequest, encrypted: boolean): string {
  if (request.kind === "agent") return "同意后会占用一个助手席位；拒绝后不会进入。";
  if (encrypted) return "同意后可以进房；加密内容要等你这边确认后才可见。拒绝后不会进入。";
  return "同意后可以进房一起协作；拒绝后不会进入。";
}

function detailText(request: PendingRequest, encrypted: boolean): string {
  if (request.kind === "agent") return "你之后仍可在成员里暂停或移出这位助手。";
  if (encrypted) return `房主设备完成确认前，${request.displayName}看不到加密聊天。你之后仍可在成员里调整或移出。`;
  return "你之后仍可在成员里调整角色或移出。";
}

export function InlineDecisionCard({ request, canDecide, busy, encrypted, syncingName, error = "", onDecide }: InlineDecisionCardProps) {
  const syncing = decisionSyncingMatches(request, syncingName);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const detailsId = useId();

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

  return <section className={`wb-decision-card${syncing ? " wb-decision-card--syncing" : ""}`}
    aria-label={`${request.displayName}的加入申请`} data-stream-kind="decision" data-redemption-key={redemptionRequestKey(request)}>
    <Glass variant="regular" className="wb-decision-card__glass" aria-hidden />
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
            <button
              type="button"
              className="wb-decision-card__details-toggle"
              aria-expanded={detailsOpen}
              aria-controls={detailsId}
              onClick={() => setDetailsOpen((open) => !open)}
            >
              {detailsOpen ? "收起后果" : "看清后果"}
            </button>
            {detailsOpen ? <p className="wb-decision-card__details" id={detailsId}>{detailText(request, encrypted)}</p> : null}
          </>
        )}
      </div>
    </div>

    {!syncing && (canDecide ? (
      <div className="wb-decision-card__actions">
        <Button variant="secondary" size="sm" disabled={busy} onClick={() => decide(false)}>拒绝</Button>
        <Button size="sm" disabled={busy} onClick={() => decide(true)}>同意</Button>
      </div>
    ) : <p className="wb-decision-card__waiting" role="status">正在等房主处理</p>)}

    {error && <p className="wb-decision-card__error" role="alert">{error}</p>}
  </section>;
}
