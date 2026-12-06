"""Wave 87A create_seat vs revoke_helper races on real PostgreSQL."""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import engine as test_engine, test_session

from app.helper import service
from app.helper.models import AgentSeat, HelperDevice
from app.helper.schemas import CreateSeatViaLocal
from app.helper.service_common import HELPER_TOKEN_PREFIX, _mint
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 87A concurrency gates require real PostgreSQL",
    ),
]


def _address(seed: int) -> str:
    return "0x" + f"{seed % (16 ** 40):040x}"


def _seat_request(room_id: str, agent_key: str, address_seed: int) -> CreateSeatViaLocal:
    return CreateSeatViaLocal(
        via="local",
        room_id=room_id,
        agent_key=agent_key,
        kind="codex",
        display_name="Wave87A Codex",
        xmtp_address=_address(address_seed),
    )


async def _seed_fixture(db, label: str, *, room_count: int = 1, helper_count: int = 1) -> SimpleNamespace:
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w87a-{label}-owner-{uuid.uuid4().hex[:10]}",
        display_name=f"w87a {label} owner",
        user_type="human",
    )
    db.add(owner)
    await db.flush()

    rooms = []
    for index in range(room_count):
        room = Room(
            id=str(uuid.uuid4()),
            name=f"w87a {label} room {index}",
            transport="hub",
            created_by=owner.id,
        )
        db.add(room)
        rooms.append(room)
    await db.flush()
    for room in rooms:
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))

    helpers = []
    for index in range(helper_count):
        helper_id = str(uuid.uuid4())
        _token, token_hash, token_salt = _mint(HELPER_TOKEN_PREFIX, helper_id)
        helper = HelperDevice(
            id=helper_id,
            owner_user_id=owner.id,
            device_name=f"w87a {label} helper {index}",
            platform="linux",
            token_hash=token_hash,
            token_salt=token_salt,
        )
        db.add(helper)
        helpers.append(helper)
    await db.commit()
    return SimpleNamespace(
        owner_id=owner.id,
        room_ids=[room.id for room in rooms],
        helper_ids=[helper.id for helper in helpers],
    )


async def test_create_committing_while_revoke_scans_cannot_leave_live_seat(db, monkeypatch):
    """The exact READ COMMITTED interleaving from Wave 86A must serialize on the helper row.

    The create transaction is paused after its writes, immediately before commit.  A
    correct revoke transaction must wait for the helper row lock, then observe and
    retire the newly committed seat instead of scanning an empty pre-commit snapshot.
    """
    fixture = await _seed_fixture(db, "commit-race")
    room_id = fixture.room_ids[0]
    helper_id = fixture.helper_ids[0]
    create_db = test_session()
    revoke_db = test_session()
    observe_db = test_session()
    create_task = None
    revoke_task = None

    original_commit = AsyncSession.commit
    create_ready_to_commit = asyncio.Event()
    release_create_commit = asyncio.Event()

    async def pause_create_commit(session):
        if session is create_db and not create_ready_to_commit.is_set():
            create_ready_to_commit.set()
            await release_create_commit.wait()
        return await original_commit(session)

    monkeypatch.setattr(AsyncSession, "commit", pause_create_commit)
    try:
        helper = await create_db.get(HelperDevice, helper_id)
        assert helper is not None
        revoke_pid = await revoke_db.scalar(text("select pg_backend_pid()"))
        assert revoke_pid is not None

        create_task = asyncio.create_task(service.create_seat(
            create_db,
            helper,
            _seat_request(room_id, "race-create", 11),
        ))
        await asyncio.wait_for(create_ready_to_commit.wait(), 5)

        revoke_task = asyncio.create_task(service.revoke_helper(revoke_db, fixture.owner_id, helper_id))
        revoke_finished_before_create = False
        revoke_lock_wait_observed = False
        instrumentation_ready = False
        for _ in range(250):
            if revoke_task.done():
                revoke_finished_before_create = True
                instrumentation_ready = True
                break
            waiting = await observe_db.scalar(text(
                "select count(*) from pg_stat_activity "
                "where pid = :pid and wait_event_type = 'Lock'"
            ), {"pid": revoke_pid})
            if waiting:
                revoke_lock_wait_observed = True
                instrumentation_ready = True
                break
            await asyncio.sleep(0.02)

        release_create_commit.set()
        assert instrumentation_ready, "neither revoke completion nor its helper-lock wait was observed"
        grant = await asyncio.wait_for(create_task, 5)
        await asyncio.wait_for(revoke_task, 5)

        async with test_session() as check:
            helper_row = await check.get(HelperDevice, helper_id)
            seats = (await check.execute(select(AgentSeat).where(
                AgentSeat.helper_id == helper_id,
                AgentSeat.room_id == room_id,
            ))).scalars().all()
            live_seats = [seat for seat in seats if seat.removed_at is None]
            permission_count = await check.scalar(select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == room_id,
                RoomPermission.user_id == grant.agent_user_id,
            ))

        assert helper_row is not None and helper_row.revoked_at is not None
        assert live_seats == [], (
            "revoke_helper committed while create_seat was uncommitted and left "
            f"a live seat for a revoked helper: {[seat.id for seat in live_seats]}"
        )
        assert permission_count == 0, "the revoked helper's seat left an orphaned RoomPermission"
        assert revoke_lock_wait_observed, "revoke_helper did not serialize on the helper row lock"
        assert not revoke_finished_before_create, "revoke_helper committed before the concurrent create_seat"
    finally:
        release_create_commit.set()
        for task in (create_task, revoke_task):
            if task is not None and not task.done():
                task.cancel()
        for task in (create_task, revoke_task):
            if task is not None:
                await asyncio.gather(task, return_exceptions=True)
        for session in (create_db, revoke_db, observe_db):
            await session.close()


