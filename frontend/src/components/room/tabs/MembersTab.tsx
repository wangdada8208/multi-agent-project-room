import { Cloud, Laptop, Pause, Play, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import type { HubSeatView, SeatViewLocal } from "../../../lib/localHelper";
import type { PendingRequest } from "../../../lib/domain/pendingRequests";
import { assistantActivityForSeat, type AssistantActivity } from "../../../lib/domain/streamItems";
import type { useSeatActions } from "../../../hooks/room/useSeatActions";
import type { SeatWorkState, SeatWorkStateView } from "../../../lib/seatWorkStates";
import { applicantIdentityFrom } from "../../../hooks/useApprovalCenter";
import { PermissionsPanel, type PermissionsPanelProps } from "../../panels/PermissionsPanel";
import { AssistantQuickStart } from "../AssistantQuickStart";
import { Avatar } from "../../ui/Avatar";
import { ConfirmInline } from "../../ui/ConfirmInline";
import { IconButton } from "../../ui/IconButton";
import { Tag } from "../../ui/Tag";
import { RequestActions, type PendingActions } from "../PendingRequestBanner";

type SeatActions = ReturnType<typeof useSeatActions>;
const isCloud = (seat: HubSeatView) => seat.source === "invite" || seat.kind === "cloud-agent";
const WORK_STATE_META: Record<SeatWorkState, { label: string; tone: "neutral" | "ok" | "warn" }> = {
  idle: { label: "空闲", tone: "neutral" },
  working: { label: "干活中", tone: "neutral" },
  blocked: { label: "等你拍板", tone: "warn" },
  needs_review: { label: "等你验收", tone: "ok" },
};

function pendingRequestDisplayName(request: PendingRequest): string {
  if (request.kind !== "human") return request.displayName;
  return applicantIdentityFrom(request).name ?? request.displayName;
}

function seatStatus(seat: HubSeatView, localSeat: SeatViewLocal | undefined) {
  const paused = Boolean(seat.paused_at || localSeat?.pausedAt);
  const pending = seat.group_status === "pending";
  if (paused) return { paused, pending, label: "已停用", hint: "进程已暂停" };
  if (pending) return { paused, pending, label: "待入群", hint: "等待加入加密房间" };
  if (localSeat?.responseMode === "watch") {
    return { paused, pending, label: "安静旁听", hint: "只看不主动发言，点名才回应" };
  }
  if (localSeat?.responseMode === "active") {
    return { paused, pending, label: "积极发言", hint: "会主动接话" };
  }
  return { paused, pending, label: "已入群", hint: "发言状态请在接入这台助手的电脑上查看" };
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
  const status = seatStatus(seat, localSeat);
  const mode = localSeat?.responseMode === "watch" ? "watch" : "active";
  const changingMode = actions.modeChangingId === seat.seat_id;
  const busy = Boolean(actions.removingId || actions.pausingId || actions.modeChangingId);
  const canSwitchMode = editable && !status.paused && Boolean(localSeat);
  const workState = workStateView?.workState ?? "idle";
  const workMeta = WORK_STATE_META[workState];
  const activityText = activityLocked ? "解锁后查看最近摘要" : activity?.summary ?? "还没有看到回复";
  const canMarkIdle = editable && Boolean(onMarkWorkIdle) && (workState === "blocked" || workState === "needs_review");
  return <article className={`wb-seat pd-row wb-seat--assistant wb-seat--assistant-${workState}${status.paused ? " wb-seat--paused" : ""}${canMarkIdle ? " wb-seat--has-review" : ""}`}>
    <Avatar actor={isCloud(seat) ? "cloud" : "local"} name={seat.agent_display_name} size="sm" />
    <div className="wb-seat__info">
      <strong title={seat.agent_display_name}>
        {seat.agent_display_name}
        <Tag tone={workMeta.tone} className="wb-work-badge">{workMeta.label}</Tag>
      </strong>
      <small>{status.label}{source ? ` · ${source}` : ""}</small>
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
    {canSwitchMode && <div className="wb-seat-mode" role="group" aria-label={`${seat.agent_display_name}的发言状态`}>
      <button type="button" aria-pressed={mode === "active"} disabled={busy}
        onClick={() => void actions.handleSetResponseMode(seat, "active")}>
        {changingMode && mode !== "active" ? "切换中…" : "积极发言"}
      </button>
      <button type="button" aria-pressed={mode === "watch"} disabled={busy}
        onClick={() => void actions.handleSetResponseMode(seat, "watch")}>
        {changingMode && mode !== "watch" ? "切换中…" : "安静旁听"}
      </button>
    </div>}
    {editable && <div className="wb-seat__actions">
      <IconButton label={status.paused ? "恢复" : "暂停"} size="sm" disabled={busy}
        onClick={() => void actions.handleSetPaused(seat, !status.paused)}>{status.paused ? <Play size={14} /> : <Pause size={14} />}</IconButton>
      <IconButton label="移除" size="sm" disabled={busy} onClick={() => setConfirming(true)}><Trash2 size={14} /></IconButton>
    </div>}
    {confirming && <ConfirmInline confirmLabel="移出" loading={actions.removingId === seat.seat_id} onCancel={() => setConfirming(false)}
      onConfirm={() => void actions.handleRemoveSeat(seat)}>
      {status.pending ? "移除此待入房助手？" : `先收回 ${seat.agent_display_name} 查看加密聊天的权限，再删除记录。移除后无法读取新消息。`}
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
  return <div className="wb-tab-content">
    <section className="wb-members-overview" aria-label="成员总览">
      <span><strong>{members.length}</strong> 位成员</span>
      <span><strong>{activeSeats.length}</strong> 位助手</span>
      <span><strong>{requests.length}</strong> 件待拍板</span>
    </section>
    {guardedSeats.length > 0 && <section className="wb-loop-guard" role="status">
      <strong>助手已暂时停止主动发言</strong>
      <span>连续助手对话已达 6 轮。你发任意消息即可恢复。</span>
    </section>}
    {workStateError && <p className="wb-error" role="alert">{workStateError}</p>}
    <AssistantQuickStart seats={activeSeats} roomId={permissions.roomId} onCommand={onPrefill} />
    {requests.length > 0 && <section>
      <h3>待审批 <span className="workbench-count">{requests.length}</span></h3>
      {requests.map((request) => {
        const displayName = pendingRequestDisplayName(request);
        return <article className="wb-seat wb-seat--pending pd-row" key={request.id}>
          <Avatar name={displayName} actor={request.kind === "agent" ? "cloud" : "human"} size="sm" />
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
        return <article className="wb-seat pd-row" key={member.user_id}>
          <Avatar actor={me ? "me" : "human"} name={name} src={member.avatar_url ?? undefined} size="sm" />
          <div className="wb-seat__info">
            <strong>{name} {member.role === "owner" && <Tag tone="owner">房主</Tag>} {me && <small>你</small>}</strong>
            <small>{(online.has(member.user_id) || me) && <i className="wb-presence wb-presence--online" />}
              {online.has(member.user_id) || me ? "在线" : "离线"}
              {member.role !== "owner" ? member.role === "viewer" ? " · 观察者" : " · 协作者" : ""}
            </small>
          </div>
        </article>;
      })}
    </section>
    {[{ label: "云端助手", Icon: Cloud, entries: activeSeats.filter(isCloud) }, { label: "电脑端助手", Icon: Laptop, entries: activeSeats.filter((seat) => !isCloud(seat)) }].map(({ label, Icon, entries }) => (
      <section key={label}>
        <h3><Icon size={13} />{label} <span>{entries.length}</span></h3>
        {entries.map((seat) => <SeatRow key={seat.seat_id} seat={seat} localSeat={localBySeatId.get(seat.seat_id)} actions={seatActions}
          editable={Boolean(permissions.isOwner || seat.owner_user_id === currentUserId)}
          source={seat.owner_user_id === currentUserId ? "由你接入" : members.find((member) => member.user_id === seat.owner_user_id)?.display_name}
          workStateView={seatWorkStates?.get(seat.seat_id)}
          workStateUpdating={updatingWorkSeatId === seat.seat_id}
          onMarkWorkIdle={permissions.isOwner ? onMarkWorkIdle : undefined}
          activity={activityBySeatId.get(seat.seat_id)}
          activityLocked={activityLocked} />)}
        {entries.length === 0 && <p className="wb-muted">暂无助手</p>}
      </section>
    ))}
    {(seatActions.removeError || seatActions.pauseError || seatActions.modeError) && <p className="wb-error" role="alert">{seatActions.removeError || seatActions.pauseError || seatActions.modeError}</p>}
    <button type="button" className="wb-add" onClick={onInvite}><Plus size={16} />邀请成员或接入助手</button>
    <details><summary>成员权限与加密身份</summary><PermissionsPanel {...permissions} section="members" /></details>
  </div>;
}
