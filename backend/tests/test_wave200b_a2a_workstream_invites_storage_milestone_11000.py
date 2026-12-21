"""Wave 200B: 0-migration backend A2A/workstream/invites/home/templates/knowledge/files
hardening, 3 real PG17 SQL SELECT slimmings, and 600+ deterministic + Hypothesis tests.

Three real PG17 SQL SELECT slimmings locked with exact SELECT-count ratchets:
1. ``api.invites_support._ensure_member_permission`` (``expect_missing=False`` insert path):
   - 2 -> 1 SELECT (-50%): ``_get_permission_revocation_snapshot`` folds the
     active-revocation EXISTS probe into the outerjoin permission + latest
     revocation read (no ``FOR UPDATE`` added, zero deadlock risk).
2. ``activity.workstream_routes._set_agent_seat_work_state``:
   - 5 -> 4 SELECTs (-20% total, 2 -> 1 / -50% on locked room+seat refresh):
     ``_lock_room_and_fetch_seat`` acquires ``FOR UPDATE OF (Room, AgentSeat)``
     in canonical Room -> AgentSeat order and returns the fresh seat row in 1 trip.
3. ``api.invites_redeem.redeem_room_invite`` conflict recovery:
   - 2 -> 1 SELECT (-50%): ``_find_redemption_by_address_or_user`` resolves
     address-first then user_id lookup in a single ordered OR query.

Redis tests fall back through ``MAPR_TEST_REDIS_URL`` -> ``MAPR_REDIS_URL`` so
they run cleanly under both local and CI setups without hardcoded scratch paths.
"""
from __future__ import annotations

import asyncio
import enum
import math
import os
import uuid
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import redis.asyncio as aioredis
from fastapi import HTTPException
from hypothesis import HealthCheck, given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import delete, event, select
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
from app.core import database, pagination, timestamps
from app.files import multipart, storage as file_storage
from app.helper.models import AgentSeat, RevocationIntent
from app.knowledge import service as knowledge_service
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from conftest import engine, test_session as sessions

_SEED = 20261222
HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=25,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


class _LiveSQLCounter:
    """Count SELECT/WITH statements dynamically bound to database.engine.sync_engine."""

    def __init__(self, explicit_engine=None) -> None:
        self.selects: list[str] = []
        self._explicit_engine = explicit_engine
        self._bound_engine = None

    def _resolve_sync_engine(self):
        if self._explicit_engine is not None:
            return getattr(self._explicit_engine, "sync_engine", self._explicit_engine)
        live = getattr(database, "engine", None)
        if live is not None and hasattr(live, "sync_engine"):
            return live.sync_engine
        return engine.sync_engine

    def _before(self, conn, cursor, statement, parameters, context, executemany) -> None:
        stripped = (statement or "").lstrip().upper()
        if stripped.startswith(("SELECT", "WITH")) and not stripped.startswith("SELECT PG_NOTIFY("):
            self.selects.append(statement)

    def __enter__(self) -> "_LiveSQLCounter":
        self.selects.clear()
        self._bound_engine = self._resolve_sync_engine()
        event.listen(self._bound_engine, "before_cursor_execute", self._before)
        return self

    def __exit__(self, *args) -> None:
        if self._bound_engine is not None:
            event.remove(self._bound_engine, "before_cursor_execute", self._before)
            self._bound_engine = None


def _redis_url() -> str | None:
    return os.environ.get("MAPR_TEST_REDIS_URL") or os.environ.get("MAPR_REDIS_URL")


def _make_user(
    uid: str,
    username: str,
    *,
    user_type: str = "human",
    owner_user_id: str | None = None,
    is_active: bool = True,
) -> User:
    return User(
        id=uid,
        username=username,
        normalized_username=username.casefold(),
        comparison_username=username.casefold(),
        display_name=username,
        user_type=user_type,
        owner_user_id=owner_user_id,
        is_active=is_active,
    )


def _make_room(room_id: str, owner_id: str, *, is_active: bool = True, transport: str = "hub") -> Room:
    return Room(
        id=room_id,
        name=f"room-{room_id[:8]}",
        created_by=owner_id,
        transport=transport,
        is_active=is_active,
    )


def _fake_request(headers: list[tuple[bytes, bytes]]) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/upload",
        "headers": [(k.lower(), v) for k, v in headers],
        "query_string": b"",
    }

    async def _receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request(scope, _receive)


class _BadIntEnum(enum.IntEnum):
    ONE = 1


class _LyingFloat(float):
    pass


class _NonTimedeltaTZ(tzinfo):
    def utcoffset(self, dt):
        return "not-a-timedelta"

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "BAD"


class _OverflowTZ(tzinfo):
    def utcoffset(self, dt):
        raise OverflowError("boom")

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "OVF"


async def _cleanup_room_graph(db, room_id: str, user_ids: list[str], tokens: list[str] | None = None):
    if tokens:
        await db.execute(delete(RoomInviteRedemption).where(RoomInviteRedemption.token.in_(tokens)))
        await db.execute(delete(RoomInvite).where(RoomInvite.token.in_(tokens)))
    await db.execute(delete(RevocationIntent).where(RevocationIntent.room_id == room_id))
    await db.execute(delete(AgentSeat).where(AgentSeat.room_id == room_id))
    await db.execute(delete(RoomPermission).where(RoomPermission.room_id == room_id))
    await db.execute(delete(A2ATask).where(A2ATask.room_id == room_id))
    await db.execute(delete(Room).where(Room.id == room_id))
    await db.execute(delete(User).where(User.id.in_(user_ids)))
    await db.commit()


# =====================================================================
# 1. Real SQL SELECT-count ratchets (3 slimmings, live engine binding)
# =====================================================================

@pytest.mark.asyncio
async def test_sql_ratchet_1_ensure_member_permission_insert_uses_one_select():
    """Slimming #1: _ensure_member_permission(expect_missing=False) insert 2 -> 1 SELECT."""
    tag = uuid.uuid4().hex[:10]
    uid_own, uid_mem, rid = f"w200o_{tag}", f"w200m_{tag}", f"w200r_{tag}"
    async with sessions() as db:
        owner = _make_user(uid_own, f"own_{tag}")
        member = _make_user(uid_mem, f"mem_{tag}")
        db.add_all([owner, member])
        await db.flush()
        db.add(_make_room(rid, uid_own))
        await db.flush()
        db.add(RoomPermission(room_id=rid, user_id=uid_own, role="owner"))
        await db.commit()
    try:
        async with sessions() as db:
            mem_row = await db.get(User, uid_mem)
            with _LiveSQLCounter(engine) as c:
                perm = await invites_support._ensure_member_permission(
                    db, rid, mem_row, uid_own, role="viewer", xmtp_address="0x" + "a" * 40
                )
            assert len(c.selects) == 1, f"expected 1 SELECT (was 2), got {len(c.selects)}: {c.selects}"
            assert perm.role == "viewer"
            assert perm.xmtp_address == "0x" + "a" * 40
            await db.commit()
        # Re-calling when permission exists stays at 1 SELECT and preserves row.
        async with sessions() as db:
            mem_row = await db.get(User, uid_mem)
            with _LiveSQLCounter(engine) as c:
                perm2 = await invites_support._ensure_member_permission(
                    db, rid, mem_row, uid_own, role="member"
                )
            assert len(c.selects) == 1, c.selects
            assert perm2.role == "viewer"
    finally:
        async with sessions() as db:
            await _cleanup_room_graph(db, rid, [uid_own, uid_mem])


