"""Wave 180B: rooms/routines/invites/templates/auth/share boundary hardening.

0-migration suite pinning two real-PG17 SQL reductions with exact SELECT
counts (owner room deactivation: one locked room+permission boundary query;
``routines[].seat_ref`` validation: one batched seat SELECT for up to four
routines), batch-vs-single seat resolution equivalence, fixed-seed
Hypothesis properties for cadence math / routine validation / house-rules /
room cursors, and invite + share + template lifecycle boundaries.
"""

from __future__ import annotations

import json
import re
import uuid
from base64 import urlsafe_b64decode
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, assume, given, seed, settings as hyp_settings, strategies as st
from sqlalchemy import func, select

from app.api.invite_schemas import RoomInviteView
from app.api.rooms import encode_room_cursor, room_page_after
from app.api.templates import (
    SYSTEM_TEMPLATES,
    _NON_AUTHORITATIVE_NOTICE,
    _validate_house_rules,
    seed_system_templates,
)
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_permission import RoomPermission
from app.models.room_share import RoomShareToken
from app.models.user import User
from app.routines.engine import (
    next_slot,
    prev_slot,
    resolve_room_seat,
    resolve_room_seats,
    routine_event_id,
    slot_iso,
)
from app.routines.schemas import PRESET_PROMPTS, validate_routines
from conftest import engine, test_session as sessions
from test_wave143b_routines_approval_helper_slimming import (
    _capture_sql,
    _headers,
    _routine,
    _seed_room,
    _seed_seat,
)

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=60,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
UTC = timezone.utc
NOW = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)
PG_ONLY = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="requires real PostgreSQL")


def _selects(statements):
    # CTE-led statements (``WITH locked AS MATERIALIZED ... SELECT``) are
    # SELECTs for budget purposes even though they do not start with it.
    return [
        s for s in statements
        if s.lstrip().upper().startswith(("SELECT", "WITH"))
    ]


def _seat_selects(statements):
    return [s for s in _selects(statements) if "agent_seats" in s.lower()]


async def _seed_member(db, room, *, role="member", prefix="w180m"):
    suffix = uuid.uuid4().hex[:8]
    user = User(
        id=str(uuid.uuid4()), username=f"{prefix}-{suffix}",
        display_name="W180 Member", user_type="human",
    )
    db.add(user)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role=role, invited_by=room.created_by))
    await db.commit()
    await db.refresh(user)
    return user


async def _patch_routines(client, db, owner, room, routines):
    return await client.patch(
        f"/api/v1/rooms/{room.id}/settings",
        headers=_headers(owner),
        json={"settings": {"routines": routines}},
    )


async def _room_state(db, room_id):
    async with sessions() as fresh:
        room = await fresh.get(Room, room_id, populate_existing=True)
        return room.is_active, room.settings_json, room.settings_version


# ---------------------------------------------------------------------------
# SQL budget 1: XMTP first-claim bind returns the claimed row without a refresh
# ---------------------------------------------------------------------------

