"""Wave 110B regression tests for auth/session, WebSocket, and cache boundaries."""

from __future__ import annotations

import asyncio
import threading
import time
import uuid

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from starlette.websockets import WebSocketDisconnect

from conftest import engine as test_engine

import app.auth.routes as auth_routes
import app.chat.ws_handler as ws_handler
import app.core.security as security
from app.knowledge.models import KnowledgeDoc
from app.main import app
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


class ProbeWebSocket:
    def __init__(self, incoming=None):
        self.incoming = list(incoming or [])
        self.sent_messages = []
        self.closed_code = None
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=""):
        self.closed_code = code
        raise WebSocketDisconnect(code=code, reason=reason)

    async def send_json(self, payload):
        self.sent_messages.append(payload)

    async def receive_json(self):
        if not self.incoming:
            raise WebSocketDisconnect(code=1000)
        return self.incoming.pop(0)


async def _register_user(client, username: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "password": "Password123!",
            "display_name": f"User {username}",
        },
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


def _post_in_worker_thread(path: str, json_body: dict, headers: dict[str, str]):
    result: dict[str, object] = {}

    def run() -> None:
        async def call():
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as thread_client:
                response = await thread_client.post(path, json=json_body, headers=headers)
                return response.status_code, response.json()

        try:
            result["value"] = asyncio.run(call())
        except Exception as exc:  # surfaced by the test rather than lost in the thread
            result["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, result


@pytest.mark.asyncio
@pytest.mark.skipif(
    test_engine.dialect.name != "postgresql",
    reason="credential rotation serialization requires PostgreSQL row locks",
)
async def test_password_rotation_cannot_leave_a_stale_verified_login_session(client, monkeypatch):
    """A password verified before rotation must not mint a live token after rotation."""
    suffix = uuid.uuid4().hex[:10]
    username = f"w110_rotate_{suffix}"
    headers, _ = await _register_user(client, username)

    original_verify = auth_routes.verify_password
    verify_entered = threading.Event()
    release_verify = threading.Event()
    armed = {"value": True}

    def gated_verify(password: str, password_hash: str | None) -> bool:
        valid = original_verify(password, password_hash)
        if armed["value"] and valid and password == "Password123!":
            armed["value"] = False
            verify_entered.set()
            release_verify.wait(4)
        return valid

    monkeypatch.setattr(auth_routes, "verify_password", gated_verify)

    login_thread, login_result = _post_in_worker_thread(
        "/api/v1/auth/login",
        {"username": username, "password": "Password123!"},
        {},
    )
    assert await asyncio.to_thread(verify_entered.wait, 2.0), "login did not reach password verification"

    change_thread, change_result = _post_in_worker_thread(
        "/api/v1/auth/change-password",
        {"current_password": "Password123!", "new_password": "Password456!"},
        headers,
    )
    # On the vulnerable ordering the rotation completes while the verified login is
    # paused. On the fixed ordering it is blocked on the credential-row lock until
    # the login commits, so releasing the verifier is what allows it to finish.
    await asyncio.to_thread(change_thread.join, 0.75)
    release_verify.set()

    await asyncio.to_thread(login_thread.join, 4.0)
    if change_thread.is_alive():
        await asyncio.to_thread(change_thread.join, 4.0)
    assert not login_thread.is_alive()
    assert not change_thread.is_alive()
    assert "error" not in login_result, repr(login_result.get("error"))
    assert "error" not in change_result, repr(change_result.get("error"))

    login_status, login_body = login_result["value"]
    change_status, change_body = change_result["value"]
    assert change_status == 200, change_body
    if login_status == 200:
        stale_headers = {"Authorization": f"Bearer {login_body['access_token']}"}
        reuse = await client.get("/api/v1/auth/me", headers=stale_headers)
        assert reuse.status_code == 401, reuse.text


@pytest.mark.asyncio
@given(existing_first=st.booleans())
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_knowledge_doc_ids_do_not_oracle_cross_room_existence(client, db, existing_first):
    suffix = uuid.uuid4().hex[:10]
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w110_doc_owner_{suffix}",
        display_name="Doc owner",
        user_type="human",
    )
    member = User(
        id=str(uuid.uuid4()),
        username=f"w110_doc_member_{suffix}",
        display_name="Doc member",
        user_type="human",
    )
    db.add_all([owner, member])
    await db.flush()
    accessible = Room(name=f"wave110 docs a {suffix}", transport="hub", created_by=owner.id)
    other = Room(name=f"wave110 docs b {suffix}", transport="hub", created_by=owner.id)
    db.add_all([accessible, other])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=accessible.id, user_id=owner.id, role="owner"),
        RoomPermission(room_id=accessible.id, user_id=member.id, role="member"),
        RoomPermission(room_id=other.id, user_id=owner.id, role="owner"),
    ])
    foreign_doc = KnowledgeDoc(
        room_id=other.id,
        title="cross-room secret",
        content="must not be oracle-visible",
        author_id=owner.id,
    )
    db.add(foreign_doc)
    await db.commit()

    headers = {"Authorization": "Bearer " + security.create_access_token(member.id, "human")}
    paths = [
        f"/api/v1/rooms/{accessible.id}/docs/{foreign_doc.id}",
        f"/api/v1/rooms/{accessible.id}/docs/{uuid.uuid4()}",
    ]
    if not existing_first:
        paths.reverse()
    responses = [await client.get(path, headers=headers) for path in paths]

    assert [response.status_code for response in responses] == [404, 404]
    assert responses[0].json() == responses[1].json() == {"detail": "Document not found"}