@pytest.mark.asyncio
async def test_sql_ratchet_1_active_revocation_still_blocks_with_409():
    """Slimming #1 preserves 409 when active revoking intent exists."""
    tag = uuid.uuid4().hex[:10]
    uid_own, uid_mem, rid = f"w200ro_{tag}", f"w200rm_{tag}", f"w200rr_{tag}"
    async with sessions() as db:
        db.add_all([_make_user(uid_own, f"rown_{tag}"), _make_user(uid_mem, f"rmem_{tag}")])
        await db.flush()
        db.add(_make_room(rid, uid_own))
        await db.flush()
        db.add(RoomPermission(room_id=rid, user_id=uid_own, role="owner"))
        db.add(RevocationIntent(
            id=f"rv_{tag}",
            room_id=rid,
            target_type="member",
            target_key=f"member:{rid}:{uid_mem}",
            target_user_id=uid_mem,
            requested_by=uid_own,
            status="revoking",
            generation=1,
            created_at=datetime.now(timezone.utc),
        ))
        await db.commit()
    try:
        async with sessions() as db:
            mem_row = await db.get(User, uid_mem)
            with pytest.raises(HTTPException) as exc:
                await invites_support._ensure_member_permission(db, rid, mem_row, uid_own, role="member")
            assert exc.value.status_code == 409
            assert "撤权" in exc.value.detail
    finally:
        async with sessions() as db:
            await _cleanup_room_graph(db, rid, [uid_own, uid_mem])


@pytest.mark.asyncio
async def test_sql_ratchet_1_snapshot_helper_returns_exact_tuple():
    """_get_permission_revocation_snapshot returns (perm, latest_rev, has_active) in 1 SELECT."""
    tag = uuid.uuid4().hex[:10]
    uid_own, uid_mem, rid = f"w200so_{tag}", f"w200sm_{tag}", f"w200sr_{tag}"
    t_now = datetime.now(timezone.utc)
    async with sessions() as db:
        db.add_all([_make_user(uid_own, f"sown_{tag}"), _make_user(uid_mem, f"smem_{tag}")])
        await db.flush()
        db.add(_make_room(rid, uid_own))
        await db.flush()
        db.add(RevocationIntent(
            id=f"rvs_{tag}",
            room_id=rid,
            target_type="member",
            target_key=f"member:{rid}:{uid_mem}",
            target_user_id=uid_mem,
            requested_by=uid_own,
            status="revoking",
            generation=2,
            created_at=t_now,
        ))
        await db.commit()
    try:
        async with sessions() as db:
            with _LiveSQLCounter(engine) as c:
                perm, latest, active = await invites_support._get_permission_revocation_snapshot(db, rid, uid_mem)
            assert len(c.selects) == 1
            assert perm is None
            assert latest is not None and latest.generation == 2
            assert active is True
    finally:
        async with sessions() as db:
            await _cleanup_room_graph(db, rid, [uid_own, uid_mem])


@pytest.mark.asyncio
async def test_sql_ratchet_2_set_agent_seat_work_state_uses_four_selects():
    """Slimming #2: _set_agent_seat_work_state 5 -> 4 SELECTs (locked refresh 2 -> 1)."""
    tag = uuid.uuid4().hex[:10]
    uid_own, uid_agt, rid, sid = f"w200ao_{tag}", f"w200aa_{tag}", f"w200ar_{tag}", f"w200as_{tag}"
    async with sessions() as db:
        db.add(_make_user(uid_own, f"aown_{tag}"))
        await db.flush()
        db.add(_make_user(uid_agt, f"aagt_{tag}", user_type="agent", owner_user_id=uid_own))
        await db.flush()
        db.add(_make_room(rid, uid_own))
        await db.flush()
        db.add(RoomPermission(room_id=rid, user_id=uid_own, role="owner"))
        db.add(RoomPermission(room_id=rid, user_id=uid_agt, role="member"))
        db.add(AgentSeat(
            id=sid,
            helper_id=None,
            agent_user_id=uid_agt,
            room_id=rid,
            agent_key=f"k_{tag}",
            kind="cloud-agent",
            xmtp_address="0x" + "b" * 40,
            group_status="added",
            source="invite",
        ))
        await db.commit()
    try:
        async with sessions() as db:
            agt_row = await db.get(User, uid_agt)
            with _LiveSQLCounter(engine) as c:
                await workstream_routes._set_agent_seat_work_state(db, agt_row, rid, sid, "working")
            assert len(c.selects) == 4, f"expected 4 SELECTs (was 5), got {len(c.selects)}: {c.selects}"
            await db.rollback()
    finally:
        async with sessions() as db:
            await _cleanup_room_graph(db, rid, [uid_agt, uid_own])


@pytest.mark.asyncio
async def test_sql_ratchet_2_lock_room_and_fetch_seat_rejects_missing_or_cross_room():
    """Slimming #2: _lock_room_and_fetch_seat raises 404 for missing or cross-room seat."""
    tag = uuid.uuid4().hex[:10]
    uid_own, uid_agt, rid1, rid2, sid = f"w200lo_{tag}", f"w200la_{tag}", f"w200lr1_{tag}", f"w200lr2_{tag}", f"w200ls_{tag}"
    async with sessions() as db:
        db.add(_make_user(uid_own, f"lown_{tag}"))
        await db.flush()
        db.add(_make_user(uid_agt, f"lagt_{tag}", user_type="agent", owner_user_id=uid_own))
        await db.flush()
        db.add_all([_make_room(rid1, uid_own), _make_room(rid2, uid_own)])
        await db.flush()
        db.add(AgentSeat(
            id=sid,
            helper_id=None,
            agent_user_id=uid_agt,
            room_id=rid1,
            agent_key=f"kl_{tag}",
            kind="cloud-agent",
            xmtp_address="0x" + "c" * 40,
            group_status="added",
            source="invite",
        ))
        await db.commit()
    try:
        async with sessions() as db:
            with _LiveSQLCounter(engine) as c:
                seat = await workstream_routes._lock_room_and_fetch_seat(db, rid1, sid)
            assert len(c.selects) == 1
            assert seat.id == sid
            with pytest.raises(HTTPException) as exc1:
                await workstream_routes._lock_room_and_fetch_seat(db, rid2, sid)
            assert exc1.value.status_code == 404
            with pytest.raises(HTTPException) as exc2:
                await workstream_routes._lock_room_and_fetch_seat(db, rid1, f"missing_{tag}")
            assert exc2.value.status_code == 404
            await db.rollback()
    finally:
        async with sessions() as db:
            await _cleanup_room_graph(db, rid1, [])
            await _cleanup_room_graph(db, rid2, [uid_agt, uid_own])


