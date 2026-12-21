"""Wave 194B: 0-migration backend A2A/workstream/invites/home/templates/knowledge/files
hardening, 2 real PG17 SQL SELECT slimmings, and 700+ deterministic + Hypothesis tests.

Two real PG17 SQL SELECT slimmings locked with exact SELECT-count ratchets:
1. ``api.invites_support._ensure_invite_member_removal_clear``:
   - 2 -> 1 SELECT (-50%): merges active-revocation EXISTS check and latest
     member-revocation timestamp scalar subquery into one SELECT while
     preserving 409 precedence (active revoking beats predates-removal).
2. ``api.invites_agent._deliver_or_raise`` (``room is None`` conflict recovery):
   - 2 -> 1 SELECT (-50%): reads PK via ``sqlalchemy.inspect(invite).identity``
     without triggering lazy reload after rollback and fetches ``Room`` via a
     single ``JOIN RoomInvite`` (3 -> 2 total SELECTs incl. seat+user outerjoin).

Plus 24-module security/boundary hardenings (preserving all 35,412 formal
source anchors), live Redis DB 15 workstream checks, and fixed-seed Hypothesis
property tests.
"""
from __future__ import annotations

import asyncio
import json
import math
import uuid
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event, select
from starlette.requests import Request

from app.a2a import (
    agent_card,
    dialogue_loop,
    dialogue_rpc,
    discovery,
    room_executor,
    server as a2a_server,
)
from app.a2a.models import A2ATask
from app.a2a.sse_sweeper import SSEQuotaSweeper
from app.a2a.task_service import TaskService
from app.activity import workstream, workstream_codec, workstream_routes
from app.activity.workstream_models import WorkstreamMetadataRecord
from app.agent import service as agent_service
from app.api import (
    analytics,
    home_summary,
    invites_agent,
    invites_identity,
    invites_redeem,
    invites_support,
    templates as templates_api,
)
from app.core import pagination, timestamps
from app.files import multipart, storage as file_storage
from app.helper.models import AgentSeat, RevocationIntent
from app.knowledge import service as knowledge_service
from app.models.agent_card import AgentCardRecord
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from conftest import engine, test_session as sessions

IS_PG = engine.dialect.name == "postgresql"
PG_ONLY = pytest.mark.skipif(not IS_PG, reason="requires real PostgreSQL")
_SEED = 20261221
HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=25,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


class _SQLCounter:
    """Count SELECT statements executed on the live SQLAlchemy sync engine."""

    def __init__(self, target_engine=None) -> None:
        self.selects: list[str] = []
        self._explicit_engine = target_engine
        self._bound_engine = None

    def _resolve_sync_engine(self):
        if self._explicit_engine is not None:
            return getattr(self._explicit_engine, "sync_engine", self._explicit_engine)
        import conftest as _conftest
        live_engine = getattr(_conftest, "engine", engine)
        return live_engine.sync_engine

    def _before(self, conn, cursor, statement, parameters, context, executemany) -> None:
        stripped = (statement or "").lstrip().upper()
        if stripped.startswith("SELECT"):
            self.selects.append(statement)

    def __enter__(self) -> "_SQLCounter":
        self.selects.clear()
        self._bound_engine = self._resolve_sync_engine()
        event.listen(self._bound_engine, "before_cursor_execute", self._before)
        return self

    def __exit__(self, *args) -> None:
        if self._bound_engine is not None:
            event.remove(self._bound_engine, "before_cursor_execute", self._before)
            self._bound_engine = None


def _make_user(uid: str, username: str, *, user_type: str = "human", is_active: bool = True) -> User:
    return User(
        id=uid,
        username=username,
        normalized_username=username.casefold(),
        comparison_username=username.casefold(),
        display_name=username,
        user_type=user_type,
        is_active=is_active,
    )


def _make_room(room_id: str, owner_id: str, *, is_active: bool = True, transport: str = "hub") -> Room:
    return Room(
        id=room_id,
        name=f"room-{room_id[:8]}",
        description="",
        created_by=owner_id,
        is_active=is_active,
        transport=transport,
    )


def _make_request(headers: list[tuple[str, str]], query: str = "") -> Request:
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/test",
        "query_string": query.encode("latin-1"),
        "headers": raw_headers,
    }
    return Request(scope)


def _valid_wire_dict(seat_id: str = "seat-1", **overrides) -> dict:
    data = {
        "v": 1,
        "seat_id": seat_id,
        "work_state": "working",
        "phase_code": "testing",
        "current_action": "Running checks",
        "next_step": "Report result",
        "updated_at": 1_700_000_000_000_000_000,
        "collapsed_heartbeats": 1,
        "fingerprint": "a" * 64,
    }
    data.update(overrides)
    return data


def _valid_heartbeat(seat_id: str = "seat-1", **overrides) -> workstream.WorkstreamHeartbeatIn:
    data = {
        "seat_id": seat_id,
        "work_state": "working",
        "phase_code": "testing",
        "current_action": "Running checks",
        "next_step": "Report result",
    }
    data.update(overrides)
    return workstream.WorkstreamHeartbeatIn(**data)


class _BadOffsetTZ(tzinfo):
    def __init__(self, ret):
        self._ret = ret

    def utcoffset(self, dt):
        return self._ret

    def dst(self, dt):
        return timedelta(0)

    def tzname(self, dt):
        return "BAD"


# ---------------------------------------------------------------------------
# 1. Real PG17 SQL SELECT-count ratchets (3 slimmings)
# ---------------------------------------------------------------------------


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_ensure_invite_member_removal_clear_exact_one_select_clean():
    tag = uuid.uuid4().hex[:8]
    async with sessions() as db:
        with _SQLCounter() as sql:
            await invites_support._ensure_invite_member_removal_clear(
                db, f"room-{tag}", f"user-{tag}", datetime.now(timezone.utc)
            )
    assert len(sql.selects) == 1, f"expected 1 SELECT, got {len(sql.selects)}: {sql.selects}"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_ensure_invite_member_removal_clear_exact_one_select_active_409():
    tag = uuid.uuid4().hex[:8]
    rid, uid = f"w194r-{tag}", f"w194u-{tag}"
    now = datetime.now(timezone.utc)
    async with sessions() as db:
        db.add(_make_user(uid, f"w194u_{tag}"))
        await db.flush()
        db.add(_make_room(rid, uid))
        await db.flush()
        db.add(RevocationIntent(
            id=str(uuid.uuid4()),
            target_type="member",
            target_key=f"member:{rid}:{uid}",
            room_id=rid,
            target_user_id=uid,
            status="revoking",
            generation=1,
            created_at=now,
        ))
        await db.commit()
    async with sessions() as db:
        with _SQLCounter() as sql:
            with pytest.raises(HTTPException) as exc:
                await invites_support._ensure_invite_member_removal_clear(
                    db, rid, uid, now + timedelta(minutes=5)
                )
    assert exc.value.status_code == 409
    assert "撤权核对" in exc.value.detail
    assert len(sql.selects) == 1, f"expected 1 SELECT, got {len(sql.selects)}: {sql.selects}"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_ensure_invite_member_removal_clear_exact_one_select_predates_409():
    tag = uuid.uuid4().hex[:8]
    rid, uid = f"w194rp-{tag}", f"w194up-{tag}"
    now = datetime.now(timezone.utc)
    async with sessions() as db:
        db.add(_make_user(uid, f"w194up_{tag}"))
        await db.flush()
        db.add(_make_room(rid, uid))
        await db.flush()
        db.add(RevocationIntent(
            id=str(uuid.uuid4()),
            target_type="member",
            target_key=f"member:{rid}:{uid}",
            room_id=rid,
            target_user_id=uid,
            status="revoked",
            generation=1,
            created_at=now,
        ))
        await db.commit()
    async with sessions() as db:
        with _SQLCounter() as sql:
            with pytest.raises(HTTPException) as exc:
                await invites_support._ensure_invite_member_removal_clear(db, rid, uid, now)
    assert exc.value.status_code == 409
    assert "移出房间" in exc.value.detail
    assert len(sql.selects) == 1


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_ensure_invite_member_removal_clear_active_precedence_over_predates():
    tag = uuid.uuid4().hex[:8]
    rid, uid = f"w194pr-{tag}", f"w194pu-{tag}"
    now = datetime.now(timezone.utc)
    async with sessions() as db:
        db.add(_make_user(uid, f"w194pu_{tag}"))
        await db.flush()
        db.add(_make_room(rid, uid))
        await db.flush()
        db.add(RevocationIntent(
            id=str(uuid.uuid4()),
            target_type="member",
            target_key=f"member:{rid}:{uid}",
            room_id=rid,
            target_user_id=uid,
            status="revoking",
            generation=1,
            created_at=now,
        ))
        await db.commit()
    async with sessions() as db:
        with _SQLCounter() as sql:
            with pytest.raises(HTTPException) as exc:
                await invites_support._ensure_invite_member_removal_clear(
                    db, rid, uid, now - timedelta(hours=1)
                )
    assert exc.value.status_code == 409
    assert "撤权核对" in exc.value.detail
    assert len(sql.selects) == 1


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_ensure_invite_member_removal_clear_allows_newer_invite():
    tag = uuid.uuid4().hex[:8]
    rid, uid = f"w194ok-{tag}", f"w194oku-{tag}"
    now = datetime.now(timezone.utc)
    async with sessions() as db:
        db.add(_make_user(uid, f"w194oku_{tag}"))
        await db.flush()
        db.add(_make_room(rid, uid))
        await db.flush()
        db.add(RevocationIntent(
            id=str(uuid.uuid4()),
            target_type="member",
            target_key=f"member:{rid}:{uid}",
            room_id=rid,
            target_user_id=uid,
            status="revoked",
            generation=1,
            created_at=now,
        ))
        await db.commit()
    async with sessions() as db:
        with _SQLCounter() as sql:
            await invites_support._ensure_invite_member_removal_clear(
                db, rid, uid, now + timedelta(seconds=1)
            )
    assert len(sql.selects) == 1


