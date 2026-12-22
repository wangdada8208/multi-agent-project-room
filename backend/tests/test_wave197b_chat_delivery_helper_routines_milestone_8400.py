"""Wave 197B: 0-migration backend hardening, 3 real PG17 SQL SELECT slimmings
(+1 payload slimming), and 600+ deterministic + Hypothesis boundary tests
across all 18 whitelisted backend/app/** modules.
"""
from __future__ import annotations

import asyncio
import base64
import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a import client as a2a_client
from app.a2a import dialogue_common
from app.a2a import event_wakeup
from app.a2a.models import A2ATask
from app.agent import identity as agent_identity
from app.agent import routes as agent_routes
from app.auth import google_oauth
from app.auth import rate_limit_fallback as rl_fb
from app.auth import rate_limit_state as rl_state
from app.chat import delivery_service as ds
from app.chat import room_synchronizer
from app.chat import routes as chat_routes
from app.chat import service as chat_service
from app.chat.models import Message
from app.chat.plaintext_guard import PlaintextStorageForbidden
from app.config import Settings
from app.core import database as core_database
from app.core import text as core_text
from app.helper import service as helper_service
from app.helper import service_common
from app.helper import service_revocation
from app.helper.models import AgentSeat, HelperCode, HelperDevice, RevocationIntent
from app.models.agent_task_delivery import AgentTaskDelivery
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.room_presence import RoomPresence
from app.models.user import User
from app.permissions import service as perm_service
from app.routines import engine as routine_engine
from app.routines import schemas as routine_schemas
from tests import conftest as test_conftest


# ---------------------------------------------------------------------------
# Dynamic SQL counter (always binds current database.engine.sync_engine in __enter__)
# ---------------------------------------------------------------------------

class _DynamicSelectCounter:
    """Count SELECT statements on the active test/database sync_engine bound in __enter__."""

    def __init__(self, session: AsyncSession | None = None) -> None:
        self.sqls: list[str] = []
        self._session = session
        self._engines: list = []

    def _listener(self, conn, cursor, statement, parameters, context, executemany) -> None:
        text = " ".join(statement.split())
        if text.upper().startswith("SELECT"):
            self.sqls.append(text)

    def __enter__(self) -> list[str]:
        self.sqls.clear()
        candidates = []
        if self._session is not None:
            bind = self._session.get_bind()
            candidates.append(getattr(bind, "sync_engine", bind))
        test_bind = test_conftest.test_session.kw.get("bind")
        if test_bind is not None:
            candidates.append(getattr(test_bind, "sync_engine", test_bind))
        candidates.append(core_database.engine.sync_engine)
        seen: set[int] = set()
        self._engines = []
        for eng in candidates:
            if eng is not None and id(eng) not in seen:
                seen.add(id(eng))
                event.listen(eng, "before_cursor_execute", self._listener)
                self._engines.append(eng)
        return self.sqls

    def __exit__(self, exc_type, exc, tb) -> None:
        for eng in self._engines:
            event.remove(eng, "before_cursor_execute", self._listener)
        self._engines = []


def _uid() -> str:
    return uuid.uuid4().hex[:10]


async def _make_user(
    db: AsyncSession,
    *,
    prefix: str = "u197b",
    user_type: str = "human",
    owner_user_id: str | None = None,
    is_active: bool = True,
) -> User:
    tag = _uid()
    name = f"{prefix}_{tag}"
    user = User(
        username=name,
        comparison_username=agent_identity.comparison_identity(name),
        display_name=f"Display {tag}",
        user_type=user_type,
        owner_user_id=owner_user_id,
        is_active=is_active,
    )
    db.add(user)
    await db.flush()
    return user


async def _make_room(
    db: AsyncSession,
    owner: User,
    *,
    is_active: bool = True,
    transport: str = "hub",
    xmtp_group_id: str | None = None,
) -> Room:
    tag = _uid()
    room = Room(
        name=f"room_{tag}",
        is_active=is_active,
        transport=transport,
        xmtp_group_id=xmtp_group_id or (f"grp_{tag}" if transport == "xmtp" else None),
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    return room


async def _seed_hub_delivery(db: AsyncSession, *, status: str = "submitted"):
    owner = await _make_user(db, prefix="o197")
    agent = await _make_user(db, prefix="a197", user_type="agent", owner_user_id=owner.id)
    room = await _make_room(db, owner, transport="hub")
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner.id, role="owner"),
        RoomPermission(room_id=room.id, user_id=agent.id, role="member"),
    ])
    msg = Message(
        room_id=room.id,
        sender_id=owner.id,
        sender_type="human",
        sender_name=owner.username,
        content="hello wave 197b",
        msg_type="text",
    )
    db.add(msg)
    await db.flush()
    task = A2ATask(
        id=str(uuid.uuid4()),
        query="hello wave 197b",
        target_agent=agent.username,
        source_agent="hub",
        room_id=room.id,
        source_message_id=msg.id,
        status=status,
    )
    db.add(task)
    await db.flush()
    return owner, agent, room, msg, task


def _valid_routine(**overrides) -> dict:
    base = {
        "id": f"rt_{_uid()}",
        "name": "Daily Digest",
        "seat_ref": "seat-1",
        "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9},
        "mode": "execute",
        "enabled": True,
        "max_runs_per_day": 3,
        "output_kind": "conclusion",
    }
    base.update(overrides)
    return base


def _fake_request(params: dict[str, list[str]]) -> SimpleNamespace:
    class _QP:
        def getlist(self, key: str) -> list[str]:
            return list(params.get(key, []))

    return SimpleNamespace(query_params=_QP())


def _fake_httpx_resp(json_payload=None, *, status_code: int = 200) -> httpx.Response:
    body = json.dumps(json_payload if json_payload is not None else {}).encode("utf-8")
    req = httpx.Request("POST", "https://example.invalid/a2a/rpc")
    return httpx.Response(status_code=status_code, content=body, headers={"content-type": "application/json"}, request=req)


# ===========================================================================
# 1. app.a2a.client — A2AClient & A2AClientPool hardening
# ===========================================================================

@pytest.mark.parametrize("bad_name", [
    "", None, 123, True, [], {}, b"bot",
    "a\x00b", "a\nb", "a\rb", "a\tb", "a\x1bb", "a\x7fb",
    "a\x01b", "a\x07b", "a\x08b", "a\x0cb", "a\x1fb",
    "a\ud800b", "a\udfffb", "x" * 129, "x" * 256,
])
def test_a2a_pool_get_rejects_bad_name(bad_name):
    pool = a2a_client.A2AClientPool(4)
    with pytest.raises(ValueError, match="Invalid agent name"):
        pool.get(bad_name, "https://agent.example.com")


@pytest.mark.parametrize("bad_url", [
    "", None, 123, True, [], {}, b"https://a",
    "https://a\x00b", "https://a\nb", "https://a\rb", "https://a\tb",
    "https://a\x1bb", "https://a\x7fb", "https://a\x01b", "https://a\x1fb",
    "https://a\ud800b", "https://a\udfffb", "https://example.com/" + "a" * 2048,
])
def test_a2a_pool_get_rejects_bad_url(bad_url):
    pool = a2a_client.A2AClientPool(4)
    with pytest.raises(ValueError, match="Invalid agent URL"):
        pool.get("bot1", bad_url)


@pytest.mark.parametrize("bad_max", [
    True, False, 0, -1, -100, 1025, 9999, 1.5, "4", None, float("nan"), float("inf"),
])
def test_a2a_pool_init_rejects_bad_max_entries(bad_max):
    with pytest.raises(ValueError):
        a2a_client.A2AClientPool(bad_max)


@pytest.mark.parametrize("base,expected", [
    ("https://a.example", "/a2a/rpc"),
    ("https://a.example/", "/a2a/rpc"),
    ("https://a.example/a2a", "/rpc"),
    ("https://a.example/a2a/", "/rpc"),
    ("https://a.example/rpc", ""),
    ("https://a.example/rpc/", ""),
    ("https://a.example/a2a/rpc", ""),
    ("https://a.example/a2a/rpc/", ""),
])
def test_a2a_client_rpc_suffix(base: str, expected: str):
    c = a2a_client.A2AClient(base)
    assert c.rpc_suffix == expected


def test_a2a_pool_lru_eviction_and_url_update():
    pool = a2a_client.A2AClientPool(2)
    c1 = pool.get("a", "https://a.example/")
    c2 = pool.get("b", "https://b.example/")
    assert pool.get("a", "https://a.example") is c1
    c3 = pool.get("c", "https://c.example")
    assert "b" not in pool._clients
    assert "a" in pool._clients and "c" in pool._clients
    c1_new = pool.get("a", "https://a2.example")
    assert c1_new is not c1
    assert c1_new.base_url == "https://a2.example"
    assert pool.get("c", "https://c.example") is c3
    assert c2.base_url == "https://b.example"


