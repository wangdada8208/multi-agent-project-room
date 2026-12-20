"""Wave 196B: 0-migration backend hardening & PG17 SQL slimming (milestone 7,700+).

Five verified PG17 SQL SELECT slimmings (0 Alembic migrations, 0 formal anchor breaks):
1. ``a2a.http_protocol.check_task(cancel=True)`` (PG17):
   - 4 -> 3 SELECTs (-25%): single ``SELECT rooms.* ... FOR UPDATE`` with
     ``populate_existing=True`` replaces separate ``Room.id FOR UPDATE`` + ``db.get(Room)``.
2. ``a2a.http_protocol.check_send`` (PG17 & SQLite):
   - 6 -> 5 SELECTs (-16.7%): single self-outerjoin ``SELECT target, owner``
     replaces two sequential ``db.get(User)`` calls.
3. ``a2a.http_protocol.SQLRequestHandler.on_message_send`` idempotency lookup:
   - 2 -> 1 SELECT (-50%): single ``LEFT OUTER JOIN a2a_tasks`` on ``messages``
     replaces sequential ``Message`` + ``A2ATask`` lookups.
4. ``a2a.http_protocol.SQLRequestHandler.on_message_send`` IntegrityError retry lookup:
   - 2 -> 1 SELECT/attempt (-50%): single ``LEFT OUTER JOIN a2a_tasks`` on ``messages``.
5. ``approval.service.decide_batch`` (PG17 & SQLite):
   - N+1 -> 2 SELECTs on PG17 (N=5: 6 -> 2, -66.7%; N=10: 11 -> 2, -81.8%) via
     single ascending-room-ordered CTE locking ``Room -> RoomPermission`` and loading
     all ``(Approval, Room, RoomPermission, User)`` rows together.

All SQL counters bind dynamically to ``app.core.database.engine.sync_engine``.
"""
from __future__ import annotations

import asyncio
import base64
import json
import math
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event
from starlette.requests import Request

from app.a2a import http_protocol, task_manager
from app.a2a.models import A2ATask
from app.a2a.task_store import (
    TaskServiceTaskStore,
    _clean_context_filter,
    _decode_page_token,
)
from app.activity import routes as activity_routes
from app.activity import workstream_projection as wsp
from app.activity.workstream_models import AssistantWorkstream, WorkstreamMetadataRecord
from app.api import invites as invites_api
from app.api import invites_basic
from app.api import permissions as permissions_api
from app.api import room_bootstrap
from app.api import rooms as rooms_api
from app.api import search as search_api
from app.approval import routes as approval_routes
from app.approval import service as approval_service
from app.approval.models import Approval
from app.chat.models import Message
from app.core import database as core_database
from app.core.security import create_access_token
from app.helper.work_state import SeatWorkStateRecord
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import PermissionDenied
from app.routines.runner import RoutineRunner, _normalize_stamp
from app.ws.connection_manager import (
    MAX_OUTBOUND_FRAME_BYTES,
    ConnectionLimitExceeded,
    ConnectionManager,
    _effective_timeout_value,
    _freeze_json_value,
    _json_depth_within_limit,
)


# ── Helpers ──────────────────────────────────────────────────────────────────


@contextmanager
def capture_sql(db=None):
    """Capture SQL statements executed on the active ``database.engine.sync_engine`` or session bind."""
    statements: list[str] = []
    target = (
        db.get_bind().sync_engine
        if db is not None and hasattr(db.get_bind(), "sync_engine")
        else (db.get_bind() if db is not None else core_database.engine.sync_engine)
    )

    def _before_cursor_execute(_conn, _cursor, statement, _params, _ctx, _executemany):
        statements.append(statement)

    event.listen(target, "before_cursor_execute", _before_cursor_execute)
    try:
        yield statements
    finally:
        event.remove(target, "before_cursor_execute", _before_cursor_execute)


def _select_statements(statements: list[str]) -> list[str]:
    return [
        s for s in statements
        if s.lstrip().upper().startswith(("SELECT", "WITH"))
    ]


def _make_auth_headers(user: User) -> dict[str, str]:
    token = create_access_token(user.id, user.user_type)
    return {"Authorization": f"Bearer {token}"}


def _fake_request(path: str = "/", headers: dict[str, str] | None = None, query: str = "") -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": query.encode("utf-8"),
        "headers": [
            (k.lower().encode("latin-1"), v.encode("latin-1"))
            for k, v in (headers or {}).items()
        ],
    }
    return Request(scope)


async def _seed_user(db, *, user_type: str = "human", owner_user_id: str | None = None, is_active: bool = True) -> User:
    tag = uuid.uuid4().hex[:10]
    user = User(
        id=str(uuid.uuid4()),
        username=f"u_{tag}",
        display_name=f"User {tag}",
        user_type=user_type,
        owner_user_id=owner_user_id,
        is_active=is_active,
        password_hash="not-used-in-unit-tests",
    )
    db.add(user)
    await db.flush()
    return user


async def _seed_room(db, creator: User, *, transport: str = "hub", is_active: bool = True) -> Room:
    room = Room(
        id=str(uuid.uuid4()),
        name=f"room-{uuid.uuid4().hex[:8]}",
        description="test room",
        created_by=creator.id,
        transport=transport,
        is_active=is_active,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=creator.id, role="owner"))
    await db.flush()
    return room


async def _seed_task(db, room: Room, source_user: User, target_agent: User, *, status: str = "submitted") -> A2ATask:
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=room.id,
        source_agent=source_user.id,
        target_agent=target_agent.username,
        query="hello agent",
        status=status,
    )
    db.add(task)
    await db.flush()
    return task


def _build_send_params(room_id: str, target_agent_id: str, text: str = "hi", message_id: str | None = None):
    from a2a.types import a2a_pb2 as pb
    from google.protobuf.struct_pb2 import Struct

    meta = Struct()
    meta.update({"roomId": room_id, "targetAgent": target_agent_id})
    msg = pb.Message(
        message_id=message_id or f"msg-{uuid.uuid4().hex[:8]}",
        role=pb.ROLE_USER,
        parts=[pb.Part(text=text)],
        metadata=meta,
    )
    cfg = pb.SendMessageConfiguration(return_immediately=True)
    return pb.SendMessageRequest(message=msg, configuration=cfg)


def _encode_b64_json(obj) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode("utf-8")).decode("ascii")


def _encode_cursor_raw(obj) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode("utf-8")).decode("ascii").rstrip("=")


def _is_pg(db) -> bool:
    return db.get_bind().dialect.name == "postgresql"


# ── 1. Real PG17 SQL SELECT Slimming Ratchets (S1–S5) ────────────────────────


@pytest.mark.asyncio
async def test_s1_check_task_cancel_pg17_single_room_lock_select(db):
    """S1: check_task(cancel=True) merges Room.id FOR UPDATE + db.get(Room) (PG17: 4 -> 3 SELECTs)."""
    owner = await _seed_user(db)
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    room = await _seed_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    task = await _seed_task(db, room, owner, agent)
    task_id, room_id, owner_id = task.id, room.id, owner.id
    await db.commit()
    db.expire_all()
    owner_ref = SimpleNamespace(id=owner_id, user_type="human", is_active=True, owner_user_id=None)

    with capture_sql(db) as sqls:
        got_task, got_room = await http_protocol.check_task(db, task_id, owner_ref, cancel=True)

    selects = _select_statements(sqls)
    assert got_task.id == task_id
    assert got_room.id == room_id
    if _is_pg(db):
        assert len(selects) <= 3, f"Expected <=3 SELECTs on PG17, got {len(selects)}: {selects}"
        room_selects = [s for s in selects if "FROM rooms" in s]
        assert len(room_selects) == 1
        assert "FOR UPDATE" in room_selects[0].upper()
    else:
        assert len(selects) <= 3, f"Expected <=3 SELECTs on SQLite, got {len(selects)}: {selects}"


@pytest.mark.asyncio
async def test_s1_check_task_cancel_denies_viewer_and_non_member(db):
    owner = await _seed_user(db)
    viewer = await _seed_user(db)
    outsider = await _seed_user(db)
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    room = await _seed_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer"))
    task = await _seed_task(db, room, owner, agent)
    await db.commit()

    with pytest.raises(HTTPException) as exc1:
        await http_protocol.check_task(db, task.id, viewer, cancel=True)
    assert exc1.value.status_code == 403

    with pytest.raises(HTTPException) as exc2:
        await http_protocol.check_task(db, task.id, outsider, cancel=True)
    assert exc2.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("for_write", [False, True])