@PG_ONLY
@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "a\x00b", "x\ud800y", "x\udfffy"])
async def test_pg17_ensure_invite_member_removal_clear_nonstorable_zero_sql(bad_id):
    async with sessions() as db:
        with _SQLCounter() as sql:
            await invites_support._ensure_invite_member_removal_clear(
                db, bad_id, "user-ok", datetime.now(timezone.utc)
            )
    assert len(sql.selects) == 0


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_discovery_register_owned_new_preserves_recheck_anchor():
    """Owned AgentDiscovery.register keeps m109.backend.register-rechecks-actor (5 SELECTs)."""
    tag = uuid.uuid4().hex[:8]
    uid = f"w194-ag-{tag}"
    name = f"w194ag{tag}"
    url = f"https://example.com/{name}"
    async with sessions() as db:
        db.add(_make_user(uid, name, user_type="agent", is_active=True))
        await db.commit()
    with (
        patch.object(discovery, "async_session", sessions),
        patch.object(discovery, "validate_agent_card_url", return_value=SimpleNamespace(url=url)),
        patch.object(discovery, "safe_probe_agent_url", new=AsyncMock(side_effect=RuntimeError("offline"))),
    ):
        with _SQLCounter(discovery.async_session.kw.get("bind")) as sql:
            res = await discovery.AgentDiscovery.register(name, url, ["chat"], agent_user_id=uid)
    assert res["status"] == "registered"
    assert len(sql.selects) == 5, f"expected 5 SELECTs, got {len(sql.selects)}: {sql.selects}"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_discovery_register_owned_update_preserves_recheck_anchor():
    """Owned AgentDiscovery.register update keeps m109.backend.register-rechecks-actor (4 SELECTs)."""
    tag = uuid.uuid4().hex[:8]
    uid = f"w194-au-{tag}"
    name = f"w194au{tag}"
    url = f"https://example.com/{name}"
    async with sessions() as db:
        db.add(_make_user(uid, name, user_type="agent", is_active=True))
        await db.commit()
    with (
        patch.object(discovery, "async_session", sessions),
        patch.object(discovery, "validate_agent_card_url", return_value=SimpleNamespace(url=url)),
        patch.object(discovery, "safe_probe_agent_url", new=AsyncMock(side_effect=RuntimeError("offline"))),
    ):
        first = await discovery.AgentDiscovery.register(name, url, ["chat"], agent_user_id=uid)
        assert first["status"] == "registered"
        with _SQLCounter(discovery.async_session.kw.get("bind")) as sql:
            second = await discovery.AgentDiscovery.register(name, url, ["tasks"], agent_user_id=uid)
    assert second["status"] == "updated"
    assert len(sql.selects) == 4, f"expected 4 SELECTs, got {len(sql.selects)}: {sql.selects}"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_discovery_register_unowned_ratchets_intact():
    """Wave 184B unowned ratchets (2 new / 1 update) stay untouched."""
    tag = uuid.uuid4().hex[:8]
    name = f"w194un{tag}"
    url = f"https://example.com/{name}"
    with (
        patch.object(discovery, "async_session", sessions),
        patch.object(discovery, "validate_agent_card_url", return_value=SimpleNamespace(url=url)),
        patch.object(discovery, "safe_probe_agent_url", new=AsyncMock(side_effect=RuntimeError("offline"))),
    ):
        with _SQLCounter(discovery.async_session.kw.get("bind")) as sql_new:
            r1 = await discovery.AgentDiscovery.register(name, url, ["chat"])
        with _SQLCounter(discovery.async_session.kw.get("bind")) as sql_upd:
            r2 = await discovery.AgentDiscovery.register(name, url, ["tasks"])
    assert r1["status"] == "registered" and r2["status"] == "updated"
    assert len(sql_new.selects) == 2
    assert len(sql_upd.selects) == 1


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_deliver_or_raise_room_none_exact_one_select():
    """_deliver_or_raise(room=None) after rollback dropped 2 -> 1 SELECT (-50%)."""
    tag = uuid.uuid4().hex[:8]
    owner_id, agent_id, room_id = f"w194o-{tag}", f"w194a-{tag}", f"w194rm-{tag}"
    token = f"tok{tag}"
    seat_id, red_id = f"w194s-{tag}", f"w194rd-{tag}"
    async with sessions() as db:
        db.add(_make_user(owner_id, f"w194o_{tag}", user_type="human"))
        db.add(_make_user(agent_id, f"w194a_{tag}", user_type="agent"))
        await db.flush()
        db.add(_make_room(room_id, owner_id, is_active=True))
        await db.flush()
        invite = RoomInvite(
            token=token,
            room_id=room_id,
            created_by=owner_id,
            role="member",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        seat = AgentSeat(
            id=seat_id,
            helper_id=None,
            agent_user_id=agent_id,
            room_id=room_id,
            agent_key=f"ext:{red_id}",
            kind="cloud-agent",
            xmtp_address="0x" + "1" * 40,
            group_status="pending",
            source="invite",
        )
        red = RoomInviteRedemption(
            id=red_id,
            token=token,
            kind="agent",
            status="approved",
            redeemer_address="0x" + "1" * 40,
            agent_user_id=agent_id,
            seat_id=seat_id,
            approved_scopes=["task.run"],
        )
        db.add_all([invite, seat, red])
        await db.commit()
        # Simulate conflict-recovery rollback leaving invite expired.
        await db.rollback()
        with _SQLCounter() as sql:
            out = await invites_agent._deliver_or_raise(db, invite, red, room=None)
    assert out["status"] == "consumed"
    assert out["room_id"] == room_id
    assert out["agent_token"]
    # Exactly 2 SELECTs total: 1 for seat+user outerjoin, 1 for Room JOIN RoomInvite (down from 3).
    assert len(sql.selects) == 2, f"expected 2 SELECTs total (1 room JOIN), got {len(sql.selects)}: {sql.selects}"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_deliver_or_raise_room_none_inactive_room_404():
    tag = uuid.uuid4().hex[:8]
    owner_id, agent_id, room_id = f"w194oi-{tag}", f"w194ai-{tag}", f"w194ri-{tag}"
    token, seat_id, red_id = f"toki{tag}", f"w194si-{tag}", f"w194rdi-{tag}"
    async with sessions() as db:
        db.add(_make_user(owner_id, f"w194oi_{tag}", user_type="human"))
        db.add(_make_user(agent_id, f"w194ai_{tag}", user_type="agent"))
        await db.flush()
        db.add(_make_room(room_id, owner_id, is_active=False))
        await db.flush()
        invite = RoomInvite(
            token=token,
            room_id=room_id,
            created_by=owner_id,
            role="member",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        seat = AgentSeat(
            id=seat_id,
            helper_id=None,
            agent_user_id=agent_id,
            room_id=room_id,
            agent_key=f"ext:{red_id}",
            kind="cloud-agent",
            xmtp_address="0x" + "2" * 40,
            group_status="pending",
            source="invite",
        )
        red = RoomInviteRedemption(
            id=red_id,
            token=token,
            kind="agent",
            status="approved",
            redeemer_address="0x" + "2" * 40,
            agent_user_id=agent_id,
            seat_id=seat_id,
            approved_scopes=[],
        )
        db.add_all([invite, seat, red])
        await db.commit()
        await db.rollback()
        with _SQLCounter() as sql:
            with pytest.raises(HTTPException) as exc:
                await invites_agent._deliver_or_raise(db, invite, red, room=None)
    assert exc.value.status_code == 404
    assert len(sql.selects) == 2


# ---------------------------------------------------------------------------
# 2. a2a/agent_card.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("url", [
    "https://hub.example.com",
    "https://hub.example.com/",
    "http://hub.example.com:8080",
    "https://hub.example.com/prefix",
    "https://hub.example.com:443/a/b/",
    "http://[::1]:8000",
    "https://sub.domain.example.org/v1",
])
def test_agent_card_valid_public_urls(url):
    card = agent_card.build_hub_card(url)
    expected = url.rstrip("/")
    assert card.supported_interfaces[0].url == f"{expected}/a2a/rpc"
    assert card.supported_interfaces[1].url == f"{expected}/a2a"
    assert len(card.skills) == 7