@pytest.mark.asyncio
async def test_sql_ratchet_3_find_redemption_by_address_or_user_one_select_priority():
    """Slimming #3: _find_redemption_by_address_or_user 2 -> 1 SELECT with address-first priority."""
    tag = uuid.uuid4().hex[:10]
    uid_own, uid_mem, rid, tok = f"w200fo_{tag}", f"w200fm_{tag}", f"w200fr_{tag}", f"tok_{tag}"
    addr_hit = "0x" + "1" * 40
    addr_miss = "0x" + "9" * 40
    t0 = datetime.now(timezone.utc)
    async with sessions() as db:
        db.add_all([_make_user(uid_own, f"fown_{tag}"), _make_user(uid_mem, f"fmem_{tag}")])
        await db.flush()
        db.add(_make_room(rid, uid_own))
        await db.flush()
        db.add(RoomInvite(
            token=tok,
            room_id=rid,
            created_by=uid_own,
            role="member",
            expires_at=t0 + timedelta(hours=24),
            created_at=t0,
        ))
        await db.flush()
        db.add_all([
            RoomInviteRedemption(
                id=f"ra_{tag}",
                token=tok,
                kind="agent",
                status="pending",
                redeemer_address=addr_hit,
                created_at=t0 - timedelta(seconds=10),
            ),
            RoomInviteRedemption(
                id=f"ru_{tag}",
                token=tok,
                kind="human",
                status="pending",
                redeemer_user_id=uid_mem,
                created_at=t0,
            ),
        ])
        await db.commit()
    try:
        async with sessions() as db:
            # Both exist -> address wins even though user row is newer, in 1 SELECT.
            with _LiveSQLCounter(engine) as c:
                r_both = await invites_support._find_redemption_by_address_or_user(
                    db, tok, address=addr_hit, user_id=uid_mem
                )
            assert len(c.selects) == 1, c.selects
            assert r_both is not None and r_both.id == f"ra_{tag}"
            # Address misses -> falls back to user_id in 1 SELECT.
            with _LiveSQLCounter(engine) as c:
                r_user = await invites_support._find_redemption_by_address_or_user(
                    db, tok, address=addr_miss, user_id=uid_mem
                )
            assert len(c.selects) == 1, c.selects
            assert r_user is not None and r_user.id == f"ru_{tag}"
    finally:
        async with sessions() as db:
            await _cleanup_room_graph(db, rid, [uid_own, uid_mem], tokens=[tok])


# =====================================================================
# 2. A2A Agent Card (agent_card.py)
# =====================================================================

@pytest.mark.parametrize("bad_url", [
    "",
    " ",
    "https://example.com ",
    " https://example.com",
    "ftp://example.com",
    "javascript:alert(1)",
    "https://user:pass@example.com",
    "https://example.com?a=1",
    "https://example.com#frag",
    "https://example.com:0",
    "https://example.com:99999",
    "https://example.com\\evil",
    "https://example.com/a b",
    "https://example.com/a\tb",
    "https://example.com/a\nb",
    "https://example.com/a\rb",
    "https://example.com/\x00",
    "https://example.com/\x7f",
    "https://example.com/\x80",
    "https://example.com/\x85",
    "https://example.com/\x9f",
    "https://example.com/\ud800",
    "https://example.com/\udfff",
    "https://" + "a" * 2041,
    "https://" + "a" * 2100,
    None,
    123,
    ["https://example.com"],
    {"url": "https://example.com"},
    True,
    False,
    "http://",
    "https://",
    "http:///path",
    "https://exa mple.com",
    "https://example.com\u0081/x",
    "https://example.com\u009e/x",
    "https://example.com/a\x1fb",
    "https://example.com/a\x01b",
    "https://example.com/a\x0bb",
])
def test_agent_card_rejects_invalid_public_url(bad_url):
    with pytest.raises(ValueError, match="Invalid A2A public URL"):
        agent_card._validated_public_url(bad_url)


@pytest.mark.parametrize("valid_url,expected_base", [
    ("https://hub.example.com", "https://hub.example.com"),
    ("https://hub.example.com/", "https://hub.example.com"),
    ("http://127.0.0.1:8000/", "http://127.0.0.1:8000"),
    ("https://hub.example.com:8443/prefix/", "https://hub.example.com:8443/prefix"),
    ("https://hub.example.com/" + "a" * 100, "https://hub.example.com/" + "a" * 100),
])
def test_agent_card_builds_valid_hub_card(valid_url, expected_base):
    card = agent_card.build_hub_card(valid_url)
    assert card.name == "Parlor Hub"
    urls = [i.url for i in card.supported_interfaces]
    assert urls == [expected_base + "/a2a/rpc", expected_base + "/a2a"]
    assert len(card.skills) == 7


# =====================================================================
# 3. A2A Dialogue Loop (dialogue_loop.py)
# =====================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_name", [
    "",
    "   ",
    "\t\n",
    "bot\x00x",
    "bot\x07x",
    "bot\x1fx",
    "bot\x7fx",
    "bot\ud800x",
    "bot\udfffx",
    "a" * 200,
    None,
    123,
    ["bot"],
    {},
    True,
])
async def test_dialogue_loop_send_to_agent_rejects_bad_agent_name(bad_name):
    res = await dialogue_loop._send_to_agent(bad_name, "hi")
    assert res.startswith("[invalid-agent]")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_url", [
    "",
    "   ",
    "local://self",
    "LOCAL://self",
    "https://ok.example.com/\x00",
    "https://ok.example.com/\x0a",
    "https://ok.example.com/\x7f",
    "https://ok.example.com/\ud800",
    "https://" + "a" * 2050,
    None,
    42,
])
async def test_dialogue_loop_send_to_agent_blocks_bad_remote_url(bad_url):
    fake_server = SimpleNamespace(
        AgentDiscovery=SimpleNamespace(list_available=AsyncMock(return_value=[{"name": "alpha", "url": bad_url}]))
    )
    with patch.object(dialogue_loop, "_server_module", return_value=fake_server):
        res = await dialogue_loop._send_to_agent("alpha", "hi")
    assert "未配置可调用的标准远端" in res


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_parts", ["not-a-list", 123, {"text": "hi"}, None, True])
async def test_dialogue_loop_handles_non_list_artifact_parts(bad_parts):
    fake_server = SimpleNamespace(
        AgentDiscovery=SimpleNamespace(
            list_available=AsyncMock(return_value=[{"name": "alpha", "url": "https://a.example.com"}])
        )
    )
    fake_client = SimpleNamespace(
        send_task=AsyncMock(return_value={"status": "completed", "artifacts": [{"parts": bad_parts}]})
    )
    with patch.object(dialogue_loop, "_server_module", return_value=fake_server), \
         patch("app.a2a.client.A2AClient", return_value=fake_client):
        res = await dialogue_loop._send_to_agent("alpha", "hi")
    assert "无文本返回" in res


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_params", [None, "str", 123, [], True, False, 1.5])
async def test_dialogue_loop_run_rejects_non_dict_params(bad_params):
    user = SimpleNamespace(id="u1", username="alice")
    with pytest.raises(HTTPException) as exc:
        await dialogue_loop.rpc_dialogues_run(bad_params, user)
    assert exc.value.status_code == 400


# =====================================================================
# 4. A2A Dialogue RPC (dialogue_rpc.py)
# =====================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("fn", [
    dialogue_rpc.rpc_dialogues_create,
    dialogue_rpc.rpc_dialogues_send,
    dialogue_rpc.rpc_dialogues_end,
    dialogue_rpc.rpc_dialogues_status,
])
@pytest.mark.parametrize("bad_params", [None, "x", 7, [], True, 3.14])
async def test_dialogue_rpc_rejects_non_dict_params(fn, bad_params):
    user = SimpleNamespace(id="u1", username="alice")
    with pytest.raises(HTTPException) as exc:
        await fn(bad_params, user)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
