import { Cloud, Laptop, Pause, Play, Plus, Trash2 } from "lucide-react";
import { useRef, useState, type KeyboardEvent } from "react";
import {
  getRoomTabEmptyState,
  normalizeBadgeCount,
  resolveNextRovingIndex,
  resolveRovingTabIndex,
  resolveSeatStatusMeta,
  resolveSeatWorkStateMeta,
} from "../../../domain/uiPrimitivesAndRoomTabsUx";
import type { HubSeatView, SeatViewLocal } from "../../../lib/localHelper";
import type { PendingRequest } from "../../../lib/domain/pendingRequests";
import { assistantActivityForSeat, type AssistantActivity } from "../../../lib/domain/streamItems";
import type { useSeatActions } from "../../../hooks/room/useSeatActions";
import type { SeatWorkStateView } from "../../../lib/seatWorkStates";
import { applicantIdentityFrom } from "../../../hooks/useApprovalCenter";
import { PermissionsPanel, type PermissionsPanelProps } from "../../panels/PermissionsPanel";
import { AssistantQuickStart } from "../AssistantQuickStart";
import { Avatar } from "../../ui/Avatar";
import { Button } from "../../ui/Button";
import { ConfirmInline } from "../../ui/ConfirmInline";
import { EmptyState } from "../../ui/EmptyState";
import { IconButton } from "../../ui/IconButton";
import { StatusDot } from "../../ui/StatusDot";
import { Tag } from "../../ui/Tag";
import { RequestActions, type PendingActions } from "../PendingRequestBanner";

type SeatActions = ReturnType<typeof useSeatActions>;
const isCloud = (seat: HubSeatView) => seat.source === "invite" || seat.kind === "cloud-agent";
const RESPONSE_MODES = ["active", "watch"] as const;

function pendingRequestDisplayName(request: PendingRequest): string {
  if (request.kind !== "human") return request.displayName;
  return applicantIdentityFrom(request).name ?? request.displayName;
}

