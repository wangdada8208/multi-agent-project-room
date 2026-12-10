"""Wave 124B regression/property tests for webhook-like, A2A, SSE, and rate-limit boundaries."""

from __future__ import annotations

import asyncio
import gzip
import json
import socket
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import anyio
import httpx
import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, assume, example, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine

from app.a2a import url_policy
from app.a2a.models import A2ATask
from app.a2a.event_wakeup import _buses_for_current_loop, task_wakeup_subscription
from app.a2a.url_policy import SSRFValidationError, validate_agent_card_url
from app.auth import rate_limit
from app.chat.delivery_service import DeliveryDenied, validate_task
from app.chat.models import Message
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from conftest import engine as test_engine, fake_agent_dns, test_session as make_test_session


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


def _headers(user: User) -> dict[str, str]:
    return {
        "Authorization": "Bearer " + create_access_token(user.id, user.user_type),
        "A2A-Version": "1.0",
    }


async def _seed_dispatch_fixture(db, label: str) -> SimpleNamespace:
    suffix = uuid.uuid4().hex[:10]
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w124_{label}_owner_{suffix}",
        display_name="wave124 owner",
        user_type="human",
    )
    sender = User(
        id=str(uuid.uuid4()),
        username=f"w124_{label}_sender_{suffix}",
        display_name="wave124 sender",
        user_type="human",
    )
    agent = User(
        id=str(uuid.uuid4()),
        username=f"w124_{label}_agent_{suffix}",
        display_name="wave124 agent",
        user_type="agent",
        owner_user_id=owner.id,
    )
    db.add_all([owner, sender, agent])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave124 {label} {suffix}",
        transport="hub",
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    owner_permission = RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id)
    sender_permission = RoomPermission(room_id=room.id, user_id=sender.id, role="member", invited_by=owner.id)
    agent_permission = RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id)
    db.add_all([owner_permission, sender_permission, agent_permission])
    await db.commit()
    return SimpleNamespace(
        owner=owner,
        sender=sender,
        agent=agent,
        room=room,
        owner_headers=_headers(owner),
        sender_headers=_headers(sender),
        permissions={
            "owner": owner_permission,
            "sender": sender_permission,
            "target": agent_permission,
        },
    )


async def _run_permission_revocation_race(db, permission: RoomPermission, start_request):
    """Hold a permission delete and require the A2A writer to re-serialize."""
    if db.get_bind().dialect.name != "postgresql":
        async with make_test_session() as session:
            row = await session.get(RoomPermission, permission.id)
            assert row is not None
            await session.delete(row)
            await session.commit()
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
                    "A2A write completed on stale pre-removal authorization: "
                    f"HTTP {getattr(response, 'status_code', '?')} {getattr(response, 'text', '')}"
                )
            waiting = await lock_session.scalar(text("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid WHERE NOT l.granted AND a.datname = current_database()"))
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError("A2A write did not wait for the room-permission row lock")
        await lock_session.commit()
        return await asyncio.wait_for(task, 4)
    finally:
        if lock_session.in_transaction():
            await lock_session.rollback()
        await lock_session.close()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def _send_message_body(fixture: SimpleNamespace, text: str = "wave124 dispatch probe") -> dict:
    return {
        "configuration": {"returnImmediately": True},
        "message": {
            "messageId": f"m-{uuid.uuid4().hex[:12]}",
            "role": "ROLE_USER",
            "parts": [{"text": text}],
            "metadata": {"roomId": fixture.room.id, "targetAgent": fixture.agent.id},
        },
    }


@pytest.mark.asyncio
@example(inactive_party="target")
@example(inactive_party="owner")
@given(inactive_party=st.sampled_from(["target", "owner"]))
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_inactive_agent_or_owner_cannot_receive_new_a2a_dispatch_property(client, db, inactive_party):
    fixture = await _seed_dispatch_fixture(db, f"send_{inactive_party}")
    if inactive_party == "target":
        fixture.agent.is_active = False
    else:
        fixture.owner.is_active = False
    await db.commit()

    response = await client.post(
        "/a2a/message:send",
        headers=fixture.sender_headers,
        json=_send_message_body(fixture),
    )

    assert response.status_code == 403, response.text
    task_count = await db.scalar(select(func.count()).select_from(A2ATask).where(A2ATask.room_id == fixture.room.id))
    message_count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == fixture.room.id))
    assert task_count == 0
    assert message_count == 0


