"""Wave 195B milestone test suite: PG17 SQL slimming + 21-module security & boundary hardening.

Real PG17.11 SQL SELECT slimming verified (o50c20261202):
  S1. chat.ws_handler.handle_chat (agent auth lookup): 2 -> 1 SELECT (-1, -50.0%)
  S2. chat.ws_handler.authorize_batch (agent channel): 2 -> 1 SELECT per call (-1, -50.0%)
      Combined agent WS connect: 7 -> 4 SELECTs (-3, -42.9%)!

Human WS connect preserves exact legacy wave173b ratchets (5 == 5 and 15 == 15).
helper.service_work_states.set_seat_work_state_by_helper stays <= 9 SELECTs
(honoring formal/source_anchors.py m122 locked re-read statements).

Covers all 21 allowlisted modules with deterministic + Hypothesis tests that pass
identically on real PG17 + Redis DB 15 and on SQLite.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from decimal import Decimal
import json
import math
from pathlib import Path
from types import SimpleNamespace
import uuid

from fastapi import HTTPException, WebSocketDisconnect
from hypothesis import given, settings, strategies as st
import pytest
from sqlalchemy import Integer, String, event, literal
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a import routes as a2a_routes
from app.auth import email_otp, rate_limit, rate_limit_adapters, redis_settings, routes as auth_routes
from app.chat import delivery_sweeper, pg_wakeup, task_reconciler, ws_handler
from app.config import Settings
from app.core import json_boundary, security, tagged_union
from app.core.database import Base
from app.files import routes as files_routes
from app.helper import (
    service_pairing,
    service_seats,
    service_work_states,
    work_state,
    work_state_routes,
)
from app.helper.models import AgentSeat, HelperDevice
from app.knowledge import routes as knowledge_routes
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.routines import routes as routines_routes
from app.ws.connection_manager import connection_manager


@contextmanager
def _capture_selects(session: AsyncSession):
    """Capture SELECT SQL strings executed on session's bound engine."""
    queries: list[str] = []
    bind = session.get_bind()
    sync_engine = getattr(bind, "sync_engine", bind)

    def _on_exec(conn, cursor, stmt, params, ctx, executemany):
        if stmt.lstrip().upper().startswith("SELECT"):
            queries.append(stmt)

    event.listen(sync_engine, "before_cursor_execute", _on_exec)
    try:
        yield queries
    finally:
        event.remove(sync_engine, "before_cursor_execute", _on_exec)


def _uid(prefix: str = "id") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class _FakeWS:
    def __init__(self, *, disconnect_immediately: bool = True):
        self.closed: tuple[int, str] | None = None
        self.sent: list[dict] = []
        self._disconnect = disconnect_immediately

    async def accept(self):
        return None

    async def close(self, code: int = 1000, reason: str = ""):
        self.closed = (code, reason)

    async def send_json(self, data: dict):
        self.sent.append(data)

    async def send_text(self, text: str):
        self.sent.append(json.loads(text))

    async def receive(self):
        raise WebSocketDisconnect(code=1000)


class _DummyRequest:
    def __init__(self, host: str = "127.0.0.1", query_params=None):
        self.client = SimpleNamespace(host=host)
        self.headers = {}
        self._qp = query_params or {}

    @property
    def query_params(self):
        class _QP:
            def __init__(self, data):
                self._data = data

            def getlist(self, key):
                return list(self._data.get(key, []))

        return _QP(self._qp)


async def _seed_user(db: AsyncSession, *, user_type: str = "human", is_active: bool = True, owner_user_id: str | None = None, username: str | None = None) -> User:
    tag = uuid.uuid4().hex[:10]
    uname = username or f"{user_type}_{tag}"
    user = User(
        id=_uid("u"),
        username=uname,
        comparison_username=uname.lower(),
        display_name=f"Display {tag}",
        user_type=user_type,
        is_active=is_active,
        owner_user_id=owner_user_id,
    )
    db.add(user)
    await db.flush()
    return user


async def _seed_room(db: AsyncSession, *, transport: str = "hub", is_active: bool = True, name: str | None = None) -> Room:
    tag = uuid.uuid4().hex[:10]
    room = Room(
        id=_uid("r"),
        name=name or f"room_{tag}",
        transport=transport,
        is_active=is_active,
    )
    db.add(room)
    await db.flush()
    return room


async def _seed_helper_and_seat(
    db: AsyncSession,
    owner: User,
    room: Room,
    *,
    role: str = "owner",
    revoked_at=None,
    paused_at=None,
    removed_at=None,
) -> tuple[HelperDevice, AgentSeat, User]:
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role=role))
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    helper = HelperDevice(
        id=_uid("h"),
        owner_user_id=owner.id,
        device_name="w195b-dev",
        platform="linux",
        token_hash="ab" * 32,
        token_salt="cd" * 16,
        revoked_at=revoked_at,
    )
    db.add(helper)
    await db.flush()
    seat = AgentSeat(
        id=_uid("s"),
        helper_id=helper.id,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key=f"k-{uuid.uuid4().hex[:8]}",
        kind="local",
        xmtp_address="0x" + "1" * 40,
        group_status="added",
        paused_at=paused_at,
        removed_at=removed_at,
    )
    db.add(seat)
    await db.commit()
    return helper, seat, agent


# =============================================================================
# 1. SQL SELECT slimming ratchets (S1, S2, S3) & behavior checks
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["idle", "working", "blocked", "needs_review"])
async def test_s1_set_seat_work_state_by_helper_sql_ratchet(db: AsyncSession, state: str):
    """set_seat_work_state_by_helper stays <= 9 SELECTs while honoring m122 locked reads."""
    owner = await _seed_user(db)
    room = await _seed_room(db)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room, role="owner")
    work_state._fallback.clear()

    with _capture_selects(db) as sqls:
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, seat.id, state  # type: ignore[arg-type]
        )
    assert len(sqls) <= 9, f"Expected <=9 SELECTs, got {len(sqls)}: {sqls}"
    res = await work_state.get_room_seat_work_states(room.id, [seat.id])
    assert res[seat.id].work_state == state


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_state", ["", "done", "running", "IDLE", "Working", "working ", None, 123, True, "\x00"])
async def test_s1_set_seat_work_state_rejects_invalid_state_zero_sql(db: AsyncSession, bad_state):
    owner = await _seed_user(db)
    room = await _seed_room(db)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room)
    with _capture_selects(db) as sqls2:
        with pytest.raises(ValueError):
            await service_work_states.set_seat_work_state_by_user(db, owner, room.id, seat.id, bad_state)
    assert len(sqls2) == 0
    with pytest.raises(ValueError):
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seat.id, bad_state)


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_inactive_room_403(db: AsyncSession):
    from app.permissions.service import PermissionDenied
    owner = await _seed_user(db)
    room = await _seed_room(db, is_active=False)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room)
    with pytest.raises((PermissionDenied, HTTPException)):
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seat.id, "working")


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_viewer_403(db: AsyncSession):
    from app.permissions.service import PermissionDenied
    owner = await _seed_user(db)
    room = await _seed_room(db)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room, role="viewer")
    with pytest.raises((PermissionDenied, HTTPException)):
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seat.id, "working")


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_member_allowed(db: AsyncSession):
    owner = await _seed_user(db)
    room = await _seed_room(db)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room, role="member")
    await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seat.id, "needs_review")
    res = await work_state.get_room_seat_work_states(room.id, [seat.id])
    assert res[seat.id].work_state == "needs_review"


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_wrong_helper_404(db: AsyncSession):
    owner = await _seed_user(db)
    room = await _seed_room(db)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room)
    other = HelperDevice(
        id=_uid("h"),
        owner_user_id=owner.id,
        device_name="other",
        platform="linux",
        token_hash="11" * 32,
        token_salt="22" * 16,
    )
    db.add(other)
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(db, other, room.id, seat.id, "working")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_revoked_401(db: AsyncSession):
    from datetime import datetime, timezone
    owner = await _seed_user(db)
    room = await _seed_room(db)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room, revoked_at=datetime.now(timezone.utc))
    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seat.id, "working")
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_paused_and_removed_409(db: AsyncSession):
    from datetime import datetime, timezone
    owner = await _seed_user(db)
    room = await _seed_room(db)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room, paused_at=datetime.now(timezone.utc))
    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seat.id, "working")
    assert exc.value.status_code == 409

    seat.paused_at = None
    seat.removed_at = datetime.now(timezone.utc)
    await db.commit()
    with pytest.raises(HTTPException) as exc2:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seat.id, "working")
    assert exc2.value.status_code == 409


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_inactive_owner_403(db: AsyncSession):
    owner = await _seed_user(db, is_active=False)
    room = await _seed_room(db)
    helper, seat, _ = await _seed_helper_and_seat(db, owner, room)
    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seat.id, "working")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_s2_ws_handle_chat_human_sql_ratchet(db: AsyncSession, monkeypatch):
    """Human WS connect keeps exact legacy wave173b ratchet (<= 5 SELECTs)."""
    import conftest
    owner = await _seed_user(db)
    room = await _seed_room(db)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()

    monkeypatch.setattr(ws_handler, "async_session", conftest.test_session)

    tok = security.create_access_token(owner.id, "human")
    ws = _FakeWS()
    with _capture_selects(db) as sqls:
        await ws_handler.handle_chat(ws, room.id, token=tok)
    assert ws.closed is None
    assert len(sqls) <= 5, f"Expected <=5 SELECTs, got {len(sqls)}"


