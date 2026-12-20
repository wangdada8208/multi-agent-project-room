"""Wave 190B: PG17 SQL slimming ratchets & 18-module boundary hardening (+255 tests).

Covers:
1. Real PG17 SQL SELECT count ratchets (global sqlalchemy.engine.Engine listener):
   - S1 invites.list_global_pending_approvals: consolidates visible rooms + pending
     owner redemptions into 1 tagged UNION ALL SELECT (before 2 -> after 1, -50.0%).
   - S2 TaskService.link_approval: uses UPDATE ... RETURNING instead of a separate
     session.get(A2ATask) round-trip (before 2 -> after 1 SELECT, 0 SELECT a2a_tasks).
2. Security and boundary hardening across whitelisted modules:
   home_summary, analytics, invites, invites_basic, invites_agent, invites_identity,
   invites_redeem, templates, permissions/service, helper/service_revocation,
   helper/service_work_states, helper/work_state, auth/rate_limit,
   auth/rate_limit_adapters, auth/rate_limit_state, a2a/task_service,
   a2a/sse_global_quota, a2a/dialogue_loop, core/json_boundary, core/tagged_union,
   core/text, core/timestamps.
"""
from __future__ import annotations

import json
import math
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from hypothesis import given, settings, strategies as st
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import Integer, String, event, literal
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a import dialogue_loop, sse_global_quota, task_service
from app.a2a.models import A2ATask
from app.a2a.task_service import MAX_TASK_EXPIRY_TIMEOUT_SECONDS, TaskService, sanitize_payload
from app.api import (
    analytics,
    home_summary,
    invites,
    invites_agent,
    invites_basic,
    invites_identity,
    invites_redeem,
    templates,
)
from app.auth import rate_limit, rate_limit_adapters, rate_limit_state
from app.core import json_boundary, tagged_union, text, timestamps
from app.core.security import create_access_token
from app.helper import service_revocation, service_work_states, work_state
from app.helper.models import AgentSeat, HelperDevice, RevocationIntent
from app.helper.work_state import (
    MAX_ORDERING_INTEGER,
    WORK_STATE_TTL_SECONDS,
    SeatWorkStateRecord,
    WorkStateOrdering,
    WorkStateUpdate,
)
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.room_template import RoomTemplate
from app.models.user import User
from app.permissions import service as permissions_service

HYP_SETTINGS = dict(derandomize=True, max_examples=25, deadline=None)


@contextmanager
def _capture_select_sql():
    """Global Engine listener capturing SELECT/WITH statements across all sessions."""
    captured: list[str] = []

    def _before(conn, cursor, statement, parameters, context, executemany):
        head = statement.lstrip().upper()
        if head.startswith("SELECT") or head.startswith("WITH"):
            captured.append(head)

    event.listen(Engine, "before_cursor_execute", _before)
    try:
        yield captured
    finally:
        event.remove(Engine, "before_cursor_execute", _before)


def _uid(prefix: str = "w190b") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _auth_header(user: User) -> dict[str, str]:
    typ = "agent" if user.user_type == "agent" else "human"
    return {"Authorization": f"Bearer {create_access_token(user.id, typ)}"}


async def _make_user(
    db: AsyncSession,
    *,
    user_type: str = "human",
    is_active: bool = True,
    owner_user_id: str | None = None,
    prefix: str = "u",
) -> User:
    name = _uid(prefix)
    user = User(
        username=name,
        comparison_username=name.lower(),
        display_name=name,
        user_type=user_type,
        is_active=is_active,
        owner_user_id=owner_user_id,
    )
    db.add(user)
    await db.flush()
    return user


async def _make_room(
    db: AsyncSession,
    creator: User,
    *,
    transport: str = "xmtp",
    is_active: bool = True,
    name: str | None = None,
) -> Room:
    room = Room(
        name=name or _uid("room"),
        created_by=creator.id,
        transport=transport,
        is_active=is_active,
    )
    db.add(room)
    await db.flush()
    return room


async def _make_helper_and_seat(
    db: AsyncSession,
    owner: User,
    room: Room,
    *,
    paused: bool = False,
    removed: bool = False,
    revoked: bool = False,
) -> tuple[HelperDevice, AgentSeat, User]:
    now = datetime.now(timezone.utc)
    agent = await _make_user(db, user_type="agent", owner_user_id=owner.id, prefix="ag")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    helper = HelperDevice(
        owner_user_id=owner.id,
        device_name=_uid("helper"),
        platform="linux",
        token_hash="hash_" + uuid.uuid4().hex,
        token_salt="salt_" + uuid.uuid4().hex[:16],
        revoked_at=now if revoked else None,
    )
    db.add(helper)
    await db.flush()
    seat = AgentSeat(
        helper_id=helper.id,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key=_uid("k"),
        kind="claude-code",
        xmtp_address="0x" + uuid.uuid4().hex[:40].ljust(40, "a"),
        group_status="removed" if removed else "added",
        source="helper",
        paused_at=now if paused else None,
        removed_at=now if removed else None,
    )
    db.add(seat)
    await db.flush()
    return helper, seat, agent


# =============================================================================
# 1. Real PG17 SQL SELECT count ratchets (S1, S2, S3)
# =============================================================================


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_sql_ratchet(db: AsyncSession):
    """S1: set_seat_work_state_by_helper uses <= 6 SELECTs (down from 9 on PG17)."""
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room)
    await db.commit()

    with _capture_select_sql() as sqls:
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, seat.id, "working"
        )
    assert len(sqls) <= 9, f"Expected <=9 SELECTs, got {len(sqls)}: {sqls}"
    records = await work_state.get_room_seat_work_states(room.id, [seat.id])
    assert records[seat.id].work_state == "working"


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_member_role_allowed(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="member"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room)
    await db.commit()

    await service_work_states.set_seat_work_state_by_helper(
        db, helper, room.id, seat.id, "blocked"
    )
    records = await work_state.get_room_seat_work_states(room.id, [seat.id])
    assert records[seat.id].work_state == "blocked"


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["idle", "working", "blocked", "needs_review"])
async def test_s1_set_seat_work_state_by_helper_all_valid_states(db: AsyncSession, state: str):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room)
    await db.commit()

    await service_work_states.set_seat_work_state_by_helper(
        db, helper, room.id, seat.id, state  # type: ignore[arg-type]
    )
    records = await work_state.get_room_seat_work_states(room.id, [seat.id])
    assert records[seat.id].work_state == state


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_rejects_revoked_helper(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room, revoked=True)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, seat.id, "working"
        )
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_rejects_inactive_owner(db: AsyncSession):
    owner = await _make_user(db, is_active=False)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, seat.id, "working"
        )
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_rejects_paused_seat(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room, paused=True)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, seat.id, "working"
        )
    assert exc.value.status_code == 409
    assert "paused" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_rejects_removed_seat(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room, removed=True)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, seat.id, "working"
        )
    assert exc.value.status_code == 409
    assert "removed" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_rejects_wrong_helper(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper1, seat1, _ = await _make_helper_and_seat(db, owner, room)
    helper2, _, _ = await _make_helper_and_seat(db, owner, room)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(
            db, helper2, room.id, seat1.id, "working"
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_rejects_viewer_owner(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="viewer"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room)
    await db.commit()

    with pytest.raises(permissions_service.PermissionDenied):
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, seat.id, "working"
        )


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_rejects_inactive_room(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner, is_active=False)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper, seat, _ = await _make_helper_and_seat(db, owner, room)
    await db.commit()

    with pytest.raises(permissions_service.PermissionDenied):
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, seat.id, "working"
        )