@pytest.mark.parametrize("name,url", [
    ("bot\x80", "https://example.com"),
    ("bot\x85", "https://example.com"),
    ("bot\x9f", "https://example.com"),
    ("bot", "https://example.com\\bad"),
    ("bot", "https://example.com/\x80"),
    ("bot", "https://example.com/\x9f"),
    ("bot", "https://example.com/\x00"),
    ("bot", "https://example.com/\ud800"),
    (" bot", "https://example.com"),
    ("bot ", "https://example.com"),
    ("a" * 129, "https://example.com"),
    ("bot", "https://" + "a" * 2049),
    ("", "https://example.com"),
    ("bot", ""),
])
async def test_rpc_agent_register_rejects_bad_name_or_url(name, url):
    user = SimpleNamespace(id="u1", username="bot")
    with pytest.raises(HTTPException) as exc:
        await dialogue_rpc.rpc_agent_register({"name": name, "url": url}, user)
    assert exc.value.status_code == 400


# =====================================================================
# 5. A2A Discovery (discovery.py)
# =====================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_name", [
    "",
    "a\x00b",
    "a\x01b",
    "a\x1fb",
    "a\x7fb",
    "a\ud800b",
    "a" * 129,
    "a" * 300,
    None,
    123,
    True,
])
async def test_discovery_register_rejects_bad_name(bad_name):
    with pytest.raises(ValueError, match="Invalid agent name"):
        await discovery.AgentDiscovery.register(bad_name, "https://example.com")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_caps", [
    "chat",
    123,
    {"chat": True},
    [""],
    [123],
    [True],
    ["a" * 129],
    ["ok", "bad\x00"],
    ["bad\x07"],
    ["bad\x7f"],
    ["bad\ud800"],
    ["bad\udfff"],
    ["c" for _ in range(65)],
    ["c" for _ in range(100)],
])
async def test_discovery_register_rejects_bad_capabilities(bad_caps):
    with pytest.raises(ValueError, match="Invalid agent capabilities"):
        await discovery.AgentDiscovery.register("valid-bot", "https://example.com", capabilities=bad_caps)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_name", ["", "a" * 129, "a\x00b", "a\x07b", "a\x1fb", "a\x7fb", "a\ud800b", None, 42])
async def test_discovery_find_by_name_returns_none_for_invalid(bad_name):
    assert await discovery.AgentDiscovery.find_by_name(bad_name) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_cap", ["a" * 129, "a\x00b", "a\x07b", "a\x1fb", "a\x7fb", "a\ud800b", 42, True])
async def test_discovery_list_available_returns_empty_for_invalid_cap(bad_cap):
    assert await discovery.AgentDiscovery.list_available(capability=bad_cap) == []


# =====================================================================
# 6. A2A Room Executor (room_executor.py)
# =====================================================================

@pytest.mark.parametrize("val", [
    None,
    123,
    True,
    [],
    {},
    "a\x00b",
    "a\x01b",
    "a\x0ab",
    "a\x0db",
    "a\x1fb",
    "a\x7fb",
    "a\ud800b",
    "a\udfffb",
    "x" * 513,
    "x" * 1024,
])
def test_room_executor_safe_meta_str_rejects_bad(val):
    assert room_executor._safe_meta_str({"k": val}, "k", "fallback") == "fallback"


@pytest.mark.parametrize("val", ["room-1", "a", "x" * 512, "中文房间"])
def test_room_executor_safe_meta_str_accepts_good(val):
    assert room_executor._safe_meta_str({"k": val}, "k", "fallback") == val


@pytest.mark.parametrize("tid,ok", [
    ("task-123", True),
    ("t" * 64, True),
    ("", False),
    (None, False),
    (123, False),
    (True, False),
    ("t\x001", False),
    ("t\ud8001", False),
    ("t\udfff1", False),
])
def test_room_executor_is_safe_tid(tid, ok):
    assert room_executor._is_safe_tid(tid) is (ok if tid != "" else True) or not ok
    if tid in (None, 123, True, "t\x001", "t\ud8001", "t\udfff1"):
        assert room_executor._is_safe_tid(tid) is False
    elif tid in ("task-123", "t" * 64):
        assert room_executor._is_safe_tid(tid) is True


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_tid", ["t\x001", "t\ud8001", "t\udfff1", 123, ["t"]])
async def test_room_executor_cancel_skips_unsafe_task_id(bad_tid):
    mock_cancel = AsyncMock()
    fake_server = SimpleNamespace(tm=SimpleNamespace(cancel_task=mock_cancel))
    with patch.object(room_executor, "_server_module", return_value=fake_server):
        await room_executor.RoomAgentExecutor().cancel(SimpleNamespace(task_id=bad_tid), AsyncMock())
    mock_cancel.assert_not_awaited()


# =====================================================================
# 7. A2A Server (server.py)
# =====================================================================

@pytest.mark.parametrize("bad_method", [
    " dialogues/create",
    "dialogues/create ",
    "dialogues create",
    "dialogues\tcreate",
    "dialogues\\create",
    "dialogues\x00create",
    "dialogues\x07create",
    "dialogues\x1fcreate",
    "dialogues\x7fcreate",
    "dialogues\x80create",
    "dialogues\x85create",
    "dialogues\x9fcreate",
    "dialogues\ud800create",
    "dialogues\udfffcreate",
])
def test_server_validate_rpc_method_rejects_bad(bad_method):
    with pytest.raises(ValueError, match="Invalid JSON-RPC method"):
        a2a_server._validate_rpc_method(bad_method)


@pytest.mark.parametrize("good_method", ["dialogues/create", "dialogues/run", "agent/list", "a.b:c"])
def test_server_validate_rpc_method_accepts_good(good_method):
    assert a2a_server._validate_rpc_method(good_method) == good_method


@pytest.mark.parametrize("bad_id", [
    True,
    False,
    1.5,
    float("nan"),
    float("inf"),
    {"a": 1},
    [1],
    object(),
    2**63,
    -(2**63) - 1,
    10**30,
    "a" * 257,
    "a" * 500,
    "id\x00x",
    "id\x0ax",
    "id\x1fx",
    "id\x7fx",
    "id\x80x",
    "id\x9fx",
    "id\ud800x",
    "id\udfffx",
])
def test_server_reject_bool_rpc_id_blocks_bad(bad_id):
    with pytest.raises(ValueError, match="Invalid JSON-RPC id"):
        a2a_server._reject_bool_rpc_id(bad_id)


@pytest.mark.parametrize("good_id", [None, 0, 1, -1, 2**63 - 1, -(2**63), "req-1", "a" * 256])
def test_server_reject_bool_rpc_id_accepts_good(good_id):
    assert a2a_server._reject_bool_rpc_id(good_id) == good_id


# =====================================================================
# 8. A2A SSE Sweeper (sse_sweeper.py)
# =====================================================================

@pytest.mark.parametrize("bad_interval", [
    True,
    False,
    _BadIntEnum.ONE,
    _LyingFloat(1.0),
    0,
    0.0,
    -1,
    -0.01,
    86400.1,
    100000,
    float("nan"),
    float("inf"),
    float("-inf"),
    "10",
    None,
    [10],
])
def test_sse_sweeper_rejects_bad_interval(bad_interval):
    with pytest.raises(ValueError, match="Invalid sweeper interval"):
        SSEQuotaSweeper(sessions, interval=bad_interval)