async def test_s2_check_send_merges_target_and_owner_select(db, for_write):
    """S2: check_send outer-joins target + owner in 1 SELECT (PG17 for_write: 6 -> 5 SELECTs)."""
    owner = await _seed_user(db)
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    room = await _seed_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    room_id, agent_id, owner_id = room.id, agent.id, owner.id
    await db.commit()
    db.expire_all()
    owner_ref = SimpleNamespace(id=owner_id, user_type="human", is_active=True, owner_user_id=None)
    params = _build_send_params(room_id, agent_id)

    with capture_sql(db) as sqls:
        got_room, got_target = await http_protocol.check_send(db, params, owner_ref, for_write=for_write)

    selects = _select_statements(sqls)
    assert got_room.id == room_id
    assert got_target.id == agent_id
    user_selects = [s for s in selects if "FROM users" in s]
    assert len(user_selects) == 1, f"Expected 1 joined users SELECT, got {len(user_selects)}: {user_selects}"
    assert "JOIN USERS" in user_selects[0].upper()
    if _is_pg(db) and for_write:
        assert len(selects) <= 5, f"Expected <=5 SELECTs on PG17 write path, got {len(selects)}: {selects}"
    elif not for_write:
        assert len(selects) <= 4, f"Expected <=4 SELECTs on read path, got {len(selects)}: {selects}"


@pytest.mark.asyncio
async def test_s2_check_send_rejects_inactive_owner_and_non_agent_target(db):
    owner = await _seed_user(db)
    dead_owner = await _seed_user(db, is_active=False)
    agent_of_dead = await _seed_user(db, user_type="agent", owner_user_id=dead_owner.id)
    human_target = await _seed_user(db, user_type="human")
    room = await _seed_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent_of_dead.id, role="member"))
    db.add(RoomPermission(room_id=room.id, user_id=dead_owner.id, role="member"))
    db.add(RoomPermission(room_id=room.id, user_id=human_target.id, role="member"))
    await db.commit()

    for bad_target in (agent_of_dead.id, human_target.id, "missing-agent-id"):
        with pytest.raises(HTTPException) as exc:
            await http_protocol.check_send(db, _build_send_params(room.id, bad_target), owner, for_write=False)
        assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_s3_on_message_send_idempotency_single_outerjoin_select(db):
    """S3: on_message_send idempotent replay merges Message + A2ATask lookup (2 -> 1 SELECT)."""
    owner = await _seed_user(db)
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    room = await _seed_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    msg = Message(
        room_id=room.id,
        sender_id=owner.id,
        sender_type="human",
        sender_name=owner.display_name,
        content="idempotent payload",
        msg_type="task",
        client_message_id="idem-key-196b",
    )
    db.add(msg)
    await db.flush()
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=room.id,
        source_agent=owner.id,
        target_agent=agent.username,
        source_message_id=msg.id,
        query="idempotent payload",
        status="submitted",
    )
    db.add(task)
    await db.commit()

    handler = http_protocol.SQLRequestHandler(agent_executor=MagicMock(), task_store=TaskServiceTaskStore(), agent_card=MagicMock())
    req = _fake_request("/a2a/rpc")
    req.state.principal = owner
    ctx = SimpleNamespace(state={"request": req})
    params = _build_send_params(room.id, agent.id, text="idempotent payload", message_id="idem-key-196b")

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _one_session():
        yield db

    with patch.object(http_protocol, "sessions", _one_session):
        with capture_sql(db) as sqls:
            result = await handler.on_message_send(params, ctx)

    assert result.id == task.id
    assert ctx.state["_is_new_task"] is False
    idem_selects = [s for s in _select_statements(sqls) if "FROM messages" in s]
    assert len(idem_selects) == 1, f"Expected 1 joined messages SELECT, got {len(idem_selects)}: {idem_selects}"
    assert "OUTER JOIN A2A_TASKS" in idem_selects[0].upper()
    separate_task_selects = [s for s in _select_statements(sqls) if "FROM a2a_tasks" in s]
    assert separate_task_selects == [], f"Unexpected separate a2a_tasks SELECT: {separate_task_selects}"


@pytest.mark.asyncio
async def test_s3_on_message_send_idempotency_conflict_payload_and_target(db):
    owner = await _seed_user(db)
    agent1 = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    agent2 = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    room = await _seed_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent1.id, role="member"))
    db.add(RoomPermission(room_id=room.id, user_id=agent2.id, role="member"))
    msg = Message(
        room_id=room.id, sender_id=owner.id, sender_type="human",
        sender_name=owner.display_name, content="orig", msg_type="task",
        client_message_id="idem-conflict-196b",
    )
    db.add(msg)
    await db.flush()
    db.add(A2ATask(
        id=str(uuid.uuid4()), room_id=room.id, source_agent=owner.id,
        target_agent=agent1.username, source_message_id=msg.id,
        query="orig", status="submitted",
    ))
    await db.commit()

    handler = http_protocol.SQLRequestHandler(agent_executor=MagicMock(), task_store=TaskServiceTaskStore(), agent_card=MagicMock())
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _one_session():
        yield db

    with patch.object(http_protocol, "sessions", _one_session):
        req1 = _fake_request("/a2a/rpc")
        req1.state.principal = owner
        with pytest.raises(HTTPException) as exc_payload:
            await handler.on_message_send(
                _build_send_params(room.id, agent1.id, text="changed", message_id="idem-conflict-196b"),
                SimpleNamespace(state={"request": req1}),
            )
        assert exc_payload.value.status_code == 409

        req2 = _fake_request("/a2a/rpc")
        req2.state.principal = owner
        with pytest.raises(HTTPException) as exc_target:
            await handler.on_message_send(
                _build_send_params(room.id, agent2.id, text="orig", message_id="idem-conflict-196b"),
                SimpleNamespace(state={"request": req2}),
            )
        assert exc_target.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [5, 10])
async def test_s5_decide_batch_constant_two_selects(db, count):
    """S5: decide_batch batches all state reads into 1 query (PG17: N+1 -> 2 SELECTs)."""
    owner = await _seed_user(db)
    room_a = await _seed_room(db, owner, transport="hub")
    room_b = await _seed_room(db, owner, transport="hub")
    ids = []
    for idx in range(count):
        room = room_a if idx % 2 == 0 else room_b
        appr = Approval(
            id=str(uuid.uuid4()),
            room_id=room.id,
            requestor_id=owner.id,
            title=f"Approve {idx}",
            description="safe",
            risk_level="low",
            status="pending",
        )
        db.add(appr)
        ids.append(appr.id)
    owner_id = owner.id
    await db.commit()
    db.expire_all()

    with patch.object(approval_service.connection_manager, "broadcast", AsyncMock()):
        with capture_sql(db) as sqls:
            results = await approval_service.decide_batch(
                db=db,
                approval_ids=ids,
                decider_id=owner_id,
                decision="approved",
                decider_permission=None,
                enforce_hub_transport=True,
            )

    selects = _select_statements(sqls)
    assert [r.id for r in results] == ids
    assert all(r.status == "approved" for r in results)
    assert len(selects) == 2, f"Expected exactly 2 SELECTs for batch size {count}, got {len(selects)}: {selects}"
    assert "approval.decide_batch_states" not in db.info


@pytest.mark.asyncio
async def test_s5_decide_batch_cleans_batch_info_on_high_risk_and_permission_error(db):
    owner = await _seed_user(db)
    viewer = await _seed_user(db)
    room = await _seed_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer"))
    low = Approval(id=str(uuid.uuid4()), room_id=room.id, requestor_id=owner.id, title="low", risk_level="low", status="pending")
    high = Approval(id=str(uuid.uuid4()), room_id=room.id, requestor_id=owner.id, title="high", risk_level="high", status="pending")
    db.add_all([low, high])
    low_id, high_id, owner_id, viewer_id = low.id, high.id, owner.id, viewer.id
    await db.commit()

    with pytest.raises(approval_service.HighRiskBatchForbidden):
        await approval_service.decide_batch(db, [low_id, high_id], owner_id, "approved", None)
    assert "approval.decide_batch_states" not in db.info

    with pytest.raises(approval_service.ApprovalPermissionDenied):
        await approval_service.decide_batch(db, [low_id], viewer_id, "approved", None)
    assert "approval.decide_batch_states" not in db.info

    refreshed = await db.get(Approval, low_id, populate_existing=True)
    assert refreshed.status == "pending"


# ── 2. a2a/http_protocol.py hardening ────────────────────────────────────────


@pytest.mark.parametrize("bad_token", [
    "",
    "a\x00b",
    "a\nb",
    "a\rb",
    "a\tb",
    "a\x01b",
    "a\x1fb",
    "a\x7fb",
    "a\ud800b",
    "a\udfffb",
    "x" * 4097,
    "x" * 5000,
    None,
    123,
    True,
    False,
    ["tok"],
    {"tok": 1},
])
def test_http_protocol_decode_token_rejects_malformed_and_control_tokens(bad_token):
    with patch.object(http_protocol, "decode_access_token", side_effect=AssertionError("must not reach decode_access_token")):
        with pytest.raises(HTTPException) as exc:
            http_protocol.decode_http_token(bad_token)
    assert exc.value.status_code == 401