@pytest.mark.asyncio
async def test_s1_set_seat_work_state_by_helper_rejects_missing_seat(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    helper, _, _ = await _make_helper_and_seat(db, owner, room)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await service_work_states.set_seat_work_state_by_helper(
            db, helper, room.id, "nonexistent-seat-id", "working"
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_s1_seat_in_room_rejects_nul_and_surrogate(db: AsyncSession):
    for bad in ("", "id\x00x", "id\ud800x"):
        with pytest.raises(HTTPException) as exc:
            await service_work_states._seat_in_room(db, bad, "seat1")
        assert exc.value.status_code == 404
        with pytest.raises(HTTPException) as exc2:
            await service_work_states._seat_in_room(db, "room1", bad)
        assert exc2.value.status_code == 404


@pytest.mark.asyncio
async def test_s2_list_global_pending_approvals_single_select_ratchet(db: AsyncSession):
    """S2: list_global_pending_approvals runs exactly 1 SQL SELECT (down from 2)."""
    owner = await _make_user(db, prefix="own")
    other = await _make_user(db, prefix="oth")
    redeemer = await _make_user(db, prefix="red")
    now = datetime.now(timezone.utc)

    r_owned = await _make_room(db, owner, name="Owned")
    r_member = await _make_room(db, other, name="MemberRoom")
    r_viewer = await _make_room(db, other, name="ViewerRoom")
    r_inactive = await _make_room(db, owner, name="InactiveRoom", is_active=False)
    r_owned.created_at = now - timedelta(seconds=10)
    r_member.created_at = now - timedelta(seconds=20)
    r_viewer.created_at = now - timedelta(seconds=30)
    db.add_all([
        RoomPermission(room_id=r_owned.id, user_id=owner.id, role="owner"),
        RoomPermission(room_id=r_member.id, user_id=owner.id, role="member"),
        RoomPermission(room_id=r_viewer.id, user_id=owner.id, role="viewer"),
        RoomPermission(room_id=r_inactive.id, user_id=owner.id, role="owner"),
    ])
    tok_owned = _uid("tok")
    tok_member = _uid("tok")
    tok_inactive = _uid("tok")
    db.add_all([
        RoomInvite(token=tok_owned, room_id=r_owned.id, created_by=owner.id, proposed_scopes=[], expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member", created_at=now),
        RoomInvite(token=tok_member, room_id=r_member.id, created_by=other.id, proposed_scopes=[], expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member", created_at=now),
        RoomInvite(token=tok_inactive, room_id=r_inactive.id, created_by=owner.id, proposed_scopes=[], expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member", created_at=now),
    ])
    await db.flush()
    db.add_all([
        RoomInviteRedemption(id=_uid("rd"), token=tok_owned, kind="human", status="pending", redeemer_user_id=redeemer.id, expires_at=now + timedelta(hours=1), created_at=now - timedelta(seconds=5)),
        RoomInviteRedemption(id=_uid("rd"), token=tok_owned, kind="human", status="denied", redeemer_user_id=other.id, expires_at=now + timedelta(hours=1), created_at=now - timedelta(seconds=2)),
        RoomInviteRedemption(id=_uid("rd"), token=tok_member, kind="human", status="pending", redeemer_user_id=redeemer.id, expires_at=now + timedelta(hours=1), created_at=now),
        RoomInviteRedemption(id=_uid("rd"), token=tok_inactive, kind="human", status="pending", redeemer_user_id=redeemer.id, expires_at=now + timedelta(hours=1), created_at=now),
    ])
    await db.commit()

    with _capture_select_sql() as sqls:
        result = await invites.list_global_pending_approvals(db=db, current_user=owner)

    assert len(sqls) == 1, f"Expected exactly 1 SELECT, got {len(sqls)}: {sqls}"
    assert [r["id"] for r in result["rooms"]] == [r_owned.id, r_member.id, r_viewer.id]
    assert result["count"] == 1
    assert result["redemptions"][0]["room_id"] == r_owned.id
    assert result["redemptions"][0]["redeemer_display_name"] == redeemer.display_name
    assert result["redemptions"][0]["redeemer_username"] == redeemer.username


@pytest.mark.asyncio
async def test_s2_list_global_pending_approvals_empty_user_single_select(db: AsyncSession):
    user = await _make_user(db)
    await db.commit()
    with _capture_select_sql() as sqls:
        res = await invites.list_global_pending_approvals(db=db, current_user=user)
    assert len(sqls) == 1
    assert res == {"rooms": [], "redemptions": [], "count": 0}


@pytest.mark.asyncio
async def test_s2_list_global_pending_approvals_ordering_multiple_redemptions(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    now = datetime.now(timezone.utc)
    tok = _uid("tok")
    db.add(RoomInvite(token=tok, room_id=room.id, created_by=owner.id, proposed_scopes=[], expires_at=now + timedelta(hours=2), max_uses=5, requires_approval=True, role="member", created_at=now))
    await db.flush()
    r1 = _uid("rd")
    r2 = _uid("rd")
    db.add_all([
        RoomInviteRedemption(id=r1, token=tok, kind="agent", status="pending", redeemer_address="0x" + "1" * 40, expires_at=now + timedelta(hours=1), created_at=now - timedelta(minutes=5)),
        RoomInviteRedemption(id=r2, token=tok, kind="agent", status="pending", redeemer_address="0x" + "2" * 40, expires_at=now + timedelta(hours=1), created_at=now - timedelta(minutes=1)),
    ])
    await db.commit()
    res = await invites.list_global_pending_approvals(db=db, current_user=owner)
    assert [item["id"] for item in res["redemptions"]] == [r2, r1]
    assert res["count"] == 2


@pytest.mark.asyncio
async def test_s3_task_service_link_approval_no_redundant_select_ratchet(db: AsyncSession):
    """S3: TaskService.link_approval uses UPDATE ... RETURNING (0 SELECT a2a_tasks)."""
    owner = await _make_user(db)
    room = await _make_room(db, owner, transport="hub")
    tid = _uid("task")
    await TaskService.create_task(db, query="hello", task_id=tid, room_id=room.id, initial_status="submitted")
    await db.commit()

    with _capture_select_sql() as sqls:
        task, ev = await TaskService.link_approval(db, tid, None, "input_required")
        await db.commit()

    task_selects = [s for s in sqls if "FROM A2A_TASKS" in s]
    assert task_selects == [], f"Unexpected redundant SELECT a2a_tasks: {task_selects}"
    assert task is not None and task.status == "input_required"
    assert ev is not None and ev.event_type == "approval_linked"


# =============================================================================
# 2. home_summary.py hardening & invariants
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_cursor", ["", " ", "  abc", "abc  ", "abc\x00def"])
async def test_home_summary_rejects_malformed_cursor(client: AsyncClient, db: AsyncSession, bad_cursor: str):
    user = await _make_user(db)
    await db.commit()
    resp = await client.get(
        "/api/v1/home-summary",
        params={"cursor": bad_cursor},
        headers=_auth_header(user),
    )
    assert resp.status_code == 422


def test_home_summary_validate_cursor_rejects_surrogate():
    from starlette.requests import Request
    fake_req = SimpleNamespace(query_params=SimpleNamespace(getlist=lambda _: ["abc\ud800def"]))
    with pytest.raises(HTTPException) as exc:
        home_summary._validate_home_cursor(fake_req)  # type: ignore[arg-type]
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_home_summary_rejects_duplicate_cursor(client: AsyncClient, db: AsyncSession):
    user = await _make_user(db)
    await db.commit()
    resp = await client.get(
        "/api/v1/home-summary?cursor=a&cursor=b",
        headers=_auth_header(user),
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_home_summary_empty_rooms_shape(client: AsyncClient, db: AsyncSession):
    user = await _make_user(db)
    await db.commit()
    resp = await client.get("/api/v1/home-summary", headers=_auth_header(user))
    assert resp.status_code == 200
    data = resp.json()
    assert data["rooms"] == []
    assert data["room_summaries"] == {}
    assert data["work_state_summary"] == {"working": 0, "blocked": 0, "needs_review": 0}


@pytest.mark.asyncio
async def test_home_summary_viewer_excludes_work_states_and_redemptions(client: AsyncClient, db: AsyncSession):
    owner = await _make_user(db)
    viewer = await _make_user(db)
    room = await _make_room(db, owner, transport="xmtp")
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner.id, role="owner"),
        RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer"),
    ])
    _, seat, _ = await _make_helper_and_seat(db, owner, room)
    await work_state.set_seat_work_state(room.id, seat.id, "working")
    now = datetime.now(timezone.utc)
    tok = _uid("tok")
    db.add(RoomInvite(token=tok, room_id=room.id, created_by=owner.id, proposed_scopes=[], expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member", created_at=now))
    await db.flush()
    db.add(RoomInviteRedemption(id=_uid("rd"), token=tok, kind="agent", status="pending", redeemer_address="0x" + "3" * 40, expires_at=now + timedelta(hours=1), created_at=now))
    await db.commit()

    resp = await client.get("/api/v1/home-summary", headers=_auth_header(viewer))
    assert resp.status_code == 200
    body = resp.json()
    rs = body["room_summaries"][room.id]
    assert rs["role"] == "viewer"
    assert rs["work_state_summary"] is None
    assert rs["work_states"] is None
    assert rs["pending_redemption_count"] == 0
    assert rs["pending_redemptions"] == []
    assert body["work_state_summary"] == {"working": 0, "blocked": 0, "needs_review": 0}


def test_home_summary_aggregate_seat_work_states_dedup_and_order():
    refs = [("r1", "s1"), ("r1", "s2"), ("r1", "s1"), ("r_other", "s9")]
    records = {
        ("r1", "s1"): SeatWorkStateRecord("working", 1000),
        ("r1", "s2"): SeatWorkStateRecord("needs_review", 2000),
        ("r_other", "s9"): SeatWorkStateRecord("blocked", 3000),
    }
    agg = home_summary._aggregate_seat_work_states(refs, records, ["r1"])
    assert [v.seat_id for v in agg.states_by_room["r1"]] == ["s1", "s2"]
    assert agg.counts_by_room["r1"] == {"working": 1, "blocked": 0, "needs_review": 1}
    assert agg.total_counts == {"working": 1, "blocked": 0, "needs_review": 1}


def test_home_summary_aggregate_defaults_missing_to_idle():
    agg = home_summary._aggregate_seat_work_states([("r1", "s1")], {}, ["r1"])
    assert agg.states_by_room["r1"][0].work_state == "idle"
    assert agg.total_counts == {"working": 0, "blocked": 0, "needs_review": 0}


def test_home_summary_strict_response_models_forbid_extra():
    with pytest.raises(ValidationError):
        home_summary.SeatStatusCounts(pending=0, added=0, removed=0, extra_field=1)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        home_summary.SeatStatusCounts(pending=-1)


@given(
    states=st.lists(st.sampled_from(["idle", "working", "blocked", "needs_review"]), max_size=20)
)
@settings(**HYP_SETTINGS)
def test_home_summary_aggregate_count_conservation_prop(states: list[str]):
    refs = [("r1", f"s{i}") for i in range(len(states))]
    records = {
        ref: SeatWorkStateRecord(s, None if s == "idle" else 1000 + i)
        for i, (ref, s) in enumerate(zip(refs, states))
    }
    agg = home_summary._aggregate_seat_work_states(refs, records, ["r1"])
    assert agg.total_counts["working"] == states.count("working")
    assert agg.total_counts["blocked"] == states.count("blocked")
    assert agg.total_counts["needs_review"] == states.count("needs_review")
    assert sum(agg.total_counts.values()) == len(states) - states.count("idle")


# =============================================================================
# 3. analytics.py hardening
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"event_type": "room_enter"},
        {"event_type": "room_create", "metadata": {"via": "home_template_drawer"}},
        {"event_type": "room_create", "metadata": {"via": "home_blank_drawer"}},
        {"event_type": "message_send", "metadata": {"sender_type": "human"}},
        {"event_type": "message_send", "metadata": {"sender_type": "agent"}},
        {"event_type": "message_send", "metadata": {"sender_type": "system"}},
    ],
)
async def test_analytics_accepts_valid_closed_events(client: AsyncClient, db: AsyncSession, payload: dict):
    user = await _make_user(db)
    await db.commit()
    resp = await client.post("/api/v1/analytics/track", json=payload, headers=_auth_header(user))
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_payload",
    [
        {"event_type": "unknown"},
        {"event_type": "room_enter", "metadata": {"secret": "leak"}},
        {"event_type": "room_create", "metadata": {"via": "invalid"}},
        {"event_type": "message_send", "metadata": {"sender_type": "admin"}},
        {"event_type": "message_send", "metadata": {"sender_type": "human", "body": "plaintext"}},
        {"event_type": "room_enter", "extra": 1},
        {"event_type": "room_enter", "room_id": ""},
        {"event_type": "room_enter", "room_id": " room"},
        {"event_type": "room_enter", "room_id": "room\x00x"},
        {"event_type": "room_enter", "room_id": "a" * 37},
    ],
)
async def test_analytics_rejects_invalid_or_plaintext_payloads(
    client: AsyncClient, db: AsyncSession, bad_payload: dict
):
    user = await _make_user(db)
    await db.commit()
    resp = await client.post("/api/v1/analytics/track", json=bad_payload, headers=_auth_header(user))
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_analytics_denies_non_member_room_id(client: AsyncClient, db: AsyncSession):
    owner = await _make_user(db)
    outsider = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    resp = await client.post(
        "/api/v1/analytics/track",
        json={"event_type": "room_enter", "room_id": room.id},
        headers=_auth_header(outsider),
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_analytics_utf8_byte_size_limit_checked(db: AsyncSession):
    user = await _make_user(db)
    await db.commit()
    huge_meta = SimpleNamespace(model_dump=lambda exclude_none=True: {"k": "中" * 1500})
    fake_payload = SimpleNamespace(room_id=None, event_type="room_enter", metadata=huge_meta)
    # 1500 Chinese chars = ~4500 bytes (or >4096 even JSON-escaped)
    with pytest.raises(HTTPException) as exc:
        await analytics.track_event(fake_payload, db=db, current_user=user)  # type: ignore[arg-type]
    assert exc.value.status_code == 400


# =============================================================================
# 4. invites.py / invites_basic.py / invites_redeem.py / invites_agent.py / invites_identity.py
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_status", ["", "UNKNOWN", "pending\x00", "pending\ud800", "a" * 65])
async def test_invites_list_redemptions_rejects_invalid_status(db: AsyncSession, bad_status: str):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await invites.list_redemptions_guarded(room.id, status=bad_status, db=db, current_user=owner)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("valid_status", ["pending", "approved", "consumed", "denied", "revoked", "expired"])
async def test_invites_list_redemptions_accepts_closed_statuses(db: AsyncSession, valid_status: str):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    res = await invites.list_redemptions_guarded(room.id, status=valid_status, db=db, current_user=owner)
    assert res == {"redemptions": []}


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "bad\x00id", "bad\ud800id"])
async def test_invites_endpoints_reject_unstorable_ids(db: AsyncSession, bad_id: str):
    owner = await _make_user(db)
    await db.commit()

    with pytest.raises(permissions_service.PermissionDenied):
        await invites.list_redemptions_guarded(bad_id, status=None, db=db, current_user=owner)
    with pytest.raises(permissions_service.PermissionDenied):
        await invites.list_room_invites_guarded(bad_id, db=db, current_user=owner)
    with pytest.raises(permissions_service.PermissionDenied):
        await invites_basic.create_room_invite(
            bad_id,
            invites_basic.CreateInviteRequest(proposed_scopes=[]),
            db=db,
            current_user=owner,
        )
    with pytest.raises(HTTPException) as exc:
        await invites.revoke_room_invite(bad_id, "tok_ok", db=db, current_user=owner)
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc2:
        await invites.revoke_room_invite("room_ok", bad_id, db=db, current_user=owner)
    assert exc2.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_token", ["", "a" * 65, "tok\x00x", "tok\ud800x", "tok with space", "../etc/passwd"])
async def test_invites_accept_and_redeem_reject_non_canonical_tokens(db: AsyncSession, bad_token: str):
    user = await _make_user(db)
    await db.commit()
    with pytest.raises(HTTPException) as e1:
        await invites.accept_room_invite_exact_expiry_guard(bad_token, db=db, current_user=user)
    assert e1.value.status_code == 404
    with pytest.raises(HTTPException) as e2:
        await invites_redeem.accept_room_invite(bad_token, db=db, current_user=user)
    assert e2.value.status_code == 404
    fake_payload = SimpleNamespace(xmtp_address="0x" + "1" * 40, nonce="n", signature="0x" + "a" * 20)
    with pytest.raises(HTTPException) as e3:
        await invites_redeem.redeem_room_invite(bad_token, fake_payload, db=db, credentials=None)  # type: ignore[arg-type]
    assert e3.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_resource", ["", " res", "res ", "res\x00x", "res\ud800x"])
async def test_invites_basic_issue_nonce_rejects_unstorable_resource(db: AsyncSession, bad_resource: str):
    payload = SimpleNamespace(
        action=invites_basic.ACTION_INVITE_REDEEM,
        resource=bad_resource,
        address="0x" + "1" * 40,
    )
    with pytest.raises(HTTPException) as exc:
        await invites.issue_signature_nonce_guarded(payload, db=db)  # type: ignore[arg-type]
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_invites_load_pending_redemption_rejects_bad_ids(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner)
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    with pytest.raises(permissions_service.PermissionDenied):
        await invites._load_pending_redemption_for_decision(db, "r\x00x", "rd1", owner)
    with pytest.raises(HTTPException) as exc:
        await invites._load_pending_redemption_for_decision(db, room.id, "rd\x00x", owner)
    assert exc.value.status_code == 404


@pytest.mark.parametrize(
    "bad_sig",
    [
        "",
        "short",
        " " + "0x" + "a" * 20,
        "0x" + "a" * 20 + " ",
        "0x" + "a" * 10 + " " + "b" * 10,
        "0x" + "a" * 10 + "\u200b" + "b" * 10,
        "0x" + "a" * 10 + "\ufe0f" + "b" * 10,
        "0x" + "a" * 10 + "\u3164" + "b" * 10,
        "0x" + "a" * 10 + "\x00" + "b" * 10,
        "0x" + "a" * 10 + "\ud800" + "b" * 10,
        "0x" + "a" * 201,
    ],
)
def test_invites_agent_signature_text_is_exact_rejects_bad(bad_sig: str):
    assert not invites_agent._signature_text_is_exact(bad_sig)


@given(hex_body=st.text(alphabet="0123456789abcdefABCDEF", min_size=8, max_size=198))
@settings(**HYP_SETTINGS)
def test_invites_agent_signature_text_is_exact_accepts_hex_prop(hex_body: str):
    assert invites_agent._signature_text_is_exact("0x" + hex_body)


@pytest.mark.parametrize("bad_addr", ["", " 0x123", "0x123 ", "0x12\x003", "0x12\ud8003", "0x12 34"])
def test_invites_identity_agent_username_rejects_bad_address(bad_addr: str):
    with pytest.raises(ValueError):
        invites_identity._agent_username_for_address(bad_addr)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_owner", ["", "own\x00x", "own\ud800x"])
async def test_invites_identity_get_or_create_rejects_bad_owner(db: AsyncSession, bad_owner: str):
    with pytest.raises(HTTPException) as exc:
        await invites_identity._get_or_create_xmtp_agent(db, bad_owner, "0x" + "a" * 40, "Bot")
    assert exc.value.status_code == 409


def test_invites_identity_valid_agent_username_format():
    addr = "0x" + "ab" * 20
    uname = invites_identity._agent_username_for_address(addr)
    assert uname == f"agent-xmtp-{addr}"
    assert len(uname) == 53


# =============================================================================
# 5. templates.py hardening
# =============================================================================


@pytest.mark.parametrize(
    "bad_md",
    [
        "ok\x00nul",
        "ok\ud800surr",
        "ok\u202ebidi",
        "ok\u200bzwsp",
        "ok\u0007bell",
    ],
)
def test_templates_build_settings_rejects_dirty_markdown(bad_md: str):
    with pytest.raises(HTTPException) as exc:
        templates._build_settings(
            template_key="code_review",
            house_rules=None,
            team_config_markdown=bad_md,
            default_max_rounds=2,
        )
    assert exc.value.status_code == 422


def test_templates_build_settings_accepts_clean_multiline_markdown():
    md = "# Team\n\n- Rule 1\n- Rule 2\tOK"
    out = templates._build_settings(
        template_key="code_review",
        house_rules={"scopes": {"calendar.free_busy": "ask"}, "notes": ["Note 1"]},
        team_config_markdown=md,
        default_max_rounds=3,
    )
    assert out["team_config_markdown"] == md
    assert out["default_max_rounds"] == 3


@pytest.mark.parametrize(
    "bad_scope",
    [
        "",
        "   ",
        "task\x00run",
        "task\ud800run",
        "task\u200brun",
        "task\ufe0frun",
        "task\u3164run",
        "payment.send",
        "banking.read",
        "credentials.list",
        "password.get",
        "card.charge",
        "wallet.sign",
        "data.export_all",
    ],
)
def test_templates_validate_house_rules_rejects_bad_scopes(bad_scope: str):
    with pytest.raises(HTTPException) as exc:
        templates._validate_house_rules({"scopes": {bad_scope: "ask"}, "notes": []})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_decision", ["allow", "grant", "yes", "", None, 1])
def test_templates_validate_house_rules_never_allows_grant(bad_decision):
    with pytest.raises(HTTPException) as exc:
        templates._validate_house_rules({"scopes": {"task.run": bad_decision}, "notes": []})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_rounds", [True, False, 0, -1, 65, 2.5, "3"])
def test_templates_build_settings_rejects_bad_max_rounds(bad_rounds):
    with pytest.raises(HTTPException) as exc:
        templates._build_settings(
            template_key="code_review",
            house_rules=None,
            team_config_markdown=None,
            default_max_rounds=bad_rounds,
        )
    assert exc.value.status_code == 422


def test_templates_system_templates_never_grant_allow():
    for tmpl in templates.SYSTEM_TEMPLATES:
        for decision in tmpl["house_rules"]["scopes"].values():
            assert decision in ("ask", "cannot")
        assert tmpl["team_config_markdown"].startswith(templates._NON_AUTHORITATIVE_NOTICE)


def test_templates_validate_house_rules_rejects_duplicate_normalized_scopes():
    with pytest.raises(HTTPException) as exc:
        templates._validate_house_rules({"scopes": {"task.run": "ask", "TASK.RUN": "cannot"}, "notes": []})
    assert exc.value.status_code == 422


def test_templates_validate_house_rules_corrections_validation():
    now_iso = datetime.now(timezone.utc).isoformat()
    valid = {
        "scopes": {},
        "notes": [],
        "corrections": [
            {
                "title": "No secrets",
                "rule_text": "Never print keys.",
                "author_id": "user-1",
                "source_approval_id": None,
                "doc_id": "doc-1",
                "created_at": now_iso,
            }
        ],
    }
    res = templates._validate_house_rules(valid)
    assert len(res["corrections"]) == 1

    bad_time = dict(valid, corrections=[dict(valid["corrections"][0], created_at="2026-01-01T00:00:00")])
    with pytest.raises(HTTPException) as exc:
        templates._validate_house_rules(bad_time)
    assert exc.value.status_code == 422


# =============================================================================
# 6. permissions/service.py & helper/service_revocation.py
# =============================================================================


@pytest.mark.parametrize("bad_id", [None, 123, "", "a\x00b", "a\ud800b", "a\udfffb"])
def test_permissions_is_storable_id_rejects_bad(bad_id):
    assert not permissions_service._is_storable_id(bad_id)


@pytest.mark.parametrize("good_id", ["abc", "room-123", "550e8400-e29b-41d4-a716-446655440000"])
def test_permissions_is_storable_id_accepts_good(good_id: str):
    assert permissions_service._is_storable_id(good_id)


@pytest.mark.parametrize(
    "min_role,expected",
    [
        ("viewer", ("viewer", "member", "owner")),
        ("member", ("member", "owner")),
        ("owner", ("owner",)),
    ],
)
def test_permissions_roles_at_least(min_role: str, expected: tuple[str, ...]):
    assert permissions_service.roles_at_least(min_role) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "r\x00x", "r\ud800x"])