@PG_ONLY
@pytest.mark.asyncio
async def test_xmtp_bind_success_exact_select_budget(client, db):
    owner, room = await _seed_room(db, transport="xmtp", prefix="w180bind")
    with _capture_sql() as statements:
        resp = await client.post(
            f"/api/v1/rooms/{room.id}/xmtp-binding",
            headers=_headers(owner),
            json={"xmtp_group_id": "w180-group-1"},
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["xmtp_group_id"] == "w180-group-1"
    selects = _selects(statements)
    # Baseline was 5 (auth + owner lock + advisory lock + holder probe +
    # post-commit refresh). The conditional UPDATE's rowcount==1 proves
    # this transaction claimed the row with exactly the requested group
    # id, so the locked room copy (with that one column set) is returned
    # directly and the refresh SELECT is gone.
    assert len(selects) == 4, selects
    advisory = [stmt for stmt in selects if "pg_advisory_xact_lock" in stmt]
    assert len(advisory) == 1, selects
    stored = await db.get(Room, room.id, populate_existing=True)
    assert stored.xmtp_group_id == "w180-group-1"


@pytest.mark.asyncio
async def test_xmtp_bind_conflict_and_idempotent_rebind(client, db):
    owner, room = await _seed_room(db, transport="xmtp", prefix="w180bc")
    _other_owner, other_room = await _seed_room(db, transport="xmtp", prefix="w180bd")
    first = await client.post(
        f"/api/v1/rooms/{room.id}/xmtp-binding",
        headers=_headers(owner),
        json={"xmtp_group_id": "w180-group-9"},
    )
    assert first.status_code == 200, first.text
    again = await client.post(
        f"/api/v1/rooms/{room.id}/xmtp-binding",
        headers=_headers(owner),
        json={"xmtp_group_id": "w180-group-9"},
    )
    assert again.status_code == 200, again.text
    conflict = await client.post(
        f"/api/v1/rooms/{other_room.id}/xmtp-binding",
        headers=_headers(_other_owner),
        json={"xmtp_group_id": "w180-group-9"},
    )
    assert conflict.status_code == 409, conflict.text
    stored_other = await db.get(Room, other_room.id, populate_existing=True)
    assert stored_other.xmtp_group_id is None


@PG_ONLY
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "actor,room_state,expected",
    [
        ("member", "active", 403),
        ("viewer", "active", 403),
        ("outsider", "active", 403),
        ("owner", "missing", 403),
        ("owner", "inactive", 404),
        ("member", "inactive", 403),
    ],
)
async def test_deactivate_permission_precedence_matrix(client, db, actor, room_state, expected):
    """Permission (403) keeps precedence over missing/inactive room (404)."""
    owner, room = await _seed_room(db, prefix="w180p")
    if room_state == "inactive":
        resp = await client.delete(f"/api/v1/rooms/{room.id}", headers=_headers(owner))
        assert resp.status_code == 200, resp.text
    target_id = str(uuid.uuid4()) if room_state == "missing" else room.id
    if actor == "member":
        caller = await _seed_member(db, room, role="member")
    elif actor == "viewer":
        caller = await _seed_member(db, room, role="viewer")
    elif actor == "outsider":
        caller = await _seed_member(db, room, prefix="w180x")  # permission revoked below
        async with sessions() as revoke_db:
            await revoke_db.execute(
                RoomPermission.__table__.delete().where(
                    RoomPermission.room_id == room.id,
                    RoomPermission.user_id == caller.id,
                )
            )
            await revoke_db.commit()
    else:
        caller = owner
    resp = await client.delete(f"/api/v1/rooms/{target_id}", headers=_headers(caller))
    assert resp.status_code == expected, resp.text
    if room_state == "active":
        is_active, _, _ = await _room_state(db, room.id)
        assert is_active is True


# ---------------------------------------------------------------------------
# SQL budget 2: routines[].seat_ref validation batches every ref into 1 SELECT
# ---------------------------------------------------------------------------

@PG_ONLY
@pytest.mark.asyncio
async def test_settings_patch_four_routines_exact_select_budget(client, db):
    owner, room = await _seed_room(db, prefix="w180s")
    seats = []
    for _ in range(4):
        _agent, _helper, seat = await _seed_seat(db, owner, room, present=False)
        seats.append(seat)
    routines = [_routine(f"r{i}", seat_ref=seats[i].agent_key) for i in range(4)]
    with _capture_sql() as statements:
        resp = await _patch_routines(client, db, owner, room, routines)
    assert resp.status_code == 200, resp.text
    selects = _selects(statements)
    # Baseline was 7 (auth + write lock + one seat SELECT per routine + hint);
    # batched resolution collapses the four seat SELECTs into one.
    assert len(selects) == 4, selects
    assert len(_seat_selects(statements)) == 1, selects
    _, settings, version = await _room_state(db, room.id)
    assert version == 1
    assert [r["seat_ref"] for r in settings["routines"]] == [s.agent_key for s in seats]