@pytest.mark.asyncio
@example(revoked_party="sender")
@example(revoked_party="target")
@example(revoked_party="owner")
@given(revoked_party=st.sampled_from(["sender", "target", "owner"]))
@hypothesis_settings(
    max_examples=3,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_a2a_dispatch_revalidates_room_permission_at_write_serialization_point_property(client, db, revoked_party):
    fixture = await _seed_dispatch_fixture(db, f"race_{revoked_party}")
    permission = fixture.permissions[revoked_party]

    async def send():
        return await client.post(
            "/a2a/message:send",
            headers=fixture.sender_headers,
            json=_send_message_body(fixture),
        )

    response = await _run_permission_revocation_race(db, permission, send)

    assert response.status_code == 403, response.text
    task_count = await db.scalar(select(func.count()).select_from(A2ATask).where(A2ATask.room_id == fixture.room.id))
    message_count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == fixture.room.id))
    assert task_count == 0
    assert message_count == 0


@pytest.mark.asyncio
@example(first_text="first payload", second_text="conflicting payload")
@example(first_text="alpha", second_text="beta")
@given(
    first_text=st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=80),
    second_text=st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=80),
)
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_rest_send_handler_preserves_idempotency_conflict_status_property(client, db, first_text, second_text):
    assume(first_text != second_text)
    fixture = await _seed_dispatch_fixture(db, "rest_conflict")
    key = f"wave124-{uuid.uuid4().hex[:20]}"
    first_body = _send_message_body(fixture, first_text)
    first_body["message"]["metadata"]["clientMessageId"] = key
    first = await client.post("/a2a/message:send", headers=fixture.sender_headers, json=first_body)
    assert first.status_code == 200, first.text

    conflict_body = _send_message_body(fixture, second_text)
    conflict_body["message"]["metadata"]["clientMessageId"] = key
    conflict = await client.post("/a2a/message:send", headers=fixture.sender_headers, json=conflict_body)

    assert conflict.status_code == 409, conflict.text
    assert "conflict" in conflict.text.lower() or "mismatch" in conflict.text.lower()


@pytest.mark.asyncio
@pytest.mark.skipif(test_engine.dialect.name != "postgresql", reason="wakeup bus cleanup requires real PostgreSQL")
@example(cancel_after=0.25)
@example(cancel_after=0.35)
@given(cancel_after=st.sampled_from([0.25, 0.35]))
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_sse_wakeup_unsubscribe_survives_anyio_cancellation_property(monkeypatch, cancel_after):
    room_id = f"wave124-cancel-{uuid.uuid4().hex[:12]}"
    buses = _buses_for_current_loop()
    bus = None
    subscribed = asyncio.Event()
    stop_started = asyncio.Event()
    stop_finished = asyncio.Event()

    async def interrupted_stream():
        with anyio.move_on_after(cancel_after):
            async with task_wakeup_subscription(test_engine.url, room_id):
                subscribed.set()
                await asyncio.sleep(30)

    async def slow_stop():
        # Model a worst-case private PostgreSQL close inside the existing bounded
        # wakeup shutdown budget. Cleanup must not be abandonable at this point.
        stop_started.set()
        await asyncio.sleep(0.05)
        stop_finished.set()

    task = asyncio.create_task(interrupted_stream())
    try:
        await asyncio.wait_for(subscribed.wait(), 2)
        bus = next((candidate for candidate in buses.values() if room_id in candidate._subscribers), None)
        assert bus is not None, "test did not create the PostgreSQL wakeup bus"
        monkeypatch.setattr(bus._wakeup, "stop", slow_stop)
        await asyncio.wait_for(task, 2)
        assert stop_started.is_set(), "final unsubscribe did not begin wakeup shutdown"
        assert stop_finished.is_set(), "AnyIO cancellation abandoned wakeup shutdown"
        assert not bus._subscribers, "cancelled SSE left a subscriber registered"
        assert not bus._started, "final cancelled SSE subscriber did not stop the wakeup bus"
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if bus is not None:
            monkeypatch.undo()
            for subscribed_room, subscribers in list(bus._subscribers.items()):
                for subscription in list(subscribers):
                    await bus.unsubscribe(subscribed_room, subscription)
            await bus._wakeup.stop()


