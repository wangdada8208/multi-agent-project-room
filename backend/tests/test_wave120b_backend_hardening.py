"""Wave 120B regression and property tests for middleware/chat/session boundaries."""

from __future__ import annotations

import asyncio
import json
import math
import uuid

import pytest
from hypothesis import given, settings as hypothesis_settings, strategies as st
from sqlalchemy import Engine, event

from app.core.observability import Metrics
from app.core.security import create_access_token
from app.main import EmbeddedNulRejectionMiddleware
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import ConnectionManager
from app.chat import ws_handler


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


class DummySocket:
    def __init__(self):
        self.sent = []
        self.closed = []
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def send_json(self, payload):
        self.sent.append(payload)

    async def close(self, code=1000, reason=""):
        self.closed.append((code, reason))


@pytest.mark.asyncio
async def test_broadcast_without_batch_authorizer_uses_live_individual_checks():
    manager = ConnectionManager()
    allowed = DummySocket()
    denied = DummySocket()
    for socket, user_id in ((allowed, "allowed-user"), (denied, "denied-user")):
        await manager.connect("room-wave120", socket)
        manager.register(socket, "room-wave120", user_id, f"connection-{user_id}")
    manager.set_authorization_check(allowed, lambda: asyncio.sleep(0, result=True))
    manager.set_authorization_check(denied, lambda: asyncio.sleep(0, result=False))
    try:
        await manager.broadcast("room-wave120", {"type": "system", "content": "wave120"})
    finally:
        manager.reset()

    assert [frame for frame in allowed.sent if frame.get("content") == "wave120"]
    assert not [frame for frame in denied.sent if frame.get("content") == "wave120"]
    assert denied.closed


@pytest.mark.asyncio
async def test_declared_oversize_json_body_is_rejected_before_body_consumption():
    receive_calls = 0
    downstream_called = False

    async def receive():
        nonlocal receive_calls
        receive_calls += 1
        more_body = receive_calls < 17
        return {"type": "http.request", "body": b"x" * 65536, "more_body": more_body}

    async def send(message):
        pass

    async def downstream(scope, receive, send):
        nonlocal downstream_called
        downstream_called = True

    middleware = EmbeddedNulRejectionMiddleware(downstream)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(1024 * 1024 + 1).encode()),
        ],
    }

    await middleware(scope, receive, send)

    assert receive_calls == 0
    assert downstream_called is False


@pytest.mark.asyncio
async def test_chunked_oversize_json_body_stops_at_the_bound():
    receive_calls = 0

    async def receive():
        nonlocal receive_calls
        receive_calls += 1
        return {"type": "http.request", "body": b"x" * 65536, "more_body": receive_calls < 32}

    async def send(message):
        pass

    async def downstream(scope, receive, send):
        raise AssertionError("oversize request reached the downstream application")

    middleware = EmbeddedNulRejectionMiddleware(downstream)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [(b"content-type", b"application/json")],
    }

    await middleware(scope, receive, send)

    assert 0 < receive_calls <= 17


def test_metrics_cardinality_is_bounded_without_evicting_existing_series():
    registry = Metrics(max_series=2, max_samples_per_timing=4)
    registry.increment("wave120b.baseline", 1)
    registry.increment("wave120b.attacker", 1, attacker="x" * 4096)
    registry.increment("wave120b.replacement", 1)

    snapshot = registry.snapshot()["counters"]
    assert len(snapshot) <= 2
    assert any(key.startswith("wave120b.baseline") for key in snapshot)
    assert all(len(key) <= 256 for key in snapshot)


def test_metrics_multi_label_series_text_has_a_strict_total_bound():
    registry = Metrics(max_series=3)
    labels = {f"attacker_key_{index}_" + "k" * 64: "v" * 512 for index in range(8)}
    registry.increment("wave120b.multi_label." + "n" * 128, 1, **labels)

    keys = list(registry.snapshot()["counters"])
    assert keys
    assert all(len(key) <= 256 for key in keys)


