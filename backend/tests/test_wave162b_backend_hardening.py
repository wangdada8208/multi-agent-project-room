"""Wave 162B regression/property gates for helper and WebSocket boundaries.

The tests in this file intentionally pin behavior that failed on the pre-fix
implementation: revoked-helper heartbeat freshness, in-flight websocket sends
after disconnect, invalid non-finite outbound JSON, and hot-path SQL shapes.
They run against the same real PostgreSQL + Redis harness as CI.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import secrets
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import Engine, event, text
from starlette.websockets import WebSocketDisconnect

from conftest import engine as test_engine, test_session

import app.helper.service as helper_service
from app.chat.ws_handler import handle_chat
from app.core.security import create_access_token
from app.helper.models import AgentSeat, HelperDevice
from app.helper.service import get_seat
from app.helper.service_work_states import seat_work_state_summary
from app.helper import work_state as work_state_store
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import ConnectionManager, connection_manager
from app.ws.connection_manager import _encode_payload


pytestmark = [
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 162B gates require real PostgreSQL",
    ),
]

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=24,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


@contextmanager
def capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


async def _wait_for(predicate, timeout: float = 2.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for asynchronous state")


def _selects(statements: list[str]) -> list[str]:
    return [statement for statement in statements if statement.lstrip().upper().startswith("SELECT")]


def _user(label: str, *, user_type: str = "human", owner_user_id: str | None = None) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w162-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"wave162 {label}",
        user_type=user_type,
        owner_user_id=owner_user_id,
    )


async def _seed_room(db, label: str) -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave162 {label}",
        transport="hub",
        created_by=owner.id,
        is_active=True,
        settings_json={},
        settings_version=0,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return SimpleNamespace(owner=owner, room=room)


def _helper_row(owner: User, label: str) -> tuple[HelperDevice, str]:
    helper_secret = secrets.token_urlsafe(18)
    helper_salt = secrets.token_hex(16)
    helper_id = str(uuid.uuid4())
    helper_token = f"mhp_{helper_id}.{helper_secret}"
    helper = HelperDevice(
        id=helper_id,
        owner_user_id=owner.id,
        device_name=f"wave162-{label}"[:64],
        platform="linux",
        token_hash=hashlib.sha256((helper_salt + ":" + helper_token).encode()).hexdigest(),
        token_salt=helper_salt,
        last_seen_at=datetime.now(timezone.utc),
    )
    return helper, helper_token


async def _seed_helper_seat(db, fixture: SimpleNamespace, label: str) -> SimpleNamespace:
    helper, helper_token = _helper_row(fixture.owner, label)
    agent = _user(f"{label}-agent", user_type="agent", owner_user_id=fixture.owner.id)
    db.add_all([helper, agent])
    await db.flush()
    seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=helper.id,
        agent_user_id=agent.id,
        room_id=fixture.room.id,
        agent_key=f"w162-{label}"[:64],
        kind="codex",
        xmtp_address="0x" + (uuid.uuid4().hex * 2)[:40],
        group_status="added",
        source="helper",
    )
    db.add(seat)
    await db.commit()
    return SimpleNamespace(helper=helper, helper_token=helper_token, agent=agent, seat=seat)


class MemorySocket:
    def __init__(self) -> None:
        self.sent_texts: list[str] = []
        self.sent: list[dict] = []
        self.closed_codes: list[int] = []

    async def accept(self) -> None:
        return None

    async def send_text(self, text: str) -> None:
        self.sent_texts.append(text)
        self.sent.append(json.loads(text))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_codes.append(code)


class QueuedWebSocket(MemorySocket):
    def __init__(self) -> None:
        super().__init__()
        self.incoming: asyncio.Queue[object] = asyncio.Queue()

    async def receive_json(self):
        item = await self.incoming.get()
        if isinstance(item, BaseException):
            raise item
        return item


# ---------------------------------------------------------------------------
# Helper revocation freshness
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_wave162b_heartbeat_reloads_revocation_after_authentication(client, db, monkeypatch):
    """A revocation committed after token authentication must shape this heartbeat."""
    fixture = await _seed_room(db, "heartbeat-race")
    seat_fixture = await _seed_helper_seat(db, fixture, "heartbeat-race")
    original_authenticate = helper_service.authenticate_helper

    async def authenticate_then_revoke(db_session, bearer_token: str, *, allow_revoked: bool = False):
        helper = await original_authenticate(db_session, bearer_token, allow_revoked=allow_revoked)
        async with test_session() as revoke_db:
            await helper_service.revoke_helper(revoke_db, fixture.owner.id, helper.id)
        return helper

    monkeypatch.setattr(helper_service, "authenticate_helper", authenticate_then_revoke)
    response = await client.post(
        "/api/v1/helpers/me/heartbeat",
        headers={"Authorization": f"Bearer {seat_fixture.helper_token}"},
        json={"agents": [], "seats": [{"seat_id": seat_fixture.seat.id, "status": "running"}]},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["revoked"] is True
    assert seat_fixture.seat.id in body["seats_to_stop"]
    assert body["rooms"] == []


@pytest.mark.asyncio
async def test_wave162b_heartbeat_waits_for_revocation_row_lock(client, db):
    """PostgreSQL proves the heartbeat linearizes behind an in-flight revocation write."""
    fixture = await _seed_room(db, "heartbeat-lock")
    seat_fixture = await _seed_helper_seat(db, fixture, "heartbeat-lock")
    lock_session = test_session()
    task = None
    try:
        await lock_session.begin()
        locked = await lock_session.get(HelperDevice, seat_fixture.helper.id, with_for_update=True)
        assert locked is not None
        locked.revoked_at = datetime.now(timezone.utc)
        await lock_session.flush()

        async def start_request():
            return await client.post(
                "/api/v1/helpers/me/heartbeat",
                headers={"Authorization": f"Bearer {seat_fixture.helper_token}"},
                json={"agents": [], "seats": []},
            )

        task = asyncio.create_task(start_request())
        observed_wait = False
        for _ in range(150):
            if task.done():
                response = task.result()
                raise AssertionError(
                    f"heartbeat completed on stale pre-revocation state: HTTP {response.status_code} {response.text}"
                )
            waiting = await lock_session.scalar(text("SELECT count(*) FROM pg_locks WHERE NOT granted"))
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError("heartbeat did not wait for the helper revocation row lock")
        await lock_session.commit()
        response = await asyncio.wait_for(task, 4)
    finally:
        if lock_session.in_transaction():
            await lock_session.rollback()
        await lock_session.close()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    assert response.status_code == 200, response.text
    assert response.json()["revoked"] is True
    assert response.json()["rooms"] == []


# ---------------------------------------------------------------------------
# WebSocket lifecycle and outbound JSON boundaries
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@hypothesis_settings(**HYP)
@given(
    path=st.sampled_from(["broadcast", "send_checked"]),
    yields=st.integers(min_value=1, max_value=3),
)
async def test_wave162b_property_inflight_send_never_uses_removed_socket(path: str, yields: int):
    """Authorization may yield; membership must be re-checked before bytes are written."""
    manager = ConnectionManager()
    room_id = f"w162-race-{uuid.uuid4().hex[:8]}"
    websocket = MemorySocket()
    await manager.connect(room_id, websocket)
    manager.register(websocket, room_id, "user-a", "connection-a")
    entered = asyncio.Event()

    async def pause_then_allow():
        entered.set()
        for _ in range(yields):
            await asyncio.sleep(0)
        return True

    async def pause_then_allow_batch(targets):
        entered.set()
        for _ in range(yields):
            await asyncio.sleep(0)
        return {target: True for target in targets}

    if path == "broadcast":
        manager.set_batch_authorization_check(room_id, pause_then_allow_batch)
        pending = asyncio.create_task(manager.broadcast(room_id, {"type": "system", "content": "race probe"}))
    else:
        manager.set_authorization_check(websocket, pause_then_allow, {"user_id": "user-a"})
        pending = asyncio.create_task(manager.send_checked(websocket, {"type": "system", "content": "race probe"}))

    await asyncio.wait_for(entered.wait(), 1)
    manager.disconnect(room_id, websocket)
    result = await asyncio.wait_for(pending, 1)

    assert websocket.sent == []
    if path == "send_checked":
        assert result is False


@hypothesis_settings(**HYP)
@given(number=st.floats(allow_nan=True, allow_infinity=True))
def test_wave162b_property_outbound_frames_reject_exactly_nonfinite_numbers(number: float):
    payload = {"type": "system", "nested": [{"score": number}]}
    try:
        encoded = _encode_payload(payload)
    except ValueError:
        assert not math.isfinite(number)
    else:
        assert math.isfinite(number)
        assert json.loads(encoded) == payload


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
async def test_wave162b_broadcast_never_writes_python_nonfinite_json(bad: float):
    manager = ConnectionManager()
    room_id = f"w162-nan-{uuid.uuid4().hex[:8]}"
    websocket = MemorySocket()
    await manager.connect(room_id, websocket)
    manager.register(websocket, room_id, "user-a", "connection-a")

    await manager.broadcast(room_id, {"type": "system", "content": "bounded", "score": bad})

    assert websocket.sent == []
    assert websocket.closed_codes == [1011]


# ---------------------------------------------------------------------------
# Real PostgreSQL SQL-count ratchets
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_wave162b_helper_get_seat_uses_one_joined_read(db):
    fixture = await _seed_room(db, "seat-status-sql")
    seat_fixture = await _seed_helper_seat(db, fixture, "seat-status-sql")

    async with test_session() as probe:
        helper = await probe.get(HelperDevice, seat_fixture.helper.id)
        with capture_sql() as statements:
            grant = await get_seat(probe, helper, seat_fixture.seat.id)

    assert grant.group_status == "added"
    relevant = [
        statement for statement in _selects(statements)
        if "agent_seats" in statement.lower() or "\nfrom rooms" in statement.lower() or "from rooms" in statement.lower()
    ]
    assert len(relevant) == 1, relevant


@pytest.mark.asyncio
async def test_wave162b_work_state_summary_uses_one_joined_read(db):
    fixture = await _seed_room(db, "summary-sql")
    seat_fixture = await _seed_helper_seat(db, fixture, "summary-sql")
    await work_state_store.set_seat_work_state(fixture.room.id, seat_fixture.seat.id, "working")

    async with test_session() as probe:
        owner = await probe.get(User, fixture.owner.id)
        with capture_sql() as statements:
            summary = await seat_work_state_summary(probe, owner)

    assert summary.working == 1
    relevant = [
        statement for statement in _selects(statements)
        if "agent_seats" in statement.lower()
        or "room_permissions" in statement.lower()
        or "from rooms" in statement.lower()
    ]
    assert len(relevant) == 1, relevant


@pytest.mark.asyncio
async def test_wave162b_ws_batch_permission_validation_uses_one_read(db):
    fixture = await _seed_room(db, "ws-authz-sql")
    token = create_access_token(fixture.owner.id, fixture.owner.user_type)
    websocket = QueuedWebSocket()
    handler = asyncio.create_task(handle_chat(websocket, fixture.room.id, token=token))
    try:
        await _wait_for(lambda: any(frame.get("type") == "system" for frame in websocket.sent))
        with capture_sql() as statements:
            await connection_manager.broadcast(fixture.room.id, {"type": "system", "content": "wave162 sql probe"})
        await _wait_for(lambda: any(frame.get("content") == "wave162 sql probe" for frame in websocket.sent))
    finally:
        websocket.incoming.put_nowait(WebSocketDisconnect(code=1000))
        try:
            await asyncio.wait_for(handler, 2)
        except (asyncio.TimeoutError, WebSocketDisconnect):
            pass

    selects = _selects(statements)
    assert len(selects) == 1, selects
    assert "room_permissions" in selects[0].lower()
    assert "users" in selects[0].lower()
    assert "rooms" in selects[0].lower()
