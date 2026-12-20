"""Read-only single-room bootstrap aggregate."""

from __future__ import annotations

import unicodedata
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Literal, NoReturn, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Integer, and_, case, func, literal, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a.models import A2ATask
from app.core.database import get_db
from app.core.tagged_union import tagged_select, union_column_types
from app.core.security import get_current_user
from app.helper import service as helper_service
from app.helper.models import AgentSeat, HelperDevice
from app.helper.schemas import SeatView
from app.helper.work_state import SeatWorkStateRecord, SeatWorkStateView
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

router = APIRouter(prefix="/api/v1/rooms", tags=["room-bootstrap"])

RoomRole = Literal["owner", "member", "viewer"]

_MEMBER_SEAT_COLUMNS = union_column_types(
    ("sort_order", Integer()),
    ("permission_id", RoomPermission.id.type),
    ("permission_user_id", RoomPermission.user_id.type),
    ("permission_role", RoomPermission.role.type),
    ("permission_invited_by", RoomPermission.invited_by.type),
    ("permission_xmtp_address", RoomPermission.xmtp_address.type),
    ("permission_created_at", RoomPermission.created_at.type),
    ("member_username", User.username.type),
    ("member_display_name", User.display_name.type),
    ("member_avatar_url", User.avatar_url.type),
    ("member_user_type", User.user_type.type),
    ("seat_id", AgentSeat.id.type),
    ("seat_agent_user_id", AgentSeat.agent_user_id.type),
    ("seat_kind", AgentSeat.kind.type),
    ("seat_xmtp_address", AgentSeat.xmtp_address.type),
    ("seat_group_status", AgentSeat.group_status.type),
    ("seat_source", AgentSeat.source.type),
    ("seat_created_at", AgentSeat.created_at.type),
    ("seat_paused_at", AgentSeat.paused_at.type),
    ("seat_removed_at", AgentSeat.removed_at.type),
    ("seat_owner_user_id", User.owner_user_id.type),
    ("seat_agent_display_name", User.display_name.type),
)

_REDEMPTION_TASK_COLUMNS = union_column_types(
    ("sort_order", Integer()),
    ("redemption_id", RoomInviteRedemption.id.type),
    ("redemption_token", RoomInviteRedemption.token.type),
    ("redemption_kind", RoomInviteRedemption.kind.type),
    ("redemption_status", RoomInviteRedemption.status.type),
    ("redemption_redeemer_user_id", RoomInviteRedemption.redeemer_user_id.type),
    ("redemption_redeemer_address", RoomInviteRedemption.redeemer_address.type),
    ("redemption_agent_user_id", RoomInviteRedemption.agent_user_id.type),
    ("redemption_seat_id", RoomInviteRedemption.seat_id.type),
    ("redemption_approved_scopes", RoomInviteRedemption.approved_scopes.type),
    ("redemption_decided_by", RoomInviteRedemption.decided_by.type),
    ("redemption_decided_at", RoomInviteRedemption.decided_at.type),
    ("redemption_deny_reason", RoomInviteRedemption.deny_reason.type),
    ("redemption_expires_at", RoomInviteRedemption.expires_at.type),
    ("redemption_created_at", RoomInviteRedemption.created_at.type),
    ("redeemer_display_name", User.display_name.type),
    ("redeemer_username", User.username.type),
    ("task_id", A2ATask.id.type),
    ("task_context_id", A2ATask.context_id.type),
    ("task_source_agent", A2ATask.source_agent.type),
    ("task_target_agent", A2ATask.target_agent.type),
    ("task_query", A2ATask.query.type),
    ("task_status", A2ATask.status.type),
    ("task_result", A2ATask.result.type),
    ("task_source_message_id", A2ATask.source_message_id.type),
    ("task_approval_id", A2ATask.approval_id.type),
    ("task_event_seq", A2ATask.event_seq.type),
    ("task_created_at", A2ATask.created_at.type),
    ("task_completed_at", A2ATask.completed_at.type),
)


