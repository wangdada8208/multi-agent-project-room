"""Hypothesis properties for home-summary work states, approvals, and SQL fanout."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, assume, example, given, settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event

from conftest import engine as test_engine, reset_work_state_circuit_for_tests, flush_work_states_for_tests

from app.api.home_summary import _aggregate_seat_work_states
from app.core.security import create_access_token
from app.core.timestamps import as_utc
from app.helper import service as helper_service
from app.helper import work_state
from app.helper.models import AgentSeat
from app.helper.work_state import SeatWorkStateRecord, WorkStateUpdate
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

VALID_STATES = ("idle", "working", "blocked", "needs_review")
NON_IDLE_STATES = ("working", "blocked", "needs_review")
FIXED_NOW_NS = 1_800_000_000_000_000_000
FIXTURE_PBT_SETTINGS = {
    "deadline": None,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}


class FakeRedis:
    def __init__(self):
        self.data: dict[str, str] = {}

    async def ping(self):
        return True

    async def get(self, key):
        return self.data.get(key)

    async def mget(self, keys):
        return [self.data.get(key) for key in keys]

    async def set(self, key, value, ex=None):
        self.data[key] = value
        return True

    async def delete(self, *keys):
        deleted = 0
        for key in keys:
            deleted += int(self.data.pop(key, None) is not None)
        return deleted

    async def aclose(self):
        return None


@pytest.fixture(autouse=True)
def fake_work_state_backend(monkeypatch):
    fake = FakeRedis()

    async def get_fake():
        return fake

    monkeypatch.setattr(work_state, "_get_redis_async", get_fake)
    monkeypatch.setattr(work_state, "_now_ns", lambda: FIXED_NOW_NS)
    work_state._fallback.clear()
    reset_work_state_circuit_for_tests()
    yield fake
    work_state._fallback.clear()
    reset_work_state_circuit_for_tests()


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _address() -> str:
    return "0x" + uuid.uuid4().hex + uuid.uuid4().hex[:8]


def _future_expiry(*, naive: bool = False) -> datetime:
    aware = datetime.now(timezone.utc) + timedelta(days=2)
    return aware.replace(tzinfo=None) if naive else aware


async def _seed_summary_tenant(
    db,
    label: str,
    *,
    state: str = "working",
    pending_count: int = 2,
    naive_expiry: bool = False,
):
    owner = User(
        id=str(uuid.uuid4()),
        username=f"own-{label}",
        display_name="房主",
        user_type="human",
    )
    agent = User(
        id=str(uuid.uuid4()),
        username=f"agt-{label}",
        display_name="云端助手",
        user_type="agent",
        owner_user_id=owner.id,
    )
    room = Room(
        id=str(uuid.uuid4()),
        name=f"room-{label}",
        transport="xmtp",
        xmtp_group_id=f"group-{label}",
        created_by=owner.id,
    )
    db.add(owner)
    await db.flush()
    db.add_all([agent, room])
    await db.flush()
    seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=None,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key=f"manual:{uuid.uuid4()}",
        kind="cloud-agent",
        xmtp_address=_address(),
        group_status="added",
        source="invite",
    )
    invite = RoomInvite(
        token=f"token-{label}-{uuid.uuid4().hex[:10]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=[],
        expires_at=_future_expiry(naive=naive_expiry),
        max_uses=32,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id),
        seat,
        invite,
    ])
    await db.flush()
    redemptions = []
    base_time = datetime.now(timezone.utc)
    for index in range(pending_count):
        applicant = User(
            id=str(uuid.uuid4()),
            username=f"app-{label}-{index}",
            display_name="同名申请人",
            user_type="human",
        )
        db.add(applicant)
        await db.flush()
        redemption = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=applicant.id,
            expires_at=invite.expires_at,
            created_at=base_time - timedelta(seconds=index),
        )
        redemptions.append(redemption)
        db.add(redemption)
    await db.commit()
    await work_state.set_seat_work_state(room.id, seat.id, state)
    return SimpleNamespace(
        owner=owner,
        agent=agent,
        room=room,
        seat=seat,
        invite=invite,
        redemptions=redemptions,
    )


async def _seed_ratchet_account(db, label: str, *, room_count: int, seats_per_room: int, pending_per_room: int):
    owner = User(
        id=str(uuid.uuid4()),
        username=f"ratchet-owner-{label}",
        display_name="Ratchet owner",
        user_type="human",
    )
    db.add(owner)
    await db.flush()
    rooms = []
    seats = []
    redemptions = []
    base_time = datetime.now(timezone.utc)
    for room_index in range(room_count):
        room = Room(
            id=str(uuid.uuid4()),
            name=f"ratchet {label} room {room_index}",
            transport="xmtp",
            xmtp_group_id=f"ratchet-group-{label}-{room_index}",
            created_by=owner.id,
            created_at=base_time - timedelta(minutes=room_index),
        )
        db.add(room)
        rooms.append(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
        invite = RoomInvite(
            token=f"ratchet-token-{label}-{room_index}-{uuid.uuid4().hex[:8]}",
            room_id=room.id,
            created_by=owner.id,
            proposed_scopes=[],
            expires_at=_future_expiry(),
            max_uses=64,
            use_count=0,
            requires_approval=True,
            role="member",
        )
        db.add(invite)
        for seat_index in range(seats_per_room):
            agent = User(
                id=str(uuid.uuid4()),
                username=f"ratchet-agent-{label}-{room_index}-{seat_index}",
                display_name="Ratchet assistant",
                user_type="agent",
                owner_user_id=owner.id,
            )
            db.add(agent)
            await db.flush()
            seat = AgentSeat(
                id=str(uuid.uuid4()),
                helper_id=None,
                agent_user_id=agent.id,
                room_id=room.id,
                agent_key=f"manual:{uuid.uuid4()}",
                kind="cloud-agent",
                xmtp_address=_address(),
                group_status="added",
                source="invite",
                created_at=base_time - timedelta(seconds=seat_index),
            )
            seats.append(seat)
            db.add(seat)
        for pending_index in range(pending_per_room):
            applicant = User(
                id=str(uuid.uuid4()),
                username=f"ratchet-applicant-{label}-{room_index}-{pending_index}",
                display_name="同名申请人",
                user_type="human",
            )
            db.add(applicant)
            await db.flush()
            redemption = RoomInviteRedemption(
                id=str(uuid.uuid4()),
                token=invite.token,
                kind="human",
                status="pending",
                redeemer_user_id=applicant.id,
                expires_at=invite.expires_at,
                created_at=base_time - timedelta(seconds=pending_index),
            )
            redemptions.append(redemption)
            db.add(redemption)
    await db.commit()
    for index, seat in enumerate(seats):
        await work_state.set_seat_work_state(seat.room_id, seat.id, NON_IDLE_STATES[index % len(NON_IDLE_STATES)])
    return SimpleNamespace(owner=owner, rooms=rooms, seats=seats, redemptions=redemptions)


@contextmanager
def capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(test_engine.sync_engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(test_engine.sync_engine, "before_cursor_execute", capture)


def _strings_in(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings_in(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings_in(key)
            yield from _strings_in(item)


_ADVERSE_TEXT = st.text(
    alphabet=st.characters(categories=("L", "N", "P", "S", "Z"), include_characters="加密正文路径秘密"),
    min_size=8,
    max_size=160,
)
_JSON_SCALAR = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-32, max_value=32),
    _ADVERSE_TEXT,
)
_JSON_VALUE = st.recursive(
    _JSON_SCALAR,
    lambda children: st.one_of(
        st.lists(children, max_size=3),
        st.dictionaries(st.text(alphabet="abcxyz_", min_size=1, max_size=8), children, max_size=3),
    ),
    max_leaves=16,
)
_WIRE_PAYLOAD = st.one_of(
    _JSON_VALUE,
    st.fixed_dictionaries(
        {
            "work_state": st.one_of(
                st.sampled_from(VALID_STATES),
                _ADVERSE_TEXT,
                st.integers(min_value=-5, max_value=5),
                st.none(),
            ),
            "updated_at": st.one_of(
                st.integers(min_value=-10, max_value=2**53),
                _ADVERSE_TEXT,
                st.booleans(),
                st.none(),
            ),
        },
        optional={
            "payload": _ADVERSE_TEXT,
            "message": _ADVERSE_TEXT,
            "path": _ADVERSE_TEXT,
        },
    ),
)


@example(payload={"work_state": "working", "updated_at": FIXED_NOW_NS})
@example(payload={"work_state": "idle", "updated_at": 1})
@given(payload=_WIRE_PAYLOAD)
@settings(max_examples=100, deadline=None)
def test_work_state_wire_shape_is_strict_whitelist_and_never_echoes_free_text(payload):
    raw = json.dumps(payload, ensure_ascii=False)
    parsed = work_state._parse_stored(raw)
    valid_stored = (
        isinstance(payload, dict)
        and set(payload) == {"work_state", "updated_at"}
        and payload["work_state"] in VALID_STATES
        and type(payload["updated_at"]) is int
        and payload["updated_at"] > 0
    )
    if valid_stored:
        assert parsed is not None
        assert parsed.work_state == payload["work_state"]
        assert parsed.updated_at == payload["updated_at"]
    else:
        assert parsed is None

    if parsed is not None:
        public_record = (
            SeatWorkStateRecord("idle", None)
            if parsed.work_state == "idle"
            else SeatWorkStateRecord(parsed.work_state, parsed.updated_at)
        )
        view = helper_service._seat_work_state_view("seat-public", public_record)
        wire = view.model_dump(mode="json")
        assert set(wire) == {"seat_id", "work_state", "updated_at"}
        assert wire["work_state"] in VALID_STATES
        serialized = json.dumps(wire, ensure_ascii=False)
        protocol_tokens = set(VALID_STATES) | {"work_state", "updated_at"}
        for text in _strings_in(payload):
            if text not in protocol_tokens and len(text) >= 8:
                assert text not in serialized

    valid_update = (
        isinstance(payload, dict)
        and set(payload) == {"work_state"}
        and payload["work_state"] in VALID_STATES
    )
    try:
        update = WorkStateUpdate.model_validate(payload)
    except ValidationError:
        assert not valid_update
    else:
        assert valid_update
        assert update.model_dump() == {"work_state": payload["work_state"]}

    if isinstance(payload, dict) and "work_state" in payload:
        candidate_state = payload["work_state"]
        candidate_updated_at = payload.get("updated_at")
        invalid_pairing = (
            candidate_state not in VALID_STATES
            or (candidate_state == "idle" and candidate_updated_at is not None)
            or (
                candidate_state in NON_IDLE_STATES
                and (type(candidate_updated_at) is not int or candidate_updated_at <= 0)
            )
        )
        if invalid_pairing:
            with pytest.raises(ValueError):
                SeatWorkStateRecord(candidate_state, candidate_updated_at)


@example(state="working", age_ns=work_state._WORK_STATE_TTL_NS, extra_ns=0)
@example(state="working", age_ns=work_state._WORK_STATE_TTL_NS + 1, extra_ns=0)
@given(
    state=st.sampled_from(NON_IDLE_STATES),
    age_ns=st.integers(min_value=0, max_value=work_state._WORK_STATE_TTL_NS * 2),
    extra_ns=st.integers(min_value=0, max_value=work_state._WORK_STATE_TTL_NS),
)
@settings(max_examples=100, deadline=None)
def test_work_state_ttl_is_inclusive_monotonic_and_emits_only_aware_utc(state, age_ns, extra_ns):
    now_ns = FIXED_NOW_NS
    updated_at = now_ns - age_ns
    record = work_state._StoredRecord(state, updated_at)
    live_now = work_state._is_live(record, now_ns)
    live_later = work_state._is_live(record, now_ns + extra_ns)
    assert live_now is (age_ns <= work_state._WORK_STATE_TTL_NS)
    if live_later:
        assert live_now

    key = f"ttl-{state}-{age_ns}-{extra_ns}"
    try:
        selected = work_state._select_record(
            key,
            record,
            now_ns,
            remote_authoritative=True,
        )
        if live_now:
            assert selected.work_state == state
            assert selected.updated_at == updated_at
            view = helper_service._seat_work_state_view("seat-public", selected)
            assert view.updated_at is not None
            parsed_time = datetime.fromisoformat(view.updated_at)
            assert parsed_time.tzinfo is not None
            assert parsed_time.utcoffset() == timedelta(0)
            assert as_utc(parsed_time.replace(tzinfo=None)) == parsed_time
        else:
            assert selected == SeatWorkStateRecord("idle", None)
    finally:
        work_state._fallback.clear()


def _record_strategy():
    return st.one_of(
        st.builds(SeatWorkStateRecord, work_state=st.just("idle"), updated_at=st.none()),
        st.builds(
            SeatWorkStateRecord,
            work_state=st.sampled_from(NON_IDLE_STATES),
            updated_at=st.integers(min_value=1, max_value=2**62),
        ),
    )


@given(
    entries=st.lists(
        st.tuples(
            st.tuples(
                st.sampled_from(("room-a", "room-b", "room-c")),
                st.text(alphabet="abcdef", min_size=1, max_size=8),
            ),
            _record_strategy(),
        ),
        min_size=2,
        max_size=9,
        unique_by=lambda entry: entry[0],
    ),
    data=st.data(),
)
@settings(max_examples=100, deadline=None)
def test_work_state_aggregation_is_deterministic_independent_of_record_order(entries, data):
    refs = [entry[0] for entry in entries]
    assume(len({room_id for room_id, _seat_id in refs}) > 1)
    member_room_ids = ["room-a", "room-b"]
    order = data.draw(st.permutations(list(range(len(entries)))), label="record insertion order")

    def build_records(indices):
        return {entries[index][0]: entries[index][1] for index in indices}

    first = _aggregate_seat_work_states(refs, build_records(order), member_room_ids)
    second = _aggregate_seat_work_states(refs, build_records(list(reversed(order))), member_room_ids)
    assert first == second

    canonical_refs = list(dict.fromkeys(refs))
    expected_totals = {"working": 0, "blocked": 0, "needs_review": 0}
    records_by_ref = {entry[0]: entry[1] for entry in entries}
    for room_id in member_room_ids:
        expected_seats = [seat_id for ref_room, seat_id in canonical_refs if ref_room == room_id]
        assert [view.seat_id for view in first.states_by_room[room_id]] == expected_seats
        expected_counts = {"working": 0, "blocked": 0, "needs_review": 0}
        for ref_room, seat_id in canonical_refs:
            if ref_room != room_id:
                continue
            state = records_by_ref[(ref_room, seat_id)].work_state
            if state in expected_counts:
                expected_counts[state] += 1
                expected_totals[state] += 1
        assert first.counts_by_room[room_id] == expected_counts
    assert first.total_counts == expected_totals
    assert all(view.work_state in VALID_STATES for views in first.states_by_room.values() for view in views)


@pytest.mark.asyncio
@given(
    role=st.one_of(st.none(), st.sampled_from(("viewer", "member", "owner"))),
    state=st.sampled_from(NON_IDLE_STATES),
    pending_count=st.integers(min_value=1, max_value=3),
)
@settings(max_examples=50, **FIXTURE_PBT_SETTINGS)
async def test_home_summary_never_crosses_role_or_tenant_boundary(client, db, role, state, pending_count):
    label = uuid.uuid4().hex[:12]
    tenant_a = await _seed_summary_tenant(db, f"a{label}", state=state, pending_count=pending_count)
    tenant_b = await _seed_summary_tenant(db, f"b{label}", state=state, pending_count=pending_count)
    actor = User(
        id=str(uuid.uuid4()),
        username=f"actor-{label}",
        display_name="Actor",
        user_type="human",
    )
    db.add(actor)
    await db.flush()
    if role is not None:
        db.add(RoomPermission(room_id=tenant_a.room.id, user_id=actor.id, role=role, invited_by=tenant_a.owner.id))
    await db.commit()

    response = await client.get("/api/v1/home-summary", headers=_headers(actor))
    assert response.status_code == 200, response.text
    body = response.json()
    raw = json.dumps(body, ensure_ascii=False)
    assert tenant_b.room.id not in raw
    assert tenant_b.seat.id not in raw
    assert all(redemption.id not in raw for redemption in tenant_b.redemptions)

    visible_ids = [room["id"] for room in body["rooms"]]
    if role is None:
        assert visible_ids == []
        assert body["room_summaries"] == {}
        assert body["work_state_summary"] == {"working": 0, "blocked": 0, "needs_review": 0}
        return

    assert visible_ids == [tenant_a.room.id]
    summary = body["room_summaries"][tenant_a.room.id]
    assert summary["pending_redemption_count"] == (pending_count if role == "owner" else 0)
    assert len(summary["pending_redemptions"]) == (pending_count if role == "owner" else 0)
    if role in ("owner", "member"):
        assert summary["work_state_summary"][state] == 1
        assert [item["work_state"] for item in summary["work_states"]] == [state]
        assert body["work_state_summary"][state] == 1
    else:
        assert summary["work_state_summary"] is None
        assert summary["work_states"] is None
        assert body["work_state_summary"] == {"working": 0, "blocked": 0, "needs_review": 0}


@pytest.mark.asyncio
@given(
    data=st.data(),
    pending_count=st.integers(min_value=2, max_value=4),
    operations=st.lists(
        st.tuples(
            st.sampled_from(("owner", "member", "viewer", "outsider")),
            st.sampled_from(("approve", "deny")),
        ),
        min_size=1,
        max_size=3,
    ),
    naive_expiry=st.booleans(),
)
@settings(max_examples=50, **FIXTURE_PBT_SETTINGS)
async def test_pending_redemption_state_machine_owner_boundary_and_stable_ids(
    client,
    db,
    data,
    pending_count,
    operations,
    naive_expiry,
):
    label = uuid.uuid4().hex[:12]
    fixture = await _seed_summary_tenant(
        db,
        label,
        state="working",
        pending_count=pending_count,
        naive_expiry=naive_expiry,
    )
    member = User(id=str(uuid.uuid4()), username=f"mem-{label}", display_name="Member", user_type="human")
    viewer = User(id=str(uuid.uuid4()), username=f"vie-{label}", display_name="Viewer", user_type="human")
    outsider = User(id=str(uuid.uuid4()), username=f"out-{label}", display_name="Outsider", user_type="human")
    db.add_all([member, viewer, outsider])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=fixture.room.id, user_id=member.id, role="member", invited_by=fixture.owner.id),
        RoomPermission(room_id=fixture.room.id, user_id=viewer.id, role="viewer", invited_by=fixture.owner.id),
    ])
    await db.commit()
    actors = {
        "owner": fixture.owner,
        "member": member,
        "viewer": viewer,
        "outsider": outsider,
    }
    pending_ids = [redemption.id for redemption in fixture.redemptions]

    for actor_name, decision in operations:
        if not pending_ids:
            break
        index = data.draw(st.integers(min_value=0, max_value=len(pending_ids) - 1), label="pending index")
        redemption_id = pending_ids[index]
        response = await client.post(
            f"/api/v1/rooms/{fixture.room.id}/redemptions/{redemption_id}/{decision}",
            headers=_headers(actors[actor_name]),
            json={},
        )
        if actor_name != "owner":
            assert response.status_code == 403, response.text
            assert redemption_id in pending_ids
            continue
        assert response.status_code == 200, response.text
        body = response.json()["redemption"]
        assert body["id"] == redemption_id
        assert body["redemption_id"] == redemption_id
        assert body["status"] == ("consumed" if decision == "approve" else "denied")
        pending_ids.remove(redemption_id)

    queue = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/redemptions?status=pending",
        headers=_headers(fixture.owner),
    )
    assert queue.status_code == 200, queue.text
    rows = queue.json()["redemptions"]
    assert len(rows) == len(pending_ids)
    assert {row["id"] for row in rows} == set(pending_ids)
    assert len({row["id"] for row in rows}) == len(rows)
    assert all(row["redemption_id"] == row["id"] for row in rows)
    assert all(row["redeemer_display_name"] == "同名申请人" for row in rows)

    home = await client.get("/api/v1/home-summary", headers=_headers(fixture.owner))
    assert home.status_code == 200, home.text
    owner_summary = home.json()["room_summaries"][fixture.room.id]
    assert owner_summary["pending_redemption_count"] == len(rows)
    assert {row["id"] for row in owner_summary["pending_redemptions"]} == {row["id"] for row in rows}
    assert all(
        row["redemption_id"] == row["id"]
        for row in owner_summary["pending_redemptions"]
    )

    for non_owner in (member, viewer, outsider):
        denied_queue = await client.get(
            f"/api/v1/rooms/{fixture.room.id}/redemptions?status=pending",
            headers=_headers(non_owner),
        )
        assert denied_queue.status_code == 403, denied_queue.text
        non_owner_home = await client.get("/api/v1/home-summary", headers=_headers(non_owner))
        assert non_owner_home.status_code == 200, non_owner_home.text
        summary = non_owner_home.json()["room_summaries"].get(fixture.room.id)
        if summary is None:
            assert non_owner is outsider
        else:
            assert summary["pending_redemption_count"] == 0
            assert summary["pending_redemptions"] == []


@pytest.mark.asyncio
async def test_home_summary_sql_query_count_stays_constant_from_1_to_8_rooms(client, db):
    small = await _seed_ratchet_account(
        db,
        "small",
        room_count=1,
        seats_per_room=2,
        pending_per_room=2,
    )
    large = await _seed_ratchet_account(
        db,
        "large",
        room_count=8,
        seats_per_room=3,
        pending_per_room=2,
    )

    query_counts = {}
    bodies = {}
    for label, fixture in (("N=1,M=2", small), ("N=8,M=3", large)):
        with capture_sql() as statements:
            response = await client.get("/api/v1/home-summary", headers=_headers(fixture.owner))
        assert response.status_code == 200, response.text
        query_counts[label] = len(statements)
        bodies[label] = response.json()

    print(f"home-summary SQL query counts: N=1,M=2={query_counts['N=1,M=2']} N=8,M=3={query_counts['N=8,M=3']}")
    assert query_counts["N=1,M=2"] == query_counts["N=8,M=3"]
    assert query_counts["N=8,M=3"] <= 4
    assert len(bodies["N=1,M=2"]["rooms"]) == 1
    assert len(bodies["N=8,M=3"]["rooms"]) == 8
    assert bodies["N=8,M=3"]["work_state_summary"] == {
        "working": 8,
        "blocked": 8,
        "needs_review": 8,
    }
    assert all(
        summary["pending_redemption_count"] == 2
        for summary in bodies["N=8,M=3"]["room_summaries"].values()
    )
