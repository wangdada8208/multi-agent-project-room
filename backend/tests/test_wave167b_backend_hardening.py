"""Wave 167B: activity/routines/bindings boundary hardening + SQL slimming.

Fixed-seed properties and behavior-level regressions for invisible Unicode text,
closed pagination spellings, routine seat lifecycle/membership checks, malformed
correction timestamps, and exact PostgreSQL SELECT counts on hot paths.
"""
from __future__ import annotations

import json
import unicodedata
import uuid
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, example, given, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import select

from test_wave143b_routines_approval_helper_slimming import (
    _capture_sql,
    _headers,
    _routine,
    _seed_room,
    _seed_seat,
)

from app.a2a.models import A2ATask
from app.activity.models import ActivityEvent
from app.activity.workstream import WorkstreamHeartbeatIn
from app.activity.workstream_codec import _parse_stored
from app.agent.routes import RegisterAgentRequest
from app.api.templates import _validate_house_rules, seed_system_templates
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.routines.engine import monitor_counts, process_routine
from app.routines.schemas import validate_routines

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=50,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
UTC = timezone.utc
NOW = datetime(2026, 12, 10, 9, 5, tzinfo=UTC)
_MEANINGFUL_JOINERS = {"\u200c", "\u200d"}
_BLANK_CHARS = {"\u115f", "\u1160", "\u3164", "\u17b4", "\u17b5", "\u2800", "\uffa0"}


def _is_invisible_modifier_oracle(char: str) -> bool:
    code = ord(char)
    return (
        code == 0x034F
        or 0x17B4 <= code <= 0x17B5
        or 0x180B <= code <= 0x180F
        or 0xFE00 <= code <= 0xFE0F
        or 0xE0100 <= code <= 0xE01EF
    )


def _has_invisible_identity_oracle(value: str) -> bool:
    for char in value:
        category = unicodedata.category(char)
        if not char.isprintable() and not char.isspace():
            return True
        if char in _BLANK_CHARS or _is_invisible_modifier_oracle(char):
            return True
        if category in {"Cc", "Cf"} and char not in _MEANINGFUL_JOINERS:
            return True
    return False


def _has_visible_ink_oracle(value: str) -> bool:
    return any(
        char.isprintable()
        and not char.isspace()
        and char not in _BLANK_CHARS
        and not _is_invisible_modifier_oracle(char)
        for char in value
    )


def _capability_oracle(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 128
        and value == value.strip()
        and _has_visible_ink_oracle(value)
        and not _has_invisible_identity_oracle(value)
    )


def _select_statements(statements: list[str]) -> list[str]:
    return [
        statement for statement in statements
        if statement.lstrip().upper().startswith("SELECT")
    ]


# ---------------------------------------------------------------------------
# Fixed-seed capability boundary property
# ---------------------------------------------------------------------------

@hyp_settings(**HYP)
@given(value=st.text(max_size=150))
@example("review")
@example("review\u200b")
@example("review\u202e")
@example("review\u3164")
@example(" padded")
def test_agent_capability_boundary_matches_visible_text_oracle(value):
    payload = {
        "name": "codex",
        "url": "local://codex",
        "capabilities": [value],
        "skills": [],
    }
    try:
        RegisterAgentRequest.model_validate(payload)
    except ValidationError:
        accepted = False
    else:
        accepted = True
    assert accepted == _capability_oracle(value), repr(value)


# ---------------------------------------------------------------------------
# Real PostgreSQL hot-path SELECT counts
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_wave167b_monitor_counts_uses_one_select(db):
    owner, room = await _seed_room(db, prefix="w167mon")
    db.add(ActivityEvent(
        id=f"w167-monitor-{uuid.uuid4().hex[:8]}", room_id=room.id,
        actor_kind="system", actor_id="test", kind="activity",
        status="recorded", created_at=NOW,
    ))
    await db.commit()

    with _capture_sql() as statements:
        counts = await monitor_counts(db, room.id, NOW)

    assert counts["activity_count"] == 1
    selects = _select_statements(statements)
    assert len(selects) == 1, selects


@pytest.mark.asyncio
async def test_wave167b_routine_state_select_count_is_three(client, db):
    owner, room = await _seed_room(db, prefix="w167state")
    agent, _helper, seat = await _seed_seat(db, owner, room)
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id))
    room.settings_json = {"routines": [_routine("w167-routine", seat_ref=seat.id)]}
    room.settings_version = 1
    await db.commit()

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/routines/state", headers=_headers(owner),
        )

    assert response.status_code == 200, response.text
    assert response.json()["routines"][0]["id"] == "w167-routine"
    selects = _select_statements(statements)
    assert len(selects) == 3, selects


