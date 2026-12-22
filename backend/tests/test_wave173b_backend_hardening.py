"""Wave 173B agent/binding/analytics/share/WebSocket boundary and SQL regressions.

The exact PostgreSQL counts below are row-read ratchets measured against the
pre-fix tree on a real PostgreSQL 17 service.  ``SELECT pg_notify`` frames are
excluded because they are wake-up calls, not row reads.
"""

from __future__ import annotations

import asyncio
import json
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, example, given, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import func, select, text

from conftest import test_session as make_test_session
from test_wave157b_home_bootstrap_search_slimming import _capture_sql, _seed_room, _user
from test_ws_reliable_delivery_linux import FakeWebSocket, setup_delivery

from app.a2a.discovery import AgentDiscovery
from app.agent.service import authorize_agent_registration
from app.api.analytics import RoomEnterTrackEvent
from app.api.agent_bindings import InvitationRequest, issue_invitation, revoke_invitation
from app.chat.models import Message
from app.chat.ws_handler import MAX_FRAME_BYTES, _get_active_agent_names, handle_chat
from app.core.security import create_access_token
from app.models.agent_card import AgentCardRecord
from app.models.analytics import AnalyticsEvent
from app.models.room_share import RoomShareToken
from app.models.user import User
from app.ws.connection_manager import (
    ConnectionManager,
    MAX_OUTBOUND_FRAME_BYTES,
    _encode_payload,
    _enforce_outbound_frame_budget,
    connection_manager,
)

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=40,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

_FORBIDDEN_MACHINE_CATEGORIES = {"Cc", "Cf", "Cs", "Zl", "Zp"}
_VISUALLY_BLANK_CHARS = {"\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"}


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _require_postgresql(db) -> None:
    if db.get_bind().dialect.name != "postgresql":
        pytest.skip("Wave 173B SQL and row-lock gates require real PostgreSQL")


def _row_reads(statements: list[str]) -> list[str]:
    reads = []
    for statement in statements:
        normalized = statement.lstrip().upper()
        if normalized.startswith(("SELECT", "WITH")) and not normalized.startswith("SELECT PG_NOTIFY"):
            reads.append(statement)
    return reads


def _invisible_modifier_for_test(ch: str) -> bool:
    cp = ord(ch)
    return (
        cp == 0x034F
        or 0x17B4 <= cp <= 0x17B5
        or 0x180B <= cp <= 0x180D
        or cp == 0x180F
        or 0xFE00 <= cp <= 0xFE0F
        or 0xE0100 <= cp <= 0xE01EF
    )


def _expected_machine_room_id(value) -> bool:
    return value is None or (
        isinstance(value, str)
        and bool(value)
        and len(value) <= 36
        and value == value.strip()
        and all(
            ch.isprintable()
            and not ch.isspace()
            and ch not in _VISUALLY_BLANK_CHARS
            and not _invisible_modifier_for_test(ch)
            and unicodedata.category(ch) not in _FORBIDDEN_MACHINE_CATEGORIES
            for ch in value
        )
    )


class _RawScriptedWebSocket:
    def __init__(self, incoming: list[str]):
        self.incoming = list(incoming)
        self.sent: list[dict] = []
        self.closed_code = None
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=""):
        self.closed_code = code

    async def send_json(self, payload):
        self.sent.append(payload)

    async def receive(self):
        if not self.incoming:
            return {"type": "websocket.disconnect", "code": 1000}
        return {"type": "websocket.receive", "text": self.incoming.pop(0)}


class _ProbeSocket:
    def __init__(self):
        self.texts: list[str] = []
        self.closed: list[int] = []

    async def accept(self) -> None:
        return None

    async def send_text(self, text: str) -> None:
        self.texts.append(text)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed.append(code)


# ---------------------------------------------------------------------------
# Fixed-seed boundary properties
# ---------------------------------------------------------------------------

@hyp_settings(**HYP)
@example(value="room\ufe0f")
@example(value="")
@given(value=st.one_of(st.none(), st.text(max_size=48)))
def test_analytics_room_id_is_exact_machine_text_property(value):
    expected = _expected_machine_room_id(value)
    try:
        event = RoomEnterTrackEvent(event_type="room_enter", room_id=value)
    except ValidationError:
        assert not expected
    else:
        assert expected
        assert event.room_id == value


@hyp_settings(**HYP)
@given(length=st.integers(min_value=0, max_value=70000), unit=st.sampled_from(["x", "é", "🙂"]))
def test_outbound_frame_encoding_matches_byte_budget_property(length, unit):
    payload = {"type": "system", "content": unit * length}
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    assert _encode_payload(payload) == encoded
    if len(encoded.encode("utf-8")) <= MAX_OUTBOUND_FRAME_BYTES:
        _enforce_outbound_frame_budget(encoded)
    else:
        with pytest.raises(ValueError, match="outbound frame too large"):
            _enforce_outbound_frame_budget(encoded)


