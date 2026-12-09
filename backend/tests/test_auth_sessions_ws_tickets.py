"""Session revocation and single-use WebSocket ticket regression gates."""
import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.chat.ws_handler import handle_chat
from app.config import Settings
from app.core import security
from app.core.security import (
    consume_ws_ticket,
    create_access_token,
    decode_access_token,
    issue_ws_ticket,
    revoke_other_sessions,
    revoke_session,
)
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from test_ws_authz_linux import FakeWebSocket, _create_test_user
from conftest import reset_session_state_for_tests


@pytest.mark.asyncio
async def test_logout_revokes_exact_human_session_for_http_and_a2a(client):
    username = f"logout_{uuid.uuid4().hex[:8]}"
    registered = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "password123", "display_name": "Logout User"},
    )
    assert registered.status_code == 200, registered.text
    token = registered.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}", "A2A-Version": "1.0"}
    assert decode_access_token(token)["sid"]

    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200
    assert (await client.get("/a2a/tasks", headers=headers)).status_code == 200
    revoked = await client.post("/api/v1/auth/logout", headers=headers)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked"] is True

    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    assert (await client.get("/a2a/tasks", headers=headers)).status_code == 401
    assert (await client.post("/api/v1/auth/ws-ticket", headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_revoke_other_sessions_keeps_current_and_closes_http_ws_ticket_and_a2a(client):
    username = f"revoke_others_{uuid.uuid4().hex[:8]}"
    registered = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "password123", "display_name": "Revoke Others"},
    )
    assert registered.status_code == 200, registered.text

    tokens = []
    for _ in range(2):
        logged_in = await client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "password123"},
        )
        assert logged_in.status_code == 200, logged_in.text
        tokens.append(logged_in.json()["access_token"])
    current_token, other_token = tokens
    current_headers = {"Authorization": f"Bearer {current_token}", "A2A-Version": "1.0"}
    other_headers = {"Authorization": f"Bearer {other_token}", "A2A-Version": "1.0"}

    for headers in (current_headers, other_headers):
        assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200
        assert (await client.get("/a2a/tasks", headers=headers)).status_code == 200
    other_ticket_response = await client.post("/api/v1/auth/ws-ticket", headers=other_headers)
    assert other_ticket_response.status_code == 200, other_ticket_response.text
    other_ticket = other_ticket_response.json()["ticket"]

    revoked = await client.post("/api/v1/auth/revoke-other-sessions", headers=current_headers)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked"] is True

    assert (await client.get("/api/v1/auth/me", headers=current_headers)).status_code == 200
    assert (await client.get("/a2a/tasks", headers=current_headers)).status_code == 200
    assert (await client.post("/api/v1/auth/ws-ticket", headers=current_headers)).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=other_headers)).status_code == 401
    assert (await client.get("/a2a/tasks", headers=other_headers)).status_code == 401
    assert (await client.post("/api/v1/auth/ws-ticket", headers=other_headers)).status_code == 401
    assert consume_ws_ticket(other_ticket) is None