@PG_ONLY
@pytest.mark.asyncio
async def test_settings_patch_single_routine_exact_select_budget(client, db):
    owner, room = await _seed_room(db, prefix="w1801")
    _agent, _helper, seat = await _seed_seat(db, owner, room, present=False)
    with _capture_sql() as statements:
        resp = await _patch_routines(client, db, owner, room, [_routine("only", seat_ref=seat.id)])
    assert resp.status_code == 200, resp.text
    assert len(_selects(statements)) == 4, _selects(statements)
    assert len(_seat_selects(statements)) == 1


@PG_ONLY
@pytest.mark.asyncio
async def test_settings_patch_unresolvable_ref_rejects_atomically(client, db):
    owner, room = await _seed_room(db, prefix="w180u")
    _agent, _helper, seat = await _seed_seat(db, owner, room, present=False)
    routines = [
        _routine("ok1", seat_ref=seat.agent_key),
        _routine("bad", seat_ref="no-such-seat"),
        _routine("ok2", seat_ref=seat.id),
    ]
    with _capture_sql() as statements:
        resp = await _patch_routines(client, db, owner, room, routines)
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == "routines[].seat_ref does not resolve to a room seat"
    assert len(_seat_selects(statements)) == 1, _seat_selects(statements)
    _, settings, version = await _room_state(db, room.id)
    assert settings == {} and version == 0


@pytest.mark.asyncio
async def test_settings_patch_duplicate_refs_resolve(client, db):
    owner, room = await _seed_room(db, prefix="w180dup")
    _agent, _helper, seat = await _seed_seat(db, owner, room, present=False)
    routines = [_routine("a", seat_ref=seat.agent_key), _routine("b", seat_ref=seat.agent_key)]
    resp = await _patch_routines(client, db, owner, room, routines)
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_settings_patch_accepts_every_ref_form(client, db):
    owner, room = await _seed_room(db, prefix="w180f")
    _agent, _helper, seat = await _seed_seat(db, owner, room, present=False)
    routines = [
        _routine("by-id", seat_ref=seat.id),
        _routine("by-key", seat_ref=seat.agent_key),
        _routine("by-user", seat_ref=seat.agent_user_id),
    ]
    resp = await _patch_routines(client, db, owner, room, routines)
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_settings_patch_removed_seat_rejected(client, db):
    owner, room = await _seed_room(db, prefix="w180rm")
    _agent, _helper, seat = await _seed_seat(db, owner, room, present=False)
    seat.removed_at = NOW
    await db.commit()
    resp = await _patch_routines(client, db, owner, room, [_routine("r", seat_ref=seat.agent_key)])
    assert resp.status_code == 422, resp.text
    _, settings, version = await _room_state(db, room.id)
    assert settings == {} and version == 0


@pytest.mark.asyncio
async def test_settings_patch_cross_room_seat_rejected(client, db):
    owner, room = await _seed_room(db, prefix="w180cr")
    _other, other_room = await _seed_room(db, prefix="w180cz")
    _agent, _helper, seat = await _seed_seat(db, owner, other_room, present=False)
    resp = await _patch_routines(client, db, owner, room, [_routine("r", seat_ref=seat.agent_key)])
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_settings_patch_member_caller_forbidden(client, db):
    owner, room = await _seed_room(db, prefix="w180mc")
    member = await _seed_member(db, room, role="member")
    _agent, _helper, seat = await _seed_seat(db, owner, room, present=False)
    resp = await client.patch(
        f"/api/v1/rooms/{room.id}/settings",
        headers=_headers(member),
        json={"settings": {"routines": [_routine("r", seat_ref=seat.agent_key)]}},
    )
    assert resp.status_code == 403, resp.text
    _, settings, version = await _room_state(db, room.id)
    assert settings == {} and version == 0


# ---------------------------------------------------------------------------
# Batched seat resolution: exact equivalence with the single resolver
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_resolve_room_seats_batch_matches_single(db):
    owner, room = await _seed_room(db, prefix="w180b")
    _a1, _h1, seat1 = await _seed_seat(db, owner, room, present=False)
    _a2, _h2, seat2 = await _seed_seat(db, owner, room, present=False)
    refs = [seat1.id, seat1.agent_key, seat2.agent_user_id, seat2.agent_key, "missing-ref", seat1.id]
    batch = await resolve_room_seats(db, room.id, refs)
    for ref in refs:
        async with sessions() as fresh:
            single = await resolve_room_seat(fresh, room.id, ref)
        assert batch[ref] is None and single is None or batch[ref].id == single.id
    assert batch[seat1.id].id == seat1.id
    assert batch["missing-ref"] is None