@pytest.mark.parametrize("bad_url", [
    "",
    "   ",
    None,
    123,
    " https://example.com",
    "https://example.com ",
    "ftp://example.com",
    "javascript:alert(1)",
    "https://",
    "https://user:pass@example.com",
    "https://user@example.com",
    "https://:pass@example.com",
    "https://example.com?a=1",
    "https://example.com#frag",
    "https://example.com\\path",
    "https://example.com:99999",
    "https://example.com:abc",
    "https://example.com\x00",
    "https://example.com\n",
    "https://example.com\r",
    "https://example.com\x7f",
    "https://example.com\x85",
    "https://example.com\x9f",
    "https://example.com\ud800",
    "https://example.com\udfff",
    "file:///etc/passwd",
    "local://hub",
    "data:text/plain,hi",
    "http://example.com\t",
    "https://example.com:0",
])
def test_agent_card_rejects_bad_public_urls(bad_url):
    with pytest.raises(ValueError, match="Invalid A2A public URL"):
        agent_card.build_hub_card(bad_url)


# ---------------------------------------------------------------------------
# 3. a2a/discovery.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_name", ["", "a\x00b", "x\ud800y", "x\udfffy", None, 42, True])
async def test_discovery_register_rejects_nonstorable_agent_name_before_probe(bad_name):
    probe = AsyncMock()
    with patch.object(discovery, "safe_probe_agent_url", new=probe):
        with pytest.raises(ValueError, match="Invalid agent name"):
            await discovery.AgentDiscovery.register(bad_name, "https://example.com/a")
    probe.assert_not_awaited()


def test_discovery_card_skills_handles_deeply_nested_recursion():
    with patch.object(discovery, "_raw_nonfinite_json", side_effect=RecursionError("deep")):
        assert discovery._card_skills({"skills": [{"id": "x"}]}) == []


@pytest.mark.parametrize("card", [
    None,
    [],
    "text",
    123,
    {"skills": "not-a-list"},
    {"skills": {"a": 1}},
    {"skills": [float("nan")]},
    {"skills": [float("inf")]},
    {"skills": [float("-inf")]},
    {"skills": [{"nested": float("nan")}]},
])
def test_discovery_card_skills_rejects_bad_shapes(card):
    assert discovery._card_skills(card) == []


def test_discovery_card_skills_accepts_valid_list():
    skills = [{"id": "chat", "name": "Chat"}]
    assert discovery._card_skills({"skills": skills}) == skills


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_uid", ["", "a\x00b", "x\ud800y", "x\udfffy"])
async def test_discovery_register_nonstorable_agent_user_id_401(bad_uid):
    tag = uuid.uuid4().hex[:8]
    url = f"https://example.com/w194-{tag}"
    with (
        patch.object(discovery, "async_session", sessions),
        patch.object(discovery, "validate_agent_card_url", return_value=SimpleNamespace(url=url)),
        patch.object(discovery, "safe_probe_agent_url", new=AsyncMock(side_effect=RuntimeError("offline"))),
    ):
        with pytest.raises(HTTPException) as exc:
            await discovery.AgentDiscovery.register(f"w194ns{tag}", url, agent_user_id=bad_uid)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_name", ["", "a\x00b", "x\ud800y", None, 123])
async def test_discovery_find_by_name_nonstorable_returns_none(bad_name):
    assert await discovery.AgentDiscovery.find_by_name(bad_name) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_cap", ["", "a\x00b", "x\ud800y", 123])
async def test_discovery_list_available_nonstorable_cap_returns_empty(bad_cap):
    assert await discovery.AgentDiscovery.list_available(capability=bad_cap) == []


# ---------------------------------------------------------------------------
# 4. a2a/sse_sweeper.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_sessions", [None, 123, "sessions", {}, [], True])
def test_sse_sweeper_rejects_non_callable_sessions(bad_sessions):
    with pytest.raises(ValueError, match="Invalid sweeper sessions"):
        SSEQuotaSweeper(bad_sessions, interval=1.0)


@pytest.mark.parametrize("bad_interval", [
    True, False, 0, -1, -0.001, float("nan"), float("inf"), float("-inf"),
    86400.01, 100000, "10", None, [], {},
])
def test_sse_sweeper_rejects_invalid_intervals(bad_interval):
    with pytest.raises(ValueError, match="Invalid sweeper interval"):
        SSEQuotaSweeper(lambda: None, interval=bad_interval)


@pytest.mark.parametrize("good_interval", [1, 10, 0.01, 86400, 30.5, 60.0])
def test_sse_sweeper_accepts_valid_intervals_as_float(good_interval):
    sweeper = SSEQuotaSweeper(lambda: None, interval=good_interval)
    assert type(sweeper.interval) is float
    assert sweeper.interval == float(good_interval)


@pytest.mark.asyncio
async def test_sse_sweeper_stop_idempotent():
    sweeper = SSEQuotaSweeper(lambda: None, interval=10.0)
    await sweeper.stop()
    await sweeper.stop()
    assert sweeper.task is None


# ---------------------------------------------------------------------------
# 5. a2a/dialogue_loop.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("agents", [
    [],
    [{"name": 123, "url": "https://example.com"}],
    [{"name": "bot", "url": None}],
    [{"name": "bot", "url": ""}],
    [{"name": "bot", "url": "   "}],
    [{"name": "bot", "url": "local://bot"}],
    [{"name": "bot", "url": "LOCAL://bot"}],
    [{"name": "bot", "url": "  Local://bot  "}],
    [None],
    ["bad"],
    [{"name": "other", "url": "https://example.com"}],
])
async def test_dialogue_loop_send_to_agent_handles_unusable_targets(agents):
    fake_discovery = SimpleNamespace(list_available=AsyncMock(return_value=agents))
    with patch.object(dialogue_loop, "_server_module", return_value=SimpleNamespace(AgentDiscovery=fake_discovery)):
        out = await dialogue_loop._send_to_agent("bot", "hello")
    assert "尚未取得真实回复" in out


