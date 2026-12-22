"""Seat work-state permissioning and fan-in reads."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.helper import work_state as work_state_store
from app.helper.models import AgentSeat, HelperDevice
from app.helper.service_common import (
    _lock_helper_for_seat_lifecycle,
    _lock_room_for_seat_lifecycle,
    _reject_helper,
    _room_permission,
)
from app.helper.service_seats import _can_manage_seat, _fresh_seat_under_room_lock
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import _is_storable_id, ensure_room_role, require_role


async def _seat_in_room(db: AsyncSession, room_id: str, seat_id: str) -> AgentSeat:
    if not (_is_storable_id(room_id) and _is_storable_id(seat_id)):
        raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, seat_id)
    if seat is None or seat.room_id != room_id:
        raise HTTPException(404, "Seat not found")
    return seat


async def set_seat_work_state_by_user(db: AsyncSession, user: User, room_id: str, seat_id: str,
                                      state: work_state_store.WorkState) -> None:
    """Room owner or the seat's human owner may set this ephemeral state."""
    work_state_store._validate_work_state(state)
    await require_role(room_id, user, db, min_role="member")
    seat = await _seat_in_room(db, room_id, seat_id)
    if not await _can_manage_seat(db, seat, user):
        raise HTTPException(403, "Requires seat owner or room owner")
    seat = await _fresh_seat_under_room_lock(db, seat_id)
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await work_state_store.set_seat_work_state(room_id, seat_id, state)


async def set_seat_work_state_by_helper(db: AsyncSession, helper: HelperDevice, room_id: str, seat_id: str,
                                        state: work_state_store.WorkState) -> None:
    """Only the helper row bound to this seat may report through a helper token."""
    locked_helper = await _lock_helper_for_seat_lifecycle(db, helper.id)
    if locked_helper is None or locked_helper.revoked_at is not None:
        _reject_helper()
    owner = await db.get(User, locked_helper.owner_user_id, populate_existing=True)
    if owner is None or not owner.is_active:
        raise HTTPException(403, "Seat owner unavailable")
    await require_role(room_id, owner, db, min_role="member")
    seat = await _seat_in_room(db, room_id, seat_id)
    if seat.helper_id != helper.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await _lock_room_for_seat_lifecycle(db, room_id)
    room = await db.get(Room, room_id, populate_existing=True)
    if room is None or not room.is_active:
        raise HTTPException(403, "Requires owner or member role")
    owner = await db.get(User, locked_helper.owner_user_id, populate_existing=True, with_for_update=True)
    if owner is None or not owner.is_active:
        raise HTTPException(403, "Seat owner unavailable")
    seat = await db.get(AgentSeat, seat_id, populate_existing=True)
    if seat is None or seat.room_id != room_id or seat.helper_id != locked_helper.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    locked_permission = await _room_permission(db, room_id, owner.id)
    if locked_permission is None or locked_permission.role not in ("owner", "member"):
        raise HTTPException(403, "Requires owner or member role")
    await work_state_store.set_seat_work_state(room_id, seat_id, state)


def _seat_work_state_view(seat_id: str, record: work_state_store.SeatWorkStateRecord) -> work_state_store.SeatWorkStateView:
    updated_at = None
    if record.updated_at is not None:
        updated_at = datetime.fromtimestamp(record.updated_at / 1_000_000_000, timezone.utc).isoformat()
    return work_state_store.SeatWorkStateView(
        seat_id=seat_id,
        work_state=record.work_state,
        updated_at=updated_at,
    )


async def list_seat_work_states(db: AsyncSession, user: User, room_id: str) -> list[work_state_store.SeatWorkStateView]:
    """Room members (member/owner, not viewers) read every seat's ephemeral state."""
    await require_role(room_id, user, db, min_role="member")
    seats = (await db.execute(select(AgentSeat).where(
        AgentSeat.room_id == room_id,
    ).order_by(AgentSeat.created_at, AgentSeat.id))).scalars().all()
    seat_ids = [seat.id for seat in seats]
    records = await work_state_store.get_room_seat_work_states(room_id, seat_ids)
    idle = work_state_store.SeatWorkStateRecord("idle", None)
    return [
        _seat_work_state_view(seat.id, idle if seat.removed_at is not None else records[seat.id])
        for seat in seats
    ]


async def seat_work_state_summary(db: AsyncSession, user: User) -> work_state_store.WorkStateSummary:
    """Cross-room counts over rooms where this user is member/owner (never viewer)."""
    seat_rows = (await db.execute(
        select(RoomPermission.room_id, AgentSeat.id)
        .join(Room, Room.id == RoomPermission.room_id)
        .outerjoin(AgentSeat, and_(
            AgentSeat.room_id == RoomPermission.room_id,
            AgentSeat.removed_at.is_(None),
        ))
        .where(
            RoomPermission.user_id == user.id,
            RoomPermission.role.in_(("owner", "member")),
            Room.is_active == True,  # noqa: E712
        )
        .order_by(RoomPermission.room_id, AgentSeat.created_at, AgentSeat.id)
    )).all()
    seat_refs = [
        (seat_room_id, seat_id)
        for seat_room_id, seat_id in seat_rows
        if seat_id is not None
    ]
    records = await get_seat_work_states_batch(seat_refs)
    return work_state_store.WorkStateSummary(**count_seat_work_state_records(records.values()))


async def get_seat_work_states_batch(
    seat_refs: list[tuple[str, str]],
) -> dict[tuple[str, str], work_state_store.SeatWorkStateRecord]:
    """Read states for seats across many rooms with one Redis MGET.

    This intentionally reuses the storage module's own key, writeback,
    fallback-mirror and selection helpers. Those helpers encode the Redis
    outage semantics proved by the work-state tests; duplicating them here
    would create a second truth. Only the fan-in changes: one key list and
    one MGET replace the former per-room loop.
    """
    unique_refs = list(dict.fromkeys(seat_refs))
    if not unique_refs:
        return {}

    now_ns = work_state_store._now_ns()
    keys = [work_state_store._key(room_id, seat_id) for room_id, seat_id in unique_refs]
    remote_by_key: dict[str, work_state_store._StoredRecord] = {}
    remote_authoritative = False

    client = await work_state_store._get_redis_async()
    if client is not None:
        try:
            await work_state_store._sync_mirrored_keys(client, keys, now_ns)
            values = await client.mget(keys)
            for key, raw in zip(keys, values):
                parsed = work_state_store._parse_stored(raw)
                if parsed is not None:
                    remote_by_key[key] = parsed
            remote_authoritative = True
        except Exception:
            await work_state_store._trip_breaker_async(client)
            remote_by_key = {}

    return {
        ref: work_state_store._select_record(
            key,
            remote_by_key.get(key),
            now_ns,
            remote_authoritative=remote_authoritative,
        )
        for ref, key in zip(unique_refs, keys)
    }


def count_seat_work_state_records(records) -> dict[str, int]:
    """Count only the three public non-idle states; no payload text exists here."""
    counts = {"working": 0, "blocked": 0, "needs_review": 0}
    for record in records:
        if record.work_state in counts:
            counts[record.work_state] += 1
    return counts