function SeatRow({ seat, localSeat, actions, editable, source, workStateView, workStateUpdating, onMarkWorkIdle, activity, activityLocked = false }: {
  seat: HubSeatView;
  localSeat?: SeatViewLocal;
  actions: SeatActions;
  editable: boolean;
  source?: string;
  workStateView?: SeatWorkStateView;
  workStateUpdating?: boolean;
  onMarkWorkIdle?: (seatId: string) => void;
  activity?: AssistantActivity;
  activityLocked?: boolean;
}) {
  const [confirming, setConfirming] = useState(false);
  const modeGroupRef = useRef<HTMLDivElement | null>(null);
  const paused = Boolean(seat.paused_at || localSeat?.pausedAt);
  const pending = seat.group_status === "pending";
  const responseMode = localSeat?.responseMode === "watch"
    ? "watch"
    : localSeat?.responseMode === "active"
      ? "active"
      : undefined;
  const status = resolveSeatStatusMeta({ paused, pending, responseMode });
  const mode = localSeat?.responseMode === "watch" ? "watch" : "active";
  const activeModeIndex = mode === "watch" ? 1 : 0;
  const changingMode = actions.modeChangingId === seat.seat_id;
  const busy = Boolean(actions.removingId || actions.pausingId || actions.modeChangingId);
  const canSwitchMode = editable && !paused && Boolean(localSeat);
  const workState = workStateView?.workState ?? "idle";
  const workMeta = resolveSeatWorkStateMeta(workState);
  const activityText = activityLocked ? "解锁后查看最近摘要" : activity?.summary ?? "还没有看到回复";
  const canMarkIdle = editable && Boolean(onMarkWorkIdle) && (workState === "blocked" || workState === "needs_review");

  function handleModeKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (busy) return;
    const nextIndex = resolveNextRovingIndex({
      currentIndex: activeModeIndex,
      total: RESPONSE_MODES.length,
      key: event.key,
      orientation: "horizontal",
      isComposing: event.nativeEvent.isComposing,
      keyCode: event.nativeEvent.keyCode,
    });
    if (nextIndex === -1 || nextIndex === activeModeIndex) return;
    event.preventDefault();
    const nextMode = RESPONSE_MODES[nextIndex];
    void actions.handleSetResponseMode(seat, nextMode);
    modeGroupRef.current?.querySelectorAll<HTMLButtonElement>("button")[nextIndex]?.focus();
  }

  return <article className={`wb-seat pd-row wb-seat--assistant wb-seat--assistant-${workState}${paused ? " wb-seat--paused" : ""}${canMarkIdle ? " wb-seat--has-review" : ""}`}>
    <Avatar actor={isCloud(seat) ? "cloud" : "local"} name={seat.agent_display_name} size="sm" presence={paused ? "paused" : pending ? "pending" : "online"} />
    <div className="wb-seat__info">
      <strong title={seat.agent_display_name}>
        {seat.agent_display_name}
        <Tag tone={workMeta.tone} className="wb-work-badge">
          <StatusDot kind={workMeta.dotKind} />
          {workMeta.label}
        </Tag>
      </strong>
      <small title={status.hint}>{status.label}{source ? ` · ${source}` : ""}</small>
      <small className="wb-seat__activity">最近：{activityText}</small>
      {localSeat?.loopGuardPaused && <small className="wb-seat__guard">
        连续助手对话已达 {localSeat.consecutiveAgentTurns ?? localSeat.loopGuardLimit ?? 6} 轮，已自动暂停发言
      </small>}
      {canMarkIdle && <small className="wb-seat__work-action">
        <button
          type="button"
          className="ui-button ui-button--secondary ui-button--sm wb-seat__review"
          disabled={workStateUpdating || busy}
          aria-label={workState === "needs_review" ? `确认 ${seat.agent_display_name} 已完成` : `恢复 ${seat.agent_display_name} 空闲`}
          onClick={() => onMarkWorkIdle?.(seat.seat_id)}
        >
          {workStateUpdating ? "更新中…" : workState === "needs_review" ? "已验收" : "恢复空闲"}
        </button>
      </small>}
    </div>
    {canSwitchMode && <div ref={modeGroupRef} className="wb-seat-mode" role="group" aria-label={`${seat.agent_display_name}的发言状态`} onKeyDown={handleModeKeyDown}>
      <button
        type="button"
        aria-pressed={mode === "active"}
        tabIndex={resolveRovingTabIndex(0, activeModeIndex)}
        disabled={busy}
        onClick={() => void actions.handleSetResponseMode(seat, "active")}
      >
        {changingMode && mode !== "active" ? "切换中…" : "积极发言"}
      </button>
      <button
        type="button"
        aria-pressed={mode === "watch"}
        tabIndex={resolveRovingTabIndex(1, activeModeIndex)}
        disabled={busy}
        onClick={() => void actions.handleSetResponseMode(seat, "watch")}
      >
        {changingMode && mode !== "watch" ? "切换中…" : "安静旁听"}
      </button>
    </div>}
    {editable && <div className="wb-seat__actions">
      <IconButton label={paused ? "恢复" : "暂停"} size="sm" disabled={busy}
        onClick={() => void actions.handleSetPaused(seat, !paused)}>{paused ? <Play size={14} aria-hidden="true" /> : <Pause size={14} aria-hidden="true" />}</IconButton>
      <IconButton label="移除" size="sm" disabled={busy} onClick={() => setConfirming(true)}><Trash2 size={14} aria-hidden="true" /></IconButton>
    </div>}
    {confirming && <ConfirmInline kind="remove_member" confirmLabel="移出" loading={actions.removingId === seat.seat_id} onCancel={() => setConfirming(false)}
      onConfirm={() => void actions.handleRemoveSeat(seat)}>
      {pending ? "移除此待入房助手？" : `先收回 ${seat.agent_display_name} 查看加密聊天的权限，再删除记录。移除后无法读取新消息。`}
    </ConfirmInline>}
  </article>;
}

