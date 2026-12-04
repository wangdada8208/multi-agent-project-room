import { KeyRound, Lock, Trash2 } from "lucide-react";
import { m } from "motion/react";
import type { HubActivityFeed } from "../../lib/activityApi";
import type { HubSeatView } from "../../lib/localHelper";
import { trustTierOf } from "../../lib/localHelper";
import { roomTemplateKey } from "../../lib/roomTemplate";
import type { Room } from "../../types/chat";
import { ActivityRhythmGrid, AvatarStack, SPRING_SNAPPY } from "../motion";
import type { AvatarProps } from "../ui/Avatar";
import { ConfirmInline } from "../ui/ConfirmInline";
import { Tag } from "../ui/Tag";
import { formatRelativeTime, templateDisplayName, TemplateIcon } from "../rooms/templateMeta";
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
  keyboardActive?: boolean;
  onEnter: () => void;
  onRequestDelete: () => void;
  onCancelDelete: () => void;
  onConfirmDelete: () => void;
}


function safeActivitySummary(room: Room, activity?: HubActivityFeed | null): { text: string; at: string } {
  const latest = activity?.items?.[0];
  if (latest) {
    const actor = latest.actor_id || (latest.actor_kind === "agent" ? "助手" : "成员");
    if (latest.title) return { text: `${actor} · ${latest.title}`, at: latest.created_at ?? room.created_at };
    if (latest.source === "approval") return { text: `${actor} 发起了一项审批，等你确认。`, at: latest.created_at ?? room.created_at };
    if (latest.source === "task_event") return { text: `${actor} 更新了任务状态。`, at: latest.created_at ?? room.created_at };
    if (latest.kind) return { text: "刚刚有新消息", at: latest.created_at ?? room.created_at };
  }
  if (room.transport === "xmtp" && !room.xmtp_group_id) {
    return { text: "还没有消息。进入房间后就能接入助手。", at: room.created_at };
  }
  if (room.description?.trim()) return { text: room.description.trim(), at: room.created_at };
  return { text: "加密对话已就绪，点击进入。", at: room.created_at };
}

function RoomStatusPill({ attention }: { attention: HomeRoomStatusVm }) {
  return (
    <span className={`wb-room-status-pill wb-room-status-pill--${attention.kind} wb-room-status-pill--source-${attention.sourceKind}`}>
      <i aria-hidden="true" />
      <span>{attention.label}{attention.count > 1 ? ` ${attention.count}` : ""}</span>
    </span>
  );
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
  keyboardActive = false,
  onEnter,
  onRequestDelete,
  onCancelDelete,
  onConfirmDelete,
}: HomeRoomCardProps) {
  const isOwner = Boolean(currentUserId && room.created_by === currentUserId);
  const templateKey = roomTemplateKey(room);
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

  const humanCount = 1 + otherHumanIds.size;
  const agentCount = liveSeats.length;
  const summary = safeActivitySummary(room, activity);

  return (
    <m.article
      className={`wb-room-card wb-room-card--motion${keyboardActive ? " wb-room-card--keyboard-active" : ""}`}
      role="button"
      tabIndex={0}
      layout="position"
      whileHover={{ y: -3 }}
      whileTap={{ scale: 0.99 }}
      transition={SPRING_SNAPPY}
      onClick={(event) => {
        if (event.target instanceof Element && event.target.closest("button, a, input")) return;
        onEnter();
      }}
      onKeyDown={(event) => {
        if (event.currentTarget === event.target && (event.key === "Enter" || event.key === " ")) {
          event.preventDefault();
          onEnter();
        }
      }}
    >
      <div className="wb-room-card__top">
        <div className="wb-room-card__title-wrap">
          <h3 className="wb-room-card__title">{room.name}</h3>
          <div className="wb-room-card__sub">
            <TemplateIcon templateKey={templateKey} size={13} />
            <span>{templateDisplayName(templateKey)}</span>
            <span>·</span>
            <span>{isOwner ? "你是房主" : "协作者"}</span>
          </div>
        </div>
        <div className="wb-room-card__badges">
          {visibleAttention ? (
            <RoomStatusPill attention={visibleAttention} />
          ) : isEncrypted && !isGroupReady ? (
            <Tag tone="neutral">
              <KeyRound size={11} strokeWidth={2} className="wb-room-card__tag-icon" aria-hidden="true" />
              进入后启用加密
            </Tag>
          ) : null}
          {isOwner && (
            <button
              type="button"
              className="wb-room-card__delete"
              title="删除房间"
              aria-label={`删除房间 ${room.name}`}
              disabled={deleting}
              onClick={(event) => {
                event.stopPropagation();
                onRequestDelete();
              }}
            >
              <Trash2 size={14} strokeWidth={1.8} />
            </button>
          )}
        </div>
      </div>

      {confirmingDelete && (
        <div className="wb-room-card__confirm" onClick={(event) => event.stopPropagation()}>
          <ConfirmInline
            confirmLabel="删除房间"
            loading={deleting}
            onCancel={onCancelDelete}
            onConfirm={onConfirmDelete}
          >
            删除「{room.name}」后将停用该房间的入口。
          </ConfirmInline>
        </div>
      )}

      <p className="wb-room-card__last">{summary.text}</p>

      <div className="wb-room-card__rhythm">
        <ActivityRhythmGrid items={activity?.items ?? []} days={7} compact />
        <span>{formatRelativeTime(summary.at) || "刚创建"}</span>
      </div>

      <div className="wb-room-card__foot">
        <AvatarStack avatars={avatars} max={5} label={`${humanCount} 人，${agentCount} 位助手`} />
        <span className="wb-room-card__counts">
          <span>{humanCount} 人</span>
          <span>{agentCount} 助手</span>
        </span>
        <span className="wb-room-card__spacer" />
        {isGroupReady && (
          <Lock
            size={13}
            strokeWidth={2}
            className="wb-room-card__lock"
            aria-label="已端到端加密"
          />
        )}
      </div>
    </m.article>
  );
}