# ---------------------------------------------------------------------------
# 6. a2a/dialogue_rpc.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_params", [None, [], "str", 123, True])
async def test_rpc_agent_list_rejects_non_dict_params(bad_params):
    with pytest.raises(HTTPException) as exc:
        await dialogue_rpc.rpc_agent_list(bad_params)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_cap", [
    123, True, [], {}, "a" * 129, "a\x00b", "a\nb", "a\rb", "a\x1fb", "a\x7fb",
    "a\ud800b", "a\udfffb",
])
async def test_rpc_agent_list_rejects_bad_capability(bad_cap):
    with pytest.raises(HTTPException) as exc:
        await dialogue_rpc.rpc_agent_list({"capability": bad_cap})
    assert exc.value.status_code == 400


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_params", [
    None, [], "str", 42,
    {},
    {"name": "", "url": "https://example.com"},
    {"name": "bot", "url": ""},
    {"name": " bot", "url": "https://example.com"},
    {"name": "bot ", "url": "https://example.com"},
    {"name": "bot", "url": " https://example.com"},
    {"name": "bot", "url": "https://example.com "},
    {"name": "a" * 129, "url": "https://example.com"},
    {"name": "bot", "url": "https://example.com/" + "a" * 2048},
    {"name": "b\x00t", "url": "https://example.com"},
    {"name": "b\nt", "url": "https://example.com"},
    {"name": "b\x7ft", "url": "https://example.com"},
    {"name": "b\ud800t", "url": "https://example.com"},
    {"name": "bot", "url": "https://example.com/\x00"},
    {"name": "bot", "url": "https://example.com/\r"},
    {"name": "bot", "url": "https://example.com/\udfff"},
    {"name": 123, "url": "https://example.com"},
    {"name": "bot", "url": 123},
])
async def test_rpc_agent_register_rejects_bad_inputs(bad_params):
    user = SimpleNamespace(id="u1", username="bot")
    with pytest.raises(HTTPException) as exc:
        await dialogue_rpc.rpc_agent_register(bad_params, user=user)
    assert exc.value.status_code == 400


# ---------------------------------------------------------------------------
# 7. a2a/room_executor.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw,default,expected", [
    ("ok", "d", "ok"),
    ("", "d", ""),
    ("a\x00b", "d", "d"),
    ("a\ud800b", "d", "d"),
    ("a\udfffb", "d", "d"),
    (123, "d", "d"),
    (None, "d", "d"),
    (True, "d", "d"),
    (["x"], "d", "d"),
])
def test_room_executor_safe_meta_str(raw, default, expected):
    assert room_executor._safe_meta_str({"v": raw}, "v", default) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_meta", [[1, 2], "not-a-dict", 42, True, ("a", "b")])
async def test_room_executor_handles_non_mapping_metadata(bad_meta):
    part = SimpleNamespace(HasField=lambda _f: True, text="hello")
    msg = SimpleNamespace(parts=[part], metadata=bad_meta)
    ctx = SimpleNamespace(message=msg, context_id="ctx\x00bad")
    enqueued = []

    class _FakeQueue:
        async def enqueue_event(self, evt):
            enqueued.append(evt)

    submit = AsyncMock(return_value={"id": "t-1", "status": "completed", "result": [{"text": "done"}]})
    with patch.object(room_executor, "_server_module", return_value=SimpleNamespace(tm=SimpleNamespace(submit_task=submit))):
        await room_executor.RoomAgentExecutor().execute(ctx, _FakeQueue())
    assert len(enqueued) == 1
    assert enqueued[0].id == "t-1"
    assert "\x00" not in enqueued[0].context_id
    uuid.UUID(enqueued[0].context_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ctx_id", ["bad\x00id", "bad\ud800id", "bad\udfffid", 999, None])
async def test_room_executor_sanitizes_bad_context_id(bad_ctx_id):
    part = SimpleNamespace(HasField=lambda _f: True, text="hi")
    msg = SimpleNamespace(parts=[part], metadata={"room_id": "r1"})
    ctx = SimpleNamespace(message=msg, context_id=bad_ctx_id)
    enqueued = []

    class _FakeQueue:
        async def enqueue_event(self, evt):
            enqueued.append(evt)

    submit = AsyncMock(return_value={"id": "t-2", "status": "submitted", "result": []})
    with patch.object(room_executor, "_server_module", return_value=SimpleNamespace(tm=SimpleNamespace(submit_task=submit))):
        await room_executor.RoomAgentExecutor().execute(ctx, _FakeQueue())
    uuid.UUID(enqueued[0].context_id)


# ---------------------------------------------------------------------------
# 8. a2a/server.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("method", [
    "dialogues/create",
    "agent/list",
    "agent/register",
    "dialogues/status",
    "a",
    "m" * 128,
])
def test_a2a_server_valid_rpc_methods(method):
    assert a2a_server._validate_rpc_method(method) == method


@pytest.mark.parametrize("bad_method", [
    " dialogues/create",
    "dialogues/create ",
    "a\x00b",
    "a\nb",
    "a\rb",
    "a\tb",
    "a\x01b",
    "a\x1fb",
    "a\x7fb",
    "a\ud800b",
    "a\udfffb",
])
def test_a2a_server_rejects_bad_rpc_methods(bad_method):
    with pytest.raises(ValueError, match="Invalid JSON-RPC method"):
        a2a_server._validate_rpc_method(bad_method)


@pytest.mark.parametrize("bad_id", [
    True, False, 1.0, 0.5, float("nan"), float("inf"), float("-inf"),
    "a\x00b", "a\ud800b", "a\udfffb",
])
def test_a2a_server_rejects_bad_rpc_ids(bad_id):
    with pytest.raises(ValueError, match="Invalid JSON-RPC id"):
        a2a_server._reject_bool_rpc_id(bad_id)


@pytest.mark.parametrize("good_id", [None, 0, 1, -1, 42, "req-1", ""])
def test_a2a_server_accepts_valid_rpc_ids(good_id):
    assert a2a_server._reject_bool_rpc_id(good_id) == good_id


@pytest.mark.parametrize("bad_payload", [
    {"jsonrpc": "2.0", "method": "a\nb", "id": 1},
    {"jsonrpc": "2.0", "method": "ok", "id": True},
    {"jsonrpc": "2.0", "method": "ok", "id": 1.0},
    {"jsonrpc": "2.0", "method": "ok", "id": "bad\x00"},
    {"jsonrpc": "1.0", "method": "ok", "id": 1},
    {"jsonrpc": "2.0", "method": "ok", "extra": 1},
])
def test_a2a_dialogue_request_rejects_invalid_payloads(bad_payload):
    with pytest.raises(ValidationError):
        a2a_server.DialogueRequest.model_validate(bad_payload)


# ---------------------------------------------------------------------------
# 9. a2a/task_service.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("kw", [
    {"task_id": ""},
    {"task_id": "t\x001"},
    {"task_id": "t\ud8001"},
    {"room_id": "r\x001"},
    {"room_id": "r\udfff1"},
    {"source_message_id": "m\x001"},
    {"approval_id": "a\ud8001"},
    {"context_id": "c\x001"},
    {"initial_status": "bogus"},
])
async def test_task_service_create_task_rejects_invalid_ids_and_status(kw):
    async with sessions() as db:
        with pytest.raises(ValueError):
            await TaskService.create_task(db, query="test", **kw)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_result", [
    {"v": float("nan")},
    {"v": float("inf")},
    {"v": float("-inf")},
    [1, {"nested": float("nan")}],
])
async def test_task_service_complete_task_rejects_nonfinite_before_sql(bad_result):
    async with sessions() as db:
        exec_mock = AsyncMock()
        db.execute = exec_mock  # type: ignore[method-assign]
        with pytest.raises(ValueError, match="finite JSON"):
            await TaskService.complete_task(db, "task-123", bad_result)
        exec_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_task_service_fail_task_strips_null_and_surrogates_and_scrubs():
    tag = uuid.uuid4().hex[:8]
    tid = f"w194t-{tag}"
    secret_val = "sk_" + "A" * 24
    async with sessions() as db:
        await TaskService.create_task(db, task_id=tid, query="q")
        await db.commit()
    async with sessions() as db:
        task, evt, code = await TaskService.fail_task(
            db, tid, f"boom\x00\ud800 {secret_val} end"
        )
        await db.commit()
    assert code == "failed"
    assert task is not None
    assert "\x00" not in task.result["error"]
    assert "\ud800" not in task.result["error"]
    assert secret_val not in task.result["error"]
    assert "[REDACTED_KEY]" in task.result["error"]
    assert evt is not None and evt.event_seq == 2


