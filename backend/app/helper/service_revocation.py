"""Durable revocation persistence primitives."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.helper.models import AgentSeat, RevocationIntent


async def _active_revocation(db: AsyncSession, target_key: str) -> RevocationIntent | None:
    return (await db.execute(select(RevocationIntent).where(
        RevocationIntent.target_key == target_key,
        RevocationIntent.status == "revoking",
    ).order_by(RevocationIntent.generation.desc()).limit(1))).scalar_one_or_none()


async def active_revocation_for_seat(db: AsyncSession, seat: AgentSeat) -> RevocationIntent | None:
    return await _active_revocation(db, f"seat:{seat.id}")


async def next_revocation_generation(db: AsyncSession, target_key: str) -> int:
    return int((await db.scalar(select(func.max(RevocationIntent.generation)).where(
        RevocationIntent.target_key == target_key))) or 0) + 1


async def insert_revocation_intent(db: AsyncSession, row: RevocationIntent) -> RevocationIntent:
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