# ---------------------------------------------------------------------------
# Agent ownership and analytics boundary regressions
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_inactive_target_cannot_receive_binding_invitation(client, db):
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(db, f"w173-owner-{suffix}")
    target = await _user(db, f"w173-agent-{suffix}", user_type="agent")
    target.is_active = False
    await db.commit()

    response = await client.post(
        "/api/v1/agent-bindings/invitations",
        headers=_headers(owner),
        json={"target_agent_username": target.username},
    )

    assert response.status_code == 403, response.text


@pytest.mark.asyncio
async def test_inactive_owner_cannot_issue_binding_invitation_at_write_boundary(db):
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(db, f"w173-issue-owner-{suffix}")
    owner.is_active = False
    await db.commit()
    response = SimpleNamespace(headers={})

    with pytest.raises(HTTPException) as caught:
        await issue_invitation(InvitationRequest(), response, db=db, user=owner)

    assert caught.value.status_code == 403


@pytest.mark.asyncio
async def test_inactive_owner_cannot_revoke_binding_invitation_at_write_boundary(client, db):
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(db, f"w173-revoke-owner-{suffix}")
    await db.commit()
    invitation = await client.post(
        "/api/v1/agent-bindings/invitations",
        headers=_headers(owner),
        json={},
    )
    assert invitation.status_code == 201, invitation.text
    owner.is_active = False
    await db.commit()

    with pytest.raises(HTTPException) as caught:
        await revoke_invitation(invitation.json()["id"], db=db, user=owner)

    assert caught.value.status_code == 403


@pytest.mark.asyncio
async def test_inactive_owner_cannot_complete_binding_claim(client, db):
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(db, f"w173-claim-owner-{suffix}")
    agent = await _user(db, f"w173-claim-agent-{suffix}", user_type="agent")
    await db.commit()
    invitation = await client.post(
        "/api/v1/agent-bindings/invitations",
        headers=_headers(owner),
        json={"target_agent_username": agent.username},
    )
    assert invitation.status_code == 201, invitation.text

    owner.is_active = False
    await db.commit()
    response = await client.post(
        "/api/v1/agent-bindings/claim",
        headers=_headers(agent),
        json={"code": invitation.json()["code"]},
    )

    assert response.status_code == 409, response.text
    await db.refresh(agent)
    assert agent.owner_user_id is None


@pytest.mark.asyncio
async def test_owner_deactivation_blocks_binding_claim_at_row_lock(client, db):
    _require_postgresql(db)
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(db, f"w173-race-owner-{suffix}")
    agent = await _user(db, f"w173-race-agent-{suffix}", user_type="agent")
    await db.commit()
    invitation = await client.post(
        "/api/v1/agent-bindings/invitations",
        headers=_headers(owner),
        json={"target_agent_username": agent.username},
    )
    assert invitation.status_code == 201, invitation.text

    lock_session = make_test_session()
    task = None
    try:
        await lock_session.begin()
        locked = await lock_session.get(User, owner.id, with_for_update=True)
        assert locked is not None
        locked.is_active = False
        await lock_session.flush()

        async def claim():
            return await client.post(
                "/api/v1/agent-bindings/claim",
                headers=_headers(agent),
                json={"code": invitation.json()["code"]},
            )

        task = asyncio.create_task(claim())
        observed_wait = False
        for _ in range(150):
            if task.done():
                response = task.result()
                raise AssertionError(
                    f"claim completed before the owner row lock: HTTP {response.status_code}"
                )
            waiting = await lock_session.scalar(text(
                "SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid "
                "WHERE NOT l.granted AND a.datname = current_database()"
            ))
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError("claim did not wait for the owner row lock")
        await lock_session.commit()
        response = await asyncio.wait_for(task, 4)

        assert response.status_code == 409, response.text
        await db.refresh(agent)
        assert agent.owner_user_id is None
    finally:
        if lock_session.in_transaction():
            await lock_session.rollback()
        await lock_session.close()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_agent_registration_authorization_rejects_inactive_account(db):
    suffix = uuid.uuid4().hex[:8]
    agent = await _user(db, f"w173-register-{suffix}", user_type="agent")
    agent.is_active = False
    await db.commit()

    with pytest.raises(HTTPException) as caught:
        await authorize_agent_registration(db, agent, agent.username)

    assert caught.value.status_code == 403


