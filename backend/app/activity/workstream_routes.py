"""HTTP boundary for multi-assistant workflow metadata."""
from __future__ import annotations

from functools import wraps

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.permissions.service import require_role
from app.helper import work_state as work_state_store
from app.helper.models import HelperDevice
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
    if presented.startswith(service.HELPER_TOKEN_PREFIX):
        helper = await service.authenticate_helper(db, presented)
        return helper, None
    user = await get_current_user(
        credentials=HTTPAuthorizationCredentials(scheme=credentials.scheme, credentials=presented),
        db=db,
    )
    return None, user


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
    await service._lock_room_for_seat_lifecycle(db, room_id)
    seat = await service._fresh_seat_under_room_lock(db, seat_id)
    if seat.room_id != room_id or seat.agent_user_id != agent.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await service._require_seat_agent_membership(db, seat)
    await service._require_seat_sponsor_authority_under_room_lock(db, seat)
    await work_state_store.set_seat_work_state(room_id, seat_id, state)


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
    helper, user = await _workstream_actor(credentials, db)
    await _write_base_work_state(db, helper, user, room_id, payload)
    try:
        await write_workstream_heartbeat(room_id, payload.seat_id, payload)
    except StaleHeartbeatError:
        raise HTTPException(409, "Heartbeat ordering regresses this seat lane") from None
