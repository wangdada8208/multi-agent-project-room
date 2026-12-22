"""HTTP boundary for multi-assistant workflow metadata."""
from __future__ import annotations

from functools import wraps

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.activity.workstream import (
    StaleHeartbeatError,
    WorkstreamFeed,
    WorkstreamHeartbeatIn,
    list_room_workstreams,
    write_workstream_heartbeat,
)
from app.activity.workstream_projection import internal_work_state
from app.core.database import get_db
from app.core.security import get_current_user
from app.helper import service
from app.permissions.service import _is_storable_id, require_role
from app.helper import work_state as work_state_store
from app.helper.models import AgentSeat, HelperDevice
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


class WorkstreamRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        if "POST" not in self.methods:
            return handler

        async def validate_metadata(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, [{
                    "loc": ["body"],
                    "msg": "Invalid workstream metadata",
                    "type": "value_error",
                }]) from None

        return validate_metadata


router = APIRouter(tags=["assistant-workstreams"], route_class=WorkstreamRoute)
_bearer = HTTPBearer(auto_error=False)


def _database_errors(handler):
    @wraps(handler)
    async def guarded(*args, **kwargs):
        try:
            return await handler(*args, **kwargs)
        except SQLAlchemyError:
            try:
                await kwargs["db"].rollback()
            except SQLAlchemyError:
                pass
            raise HTTPException(503, "Workstream storage temporarily unavailable") from None
    return guarded


async def _workstream_actor(
    credentials: HTTPAuthorizationCredentials | None,
    db: AsyncSession,
) -> tuple[HelperDevice | None, User | None]:
    if credentials is None:
        raise HTTPException(401, "Authentication required")
    presented = credentials.credentials
    if (
        not isinstance(presented, str)
        or not presented
        or presented != presented.strip()
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in presented)
    ):
        raise HTTPException(401, "Authentication required")
    if presented.startswith(service.HELPER_TOKEN_PREFIX):
        helper = await service.authenticate_helper(db, presented)
        return helper, None
    user = await get_current_user(
        credentials=HTTPAuthorizationCredentials(scheme=credentials.scheme, credentials=presented),
        db=db,
    )
    return None, user


async def _lock_room_and_fetch_seat(
    db: AsyncSession, room_id: str, seat_id: str
) -> AgentSeat:
    """Lock Room then fetch AgentSeat in 1 SELECT (PG: FOR UPDATE OF Room, AgentSeat).

    Preserves Room -> AgentSeat lock order (no lifecycle path locks AgentSeat
    before Room) and returns the same 404 when the seat is missing or outside
    ``room_id``.
    """
    stmt = (
        select(Room.id, AgentSeat)
        .select_from(Room)
        .join(AgentSeat, and_(AgentSeat.id == seat_id, AgentSeat.room_id == Room.id))
        .where(Room.id == room_id)
        .execution_options(populate_existing=True)
    )
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update(of=(Room, AgentSeat))
    row = (await db.execute(stmt)).first()
    if row is None:
        raise HTTPException(404, "Seat not found")
    return row[1]


async def _set_agent_seat_work_state(
    db: AsyncSession,
    agent: User,
    room_id: str,
    seat_id: str,
    state: work_state_store.WorkState,
) -> None:
    """Cloud agent may report only for its own live seat in the path room."""
    await require_role(room_id, agent, db, min_role="member")
    seat = await service._seat_in_room(db, room_id, seat_id)
    if seat.agent_user_id != agent.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    seat = await _lock_room_and_fetch_seat(db, room_id, seat_id)
    if seat.room_id != room_id or seat.agent_user_id != agent.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await _require_agent_and_sponsor_authority_under_room_lock(db, seat)
    await work_state_store.set_seat_work_state(room_id, seat_id, state)