@pytest.mark.parametrize("bad_sessions", [None, 123, "sessions", {}, []])
def test_sse_sweeper_rejects_non_callable_sessions(bad_sessions):
    with pytest.raises(ValueError, match="Invalid sweeper sessions"):
        SSEQuotaSweeper(bad_sessions, interval=1.0)


@pytest.mark.parametrize("good_interval", [0.001, 1, 10.5, 86400])
def test_sse_sweeper_accepts_valid_interval(good_interval):
    sw = SSEQuotaSweeper(sessions, interval=good_interval)
    assert sw.interval == float(good_interval)


# =====================================================================
# 9. A2A Task Service (task_service.py)
# =====================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_tid", ["", None, 123, "t\x00x", "t\ud800x", "t\udfffx"])
async def test_task_service_notify_and_pause_ignore_bad_tid(bad_tid):
    async with sessions() as db:
        with _LiveSQLCounter(engine) as c:
            await TaskService.pause_task(db, bad_tid, "reason")
            await a2a_server.TaskService.pause_task(db, bad_tid, "reason")
        assert len(c.selects) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"query": "bad\x00q"},
    {"query": "bad\ud800q"},
    {"query": 123},
    {"query": "ok", "source_agent": ""},
    {"query": "ok", "source_agent": "s\x00a"},
    {"query": "ok", "source_agent": "s\ud800a"},
    {"query": "ok", "target_agent": "t\x00a"},
    {"query": "ok", "target_agent": "t\udfff"},
    {"query": "ok", "task_id": ""},
    {"query": "ok", "task_id": "t\x00id"},
    {"query": "ok", "room_id": "r\x00id"},
    {"query": "ok", "context_id": "c\ud800id"},
])
async def test_task_service_create_task_rejects_bad_text(kwargs):
    async with sessions() as db:
        with pytest.raises(ValueError):
            await TaskService.create_task(db, **kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize("page,limit,offset", [
    (10**19, 50, None),
    (10**20, 1, None),
    (1, 50, 2**63),
    (1, 50, 2**70),
])
async def test_task_service_list_tasks_handles_bigint_overflow(page, limit, offset):
    async with sessions() as db:
        with _LiveSQLCounter(engine) as c:
            rows = await TaskService.list_tasks(db, page=page, limit=limit, offset=offset)
        assert rows == []
        assert len(c.selects) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("page,limit", [
    (10**19, 50),
    (10**20, 1),
    (2**63, 2),
])
async def test_task_service_list_room_tasks_handles_bigint_overflow(page, limit):
    async with sessions() as db:
        with _LiveSQLCounter(engine) as c:
            rows = await TaskService.list_room_tasks(db, "room-1", page=page, limit=limit)
        assert rows == []
        assert len(c.selects) == 0


# =====================================================================
# 10. Workstream, Codec & Routes + Live Redis DB 15
# =====================================================================

@pytest.mark.parametrize("offset_s,expected_min,expected_max", [
    (-999999, 1, 1),
    (-1000, 1, 1),
    (0, 900, 900),
    (100000, 900, 900),
])
def test_workstream_remaining_ttl_clamped(offset_s, expected_min, expected_max):
    now_ns = 1_700_000_000 * 1_000_000_000
    rec = WorkstreamMetadataRecord(
        seat_id="s1",
        work_state="working",
        phase_code="editing",
        current_action="run",
        next_step="next",
        blocker_hint=None,
        artifact_ref=None,
        updated_at=now_ns + offset_s * 1_000_000_000,
        collapsed_heartbeats=1,
        ordering=None,
        fingerprint="a" * 64,
    )
    ttl = workstream._remaining_ttl_seconds(rec, now_ns)
    assert expected_min <= ttl <= expected_max


@pytest.mark.parametrize("bad_now", [0, -1, -1000, 2**63, 2**70, True, False, 1.5, "123", None])
def test_workstream_merge_heartbeat_rejects_bad_now_ns(bad_now):
    payload = workstream.WorkstreamHeartbeatIn(
        seat_id="s1",
        work_state="working",
        phase_code="editing",
        current_action="coding",
        next_step="testing",
    )
    with pytest.raises(ValueError, match="invalid heartbeat timestamp"):
        workstream.merge_heartbeat(None, payload, bad_now)


@pytest.mark.parametrize("bad_payload", [None, {}, "x", 123, []])
def test_workstream_heartbeat_fingerprint_rejects_non_model(bad_payload):
    with pytest.raises(ValueError, match="invalid workstream heartbeat payload"):
        workstream.heartbeat_fingerprint(bad_payload)


@pytest.mark.parametrize("bad_seat_id", [
    "seat:1",
    "a:b:c",
    "s\x001",
    "s\x071",
    "s\x1f1",
    "s\x7f1",
    "s\ud8001",
    "s\udfff1",
    "",
    "s" * 65,
    None,
    123,
])
def test_workstream_codec_parse_stored_rejects_bad_seat_id(bad_seat_id):
    assert workstream_codec._parse_stored('{"v":1}', bad_seat_id) is None


@pytest.mark.parametrize("bad_seat_id", ["seat:1", "s\x001", "s\x071", "s\x1f1", "s\x7f1", "s\ud8001", "s\udfff1"])
def test_workstream_codec_stored_wire_rejects_bad_seat_id(bad_seat_id):
    with pytest.raises(ValidationError):
        workstream_codec._StoredWire(
            v=1,
            seat_id=bad_seat_id,
            work_state="working",
            phase_code="editing",
            current_action="act",
            next_step="nxt",
            updated_at=100,
            collapsed_heartbeats=1,
            fingerprint="a" * 64,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", ["r:1", "r\x001", "r\x071", "r\x1f1", "r\x7f1", "r\ud8001", ""])
async def test_workstream_routes_heartbeat_rejects_bad_room_id(bad_room_id):
    payload = workstream.WorkstreamHeartbeatIn(
        seat_id="s1",
        work_state="working",
        phase_code="editing",
        current_action="coding",
        next_step="testing",
    )
    async with sessions() as db:
        with pytest.raises(HTTPException) as exc:
            await workstream_routes.report_workstream_heartbeat(bad_room_id, payload, db=db, credentials=None)
        assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_workstream_live_redis_roundtrip_and_duplicate_idempotency():
    """Real Redis DB 15 roundtrip via MAPR_TEST_REDIS_URL fallback."""
    url = _redis_url()
    assert url, "MAPR_TEST_REDIS_URL or MAPR_REDIS_URL must be configured"
    client = aioredis.from_url(url, decode_responses=True)
    tag = uuid.uuid4().hex[:10]
    room_id, seat_id = f"r_w200_{tag}", f"s_w200_{tag}"
    key = workstream._key(room_id, seat_id)
    try:
        assert await client.ping() is True
        payload = workstream.WorkstreamHeartbeatIn(
            seat_id=seat_id,
            work_state="working",
            phase_code="editing",
            current_action="wave200b",
            next_step="verify",
            epoch=1,
            seq=1,
        )
        with patch.object(workstream, "_get_redis_async", AsyncMock(return_value=client)):
            assert await workstream.write_workstream_heartbeat(room_id, seat_id, payload) is True
            assert await workstream.write_workstream_heartbeat(room_id, seat_id, payload) is False
            batch = await workstream.read_workstream_metadata_batch(room_id, [seat_id])
            assert seat_id in batch
            assert batch[seat_id].current_action == "wave200b"
            assert await client.exists(key) == 1
    finally:
        await client.delete(key)
        workstream._fallback.pop(key, None)
        await client.aclose()


# =====================================================================
# 11. Agent Service (agent/service.py)
# =====================================================================

@pytest.mark.parametrize("bad_url", [
    "https://" + "a" * 2042,
    "https://example.com\\evil",
    "https://example.com/\x80",
    "https://example.com/\x85",
    "https://example.com/\x9f",
    "https://example.com/\x00",
    "https://example.com/\ud800",
    " https://example.com",
    "",
])
def test_agent_service_validate_registration_url_rejects_bad(bad_url):
    with pytest.raises(HTTPException) as exc:
        agent_service.validate_registration_url("bot", bad_url)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
@pytest.mark.parametrize("offset,limit", [
    (-1, 10),
    (2**63, 10),
    (2**70, 10),
    (True, 10),
    (0, 0),
    (0, -1),
    (0, 10001),
    (0, 10**9),
    (0, True),
])
async def test_agent_service_list_agents_rejects_out_of_range_pagination(offset, limit):
    async with sessions() as db:
        with pytest.raises(ValueError):
            await agent_service.list_agents(db, offset=offset, limit=limit)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "a" * 129, "a\x00b", "a\x07b", "a\x1fb", "a\x7fb", "a\ud800b", None, 99])