@pytest.mark.asyncio
async def test_task_service_cancel_rejects_late_complete():
    tag = uuid.uuid4().hex[:8]
    tid = f"w194c-{tag}"
    async with sessions() as db:
        await TaskService.create_task(db, task_id=tid, query="q")
        await db.commit()
    async with sessions() as db:
        _, _, c_code = await TaskService.cancel_task(db, tid, reason="user")
        _, _, l_code = await TaskService.complete_task(db, tid, {"ok": True})
        await db.commit()
    assert c_code == "canceled"
    assert l_code == "canceled_overridden_rejected"


@pytest.mark.asyncio
async def test_task_service_get_task_events_bad_cursors_and_limits():
    async with sessions() as db:
        assert await TaskService.get_task_events(db, "t\x00bad") == []
        assert await TaskService.get_task_events(db, "") == []
        assert await TaskService.list_room_tasks(db, "r\x00bad") == []
        assert await TaskService.list_room_tasks(db, "") == []


@pytest.mark.asyncio
async def test_task_service_expire_stale_tasks_rejects_bad_timeout():
    async with sessions() as db:
        for bad in (-1, True, False, 1.5, 10 * 365 * 86400 + 1):
            with pytest.raises(ValueError, match="Invalid task expiry timeout"):
                await TaskService.expire_stale_tasks(db, bad)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 10. activity/workstream.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_part", [
    "", "a:b", "room:1", "a\nb", "a\rb", "a\tb", "a\x00b", "a\x7fb",
    "a\ud800b", "a\udfffb", None, 123, True,
])
def test_workstream_is_safe_redis_key_part_rejects_bad(bad_part):
    assert workstream._is_safe_redis_key_part(bad_part) is False


@pytest.mark.parametrize("good_part", ["room-1", "seat_2", "abc.def", str(uuid.uuid4())])
def test_workstream_is_safe_redis_key_part_accepts_good(good_part):
    assert workstream._is_safe_redis_key_part(good_part) is True


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room", ["", "r:1", "r\r\n1", "r\x001", "r\ud8001"])
async def test_workstream_read_batch_rejects_unsafe_room_id(bad_room):
    assert await workstream.read_workstream_metadata_batch(bad_room, ["seat-1"]) == {}


@pytest.mark.asyncio
async def test_workstream_read_batch_filters_unsafe_seat_ids():
    out = await workstream.read_workstream_metadata_batch("room-safe", ["bad:id", "bad\nid", "bad\x00id"])
    assert out == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("room_id,seat_id", [
    ("r:1", "s1"),
    ("r1", "s:1"),
    ("r\n1", "s1"),
    ("r1", "s\x001"),
    ("r\ud8001", "s1"),
    ("r1", "s\udfff1"),
])
async def test_workstream_write_heartbeat_rejects_unsafe_keys(room_id, seat_id):
    with pytest.raises(ValueError, match="invalid workstream key identifier"):
        await workstream.write_workstream_heartbeat(room_id, seat_id, _valid_heartbeat())


@pytest.mark.asyncio
async def test_workstream_live_redis_roundtrip_and_duplicate():
    tag = uuid.uuid4().hex[:8]
    room_id, seat_id = f"w194r-{tag}", f"w194s-{tag}"
    hb = _valid_heartbeat(seat_id=seat_id, epoch=1, seq=1)
    try:
        assert await workstream.write_workstream_heartbeat(room_id, seat_id, hb) is True
        assert await workstream.write_workstream_heartbeat(room_id, seat_id, hb) is False
        loaded = await workstream.read_workstream_metadata_batch(room_id, [seat_id])
        assert seat_id in loaded
        assert loaded[seat_id].current_action == "Running checks"
        hb2 = _valid_heartbeat(seat_id=seat_id, epoch=1, seq=2)
        assert await workstream.write_workstream_heartbeat(room_id, seat_id, hb2) is True
        with pytest.raises(workstream.StaleHeartbeatError):
            await workstream.write_workstream_heartbeat(
                room_id, seat_id, _valid_heartbeat(seat_id=seat_id, epoch=1, seq=1)
            )
    finally:
        workstream._fallback.pop(workstream._key(room_id, seat_id), None)
        client = await workstream._get_redis_async()
        if client is not None:
            await client.delete(workstream._key(room_id, seat_id))


# ---------------------------------------------------------------------------
# 11. activity/workstream_codec.py
# ---------------------------------------------------------------------------


def test_workstream_codec_rejects_utf8_byte_overflow():
    # 5000 4-byte emoji chars = 5000 codepoints <= 16384, but 20000 UTF-8 bytes > 16384!
    big_utf8 = "\U0001f600" * 5000
    assert len(big_utf8) < workstream_codec._MAX_STORED_WIRE_BYTES
    assert len(big_utf8.encode("utf-8")) > workstream_codec._MAX_STORED_WIRE_BYTES
    assert workstream_codec._is_storable_wire_input(big_utf8) is False


@pytest.mark.parametrize("bad_seat_id", ["", "s" * 65])
def test_workstream_codec_rejects_bad_seat_id_length(bad_seat_id):
    raw = json.dumps(_valid_wire_dict(seat_id=bad_seat_id))
    assert workstream_codec._parse_stored(raw, bad_seat_id) is None


@pytest.mark.parametrize("bad_collapsed", [0, -1, True, False, 2**63, "1", 1.5])
def test_workstream_codec_rejects_bad_collapsed_heartbeats(bad_collapsed):
    raw = json.dumps(_valid_wire_dict(collapsed_heartbeats=bad_collapsed))
    assert workstream_codec._parse_stored(raw, "seat-1") is None


@pytest.mark.parametrize("bad_raw", [
    None, 123, [], {}, b"\x00", "a\x00b", "a\ud800b", b"\xff\xfe",
    "{" * 1000,
    json.dumps(_valid_wire_dict(v=2)),
    json.dumps(_valid_wire_dict(epoch=1)),
    json.dumps(_valid_wire_dict(seq=1)),
    json.dumps(_valid_wire_dict(fingerprint="A" * 64)),
    json.dumps(_valid_wire_dict(fingerprint="a" * 63)),
    json.dumps(_valid_wire_dict(updated_at=0)),
    json.dumps(_valid_wire_dict(updated_at=2**63)),
    '{"v":1,"seat_id":"seat-1","extra":NaN}',
])
def test_workstream_codec_parse_stored_fails_closed(bad_raw):
    assert workstream_codec._parse_stored(bad_raw, "seat-1") is None


def test_workstream_codec_roundtrip():
    rec = WorkstreamMetadataRecord(
        seat_id="seat-rt",
        work_state="working",
        phase_code="testing",
        current_action="Building",
        next_step="Testing",
        blocker_hint=None,
        artifact_ref=None,
        updated_at=1_700_000_000_000_000_000,
        collapsed_heartbeats=2**63 - 1,
        ordering=None,
        fingerprint="0123456789abcdef" * 4,
    )
    encoded = workstream_codec._serialize(rec)
    decoded = workstream_codec._parse_stored(encoded, "seat-rt")
    assert decoded is not None
    assert decoded.seat_id == "seat-rt"
    assert decoded.collapsed_heartbeats == 2**63 - 1
    assert workstream_codec._parse_stored(encoded, "wrong-seat") is None


# ---------------------------------------------------------------------------
# 12. activity/workstream_routes.py
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_token", [
    "", "   ", " tok", "tok ", "tok\x00", "tok\n", "tok\r", "tok\x7f",
    "tok\ud800", "tok\udfff",
])
async def test_workstream_actor_rejects_malformed_bearer_tokens(bad_token):
    creds = SimpleNamespace(scheme="Bearer", credentials=bad_token)
    auth_mock = AsyncMock()
    with patch.object(workstream_routes, "get_current_user", new=auth_mock):
        async with sessions() as db:
            with pytest.raises(HTTPException) as exc:
                await workstream_routes._workstream_actor(creds, db)
    assert exc.value.status_code == 401
    auth_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_workstream_actor_missing_credentials_401():
    async with sessions() as db:
        with pytest.raises(HTTPException) as exc:
            await workstream_routes._workstream_actor(None, db)
    assert exc.value.status_code == 401


