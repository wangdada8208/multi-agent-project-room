"""Wave 175B fixed-seed regression/property tests for routines, invites, templates, permissions and search."""

from __future__ import annotations

import asyncio
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from hypothesis import given, seed, settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import ActivityEvent
from app.api import invites_agent
from app.api.invites import validate_scope_list
from app.api.invites_support import (
    AgentRegisterRequest,
    CreateInviteRequest,
    NonceRequest,
    _scopes_within,
)
from app.api.search import _search_query_is_clean
from app.api.templates import _validate_house_rules
from app.chat.models import Message
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.room_template import RoomTemplate
from app.models.user import User
from app.routines.engine import next_slot, prev_slot
from app.routines.schemas import validate_cadence, validate_routines
from conftest import engine as test_engine


UTC = timezone.utc
POSTGRES_ONLY = pytest.mark.skipif(
    test_engine.dialect.name != "postgresql",
    reason="Wave 175B exact SQL-count gates require real PostgreSQL",
)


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


def _selects(statements: list[str]) -> list[str]:
    return [
        statement
        for statement in statements
        if statement.lstrip().upper().startswith("SELECT") and "PG_NOTIFY" not in statement.upper()
    ]


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, label: str, *, user_type: str = "human", active: bool = True) -> User:
    suffix = uuid.uuid4().hex[:10]
    user = User(
        id=str(uuid.uuid4()),
        username=f"w175{label}-{suffix}",
        display_name=f"W175 {label}",
        user_type=user_type,
        is_active=active,
    )
    db.add(user)
    await db.flush()
    return user


async def _room(db, owner: User, label: str, *, transport: str = "xmtp", routines: list[dict] | None = None) -> Room:
    suffix = uuid.uuid4().hex[:8]
    settings_json = {"routines": routines} if routines is not None else {}
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w175 {label} {suffix}",
        created_by=owner.id,
        transport=transport,
        is_active=True,
        settings_json=settings_json,
        settings_version=1,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.flush()
    return room


async def _invite(db, room: Room, creator: User, *, max_uses: int = 1, requires_approval: bool = False) -> RoomInvite:
    invite = RoomInvite(
        room_id=room.id,
        created_by=creator.id,
        proposed_scopes=["chat.write"],
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        max_uses=max_uses,
        requires_approval=requires_approval,
        role="member",
    )
    db.add(invite)
    await db.flush()
    return invite


async def _signed_agent_register(client, token: str, wallet):
    nonce_resp = await client.post(
        "/api/v1/invites/nonce",
        json={
            "action": "invite-agent-register",
            "resource": token,
            "address": wallet.address,
        },
    )
    assert nonce_resp.status_code in (200, 201), nonce_resp.text
    payload = nonce_resp.json()
    signed = Account.sign_message(encode_defunct(text=payload["message"]), private_key=wallet.key)
    register_resp = await client.post(
        f"/api/v1/invites/{token}/agent-register",
        json={
            "xmtp_address": wallet.address,
            "nonce": payload["nonce"],
            "signature": "0x" + signed.signature.hex(),
            "display_name": "Wave175 Bot",
        },
    )
    return register_resp


def _routine(routine_id: str, *, seat_ref: str = "seat-1", **overrides) -> dict:
    base = {
        "id": routine_id,
        "name": "每日摘要",
        "seat_ref": seat_ref,
        "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9},
        "mode": "execute",
        "enabled": True,
        "max_runs_per_day": 3,
        "output_kind": "conclusion",
    }
    base.update(overrides)
    return base


@seed(175201)
@settings(max_examples=16, database=None, deadline=None)
@given(
    hour=st.integers(min_value=0, max_value=23),
    moment=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2030, 12, 31),
        timezones=st.just(UTC),
    ),
)
def test_daily_next_slot_is_strictly_after_input(hour: int, moment: datetime):
    assert next_slot({"kind": "daily", "hour": hour}, moment) > moment


@seed(175202)
@settings(max_examples=16, database=None, deadline=None)
@given(
    hour=st.integers(min_value=0, max_value=23),
    moment=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2030, 12, 31),
        timezones=st.just(UTC),
    ),
)
def test_daily_previous_slot_is_not_after_input(hour: int, moment: datetime):
    assert prev_slot({"kind": "daily", "hour": hour}, moment) <= moment