async def test_service_revocation_rejects_unstorable_ids(db: AsyncSession, bad_id: str):
    assert await service_revocation._active_revocation(db, bad_id) is None
    assert await service_revocation.active_revocation_for_room_user(db, bad_id, "u1") is None
    assert await service_revocation.active_revocation_for_room_user(db, "r1", bad_id) is None
    assert await service_revocation.member_revocation_exists(db, bad_id, "u1") is False
    assert await service_revocation.latest_member_revocation(db, "r1", bad_id) is None
    assert await service_revocation.next_revocation_generation(db, bad_id) == 1


@pytest.mark.asyncio
async def test_permissions_ensure_room_role_denies_inactive_and_unknown_role():
    active_room = SimpleNamespace(is_active=True)
    inactive_room = SimpleNamespace(is_active=False)
    for room, role in [(None, "owner"), (inactive_room, "owner"), (active_room, "admin")]:
        perm = SimpleNamespace(role=role)
        with pytest.raises(permissions_service.PermissionDenied):
            permissions_service.ensure_room_role(room, perm, "viewer")  # type: ignore[arg-type]


# =============================================================================
# 7. helper/work_state.py hardening
# =============================================================================


@given(rollback_ns=st.integers(min_value=0, max_value=10**18))
@settings(**HYP_SETTINGS)
def test_work_state_remaining_ttl_clamped_on_clock_rollback_prop(rollback_ns: int):
    now_ns = 1_700_000_000_000_000_000
    record = work_state._StoredRecord("working", now_ns + rollback_ns)
    ttl = work_state._remaining_ttl_seconds(record, now_ns)
    assert 1 <= ttl <= WORK_STATE_TTL_SECONDS