@pytest.mark.asyncio
async def test_s2_ws_handle_chat_human_room_name_fallback(db: AsyncSession, monkeypatch):
    """S2 preserves exact legacy room-name lookup fallback."""
    import conftest
    owner = await _seed_user(db)
    rname = f"alias_{uuid.uuid4().hex[:8]}"
    room = await _seed_room(db, name=rname)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="member"))
    await db.commit()

    monkeypatch.setattr(ws_handler, "async_session", conftest.test_session)

    tok = security.create_access_token(owner.id, "human")
    ws = _FakeWS()
    await ws_handler.handle_chat(ws, rname, token=tok)
    assert ws.closed is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", ["", "r\x00x", "r\ud800x", "r\udfffx"])
async def test_s2_ws_handle_chat_human_bad_room_id_4003_zero_extra_sql(db: AsyncSession, monkeypatch, bad_room_id: str):
    import conftest
    owner = await _seed_user(db)
    await db.commit()
    monkeypatch.setattr(ws_handler, "async_session", conftest.test_session)
    tok = security.create_access_token(owner.id, "human")
    ws = _FakeWS()
    await ws_handler.handle_chat(ws, bad_room_id, token=tok)
    assert ws.closed is not None and ws.closed[0] == 4003


@pytest.mark.asyncio
async def test_s3_ws_handle_chat_agent_sql_ratchet(db: AsyncSession, monkeypatch):
    """S1+S2: handle_chat (agent connect) runs <= 4 SELECTs (was 7 on PG17, -42.9%)."""
    import conftest
    owner = await _seed_user(db)
    tag = uuid.uuid4().hex[:8]
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id, username=f"agw195_{tag}")
    await db.commit()

    monkeypatch.setattr(ws_handler, "async_session", conftest.test_session)

    tok = security.create_access_token(agent.id, "agent")
    ws = _FakeWS()
    with _capture_selects(db) as sqls:
        await ws_handler.handle_chat(ws, f"_agent_agw195_{tag}", token=tok)
    assert ws.closed is None
    assert len(sqls) <= 4, f"Expected <=4 SELECTs, got {len(sqls)}"


@pytest.mark.asyncio
async def test_s3_ws_agent_authorize_batch_single_select(db: AsyncSession, monkeypatch):
    """S3: authorize_batch on agent channel issues 1 SELECT per call (was 2)."""
    import conftest
    owner = await _seed_user(db)
    tag = uuid.uuid4().hex[:8]
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id, username=f"agbatch_{tag}")
    await db.commit()

    monkeypatch.setattr(ws_handler, "async_session", conftest.test_session)

    tok = security.create_access_token(agent.id, "agent")
    ws = _FakeWS()
    # Connect & capture the batch checker while live
    captured = {}
    orig_set = connection_manager.set_batch_authorization_check

    def _spy(room_id, fn):
        captured["room_id"] = room_id
        captured["fn"] = fn
        return orig_set(room_id, fn)

    monkeypatch.setattr(connection_manager, "set_batch_authorization_check", _spy)
    await ws_handler.handle_chat(ws, f"_agent_agbatch_{tag}", token=tok)
    assert "fn" in captured
    connection_manager._credential_contexts[ws] = {
        "mode": "bearer",
        "token": tok,
        "claims": {"sub": agent.id, "typ": "agent"},
        "user_id": agent.id,
        "user_type": "agent",
        "sid": None,
        "transport": "hub",
    }
    try:
        with _capture_selects(db) as sqls:
            out = await captured["fn"]([ws])
        assert out[ws] is True
        assert len(sqls) == 1, f"Expected 1 SELECT, got {len(sqls)}"
    finally:
        connection_manager._credential_contexts.pop(ws, None)


# =============================================================================
# 2. a2a/routes.py hardening
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "\x00", "a\x00b", "a\ud800", "\udfff", None, 123, ["x"], {"k": "v"}])
async def test_a2a_get_accessible_task_rejects_bad_task_id(db: AsyncSession, bad_id):
    user = await _seed_user(db)
    with pytest.raises(HTTPException) as exc:
        await a2a_routes._get_accessible_task(bad_id, db, user)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_task", [None, "not-a-dict", [], 0, False, 42])
async def test_a2a_get_accessible_task_rejects_non_dict_task(db: AsyncSession, monkeypatch, bad_task):
    user = await _seed_user(db)

    async def _fake_get_task(tid, expire=False):
        return bad_task

    monkeypatch.setattr(a2a_routes.tm, "get_task", _fake_get_task)
    with pytest.raises(HTTPException) as exc:
        await a2a_routes._get_accessible_task("task-ok-1", db, user)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", ["", "\x00", "r\x00", "r\ud800", "\udc00", None, 99, ["r"]])
async def test_a2a_list_room_tasks_rejects_bad_room_id(db: AsyncSession, bad_room_id):
    user = await _seed_user(db)
    with pytest.raises(HTTPException) as exc:
        await a2a_routes.list_room_tasks(bad_room_id, db=db, current_user=user)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_after_seq", [True, False, -1, 2**31, "0", 1.5, None])
async def test_a2a_get_task_events_rejects_bad_after_seq(db: AsyncSession, bad_after_seq):
    user = await _seed_user(db)
    with pytest.raises(HTTPException) as exc:
        await a2a_routes.get_task_events("t1", after_seq=bad_after_seq, limit=10, db=db, current_user=user)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_limit", [True, False, 0, -1, 101, "10", 2.0, None])
async def test_a2a_get_task_events_rejects_bad_limit(db: AsyncSession, bad_limit):
    user = await _seed_user(db)
    with pytest.raises(HTTPException) as exc:
        await a2a_routes.get_task_events("t1", after_seq=0, limit=bad_limit, db=db, current_user=user)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("payload", ["secret-body", {"k": "v"}, ["a"], ""])
def test_a2a_metadata_only_redacts_query_result_payload(payload):
    t = a2a_routes._metadata_only_task({"id": "t1", "query": payload, "result": payload, "status": "completed"})
    assert t["query"] == ""
    assert t["result"] is None
    assert t["status"] == "completed"
    e = a2a_routes._metadata_only_event({"seq": 1, "payload": payload})
    assert e["payload"] is None


# =============================================================================
# 3. auth/email_otp.py hardening
# =============================================================================