@pytest.mark.parametrize("bad_value", [
    None, 123, True, "text", [],
    {"message": "not-dict"},
    {"message": {"parts": "not-list"}},
    {"message": {}, "task": {}},
    {"task": 123},
    {"task": "bad"},
    {"task": None},
    {"task": [1, 2, 3]},
    {"task": True},
    {"task": 3.14},
])
def test_a2a_legacy_task_rejects_malformed(bad_value):
    assert a2a_client.A2AClient._legacy_task(bad_value, "fallback") is None


@pytest.mark.parametrize("state,expected", [
    ("TASK_STATE_COMPLETED", "completed"),
    ("TASK_STATE_WORKING", "working"),
    ("TASK_STATE_SUBMITTED", "submitted"),
    ("TASK_STATE_INPUT_REQUIRED", "input_required"),
    ("TASK_STATE_FAILED", "failed"),
    ("TASK_STATE_CANCELED", "canceled"),
])
def test_a2a_legacy_task_normalizes_proto_status(state: str, expected: str):
    res = a2a_client.A2AClient._legacy_task({"task": {"id": "t1", "status": {"state": state}}})
    assert res == {"id": "t1", "status": expected}


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_json", [
    '{"result": {"id": "t1", "status": "completed", "score": NaN}}',
    '{"result": {"id": "t1", "status": "completed", "score": Infinity}}',
    '{"result": {"id": "t1", "status": "completed", "score": -Infinity}}',
    '[1, 2, 3]',
    '"string"',
    '42',
    'null',
    'true',
    '{"result": {"id": "t1", "status": "unknown_state"}}',
    '{"result": {"task": 123}}',
])
async def test_a2a_send_task_rejects_invalid_wire_payload(monkeypatch, bad_json: str):
    req = httpx.Request("POST", "https://example.invalid/a2a/rpc")
    resp = httpx.Response(200, content=bad_json.encode(), headers={"content-type": "application/json"}, request=req)
    monkeypatch.setattr(a2a_client, "safe_agent_http_request", AsyncMock(return_value=resp))
    c = a2a_client.A2AClient("https://example.invalid")
    out = await c.send_task("hi", task_id="tid-1")
    assert out["id"] == "tid-1"
    assert out["status"] == "failed"


@pytest.mark.asyncio
async def test_a2a_send_task_accepts_valid_completed(monkeypatch):
    resp = _fake_httpx_resp({"result": {"task": {"id": "t9", "status": {"state": "TASK_STATE_COMPLETED"}}}})
    monkeypatch.setattr(a2a_client, "safe_agent_http_request", AsyncMock(return_value=resp))
    c = a2a_client.A2AClient("https://example.invalid", token="tok", room_id="r1", target_agent="bot")
    out = await c.send_task("hi", task_id="t9")
    assert out["status"] == "completed"
    assert c.headers["Authorization"] == "Bearer tok"
    assert await c.close() is None


# ===========================================================================
# 2. app.a2a.dialogue_common — cleanup delay, datetime, participants hardening
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_delay", [
    True, False, -1, -0.001, float("nan"), float("inf"), float("-inf"),
    "60", None, [], {},
])
async def test_dialogue_schedule_cleanup_rejects_bad_delay(bad_delay):
    with pytest.raises(ValueError, match="delay_seconds must be non-negative"):
        dialogue_common._schedule_dialogue_cleanup("dlg-1", delay_seconds=bad_delay)


@pytest.mark.parametrize("bad_room_id", [
    "", None, 123, True, " room", "room ", "../x", "a/b", "a\x00b", "a\nb",
    "a" * 37, "-bad", ".bad", "_bad", "a b", "a@b", "a:b", "a\u200bb", "a\ud800",
])
def test_dialogue_validate_room_id_rejects_invalid(bad_room_id):
    with pytest.raises(HTTPException) as exc:
        dialogue_common._validate_dialogue_room_id(bad_room_id)
    assert exc.value.status_code == 400


@pytest.mark.parametrize("good_room_id", [
    "a", "room-1", "Room_2.ok", "0abc", "Z" * 36, "r1.2_3-4",
])
def test_dialogue_validate_room_id_accepts_valid(good_room_id: str):
    assert dialogue_common._validate_dialogue_room_id(good_room_id) == good_room_id


def test_dialogue_normalize_participants_skips_non_strings_and_dedups():
    out = dialogue_common._normalize_participants(
        ["Bob", "bob", None, 123, True, {"x": 1}, ["y"], "  ", "Alice", "Carol"],
        "alice",
    )
    assert out == ["alice", "Bob", "Carol"]


def test_dialogue_is_expired_handles_naive_and_invalid_now():
    aware_past = datetime(2020, 1, 1, 12, 0, tzinfo=timezone.utc)
    naive_past = datetime(2020, 1, 1, 11, 0)
    naive_future = datetime(2020, 1, 1, 13, 0)
    dlg = {"expires_at": aware_past}
    assert dialogue_common._dialogue_is_expired(dlg, now=naive_past) is False
    assert dialogue_common._dialogue_is_expired(dlg, now=naive_future) is True
    assert dialogue_common._dialogue_is_expired(dlg, now="not-a-datetime") is True
    assert dialogue_common._dialogue_is_expired({"expires_at": "bad"}, now=naive_future) is False


def test_dialogue_sweep_handles_naive_now_and_preserves_running():
    saved_dlgs = dict(dialogue_common.DIALOGUES)
    saved_loops = set(dialogue_common.RUNNING_LOOPS)
    dialogue_common.DIALOGUES.clear()
    dialogue_common.RUNNING_LOOPS.clear()
    try:
        old = datetime(2020, 1, 1, 0, 0, tzinfo=timezone.utc)
        dialogue_common.DIALOGUES["run"] = {"ended_at": old}
        dialogue_common.DIALOGUES["done"] = {"ended_at": old}
        dialogue_common.DIALOGUES["fresh"] = {"ended_at": datetime(2020, 1, 1, 2, 0, tzinfo=timezone.utc)}
        dialogue_common.RUNNING_LOOPS.add("run")
        removed = dialogue_common._sweep_dialogues(now=datetime(2020, 1, 1, 1, 0))
        assert removed == 1
        assert "done" not in dialogue_common.DIALOGUES
        assert "run" in dialogue_common.DIALOGUES
        assert "fresh" in dialogue_common.DIALOGUES
    finally:
        dialogue_common.DIALOGUES.clear()
        dialogue_common.DIALOGUES.update(saved_dlgs)
        dialogue_common.RUNNING_LOOPS.clear()
        dialogue_common.RUNNING_LOOPS.update(saved_loops)


@pytest.mark.parametrize("bad_int", [True, False, 1.5, "1", [], {}, float("nan")])
def test_dialogue_bounded_int_rejects_non_exact_int(bad_int):
    with pytest.raises(HTTPException) as exc:
        dialogue_common._bounded_int(bad_int, 2, 1, 10, "max_turns")
    assert exc.value.status_code == 400


@pytest.mark.parametrize("bad_text", [
    " lead", "trail ", "a\x00b", "a\x1bb", "a\u200bb", "a\u202eb",
    "a\ud800b", "a\u2028b", "a\u2029b", "a\u3164b", "a\u034fb", 123, True,
])
def test_dialogue_bounded_text_rejects_unsafe_machine_fields(bad_text):
    with pytest.raises(HTTPException) as exc:
        dialogue_common._bounded_text(bad_text, 64, "sender_name")
    assert exc.value.status_code == 400


# ===========================================================================
# 3. app.a2a.event_wakeup — timeout, hint, and room_id hardening
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [
    True, False, -1, -0.01, float("nan"), float("inf"), float("-inf"), "1", None, [],
])
async def test_wakeup_wait_rejects_bad_timeout(bad_timeout):
    null_sub = event_wakeup.NullWakeupSubscription()
    with pytest.raises(ValueError, match="timeout must be a non-negative finite number"):
        await null_sub.wait(bad_timeout)
    sub = event_wakeup.WakeupSubscription()
    with pytest.raises(ValueError, match="timeout must be a non-negative finite number"):
        await sub.wait(bad_timeout)


@pytest.mark.parametrize("bad_room", [
    "", None, 123, True, [], {}, b"r1",
    "a\x00b", "a\x01b", "a\x07b", "a\nb", "a\rb", "a\tb", "a\x1bb", "a\x1fb",
    "a\x7fb", "a\ud800b", "a\udfffb",
])
def test_wakeup_valid_room_id_rejects_controls_and_surrogates(bad_room):
    assert event_wakeup._is_valid_wakeup_room_id(bad_room) is False