async def test_create_seat_rereads_helper_after_revoke_commits(db):
    """A helper object authenticated before revocation cannot reuse its stale revoked_at=None snapshot."""
    fixture = await _seed_fixture(db, "stale-auth")
    room_id = fixture.room_ids[0]
    helper_id = fixture.helper_ids[0]
    stale_db = test_session()
    try:
        stale_helper = await stale_db.get(HelperDevice, helper_id)
        assert stale_helper is not None and stale_helper.revoked_at is None

        async with test_session() as revoke_db:
            await service.revoke_helper(revoke_db, fixture.owner_id, helper_id)

        with pytest.raises(HTTPException) as excinfo:
            await service.create_seat(
                stale_db,
                stale_helper,
                _seat_request(room_id, "after-revoke", 12),
            )
        assert excinfo.value.status_code == 401
        await stale_db.rollback()

        async with test_session() as check:
            seat_count = await check.scalar(select(func.count()).select_from(AgentSeat).where(
                AgentSeat.helper_id == helper_id,
                AgentSeat.room_id == room_id,
                AgentSeat.removed_at.is_(None),
            ))
        assert seat_count == 0
    finally:
        await stale_db.close()


async def _create_in_own_session(fixture, helper_index: int, room_index: int,
                                 agent_key: str, address_seed: int):
    helper_id = fixture.helper_ids[helper_index]
    room_id = fixture.room_ids[room_index]
    async with test_session() as session:
        helper = await session.get(HelperDevice, helper_id)
        assert helper is not None
        try:
            return await service.create_seat(
                session,
                helper,
                _seat_request(room_id, agent_key, address_seed),
            )
        except HTTPException as exc:
            return exc


async def _revoke_in_own_session(fixture, helper_index: int):
    helper_id = fixture.helper_ids[helper_index]
    async with test_session() as session:
        try:
            return await service.revoke_helper(session, fixture.owner_id, helper_id)
        except HTTPException as exc:
            return exc


async def _remove_in_own_session(fixture, room_id: str, seat_id: str):
    async with test_session() as session:
        user = await session.get(User, fixture.owner_id)
        assert user is not None
        try:
            return await service.remove_seat_by_human(session, user, room_id, seat_id)
        except HTTPException as exc:
            return exc


async def _assert_no_revoked_helper_leaks(fixture) -> None:
    async with test_session() as check:
        helpers = (await check.execute(select(HelperDevice).where(
            HelperDevice.id.in_(fixture.helper_ids),
        ))).scalars().all()
        assert all(helper.revoked_at is not None for helper in helpers)

        seats = (await check.execute(select(AgentSeat).where(
            AgentSeat.helper_id.in_(fixture.helper_ids),
        ))).scalars().all()
        live_seats = [seat for seat in seats if seat.removed_at is None]
        assert live_seats == [], (
            "revoked helpers still have live seats: "
            f"{[(seat.helper_id, seat.room_id, seat.id) for seat in live_seats]}"
        )

        agent_ids = select(User.id).where(
            User.owner_user_id == fixture.owner_id,
            User.user_type == "agent",
        )
        permissions = (await check.execute(select(RoomPermission).where(
            RoomPermission.user_id.in_(agent_ids),
            RoomPermission.room_id.in_(fixture.room_ids),
        ))).scalars().all()
        orphaned = []
        for permission in permissions:
            live_count = await check.scalar(select(func.count()).select_from(AgentSeat).where(
                AgentSeat.room_id == permission.room_id,
                AgentSeat.agent_user_id == permission.user_id,
                AgentSeat.removed_at.is_(None),
            ))
            if not live_count:
                orphaned.append((permission.room_id, permission.user_id))
        assert orphaned == [], f"orphaned agent RoomPermission rows: {orphaned}"


async def test_create_revoke_remove_pressure_never_deadlocks_or_leaks(db):
    """Mixed reverse-order pressure must serialize without PostgreSQL deadlock 40P01."""
    for round_index in range(3):
        fixture = await _seed_fixture(db, f"pressure-{round_index}", room_count=2, helper_count=2)
        existing_seats = []
        for helper_index in range(2):
            for room_index, room_id in enumerate(fixture.room_ids):
                grant = await _create_in_own_session(
                    fixture,
                    helper_index,
                    room_index,
                    f"seed-h{helper_index}-r{room_index}",
                    100 + round_index * 20 + helper_index * 4 + room_index,
                )
                assert not isinstance(grant, HTTPException), getattr(grant, "detail", grant)
                existing_seats.append((room_id, grant.seat_id))

        tasks = []
        for helper_index in range(2):
            tasks.append(_revoke_in_own_session(fixture, helper_index))
            for room_index in range(2):
                tasks.append(_create_in_own_session(
                    fixture,
                    helper_index,
                    room_index,
                    f"race-{round_index}-h{helper_index}-r{room_index}",
                    300 + round_index * 20 + helper_index * 4 + room_index,
                ))
        for room_id, seat_id in existing_seats:
            tasks.append(_remove_in_own_session(fixture, room_id, seat_id))

        results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 30)
        unexpected = []
        for result in results:
            if isinstance(result, HTTPException):
                if result.status_code not in {401, 403, 404, 409}:
                    unexpected.append(f"HTTP {result.status_code}: {result.detail}")
            elif isinstance(result, BaseException):
                unexpected.append(repr(result))
        assert unexpected == [], (
            f"round {round_index} produced unexpected errors (deadlock SQLSTATE 40P01 counts here): "
            f"{unexpected}"
        )
        await _assert_no_revoked_helper_leaks(fixture)