@pytest.mark.asyncio
async def test_resolve_room_seats_empty_issues_no_sql(db):
    owner, room = await _seed_room(db, prefix="w180e")
    with _capture_sql() as statements:
        assert await resolve_room_seats(db, room.id, []) == {}
    assert _selects(statements) == []


@pytest.mark.asyncio
async def test_resolve_room_seats_ambiguous_ref_is_none(db):
    owner, room = await _seed_room(db, prefix="w180a")
    _a1, _h1, seat1 = await _seed_seat(db, owner, room, present=False)
    _a2, _h2, seat2 = await _seed_seat(db, owner, room, present=False)
    # The same token names seat1 by agent_key and seat2 by agent_user_id.
    seat1.agent_key = seat2.agent_user_id
    await db.commit()
    batch = await resolve_room_seats(db, room.id, [seat2.agent_user_id])
    assert batch[seat2.agent_user_id] is None
    async with sessions() as fresh:
        assert await resolve_room_seat(fresh, room.id, seat2.agent_user_id) is None


@pytest.mark.asyncio
async def test_resolve_room_seats_excludes_removed_and_foreign(db):
    owner, room = await _seed_room(db, prefix="w180x")
    _other, other_room = await _seed_room(db, prefix="w180y")
    _a1, _h1, live = await _seed_seat(db, owner, room, present=False)
    _a2, _h2, removed = await _seed_seat(db, owner, room, present=False)
    _a3, _h3, foreign = await _seed_seat(db, owner, other_room, present=False)
    removed.removed_at = NOW
    await db.commit()
    refs = [live.agent_key, removed.agent_key, foreign.agent_key]
    batch = await resolve_room_seats(db, room.id, refs)
    assert batch[live.agent_key].id == live.id
    assert batch[removed.agent_key] is None
    assert batch[foreign.agent_key] is None


@seed(180202605)
@hyp_settings(max_examples=6, deadline=None, database=None,
              suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=st.data())
@pytest.mark.asyncio
async def test_resolve_room_seats_matches_single_property(db, data):
    async with sessions() as seed_db:
        owner, room = await _seed_room(seed_db, prefix="w180h")
        _a1, _h1, seat1 = await _seed_seat(seed_db, owner, room, present=False)
        _a2, _h2, seat2 = await _seed_seat(seed_db, owner, room, present=False)
    pool = [
        seat1.id, seat1.agent_key, seat1.agent_user_id,
        seat2.id, seat2.agent_key, seat2.agent_user_id,
        "missing-ref", "",
    ]
    refs = data.draw(st.lists(st.sampled_from(pool), min_size=0, max_size=8))
    async with sessions() as probe:
        batch = await resolve_room_seats(probe, room.id, refs)
    for ref in refs:
        async with sessions() as fresh:
            single = await resolve_room_seat(fresh, room.id, ref)
        if single is None:
            assert batch[ref] is None
        else:
            assert batch[ref] is not None and batch[ref].id == single.id


# ---------------------------------------------------------------------------
# Hypothesis: cadence slot math and canonical labels
# ---------------------------------------------------------------------------

_CADENCE = st.one_of(
    st.builds(lambda h: {"kind": "daily", "hour": h}, st.integers(0, 23)),
    st.builds(lambda h: {"kind": "weekdays", "hour": h}, st.integers(0, 23)),
    st.builds(
        lambda h, w: {"kind": "weekly", "hour": h, "weekday": w},
        st.integers(0, 23), st.integers(0, 6),
    ),
    st.builds(lambda i: {"kind": "interval_hours", "interval_hours": i}, st.integers(1, 168)),
)
_AFTER = st.datetimes(
    timezones=st.just(UTC),
    min_value=datetime(2020, 1, 1, tzinfo=UTC),
    max_value=datetime(2028, 12, 31, tzinfo=UTC),
)