@pytest.mark.asyncio
@example(inactive_party="target")
@example(inactive_party="owner")
@given(inactive_party=st.sampled_from(["target", "owner"]))
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_existing_delivery_validation_rejects_inactive_agent_or_owner_property(db, inactive_party):
    fixture = await _seed_dispatch_fixture(db, f"delivery_{inactive_party}")
    source = Message(
        room_id=fixture.room.id,
        sender_id=fixture.sender.id,
        sender_type="human",
        sender_name=fixture.sender.display_name,
        content="wave124 existing dispatch",
        msg_type="task",
    )
    db.add(source)
    await db.flush()
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=fixture.room.id,
        source_agent=fixture.owner.id,
        target_agent=fixture.agent.username,
        query="wave124 existing dispatch",
        status="submitted",
        source_message_id=source.id,
        event_seq=1,
        created_at=datetime.now(timezone.utc),
    )
    db.add(task)
    await db.flush()

    if inactive_party == "target":
        fixture.agent.is_active = False
    else:
        fixture.owner.is_active = False
    await db.commit()

    with pytest.raises(DeliveryDenied):
        await validate_task(db, task, fixture.agent.id)


@pytest.mark.asyncio
@given(unexpected=st.sampled_from([None, "0", b"1", -1, 3, True, False]))
@hypothesis_settings(
    max_examples=7,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_redis_rate_limit_unexpected_lua_result_fails_closed_property(monkeypatch, unexpected):
    class BrokenRedis:
        async def eval(self, *args):
            return unexpected

    broken = BrokenRedis()
    production = SimpleNamespace(environment="production", redis_url="redis://shared-redis.example/0")
    request = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.24"),
        headers={"X-Forwarded-For": ""},
    )
    rate_limit._redis_state = rate_limit._STATE_CLOSED
    rate_limit._redis_opened_at = 0.0
    rate_limit._attempts.clear()
    rate_limit._blocked_until.clear()
    monkeypatch.setattr(rate_limit, "_get_redis_async", AsyncMock(return_value=broken))
    monkeypatch.setattr(rate_limit, "get_settings", lambda: production)

    try:
        with pytest.raises(HTTPException) as caught:
            await rate_limit.check_rate_limit(request, "login", identifier="wave124-rate-victim")

        assert caught.value.status_code == 503
        assert not rate_limit._attempts
    finally:
        rate_limit._redis_state = rate_limit._STATE_CLOSED
        rate_limit._redis_opened_at = 0.0


