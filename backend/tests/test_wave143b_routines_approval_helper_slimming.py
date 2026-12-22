"""Wave 143B: routines/approval/helper/activity boundary hardening (0 migrations).

Fixed-seed Hypothesis + real-DB regression tests. Every test here first
failed on the pre-fix code (validator TypeError crashes, accepted NUL/control
text that PostgreSQL would reject at flush, partial-commit batch decisions,
stale-seat pause/work-state races, and per-routine N+1 state queries) and now
pins the hardened contract.
"""

from __future__ import annotations

import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import Engine, event, func, select

from conftest import test_session as sessions

from app.activity.models import ActivityEvent
from app.activity import service as activity_service
from app.approval.models import ActionGrant, Approval
from app.approval.routes import CreateApprovalRequest
from app.approval.service import (
    ApprovalDecisionConflict,
    ApprovalPermissionDenied,
    compute_params_hash,
    decide_batch,
    list_approvals,
    validate_approval_metadata,
)
from app.core.security import create_access_token
from app.core.timestamps import as_utc
from app.helper.models import AgentSeat, HelperDevice
from app.helper.service import _retire_seat, set_seat_paused
from app.helper.service_work_states import set_seat_work_state_by_user
from app.helper import work_state as work_state_store
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.routines.engine import (
    _eligible_human_sender,
    next_slot,
    prev_slot,
    resolve_room_seat,
)
from app.routines.schemas import validate_cadence, validate_routines

# Async tests below carry their own ``@pytest.mark.asyncio`` so the sync
# Hypothesis/validator tests do not inherit a bogus asyncio mark.

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=60,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
UTC = timezone.utc
NOW = datetime(2026, 12, 10, 9, 5, tzinfo=UTC)
_JOINERS = {"\u200c", "\u200d"}


def _forbidden_chars(text: str, *, allow_newline: bool = False) -> bool:
    for char in text:
        if char in _JOINERS:
            continue
        if allow_newline and char in "\t\n\r":
            continue
        if unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}:
            return True
    return False


def _metadata_forbidden(text: str) -> bool:
    """Approval metadata single-line check: newline is the only exception."""
    return _forbidden_chars(text, allow_newline=True)


@contextmanager
def _capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def _headers(user) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _routine(rid: str, seat_ref: str = "seat-1", **over) -> dict:
    base = {
        "id": rid,
        "name": "每日摘要",
        "seat_ref": seat_ref,
        "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9},
        "mode": "execute",
        "enabled": True,
        "max_runs_per_day": 3,
        "output_kind": "conclusion",
    }
    base.update(over)
    return base


async def _seed_room(db, *, transport="hub", prefix="w143"):
    suffix = uuid.uuid4().hex[:8]
    owner = User(
        id=str(uuid.uuid4()), username=f"{prefix}o-{suffix}",
        display_name="W143 Owner", user_type="human",
    )
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()), name=f"{prefix} room", created_by=owner.id,
        transport=transport, is_active=True, settings_json={}, settings_version=0,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    await db.refresh(room)
    return owner, room


async def _seed_seat(db, owner, room, *, present=True):
    suffix = uuid.uuid4().hex[:8]
    agent = User(
        id=str(uuid.uuid4()), username=f"{prefix_agent(suffix)}-{suffix}",
        display_name="W143 Agent", user_type="agent", owner_user_id=owner.id,
    )
    db.add(agent)
    await db.flush()
    helper = None
    if present:
        helper = HelperDevice(
            id=str(uuid.uuid4()), owner_user_id=owner.id, device_name="w143 helper",
            platform="linux", token_hash="0" * 64, token_salt="0" * 32,
        )
        db.add(helper)
        await db.flush()
    seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=helper.id if helper else None,
        agent_user_id=agent.id, room_id=room.id,
        agent_key=f"w143-{suffix}", kind="cloud-agent",
        xmtp_address="0x" + "cd" * 20, group_status="added", source="invite",
    )
    db.add(seat)
    await db.commit()
    await db.refresh(seat)
    return agent, helper, seat


def prefix_agent(suffix: str) -> str:
    return "w143agent"


# ---------------------------------------------------------------------------
# Routines validation: unhashable enum values must be 422, never TypeError
# ---------------------------------------------------------------------------