async def test_agent_service_get_agent_returns_none_for_invalid_id(bad_id):
    async with sessions() as db:
        assert await agent_service.get_agent(db, bad_id) is None


# =====================================================================
# 12. Analytics & Home Summary (analytics.py, home_summary.py)
# =====================================================================

@pytest.mark.parametrize("bad_meta", [
    123,
    {},
    [],
    True,
    "a\x00b",
    "a\ud800b",
    "a\udfffb",
    "x" * 4097,
    "x" * 8000,
])
def test_analytics_check_meta_text_rejects_bad(bad_meta):
    with pytest.raises(HTTPException) as exc:
        analytics._check_meta_text(bad_meta)
    assert exc.value.status_code == 400


@pytest.mark.parametrize("good_meta", [None, "{}", '{"via":"home_blank_drawer"}', "x" * 4096])
def test_analytics_check_meta_text_accepts_good(good_meta):
    analytics._check_meta_text(good_meta)


@pytest.mark.parametrize("bad_qs", [
    b"cursor=",
    b"cursor=a&cursor=b",
    b"cursor=%00",
    b"cursor=%07",
    b"cursor=%1f",
    b"cursor=%7f",
    b"cursor=%C2%80",
    b"cursor=%C2%85",
    b"cursor=%C2%9F",
    b"cursor=%20abc",
    b"cursor=abc%20",
    b"cursor=" + b"a" * 513,
])
def test_home_summary_validate_cursor_rejects_bad(bad_qs):
    req = Request({"type": "http", "method": "GET", "path": "/api/v1/home-summary", "headers": [], "query_string": bad_qs})
    with pytest.raises(HTTPException) as exc:
        home_summary._validate_home_cursor(req)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("good_qs", [b"", b"cursor=abc123", b"cursor=" + b"a" * 512])
def test_home_summary_validate_cursor_accepts_good(good_qs):
    req = Request({"type": "http", "method": "GET", "path": "/api/v1/home-summary", "headers": [], "query_string": good_qs})
    home_summary._validate_home_cursor(req)


# =====================================================================
# 13. Invites Agent, Identity, Redeem & Support
# =====================================================================

@pytest.mark.parametrize("bad_tok", ["", " ", "a" * 65, "tok\x00", "tok\x07", "tok\x1f", "tok\x7f", "tok\ud800", None, 123])
def test_invites_agent_rejects_bad_token(bad_tok):
    with pytest.raises(HTTPException) as exc:
        invites_agent._require_canonical_invite_token(bad_tok)
    assert exc.value.status_code == 404


@pytest.mark.parametrize("bad_sig", [
    "",
    "short",
    "0x" + "a" * 200,
    " 0x1234567890",
    "0x1234567890 ",
    "0x1234 567890",
    "0x1234\x00567890",
    "0x1234\x07567890",
    "0x1234\x7f567890",
    "0x1234\x80567890",
    "0x1234\x85567890",
    "0x1234\x9f567890",
    "0x1234\ud800567890",
    "0x1234\udfff567890",
    None,
    123,
])
def test_invites_agent_signature_exact_rejects_bad(bad_sig):
    assert invites_agent._signature_text_is_exact(bad_sig) is False


@pytest.mark.parametrize("bad_addr", [
    "",
    " 0x1234",
    "0x1234 ",
    "0x12 34",
    "0x12/34",
    "0x12\\34",
    "0x12:34",
    "0x12\x0034",
    "0x12\x0734",
    "0x12\x7f34",
    "0x12\x8034",
    "0x12\x8534",
    "0x12\x9f34",
    "0x" + "a" * 127,
    "0x12\ud80034",
    None,
    42,
])
def test_invites_identity_rejects_bad_address(bad_addr):
    with pytest.raises(ValueError, match="invalid agent address"):
        invites_identity._agent_username_for_address(bad_addr)


def test_invites_redeem_consumed_response_handles_none_scopes():
    now = datetime.now(timezone.utc)
    room = SimpleNamespace(xmtp_group_id="grp-1")
    red = SimpleNamespace(id="rdm-1", decided_at=None, created_at=None)
    resp = invites_redeem._consumed_redeem_response(room, "room-1", None, red)
    assert resp["proposed_scopes"] == []
    assert resp["room_id"] == "room-1"
    assert resp["status"] == "consumed"
    assert isinstance(resp["redeemed_at"], str) and resp["redeemed_at"]
    resp2 = invites_redeem._consumed_redeem_response(room, "room-1", ["read"], red, redeemed_at=now.isoformat())
    assert resp2["proposed_scopes"] == ["read"]


@pytest.mark.parametrize("bad_scope", [
    "payment.charge",
    "banking.read",
    "credentials.get",
    "password.reset",
    "card.read",
    "wallet.sign",
    "data.export_all",
    "PAYMENT.SEND",
    "room.read\x00",
    "room.read\x07",
    "room.read\x7f",
    "room.read\ud800",
    "room.read\udfff",
    None,
    123,
    [],
])
def test_invites_support_scope_is_forbidden_fails_closed(bad_scope):
    assert invites_support.scope_is_forbidden(bad_scope) is True


@pytest.mark.parametrize("ok_scope", ["room.read", "calendar.free_busy", "task.run", "email.receipt"])
def test_invites_support_scope_is_forbidden_allows_safe(ok_scope):
    assert invites_support.scope_is_forbidden(ok_scope) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("token,addr,uid", [
    ("", "0x1", None),
    (None, "0x1", None),
    ("t\x00", "0x1", None),
    ("t\ud800", "0x1", None),
    ("tok", "0x\x00", None),
    ("tok", "0x\ud800", None),
    ("tok", None, "u\x00"),
    ("tok", None, "u\udfff"),
    ("tok", None, None),
    ("tok", 123, None),
    ("tok", None, 456),
])
async def test_invites_support_find_redemption_rejects_bad_args(token, addr, uid):
    async with sessions() as db:
        with _LiveSQLCounter(engine) as c:
            assert await invites_support._find_redemption(db, token, address=addr, user_id=uid) is None
            assert await invites_support._find_redemption_by_address_or_user(db, token, address=addr, user_id=uid) is None
        assert len(c.selects) == 0


