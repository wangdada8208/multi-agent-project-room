"""PostgreSQL concurrency proof for one-shot XMTP room binding."""
from __future__ import annotations

import asyncio
import threading
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api import rooms as rooms_api
from app.api.rooms import XmtpBindingRequest
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from conftest import engine


@pytest.mark.asyncio
async def test_concurrent_distinct_group_binding_has_exactly_one_winner(db):
    if engine.dialect.name != "postgresql":
        pytest.skip("requires real PostgreSQL row-lock semantics")

    owner = User(
        id=str(uuid.uuid4()),
        username=f"atomic-owner-{uuid.uuid4().hex[:10]}",
        display_name="atomic owner",
        user_type="human",
    )
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name="atomic binding room",
        created_by=owner.id,
        transport="xmtp",
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    database_url = engine.url.render_as_string(hide_password=False)
    original_require_role = rooms_api.require_role
    barrier = threading.Barrier(2)

    async def synchronized_require_role(*args, **kwargs):
        result = await original_require_role(*args, **kwargs)
        # Both independent PostgreSQL sessions finish authorization and arrive
        # at the conditional UPDATE together. asyncio.to_thread keeps the two
        # worker event loops alive while the barrier pairs them.
        await asyncio.to_thread(barrier.wait, 5)
        return result

    outcomes: list[tuple[str, object]] = []
    errors: list[BaseException] = []

    def invoke(group_id: str) -> None:
        async def run() -> None:
            local_engine = create_async_engine(database_url, poolclass=NullPool)
            factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
            try:
                async with factory() as session:
                    user = await session.get(User, owner.id)
                    assert user is not None
                    try:
                        payload = await rooms_api.bind_xmtp_group(
                            room.id,
                            XmtpBindingRequest(xmtp_group_id=group_id),
                            db=session,
                            current_user=user,
                        )
                        outcomes.append(("ok", payload["xmtp_group_id"]))
                    except HTTPException as exc:
                        outcomes.append(("http", exc.status_code))
            finally:
                await local_engine.dispose()

        try:
            asyncio.run(run())
        except BaseException as exc:  # pragma: no cover - failure detail is asserted below
            errors.append(exc)

    rooms_api.require_role = synchronized_require_role
    try:
        threads = [
            threading.Thread(target=invoke, args=("group-atomic-a",), daemon=True),
            threading.Thread(target=invoke, args=("group-atomic-b",), daemon=True),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        assert all(not thread.is_alive() for thread in threads), "concurrent binding threads deadlocked"
    finally:
        rooms_api.require_role = original_require_role

    assert not errors
    assert len(outcomes) == 2, outcomes
    assert [item[0] for item in outcomes].count("ok") == 1, outcomes
    assert [item[1] for item in outcomes if item[0] == "http"] == [409], outcomes
    winner = next(item[1] for item in outcomes if item[0] == "ok")
    assert winner in {"group-atomic-a", "group-atomic-b"}

    await db.refresh(room)
    assert room.xmtp_group_id == winner