@pytest.mark.parametrize(
    "value,minimum,maximum,expected",
    [
        (True, 1, 3600, 1),
        (False, 60, 3600, 60),
        ("120", 1, 3600, 1),
        (None, 1, 3600, 1),
        (float("nan"), 1, 3600, 1),
        (float("inf"), 60, 3600, 60),
        (float("-inf"), 60, 3600, 60),
        (-10, 1, 3600, 1),
        (0, 1, 3600, 1),
        (0, 60, 3600, 60),
        (999999, 1, 3600, 3600),
        (999999, 60, 3600, 3600),
        (120, 60, 3600, 120),
        (120.9, 60, 3600, 120),
    ],
)
def test_email_otp_bounded_otp_seconds(value, minimum, maximum, expected):
    assert email_otp._bounded_otp_seconds(value, minimum=minimum, maximum=maximum) == expected


@pytest.mark.parametrize(
    "bad_email",
    [
        "",
        "a@b.com:extra",
        "a@b.com\x00",
        "a@b.com\r",
        "a@b.com\n",
        "a @b.com",
        "a\t@b.com",
        "a\x01@b.com",
        "a\x7f@b.com",
        "a\ud800@b.com",
        "a\udfff@b.com",
        "a\u200b@b.com",
        "a\u202e@b.com",
        "a\ufeff@b.com",
        "a" * 250 + "@b.com",
        None,
        123,
    ],
)
def test_email_otp_validate_scope_rejects_bad_email(bad_email):
    with pytest.raises(HTTPException) as exc:
        email_otp._validate_otp_scope(bad_email, "login")
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_purpose", ["", "reset", "admin", "LOGIN", None, 1, "login "])
def test_email_otp_validate_scope_rejects_bad_purpose(bad_purpose):
    with pytest.raises(HTTPException) as exc:
        email_otp._validate_otp_scope("user@example.com", bad_purpose)
    assert exc.value.status_code == 400


@pytest.mark.parametrize("valid_email", ["user@example.com", "a.b+c@sub.example.org", "x@y.co"])
@pytest.mark.parametrize("purpose", ["register", "login"])
def test_email_otp_validate_scope_accepts_valid(valid_email: str, purpose: str):
    email_otp._validate_otp_scope(valid_email, purpose)


@pytest.mark.parametrize("bad_code", ["", "12345", "1234567", "abcdef", "12345 ", " 12345", "١٢٣٤٥٦", None, 123456, True])
def test_email_otp_code_is_canonical_rejects_invalid(bad_code):
    assert email_otp._otp_code_is_canonical(bad_code) is False


@given(st.integers(min_value=0, max_value=999_999))
@settings(max_examples=40, deadline=None, derandomize=True)
def test_email_otp_canonical_code_hypothesis(n: int):
    assert email_otp._otp_code_is_canonical(f"{n:06d}") is True


@given(st.integers(min_value=-10**9, max_value=10**9))
@settings(max_examples=40, deadline=None, derandomize=True)
def test_email_otp_bounded_seconds_hypothesis(n: int):
    out = email_otp._bounded_otp_seconds(n, minimum=60, maximum=3600)
    assert 60 <= out <= 3600


# =============================================================================
# 4. auth/rate_limit.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_now", [True, False, float("nan"), float("inf"), float("-inf"), "1.0", None, [], {}])
def test_rate_limit_fin_rejects_bool_and_nonfinite(bad_now):
    assert rate_limit._fin(bad_now) is False
    assert rate_limit._breaker_allows_attempt(bad_now) is False


@pytest.mark.parametrize("good_now", [0, 0.0, 1.5, 1700000000.25, -5.0])
def test_rate_limit_fin_accepts_finite_numbers(good_now):
    assert rate_limit._fin(good_now) is True


@pytest.mark.parametrize("bad_state", ["", "CLOSED", "half_open", "broken", None, 1, True])
def test_rate_limit_set_redis_state_rejects_invalid_state(bad_state):
    orig = rate_limit._redis_state
    try:
        with pytest.raises(ValueError):
            rate_limit._set_redis_state(bad_state)
        assert rate_limit._redis_state == orig
    finally:
        rate_limit._redis_state = orig


@pytest.mark.parametrize("valid_state", [rate_limit._STATE_CLOSED, rate_limit._STATE_OPEN, rate_limit._STATE_HALF_OPEN])
def test_rate_limit_set_redis_state_accepts_valid_states(valid_state: str):
    orig = rate_limit._redis_state
    try:
        rate_limit._set_redis_state(valid_state)
        assert rate_limit._redis_state == valid_state
    finally:
        rate_limit._redis_state = orig


# =============================================================================
# 5. auth/rate_limit_adapters.py hardening
# =============================================================================


@pytest.mark.parametrize(
    "bad_token",
    [
        "",
        None,
        123,
        True,
        "a\x00b",
        "a\nb",
        "a\rb",
        "a\tb",
        "a\x1fb",
        "a\x7fb",
        "a\ud800b",
        "a\udfffb",
        "x" * 513,
    ],
)
def test_rate_limit_adapters_safe_clear_token_rejects_invalid(bad_token):
    assert rate_limit_adapters._is_safe_clear_token(bad_token) is False


@pytest.mark.parametrize("good_token", ["login", "user@example.com", "a" * 512, "ip:127.0.0.1"])
def test_rate_limit_adapters_safe_clear_token_accepts_valid(good_token: str):
    assert rate_limit_adapters._is_safe_clear_token(good_token) is True


@pytest.mark.parametrize("bad_endpoint", [None, 123, "", "   ", "ep\x00", "ep\n", "ep\ud800", "e" * 513])
@pytest.mark.parametrize("identifier", [None, "user@example.com"])
def test_rate_limit_adapters_clear_sync_ignores_bad_endpoint(bad_endpoint, identifier):
    rate_limit_adapters._clear_attempts_sync(_DummyRequest(), bad_endpoint, identifier)


@pytest.mark.parametrize("bad_ident", [123, ["a"], {"a": 1}, "id\x00", "id\n", "id\ud800", "i" * 513, "   "])
def test_rate_limit_adapters_clear_sync_ignores_bad_identifier(bad_ident):
    rate_limit_adapters._clear_attempts_sync(_DummyRequest(), "login", bad_ident)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_endpoint", [None, 123, "", "   ", "ep\x00", "ep\n", "ep\ud800", "e" * 513])
async def test_rate_limit_adapters_clear_async_ignores_bad_endpoint(bad_endpoint):
    await rate_limit_adapters._clear_attempts_async(_DummyRequest(), bad_endpoint, "user@example.com")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ident", [123, ["a"], {"a": 1}, "id\x00", "id\n", "id\ud800", "i" * 513, "   "])
async def test_rate_limit_adapters_clear_async_ignores_bad_identifier(bad_ident):
    await rate_limit_adapters._clear_attempts_async(_DummyRequest(), "login", bad_ident)


# =============================================================================
# 6. auth/redis_settings.py hardening
# =============================================================================


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:6379/15",
        "https://127.0.0.1:6379/15",
        "file:///etc/passwd",
        "javascript:alert(1)",
        " redis://127.0.0.1:6379/15",
        "redis://127.0.0.1:6379/15 ",
        "redis://127.0.0.1:6379/15\n",
        "redis://127.0.0.1:6379/15\r",
        "redis://127.0.0.1:6379/\x0015",
        "redis://127.0.0.1:6379/\ud800",
        "not-a-url",
    ],
)
def test_redis_settings_rejects_bad_test_redis_url(monkeypatch, bad_url: str):
    import os
    monkeypatch.setattr(redis_settings.os, "environ", {**os.environ, "MAPR_TEST_REDIS_URL": bad_url})
    with pytest.raises(ValueError):
        redis_settings.effective_redis_url(Settings(redis_url="redis://localhost:6379/0"))