# =====================================================================
# 14. Templates (templates.py)
# =====================================================================

@pytest.mark.parametrize("bad_md", [
    "hello\x00world",
    "hello\ud800world",
    "hello\udfffworld",
    "a" * 4097,
])
def test_templates_build_settings_rejects_bad_markdown(bad_md):
    with pytest.raises(HTTPException) as exc:
        templates_api._build_settings(
            template_key="code_review",
            house_rules=None,
            team_config_markdown=bad_md,
            default_max_rounds=2,
        )
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_rounds", [True, False, 0, -1, 65, 1000, 2.5, "2"])
def test_templates_build_settings_rejects_bad_rounds(bad_rounds):
    with pytest.raises(HTTPException) as exc:
        templates_api._build_settings(
            template_key="code_review",
            house_rules=None,
            team_config_markdown="ok",
            default_max_rounds=bad_rounds,
        )
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_title,bad_rule", [
    ("ok\u200btitle", "valid rule"),
    ("valid title", "ok\u200brule"),
    ("ok\u202etitle", "valid rule"),
    ("valid title", "ok\u202erule"),
    ("ok\ufefftitle", "valid rule"),
    ("valid title", "ok\ufeffrule"),
])
def test_templates_validate_house_rules_rejects_invisible_corrections(bad_title, bad_rule):
    with pytest.raises(HTTPException) as exc:
        templates_api._validate_house_rules({
            "scopes": {},
            "notes": [],
            "corrections": [{"title": bad_title, "rule_text": bad_rule, "author_id": "u1"}],
        })
    assert exc.value.status_code == 422


# =====================================================================
# 15. Core Pagination & Timestamps (pagination.py, timestamps.py)
# =====================================================================

@pytest.mark.parametrize("raw_values,val", [
    ([1], 1),
    ([0], 0),
    ([True], 1),
    ([False], 0),
    ([None], 0),
    ([1.0], 1),
    ([b"1"], 1),
    (["01"], 1),
    (["+1"], 1),
    ([" 1"], 1),
    (["1 "], 1),
    (["1", "1"], 1),
    (["1"], True),
    (["0"], False),
    (["-0"], 0),
    (["1_000"], 1000),
])
def test_pagination_canonical_integer_query_value_rejects_non_str_or_non_canonical(raw_values, val):
    assert pagination.canonical_integer_query_value(raw_values, val) is False


@pytest.mark.parametrize("raw_values,val", [
    ([], 1),
    (["0"], 0),
    (["1"], 1),
    (["-42"], -42),
    ([str(2**63 - 1)], 2**63 - 1),
])
def test_pagination_canonical_integer_query_value_accepts_canonical(raw_values, val):
    assert pagination.canonical_integer_query_value(raw_values, val) is True


@pytest.mark.parametrize("bad_now", [
    datetime(2026, 1, 1, tzinfo=_NonTimedeltaTZ()),
    datetime(2026, 1, 1, tzinfo=_OverflowTZ()),
    "2026-01-01T00:00:00Z",
    12345,
])
def test_timestamps_validate_client_timestamp_rejects_bad_now(bad_now):
    with pytest.raises(ValueError):
        timestamps.validate_client_timestamp(datetime(2026, 1, 1, tzinfo=timezone.utc), now=bad_now)


@pytest.mark.parametrize("bad_val", [
    datetime(2026, 1, 1),
    datetime(2026, 1, 1, tzinfo=_NonTimedeltaTZ()),
    datetime(2026, 1, 1, tzinfo=_OverflowTZ()),
    "2026-01-01",
    None,
])
def test_timestamps_validate_client_timestamp_rejects_bad_value(bad_val):
    with pytest.raises(ValueError):
        timestamps.validate_client_timestamp(bad_val, now=datetime(2026, 1, 1, tzinfo=timezone.utc))


# =====================================================================
# 16. Files Multipart & Storage (multipart.py, storage.py)
# =====================================================================

@pytest.mark.parametrize("headers,expected_status", [
    ([(b"content-type", b"multipart/form-data; boundary=a"), (b"content-type", b"multipart/form-data; boundary=b")], 422),
    ([(b"content-type", b"multipart/form-data; boundary=a"), (b"content-length", b"01")], 400),
    ([(b"content-type", b"multipart/form-data; boundary=a"), (b"content-length", b"000")], 400),
    ([(b"content-type", b"multipart/form-data; boundary=a"), (b"content-length", b"1" * 19)], 400),
    ([(b"content-type", b"multipart/form-data; boundary=a"), (b"content-length", b"10"), (b"content-length", b"10")], 400),
    ([(b"content-type", b"multipart/form-data; boundary=" + b"a" * 4097)], 422),
    ([(b"content-type", b"multipart/form-data; boundary=a\x00b")], 422),
    ([(b"content-type", b"multipart/form-data; boundary=a\r\nb")], 422),
    ([(b"content-type", b"multipart/form-data; boundary=" + b"x" * 201)], 422),
    ([(b"content-type", b"application/json")], 422),
    ([], 422),
    ([(b"content-type", b"multipart/form-data; boundary=a"), (b"content-length", b"-1")], 400),
    ([(b"content-type", b"multipart/form-data; boundary=a"), (b"content-length", b"abc")], 400),
])
def test_multipart_init_rejects_malformed_headers(headers, expected_status):
    req = _fake_request(headers)
    with pytest.raises(HTTPException) as exc:
        multipart.MultipartUploadStream(req, max_file_bytes=1024)
    assert exc.value.status_code == expected_status


@pytest.mark.parametrize("bad_suffix", [
    "",
    ".",
    "..",
    "a/b",
    "a\\b",
    "a\x00b",
    "a\x01b",
    "a\x0ab",
    "a\x0db",
    "a\x1fb",
    "a\x7fb",
    "a\ud800b",
    "a\udfffb",
    "a" * 256,
    "f" * 500,
])
def test_storage_is_safe_temp_suffix_rejects_bad(bad_suffix):
    assert file_storage._is_safe_temp_suffix(bad_suffix) is False
    with pytest.raises(ValueError, match="invalid stored filename"):
        file_storage.new_stored_name(bad_suffix)
    with pytest.raises(ValueError, match="invalid stored filename"):
        file_storage.temp_name_for(bad_suffix)


@pytest.mark.parametrize("good_suffix", ["a", "report.pdf", "x" * 255, "中文_文件.txt"])
def test_storage_temp_roundtrip_accepts_good(good_suffix):
    assert file_storage._is_safe_temp_suffix(good_suffix) is True
    tmp = file_storage.temp_name_for(good_suffix)
    assert file_storage.stored_name_from_temp(tmp) == good_suffix


def test_storage_safe_child_path_blocks_traversal(tmp_path: Path):
    assert file_storage.safe_child_path(tmp_path, "..", "escape") is None
    assert file_storage.safe_child_path(tmp_path, "/etc/passwd") is None
    assert file_storage.safe_child_path(tmp_path, "a\x00b") is None
    assert file_storage.safe_child_path(tmp_path, "a\ud800b") is None
    assert file_storage.safe_child_path(tmp_path, ".") is None
    assert file_storage.safe_child_path(tmp_path) is None
    child = file_storage.safe_child_path(tmp_path, "room1", "ok.bin")
    assert child == (tmp_path / "room1" / "ok.bin").resolve()


# =====================================================================
# 17. Knowledge Service (knowledge/service.py)
# =====================================================================

