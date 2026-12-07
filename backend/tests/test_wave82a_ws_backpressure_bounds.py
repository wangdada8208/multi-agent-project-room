"""Wave 82A real-PostgreSQL WebSocket backpressure and memory-bound gates."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from starlette.websockets import WebSocketDisconnect

from conftest import engine as test_engine

import app.core.security as security
import app.chat.ws_handler as ws_handler
from app.chat.ws_handler import FrameRateLimiter, handle_chat
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import (
    _FANOUT_CACHE_LIMIT,
    ConnectionManager,
    connection_manager,
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 82A gates require real PostgreSQL",
    ),
]


class ProbeSocket:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.closed: list[int] = []
        self.received = asyncio.Event()
        self.slow_started = asyncio.Event()
        self.slow = False

    async def accept(self) -> None:
        return None

    async def send_text(self, text: str) -> None:
        if self.slow:
            self.slow_started.set()
            await asyncio.Event().wait()
            return
        self.texts.append(text)
        self.received.set()

    async def send_json(self, payload: dict) -> None:
        await self.send_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed.append(code)


class HangingWebSocket:
    def __init__(self) -> None:
        self.sent_messages: list[dict] = []
        self.closed_code: int | None = None
        self.accepted = False

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_code = code

    async def send_json(self, payload: dict) -> None:
        self.sent_messages.append(payload)

    async def receive_json(self):
        await asyncio.Event().wait()


class BlockingSendWebSocket(HangingWebSocket):
    def __init__(self) -> None:
        super().__init__()
        self.send_started = asyncio.Event()

    async def send_json(self, payload: dict) -> None:
        self.send_started.set()
        await asyncio.Event().wait()


class ScriptedWebSocket(HangingWebSocket):
    def __init__(self, incoming: list[object]) -> None:
        super().__init__()
        self.incoming = list(incoming)

    async def receive_json(self):
        if not self.incoming:
            raise WebSocketDisconnect(code=1000)
        item = self.incoming.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


async def _wait_for(predicate, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for websocket state")


async def _seed_member_room(db, label: str) -> SimpleNamespace:
    user = User(
        id=str(uuid.uuid4()),
        username=f"w82a-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"w82a {label}",
        user_type="human",
    )
    db.add(user)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w82a room {label}",
        transport="hub",
        created_by=user.id,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role="owner", invited_by=user.id))
    await db.commit()
    token = create_access_token(user.id, user.user_type)
    return SimpleNamespace(user=user, room=room, token=token)


def _message_frame(index: int) -> dict:
    return {
        "type": "message",
        "message": {
            "id": f"w82a-message-{index}",
            "room_id": "w82a-cache-room",
            "room_seq": index,
            "sender_id": "w82a-sender",
            "sender_type": "human",
            "sender_name": "Wave82A Sender",
            "content": f"bounded cache payload {index}",
            "msg_type": "text",
            "parent_id": None,
            "created_at": "2026-12-06T00:00:00+00:00",
        },
    }


def _manager_residue(manager: ConnectionManager, room_id: str | None = None) -> dict[str, int]:
    if room_id is None:
        return {
            "online": len(manager.online),
            "connections": sum(len(items) for items in manager._connections.values()),
            "connection_rooms": len(manager._connections),
            "participant_rooms": len(manager._participants),
            "participants": sum(len(items) for items in manager._participants.values()),
            "authorization_checks": len(manager._authorization_checks),
            "batch_authorization_checks": len(manager._batch_authorization_checks),
            "credential_contexts": len(manager._credential_contexts),
        }
    return {
        "connections": len(manager._connections.get(room_id, ())),
        "participants": len(manager._participants.get(room_id, {})),
        "batch_authorization_checks": int(room_id in manager._batch_authorization_checks),
    }


async def test_wave82a_infrastructure_is_real_postgresql_at_least_16(db):
    assert test_engine.dialect.name == "postgresql"
    version = await db.scalar(select(func.version()))
    match = re.match(r"^PostgreSQL\s+(\d+)", version or "")
    assert match is not None, version
    assert int(match.group(1)) >= 16, version


async def test_wave82a_slow_consumer_cannot_prevent_normal_room_delivery():
    manager = ConnectionManager()
    manager.send_timeout = 0.5
    room_id = "w82a-slow-room"
    sockets = [ProbeSocket() for _ in range(4)]
    for websocket in sockets:
        await manager.connect(room_id, websocket)

    ordered = list(manager._connections[room_id])
    slow = ordered[0]
    good = ordered[1]
    slow.slow = True
    payload = {"type": "system", "content": "normal users still receive this"}

    started = time.monotonic()
    broadcast = asyncio.create_task(manager.broadcast(room_id, payload))
    await asyncio.wait_for(slow.slow_started.wait(), 1)
    await asyncio.wait_for(good.received.wait(), 0.2)
    good_latency = time.monotonic() - started
    await asyncio.wait_for(broadcast, 1.2)
    elapsed = time.monotonic() - started

    assert good_latency < 0.2
    assert elapsed < 1.0
    assert json.loads(good.texts[-1]) == payload
    assert slow not in manager._connections[room_id]
    assert slow.closed == [1011]
    assert good in manager._connections[room_id]


async def test_wave82a_exception_consumer_is_evicted_without_blocking_room_delivery():
    class FailingSocket(ProbeSocket):
        async def send_text(self, text: str) -> None:
            raise ConnectionError("synthetic half-open socket")

    manager = ConnectionManager()
    manager.send_timeout = 0.2
    room_id = "w82a-failing-room"
    failing = FailingSocket()
    good = ProbeSocket()
    await manager.connect(room_id, failing)
    await manager.connect(room_id, good)

    await asyncio.wait_for(
        manager.broadcast(room_id, {"type": "system", "content": "delivery survives one bad socket"}),
        0.8,
    )

    assert json.loads(good.texts[-1])["content"] == "delivery survives one bad socket"
    assert failing not in manager._connections[room_id]
    assert failing.closed == [1011]
    assert good in manager._connections[room_id]


async def test_wave82a_one_thousand_connect_disconnect_cycles_leave_zero_room_state():
    manager = ConnectionManager()

    async def authorized() -> bool:
        return True

    async def authorized_batch(websockets) -> dict:
        return {websocket: True for websocket in websockets}

    for index in range(1000):
        room_id = f"w82a-room-{index}"
        websocket = ProbeSocket()
        await manager.connect(room_id, websocket)
        manager.register(websocket, room_id, f"user-{index}", f"connection-{index}")
        manager.set_authorization_check(websocket, authorized, {"user_id": f"user-{index}"})
        manager.set_batch_authorization_check(room_id, authorized_batch)
        participant = await manager.identify(room_id, websocket, {
            "sender_id": f"user-{index}",
            "sender_name": f"User {index}",
            "sender_type": "human",
        })
        assert participant["sender_id"] == f"user-{index}"
        assert manager.disconnect(room_id, websocket) is not None

    assert _manager_residue(manager) == {
        "online": 0,
        "connections": 0,
        "connection_rooms": 0,
        "participant_rooms": 0,
        "participants": 0,
        "authorization_checks": 0,
        "batch_authorization_checks": 0,
        "credential_contexts": 0,
    }


async def test_wave82a_abnormal_frames_and_concurrent_departures_leave_no_orphans(db):
    fixture = await _seed_member_room(db, "frames")
    sockets: list[ScriptedWebSocket] = []
    handlers = []
    for index in range(8):
        if index % 2:
            incoming: list[object] = [["not", "a", "dict"]]
            expected_code = "invalid_frame"
        else:
            incoming = [{"type": "message", "content": "x" * 70000}]
            expected_code = "frame_too_large"
        websocket = ScriptedWebSocket(incoming)
        websocket.expected_code = expected_code
        sockets.append(websocket)
        handlers.append(asyncio.create_task(handle_chat(websocket, fixture.room.id, token=fixture.token)))

    await asyncio.wait_for(asyncio.gather(*handlers), 10)

    for websocket in sockets:
        error_codes = [frame.get("code") for frame in websocket.sent_messages if frame.get("type") == "error"]
        assert websocket.expected_code in error_codes
        assert websocket not in connection_manager.online
    assert _manager_residue(connection_manager, fixture.room.id) == {
        "connections": 0,
        "participants": 0,
        "batch_authorization_checks": 0,
    }


async def test_wave82a_frame_rate_limiter_has_exact_burst_and_refill_boundaries():
    stamps = iter([0.0] * 242 + [0.1, 0.1])
    limiter = FrameRateLimiter(10.0, 240, clock=lambda: next(stamps))

    assert all(limiter.allow() for _ in range(240))
    assert limiter.allow() is False
    assert limiter.allow() is True
    assert limiter.allow() is False


async def test_wave82a_inbound_frame_rate_limit_closes_runaway_socket(db, monkeypatch):
    class DenyAfterThirty:
        def __init__(self) -> None:
            self.count = 0

        def allow(self) -> bool:
            self.count += 1
            return self.count <= 30

    monkeypatch.setattr(ws_handler, "FrameRateLimiter", lambda rate, burst: DenyAfterThirty())
    fixture = await _seed_member_room(db, "rate")
    websocket = ScriptedWebSocket([{"type": "ping"} for _ in range(31)])

    await handle_chat(websocket, fixture.room.id, token=fixture.token)

    pongs = [frame for frame in websocket.sent_messages if frame.get("type") == "pong"]
    assert len(pongs) == 30
    assert websocket.closed_code == 4029
    assert websocket not in connection_manager.online


async def test_wave82a_cancelled_websocket_handler_cleans_connection_state(db):
    fixture = await _seed_member_room(db, "cancel")
    websocket = BlockingSendWebSocket()
    handler = asyncio.create_task(handle_chat(websocket, fixture.room.id, token=fixture.token))
    try:
        await _wait_for(lambda: websocket in connection_manager.online)
        await asyncio.wait_for(websocket.send_started.wait(), 2)
        handler.cancel()
        with pytest.raises(asyncio.CancelledError):
            await handler
        residue = _manager_residue(connection_manager, fixture.room.id)
        online_residue = int(websocket in connection_manager.online)
        authorization_residue = int(websocket in connection_manager._authorization_checks)
        credential_residue = int(websocket in connection_manager._credential_contexts)
    finally:
        if not handler.done():
            handler.cancel()
            await asyncio.gather(handler, return_exceptions=True)
        connection_manager.disconnect(fixture.room.id, websocket)

    assert residue == {"connections": 0, "participants": 0, "batch_authorization_checks": 0}
    assert online_residue == 0
    assert authorization_residue == 0
    assert credential_residue == 0


async def test_wave82a_fanout_encoding_cache_is_lru_bounded():
    manager = ConnectionManager()
    websocket = ProbeSocket()
    await manager.connect("w82a-cache-room", websocket)
    manager.register(websocket, "w82a-cache-room", "user-cache", "connection-cache")

    async def authorized() -> bool:
        return True

    manager.set_authorization_check(websocket, authorized, {"user_id": "user-cache"})

    for index in range(_FANOUT_CACHE_LIMIT * 2 + 17):
        assert await manager.send_checked(websocket, _message_frame(index)) is True

    assert len(manager._encoded_fanout_frames) == _FANOUT_CACHE_LIMIT
    assert len(websocket.texts) == _FANOUT_CACHE_LIMIT * 2 + 17


async def test_wave82a_revoked_before_survives_empty_session_index_until_exp(monkeypatch):
    security.reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    user_id = f"w82a-user-{uuid.uuid4().hex[:12]}"
    keep_sid = "w82aKeepSession123"
    now = time.time()
    try:
        assert security.register_session(user_id, keep_sid, now, now + 5) is True
        assert security.revoke_other_sessions(user_id, keep_sid) is True
        entry = security._memory_revoked_before[user_id]
        cutoff = float(entry["cutoff"])
        security._memory_session_index.pop(user_id, None)
        security._memory_revoked.clear()

        payload = {"sub": user_id, "typ": "human", "sid": "unregisteredSid123", "iat": cutoff - 0.001}
        assert security.session_claims_revoked(payload) is True
        security._prune_memory(float(entry["exp"]) - 1)
        assert user_id in security._memory_revoked_before
        assert security.session_claims_revoked(payload) is True
    finally:
        security.reset_session_state_for_tests()


async def test_wave82a_revoked_before_expires_without_session_index(monkeypatch):
    security.reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    user_id = f"w82a-missing-{uuid.uuid4().hex[:12]}"
    try:
        assert user_id not in security._memory_session_index
        assert security.revoke_other_sessions(user_id, "w82aKeepSession123") is True
        assert user_id in security._memory_revoked_before
        expires_at = float(security._memory_revoked_before[user_id]["exp"])

        security._prune_memory(expires_at - 0.001)
        assert user_id in security._memory_revoked_before
        security._prune_memory(expires_at)
        assert user_id not in security._memory_revoked_before
    finally:
        security.reset_session_state_for_tests()


async def test_wave82a_memory_revoked_before_state_is_pruned_after_session_expiry(monkeypatch):
    security.reset_session_state_for_tests()
    monkeypatch.setattr(security, "_get_redis_sync", lambda: None)
    monkeypatch.setattr(security, "_memory_fallback_allowed", lambda: True)
    user_id = f"w82a-user-{uuid.uuid4().hex[:12]}"
    sid = "w82aSession123456"
    old_sid = "w82aOldSession12345"
    now = time.time()
    try:
        assert security.register_session(user_id, sid, now, now + 5) is True
        assert security.register_session(user_id, old_sid, now, now + 5) is True
        assert security.revoke_other_sessions(user_id, sid) is True
        ticket = security.issue_ws_ticket(
            user_id,
            "human",
            sid,
            session_issued_at=now,
            session_expires_at=now + 5,
        )
        assert ticket is not None
        assert user_id in security._memory_revoked_before
        assert old_sid in security._memory_revoked
        assert len(security._memory_ws_tickets) == 1

        security._prune_memory(float(security._memory_revoked_before[user_id]["exp"]))

        assert user_id not in security._memory_session_index
        assert user_id not in security._memory_revoked_before
        assert old_sid not in security._memory_revoked
        assert not security._memory_ws_tickets
    finally:
        security.reset_session_state_for_tests()