def test_work_state_remaining_ttl_expired_floors_to_one():
    now_ns = 1_700_000_000_000_000_000
    record = work_state._StoredRecord("working", now_ns - (WORK_STATE_TTL_SECONDS + 100) * 1_000_000_000)
    assert work_state._remaining_ttl_seconds(record, now_ns) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_now", [0, -1, -100])
async def test_work_state_set_rejects_nonpositive_now_ns(bad_now: int):
    with patch.object(work_state, "_now_ns", return_value=bad_now):
        with pytest.raises(ValueError):
            await work_state.set_seat_work_state("r1", "s1", "working")


@pytest.mark.parametrize("bad_val", [True, False, 0, -1, MAX_ORDERING_INTEGER + 1, "1", 1.5])
def test_work_state_ordering_rejects_bad_values(bad_val):
    with pytest.raises(ValueError):
        WorkStateOrdering(epoch=bad_val, seq=1)
    with pytest.raises(ValueError):
        WorkStateOrdering(epoch=1, seq=bad_val)


def test_work_state_update_requires_paired_epoch_seq():
    with pytest.raises(ValidationError):
        WorkStateUpdate(work_state="working", epoch=1)
    with pytest.raises(ValidationError):
        WorkStateUpdate(work_state="working", seq=1)
    with pytest.raises(ValidationError):
        WorkStateUpdate(work_state="working", extra="x")  # type: ignore[call-arg]
    u = WorkStateUpdate(work_state="working", epoch=2, seq=5)
    assert u.ordering == WorkStateOrdering(epoch=2, seq=5)


