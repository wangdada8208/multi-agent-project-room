import { Link } from "react-router-dom";
import { PaperIcon } from "../ui/PaperIcon";
import type { HubActivityFeed } from "../../lib/activityApi";
import type { HubSeatView } from "../../lib/localHelper";
import { trustTierOf } from "../../lib/seatIdentity";
import type { Room } from "../../types/chat";
import { AvatarStack } from "../ui/AvatarStack";
import type { AvatarProps } from "../ui/Avatar";
import { ConfirmInline } from "../ui/ConfirmInline";
import { StatusDot } from "../ui/StatusDot";
import { formatRoomStatusBadge } from "../../lib/domain/homeWorkspace";
import { sanitizeCardSummaryText } from "../../lib/domain/homeAttentionTriage";
import { formatRelativeTime } from "../rooms/templateMeta";
import type { HomeRoomStatusVm } from "./plainStatus";

export interface HomeRoomCardProps {
  room: Room;
  currentUserId?: string | null;
  currentUserName: string;
  pendingCount: number;
  attention?: HomeRoomStatusVm;
  seats?: readonly HubSeatView[];
  activity?: HubActivityFeed | null;
  confirmingDelete: boolean;
  deleting: boolean;
  onRequestDelete: () => void;
  onCancelDelete: () => void;
  onConfirmDelete: () => void;
  /** 已收进已完成：显示恢复入口，语义与删除完全分离。 */
  archived?: boolean;
  onToggleArchived?: () => void;
}


function safeActivitySummary(room: Room, seats: readonly HubSeatView[], activity?: HubActivityFeed | null): { text: string; at: string } {
  const latest = activity?.items?.[0];
  if (latest) {
    const actor = seats.find((seat) => seat.agent_user_id === latest.actor_id)?.agent_display_name
      ?? (latest.actor_kind === "agent" ? "助手" : "成员");
    if (latest.title) return { text: sanitizeCardSummaryText(`${actor} · ${latest.title}`, `${actor} 刚刚更新了动态。`), at: latest.created_at ?? room.created_at };
    if (latest.source === "approval") return { text: `${actor} 发起了一项审批，等你确认。`, at: latest.created_at ?? room.created_at };
    if (latest.source === "task_event") return { text: `${actor} 更新了任务状态。`, at: latest.created_at ?? room.created_at };
    if (latest.kind) return { text: "刚刚有新消息", at: latest.created_at ?? room.created_at };
  }
  if (room.description?.trim()) return { text: sanitizeCardSummaryText(room.description, "加密对话已就绪，点击进入。"), at: room.created_at };
  if (room.transport === "xmtp" && !room.xmtp_group_id) {
    return { text: "还没有消息。进入房间后就能接入助手。", at: room.created_at };
  }
  return { text: "加密对话已就绪，点击进入。", at: room.created_at };
}

export function HomeRoomCard({
  room,
  currentUserId,
  currentUserName,
  pendingCount,
  attention,
  seats = [],
  activity,
  confirmingDelete,
  deleting,
  onRequestDelete,
  onCancelDelete,
  onConfirmDelete,
  archived = false,
  onToggleArchived,
}: HomeRoomCardProps) {
  const isOwner = Boolean(currentUserId && room.created_by === currentUserId);
  const isEncrypted = (room.transport ?? "xmtp") === "xmtp";
  const isGroupReady = Boolean(room.xmtp_group_id);
  const liveSeats = seats.filter((seat) => seat.group_status !== "removed");
  const visibleAttention = attention ?? (pendingCount > 0
    ? { roomId: room.id, kind: "decide" as const, sourceKind: "decide" as const, label: "等你拍板" as const, count: pendingCount }
    : undefined);

  const avatars: (AvatarProps & { id: string })[] = [
    { id: `me-${room.id}`, actor: "me", name: currentUserName, size: "sm" },
  ];
  const otherHumanIds = new Set<string>();
  for (const seat of liveSeats) {
    if (seat.owner_user_id && seat.owner_user_id !== currentUserId) otherHumanIds.add(seat.owner_user_id);
  }
  let humanIndex = 0;
  for (const userId of otherHumanIds) {
    humanIndex += 1;
    avatars.push({ id: `human-${userId}`, actor: "human", name: `协作者 ${humanIndex}`, size: "sm" });
  }
  for (const seat of liveSeats) {
    const tier = seat.trust_tier ?? trustTierOf(seat.kind);
    avatars.push({
      id: `seat-${seat.seat_id}`,
      actor: seat.source === "invite" || tier === "cloud-api" ? "cloud" : "local",
      name: seat.agent_display_name,
      size: "sm",
    });
  }

  const summary = safeActivitySummary(room, liveSeats, activity);
  const statusDotKind = visibleAttention?.kind === "decide" ? "attention" : visibleAttention?.kind === "working" ? "working" : visibleAttention?.kind === "review" ? "done" : "idle";
  const statusTone = visibleAttention?.kind ?? "idle";

  return (
    <article
      className={`wb-room-card pd-card wb-room-card--${statusTone}${archived ? " wb-room-card--archived" : ""}`}
      data-room-status={statusTone}
    >
      <div className="wb-room-card__main">
        <Link className="wb-room-card__row" to={`/rooms/${encodeURIComponent(room.id)}`}>
          <StatusDot kind={statusDotKind} className={`wb-room-card__dot${statusDotKind === "attention" ? " wb-room-card__dot--attention" : ""}`} />
          <div className="wb-room-card__copy">
            <div className="wb-room-card__heading">
              <h3 className="wb-room-card__title">{room.name}</h3>
              {isGroupReady && <span className="wb-room-card__lock" title="已端到端加密" role="img" aria-label="已端到端加密"><PaperIcon name="lock" size={13} /></span>}
              {visibleAttention && <span
                className={`wb-room-card__status wb-room-card__status--${visibleAttention.kind}${visibleAttention.kind === "idle" && liveSeats.length === 0 ? " sr-only" : ""}`}
                data-tone={visibleAttention.kind}
              >
                {formatRoomStatusBadge(visibleAttention)}
              </span>}
              {isEncrypted && !isGroupReady && <span className="sr-only">进入后启用加密</span>}
            </div>
            <p className="wb-room-card__last">{summary.text}</p>
          </div>
          <AvatarStack avatars={avatars} max={4} />
          <time dateTime={summary.at} className="wb-room-card__time">{formatRelativeTime(summary.at) || "刚创建"}</time>
        </Link>
        <div className="wb-room-card__actions">
          {onToggleArchived && (
            <button
              type="button"
              className={`wb-room-card__archive${archived ? " wb-room-card__archive--restore" : ""}`}
              title={archived ? "恢复到房间列表" : "收进已完成"}
              aria-label={archived ? `恢复房间 ${room.name}` : `收进已完成 ${room.name}`}
              onClick={onToggleArchived}
            >
              <PaperIcon name={archived ? "tick" : "archive"} size={15} />
              <span>{archived ? "恢复" : "收进已完成"}</span>
            </button>
          )}
          {isOwner && <button type="button" className="wb-room-card__delete" title="删除房间" aria-label={`删除房间 ${room.name}`}
            disabled={deleting} onClick={onRequestDelete}>
            <PaperIcon name="trash" size={15} />
          </button>}
        </div>
      </div>
      {confirmingDelete && <div className="wb-room-card__confirm">
        <ConfirmInline confirmLabel="删除房间" loading={deleting} onCancel={onCancelDelete} onConfirm={onConfirmDelete}>
          删除「{room.name}」后将停用该房间的入口。
        </ConfirmInline>
      </div>}
    </article>
  );
}