@pytest.mark.asyncio
async def test_inactive_linked_agent_card_is_not_discoverable_or_routeable(client, db):
    suffix = uuid.uuid4().hex[:8]
    username = f"w173card-{suffix}"
    agent = await _user(db, username, user_type="agent")
    external_name = f"w173external-{suffix}"
    db.add(AgentCardRecord(
        agent_name=external_name,
        agent_card_url="http://8.8.8.8/external",
        capabilities=["review"],
        is_active=True,
        last_seen_at=datetime.now(timezone.utc),
    ))
    await db.commit()
    registered = await client.post(
        "/api/v1/agents/register",
        headers=_headers(agent),
        json={"name": username, "url": f"local://{username}", "capabilities": ["review"]},
    )
    assert registered.status_code == 200, registered.text
    card_id = registered.json()["agent"]["id"]

    agent.is_active = False
    await db.commit()

    listed = await client.get("/api/v1/agents")
    detail = await client.get(f"/api/v1/agents/{card_id}")
    assert card_id not in {card["id"] for card in listed.json()["agents"]}
    assert detail.status_code == 404, detail.text
    available = await AgentDiscovery.list_available()
    assert username not in {card["name"] for card in available}
    assert await AgentDiscovery.find_by_name(username) is None
    assert username not in await _get_active_agent_names()
    assert await AgentDiscovery.find_by_name(external_name) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", ["empty", "padded", "invisible"])
async def test_analytics_rejects_inexact_room_id_before_insert(client, db, shape):
    owner, room = await _seed_room(db, prefix=f"w173an{shape[:3]}")
    if shape == "empty":
        room_id = ""
    elif shape == "padded":
        room_id = f" {room.id}"
    else:
        room_id = room.id + "\u200b"

    response = await client.post(
        "/api/v1/analytics/track",
        headers=_headers(owner),
        json={"event_type": "room_enter", "room_id": room_id},
    )

    assert response.status_code == 422, response.text
    count = await db.scalar(select(func.count()).select_from(AnalyticsEvent))
    assert count == 0


@pytest.mark.asyncio
async def test_analytics_accepts_exact_room_id_control(client, db):
    owner, room = await _seed_room(db, prefix="w173anok")

    response = await client.post(
        "/api/v1/analytics/track",
        headers=_headers(owner),
        json={"event_type": "room_enter", "room_id": room.id},
    )

    assert response.status_code == 200, response.text
    count = await db.scalar(select(func.count()).select_from(AnalyticsEvent))
    assert count == 1


# ---------------------------------------------------------------------------
# Legacy encrypted-room share boundary regression
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_legacy_encrypted_room_share_token_cannot_read_private_metadata(client, db):
    owner, room = await _seed_room(db, prefix="w173share", transport="xmtp")
    token = "w173legacy" + uuid.uuid4().hex[:20]
    db.add(RoomShareToken(
        room_id=room.id,
        token=token,
        created_by=owner.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    ))
    await db.commit()

    response = await client.get(f"/api/v1/rooms/shared/{token}/messages")

    assert response.status_code == 200, response.text
    assert response.json()["messages"] == []
    assert response.json()["room_name"] == "Room"
    assert room.name not in response.text


# ---------------------------------------------------------------------------
# WebSocket frame boundary regressions
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ws_message_that_cannot_fit_outbound_frame_is_rejected_before_persistence(db, monkeypatch):
    monkeypatch.setattr(connection_manager, "room_sync", None)
    owner, room = await _seed_room(db, prefix="w173frame")
    content = "x" * 65500
    wire = json.dumps({"type": "message", "content": content}, separators=(",", ":"))
    assert len(wire.encode("utf-8")) <= MAX_FRAME_BYTES
    socket = _RawScriptedWebSocket([wire, '{"type":"ping"}'])

    await handle_chat(socket, room.id, token=create_access_token(owner.id, owner.user_type))

    errors = [frame for frame in socket.sent if frame.get("type") == "error"]
    assert any(frame.get("code") == "frame_too_large" for frame in errors), socket.sent
    assert any(frame.get("type") == "pong" for frame in socket.sent), socket.sent
    count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == room.id))
    assert count == 0


@pytest.mark.asyncio
async def test_ws_agent_result_that_cannot_fit_outbound_frame_is_rejected_before_persistence(db):
    _, _, _agent, token, room, task, delivery, _raw = await setup_delivery(db)
    await db.delete(delivery)
    await db.commit()
    content = "x" * 65200
    frame = {
        "type": "message",
        "task_id": task.id,
        "target_room": room.id,
        "content": content,
        "msg_type": "report",
    }
    socket = FakeWebSocket([frame, {"type": "ping"}])

    await handle_chat(socket, "_agent_delivery_bot", token=token)

    errors = [frame for frame in socket.sent_messages if frame.get("type") == "error"]
    assert any(frame.get("code") == "frame_too_large" for frame in errors), socket.sent_messages
    count = await db.scalar(select(func.count()).select_from(Message).where(
        Message.room_id == room.id,
        Message.content == content,
    ))
    assert count == 0