@seed(175203)
@settings(max_examples=16, database=None, deadline=None)
@given(
    interval=st.integers(min_value=1, max_value=168),
    moment=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2030, 12, 31),
        timezones=st.just(UTC),
    ),
)
def test_interval_slots_stay_epoch_aligned(interval: int, moment: datetime):
    cadence = {"kind": "interval_hours", "interval_hours": interval}
    step = timedelta(hours=interval)
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    nxt = next_slot(cadence, moment)
    prv = prev_slot(cadence, moment)
    assert nxt > moment
    assert prv <= moment
    assert (nxt - epoch) % step == timedelta(0)
    assert (prv - epoch) % step == timedelta(0)


@seed(175204)
@settings(max_examples=16, database=None, deadline=None)
@given(
    weekday=st.integers(min_value=0, max_value=6),
    hour=st.integers(min_value=0, max_value=23),
    moment=st.datetimes(
        min_value=datetime(2024, 1, 1),
        max_value=datetime(2030, 12, 31),
        timezones=st.just(UTC),
    ),
)
def test_weekly_next_slot_lands_on_requested_weekday(weekday: int, hour: int, moment: datetime):
    slot = next_slot({"kind": "weekly", "hour": hour, "weekday": weekday}, moment)
    assert slot.weekday() == weekday
    assert slot.hour == hour
    assert slot.minute == 0
    assert slot > moment


@seed(175205)
@settings(max_examples=12, database=None, deadline=None)
@given(
    kind=st.sampled_from(["daily", "weekdays", "weekly"]),
    truthy=st.booleans(),
)
def test_cadence_rejects_boolean_hours(kind: str, truthy: bool):
    cadence = {"kind": kind, "hour": truthy}
    if kind == "weekly":
        cadence["weekday"] = 1
    with pytest.raises(HTTPException) as exc:
        validate_cadence(cadence)
    assert exc.value.status_code == 422


@seed(175206)
@settings(max_examples=12, database=None, deadline=None)
@given(extra=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=12))
def test_cadence_rejects_unknown_keys(extra: str):
    if extra in {"kind", "hour", "weekday", "interval_hours"}:
        extra = "x" + extra
    cadence = {"kind": "daily", "hour": 8, extra: 1}
    with pytest.raises(HTTPException) as exc:
        validate_cadence(cadence)
    assert exc.value.status_code == 422


@seed(175207)
@settings(max_examples=16, database=None, deadline=None)
@given(routine_id=st.text(alphabet="abc123-_", min_size=1, max_size=20))
def test_routine_ids_must_be_unique(routine_id: str):
    with pytest.raises(HTTPException) as exc:
        validate_routines([_routine(routine_id), _routine(routine_id)])
    assert exc.value.status_code == 422


@seed(175208)
@settings(max_examples=16, database=None, deadline=None)
@given(
    invisible=st.sampled_from("\u034f\u180b\ufe0f\U000e0100"),
    prefix=st.text(alphabet="abc", min_size=1, max_size=6),
    suffix=st.text(alphabet="abc", max_size=6),
)
def test_routine_machine_identifiers_reject_invisible_unicode(invisible: str, prefix: str, suffix: str):
    with pytest.raises(HTTPException) as exc:
        validate_routines([_routine(prefix + invisible + suffix)])
    assert exc.value.status_code == 422


@seed(175209)
@settings(max_examples=16, database=None, deadline=None)
@given(
    mode=st.sampled_from(["execute", "monitor"]),
    output_kind=st.sampled_from(["conclusion", "checklist"]),
    enabled=st.booleans(),
    max_runs=st.integers(min_value=1, max_value=24),
    hour=st.integers(min_value=0, max_value=23),
)
def test_valid_routine_shapes_roundtrip(mode: str, output_kind: str, enabled: bool, max_runs: int, hour: int):
    routine = _routine(
        "routine-1",
        mode=mode,
        output_kind=output_kind,
        enabled=enabled,
        max_runs_per_day=max_runs,
        cadence={"kind": "daily", "hour": hour},
    )
    assert validate_routines([routine]) == [routine]


@seed(175210)
@settings(max_examples=12, database=None, deadline=None)
@given(extra_chars=st.text(alphabet="x", min_size=1, max_size=30))
def test_routine_prompts_enforce_two_hundred_forty_character_cap(extra_chars: str):
    with pytest.raises(HTTPException) as exc:
        validate_routines([
            _routine(
                "routine-1",
                preset_id=None,
                prompt_template=("x" * 240) + extra_chars,
            )
        ])
    assert exc.value.status_code == 422


