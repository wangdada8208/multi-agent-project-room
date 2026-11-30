"""Additive batched home summary endpoint.

The response is metadata-only. It deliberately contains no message bodies,
no approval descriptions, no task queries/results and no task-event payloads;
for XMTP rooms approval titles are suppressed as well.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity import service as activity_service
from app.activity.schemas import ActivityItem
from app.core.database import get_db
from app.core.security import get_current_user
from app.helper import service as helper_service
from app.helper.models import AgentSeat, HelperDevice
from app.helper.schemas import SeatView
from app.helper.work_state import SeatWorkStateRecord, SeatWorkStateView, WorkStateSummary
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

router = APIRouter(tags=["home-summary"])

_ACTIVITY_LIMIT = 5


class _StrictOut(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HomeSummaryRoom(_StrictOut):
    id: str
    name: str
    description: Optional[str]
    created_by: Optional[str]
    is_active: bool
    transport: str
    xmtp_group_id: Optional[str]
    settings_version: int
    created_at: Optional[str]


class SeatStatusCounts(_StrictOut):
    pending: int = Field(default=0, ge=0)
    added: int = Field(default=0, ge=0)
    removed: int = Field(default=0, ge=0)


class HomePendingRedemption(_StrictOut):
    id: str
    redemption_id: str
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


class HomeActivitySummary(_StrictOut):
    room_id: str
    items: list[ActivityItem]
    count: int = Field(ge=0)


class HomeRoomSummary(_StrictOut):
    room_id: str
    role: Literal["owner", "member", "viewer"]
    human_member_count: int = Field(ge=0)
    seats: list[SeatView]
    seat_count: int = Field(ge=0)
    total_seat_count: int = Field(ge=0)
    seat_status_counts: SeatStatusCounts
    paused_seat_count: int = Field(ge=0)
    work_state_summary: Optional[WorkStateSummary]
    work_states: Optional[list[SeatWorkStateView]]
    pending_redemption_count: int = Field(ge=0)
    pending_redemptions: list[HomePendingRedemption]
    activity_summary: HomeActivitySummary


class HomeSummaryResponse(_StrictOut):
    rooms: list[HomeSummaryRoom]
    room_summaries: dict[str, HomeRoomSummary]
    work_state_summary: WorkStateSummary


def _zero_work_counts() -> dict[str, int]:
    return {"working": 0, "blocked": 0, "needs_review": 0}


@dataclass(frozen=True)
class _WorkStateAggregation:
    states_by_room: dict[str, list[SeatWorkStateView]]
    counts_by_room: dict[str, dict[str, int]]
    total_counts: dict[str, int]


def _aggregate_seat_work_states(
    seat_refs: list[tuple[str, str]],
    records: Mapping[tuple[str, str], SeatWorkStateRecord],
    member_room_ids: list[str],
) -> _WorkStateAggregation:
    """Aggregate by canonical seat order, never by storage return order."""
    states_by_room: dict[str, list[SeatWorkStateView]] = {
        room_id: [] for room_id in member_room_ids
    }
    counts_by_room: dict[str, dict[str, int]] = {
        room_id: _zero_work_counts() for room_id in member_room_ids
    }
    total_counts = _zero_work_counts()
    idle = SeatWorkStateRecord("idle", None)
    for room_id, seat_id in dict.fromkeys(seat_refs):
        if room_id not in states_by_room:
            continue
        record = records.get((room_id, seat_id), idle)
        states_by_room[room_id].append(helper_service._seat_work_state_view(seat_id, record))
        if record.work_state in total_counts:
            counts_by_room[room_id][record.work_state] += 1
            total_counts[record.work_state] += 1
    return _WorkStateAggregation(states_by_room, counts_by_room, total_counts)


@router.get("/api/v1/home-summary", response_model=HomeSummaryResponse)
async def home_summary(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HomeSummaryResponse:
    """One bounded, constant-query summary of every room this user may read."""
    room_rows = (await db.execute(
        select(Room, RoomPermission.role)
        .join(RoomPermission, RoomPermission.room_id == Room.id)
        .where(
            RoomPermission.user_id == user.id,
            RoomPermission.role.in_(("viewer", "member", "owner")),
            Room.is_active == True,  # noqa: E712
        )
        .order_by(Room.created_at.desc(), Room.id)
    )).all()

    rooms = [room for room, _role in room_rows]
    role_by_room = {room.id: role for room, role in room_rows}
    room_ids = [room.id for room in rooms]
    transport_by_room = {room.id: room.transport for room in rooms}
    if not room_ids:
        empty = WorkStateSummary(working=0, blocked=0, needs_review=0)
        return HomeSummaryResponse(rooms=[], room_summaries={}, work_state_summary=empty)

    human_member_rows = (await db.execute(
        select(RoomPermission.room_id, func.count(RoomPermission.id))
        .join(User, RoomPermission.user_id == User.id)
        .where(
            RoomPermission.room_id.in_(room_ids),
            User.user_type != "agent",
        )
        .group_by(RoomPermission.room_id)
    )).all()
    human_member_count_by_room = {
        room_id: int(member_count)
        for room_id, member_count in human_member_rows
    }

    seat_rows = (await db.execute(
        select(AgentSeat, func.coalesce(HelperDevice.owner_user_id, User.owner_user_id), User.display_name)
        .outerjoin(HelperDevice, AgentSeat.helper_id == HelperDevice.id)
        .join(User, AgentSeat.agent_user_id == User.id)
        .where(AgentSeat.room_id.in_(room_ids))
        .order_by(AgentSeat.created_at, AgentSeat.id)
    )).all()

    seats_by_room: dict[str, list[SeatView]] = {room_id: [] for room_id in room_ids}
    live_refs_by_room: dict[str, list[tuple[str, str]]] = {room_id: [] for room_id in room_ids}
    for seat, owner_user_id, display_name in seat_rows:
        view = helper_service._seat_view(seat, owner_user_id, display_name)
        seats_by_room.setdefault(seat.room_id, []).append(view)
        if seat.removed_at is None:
            live_refs_by_room.setdefault(seat.room_id, []).append((seat.room_id, seat.id))

    member_room_ids = [
        room_id for room_id in room_ids
        if role_by_room[room_id] in ("owner", "member")
    ]
    work_refs = [
        ref
        for room_id in member_room_ids
        for ref in live_refs_by_room.get(room_id, [])
    ]
    work_records = await helper_service.get_seat_work_states_batch(work_refs)
    work_aggregation = _aggregate_seat_work_states(work_refs, work_records, member_room_ids)
    work_counts_by_room = work_aggregation.counts_by_room
    work_states_by_room = work_aggregation.states_by_room
    total_work_counts = work_aggregation.total_counts

    owned_room_ids = [room_id for room_id in room_ids if role_by_room[room_id] == "owner"]
    redemptions_by_room: dict[str, list[HomePendingRedemption]] = {
        room_id: [] for room_id in room_ids
    }
    if owned_room_ids:
        redemption_rows = (await db.execute(
            select(RoomInviteRedemption, User.display_name, User.username, RoomInvite.room_id)
            .join(RoomInvite, RoomInviteRedemption.token == RoomInvite.token)
            .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)
            .where(
                RoomInvite.room_id.in_(owned_room_ids),
                RoomInviteRedemption.status == "pending",
            )
            .order_by(RoomInviteRedemption.created_at.desc(), RoomInviteRedemption.id)
        )).all()
        for redemption, display_name, username, invite_room_id in redemption_rows:
            item = redemption.to_dict()
            item.pop("token", None)
            item["redeemer_display_name"] = display_name
            item["redeemer_username"] = username
            redemptions_by_room.setdefault(invite_room_id, []).append(HomePendingRedemption(**item))

    activity_by_room = await activity_service.batched_activity_summaries(
        db, transport_by_room, limit=_ACTIVITY_LIMIT
    )

    summaries: dict[str, HomeRoomSummary] = {}
    for room in rooms:
        seats = seats_by_room.get(room.id, [])
        status_counts = {"pending": 0, "added": 0, "removed": 0}
        for seat in seats:
            if seat.group_status in status_counts:
                status_counts[seat.group_status] += 1
        live_seats = [seat for seat in seats if seat.group_status != "removed"]
        pending_redemptions = redemptions_by_room.get(room.id, [])
        activity_items = activity_by_room.get(room.id, [])
        work_summary = None
        work_states = None
        if room.id in work_counts_by_room:
            work_summary = WorkStateSummary(**work_counts_by_room[room.id])
            work_states = work_states_by_room.get(room.id, [])
        summaries[room.id] = HomeRoomSummary(
            room_id=room.id,
            role=role_by_room[room.id],
            human_member_count=human_member_count_by_room.get(room.id, 0),
            seats=seats,
            seat_count=len(live_seats),
            total_seat_count=len(seats),
            seat_status_counts=SeatStatusCounts(**status_counts),
            paused_seat_count=sum(1 for seat in live_seats if seat.paused_at is not None),
            work_state_summary=work_summary,
            work_states=work_states,
            pending_redemption_count=len(pending_redemptions),
            pending_redemptions=pending_redemptions,
            activity_summary=HomeActivitySummary(
                room_id=room.id,
                items=activity_items,
                count=len(activity_items),
            ),
        )

    return HomeSummaryResponse(
        rooms=[HomeSummaryRoom(**room.to_dict()) for room in rooms],
        room_summaries=summaries,
        work_state_summary=WorkStateSummary(**total_work_counts),
    )