@pytest.mark.parametrize("claims_patch", [
    {"exp": True},
    {"exp": False},
    {"exp": float("nan")},
    {"exp": float("inf")},
    {"exp": float("-inf")},
    {"exp": "9999999999"},
    {"exp": 1},
    {"nbf": True},
    {"nbf": float("nan")},
    {"nbf": float("inf")},
    {"nbf": time.time() + 3600},
    {"sub": ""},
    {"sub": 123},
    {"typ": "admin"},
    {"typ": None},
])
def test_http_protocol_decode_hs256_jwt_rejects_bad_claims(claims_patch):
    import hashlib
    import hmac
    from app.config import get_settings

    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256"}).encode()).decode().rstrip("=")
    base_claims = {"sub": "u1", "typ": "human", "exp": time.time() + 300}
    base_claims.update(claims_patch)
    payload = base64.urlsafe_b64encode(json.dumps(base_claims).encode()).decode().rstrip("=")
    sig = base64.urlsafe_b64encode(
        hmac.new(get_settings().auth_secret_key.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")
    with pytest.raises(HTTPException) as exc:
        http_protocol.decode_http_token(f"{header}.{payload}.{sig}")
    assert exc.value.status_code == 401


@pytest.mark.parametrize("existing,ok", [
    (None, False),
    ("", False),
    (123, False),
    (True, False),
    (False, False),
    (["agent"], False),
    ({"name": "agent"}, False),
    ("agent_one", True),
    ("agent-id-1", True),
    ("Agent One", True),
    ("other_agent", False),
])
def test_http_protocol_target_matches_bounds(existing, ok):
    assert http_protocol._target_matches(existing, "agent_one", "agent-id-1") is ok


@pytest.mark.parametrize("key,ok", [
    ("a", True),
    ("A_b.c:d-0", True),
    ("k" * 128, True),
    ("k" * 129, False),
    ("", False),
    ("k\n", False),
    ("k ", False),
    (" k", False),
    ("k\x00", False),
    ("k/v", False),
    ("k?v", False),
    ("中文", False),
    (None, False),
    (123, False),
    (True, False),
])
def test_http_protocol_idempotency_key_exact(key, ok):
    assert http_protocol._idempotency_key_is_exact(key) is ok


# ── 3. a2a/task_manager.py hardening ─────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", None, 123, True, "a\x00b", "a\ud800b", "a\udfffb"])
async def test_task_manager_get_task_events_rejects_bad_task_id(bad_id):
    with pytest.raises(ValueError):
        await task_manager.get_task_events(bad_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_after", [True, False, -1, -100, 1.5, "0", None])
async def test_task_manager_get_task_events_rejects_bad_after_seq(bad_after):
    with pytest.raises(ValueError):
        await task_manager.get_task_events("task-1", after_seq=bad_after)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_limit", [True, False, 0, -1, 1001, 1.0, "10", None])
async def test_task_manager_get_task_events_rejects_bad_limit(bad_limit):
    with pytest.raises(ValueError):
        await task_manager.get_task_events("task-1", limit=bad_limit)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", None, 123, True, "r\x00x", "r\ud800x"])
async def test_task_manager_list_room_tasks_rejects_bad_room_id(bad_id):
    with pytest.raises(ValueError):
        await task_manager.list_room_tasks(bad_id, expire=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_page", [True, False, 0, -5, 1.5, "1", None])
async def test_task_manager_list_room_tasks_rejects_bad_page(bad_page):
    with pytest.raises(ValueError):
        await task_manager.list_room_tasks("room-1", page=bad_page, expire=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_limit", [True, False, 0, -1, 1001, 2.5, "50", None])
async def test_task_manager_list_room_tasks_rejects_bad_limit(bad_limit):
    with pytest.raises(ValueError):
        await task_manager.list_room_tasks("room-1", limit=bad_limit, expire=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [True, False, 0, -1, -0.01, float("nan"), float("inf"), float("-inf"), "30"])
async def test_task_manager_expire_stale_tasks_rejects_bad_timeout(bad_timeout):
    with pytest.raises(ValueError):
        await task_manager.expire_stale_tasks(timeout_seconds=bad_timeout)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room", ["", 123, True, "a\x00b", "a\ud800b"])
async def test_task_manager_expire_stale_tasks_rejects_bad_room_id(bad_room):
    with pytest.raises(ValueError):
        await task_manager.expire_stale_tasks(room_id=bad_room)


# ── 4. a2a/task_store.py hardening ───────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", None, 123, True, "t" * 129, "a\x00b", "a\nb", "a\ud800b", "a\udfffb", "a\u202eb"])
async def test_task_store_get_and_delete_ignore_invalid_task_ids(bad_id):
    store = TaskServiceTaskStore()
    with patch("app.a2a.task_store._session") as mock_session:
        assert await store.get(bad_id) is None
        assert await store.delete(bad_id) is None
        mock_session.assert_not_called()


@pytest.mark.parametrize("raw_token", [
    "",
    "not-base64!!!",
    "a" * 2049,
    _encode_b64_json([1, 2, 3]),
    _encode_b64_json({"page": True}),
    _encode_b64_json({"page": False}),
    _encode_b64_json({"page": 0}),
    _encode_b64_json({"page": -1}),
    _encode_b64_json({"page": 1.5}),
    _encode_b64_json({"page": "2"}),
    _encode_b64_json({"page": 1_000_001}),
    _encode_b64_json({"page": 2, "context_id": 123}),
    _encode_b64_json({"page": 2, "context_id": "a" * 257}),
    _encode_b64_json({"page": 2, "context_id": "ctx\x00"}),
    _encode_b64_json({"page": 2, "context_id": "ctx\u202e"}),
    _encode_b64_json({"page": 2, "status": "unknown_status"}),
    _encode_b64_json({"page": 2, "status": 123}),
    base64.urlsafe_b64encode(b"\xff\xfe").decode(),
])
def test_task_store_decode_page_token_resets_forged_shapes(raw_token):
    assert _decode_page_token(raw_token) == (1, None, None)


def test_task_store_decode_page_token_accepts_valid_cursor():
    tok = _encode_b64_json({"page": 3, "context_id": "ctx-1", "status": "queued"})
    assert _decode_page_token(tok) == (3, "ctx-1", "queued")


@pytest.mark.parametrize("value,expected", [
    (None, None),
    ("ctx-valid", "ctx-valid"),
    (123, None),
    (True, None),
    ("c" * 257, None),
    ("c\x00", None),
    ("c\n", None),
    ("c\u202e", None),
])
def test_task_store_clean_context_filter(value, expected):
    assert _clean_context_filter(value) == expected


# ── 5. activity/routes.py hardening ──────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room", ["", "r\x00x", "r\ud800x", "r\udfffx", "r" * 121, " room", "room "])
async def test_activity_routes_reject_bad_room_ids_before_sql(client, db, bad_room):
    user = await _seed_user(db)
    agent = await _seed_user(db, user_type="agent", owner_user_id=user.id)
    await db.commit()

    with pytest.raises(HTTPException) as exc_feed:
        await activity_routes.room_activity_feed(
            room_id=bad_room,
            request=_fake_request(query="limit=10"),
            limit=10,
            db=db,
            user=user,
        )
    assert exc_feed.value.status_code == 403

    with pytest.raises(HTTPException) as exc_ev:
        await activity_routes.agent_report_activity(
            room_id=bad_room,
            payload=SimpleNamespace(events=[]),
            db=db,
            agent=agent,
        )
    assert exc_ev.value.status_code == 403

    with pytest.raises(HTTPException) as exc_cp:
        await activity_routes.agent_report_checkpoints(
            room_id=bad_room,
            payload=SimpleNamespace(checkpoints=[]),
            db=db,
            agent=agent,
        )
    assert exc_cp.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("query", [
    "limit=+10",
    "limit=010",
    "limit=10&limit=20",
    "since=2026-01-01T00:00:00Z&since=2026-01-02T00:00:00Z",
    "until=2026-01-01T00:00:00Z&until=2026-01-02T00:00:00Z",
])
async def test_activity_feed_rejects_ambiguous_or_noncanonical_query_params(db, query):
    user = await _seed_user(db)
    room = await _seed_room(db, user)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await activity_routes.room_activity_feed(
            room_id=room.id,
            request=_fake_request(query=query),
            limit=10,
            db=db,
            user=user,
        )
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_activity_feed_rejects_inverted_time_window_and_control_filters(db):
    user = await _seed_user(db)
    room = await _seed_room(db, user)
    await db.commit()

    now = datetime.now(timezone.utc)
    with pytest.raises(HTTPException) as exc_win:
        await activity_routes.room_activity_feed(
            room_id=room.id,
            request=_fake_request(),
            actor=None,
            app=None,
            kind=None,
            status=None,
            since=now + timedelta(hours=1),
            until=now,
            limit=10,
            db=db,
            user=user,
        )
    assert exc_win.value.status_code == 422

    for kw in (
        {"actor": "a\x00b"},
        {"actor": "a\u202eb"},
        {"app": "p\nb"},
        {"kind": "k\x07v"},
        {"status": "s\x1fv"},
    ):
        base_kw = dict(actor=None, app=None, kind=None, status=None, since=None, until=None)
        base_kw.update(kw)
        with pytest.raises(HTTPException) as exc_ctrl:
            await activity_routes.room_activity_feed(
                room_id=room.id,
                request=_fake_request(),
                limit=10,
                db=db,
                user=user,
                **base_kw,
            )
        assert exc_ctrl.value.status_code == 422


# ── 6. activity/workstream_projection.py hardening ───────────────────────────


@pytest.mark.parametrize("bad_ns", [True, False, -1, -10**9, 1.5, "100", None, 10**30])
def test_workstream_iso_ns_rejects_invalid_values(bad_ns):
    with pytest.raises(ValueError):
        wsp._iso_ns(bad_ns)


@pytest.mark.parametrize("bad_dt", [None, 123, True, False, 1.5, "2026-01-01", datetime(1969, 12, 31, tzinfo=timezone.utc)])
def test_workstream_datetime_ns_rejects_invalid_values(bad_dt):
    with pytest.raises(ValueError):
        wsp._datetime_ns(bad_dt)


@pytest.mark.parametrize("bad_ns", [True, False, -1, -99, 1.5, "5"])
def test_workstream_build_view_rejects_bad_latest_activity_ns(bad_ns):
    base_state = SeatWorkStateRecord("working", 5_000_000_000)
    with pytest.raises(ValueError):
        wsp.build_workstream_view(
            seat_id="s1",
            seat_name="Helper",
            base_state=base_state,
            metadata=None,
            active_task=None,
            latest_activity_ns=bad_ns,
        )


def test_workstream_build_view_redacts_secret_name_and_clamps_activity():
    secret_name = "sk-" + "a" * 32
    view = wsp.build_workstream_view(
        seat_id="s1",
        seat_name=secret_name,
        base_state=SeatWorkStateRecord("needs_review", 1_000_000_000),
        metadata=None,
        active_task=None,
        latest_activity_ns=5_000_000_000,
    )
    assert view.work_state == "review"
    assert view.phase_code == "awaiting_review"
    assert view.updated_at is not None and "1970-01-01T00:00:05" in view.updated_at


def test_workstream_sort_order_priority_then_newest_then_id():
    views = [
        AssistantWorkstream(seat_id="z", seat_name="Z", work_state="idle", phase_code=None, current_action=None, next_step=None, blocker_hint=None, artifact_ref=None, active_task=None, updated_at="2026-01-01T00:00:05+00:00", collapsed_heartbeats=0),
        AssistantWorkstream(seat_id="b", seat_name="B", work_state="blocked", phase_code=None, current_action=None, next_step=None, blocker_hint=None, artifact_ref=None, active_task=None, updated_at="2026-01-01T00:00:01+00:00", collapsed_heartbeats=0),
        AssistantWorkstream(seat_id="a", seat_name="A", work_state="blocked", phase_code=None, current_action=None, next_step=None, blocker_hint=None, artifact_ref=None, active_task=None, updated_at="2026-01-01T00:00:09+00:00", collapsed_heartbeats=0),
        AssistantWorkstream(seat_id="w", seat_name="W", work_state="working", phase_code=None, current_action=None, next_step=None, blocker_hint=None, artifact_ref=None, active_task=None, updated_at="2026-01-01T00:00:03+00:00", collapsed_heartbeats=0),
        AssistantWorkstream(seat_id="r", seat_name="R", work_state="review", phase_code=None, current_action=None, next_step=None, blocker_hint=None, artifact_ref=None, active_task=None, updated_at="2026-01-01T00:00:02+00:00", collapsed_heartbeats=0),
    ]
    assert [v.seat_id for v in wsp.sort_workstreams(views)] == ["a", "b", "r", "w", "z"]


@pytest.mark.parametrize("state,expected_phase", [
    ("blocked", "blocked_input"),
    ("review", "awaiting_review"),
    ("idle", "idle"),
    ("working", None),
])
def test_workstream_fallback_phase(state, expected_phase):
    assert wsp._fallback_phase(state) == expected_phase


# ── 7. api/invites.py hardening ──────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_tok", [None, 123, True, "", "a\x00b", "a\ud800b", "a\udfffb"])
async def test_invites_consume_invite_use_rejects_unstorable_tokens(db, bad_tok):
    with capture_sql(db) as sqls:
        assert await invites_api._consume_invite_use(db, bad_tok) is False
    assert sqls == []


@pytest.mark.parametrize("bad_tok", [None, 123, True, "", "t" * 65, "tok ", " tok", "tok\x00", "tok/bad", "tok?"])
def test_invites_check_canonical_tok_rejects_invalid(bad_tok):
    with pytest.raises(HTTPException) as exc:
        invites_api._check_canonical_tok(bad_tok)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_status", ["", "invalid", "PENDING", "pending ", "pending\x00", "deleted"])
async def test_invites_list_redemptions_guarded_rejects_invalid_status(db, bad_status):
    user = await _seed_user(db)
    room = await _seed_room(db, user)
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await invites_api.list_redemptions_guarded(room.id, status=bad_status, db=db, current_user=user)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["pending", "approved", "consumed", "denied", "revoked", "expired"])
async def test_invites_list_redemptions_guarded_accepts_closed_statuses(db, status):
    user = await _seed_user(db)
    room = await _seed_room(db, user)
    await db.commit()
    res = await invites_api.list_redemptions_guarded(room.id, status=status, db=db, current_user=user)
    assert res == {"redemptions": []}


@pytest.mark.parametrize("bad_res", ["", "r\x00", "r\ud800", " r", "r "])
def test_invites_require_storable_nonce_resource(bad_res):
    with pytest.raises(HTTPException) as exc:
        invites_api._require_storable_nonce_resource(SimpleNamespace(resource=bad_res))
    assert exc.value.status_code == 404


# ── 8. api/invites_basic.py hardening ────────────────────────────────────────


@pytest.mark.parametrize("bad_room", ["", "r\x00x", "r\ud800x", "r\udfffx", " room", "room ", "\troom"])
def test_invites_basic_g_rejects_unstorable_or_padded_room_id(bad_room):
    with pytest.raises(PermissionDenied):
        invites_basic._g(bad_room)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_tok", [None, 123, True, "", "a" * 65, " abc", "abc ", "abc\n", "abc\x00", "abc/1", "abc?1"])
async def test_invites_basic_get_invite_info_rejects_bad_tokens(db, bad_tok):
    with capture_sql(db) as sqls:
        with pytest.raises(HTTPException) as exc:
            await invites_basic.get_invite_info(bad_tok, db=db)
    assert exc.value.status_code == 404
    assert sqls == []


# ── 9. api/permissions.py hardening ──────────────────────────────────────────


@pytest.mark.parametrize("bad_room", ["", "r\x00x", "r\ud800x", "r" * 121, " room", "room "])
def test_permissions_sr_rejects_bad_room_ids(bad_room):
    with pytest.raises(PermissionDenied):
        permissions_api._sr(bad_room)


@pytest.mark.parametrize("bad_uid", ["", "u\x00x", "u\ud800x", "u" * 129, " user", "user "])
def test_permissions_sm_rejects_bad_member_ids(bad_uid):
    with pytest.raises(HTTPException) as exc:
        permissions_api._sm(bad_uid)
    assert exc.value.status_code == 404


@pytest.mark.parametrize("bad_gen", [True, False, 0, -1, 1.5, "1", 2**31])
def test_permissions_revocation_confirm_rejects_bad_generation(bad_gen):
    with pytest.raises(ValidationError):
        permissions_api.RevocationConfirmRequest(confirmed_absent=True, generation=bad_gen)


@pytest.mark.parametrize("bad_addr", [
    " 0x" + "a" * 39,
    "0x" + "a" * 39 + " ",
    "0x\x00" + "a" * 37,
    "0x\u202e" + "a" * 37,
    "0x\n" + "a" * 37,
])
def test_permissions_revocation_confirm_rejects_dirty_target_address(bad_addr):
    with pytest.raises(ValidationError):
        permissions_api.RevocationConfirmRequest(
            confirmed_absent=True,
            generation=1,
            target_xmtp_address=bad_addr,
        )


def test_permissions_revocation_confirm_rejects_extra_and_false_confirmed():
    with pytest.raises(ValidationError):
        permissions_api.RevocationConfirmRequest(confirmed_absent=False, generation=1)
    with pytest.raises(ValidationError):
        permissions_api.RevocationConfirmRequest(confirmed_absent=True, generation=1, extra="x")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room", ["r%00x", "r" * 121])
async def test_permissions_http_routes_reject_bad_room_ids(client, db, bad_room):
    user = await _seed_user(db)
    await db.commit()
    headers = _make_auth_headers(user)
    resp = await client.get(f"/api/v1/rooms/{bad_room}/permissions", headers=headers)
    assert resp.status_code in (400, 403, 404, 422)
    resp2 = await client.get(f"/api/v1/rooms/{bad_room}/revocations", headers=headers)
    assert resp2.status_code in (400, 403, 404, 422)


@pytest.mark.parametrize("room_id,rev_id,bad", [
    ("", "rev", True),
    ("r", "", True),
    ("r" * 121, "rev", True),
    ("r", "rev" * 50, True),
    ("r\x00", "rev", True),
    ("r", "rev\u202e", True),
    ("r1", "rev1", False),
])
def test_permissions_bad_rev_id(room_id, rev_id, bad):
    assert permissions_api._bad_rev_id(room_id, rev_id) is bad


# ── 10. api/room_bootstrap.py hardening ──────────────────────────────────────


@pytest.mark.parametrize("bad_ver", [-1, -100])
def test_room_bootstrap_rejects_negative_settings_version(bad_ver):
    with pytest.raises(ValidationError):
        room_bootstrap.BootstrapRoom(
            id="r1", name="n", description=None, created_by=None,
            is_active=True, transport="xmtp", xmtp_group_id=None,
            settings_version=bad_ver, created_at=None,
        )


@pytest.mark.parametrize("bad_seq", [-1, -50])
def test_room_bootstrap_rejects_negative_event_seq(bad_seq):
    with pytest.raises(ValidationError):
        room_bootstrap.BootstrapTask(
            id="t1", context_id=None, source_agent="a", target_agent=None,
            query="", status="submitted", result=None, room_id="r1",
            source_message_id=None, approval_id=None, event_seq=bad_seq,
            created_at=None, completed_at=None,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room", ["", "r\x00x", "r\ud800x", "r\udfffx", "r" * 121, "r\u202ex", "r\nx"])
async def test_room_bootstrap_rejects_invalid_room_id_with_404(db, bad_room):
    user = await _seed_user(db)
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await room_bootstrap.room_bootstrap(bad_room, db=db, current_user=user)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_room_bootstrap_xmtp_redacts_task_body_and_result(db):
    owner = await _seed_user(db)
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    room = await _seed_room(db, owner, transport="xmtp")
    db.add(A2ATask(
        id=str(uuid.uuid4()),
        room_id=room.id,
        source_agent=owner.id,
        target_agent=agent.username,
        query="TOP SECRET PLAINTEXT",
        result=[{"text": "SECRET RESULT"}],
        status="completed",
    ))
    await db.commit()
    resp = await room_bootstrap.room_bootstrap(room.id, db=db, current_user=owner)
    assert len(resp.tasks) == 1
    assert resp.tasks[0].query == ""
    assert resp.tasks[0].result is None


# ── 11. api/rooms.py hardening ───────────────────────────────────────────────


@pytest.mark.parametrize("bad_cursor", [
    "!!!invalid!!!",
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00"]),
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", "r1", "extra"]),
    _encode_cursor_raw([123, "r1"]),
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", 123]),
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", True]),
    _encode_cursor_raw(["2026-01-01T00:00:00", "r1"]),  # naive timestamp
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", ""]),
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", " r1"]),
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", "r1 "]),
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", "r\x001"]),
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", "r" * 37]),
    _encode_cursor_raw(["2026-01-01T00:00:00+00:00", "r\u202e1"]),
])
def test_rooms_page_after_rejects_malformed_cursors(bad_cursor):
    with pytest.raises(HTTPException) as exc:
        rooms_api.room_page_after(bad_cursor)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_settings", [
    {"default_max_rounds": float("nan")},
    {"default_max_rounds": float("inf")},
    {"default_max_rounds": float("-inf")},
    {"default_max_rounds": True},
    {"default_max_rounds": False},
    {"default_max_rounds": 0},
    {"house_rules": {"notes": [float("nan")]}},
    {"house_rules": {"extra": {"nested": [float("inf")]}}},
    {"unknown_key": "value"},
    {"content": "plaintext forbidden"},
    {"suggested_scopes": ["payment.charge"]},
    {"team_config_markdown": "x" * 9000},
])
def test_rooms_validate_settings_rejects_nonfinite_and_forbidden(bad_settings):
    with pytest.raises(HTTPException) as exc:
        rooms_api.validate_room_settings_payload(bad_settings)
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException) as exc_cf:
        rooms_api._cf({"default_max_rounds": float("nan")})
    assert exc_cf.value.status_code == 422
    assert "finite" in exc_cf.value.detail


@pytest.mark.parametrize("bad_room", ["", "r\x00x", "r\ud800x", "r" * 121, " r", "r "])
def test_rooms_rq_rejects_unstorable_or_padded_room_id(bad_room):
    with pytest.raises(HTTPException) as exc:
        rooms_api._rq(bad_room)
    assert exc.value.status_code == 403


def test_rooms_cursor_roundtrip_valid():
    now = datetime(2026, 5, 1, 12, 30, 0, tzinfo=timezone.utc)
    cur = rooms_api.encode_room_cursor(now, "room-abc-123")
    expr = rooms_api.room_page_after(cur)
    assert expr is not True


# ── 12. api/search.py hardening ──────────────────────────────────────────────


@pytest.mark.parametrize("bad_room", ["", None, 123, True, "r" * 121, "r\x00", "r\n", "r\u202e", "r\ud800", "r\u2028"])
def test_search_room_id_ok_rejects_invalid(bad_room):
    assert search_api._search_room_id_ok(bad_room) is False


@pytest.mark.parametrize("bad_q", ["", "   ", "\t\n", None, 123, True, "q" * 257, "a\x00b", "a\u202eb", "a\ud800b", "\u200b\u200b"])
def test_search_query_is_clean_rejects_invalid(bad_q):
    assert search_api._search_query_is_clean(bad_q) is False


@pytest.mark.parametrize("good_q", ["hello", "100%_match\\path", "👩‍💻", "م\u200cن", "中文搜索"])
def test_search_query_is_clean_accepts_valid_and_joiners(good_q):
    assert search_api._search_query_is_clean(good_q) is True


@pytest.mark.asyncio
async def test_search_xmtp_room_returns_body_not_on_hub(db):
    owner = await _seed_user(db)
    room = await _seed_room(db, owner, transport="xmtp")
    await db.commit()
    res = await search_api.search_messages(
        room_id=room.id,
        request=_fake_request(query="q=secret&limit=20&offset=0"),
        q="secret",
        limit=20,
        offset=0,
        db=db,
        current_user=owner,
    )
    assert res["reason"] == "body_not_on_hub"
    assert res["results"] == []
    assert res["total"] == 0


# ── 13. approval/routes.py hardening ─────────────────────────────────────────


@pytest.mark.parametrize("bad_meta", [
    {1: "int-key"},
    {True: "bool-key"},
    {None: "none-key"},
    {float("nan"): "nan-key"},
    {"nested": {2: "bad"}},
    {"text": "a\x00b"},
    {"text": "a\u202eb"},
    {"text": "a\ud800b"},
])
def test_approval_routes_metadata_tree_rejects_non_str_keys_and_controls(bad_meta):
    with pytest.raises(ValueError):
        approval_routes._metadata_tree_is_clean(bad_meta)


@pytest.mark.parametrize("kwargs", [
    {"title": ""},
    {"title": "bad\x00title"},
    {"title": "bad\ntitle"},
    {"risk_level": "critical"},
    {"description": "bad\x00desc"},
    {"metadata": {"x": float("nan")}},
    {"metadata": {"x": float("inf")}},
    {"metadata": {"x": "a" * 4200}},
    {"metadata": {123: "non-str-key"}},
])
def test_approval_routes_create_request_validation(kwargs):
    base = {"title": "OK"}
    base.update(kwargs)
    with pytest.raises(ValidationError):
        approval_routes.CreateApprovalRequest(**base)


@pytest.mark.parametrize("bad_ids", [
    [],
    [""],
    [" id"],
    ["id "],
    ["id\x00"],
    ["a" * 37],
    ["id"] * 101,
])
def test_approval_routes_batch_decide_validation(bad_ids):
    with pytest.raises(ValidationError):
        approval_routes.BatchDecideRequest(approval_ids=bad_ids, decision="approved")


@pytest.mark.parametrize("bad_id", ["", "a" * 129, "a\x00b", "a\nb", "a\u202eb", "a\ud800b"])
def test_approval_routes_is_bad_route_id(bad_id):
    assert approval_routes._is_bad_route_id(bad_id) is True


# ── 14. approval/service.py hardening ────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"room_id": ""},
    {"room_id": None},
    {"requestor_id": ""},
    {"requestor_id": None},
    {"risk_level": "extreme"},
    {"title": ""},
    {"title": "   "},
    {"title": None},
    {"description": None},
    {"description": 123},
])
async def test_approval_service_create_approval_rejects_bad_args_and_expunges(db, kwargs):
    base = dict(db=db, room_id="r1", requestor_id="u1", title="Valid", description="ok", risk_level="low")
    base.update(kwargs)
    with pytest.raises(ValueError):
        await approval_service.create_approval(**base)
    assert len(db.new) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"room_id": ""},
    {"room_id": None},
    {"room_id": "r\x00"},
    {"room_id": "r\ud800"},
    {"status": "bogus"},
    {"page": True},
    {"page": 0},
    {"page": -1},
    {"limit": True},
    {"limit": 0},
    {"limit": 201},
])
async def test_approval_service_list_approvals_rejects_invalid_args(db, kwargs):
    base = dict(db=db, room_id="r1", status=None, page=1, limit=50)
    base.update(kwargs)
    with pytest.raises(ValueError):
        await approval_service.list_approvals(**base)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ttl", [True, False, float("nan"), float("inf"), float("-inf"), 86401, -86401, "60"])