@given(label_value=st.text(max_size=512))
@hypothesis_settings(max_examples=6, derandomize=True, database=None, deadline=None)
def test_metric_label_text_remains_bounded_property(label_value):
    registry = Metrics(max_series=3, max_samples_per_timing=2)
    registry.increment("wave120b.property", 1, attacker=label_value)
    registry.observe("wave120b.property", 0.001, attacker=label_value)

    snapshot = registry.snapshot()
    keys = list(snapshot["counters"]) + list(snapshot["timings"])
    assert keys
    assert all(len(key) <= 256 for key in keys)


def test_metrics_neutralize_exporter_control_characters_in_names_and_labels():
    registry = Metrics(max_series=3)
    registry.increment("wave120b.counter\nforged_metric 1", 1, attacker="ok\ninjected=1")

    keys = list(registry.snapshot()["counters"])
    assert keys
    assert all("\n" not in key and "\r" not in key for key in keys)


def test_metrics_ignore_non_finite_values():
    registry = Metrics(max_series=3)
    registry.increment("wave120b.counter", math.nan)
    registry.observe("wave120b.timing", -math.inf)

    assert registry.snapshot() == {"counters": {}, "timings": {}}


def test_metrics_accumulated_values_never_become_non_finite():
    registry = Metrics(max_series=3)
    largest = 1.7976931348623157e308
    registry.increment("wave120b.counter_overflow", largest)
    registry.increment("wave120b.counter_overflow", largest)
    registry.observe("wave120b.timing_overflow", largest)
    registry.observe("wave120b.timing_overflow", largest)

    snapshot = registry.snapshot()
    assert snapshot["counters"]["wave120b.counter_overflow"] == largest
    assert math.isfinite(snapshot["timings"]["wave120b.timing_overflow"]["avg"])


@pytest.mark.asyncio
async def test_dialogue_rpc_unknown_method_does_not_reflect_attacker_text(client, db):
    user = User(
        username=f"w120rpc{uuid.uuid4().hex[:10]}",
        display_name="Wave120 RPC",
        user_type="human",
    )
    db.add(user)
    await db.commit()
    secret_method = "unknown/token_ABCdef1234567890ABCdef1234567890ABCdef"

    response = await client.post(
        "/a2a/dialogue-rpc",
        headers=_headers(user),
        json={"jsonrpc": "2.0", "method": secret_method, "params": {}, "id": "probe"},
    )

    assert response.status_code == 404
    assert secret_method not in response.text
    assert response.json()["detail"] == "Method not found"


class QueuedSocket:
    def __init__(self):
        self.incoming = asyncio.Queue()
        self.sent_messages = []
        self.closed_code = None
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=""):
        self.closed_code = code

    async def send_json(self, payload):
        self.sent_messages.append(payload)

    async def send_text(self, payload):
        self.sent_messages.append(json.loads(payload))

    async def receive_json(self):
        item = await self.incoming.get()
        if isinstance(item, BaseException):
            raise item
        return item


async def _wait_for(predicate, timeout=3):
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for websocket state")


@pytest.mark.asyncio
async def test_websocket_typing_hot_path_uses_bounded_constant_query_shape(db):
    user = User(
        username=f"w120ws{uuid.uuid4().hex[:10]}",
        display_name="Wave120 WS",
        user_type="human",
    )
    db.add(user)
    await db.flush()
    room = Room(name="wave120 hot path", transport="hub", created_by=user.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role="owner", invited_by=user.id))
    await db.commit()

    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    socket = QueuedSocket()
    token = create_access_token(user.id, user.user_type)
    handler = asyncio.create_task(ws_handler.handle_chat(socket, room.id, token=token))
    try:
        await _wait_for(lambda: len(socket.sent_messages) >= 2)
        statements.clear()
        await socket.incoming.put({"type": "typing"})
        await _wait_for(lambda: any(frame.get("type") == "typing" for frame in socket.sent_messages))
    finally:
        await socket.incoming.put(__import__("fastapi").WebSocketDisconnect(code=1000))
        await asyncio.wait_for(handler, 5)
        event.remove(Engine, "before_cursor_execute", capture)

    select_count = sum(1 for statement in statements if statement.lstrip().upper().startswith("SELECT"))
    assert select_count <= 3, statements