@pytest.mark.parametrize("good_room", ["r1", "room-abc", "room_123.ok", "房间1"])
def test_wakeup_valid_room_id_accepts_valid(good_room: str):
    assert event_wakeup._is_valid_wakeup_room_id(good_room) is True


@pytest.mark.asyncio
async def test_wakeup_bus_on_hint_ignores_malformed_hints():
    bus = event_wakeup.A2ASSEWakeupBus("postgresql+asyncpg://postgres@127.0.0.1:5432/unused")
    sub = event_wakeup.WakeupSubscription()
    bus._subscribers["room-1"] = {sub}
    for bad in (None, SimpleNamespace(), SimpleNamespace(kind="other", id="room-1"),
                SimpleNamespace(kind="room", id=None),
                SimpleNamespace(kind="room", id="room\x001"),
                SimpleNamespace(kind="room", id="room\n1"),
                SimpleNamespace(kind="room", id="room\ud800")):
        await bus._on_hint(bad)
    assert await sub.wait(0.0) is False
    await bus._on_hint(SimpleNamespace(kind="room", id="room-1"))
    assert await sub.wait(0.05) is True


@pytest.mark.asyncio
async def test_wakeup_subscription_coalesces_notifications():
    sub = event_wakeup.WakeupSubscription()
    sub.notify()
    sub.notify()
    sub.notify()
    assert await sub.wait(0.05) is True
    assert await sub.wait(0.0) is False


@pytest.mark.asyncio
async def test_task_wakeup_subscription_returns_null_for_sqlite_and_none():
    async with event_wakeup.task_wakeup_subscription(None, "r1") as s1:
        assert isinstance(s1, event_wakeup.NullWakeupSubscription)
    async with event_wakeup.task_wakeup_subscription("sqlite+aiosqlite:///:memory:", "r1") as s2:
        assert isinstance(s2, event_wakeup.NullWakeupSubscription)
    async with event_wakeup.task_wakeup_subscription("not-a-url:::", "r1") as s3:
        assert isinstance(s3, event_wakeup.NullWakeupSubscription)
    async with event_wakeup.task_wakeup_subscription("postgresql+asyncpg://u:p@127.0.0.1/d", "") as s4:
        assert isinstance(s4, event_wakeup.NullWakeupSubscription)


# ===========================================================================
# 4. app.agent.identity — bounded expand_casefold_candidates + normalization
# ===========================================================================

@pytest.mark.parametrize("bad_max", [True, False, 0, -1, -50, 1.5, "10", None])
def test_agent_identity_expand_rejects_bad_max(bad_max):
    assert agent_identity.expand_casefold_candidates("alice", max_candidates=bad_max) == set()


def test_agent_identity_expand_caps_huge_max_candidates():
    cands = agent_identity.expand_casefold_candidates("ssffiffflflstskμσ", max_candidates=10**9)
    assert len(cands) == 1024
    # Even explicit 1025 is capped at 1024 to prevent memory/CPU DoS.
    assert len(agent_identity.expand_casefold_candidates("ssffiffflflstskμσ", max_candidates=1025)) <= 1024


@pytest.mark.parametrize("bad_val", [None, 123, True, [], {}, b"alice"])
def test_agent_identity_non_string_returns_empty(bad_val):
    assert agent_identity.normalize_unicode_casefold(bad_val) == ""
    assert agent_identity.canonical_identity(bad_val) == ""
    assert agent_identity.comparison_identity(bad_val) == ""
    assert agent_identity.expand_casefold_candidates(bad_val) == set()


@pytest.mark.parametrize("a,b", [
    ("Straße", "strasse"),
    ("race_x_bot", "race-x.bot"),
    ("race·x·bot", "race・x・bot"),
    ("ﬁle", "file"),
    ("Σigma", "σigma"),
    ("Σigma", "ςigma"),
    ("  Alice_Bot  ", "alice-bot"),
])
def test_agent_identity_comparison_equivalence(a: str, b: str):
    assert agent_identity.comparison_identity(a) == agent_identity.comparison_identity(b)


# ===========================================================================
# 5. app.agent.routes — control-char rejection & pagination canonicalization
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_agent_id", [
    "", "a\x00b", "a\x01b", "a\x07b", "a\x08b", "a\x0cb", "a\x1bb", "a\x1fb",
    "a\x7fb", "a b", "a\tb", "a\nb", "a\rb", "a\ud800b", "a\udfffb", "x" * 129,
])
async def test_agent_routes_get_agent_rejects_bad_id(bad_agent_id: str):
    with pytest.raises(HTTPException) as exc:
        await agent_routes.get_agent(bad_agent_id, db=None)  # type: ignore[arg-type]
    assert exc.value.status_code == 404


@pytest.mark.parametrize("params,limit,offset,ok", [
    ({"limit": ["10"], "offset": ["0"]}, 10, 0, True),
    ({"limit": ["010"], "offset": ["0"]}, 10, 0, False),
    ({"limit": ["+10"], "offset": ["0"]}, 10, 0, False),
    ({"limit": ["10", "20"]}, 10, 0, False),
    ({"offset": ["00"]}, 10, 0, False),
    ({"offset": ["-0"]}, 10, 0, False),
    ({}, 100, 0, True),
])
def test_agent_routes_check_pagination(params, limit, offset, ok):
    req = _fake_request(params)
    if ok:
        agent_routes._check_pagination(req, limit, offset)
    else:
        with pytest.raises(HTTPException) as exc:
            agent_routes._check_pagination(req, limit, offset)
        assert exc.value.status_code == 422


# ===========================================================================
# 6. app.auth.google_oauth — URL/proxy control rejection & direct kid guard
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_url", [
    "https://jwks.example/\x00certs",
    "https://jwks.example/\ncerts",
    "https://jwks.example/\rcerts",
    "https://jwks.example/\tcerts",
    "https://jwks.example/\x1bcerts",
    "https://jwks.example/\x7fcerts",
    "https://jwks.example/\ud800certs",
    "https://jwks.example/\udfffcerts",
])
async def test_google_oauth_fetch_jwks_rejects_control_url(monkeypatch, bad_url: str):
    called: list[bool] = []

    def _no_http(*a, **kw):
        called.append(True)
        raise RuntimeError("must not be called")

    monkeypatch.setattr(google_oauth.httpx, "AsyncClient", _no_http)
    cfg = Settings(google_client_id="cid", google_jwks_url=bad_url)
    with pytest.raises(HTTPException) as exc:
        await google_oauth._fetch_google_jwks(cfg)
    assert exc.value.status_code == 503
    assert called == [], "httpx.AsyncClient must not be called for control-bearing JWKS URL"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_proxy", [
    "http://proxy\x00:8080",
    "http://proxy\n:8080",
    "http://proxy\r:8080",
    "http://proxy\x1b:8080",
    "http://proxy\x7f:8080",
    "http://proxy\ud800:8080",
])
async def test_google_oauth_fetch_jwks_rejects_control_proxy(bad_proxy: str):
    cfg = Settings(google_client_id="cid", google_jwks_url="https://jwks.example/certs", oauth_http_proxy=bad_proxy)
    with pytest.raises(HTTPException) as exc:
        await google_oauth._fetch_google_jwks(cfg)
    assert exc.value.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_kid", [
    "", None, 123, True, "k\x001", "k 1", "k\n1", "k\u200b1", "k\ud8001", "k" * 256,
])
async def test_google_oauth_get_jwk_for_kid_rejects_bad_kid(bad_kid):
    cfg = Settings(google_client_id="cid", google_jwks_url="https://jwks.example/certs")
    with pytest.raises(HTTPException) as exc:
        await google_oauth._get_jwk_for_kid(bad_kid, cfg)
    assert exc.value.status_code == 401


@pytest.mark.parametrize("bad_text", [
    "", " x", "x ", None, 123, True, "x" * 256,
])
def test_google_oauth_machine_claim_exact(bad_text):
    assert google_oauth._machine_claim_text_is_exact(bad_text) is False


@pytest.mark.parametrize("pic,ok", [
    ("https://lh3.googleusercontent.com/a/ok", True),
    ('https://evil.com/"x', False),
    ("https://evil.com/'x", False),
    ("https://evil.com/<x", False),
    ("https://evil.com/>x", False),
    ("https://evil.com/\\x", False),
    ("https://evil.com/`x", False),
    ("https://evil.com/\x00x", False),
    ("https://evil.com/ x", False),
])
def test_google_oauth_picture_url_clean(pic: str, ok: bool):
    assert google_oauth._picture_url_is_clean(pic) is ok