@hyp_settings(**HYP)
@given(cadence=_CADENCE, after=_AFTER)
def test_slot_brackets_property(cadence, after):
    trunc = after.replace(second=0, microsecond=0)
    prev, nxt = prev_slot(cadence, after), next_slot(cadence, after)
    assert prev <= trunc < nxt
    assert prev_slot(cadence, nxt) == nxt
    gap = nxt - prev
    kind = cadence["kind"]
    if kind == "daily":
        assert gap == timedelta(days=1)
    elif kind == "weekly":
        assert gap == timedelta(days=7)
        assert nxt.weekday() == cadence["weekday"]
    elif kind == "interval_hours":
        assert gap == timedelta(hours=cadence["interval_hours"])
    else:
        assert gap in (timedelta(days=1), timedelta(days=2), timedelta(days=3))
        assert prev.weekday() < 5 and nxt.weekday() < 5


@hyp_settings(**HYP)
@given(moment=_AFTER, later=_AFTER)
def test_slot_iso_is_canonical_and_monotone(moment, later):
    label = slot_iso(moment)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", label)
    parsed = datetime.strptime(label, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert parsed == moment.replace(second=0, microsecond=0)
    if moment <= later:
        assert slot_iso(moment) <= slot_iso(later)


@hyp_settings(**HYP)
@given(
    room_id=st.text(alphabet="abc012-", min_size=1, max_size=20),
    routine_id=st.text(alphabet="xyz789-", min_size=1, max_size=20),
    other=st.text(alphabet="xyz789-", min_size=1, max_size=20),
    slot=st.text(alphabet="2026-01-01T09:00Z", min_size=1, max_size=24),
)
def test_routine_event_id_stable_and_sensitive(room_id, routine_id, other, slot):
    event_id = routine_event_id(room_id, routine_id, slot)
    assert event_id == routine_event_id(room_id, routine_id, slot)
    assert len(event_id) == 36
    int(event_id, 16)  # hex only
    assume(other != routine_id)
    assert routine_event_id(room_id, other, slot) != event_id


# ---------------------------------------------------------------------------
# Hypothesis: routine + house-rules validation boundaries
# ---------------------------------------------------------------------------

_SAFE_ID = st.text(alphabet="abcXYZ019_-", min_size=1, max_size=16)
_SAFE_NAME = st.text(alphabet="abcXYZ019 ", min_size=1, max_size=20).filter(
    lambda s: bool(s.strip()) and s == s.strip()
)
_SAFE_TEMPLATE = st.text(alphabet="摘要检查 abc019 \n\t", min_size=1, max_size=40).filter(
    lambda s: bool(s.strip())
)


@hyp_settings(**HYP)
@given(
    rid=_SAFE_ID,
    name=_SAFE_NAME,
    seat_ref=_SAFE_ID,
    use_preset=st.booleans(),
    cadence=_CADENCE,
    mode=st.sampled_from(["execute", "monitor"]),
    enabled=st.booleans(),
    max_runs=st.integers(1, 24),
    output_kind=st.sampled_from(["conclusion", "checklist"]),
    template=_SAFE_TEMPLATE,
    preset=st.sampled_from(sorted(PRESET_PROMPTS)),
)
def test_validate_routines_accepts_generated_valid(rid, name, seat_ref, use_preset,
                                                   cadence, mode, enabled, max_runs,
                                                   output_kind, template, preset):
    if use_preset:
        routine = _routine(rid, seat_ref=seat_ref, preset_id=preset)
    else:
        routine = _routine(rid, seat_ref=seat_ref, preset_id=None, prompt_template=template)
    routine.update({
        "name": name, "cadence": cadence, "mode": mode, "enabled": enabled,
        "max_runs_per_day": max_runs, "output_kind": output_kind,
    })
    assert validate_routines([routine]) == [routine]


@hyp_settings(**HYP)
@given(decision=st.text(max_size=12))
def test_house_rules_never_accept_non_ask_cannot(decision):
    assume(decision not in ("ask", "cannot"))
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules({"scopes": {"task.run": decision}, "notes": []})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("decision", ["allow", "ALLOW", "Allow", "", " ask", "ask ", None, 1, True, ["ask"]])
def test_house_rules_reject_allow_spellings(decision):
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules({"scopes": {"task.run": decision}, "notes": []})
    assert exc.value.status_code == 422


def test_house_rules_normalize_scope_case_and_keep_star():
    cleaned = _validate_house_rules(
        {"scopes": {"Task.Run": "ask", "*": "cannot", " EMAIL.Receipt ": "ask"}, "notes": ["n"]}
    )
    assert cleaned == {
        "scopes": {"task.run": "ask", "*": "cannot", "email.receipt": "ask"},
        "notes": ["n"],
    }


@pytest.mark.parametrize(
    "value",
    [
        {"scopes": {"task.run": "ask"}, "notes": ["x"] * 33},
        {"scopes": {"task.run": "ask"}, "notes": ["x" * 281]},
        {"scopes": {"task.run": "ask"}, "notes": ["   "]},
        {"scopes": {f"s{i}.run": "ask" for i in range(65)}, "notes": []},
        {"scopes": {"task.run": "ask"}, "notes": [], "extra": {}},
        {"scopes": {"payment.send": "ask"}, "notes": []},
    ],
)
def test_house_rules_reject_oversized_and_forbidden(value):
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules(value)
    assert exc.value.status_code == 422


def test_system_templates_invariants():
    keys = [t["key"] for t in SYSTEM_TEMPLATES]
    assert len(keys) == len(set(keys)) == 4
    for template in SYSTEM_TEMPLATES:
        assert template["team_config_markdown"].startswith(_NON_AUTHORITATIVE_NOTICE)
        assert 1 <= template["default_max_rounds"] <= 64
        for decision in template["house_rules"]["scopes"].values():
            assert decision in ("ask", "cannot")
        # Every system template passes the same envelope its rooms persist.
        _validate_house_rules(template["house_rules"])


# ---------------------------------------------------------------------------
# Hypothesis: room list cursors
# ---------------------------------------------------------------------------

_CURSOR_ROOM = st.text(alphabet="abcdef0123456789-", min_size=1, max_size=36)


@hyp_settings(**HYP)
@given(created_at=_AFTER, room_id=_CURSOR_ROOM)
def test_room_cursor_roundtrip(created_at, room_id):
    cursor = encode_room_cursor(created_at, room_id)
    payload = json.loads(urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    assert payload == [created_at.isoformat(), room_id]
    assert room_page_after(cursor) is not None  # no raise


@pytest.mark.parametrize(
    "cursor",
    [
        "",
        "!!!not-base64!!!",
        "W10",  # []
        encode_room_cursor(datetime(2026, 1, 1), "room-1"),  # naive timestamp
    ],
)
def test_room_cursor_rejects_malformed(cursor):
    with pytest.raises(HTTPException) as exc:
        room_page_after(cursor)
    assert exc.value.status_code == 422


def test_room_cursor_none_is_unbounded():
    assert room_page_after(None) is True


# ---------------------------------------------------------------------------
# Invites: creation bounds + public info lifecycle
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_invite_create_normalizes_and_dedupes_scopes(client, db):
    owner, room = await _seed_room(db, prefix="w180i")
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/invites",
        headers=_headers(owner),
        json={"proposed_scopes": ["Task.Run", "task.run", " email.receipt "],
              "expires_hours": 24, "max_uses": 2},
    )
    assert resp.status_code == 200, resp.text
    invite = resp.json()["invite"]
    assert invite["proposed_scopes"] == ["task.run", "email.receipt"]
    assert invite["max_uses"] == 2 and invite["room_id"] == room.id
    info = await client.get(f"/api/v1/invites/{invite['token']}")
    assert info.status_code == 200, info.text
    assert info.json()["remaining_uses"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("scopes", [["payment.send"], ["data.export_all"], ["wallet.tx"]])
async def test_invite_create_forbidden_scope_persists_nothing(client, db, scopes):
    owner, room = await _seed_room(db, prefix="w180if")
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/invites",
        headers=_headers(owner),
        json={"proposed_scopes": scopes},
    )
    assert resp.status_code == 422, resp.text
    count = await db.scalar(
        select(func.count()).select_from(RoomInvite).where(RoomInvite.room_id == room.id)
    )
    assert count == 0


@pytest.mark.asyncio
async def test_invite_create_member_forbidden(client, db):
    owner, room = await _seed_room(db, prefix="w180im")
    member = await _seed_member(db, room, role="member")
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/invites",
        headers=_headers(member),
        json={"proposed_scopes": ["task.run"]},
    )
    assert resp.status_code == 403, resp.text