@pytest.mark.asyncio
async def test_logout_rejects_sse_subscription_admission(client):
    username = f"logout_sse_{uuid.uuid4().hex[:8]}"
    registered = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "password123", "display_name": "Logout SSE User"},
    )
    assert registered.status_code == 200, registered.text
    token = registered.json()["access_token"]
    headers = {
        "Authorization": f"Bearer {token}",
        "A2A-Version": "1.0",
        "Accept": "text/event-stream",
        "Last-Event-ID": "0",
    }
    path = "/a2a/tasks/not-a-task:subscribe"
    assert (await client.get(path, headers=headers)).status_code != 401

    revoked = await client.post("/api/v1/auth/logout", headers=headers)
    assert revoked.status_code == 200, revoked.text
    assert (await client.get(path, headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_ws_ticket_is_bound_single_use_and_revoked_with_session(db: AsyncSession):
    user, token = await _create_test_user(db, f"ticket_{uuid.uuid4().hex[:6]}")
    claims = decode_access_token(token)
    ticket = issue_ws_ticket(user.id, user.user_type, claims["sid"], session_issued_at=claims["iat"], session_expires_at=claims["exp"])
    assert ticket
    first = consume_ws_ticket(ticket)
    assert first and first["sub"] == user.id and first["sid"] == claims["sid"]
    assert consume_ws_ticket(ticket) is None

    second = issue_ws_ticket(user.id, user.user_type, claims["sid"], session_issued_at=claims["iat"], session_expires_at=claims["exp"])
    assert second
    assert revoke_session(claims["sid"], claims["exp"])
    assert consume_ws_ticket(second) is None
    with pytest.raises(Exception):
        decode_access_token(token)


def test_ws_ticket_without_session_expiry_is_not_issued(monkeypatch):
    reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    try:
        assert issue_ws_ticket("user-missing-expiry", "human", "missingExpiry12345") is None
    finally:
        reset_session_state_for_tests()


def test_ws_ticket_carries_session_expiry_and_cannot_outlive_it(monkeypatch):
    reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    now = 1_800_000_000.0
    clock = {"now": now}
    monkeypatch.setattr(security.time, "time", lambda: clock["now"])
    try:
        session_exp = now + 5.0
        first = issue_ws_ticket(
            "user-session-expiry",
            "human",
            "sessionExpiry123456",
            session_issued_at=now,
            session_expires_at=session_exp,
        )
        assert first is not None
        payload = consume_ws_ticket(first)
        assert payload is not None
        assert payload["session_exp"] == session_exp
        assert payload["exp"] > payload["session_exp"]

        second = issue_ws_ticket(
            "user-session-expiry",
            "human",
            "sessionExpiry123456",
            session_issued_at=now,
            session_expires_at=session_exp,
        )
        assert second is not None
        clock["now"] = session_exp
        assert consume_ws_ticket(second) is None
        assert issue_ws_ticket(
            "user-session-expiry",
            "human",
            "sessionExpiry123456",
            session_issued_at=now,
            session_expires_at=session_exp,
        ) is None
    finally:
        reset_session_state_for_tests()


@pytest.mark.asyncio
async def test_ws_endpoint_consumed_ticket_is_rejected(db: AsyncSession):
    owner, token = await _create_test_user(db, f"wsowner_{uuid.uuid4().hex[:6]}")
    room = Room(name="ticket room", transport="hub", created_by=owner.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    claims = decode_access_token(token)
    ticket = issue_ws_ticket(owner.id, owner.user_type, claims["sid"], session_issued_at=claims["iat"], session_expires_at=claims["exp"])
    assert ticket

    first = FakeWebSocket([])
    await handle_chat(first, room.id, ticket=ticket)
    assert first.accepted is True
    assert first.closed_code != 4001

    replay = FakeWebSocket([])
    with pytest.raises(WebSocketDisconnect):
        await handle_chat(replay, room.id, ticket=ticket)
    assert replay.closed_code == 4001


@pytest.mark.asyncio
async def test_live_ticket_websocket_rejects_frames_after_session_revocation(db: AsyncSession):
    owner, token = await _create_test_user(db, f"wslive_{uuid.uuid4().hex[:6]}")
    room = Room(name="live revocation room", transport="hub", created_by=owner.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    claims = decode_access_token(token)
    ticket = issue_ws_ticket(owner.id, owner.user_type, claims["sid"], session_issued_at=claims["iat"], session_expires_at=claims["exp"])
    assert ticket

    class RevokingWebSocket(FakeWebSocket):
        async def receive_json(self):
            revoke_session(claims["sid"], claims["exp"])
            return await super().receive_json()

    ws = RevokingWebSocket([{"type": "ping"}])
    await handle_chat(ws, room.id, ticket=ticket)
    assert ws.closed_code == 4003
    assert ws.closed_reason == "Authentication no longer valid"


@pytest.mark.asyncio
async def test_live_ticket_websocket_rejects_frames_after_revoke_other_sessions(db: AsyncSession):
    owner, token = await _create_test_user(db, f"wsothers_{uuid.uuid4().hex[:6]}")
    room = Room(name="revoke other sessions room", transport="hub", created_by=owner.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    claims = decode_access_token(token)
    current_token = create_access_token(owner.id, owner.user_type)
    keep_sid = decode_access_token(current_token)["sid"]
    ticket = issue_ws_ticket(
        owner.id,
        owner.user_type,
        claims["sid"],
        session_issued_at=claims["iat"],
        session_expires_at=claims["exp"],
    )
    assert ticket

    class RevokingWebSocket(FakeWebSocket):
        async def receive_json(self):
            assert revoke_other_sessions(owner.id, keep_sid)
            return await super().receive_json()

    ws = RevokingWebSocket([{"type": "ping"}])
    await handle_chat(ws, room.id, ticket=ticket)
    assert ws.closed_code == 4003
    assert ws.closed_reason == "Authentication no longer valid"


@pytest.mark.asyncio
async def test_live_ticket_websocket_rejects_frames_after_natural_session_expiry(db: AsyncSession, monkeypatch):
    owner, token = await _create_test_user(db, f"wsexp_{uuid.uuid4().hex[:6]}")
    room = Room(name="natural session expiry room", transport="hub", created_by=owner.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    claims = decode_access_token(token)
    ticket = issue_ws_ticket(
        owner.id,
        owner.user_type,
        claims["sid"],
        session_issued_at=claims["iat"],
        session_expires_at=claims["exp"],
    )
    assert ticket

    class ExpiringWebSocket(FakeWebSocket):
        async def receive_json(self):
            monkeypatch.setattr(security.time, "time", lambda: float(claims["exp"]) + 1.0)
            return await super().receive_json()

    ws = ExpiringWebSocket([{"type": "ping"}])
    await handle_chat(ws, room.id, ticket=ticket)
    assert ws.closed_code == 4003
    assert ws.closed_reason == "Authentication no longer valid"
    assert not [m for m in ws.sent_messages if m.get("type") == "pong"]


@pytest.mark.asyncio
async def test_idle_ticket_websocket_is_closed_after_natural_session_expiry(db: AsyncSession, monkeypatch):
    import asyncio

    from conftest import test_session
    from app.chat.room_synchronizer import RoomSynchronizer
    from app.ws.connection_manager import connection_manager

    owner, token = await _create_test_user(db, f"wsidle_{uuid.uuid4().hex[:6]}")
    room = Room(name="idle natural session expiry room", transport="hub", created_by=owner.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    claims = decode_access_token(token)
    ticket = issue_ws_ticket(
        owner.id,
        owner.user_type,
        claims["sid"],
        session_issued_at=claims["iat"],
        session_expires_at=claims["exp"],
    )
    assert ticket

    waiting, release = asyncio.Event(), asyncio.Event()

    class IdleWebSocket(FakeWebSocket):
        async def receive_json(self):
            waiting.set()
            await release.wait()
            raise WebSocketDisconnect(code=1000)

    sync = RoomSynchronizer(test_session, connection_manager, ttl=2)
    connection_manager.room_sync = sync
    ws = IdleWebSocket()
    handler = asyncio.create_task(handle_chat(ws, room.id, ticket=ticket))
    try:
        await asyncio.wait_for(waiting.wait(), 5)
        monkeypatch.setattr(security.time, "time", lambda: float(claims["exp"]) + 1.0)
        await sync.run_once()
        assert ws.closed_code == 4003
        assert ws not in connection_manager.online
    finally:
        release.set()
        await asyncio.wait_for(handler, 5)
        await sync.stop()
        connection_manager.room_sync = None


def test_agent_token_ttl_has_explicit_hard_cap(monkeypatch):
    monkeypatch.setattr(
        security,
        "get_settings",
        lambda: Settings(_env_file=None, auth_token_ttl_minutes=60 * 24 * 30),
    )
    monkeypatch.setattr(security.time, "time", lambda: 1_800_000_000)
    token = security.create_access_token("agent-user", "agent")
    claims = security.decode_access_token(token, validate_session=False)
    assert claims["exp"] - 1_800_000_000 == 7 * 24 * 60 * 60

    with pytest.raises(ValueError, match="MAPR_AGENT_TOKEN_TTL_MINUTES"):
        Settings(_env_file=None, agent_token_ttl_minutes=60 * 24 * 7 + 1)
    with pytest.raises(ValueError, match="MAPR_AGENT_TOKEN_TTL_MAX_MINUTES"):
        Settings(_env_file=None, agent_token_ttl_max_minutes=60 * 24 * 7 + 1)
    with pytest.raises(ValueError, match="cannot exceed"):
        Settings(_env_file=None, agent_token_ttl_minutes=120, agent_token_ttl_max_minutes=60)


def test_agent_machine_tokens_keep_legacy_no_sid_path():
    token = create_access_token(str(uuid.uuid4()), user_type="agent")
    claims = decode_access_token(token)
    assert claims["typ"] == "agent"
    assert "sid" not in claims
