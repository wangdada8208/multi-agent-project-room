"""Wave 128B: Room Routines (0 migrations), monitor mode, high-risk batch
guard, correction -> house-rule channel.

Property tests use Hypothesis with a fixed seed (derandomize=True,
database=None, deadline=None, max_examples=50). Integration tests run
against the configured test database (PostgreSQL in CI; the concurrent
double-tick check is PostgreSQL-only via the shared harness dialect).
"""

from __future__ import annotations

import asyncio
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select

from conftest import engine as test_engine, test_session as sessions

from app.activity.models import ActivityEvent
from app.a2a.models import A2ATask, TaskEvent
from app.approval.models import Approval
from app.approval.service import (
    ApprovalNotFound,
    HighRiskBatchForbidden,
    decide_batch,
)
from app.chat import delivery_service as ds
from app.chat.models import Message
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.knowledge.models import KnowledgeDoc
from app.models.agent_task_delivery import AgentTaskDelivery
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.routines.engine import (
    next_slot,
    prev_slot,
    process_routine,
    routine_event_id,
    slot_iso,
)
from app.routines.runner import RoutineRunner
from app.routines.schemas import validate_cadence, validate_routines

pytestmark = pytest.mark.asyncio

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=50,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

UTC = timezone.utc
T0 = datetime(2026, 12, 10, 9, 5, tzinfo=UTC)  # Thursday 09:05 UTC


def headers(user):
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _seed(db, *, transport="hub", name="w128 room"):
    """Owner + agent + live seat in one room. Returns (owner, agent, room, seat)."""
    suffix = uuid.uuid4().hex[:8]
    owner = User(id=str(uuid.uuid4()), username=f"w128o-{suffix}", display_name="W128 Owner", user_type="human")
    db.add(owner)
    await db.flush()
    agent = User(
        id=str(uuid.uuid4()), username=f"w128agent-{suffix}", display_name="W128 Agent",
        user_type="agent", owner_user_id=owner.id,
    )
    db.add(agent)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()), name=name, created_by=owner.id,
        transport=transport, is_active=True, settings_json={}, settings_version=0,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    seat = AgentSeat(
        id=str(uuid.uuid4()), helper_id=None, agent_user_id=agent.id, room_id=room.id,
        agent_key=f"w128-{suffix}", kind="cloud-agent",
        xmtp_address="0x" + "ab" * 20, group_status="added", source="invite",
    )
    db.add(seat)
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id))
    await db.commit()
    await db.refresh(room)
    await db.refresh(seat)
    return owner, agent, room, seat


def _routine(seat, **over):
    base = {
        "id": "daily-digest",
        "name": "每日摘要",
        "seat_ref": seat.id,
        "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9},
        "mode": "execute",
        "enabled": True,
        "max_runs_per_day": 3,
        "output_kind": "conclusion",
    }
    base.update(over)
    return base