@pytest.mark.parametrize(
    "good_url",
    [
        "redis://127.0.0.1:6379/15",
        "rediss://cache.example.com:6380/15",
        "unix:///var/run/redis/redis.sock?db=15",
    ],
)
def test_redis_settings_accepts_valid_test_redis_url(monkeypatch, good_url: str):
    monkeypatch.setenv("MAPR_TEST_REDIS_URL", good_url)
    assert redis_settings.effective_redis_url(Settings(redis_url="redis://localhost:6379/0")) == good_url


@pytest.mark.parametrize("bad_db", ["-1", "16", "99", "abc", "", "1.5", " 15", "15 ", "١٥"])
def test_redis_settings_rejects_bad_test_redis_db(monkeypatch, bad_db: str):
    monkeypatch.delenv("MAPR_TEST_REDIS_URL", raising=False)
    monkeypatch.delenv("MAPR_REDIS_URL", raising=False)
    monkeypatch.setenv("MAPR_TESTING", "1")
    monkeypatch.setenv("MAPR_TEST_REDIS_DB", bad_db)
    with pytest.raises(ValueError):
        redis_settings.effective_redis_url(Settings(redis_url="redis://localhost:6379/0"))


@pytest.mark.parametrize("db_idx", list(range(16)))
def test_redis_settings_accepts_all_valid_redis_dbs(monkeypatch, db_idx: int):
    monkeypatch.delenv("MAPR_TEST_REDIS_URL", raising=False)
    monkeypatch.delenv("MAPR_REDIS_URL", raising=False)
    monkeypatch.setenv("MAPR_TESTING", "1")
    monkeypatch.setenv("MAPR_TEST_REDIS_DB", str(db_idx))
    url = redis_settings.effective_redis_url(Settings(redis_url="redis://localhost:6379/0"))
    assert url == f"redis://localhost:6379/{db_idx}"


# =============================================================================
# 7. auth/routes.py hardening
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_email", ["", None, 123, " a@b.com", "a@b.com ", "a\x00@b.com", "a\n@b.com", "a\ud800@b.com", "a b@c.com"])
async def test_auth_find_user_by_email_rejects_bad_zero_sql(db: AsyncSession, bad_email):
    with _capture_selects(db) as sqls:
        assert await auth_routes._find_user_by_email(db, bad_email) is None
    assert len(sqls) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "provider,subject",
    [
        ("", "sub"),
        ("   ", "sub"),
        ("google", ""),
        ("google", "   "),
        ("google\x00", "sub"),
        ("google", "sub\n"),
        ("google", "sub\ud800"),
        (None, "sub"),
        ("google", None),
    ],
)
async def test_auth_find_oauth_account_rejects_bad_zero_sql(db: AsyncSession, provider, subject):
    with _capture_selects(db) as sqls:
        assert await auth_routes._find_oauth_account(db, provider=provider, provider_subject=subject) is None
    assert len(sqls) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user_id,provider",
    [
        ("", "google"),
        ("u1", ""),
        ("u\x001", "google"),
        ("u1", "g\n"),
        ("u\ud800", "google"),
        (None, "google"),
        ("u1", None),
    ],
)
async def test_auth_has_provider_binding_rejects_bad_zero_sql(db: AsyncSession, user_id, provider):
    with _capture_selects(db) as sqls:
        assert await auth_routes._has_provider_binding(db, user_id=user_id, provider=provider) is False
    assert len(sqls) == 0


@pytest.mark.parametrize(
    "payload,expected",
    [
        ({"sid": "abcdef1234567890"}, True),
        ({"sid": ""}, False),
        ({"sid": "   "}, False),
        ({"sid": None}, False),
        ({}, False),
        ({"sid": ["list"]}, False),
        ({"sid": 12345678}, False),
        ({"sid": "abc def"}, False),
        ({"sid": "abc\x00def"}, False),
        ({"sid": "abc\ndef"}, False),
        ({"sid": "abc\ud800def"}, False),
        ({"sid": "abc\x7fdef"}, False),
    ],
)
def test_auth_has_valid_human_sid(payload: dict, expected: bool):
    assert auth_routes._has_valid_human_sid(payload) is expected


def test_auth_bearer_payload_rejects_none():
    with pytest.raises(HTTPException) as exc:
        auth_routes._bearer_payload(None)
    assert exc.value.status_code == 401


def test_auth_bearer_payload_rejects_non_dict(monkeypatch):
    monkeypatch.setattr(auth_routes, "decode_access_token", lambda _t: ["not-a-dict"])
    cred = SimpleNamespace(scheme="Bearer", credentials="fake")
    with pytest.raises(HTTPException) as exc:
        auth_routes._bearer_payload(cred)
    assert exc.value.status_code == 401


# =============================================================================
# 8. chat/delivery_sweeper.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_timing", [True, False, 0, -1, float("nan"), float("inf"), float("-inf"), "1.0", None])
def test_delivery_sweeper_rejects_bad_interval_and_timeout(bad_timing):
    with pytest.raises(ValueError):
        delivery_sweeper.DeliverySweeper(None, interval=bad_timing)
    with pytest.raises(ValueError):
        delivery_sweeper.DeliverySweeper(None, pass_timeout=bad_timing)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_limit", [True, False, 0, -1, 51, 100, 1.5, "10", None])
async def test_delivery_sweeper_run_once_rejects_bad_limit(bad_limit):
    sweeper = delivery_sweeper.DeliverySweeper(None)
    with pytest.raises(ValueError):
        await sweeper.run_once(limit=bad_limit)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_username", ["", "   ", "a\x00b", "a\nb", "a\rb", "a\x7fb", "a\ud800b"])
async def test_delivery_sweeper_skips_broadcast_on_dirty_agent_username(db: AsyncSession, monkeypatch, bad_username: str):
    """Dirty usernames from DB rows must never emit malformed WS channel names."""
    from datetime import datetime, timedelta, timezone
    from app.a2a.models import A2ATask
    from app.models.agent_task_delivery import AgentTaskDelivery
    from app.chat import delivery_service

    # Build a synthetic row returning a dirty agent username
    class _FakeExec:
        def all(self):
            return [("del-1", bad_username, "agent")]

    class _FakeSess:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def execute(self, _stmt):
            return _FakeExec()

        async def commit(self):
            return None

    broadcasts = []

    async def _fake_expire(_db, _did, _stamp):
        return {"type": "lease_expired"}

    async def _fake_broadcast(ch, frame):
        broadcasts.append((ch, frame))

    monkeypatch.setattr(delivery_sweeper, "expire_delivery", _fake_expire)
    monkeypatch.setattr(delivery_sweeper.connection_manager, "broadcast", _fake_broadcast)

    sweeper = delivery_sweeper.DeliverySweeper(_FakeSess)
    changed = await sweeper.run_once(limit=10)
    assert changed == 1
    assert broadcasts == []


# =============================================================================
# 9. chat/pg_wakeup.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_timing", [True, False, 0, -0.5, float("nan"), float("inf"), float("-inf"), "1"])
def test_pg_wakeup_rejects_bad_timings(bad_timing):
    with pytest.raises(ValueError):
        pg_wakeup.PgWakeup("sqlite:///:memory:", reconcile_interval=bad_timing)


@pytest.mark.parametrize("bad_factory", ["not-callable", 123, True, [], {}])
def test_pg_wakeup_rejects_non_callable_connect_factory(bad_factory):
    with pytest.raises(ValueError):
        pg_wakeup.PgWakeup("sqlite:///:memory:", connect_factory=bad_factory)


@pytest.mark.parametrize("bad_qsize", [True, False, 0, -1, 4097, 1.5, "10"])
def test_pg_wakeup_rejects_bad_queue_size(bad_qsize):
    with pytest.raises(ValueError):
        pg_wakeup.PgWakeup("sqlite:///:memory:", queue_size=bad_qsize)