# ---------------------------------------------------------------------------
# 13. agent/service.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_name", [
    "", "   ", "a/b", "a?b", "a#b", "a\\b", "a@b", "a\x00b", "a\ud800b", " a", "a ",
])
def test_agent_service_rejects_spoofed_local_marker_names(bad_name):
    with pytest.raises(HTTPException) as exc:
        agent_service.validate_registration_url(bad_name, f"local://{bad_name}")
    assert exc.value.status_code == 400


def test_agent_service_allows_clean_local_marker():
    agent_service.validate_registration_url("alpha-bot_1", "local://alpha-bot_1")


@pytest.mark.parametrize("bad_caps", [
    "chat",
    ("chat",),
    {"chat": True},
    None,
    [f"cap{i}" for i in range(65)],
    ["a" * 129],
    [" leading"],
    ["a\x00b"],
])
def test_agent_service_validate_capability_entries_rejects_bad(bad_caps):
    with pytest.raises(ValueError):
        agent_service.validate_capability_entries(bad_caps)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_skills", [
    "skill",
    ({"id": "a"},),
    None,
    [{"id": f"s{i}"} for i in range(65)],
    [{"score": float("nan")}],
    [{"blob": "x" * 1100}],
    ["not-a-dict"],
])
def test_agent_service_validate_skill_entries_rejects_bad(bad_skills):
    with pytest.raises(ValueError):
        agent_service.validate_skill_entries(bad_skills)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 14. api/analytics.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_meta", [
    123,
    {"a": 1},
    "a\x00b",
    "x" * 4097,
    "中" * 1400,  # 4200 UTF-8 bytes > 4096
])
def test_analytics_meta_ok_rejects_bad(bad_meta):
    with pytest.raises(HTTPException) as exc:
        analytics._meta_ok(bad_meta)
    assert exc.value.status_code == 400


def test_analytics_meta_ok_accepts_valid_and_none():
    analytics._meta_ok(None)
    analytics._meta_ok('{"via":"home_blank_drawer"}')


@pytest.mark.parametrize("bad_event", [
    {"event_type": "room_enter", "metadata": {"x": 1}},
    {"event_type": "room_create", "metadata": {"via": "unknown"}},
    {"event_type": "message_send", "metadata": {"sender_type": "bot"}},
    {"event_type": "unknown"},
    {"event_type": "room_enter", "room_id": "bad\x00room"},
    {"event_type": "room_enter", "room_id": " room"},
])
def test_analytics_schema_rejects_bad_events(bad_event):
    from pydantic import TypeAdapter
    adapter = TypeAdapter(analytics.TrackEventRequest)
    with pytest.raises(ValidationError):
        adapter.validate_python(bad_event)


# ---------------------------------------------------------------------------
# 15. api/home_summary.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_query", [
    "cursor=",
    "cursor=%20abc",
    "cursor=abc%20",
    "cursor=a&cursor=b",
    "cursor=" + "a" * 513,
    "cursor=a%00b",
    "cursor=a%0Ab",
    "cursor=a%0Db",
    "cursor=a%1Fb",
    "cursor=a%7Fb",
])
def test_home_summary_validate_cursor_rejects_bad(bad_query):
    req = _make_request([], query=bad_query)
    with pytest.raises(HTTPException) as exc:
        home_summary._validate_home_cursor(req)
    assert exc.value.status_code == 422


def test_home_summary_validate_cursor_accepts_valid_and_absent():
    home_summary._validate_home_cursor(_make_request([]))
    home_summary._validate_home_cursor(_make_request([], query="cursor=" + "a" * 512))


def test_home_summary_validate_cursor_rejects_surrogate():
    req = _make_request([], query="cursor=ok")
    with patch.object(req.query_params, "getlist", return_value=["bad\ud800cur"]):
        with pytest.raises(HTTPException) as exc:
            home_summary._validate_home_cursor(req)
    assert exc.value.status_code == 422


# ---------------------------------------------------------------------------
# 16. api/invites_agent.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_sig", [
    "", "short", "0x" + "a" * 199,
    " " + "a" * 20, "a" * 20 + " ",
    "a" * 10 + " " + "b" * 10,
    "a" * 10 + "\x00" + "b" * 10,
    "a" * 10 + "\n" + "b" * 10,
    "a" * 10 + "\r" + "b" * 10,
    "a" * 10 + "\x01" + "b" * 10,
    "a" * 10 + "\x7f" + "b" * 10,
    "a" * 10 + "\u200b" + "b" * 10,
    1234567890,
])
def test_invites_agent_signature_text_is_exact_rejects_bad(bad_sig):
    assert invites_agent._signature_text_is_exact(bad_sig) is False


def test_invites_agent_signature_text_is_exact_accepts_hex():
    assert invites_agent._signature_text_is_exact("0x" + "ab" * 65) is True


@pytest.mark.parametrize("bad_tok", ["", "a" * 65, "../x", "a b", "a\x00b"])
def test_invites_agent_require_canonical_token_404(bad_tok):
    with pytest.raises(HTTPException) as exc:
        invites_agent._require_canonical_invite_token(bad_tok)
    assert exc.value.status_code == 404


# ---------------------------------------------------------------------------
# 17. api/invites_identity.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_addr", [
    "", " ", " 0xabc", "0xabc ", "0x a", "0x\x00a", "0x\na", "0x\ra",
    "0x\x01a", "0x\x7fa", "0x\ud800a", "0x\udfffa", "0x" + "a" * 127,
    None, 123,
])
def test_invites_identity_rejects_bad_agent_addresses(bad_addr):
    with pytest.raises(ValueError, match="invalid agent address"):
        invites_identity._agent_username_for_address(bad_addr)


def test_invites_identity_accepts_valid_eth_address():
    addr = "0x" + "ab" * 20
    assert invites_identity._agent_username_for_address(addr) == f"agent-xmtp-{addr}"


# ---------------------------------------------------------------------------
# 18. api/invites_redeem.py
# ---------------------------------------------------------------------------


def test_invites_redeem_consumed_response_handles_missing_timestamps():
    room = SimpleNamespace(xmtp_group_id="grp-1")
    red = SimpleNamespace(id="rd-1", decided_at=None, created_at=None)
    out = invites_redeem._consumed_redeem_response(room, "rm-1", ["task.run"], red)
    assert out["status"] == "consumed"
    assert out["room_id"] == "rm-1"
    assert out["xmtp_group_id"] == "grp-1"
    assert datetime.fromisoformat(out["redeemed_at"]).tzinfo is not None


def test_invites_redeem_consumed_response_prefers_explicit_redeemed_at():
    room = SimpleNamespace(xmtp_group_id="grp-1")
    red = SimpleNamespace(id="rd-1", decided_at=None, created_at=None)
    out = invites_redeem._consumed_redeem_response(
        room, "rm-1", [], red, redeemed_at="2026-01-01T00:00:00+00:00"
    )
    assert out["redeemed_at"] == "2026-01-01T00:00:00+00:00"


# ---------------------------------------------------------------------------
# 19. api/invites_support.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_scope", [
    None, 123, True, ["payment.send"], {},
    "payment.send", "banking.read", "credentials.get", "password.read",
    "card.charge", "wallet.sign", "data.export_all", " PAYMENT.PAY ",
])
def test_invites_support_scope_is_forbidden_fails_closed(bad_scope):
    assert invites_support.scope_is_forbidden(bad_scope) is True


@pytest.mark.parametrize("good_scope", ["task.run", "calendar.free_busy", "email.receipt", "repo.read"])
def test_invites_support_scope_is_forbidden_allows_safe(good_scope):
    assert invites_support.scope_is_forbidden(good_scope) is False


@pytest.mark.parametrize("bad_scopes", [
    "task.run",
    ("task.run",),
    {"task.run"},
    None,
    123,
    ["task.run"] * 65,
    ["payment.send"],
    ["data.export_all"],
    ["a\x00b"],
    ["a\ud800b"],
    [""],
    ["1bad"],
    [123],
])
def test_invites_support_validate_scope_list_rejects_bad(bad_scopes):
    with pytest.raises(HTTPException) as exc:
        invites_support.validate_scope_list(bad_scopes)  # type: ignore[arg-type]
    assert exc.value.status_code == 422