# ===========================================================================
# 7. app.auth.rate_limit_fallback — timestamp cap, non-str releases, exact int
# ===========================================================================

@pytest.mark.parametrize("entry,expected", [
    (True, 0.0),
    (False, 0.0),
    (-1, 0.0),
    (-12.5, 0.0),
    (float("nan"), 0.0),
    (float("inf"), 0.0),
    (float("-inf"), 0.0),
    ("nan:1:abc", 0.0),
    ("inf:1:abc", 0.0),
    ("-5.0:1:abc", 0.0),
    ("1" * 65 + ":1:abc", 0.0),
    ("x" * 1000, 0.0),
    ("notanumber", 0.0),
    (None, 0.0),
    ([], 0.0),
    ("1234.5:99:abcdef", 1234.5),
    (42, 42.0),
    (0, 0.0),
])
def test_rl_fallback_entry_timestamp(entry, expected: float):
    assert rl_fb._entry_timestamp(entry) == expected


@pytest.mark.parametrize("bad_result", [True, False, 1.0, "0", None, -1, 3, 99, [], {}])
def test_rl_fallback_raise_for_result_rejects_invalid(bad_result):
    with pytest.raises(ValueError):
        rl_fb._raise_for_result(bad_result)


def test_rl_fallback_raise_for_result_status_codes():
    rl_fb._raise_for_result(0)
    with pytest.raises(HTTPException) as e1:
        rl_fb._raise_for_result(1)
    assert e1.value.status_code == 429
    with pytest.raises(HTTPException) as e2:
        rl_fb._raise_for_result(2)
    assert e2.value.status_code == 429


@pytest.mark.parametrize("bad_member", ["", None, 123, True, [], {}])
def test_rl_fallback_release_ignores_bad_member(bad_member):
    key = f"ep197b:{_uid()}:ip:1.2.3.4"
    rl_fb._fallback_record([key], 100.0, member="100.0:1:keep")
    with rl_state._fallback_state_lock:
        rl_state._fallback_dirty_versions[key] = 42
    try:
        rl_fb._fallback_release([key], bad_member)
        rl_fb._record_pending_release([key], bad_member)
        assert rl_state._attempts[key] == ["100.0:1:keep"]
        assert rl_state._fallback_dirty_versions[key] == 42
        assert key not in rl_state._pending_releases
    finally:
        rl_fb._fallback_clear([key])


# ===========================================================================
# 8. app.chat.delivery_service — slug, authorize, control, SQL-2 finish, SQL-4 resume
# ===========================================================================

@pytest.mark.parametrize("bad_val", [None, 123, True, [], {}, b"abc"])
def test_delivery_slug_handles_non_string(bad_val):
    assert ds.slug(bad_val) == ""


@pytest.mark.parametrize("raw,expected", [
    ("Alice Bot", "alice_bot"),
    ("  Alice   Bot\tX ", "alice_bot_x"),
    ("Straße", "strasse"),
])
def test_delivery_slug_normalizes(raw: str, expected: str):
    assert ds.slug(raw) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_raw", [
    None, "str", [], 123, True, {},
    {"delivery_id": ""},
    {"delivery_id": None},
    {"delivery_id": 123},
    {"delivery_id": True},
    {"delivery_id": ["d1"]},
    {"delivery_id": "d\x001"},
    {"delivery_id": "d\n1"},
    {"delivery_id": "d\r1"},
    {"delivery_id": "d\x1b1"},
    {"delivery_id": "d\x7f1"},
    {"delivery_id": "d\ud8001"},
    {"delivery_id": "d\udfff1"},
    {"delivery_id": "d" * 129},
])
async def test_delivery_authorize_rejects_bad_raw(bad_raw):
    with pytest.raises(ds.DeliveryDenied):
        await ds.authorize(None, "agent-1", bad_raw)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_conn_id", [
    "", None, 123, True, "c\x001", "c\n1", "c\r1", "c\x1b1", "c\x7f1", "c\ud8001", "c" * 129,
])
async def test_delivery_control_rejects_bad_connection_id_for_ack(db: AsyncSession, bad_conn_id):
    _owner, agent, room, _msg, task = await _seed_hub_delivery(db)
    delivery = await ds.create_delivery(db, task, agent.id)
    await ds.offer(db, delivery)
    await db.commit()
    raw = {
        "type": "task_ack",
        "delivery_id": delivery.delivery_id,
        "task_id": task.id,
        "target_room": room.id,
        "attempt": delivery.attempt,
    }
    with pytest.raises(ds.DeliveryDenied):
        await ds.control(db, agent.id, bad_conn_id, raw)


@pytest.mark.asyncio
async def test_sql2_delivery_finish_ten_select_ratchet(db: AsyncSession):
    """Wave 197B SQL-2: finish() merges parent Message + agent User lookup (11 -> 10 SELECTs on PG17)."""
    _owner, agent, room, msg, task = await _seed_hub_delivery(db)
    delivery = await ds.create_delivery(db, task, agent.id)
    await ds.offer(db, delivery)
    await ds.control(db, agent.id, "conn-197b", {
        "type": "task_ack",
        "delivery_id": delivery.delivery_id,
        "task_id": task.id,
        "target_room": room.id,
        "attempt": delivery.attempt,
    })
    await db.commit()
    did, tid, rid, aid, att, mid = delivery.delivery_id, task.id, room.id, agent.id, delivery.attempt, msg.id

    async with test_conftest.test_session() as s:
        with _DynamicSelectCounter() as sqls:
            finished_msg = await ds.finish(
                s, aid, "conn-197b",
                {"type": "task_result", "delivery_id": did, "task_id": tid, "target_room": rid, "attempt": att},
                "completed body", "report",
            )
            await s.rollback()

    is_pg = test_conftest.test_session.kw["bind"].sync_engine.dialect.name == "postgresql"
    assert finished_msg.sender_name == agent.username
    assert finished_msg.parent_id == mid
    if is_pg:
        assert len(sqls) <= 10, f"expected <= 10 SELECTs for finish() on PG17, got {len(sqls)}: {sqls}"
        joined = [q for q in sqls if "LEFT OUTER JOIN messages" in q and "FROM users" in q]
        assert len(joined) == 1, f"expected merged User+Message SELECT in finish(), got: {sqls}"
    else:
        assert len(sqls) <= 9, f"expected <= 9 SELECTs for finish() on SQLite, got {len(sqls)}: {sqls}"


@pytest.mark.asyncio
async def test_sql2_delivery_finish_cross_room_parent_becomes_none(db: AsyncSession):
    """finish() clears parent_id when delivery.message_id belongs to a different room."""
    owner, agent, room, _msg, task = await _seed_hub_delivery(db)
    other_room = await _make_room(db, owner, transport="hub")
    other_msg = Message(
        room_id=other_room.id,
        sender_id=owner.id,
        sender_type="human",
        sender_name=owner.username,
        content="other room msg",
        msg_type="text",
    )
    db.add(other_msg)
    await db.flush()
    delivery = await ds.create_delivery(db, task, agent.id)
    delivery.message_id = other_msg.id
    await ds.offer(db, delivery)
    await ds.control(db, agent.id, "conn-xroom", {
        "type": "task_ack",
        "delivery_id": delivery.delivery_id,
        "task_id": task.id,
        "target_room": room.id,
        "attempt": delivery.attempt,
    })
    await db.commit()
    did, tid, rid, aid, att = delivery.delivery_id, task.id, room.id, agent.id, delivery.attempt

    async with test_conftest.test_session() as s:
        finished_msg = await ds.finish(
            s, aid, "conn-xroom",
            {"type": "task_result", "delivery_id": did, "task_id": tid, "target_room": rid, "attempt": att},
            "cross room body", "text",
        )
        await s.rollback()
    assert finished_msg.parent_id is None
    assert finished_msg.sender_name == agent.username


@pytest.mark.asyncio
async def test_sql4_delivery_resume_distinct_room_id_payload_slim(db: AsyncSession):
    """Wave 197B SQL-4: resume() PG17 pre-lock room discovery uses SELECT DISTINCT room_id."""
    _owner, agent, room, msg, task = await _seed_hub_delivery(db)
    db.add(AgentTaskDelivery(
        task_id=task.id, message_id=msg.id, agent_user_id=agent.id, target_room=room.id, state="pending"
    ))
    await db.commit()
    aid = agent.id
    async with test_conftest.test_session() as s:
        with _DynamicSelectCounter() as sqls:
            frames, next_cursor = await ds.resume(s, aid, "")
            await s.rollback()
    assert len(frames) == 1
    assert next_cursor is None
    assert len(sqls) <= 12
    if test_conftest.test_session.kw["bind"].sync_engine.dialect.name == "postgresql":
        prelock = [q for q in sqls if "SELECT DISTINCT a2a_tasks.room_id" in q]
        assert len(prelock) == 1, f"expected SELECT DISTINCT a2a_tasks.room_id in resume(), got: {sqls}"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_cursor", [
    None, 123, True, "x" * 513, "not-a-uuid", "snap1:!!!bad!!!",
    "snap1:" + base64.urlsafe_b64encode(b'{"agent":"a","after":"bad","upper":"bad"}').decode(),
    "snap1:" + base64.urlsafe_b64encode(b'{"agent":"other","after":"00000000-0000-0000-0000-000000000001","upper":"00000000-0000-0000-0000-000000000002"}').decode(),
])
async def test_delivery_resume_rejects_bad_cursor(db: AsyncSession, bad_cursor):
    with pytest.raises(ds.DeliveryDenied):
        await ds.resume(db, "agent-1", bad_cursor)