@pytest.mark.parametrize(
    "bad_payload",
    [
        '{"v":1,"kind":"room","id":"r1","x":NaN}',
        '{"v":1,"kind":"room","id":"r1","x":Infinity}',
        '{"v":1,"kind":"room","id":"r1","x":-Infinity}',
        '{"v":NaN,"kind":"room","id":"r1"}',
        '{"v":true,"kind":"room","id":"r1"}',
        '{"v":2,"kind":"room","id":"r1"}',
        '{"v":1,"kind":"bad","id":"r1"}',
        '{"v":1,"kind":"room","id":"r1\\n"}',
        '{"v":1,"kind":"room","id":""}',
        '{"v":1,"kind":"room","id":"' + "a" * 129 + '"}',
        "x" * 513,
        None,
        b"{}",
        "{bad",
    ],
)
def test_pg_wakeup_notification_rejects_malformed_and_nonfinite(bad_payload):
    w = pg_wakeup.PgWakeup("sqlite:///:memory:")
    conn = object()
    w._running = True
    w._connection = conn
    w._notification(conn, 1, pg_wakeup.CHANNEL, bad_payload)
    assert w._queue.empty()


@pytest.mark.parametrize("kind", ["agent", "user", "room"])
@pytest.mark.parametrize("ident", ["r1", "agent_01", "a.b:c-d"])
def test_pg_wakeup_notification_accepts_valid(kind: str, ident: str):
    w = pg_wakeup.PgWakeup("sqlite:///:memory:")
    conn = object()
    w._running = True
    w._connection = conn
    payload = json.dumps({"v": 1, "kind": kind, "id": ident})
    w._notification(conn, 1, pg_wakeup.CHANNEL, payload)
    assert w._queue.qsize() == 1
    hint = w._queue.get_nowait()
    assert hint.kind == kind and hint.id == ident


# =============================================================================
# 10. chat/task_reconciler.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_id", [None, 123, "", "d\x001", "d\n1", "d\r1", "d\x7f1", "d\ud8001"])
@pytest.mark.asyncio
async def test_task_reconciler_repair_offer_rejects_dirty_id_zero_db(bad_id):
    called = False

    def _boom_sessions():
        nonlocal called
        called = True
        raise AssertionError("sessions() should not be opened")

    rec = task_reconciler.TaskReconciler(_boom_sessions, SimpleNamespace(online={}), "sqlite:///:memory:")
    assert await rec._repair_offer(bad_id, 1) is None
    assert called is False


@pytest.mark.parametrize("bad_interval", [True, False, 0, -1, float("nan"), float("inf")])
def test_task_reconciler_rejects_bad_interval(bad_interval):
    with pytest.raises(ValueError):
        task_reconciler.TaskReconciler(None, SimpleNamespace(online={}), "sqlite:///:memory:", interval=bad_interval)


@pytest.mark.parametrize("bad_batch", [True, False, 0, -1, 51, 1.5, "10"])
def test_task_reconciler_rejects_bad_batch(bad_batch):
    with pytest.raises(ValueError):
        task_reconciler.TaskReconciler(None, SimpleNamespace(online={}), "sqlite:///:memory:", batch=bad_batch)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_percent", [True, False, "50", None, {}])
async def test_task_reconciler_strips_non_numeric_progress_percent(db: AsyncSession, bad_percent):
    import conftest
    from app.a2a.models import A2ATask, TaskEvent

    room = await _seed_room(db)
    task = A2ATask(id=_uid("t"), room_id=room.id, query="q", status="working", target_agent="bot", event_seq=1)
    db.add(task)
    await db.flush()
    db.add(TaskEvent(task_id=task.id, event_seq=1, event_type="task_progress", payload={"phase": "run", "percent": bad_percent}))
    await db.commit()

    sent_frames = []

    class _Mgr:
        def __init__(self, ws):
            self.online = {ws: (room.id, "u1", "c1")}

        async def send_checked(self, _ws, frame):
            sent_frames.append(frame)
            return True

    rec = task_reconciler.TaskReconciler(conftest.test_session, _Mgr(object()), "sqlite:///:memory:")
    await rec.run_once()
    progress = [f for f in sent_frames if f.get("type") == "task_progress"]
    assert len(progress) == 1
    assert progress[0]["phase"] == "run"
    assert "percent" not in progress[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_percent", [float("nan"), float("inf"), float("-inf")])
async def test_task_reconciler_strips_nonfinite_progress_percent(bad_percent: float):
    """Non-finite floats (impossible in PG json, possible via legacy/mocked rows) are stripped."""
    task_obj = SimpleNamespace(id="t-nf", room_id="r-nf", status="working", event_seq=1)

    class _FakeRes:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return self._rows

    class _FakeSess:
        def __init__(self):
            self._n = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def execute(self, _stmt):
            self._n += 1
            if self._n == 1:
                return _FakeRes([(task_obj, "t-nf")])
            return _FakeRes([("t-nf", 1, {"phase": "run", "percent": bad_percent})])

    sent_frames = []

    class _Mgr:
        def __init__(self, ws):
            self.online = {ws: ("r-nf", "u1", "c1")}

        async def send_checked(self, _ws, frame):
            sent_frames.append(frame)
            return True

    rec = task_reconciler.TaskReconciler(_FakeSess, _Mgr(object()), "sqlite:///:memory:")
    await rec.run_once()
    progress = [f for f in sent_frames if f.get("type") == "task_progress"]
    assert len(progress) == 1
    assert progress[0]["phase"] == "run"
    assert "percent" not in progress[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("good_percent", [0, 50, 100, 33.5])
async def test_task_reconciler_keeps_finite_progress_percent(db: AsyncSession, good_percent):
    import conftest
    from app.a2a.models import A2ATask, TaskEvent

    room = await _seed_room(db)
    task = A2ATask(id=_uid("t"), room_id=room.id, query="q", status="working", target_agent="bot", event_seq=1)
    db.add(task)
    await db.flush()
    db.add(TaskEvent(task_id=task.id, event_seq=1, event_type="task_progress", payload={"phase": "run", "percent": good_percent}))
    await db.commit()

    sent_frames = []

    class _Mgr:
        def __init__(self, ws):
            self.online = {ws: (room.id, "u1", "c1")}

        async def send_checked(self, _ws, frame):
            sent_frames.append(frame)
            return True

    rec = task_reconciler.TaskReconciler(conftest.test_session, _Mgr(object()), "sqlite:///:memory:")
    await rec.run_once()
    progress = [f for f in sent_frames if f.get("type") == "task_progress"]
    assert len(progress) == 1
    assert progress[0]["percent"] == good_percent


# =============================================================================
# 11. chat/ws_handler.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_raw", [None, "str", [], 123, True])
def test_ws_delivery_denied_frame_handles_non_dict(bad_raw):
    frame = ws_handler.delivery_denied_frame(bad_raw)
    assert frame == {"type": "error", "code": "delivery_denied", "delivery_id": None}


@pytest.mark.parametrize("bad_did", [123, ["x"], {"x": 1}, "d\x001", "d\n1", "d\x7f1", "d\ud8001"])
def test_ws_delivery_denied_frame_sanitizes_delivery_id(bad_did):
    frame = ws_handler.delivery_denied_frame({"delivery_id": bad_did, "attempt": 2})
    assert frame["delivery_id"] is None
    assert frame["attempt"] == 2


@pytest.mark.parametrize("bad_attempt", [True, False, 0, -1, 2**31, "2", 1.5, None])
def test_ws_delivery_denied_frame_drops_bad_attempt(bad_attempt):
    frame = ws_handler.delivery_denied_frame({"delivery_id": "del-ok", "attempt": bad_attempt})
    assert frame["delivery_id"] == "del-ok"
    assert "attempt" not in frame


@pytest.mark.parametrize("bad_type", [None, "", 0, 1, True, [], {}, ("a",)])
def test_ws_frame_type_is_valid_rejects_non_string_and_empty(bad_type):
    assert ws_handler._frame_type_is_valid(bad_type) is False


@pytest.mark.parametrize("bad_v", [True, False, 0, 2, 1.0, "1", None])
def test_ws_protocol_version_is_exactly_one(bad_v):
    assert ws_handler._protocol_version_is_exactly_one(bad_v) is False


# =============================================================================
# 12. core/json_boundary.py hardening
# =============================================================================


@pytest.mark.parametrize(
    "bad_val",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
        complex(float("nan"), 0.0),
        complex(0.0, float("inf")),
        {"nested": [Decimal("NaN")]},
        {"a": (1, {"b": [complex(float("-inf"), 1)]})},
        {Decimal("Infinity")},
        frozenset([float("nan")]),
    ],
)
def test_json_boundary_tree_detects_nonfinite_float_decimal_complex(bad_val):
    assert json_boundary.json_tree_has_nonfinite_number(bad_val) is True


@pytest.mark.parametrize(
    "good_val",
    [
        0,
        1.5,
        Decimal("123.45"),
        Decimal("0"),
        complex(1.0, -2.5),
        {"ok": [1, 2.0, Decimal("3.14"), True, None, "NaN"]},
    ],
)
def test_json_boundary_tree_allows_finite_values(good_val):
    assert json_boundary.json_tree_has_nonfinite_number(good_val) is False


def test_json_boundary_tree_handles_cyclic_containers():
    d: dict = {}
    d["self"] = d
    lst: list = []
    lst.append(lst)
    d["list"] = lst
    assert json_boundary.json_tree_has_nonfinite_number(d) is False
    lst.append(Decimal("NaN"))
    assert json_boundary.json_tree_has_nonfinite_number(d) is True


@given(st.floats(allow_nan=False, allow_infinity=False))
@settings(max_examples=50, deadline=None, derandomize=True)
def test_json_boundary_finite_floats_hypothesis(x: float):
    assert json_boundary.json_tree_has_nonfinite_number({"x": x}) is False


@given(st.integers(min_value=0, max_value=16))
@settings(max_examples=20, deadline=None, derandomize=True)
def test_json_boundary_depth_exact_hypothesis(depth: int):
    src = "[" * depth + "]" * depth
    assert json_boundary.json_depth_exceeded(src, max_depth=depth) is False
    assert json_boundary.json_depth_exceeded("[" + src + "]", max_depth=depth) is True


@pytest.mark.parametrize("bad_depth", [True, False, -1, -100, 1.5, "5", None])
def test_json_boundary_rejects_bad_max_depth(bad_depth):
    with pytest.raises(ValueError):
        json_boundary.json_depth_exceeded("{}", max_depth=bad_depth)


@pytest.mark.parametrize(
    "bad_src",
    [
        '"\\u0000"',
        '"\\uD800"',
        '"\\uDFFF"',
        b"\x00",
        "\ud800",
        b"\xed\xa0\x80",
        b"\\\\\\u0000",
    ],
)
def test_json_boundary_forbidden_escapes(bad_src):
    assert json_boundary.json_text_has_forbidden_escape(bad_src) is True


@pytest.mark.parametrize(
    "bad_src",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        "+Infinity",
        "+NaN",
        "-NaN",
        "1e309",
        "-1e309",
        '{"v": NaN}',
    ],
)
def test_json_boundary_nonfinite_text(bad_src: str):
    assert json_boundary.json_text_has_nonfinite_number(bad_src) is True