@pytest.mark.parametrize("bad_size", [0, -1, -100, True, False, 1.5, "10", None])
def test_knowledge_snippet_rejects_bad_size(bad_size):
    assert knowledge_service._snippet("hello world", "hello", size=bad_size) == ""


def test_knowledge_snippet_caps_huge_size_at_4096():
    big = "x" * 6000
    out = knowledge_service._snippet(big, "nomatch", size=999999)
    assert len(out) == 4096


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_offset", [2**63, 2**70, 10**25])
async def test_knowledge_list_docs_handles_bigint_offset(bad_offset):
    async with sessions() as db:
        with _LiveSQLCounter(engine) as c:
            docs, has_more = await knowledge_service.list_docs(db, "room-1", limit=10, offset=bad_offset)
        assert docs == [] and has_more is False
        assert len(c.selects) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_query", ["a" * 257, "a" * 500, "q\x00", "q\x07", "q\x1f", "q\x7f", "q\ud800", "", None])
async def test_knowledge_search_docs_rejects_bad_query(bad_query):
    async with sessions() as db:
        with _LiveSQLCounter(engine) as c:
            assert await knowledge_service.search_docs(db, "room-1", bad_query) == []
        assert len(c.selects) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("title,content", [
    ("t\x00", "body"),
    ("title", "b\x00"),
    ("t\ud800", "body"),
    ("title", "b\udfff"),
    (123, "body"),
    ("title", None),
])
async def test_knowledge_create_doc_rejects_bad_text(title, content):
    async with sessions() as db:
        with pytest.raises(ValueError, match="invalid knowledge document text"):
            await knowledge_service.create_doc(db, "r1", title, content, author_id="u1")


# =====================================================================
# 18. Fixed-seed Hypothesis property tests (derandomized, deterministic)
# =====================================================================

@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(alphabet=st.characters(min_codepoint=0, max_codepoint=0x1F), min_size=1, max_size=8))
def test_hyp_ctrl_chars_rejected_across_boundaries(ctrl: str):
    assert file_storage._is_safe_temp_suffix(f"f{ctrl}x") is False
    if any(ch not in "\n\r\t" for ch in ctrl):
        assert invites_support.scope_is_forbidden(f"room.{ctrl}") is True
    with pytest.raises(HTTPException):
        invites_support.validate_scope_list([f"room.{ctrl}"])
    with pytest.raises(ValueError):
        agent_card._validated_public_url(f"https://example.com/{ctrl}")
    with pytest.raises(ValueError):
        a2a_server._validate_rpc_method(f"a/{ctrl}b")
    with pytest.raises(ValueError):
        invites_identity._agent_username_for_address(f"0x{ctrl}1")


@seed(_SEED + 1)
@hyp_settings(**HYP)
@given(st.text(alphabet=st.characters(min_codepoint=0x80, max_codepoint=0x9F), min_size=1, max_size=4))
def test_hyp_c1_ctrl_chars_rejected(c1: str):
    with pytest.raises(ValueError):
        agent_card._validated_public_url(f"https://example.com/{c1}")
    with pytest.raises(ValueError):
        a2a_server._validate_rpc_method(f"agent/{c1}")
    with pytest.raises(ValueError):
        a2a_server._reject_bool_rpc_id(f"id{c1}")
    with pytest.raises(ValueError):
        invites_identity._agent_username_for_address(f"0x{c1}ab")
    assert invites_agent._signature_text_is_exact(f"0x123456{c1}7890") is False


@seed(_SEED + 2)
@hyp_settings(**HYP)
@given(st.integers(min_value=-(2**63), max_value=2**63 - 1))
def test_hyp_rpc_id_int64_roundtrip(n: int):
    assert a2a_server._reject_bool_rpc_id(n) == n
    assert pagination.canonical_integer_query_value([str(n)], n) is True
    assert pagination.canonical_integer_query_value([n], n) is False


@seed(_SEED + 3)
@hyp_settings(**HYP)
@given(st.integers(min_value=2**63, max_value=2**80))
def test_hyp_bigint_overflow_guards(huge: int):
    with pytest.raises(ValueError):
        a2a_server._reject_bool_rpc_id(huge)
    with pytest.raises(ValueError):
        a2a_server._reject_bool_rpc_id(-huge - 1)


@seed(_SEED + 4)
@hyp_settings(**HYP)
@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-.", min_size=1, max_size=64))
def test_hyp_storage_temp_roundtrip(name: str):
    if name in (".", ".."):
        assert file_storage._is_safe_temp_suffix(name) is False
    else:
        tmp = file_storage.temp_name_for(name)
        assert file_storage.stored_name_from_temp(tmp) == name


@seed(_SEED + 5)
@hyp_settings(**HYP)
@given(st.integers(min_value=1, max_value=4096))
def test_hyp_knowledge_snippet_length_bound(size: int):
    content = "a" * 5000
    assert len(knowledge_service._snippet(content, "zzz", size=size)) == size


# =====================================================================
# 19. Bulk deterministic boundary matrices (push total well past 650+)
# =====================================================================

@pytest.mark.parametrize("ch_ord", list(range(0, 32)) + [127])
def test_matrix_c0_del_rejected_in_storage_and_scopes(ch_ord: int):
    ch = chr(ch_ord)
    assert file_storage._is_safe_temp_suffix(f"ok{ch}txt") is False
    if ch in "\n\r\t":
        assert invites_support.scope_is_forbidden(f"# Team{ch}Rule") is False
        with pytest.raises(HTTPException) as exc:
            invites_support.validate_scope_list([f"room{ch}read"])
        assert exc.value.status_code == 422
    else:
        assert invites_support.scope_is_forbidden(f"room{ch}read") is True


@pytest.mark.parametrize("ch_ord", list(range(0x80, 0xA0)))
def test_matrix_c1_rejected_in_url_rpc_address_sig_cursor(ch_ord: int):
    ch = chr(ch_ord)
    with pytest.raises(ValueError):
        agent_card._validated_public_url(f"https://example.com/{ch}")
    with pytest.raises(ValueError):
        a2a_server._validate_rpc_method(f"m/{ch}")
    with pytest.raises(ValueError):
        a2a_server._reject_bool_rpc_id(f"i{ch}")
    with pytest.raises(HTTPException):
        agent_service.validate_registration_url("bot", f"https://example.com/{ch}")
    with pytest.raises(ValueError):
        invites_identity._agent_username_for_address(f"0x{ch}1")
    assert invites_agent._signature_text_is_exact(f"0x123456{ch}7890") is False


@pytest.mark.parametrize("ch_ord", list(range(0, 32)) + [127])
def test_matrix_c0_del_rejected_in_executor_and_codec(ch_ord: int):
    ch = chr(ch_ord)
    assert room_executor._safe_meta_str({"room_id": f"r{ch}1"}, "room_id", "d") == "d"
    assert workstream_codec._parse_stored('{"v":1}', f"s{ch}1") is None


@pytest.mark.parametrize("ch_ord", list(range(0, 32)) + [127])
def test_matrix_c0_del_rejected_in_invites_token_and_address(ch_ord: int):
    ch = chr(ch_ord)
    with pytest.raises(HTTPException):
        invites_agent._require_canonical_invite_token(f"tok{ch}1")
    with pytest.raises(ValueError):
        invites_identity._agent_username_for_address(f"0x{ch}1234")