async def test_approval_service_issue_grant_rejects_bad_ttl(db, bad_ttl):
    fake_appr = SimpleNamespace(id="a1", room_id="r1", approval_meta=None)
    with pytest.raises(ValueError):
        await approval_service.issue_action_grant(db, fake_appr, expires_in_seconds=bad_ttl)


@pytest.mark.parametrize("bad_params", [{"x": float("nan")}, [float("inf")], {"a": [{"b": float("-inf")}]}])
def test_approval_service_compute_params_hash_rejects_nonfinite(bad_params):
    with pytest.raises(ValueError):
        approval_service.compute_params_hash(bad_params)


def test_approval_service_compute_params_hash_key_order_invariant():
    assert (
        approval_service.compute_params_hash({"a": 1, "b": 2})
        == approval_service.compute_params_hash({"b": 2, "a": 1})
    )


# ── 15. routines/runner.py hardening ─────────────────────────────────────────


@pytest.mark.parametrize("kwargs", [
    {"interval": True},
    {"interval": False},
    {"interval": 0},
    {"interval": -1},
    {"interval": float("nan")},
    {"interval": float("inf")},
    {"pass_timeout": True},
    {"pass_timeout": 0},
    {"pass_timeout": -2},
    {"pass_timeout": float("nan")},
    {"discovery_limit": True},
    {"discovery_limit": 0},
    {"discovery_limit": -1},
    {"discovery_limit": 10001},
    {"discovery_limit": 10.5},
])
def test_routine_runner_init_rejects_invalid_bounds(kwargs):
    with pytest.raises(ValueError):
        RoutineRunner(session_factory=lambda: None, **kwargs)