def test_validate_routines_rejects_unhashable_enum_values():
    bad_cases = [
        [_routine("r", preset_id=[])],
        [_routine("r", preset_id={})],
        [_routine("r", preset_id=123)],
        [_routine("r", mode=[])],
        [_routine("r", mode={"x": 1})],
        [_routine("r", output_kind=[])],
        [_routine("r", cadence={"kind": [], "hour": 9})],
        [_routine("r", cadence={"kind": {}, "hour": 9})],
        [_routine("r", cadence={"kind": 7, "hour": 9})],
    ]
    for case in bad_cases:
        with pytest.raises(HTTPException) as exc:
            validate_routines(case)
        assert exc.value.status_code == 422, case


def test_validate_cadence_never_raises_non_http_on_malformed_kind():
    for kind in ([], {}, 7, None, True, 1.5):
        with pytest.raises(HTTPException) as exc:
            validate_cadence({"kind": kind, "hour": 9})
        assert exc.value.status_code == 422


def test_validate_routines_rejects_control_and_padded_identifiers():
    bad_cases = [
        [_routine("a\0b")],
        [_routine("a\x1bb")],
        [_routine("a\x7fb")],
        [_routine(" padded")],
        [_routine("padded ")],
        [_routine("r", seat_ref="s\x01")],
        [_routine("r", seat_ref=" seat")],
        [_routine("r", name="a\x1bb")],
        [_routine("r", preset_id=None, prompt_template="x\x1by")],
        [_routine("r", preset_id=None, prompt_template="x\x7fy")],
    ]
    for case in bad_cases:
        with pytest.raises(HTTPException) as exc:
            validate_routines(case)
        assert exc.value.status_code == 422, case
    # Multi-line custom templates stay legitimate.
    ok = _routine("r", preset_id=None, prompt_template="第一行\n第二行\t请检查")
    assert validate_routines([ok]) == [ok]


@hyp_settings(**HYP)
@given(
    rid=st.text(max_size=40),
    cadence_kind=st.one_of(
        st.text(max_size=12), st.integers(-5, 30), st.none(),
        st.lists(st.integers(-3, 30), max_size=2),
        st.dictionaries(st.text(max_size=3), st.integers(), max_size=2),
    ),
)
def test_validate_routines_fuzz_never_crashes_with_typeerror(rid, cadence_kind):
    routine = _routine("r", cadence={"kind": cadence_kind, "hour": 9})
    routine["id"] = rid
    try:
        result = validate_routines([routine])
    except HTTPException as exc:
        assert exc.value.status_code == 422 if hasattr(exc, "value") else exc.status_code == 422
        return
    # Accepted only when the id is a clean bounded identifier and cadence is daily.
    assert result[0]["cadence"] == {"kind": "daily", "hour": 9}
    assert rid == rid.strip() and rid.strip() and len(rid) <= 36
    assert not _forbidden_chars(rid)


@hyp_settings(**HYP)
@given(
    kind=st.one_of(
        st.none(), st.text(max_size=10), st.integers(-2, 200),
        st.lists(st.integers(), max_size=2), st.booleans(),
    ),
    hour=st.one_of(st.none(), st.integers(-2, 30), st.text(max_size=3), st.booleans()),
    interval=st.one_of(st.none(), st.integers(-2, 200), st.text(max_size=3)),
)
def test_engine_slots_malformed_cadence_raises_valueerror_only(kind, hour, interval):
    cadence = {"kind": kind, "hour": hour, "interval_hours": interval}
    for fn in (next_slot, prev_slot):
        try:
            slot = fn(cadence, NOW)
        except ValueError:
            continue
        # A returned slot must come from a fully valid cadence shape.
        assert isinstance(slot, datetime)
        if kind == "interval_hours":
            assert type(interval) is int and 1 <= interval <= 168
        else:
            assert kind in ("daily", "weekdays", "weekly")
            assert type(hour) is int and 0 <= hour <= 23


# ---------------------------------------------------------------------------
# Approval metadata / params boundaries
# ---------------------------------------------------------------------------