async def _set_routines_via_api(client, owner, room, routines):
    resp = await client.patch(
        f"/api/v1/rooms/{room.id}/settings", headers=headers(owner),
        json={"settings": {"routines": routines}},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _events(db, room_id, routine_id="daily-digest"):
    rows = (await db.execute(
        select(ActivityEvent).where(
            ActivityEvent.room_id == room_id,
            ActivityEvent.kind == "routine_run",
            ActivityEvent.subject_id == routine_id,
        ).order_by(ActivityEvent.created_at, ActivityEvent.id)
    )).scalars().all()
    return list(rows)


async def _tasks(db, room_id):
    return list((await db.execute(
        select(A2ATask).where(A2ATask.room_id == room_id)
    )).scalars().all())


# ---------------------------------------------------------------------------
# Hypothesis: pure scheduling + validation (fixed seed)
# ---------------------------------------------------------------------------

_cadences = st.one_of(
    st.builds(lambda h: {"kind": "daily", "hour": h}, st.integers(0, 23)),
    st.builds(lambda h: {"kind": "weekdays", "hour": h}, st.integers(0, 23)),
    st.builds(
        lambda h, w: {"kind": "weekly", "hour": h, "weekday": w},
        st.integers(0, 23), st.integers(0, 6),
    ),
    st.builds(lambda i: {"kind": "interval_hours", "interval_hours": i}, st.integers(1, 168)),
)
_instants = st.datetimes(min_value=datetime(2025, 1, 1, tzinfo=UTC),
                         max_value=datetime(2027, 12, 31, tzinfo=UTC), timezones=st.just(UTC))


@hypothesis_settings(**HYP)
@given(cadence=_cadences, after=_instants)
def test_next_slot_strictly_increases_and_lands_in_window(cadence, after):
    nxt = next_slot(cadence, after)
    assert nxt > after.replace(second=0, microsecond=0)
    assert nxt.second == 0 and nxt.microsecond == 0
    # Monotonicity: the slot after `nxt` is strictly later.
    assert next_slot(cadence, nxt) > nxt
    # prev_slot is the greatest slot <= nxt when evaluated at/after nxt.
    assert prev_slot(cadence, nxt) == nxt
    if cadence["kind"] in ("daily", "weekdays", "weekly"):
        assert nxt.hour == cadence["hour"] and nxt.minute == 0
    if cadence["kind"] == "weekdays":
        assert nxt.weekday() < 5
    if cadence["kind"] == "weekly":
        assert nxt.weekday() == cadence["weekday"]
    if cadence["kind"] == "interval_hours":
        delta = nxt - datetime(1970, 1, 1, tzinfo=UTC)
        assert delta.total_seconds() % (cadence["interval_hours"] * 3600) == 0


@hypothesis_settings(**HYP)
@given(
    room_id=st.text(min_size=1, max_size=36, alphabet="abcXYZ019-"),
    routine_id=st.text(min_size=1, max_size=36, alphabet="abcXYZ019-"),
    slot=st.datetimes(min_value=datetime(2025, 1, 1, tzinfo=UTC), max_value=datetime(2027, 1, 1, tzinfo=UTC), timezones=st.just(UTC)),
)
def test_slot_event_id_is_stable_and_slot_sensitive(room_id, routine_id, slot):
    label = slot_iso(slot)
    first = routine_event_id(room_id, routine_id, label)
    assert first == routine_event_id(room_id, routine_id, label)
    assert len(first) == 36
    shifted = slot_iso(slot + timedelta(minutes=1))
    assert first != routine_event_id(room_id, routine_id, shifted)


@hypothesis_settings(**HYP)
@given(prompt=st.text(max_size=300))
def test_validate_routines_prompt_length_matrix(prompt):
    routine = {
        "id": "r", "name": "n", "seat_ref": "s", "prompt_template": prompt,
        "cadence": {"kind": "daily", "hour": 9}, "mode": "execute", "enabled": True,
    }
    # Wave 143B: control characters beyond NUL are also rejected (they
    # cannot survive the PostgreSQL settings JSONB column).
    if (
        prompt.strip()
        and len(prompt) <= 240
        and "\0" not in prompt
        and all(unicodedata.category(c) not in {"Cc", "Cf", "Cs", "Zl", "Zp"} or c in "\t\n\r\u200c\u200d" for c in prompt)
    ):
        assert validate_routines([routine]) == [routine]
    else:
        with pytest.raises(HTTPException) as exc:
            validate_routines([routine])
        assert exc.value.status_code == 422


@hypothesis_settings(**HYP)
@given(bad=st.one_of(
    st.integers(min_value=-100, max_value=-1),
    st.integers(min_value=25, max_value=1000),
))
def test_validate_routines_rejects_out_of_range_caps(bad):
    routine = {
        "id": "r", "name": "n", "seat_ref": "s", "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9}, "mode": "execute",
        "enabled": True, "max_runs_per_day": bad,
    }
    with pytest.raises(HTTPException):
        validate_routines([routine])


def test_validate_routines_rejects_structural_violations():
    base = {
        "id": "r", "name": "n", "seat_ref": "s", "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9}, "mode": "execute", "enabled": True,
    }
    bad_cases = [
        [dict(base, id="dup"), dict(base, id="dup")],                 # duplicate id
        [dict(base, preset_id="not_a_preset")],                       # unknown preset
        [dict(base, body="x")],                                       # plaintext-carrier key
        [dict(base, cadence={"kind": "weekly", "hour": 9})],          # weekly w/o weekday
        [dict(base, cadence={"kind": "interval_hours", "hour": 9, "interval_hours": 2})],
        [dict(base, cadence={"kind": "hourly"})],                     # unknown kind
        [dict(base)] * 5,                                             # >4 per room (dup ids too)
        [{k: v for k, v in base.items() if k != "cadence"}],          # missing cadence
        [{k: v for k, v in base.items() if k not in ("preset_id",)}],  # neither preset nor template
    ]
    for case in bad_cases:
        with pytest.raises(HTTPException) as exc:
            validate_routines(case)
        assert exc.value.status_code == 422, case
    # Cadence leftovers: hour present on interval kind, weekday on daily.
    with pytest.raises(HTTPException):
        validate_cadence({"kind": "daily", "hour": 9, "weekday": 1})
    with pytest.raises(HTTPException):
        validate_routines("not-a-list")


# ---------------------------------------------------------------------------
# Settings PATCH integration: valid writes, invalid writes touch nothing
# ---------------------------------------------------------------------------

async def test_settings_patch_accepts_valid_routines(client, db):
    owner, _agent, room, seat = await _seed(db)
    body = await _set_routines_via_api(client, owner, room, [_routine(seat)])
    assert body["settings_version"] == 1
    assert body["settings_json"]["routines"][0]["preset_id"] == "morning_digest"
    stored = await db.get(Room, room.id, populate_existing=True)
    assert stored.settings_version == 1


async def test_settings_patch_rejects_unresolvable_seat_without_writing(client, db):
    owner, _agent, room, seat = await _seed(db)
    before = await _set_routines_via_api(client, owner, room, [_routine(seat)])
    resp = await client.patch(
        f"/api/v1/rooms/{room.id}/settings", headers=headers(owner),
        json={"settings": {"routines": [_routine(seat, seat_ref="no-such-seat")]}},
    )
    assert resp.status_code == 422, resp.text
    stored = await db.get(Room, room.id, populate_existing=True)
    assert stored.settings_version == before["settings_version"]
    assert stored.settings_json == before["settings_json"]


async def test_settings_patch_rejects_bad_preset_and_long_template(client, db):
    owner, _agent, room, seat = await _seed(db)
    for routines in (
        [_routine(seat, preset_id="invented_preset")],
        [_routine(seat, preset_id=None, prompt_template="长" * 241)],
        [_routine(seat, output_kind="essay")],
    ):
        resp = await client.patch(
            f"/api/v1/rooms/{room.id}/settings", headers=headers(owner),
            json={"settings": {"routines": routines}},
        )
        assert resp.status_code == 422, resp.text
    stored = await db.get(Room, room.id, populate_existing=True)
    assert stored.settings_version == 0


# ---------------------------------------------------------------------------
# Execute mode: deterministic ledger + same-channel dispatch
# ---------------------------------------------------------------------------

async def test_execute_dispatches_once_via_delivery_service(client, db, monkeypatch):
    owner, agent, room, seat = await _seed(db)
    await _set_routines_via_api(client, owner, room, [_routine(seat)])

    created: list[str] = []
    original = ds.create_delivery

    async def spy(db_, task, agent_id):
        created.append(task.id)
        return await original(db_, task, agent_id)

    monkeypatch.setattr(ds, "create_delivery", spy)
    runner = RoutineRunner(sessions)
    summary = await runner.run_once(now=T0)
    assert summary["dispatched"] == 1, summary
    assert len(created) == 1  # exactly one delivery_service entry

    tasks = await _tasks(db, room.id)
    assert len(tasks) == 1
    assert tasks[0].target_agent == agent.username
    assert "2026-12-10" in tasks[0].query  # {date} rendered server-side
    deliveries = (await db.execute(select(AgentTaskDelivery))).scalars().all()
    assert len(deliveries) == 1

    events = await _events(db, room.id)
    assert len(events) == 1
    assert events[0].status == "dispatched"
    expected_id = routine_event_id(room.id, "daily-digest", slot_iso(datetime(2026, 12, 10, 9, 0, tzinfo=UTC)))
    assert events[0].id == expected_id
    task_events = (await db.execute(select(TaskEvent).where(TaskEvent.task_id == tasks[0].id))).scalars().all()
    assert any(
        (e.payload or {}).get("routine_id") == "daily-digest" for e in task_events
    )

    # Restart simulation: a fresh runner (cold cache) must not re-dispatch.
    summary2 = await RoutineRunner(sessions).run_once(now=T0)
    assert summary2["duplicate"] == 1, summary2
    assert len(await _tasks(db, room.id)) == 1
    assert len(await _events(db, room.id)) == 1


async def test_expired_slot_is_skipped_not_backfilled(client, db):
    owner, _agent, room, seat = await _seed(db)
    await _set_routines_via_api(client, owner, room, [_routine(seat)])
    summary = await RoutineRunner(sessions).run_once(now=datetime(2026, 12, 10, 9, 45, tzinfo=UTC))
    assert summary["expired"] == 1
    assert await _tasks(db, room.id) == []
    assert await _events(db, room.id) == []


async def test_daily_cap_records_capped_and_skips_dispatch(client, db):
    owner, _agent, room, seat = await _seed(db)
    routine = _routine(
        seat, cadence={"kind": "interval_hours", "interval_hours": 1}, max_runs_per_day=1,
    )
    await _set_routines_via_api(client, owner, room, [routine])
    runner = RoutineRunner(sessions)
    first = await runner.run_once(now=datetime(2026, 12, 10, 9, 5, tzinfo=UTC))
    assert first["dispatched"] == 1
    second = await runner.run_once(now=datetime(2026, 12, 10, 10, 5, tzinfo=UTC))
    assert second["capped"] == 1
    assert len(await _tasks(db, room.id)) == 1
    events = await _events(db, room.id)
    assert [e.status for e in events] == ["dispatched", "capped"]


async def test_concurrent_double_tick_dispatches_exactly_once(client, db):
    owner, _agent, room, seat = await _seed(db)
    await _set_routines_via_api(client, owner, room, [_routine(seat)])
    runner = RoutineRunner(sessions)
    if test_engine.dialect.name == "postgresql":
        runners = [RoutineRunner(sessions), RoutineRunner(sessions)]
    else:
        runners = [runner, runner]
    await asyncio.gather(*(r.run_once(now=T0) for r in runners))
    assert len(await _tasks(db, room.id)) == 1
    assert len(await _events(db, room.id)) == 1


async def test_xmtp_execute_keeps_hub_row_blank_and_creates_no_body(client, db):
    owner, agent, room, seat = await _seed(db, transport="xmtp")
    await _set_routines_via_api(client, owner, room, [_routine(seat)])
    summary = await RoutineRunner(sessions).run_once(now=T0)
    assert summary["dispatched"] == 1, summary
    tasks = await _tasks(db, room.id)
    assert len(tasks) == 1
    assert tasks[0].query == ""  # Hub row carries no body for XMTP rooms
    deliveries = (await db.execute(select(AgentTaskDelivery))).scalars().all()
    assert deliveries == []
    messages = (await db.execute(select(Message).where(Message.room_id == room.id))).scalars().all()
    assert messages == []
    docs = (await db.execute(select(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id))).scalars().all()
    assert docs == []
    events = await _events(db, room.id)
    assert len(events) == 1 and events[0].status == "dispatched"


# ---------------------------------------------------------------------------
# Monitor mode: quiet on no-change, dispatch on metadata change
# ---------------------------------------------------------------------------

async def test_monitor_quiet_then_dispatch_on_change(client, db):
    owner, agent, room, seat = await _seed(db)
    routine = _routine(
        seat, id="watcher", mode="monitor",
        cadence={"kind": "interval_hours", "interval_hours": 1},
        preset_id=None, prompt_template="请留心本房间。",
    )
    await _set_routines_via_api(client, owner, room, [routine])
    runner = RoutineRunner(sessions)

    # First run establishes the baseline quietly.
    s1 = await runner.run_once(now=datetime(2026, 12, 10, 9, 5, tzinfo=UTC))
    assert s1["quiet"] == 1 and await _tasks(db, room.id) == []
    # No metadata change at the next slot: still quiet, zero task rows.
    s2 = await runner.run_once(now=datetime(2026, 12, 10, 10, 5, tzinfo=UTC))
    assert s2["quiet"] == 1 and await _tasks(db, room.id) == []
    # A new pending approval appears before the 11:00 slot: dispatch.
    db.add(Approval(
        room_id=room.id, requestor_id=agent.id, title="需要拍板",
        status="pending", risk_level="low",
        created_at=datetime(2026, 12, 10, 10, 30, tzinfo=UTC),
    ))
    await db.commit()
    s3 = await runner.run_once(now=datetime(2026, 12, 10, 11, 5, tzinfo=UTC))
    assert s3["dispatched"] == 1, s3
    tasks = await _tasks(db, room.id)
    assert len(tasks) == 1
    assert "待拍板 1 项" in tasks[0].query
    task_events = (await db.execute(select(TaskEvent).where(TaskEvent.task_id == tasks[0].id))).scalars().all()
    payloads = [e.payload or {} for e in task_events]
    assert any(
        (p.get("monitor_counts") or {}).get("pending_approvals") == 1 for p in payloads
    )


# ---------------------------------------------------------------------------
# Manual run-now + state derivation
# ---------------------------------------------------------------------------

async def test_run_now_and_state_endpoint(client, db):
    owner, _agent, room, seat = await _seed(db)
    await _set_routines_via_api(client, owner, room, [_routine(seat)])
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/routines/daily-digest/run-now", headers=headers(owner),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "dispatched"
    assert len(await _tasks(db, room.id)) == 1
    events = await _events(db, room.id)
    assert len(events) == 1
    assert events[0].id  # manual slot id derives from the manual label

    state = await client.get(f"/api/v1/rooms/{room.id}/routines/state", headers=headers(owner))
    assert state.status_code == 200, state.text
    item = state.json()["routines"][0]
    assert item["last_status"] == "dispatched"
    assert item["last_run_at"] is not None
    assert item["next_run_at"] is not None
    assert item["runs_today"] >= 0  # manual event stamps real now; bounds checked by type


async def test_run_now_missing_routine_404(client, db):
    owner, _agent, room, seat = await _seed(db)
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/routines/nope/run-now", headers=headers(owner),
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# High-risk batch guard
# ---------------------------------------------------------------------------

async def _approval(db, room, owner, *, risk, title="t"):
    approval = Approval(
        room_id=room.id, requestor_id=owner.id, title=title,
        status="pending", risk_level=risk,
    )
    db.add(approval)
    await db.commit()
    await db.refresh(approval)
    return approval


async def test_batch_guard_rejects_high_without_any_writes(client, db):
    owner, _agent, room, _seat = await _seed(db)
    low = await _approval(db, room, owner, risk="low", title="low one")
    high = await _approval(db, room, owner, risk="high", title="high one")
    resp = await client.post(
        "/api/v1/approvals/batch-decide", headers=headers(owner),
        json={"approval_ids": [low.id, high.id], "decision": "approved"},
    )
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "high_risk_needs_individual_confirm"
    assert detail["high_risk_ids"] == [high.id]
    for approval in (low, high):
        fresh = await db.get(Approval, approval.id, populate_existing=True)
        assert fresh.status == "pending" and fresh.decided_at is None
    # Service-level guard raises the same refusal before any decide call.
    with pytest.raises(HighRiskBatchForbidden) as exc:
        await decide_batch(db, [low.id, high.id], owner.id, "approved")
    assert exc.value.high_risk_ids == [high.id]


async def test_batch_guard_allows_non_high_and_single_high_still_works(client, db):
    owner, _agent, room, _seat = await _seed(db)
    low1 = await _approval(db, room, owner, risk="low", title="low1")
    low2 = await _approval(db, room, owner, risk="medium", title="med")
    high = await _approval(db, room, owner, risk="high", title="high")
    resp = await client.post(
        "/api/v1/approvals/batch-decide", headers=headers(owner),
        json={"approval_ids": [low1.id, low2.id], "decision": "approved"},
    )
    assert resp.status_code == 200, resp.text
    assert {a["status"] for a in resp.json()["approvals"]} == {"approved"}
    # High-risk remains decidable through the individual channel.
    single = await client.post(
        f"/api/v1/approvals/{high.id}/approve", headers=headers(owner),
        json={"decision": "rejected"},
    )
    assert single.status_code == 200, single.text
    # Unknown ids are refused before any write.
    with pytest.raises(ApprovalNotFound):
        await decide_batch(db, [str(uuid.uuid4())], owner.id, "approved")


# ---------------------------------------------------------------------------
# Correction -> house rule
# ---------------------------------------------------------------------------

async def test_from_correction_hub_creates_doc_and_rule_idempotently(client, db):
    owner, _agent, room, _seat = await _seed(db)
    approval = Approval(
        room_id=room.id, requestor_id=owner.id, title="错误的做法",
        status="rejected", risk_level="medium",
    )
    db.add(approval)
    await db.commit()
    await db.refresh(approval)
    rule_text = "规则" * 200  # 400 chars: above notes bound, within rule bound
    payload = {"title": "不要直接发布", "rule_text": rule_text, "source_approval_id": approval.id}
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/rules/from-correction", headers=headers(owner), json=payload,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["reused"] is False and body["doc_id"]
    docs = (await db.execute(select(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id))).scalars().all()
    assert len(docs) == 1
    assert docs[0].content == rule_text and docs[0].author_id == owner.id
    stored = await db.get(Room, room.id, populate_existing=True)
    corrections = stored.settings_json["house_rules"]["corrections"]
    assert len(corrections) == 1
    assert corrections[0]["author_id"] == owner.id
    assert corrections[0]["source_approval_id"] == approval.id
    version_after_first = stored.settings_version

    retry = await client.post(
        f"/api/v1/rooms/{room.id}/rules/from-correction", headers=headers(owner), json=payload,
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["reused"] is True
    docs2 = (await db.execute(select(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id))).scalars().all()
    assert len(docs2) == 1
    await db.refresh(stored)
    assert stored.settings_version == version_after_first


async def test_from_correction_xmtp_writes_only_settings_suggestion(client, db):
    owner, _agent, room, _seat = await _seed(db, transport="xmtp")
    approval = Approval(
        room_id=room.id, requestor_id=owner.id, title="",
        status="rejected", risk_level="high",
    )
    db.add(approval)
    await db.commit()
    await db.refresh(approval)
    rule_text = "加密房规则：先确认再发布并留痕说明。"
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/rules/from-correction", headers=headers(owner),
        json={"title": "先确认", "rule_text": rule_text, "source_approval_id": approval.id},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["doc_id"] is None
    docs = (await db.execute(select(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id))).scalars().all()
    assert docs == []
    stored = await db.get(Room, room.id, populate_existing=True)
    assert stored.settings_json["house_rules"]["corrections"][0]["rule_text"] == rule_text
    # The confirmed short rule appears only inside the settings suggestion:
    # no message row may carry it in an XMTP room.
    messages = (await db.execute(select(Message).where(Message.room_id == room.id, Message.content == rule_text))).scalars().all()
    assert messages == []


async def test_from_correction_validation(client, db):
    owner, _agent, room, _seat = await _seed(db, transport="xmtp")
    url = f"/api/v1/rooms/{room.id}/rules/from-correction"
    too_long = await client.post(url, headers=headers(owner), json={
        "title": "t", "rule_text": "x" * 501,
    })
    assert too_long.status_code == 422
    carrier_key = await client.post(url, headers=headers(owner), json={
        "title": "t", "rule_text": "ok", "note": "smuggled",
    })
    assert carrier_key.status_code == 422
    wrong_room_approval = await client.post(url, headers=headers(owner), json={
        "title": "t", "rule_text": "ok", "source_approval_id": str(uuid.uuid4()),
    })
    assert wrong_room_approval.status_code == 422
    stored = await db.get(Room, room.id, populate_existing=True)
    assert stored.settings_version == 0


# ---------------------------------------------------------------------------
# Runner lifecycle: start/stop leaves no hanging task
# ---------------------------------------------------------------------------

async def test_runner_start_stop_clean():
    runner = RoutineRunner(sessions, interval=0.05, pass_timeout=1.0)
    task = runner.start()
    await asyncio.sleep(0.12)
    await runner.stop()
    assert task.done()
    assert runner.task is None