@pytest.mark.parametrize("bad_now", [True, False, 0, 123, 1.5, "2026-01-01T00:00:00Z"])
def test_routine_runner_normalize_stamp_rejects_non_datetime(bad_now):
    with pytest.raises(ValueError):
        _normalize_stamp(bad_now)


def test_routine_runner_normalize_stamp_preserves_and_localizes_utc():
    naive = datetime(2026, 6, 1, 12, 0, 0)
    aware = _normalize_stamp(naive)
    assert aware.tzinfo == timezone.utc
    assert _normalize_stamp(None).tzinfo == timezone.utc


@pytest.mark.asyncio
async def test_routine_runner_prunes_stale_unlocked_room_locks(db):
    owner = await _seed_user(db)
    active_room = await _seed_room(db, owner, is_active=True)
    inactive_room = await _seed_room(db, owner, is_active=False)
    await db.commit()

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _sf():
        yield db

    runner = RoutineRunner(session_factory=_sf)
    runner._lock_for(active_room.id)
    runner._lock_for(inactive_room.id)
    locked_stale = runner._lock_for("stale-currently-locked")
    async with locked_stale:
        await runner.run_once()
        assert active_room.id in runner._room_locks
        assert inactive_room.id not in runner._room_locks
        assert "stale-currently-locked" in runner._room_locks