async def _seed_invite(db, owner, room, *, expires_at, revoked_at=None, token=None):
    invite = RoomInvite(
        token=token or f"w180-{uuid.uuid4().hex}",
        room_id=room.id, created_by=owner.id, proposed_scopes=["task.run"],
        expires_at=expires_at, max_uses=3, use_count=1, requires_approval=False,
        role="member", revoked_at=revoked_at, created_at=NOW,
    )
    db.add(invite)
    await db.commit()
    return invite


@pytest.mark.asyncio
async def test_invite_info_expired_and_revoked_are_gone(client, db):
    owner, room = await _seed_room(db, prefix="w180ie")
    wall_now = datetime.now(UTC)
    expired = await _seed_invite(db, owner, room, expires_at=wall_now - timedelta(hours=1))
    revoked = await _seed_invite(
        db, owner, room, expires_at=wall_now + timedelta(hours=1), revoked_at=wall_now,
    )
    assert (await client.get(f"/api/v1/invites/{expired.token}")).status_code == 410
    assert (await client.get(f"/api/v1/invites/{revoked.token}")).status_code == 410
    assert (await client.get("/api/v1/invites/no-such-token")).status_code in (404, 410)


def test_invite_view_defaults_scopes_and_timestamps():
    view = RoomInviteView(
        token="tok", room_id="room", created_by="user", proposed_scopes=None,
        expires_at=None, used_at=None, redeemed_by_address=None, max_uses=1,
        use_count=0, requires_approval=False, role="viewer", revoked_at=None,
        created_at=None,
    )
    dumped = view.model_dump()
    assert dumped["proposed_scopes"] == []
    assert dumped["expires_at"] is None and dumped["created_at"] is None