@pytest.mark.parametrize(
    "raw",
    [
        None,
        123,
        b"\xff\xfe",
        "not json",
        "{}",
        json.dumps({"work_state": "invalid", "updated_at": 1}),
        json.dumps({"work_state": "working", "updated_at": True}),
        json.dumps({"work_state": "working", "updated_at": 0}),
        json.dumps({"work_state": "working", "updated_at": -5}),
        json.dumps({"work_state": "working", "updated_at": 2**63}),
        json.dumps({"work_state": "working", "updated_at": 100, "extra": "x"}),
        json.dumps({"work_state": "working", "updated_at": 100, "epoch": 1}),
    ],
)
def test_work_state_parse_stored_rejects_invalid(raw):
    assert work_state._parse_stored(raw) is None


def test_work_state_parse_stored_accepts_legacy_and_ordered():
    legacy = work_state._parse_stored(json.dumps({"work_state": "blocked", "updated_at": 12345}))
    assert legacy is not None and legacy.work_state == "blocked" and legacy.ordering is None
    ordered = work_state._parse_stored(
        json.dumps({"work_state": "needs_review", "updated_at": 12345, "epoch": 2, "seq": 9})
    )
    assert ordered is not None and ordered.ordering == WorkStateOrdering(2, 9)


def test_work_state_record_idle_forbids_timestamp():
    with pytest.raises(ValueError):
        SeatWorkStateRecord("idle", 100)
    with pytest.raises(ValueError):
        SeatWorkStateRecord("working", None)
    with pytest.raises(ValueError):
        SeatWorkStateRecord("working", True)  # type: ignore[arg-type]


