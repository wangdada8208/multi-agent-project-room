"""Wave 121B regression/property tests for cross-module write boundaries."""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import uuid
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, assume, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import select, text

from conftest import test_session as make_test_session

from app.activity.models import ActivityEvent
from app.api.templates import _validate_house_rules
from app.core.security import create_access_token
from app.helper import work_state as work_state_store
from app.helper.models import AgentSeat, HelperDevice
from app.knowledge.models import KnowledgeDoc
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str, *, user_type: str = "human", owner_user_id: str | None = None) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w121-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"wave121 {label}",
        user_type=user_type,
        owner_user_id=owner_user_id,
    )


async def _seed_member_room(db, label: str) -> SimpleNamespace:
    member = _user(f"{label}-member")
    db.add(member)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave121 {label}",
        transport="hub",
        created_by=member.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    permission = RoomPermission(
        room_id=room.id,
        user_id=member.id,
        role="member",
        invited_by=member.id,
    )
    db.add(permission)
    await db.commit()
    return SimpleNamespace(member=member, room=room, permission=permission)


async def _add_helper_seat(db, fixture: SimpleNamespace, label: str) -> SimpleNamespace:
    helper_secret = secrets.token_urlsafe(18)
    helper_salt = secrets.token_hex(16)
    helper_id = str(uuid.uuid4())
    helper_token = f"mhp_{helper_id}.{helper_secret}"
    helper = HelperDevice(
        id=helper_id,
        owner_user_id=fixture.member.id,
        device_name=f"wave121-{label}",
        platform="linux",
        token_hash=hashlib.sha256((helper_salt + ":" + helper_token).encode()).hexdigest(),
        token_salt=helper_salt,
    )
    agent = _user(f"{label}-agent", user_type="agent", owner_user_id=fixture.member.id)
    db.add_all([helper, agent])
    await db.flush()
    seat = AgentSeat(
        helper_id=helper.id,
        agent_user_id=agent.id,
        room_id=fixture.room.id,
        agent_key="codex",
        kind="codex",
        xmtp_address="0x" + "1" * 40,
    )
    db.add(seat)
    await db.commit()
    return SimpleNamespace(
        helper=helper,
        helper_token=f"mhp_{helper.id}.{helper_secret}",
        agent=agent,
        seat=seat,
    )


async def _delete_permission_in_new_session(permission_id: str) -> None:
    async with make_test_session() as session:
        permission = await session.get(RoomPermission, permission_id)
        assert permission is not None
        await session.delete(permission)
        await session.commit()


async def _run_permission_revocation_race(db, permission: RoomPermission, start_request):
    """Hold an uncommitted permission delete and prove a writer re-serializes.

    PostgreSQL plain SELECTs see the old committed row, so pre-fix writers
    complete immediately. A correct writer locks the permission row, waits for
    this transaction, and then fails closed after the delete commits.
    """
    if db.get_bind().dialect.name != "postgresql":
        await _delete_permission_in_new_session(permission.id)
        return await start_request()

    lock_session = make_test_session()
    task = None
    try:
        await lock_session.begin()
        locked = await lock_session.get(RoomPermission, permission.id, with_for_update=True)
        assert locked is not None
        await lock_session.delete(locked)
        await lock_session.flush()

        task = asyncio.create_task(start_request())
        observed_wait = False
        for _ in range(150):
            if task.done():
                response = task.result()
                raise AssertionError(
                    "write completed on stale pre-removal authorization: "
                    f"HTTP {getattr(response, 'status_code', '?')} {getattr(response, 'text', '')}"
                )
            waiting = await lock_session.scalar(text("SELECT count(*) FROM pg_locks WHERE NOT granted"))
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError("write did not wait for the member-permission row lock")
        await lock_session.commit()
        return await asyncio.wait_for(task, 4)
    finally:
        if lock_session.in_transaction():
            await lock_session.rollback()
        await lock_session.close()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@given(key=st.text(min_size=1, max_size=256))
@hypothesis_settings(max_examples=12, derandomize=True, database=None, deadline=None)
def test_template_house_rules_error_never_reflects_unsupported_keys_property(key):
    assume(key not in {"scopes", "notes"})

    with pytest.raises(Exception) as excinfo:
        _validate_house_rules({key: "x"})

    detail = getattr(excinfo.value, "detail", None)
    assert detail == "house_rules has unsupported keys"
    assert key not in str(detail)