def test_validate_approval_metadata_rejects_controls_and_deep_nesting():
    deep: object = "leaf"
    for _ in range(2000):
        deep = [deep]
    bad = [
        {"scope": "a\0b"},
        {"scope": "a\x1bb"},
        {"scope": "a\nb"},
        {"scope": "a\tb"},
        {"agent_name": "a\x7fb"},
        {"task_id": "a\x01b"},
        {"bad\0key": 1},
        {"params": {"note": "x\x01y"}},
        {"params": {"note": "x\0y"}},
    ]
    for metadata in bad:
        with pytest.raises(ValueError):
            validate_approval_metadata(metadata)  # type: ignore[arg-type]
    # Legitimate payloads (incl. multiline params and ZWJ emoji) stay valid.
    validate_approval_metadata({"scope": "deploy", "params": {"note": "a\nb👨‍👩‍👧"}})
    validate_approval_metadata(None)
    validate_approval_metadata({})


@hyp_settings(**HYP)
@given(scope=st.text(max_size=120))
def test_validate_approval_scope_property(scope):
    try:
        validate_approval_metadata({"scope": scope})
    except ValueError:
        assert _metadata_forbidden(scope) or len(scope) > 100
        return
    assert len(scope) <= 100
    assert not _metadata_forbidden(scope)


def test_compute_params_hash_rejects_unserializable_with_valueerror():
    with pytest.raises(ValueError):
        compute_params_hash({"a": {1, 2}})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        compute_params_hash(b"raw-bytes")  # type: ignore[arg-type]


def test_create_approval_schema_rejects_nul_and_controls():
    bad_kwargs = [
        dict(title="a\0b"),
        dict(title="a\x1bb"),
        dict(title="a\nb"),
        dict(title="ok", description="a\0b"),
        dict(title="ok", description="a\x01b"),
        dict(title="ok", task_id="a\x01b"),
        dict(title="ok", requested_action="a\x7fb"),
        dict(title="ok", risk_summary="a\x02b"),
        dict(title="ok", metadata={"k": "v\0"}),
        dict(title="ok", metadata={"k\x01": "v"}),
        dict(title="ok", metadata={"nested": [{"deep": "a\x01b"}]}),
    ]
    for kwargs in bad_kwargs:
        with pytest.raises(ValidationError):
            CreateApprovalRequest(**kwargs)
    # Multiline description and ZWJ emoji titles remain legitimate.
    CreateApprovalRequest(title="标题👨‍👩‍👧", description="第一行\n第二行")


@pytest.mark.asyncio
async def test_list_approvals_service_bounds_page_and_limit(db):
    owner, room = await _seed_room(db)
    for kwargs in (dict(page=0), dict(page=-1), dict(limit=0), dict(limit=-5), dict(limit=201)):
        with pytest.raises(ValueError):
            await list_approvals(db, room.id, **kwargs)
    assert await list_approvals(db, room.id, page=1, limit=50) == []


# ---------------------------------------------------------------------------
# Approval batch: one failure must roll back the whole batch
# ---------------------------------------------------------------------------

async def _approval(db, room, owner, *, status="pending", risk="low", title="t"):
    approval = Approval(
        room_id=room.id, requestor_id=owner.id, title=title,
        status=status, risk_level=risk,
        decided_by=owner.id if status != "pending" else None,
        decided_at=NOW if status != "pending" else None,
    )
    db.add(approval)
    await db.commit()
    await db.refresh(approval)
    return approval


@pytest.mark.asyncio
async def test_batch_decide_conflict_rolls_back_earlier_items(client, db):
    owner, room = await _seed_room(db)
    pending = await _approval(db, room, owner, title="pending one")
    rejected = await _approval(db, room, owner, status="rejected", title="already rejected")
    resp = await client.post(
        "/api/v1/approvals/batch-decide", headers=_headers(owner),
        json={"approval_ids": [pending.id, rejected.id], "decision": "approved"},
    )
    assert resp.status_code == 409, resp.text
    fresh = await db.get(Approval, pending.id, populate_existing=True)
    assert fresh.status == "pending" and fresh.decided_at is None
    grants = (await db.execute(select(func.count()).select_from(ActionGrant).where(
        ActionGrant.approval_id == pending.id))).scalar_one()
    assert grants == 0


@pytest.mark.asyncio
async def test_batch_decide_permission_denied_rolls_back_earlier_items(db):
    owner, room = await _seed_room(db)
    _other_owner, other_room = await _seed_room(db, prefix="w143x")
    pending = await _approval(db, room, owner, title="mine")
    foreign = await _approval(db, other_room, owner, title="foreign")
    async with sessions() as batch_db:
        with pytest.raises(ApprovalPermissionDenied):
            await decide_batch(batch_db, [pending.id, foreign.id], owner.id, "approved")
    fresh = await db.get(Approval, pending.id, populate_existing=True)
    assert fresh.status == "pending" and fresh.decided_at is None