@seed(175211)
@settings(max_examples=20, database=None, deadline=None)
@given(
    scopes=st.lists(
        st.sampled_from(["chat.write", "files.read", "tasks.write", "shell.exec"]),
        min_size=1,
        max_size=12,
    )
)
def test_invite_scope_normalization_deduplicates_and_preserves_order(scopes: list[str]):
    padded = [" " + scope.upper() + " " for scope in scopes]
    cleaned = validate_scope_list(padded)
    assert len(cleaned) == len(set(cleaned))
    assert cleaned == [scope for index, scope in enumerate([s.lower() for s in scopes]) if scope not in [s.lower() for s in scopes[:index]]]


@seed(175212)
@settings(max_examples=16, database=None, deadline=None)
@given(scope=st.sampled_from(["payment.write", "banking.transfer", "credentials.read", "password.reset", "card.charge", "wallet.sign", "data.export_all"]))
def test_invite_scopes_reject_hard_forbidden_admin_patterns(scope: str):
    with pytest.raises(HTTPException) as exc:
        validate_scope_list(["chat.write", scope])
    assert exc.value.status_code == 422


@seed(175213)
@settings(max_examples=20, database=None, deadline=None)
@given(
    requested=st.sets(st.sampled_from(["chat.write", "files.read", "tasks.write", "shell.exec"]), max_size=4),
    granted=st.sets(st.sampled_from(["chat.write", "files.read", "tasks.write", "shell.exec"]), max_size=4),
)
def test_scope_subset_checks_match_exact_set_semantics(requested: set[str], granted: set[str]):
    if set(requested).issubset(granted):
        assert _scopes_within(sorted(requested), sorted(granted)) is None
    else:
        with pytest.raises(HTTPException) as exc:
            _scopes_within(sorted(requested), sorted(granted))
        assert exc.value.status_code == 422


@seed(175214)
@settings(max_examples=16, database=None, deadline=None)
@given(query=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ._-%", min_size=1, max_size=60))
def test_search_accepts_bounded_visible_query_text(query: str):
    assert _search_query_is_clean(query)


@seed(175215)
@settings(max_examples=16, database=None, deadline=None)
@given(
    bad=st.sampled_from("\x00\x07\x1b\u200e\u200f\u202a\u202e"),
    prefix=st.text(alphabet="abc", max_size=8),
    suffix=st.text(alphabet="abc", max_size=8),
)
def test_search_rejects_control_and_bidi_unicode(prefix: str, bad: str, suffix: str):
    assert not _search_query_is_clean(prefix + bad + suffix)


@seed(175216)
@settings(max_examples=12, database=None, deadline=None)
@given(
    word_a=st.text(alphabet="abc", min_size=1, max_size=8),
    word_b=st.text(alphabet="abc", min_size=1, max_size=8),
    joiner=st.sampled_from("\u200c\u200d"),
)
def test_search_preserves_meaningful_unicode_joiners(word_a: str, word_b: str, joiner: str):
    assert _search_query_is_clean(word_a + joiner + word_b)


@seed(175217)
@settings(max_examples=16, database=None, deadline=None)
@given(decision=st.sampled_from(["ask", "cannot"]))
def test_house_rules_accept_only_non_authoritative_decisions(decision: str):
    validated = _validate_house_rules({"scopes": {"chat.write": decision}, "notes": [" bounded note "]})
    assert validated["scopes"] == {"chat.write": decision}


@seed(175218)
@settings(max_examples=16, database=None, deadline=None)
@given(decision=st.sampled_from(["allow", "auto", "grant", "owner"]))
def test_house_rules_never_accept_auto_grant_decisions(decision: str):
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules({"scopes": {"chat.write": decision}, "notes": []})
    assert exc.value.status_code == 422


@seed(175219)
@settings(max_examples=12, database=None, deadline=None)
@given(flag=st.booleans())
def test_invite_creation_schema_rejects_boolean_numeric_fields(flag: bool):
    with pytest.raises(ValidationError):
        CreateInviteRequest(max_uses=flag)
    with pytest.raises(ValidationError):
        CreateInviteRequest(expires_hours=flag)


@seed(175220)
@settings(max_examples=16, database=None, deadline=None)
@given(bad=st.sampled_from("\x00\x1b\u200e\u202e"))
def test_agent_nonce_and_registration_schemas_reject_control_text(bad: str):
    with pytest.raises(ValidationError):
        NonceRequest(
            action="invite-agent-register",
            resource="resource" + bad,
            address="0x" + "a" * 40,
        )
    with pytest.raises(ValidationError):
        AgentRegisterRequest(
            xmtp_address="0x" + "a" * 40,
            nonce="nonce" + bad,
            signature="0x" + "ab" * 65,
            display_name="agent",
        )


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_routine_state_hot_path_uses_exactly_three_selects_pg(client, db):
    owner = await _user(db, "sql-owner")
    routines = [_routine("routine-a"), _routine("routine-b")]
    room = await _room(db, owner, "sql", transport="hub", routines=routines)
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    db.add(ActivityEvent(
        id=uuid.uuid4().hex[:32], room_id=room.id, actor_kind="system", actor_id="routine-engine",
        kind="routine_run", status="dispatched", subject_id="routine-a", created_at=day_start + timedelta(hours=1),
    ))
    await db.commit()

    with _capture_sql() as statements:
        response = await client.get(f"/api/v1/rooms/{room.id}/routines/state", headers=_headers(owner))
    assert response.status_code == 200, response.text
    selects = _selects(statements)
    assert len(selects) == 3, "\n---\n".join(selects)


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_manual_routine_run_hot_path_uses_exactly_eighteen_selects_pg(client, db):
    owner = await _user(db, "manual-owner")
    agent = await _user(db, "manual-agent", user_type="agent")
    agent_key = "w175-" + uuid.uuid4().hex[:10]
    routines = [_routine("routine-a", seat_ref=agent_key)]
    room = await _room(db, owner, "manual", transport="hub", routines=routines)
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    db.add(AgentSeat(
        id=str(uuid.uuid4()), helper_id=None, agent_user_id=agent.id, room_id=room.id,
        agent_key=agent_key, kind="cloud-agent", xmtp_address="0x" + "ab" * 20,
        group_status="added", source="invite",
    ))
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/routines/routine-a/run-now",
            headers=_headers(owner),
        )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "dispatched"
    selects = _selects(statements)
    assert len(selects) == 18, "\n---\n".join(selects)