@pytest.mark.asyncio
async def test_knowledge_create_revalidates_membership_at_write_serialization_point(client, db):
    fixture = await _seed_member_room(db, "doc-race")

    async def write_doc():
        return await client.post(
            f"/api/v1/rooms/{fixture.room.id}/docs",
            headers=_headers(fixture.member),
            json={"title": "race", "content": "must not persist"},
        )

    response = await _run_permission_revocation_race(db, fixture.permission, write_doc)

    assert response.status_code == 403, response.text
    assert (await db.execute(select(KnowledgeDoc).where(KnowledgeDoc.room_id == fixture.room.id))).scalars().all() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("use_helper", [False, True])
async def test_work_state_write_revalidates_membership_at_write_serialization_point(client, db, monkeypatch, use_helper):
    fixture = await _seed_member_room(db, f"workstate-race-{use_helper}")
    seat_fixture = await _add_helper_seat(db, fixture, f"workstate-race-{use_helper}")
    writes = []

    async def spy_write(*args, **kwargs):
        writes.append((args, kwargs))

    monkeypatch.setattr(work_state_store, "set_seat_work_state", spy_write)

    async def write_state():
        headers = {"Authorization": "Bearer " + seat_fixture.helper_token} if use_helper else _headers(fixture.member)
        return await client.post(
            f"/api/v1/rooms/{fixture.room.id}/seats/{seat_fixture.seat.id}/work-state",
            headers=headers,
            json={"work_state": "working"},
        )

    response = await _run_permission_revocation_race(db, fixture.permission, write_state)

    assert response.status_code == 403, response.text
    assert writes == []


@pytest.mark.asyncio
async def test_seat_pause_revalidates_manage_permission_at_write_serialization_point(client, db):
    fixture = await _seed_member_room(db, "seat-pause-race")
    seat_fixture = await _add_helper_seat(db, fixture, "seat-pause-race")

    async def pause_seat():
        return await client.post(
            f"/api/v1/rooms/{fixture.room.id}/seats/{seat_fixture.seat.id}/pause",
            headers=_headers(fixture.member),
        )

    response = await _run_permission_revocation_race(db, fixture.permission, pause_seat)

    assert response.status_code == 403, response.text
    await db.refresh(seat_fixture.seat)
    assert seat_fixture.seat.paused_at is None


@pytest.mark.asyncio
async def test_helper_activity_ingest_revalidates_owner_membership_at_write_serialization_point(client, db):
    fixture = await _seed_member_room(db, "activity-race")
    helper_fixture = await _add_helper_seat(db, fixture, "activity-race")
    event_id = str(uuid.uuid4())

    async def write_activity():
        return await client.post(
            "/api/v1/helpers/me/activity",
            headers={"Authorization": "Bearer " + helper_fixture.helper_token},
            json={
                "events": [{
                    "id": event_id,
                    "room_id": fixture.room.id,
                    "actor_kind": "human",
                    "actor_id": fixture.member.id,
                    "kind": "message",
                    "created_at": "2026-01-01T00:00:00Z",
                }]
            },
        )

    response = await _run_permission_revocation_race(db, fixture.permission, write_activity)

    assert response.status_code == 403, response.text
    assert await db.get(ActivityEvent, event_id) is None


@pytest.mark.asyncio
@given(paused=st.booleans())
@hypothesis_settings(
    max_examples=4,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_seat_lifecycle_revocation_property_never_uses_stale_manage_permission(client, db, paused):
    fixture = await _seed_member_room(db, f"seat-prop-{paused}")
    seat_fixture = await _add_helper_seat(db, fixture, f"seat-prop-{paused}")
    action = "pause" if paused else "group-added"

    async def lifecycle_write():
        return await client.post(
            f"/api/v1/rooms/{fixture.room.id}/seats/{seat_fixture.seat.id}/{action}",
            headers=_headers(fixture.member),
        )

    response = await _run_permission_revocation_race(db, fixture.permission, lifecycle_write)

    assert response.status_code == 403, response.text
    await db.refresh(seat_fixture.seat)
    assert seat_fixture.seat.paused_at is None
    assert seat_fixture.seat.group_status == "pending"
