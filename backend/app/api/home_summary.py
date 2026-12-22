"""Additive batched home summary endpoint.

The response is metadata-only. It deliberately contains no message bodies,
no approval descriptions, no task queries/results and no task-event payloads;
for XMTP rooms approval titles are suppressed as well.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Literal, Mapping, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, Integer, and_, case, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.activity import service as activity_service
from app.activity.schemas import ActivityItem
from app.api.rooms import ROOM_PAGE_SIZE, RoomCursor, encode_room_cursor, room_page_after
from app.core.tagged_union import tagged_select, union_column_types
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

def _validate_home_cursor(request: Request) -> None:
    cursors = request.query_params.getlist("cursor")
    if len(cursors) > 1:
        raise HTTPException(422, "Invalid room cursor")
    if cursors and (not cursors[0] or cursors[0] != cursors[0].strip() or "\0" in cursors[0] or any(0xD800 <= ord(c) <= 0xDFFF for c in cursors[0])):
        raise HTTPException(422, "Invalid room cursor")
    if cursors and (len(cursors[0]) > 512 or any(ord(c) < 32 or ord(c) == 127 or 0x80 <= ord(c) <= 0x9F for c in cursors[0])):
        raise HTTPException(422, "Invalid room cursor")


_ACTIVITY_LIMIT = 5
_HOME_SEATS_PER_ROOM_LIMIT = 20
_HOME_REDEMPTIONS_PER_ROOM_LIMIT = 20

_HOME_CORE_COLUMNS = union_column_types(
    ("sort_order", Integer()),
    ("room_id", Room.id.type),
    ("role", RoomPermission.role.type),
    ("room_name", Room.name.type),
    ("room_description", Room.description.type),
    ("room_created_by", Room.created_by.type),
    ("room_is_active", Room.is_active.type),
    ("room_transport", Room.transport.type),
    ("room_xmtp_group_id", Room.xmtp_group_id.type),
    ("room_settings_version", Room.settings_version.type),
    ("room_created_at", Room.created_at.type),
    ("has_pending_redemptions", Boolean()),
    ("human_count", Integer()),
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
    ("seat_room_total", Integer()),
    ("seat_live_total", Integer()),
    ("seat_paused_live_total", Integer()),
    ("seat_pending_total", Integer()),
    ("seat_added_total", Integer()),
    ("seat_removed_total", Integer()),
)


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
    has_more: bool = False
    next_cursor: str | None = None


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
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    cursor: RoomCursor = None,
) -> HomeSummaryResponse | JSONResponse:
    """One bounded, constant-query summary of a page of rooms this user may read."""
    if len(request.query_params.getlist("cursor")) > 1:
        raise HTTPException(422, "Invalid room cursor")
    _validate_home_cursor(request)
    accessible_room_candidates = (
        select(
            Room.id.label("room_id"),
            RoomPermission.role.label("role"),
            Room.name.label("room_name"),
            Room.description.label("room_description"),
            Room.created_by.label("room_created_by"),
            Room.is_active.label("room_is_active"),
            Room.transport.label("room_transport"),
            Room.xmtp_group_id.label("room_xmtp_group_id"),
            Room.settings_version.label("room_settings_version"),
            Room.created_at.label("room_created_at"),
            func.row_number().over(order_by=(Room.created_at.desc(), Room.id)).label("sort_order"),
        )
        .join(RoomPermission, RoomPermission.room_id == Room.id)
        .where(
            RoomPermission.user_id == user.id,
            RoomPermission.role.in_(("viewer", "member", "owner")),
            Room.is_active == True,  # noqa: E712
            room_page_after(cursor),
        )
        .order_by(Room.created_at.desc(), Room.id)
        .limit(ROOM_PAGE_SIZE + 1)
    ).cte("home_accessible_room_candidates")
    accessible_rooms = select(accessible_room_candidates).where(
        accessible_room_candidates.c.sort_order <= ROOM_PAGE_SIZE
    ).cte("home_accessible_rooms")

    has_pending_redemptions = select(1).select_from(RoomInvite).join(
        RoomInviteRedemption, RoomInviteRedemption.token == RoomInvite.token
    ).where(
        RoomInvite.room_id == accessible_room_candidates.c.room_id,
        RoomInviteRedemption.status == "pending",
    ).exists()
    room_select = tagged_select(_HOME_CORE_COLUMNS, "room", {
        "sort_order": accessible_room_candidates.c.sort_order,
        "room_id": accessible_room_candidates.c.room_id,
        "role": accessible_room_candidates.c.role,
        "room_name": accessible_room_candidates.c.room_name,
        "room_description": accessible_room_candidates.c.room_description,
        "room_created_by": accessible_room_candidates.c.room_created_by,
        "room_is_active": accessible_room_candidates.c.room_is_active,
        "room_transport": accessible_room_candidates.c.room_transport,
        "room_xmtp_group_id": accessible_room_candidates.c.room_xmtp_group_id,
        "room_settings_version": accessible_room_candidates.c.room_settings_version,
        "room_created_at": accessible_room_candidates.c.room_created_at,
        "has_pending_redemptions": case((and_(
            accessible_room_candidates.c.role == "owner",
            accessible_room_candidates.c.sort_order <= ROOM_PAGE_SIZE,
        ), has_pending_redemptions), else_=False),
    })
    human_count_select = tagged_select(_HOME_CORE_COLUMNS, "member_count", {
        "room_id": RoomPermission.room_id,
        "human_count": func.count(RoomPermission.id),
    }).select_from(RoomPermission).join(
        User, RoomPermission.user_id == User.id
    ).join(
        accessible_rooms, accessible_rooms.c.room_id == RoomPermission.room_id
    ).where(
        User.user_type != "agent",
    ).group_by(RoomPermission.room_id)
    seat_candidates = select(
        AgentSeat.room_id.label("room_id"),
        AgentSeat.id.label("seat_id"),
        AgentSeat.agent_user_id.label("seat_agent_user_id"),
        AgentSeat.kind.label("seat_kind"),
        AgentSeat.xmtp_address.label("seat_xmtp_address"),
        AgentSeat.group_status.label("seat_group_status"),
        AgentSeat.source.label("seat_source"),
        AgentSeat.created_at.label("seat_created_at"),
        AgentSeat.paused_at.label("seat_paused_at"),
        AgentSeat.removed_at.label("seat_removed_at"),
        func.coalesce(HelperDevice.owner_user_id, User.owner_user_id).label("seat_owner_user_id"),
        User.display_name.label("seat_agent_display_name"),
        func.row_number().over(
            partition_by=AgentSeat.room_id,
            order_by=(AgentSeat.created_at, AgentSeat.id),
        ).label("seat_room_rank"),
        func.count(AgentSeat.id).over(partition_by=AgentSeat.room_id).label("seat_room_total"),
        func.sum(case((AgentSeat.removed_at.is_(None), 1), else_=0)).over(
            partition_by=AgentSeat.room_id
        ).label("seat_live_total"),
        func.sum(case(((AgentSeat.removed_at.is_(None)) & (AgentSeat.paused_at.is_not(None)), 1), else_=0)).over(
            partition_by=AgentSeat.room_id
        ).label("seat_paused_live_total"),
        func.sum(case((AgentSeat.group_status == "pending", 1), else_=0)).over(
            partition_by=AgentSeat.room_id
        ).label("seat_pending_total"),
        func.sum(case((AgentSeat.group_status == "added", 1), else_=0)).over(
            partition_by=AgentSeat.room_id
        ).label("seat_added_total"),
        func.sum(case((AgentSeat.group_status == "removed", 1), else_=0)).over(
            partition_by=AgentSeat.room_id
        ).label("seat_removed_total"),
    ).select_from(AgentSeat).outerjoin(
        HelperDevice, AgentSeat.helper_id == HelperDevice.id
    ).join(
        User, AgentSeat.agent_user_id == User.id
    ).join(
        accessible_rooms, accessible_rooms.c.room_id == AgentSeat.room_id
    ).subquery("home_seat_candidates")
    seat_select = tagged_select(_HOME_CORE_COLUMNS, "seat", {
        "sort_order": seat_candidates.c.seat_room_rank,
        "room_id": seat_candidates.c.room_id,
        "seat_id": seat_candidates.c.seat_id,
        "seat_agent_user_id": seat_candidates.c.seat_agent_user_id,
        "seat_kind": seat_candidates.c.seat_kind,
        "seat_xmtp_address": seat_candidates.c.seat_xmtp_address,
        "seat_group_status": seat_candidates.c.seat_group_status,
        "seat_source": seat_candidates.c.seat_source,
        "seat_created_at": seat_candidates.c.seat_created_at,
        "seat_paused_at": seat_candidates.c.seat_paused_at,
        "seat_removed_at": seat_candidates.c.seat_removed_at,
        "seat_owner_user_id": seat_candidates.c.seat_owner_user_id,
        "seat_agent_display_name": seat_candidates.c.seat_agent_display_name,
        "seat_room_total": seat_candidates.c.seat_room_total,
        "seat_live_total": seat_candidates.c.seat_live_total,
        "seat_paused_live_total": seat_candidates.c.seat_paused_live_total,
        "seat_pending_total": seat_candidates.c.seat_pending_total,
        "seat_added_total": seat_candidates.c.seat_added_total,
        "seat_removed_total": seat_candidates.c.seat_removed_total,
    }).select_from(seat_candidates).where(
        seat_candidates.c.seat_room_rank <= _HOME_SEATS_PER_ROOM_LIMIT
    )

    core_rows = (await db.execute(
        union_all(room_select, human_count_select, seat_select)
    )).mappings().all()

    room_rows = sorted(
        (row for row in core_rows if row["section"] == "room"),
        key=lambda row: row["sort_order"],
    )
    has_more = len(room_rows) > ROOM_PAGE_SIZE
    room_rows = room_rows[:ROOM_PAGE_SIZE]
    has_pending = any(row["has_pending_redemptions"] for row in room_rows)
    rooms = [
        SimpleNamespace(
            id=row["room_id"],
            transport=row["room_transport"],
            payload={
                "id": row["room_id"],
                "name": row["room_name"],
                "description": row["room_description"],
                "created_by": row["room_created_by"],
                "is_active": row["room_is_active"],
                "transport": row["room_transport"],
                "xmtp_group_id": row["room_xmtp_group_id"],
                "settings_version": row["room_settings_version"],
                "created_at": row["room_created_at"].isoformat() if row["room_created_at"] else None,
            },
        )
        for row in room_rows
    ]
    role_by_room = {row["room_id"]: row["role"] for row in room_rows}
    room_ids = [room.id for room in rooms]
    transport_by_room = {room.id: room.transport for room in rooms}
    if not room_ids:
        empty = HomeSummaryResponse(
            rooms=[], room_summaries={}, work_state_summary=WorkStateSummary(working=0, blocked=0, needs_review=0)
        )
        return empty if cursor is not None else JSONResponse(empty.model_dump(exclude_unset=True))

    human_member_count_by_room = {
        row["room_id"]: int(row["human_count"])
        for row in core_rows
        if row["section"] == "member_count"
    }

    seats_by_room: dict[str, list[SeatView]] = {room_id: [] for room_id in room_ids}
    live_refs_by_room: dict[str, list[tuple[str, str]]] = {room_id: [] for room_id in room_ids}
    seat_rows = sorted(
        (row for row in core_rows if row["section"] == "seat"),
        key=lambda row: row["sort_order"],
    )
    seat_totals_by_room = {}
    for row in seat_rows:
        seat_totals_by_room.setdefault(row["room_id"], {
            "total": int(row["seat_room_total"] or 0),
            "live": int(row["seat_live_total"] or 0),
            "paused_live": int(row["seat_paused_live_total"] or 0),
            "pending": int(row["seat_pending_total"] or 0),
            "added": int(row["seat_added_total"] or 0),
            "removed": int(row["seat_removed_total"] or 0),
        })
        seat = SimpleNamespace(
            id=row["seat_id"],
            room_id=row["room_id"],
            agent_user_id=row["seat_agent_user_id"],
            kind=row["seat_kind"],
            xmtp_address=row["seat_xmtp_address"],
            group_status=row["seat_group_status"],
            source=row["seat_source"],
            paused_at=row["seat_paused_at"],
            removed_at=row["seat_removed_at"],
        )
        owner_user_id = row["seat_owner_user_id"]
        display_name = row["seat_agent_display_name"]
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
    pending_redemption_status = RoomInviteRedemption.status == "pending"
    redemptions_by_room: dict[str, list[HomePendingRedemption]] = {
        room_id: [] for room_id in room_ids
    }
    redemption_totals_by_room = {room_id: 0 for room_id in room_ids}
    if has_pending:
        ranked_redemptions = select(
            RoomInviteRedemption,
            User.display_name.label("display_name"),
            User.username.label("username"),
            RoomInvite.room_id.label("invite_room_id"),
            func.row_number().over(
                partition_by=RoomInvite.room_id,
                order_by=(RoomInviteRedemption.created_at.desc(), RoomInviteRedemption.id),
            ).label("room_rank"),
            func.count(RoomInviteRedemption.id).over(
                partition_by=RoomInvite.room_id
            ).label("room_total"),
        ).join(
            RoomInvite, RoomInviteRedemption.token == RoomInvite.token
        ).outerjoin(
            User, RoomInviteRedemption.redeemer_user_id == User.id
        ).where(
            RoomInvite.room_id.in_(owned_room_ids),
            pending_redemption_status,
        ).subquery("home_pending_redemptions")
        redemption_entity = aliased(RoomInviteRedemption, ranked_redemptions)
        redemption_rows = (await db.execute(
            select(
                redemption_entity,
                ranked_redemptions.c.display_name,
                ranked_redemptions.c.username,
                ranked_redemptions.c.invite_room_id,
                ranked_redemptions.c.room_total,
            ).where(
                ranked_redemptions.c.room_rank <= _HOME_REDEMPTIONS_PER_ROOM_LIMIT
            ).order_by(ranked_redemptions.c.room_rank)
        )).all() if owned_room_ids else ()
        for redemption, display_name, username, invite_room_id, room_total in redemption_rows:
            redemption_totals_by_room[invite_room_id] = int(room_total or 0)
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
        totals = seat_totals_by_room.get(room.id, {
            "total": 0, "live": 0, "paused_live": 0, "pending": 0, "added": 0, "removed": 0,
        })
        status_counts = {"pending": totals["pending"], "added": totals["added"], "removed": totals["removed"]}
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
            seat_count=totals["live"],
            total_seat_count=totals["total"],
            seat_status_counts=SeatStatusCounts(**status_counts),
            paused_seat_count=totals["paused_live"],
            work_state_summary=work_summary,
            work_states=work_states,
            pending_redemption_count=redemption_totals_by_room.get(room.id, 0),
            pending_redemptions=pending_redemptions,
            activity_summary=HomeActivitySummary(
                room_id=room.id,
                items=activity_items,
                count=len(activity_items),
            ),
        )

    return HomeSummaryResponse(
        rooms=[HomeSummaryRoom(**room.payload) for room in rooms],
        room_summaries=summaries,
        work_state_summary=WorkStateSummary(**total_work_counts),
        has_more=has_more,
        next_cursor=(
            encode_room_cursor(room_rows[-1]["room_created_at"], room_rows[-1]["room_id"])
            if has_more else None
        ),
    )