export function MembersTab({ requests, requestActions, seats, localSeats = [], seatActions, permissions, currentUserId, online, onInvite, seatWorkStates, updatingWorkSeatId, workStateError, onMarkWorkIdle, onPrefill, assistantActivities = [], activityLocked = false }: {
  requests: readonly PendingRequest[];
  requestActions: PendingActions;
  seats: readonly HubSeatView[];
  localSeats?: readonly SeatViewLocal[];
  seatActions: SeatActions;
  permissions: PermissionsPanelProps;
  currentUserId?: string;
  online: ReadonlySet<string>;
  onInvite: () => void;
  seatWorkStates?: ReadonlyMap<string, SeatWorkStateView>;
  updatingWorkSeatId?: string | null;
  workStateError?: string;
  onMarkWorkIdle?: (seatId: string) => void;
  onPrefill?: (text: string) => void;
  assistantActivities?: readonly AssistantActivity[];
  activityLocked?: boolean;
}) {
  const members = permissions.permissionsQuery?.data?.members?.filter((member) => member.user_type !== "agent") ?? [];
  const activeSeats = seats.filter((seat) => seat.group_status !== "removed");
  const guardedSeats = localSeats.filter((seat) => seat.loopGuardPaused);
  const localBySeatId = new Map(localSeats.map((seat) => [seat.seatId, seat]));
  const activityBySeatId = new Map(activeSeats.map((seat) => [seat.seat_id, assistantActivityForSeat(seat, assistantActivities)]));
  const pendingBadge = normalizeBadgeCount(requests.length);
  const emptyAssistants = getRoomTabEmptyState("members");
  return <div className="wb-tab-content">
    <section className="wb-members-overview" aria-label="成员总览">
      <span><strong>{members.length}</strong> 位成员</span>
      <span><strong>{activeSeats.length}</strong> 位助手</span>
      <span><strong>{requests.length}</strong> 件待拍板</span>
    </section>
    {guardedSeats.length > 0 && <section className="wb-loop-guard" role="status" aria-live="polite">
      <strong>助手已暂时停止主动发言</strong>
      <span>连续助手对话已达 6 轮。你发任意消息即可恢复。</span>
    </section>}
    {workStateError && <p className="wb-error" role="alert">{workStateError}</p>}
    <AssistantQuickStart seats={activeSeats} roomId={permissions.roomId} onCommand={onPrefill} />
    {requests.length > 0 && <section>
      <h3>待审批 {pendingBadge && <span className="workbench-count">{pendingBadge}</span>}</h3>
      {requests.map((request) => {
        const displayName = pendingRequestDisplayName(request);
        return <article className="wb-seat wb-seat--pending pd-row" key={request.id}>
          <Avatar name={displayName} actor={request.kind === "agent" ? "cloud" : "human"} size="sm" presence="pending" />
          <div className="wb-seat__info"><strong>{displayName} {request.kind === "agent" && <Tag tone="cloud">云端</Tag>}</strong><small>通过邀请链接 · 等待审批</small></div>
          <RequestActions request={request} {...requestActions} />
        </article>;
      })}
    </section>}
    <section>
      <h3>人类成员 <span>{members.length}</span></h3>
      {members.length === 0 && <p className="wb-muted">{permissions.permissionsQuery?.isPending ? "正在加载成员…" : "暂无成员信息"}</p>}
      {members.map((member) => {
        const me = member.user_id === currentUserId;
        const name = member.display_name || member.username || member.user_id;
        const isOnline = online.has(member.user_id) || me;
        return <article className="wb-seat pd-row" key={member.user_id}>
          <Avatar actor={me ? "me" : "human"} name={name} src={member.avatar_url ?? undefined} size="sm" presence={isOnline ? "online" : undefined} />
          <div className="wb-seat__info">
            <strong>{name} {member.role === "owner" && <Tag tone="owner">房主</Tag>} {me && <small>你</small>}</strong>
            <small>{isOnline && <i className="wb-presence wb-presence--online" />}
              {isOnline ? "在线" : "离线"}
              {member.role !== "owner" ? member.role === "viewer" ? " · 观察者" : " · 协作者" : ""}
            </small>
          </div>
        </article>;
      })}
    </section>
    {[{ label: "云端助手", Icon: Cloud, entries: activeSeats.filter(isCloud) }, { label: "电脑端助手", Icon: Laptop, entries: activeSeats.filter((seat) => !isCloud(seat)) }].map(({ label, Icon, entries }) => (
      <section key={label}>
        <h3><Icon size={13} aria-hidden="true" />{label} <span>{entries.length}</span></h3>
        {entries.map((seat) => <SeatRow key={seat.seat_id} seat={seat} localSeat={localBySeatId.get(seat.seat_id)} actions={seatActions}
          editable={Boolean(permissions.isOwner || seat.owner_user_id === currentUserId)}
          source={seat.owner_user_id === currentUserId ? "由你接入" : members.find((member) => member.user_id === seat.owner_user_id)?.display_name}
          workStateView={seatWorkStates?.get(seat.seat_id)}
          workStateUpdating={updatingWorkSeatId === seat.seat_id}
          onMarkWorkIdle={permissions.isOwner ? onMarkWorkIdle : undefined}
          activity={activityBySeatId.get(seat.seat_id)}
          activityLocked={activityLocked} />)}
        {entries.length === 0 && (
          <EmptyState
            compact
            scene={emptyAssistants.scene}
            title={emptyAssistants.title}
            description={emptyAssistants.description}
            action={<Button variant="secondary" size="sm" onClick={onInvite}>{emptyAssistants.actionLabel}</Button>}
          />
        )}
      </section>
    ))}
    {(seatActions.removeError || seatActions.pauseError || seatActions.modeError) && <p className="wb-error" role="alert">{seatActions.removeError || seatActions.pauseError || seatActions.modeError}</p>}
    <button type="button" className="wb-add" onClick={onInvite}><Plus size={16} aria-hidden="true" />邀请成员或接入助手</button>
    <details><summary>成员权限与加密身份</summary><PermissionsPanel {...permissions} section="members" /></details>
  </div>;
}
