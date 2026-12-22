import { useState } from "react";
import {
  getRoomTabEmptyState,
  resolveRoomRuleActionSummary,
} from "../../../domain/uiPrimitivesAndRoomTabsUx";
import { PermissionsPanel, type PermissionsPanelProps } from "../../panels/PermissionsPanel";
import { Button } from "../../ui/Button";
import { ConfirmInline } from "../../ui/ConfirmInline";
import { EncryptionDetails, type EncryptionDetailsProps } from "../E2eeBadge";
import { RoutinesPanel } from "../../panels/RoutinesPanel";
import type { HubSeatView } from "../../../lib/localHelper";

export function RulesTab({ permissions, encryption, seats = [], onDelete, onLeave, deleting, error }: {
  permissions: PermissionsPanelProps;
  encryption?: EncryptionDetailsProps;
  seats?: readonly HubSeatView[];
  onDelete: () => void;
  onLeave: () => void;
  deleting: boolean;
  error: string;
}) {
  const routineAssistants = seats
    .filter((seat) => seat.group_status !== "removed")
    .map((seat) => ({
      id: seat.seat_id,
      name: seat.agent_display_name?.trim() || seat.seat_id,
      source: (seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" : "local") as "cloud" | "local",
    }));
  const [confirm, setConfirm] = useState<"leave" | "delete" | null>(null);
  const rulesHint = getRoomTabEmptyState("rules");
  const confirmSummary = confirm ? resolveRoomRuleActionSummary(confirm) : null;
  return <div className="wb-tab-content">
    {encryption && <section className="wb-panel-card" aria-label="加密详情"><EncryptionDetails {...encryption} /></section>}
    <section className="wb-panel-card" aria-label="房间规则">
      <h3>房间规则</h3>
      <p>{rulesHint.description}</p>
      {permissions.isOwner && <PermissionsPanel {...permissions} section="rules" />}
      {!permissions.isOwner && permissions.room?.settings_json == null && <p className="wb-muted">服务器暂未提供此房间的规则详情。</p>}
    </section>
    <RoutinesPanel enabled roomId={permissions.roomId} assistants={routineAssistants} isOwner={Boolean(permissions.isOwner)} settings={permissions.room?.settings_json ?? null} />
    <section className="wb-panel-card" aria-label="房间操作">
      <h3>房间操作</h3>
      {error && <p className="wb-error" role="alert">{error}</p>}
      {confirm && confirmSummary ? <ConfirmInline
        kind={confirmSummary.confirmKind}
        confirmLabel={confirmSummary.confirmLabel}
        loading={deleting}
        onCancel={() => setConfirm(null)}
        onConfirm={confirm === "delete" ? onDelete : onLeave}
      >
        {confirmSummary.description}
      </ConfirmInline> : <div className="wb-actions">
        <Button variant="secondary" size="sm" onClick={() => setConfirm("leave")}>离开房间</Button>
        {permissions.isOwner && <Button variant="danger" size="sm" onClick={() => setConfirm("delete")}>删除房间</Button>}
      </div>}
    </section>
  </div>;
}