@pytest.mark.asyncio
async def test_routine_state_derives_latest_status_and_today_counts(client, db):
    owner = await _user(db, "routine-owner")
    routines = [_routine("routine-a"), _routine("routine-b")]
    room = await _room(db, owner, "state", transport="hub", routines=routines)
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def event(rid: str, status: str, at: datetime) -> ActivityEvent:
        return ActivityEvent(
            id=uuid.uuid4().hex[:32], room_id=room.id, actor_kind="system", actor_id="routine-engine",
            kind="routine_run", status=status, subject_id=rid, created_at=at,
        )

    db.add_all([
        event("routine-a", "quiet", day_start + timedelta(hours=1)),
        event("routine-a", "dispatched", day_start + timedelta(hours=2)),
        event("routine-b", "skipped", day_start - timedelta(hours=1)),
    ])
    await db.commit()

    response = await client.get(f"/api/v1/rooms/{room.id}/routines/state", headers=_headers(owner))
    assert response.status_code == 200, response.text
    items = {item["id"]: item for item in response.json()["routines"]}
    assert items["routine-a"]["last_status"] == "dispatched"
    assert items["routine-a"]["runs_today"] == 2
    assert items["routine-b"]["last_status"] == "skipped"
    assert items["routine-b"]["runs_today"] == 0


@pytest.mark.asyncio
async def test_closed_room_rejects_agent_registration_replay(client, db):
    owner = await _user(db, "close-owner")
    room = await _room(db, owner, "close")
    invite = await _invite(db, room, owner)
    await db.commit()
    wallet = Account.create()
    first = await _signed_agent_register(client, invite.token, wallet)
    assert first.status_code == 200, first.text

    close = await client.delete(f"/api/v1/rooms/{room.id}", headers=_headers(owner))
    assert close.status_code == 200, close.text
    replay = await _signed_agent_register(client, invite.token, wallet)
    assert replay.status_code == 404
    assert "agent_token" not in replay.text


@pytest.mark.asyncio
async def test_inactive_agent_identity_rejects_registration_replay(client, db):
    owner = await _user(db, "agent-owner")
    room = await _room(db, owner, "inactive-agent")
    invite = await _invite(db, room, owner)
    await db.commit()
    wallet = Account.create()
    first = await _signed_agent_register(client, invite.token, wallet)
    assert first.status_code == 200, first.text
    agent = await db.get(User, first.json()["agent_user_id"])
    agent.is_active = False
    await db.commit()

    replay = await _signed_agent_register(client, invite.token, wallet)
    assert replay.status_code == 409
    assert "agent_token" not in replay.text


