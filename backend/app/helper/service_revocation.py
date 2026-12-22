"""Durable revocation persistence primitives."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.helper.models import AgentSeat, RevocationIntent
from app.permissions.service import _is_storable_id


async def _active_revocation(db: AsyncSession, target_key: str) -> RevocationIntent | None:
    if not _is_storable_id(target_key):
        return None
    return (await db.execute(select(RevocationIntent).where(
        RevocationIntent.target_key == target_key,
        RevocationIntent.status == "revoking",
    ).order_by(RevocationIntent.generation.desc()).limit(1))).scalar_one_or_none()


async def active_revocation_for_seat(db: AsyncSession, seat: AgentSeat) -> RevocationIntent | None:
    if seat is None or not _is_storable_id(getattr(seat, "id", None)):
        return None
    return await _active_revocation(db, f"seat:{seat.id}")


async def active_revocation_for_room_user(db: AsyncSession, room_id: str, user_id: str) -> RevocationIntent | None:
    if not (_is_storable_id(room_id) and _is_storable_id(user_id)): return None
    return (await db.execute(select(RevocationIntent).where(
        RevocationIntent.room_id == room_id,
        RevocationIntent.target_user_id == user_id,
        RevocationIntent.status == "revoking",
    ).order_by(RevocationIntent.generation.desc()).limit(1))).scalar_one_or_none()


async def member_revocation_exists(db: AsyncSession, room_id: str, user_id: str) -> bool:
    if not (_is_storable_id(room_id) and _is_storable_id(user_id)): return False
    return (await db.scalar(
        select(RevocationIntent.id)
        .where(RevocationIntent.target_key == f"member:{room_id}:{user_id}")
        .limit(1)
    )) is not None


async def latest_member_revocation(db: AsyncSession, room_id: str, user_id: str) -> RevocationIntent | None:
    if not _ids_ok(room_id, user_id): return None
    return (await db.execute(select(RevocationIntent).where(
        RevocationIntent.target_key == f"member:{room_id}:{user_id}"
    ).order_by(RevocationIntent.created_at.desc(), RevocationIntent.generation.desc()).limit(1))).scalar_one_or_none()


def _ids_ok(room_id: str, user_id: str) -> bool:
    return _is_storable_id(room_id) and _is_storable_id(user_id)


async def next_revocation_generation(db: AsyncSession, target_key: str) -> int:
    if not _is_storable_id(target_key):
        return 1
    return int((await db.scalar(select(func.max(RevocationIntent.generation)).where(
        RevocationIntent.target_key == target_key))) or 0) + 1


async def insert_revocation_intent(db: AsyncSession, row: RevocationIntent) -> RevocationIntent:
    if row is None or not _ids_ok(getattr(row, "target_key", None), getattr(row, "room_id", None)):
        raise HTTPException(409, "Revocation intent conflict")
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        existing = await _active_revocation(db, row.target_key)
        if existing is not None:
            return existing
        raise HTTPException(409, "Revocation intent conflict") from None
    return row
