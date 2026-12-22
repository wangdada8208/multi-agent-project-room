"""Hypothesis properties and SQL ratchets for the room bootstrap aggregate."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from conftest import flush_work_states_for_tests, reset_work_state_circuit_for_tests
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import Engine, event, insert

from app.a2a.models import A2ATask, TaskEvent
from app.approval.models import Approval
from app.chat.models import Message
from app.core.security import create_access_token
from app.helper import work_state
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

VALID_STATES = ("idle", "working", "blocked", "needs_review")
FIXTURE_PBT_SETTINGS = {
    "deadline": None,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}
BOOTSTRAP_KEYS = {
    "room",
    "my_role",
    "permissions",
    "seats",
    "work_states",
    "pending_redemptions",
    "tasks",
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
    work_state._fallback.clear()
    reset_work_state_circuit_for_tests()
    yield fake
    work_state._fallback.clear()
    reset_work_state_circuit_for_tests()




def _bootstrap_task_projection(endpoint_task: dict, *, encrypted: bool) -> dict:
    """The bootstrap aggregate deliberately strips plaintext task bodies for XMTP rooms."""
    if not encrypted:
        return endpoint_task
    return {**endpoint_task, "query": "", "result": None}

def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _address() -> str:
    return "0x" + uuid.uuid4().hex + uuid.uuid4().hex[:8]


def _user(label: str, kind: str, *, user_type: str = "human", owner_user_id: str | None = None) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"{kind}-{label}-{uuid.uuid4().hex[:8]}",
        display_name=f"{kind} {label}",
        user_type=user_type,
        owner_user_id=owner_user_id,
    )


async def _seed_bootstrap_room(
    db,
    label: str,
    *,
    role: str,
    states: list[str],
    removed_flags: list[bool],
    pending_count: int,
    task_count: int,
    tie_created_at: bool = False,
) -> SimpleNamespace:
    owner = _user(label, "owner")
    db.add(owner)
    await db.flush()
    actor = owner if role == "owner" else _user(label, role)
    if actor is not owner:
        db.add(actor)
    room = Room(
        id=str(uuid.uuid4()),
        name=f"bootstrap room {label}",
        description=f"visible room metadata {label}",
        transport="xmtp",
        xmtp_group_id=f"group-{label}",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    base_time = datetime.now(timezone.utc)

    def creation_time(index: int) -> datetime:
        return base_time - timedelta(seconds=0 if tie_created_at else index)

    db.add(RoomPermission(
        room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id, created_at=base_time,
    ))
    if actor is not owner:
        db.add(RoomPermission(
            room_id=room.id, user_id=actor.id, role=role, invited_by=owner.id, created_at=creation_time(-1),
        ))

    seats = []
    for index, state in enumerate(states):
        agent = _user(f"{label}-{index}", "agent", user_type="agent", owner_user_id=owner.id)
        db.add(agent)
        await db.flush()
        db.add(RoomPermission(
            room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id,
            created_at=creation_time(-index - 2),
        ))
        removed = removed_flags[index]
        seat = AgentSeat(
            id=str(uuid.uuid4()),
            helper_id=None,
            agent_user_id=agent.id,
            room_id=room.id,
            agent_key=f"manual:{uuid.uuid4()}",
            kind="cloud-agent",
            xmtp_address=_address(),
            group_status="removed" if removed else "added",
            source="invite",
            removed_at=base_time if removed else None,
            created_at=creation_time(index),
        )
        seats.append((seat, state))
        db.add(seat)

    invite = RoomInvite(
        token=f"invite-{label}-{uuid.uuid4().hex[:10]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=["calendar.free_busy"],
        expires_at=base_time + timedelta(days=2),
        max_uses=32,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add(invite)
    redemptions = []
    for index in range(pending_count):
        applicant = _user(f"{label}-{index}", "applicant")
        db.add(applicant)
        await db.flush()
        redemption = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human" if index % 2 == 0 else "agent",
            status="pending",
            redeemer_user_id=applicant.id if index % 2 == 0 else None,
            redeemer_address=None if index % 2 == 0 else _address(),
            expires_at=invite.expires_at,
            created_at=creation_time(index),
        )
        redemptions.append(redemption)
        db.add(redemption)

    tasks = []
    for index in range(task_count):
        task = A2ATask(
            id=str(uuid.uuid4()),
            context_id=f"context-{label}-{index}",
            source_agent="hub",
            target_agent=f"agent-{index}",
            query=f"visible task question {label} {index}",
            status="completed" if index % 2 == 0 else "submitted",
            result={"visible": f"result {index}"} if index % 2 == 0 else None,
            room_id=room.id,
            created_at=creation_time(index),
            completed_at=base_time - timedelta(seconds=index) if index % 2 == 0 else None,
        )
        tasks.append(task)
        db.add(task)
    await db.commit()

    for seat, state in seats:
        await work_state.set_seat_work_state(room.id, seat.id, state)
    return SimpleNamespace(
        owner=owner,
        actor=actor,
        room=room,
        seats=[seat for seat, _state in seats],
        invite=invite,
        redemptions=redemptions,
        tasks=tasks,
    )


@contextmanager
def capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


@pytest.mark.asyncio
@given(
    role=st.sampled_from(("owner", "member", "viewer")),
    states=st.lists(st.sampled_from(VALID_STATES), min_size=3, max_size=3),
    removed_flags=st.lists(st.booleans(), min_size=3, max_size=3),
    pending_count=st.integers(min_value=0, max_value=3),
    task_count=st.integers(min_value=0, max_value=3),
)
@settings(max_examples=50, **FIXTURE_PBT_SETTINGS)
async def test_bootstrap_equals_individual_room_endpoints_for_every_role(
    client,
    db,
    role,
    states,
    removed_flags,
    pending_count,
    task_count,
):
    fixture = await _seed_bootstrap_room(
        db,
        uuid.uuid4().hex[:10],
        role=role,
        states=states,
        removed_flags=removed_flags,
        pending_count=pending_count,
        task_count=task_count,
        tie_created_at=True,
    )
    headers = _headers(fixture.actor)
    room_id = fixture.room.id

    response = await client.get(f"/api/v1/rooms/{room_id}/bootstrap", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == BOOTSTRAP_KEYS
    assert payload["my_role"] == role

    room_response = await client.get(f"/api/v1/rooms/{room_id}", headers=headers)
    assert room_response.status_code == 200, room_response.text
    assert payload["room"] == room_response.json()["room"]

    permissions_response = await client.get(f"/api/v1/rooms/{room_id}/permissions", headers=headers)
    assert permissions_response.status_code == 200, permissions_response.text
    assert payload["permissions"] == permissions_response.json()["members"]

    seats_response = await client.get(f"/api/v1/rooms/{room_id}/seats", headers=headers)
    assert seats_response.status_code == 200, seats_response.text
    assert payload["seats"] == seats_response.json()

    states_response = await client.get(f"/api/v1/rooms/{room_id}/seat-work-states", headers=headers)
    if role in ("owner", "member"):
        assert states_response.status_code == 200, states_response.text
        assert payload["work_states"] == states_response.json()
    else:
        assert states_response.status_code == 403, states_response.text
        assert payload["work_states"] is None

    redemptions_response = await client.get(
        f"/api/v1/rooms/{room_id}/redemptions?status=pending",
        headers=headers,
    )
    if role == "owner":
        assert redemptions_response.status_code == 200, redemptions_response.text
        assert payload["pending_redemptions"] == redemptions_response.json()["redemptions"]
    else:
        assert redemptions_response.status_code == 403, redemptions_response.text
        assert payload["pending_redemptions"] == []

    tasks_response = await client.get(f"/api/v1/rooms/{room_id}/tasks", headers=headers)
    assert tasks_response.status_code == 200, tasks_response.text
    expected_tasks = [
        _bootstrap_task_projection(task, encrypted=True)
        for task in tasks_response.json()["tasks"]
    ]
    assert payload["tasks"] == expected_tasks
    if tasks_response.json()["tasks"]:
        assert all(task["query"] == "" and task["result"] is None for task in payload["tasks"])


@pytest.mark.asyncio
async def test_bootstrap_lists_break_timestamp_ties_by_id(client, db):
    fixture = await _seed_bootstrap_room(
        db,
        "tied-order",
        role="owner",
        states=["working", "blocked", "idle"],
        removed_flags=[False, False, False],
        pending_count=3,
        task_count=3,
        tie_created_at=True,
    )
    older_member = User(
        id="z-older-member", username="older-member", display_name="Older member", user_type="human",
    )
    db.add(older_member)
    await db.flush()
    db.add(RoomPermission(
        room_id=fixture.room.id,
        user_id=older_member.id,
        role="member",
        created_at=datetime(2000, 1, 1, tzinfo=timezone.utc),
    ))
    await db.commit()

    prefix = f"/api/v1/rooms/{fixture.room.id}"
    headers = _headers(fixture.owner)
    response = await client.get(f"{prefix}/bootstrap", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()

    tied_member_ids = sorted([fixture.owner.id, *(seat.agent_user_id for seat in fixture.seats)])
    redemption_ids = sorted(redemption.id for redemption in fixture.redemptions)
    task_ids = sorted(task.id for task in fixture.tasks)
    lists = (
        ("permissions", "permissions", "members", "user_id", [older_member.id, *tied_member_ids]),
        ("pending_redemptions", "redemptions?status=pending", "redemptions", "id", redemption_ids),
        ("tasks", "tasks", "tasks", "id", task_ids),
    )
    for field, path, response_key, id_key, ids in lists:
        endpoint = await client.get(f"{prefix}/{path}", headers=headers)
        assert endpoint.status_code == 200, endpoint.text
        assert [item[id_key] for item in payload[field]] == ids, field
        expected = endpoint.json()[response_key]
        if field == "tasks":
            expected = [_bootstrap_task_projection(task, encrypted=True) for task in expected]
        assert payload[field] == expected


@pytest.mark.asyncio
@given(
    role=st.one_of(st.none(), st.sampled_from(("owner", "member", "viewer"))),
    pending_applicant=st.booleans(),
)
@settings(max_examples=50, **FIXTURE_PBT_SETTINGS)
async def test_bootstrap_preserves_room_error_shape_and_tenant_boundary(client, db, role, pending_applicant):
    label = uuid.uuid4().hex[:10]
    fixture = await _seed_bootstrap_room(
        db,
        f"a{label}",
        role="owner",
        states=["working", "blocked", "needs_review"],
        removed_flags=[False, False, False],
        pending_count=1,
        task_count=1,
    )
    other = await _seed_bootstrap_room(
        db,
        f"b{label}",
        role="owner",
        states=["working", "blocked", "needs_review"],
        removed_flags=[False, False, False],
        pending_count=1,
        task_count=1,
    )
    actor = _user(label, "boundary")
    db.add(actor)
    await db.flush()
    if role is not None and role != "owner":
        db.add(RoomPermission(room_id=fixture.room.id, user_id=actor.id, role=role, invited_by=fixture.owner.id))
    elif role == "owner":
        db.add(RoomPermission(room_id=fixture.room.id, user_id=actor.id, role="owner", invited_by=fixture.owner.id))
    if role is None and pending_applicant:
        db.add(RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=fixture.invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=actor.id,
            expires_at=fixture.invite.expires_at,
        ))
    await db.commit()

    headers = _headers(actor)
    expected = await client.get(f"/api/v1/rooms/{fixture.room.id}", headers=headers)
    response = await client.get(f"/api/v1/rooms/{fixture.room.id}/bootstrap", headers=headers)
    assert response.status_code == expected.status_code
    if role is None:
        assert response.json() == expected.json()
    else:
        payload = response.json()
        assert payload["room"]["id"] == fixture.room.id
        raw = json.dumps(payload, ensure_ascii=False)
        assert other.room.id not in raw
        assert all(redemption.id not in raw for redemption in other.redemptions)
        if role == "owner":
            assert len(payload["pending_redemptions"]) >= 1
        else:
            assert payload["pending_redemptions"] == []
        if role == "viewer":
            assert payload["work_states"] is None
        else:
            assert payload["work_states"] is not None

    cross_tenant = await client.get(f"/api/v1/rooms/{other.room.id}/bootstrap", headers=headers)
    cross_expected = await client.get(f"/api/v1/rooms/{other.room.id}", headers=headers)
    assert cross_tenant.status_code == cross_expected.status_code
    assert cross_tenant.json() == cross_expected.json()


@pytest.mark.asyncio
async def test_bootstrap_resolves_exact_active_room_name_like_room_detail(client, db):
    fixture = await _seed_bootstrap_room(
        db,
        uuid.uuid4().hex[:10],
        role="owner",
        states=["working", "idle", "blocked"],
        removed_flags=[False, False, False],
        pending_count=1,
        task_count=1,
    )
    headers = _headers(fixture.owner)
    by_id = await client.get(f"/api/v1/rooms/{fixture.room.id}/bootstrap", headers=headers)
    by_name = await client.get(f"/api/v1/rooms/{fixture.room.name}/bootstrap", headers=headers)
    detail_by_name = await client.get(f"/api/v1/rooms/{fixture.room.name}", headers=headers)
    assert by_id.status_code == 200, by_id.text
    assert by_name.status_code == detail_by_name.status_code
    assert by_name.json() == by_id.json()


@pytest.mark.asyncio
async def test_bootstrap_requires_authentication(client):
    response = await client.get(f"/api/v1/rooms/{uuid.uuid4()}/bootstrap")
    assert response.status_code == 401


def _keys_in(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _keys_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from _keys_in(item)


@pytest.mark.asyncio
@given(
    message_secret=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=12, max_size=32),
    settings_secret=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=12, max_size=32),
    password_secret=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=12, max_size=32),
    approval_secret=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=12, max_size=32),
    event_secret=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=12, max_size=32),
)
@settings(max_examples=50, **FIXTURE_PBT_SETTINGS)
async def test_bootstrap_never_serializes_hidden_plaintext_keys_or_secrets(
    client,
    db,
    message_secret,
    settings_secret,
    password_secret,
    approval_secret,
    event_secret,
):
    fixture = await _seed_bootstrap_room(
        db,
        uuid.uuid4().hex[:10],
        role="owner",
        states=["working", "idle", "blocked"],
        removed_flags=[False, False, False],
        pending_count=1,
        task_count=1,
    )
    fixture.owner.password_hash = password_secret
    fixture.room.settings_json = {"nested": {"secret": settings_secret}}
    db.add(Approval(
        id=str(uuid.uuid4()),
        room_id=fixture.room.id,
        requestor_id=fixture.seats[0].agent_user_id,
        title=approval_secret,
        description=approval_secret,
        status="pending",
    ))
    db.add(TaskEvent(
        id=str(uuid.uuid4()),
        task_id=fixture.tasks[0].id,
        event_seq=99,
        event_type="task_completed",
        payload={"secret": event_secret},
    ))
    await db.flush()
    await db.execute(insert(Message).values(
        id=str(uuid.uuid4()),
        room_id=fixture.room.id,
        room_seq=1,
        sender_id=fixture.owner.id,
        sender_type="human",
        content=message_secret,
        msg_type="text",
        created_at=datetime.now(timezone.utc),
    ))
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/bootstrap",
        headers=_headers(fixture.owner),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    raw = json.dumps(payload, ensure_ascii=False)
    for secret in (message_secret, settings_secret, password_secret, approval_secret, event_secret):
        assert secret not in raw
    keys = set(_keys_in(payload))
    assert "content" not in keys
    assert "password_hash" not in keys
    assert "private_key" not in keys
    assert "settings_json" not in keys
    assert set(payload) == BOOTSTRAP_KEYS


async def _seed_scaled_room(db, label: str, scale: int) -> SimpleNamespace:
    owner = _user(label, "scale-owner")
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"scale room {label}",
        transport="xmtp",
        xmtp_group_id=f"scale-group-{label}",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    invite = RoomInvite(
        token=f"scale-invite-{label}-{uuid.uuid4().hex[:8]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=[],
        expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        max_uses=128,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add(invite)
    base_time = datetime.now(timezone.utc)
    seats = []
    states = ("working", "blocked", "needs_review")
    for index in range(scale):
        member = _user(f"{label}-{index}", "scale-member")
        applicant = _user(f"{label}-{index}", "scale-applicant")
        agent = _user(f"{label}-{index}", "scale-agent", user_type="agent", owner_user_id=owner.id)
        db.add_all([member, applicant, agent])
        await db.flush()
        db.add_all([
            RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id),
            RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id),
        ])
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
            created_at=base_time - timedelta(seconds=index),
        )
        seats.append(seat)
        db.add(seat)
        db.add(RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=applicant.id,
            expires_at=invite.expires_at,
            created_at=base_time - timedelta(seconds=index),
        ))
        db.add(A2ATask(
            id=str(uuid.uuid4()),
            context_id=f"scale-context-{label}-{index}",
            source_agent="hub",
            target_agent=f"agent-{index}",
            query=f"scale visible question {label} {index}",
            status="completed",
            result={"visible": index},
            room_id=room.id,
            created_at=base_time - timedelta(seconds=index),
            completed_at=base_time - timedelta(seconds=index),
        ))
    await db.commit()
    for index, seat in enumerate(seats):
        await work_state.set_seat_work_state(room.id, seat.id, states[index % len(states)])
    return SimpleNamespace(owner=owner, room=room, seats=seats)


@pytest.mark.asyncio
async def test_bootstrap_sql_query_count_is_constant_and_beats_six_request_baseline(client, db):
    small = await _seed_scaled_room(db, "small", 1)
    large = await _seed_scaled_room(db, "large", 12)

    headers = _headers(small.owner)
    room_id = small.room.id
    with capture_sql() as legacy_statements:
        legacy_responses = [
            await client.get(f"/api/v1/rooms/{room_id}", headers=headers),
            await client.get(f"/api/v1/rooms/{room_id}/permissions", headers=headers),
            await client.get(f"/api/v1/rooms/{room_id}/seats", headers=headers),
            await client.get(f"/api/v1/rooms/{room_id}/seat-work-states", headers=headers),
            await client.get(f"/api/v1/rooms/{room_id}/redemptions?status=pending", headers=headers),
            await client.get(f"/api/v1/rooms/{room_id}/tasks", headers=headers),
        ]
    assert all(response.status_code == 200 for response in legacy_responses)
    legacy_count = len(legacy_statements)

    counts = {}
    for label, fixture in (("M=1", small), ("M=12", large)):
        with capture_sql() as statements:
            response = await client.get(
                f"/api/v1/rooms/{fixture.room.id}/bootstrap",
                headers=_headers(fixture.owner),
            )
        assert response.status_code == 200, response.text
        writes = [
            statement for statement in statements
            if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        ]
        assert writes == []
        counts[label] = len(statements)

    print(
        "room-bootstrap SQL query counts: "
        f"legacy six requests={legacy_count} bootstrap M=1={counts['M=1']} M=12={counts['M=12']}"
    )
    assert counts["M=1"] == counts["M=12"]
    assert counts["M=12"] <= 4
    assert legacy_count > counts["M=1"]
    assert len(response.json()["seats"]) == 12
    assert len(response.json()["pending_redemptions"]) == 12
    assert len(response.json()["tasks"]) == 12