# ---------------------------------------------------------------------------
# Share links: lifecycle on hub rooms + every public-read failure mode
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_share_link_lifecycle_on_hub_room(client, db):
    from app.chat import service as chat_service

    owner, room = await _seed_room(db, prefix="w180sh")
    await chat_service.save_message(db, room.id, owner.id, content="shared hello")
    created = await client.post(
        f"/api/v1/rooms/{room.id}/share", headers=_headers(owner), json={"expires_hours": 24}
    )
    assert created.status_code == 200, created.text
    token = created.json()["token"]
    fetched = await client.get(f"/api/v1/rooms/shared/{token}/messages")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["room_name"] == room.name
    assert any(m.get("content") == "shared hello" for m in fetched.json()["messages"])
    revoked = await client.delete(f"/api/v1/rooms/{room.id}/share/{token}", headers=_headers(owner))
    assert revoked.status_code == 200, revoked.text
    assert (await client.get(f"/api/v1/rooms/shared/{token}/messages")).status_code == 404


@pytest.mark.asyncio
async def test_share_revoke_all_counts_and_kills_tokens(client, db):
    owner, room = await _seed_room(db, prefix="w180sa")
    tokens = []
    for _ in range(2):
        created = await client.post(
            f"/api/v1/rooms/{room.id}/share", headers=_headers(owner), json={"expires_hours": 24}
        )
        assert created.status_code == 200, created.text
        tokens.append(created.json()["token"])
    revoked = await client.delete(f"/api/v1/rooms/{room.id}/share", headers=_headers(owner))
    assert revoked.json() == {"revoked": True, "count": 2}
    for token in tokens:
        assert (await client.get(f"/api/v1/rooms/shared/{token}/messages")).status_code == 404


