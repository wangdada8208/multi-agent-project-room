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
