"""Wave 122B regression/property tests for events and attachment boundaries."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import select, text

from conftest import test_session as make_test_session

from app.activity.models import ActivityEvent
from app.activity.schemas import SafeActivityEventIn, SignedCheckpointIn
from app.activity.service import _ingest_one_checkpoint
from app.core.security import create_access_token
from app.files.storage import new_stored_name
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _seed_agent_member_room(db, label: str):
    owner = User(username=f"w122-{label}-owner-{uuid.uuid4().hex[:8]}", display_name="Owner", user_type="human")
    agent = User(username=f"w122-{label}-agent-{uuid.uuid4().hex[:8]}", display_name="Agent", user_type="agent", owner_user_id=owner.id)
    db.add_all([owner, agent])
    await db.flush()
    room = Room(id=str(uuid.uuid4()), name=f"wave122 {label}", transport="hub", created_by=owner.id, is_active=True)
    db.add(room)
    await db.flush()
    owner_permission = RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id)
    agent_permission = RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id)
    db.add_all([owner_permission, agent_permission])
    await db.commit()
    return owner, agent, room, agent_permission


async def _delete_permission_in_new_session(permission_id: str) -> None:
    async with make_test_session() as session:
        permission = await session.get(RoomPermission, permission_id)
        assert permission is not None
        await session.delete(permission)
        await session.commit()


async def _run_permission_revocation_race(db, permission: RoomPermission, start_request):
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


@pytest.mark.asyncio
async def test_agent_activity_ingest_revalidates_membership_at_write_serialization_point(client, db):
    _owner, agent, room, permission = await _seed_agent_member_room(db, "agent-activity-race")
    event_id = str(uuid.uuid4())

    async def write_activity():
        return await client.post(
            f"/api/v1/rooms/{room.id}/activity",
            headers=_headers(agent),
            json={
                "events": [{
                    "id": event_id,
                    "room_id": room.id,
                    "actor_kind": "agent",
                    "actor_id": agent.id,
                    "kind": "message",
                    "created_at": "2026-01-01T00:00:00Z",
                }]
            },
        )

    response = await _run_permission_revocation_race(db, permission, write_activity)

    assert response.status_code == 403, response.text
    assert await db.get(ActivityEvent, event_id) is None


_ACTIVITY_TEXT_FIELDS = ["id", "room_id", "actor_id", "kind", "app", "status", "subject_id"]


@pytest.mark.parametrize("field", _ACTIVITY_TEXT_FIELDS)
@given(control=st.sampled_from(["\x1f", "\x7f", "\u200b", "\u2028"]))
@hypothesis_settings(max_examples=4, derandomize=True, database=None, deadline=None)
def test_activity_event_metadata_rejects_unicode_control_text_property(field, control):
    payload = {
        "id": str(uuid.uuid4()),
        "room_id": str(uuid.uuid4()),
        "actor_kind": "agent",
        "actor_id": "actor",
        "kind": "message",
        "created_at": "2026-01-01T00:00:00Z",
    }
    payload[field] = "safe" + control + "tail"

    with pytest.raises(ValidationError):
        SafeActivityEventIn.model_validate(payload)


@given(control=st.sampled_from(["\x1f", "\x7f", "\u200b", "\u2028"]))
@hypothesis_settings(max_examples=4, derandomize=True, database=None, deadline=None)
def test_checkpoint_stream_id_rejects_unicode_control_text_property(control):
    payload = {
        "version": 1,
        "room_id": str(uuid.uuid4()),
        "stream_id": "stream" + control + "tail",
        "head_seq": 0,
        "head_hash": "a" * 64,
        "entry_count": 1,
        "created_at": "2026-01-01T00:00:00Z",
        "signer": "0x" + "1" * 40,
        "signature": "0x" + "2" * 130,
    }

    with pytest.raises(ValidationError):
        SignedCheckpointIn.model_validate(payload)


async def _seed_checkpoint_room(db, label: str) -> Room:
    owner = User(username=f"w122-{label}-{uuid.uuid4().hex[:8]}", display_name="Owner", user_type="human")
    db.add(owner)
    await db.flush()
    room = Room(id=str(uuid.uuid4()), name=f"wave122 {label}", transport="hub", created_by=owner.id, is_active=True)
    db.add(room)
    await db.commit()
    return room


def _checkpoint(room_id: str, stream_id: str, *, entry_count: int, created_at: str) -> SignedCheckpointIn:
    return SignedCheckpointIn.model_validate({
        "version": 1,
        "room_id": room_id,
        "stream_id": stream_id,
        "head_seq": 7,
        "head_hash": "b" * 64,
        "entry_count": entry_count,
        "created_at": created_at,
        "signer": "0x" + "1" * 40,
        "signature": "0x" + "2" * 130,
    })


@pytest.mark.asyncio
@given(entry_delta=st.integers(min_value=1, max_value=8))
@hypothesis_settings(
    max_examples=4,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_checkpoint_same_head_with_conflicting_signed_metadata_is_not_a_duplicate_property(db, entry_delta):
    room = await _seed_checkpoint_room(db, f"checkpoint-conflict-{entry_delta}")
    stream_id = f"stream-{uuid.uuid4().hex[:12]}"
    first = _checkpoint(room.id, stream_id, entry_count=8, created_at="2026-01-01T00:00:00Z")
    conflicting = _checkpoint(
        room.id,
        stream_id,
        entry_count=8 + entry_delta,
        created_at="2026-01-01T00:00:01Z",
    )

    assert await _ingest_one_checkpoint(db, first, signer_address=first.signer, reported_by="test") is True
    await db.commit()
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as excinfo:
        await _ingest_one_checkpoint(db, conflicting, signer_address=conflicting.signer, reported_by="test")

    assert excinfo.value.status_code == 409


@given(name=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-", min_size=1, max_size=32))
@hypothesis_settings(max_examples=12, derandomize=True, database=None, deadline=None)
def test_upload_storage_name_uses_full_uuid_nonce_property(name):
    stored = new_stored_name(name)

    nonce, separator, suffix = stored.partition("_")
    assert separator == "_"
    assert suffix == name
    assert len(nonce) == 32
    assert all(character in "0123456789abcdef" for character in nonce)