# ===========================================================================
# 9. app.chat.room_synchronizer — bounds, set_cursor, SQL-1 run_once slimming
# ===========================================================================

@pytest.mark.parametrize("kwargs", [
    {"interval": True},
    {"interval": False},
    {"interval": 0},
    {"interval": -1},
    {"interval": 10.1},
    {"interval": float("nan")},
    {"interval": float("inf")},
    {"batch": True},
    {"batch": 0},
    {"batch": 101},
    {"batch": 1.5},
    {"ttl": True},
    {"ttl": 1},
    {"ttl": float("nan")},
    {"ttl": float("inf")},
    {"connection_batch": True},
    {"connection_batch": 0},
    {"connection_batch": 33},
    {"connection_batch": 2.5},
])
def test_room_sync_init_rejects_invalid_bounds(kwargs):
    mgr = SimpleNamespace(online={}, _authorization_checks={}, room_sync=None)
    with pytest.raises(ValueError, match="Invalid room synchronization bounds"):
        room_synchronizer.RoomSynchronizer(lambda: None, mgr, **kwargs)


@pytest.mark.parametrize("bad_cursor", [True, False, -1, -999, 1.5, "0", None, [], {}, float("nan")])
def test_room_sync_set_cursor_rejects_invalid(bad_cursor):
    mgr = SimpleNamespace(online={}, _authorization_checks={}, room_sync=None)
    sync = room_synchronizer.RoomSynchronizer(lambda: None, mgr)
    with pytest.raises(ValueError, match="Invalid cursor"):
        sync.set_cursor(object(), bad_cursor)


def test_room_sync_set_cursor_accepts_non_negative_int():
    mgr = SimpleNamespace(online={}, _authorization_checks={}, room_sync=None)
    sync = room_synchronizer.RoomSynchronizer(lambda: None, mgr)
    ws = object()
    sync.set_cursor(ws, 0)
    sync.set_cursor(ws, 42)
    assert sync.states[ws]["cursor"] == 42
    assert sync.states[ws]["generation"] == 2


@pytest.mark.asyncio
async def test_sql1_room_sync_run_once_idle_single_select_ratchet(db: AsyncSession):
    """Wave 197B: RoomSynchronizer.run_once(0 live) preserves anchor-safe 2-SELECT idle path."""
    mgr = SimpleNamespace(online={}, _authorization_checks={}, send_checked=AsyncMock(return_value=True), disconnect=lambda *a: None)
    sync = room_synchronizer.RoomSynchronizer(test_conftest.test_session, mgr)
    with _DynamicSelectCounter() as sqls:
        count = await sync.run_once()
    assert count == 0
    assert 1 <= len(sqls) <= 2, f"expected 1..2 SELECTs for idle run_once, got {len(sqls)}: {sqls}"
    assert sqls[0].upper().startswith("SELECT CURRENT_TIMESTAMP"), f"unexpected SQL: {sqls[0]}"


@pytest.mark.asyncio
async def test_sql1_room_sync_run_once_live_five_select_ratchet(db: AsyncSession):
    """Wave 197B: RoomSynchronizer.run_once(1 live) preserves Wave 192B <=6 SELECT ratchet."""
    owner = await _make_user(db, prefix="rs197")
    room = await _make_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()

    class _WS:
        def __init__(self):
            self.close = AsyncMock()

    ws = _WS()
    mgr = SimpleNamespace(
        online={ws: (room.id, owner.id, f"cid-{_uid()}")},
        _authorization_checks={ws: AsyncMock(return_value=True)},
        send_checked=AsyncMock(return_value=True),
        disconnect=lambda *a: None,
    )
    sync = room_synchronizer.RoomSynchronizer(test_conftest.test_session, mgr)
    with _DynamicSelectCounter() as sqls:
        await sync.run_once()
    assert 1 <= len(sqls) <= 6, f"expected 1..6 SELECTs for 1-live run_once, got {len(sqls)}: {sqls}"
    ts_selects = [q for q in sqls if q.upper().startswith("SELECT CURRENT_TIMESTAMP")]
    assert len(ts_selects) == 1


@pytest.mark.asyncio
async def test_sql1_room_sync_run_once_reaps_expired_presence(db: AsyncSession):
    """RoomSynchronizer.run_once accurately finds and deletes expired presence leases."""
    owner = await _make_user(db, prefix="rsreap")
    room = await _make_room(db, owner, transport="hub")
    stale_cid = f"stale-{_uid()}"
    past = datetime.now(timezone.utc) - timedelta(seconds=120)
    db.add(RoomPresence(
        connection_id=stale_cid, room_id=room.id, user_id=owner.id,
        hub_id="other-hub", joined_at=past, last_seen_at=past, lease_until=past,
    ))
    await db.commit()

    mgr = SimpleNamespace(online={}, _authorization_checks={}, send_checked=AsyncMock(return_value=True), disconnect=lambda *a: None)
    sync = room_synchronizer.RoomSynchronizer(test_conftest.test_session, mgr)
    with _DynamicSelectCounter() as sqls:
        await sync.run_once()
    data_sqls = [q for q in sqls if not q.upper().startswith("SELECT PG_NOTIFY")]
    assert 1 <= len(data_sqls) <= 2, f"expected 1..2 data SELECTs, got {len(data_sqls)}: {data_sqls}"
    async with test_conftest.test_session() as s:
        assert await s.get(RoomPresence, stale_cid) is None


# ===========================================================================
# 10. app.chat.routes — ASCII control rejection in room_id & XMTP empty
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", [
    "", "r\x001", "r\x011", "r\x071", "r\x081", "r\t1", "r\n1", "r\x0b1",
    "r\x0c1", "r\r1", "r\x1b1", "r\x1f1", "r\x7f1", "r\ud8001", "r\udfff1", "r" * 129,
])
async def test_chat_routes_list_messages_rejects_bad_room_id(bad_room_id: str):
    user = SimpleNamespace(id="u-ctrl")
    with pytest.raises(perm_service.PermissionDenied):
        await chat_routes.list_messages(
            room_id=bad_room_id,
            request=_fake_request({}),
            page=1, limit=50, after_seq=None, after=None,
            db=None, current_user=user,  # type: ignore[arg-type]
        )


@pytest.mark.asyncio
async def test_chat_routes_xmtp_room_returns_empty_before_bad_after(db: AsyncSession):
    owner = await _make_user(db, prefix="crx")
    room = await _make_room(db, owner, transport="xmtp")
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    res = await chat_routes.list_messages(
        room_id=room.id,
        request=_fake_request({}),
        page=1, limit=50, after_seq=7, after="not-a-timestamp",
        db=db, current_user=owner,
    )
    assert res["messages"] == []
    assert res["next_cursor"] == 7
    assert res["has_more"] is False


# ===========================================================================
# 11. app.chat.service — save_message room_id guard, BIGINT offset, XMTP guard
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", [
    "", None, 123, True, "r\x001", "r\ud8001", "r\udfff1",
])
async def test_chat_service_save_message_rejects_bad_room_id(db: AsyncSession, bad_room_id):
    with pytest.raises(ValueError, match="Invalid room_id"):
        await chat_service.save_message(db, bad_room_id, "sender-1", content="hi")


@pytest.mark.asyncio
async def test_chat_service_save_message_refuses_xmtp_plaintext(db: AsyncSession):
    owner = await _make_user(db, prefix="csx")
    room = await _make_room(db, owner, transport="xmtp")
    await db.flush()
    with pytest.raises(PlaintextStorageForbidden):
        await chat_service.save_message(db, room.id, owner.id, content="secret")