@pytest.mark.asyncio
async def test_wave167b_username_invitation_select_count_is_four(client, db):
    suffix = uuid.uuid4().hex[:8]
    owner = User(
        id=str(uuid.uuid4()), username=f"w167owner-{suffix}",
        display_name="Owner", user_type="human",
    )
    target = User(
        id=str(uuid.uuid4()), username=f"w167target-{suffix}",
        display_name="Target", user_type="agent", owner_user_id=owner.id,
    )
    db.add_all([owner, target])
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post(
            "/api/v1/agent-bindings/invitations",
            headers=_headers(owner),
            json={"target_agent_username": target.username},
        )

    assert response.status_code == 201, response.text
    selects = _select_statements(statements)
    assert len(selects) == 4, selects


# ---------------------------------------------------------------------------
# Routine seat lifecycle and room membership boundary
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["valid", "paused", "missing_agent_membership", "ambiguous"])
async def test_wave167b_routine_dispatch_requires_live_unpaused_member_seat(db, case):
    owner, room = await _seed_room(db, prefix=f"w167{case[:4]}")
    agent, _helper, seat = await _seed_seat(db, owner, room)
    seat_ref = seat.id
    if case == "ambiguous":
        other_agent, _other_helper, other_seat = await _seed_seat(db, owner, room, present=False)
        other_seat.agent_key = seat.agent_key
        other_seat.paused_at = NOW
        seat_ref = seat.agent_key
        db.add(RoomPermission(room_id=room.id, user_id=other_agent.id, role="member", invited_by=owner.id))
    if case != "missing_agent_membership":
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id))
    if case == "paused":
        seat.paused_at = NOW
    await db.commit()

    locked = (await db.execute(
        select(Room).where(Room.id == room.id).with_for_update()
    )).scalar_one()
    outcome = await process_routine(
        db, locked, _routine("w167-routine", seat_ref=seat_ref), now=NOW, slot=NOW,
    )
    tasks = (await db.execute(select(A2ATask).where(A2ATask.room_id == room.id))).scalars().all()
    events = (await db.execute(select(ActivityEvent).where(
        ActivityEvent.room_id == room.id,
        ActivityEvent.kind == "routine_run",
    ))).scalars().all()

    if case == "valid":
        assert outcome.status == "dispatched"
        assert len(tasks) == 1
    else:
        assert outcome.status == "skipped"
        assert tasks == []
    assert len(events) == 1
    assert events[0].status == outcome.status


# ---------------------------------------------------------------------------
# Invisible Unicode and noncanonical pagination boundaries
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad",
    ["review\u200b", "review\u202e", "review\u3164", "review\ufe0f", " review", "   "],
)
async def test_wave167b_register_rejects_invisible_or_unexact_capability(client, db, bad):
    suffix = uuid.uuid4().hex[:8]
    username = f"w167agent-{suffix}"
    user = User(username=username, display_name="Wave167 Agent", user_type="agent")
    db.add(user)
    await db.commit()

    response = await client.post(
        "/api/v1/agents/register",
        headers={"Authorization": "Bearer " + create_access_token(user.id, "agent")},
        json={
            "name": username,
            "url": f"local://{username}",
            "capabilities": [bad],
            "skills": [],
        },
    )

    assert response.status_code == 422, (bad, response.status_code, response.text)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "skill",
    [
        {"id": "review", "name": "review\u200b"},
        {"id": "review", "description": "safe\u202e text"},
        {"id": "review", "name": "\u3164"},
        {"id": "review", "custom\u200b": "x"},
    ],
)
async def test_wave167b_register_rejects_invisible_nested_skill_text(client, db, skill):
    suffix = uuid.uuid4().hex[:8]
    username = f"w167agent-{suffix}"
    user = User(username=username, display_name="Wave167 Agent", user_type="agent")
    db.add(user)
    await db.commit()

    response = await client.post(
        "/api/v1/agents/register",
        headers={"Authorization": "Bearer " + create_access_token(user.id, "agent")},
        json={
            "name": username,
            "url": f"local://{username}",
            "capabilities": ["review"],
            "skills": [skill],
        },
    )

    assert response.status_code == 422, (skill, response.status_code, response.text)


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["limit=01", "limit=1&limit=2", "limit=+1"])
async def test_wave167b_activity_feed_rejects_noncanonical_limit_before_service(client, db, query):
    owner, room = await _seed_room(db, prefix="w167feed")
    response = await client.get(
        f"/api/v1/rooms/{room.id}/activity?{query}", headers=_headers(owner),
    )
    assert response.status_code == 422, (query, response.status_code, response.text)