def test_invites_support_validate_scope_list_normalizes_and_dedupes():
    assert invites_support.validate_scope_list(["Task.Run", " task.run ", "repo.read"]) == [
        "task.run", "repo.read"
    ]


# ---------------------------------------------------------------------------
# 20. api/templates.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_key", [
    "", "   ", " key", "key ", "k\x00y", "k\ny", "k\u200by", "k" * 65, None, 123,
])
def test_templates_build_settings_rejects_bad_template_key(bad_key):
    with pytest.raises(HTTPException) as exc:
        templates_api._build_settings(
            template_key=bad_key,
            house_rules=None,
            team_config_markdown=None,
            default_max_rounds=None,
        )
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_rounds", [True, False, 0, -1, 65, 1.5, "3"])
def test_templates_build_settings_rejects_bad_default_max_rounds(bad_rounds):
    with pytest.raises(HTTPException) as exc:
        templates_api._build_settings(
            template_key="code_review",
            house_rules=None,
            team_config_markdown=None,
            default_max_rounds=bad_rounds,
        )
    assert exc.value.status_code == 422


def test_templates_build_settings_accepts_valid_minimal():
    out = templates_api._build_settings(
        template_key="code_review",
        house_rules={"scopes": {"task.run": "ask"}, "notes": ["note"]},
        team_config_markdown="# team",
        default_max_rounds=3,
    )
    assert out["template_key"] == "code_review"
    assert out["default_max_rounds"] == 3


# ---------------------------------------------------------------------------
# 21. core/pagination.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw_values,val", [
    ("1", 1),
    ("0", 0),
    (b"1", 1),
    (bytearray(b"1"), 1),
    ({"1": "1"}, 1),
    ({"1"}, 1),
    (1, 1),
    (["01"], 1),
    (["+1"], 1),
    (["1", "1"], 1),
    (["1 "], 1),
    ([" 1"], 1),
    (["1"], True),
    (["1"], False),
    (["1"], 1.0),
    (["1"], 2),
])
def test_pagination_canonical_integer_query_value_rejects_bad(raw_values, val):
    assert pagination.canonical_integer_query_value(raw_values, val) is False


@pytest.mark.parametrize("raw_values,val", [
    ([], 1),
    (["0"], 0),
    (["1"], 1),
    (["-1"], -1),
    (("42",), 42),
    ([str(pagination.MAX_PAGE_AT_LIMIT_200)], pagination.MAX_PAGE_AT_LIMIT_200),
])
def test_pagination_canonical_integer_query_value_accepts_valid(raw_values, val):
    assert pagination.canonical_integer_query_value(raw_values, val) is True


@pytest.mark.parametrize("bad_text", [
    "01", "-0", "+1", " 1", "1 ", "1_0", "1.0", "1e2", "١", "1\n", "", True, 1.0,
])
def test_pagination_canonical_integer_boundary_rejects_bad(bad_text):
    with pytest.raises(ValueError):
        pagination.canonical_integer_boundary(bad_text)


# ---------------------------------------------------------------------------
# 22. core/timestamps.py
# ---------------------------------------------------------------------------


def test_timestamps_validate_rejects_non_timedelta_utcoffset():
    dt = datetime(2026, 1, 1, 0, 0, tzinfo=_BadOffsetTZ("not-a-timedelta"))
    with pytest.raises(ValueError, match="must include a timezone"):
        timestamps.validate_client_timestamp(dt)


def test_timestamps_validate_rejects_none_utcoffset():
    dt = datetime(2026, 1, 1, 0, 0, tzinfo=_BadOffsetTZ(None))
    with pytest.raises(ValueError, match="must include a timezone"):
        timestamps.validate_client_timestamp(dt)


@pytest.mark.parametrize("bad_now", ["2026-01-01", 123, True, object()])
def test_timestamps_validate_rejects_non_datetime_now(bad_now):
    dt = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="now must be a datetime"):
        timestamps.validate_client_timestamp(dt, now=bad_now)  # type: ignore[arg-type]


def test_timestamps_validate_rejects_naive_and_far_future():
    ref = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="must include a timezone"):
        timestamps.validate_client_timestamp(datetime(2026, 6, 1, 12, 0), now=ref)
    with pytest.raises(ValueError, match="too far in the future"):
        timestamps.validate_client_timestamp(ref + timedelta(minutes=5, seconds=1), now=ref)
    ok = ref + timedelta(minutes=5)
    assert timestamps.validate_client_timestamp(ok, now=ref) == ok


# ---------------------------------------------------------------------------
# 23. files/multipart.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_max", [True, False, -1, -100, 1.5, "10", None])
def test_multipart_rejects_invalid_max_file_bytes(bad_max):
    req = _make_request([("content-type", "multipart/form-data; boundary=abc")])
    with pytest.raises(ValueError, match="max_file_bytes"):
        multipart.MultipartUploadStream(req, max_file_bytes=bad_max)  # type: ignore[arg-type]


def test_multipart_rejects_duplicate_content_length_headers():
    req = _make_request([
        ("content-type", "multipart/form-data; boundary=abc"),
        ("content-length", "10"),
        ("content-length", "20"),
    ])
    with pytest.raises(HTTPException) as exc:
        multipart.MultipartUploadStream(req, max_file_bytes=1024)
    assert exc.value.status_code == 400
    assert exc.value.detail == "Invalid content length"


@pytest.mark.parametrize("bad_cl", ["-1", "10.0", "10a", "+10", " 10", "10 "])
def test_multipart_rejects_malformed_content_length(bad_cl):
    req = _make_request([
        ("content-type", "multipart/form-data; boundary=abc"),
        ("content-length", bad_cl),
    ])
    with pytest.raises(HTTPException) as exc:
        multipart.MultipartUploadStream(req, max_file_bytes=1024)
    assert exc.value.status_code == 400


def test_multipart_accepts_single_valid_header():
    req = _make_request([
        ("content-type", "multipart/form-data; boundary=abc123"),
        ("content-length", "128"),
    ])
    stream = multipart.MultipartUploadStream(req, max_file_bytes=1024)
    assert stream.filename is None


# ---------------------------------------------------------------------------
# 24. files/storage.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_name", [
    "", ".", "..", "a/b", "a\\b", "../evil", "sub/file.txt", "a\x00b",
    "a\ud800b", "a\udfffb", None, 123,
])
def test_storage_new_stored_name_rejects_unsafe(bad_name):
    with pytest.raises(ValueError, match="invalid stored filename"):
        file_storage.new_stored_name(bad_name)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_name", [
    "", ".", "..", "a/b", "a\\b", "../evil", "sub/file.txt", "a\x00b",
    "a\ud800b", "a\udfffb", None, 123,
])
def test_storage_temp_name_for_rejects_unsafe(bad_name):
    with pytest.raises(ValueError, match="invalid stored filename"):
        file_storage.temp_name_for(bad_name)  # type: ignore[arg-type]


def test_storage_name_roundtrip_and_safe_child_path(tmp_path: Path):
    stored = file_storage.new_stored_name("report.pdf")
    temp = file_storage.temp_name_for(stored)
    assert file_storage.stored_name_from_temp(temp) == stored
    assert file_storage.safe_child_path(tmp_path, "room-1", stored) == (tmp_path / "room-1" / stored).resolve()
    assert file_storage.safe_child_path(tmp_path, "..", "secret") is None
    assert file_storage.safe_child_path(tmp_path, "/etc/passwd") is None
    assert file_storage.safe_child_path(tmp_path, "a\x00b") is None


