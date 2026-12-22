"""Ephemeral seat work-state HTTP API.

The write endpoint accepts either the owning helper token or a user JWT.  The
request schema admits only the four-state enum; validation failures are fixed
shape so an attacker's extra plaintext fields are never reflected by the Hub.
"""
from __future__ import annotations

from functools import wraps

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.helper import service
from app.helper.models import HelperDevice
from app.helper.work_state import SeatWorkStateView, WorkStateSummary, WorkStateUpdate, use_work_state_ordering
from app.models.user import User


class WorkStateRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def validate_work_state(request: Request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, [{
                    "loc": ["body"],
                    "msg": "Invalid work state",
                    "type": "value_error",
                }]) from None

        return validate_work_state


router = APIRouter(tags=["seat-work-states"], route_class=WorkStateRoute)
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
            raise HTTPException(503, "Work-state storage temporarily unavailable") from None
    return guarded


async def _work_state_actor(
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


def _is_storable_path_id(value: str) -> bool:
    if not isinstance(value, str):
        return False
    return bool(value) and "\0" not in value and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)


@router.post("/api/v1/rooms/{room_id}/seats/{seat_id}/work-state", status_code=204)
@_database_errors
async def set_room_seat_work_state(
    room_id: str,
    seat_id: str,
    payload: WorkStateUpdate,
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
):
    helper, user = await _work_state_actor(credentials, db)
    if not _is_storable_path_id(room_id):
        raise HTTPException(403, "No access to this room")
    if not _is_storable_path_id(seat_id):
        raise HTTPException(404, "Seat not found")
    with use_work_state_ordering(payload.ordering):
        if helper is not None:
            await service.set_seat_work_state_by_helper(db, helper, room_id, seat_id, payload.work_state)
            return
        if user is None:
            raise HTTPException(401, "Authentication required")
        await service.set_seat_work_state_by_user(db, user, room_id, seat_id, payload.work_state)


@router.get("/api/v1/rooms/{room_id}/seat-work-states", response_model=list[SeatWorkStateView])
@_database_errors
async def room_seat_work_states(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not _is_storable_path_id(room_id):
        raise HTTPException(403, "No access to this room")
    return await service.list_seat_work_states(db, user, room_id)


@router.get("/api/v1/seat-work-states/summary", response_model=WorkStateSummary)
@_database_errors
async def seat_work_states_summary(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await service.seat_work_state_summary(db, user)