@pytest.mark.asyncio
async def test_live_ws_ticket_honours_revoke_before_even_without_exact_tombstone(db, monkeypatch):
    security.reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    user = User(
        id=str(uuid.uuid4()),
        username=f"w110_ws_{uuid.uuid4().hex[:8]}",
        display_name="Wave110 WS",
        user_type="human",
        password_hash=security.hash_password("Password123!"),
    )
    db.add(user)
    await db.flush()
    room = Room(name="wave110 ws revocation", transport="hub", created_by=user.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role="owner"))
    await db.commit()

    now = time.time()
    stolen_sid = "w110StolenSid12345"
    keeper_sid = "w110KeeperSid12345"
    assert security.register_session(user.id, stolen_sid, now - 1, now + 60)
    assert security.register_session(user.id, keeper_sid, now - 1, now + 60)
    ticket = security.issue_ws_ticket(
        user.id,
        "human",
        stolen_sid,
        session_issued_at=now - 1,
        session_expires_at=now + 60,
    )
    assert ticket is not None

    original_consume = security.consume_ws_ticket

    def consume_then_rotate(value: str):
        payload = original_consume(value)
        if payload is not None:
            assert security.revoke_other_sessions(user.id, keeper_sid)
            # Simulate exact tombstone loss/expiry after failover. The rotate-before
            # generation is the remaining authoritative revocation evidence.
            security._memory_session_index.pop(user.id, None)
            security._memory_revoked.clear()
        return payload

    monkeypatch.setattr(ws_handler, "consume_ws_ticket", consume_then_rotate)
    socket = ProbeWebSocket([{"type": "ping"}])
    try:
        await ws_handler.handle_chat(socket, room.id, ticket=ticket)
    finally:
        security.reset_session_state_for_tests()

    assert not [frame for frame in socket.sent_messages if frame.get("type") == "pong"]
    assert socket.closed_code == 4003


def test_create_access_token_fails_closed_when_human_session_cannot_be_indexed(monkeypatch):
    security.reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: False)
    try:
        with pytest.raises(HTTPException) as excinfo:
            security.create_access_token(f"w110-user-{uuid.uuid4().hex[:8]}", "human")
        assert excinfo.value.status_code == 503
        assert excinfo.value.detail == "Session indexing unavailable"
    finally:
        security.reset_session_state_for_tests()


def test_shared_revoke_before_generation_has_a_bounded_redis_ttl():
    security.reset_session_state_for_tests()
    client = security._get_redis_sync()
    assert client is not None, "Wave 110B requires the configured real Redis test service"
    user_id = f"w110-redis-{uuid.uuid4().hex[:12]}"
    sid = "w110RedisSession123"
    now = time.time()
    try:
        assert security.register_session(user_id, sid, now, now + 120)
        assert security.revoke_other_sessions(user_id, "w110RedisKeeper123")
        ttl = client.ttl(security._revoked_before_key(user_id))
        configured_bound = int(security.get_settings().auth_token_ttl_minutes) * 60
        assert 0 < ttl <= max(configured_bound, 120) + 61
    finally:
        client.delete(security._revoked_before_key(user_id), security._session_index_key(user_id), security._revoked_key(sid))
        security.reset_session_state_for_tests()


@pytest.mark.parametrize("bad_exp", [None, "not-a-number", [], {}, float("nan"), float("inf")])
def test_ws_ticket_malformed_cache_payload_fails_closed_without_exception(monkeypatch, bad_exp):
    security.reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    user_id = f"w110-cache-{uuid.uuid4().hex[:8]}"
    sid = "w110CacheSid123456"
    now = time.time()
    try:
        assert security.register_session(user_id, sid, now, now + 60)
        ticket = security.issue_ws_ticket(
            user_id,
            "human",
            sid,
            session_issued_at=now,
            session_expires_at=now + 60,
        )
        assert ticket is not None
        key = security._ticket_key(ticket)
        security._memory_ws_tickets[key]["exp"] = bad_exp
        assert security.consume_ws_ticket(ticket) is None
    finally:
        security.reset_session_state_for_tests()


def test_ws_ticket_non_object_cache_payload_fails_closed_without_exception(monkeypatch):
    security.reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    monkeypatch.setattr(security, "_prune_memory", lambda *args, **kwargs: None)
    ticket = "w110-malformed-ticket"
    try:
        security._memory_ws_tickets[security._ticket_key(ticket)] = ["not", "a", "claim", "object"]
        assert security.consume_ws_ticket(ticket) is None
    finally:
        security.reset_session_state_for_tests()


@given(bad_iat=st.one_of(st.none(), st.text(), st.binary(), st.lists(st.integers(), max_size=2)))
@hypothesis_settings(
    max_examples=12,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
def test_ws_ticket_property_malformed_session_times_are_never_live(monkeypatch, bad_iat):
    security.reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    user_id = f"w110-prop-{uuid.uuid4().hex[:8]}"
    sid = "w110PropertySid123"
    now = time.time()
    try:
        assert security.register_session(user_id, sid, now, now + 60)
        ticket = security.issue_ws_ticket(
            user_id,
            "human",
            sid,
            session_issued_at=now,
            session_expires_at=now + 60,
        )
        assert ticket is not None
        key = security._ticket_key(ticket)
        security._memory_ws_tickets[key]["iat"] = bad_iat
        assert security.consume_ws_ticket(ticket) is None
    finally:
        security.reset_session_state_for_tests()