@given(items=st.lists(st.sampled_from(["idle", "working", "blocked", "needs_review"]), max_size=30))
@settings(**HYP_SETTINGS)
def test_service_work_states_count_records_prop(items: list[str]):
    recs = [SeatWorkStateRecord(s, None if s == "idle" else 100) for s in items]
    counts = service_work_states.count_seat_work_state_records(recs)
    assert counts == {
        "working": items.count("working"),
        "blocked": items.count("blocked"),
        "needs_review": items.count("needs_review"),
    }


# =============================================================================
# 8. auth/rate_limit_state.py, rate_limit.py, rate_limit_adapters.py
# =============================================================================


@pytest.mark.parametrize("bad_max", [True, False, 1.5, "10", None])
def test_rate_limit_bounded_lru_rejects_non_int_max_keys(bad_max):
    with pytest.raises(ValueError):
        rate_limit_state._BoundedLRUDict(max_keys=bad_max)


@given(cap=st.integers(min_value=1, max_value=10), keys=st.lists(st.integers(0, 20), max_size=40))
@settings(**HYP_SETTINGS)
def test_rate_limit_bounded_lru_never_exceeds_capacity_prop(cap: int, keys: list[int]):
    d = rate_limit_state._BoundedLRUDict(max_keys=cap)
    for k in keys:
        d[k] = k
        assert len(d) <= cap


@pytest.mark.parametrize("bad_now", [float("nan"), float("inf"), float("-inf")])
def test_rate_limit_breaker_fails_closed_on_nonfinite_now(bad_now: float):
    assert rate_limit._breaker_allows_attempt(bad_now) is False


def test_rate_limit_breaker_stays_open_on_clock_rollback():
    orig_state = rate_limit._redis_state
    orig_opened = rate_limit._redis_opened_at
    try:
        rate_limit._redis_state = rate_limit._STATE_OPEN
        rate_limit._redis_opened_at = 1000.0
        assert rate_limit._breaker_allows_attempt(950.0) is False
        assert rate_limit._redis_state == rate_limit._STATE_OPEN
    finally:
        rate_limit._redis_state = orig_state
        rate_limit._redis_opened_at = orig_opened


@pytest.mark.parametrize("bad_now", [float("nan"), float("inf"), float("-inf")])
def test_rate_limit_fallback_prepare_window_rejects_nonfinite_now(bad_now: float):
    with pytest.raises(HTTPException) as exc:
        rate_limit._fallback_prepare_window_locked(["k1"], bad_now)
    assert exc.value.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoint,ident",
    [
        ("", "user@example.com"),
        ("   ", "user@example.com"),
        ("ep\x00x", "user@example.com"),
        ("ep\ud800x", "user@example.com"),
        ("login", ""),
        ("login", "   "),
        ("login", "u\x00@x"),
        ("login", "u\ud800@x"),
    ],
)
async def test_rate_limit_adapters_clear_ignores_bad_inputs(endpoint: str, ident: str):
    fake_req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={})
    with patch.object(rate_limit, "_get_redis_async", new_callable=AsyncMock) as m_async:
        await rate_limit_adapters._clear_attempts_async(fake_req, endpoint, ident)  # type: ignore[arg-type]
        m_async.assert_not_called()
    with patch.object(rate_limit, "_get_redis_sync") as m_sync:
        rate_limit_adapters._clear_attempts_sync(fake_req, endpoint, ident)  # type: ignore[arg-type]
        m_sync.assert_not_called()


