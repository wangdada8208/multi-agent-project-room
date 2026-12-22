"""Wave 116B regression tests for activity/checkpoint/workstream boundaries."""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime, timezone
from contextlib import contextmanager

import pytest
from conftest import reset_work_state_circuit_for_tests, reset_workstream_redis_circuit_for_tests
import redis.asyncio as redis_asyncio
from hypothesis import given, settings as hypothesis_settings, strategies as st
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.activity import service as activity_service
from app.activity import workstream_storage
from app.auth import email_otp
from app.activity.models import ActivityEvent
from app.activity.schemas import SafeActivityEventIn
from app.activity.workstream_models import _contains_secret_like_text
from app.helper import work_state as work_state_store
from app.helper.models import HelperDevice
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.config import get_settings


@contextmanager
def _capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


async def _owner_room(db, prefix: str):
    owner = User(username=f"{prefix}-{uuid.uuid4().hex[:8]}", display_name="Owner", user_type="human")
    db.add(owner)
    await db.flush()
    room = Room(name=f"{prefix} room", created_by=owner.id, is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return owner, room


@pytest.mark.asyncio
async def test_batched_activity_tie_tail_matches_merged_feed_order(db):
    """Equal timestamps use the same descending id tie-break in home and room feeds."""
    owner, room = await _owner_room(db, "w116-tie")
    stamp = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    for item_id in ("a1", "z9", "m5"):
        db.add(ActivityEvent(
            id=item_id,
            room_id=room.id,
            actor_kind="human",
            actor_id=owner.id,
            kind="tie_probe",
            created_at=stamp,
        ))
    await db.commit()

    batched = await activity_service.batched_activity_summaries(db, {room.id: room.transport}, limit=2)
    merged = await activity_service.merged_activity_feed(db, owner, room.id, limit=2)

    assert [item.id for item in batched[room.id]] == [item.id for item in merged.items]
    assert [item.id for item in merged.items] == ["evt:z9", "evt:m5"]


@pytest.mark.asyncio
async def test_helper_event_ingest_loads_owner_permission_once_per_room(db):
    """The activity hot path must not re-read the same permission row for the actor allowlist."""
    owner, room = await _owner_room(db, "w116-sql")
    helper = HelperDevice(
        id=str(uuid.uuid4()),
        owner_user_id=owner.id,
        device_name="probe",
        platform="linux",
        token_hash="0" * 64,
        token_salt="0" * 32,
    )
    db.add(helper)
    await db.commit()
    wire = SafeActivityEventIn.model_validate({
        "id": str(uuid.uuid4()),
        "room_id": room.id,
        "actor_kind": "human",
        "actor_id": owner.id,
        "kind": "sql_probe",
        "created_at": "2026-12-01T00:00:00Z",
    })

    with _capture_sql() as statements:
        accepted, duplicates = await activity_service.ingest_events_for_helper(db, helper, [wire])

    assert (accepted, duplicates) == (1, 0)
    permission_reads = [
        statement for statement in statements
        if re.match(r"\s*select\s+.*room_permissions", statement, re.IGNORECASE)
        and statement.lstrip().upper().startswith("SELECT")
    ]
    assert len(permission_reads) == 1


def _redis_loop_clients(module, getter, monkeypatch, reset):
    created = []

    class ProbeRedis:
        async def ping(self):
            return True

        async def aclose(self):
            return None

    def from_url(*args, **kwargs):
        client = ProbeRedis()
        created.append(client)
        return client

    monkeypatch.setattr(redis_asyncio.Redis, "from_url", from_url)
    reset()
    clients_by_loop = getattr(module, "_redis_async_clients", None)
    if clients_by_loop is not None:
        clients_by_loop.clear()

    loop_one = asyncio.new_event_loop()
    loop_two = asyncio.new_event_loop()
    try:
        one_first = loop_one.run_until_complete(getter())
        two_first = loop_two.run_until_complete(getter())
        one_second = loop_one.run_until_complete(getter())
        two_second = loop_two.run_until_complete(getter())
    finally:
        loop_one.close()
        loop_two.close()
        if clients_by_loop is not None:
            clients_by_loop.clear()
        reset()

    assert one_first is one_second
    assert two_first is two_second
    assert one_first is not two_first
    assert len(created) == 2


def test_work_state_redis_clients_are_isolated_per_event_loop(monkeypatch):
    """Seat heartbeat clients must not invalidate each other across alternating loops."""
    _redis_loop_clients(
        work_state_store,
        work_state_store._get_redis_async,
        monkeypatch,
        reset_work_state_circuit_for_tests,
    )


def test_workstream_redis_clients_are_isolated_per_event_loop(monkeypatch):
    """Workflow metadata clients must not invalidate each other across alternating loops."""
    _redis_loop_clients(
        workstream_storage,
        workstream_storage.open_redis_async,
        monkeypatch,
        reset_workstream_redis_circuit_for_tests,
    )


def test_email_otp_redis_clients_are_isolated_per_event_loop(monkeypatch):
    """The auth OTP boundary must not invalidate Redis clients across alternating loops."""
    def reset():
        email_otp._redis_async_client = None
        email_otp._redis_async_loop = None
        email_otp._redis_sync_client = None
        email_otp._redis_open_until = 0.0
        clients_by_loop = getattr(email_otp, "_redis_async_clients", None)
        if clients_by_loop is not None:
            clients_by_loop.clear()

    settings = get_settings()
    _redis_loop_clients(
        email_otp,
        lambda: email_otp._get_redis_async(settings),
        monkeypatch,
        reset,
    )


@given(
    token=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-",
        min_size=40,
        max_size=40,
    ).filter(lambda value: (
        any(c.islower() for c in value)
        and any(c.isupper() or c.isdigit() for c in value)
    ))
)
@hypothesis_settings(max_examples=12, derandomize=True, database=None, deadline=None)
def test_workstream_secret_scanner_rejects_capability_shaped_tokens(token):
    assert _contains_secret_like_text(f"artifact {token}") is True


@given(moment=st.datetimes(timezones=st.timezones()))
@hypothesis_settings(max_examples=12, derandomize=True, database=None, deadline=None)
def test_activity_duplicate_payload_comparison_is_timezone_invariant(moment):
    base = dict(
        room_id="room",
        actor_kind="agent",
        actor_id="actor",
        kind="probe",
        app=None,
        status=None,
        subject_id=None,
        stream_seq=None,
        reported_by=None,
    )
    left = ActivityEvent(id="same", created_at=moment, **base)
    right = ActivityEvent(id="same", created_at=moment.astimezone(timezone.utc), **base)
    assert left.same_payload(right) is True
