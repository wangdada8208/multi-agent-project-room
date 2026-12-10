"""Wave 125B regression/property tests for helper, seat and workstream authority."""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import text

from conftest import test_session as make_test_session

from app.activity.models import ActivityEvent
from app.core.security import create_access_token
from app.helper.models import AgentSeat, HelperDevice
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _helper_headers(helper_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {helper_token}"}


def _user(label: str, *, user_type: str = "human", owner_user_id: str | None = None) -> User:
    return User(
        username=f"w125-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"wave125 {label}",
        user_type=user_type,
        owner_user_id=owner_user_id,
    )


def _address() -> str:
    return "0x" + (uuid.uuid4().hex * 2)[:40]


async def _seed_room_with_member(db, label: str) -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    member = _user(f"{label}-member")
    db.add_all([owner, member])
    await db.flush()
    room = Room(
        name=f"wave125 {label}",
        transport="hub",
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    owner_permission = RoomPermission(
        room_id=room.id,
        user_id=owner.id,
        role="owner",
        invited_by=owner.id,
    )
    member_permission = RoomPermission(
        room_id=room.id,
        user_id=member.id,
        role="member",
        invited_by=owner.id,
    )
    db.add_all([owner_permission, member_permission])
    await db.commit()
    return SimpleNamespace(
        owner=owner,
        member=member,
        room=room,
        owner_permission=owner_permission,
        member_permission=member_permission,
    )


def _new_helper(member: User, label: str) -> tuple[HelperDevice, str]:
    helper_secret = secrets.token_urlsafe(18)
    helper_salt = secrets.token_hex(16)
    helper_id = str(uuid.uuid4())
    helper_token = f"mhp_{helper_id}.{helper_secret}"
    helper = HelperDevice(
        id=helper_id,
        owner_user_id=member.id,
        device_name=f"wave125-{label}"[:64],
        platform="linux",
        token_hash=hashlib.sha256((helper_salt + ":" + helper_token).encode()).hexdigest(),
        token_salt=helper_salt,
        # A fresh last_seen keeps authentication from writing the same row that
        # the race harness locks; the test must prove the service-side lock.
        last_seen_at=datetime.now(timezone.utc),
    )
    return helper, helper_token


async def _add_seat(
    db,
    fixture: SimpleNamespace,
    label: str,
    *,
    source: str = "helper",
    include_agent_permission: bool = False,
) -> SimpleNamespace:
    agent = _user(f"{label}-agent", user_type="agent", owner_user_id=fixture.member.id)
    db.add(agent)
    helper = None
    helper_token = None
    if source == "helper":
        helper, helper_token = _new_helper(fixture.member, label)
        db.add(helper)
    await db.flush()
    if include_agent_permission:
        db.add(RoomPermission(
            room_id=fixture.room.id,
            user_id=agent.id,
            role="member",
            invited_by=fixture.member.id,
        ))
    seat = AgentSeat(
        helper_id=helper.id if helper is not None else None,
        agent_user_id=agent.id,
        room_id=fixture.room.id,
        agent_key="codex",
        kind="codex" if source == "helper" else "cloud-agent",
        xmtp_address=_address(),
        source=source,
    )
    db.add(seat)
    await db.commit()
    return SimpleNamespace(
        helper=helper,
        helper_token=helper_token,
        agent=agent,
        seat=seat,
    )


async def _mutate_row_in_new_session(model, row_id: str, mutate) -> None:
    async with make_test_session() as session:
        row = await session.get(model, row_id)
        assert row is not None
        await mutate(session, row)
        await session.commit()


async def _run_row_mutation_race(db, model, row_id: str, mutate, start_request, stale_message: str):
    """Hold an uncommitted row mutation and prove the writer re-serializes.

    PostgreSQL plain SELECTs still see the old committed row. A correct writer
    locks the row, waits for this mutation to commit, and then fails closed.
    """
    if db.get_bind().dialect.name != "postgresql":
        await _mutate_row_in_new_session(model, row_id, mutate)
        return await start_request()

    lock_session = make_test_session()
    task = None
    try:
        await lock_session.begin()
        locked = await lock_session.get(model, row_id, with_for_update=True)
        assert locked is not None
        await mutate(lock_session, locked)
        await lock_session.flush()

        task = asyncio.create_task(start_request())
        observed_wait = False
        for _ in range(150):
            if task.done():
                response = task.result()
                raise AssertionError(
                    f"{stale_message}: HTTP {getattr(response, 'status_code', '?')} "
                    f"{getattr(response, 'text', '')}"
                )
            waiting = await lock_session.scalar(text("SELECT count(*) FROM pg_locks WHERE NOT granted"))
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError("write did not wait for the authority row lock")
        await lock_session.commit()
        return await asyncio.wait_for(task, 4)
    finally:
        if lock_session.in_transaction():
            await lock_session.rollback()
        await lock_session.close()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def _mark_helper_revoked(_session, row: HelperDevice) -> None:
    row.revoked_at = datetime.now(timezone.utc)


async def _delete_row(session, row) -> None:
    await session.delete(row)


def _workstream_payload(seat_id: str) -> dict:
    return {
        "seat_id": seat_id,
        "work_state": "working",
        "phase_code": "editing",
        "current_action": "整理实现",
        "next_step": "继续",
    }


@pytest.mark.asyncio
@given(
    source=st.sampled_from(["helper", "invite"]),
    sponsor_role=st.sampled_from(["owner", "member", "viewer"]),
)
@hypothesis_settings(
    max_examples=6,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_cloud_agent_workstream_requires_owner_member_authority_property(client, db, source, sponsor_role):
    """A seat agent cannot keep reporting after its human sponsor becomes a viewer."""
    fixture = await _seed_room_with_member(db, f"cloud-prop-{source}-{sponsor_role}")
    seat_fixture = await _add_seat(
        db,
        fixture,
        f"cloud-prop-{source}-{sponsor_role}",
        source=source,
        include_agent_permission=True,
    )
    fixture.member_permission.role = sponsor_role
    await db.commit()

    response = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/workstreams/heartbeat",
        headers=_headers(seat_fixture.agent),
        json=_workstream_payload(seat_fixture.seat.id),
    )

    if sponsor_role == "viewer":
        assert response.status_code == 403, response.text
    else:
        assert response.status_code == 204, response.text


@pytest.mark.asyncio
@given(
    source=st.sampled_from(["helper", "invite"]),
    sponsor_role=st.sampled_from(["owner", "member", "viewer"]),
)
@hypothesis_settings(
    max_examples=6,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_cloud_agent_activity_requires_owner_member_authority_property(client, db, source, sponsor_role):
    """Activity ingest uses the same delegated-authority boundary as other agent writes."""
    fixture = await _seed_room_with_member(db, f"activity-prop-{source}-{sponsor_role}")
    seat_fixture = await _add_seat(
        db,
        fixture,
        f"activity-prop-{source}-{sponsor_role}",
        source=source,
        include_agent_permission=True,
    )
    fixture.member_permission.role = sponsor_role
    await db.commit()
    event_id = str(uuid.uuid4())

    response = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/activity",
        headers=_headers(seat_fixture.agent),
        json={
            "events": [{
                "id": event_id,
                "room_id": fixture.room.id,
                "actor_kind": "agent",
                "actor_id": seat_fixture.agent.id,
                "kind": "message",
                "created_at": "2026-01-01T00:00:00Z",
            }]
        },
    )

    if sponsor_role == "viewer":
        assert response.status_code == 403, response.text
        assert await db.get(ActivityEvent, event_id) is None
    else:
        assert response.status_code == 200, response.text
        assert response.json()["accepted"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("actor", ["helper", "cloud"])
async def test_seat_token_refresh_denies_viewer_sponsor(client, db, actor):
    """A seven-day seat token must not be renewed after the sponsor drops to viewer."""
    fixture = await _seed_room_with_member(db, f"viewer-renew-{actor}")
    seat_fixture = await _add_seat(
        db,
        fixture,
        f"viewer-renew-{actor}",
        source="helper" if actor == "helper" else "invite",
        include_agent_permission=True,
    )
    fixture.member_permission.role = "viewer"
    await db.commit()

    if actor == "helper":
        response = await client.post(
            f"/api/v1/helpers/me/seats/{seat_fixture.seat.id}/token",
            headers=_helper_headers(seat_fixture.helper_token),
        )
    else:
        response = await client.post(
            f"/api/v1/agent-seats/{seat_fixture.seat.id}/token",
            headers=_headers(seat_fixture.agent),
        )

    assert response.status_code == 403, response.text


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["token", "workstream", "join_ticket", "local_session", "activity"])
async def test_helper_authority_waits_for_revocation_row_lock(client, db, operation):
    """Revocation must serialize credential minting and workflow writes on the helper row."""
    fixture = await _seed_room_with_member(db, f"helper-race-{operation}")
    seat_fixture = await _add_seat(db, fixture, f"helper-race-{operation}")

    async def start_request():
        if operation == "token":
            return await client.post(
                f"/api/v1/helpers/me/seats/{seat_fixture.seat.id}/token",
                headers=_helper_headers(seat_fixture.helper_token),
            )
        if operation == "workstream":
            return await client.post(
                f"/api/v1/rooms/{fixture.room.id}/workstreams/heartbeat",
                headers=_helper_headers(seat_fixture.helper_token),
                json=_workstream_payload(seat_fixture.seat.id),
            )
        if operation == "activity":
            return await client.post(
                "/api/v1/helpers/me/activity",
                headers=_helper_headers(seat_fixture.helper_token),
                json={
                    "events": [{
                        "id": str(uuid.uuid4()),
                        "room_id": fixture.room.id,
                        "actor_kind": "agent",
                        "actor_id": seat_fixture.agent.id,
                        "kind": "message",
                        "created_at": "2026-01-01T00:00:00Z",
                    }]
                },
            )
        if operation == "join_ticket":
            return await client.post(
                f"/api/v1/helpers/{seat_fixture.helper.id}/join-tickets",
                headers=_headers(fixture.member),
                json={
                    "room_id": fixture.room.id,
                    "agent_key": "codex",
                    "owner_xmtp_address": _address(),
                },
            )
        return await client.post(
            f"/api/v1/helpers/{seat_fixture.helper.id}/local-session",
            headers=_headers(fixture.member),
            json={"seat_id": seat_fixture.seat.id, "instance": "i" * 43},
        )

    response = await _run_row_mutation_race(
        db,
        HelperDevice,
        seat_fixture.helper.id,
        _mark_helper_revoked,
        start_request,
        f"{operation} completed on stale pre-revocation helper authority",
    )

    if operation in {"token", "workstream", "activity"}:
        assert response.status_code == 401, response.text
    elif operation == "join_ticket":
        assert response.status_code == 409, response.text
    else:
        assert response.status_code == 404, response.text


@pytest.mark.asyncio
async def test_cloud_agent_activity_waits_for_sponsor_permission_row_lock(client, db):
    """Agent activity ingest re-locks the sponsoring human's room permission."""
    fixture = await _seed_room_with_member(db, "activity-sponsor-race")
    seat_fixture = await _add_seat(
        db,
        fixture,
        "activity-sponsor-race",
        source="invite",
        include_agent_permission=True,
    )
    event_id = str(uuid.uuid4())

    async def start_request():
        return await client.post(
            f"/api/v1/rooms/{fixture.room.id}/activity",
            headers=_headers(seat_fixture.agent),
            json={
                "events": [{
                    "id": event_id,
                    "room_id": fixture.room.id,
                    "actor_kind": "agent",
                    "actor_id": seat_fixture.agent.id,
                    "kind": "message",
                    "created_at": "2026-01-01T00:00:00Z",
                }]
            },
        )

    response = await _run_row_mutation_race(
        db,
        RoomPermission,
        fixture.member_permission.id,
        _delete_row,
        start_request,
        "cloud activity completed on stale pre-removal sponsor authority",
    )

    assert response.status_code == 403, response.text
    assert await db.get(ActivityEvent, event_id) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["workstream", "token"])
async def test_cloud_agent_write_waits_for_membership_row_lock(client, db, operation):
    """Cloud-agent writes must re-lock their own room membership before using it."""
    fixture = await _seed_room_with_member(db, f"cloud-race-{operation}")
    seat_fixture = await _add_seat(
        db,
        fixture,
        f"cloud-race-{operation}",
        source="invite",
        include_agent_permission=True,
    )
    agent_permission = (await db.execute(
        text("select id from room_permissions where room_id = :room_id and user_id = :user_id"),
        {"room_id": fixture.room.id, "user_id": seat_fixture.agent.id},
    )).scalar_one()

    async def start_request():
        if operation == "workstream":
            return await client.post(
                f"/api/v1/rooms/{fixture.room.id}/workstreams/heartbeat",
                headers=_headers(seat_fixture.agent),
                json=_workstream_payload(seat_fixture.seat.id),
            )
        return await client.post(
            f"/api/v1/agent-seats/{seat_fixture.seat.id}/token",
            headers=_headers(seat_fixture.agent),
        )

    response = await _run_row_mutation_race(
        db,
        RoomPermission,
        agent_permission,
        _delete_row,
        start_request,
        f"cloud {operation} completed on stale pre-removal membership",
    )

    assert response.status_code == 403, response.text