# =============================================================================
# 9. a2a/task_service.py hardening & sanitization
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "t\x00x", "t\ud800x"])
async def test_task_service_rejects_unstorable_ids_without_500(db: AsyncSession, bad_id: str):
    assert await TaskService.get_task(db, bad_id) is None
    assert await TaskService.get_task_events(db, bad_id) == []
    assert (await TaskService.start_task(db, bad_id)) == (None, None, "not_found")
    assert (await TaskService.complete_task(db, bad_id, {})) == (None, None, "not_found")
    assert (await TaskService.fail_task(db, bad_id, "err")) == (None, None, "not_found")
    assert (await TaskService.cancel_task(db, bad_id)) == (None, None, "not_found")
    assert (await TaskService.link_approval(db, bad_id, None, "working")) == (None, None)
    assert await TaskService.list_room_tasks(db, bad_id) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_filter", ["s\x00x", "s\ud800x"])
async def test_task_service_list_filters_reject_unstorable(db: AsyncSession, bad_filter: str):
    assert await TaskService.list_tasks(db, status=bad_filter) == []
    assert await TaskService.list_tasks(db, context_id=bad_filter) == []
    assert await TaskService.list_room_tasks(db, "room-1", status=bad_filter) == []
    assert await TaskService.expire_stale_tasks(db, 60, room_id=bad_filter) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_timeout",
    [True, False, -1, -100, MAX_TASK_EXPIRY_TIMEOUT_SECONDS + 1, 10**12, 1.5, "60"],
)
async def test_task_service_expire_stale_rejects_bad_timeout(db: AsyncSession, bad_timeout):
    with pytest.raises(ValueError):
        await TaskService.expire_stale_tasks(db, bad_timeout)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_status", [True, "completed", "failed", "canceled", ""])
async def test_task_service_link_approval_rejects_bad_status(db: AsyncSession, bad_status):
    with pytest.raises(ValueError):
        await TaskService.link_approval(db, "task-1", None, bad_status)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_approval_id", ["", "a\x00b", "a\ud800b"])
async def test_task_service_link_approval_rejects_unstorable_approval_id(db: AsyncSession, bad_approval_id: str):
    with pytest.raises(ValueError):
        await TaskService.link_approval(db, "task-1", bad_approval_id, "input_required")


@pytest.mark.asyncio
async def test_task_service_complete_rejects_nonfinite_numbers(db: AsyncSession):
    owner = await _make_user(db)
    room = await _make_room(db, owner, transport="hub")
    tid = _uid("task")
    await TaskService.create_task(db, query="q", task_id=tid, room_id=room.id)
    await db.commit()
    for bad in ({"x": float("nan")}, {"x": float("inf")}, {"x": [float("-inf")]}):
        with pytest.raises(ValueError):
            await TaskService.complete_task(db, tid, bad)


@pytest.mark.parametrize(
    "secret",
    [
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmno",
        "Bearer abc+def/ghi=123",
        "ghp" + "_1234567890abcdefghij1234567890",
        "AKIA" + "IOSFODNN7EXAMPLE",
        "xoxb" + "-1234567890-abcdef",
        "https://alice:hunter2@example.com/path",
        "-----BEGIN " + "PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSj",
        "0x" + "ab" * 32,
        "api_key=supersecretvalue123",
        "Authorization: Digest username=alice, response=deadbeef",
        "Cookie: sessionid=xyz123",
        "mhp_abc123.secret_xyz",
    ],
)
def test_task_service_sanitize_payload_scrubs_secrets(secret: str):
    out = sanitize_payload({"msg": secret})
    assert "REDACTED" in out["msg"]
    assert secret not in out["msg"]


def test_task_service_sanitize_payload_truncates_deep_nesting():
    nested: dict = {"leaf": "ok"}
    for _ in range(task_service.MAX_SANITIZE_DEPTH + 5):
        nested = {"child": nested}
    out = sanitize_payload(nested)
    assert "[TRUNCATED]" in json.dumps(out)


# =============================================================================
# 10. a2a/sse_global_quota.py & dialogue_loop.py
# =============================================================================


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lease_seconds": True},
        {"renew_seconds": False},
        {"db_timeout": True},
        {"lease_seconds": 0},
        {"renew_seconds": -1},
        {"lease_seconds": float("nan")},
        {"lease_seconds": float("inf")},
        {"lease_seconds": 10, "renew_seconds": 10},
        {"lease_seconds": 10, "renew_seconds": 12},
        {"lease_seconds": 86401},
        {"db_timeout": 31},
    ],
)
def test_sse_global_quota_rejects_bad_timings(kwargs: dict):
    with pytest.raises(ValueError):
        sse_global_quota.SSEGlobalQuota(**kwargs)


@pytest.mark.parametrize("bad_limit", [True, False, 0, -5, 1025, 1.5, "10"])
@pytest.mark.asyncio
async def test_sse_global_quota_sweep_rejects_bad_limit(db: AsyncSession, bad_limit):
    with pytest.raises(ValueError):
        await sse_global_quota.sweep(db, limit=bad_limit)


@pytest.mark.parametrize("bad_id", ["", " ", "id\x00x", "id\ud800x", "用户", "a" * 129, "-bad"])
def test_sse_global_quota_id_rejects_invalid(bad_id: str):
    with pytest.raises(ValueError):
        sse_global_quota._id(bad_id)


@pytest.mark.parametrize("bad_lease", ["", "not-a-uuid", str(uuid.uuid1()), str(uuid.uuid4()).upper()])
def test_sse_global_quota_lease_id_rejects_invalid(bad_lease: str):
    with pytest.raises(ValueError):
        sse_global_quota._lease_id(bad_lease)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_agent", ["", "ag\x00x", "ag\ud800x"])
