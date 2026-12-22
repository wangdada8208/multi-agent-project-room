"""Wave 114B regression tests for realtime cleanup, rate limits, and hot paths."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import uuid
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import redis.asyncio as redis_asyncio
from hypothesis import given, settings as hypothesis_settings, strategies as st
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app import main
from app.api import templates
from app.auth import rate_limit
from app.auth.rate_limit_proxy import _rate_limit_bucket_key
from app.chat.ws_handler import _check_mentions_and_forward
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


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
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


@pytest.mark.asyncio
async def test_lifespan_stop_failure_does_not_skip_remaining_cleanup(monkeypatch):
    """One broken realtime cleanup worker must not strand every later worker."""
    events: list[tuple[str, str]] = []

    async def no_init_db():
        return None

    class NullSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    def session_factory():
        return NullSession()

    def worker_type(name: str, *, fails: bool = False):
        class Worker:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                events.append((name, "start"))

            async def stop(self):
                events.append((name, "stop"))
                if fails:
                    raise RuntimeError("synthetic shutdown failure")

        return Worker

    monkeypatch.setattr(main, "init_db", no_init_db)
    monkeypatch.setattr(main, "async_session", session_factory)
    monkeypatch.setattr(templates, "seed_system_templates", AsyncMock())
    monkeypatch.setattr(main, "SSEQuotaSweeper", worker_type("quota"))
    monkeypatch.setattr(main, "DeliverySweeper", worker_type("delivery"))
    monkeypatch.setattr(main, "RoomSynchronizer", worker_type("room_sync"))
    monkeypatch.setattr(main, "TaskReconciler", worker_type("reconciler", fails=True))

    with pytest.raises(RuntimeError, match="synthetic shutdown failure"):
        async with main.lifespan(main.app):
            pass

    stops = [name for name, action in events if action == "stop"]
    assert stops == ["reconciler", "room_sync", "delivery", "quota"]


@pytest.mark.asyncio
async def test_message_without_mention_skips_agent_card_lookup():
    """Plain hot-path chat text must not pay the mention-scan database query."""
    message = SimpleNamespace(id="wave114b-message", sender_id="wave114b-sender")

    with _capture_sql() as statements:
        await _check_mentions_and_forward("wave114b-room", message, "plain status update")

    assert not any("agent_card" in statement.lower() for statement in statements)


@pytest.mark.asyncio
async def test_create_approval_route_does_not_reread_room_transport(client, db):
    """The create hot path already holds the locked room row in the route."""
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w114-owner-{uuid.uuid4().hex[:8]}",
        display_name="wave114 owner",
        user_type="human",
    )
    room = Room(id=str(uuid.uuid4()), name="wave114 approvals", transport="hub", created_by=owner.id)
    db.add(owner)
    await db.flush()
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/approvals",
            headers=_headers(owner),
            json={"title": "ship it", "description": "metadata only", "risk_level": "low"},
        )

    assert response.status_code == 200, response.text
    transport_rereads = [
        statement for statement in statements
        if re.match(r"\s*select\s+rooms\.transport\s+from\s+rooms\b", statement, re.IGNORECASE)
    ]
    assert transport_rereads == []


def test_redis_async_clients_are_isolated_per_event_loop(monkeypatch):
    """Alternating event loops must not invalidate each other's Redis pool."""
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
    monkeypatch.setattr(rate_limit, "_redis_async_client", None)
    monkeypatch.setattr(rate_limit, "_redis_async_loop", None)
    monkeypatch.setattr(rate_limit, "_redis_state", rate_limit._STATE_CLOSED)
    clients_by_loop = getattr(rate_limit, "_redis_async_clients", None)
    if clients_by_loop is not None:
        clients_by_loop.clear()

    async def get_client():
        return await rate_limit._get_redis_async()

    loop_one = asyncio.new_event_loop()
    loop_two = asyncio.new_event_loop()
    try:
        one_first = loop_one.run_until_complete(get_client())
        two_first = loop_two.run_until_complete(get_client())
        one_second = loop_one.run_until_complete(get_client())
        two_second = loop_two.run_until_complete(get_client())
    finally:
        loop_one.close()
        loop_two.close()
        if clients_by_loop is not None:
            clients_by_loop.clear()

    assert one_first is one_second
    assert two_first is two_second
    assert one_first is not two_first
    assert len(created) == 2


@given(ip=st.ip_addresses())
@hypothesis_settings(max_examples=12, derandomize=True, database=None, deadline=None)
def test_rate_limit_bucket_key_canonicalizes_ip_literals(ip):
    raw = str(ip)
    assert _rate_limit_bucket_key(raw) == str(ipaddress.ip_address(raw))