class _StrictOut(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BootstrapRoom(_StrictOut):
    id: str
    name: str
    description: Optional[str]
    created_by: Optional[str]
    is_active: bool
    transport: str
    xmtp_group_id: Optional[str]
    settings_version: int = Field(ge=0)
    created_at: Optional[str]


class BootstrapPermissionMember(_StrictOut):
    id: str
    room_id: str
    user_id: str
    role: str
    invited_by: Optional[str]
    xmtp_address: Optional[str]
    created_at: str
    username: str
    display_name: str
    avatar_url: Optional[str]
    user_type: str


class BootstrapPendingRedemption(_StrictOut):
    id: str
    redemption_id: str
    token: str
    kind: str
    status: str
    redeemer_user_id: Optional[str]
    redeemer_address: Optional[str]
    agent_user_id: Optional[str]
    seat_id: Optional[str]
    approved_scopes: Optional[list[str]]
    decided_by: Optional[str]
    decided_at: Optional[str]
    deny_reason: Optional[str]
    expires_at: Optional[str]
    created_at: Optional[str]
    redeemer_display_name: Optional[str]
    redeemer_username: Optional[str]


class BootstrapTask(_StrictOut):
    id: str
    context_id: Optional[str]
    source_agent: str
    target_agent: Optional[str]
    query: str
    status: str
    result: Any
    room_id: Optional[str]
    source_message_id: Optional[str]
    approval_id: Optional[str]
    event_seq: int = Field(ge=0)
    created_at: Optional[str]
    completed_at: Optional[str]


class RoomBootstrapResponse(_StrictOut):
    room: BootstrapRoom
    my_role: RoomRole
    permissions: list[BootstrapPermissionMember]
    seats: list[SeatView]
    work_states: Optional[list[SeatWorkStateView]]
    pending_redemptions: list[BootstrapPendingRedemption]
    tasks: list[BootstrapTask]


def _pending_room_approval(room: type[Room], user: User):
    now = datetime.now(timezone.utc)
    return (
        select(1).select_from(RoomInviteRedemption)
        .join(RoomInvite, RoomInvite.token == RoomInviteRedemption.token)
        .where(
            RoomInvite.room_id == room.id,
            RoomInviteRedemption.redeemer_user_id == user.id,
            RoomInviteRedemption.status == "pending",
            (RoomInviteRedemption.expires_at.is_(None)) | (RoomInviteRedemption.expires_at > now),
        )
    ).exists()


def _raise_room_access_error(pending: bool) -> NoReturn:
    if pending:
        raise HTTPException(status_code=403, detail={
            "code": "pending_approval",
            "message": "已提交加入申请，等待房主批准",
        })
    raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")


@router.get("/{room_id}/bootstrap", response_model=RoomBootstrapResponse)
async def room_bootstrap(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> RoomBootstrapResponse:
    if not room_id or "\0" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")
    if len(room_id) > 120 or any(unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp") for ch in room_id):
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")
    pending_approval = case(
        (and_(Room.is_active, RoomPermission.id.is_(None)), _pending_room_approval(Room, current_user)),
        else_=False,
    )
    room_rows = (await db.execute(
        select(Room, RoomPermission, pending_approval)
        .select_from(Room)
        .outerjoin(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == current_user.id,
            ),
        )
        .where(or_(
            Room.id == room_id,
            and_(Room.name == room_id, Room.is_active == True),  # noqa: E712
        ))
        .order_by(case((Room.id == room_id, 0), else_=1))
        .limit(2)
    )).all()
    room_row = None
    if room_rows and room_rows[0][0].id == room_id:
        room_row = room_rows[0]
    elif len(room_rows) == 1:
        room_row = room_rows[0]
    room, permission, pending = room_row if room_row is not None else (None, None, False)
    if room is None or not room.is_active:
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")

    if permission is None:
        _raise_room_access_error(pending)
    if permission.role not in ("owner", "member", "viewer"):
        raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")
    role = permission.role

    member_select = tagged_select(_MEMBER_SEAT_COLUMNS, "member", {
        "permission_id": RoomPermission.id,
        "permission_user_id": RoomPermission.user_id,
        "permission_role": RoomPermission.role,
        "permission_invited_by": RoomPermission.invited_by,
        "permission_xmtp_address": RoomPermission.xmtp_address,
        "permission_created_at": RoomPermission.created_at,
        "member_username": User.username,
        "member_display_name": User.display_name,
        "member_avatar_url": User.avatar_url,
        "member_user_type": User.user_type,
    }).select_from(RoomPermission).join(User, RoomPermission.user_id == User.id).where(
        RoomPermission.room_id == room.id
    )
    seat_select = tagged_select(_MEMBER_SEAT_COLUMNS, "seat", {
        "sort_order": func.row_number().over(order_by=(AgentSeat.created_at, AgentSeat.id)),
        "seat_id": AgentSeat.id,
        "seat_agent_user_id": AgentSeat.agent_user_id,
        "seat_kind": AgentSeat.kind,
        "seat_xmtp_address": AgentSeat.xmtp_address,
        "seat_group_status": AgentSeat.group_status,
        "seat_source": AgentSeat.source,
        "seat_created_at": AgentSeat.created_at,
        "seat_paused_at": AgentSeat.paused_at,
        "seat_removed_at": AgentSeat.removed_at,
        "seat_owner_user_id": func.coalesce(HelperDevice.owner_user_id, User.owner_user_id),
        "seat_agent_display_name": User.display_name,
    }).select_from(AgentSeat).outerjoin(
        HelperDevice, AgentSeat.helper_id == HelperDevice.id
    ).join(
        User, AgentSeat.agent_user_id == User.id
    ).where(
        AgentSeat.room_id == room.id
    )
    member_seat_rows = (await db.execute(
        union_all(member_select, seat_select).order_by("permission_created_at", "permission_user_id")
    )).mappings().all()

    members = [
        BootstrapPermissionMember(
            id=row["permission_id"],
            room_id=room.id,
            user_id=row["permission_user_id"],
            role=row["permission_role"],
            invited_by=row["permission_invited_by"],
            xmtp_address=row["permission_xmtp_address"],
            created_at=row["permission_created_at"].isoformat(),
            username=row["member_username"],
            display_name=row["member_display_name"],
            avatar_url=row["member_avatar_url"],
            user_type=row["member_user_type"],
        )
        for row in member_seat_rows
        if row["section"] == "member"
    ]
    seat_rows = sorted(
        (row for row in member_seat_rows if row["section"] == "seat"),
        key=lambda row: row["sort_order"],
    )
    seat_objects = [
        SimpleNamespace(
            id=row["seat_id"],
            room_id=room.id,
            agent_user_id=row["seat_agent_user_id"],
            kind=row["seat_kind"],
            xmtp_address=row["seat_xmtp_address"],
            group_status=row["seat_group_status"],
            source=row["seat_source"],
            paused_at=row["seat_paused_at"],
            removed_at=row["seat_removed_at"],
        )
        for row in seat_rows
    ]
    seats = [
        helper_service._seat_view(seat, row["seat_owner_user_id"], row["seat_agent_display_name"])
        for seat, row in zip(seat_objects, seat_rows)
    ]

    work_states = None
    if role in ("owner", "member"):
        seat_refs = [(room.id, seat.id) for seat in seat_objects]
        records = await helper_service.get_seat_work_states_batch(seat_refs)
        idle = SeatWorkStateRecord("idle", None)
        work_states = [
            helper_service._seat_work_state_view(
                seat.id,
                idle if seat.removed_at is not None else records[(room.id, seat.id)],
            )
            for seat in seat_objects
        ]

    encrypted_transport = room.transport == "xmtp"
    # SQL-layer redaction: for XMTP rooms never select task query/result
    # columns at all, so plaintext bodies cannot cross into application
    # objects (and from there into dumps/logs) on this read path. The
    # Python recheck below stays as the second gate.
    if encrypted_transport:
        task_query_expr = literal("")
        task_result_expr = literal(None, type_=A2ATask.result.type)
    else:
        task_query_expr = A2ATask.query
        task_result_expr = A2ATask.result
    ranked_tasks = select(
        A2ATask.id.label("task_id"),
        A2ATask.context_id.label("task_context_id"),
        A2ATask.source_agent.label("task_source_agent"),
        A2ATask.target_agent.label("task_target_agent"),
        task_query_expr.label("task_query"),
        A2ATask.status.label("task_status"),
        task_result_expr.label("task_result"),
        A2ATask.source_message_id.label("task_source_message_id"),
        A2ATask.approval_id.label("task_approval_id"),
        A2ATask.event_seq.label("task_event_seq"),
        A2ATask.created_at.label("task_created_at"),
        A2ATask.completed_at.label("task_completed_at"),
        func.row_number().over(order_by=(A2ATask.created_at.desc(), A2ATask.id)).label("sort_order"),
    ).where(A2ATask.room_id == room.id).subquery("bootstrap_ranked_tasks")
    task_select = tagged_select(_REDEMPTION_TASK_COLUMNS, "task", {
        "sort_order": ranked_tasks.c.sort_order,
        "task_id": ranked_tasks.c.task_id,
        "task_context_id": ranked_tasks.c.task_context_id,
        "task_source_agent": ranked_tasks.c.task_source_agent,
        "task_target_agent": ranked_tasks.c.task_target_agent,
        "task_query": ranked_tasks.c.task_query,
        "task_status": ranked_tasks.c.task_status,
        "task_result": ranked_tasks.c.task_result,
        "task_source_message_id": ranked_tasks.c.task_source_message_id,
        "task_approval_id": ranked_tasks.c.task_approval_id,
        "task_event_seq": ranked_tasks.c.task_event_seq,
        "task_created_at": ranked_tasks.c.task_created_at,
        "task_completed_at": ranked_tasks.c.task_completed_at,
    }).select_from(ranked_tasks).where(ranked_tasks.c.sort_order <= 50)

    tail_statement = task_select
    if role == "owner":
        ranked_redemptions = select(
            RoomInviteRedemption.id.label("redemption_id"),
            RoomInviteRedemption.token.label("redemption_token"),
            RoomInviteRedemption.kind.label("redemption_kind"),
            RoomInviteRedemption.status.label("redemption_status"),
            RoomInviteRedemption.redeemer_user_id.label("redemption_redeemer_user_id"),
            RoomInviteRedemption.redeemer_address.label("redemption_redeemer_address"),
            RoomInviteRedemption.agent_user_id.label("redemption_agent_user_id"),
            RoomInviteRedemption.seat_id.label("redemption_seat_id"),
            RoomInviteRedemption.approved_scopes.label("redemption_approved_scopes"),
            RoomInviteRedemption.decided_by.label("redemption_decided_by"),
            RoomInviteRedemption.decided_at.label("redemption_decided_at"),
            RoomInviteRedemption.deny_reason.label("redemption_deny_reason"),
            RoomInviteRedemption.expires_at.label("redemption_expires_at"),
            RoomInviteRedemption.created_at.label("redemption_created_at"),
            User.display_name.label("redeemer_display_name"),
            User.username.label("redeemer_username"),
            func.row_number().over(
                order_by=(RoomInviteRedemption.created_at.desc(), RoomInviteRedemption.id),
            ).label("sort_order"),
        ).select_from(RoomInviteRedemption).join(
            RoomInvite, RoomInviteRedemption.token == RoomInvite.token
        ).outerjoin(
            User, RoomInviteRedemption.redeemer_user_id == User.id
        ).where(
            RoomInvite.room_id == room.id,
            RoomInviteRedemption.status == "pending",
        ).subquery("bootstrap_ranked_redemptions")
        redemption_select = tagged_select(_REDEMPTION_TASK_COLUMNS, "redemption", {
            "sort_order": ranked_redemptions.c.sort_order,
            "redemption_id": ranked_redemptions.c.redemption_id,
            "redemption_token": ranked_redemptions.c.redemption_token,
            "redemption_kind": ranked_redemptions.c.redemption_kind,
            "redemption_status": ranked_redemptions.c.redemption_status,
            "redemption_redeemer_user_id": ranked_redemptions.c.redemption_redeemer_user_id,
            "redemption_redeemer_address": ranked_redemptions.c.redemption_redeemer_address,
            "redemption_agent_user_id": ranked_redemptions.c.redemption_agent_user_id,
            "redemption_seat_id": ranked_redemptions.c.redemption_seat_id,
            "redemption_approved_scopes": ranked_redemptions.c.redemption_approved_scopes,
            "redemption_decided_by": ranked_redemptions.c.redemption_decided_by,
            "redemption_decided_at": ranked_redemptions.c.redemption_decided_at,
            "redemption_deny_reason": ranked_redemptions.c.redemption_deny_reason,
            "redemption_expires_at": ranked_redemptions.c.redemption_expires_at,
            "redemption_created_at": ranked_redemptions.c.redemption_created_at,
            "redeemer_display_name": ranked_redemptions.c.redeemer_display_name,
            "redeemer_username": ranked_redemptions.c.redeemer_username,
        }).select_from(ranked_redemptions).where(ranked_redemptions.c.sort_order <= 50)
        tail_statement = union_all(redemption_select, task_select)

    tail_rows = (await db.execute(tail_statement)).mappings().all()
    pending_redemptions: list[BootstrapPendingRedemption] = []
    redemption_rows = sorted(
        (row for row in tail_rows if row["section"] == "redemption"),
        key=lambda row: row["sort_order"],
    )
    for row in redemption_rows:
        item = {
            "id": row["redemption_id"],
            "redemption_id": row["redemption_id"],
            "token": row["redemption_token"],
            "kind": row["redemption_kind"],
            "status": row["redemption_status"],
            "redeemer_user_id": row["redemption_redeemer_user_id"],
            "redeemer_address": row["redemption_redeemer_address"],
            "agent_user_id": row["redemption_agent_user_id"],
            "seat_id": row["redemption_seat_id"],
            "approved_scopes": row["redemption_approved_scopes"],
            "decided_by": row["redemption_decided_by"],
            "decided_at": row["redemption_decided_at"].isoformat() if row["redemption_decided_at"] else None,
            "deny_reason": row["redemption_deny_reason"],
            "expires_at": row["redemption_expires_at"].isoformat() if row["redemption_expires_at"] else None,
            "created_at": row["redemption_created_at"].isoformat() if row["redemption_created_at"] else None,
            "redeemer_display_name": row["redeemer_display_name"],
            "redeemer_username": row["redeemer_username"],
        }
        pending_redemptions.append(BootstrapPendingRedemption.model_validate(item))

    task_rows = sorted(
        (row for row in tail_rows if row["section"] == "task"),
        key=lambda row: row["sort_order"],
    )
    tasks = [
        BootstrapTask.model_validate({
            "id": row["task_id"],
            "context_id": row["task_context_id"],
            "source_agent": row["task_source_agent"],
            "target_agent": row["task_target_agent"],
            # Defense in depth: bootstrap is metadata-only for encrypted rooms;
            # never fan legacy plaintext task bodies back out through it.
            "query": "" if encrypted_transport else row["task_query"],
            "status": row["task_status"],
            "result": None if encrypted_transport else row["task_result"],
            "room_id": room.id,
            "source_message_id": row["task_source_message_id"],
            "approval_id": row["task_approval_id"],
            "event_seq": row["task_event_seq"],
            "created_at": row["task_created_at"].isoformat() if row["task_created_at"] else None,
            "completed_at": row["task_completed_at"].isoformat() if row["task_completed_at"] else None,
        })
        for row in task_rows
    ]

    return RoomBootstrapResponse(
        room=BootstrapRoom.model_validate(room.to_dict()),
        my_role=role,
        permissions=members,
        seats=seats,
        work_states=work_states,
        pending_redemptions=pending_redemptions,
        tasks=tasks,
    )