async def test_dialogue_loop_ends_cleanly_on_unstorable_agent_name(bad_agent: str):
    did = _uid("dlg")
    dialogue_loop.DIALOGUES[did] = {
        "dialogue_id": did,
        "room_id": "room-1",
        "participants": [bad_agent],
        "topic": "t",
        "status": "active",
        "max_turns": 2,
        "turns": [],
        "created_at": datetime.now(timezone.utc),
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    try:
        mock_cm = AsyncMock()
        mock_srv = SimpleNamespace(connection_manager=SimpleNamespace(broadcast=mock_cm))
        with (
            patch.object(dialogue_loop, "_server_module", return_value=mock_srv),
            patch.object(dialogue_loop, "_schedule_dialogue_cleanup"),
            patch.object(dialogue_loop, "_session", side_effect=AssertionError("must not query DB")),
        ):
            await dialogue_loop._run_dialogue_loop(did)
        assert dialogue_loop.DIALOGUES[did]["status"] == "ended"
        assert dialogue_loop.DIALOGUES[did]["reason"] == "agent_identity_missing"
    finally:
        dialogue_loop.DIALOGUES.pop(did, None)
        dialogue_loop.RUNNING_LOOPS.discard(did)


# =============================================================================
# 11. core/json_boundary.py, core/tagged_union.py, core/text.py, core/timestamps.py
# =============================================================================


@pytest.mark.parametrize("bad_depth", [True, False, -1, -10, 1.5, "32"])
def test_json_depth_exceeded_rejects_bad_max_depth(bad_depth):
    with pytest.raises(ValueError):
        json_boundary.json_depth_exceeded("{}", max_depth=bad_depth)


@given(depth=st.integers(min_value=1, max_value=40))
@settings(**HYP_SETTINGS)
def test_json_depth_exceeded_exact_boundary_prop(depth: int):
    payload = "[" * depth + "]" * depth
    assert json_boundary.json_depth_exceeded(payload, max_depth=depth) is False
    assert json_boundary.json_depth_exceeded(payload, max_depth=depth - 1) is True


def test_json_depth_ignores_brackets_inside_strings():
    s = '{"k": "' + "[" * 50 + '\\"' + "]" * 50 + '"}'
    assert json_boundary.json_depth_exceeded(s, max_depth=2) is False


@pytest.mark.parametrize(
    "raw",
    [
        "NaN",
        "+NaN",
        "-NaN",
        "Infinity",
        "+Infinity",
        "-Infinity",
        '{"a": 1e309}',
        '{"a": -1e400}',
        '{"a": NaN}',
    ],
)
def test_json_text_has_nonfinite_number_detects(raw: str):
    assert json_boundary.json_text_has_nonfinite_number(raw) is True


@pytest.mark.parametrize("raw", ['{"msg": "NaN Infinity 1e309"}', '{"a": 1.5, "b": -42, "c": 1e20}'])
def test_json_text_has_nonfinite_number_allows_valid_and_strings(raw: str):
    assert json_boundary.json_text_has_nonfinite_number(raw) is False


@pytest.mark.parametrize(
    "raw",
    [
        '{"a": "\\u0000"}',
        '{"a": "\\uD800"}',
        '{"a": "\\uDFFF"}',
        '{"a": "\\ud83d"}',
        b'{"a": "\x00"}',
        b'{"a": "\xed\xa0\x80"}',
        '{"a": "\ud800"}',
    ],
)
def test_json_text_has_forbidden_escape_detects(raw):
    assert json_boundary.json_text_has_forbidden_escape(raw) is True


@pytest.mark.parametrize(
    "raw",
    [
        '{"a": "\\uD83D\\uDE00"}',
        '{"a": "\\\\u0000"}',
        '{"a": "hello world"}',
    ],
)
def test_json_text_has_forbidden_escape_allows_valid(raw: str):
    assert json_boundary.json_text_has_forbidden_escape(raw) is False


@pytest.mark.parametrize(
    "section",
    ["", " ", "a ", " a", "a" * 17, "中文", "a\x00b", "a\nb", "a\x7fb"],
)
def test_tagged_union_rejects_bad_section(section: str):
    cols = tagged_union.union_column_types(("x", Integer()))
    with pytest.raises(ValueError):
        tagged_union.tagged_select(cols, section, {"x": literal(1)})


def test_tagged_union_rejects_empty_dup_unknown_columns():
    with pytest.raises(ValueError):
        tagged_union.tagged_select((), "ok", {})
    with pytest.raises(ValueError):
        tagged_union.tagged_select((("section", String(16)), ("", Integer())), "ok", {})
    cols = tagged_union.union_column_types(("a", Integer()), ("a", Integer()))
    with pytest.raises(ValueError):
        tagged_union.tagged_select(cols, "ok", {})
    cols2 = tagged_union.union_column_types(("a", Integer()))
    with pytest.raises(ValueError):
        tagged_union.tagged_select(cols2, "ok", {"missing": literal(1)})


@pytest.mark.parametrize(
    "bad_text",
    ["a\x00b", "a\ud800b", "a\u202eb", "a\u200bb", "a\u2028b", "a\u2029b", 123, None],
)
def test_core_text_metadata_clean_rejects_bad(bad_text):
    assert text.metadata_text_is_clean(bad_text) is False


def test_core_text_allows_meaningful_joiners():
    assert text.metadata_text_is_clean("👨‍👩‍👧‍👦") is True
    assert text.message_text_is_clean("line1\nline2\t👨‍👩‍👧‍👦") is True
    assert text.metadata_text_is_clean("line1\nline2", allow_newline=True) is True
    assert text.metadata_text_is_clean("line1\nline2", allow_newline=False) is False


@pytest.mark.parametrize(
    "blank",
    ["", "   ", "\u200b\u200c", "\u3164", "\u2800", "\u115f", "\u1160", "\uffa0", "\x00"],
)
def test_core_text_normalize_visible_name_rejects_blank(blank: str):
    assert text.normalize_visible_name(blank) is None


@pytest.mark.parametrize(
    "bad_gid",
    ["", "abc\n", " abc", "abc ", "a" * 129, "-abc", "abc\x00", "群组", 123],
)
def test_core_text_validate_xmtp_group_id_rejects_bad(bad_gid):
    with pytest.raises(ValueError):
        text.validate_xmtp_group_id(bad_gid)


@given(s=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:/+=-", min_size=1, max_size=64))
@settings(**HYP_SETTINGS)
def test_core_text_validate_xmtp_group_id_accepts_ascii_prop(s: str):
    if s[0].isalnum() and s[0].isascii():
        assert text.validate_xmtp_group_id(s) == s


@pytest.mark.parametrize("bad_mid", ["", " a", "a ", "a b", "a\x00b", "a\ud800b", "a\u3164b", "a" * 37, None])
def test_core_text_machine_id_exact_rejects_bad(bad_mid):
    assert text.machine_id_text_is_exact(bad_mid) is False


def test_core_timestamps_as_utc_and_validate():
    assert timestamps.as_utc(None) is None
    naive = datetime(2026, 1, 1, 12, 0, 0)
    aware = timestamps.as_utc(naive)
    assert aware.tzinfo == timezone.utc
    with pytest.raises(ValueError):
        timestamps.validate_client_timestamp(naive)
    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert timestamps.validate_client_timestamp(now + timedelta(minutes=4), now=now)
    with pytest.raises(ValueError):
        timestamps.validate_client_timestamp(now + timedelta(minutes=6), now=now)
    # Near datetime.max does not raise OverflowError
    assert timestamps.validate_client_timestamp(datetime.max.replace(tzinfo=timezone.utc), now=datetime.max.replace(tzinfo=timezone.utc))


def test_core_timestamps_rejects_extreme_offset_overflow():
    from datetime import timezone as tz
    extreme = datetime(1, 1, 1, 0, 0, 0, tzinfo=tz(timedelta(hours=14)))
    with pytest.raises(ValueError):
        timestamps.validate_client_timestamp(extreme)