@pytest.mark.asyncio
async def test_batch_decide_idempotent_same_terminal_item_skips_regrant(client, db):
    owner, room = await _seed_room(db)
    pending = await _approval(db, room, owner, title="pending")
    done = await _approval(db, room, owner, status="approved", title="done")
    db.add(ActionGrant(
        approval_id=done.id, room_id=room.id, granted_to_agent="agent",
        scope="default", params_hash="0" * 64, expires_at=NOW + timedelta(hours=1),
    ))
    await db.commit()
    resp = await client.post(
        "/api/v1/approvals/batch-decide", headers=_headers(owner),
        json={"approval_ids": [pending.id, done.id], "decision": "approved"},
    )
    assert resp.status_code == 200, resp.text
    assert {a["status"] for a in resp.json()["approvals"]} == {"approved"}
    for approval_id, expected_grants in ((pending.id, 1), (done.id, 1)):
        grants = (await db.execute(select(func.count()).select_from(ActionGrant).where(
            ActionGrant.approval_id == approval_id))).scalar_one()
        assert grants == expected_grants


# ---------------------------------------------------------------------------
# Helper stale-seat races: decision must use the seat re-read under the room lock
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_set_seat_paused_rechecks_removed_seat_under_lock(db):
    owner, room = await _seed_room(db)
    _agent, _helper, seat = await _seed_seat(db, owner, room)
    async with sessions() as stale_db:
        await stale_db.get(AgentSeat, seat.id)  # identity-map preload, pre-lock
        async with sessions() as retire_db:
            fresh = await retire_db.get(AgentSeat, seat.id, populate_existing=True)
            fresh.removed_at = NOW
            fresh.group_status = "removed"
            await retire_db.commit()
        with pytest.raises(HTTPException) as exc:
            await set_seat_paused(stale_db, owner, room.id, seat.id, True)
        assert exc.value.status_code == 409
    check = await db.get(AgentSeat, seat.id, populate_existing=True)
    assert check.paused_at is None


@pytest.mark.asyncio
async def test_set_seat_work_state_by_user_rechecks_paused_seat_under_lock(db):
    owner, room = await _seed_room(db)
    _agent, _helper, seat = await _seed_seat(db, owner, room)
    work_state_store._fallback.pop(work_state_store._key(room.id, seat.id), None)
    async with sessions() as stale_db:
        await stale_db.get(AgentSeat, seat.id)
        async with sessions() as pause_db:
            fresh = await pause_db.get(AgentSeat, seat.id, populate_existing=True)
            fresh.paused_at = NOW
            await pause_db.commit()
        with pytest.raises(HTTPException) as exc:
            await set_seat_work_state_by_user(stale_db, owner, room.id, seat.id, "working")
        assert exc.value.status_code == 409
    records = await work_state_store.get_room_seat_work_states(room.id, [seat.id])
    assert records[seat.id].work_state == "idle"


@pytest.mark.asyncio
async def test_retire_seat_refreshes_stale_removed_timestamp(db):
    owner, room = await _seed_room(db)
    _agent, _helper, seat = await _seed_seat(db, owner, room)
    removed_at = NOW - timedelta(days=1)
    db.add(RoomPermission(room_id=room.id, user_id=_agent.id, role="member", invited_by=owner.id))
    await db.commit()
    async with sessions() as stale_db:
        stale_seat = await stale_db.get(AgentSeat, seat.id)
        async with sessions() as retire_db:
            fresh = await retire_db.get(AgentSeat, seat.id, populate_existing=True)
            fresh.removed_at = removed_at
            fresh.group_status = "removed"
            await retire_db.commit()
        await _retire_seat(stale_db, stale_seat, requested_by=owner.id, reason="seat_removed")
        await stale_db.commit()
    check = await db.get(AgentSeat, seat.id, populate_existing=True)
    assert as_utc(check.removed_at) == removed_at