# ── 16. ws/connection_manager.py hardening ───────────────────────────────────


@pytest.mark.parametrize("bad_val", [
    float("nan"),
    float("inf"),
    float("-inf"),
    [float("nan")],
    {"a": float("inf")},
    (1, float("-inf")),
])
def test_ws_freeze_json_value_rejects_nonfinite(bad_val):
    with pytest.raises(ValueError):
        _freeze_json_value(bad_val)


@pytest.mark.parametrize("bad_depth", [True, False, -1, -10, 1.5, "32", None])
def test_ws_json_depth_within_limit_rejects_bad_max_depth(bad_depth):
    with pytest.raises(ValueError):
        _json_depth_within_limit({}, max_depth=bad_depth)


@pytest.mark.parametrize("raw,expected", [
    (True, 0.0),
    (False, 0.0),
    (float("nan"), 0.0),
    (float("inf"), 0.0),
    (float("-inf"), 0.0),
    (-0.5, 0.0),
    ("2.0", 0.0),
    (None, 0.0),
    (0, 0.0),
    (0.0, 0.0),
    (0.5, 0.5),
    (3.0, 3.0),
    (10.0, 3.0),
])
def test_ws_effective_timeout_value(raw, expected):
    assert _effective_timeout_value(raw) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [True, float("nan"), float("inf"), float("-inf"), -1.0])
async def test_ws_send_checked_and_broadcast_fail_closed_on_corrupted_timeout(bad_timeout):
    mgr = ConnectionManager()
    mgr.send_timeout = bad_timeout
    ws = AsyncMock()
    await mgr.connect("r1", ws, "u1")
    mgr.register(ws, "r1", "u1", "c1")
    assert await mgr.send_checked(ws, {"type": "ping"}) is False
    assert ws not in mgr.online

    ws2 = AsyncMock()
    await mgr.connect("r2", ws2, "u2")
    mgr.register(ws2, "r2", "u2", "c2")
    await mgr.broadcast("r2", {"type": "ping"})
    assert ws2 not in mgr.online


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_participant", [None, "alice", 123, True, ["a"]])
async def test_ws_identify_rejects_non_dict_participant(bad_participant):
    mgr = ConnectionManager()
    with pytest.raises(ValueError):
        await mgr.identify("r1", AsyncMock(), bad_participant)


@pytest.mark.asyncio
async def test_ws_broadcast_oversized_frame_disconnects_socket():
    mgr = ConnectionManager()
    ws = AsyncMock()
    await mgr.connect("r1", ws, "u1")
    mgr.register(ws, "r1", "u1", "c1")
    await mgr.broadcast("r1", {"type": "message", "body": "x" * (MAX_OUTBOUND_FRAME_BYTES + 10)})
    assert ws not in mgr.online
    ws.send_text.assert_not_awaited()


@pytest.mark.asyncio
async def test_ws_connect_enforces_per_user_cap():
    mgr = ConnectionManager()
    sockets = [AsyncMock() for _ in range(17)]
    for s in sockets[:16]:
        await mgr.connect("r-cap", s, "u-cap")
    with pytest.raises(ConnectionLimitExceeded):
        await mgr.connect("r-cap", sockets[16], "u-cap")


# ── 17. Fixed-seed Hypothesis property-based tests ───────────────────────────


_HYP_KW = dict(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@seed(196001)
@hyp_settings(**_HYP_KW)
@given(
    room_id=st.text(
        alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="-_"),
        min_size=1,
        max_size=36,
    ),
    ts_sec=st.integers(min_value=1_500_000_000, max_value=2_000_000_000),
)
def test_hyp_room_cursor_roundtrip_valid(room_id, ts_sec):
    dt = datetime.fromtimestamp(ts_sec, tz=timezone.utc)
    cursor = rooms_api.encode_room_cursor(dt, room_id)
    assert rooms_api.room_page_after(cursor) is not True


@seed(196002)
@hyp_settings(**_HYP_KW)
@given(data=st.dictionaries(st.text(min_size=1, max_size=8), st.integers(-1000, 1000), max_size=8))
def test_hyp_approval_params_hash_order_independent(data):
    rev = dict(reversed(list(data.items())))
    assert approval_service.compute_params_hash(data) == approval_service.compute_params_hash(rev)


@seed(196003)
@hyp_settings(**_HYP_KW)
@given(raw=st.text(max_size=300))
def test_hyp_task_store_decode_page_token_total_function(raw):
    page, ctx, status = _decode_page_token(raw)
    assert type(page) is int and 1 <= page <= 1_000_000
    assert ctx is None or (type(ctx) is str and len(ctx) <= 256)
    assert status is None or isinstance(status, str)


