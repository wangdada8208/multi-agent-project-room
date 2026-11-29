"""Database isolation helpers for property tests."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base


async def reset_database(db: AsyncSession) -> None:
    await db.rollback()
    tables = list(Base.metadata.sorted_tables)
    if not tables:
        return
    bind = db.get_bind()
    sync_bind = getattr(bind, "sync_engine", bind)
    if sync_bind.dialect.name == "postgresql":
        names = ", ".join(f'"{table.name}"' for table in tables)
        await db.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    else:
        for table in reversed(tables):
            await db.execute(table.delete())
    await db.commit()