# ---------------------------------------------------------------------------
# Routines engine: sender resolution SQL ratchet + seat resolution guard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_eligible_human_sender_uses_constant_sql(db):
    owner, room = await _seed_room(db)
    room.created_by = owner.id
    inactive_creator = User(
        id=str(uuid.uuid4()), username=f"w143ic-{uuid.uuid4().hex[:8]}",
        display_name="Inactive Creator", user_type="human", is_active=False,
    )
    db.add(inactive_creator)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=inactive_creator.id, role="member", invited_by=owner.id))
    room.created_by = inactive_creator.id
    inactive_owners = []
    for index in range(3):
        user = User(
            id=str(uuid.uuid4()), username=f"w143io{index}-{uuid.uuid4().hex[:8]}",
            display_name="Inactive Owner", user_type="human", is_active=False,
        )
        db.add(user)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=user.id, role="owner", invited_by=owner.id))
        inactive_owners.append(user)
    agent_user = User(
        id=str(uuid.uuid4()), username=f"w143ag-{uuid.uuid4().hex[:8]}",
        display_name="Agent", user_type="agent", owner_user_id=owner.id,
    )
    db.add(agent_user)
    await db.commit()
    await db.refresh(room)

    async with sessions() as probe:
        probe_room = await probe.get(Room, room.id, populate_existing=True)
        with _capture_sql() as statements:
            sender = await _eligible_human_sender(probe, probe_room, agent_user.id)
    assert sender is not None and sender.id == owner.id
    relevant = [
        s for s in statements
        if "room_permissions" in s.lower() or "\nfrom users" in s.lower() or "from users" in s.lower()
    ]
    assert len(relevant) <= 2, relevant


@pytest.mark.asyncio
async def test_resolve_room_seat_matches_each_ref_form(db):
    owner, room = await _seed_room(db)
    _agent, _helper, seat = await _seed_seat(db, owner, room)
    for ref in (seat.id, seat.agent_key, seat.agent_user_id):
        resolved = await resolve_room_seat(db, room.id, ref)
        assert resolved is not None and resolved.id == seat.id
    assert await resolve_room_seat(db, room.id, "no-such-seat") is None


# ---------------------------------------------------------------------------
# Routine state endpoint: constant SQL regardless of routine count
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_routine_state_uses_constant_activity_sql(client, db):
    owner, room = await _seed_room(db)
    _agent, _helper, seat = await _seed_seat(db, owner, room)
    routines = [_routine(f"r{index}", seat_ref=seat.id) for index in range(4)]
    room.settings_json = {"routines": routines}
    room.settings_version = 1
    await db.commit()
    today_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    for index, routine in enumerate(routines):
        db.add_all([
            ActivityEvent(
                id=f"w143-e{index}-old", room_id=room.id, actor_kind="system",
                actor_id="routine-engine", kind="routine_run", status="dispatched",
                subject_id=routine["id"], created_at=today_start - timedelta(hours=2),
            ),
            ActivityEvent(
                id=f"w143-e{index}-new", room_id=room.id, actor_kind="system",
                actor_id="routine-engine", kind="routine_run", status="capped",
                subject_id=routine["id"], created_at=today_start + timedelta(hours=1),
            ),
        ])
    await db.commit()

    with _capture_sql() as statements:
        resp = await client.get(
            f"/api/v1/rooms/{room.id}/routines/state", headers=_headers(owner),
        )
    assert resp.status_code == 200, resp.text
    items = {item["id"]: item for item in resp.json()["routines"]}
    assert set(items) == {f"r{index}" for index in range(4)}
    for item in items.values():
        assert item["last_status"] == "capped"
        assert item["runs_today"] == 1
    activity_statements = [s for s in statements if "activity_events" in s.lower()]
    assert len(activity_statements) <= 2, activity_statements


# ---------------------------------------------------------------------------
# Activity feed service bounds + control-char filters
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_merged_activity_feed_rejects_out_of_range_limit(db):
    owner, room = await _seed_room(db)
    for bad_limit in (0, -1, 201, True):
        with pytest.raises(ValueError):
            await activity_service.merged_activity_feed(db, owner, room.id, limit=bad_limit)
    feed = await activity_service.merged_activity_feed(db, owner, room.id, limit=5)
    assert feed.count == 0


@pytest.mark.asyncio
async def test_activity_feed_rejects_control_char_filters(client, db):
    owner, room = await _seed_room(db)
    resp = await client.get(
        f"/api/v1/rooms/{room.id}/activity?actor=%01",
        headers=_headers(owner),
    )
    assert resp.status_code == 422, resp.text
    ok = await client.get(
        f"/api/v1/rooms/{room.id}/activity?actor=someone",
        headers=_headers(owner),
    )
    assert ok.status_code == 200, ok.text