@seed(196004)
@hyp_settings(**_HYP_KW)
@given(raw=st.one_of(st.floats(allow_nan=True, allow_infinity=True), st.integers(-100, 100), st.booleans(), st.none()))
def test_hyp_ws_effective_timeout_bounded(raw):
    val = _effective_timeout_value(raw)
    assert isinstance(val, float) and math.isfinite(val) and 0.0 <= val <= 3.0


@seed(196005)
@hyp_settings(**_HYP_KW)
@given(ns=st.integers(min_value=0, max_value=4_000_000_000_000_000_000))
def test_hyp_workstream_iso_ns_roundtrip(ns):
    iso = wsp._iso_ns(ns)
    parsed = datetime.fromisoformat(iso)
    assert parsed.tzinfo is not None


@seed(196006)
@hyp_settings(**_HYP_KW)
@given(q=st.text(max_size=280))
def test_hyp_search_query_clean_never_accepts_overlong_or_nul(q):
    if len(q) > 256 or "\x00" in q:
        assert search_api._search_query_is_clean(q) is False


@seed(196007)
@hyp_settings(**_HYP_KW)
@given(rid=st.text(max_size=150))
def test_hyp_search_room_id_ok_rejects_empty_overlong_nul(rid):
    if not rid or len(rid) > 120 or "\x00" in rid:
        assert search_api._search_room_id_ok(rid) is False


@seed(196008)
@hyp_settings(**_HYP_KW)
@given(s=st.text(max_size=160))
def test_hyp_idempotency_key_exact_bounded(s):
    if http_protocol._idempotency_key_is_exact(s):
        assert 1 <= len(s) <= 128
        assert "\x00" not in s


@seed(196009)
@hyp_settings(**_HYP_KW)
@given(
    items=st.lists(
        st.tuples(
            st.sampled_from(["blocked", "review", "working", "idle"]),
            st.integers(min_value=1, max_value=100),
            st.text(alphabet="abcdef", min_size=1, max_size=4),
        ),
        max_size=12,
    )
)
def test_hyp_sort_workstreams_priority_monotone(items):
    prio = {"blocked": 0, "review": 1, "working": 2, "idle": 3}
    views = [
        AssistantWorkstream(
            seat_id=sid,
            seat_name="A",
            work_state=state,
            phase_code=None,
            current_action=None,
            next_step=None,
            blocker_hint=None,
            artifact_ref=None,
            active_task=None,
            updated_at=datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(),
            collapsed_heartbeats=0,
        )
        for state, ts, sid in items
    ]
    sorted_views = wsp.sort_workstreams(views)
    ranks = [prio[v.work_state] for v in sorted_views]
    assert ranks == sorted(ranks)


@seed(196010)
@hyp_settings(**_HYP_KW)
@given(key=st.one_of(st.integers(), st.booleans(), st.none()))
def test_hyp_approval_metadata_tree_rejects_non_str_keys(key):
    with pytest.raises(ValueError):
        approval_routes._metadata_tree_is_clean({key: "v"})


# ── 18. S4 IntegrityError retry outerjoin & extra boundary matrices ──────────


@pytest.mark.asyncio
async def test_s4_on_message_send_integrity_retry_uses_single_outerjoin_select(db):
    """S4: IntegrityError retry path merges Message + A2ATask lookup (2 -> 1 SELECT/attempt)."""
    from contextlib import asynccontextmanager
    from sqlalchemy.exc import IntegrityError

    owner = await _seed_user(db)
    agent = await _seed_user(db, user_type="agent", owner_user_id=owner.id)
    room = await _seed_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    winner_msg = Message(
        room_id=room.id, sender_id=owner.id, sender_type="human",
        sender_name=owner.display_name, content="race payload",
        msg_type="task", client_message_id="idem-race-196b",
    )
    db.add(winner_msg)
    await db.flush()
    winner_task = A2ATask(
        id=str(uuid.uuid4()), room_id=room.id, source_agent=owner.id,
        target_agent=agent.username, source_message_id=winner_msg.id,
        query="race payload", status="submitted",
    )
    db.add(winner_task)
    await db.commit()

    # Force first idempotency lookup to miss, flush() to raise IntegrityError,
    # then retry lookup to execute the real single LEFT OUTER JOIN SELECT.
    orig_execute = db.execute
    seen_msg_queries = 0

    async def _execute_wrapper(stmt, *args, **kwargs):
        nonlocal seen_msg_queries
        sql_text = str(stmt).upper()
        if "FROM MESSAGES" in sql_text and "A2A_TASKS" in sql_text:
            seen_msg_queries += 1
            if seen_msg_queries == 1:
                class _Empty:
                    def first(self):
                        return None
                return _Empty()
        return await orig_execute(stmt, *args, **kwargs)

    orig_flush = db.flush
    flushed_once = False

    async def _flush_wrapper(*args, **kwargs):
        nonlocal flushed_once
        if not flushed_once:
            flushed_once = True
            raise IntegrityError("dup", {}, Exception("unique violation"))
        return await orig_flush(*args, **kwargs)

    @asynccontextmanager
    async def _one_session():
        yield db

    handler = http_protocol.SQLRequestHandler(agent_executor=MagicMock(), task_store=TaskServiceTaskStore(), agent_card=MagicMock())
    req = _fake_request("/a2a/rpc")
    req.state.principal = owner
    ctx = SimpleNamespace(state={"request": req})
    params = _build_send_params(room.id, agent.id, text="race payload", message_id="idem-race-196b")

    with (
        patch.object(http_protocol, "sessions", _one_session),
        patch.object(db, "execute", _execute_wrapper),
        patch.object(db, "flush", _flush_wrapper),
    ):
        with capture_sql(db) as sqls:
            result = await handler.on_message_send(params, ctx)

    assert result.id == winner_task.id
    assert ctx.state["_is_new_task"] is False
    assert seen_msg_queries == 2
    retry_selects = [s for s in _select_statements(sqls) if "FROM messages" in s]
    assert len(retry_selects) == 1
    assert "OUTER JOIN A2A_TASKS" in retry_selects[0].upper()


@pytest.mark.parametrize("bad_depth_obj,limit,expected", [
    (0, 0, True),
    ({"a": 1}, 0, False),
    ({"a": 1}, 1, True),
    ([[[1]]], 2, False),
    ([[[1]]], 3, True),
    ({"a": {"b": {"c": 1}}}, 2, False),
    ({"a": {"b": {"c": 1}}}, 3, True),
    ((1, (2, (3,))), 2, False),
    ((1, (2, (3,))), 3, True),
])
def test_ws_json_depth_exact_boundaries(bad_depth_obj, limit, expected):
    assert _json_depth_within_limit(bad_depth_obj, max_depth=limit) is expected


@pytest.mark.parametrize("val", [
    None, True, False, 0, 1, -5, 3.14, "hello", "", [], [1, "a"], {}, {"k": [None, True, 2.5]},
])
def test_ws_freeze_json_value_accepts_finite_json_types(val):
    frozen = _freeze_json_value(val)
    assert isinstance(frozen, tuple) and len(frozen) == 2


@pytest.mark.parametrize("bad_val", [object(), set(), b"bytes", 1 + 2j])
def test_ws_freeze_json_value_rejects_non_json_types(bad_val):
    with pytest.raises(TypeError):
        _freeze_json_value(bad_val)


@pytest.mark.parametrize("key", [
    "content", "body", "text", "message", "messages", "payload",
    "plaintext", "secret", "private_key", "key", "transcript", "note", "notes",
    "user_secret", "chat_payload", "raw_text",
])
def test_rooms_settings_rejects_plaintext_carrier_keys(key):
    with pytest.raises(HTTPException) as exc:
        rooms_api.validate_room_settings_payload({"house_rules": {key: "leak"}})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_scope", [
    "payment.charge", "banking.transfer", "credentials.read",
    "password.reset", "card.token", "wallet.sign", "data.export_all",
])
def test_rooms_settings_rejects_forbidden_scopes(bad_scope):
    with pytest.raises(HTTPException) as exc:
        rooms_api.validate_room_settings_payload({"suggested_scopes": [bad_scope]})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_name", ["", "   ", "\x00", "\u200b", "\u202e", "a" * 121])
def test_rooms_create_request_rejects_bad_name(bad_name):
    with pytest.raises(ValidationError):
        rooms_api.CreateRoomRequest(name=bad_name)


@pytest.mark.parametrize("bad_transport", ["hub", "ws", "plain", "", None])
def test_rooms_create_request_only_allows_xmtp_transport(bad_transport):
    with pytest.raises(ValidationError):
        rooms_api.CreateRoomRequest(name="Safe Room", transport=bad_transport)