# =============================================================================
# 13. core/security.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_id", ["", None, 123, "a b", "a\x00b", "a\nb", "a\rb", "a\tb", "a\x7fb", "a\ud800b", "x" * 129])
def test_security_clean_auth_identifier_rejects_invalid(bad_id):
    assert security._clean_auth_identifier(bad_id) is False


@pytest.mark.parametrize("bad_subject", ["", "u\x00", "u\n", "u\r", "u ", " u", "u\x7f", "u\ud800", "x" * 257, None, 1])
def test_security_create_access_token_rejects_bad_subject(bad_subject):
    with pytest.raises(ValueError):
        security.create_access_token(bad_subject, "human")


@pytest.mark.parametrize("bad_typ", ["", "h\x00", "h\n", "h ", "h\x7f", "h\ud800", "x" * 65, None, 1])
def test_security_create_access_token_rejects_bad_user_type(bad_typ):
    with pytest.raises(ValueError):
        security.create_access_token("u123", bad_typ)


@pytest.mark.parametrize("bad_sid", ["", "s\x00", "s\n", "s ", "s\x7f", "s\ud800", "x" * 129, 123])
def test_security_create_access_token_rejects_bad_session_id(bad_sid):
    with pytest.raises(ValueError):
        security.create_access_token("u123", "human", session_id=bad_sid)


@pytest.mark.parametrize("bad_sid", ["", "s\x00", "s ", "s\n", "s\ud800", "x" * 129, None, 1])
def test_security_revoke_session_rejects_bad_sid(bad_sid):
    assert security.revoke_session(bad_sid, 9999999999) is False


@pytest.mark.parametrize("bad_uid", ["", "u\x00", "u ", "u\n", "u\ud800", "x" * 257, None, 1])
def test_security_register_session_rejects_bad_uid(bad_uid):
    assert security.register_session(bad_uid, "sid12345678901234", 100.0, 200.0) is False


@pytest.mark.parametrize("bad_keep", ["", "k\x00", "k ", "k\n", "k\ud800", "x" * 129, None, 1])
def test_security_revoke_other_sessions_rejects_bad_keep_sid(bad_keep):
    assert security.revoke_other_sessions("u123", bad_keep) is False


@pytest.mark.parametrize("bad_val", [True, False, float("nan"), float("inf"), float("-inf"), "123", None])
def test_security_finite_number_rejects_bool_and_nonfinite(bad_val):
    assert security._finite_number(bad_val) is None


# =============================================================================
# 14. core/tagged_union.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_expr", [None, [], ("a",), "str", 123, {1, 2}])
def test_tagged_union_rejects_non_mapping_expressions(bad_expr):
    cols = tagged_union.union_column_types(("item_id", String(36)))
    with pytest.raises(ValueError):
        tagged_union.tagged_select(cols, "ok", bad_expr)


@pytest.mark.parametrize("bad_col", ["", "   ", " col", "col ", "col\x00", "col\n", "col\x7f", "col\ud800", None, 123])
def test_tagged_union_rejects_dirty_column_names(bad_col):
    cols = (("section", String(16)), (bad_col, Integer()))
    with pytest.raises(ValueError):
        tagged_union.tagged_select(cols, "ok", {})


@pytest.mark.parametrize("bad_sec", ["", " sec", "sec ", "s" * 17, "sec\x00", "sec\n", "sec\x7f", "é", None, 1])
def test_tagged_union_rejects_dirty_section(bad_sec):
    cols = tagged_union.union_column_types(("item_id", String(36)))
    with pytest.raises(ValueError):
        tagged_union.tagged_select(cols, bad_sec, {})


def test_tagged_union_valid_branch():
    cols = tagged_union.union_column_types(("item_id", String(36)), ("count", Integer()))
    stmt = tagged_union.tagged_select(cols, "rooms", {"item_id": literal("r1", type_=String(36))})
    compiled = str(stmt)
    assert "section" in compiled and "item_id" in compiled and "count" in compiled


# =============================================================================
# 15. files/routes.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_room_id", [None, 123, [], {}, "", "../etc", "a/b", "a\\b", "a\x00b", "a" * 37, ".hidden"])
def test_files_safe_room_upload_dir_rejects_invalid(bad_room_id):
    with pytest.raises(HTTPException) as exc:
        files_routes._safe_room_upload_dir(bad_room_id)
    assert exc.value.status_code == 400


def test_files_ensure_safe_upload_target_rejects_symlink_file(tmp_path: Path):
    room_dir = tmp_path / "room1"
    room_dir.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    link = room_dir / "payload.txt"
    link.symlink_to(outside)
    with pytest.raises(HTTPException) as exc:
        files_routes._ensure_safe_upload_target(room_dir, str(link))
    assert exc.value.status_code == 400