async def _require_agent_and_sponsor_authority_under_room_lock(
    db: AsyncSession, seat: AgentSeat
) -> None:
    """Verify and lock agent/sponsor memberships and active human sponsor in 1 SELECT.

    Uses INNER JOINs on PostgreSQL so ``FOR UPDATE OF (agent_perm, sponsor_perm)``
    blocks on concurrent membership removal/demotion (never reading stale rows).
    If any required row is absent after locking, falls back to the individual
    locked checks to preserve exact 403 error classification.
    """
    sponsor = aliased(User)
    sponsor_perm = aliased(RoomPermission)
    agent_perm = aliased(RoomPermission)
    stmt = (
        select(agent_perm.role, sponsor.user_type, sponsor.is_active, sponsor_perm.role)
        .select_from(AgentSeat)
        .join(Room, and_(Room.id == AgentSeat.room_id, Room.is_active.is_(True)))
        .join(
            agent_perm,
            and_(
                agent_perm.room_id == AgentSeat.room_id,
                agent_perm.user_id == AgentSeat.agent_user_id,
            ),
        )
    )
    if seat.helper_id is not None:
        stmt = stmt.join(HelperDevice, HelperDevice.id == AgentSeat.helper_id).join(
            sponsor, sponsor.id == HelperDevice.owner_user_id
        )
    else:
        agent_user = aliased(User)
        stmt = stmt.join(agent_user, agent_user.id == AgentSeat.agent_user_id).join(
            sponsor, sponsor.id == agent_user.owner_user_id
        )
    stmt = (
        stmt.join(
            sponsor_perm,
            and_(
                sponsor_perm.room_id == AgentSeat.room_id,
                sponsor_perm.user_id == sponsor.id,
            ),
        )
        .where(AgentSeat.id == seat.id)
        .execution_options(populate_existing=True)
    )
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update(of=(agent_perm, sponsor_perm))
    row = (await db.execute(stmt)).first()
    if row is None:
        await service._require_seat_agent_membership(db, seat)
        await service._require_seat_sponsor_authority_under_room_lock(db, seat)
        raise HTTPException(403, "Requires owner or member role")
    agent_role, sponsor_type, sponsor_active, sponsor_role = row
    if agent_role not in ("owner", "member"):
        raise HTTPException(403, "Requires owner or member role")
    if sponsor_type != "human" or not sponsor_active:
        raise HTTPException(403, "Seat owner unavailable")
    if sponsor_role not in ("owner", "member"):
        raise HTTPException(403, "Requires owner or member role")


async def _write_base_work_state(
    db: AsyncSession,
    helper: HelperDevice | None,
    user: User | None,
    room_id: str,
    payload: WorkstreamHeartbeatIn,
) -> None:
    state = internal_work_state(payload.work_state)
    with work_state_store.use_work_state_ordering(payload.ordering):
        if helper is not None:
            await service.set_seat_work_state_by_helper(db, helper, room_id, payload.seat_id, state)
            return
        if user is None:
            raise HTTPException(401, "Authentication required")
        if user.user_type == "agent":
            await _set_agent_seat_work_state(db, user, room_id, payload.seat_id, state)
            return
        await service.set_seat_work_state_by_user(db, user, room_id, payload.seat_id, state)


@router.get("/api/v1/rooms/{room_id}/workstreams", response_model=WorkstreamFeed)
@_database_errors
async def room_workstreams(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await list_room_workstreams(db, user, room_id)


@router.post("/api/v1/rooms/{room_id}/workstreams/heartbeat", status_code=204)
@_database_errors
async def report_workstream_heartbeat(
    room_id: str,
    payload: WorkstreamHeartbeatIn,
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
):
    if not _is_storable_id(room_id):
        raise HTTPException(403, "No access to this room")
    if ":" in room_id or any(ord(ch) < 32 or ord(ch) == 127 for ch in room_id):
        raise HTTPException(403, "No access to this room")
    helper, user = await _workstream_actor(credentials, db)
    await _write_base_work_state(db, helper, user, room_id, payload)
    try:
        await write_workstream_heartbeat(room_id, payload.seat_id, payload)
    except StaleHeartbeatError:
        raise HTTPException(409, "Heartbeat ordering regresses this seat lane") from None