@example("service.internal.")
@example("service.internal。")
@example("metadata.google.internal.")
@example("instance-data.")
@example("service.lan.")
@example("service.corp.")
@given(host=st.sampled_from([
    "service.internal.",
    "service.internal。",
    "metadata.google.internal.",
    "instance-data.",
    "service.lan.",
    "service.corp.",
]))
@hypothesis_settings(
    max_examples=6,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
def test_ssrf_policy_rejects_internal_names_with_dns_dot_equivalents_property(monkeypatch, host):
    monkeypatch.setattr(socket, "getaddrinfo", fake_agent_dns("93.184.215.14"))

    with pytest.raises(SSRFValidationError):
        validate_agent_card_url(f"http://{host}/")

    public = validate_agent_card_url("http://example.com./")
    assert public.original_host == "example.com."
    assert public.pinned_ip == "93.184.215.14"


@pytest.mark.asyncio
@example(payload_size=64)
@given(payload_size=st.integers(min_value=32, max_value=256))
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_agent_egress_rejects_compressed_response_before_decode_property(monkeypatch, payload_size):
    captured = []

    def compressed_agent(request):
        captured.append(request.headers.get("accept-encoding"))
        return httpx.Response(
            200,
            headers={"content-encoding": "gzip"},
            content=gzip.compress(b"x" * payload_size),
            request=request,
        )

    monkeypatch.setattr(
        url_policy,
        "create_pinned_transport",
        lambda *args: httpx.MockTransport(compressed_agent),
    )

    caller_headers = {"Accept-Encoding": "gzip"}
    with pytest.raises(SSRFValidationError, match="compression"):
        await url_policy.safe_agent_http_request(
            "http://93.184.215.14/",
            method="POST",
            json_body={"probe": "wave124"},
            headers=caller_headers,
        )
    with pytest.raises(SSRFValidationError, match="compression"):
        async with url_policy.safe_agent_http_stream(
            "http://93.184.215.14/",
            "/stream",
            headers=caller_headers,
        ):
            pass

    assert captured == ["identity", "identity"]


@example(site_local_bits=0)
@example(site_local_bits=63)
@given(site_local_bits=st.integers(min_value=0, max_value=63))
@hypothesis_settings(max_examples=4, derandomize=True, database=None, deadline=None)
def test_ssrf_policy_rejects_deprecated_ipv6_site_local_literals_property(site_local_bits):
    high = 0xFEC0 + site_local_bits
    host = f"{high:x}::1"

    with pytest.raises(SSRFValidationError):
        validate_agent_card_url(f"http://[{host}]/")

    public = validate_agent_card_url("http://[2001:4860:4860::8888]/")
    assert public.pinned_ip == "2001:4860:4860::8888"


@pytest.mark.asyncio
@example(escape="\\u0000")
@example(escape="\\ud800")
@example(escape="\\udfff")
@given(escape=st.sampled_from(["\\u0000", "\\ud800", "\\udfff"]))
@hypothesis_settings(
    max_examples=3,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_dialogue_rpc_forbidden_unicode_cannot_bypass_content_type_boundary_property(client, db, monkeypatch, escape):
    user = User(
        id=str(uuid.uuid4()),
        username=f"w124_dialogue_user_{uuid.uuid4().hex[:10]}",
        display_name="wave124 dialogue user",
        user_type="human",
    )
    db.add(user)
    await db.commit()
    reached = []

    async def probe(params, user):
        reached.append(params.get("text"))
        return {"ok": True}

    from app.a2a.dialogue_common import DIALOGUE_METHODS
    monkeypatch.setitem(DIALOGUE_METHODS, "wave124/unicode-probe", probe)
    body = (
        '{"jsonrpc":"2.0","method":"wave124/unicode-probe",'
        '"params":{"text":"' + escape + '"},"id":1}'
    )

    response = await client.post(
        "/a2a/dialogue-rpc",
        headers={**_headers(user), "Content-Type": "text/plain"},
        content=body,
    )

    assert response.status_code == 422, response.text
    assert "invalid Unicode" in response.text
    assert not reached


@pytest.mark.asyncio
@given(depth=st.integers(min_value=30, max_value=12000))
@hypothesis_settings(
    max_examples=4,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_a2a_json_depth_cannot_bypass_content_type_boundary_property(client, db, depth):
    user = User(
        id=str(uuid.uuid4()),
        username=f"w124_json_user_{uuid.uuid4().hex[:10]}",
        display_name="wave124 json user",
        user_type="human",
    )
    db.add(user)
    await db.commit()
    nested = "[" * (depth + 4) + "0" + "]" * (depth + 4)
    body = (
        '{"jsonrpc":"2.0","method":"GetTask","params":{"id":"known","pad":'
        + nested
        + '},"id":1}'
    )

    response = await client.post(
        "/a2a/rpc",
        headers={**_headers(user), "Content-Type": "text/plain"},
        content=body,
    )

    assert response.status_code != 500
    assert "Invalid JSON body" in response.text


@pytest.mark.asyncio
@given(task_count=st.integers(min_value=1, max_value=12))
@hypothesis_settings(
    max_examples=3,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_list_tasks_partial_scan_does_not_issue_empty_followup_property(client, db, task_count):
    fixture = await _seed_dispatch_fixture(db, "list")
    now = datetime.now(timezone.utc)
    for _ in range(task_count):
        db.add(A2ATask(
            id=str(uuid.uuid4()),
            room_id=fixture.room.id,
            source_agent=fixture.owner.id,
            target_agent=fixture.agent.username,
            query="wave124 list scan probe",
            status="submitted",
            event_seq=1,
            created_at=now,
        ))
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post(
            "/a2a/rpc",
            headers=fixture.owner_headers,
            json={"jsonrpc": "2.0", "method": "ListTasks", "params": {"pageSize": 50}, "id": 1},
        )

    assert response.status_code == 200, response.text
    assert "error" not in response.json(), response.text
    scan_statements = [
        statement for statement in statements
        if "from a2a_tasks join rooms" in " ".join(statement.lower().split())
    ]
    assert len(scan_statements) == 1, json.dumps(scan_statements, indent=2)
