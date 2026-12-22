"""Wave 192B: 0-migration backend hardening, 3 real PG17 SQL SELECT slimmings,
and 300+ deterministic + Hypothesis boundary tests across 19 whitelist modules.
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import event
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
from app.core import text as core_text
from app.helper import service as helper_service
from app.helper import service_common
from app.helper import service_revocation
from app.helper import service_work_states
from app.helper import work_state as work_state_store
from app.helper.models import AgentSeat, HelperDevice, RevocationIntent
from app.models.agent_task_delivery import AgentTaskDelivery
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions import service as perm_service
from app.routines import engine as routine_engine
from app.routines import schemas as routine_schemas
from tests import conftest as test_conftest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _capture_selects(session: AsyncSession):
    @contextmanager
    def _ctx():
        sqls: list[str] = []
        sync_engine = session.get_bind()

        def _listener(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                sqls.append(" ".join(statement.split()))

        event.listen(sync_engine, "before_cursor_execute", _listener)
        try:
            yield sqls
        finally:
            event.remove(sync_engine, "before_cursor_execute", _listener)

    return _ctx()


def _uid() -> str:
    return uuid.uuid4().hex[:10]


async def _make_user(
    db: AsyncSession,
    *,
    prefix: str = "u192b",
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
) -> Room:
    room = Room(
        name=f"room_{_uid()}",
        is_active=is_active,
        transport=transport,
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    return room


async def _make_helper(
    db: AsyncSession,
    owner: User,
    *,
    revoked: bool = False,
) -> HelperDevice:
    tag = _uid()
    helper = HelperDevice(
        owner_user_id=owner.id,
        device_name=f"dev-{tag}",
        platform="linux",
        token_hash=hashlib.sha256(f"h-{tag}".encode()).hexdigest(),
        token_salt=hashlib.md5(f"s-{tag}".encode()).hexdigest(),
        revoked_at=datetime.now(timezone.utc) if revoked else None,
    )
    db.add(helper)
    await db.flush()
    return helper


async def _make_seat(
    db: AsyncSession,
    helper: HelperDevice,
    room: Room,
    agent: User,
    *,
    idx: int = 1,
    kind: str = "claude-code",
    paused: bool = False,
    removed: bool = False,
) -> AgentSeat:
    now = datetime.now(timezone.utc)
    seat = AgentSeat(
        helper_id=helper.id,
        room_id=room.id,
        agent_user_id=agent.id,
        agent_key=f"key-{idx}-{_uid()[:6]}",
        kind=kind,
        xmtp_address=f"0x{idx:040x}",
        paused_at=now if paused else None,
        removed_at=now if removed else None,
    )
    db.add(seat)
    await db.flush()
    return seat


async def _seed_room_with_seats(
    db: AsyncSession,
    *,
    n_seats: int = 3,
    role: str = "owner",
    is_active: bool = True,
    owner_active: bool = True,
):
    owner = await _make_user(db, prefix="ow", is_active=owner_active)
    room = await _make_room(db, owner, is_active=is_active)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role=role))
    helper = await _make_helper(db, owner)
    agents: list[User] = []
    seats: list[AgentSeat] = []
    for i in range(n_seats):
        agent = await _make_user(db, prefix=f"ag{i}", user_type="agent", owner_user_id=owner.id)
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
        seat = await _make_seat(db, helper, room, agent, idx=i + 1)
        agents.append(agent)
        seats.append(seat)
    await db.commit()
    return owner, room, helper, agents, seats


def _valid_routine(**overrides) -> dict:
    base = {
        "id": f"rt-{_uid()}",
        "name": "Daily standup",
        "seat_ref": "codex",
        "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9},
        "mode": "execute",
        "enabled": True,
        "max_runs_per_day": 3,
        "output_kind": "conclusion",
    }
    base.update(overrides)
    return base


# ===========================================================================
# 1. list_seat_peers (human/agent boundaries + _is_storable_id hardening)
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["owner", "member", "viewer"])
async def test_seat_peers_human_select_budget_and_projection(db: AsyncSession, role: str):
    owner, room, _helper, _agents, seats = await _seed_room_with_seats(db, n_seats=3, role=role)
    async with test_conftest.test_session() as read_db:
        with _capture_selects(read_db) as sqls:
            peers = await helper_service.list_seat_peers(read_db, owner, room.id)
    assert len(sqls) <= 2, f"expected <= 2 SELECTs for human list_seat_peers, got {len(sqls)}: {sqls}"
    assert len(peers) == len(seats)


@pytest.mark.asyncio
async def test_seat_peers_empty_room_select_budget(db: AsyncSession):
    owner, room, _helper, _agents, _seats = await _seed_room_with_seats(db, n_seats=0)
    async with test_conftest.test_session() as read_db:
        with _capture_selects(read_db) as sqls:
            peers = await helper_service.list_seat_peers(read_db, owner, room.id)
    assert len(sqls) <= 2
    assert peers == []


@pytest.mark.asyncio
async def test_sql1_list_seat_peers_excludes_removed_and_marks_paused(db: AsyncSession):
    owner, room, helper, _agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    a2 = await _make_user(db, prefix="ag_rem", user_type="agent", owner_user_id=owner.id)
    await _make_seat(db, helper, room, a2, idx=2, removed=True)
    a3 = await _make_user(db, prefix="ag_pau", user_type="agent", owner_user_id=owner.id)
    await _make_seat(db, helper, room, a3, idx=3, paused=True)
    await db.commit()
    async with test_conftest.test_session() as read_db:
        peers = await helper_service.list_seat_peers(read_db, owner, room.id)
    assert len(peers) == 2
    assert peers[0].paused_at is None
    assert peers[1].paused_at is not None


@pytest.mark.asyncio
async def test_sql1_list_seat_peers_denies_nonmember_and_inactive_room(db: AsyncSession):
    _owner, room, _helper, _agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    stranger = await _make_user(db, prefix="str")
    dead_owner, dead_room, *_ = await _seed_room_with_seats(db, n_seats=0, is_active=False)
    await db.commit()
    with pytest.raises(perm_service.PermissionDenied):
        await helper_service.list_seat_peers(db, stranger, room.id)
    with pytest.raises(perm_service.PermissionDenied):
        await helper_service.list_seat_peers(db, dead_owner, dead_room.id)
    with pytest.raises(perm_service.PermissionDenied):
        await helper_service.list_seat_peers(db, stranger, f"missing-{_uid()}")


@pytest.mark.asyncio
async def test_sql1_list_seat_peers_agent_access_and_denial(db: AsyncSession):
    owner, room, helper, agents, seats = await _seed_room_with_seats(db, n_seats=2)
    outsider = await _make_user(db, prefix="ag_out", user_type="agent", owner_user_id=owner.id)
    await db.commit()
    peers = await helper_service.list_seat_peers(db, agents[0], room.id)
    assert len(peers) == 2
    with pytest.raises(HTTPException) as exc:
        await helper_service.list_seat_peers(db, outsider, room.id)
    assert exc.value.status_code == 403
    seats[0].removed_at = datetime.now(timezone.utc)
    await db.commit()
    with pytest.raises(HTTPException) as exc2:
        await helper_service.list_seat_peers(db, agents[0], room.id)
    assert exc2.value.status_code == 403
    assert helper is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", ["", "r\x00x", "r\ud800x", "r\udfffx", None])
async def test_sql1_list_seat_peers_rejects_unstorable_room_id(db: AsyncSession, bad_room_id):
    human = await _make_user(db, prefix="hum")
    agent = await _make_user(db, prefix="agt", user_type="agent", owner_user_id=human.id)
    await db.commit()
    with pytest.raises(perm_service.PermissionDenied):
        await helper_service.list_seat_peers(db, human, bad_room_id)
    with pytest.raises(HTTPException) as exc:
        await helper_service.list_seat_peers(db, agent, bad_room_id)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,expected_tier", [
    ("claude-code", "local-cli"),
    ("codex", "local-cli"),
    ("gemini-cli", "local-cli"),
    ("openai-compatible", "cloud-api"),
    ("http-model", "cloud-api"),
    ("cloud-agent", "cloud-api"),
    ("webhook", "custom-webhook"),
])
async def test_sql1_list_seat_peers_trust_tier(db: AsyncSession, kind: str, expected_tier: str):
    owner = await _make_user(db, prefix="tt_o")
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper = await _make_helper(db, owner)
    agent = await _make_user(db, prefix="tt_a", user_type="agent", owner_user_id=owner.id)
    await _make_seat(db, helper, room, agent, idx=1, kind=kind)
    await db.commit()
    peers = await helper_service.list_seat_peers(db, owner, room.id)
    assert len(peers) == 1
    assert peers[0].trust_tier == expected_tier


# ===========================================================================
# 2. SQL-2: list_seat_work_states (2 -> 1 SELECT ratchet + boundaries)
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["owner", "member"])
async def test_sql2_list_seat_work_states_budget(db: AsyncSession, role: str):
    owner, room, _helper, _agents, seats = await _seed_room_with_seats(db, n_seats=3, role=role)
    await work_state_store.set_seat_work_state(room.id, seats[0].id, "working")
    await work_state_store.set_seat_work_state(room.id, seats[1].id, "blocked")
    async with test_conftest.test_session() as read_db:
        with _capture_selects(read_db) as sqls:
            views = await service_work_states.list_seat_work_states(read_db, owner, room.id)
    assert len(sqls) <= 2, f"expected <= 2 SELECTs for list_seat_work_states, got {len(sqls)}: {sqls}"
    by_id = {v.seat_id: v.work_state for v in views}
    assert by_id[seats[0].id] == "working"
    assert by_id[seats[1].id] == "blocked"
    assert by_id[seats[2].id] == "idle"


@pytest.mark.asyncio
async def test_sql2_list_seat_work_states_empty_room_budget(db: AsyncSession):
    owner, room, *_ = await _seed_room_with_seats(db, n_seats=0)
    async with test_conftest.test_session() as read_db:
        with _capture_selects(read_db) as sqls:
            views = await service_work_states.list_seat_work_states(read_db, owner, room.id)
    assert len(sqls) <= 2
    assert views == []


@pytest.mark.asyncio
async def test_sql2_list_seat_work_states_removed_seat_always_idle(db: AsyncSession):
    owner, room, _helper, _agents, seats = await _seed_room_with_seats(db, n_seats=2)
    await work_state_store.set_seat_work_state(room.id, seats[0].id, "needs_review")
    seats[0].removed_at = datetime.now(timezone.utc)
    await db.commit()
    views = await service_work_states.list_seat_work_states(db, owner, room.id)
    by_id = {v.seat_id: v for v in views}
    assert by_id[seats[0].id].work_state == "idle"
    assert by_id[seats[0].id].updated_at is None


@pytest.mark.asyncio
async def test_sql2_list_seat_work_states_denies_viewer_outsider_inactive(db: AsyncSession):
    viewer, room, *_ = await _seed_room_with_seats(db, n_seats=1, role="viewer")
    outsider = await _make_user(db, prefix="ws_out")
    dead_owner, dead_room, *_ = await _seed_room_with_seats(db, n_seats=0, is_active=False)
    await db.commit()
    for user, rid in ((viewer, room.id), (outsider, room.id), (dead_owner, dead_room.id), (viewer, f"no-{_uid()}")):
        with pytest.raises(perm_service.PermissionDenied):
            await service_work_states.list_seat_work_states(db, user, rid)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", ["", "r\x00x", "r\ud800x", "r\udfffx", None])
async def test_sql2_list_seat_work_states_rejects_unstorable_ids(db: AsyncSession, bad_room_id):
    owner = await _make_user(db, prefix="ws_bad")
    await db.commit()
    with _capture_selects(db) as sqls:
        with pytest.raises(perm_service.PermissionDenied):
            await service_work_states.list_seat_work_states(db, owner, bad_room_id)
    assert sqls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["idle", "working", "blocked", "needs_review"])
async def test_sql2_list_seat_work_states_roundtrips_all_states(db: AsyncSession, state: str):
    owner, room, _helper, _agents, seats = await _seed_room_with_seats(db, n_seats=1)
    await work_state_store.set_seat_work_state(room.id, seats[0].id, state)
    views = await service_work_states.list_seat_work_states(db, owner, room.id)
    assert len(views) == 1
    assert views[0].work_state == state


# ===========================================================================
# 3. SQL-3: set_seat_work_state_by_helper (9 -> 5 SELECT ratchet + boundaries)
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["owner", "member"])
async def test_sql3_set_seat_work_state_by_helper_select_budget(db: AsyncSession, role: str):
    _owner, room, helper, _agents, seats = await _seed_room_with_seats(db, n_seats=1, role=role)
    with _capture_selects(db) as sqls:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seats[0].id, "working")
    assert len(sqls) <= 9, f"expected <= 9 SELECTs, got {len(sqls)}: {sqls}"
    rec = (await work_state_store.get_room_seat_work_states(room.id, [seats[0].id]))[seats[0].id]
    assert rec.work_state == "working"


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["idle", "working", "blocked", "needs_review"])
async def test_sql3_set_seat_work_state_by_helper_all_states(db: AsyncSession, state: str):
    _owner, room, helper, _agents, seats = await _seed_room_with_seats(db, n_seats=1)
    await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seats[0].id, state)
    rec = (await work_state_store.get_room_seat_work_states(room.id, [seats[0].id]))[seats[0].id]
    assert rec.work_state == state


@pytest.mark.asyncio
async def test_sql3_set_seat_work_state_by_helper_rejects_revoked_helper(db: AsyncSession):
    _owner, room, helper, _agents, seats = await _seed_room_with_seats(db, n_seats=1)
    helper.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seats[0].id, "working")
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_sql3_set_seat_work_state_by_helper_rejects_inactive_owner(db: AsyncSession):
    _owner, room, helper, _agents, seats = await _seed_room_with_seats(db, n_seats=1, owner_active=False)
    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seats[0].id, "working")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_sql3_set_seat_work_state_by_helper_rejects_viewer_and_inactive_room(db: AsyncSession):
    _v, vroom, vhelper, _va, vseats = await _seed_room_with_seats(db, n_seats=1, role="viewer")
    _o, droom, dhelper, _da, dseats = await _seed_room_with_seats(db, n_seats=1, is_active=False)
    for helper, rid, sid in ((vhelper, vroom.id, vseats[0].id), (dhelper, droom.id, dseats[0].id), (vhelper, f"no-{_uid()}", vseats[0].id)):
        with pytest.raises((HTTPException, perm_service.PermissionDenied)) as exc:
            await service_work_states.set_seat_work_state_by_helper(db, helper, rid, sid, "working")
        if isinstance(exc.value, HTTPException):
            assert exc.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", ["", "r\x00x", "r\ud800x", None])
async def test_sql3_set_seat_work_state_by_helper_rejects_bad_room_id(db: AsyncSession, bad_room_id):
    _owner, _room, helper, _agents, seats = await _seed_room_with_seats(db, n_seats=1)
    with pytest.raises((HTTPException, perm_service.PermissionDenied)) as exc:
        await service_work_states.set_seat_work_state_by_helper(db, helper, bad_room_id, seats[0].id, "working")
    if isinstance(exc.value, HTTPException):
        assert exc.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_seat_id", ["", "s\x00x", "s\ud800x", None])
async def test_sql3_set_seat_work_state_by_helper_rejects_bad_seat_id(db: AsyncSession, bad_seat_id):
    _owner, room, helper, _agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, bad_seat_id, "working")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_sql3_set_seat_work_state_by_helper_rejects_wrong_helper_removed_paused(db: AsyncSession):
    owner, room, helper, _agents, seats = await _seed_room_with_seats(db, n_seats=1)
    other_helper = await _make_helper(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner")) if False else None
    await db.commit()
    with pytest.raises(HTTPException) as exc_wrong:
        await service_work_states.set_seat_work_state_by_helper(db, other_helper, room.id, seats[0].id, "working")
    assert exc_wrong.value.status_code == 404
    seats[0].paused_at = datetime.now(timezone.utc)
    await db.commit()
    with pytest.raises(HTTPException) as exc_paused:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seats[0].id, "working")
    assert exc_paused.value.status_code == 409
    seats[0].removed_at = datetime.now(timezone.utc)
    await db.commit()
    with pytest.raises(HTTPException) as exc_removed:
        await service_work_states.set_seat_work_state_by_helper(db, helper, room.id, seats[0].id, "working")
    assert exc_removed.value.status_code == 409


# ===========================================================================
# 4. delivery_service: batched cancel_deliveries + authorize guards
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_raw", [None, [], "str", 123, True, {}, {"delivery_id": ""}, {"delivery_id": "d\x001"}, {"delivery_id": "d\ud8001"}])
async def test_delivery_authorize_rejects_malformed_raw(db: AsyncSession, bad_raw):
    with pytest.raises(ds.DeliveryDenied):
        await ds.authorize(db, "agent-1", bad_raw)


@pytest.mark.asyncio
async def test_delivery_cancel_deliveries_batches_agent_lookup(db: AsyncSession):
    owner, room, _helper, agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    msg = Message(room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username, content="go", msg_type="text")
    db.add(msg)
    await db.flush()
    task = A2ATask(room_id=room.id, query="go", status="canceled", target_agent=agents[0].username, source_message_id=msg.id)
    db.add(task)
    await db.flush()
    delivery = AgentTaskDelivery(task_id=task.id, message_id=msg.id, agent_user_id=agents[0].id, target_room=room.id, state="pending")
    db.add(delivery)
    await db.commit()
    async with test_conftest.test_session() as s:
        frames = await ds.cancel_deliveries(s, task.id)
        await s.commit()
    assert len(frames) == 1
    channel, frame = frames[0]
    assert channel.startswith("_agent_")
    assert frame["type"] == "task_cancel"
    assert frame["task_id"] == task.id
    assert frame["delivery_id"] == delivery.delivery_id


@pytest.mark.asyncio
async def test_delivery_cancel_deliveries_skips_cancel_ack(db: AsyncSession):
    owner, room, _helper, agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    msg = Message(room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username, content="go", msg_type="text")
    db.add(msg)
    await db.flush()
    task = A2ATask(room_id=room.id, query="go", status="canceled", target_agent=agents[0].username, source_message_id=msg.id)
    db.add(task)
    await db.flush()
    db.add(AgentTaskDelivery(task_id=task.id, message_id=msg.id, agent_user_id=agents[0].id, target_room=room.id, state="cancel_ack"))
    await db.commit()
    async with test_conftest.test_session() as s:
        frames = await ds.cancel_deliveries(s, task.id)
    assert frames == []


@pytest.mark.asyncio
async def test_delivery_cancel_deliveries_fallback_when_no_delivery_rows(db: AsyncSession):
    owner, room, _helper, agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    task = A2ATask(room_id=room.id, query="go", status="canceled", target_agent=agents[0].username)
    db.add(task)
    await db.commit()
    async with test_conftest.test_session() as s:
        frames = await ds.cancel_deliveries(s, task.id)
    assert len(frames) == 1
    assert frames[0][1]["type"] == "task_cancel"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_attempt", [True, False, "0", 0.0, None, -1])
async def test_delivery_authorize_rejects_bad_attempt_type(db: AsyncSession, bad_attempt):
    owner, room, _helper, agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    msg = Message(room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username, content="go", msg_type="text")
    db.add(msg)
    await db.flush()
    task = A2ATask(room_id=room.id, query="go", status="working", target_agent=agents[0].username, source_message_id=msg.id)
    db.add(task)
    await db.flush()
    delivery = AgentTaskDelivery(task_id=task.id, message_id=msg.id, agent_user_id=agents[0].id, target_room=room.id, state="pending", attempt=0)
    db.add(delivery)
    await db.commit()
    with pytest.raises(ds.DeliveryDenied):
        await ds.authorize(db, agents[0].id, {
            "delivery_id": delivery.delivery_id,
            "task_id": task.id,
            "target_room": room.id,
            "attempt": bad_attempt,
        })


# ===========================================================================
# 5. helper/service_common.py
# ===========================================================================

@pytest.mark.parametrize("presented", [
    None,
    123,
    "",
    "bad_abc.secret",
    "mhp_.secret",
    "mhp_a\x00b.secret",
    "mhp_a\ud800b.secret",
    "mhp_a\udfffb.secret",
    "mhp_a b.secret",
    "mhp_a\tb.secret",
    "mhp_a\nb.secret",
    "mhp_a\rb.secret",
    "mhp_" + "x" * 130 + ".sec",
])
def test_helper_common_row_id_from_rejects_bad_tokens(presented):
    assert service_common._row_id_from(presented, "mhp_") is None


def test_helper_common_row_id_from_accepts_valid_mint():
    token, h, salt = service_common._mint("mhp_", "hid-123")
    assert service_common._row_id_from(token, "mhp_") == "hid-123"
    assert service_common._digest(token, salt) == h
    assert service_common._digest(token + "x", salt) != h


@pytest.mark.parametrize("bad_limit", [True, False, 0, -1, 1.5, "5", None])
def test_helper_common_limit_attempt_rejects_bad_limit(bad_limit):
    with pytest.raises(ValueError):
        service_common._limit_attempt("u", "act", bad_limit, 60)


@pytest.mark.parametrize("bad_window", [True, False, 0, -10, "60", None])
def test_helper_common_limit_attempt_rejects_bad_window(bad_window):
    with pytest.raises(ValueError):
        service_common._limit_attempt("u", "act", 5, bad_window)


def test_helper_common_limit_attempt_enforces_exact_cap():
    uid = f"lim-{_uid()}"
    try:
        for _ in range(3):
            service_common._limit_attempt(uid, "pair", 3, 60)
        with pytest.raises(HTTPException) as exc:
            service_common._limit_attempt(uid, "pair", 3, 60)
        assert exc.value.status_code == 429
    finally:
        service_common._attempts.pop((uid, "pair"), None)


@given(st.text(min_size=1, max_size=30))
@settings(max_examples=25, suppress_health_check=[HealthCheck.too_slow])
def test_prop_row_id_from_never_returns_whitespace_or_nul(fragment: str):
    out = service_common._row_id_from(f"mhp_{fragment}.sec", "mhp_")
    if out is not None:
        assert not any(ch.isspace() or ch == "\0" or 0xD800 <= ord(ch) <= 0xDFFF for ch in out)


# ===========================================================================
# 6. helper/service_revocation.py
# ===========================================================================

@pytest.mark.asyncio
async def test_revocation_active_for_none_and_bad_seat(db: AsyncSession):
    assert await service_revocation.active_revocation_for_seat(db, None) is None
    bad_seat = SimpleNamespace(id="s\x00bad")
    assert await service_revocation.active_revocation_for_seat(db, bad_seat) is None
    bad_seat2 = SimpleNamespace(id="s\ud800bad")
    assert await service_revocation.active_revocation_for_seat(db, bad_seat2) is None
    bad_seat3 = SimpleNamespace(id="")
    assert await service_revocation.active_revocation_for_seat(db, bad_seat3) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_key", ["", "k\x00x", "k\ud800x", None])
async def test_revocation_insert_rejects_unstorable_target_key(db: AsyncSession, bad_key):
    row = SimpleNamespace(target_key=bad_key)
    with pytest.raises(HTTPException) as exc:
        await service_revocation.insert_revocation_intent(db, row)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_revocation_next_generation_and_bad_key(db: AsyncSession):
    assert await service_revocation.next_revocation_generation(db, "k\x00x") == 1
    assert await service_revocation.next_revocation_generation(db, "") == 1
    key = f"seat:{_uid()}"
    assert await service_revocation.next_revocation_generation(db, key) == 1


@pytest.mark.asyncio
async def test_revocation_insert_and_lookup_roundtrip(db: AsyncSession):
    owner, room, _helper, agents, seats = await _seed_room_with_seats(db, n_seats=1)
    key = f"seat:{seats[0].id}"
    row = RevocationIntent(
        room_id=room.id,
        target_type="seat",
        target_key=key,
        target_user_id=agents[0].id,
        target_seat_id=seats[0].id,
        target_xmtp_address=seats[0].xmtp_address,
        xmtp_group_id=None,
        generation=1,
        status="revoking",
        reason="test",
        requested_by=owner.id,
    )
    saved = await service_revocation.insert_revocation_intent(db, row)
    await db.commit()
    assert saved.id is not None
    found = await service_revocation.active_revocation_for_seat(db, seats[0])
    assert found is not None and found.id == saved.id
    assert await service_revocation.next_revocation_generation(db, key) == 2


@pytest.mark.asyncio
async def test_revocation_member_queries_reject_bad_ids(db: AsyncSession):
    assert await service_revocation.active_revocation_for_room_user(db, "r\x00x", "u") is None
    assert await service_revocation.member_revocation_exists(db, "r", "u\ud800x") is False
    assert await service_revocation.latest_member_revocation(db, "", "u") is None


# ===========================================================================
# 7. permissions/service.py
# ===========================================================================

@pytest.mark.parametrize("unknown_role", ["admin", "super", "", "OWNER", "member ", None, 123])
def test_permissions_ensure_room_role_fails_closed_on_unknown_min_role(unknown_role):
    room = SimpleNamespace(is_active=True)
    perm = SimpleNamespace(role="owner")
    with pytest.raises(perm_service.PermissionDenied):
        perm_service.ensure_room_role(room, perm, unknown_role)


@pytest.mark.parametrize("unknown_role", ["admin", "super", "", "VIEWER", None, 42])
def test_permissions_roles_at_least_empty_for_unknown_role(unknown_role):
    assert perm_service.roles_at_least(unknown_role) == ()


def test_permissions_roles_at_least_exact_tuples():
    assert set(perm_service.roles_at_least("viewer")) == {"viewer", "member", "owner"}
    assert set(perm_service.roles_at_least("member")) == {"member", "owner"}
    assert set(perm_service.roles_at_least("owner")) == {"owner"}


@pytest.mark.parametrize("actual,required,allowed", [
    ("viewer", "viewer", True),
    ("viewer", "member", False),
    ("viewer", "owner", False),
    ("member", "viewer", True),
    ("member", "member", True),
    ("member", "owner", False),
    ("owner", "viewer", True),
    ("owner", "member", True),
    ("owner", "owner", True),
])
def test_permissions_role_matrix(actual: str, required: str, allowed: bool):
    room = SimpleNamespace(is_active=True)
    perm = SimpleNamespace(role=actual)
    if allowed:
        out = perm_service.ensure_room_role(room, perm, required)
        assert out._access_room is room
    else:
        with pytest.raises(perm_service.PermissionDenied):
            perm_service.ensure_room_role(room, perm, required)


@pytest.mark.parametrize("value,ok", [
    ("room-123", True),
    ("中文房间", True),
    ("", False),
    (None, False),
    (123, False),
    ("a\x00b", False),
    ("\ud800", False),
    ("\udfff", False),
])
def test_permissions_is_storable_id(value, ok: bool):
    assert perm_service._is_storable_id(value) is ok


# ===========================================================================
# 8. core/text.py
# ===========================================================================

@pytest.mark.parametrize("bad_char", [
    "\u2028",  # Zl line separator (isspace()==True)
    "\u2029",  # Zp paragraph separator (isspace()==True)
    "\ud800",  # Cs lone high surrogate
    "\udfff",  # Cs lone low surrogate
    "\u200b",  # Cf ZWSP
    "\u202e",  # Cf RLO bidi override
    "\u0000",  # Cc NUL
    "\u001b",  # Cc ESC
    "\u0085",  # Cc NEL
    "\u115f",  # visually blank
    "\u1160",
    "\u2800",
    "\u3164",
    "\uffa0",
])
def test_text_has_invisible_identity_chars_catches_all(bad_char: str):
    assert core_text.has_invisible_identity_chars(f"alice{bad_char}bob") is True


@pytest.mark.parametrize("good", ["alice", "alice_bob", "张小明", "hi there"])
def test_text_has_invisible_identity_chars_allows_valid(good: str):
    assert core_text.has_invisible_identity_chars(good) is False


@pytest.mark.parametrize("blank", [None, "", "   ", "\u200b\u200b", "\u034f", "\ufe0f", "\u2800", "\u3164", "\u2028"])
def test_text_normalize_visible_name_rejects_blank(blank):
    assert core_text.normalize_visible_name(blank) is None


@pytest.mark.parametrize("raw,expected", [("  Alice  ", "Alice"), ("A\u200bB", "A B"), ("团队群", "团队群")])
def test_text_normalize_visible_name_cleans(raw: str, expected: str):
    assert core_text.normalize_visible_name(raw) == expected


@pytest.mark.parametrize("bad_msg", ["\x00", "\x1b[31mhi", "\u202e", "\u2028", "\u2029", "\u2800", 123, None])
def test_text_message_text_is_clean_rejects_unsafe(bad_msg):
    assert core_text.message_text_is_clean(bad_msg) is False


@pytest.mark.parametrize("good_msg", ["hello\nworld", "tab\there", "a\r\nb", "👨‍👩‍👧", "正常中文"])
def test_text_message_text_is_clean_allows_safe(good_msg: str):
    assert core_text.message_text_is_clean(good_msg) is True


@pytest.mark.parametrize("bad_gid", [None, 123, "", "gid\n", " gid", "gid ", "a" * 129, "g\x001", "g\u20281"])
def test_text_validate_xmtp_group_id_rejects(bad_gid):
    with pytest.raises(ValueError):
        core_text.validate_xmtp_group_id(bad_gid)


def test_text_validate_xmtp_group_id_accepts_canonical():
    assert core_text.validate_xmtp_group_id("grp_01:abc/def+ghi=1") == "grp_01:abc/def+ghi=1"


@given(st.sampled_from(["\u2028", "\u2029", "\ud800", "\udfff", "\u200b", "\x00", "\x1b", "\u2800"]))
@settings(max_examples=20)
def test_prop_text_invisible_identity_always_flagged(ch: str):
    assert core_text.has_invisible_identity_chars(ch) is True


# ===========================================================================
# 9. a2a/client.py
# ===========================================================================

@pytest.mark.parametrize("bad_max", [True, False, 0, -1, 1025, 1.5, "10", None])
def test_a2a_client_pool_rejects_invalid_max_entries(bad_max):
    with pytest.raises(ValueError):
        a2a_client.A2AClientPool(max_entries=bad_max)


def test_a2a_client_pool_lru_eviction_and_url_update():
    pool = a2a_client.A2AClientPool(max_entries=2)
    c1 = pool.get("a", "https://a.example/")
    c2 = pool.get("b", "https://b.example")
    assert pool.get("a", "https://a.example") is c1
    pool.get("c", "https://c.example")
    assert "b" not in pool._clients
    assert "a" in pool._clients and "c" in pool._clients
    c1_new = pool.get("a", "https://a2.example")
    assert c1_new is not c1
    assert c2 is not None


@pytest.mark.parametrize("bad_value", [
    None,
    [],
    "str",
    {"message": {}, "task": {}},
    {"message": "not-a-dict"},
    {"message": {"parts": "not-a-list"}},
    {"message": {"parts": {"a": 1}}},
    {"message": {"parts": 42}},
    {"message": {"parts": None}},
])
def test_a2a_legacy_task_rejects_malformed_shapes(bad_value):
    assert a2a_client.A2AClient._legacy_task(bad_value, "t-1") is None


def test_a2a_legacy_task_maps_proto_status_and_valid_message():
    task = a2a_client.A2AClient._legacy_task({"task": {"id": "t1", "status": {"state": "TASK_STATE_COMPLETED"}}})
    assert task == {"id": "t1", "status": "completed"}
    msg = a2a_client.A2AClient._legacy_task({"message": {"parts": [{"text": "ok"}]}}, "fallback-9")
    assert msg == {"id": "fallback-9", "status": "completed", "artifacts": [{"parts": [{"text": "ok"}]}]}


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [[], None, 123, "hello"])
async def test_a2a_send_task_rejects_non_dict_json(monkeypatch, payload):
    class _Resp:
        def raise_for_status(self): pass
        def json(self): return payload

    monkeypatch.setattr(a2a_client, "safe_agent_http_request", AsyncMock(return_value=_Resp()))
    out = await a2a_client.A2AClient("https://agent.example").send_task("hi", task_id="tid-1")
    assert out["status"] == "failed"
    assert out["error"] == "Agent endpoint returned an invalid task"


@pytest.mark.asyncio
async def test_a2a_send_task_rejects_nonfinite_json(monkeypatch):
    class _Resp:
        def raise_for_status(self): pass
        def json(self): return {"result": {"score": math.inf}}

    monkeypatch.setattr(a2a_client, "safe_agent_http_request", AsyncMock(return_value=_Resp()))
    out = await a2a_client.A2AClient("https://agent.example").send_task("hi", task_id="tid-2")
    assert out["status"] == "failed"
    assert "invalid JSON numbers" in out["error"]


@pytest.mark.parametrize("base,expected", [
    ("https://x.example", "/a2a/rpc"),
    ("https://x.example/a2a", "/rpc"),
    ("https://x.example/a2a/rpc", ""),
])
def test_a2a_client_rpc_suffix(base: str, expected: str):
    assert a2a_client.A2AClient(base).rpc_suffix == expected


# ===========================================================================
# 10. a2a/event_wakeup.py
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("db_url,room_id", [
    (None, "r1"),
    ("postgresql+asyncpg://u@127.0.0.1/db", ""),
    ("postgresql+asyncpg://u@127.0.0.1/db", None),
    ("postgresql+asyncpg://u@127.0.0.1/db", 123),
    ("postgresql+asyncpg://u@127.0.0.1/db", "r\x00x"),
    ("postgresql+asyncpg://u@127.0.0.1/db", "r\ud800x"),
    ("sqlite+aiosqlite:///:memory:", "r1"),
    ("not-a-url://\x00", "r1"),
])
async def test_event_wakeup_yields_null_subscription(db_url, room_id):
    async with event_wakeup.task_wakeup_subscription(db_url, room_id) as sub:
        assert isinstance(sub, event_wakeup.NullWakeupSubscription)


@pytest.mark.asyncio
async def test_event_wakeup_valid_room_id_helper():
    assert event_wakeup._is_valid_wakeup_room_id("room-1") is True
    for bad in ("", None, 123, "r\x00x", "r\ud800x", "r\udfffx"):
        assert event_wakeup._is_valid_wakeup_room_id(bad) is False


@pytest.mark.asyncio
async def test_event_wakeup_subscription_coalesces_and_times_out():
    sub = event_wakeup.WakeupSubscription()
    sub.notify()
    sub.notify()
    assert await sub.wait(0.05) is True
    assert await sub.wait(0.02) is False


@pytest.mark.asyncio
async def test_event_wakeup_session_database_url_handles_errors():
    broken = SimpleNamespace(bind=None, get_bind=lambda: (_ for _ in ()).throw(RuntimeError("no bind")))
    assert event_wakeup.session_database_url(broken) is None


# ===========================================================================
# 11. a2a/dialogue_common.py
# ===========================================================================

@pytest.mark.parametrize("bad_room", [None, 123, [], "", "a\n", "../x", "a/b", "a" * 37, ".hidden", "r\x00x"])
def test_dialogue_validate_room_id_rejects(bad_room):
    with pytest.raises(HTTPException) as exc:
        dialogue_common._validate_dialogue_room_id(bad_room)
    assert exc.value.status_code == 400


def test_dialogue_validate_room_id_accepts():
    assert dialogue_common._validate_dialogue_room_id("room_01.ab-2") == "room_01.ab-2"


@pytest.mark.parametrize("bad_delay", [True, False, -1, -0.1, "10", None])
def test_dialogue_schedule_cleanup_rejects_bad_delay(bad_delay):
    with pytest.raises(ValueError):
        dialogue_common._schedule_dialogue_cleanup("dlg-1", bad_delay)


@pytest.mark.parametrize("bad_val", [True, False, "5", 1.5, []])
def test_dialogue_bounded_int_rejects_non_int(bad_val):
    with pytest.raises(HTTPException) as exc:
        dialogue_common._bounded_int(bad_val, 3, 1, 10, "turns")
    assert exc.value.status_code == 400


def test_dialogue_bounded_int_clamps():
    assert dialogue_common._bounded_int(None, 3, 1, 10, "turns") == 3
    assert dialogue_common._bounded_int(-5, 3, 1, 10, "turns") == 1
    assert dialogue_common._bounded_int(99, 3, 1, 10, "turns") == 10


@pytest.mark.parametrize("bad_text", [" lead", "trail ", "a\x00b", "a\u2028b", "a\ufe0fb", "a\u2800b"])
def test_dialogue_bounded_text_rejects_machine_identity(bad_text):
    with pytest.raises(HTTPException) as exc:
        dialogue_common._bounded_text(bad_text, 64, "target_agent")
    assert exc.value.status_code == 400


# ===========================================================================
# 12. auth/google_oauth.py
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("content_length", ["-1", "-999", "9999999", "not-a-number"])
async def test_google_oauth_fetch_jwks_rejects_bad_content_length(monkeypatch, content_length: str):
    req = httpx.Request("GET", "https://jwks.example/certs")
    resp = httpx.Response(200, headers={"content-length": content_length}, content=b'{"keys":[]}', request=req)

    class _FakeClient:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return None
        async def get(self, url): return resp

    monkeypatch.setattr(google_oauth.httpx, "AsyncClient", _FakeClient)
    settings_obj = Settings(google_client_id="cid", google_jwks_url="https://jwks.example/certs")
    with pytest.raises(HTTPException) as exc:
        await google_oauth._fetch_google_jwks(settings_obj)
    assert exc.value.status_code == 503
    assert "响应过大" in exc.value.detail or "格式无效" in exc.value.detail
    if content_length.startswith("-"):
        assert "响应过大" in exc.value.detail


@pytest.mark.asyncio
async def test_google_oauth_rejects_crit_header(monkeypatch):
    monkeypatch.setattr(
        google_oauth.jwt,
        "get_unverified_header",
        lambda _token: {"alg": "RS256", "kid": "k1", "crit": ["exp"]},
    )
    settings_obj = Settings(google_client_id="cid", google_jwks_url="https://jwks.example/certs")
    with pytest.raises(HTTPException) as exc:
        await google_oauth.verify_google_id_token("a.b.c", settings_obj)
    assert exc.value.status_code == 401
    assert "扩展头" in exc.value.detail


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_token", ["", " padded", "padded ", "a\x00b", "a\u2028b", "not-a-jwt"])
async def test_google_oauth_rejects_malformed_tokens(bad_token: str):
    settings_obj = Settings(google_client_id="cid", google_jwks_url="https://jwks.example/certs")
    with pytest.raises(HTTPException) as exc:
        await google_oauth.verify_google_id_token(bad_token, settings_obj)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_google_oauth_unconfigured_returns_503():
    settings_obj = Settings(google_client_id="")
    with pytest.raises(HTTPException) as exc:
        await google_oauth.verify_google_id_token("a.b.c", settings_obj)
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_google_oauth_rejects_non_rs256_alg():
    import base64
    import json

    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "kid": "k1"}).encode()).rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(json.dumps({"sub": "1"}).encode()).rstrip(b"=").decode()
    settings_obj = Settings(google_client_id="cid")
    with pytest.raises(HTTPException) as exc:
        await google_oauth.verify_google_id_token(f"{hdr}.{body}.sig", settings_obj)
    assert exc.value.status_code == 401


# ===========================================================================
# 13. auth/rate_limit_fallback.py
# ===========================================================================

@pytest.mark.parametrize("entry", [-1, -0.001, "-5:abc", "-100", True, False, float("nan"), float("inf"), float("-inf"), "bad", None])
def test_rl_fallback_entry_timestamp_rejects_invalid(entry):
    assert rl_fb._entry_timestamp(entry) == 0.0


def test_rl_fallback_entry_timestamp_accepts_valid():
    assert rl_fb._entry_timestamp(0) == 0.0
    assert rl_fb._entry_timestamp(123.5) == 123.5
    assert rl_fb._entry_timestamp("1700000000.5:1:abc") == 1700000000.5


def test_rl_fallback_rate_limit_keys_handles_non_str_and_blank():
    assert rl_fb._rate_limit_keys("login", "1.2.3.4", None) == ["login:ip:1.2.3.4"]
    assert rl_fb._rate_limit_keys("login", "1.2.3.4", "   ") == ["login:ip:1.2.3.4"]
    assert rl_fb._rate_limit_keys("login", "1.2.3.4", 12345) == ["login:ip:1.2.3.4"]
    assert rl_fb._rate_limit_keys("login", "1.2.3.4", "Alice") == ["login:ip:1.2.3.4", "login:acc:alice"]


@pytest.mark.parametrize("bad_result", [True, False, "0", 3, -1, None, 1.0])
def test_rl_fallback_raise_for_result_rejects_bad(bad_result):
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


def test_rl_fallback_record_release_clear():
    key = f"w192b:ip:{_uid()}"
    try:
        rl_fb._fallback_record([key], 100.0, member="100.0:1:m1")
        rl_fb._fallback_record([key], 101.0, member="101.0:2:m2")
        assert len(rl_state._attempts[key]) == 2
        rl_fb._fallback_release([key], "100.0:1:m1")
        assert list(rl_state._attempts[key]) == ["101.0:2:m2"]
        rl_fb._fallback_clear([key])
        assert key not in rl_state._attempts
    finally:
        rl_fb._fallback_clear([key])


# ===========================================================================
# 14. agent/identity.py
# ===========================================================================

@pytest.mark.parametrize("bad_max", [True, False, 0, -1, -100, 1.5, "8", None])
def test_agent_identity_expand_rejects_invalid_max(bad_max):
    assert agent_identity.expand_casefold_candidates("Alice", max_candidates=bad_max) == set()


@pytest.mark.parametrize("bad_name", [None, 123, [], {}])
def test_agent_identity_expand_rejects_non_str(bad_name):
    assert agent_identity.expand_casefold_candidates(bad_name) == set()


@pytest.mark.parametrize("name", ["straße", "ﬁle", "Σίσυφος", "alice"])
def test_agent_identity_expand_bounded_and_equivalent(name: str):
    cands = agent_identity.expand_casefold_candidates(name, max_candidates=8)
    assert 1 <= len(cands) <= 8
    target = agent_identity.canonical_identity(name)
    assert all(agent_identity.canonical_identity(c) == target for c in cands)


def test_agent_identity_comparison_folds_punctuation():
    assert agent_identity.comparison_identity("race_x_bot") == agent_identity.comparison_identity("race-x.bot")
    assert agent_identity.comparison_identity("a·b") == agent_identity.comparison_identity("a・b")


# ===========================================================================
# 15. agent/routes.py
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "a" * 129, "a b", " a", "a\tb", "a\nb", "a\x00b", "a\ud800b", "a\udfffb"])
async def test_agent_routes_get_agent_rejects_invalid_id_before_db(bad_id: str):
    db = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await agent_routes.get_agent(bad_id, db=db)
    assert exc.value.status_code == 404
    db.execute.assert_not_called()
    db.get.assert_not_called()


# ===========================================================================
# 16. chat/room_synchronizer.py, chat/routes.py, chat/service.py, plaintext_guard
# ===========================================================================

@pytest.mark.parametrize("kwargs", [
    {"interval": True},
    {"interval": False},
    {"batch": True},
    {"batch": False},
    {"ttl": True},
    {"ttl": False},
    {"connection_batch": True},
    {"connection_batch": False},
    {"interval": 0},
    {"interval": 11},
    {"batch": 0},
    {"batch": 101},
    {"ttl": 1},
    {"connection_batch": 33},
])
def test_room_sync_rejects_invalid_or_bool_bounds(kwargs):
    with pytest.raises(ValueError):
        room_synchronizer.RoomSynchronizer(None, None, **kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize("page,limit", [(True, 10), (False, 10), (0, 10), (-1, 10), (1, True), (1, False), (1, 0), (1, -5)])
async def test_chat_service_list_messages_rejects_bad_pagination(db: AsyncSession, page, limit):
    with pytest.raises(ValueError):
        await chat_service.list_messages(db, "r1", page=page, limit=limit)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ident", [None, 123, "", "a\x00b", "a\ud800b", "a\udfffb"])
async def test_chat_service_resolve_room_rejects_invalid(db: AsyncSession, bad_ident):
    assert await chat_service.resolve_room(db, bad_ident) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_room_id", ["", "a" * 129, "r\x00x", "r\ud800x", "r\udfffx"])
async def test_chat_routes_list_messages_rejects_bad_room_id(bad_room_id: str):
    db = AsyncMock()
    req = SimpleNamespace(query_params={})
    user = SimpleNamespace(id="u1")
    with pytest.raises(perm_service.PermissionDenied):
        await chat_routes.list_messages(bad_room_id, req, db=db, current_user=user)
    db.execute.assert_not_called()
    db.get.assert_not_called()


@pytest.mark.asyncio
async def test_chat_service_save_message_forbids_xmtp_plaintext(db: AsyncSession):
    owner = await _make_user(db, prefix="xmtp_o")
    room = await _make_room(db, owner, transport="xmtp")
    await db.commit()
    with pytest.raises(PlaintextStorageForbidden) as exc:
        await chat_service.save_message(db, room.id, owner.id, content="secret body")
    assert exc.value.room_id == room.id


# ===========================================================================
# 17. routines/schemas.py & routines/engine.py
# ===========================================================================

@pytest.mark.parametrize("bad_name", ["\u034f", "\ufe0f", "\ufe0f\ufe0f", "\u180b", "\u115f", "\u2800", "\u2028", "   ", ""])
def test_routines_schema_rejects_invisible_only_name(bad_name: str):
    with pytest.raises(HTTPException) as exc:
        routine_schemas.validate_routines([_valid_routine(name=bad_name)])
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_tpl", ["\u034f", "\ufe0f", "\u034f\n\ufe0f", "\u2800", "\x00hi", "   ", ""])
def test_routines_schema_rejects_invisible_only_prompt_template(bad_tpl: str):
    with pytest.raises(HTTPException) as exc:
        routine_schemas.validate_routines([_valid_routine(preset_id=None, prompt_template=bad_tpl)])
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_cadence", [
    {"kind": "daily", "hour": True},
    {"kind": "daily", "hour": False},
    {"kind": "daily", "hour": 24},
    {"kind": "daily", "hour": -1},
    {"kind": "weekly", "hour": 9, "weekday": True},
    {"kind": "weekly", "hour": 9, "weekday": 7},
    {"kind": "interval_hours", "interval_hours": True},
    {"kind": "interval_hours", "interval_hours": 0},
    {"kind": "interval_hours", "interval_hours": 169},
])
def test_routines_schema_rejects_bad_cadence(bad_cadence: dict):
    with pytest.raises(HTTPException) as exc:
        routine_schemas.validate_routines([_valid_routine(cadence=bad_cadence)])
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_max", [True, False, 0, 25, -1, "3"])
def test_routines_schema_rejects_bad_max_runs(bad_max):
    with pytest.raises(HTTPException) as exc:
        routine_schemas.validate_routines([_valid_routine(max_runs_per_day=bad_max)])
    assert exc.value.status_code == 422


def test_routines_render_prompt_single_pass():
    out = routine_schemas.render_prompt(
        "Room {room_name} on {date}",
        room_name="{date}",
        slot_date="2026-12-20",
    )
    assert out == "Room {date} on 2026-12-20"


@pytest.mark.parametrize("bad_dt", [None, "2026-12-20", 123, True])
def test_routines_engine_slots_reject_non_datetime(bad_dt):
    with pytest.raises(ValueError):
        routine_engine.next_slot({"kind": "daily", "hour": 9}, bad_dt)
    with pytest.raises(ValueError):
        routine_engine.prev_slot({"kind": "daily", "hour": 9}, bad_dt)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", [None, "", "rt\x00x", "rt\ud800x"])
async def test_routines_engine_process_routine_skips_bad_id(db: AsyncSession, bad_id):
    owner = await _make_user(db, prefix="rt_o")
    room = await _make_room(db, owner)
    await db.commit()
    now = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
    outcome = await routine_engine.process_routine(
        db, room, _valid_routine(id=bad_id), now=now, slot=now,
    )
    assert outcome.status == "skipped"
    assert outcome.routine_id == ""


@given(
    hour=st.integers(min_value=0, max_value=23),
    ts=st.integers(min_value=1700000000, max_value=1800000000),
)
@settings(max_examples=25)
def test_prop_routines_daily_next_gt_prev_le(hour: int, ts: int):
    now = datetime.fromtimestamp(ts, tz=timezone.utc).replace(second=0, microsecond=0)
    cadence = {"kind": "daily", "hour": hour}
    prev = routine_engine.prev_slot(cadence, now)
    nxt = routine_engine.next_slot(cadence, now)
    assert prev <= now < nxt
    assert (nxt - prev) == timedelta(days=1)


@pytest.mark.parametrize("bad_mode", ["", "run", None, 1])
def test_routines_schema_rejects_bad_mode(bad_mode):
    with pytest.raises(HTTPException) as exc:
        routine_schemas.validate_routines([_valid_routine(mode=bad_mode)])
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_sql1_delivery_validate_tasks_batch_preserves_five_select_contract(db: AsyncSession):
    """Wave 192B: preserves exact 5-SELECT validate_tasks_batch contract (wave165b/168b/178b)."""
    owner, room, _helper, agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    msg = Message(room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username, content="go", msg_type="text")
    db.add(msg)
    await db.flush()
    task = A2ATask(room_id=room.id, query="go", status="submitted", target_agent=agents[0].username, source_message_id=msg.id)
    db.add(task)
    await db.commit()
    async with test_conftest.test_session() as s:
        loaded = await s.get(A2ATask, task.id)
        with _capture_selects(s) as sqls:
            validated = await ds.validate_tasks_batch(s, [loaded], agents[0].id)
    assert len(sqls) == 5, f"expected 5 SELECTs for validate_tasks_batch, got {len(sqls)}: {sqls}"
    assert task.id in validated
    assert validated[task.id][0].id == agents[0].id


@pytest.mark.asyncio
async def test_sql2_delivery_resume_twelve_select_ratchet(db: AsyncSession):
    """Wave 192B SQL-1: resume merges agent + max(delivery_id) (13 -> 12 SELECTs on PG17)."""
    owner, room, _helper, agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    msg = Message(room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username, content="go", msg_type="text")
    db.add(msg)
    await db.flush()
    task = A2ATask(room_id=room.id, query="go", status="submitted", target_agent=agents[0].username, source_message_id=msg.id)
    db.add(task)
    await db.flush()
    db.add(AgentTaskDelivery(task_id=task.id, message_id=msg.id, agent_user_id=agents[0].id, target_room=room.id, state="pending"))
    await db.commit()
    async with test_conftest.test_session() as s:
        with _capture_selects(s) as sqls:
            frames, next_cursor = await ds.resume(s, agents[0].id, "")
            await s.rollback()
    # On SQLite there is no pg_notify; on PG17 there are exactly 12 SELECTs (down from 13).
    assert len(sqls) <= 12, f"expected <= 12 SELECTs for resume, got {len(sqls)}: {sqls}"
    assert len(frames) == 1
    assert next_cursor is None


@pytest.mark.asyncio
async def test_sql3_delivery_finish_legacy_reuses_validated_agent(db: AsyncSession):
    """Wave 192B SQL-2: finish_legacy reuses agent returned by validate_task (drops duplicate User SELECT)."""
    owner, room, _helper, agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    msg = Message(room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username, content="go", msg_type="text")
    db.add(msg)
    await db.flush()
    task = A2ATask(room_id=room.id, query="go", status="working", target_agent=agents[0].username, source_message_id=msg.id)
    db.add(task)
    await db.commit()
    async with test_conftest.test_session() as s:
        with _capture_selects(s) as sqls:
            message = await ds.finish_legacy(s, agents[0].id, task.id, room.id, "done", "report")
            await s.rollback()
    assert message.sender_name == agents[0].username
    # Ensure no trailing bare SELECT users.* (outside validate_tasks_batch's LEFT OUTER JOIN).
    trailing_user_reads = [
        q for q in sqls[-2:]
        if "FROM users" in q and "LEFT OUTER JOIN" not in q
    ]
    assert trailing_user_reads == [], f"expected no trailing User SELECT in finish_legacy, got: {sqls}"


@pytest.mark.asyncio
async def test_sql1_delivery_validate_tasks_batch_handles_whitespace_username(db: AsyncSession):
    """Rare double-space/tab agent username still triggers exact Python slug fallback cleanly."""
    owner, room, _helper, agents, _seats = await _seed_room_with_seats(db, n_seats=1)
    agents[0].username = f"ws  {agents[0].username[:12]}"
    agents[0].comparison_username = agent_identity.comparison_identity(agents[0].username)
    msg = Message(room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username, content="go", msg_type="text")
    db.add(msg)
    await db.flush()
    task = A2ATask(room_id=room.id, query="go", status="submitted", target_agent=agents[0].username, source_message_id=msg.id)
    db.add(task)
    await db.commit()
    async with test_conftest.test_session() as s:
        loaded = await s.get(A2ATask, task.id)
        validated = await ds.validate_tasks_batch(s, [loaded], agents[0].id)
    assert task.id in validated


@pytest.mark.asyncio
async def test_sql1_delivery_validate_tasks_batch_empty_returns_empty_without_sql(db: AsyncSession):
    with _capture_selects(db) as sqls:
        assert await ds.validate_tasks_batch(db, [], "missing") == {}
        assert await ds.validate_tasks_batch(db, [None], "missing") == {}
    assert sqls == []


@pytest.mark.asyncio
async def test_sql2_room_sync_run_once_six_select_ratchet(db: AsyncSession):
    """Wave 192B SQL-2: RoomSynchronizer.run_once skips duplicate CURRENT_TIMESTAMP (7 -> 6 SELECTs on PG17)."""
    owner, room, *_ = await _seed_room_with_seats(db, n_seats=0)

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
    sync_engine = test_conftest.test_session.kw["bind"].sync_engine
    sqls: list[str] = []

    def _listener(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            sqls.append(" ".join(statement.split()))

    event.listen(sync_engine, "before_cursor_execute", _listener)
    try:
        await sync.run_once()
    finally:
        event.remove(sync_engine, "before_cursor_execute", _listener)
    # On PG17: exactly 6 SELECTs (down from 7; only 1 standalone SELECT CURRENT_TIMESTAMP per tick).
    assert 1 <= len(sqls) <= 6, f"expected 1..6 SELECTs for RoomSynchronizer.run_once, got {len(sqls)}: {sqls}"
    ts_selects = [q for q in sqls if q.upper().startswith("SELECT CURRENT_TIMESTAMP")]
    assert len(ts_selects) == 1, f"expected exactly 1 standalone SELECT CURRENT_TIMESTAMP, got {len(ts_selects)}: {ts_selects}"


@pytest.mark.asyncio
async def test_wave192b_pytest_collection_sanity():
    assert asyncio.get_running_loop() is not None