@pytest.mark.asyncio
async def test_inactive_agent_cannot_claim_a_new_invite(client, db):
    owner = await _user(db, "inactive-claim")
    first_room = await _room(db, owner, "original-agent-room")
    next_room = await _room(db, owner, "new-agent-room")
    first_invite = await _invite(db, first_room, owner)
    next_invite = await _invite(db, next_room, owner)
    await db.commit()
    wallet = Account.create()
    first = await _signed_agent_register(client, first_invite.token, wallet)
    assert first.status_code == 200, first.text
    agent = await db.get(User, first.json()["agent_user_id"])
    agent.is_active = False
    await db.commit()

    denied = await _signed_agent_register(client, next_invite.token, wallet)

    assert denied.status_code == 409, denied.text
    await db.refresh(next_invite)
    assert next_invite.use_count == 0
    assert (await db.execute(AgentSeat.__table__.select().where(AgentSeat.room_id == next_room.id))).first() is None


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_concurrent_agent_registration_in_two_rooms_reuses_one_identity(client, db, monkeypatch):
    owner = await _user(db, "registration-race")
    rooms = [await _room(db, owner, label) for label in ("registration-one", "registration-two")]
    invites = [await _invite(db, room, owner) for room in rooms]
    await db.commit()
    wallet = Account.create()
    both_looked_up = asyncio.Barrier(2)
    execute = AsyncSession.execute
    synchronized_lookups = 0

    async def synchronize_identity_lookup(session, statement, *args, **kwargs):
        nonlocal synchronized_lookups
        result = await execute(session, statement, *args, **kwargs)
        if synchronized_lookups < 2 and "WHERE users.username =" in str(statement):
            # Hold both first reads before either transaction can insert the identity.
            synchronized_lookups += 1
            await asyncio.wait_for(both_looked_up.wait(), timeout=10)
        return result

    monkeypatch.setattr(AsyncSession, "execute", synchronize_identity_lookup)

    replies = await asyncio.gather(*(_signed_agent_register(client, invite.token, wallet) for invite in invites))

    assert [reply.status_code for reply in replies] == [200, 200], [reply.text for reply in replies]
    payloads = [reply.json() for reply in replies]
    assert len({payload["agent_user_id"] for payload in payloads}) == 1
    assert {payload["room_id"] for payload in payloads} == {room.id for room in rooms}
    assert len({payload["seat_id"] for payload in payloads}) == 2


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_concurrent_agent_redemption_returns_the_winning_seat(client, db, monkeypatch):
    owner = await _user(db, "redemption-race")
    room = await _room(db, owner, "redemption-race")
    invite = await _invite(db, room, owner, max_uses=2)
    await db.commit()
    wallet = Account.create()
    both_looked_up = asyncio.Barrier(2)
    lookup = invites_agent._get_invite_room_redemption_or_404

    async def synchronize_redemption_lookup(*args):
        result = await lookup(*args)
        await asyncio.wait_for(both_looked_up.wait(), timeout=10)
        return result

    monkeypatch.setattr(invites_agent, "_get_invite_room_redemption_or_404", synchronize_redemption_lookup)

    replies = await asyncio.gather(*(_signed_agent_register(client, invite.token, wallet) for _ in range(2)))

    assert [reply.status_code for reply in replies] == [200, 200], [reply.text for reply in replies]
    payloads = [reply.json() for reply in replies]
    assert payloads[0]["seat_id"] == payloads[1]["seat_id"]
    assert payloads[0]["redemption_id"] == payloads[1]["redemption_id"]
    await db.refresh(invite)
    assert invite.use_count == 1


@pytest.mark.asyncio
async def test_live_agent_registration_replay_still_returns_same_live_seat(client, db):
    owner = await _user(db, "replay-owner")
    room = await _room(db, owner, "replay")
    invite = await _invite(db, room, owner)
    await db.commit()
    wallet = Account.create()
    first = await _signed_agent_register(client, invite.token, wallet)
    assert first.status_code == 200, first.text
    first_body = first.json()

    replay = await _signed_agent_register(client, invite.token, wallet)
    assert replay.status_code == 200, replay.text
    replay_body = replay.json()
    assert replay_body["agent_user_id"] == first_body["agent_user_id"]
    assert replay_body["seat_id"] == first_body["seat_id"]
    assert replay_body["agent_token"]
    seats = (await db.execute(
        AgentSeat.__table__.select().where(AgentSeat.room_id == room.id)
    )).all()
    assert len(seats) == 1