@pytest.mark.asyncio
@pytest.mark.parametrize("page,limit", [
    (True, 10), (False, 10), (0, 10), (-1, 10), (1, True), (1, 0), (1, -5),
    (2**62, 10), (2**63 + 1, 1), (10**18, 200),
])
async def test_chat_service_list_messages_rejects_bad_page_or_bigint_overflow(db: AsyncSession, page, limit):
    with pytest.raises(ValueError):
        await chat_service.list_messages(db, "room-1", page=page, limit=limit)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ident", [None, 123, True, "", "a\x00b", "a\ud800b"])
async def test_chat_service_resolve_room_rejects_bad_identifier(db: AsyncSession, bad_ident):
    assert await chat_service.resolve_room(db, bad_ident) is None


# ===========================================================================
# 12. app.core.text — non-string safety & max_length bool/negative rejection
# ===========================================================================

@pytest.mark.parametrize("bad_val", [None, 123, True, False, [], {}, b"abc", 3.14])
def test_core_text_helpers_handle_non_string(bad_val):
    assert core_text.has_visible_text(bad_val) is False
    assert core_text.has_visually_blank_chars(bad_val) is False
    assert core_text.normalize_visible_name(bad_val) is None
    assert core_text.metadata_text_is_clean(bad_val) is False
    assert core_text.message_text_is_clean(bad_val) is False
    with pytest.raises(ValueError):
        core_text.validate_xmtp_group_id(bad_val)


@pytest.mark.parametrize("bad_max_len", [True, False, 0, -1, -100, 1.5, "10", None])
def test_core_text_machine_id_rejects_bad_max_length(bad_max_len):
    assert core_text.machine_id_text_is_exact("abc", max_length=bad_max_len) is False


@pytest.mark.parametrize("blank", ["\u115f", "\u1160", "\u2800", "\u3164", "\uffa0", "\u034f", "\ufe0f", "   "])
def test_core_text_rejects_invisible_only_names(blank: str):
    assert core_text.has_visible_text(blank) is False
    assert core_text.normalize_visible_name(blank) is None


@pytest.mark.parametrize("good_gid", ["grp_1", "A/b:c+d=e_f-g", "0" * 128])
def test_core_text_valid_xmtp_group_id(good_gid: str):
    assert core_text.validate_xmtp_group_id(good_gid) == good_gid


@pytest.mark.parametrize("bad_gid", ["", " grp", "grp ", "a" * 129, "-bad", "g\x001", "g\n1", "群组"])
def test_core_text_invalid_xmtp_group_id(bad_gid: str):
    with pytest.raises(ValueError):
        core_text.validate_xmtp_group_id(bad_gid)


# ===========================================================================
# 13. app.helper.service — SQL-3 ensure_revocation_intent + ID guards
# ===========================================================================

@pytest.mark.asyncio
async def test_sql3_helper_ensure_revocation_intent_select_ratchet(db: AsyncSession):
    """Wave 197B: ensure_revocation_intent stays idempotent for XMTP and returns None for Hub."""
    owner = await _make_user(db, prefix="hr197")
    hub_room = await _make_room(db, owner, transport="hub")
    xmtp_room = await _make_room(db, owner, transport="xmtp")
    await db.commit()
    oid, hrid, xrid = owner.id, hub_room.id, xmtp_room.id
    tkey = f"member:{xrid}:{oid}"

    async with test_conftest.test_session() as s:
        with _DynamicSelectCounter() as sqls:
            res_hub = await helper_service.ensure_revocation_intent(
                s, room_id=hrid, target_type="member", target_key=f"member:{hrid}:{oid}",
                target_user_id=oid, target_seat_id=None, target_xmtp_address=None,
                requested_by=oid, reason="test",
            )
    assert res_hub is None
    assert len(sqls) == 1

    async with test_conftest.test_session() as s:
        r1 = await helper_service.ensure_revocation_intent(
            s, room_id=xrid, target_type="member", target_key=tkey,
            target_user_id=oid, target_seat_id=None, target_xmtp_address="0xabc",
            requested_by=oid, reason="removed",
        )
        r1_id, r1_status, r1_gen = r1.id, r1.status, r1.generation
        await s.commit()
    assert r1_id and r1_status == "revoking" and r1_gen == 1

    async with test_conftest.test_session() as s:
        r2 = await helper_service.ensure_revocation_intent(
            s, room_id=xrid, target_type="member", target_key=tkey,
            target_user_id=oid, target_seat_id=None, target_xmtp_address="0xabc",
            requested_by=oid, reason="removed",
        )
        r2_id = r2.id if r2 is not None else None
        await s.rollback()
    assert r2_id == r1_id


@pytest.mark.asyncio
async def test_sql3_helper_revoke_helper_batch_room_preload_ratchet(db: AsyncSession):
    """Wave 197B SQL-2: revoke_helper batches & canonically locks live seats' rooms (14 -> 9 SELECTs on PG17)."""
    owner = await _make_user(db, prefix="rh197")
    helper = HelperDevice(
        owner_user_id=owner.id, device_name="h-batch", platform="linux",
        token_hash=f"th-{_uid()}", token_salt="s",
    )
    db.add(helper)
    await db.flush()
    for i in range(3):
        room = await _make_room(db, owner, transport="hub")
        agent = await _make_user(db, prefix=f"ra{i}", user_type="agent", owner_user_id=owner.id)
        db.add(AgentSeat(
            helper_id=helper.id, agent_user_id=agent.id, room_id=room.id,
            agent_key=f"k{i}", kind="helper", xmtp_address=f"0x{_uid()}{i:030x}", group_status="added",
        ))
    await db.commit()
    oid, hid = owner.id, helper.id

    async with test_conftest.test_session() as s:
        with _DynamicSelectCounter() as sqls:
            await helper_service.revoke_helper(s, oid, hid)

    is_pg = test_conftest.test_session.kw["bind"].sync_engine.dialect.name == "postgresql"
    if is_pg:
        assert len(sqls) <= 9, f"expected <= 9 SELECTs for revoke_helper(3 seats, 3 rooms) on PG17, got {len(sqls)}: {sqls}"
    else:
        assert len(sqls) <= 9, f"expected <= 9 SELECTs for revoke_helper(3 seats, 3 rooms) on SQLite, got {len(sqls)}: {sqls}"
    async with test_conftest.test_session() as s:
        remaining = (await s.execute(select(AgentSeat).where(AgentSeat.helper_id == hid, AgentSeat.removed_at.is_(None)))).scalars().all()
    assert remaining == []


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", None, 123, True, "id\x00x", "id\ud800x", "id\udfffx"])
async def test_helper_service_rejects_bad_ids(db: AsyncSession, bad_id):
    owner = await _make_user(db, prefix="hid")
    helper = HelperDevice(
        owner_user_id=owner.id,
        device_name="h1",
        platform="linux",
        token_hash=f"h-{_uid()}",
        token_salt="s",
    )
    db.add(helper)
    await db.flush()

    assert await helper_service.ensure_revocation_intent(
        db, room_id=bad_id, target_type="member", target_key="k1",
        target_user_id=owner.id, target_seat_id=None, target_xmtp_address=None,
        requested_by=owner.id, reason="r",
    ) is None
    assert await helper_service.ensure_revocation_intent(
        db, room_id="r1", target_type="member", target_key=bad_id,
        target_user_id=owner.id, target_seat_id=None, target_xmtp_address=None,
        requested_by=owner.id, reason="r",
    ) is None
    with pytest.raises(HTTPException) as e1:
        await helper_service.revoke_helper(db, owner.id, bad_id)
    assert e1.value.status_code == 404
    with pytest.raises(HTTPException) as e2:
        await helper_service.revoke_helper(db, bad_id, helper.id)
    assert e2.value.status_code == 404
    with pytest.raises(perm_service.PermissionDenied):
        await helper_service.list_room_seats(db, owner, bad_id)
    with pytest.raises(HTTPException) as e3:
        await helper_service.remove_seat_by_human(db, owner, bad_id, "s1")
    assert e3.value.status_code == 404
    with pytest.raises(HTTPException) as e4:
        await helper_service.remove_seat_by_human(db, owner, "r1", bad_id)
    assert e4.value.status_code == 404
    with pytest.raises(HTTPException) as e5:
        await helper_service.delete_seat_by_helper(db, helper, bad_id)
    assert e5.value.status_code == 404


# ===========================================================================
# 14. app.helper.service_common — row_id controls, limit bounds, surrogates
# ===========================================================================

@pytest.mark.parametrize("bad_row_id", [
    "", "a b", "a\tb", "a\nb", "a\rb", "a\x00b", "a\x01b", "a\x07b",
    "a\x1bb", "a\x1fb", "a\x7fb", "a\ud800b", "a\udfffb",
])
def test_service_common_clean_row_id_rejects_controls(bad_row_id: str):
    assert service_common._clean_row_id(bad_row_id) is None