# ---------------------------------------------------------------------------
# 25. knowledge/service.py
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("content,query,size", [
    (None, "q", 10),
    ("text", None, 10),
    (123, "q", 10),
    ("text", 123, 10),
    ("text", "q", 0),
    ("text", "q", -5),
    ("text", "q", True),
    ("text", "q", False),
    ("text", "q", 10.5),
])
def test_knowledge_snippet_handles_invalid_args(content, query, size):
    assert knowledge_service._snippet(content, query, size) == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("title,content", [
    (None, "body"),
    ("title", None),
    (123, "body"),
    ("title", 123),
    ("t\x00itle", "body"),
    ("title", "bo\x00dy"),
    ("t\ud800itle", "body"),
    ("title", "bo\udfffdy"),
])
async def test_knowledge_create_doc_rejects_bad_text_before_db(title, content):
    async with sessions() as db:
        get_mock = AsyncMock()
        db.get = get_mock  # type: ignore[method-assign]
        with pytest.raises(ValueError, match="invalid knowledge document text"):
            await knowledge_service.create_doc(db, "r1", title, content, author_id="u1")
        get_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_knowledge_service_create_get_list_search_roundtrip():
    tag = uuid.uuid4().hex[:8]
    uid, rid = f"w194ku-{tag}", f"w194kr-{tag}"
    async with sessions() as db:
        db.add(_make_user(uid, f"w194ku_{tag}"))
        await db.flush()
        db.add(_make_room(rid, uid, transport="hub"))
        await db.flush()
        db.add(RoomPermission(room_id=rid, user_id=uid, role="owner"))
        await db.commit()
    async with sessions() as db:
        doc = await knowledge_service.create_doc(db, rid, f"Spec {tag}", f"Contains 100%_match {tag}", author_id=uid)
    async with sessions() as db:
        fetched = await knowledge_service.get_doc(db, rid, doc.id)
        docs, has_more = await knowledge_service.list_docs(db, rid, limit=1, offset=0)
        hits = await knowledge_service.search_docs(db, rid, "100%_match")
        miss = await knowledge_service.search_docs(db, rid, "100XXmatch")
    assert fetched is not None and fetched.id == doc.id
    assert len(docs) == 1 and has_more is False
    assert len(hits) == 1 and hits[0]["id"] == doc.id
    assert miss == []


# ---------------------------------------------------------------------------
# 26. Additional parameterized boundary matrices (pushing deterministic coverage)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127])
def test_agent_card_rejects_every_ascii_control_char(char_code):
    with pytest.raises(ValueError):
        agent_card._validated_public_url(f"https://example.com/{chr(char_code)}")


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127])
def test_rpc_method_rejects_every_ascii_control_char(char_code):
    with pytest.raises(ValueError):
        a2a_server._validate_rpc_method(f"a{chr(char_code)}b")


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127])
def test_signature_text_is_exact_rejects_every_ascii_control_char(char_code):
    assert invites_agent._signature_text_is_exact("a" * 10 + chr(char_code) + "b" * 10) is False


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127])
def test_agent_username_for_address_rejects_every_ascii_control_char(char_code):
    with pytest.raises(ValueError):
        invites_identity._agent_username_for_address(f"0xabc{chr(char_code)}def")


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127])
def test_workstream_key_part_rejects_every_ascii_control_char(char_code):
    assert workstream._is_safe_redis_key_part(f"s{chr(char_code)}1") is False


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127])
def test_home_cursor_rejects_every_ascii_control_char(char_code):
    req = _make_request([], query="cursor=ok")
    with patch.object(req.query_params, "getlist", return_value=[f"c{chr(char_code)}1"]):
        with pytest.raises(HTTPException) as exc:
            home_summary._validate_home_cursor(req)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127])
def test_workstream_actor_bearer_rejects_every_ascii_control_char(char_code):
    creds = SimpleNamespace(scheme="Bearer", credentials=f"tok{chr(char_code)}val")

    async def _run():
        async with sessions() as db:
            with pytest.raises(HTTPException) as exc:
                await workstream_routes._workstream_actor(creds, db)
            assert exc.value.status_code == 401

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 27. Fixed-seed Hypothesis property tests
# ---------------------------------------------------------------------------


@seed(_SEED)
@hyp_settings(**HYP)
@given(n=st.integers(min_value=-(2**62), max_value=2**62))
def test_hyp_pagination_canonical_integer_roundtrip(n):
    text = str(n)
    assert pagination.is_canonical_integer_text(text) is True
    assert pagination.canonical_integer_boundary(text) == n
    assert pagination.canonical_integer_query_value([text], n) is True
    assert pagination.canonical_integer_query_value(text, n) is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(name=st.text(alphabet=st.characters(whitelist_categories=("L", "N"), min_codepoint=48, max_codepoint=122), min_size=1, max_size=40))
def test_hyp_storage_temp_name_roundtrip(name):
    stored = file_storage.new_stored_name(name)
    temp = file_storage.temp_name_for(stored)
    assert file_storage.stored_name_from_temp(temp) == stored


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    prefix=st.text(alphabet="abc123", max_size=8),
    bad_ch=st.sampled_from(["/", "\\", "\0"]),
    suffix=st.text(alphabet="xyz456", max_size=8),
)
def test_hyp_storage_rejects_traversal_and_nulls(prefix, bad_ch, suffix):
    bad = f"{prefix}{bad_ch}{suffix}"
    with pytest.raises(ValueError):
        file_storage.new_stored_name(bad)
    with pytest.raises(ValueError):
        file_storage.temp_name_for(bad)


@seed(_SEED)
@hyp_settings(**HYP)
@given(host=st.from_regex(r"[a-z0-9]{1,12}\.example\.com", fullmatch=True))
def test_hyp_agent_card_valid_https_hosts(host):
    card = agent_card.build_hub_card(f"https://{host}")
    assert card.supported_interfaces[0].url == f"https://{host}/a2a/rpc"
    assert card.supported_interfaces[1].url == f"https://{host}/a2a"


@seed(_SEED)
@hyp_settings(**HYP)
@given(offset_seconds=st.integers(min_value=-3600, max_value=300))
def test_hyp_timestamps_accepts_within_future_skew(offset_seconds):
    ref = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    val = ref + timedelta(seconds=offset_seconds)
    assert timestamps.validate_client_timestamp(val, now=ref) == val


@seed(_SEED)
@hyp_settings(**HYP)
@given(offset_seconds=st.integers(min_value=301, max_value=86400))
def test_hyp_timestamps_rejects_beyond_future_skew(offset_seconds):
    ref = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    val = ref + timedelta(seconds=offset_seconds)
    with pytest.raises(ValueError, match="too far in the future"):
        timestamps.validate_client_timestamp(val, now=ref)


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    seat_id=st.from_regex(r"seat-[a-z0-9]{1,16}", fullmatch=True),
    collapsed=st.integers(min_value=1, max_value=2**63 - 1),
)
def test_hyp_workstream_codec_roundtrip(seat_id, collapsed):
    rec = WorkstreamMetadataRecord(
        seat_id=seat_id,
        work_state="working",
        phase_code="testing",
        current_action="Checking",
        next_step="Done",
        blocker_hint=None,
        artifact_ref=None,
        updated_at=1_700_000_000_000_000_000,
        collapsed_heartbeats=collapsed,
        ordering=None,
        fingerprint="f" * 64,
    )
    decoded = workstream_codec._parse_stored(workstream_codec._serialize(rec), seat_id)
    assert decoded is not None
    assert decoded.collapsed_heartbeats == collapsed


@seed(_SEED)
@hyp_settings(**HYP)
@given(addr=st.from_regex(r"0x[0-9a-f]{40}", fullmatch=True))
def test_hyp_invites_identity_eth_address(addr):
    assert invites_identity._agent_username_for_address(addr) == f"agent-xmtp-{addr}"


@seed(_SEED)
@hyp_settings(**HYP)
@given(bad_int=st.one_of(
    st.booleans(),
    st.just(float("nan")),
    st.just(float("inf")),
    st.just(float("-inf")),
    st.floats(max_value=0.0, allow_nan=False, allow_infinity=False),
    st.floats(min_value=86400.01, allow_nan=False, allow_infinity=False),
))
def test_hyp_sse_sweeper_rejects_non_numeric_interval(bad_int):
    with pytest.raises(ValueError):
        SSEQuotaSweeper(lambda: None, interval=bad_int)


@seed(_SEED)
@hyp_settings(**HYP)
@given(scope=st.sampled_from(["payment.", "banking.", "credentials.", "password.", "card.", "wallet."]).flatmap(
    lambda p: st.from_regex(r"[a-z]{1,10}", fullmatch=True).map(lambda s: p + s)
))
def test_hyp_invites_support_forbidden_prefixes_blocked(scope):
    assert invites_support.scope_is_forbidden(scope) is True
    with pytest.raises(HTTPException) as exc:
        invites_support.validate_scope_list([scope])
    assert exc.value.status_code == 422