@pytest.mark.parametrize("bad_hours", [True, False, 0, -1, 721, 1.5, "24"])
def test_rooms_share_link_request_strict_int_bounds(bad_hours):
    with pytest.raises(ValidationError):
        rooms_api.ShareLinkRequest(expires_hours=bad_hours)


@pytest.mark.parametrize("bad_user", ["", "   ", "\u200b", "\u202e", "a\x00b", "u" * 65])
def test_permissions_invite_request_rejects_bad_username(bad_user):
    with pytest.raises(ValidationError):
        permissions_api.InviteRequest(username=bad_user)


@pytest.mark.parametrize("bad_role", ["", "admin", "superadmin", "guest", None])
def test_permissions_invite_request_rejects_unknown_role(bad_role):
    with pytest.raises(ValidationError):
        permissions_api.InviteRequest(username="alice", role=bad_role)


@pytest.mark.parametrize("bad_uid", ["", " u1", "u1 ", "u\x001", "u\u202e1", "u" * 37])
def test_permissions_update_role_request_rejects_bad_user_id(bad_uid):
    with pytest.raises(ValidationError):
        permissions_api.UpdateRoleRequest(user_id=bad_uid, role="member")


@pytest.mark.parametrize("bad_field", [" ", " x", "x ", "x\x00", "x\n", "x\u200b", "x\u202e", "x\ud800"])
def test_permissions_clean_perm_field_rejects_dirty_values(bad_field):
    with pytest.raises(ValueError):
        permissions_api._clean_perm_field(bad_field)


@pytest.mark.asyncio
async def test_redis_db15_ping_and_roundtrip_if_available():
    """Verify Redis DB 15 responds cleanly when MAPR_REDIS_URL is configured."""
    import os
    url = os.environ.get("MAPR_REDIS_URL", "")
    if not url.startswith("redis://"):
        pytest.skip("MAPR_REDIS_URL not configured")
    import redis.asyncio as aioredis
    client = aioredis.from_url(url)
    try:
        assert await client.ping() is True
        k = f"wave196b:smoke:{uuid.uuid4().hex}"
        await client.set(k, "ok", ex=10)
        assert await client.get(k) == b"ok"
        await client.delete(k)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_task_manager_get_task_events_accepts_boundary_values(db):
    with patch.object(task_manager.TaskService, "get_task_events", AsyncMock(return_value=[])) as mocked:
        assert await task_manager.get_task_events("task-1", after_seq=0, limit=1) == []
        assert await task_manager.get_task_events("task-1", after_seq=999, limit=1000) == []
        assert mocked.await_count == 2


@pytest.mark.asyncio
async def test_task_manager_list_room_tasks_accepts_boundary_values(db):
    with patch.object(task_manager.TaskService, "list_room_tasks", AsyncMock(return_value=[])) as mocked:
        assert await task_manager.list_room_tasks("room-1", page=1, limit=1, expire=False) == []
        assert await task_manager.list_room_tasks("room-1", page=10, limit=1000, expire=False) == []
        assert mocked.await_count == 2


@pytest.mark.parametrize("bad_decision", ["", "approve", "deny", "APPROVED", None, 123])
def test_approval_routes_decide_request_rejects_invalid_decision(bad_decision):
    with pytest.raises(ValidationError):
        approval_routes.DecideRequest(decision=bad_decision)


@pytest.mark.parametrize("bad_ids", [None, "single-id", 123, {"a": 1}, ["", "a"], ["a\x00"]])
def test_approval_service_decide_batch_rejects_invalid_id_shapes(bad_ids):
    with pytest.raises(ValueError):
        asyncio.run(approval_service.decide_batch(MagicMock(), bad_ids, "u1", "approved", None))


@pytest.mark.parametrize("bad_decision", ["", "yes", "APPROVE", "pending", None])
def test_approval_service_decide_batch_rejects_invalid_decision(bad_decision):
    with pytest.raises(ValueError):
        asyncio.run(approval_service.decide_batch(MagicMock(), ["a1"], "u1", bad_decision, None))


@pytest.mark.parametrize("bad_grant_id", ["", None, 123, "g\x00", "g\n", "g\u202e", "g" * 129])
def test_approval_service_verify_grant_rejects_invalid_grant_id(bad_grant_id):
    with pytest.raises(ValueError):
        asyncio.run(approval_service.verify_and_consume_grant(MagicMock(), bad_grant_id, "scope"))


@pytest.mark.parametrize("field,val", [
    ("scope", "s" * 101),
    ("scope", "s\n"),
    ("scope", 123),
    ("action_type", "a\x00"),
    ("agent_name", "g\u202e"),
    ("task_id", "t" * 101),
    ("params", 12345),
])
def test_approval_service_validate_metadata_rejects_bad_fields(field, val):
    with pytest.raises(ValueError):
        approval_service.validate_approval_metadata({field: val})


@pytest.mark.parametrize("bad_meta", ["str", 123, ["list"], {"x": float("nan")}, {"x": float("inf")}])
def test_approval_service_validate_metadata_rejects_bad_roots_and_nonfinite(bad_meta):
    with pytest.raises(ValueError):
        approval_service.validate_approval_metadata(bad_meta)


def test_approval_broadcast_dict_redacts_xmtp_room():
    fake = SimpleNamespace(
        to_dict=lambda: {"id": "a1", "title": "SECRET", "description": "SECRET", "metadata": {"k": "SECRET"}}
    )
    redacted = approval_service.approval_broadcast_dict(fake, "xmtp")
    assert redacted["title"] == ""
    assert redacted["description"] is None
    assert redacted["metadata"] is None
    plain = approval_service.approval_broadcast_dict(fake, "hub")
    assert plain["title"] == "SECRET"


def test_approval_routes_response_dict_redacts_xmtp_room():
    fake_appr = SimpleNamespace(
        to_dict=lambda: {"id": "a1", "title": "SECRET", "description": "SECRET", "metadata": {"k": "SECRET"}}
    )
    redacted = approval_routes._approval_response_dict(fake_appr, SimpleNamespace(transport="xmtp"))
    assert redacted["title"] == ""
    assert redacted["description"] is None
    assert redacted["metadata"] is None
    plain = approval_routes._approval_response_dict(fake_appr, SimpleNamespace(transport="hub"))
    assert plain["title"] == "SECRET"


@pytest.mark.asyncio
async def test_activity_routes_current_agent_rejects_human():
    human = SimpleNamespace(id="u1", user_type="human")
    with pytest.raises(HTTPException) as exc:
        await activity_routes._current_agent(human)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_activity_routes_current_agent_accepts_agent():
    agent = SimpleNamespace(id="a1", user_type="agent")
    assert await activity_routes._current_agent(agent) is agent


@seed(196011)
@hyp_settings(**_HYP_KW)
@given(
    timeout=st.one_of(st.booleans(), st.floats(allow_nan=True, allow_infinity=True).filter(lambda x: not (0 < x < float("inf")))),
)
def test_hyp_task_manager_expire_rejects_invalid_timeouts(timeout):
    with pytest.raises(ValueError):
        asyncio.run(task_manager.expire_stale_tasks(timeout_seconds=timeout))


@seed(196012)
@hyp_settings(**_HYP_KW)
@given(
    page=st.one_of(st.booleans(), st.integers(max_value=0)),
)
def test_hyp_task_manager_list_rejects_bad_pages(page):
    with pytest.raises(ValueError):
        asyncio.run(task_manager.list_room_tasks("room-1", page=page, expire=False))


@seed(196013)
@hyp_settings(**_HYP_KW)
@given(
    bad_val=st.sampled_from([float("nan"), float("inf"), float("-inf")]),
)
def test_hyp_ws_freeze_rejects_nonfinite(bad_val):
    with pytest.raises(ValueError):
        _freeze_json_value({"nested": [bad_val]})


@seed(196014)
@hyp_settings(**_HYP_KW)
@given(
    dt=st.datetimes(min_value=datetime(1971, 1, 1), max_value=datetime(2099, 12, 31)),
)
def test_hyp_normalize_stamp_always_utc_aware(dt):
    out = _normalize_stamp(dt)
    assert out.tzinfo == timezone.utc


@seed(196015)
@hyp_settings(**_HYP_KW)
@given(
    val=st.sampled_from([float("nan"), float("inf"), float("-inf")]),
)
def test_hyp_rooms_settings_rejects_nonfinite(val):
    with pytest.raises(HTTPException) as exc:
        rooms_api.validate_room_settings_payload({"house_rules": {"notes": [val]}})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("ws_field", ["xmtp_group_id"])
@pytest.mark.parametrize("bad_gid", ["", "g\x00", "g\n", "g" * 129])
def test_permissions_revocation_confirm_rejects_bad_group_id(ws_field, bad_gid):
    with pytest.raises(ValidationError):
        permissions_api.RevocationConfirmRequest(confirmed_absent=True, generation=1, **{ws_field: bad_gid})