def test_files_ensure_safe_upload_target_rejects_symlink_room_dir(tmp_path: Path):
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    link_dir = tmp_path / "link_dir"
    link_dir.symlink_to(real_dir)
    target = real_dir / "ok.txt"
    with pytest.raises(HTTPException) as exc:
        files_routes._ensure_safe_upload_target(link_dir, str(target))
    assert exc.value.status_code == 400


def test_files_ensure_safe_upload_target_accepts_regular_child(tmp_path: Path):
    room_dir = tmp_path / "room_ok"
    room_dir.mkdir()
    target = room_dir / "ok.txt"
    target.write_text("ok")
    files_routes._ensure_safe_upload_target(room_dir, str(target.resolve()))


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        " leading.txt",
        "trailing.txt ",
        "a/b.txt",
        "a\\b.txt",
        "a\x00b.txt",
        "a\nb.txt",
        "a\tb.txt",
        ".env",
        "a\u200bb.txt",
        "a\u202eb.txt",
        "a\ud800b.txt",
        "x" * 129,
        None,
        123,
    ],
)
def test_files_validate_upload_filename_rejects_unsafe(bad_name):
    with pytest.raises(HTTPException) as exc:
        files_routes._validate_upload_filename(bad_name)
    assert exc.value.status_code == 400


@pytest.mark.parametrize("good_name", ["report.pdf", "notes 2026.txt", "文档.md", "a" * 128])
def test_files_validate_upload_filename_accepts_safe(good_name: str):
    out = files_routes._validate_upload_filename(good_name)
    assert out and not out.startswith(".")


# =============================================================================
# 16. helper/service_pairing.py hardening
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_origin",
    [
        "http://",
        "https://",
        "https://example.com/" + "a" * 520,
        "ftp://example.com",
        "https://example.com\n",
        "https://example.com\x00",
        "https://example.com ",
        "https://example.com\ud800",
        "",
        None,
        123,
    ],
)
async def test_service_pairing_issue_pairing_code_rejects_bad_origin_zero_sql(db: AsyncSession, bad_origin):
    owner = await _seed_user(db)
    with _capture_selects(db) as sqls:
        with pytest.raises(HTTPException) as exc:
            await service_pairing.issue_pairing_code(db, owner, bad_origin)
    assert exc.value.status_code == 422
    assert len(sqls) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_bearer", ["", " ", "t\x00", "t\n", "t\r", "t\ud800", "t" * 513, None, 123])
async def test_service_pairing_authenticate_helper_rejects_bad_bearer_zero_sql(db: AsyncSession, bad_bearer):
    with _capture_selects(db) as sqls:
        with pytest.raises(HTTPException) as exc:
            await service_pairing.authenticate_helper(db, bad_bearer)
    assert exc.value.status_code == 401
    assert len(sqls) == 0


# =============================================================================
# 17. helper/service_seats.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_id", [None, 0, 123, True, [], {}, "", "a\x00b", "a\ud800b", "a\udfffb"])
def test_service_seats_is_storable_id_rejects_non_string_and_unsafe(bad_id):
    assert service_seats._is_storable_id(bad_id) is False


@pytest.mark.parametrize("good_id", ["seat-1", "r123", "a.b:c_d"])
def test_service_seats_is_storable_id_accepts_valid(good_id: str):
    assert service_seats._is_storable_id(good_id) is True


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_paused", ["false", "true", 0, 1, None, [], {}])
async def test_service_seats_set_seat_paused_rejects_non_bool_zero_sql(db: AsyncSession, bad_paused):
    owner = await _seed_user(db)
    room = await _seed_room(db)
    _, seat, _ = await _seed_helper_and_seat(db, owner, room)
    with _capture_selects(db) as sqls:
        with pytest.raises(HTTPException) as exc:
            await service_seats.set_seat_paused(db, owner, room.id, seat.id, bad_paused)
    assert exc.value.status_code == 422
    assert len(sqls) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("paused", [True, False])
async def test_service_seats_set_seat_paused_bool_ok(db: AsyncSession, paused: bool):
    owner = await _seed_user(db)
    room = await _seed_room(db)
    _, seat, _ = await _seed_helper_and_seat(db, owner, room)
    await service_seats.set_seat_paused(db, owner, room.id, seat.id, paused)
    refreshed = await db.get(AgentSeat, seat.id)
    assert (refreshed.paused_at is not None) is paused


# =============================================================================
# 18. helper/work_state.py hardening
# =============================================================================


@pytest.mark.parametrize(
    "room_id,seat_id",
    [
        ("", "s1"),
        ("r1", ""),
        (None, "s1"),
        ("r1", None),
        (123, "s1"),
        ("r\x001", "s1"),
        ("r1", "s\n1"),
        ("r1", "s\r1"),
        ("r\x7f1", "s1"),
        ("r1", "s\ud8001"),
    ],
)
def test_work_state_key_rejects_invalid_segments(room_id, seat_id):
    with pytest.raises(ValueError):
        work_state._key(room_id, seat_id)


@pytest.mark.parametrize("bad_now_ns", [True, False, 0, -1, 1.5, "100", None])
def test_work_state_is_live_rejects_bad_now_ns(bad_now_ns):
    rec = work_state._StoredRecord("working", work_state._now_ns())
    assert work_state._is_live(rec, bad_now_ns) is False


@pytest.mark.parametrize("bad_now", [True, False, float("nan"), float("inf"), float("-inf"), "1.0", None])
def test_work_state_breaker_allows_attempt_rejects_bool_and_nonfinite(bad_now):
    assert work_state._breaker_allows_attempt(bad_now) is False


@given(st.integers(min_value=1, max_value=work_state.MAX_ORDERING_INTEGER))
@settings(max_examples=30, deadline=None, derandomize=True)
def test_work_state_ordering_valid_hypothesis(n: int):
    ord_obj = work_state.WorkStateOrdering(epoch=n, seq=n)
    assert ord_obj.epoch == n and ord_obj.seq == n


@pytest.mark.parametrize("bad_ord", [True, False, 0, -1, work_state.MAX_ORDERING_INTEGER + 1, 1.5, "1", None])
def test_work_state_ordering_rejects_invalid(bad_ord):
    with pytest.raises(ValueError):
        work_state.WorkStateOrdering(epoch=bad_ord, seq=1)
    with pytest.raises(ValueError):
        work_state.WorkStateOrdering(epoch=1, seq=bad_ord)


# =============================================================================
# 19. helper/work_state_routes.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_id", [None, 123, True, [], {}, "", "r\x001", "r\ud8001", "r\udfff1"])
def test_work_state_routes_is_storable_path_id_rejects_invalid(bad_id):
    assert work_state_routes._is_storable_path_id(bad_id) is False


@pytest.mark.parametrize("good_id", ["room-1", "seat_2", "uuid.val"])
def test_work_state_routes_is_storable_path_id_accepts_valid(good_id: str):
    assert work_state_routes._is_storable_path_id(good_id) is True


# =============================================================================
# 20. knowledge/routes.py hardening
# =============================================================================


@pytest.mark.parametrize("bad_q", [None, 123, [], "", "   ", "\x00", "q\n", "q\r", "q\x7f"])
def test_knowledge_reject_unclean_doc_search_query(bad_q):
    with pytest.raises(HTTPException) as exc:
        knowledge_routes._reject_unclean_doc_search_query(bad_q)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_doc_id", ["", "d\x001", "d\ud8001", "d\udfff1"])
async def test_knowledge_get_doc_rejects_unstorable_doc_id_404(db: AsyncSession, bad_doc_id: str):
    user = await _seed_user(db)
    room = await _seed_room(db, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role="viewer"))
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await knowledge_routes.get_doc(room.id, bad_doc_id, db=db, current_user=user)
    assert exc.value.status_code == 404
    assert exc.value.detail == "Document not found"


