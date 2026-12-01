"""Wave 42A approval SQL budgets, state-machine properties, and 422 redaction."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import Engine, event, func, select

from app.approval.models import ActionGrant, Approval
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

PBT_SETTINGS = {
    "deadline": None,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}


@contextmanager
def capture_sql():
    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str, kind: str, *, user_type: str = "human") -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w42-{kind}-{label}-{uuid.uuid4().hex[:8]}",
        display_name=f"{kind} {label}",
        user_type=user_type,
    )


async def _seed_approval_room(db, label: str, *, members: int, approvals: int):
    owner = _user(label, "owner")
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w42 approvals {label}",
        transport="hub",
        created_by=owner.id,
    )
    db.add(owner)
    await db.flush()
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    member_users = []
    for index in range(members):
        member = _user(f"{label}-{index}", "member")
        member_users.append(member)
        db.add(member)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id))
    now = datetime.now(timezone.utc)
    approval_rows = []
    for index in range(approvals):
        approval = Approval(
            id=str(uuid.uuid4()),
            room_id=room.id,
            requestor_id=owner.id,
            title=f"w42 approval {label} {index}",
            description="metadata-only fixture",
            status="pending",
            created_at=now,
        )
        approval_rows.append(approval)
        db.add(approval)
    await db.commit()
    return owner, member_users, room, approval_rows


@pytest.mark.asyncio
async def test_approvals_list_sql_count_is_constant_as_members_and_approvals_scale(client, db):
    small = await _seed_approval_room(db, "sql-small", members=1, approvals=1)
    large = await _seed_approval_room(db, "sql-large", members=12, approvals=50)

    counts = {}
    lengths = {}
    for label, fixture, limit in (("small", small, 50), ("large", large, 200)):
        owner, _members, room, _approval_rows = fixture
        with capture_sql() as statements:
            response = await client.get(
                f"/api/v1/rooms/{room.id}/approvals?limit={limit}",
                headers=_headers(owner),
            )
        assert response.status_code == 200, response.text
        counts[label] = len(statements)
        lengths[label] = len(response.json()["approvals"])

    print(f"approvals-list SQL query counts: small={counts['small']} large={counts['large']}")
    assert counts == {"small": 3, "large": 3}
    assert lengths == {"small": 1, "large": 50}


@pytest.mark.asyncio
async def test_approval_decision_sql_count_is_constant_and_bounded(client, db):
    small = await _seed_approval_room(db, "decision-small", members=1, approvals=1)
    large = await _seed_approval_room(db, "decision-large", members=12, approvals=50)
    counts = {}
    write_counts = {}
    for label, fixture in (("small", small), ("large", large)):
        owner, _members, _room, approvals = fixture
        with capture_sql() as statements:
            response = await client.post(
                f"/api/v1/approvals/{approvals[0].id}/approve",
                headers=_headers(owner),
                json={"decision": "approved"},
            )
        assert response.status_code == 200, response.text
        counts[label] = len(statements)
        write_counts[label] = sum(
            s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
            for s in statements
        )
    print(f"approval-decision SQL query counts: small={counts['small']} large={counts['large']}")
    assert counts == {"small": 4, "large": 4}
    assert write_counts == {"small": 2, "large": 2}


@pytest.mark.asyncio
@given(
    first=st.sampled_from(("approved", "rejected")),
    opposite=st.sampled_from(("approved", "rejected")),
    actor_kind=st.sampled_from(("owner", "member", "viewer", "outsider", "cross_member")),
    repeat_same=st.booleans(),
)
@settings(max_examples=30, **PBT_SETTINGS)
async def test_approval_state_machine_is_idempotent_and_rejects_opposite_or_unauthorized(
    client, db, first, opposite, actor_kind, repeat_same
):
    if opposite == first:
        opposite = "rejected" if first == "approved" else "approved"
    owner, members, room, approvals = await _seed_approval_room(db, uuid.uuid4().hex[:8], members=1, approvals=1)
    approval = approvals[0]
    viewer = _user("viewer", "viewer")
    outsider = _user("outsider", "outsider")
    cross_member = _user("cross", "cross")
    other_room = Room(id=str(uuid.uuid4()), name="other tenant", transport="hub")
    db.add_all([viewer, outsider, cross_member, other_room])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer", invited_by=owner.id),
        RoomPermission(room_id=other_room.id, user_id=cross_member.id, role="member", invited_by=owner.id),
    ])
    await db.commit()
    actors = {
        "owner": owner,
        "member": members[0],
        "viewer": viewer,
        "outsider": outsider,
        "cross_member": cross_member,
    }
    actor = actors[actor_kind]

    first_response = await client.post(
        f"/api/v1/approvals/{approval.id}/approve",
        headers=_headers(actor),
        json={"decision": first},
    )
    authorized = actor_kind in ("owner", "member")
    if not authorized:
        assert first_response.status_code == 403, first_response.text
        await db.refresh(approval)
        assert approval.status == "pending"
    else:
        assert first_response.status_code == 200, first_response.text
        assert first_response.json()["approval"]["status"] == first
        grant_count = await db.scalar(select(func.count()).select_from(ActionGrant).where(ActionGrant.approval_id == approval.id))
        assert grant_count == (1 if first == "approved" else 0)

        if repeat_same:
            repeated = await client.post(
                f"/api/v1/approvals/{approval.id}/approve",
                headers=_headers(actor),
                json={"decision": first},
            )
            assert repeated.status_code == 200, repeated.text
            assert repeated.json()["approval"]["status"] == first
            repeated_grants = await db.scalar(select(func.count()).select_from(ActionGrant).where(ActionGrant.approval_id == approval.id))
            assert repeated_grants == grant_count

        conflict = await client.post(
            f"/api/v1/approvals/{approval.id}/approve",
            headers=_headers(actor),
            json={"decision": opposite},
        )
        assert conflict.status_code == 409, conflict.text
        await db.refresh(approval)
        assert approval.status == first

    missing = await client.post(
        f"/api/v1/approvals/{uuid.uuid4()}/approve",
        headers=_headers(actor),
        json={"decision": first},
    )
    assert missing.status_code == 404, missing.text


async def _seed_plaintext_actor(db):
    owner = _user("redaction", "owner")
    agent = _user("redaction", "agent", user_type="agent")
    room = Room(id=str(uuid.uuid4()), name="w42 redaction", transport="hub", created_by=owner.id)
    db.add_all([owner, agent])
    await db.flush()
    db.add(room)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id),
        RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id),
    ])
    await db.commit()
    return owner, agent, room


@pytest.mark.asyncio
@given(
    secret=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=12, max_size=40),
    placement=st.sampled_from(("extra_key", "extra_value", "forbidden_scope")),
)
@settings(max_examples=24, **PBT_SETTINGS)
async def test_metadata_workflow_and_settings_422_never_echo_injected_text(client, db, secret, placement):
    owner, agent, room = await _seed_plaintext_actor(db)
    responses = []

    settings_body = {"settings": {}}
    if placement == "extra_key":
        settings_body[secret] = "x"
    elif placement == "extra_value":
        settings_body["settings"] = {secret: "x"}
    else:
        settings_body["settings"] = {"suggested_scopes": ["payment." + secret]}
    responses.append(await client.patch(
        f"/api/v1/rooms/{room.id}/settings",
        headers=_headers(owner),
        json=settings_body,
    ))

    heartbeat = {
        "seat_id": "seat-redaction",
        "work_state": "working",
        "phase_code": "editing",
        "current_action": "checking metadata",
        "next_step": "report status",
    }
    if placement == "extra_key":
        heartbeat[secret] = "x"
    else:
        heartbeat["content"] = secret
    responses.append(await client.post(
        f"/api/v1/rooms/{room.id}/workstreams/heartbeat",
        headers=_headers(owner),
        json=heartbeat,
    ))

    activity = {"events": []}
    if placement == "extra_key":
        activity[secret] = "x"
    else:
        activity["payload"] = secret
    responses.append(await client.post(
        f"/api/v1/rooms/{room.id}/activity",
        headers=_headers(agent),
        json=activity,
    ))

    for response in responses:
        assert response.status_code == 422, response.text
        raw = json.dumps(response.json(), ensure_ascii=False)
        assert secret not in raw