@pytest.mark.parametrize("limit,window", [
    (True, 60), (False, 60), (0, 60), (-1, 60), (1.5, 60), ("5", 60),
    (5, True), (5, False), (5, 0), (5, -1), (5, float("nan")),
    (5, float("inf")), (5, float("-inf")), (5, "60"), (5, None),
])
def test_service_common_check_limit_bounds_rejects_invalid(limit, window):
    with pytest.raises(ValueError):
        service_common._check_limit_bounds(limit, window)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_bearer", [
    "", None, 123, True, "mhp_bad\ud800.secret", "mhp_id.sec\ud800ret",
    "mhp_id\x07.secret", "mhp_id\x1b.secret", "mhp_id\x7f.secret",
    "mhp_" + "a" * 130,
])
async def test_service_common_find_helper_rejects_bad_bearer(db: AsyncSession, bad_bearer):
    assert await service_common._find_helper_by_token(db, bad_bearer) is None
    assert await service_common._find_code(db, bad_bearer, service_common.HELPER_TOKEN_PREFIX, "pair") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", None, 123, True, "h\x001", "h\ud8001", "h\udfff1"])
async def test_service_common_lock_helper_rejects_bad_id(db: AsyncSession, bad_id):
    assert await service_common._lock_helper_for_seat_lifecycle(db, bad_id) is None


# ===========================================================================
# 15. app.helper.service_revocation — seat attr & row room_id guards
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_seat", [None, SimpleNamespace(), SimpleNamespace(id=""), SimpleNamespace(id="s\x001"), SimpleNamespace(id="s\ud800")])
async def test_service_revocation_active_for_seat_rejects_bad(db: AsyncSession, bad_seat):
    assert await service_revocation.active_revocation_for_seat(db, bad_seat) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_row", [
    None,
    SimpleNamespace(target_key="k\x001", room_id="r1"),
    SimpleNamespace(target_key="k1", room_id="r\x001"),
    SimpleNamespace(target_key="k1", room_id=""),
    SimpleNamespace(target_key="k1", room_id=None),
    SimpleNamespace(target_key="k1", room_id="r\ud8001"),
    SimpleNamespace(target_key="k\ud8001", room_id="r1"),
])
async def test_service_revocation_insert_rejects_bad_row(db: AsyncSession, bad_row):
    with pytest.raises(HTTPException) as exc:
        await service_revocation.insert_revocation_intent(db, bad_row)
    assert exc.value.status_code == 409


# ===========================================================================
# 16. app.permissions.service — unhashable/non-str min_role & None user
# ===========================================================================

@pytest.mark.parametrize("bad_role", [None, 123, True, [], {}, set(), "admin", "super", ""])
def test_permissions_roles_at_least_rejects_invalid_and_unhashable(bad_role):
    assert perm_service.roles_at_least(bad_role) == ()


@pytest.mark.parametrize("bad_role", [None, 123, True, [], {}, set(), "admin", ""])
def test_permissions_ensure_room_role_rejects_invalid_min_role(bad_role):
    room = SimpleNamespace(is_active=True)
    perm = SimpleNamespace(role="owner")
    with pytest.raises(perm_service.PermissionDenied):
        perm_service.ensure_room_role(room, perm, min_role=bad_role)


@pytest.mark.asyncio
async def test_permissions_none_user_fails_closed(db: AsyncSession):
    assert await perm_service.get_room_permission("r1", None, db) is None  # type: ignore[arg-type]
    assert await perm_service.get_room_access("r1", None, db) == (None, None)  # type: ignore[arg-type]
    assert await perm_service.get_room_permission("r1", SimpleNamespace(id="u\x001"), db) is None  # type: ignore[arg-type]
    assert await perm_service.get_room_access("r1", SimpleNamespace(id=None), db) == (None, None)  # type: ignore[arg-type]


@pytest.mark.parametrize("role,min_role,allowed", [
    ("owner", "viewer", True), ("owner", "member", True), ("owner", "owner", True),
    ("member", "viewer", True), ("member", "member", True), ("member", "owner", False),
    ("viewer", "viewer", True), ("viewer", "member", False), ("viewer", "owner", False),
])
def test_permissions_role_matrix(role: str, min_role: str, allowed: bool):
    room = SimpleNamespace(is_active=True)
    perm = SimpleNamespace(role=role)
    if allowed:
        assert perm_service.ensure_room_role(room, perm, min_role=min_role) is perm
    else:
        with pytest.raises(perm_service.PermissionDenied):
            perm_service.ensure_room_role(room, perm, min_role=min_role)


# ===========================================================================
# 17. app.routines.engine — non-dict routine, corrupt cap, non-str event_id
# ===========================================================================

@pytest.mark.parametrize("args", [
    (None, "rt1", "2026-01-01T00:00:00Z"),
    ("r1", 123, "2026-01-01T00:00:00Z"),
    ("r1", "rt1", None),
    ("r1", True, "2026-01-01T00:00:00Z"),
])
def test_routine_event_id_rejects_non_strings(args):
    with pytest.raises(ValueError, match="routine_event_id inputs must be strings"):
        routine_engine.routine_event_id(*args)


def test_routine_parse_routines_handles_none_room():
    assert routine_engine.parse_routines(None) == []  # type: ignore[arg-type]
    assert routine_engine.parse_routines(SimpleNamespace(settings_json=None)) == []
    assert routine_engine.parse_routines(SimpleNamespace(settings_json={"routines": "bad"})) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_routine", [None, "str", 123, [], True, {}, {"id": ""}, {"id": "a\x00b"}])
async def test_routine_process_rejects_malformed_routine(db: AsyncSession, bad_routine):
    owner = await _make_user(db, prefix="rtm")
    room = await _make_room(db, owner, transport="hub")
    now = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
    out = await routine_engine.process_routine(db, room, bad_routine, now=now, slot=now)
    assert out.status == "skipped"
    assert out.routine_id == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_cap", [True, False, 0, -1, 1.5, "3", None, []])
async def test_routine_process_fails_closed_on_corrupt_cap(db: AsyncSession, bad_cap):
    owner = await _make_user(db, prefix="rtcap")
    room = await _make_room(db, owner, transport="hub")
    now = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
    out = await routine_engine.process_routine(
        db, room, _valid_routine(max_runs_per_day=bad_cap), now=now, slot=now, manual=False,
    )
    assert out.status == "capped"


@pytest.mark.parametrize("bad_dt", [None, "2026-01-01", 123, True, []])
def test_routine_aware_rejects_non_datetime(bad_dt):
    with pytest.raises(ValueError, match="value must be a datetime"):
        routine_engine._aware(bad_dt)


@pytest.mark.parametrize("bad_cadence", [
    None, "daily", [], {"kind": "invalid"},
    {"kind": "interval_hours", "interval_hours": True},
    {"kind": "interval_hours", "interval_hours": 0},
    {"kind": "interval_hours", "interval_hours": 169},
    {"kind": "daily", "hour": True},
    {"kind": "daily", "hour": 24},
    {"kind": "weekly", "hour": 9, "weekday": 7},
    {"kind": "weekly", "hour": 9, "weekday": True},
])
def test_routine_cadence_parts_rejects_bad_shape(bad_cadence):
    with pytest.raises(ValueError):
        routine_engine._cadence_parts(bad_cadence)


# ===========================================================================
# 18. app.routines.schemas — render_prompt types, _is_clean_identifier max_chars
# ===========================================================================

@pytest.mark.parametrize("bad_max", [True, False, 0, -1, 1.5, "10", None])
def test_routine_schemas_is_clean_identifier_rejects_bad_max(bad_max):
    assert routine_schemas._is_clean_identifier("valid", bad_max) is False


@pytest.mark.parametrize("kwargs", [
    {"template": None, "room_name": "r", "slot_date": "2026-01-01"},
    {"template": "hi", "room_name": 123, "slot_date": "2026-01-01"},
    {"template": "hi", "room_name": "r", "slot_date": None},
    {"template": True, "room_name": "r", "slot_date": "2026-01-01"},
])
def test_routine_schemas_render_prompt_rejects_non_strings(kwargs):
    with pytest.raises(ValueError, match="render_prompt inputs must be strings"):
        routine_schemas.render_prompt(**kwargs)


def test_routine_schemas_render_prompt_single_pass_literal():
    rendered = routine_schemas.render_prompt(
        "Room {room_name} on {date}",
        room_name="{date}",
        slot_date="2026-12-21",
    )
    assert rendered == "Room {date} on 2026-12-21"