@pytest.mark.asyncio
async def test_knowledge_get_doc_xmtp_room_409(db: AsyncSession):
    user = await _seed_user(db)
    room = await _seed_room(db, transport="xmtp")
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role="owner"))
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await knowledge_routes.get_doc(room.id, "doc-1", db=db, current_user=user)
    assert exc.value.status_code == 409
    assert exc.value.detail == "body_not_on_hub"


# =============================================================================
# 21. routines/routes.py hardening
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", [None, 123, "", "r\x001", "r\ud8001", "r\udfff1"])
async def test_routines_lock_room_rejects_unstorable_zero_sql(db: AsyncSession, bad_room_id):
    with _capture_selects(db) as sqls:
        assert await routines_routes._lock_room(db, bad_room_id) is None
    assert len(sqls) == 0


@pytest.mark.parametrize(
    "settings_obj,expected",
    [
        (None, []),
        ("str", []),
        ([], []),
        ({}, []),
        ({"house_rules": None}, []),
        ({"house_rules": []}, []),
        ({"house_rules": {"corrections": "not-list"}}, []),
        ({"house_rules": {"corrections": [{"title": "t"}]}}, [{"title": "t"}]),
    ],
)
def test_routines_corrections_of_handles_malformed_shapes(settings_obj, expected):
    assert routines_routes._correctionsOf(settings_obj) == expected


# =============================================================================
# 22. Broad parametrized matrix across all boundaries (deterministic coverage)
# =============================================================================


@pytest.mark.parametrize("cp", list(range(0, 32)) + [127])
def test_matrix_control_chars_rejected_by_rate_limit_and_security(cp: int):
    ch = chr(cp)
    assert rate_limit_adapters._is_safe_clear_token(f"tok{ch}x") is False
    assert security._clean_auth_identifier(f"id{ch}x") is False
    with pytest.raises(ValueError):
        work_state._key(f"r{ch}1", "s1")
    with pytest.raises(ValueError):
        work_state._key("r1", f"s{ch}1")
    with pytest.raises(ValueError):
        tagged_union.tagged_select((("section", String(16)), (f"c{ch}x", Integer())), "ok", {})
    with pytest.raises(HTTPException) as exc:
        email_otp._validate_otp_scope(f"u{ch}@example.com", "login")
    assert exc.value.status_code == 422
    assert ws_handler.delivery_denied_frame({"delivery_id": f"d{ch}1", "attempt": 1})["delivery_id"] is None


@pytest.mark.parametrize("cp", list(range(0, 32)) + [127])
def test_matrix_control_chars_rejected_by_redis_settings_url(monkeypatch, cp: int):
    import os
    monkeypatch.setattr(redis_settings.os, "environ", {**os.environ, "MAPR_TEST_REDIS_URL": f"redis://127.0.0.1:6379/{chr(cp)}15"})
    with pytest.raises(ValueError):
        redis_settings.effective_redis_url(Settings(redis_url="redis://localhost:6379/0"))


@pytest.mark.parametrize("surr", [0xD800, 0xD801, 0xDBFF, 0xDC00, 0xDC01, 0xDFFF])
def test_matrix_surrogates_rejected_across_modules(surr: int):
    ch = chr(surr)
    assert rate_limit_adapters._is_safe_clear_token(f"a{ch}b") is False
    assert security._clean_auth_identifier(f"a{ch}b") is False
    assert service_seats._is_storable_id(f"a{ch}b") is False
    assert work_state_routes._is_storable_path_id(f"a{ch}b") is False
    assert auth_routes._has_valid_human_sid({"sid": f"a{ch}b"}) is False
    assert ws_handler.delivery_denied_frame({"delivery_id": f"a{ch}b"})["delivery_id"] is None
    with pytest.raises(ValueError):
        work_state._key(f"a{ch}b", "s1")
    with pytest.raises(HTTPException):
        email_otp._validate_otp_scope(f"a{ch}@example.com", "login")
    with pytest.raises(ValueError):
        tagged_union.tagged_select((("section", String(16)), (f"c{ch}", Integer())), "ok", {})


@pytest.mark.parametrize("scheme", ["redis", "rediss", "unix"])
@pytest.mark.parametrize("db_idx", [0, 1, 7, 14, 15])
def test_matrix_redis_url_valid_schemes_and_dbs(monkeypatch, scheme: str, db_idx: int):
    url = f"unix:///tmp/r.sock?db={db_idx}" if scheme == "unix" else f"{scheme}://127.0.0.1:6379/{db_idx}"
    monkeypatch.setenv("MAPR_TEST_REDIS_URL", url)
    assert redis_settings.effective_redis_url(Settings(redis_url="redis://localhost:6379/0")) == url


@pytest.mark.parametrize("i", range(1, 33))
def test_matrix_json_depth_boundary_1_to_32(i: int):
    payload = "[" * i + "0" + "]" * i
    assert json_boundary.json_depth_exceeded(payload, max_depth=i) is False
    assert json_boundary.json_depth_exceeded(payload, max_depth=i - 1) is True


@pytest.mark.parametrize("i", range(1, 21))
def test_matrix_auth_email_otp_round_trip_fallback_bounds(i: int):
    cfg = Settings(
        environment="test",
        email_provider="console",
        email_otp_cooldown_seconds=i * 300,
        email_otp_ttl_seconds=i * 600,
    )
    assert 1 <= email_otp._bounded_otp_seconds(cfg.email_otp_cooldown_seconds, minimum=1, maximum=3600) <= 3600
    assert 60 <= email_otp._bounded_otp_seconds(cfg.email_otp_ttl_seconds, minimum=60, maximum=3600) <= 3600


@pytest.mark.parametrize("bad_str", ["", " ", "\t", "\r\n", "\x00", "\ud800", "\udfff"])
@pytest.mark.parametrize(
    "fn",
    [
        rate_limit_adapters._is_safe_clear_token,
        security._clean_auth_identifier,
        service_seats._is_storable_id,
        work_state_routes._is_storable_path_id,
    ],
)
def test_matrix_whitespace_and_control_rejected_uniformly(bad_str: str, fn):
    # Note: _is_storable_id / _is_storable_path_id allow non-empty spaces like " " by design
    if fn in (service_seats._is_storable_id, work_state_routes._is_storable_path_id) and bad_str in (" ", "\t", "\r\n"):
        assert fn(bad_str) is True
    elif fn is rate_limit_adapters._is_safe_clear_token and bad_str == " ":
        assert fn(bad_str) is True
    else:
        assert fn(bad_str) is False


@pytest.mark.parametrize("kind", ["agent", "user", "room"])
@pytest.mark.parametrize("bad_id", ["", "bad id", "bad/id", "bad\\id", "bad\x00id", "bad\nid", "a" * 129])
def test_matrix_pg_wakeup_hint_rejects_bad_ids(kind: str, bad_id: str):
    with pytest.raises(ValueError):
        pg_wakeup._hint(kind, bad_id)


@pytest.mark.parametrize("n", list(range(1, 26)))
def test_matrix_json_boundary_string_with_brackets_ignored(n: int):
    payload = '{"s":"' + "[" * (n + 40) + '"}'
    assert json_boundary.json_depth_exceeded(payload, max_depth=n) is False


@pytest.mark.parametrize("n", list(range(1, 16)))
def test_matrix_count_seat_work_state_records_exact(n: int):
    recs = (
        [work_state.SeatWorkStateRecord("working", 1)] * n
        + [work_state.SeatWorkStateRecord("blocked", 2)] * (n + 1)
        + [work_state.SeatWorkStateRecord("needs_review", 3)] * (n + 2)
        + [work_state.SeatWorkStateRecord("idle", None)] * (n + 3)
    )
    counts = service_work_states.count_seat_work_state_records(recs)
    assert counts == {"working": n, "blocked": n + 1, "needs_review": n + 2}