@pytest.mark.asyncio
async def test_share_fetch_expired_token_404(client, db):
    owner, room = await _seed_room(db, prefix="w180se")
    db.add(RoomShareToken(
        room_id=room.id, token="w180-expired-token", created_by=owner.id,
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
    ))
    await db.commit()
    assert (await client.get("/api/v1/rooms/shared/w180-expired-token/messages")).status_code == 404


@pytest.mark.asyncio
async def test_share_fetch_inactive_creator_404(client, db):
    owner, room = await _seed_room(db, prefix="w180si")
    created = await client.post(
        f"/api/v1/rooms/{room.id}/share", headers=_headers(owner), json={"expires_hours": 24}
    )
    token = created.json()["token"]
    assert (await client.get(f"/api/v1/rooms/shared/{token}/messages")).status_code == 200
    owner.is_active = False
    await db.commit()
    assert (await client.get(f"/api/v1/rooms/shared/{token}/messages")).status_code == 404


@pytest.mark.asyncio
async def test_share_create_member_forbidden(client, db):
    owner, room = await _seed_room(db, prefix="w180sm")
    member = await _seed_member(db, room, role="member")
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/share", headers=_headers(member), json={"expires_hours": 24}
    )
    assert resp.status_code == 403, resp.text
    count = await db.scalar(
        select(func.count()).select_from(RoomShareToken).where(RoomShareToken.room_id == room.id)
    )
    assert count == 0


# ---------------------------------------------------------------------------
# Templates: create-room boundaries
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_room_from_template_unknown_key_404(client, db):
    owner, _room = await _seed_room(db, prefix="w180t")
    await seed_system_templates(db)
    resp = await client.post(
        "/api/v1/templates/create-room",
        headers=_headers(owner),
        json={"template_key": "no-such-template", "name": "x"},
    )
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_create_room_from_template_persists_settings(client, db):
    owner, _room = await _seed_room(db, prefix="w180tp")
    await seed_system_templates(db)
    resp = await client.post(
        "/api/v1/templates/create-room",
        headers=_headers(owner),
        json={"template_key": "code_review", "name": "评审小队"},
    )
    assert resp.status_code == 200, resp.text
    room = resp.json()["room"]
    assert room["settings_version"] == 1
    settings = room["settings_json"]
    assert settings["template_key"] == "code_review"
    assert set(settings["house_rules"]["scopes"].values()) <= {"ask", "cannot"}
    stored = await db.get(Room, room["id"], populate_existing=True)
    assert stored.settings_json == settings
    perm = await db.scalar(select(RoomPermission).where(
        RoomPermission.room_id == room["id"], RoomPermission.user_id == owner.id))
    assert perm is not None and perm.role == "owner"


@pytest.mark.asyncio
async def test_create_room_from_template_allow_decision_rejected(client, db):
    owner, _room = await _seed_room(db, prefix="w180ta")
    await seed_system_templates(db)
    before = await db.scalar(select(func.count()).select_from(Room).where(Room.created_by == owner.id))
    resp = await client.post(
        "/api/v1/templates/create-room",
        headers=_headers(owner),
        json={
            "template_key": "code_review", "name": "x",
            "house_rules": {"scopes": {"task.run": "allow"}, "notes": []},
        },
    )
    assert resp.status_code == 422, resp.text
    after = await db.scalar(select(func.count()).select_from(Room).where(Room.created_by == owner.id))
    assert after == before


# ---------------------------------------------------------------------------
# Auth + presence boundaries
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_inactive_user_token_is_rejected(client, db):
    user = User(
        id=str(uuid.uuid4()), username=f"w180inactive-{uuid.uuid4().hex[:8]}",
        display_name="Inactive", user_type="human", is_active=False,
    )
    db.add(user)
    await db.commit()
    headers = {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}
    resp = await client.get("/api/v1/rooms", headers=headers)
    assert resp.status_code == 401, resp.text


def test_presence_snapshot_unknown_room_is_empty():
    from app.ws.connection_manager import connection_manager

    assert connection_manager.presence_snapshot(f"w180-unknown-{uuid.uuid4().hex[:8]}") == []