@pytest.mark.asyncio
async def test_ws_agent_result_that_only_overflows_task_update_is_rejected_before_persistence(db):
    owner, _, _agent, token, room, task, delivery, _raw = await setup_delivery(db)
    task.source_agent = owner.id
    await db.delete(delivery)
    await db.commit()
    # This length still fits the direct chat-message frame with room to spare,
    # but the completed task_update repeats the original query plus this result.
    content = "x" * 65000
    frame = {
        "type": "message",
        "task_id": task.id,
        "target_room": room.id,
        "content": content,
        "msg_type": "report",
    }
    socket = FakeWebSocket([frame, {"type": "ping"}])

    await handle_chat(socket, "_agent_delivery_bot", token=token)

    errors = [frame for frame in socket.sent_messages if frame.get("type") == "error"]
    assert any(frame.get("code") == "frame_too_large" for frame in errors), socket.sent_messages
    count = await db.scalar(select(func.count()).select_from(Message).where(
        Message.room_id == room.id,
        Message.content == content,
    ))
    assert count == 0


@pytest.mark.asyncio
async def test_connection_manager_send_checked_never_emits_oversized_frame():
    manager = ConnectionManager()
    socket = _ProbeSocket()
    await manager.connect("w173-send-room", socket)
    manager.register(socket, "w173-send-room", "w173-user", "w173-connection")

    async def authorized():
        return True

    manager.set_authorization_check(socket, authorized, {"user_id": "w173-user"})
    accepted = await manager.send_checked(socket, {"type": "system", "content": "x" * 70000})

    assert accepted is False
    assert socket.texts == []
    assert socket.closed == [1011]


@pytest.mark.asyncio
async def test_connection_manager_never_emits_oversized_broadcast_frame():
    manager = ConnectionManager()
    socket = _ProbeSocket()
    await manager.connect("w173-broadcast-room", socket)

    await manager.broadcast("w173-broadcast-room", {"type": "system", "content": "x" * 70000})

    assert socket.texts == []
    assert socket.closed == [1011]
    assert socket not in manager._connections.get("w173-broadcast-room", set())


# ---------------------------------------------------------------------------
# Exact PostgreSQL hot-path row-read counts
# ---------------------------------------------------------------------------

WS_CONNECT_PRE_FIX_ROW_READS = 6
WS_CANCEL_PRE_FIX_ROW_READS = 20


@pytest.mark.asyncio
async def test_ws_connect_default_cursor_uses_exactly_five_row_reads(db, monkeypatch):
    _require_postgresql(db)
    monkeypatch.setattr(connection_manager, "room_sync", None)
    owner, room = await _seed_room(db, prefix="w173connect")
    token = create_access_token(owner.id, owner.user_type)
    socket = _RawScriptedWebSocket([])

    with _capture_sql() as statements:
        await handle_chat(socket, room.id, token=token)

    reads = _row_reads(statements)
    # Pre-fix PG17 baseline: 6 row reads.  Cursor zero is valid by construction,
    # so the accepted socket must not re-read the room just to compare zero with
    # the high-water mark.
    assert len(reads) == 5, reads
    assert len(reads) == WS_CONNECT_PRE_FIX_ROW_READS - 1, reads


@pytest.mark.asyncio
async def test_ws_positive_cursor_still_validates_room_high_water_before_accept(db, monkeypatch):
    monkeypatch.setattr(connection_manager, "room_sync", None)
    owner, room = await _seed_room(db, prefix="w173cursor")
    token = create_access_token(owner.id, owner.user_type)
    socket = _RawScriptedWebSocket([])

    await handle_chat(socket, room.id, token=token, message_cursor=str(room.message_seq + 1))

    assert socket.closed_code == 4003
    assert not socket.accepted


@pytest.mark.asyncio
async def test_ws_cancel_reuses_locked_room_row_and_uses_exactly_seventeen_row_reads(db, monkeypatch):
    _require_postgresql(db)
    monkeypatch.setattr(connection_manager, "room_sync", None)
    _owner, owner_token, _agent, _token, room, task, _delivery, _raw = await setup_delivery(db)
    socket = FakeWebSocket([{"v": 1, "type": "task_cancel", "task_id": task.id}])

    with _capture_sql() as statements:
        await handle_chat(socket, room.id, token=owner_token)

    assert any(
        frame.get("type") == "task_cancel_result" and frame.get("status") == "canceled"
        for frame in socket.sent_messages
    )
    reads = _row_reads(statements)
    # Pre-fix PG17 baseline: 20 row reads across connect plus cancellation.
    # Wave 173B removed 3 (20 -> 17): zero-cursor re-read, locked-room re-read,
    # and terminal CAS reload.  Wave 191B fused User+RoomPermission and
    # A2ATask+Message into two OUTER JOINs, removing 2 more (17 -> 15).
    assert len(reads) == 15, reads
    assert len(reads) == WS_CANCEL_PRE_FIX_ROW_READS - 5, reads