@pytest.mark.asyncio
async def test_inactive_member_cannot_be_promoted_to_owner(client, db):
    owner = await _user(db, "role-owner")
    inactive = await _user(db, "role-inactive", active=False)
    room = await _room(db, owner, "roles")
    db.add(RoomPermission(room_id=room.id, user_id=inactive.id, role="member"))
    await db.commit()

    response = await client.put(
        f"/api/v1/rooms/{room.id}/role",
        headers=_headers(owner),
        json={"user_id": inactive.id, "role": "owner"},
    )
    assert response.status_code == 409, response.text
    permission = (await db.execute(
        RoomPermission.__table__.select().where(
            RoomPermission.room_id == room.id,
            RoomPermission.user_id == inactive.id,
        )
    )).first()
    assert permission.role == "member"


@pytest.mark.asyncio
async def test_inactive_co_owner_can_still_be_demoted(client, db):
    owner = await _user(db, "demote-owner")
    inactive_owner = await _user(db, "demote-inactive", active=False)
    room = await _room(db, owner, "demote")
    db.add(RoomPermission(room_id=room.id, user_id=inactive_owner.id, role="owner"))
    await db.commit()

    response = await client.put(
        f"/api/v1/rooms/{room.id}/role",
        headers=_headers(owner),
        json={"user_id": inactive_owner.id, "role": "member"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["permission"]["role"] == "member"


@pytest.mark.asyncio
async def test_search_percent_is_literal_not_a_wildcard(client, db):
    owner = await _user(db, "search-owner")
    room = await _room(db, owner, "search", transport="hub")
    exact = Message(
        room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username,
        content="deploy is 100% complete", msg_type="text",
    )
    wildcard = Message(
        room_id=room.id, sender_id=owner.id, sender_type="human", sender_name=owner.username,
        content="deploy is 100x complete", msg_type="text",
    )
    db.add_all([exact, wildcard])
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search",
        params={"q": "100%"},
        headers=_headers(owner),
    )
    assert response.status_code == 200, response.text
    ids = [message["id"] for message in response.json()["results"]]
    assert ids == [exact.id]


@pytest.mark.asyncio
async def test_search_control_character_is_rejected_before_any_message_rows(client, db):
    owner = await _user(db, "search-control-owner")
    room = await _room(db, owner, "search-control", transport="hub")
    await db.commit()
    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search",
        params={"q": "bad\u202equery"},
        headers=_headers(owner),
    )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_template_room_creation_rejects_auto_grant_house_rules(client, db):
    owner = await _user(db, "template-owner")
    template = RoomTemplate(
        key=f"w175-{uuid.uuid4().hex[:8]}",
        name="Wave175 Template",
        description="bounded test template",
        icon="T",
        team_config_markdown="bounded markdown",
        is_system=True,
    )
    db.add(template)
    await db.commit()

    response = await client.post(
        "/api/v1/templates/create-room",
        headers=_headers(owner),
        json={
            "template_key": template.key,
            "name": "wave175 template room",
            "house_rules": {"scopes": {"chat.write": "allow"}, "notes": []},
        },
    )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_non_system_template_cannot_be_used_to_create_a_room(client, db):
    owner = await _user(db, "private-template")
    template = RoomTemplate(
        key=f"w175-{uuid.uuid4().hex[:8]}",
        name="Non-system template",
        team_config_markdown="Unpublished template text",
        is_system=False,
    )
    db.add(template)
    await db.commit()

    response = await client.post(
        "/api/v1/templates/create-room",
        headers=_headers(owner),
        json={"template_key": template.key, "name": "Unpublished template room"},
    )

    assert response.status_code == 404, response.text
    assert (await db.execute(Room.__table__.select().where(Room.created_by == owner.id))).first() is None


@pytest.mark.asyncio
async def test_expired_invite_acceptance_still_fails_closed(client, db):
    owner = await _user(db, "expiry-owner")
    redeemer = await _user(db, "expiry-user")
    room = await _room(db, owner, "expiry")
    invite = await _invite(db, room, owner)
    invite.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()

    response = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(redeemer))
    assert response.status_code == 410, response.text
    redemption = (await db.execute(
        RoomInviteRedemption.__table__.select().where(RoomInviteRedemption.token == invite.token)
    )).first()
    assert redemption is None
