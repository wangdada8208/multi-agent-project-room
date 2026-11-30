import type { PendingRequest } from "../../lib/domain/pendingRequests";
import { Button } from "../ui/Button";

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

export function PendingRequestBanner({ isOwner, requests, syncing, onOpen, ...actions }: PendingActions & {
  isOwner: boolean;
  requests: readonly PendingRequest[];
  syncing?: string;
  onOpen: () => void;
}) {
  if (!isOwner || (!requests.length && !syncing && !actions.error)) return null;
  return <section className="wb-pending wb-pending--compact" aria-label="待审批申请">
    {requests.length > 0 && <button type="button" className="wb-pending__jump" onClick={onOpen}>
      {requests.length} 件等你拍板
    </button>}
    {syncing && <span className="wb-pending__sync" role="status">正在让对方进入加密房间…</span>}
    {actions.error && <p className="wb-error" role="alert">{actions.error}</p>}
  </section>;
}