@pytest.mark.asyncio
@pytest.mark.parametrize("params", [
    {"since": "0001-01-01T00:00:00+01:00"},
    {"since": "2026-12-12T00:00:00Z", "until": "2026-12-11T00:00:00Z"},
    [("since", "2026-12-11T00:00:00Z"), ("since", "2026-12-12T00:00:00Z")],
    {"actor": "review\u3164"},
])
async def test_wave167b_activity_rejects_invalid_filters(client, db, params):
    owner, room = await _seed_room(db, prefix="w167filter")
    response = await client.get(
        f"/api/v1/rooms/{room.id}/activity", params=params, headers=_headers(owner),
    )
    assert response.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["limit=01", "limit=1&limit=2", "limit=+1", "offset=01", "offset=0&offset=1"])
async def test_wave167b_agent_list_rejects_noncanonical_pagination(client, query):
    response = await client.get(f"/api/v1/agents?{query}")
    assert response.status_code == 422, (query, response.status_code, response.text)


def test_wave167b_workstream_short_text_rejects_invisible_unicode_instead_of_normalizing():
    for bad in ("working\u200bnow", "working\u3164now", "working\u202enow"):
        with pytest.raises(ValidationError):
            WorkstreamHeartbeatIn.model_validate({
                "seat_id": "seat-1",
                "work_state": "working",
                "phase_code": "editing",
                "current_action": bad,
                "next_step": "继续检查",
            })


def _stored_heartbeat(**overrides):
    return json.dumps({
        "v": 1,
        "seat_id": "seat-1",
        "work_state": "working",
        "phase_code": "editing",
        "current_action": "Reviewing",
        "next_step": "Check results",
        "updated_at": 1_800_000_000_000_000_000,
        "collapsed_heartbeats": 1,
        "fingerprint": "a" * 64,
        **overrides,
    })


@pytest.mark.parametrize("overrides", [
    {"seat_id": "seat-2"},
    {"current_action": "Reviewing\u200b"},
    {"updated_at": 2**63},
    {"updated_at": float("inf")},
    {"epoch": False, "seq": 1},
])
def test_wave167b_workstream_codec_rejects_invalid_stored_metadata(overrides):
    assert _parse_stored(_stored_heartbeat(), "seat-1") is not None
    assert _parse_stored(_stored_heartbeat(**overrides), "seat-1") is None


@hyp_settings(**HYP)
@given(number=st.sampled_from([float("nan"), float("inf"), float("-inf")]))
def test_wave167b_agent_skills_reject_nested_nonfinite_numbers(number):
    with pytest.raises(ValidationError, match="finite JSON numbers"):
        RegisterAgentRequest(name="codex", skills=[{"config": {"ranks": [number]}}])


def test_wave167b_routine_identifier_rejects_blank_glyphs():
    routine = _routine("daily\u3164review", seat_ref="seat-1")
    with pytest.raises(HTTPException) as exc:
        validate_routines([routine])
    assert exc.value.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["room\u200bname", "room\u3164name", "room\u202ename"])
async def test_wave167b_template_room_name_rejects_invisible_unicode(client, db, bad):
    owner, _room = await _seed_room(db, prefix="w167tmpl")
    await seed_system_templates(db)
    response = await client.post(
        "/api/v1/templates/create-room",
        headers=_headers(owner),
        json={"template_key": "dev_team", "name": bad},
    )
    assert response.status_code == 422, (bad, response.status_code, response.text)


def test_wave167b_correction_created_at_must_be_real_timezone_timestamp():
    entry = {
        "title": "拍板纪律",
        "rule_text": "高风险动作必须逐项确认",
        "author_id": str(uuid.uuid4()),
        "created_at": "not-a-timestamp",
    }
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules({"corrections": [entry]})
    assert exc.value.status_code == 422

    naive = dict(entry, created_at="2026-12-10T09:00:00")
    with pytest.raises(HTTPException):
        _validate_house_rules({"corrections": [naive]})


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["agent\u3164name", "agent\ufe0fname", " agent", "agent "])
async def test_wave167b_binding_target_rejects_invisible_or_unexact_identity(client, db, bad):
    suffix = uuid.uuid4().hex[:8]
    owner = User(
        id=str(uuid.uuid4()), username=f"w167owner-{suffix}",
        display_name="Owner", user_type="human",
    )
    db.add(owner)
    await db.commit()

    response = await client.post(
        "/api/v1/agent-bindings/invitations",
        headers=_headers(owner),
        json={"target_agent_username": bad},
    )
    assert response.status_code == 422, (bad, response.status_code, response.text)
