import { ShieldAlert } from "lucide-react";
import type { PendingRequest } from "../../lib/domain/pendingRequests";
import { Button } from "../ui/Button";
import { Tag } from "../ui/Tag";
import "./MessageStream.css";

export interface PendingActions {
  busy: boolean;
  error: string;
  onDecide: (request: PendingRequest, approved: boolean) => void;
}

export function RequestActions({ request, busy, onDecide, minimal = false }: Pick<PendingActions, "busy" | "onDecide"> & { request: PendingRequest; minimal?: boolean }) {
  return <div className="wb-request-actions">
    <Button variant={minimal ? "ghost" : "secondary"} size="sm" disabled={busy} onClick={() => onDecide(request, false)}>拒绝</Button>
    <Button size="sm" disabled={busy} onClick={() => onDecide(request, true)}>批准入房</Button>
  </div>;
}

export function PendingRequestBanner({ request, busy, error, onDecide }: PendingActions & { request: PendingRequest }) {
  const kindLabel = request.kind === "agent" ? "助手申请加入" : "成员申请加入";
  return (
    <section className="wb-pending-banner" role="region" aria-label={`待处理的入房申请：${request.displayName}`} aria-busy={busy || undefined}>
      <span className="wb-pending-banner__icon" aria-hidden="true">
        <ShieldAlert size={17} strokeWidth={1.9} />
      </span>
      <div className="wb-pending-banner__copy">
        <div className="wb-pending-banner__title-row">
          <Tag tone="warn">等你拍板</Tag>
          <strong>{request.displayName}</strong>
          <small>{kindLabel}</small>
        </div>
        <p>同意后，这位{request.kind === "agent" ? "助手" : "成员"}才能进入本房加密对话。你随时可以在成员页调整。</p>
        {error && <p className="wb-pending-banner__error" role="alert">{error}</p>}
      </div>
      <RequestActions request={request} busy={busy} onDecide={onDecide} />
    </section>
  );
}
