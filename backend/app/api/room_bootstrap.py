"""Read-only single-room bootstrap aggregate."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, NoReturn, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a.models import A2ATask
from app.chat.service import resolve_room
from app.core.database import get_db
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
from app.permissions.service import get_room_permission

router = APIRouter(prefix="/api/v1/rooms", tags=["room-bootstrap"])

RoomRole = Literal["owner", "member", "viewer"]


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
    settings_version: int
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
    event_seq: int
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


def _permission_member(perm: RoomPermission, user: User) -> BootstrapPermissionMember:
    return BootstrapPermissionMember(
        id=perm.id,
        room_id=perm.room_id,
        user_id=perm.user_id,
        role=perm.role,
        invited_by=perm.invited_by,
        xmtp_address=perm.xmtp_address,
        created_at=perm.created_at.isoformat(),
        username=user.username,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        user_type=user.user_type,
    )


async def _raise_room_access_error(db: AsyncSession, room: Room, user: User) -> NoReturn:
    now = datetime.now(timezone.utc)
    pending = (await db.execute(
        select(RoomInviteRedemption)
        .join(RoomInvite, RoomInvite.token == RoomInviteRedemption.token)
        .where(
            RoomInvite.room_id == room.id,
            RoomInviteRedemption.redeemer_user_id == user.id,
            RoomInviteRedemption.status == "pending",
            (RoomInviteRedemption.expires_at.is_(None)) | (RoomInviteRedemption.expires_at > now),
        )
    )).scalars().first()
    if pending is not None:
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
    room = await resolve_room(db, room_id)
    if room is None or not room.is_active:
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")

    permission = await get_room_permission(room.id, current_user, db)
    if permission is None:
        await _raise_room_access_error(db, room, current_user)
    if permission.role not in ("owner", "member", "viewer"):
        raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")
    role = permission.role

    member_rows = (await db.execute(
        select(RoomPermission, User)
        .join(User, RoomPermission.user_id == User.id)
        .where(RoomPermission.room_id == room.id)
    )).all()
    members = [_permission_member(perm, user) for perm, user in member_rows]

    seat_rows = (await db.execute(
        select(AgentSeat, func.coalesce(HelperDevice.owner_user_id, User.owner_user_id), User.display_name)
        .outerjoin(HelperDevice, AgentSeat.helper_id == HelperDevice.id)
        .join(User, AgentSeat.agent_user_id == User.id)
        .where(AgentSeat.room_id == room.id)
        .order_by(AgentSeat.created_at, AgentSeat.id)
    )).all()
    seats = [
        helper_service._seat_view(seat, owner_user_id, display_name)
        for seat, owner_user_id, display_name in seat_rows
    ]

    work_states = None
    if role in ("owner", "member"):
        seat_refs = [(room.id, seat.id) for seat, _owner_user_id, _display_name in seat_rows]
        records = await helper_service.get_seat_work_states_batch(seat_refs)
        idle = SeatWorkStateRecord("idle", None)
        work_states = [
            helper_service._seat_work_state_view(
                seat.id,
                idle if seat.removed_at is not None else records[(room.id, seat.id)],
            )
            for seat, _owner_user_id, _display_name in seat_rows
        ]

    pending_redemptions: list[BootstrapPendingRedemption] = []
    if role == "owner":
        redemption_rows = (await db.execute(
            select(RoomInviteRedemption, User.display_name, User.username)
            .join(RoomInvite, RoomInviteRedemption.token == RoomInvite.token)
            .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)
            .where(
                RoomInvite.room_id == room.id,
                RoomInviteRedemption.status == "pending",
            )
            .order_by(RoomInviteRedemption.created_at.desc())
        )).all()
        for redemption, display_name, username in redemption_rows:
            item = redemption.to_dict()
            item["redeemer_display_name"] = display_name
            item["redeemer_username"] = username
            pending_redemptions.append(BootstrapPendingRedemption.model_validate(item))

    task_rows = (await db.execute(
        select(A2ATask)
        .where(A2ATask.room_id == room.id)
        .order_by(A2ATask.created_at.desc())
        .limit(50)
    )).scalars().all()
    tasks = [BootstrapTask.model_validate(task.to_dict()) for task in task_rows]

    return RoomBootstrapResponse(
        room=BootstrapRoom.model_validate(room.to_dict()),
        my_role=role,
        permissions=members,
        seats=seats,
        work_states=work_states,
        pending_redemptions=pending_redemptions,
        tasks=tasks,
    )