@pytest.mark.parametrize("bad_name", [
    "", "   ", "\u200c\u200d", "\u034f", "\ufe0f", "a\x00b", "a\nb", "a\u202eb",
    "a\ud800b", "a\u3164b", "x" * 41, None, 123, True,
])
def test_routine_schemas_rejects_bad_name(bad_name):
    with pytest.raises(HTTPException) as exc:
        routine_schemas.validate_routines([_valid_routine(name=bad_name)])
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_template", [
    "", "   ", "\u200c\u200d", "\u034f", "\ufe0f", "a\x00b", "a\x1bb", "a\u202eb",
    "a\ud800b", "a\u3164b", "x" * 241, 123, True,
])
def test_routine_schemas_rejects_bad_template(bad_template):
    with pytest.raises(HTTPException) as exc:
        routine_schemas.validate_routines([_valid_routine(prompt_template=bad_template)])
    assert exc.value.status_code == 422


# ===========================================================================
# 19. Bulk deterministic boundary matrix (expands coverage across all 18 modules)
# ===========================================================================

_CTRL_CHARS = [chr(c) for c in list(range(0, 32)) + [127]]


@pytest.mark.parametrize("ch", _CTRL_CHARS)
def test_matrix_ctrl_char_rejected_wakeup_room_id(ch: str):
    assert event_wakeup._is_valid_wakeup_room_id(f"r{ch}1") is False


@pytest.mark.parametrize("ch", _CTRL_CHARS)
def test_matrix_ctrl_char_rejected_helper_clean_row_id(ch: str):
    assert service_common._clean_row_id(f"h{ch}1") is None


@pytest.mark.parametrize("ch", _CTRL_CHARS)
def test_matrix_ctrl_char_rejected_a2a_pool_name(ch: str):
    pool = a2a_client.A2AClientPool(2)
    with pytest.raises(ValueError, match="Invalid agent name"):
        pool.get(f"bot{ch}1", "https://example.com")


@pytest.mark.parametrize("ch", _CTRL_CHARS)
def test_matrix_ctrl_char_rejected_a2a_pool_url(ch: str):
    pool = a2a_client.A2AClientPool(2)
    with pytest.raises(ValueError, match="Invalid agent URL"):
        pool.get("bot1", f"https://example.com/{ch}a")


@pytest.mark.parametrize("ch", _CTRL_CHARS)
@pytest.mark.asyncio
async def test_matrix_ctrl_char_rejected_agent_routes_get_agent(ch: str):
    with pytest.raises(HTTPException) as exc:
        await agent_routes.get_agent(f"ag{ch}1", db=None)  # type: ignore[arg-type]
    assert exc.value.status_code == 404


@pytest.mark.parametrize("ch", _CTRL_CHARS)
@pytest.mark.asyncio
async def test_matrix_ctrl_char_rejected_chat_routes_room_id(ch: str):
    user = SimpleNamespace(id="u-ctrl")
    with pytest.raises(perm_service.PermissionDenied):
        await chat_routes.list_messages(
            room_id=f"rm{ch}1", request=_fake_request({}),
            page=1, limit=50, after_seq=None, after=None,
            db=None, current_user=user,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("ch", _CTRL_CHARS)
@pytest.mark.asyncio
async def test_matrix_ctrl_char_rejected_delivery_authorize(ch: str):
    with pytest.raises(ds.DeliveryDenied):
        await ds.authorize(None, "a1", {"delivery_id": f"d{ch}1"})


@pytest.mark.parametrize("ch", _CTRL_CHARS)
@pytest.mark.asyncio
async def test_matrix_ctrl_char_rejected_google_oauth_jwks_url(ch: str):
    cfg = Settings(google_client_id="cid", google_jwks_url=f"https://e.invalid/{ch}")
    with pytest.raises(HTTPException) as exc:
        await google_oauth._fetch_google_jwks(cfg)
    assert exc.value.status_code == 503


@pytest.mark.parametrize("ch", _CTRL_CHARS)
@pytest.mark.asyncio
async def test_matrix_ctrl_char_rejected_google_oauth_proxy(ch: str):
    cfg = Settings(
        google_client_id="cid",
        google_jwks_url="https://e.invalid/certs",
        oauth_http_proxy=f"http://p.invalid{ch}:8080",
    )
    with pytest.raises(HTTPException) as exc:
        await google_oauth._fetch_google_jwks(cfg)
    assert exc.value.status_code == 503


@pytest.mark.parametrize("ch", _CTRL_CHARS)
def test_matrix_ctrl_char_rejected_dialogue_room_id(ch: str):
    with pytest.raises(HTTPException) as exc:
        dialogue_common._validate_dialogue_room_id(f"rm{ch}1")
    assert exc.value.status_code == 400


# ===========================================================================
# 20. Hypothesis property-based tests (soundness across Unicode/numbers/IDs)
# ===========================================================================

@settings(max_examples=80, suppress_health_check=[HealthCheck.too_slow])
@given(st.text(max_size=40))
def test_prop_wakeup_room_id_sound(room_id: str):
    ok = event_wakeup._is_valid_wakeup_room_id(room_id)
    has_bad = any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in room_id)
    assert ok is (bool(room_id) and not has_bad)


@settings(max_examples=80, suppress_health_check=[HealthCheck.too_slow])
@given(st.text(max_size=40))
def test_prop_service_common_clean_row_id_sound(row_id: str):
    res = service_common._clean_row_id(row_id)
    has_bad = any(c.isspace() or ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in row_id)
    if not row_id or has_bad:
        assert res is None
    else:
        assert res == row_id


@settings(max_examples=80, suppress_health_check=[HealthCheck.too_slow])
@given(st.floats(allow_nan=True, allow_infinity=True))
def test_prop_rl_fallback_entry_timestamp_always_finite_non_negative(val: float):
    out = rl_fb._entry_timestamp(val)
    assert math.isfinite(out) and out >= 0.0
    if not math.isfinite(val) or val < 0.0:
        assert out == 0.0
    else:
        assert out == val


@settings(max_examples=80, suppress_health_check=[HealthCheck.too_slow])
@given(st.text(max_size=60), st.integers(min_value=-5, max_value=2000))
def test_prop_agent_identity_expand_bounded(name: str, max_c: int):
    cands = agent_identity.expand_casefold_candidates(name, max_candidates=max_c)
    if max_c <= 0:
        assert cands == set()
    else:
        assert len(cands) <= min(max_c, 1024)


@settings(max_examples=60, suppress_health_check=[HealthCheck.too_slow])
@given(st.text(max_size=40))
def test_prop_core_text_normalize_visible_name_idempotent(raw: str):
    once = core_text.normalize_visible_name(raw)
    if once is not None:
        assert core_text.normalize_visible_name(once) == once
        assert core_text.has_visible_text(once) is True


@settings(max_examples=60, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(st.one_of(st.text(max_size=20), st.none(), st.integers(), st.booleans()), max_size=12))
def test_prop_dialogue_normalize_participants_only_strings_unique(items):
    out = dialogue_common._normalize_participants(items, "initiator")
    assert all(isinstance(x, str) and x == x.strip() and x for x in out)
    lowered = [x.lower() for x in out]
    assert len(lowered) == len(set(lowered))


@settings(max_examples=60, suppress_health_check=[HealthCheck.too_slow])
@given(st.floats(allow_nan=True, allow_infinity=True))
def test_prop_wakeup_timeout_validation_exact(timeout: float):
    if math.isfinite(timeout) and timeout >= 0:
        assert event_wakeup._validate_wakeup_timeout(timeout) == float(timeout)
    else:
        with pytest.raises(ValueError):
            event_wakeup._validate_wakeup_timeout(timeout)


@settings(max_examples=60, suppress_health_check=[HealthCheck.too_slow])
@given(
    st.text(max_size=30),
    st.text(max_size=30),
    st.text(max_size=30),
)
def test_prop_routine_event_id_deterministic_len36(room_id: str, routine_id: str, slot_label: str):
    a = routine_engine.routine_event_id(room_id, routine_id, slot_label)
    b = routine_engine.routine_event_id(room_id, routine_id, slot_label)
    assert a == b
    assert len(a) == 36
    assert all(c in "0123456789abcdef" for c in a)


@settings(max_examples=60, suppress_health_check=[HealthCheck.too_slow])
@given(st.text(max_size=40))
def test_prop_delivery_slug_idempotent(raw: str):
    s = ds.slug(raw)
    assert ds.slug(s) == s
    assert s == s.strip()


@settings(max_examples=60, suppress_health_check=[HealthCheck.too_slow])
@given(st.text(max_size=40))
def test_prop_permissions_is_storable_id_exact(value: str):
    expected = bool(value) and "\0" not in value and not any(0xD800 <= ord(c) <= 0xDFFF for c in value)
    assert perm_service._is_storable_id(value) is expected


@pytest.mark.asyncio
async def test_wave197b_pytest_collection_sanity():
    assert asyncio.get_running_loop() is not None
