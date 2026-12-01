"""Wave 50A hotspot SQL-count ratchets.

The counts include authentication and authorization queries because those are
part of the request round trips a user waits on. Fixtures deliberately scale
rows, not just table presence, so an N+1 or per-row fanout cannot hide behind
a one-row fixture.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import event

from conftest import engine as test_engine
from app.a2a.models import A2ATask, TaskEvent
from app.activity.models import ActivityCheckpoint, ActivityEvent
from app.approval.models import Approval
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_permission import RoomPermission
from app.models.user import User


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


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _address(index: int) -> str:
    return "0x" + f"{index + 1:040x}"


async def seed_wave50a_hotspot(
    db,
    label: str,
    *,
    room_count: int,
    seat_count: int,
    activity_count: int,
    invite_count: int,
):
    now = datetime.now(timezone.utc)
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w50-{label}-owner-{uuid.uuid4().hex[:8]}",
        display_name=f"w50 {label} owner",
        user_type="human",
    )
    db.add(owner)
    await db.flush()

    rooms: list[Room] = []
    for room_index in range(room_count):
        room = Room(
            id=str(uuid.uuid4()),
            name=f"w50 {label} room {room_index}",
            description="metadata-only fixture",
            created_by=owner.id,
            is_active=True,
            transport="xmtp",
            created_at=now - timedelta(minutes=room_index),
        )
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
        rooms.append(room)
    primary = rooms[0]

    seats: list[AgentSeat] = []
    for index in range(seat_count):
        agent = User(
            id=str(uuid.uuid4()),
            username=f"w50-{label}-agent-{index}-{uuid.uuid4().hex[:6]}",
            display_name=f"w50 {label} agent {index}",
            user_type="agent",
            owner_user_id=owner.id,
        )
        db.add(agent)
        await db.flush()
        seat = AgentSeat(
            id=str(uuid.uuid4()),
            helper_id=None,
            agent_user_id=agent.id,
            room_id=primary.id,
            agent_key=f"manual:{uuid.uuid4()}",
            kind="cloud-agent",
            xmtp_address=_address(index),
            group_status="added" if index % 2 else "pending",
            source="invite",
            created_at=now - timedelta(seconds=index),
        )
        seats.append(seat)
        db.add(seat)

    for index in range(activity_count):
        db.add(ActivityEvent(
            id=str(uuid.uuid4()),
            room_id=primary.id,
            actor_kind="agent",
            actor_id=f"agent-{index % 3}",
            kind="action_finished",
            app="shell",
            status="ok",
            subject_id=f"subject-{index}",
            stream_seq=index,
            reported_by="wave50a",
            created_at=now - timedelta(seconds=index),
        ))

    task_count = max(1, activity_count // 4)
    for index in range(task_count):
        task = A2ATask(
            id=f"w50-{label}-task-{index}-{uuid.uuid4().hex[:6]}",
            context_id=f"w50-{label}-context-{index}",
            source_agent="hub",
            target_agent="agent",
            query="TASK_QUERY_SECRET_MUST_NOT_LEAK",
            status="completed",
            room_id=primary.id,
            created_at=now - timedelta(seconds=index),
        )
        db.add(task)
        await db.flush()
        db.add(TaskEvent(
            id=f"w50-{label}-task-event-{index}-{uuid.uuid4().hex[:6]}",
            task_id=task.id,
            event_seq=1,
            event_type="task_completed",
            payload={"secret": "TASK_PAYLOAD_SECRET_MUST_NOT_LEAK"},
            created_at=now - timedelta(seconds=index),
        ))
        db.add(Approval(
            id=f"w50-{label}-approval-{index}-{uuid.uuid4().hex[:6]}",
            room_id=primary.id,
            requestor_id=owner.id,
            title="APPROVAL_TITLE_SECRET_MUST_NOT_LEAK",
            description="APPROVAL_DESCRIPTION_SECRET_MUST_NOT_LEAK",
            status="pending",
            created_at=now - timedelta(seconds=index),
        ))

    for stream in range(2):
        for seq in range(2):
            db.add(ActivityCheckpoint(
                id=str(uuid.uuid4()),
                room_id=primary.id,
                stream_id=f"w50-{label}-stream-{stream}",
                signer_address=_address(100 + stream),
                head_seq=seq,
                head_hash=f"{seq:064x}",
                entry_count=seq + 1,
                signature="0x" + "ab" * 65,
                reported_by="wave50a",
                checkpoint_at=now - timedelta(seconds=seq),
                created_at=now - timedelta(seconds=seq),
            ))

    invites: list[RoomInvite] = []
    for index in range(invite_count):
        invite = RoomInvite(
            token=f"w50invite{label[:4]}{index}{uuid.uuid4().hex[:20]}",
            room_id=primary.id,
            created_by=owner.id,
            proposed_scopes=["calendar.read"],
            expires_at=now + timedelta(days=1),
            max_uses=8,
            use_count=0,
            requires_approval=True,
            role="member",
            created_at=now - timedelta(seconds=index),
        )
        invites.append(invite)
        db.add(invite)

    await db.commit()
    return SimpleNamespace(owner=owner, rooms=rooms, primary=primary, seats=seats, invites=invites)


async def _small_large_fixtures(db):
    small = await seed_wave50a_hotspot(
        db, "sqlsmall", room_count=2, seat_count=2, activity_count=5, invite_count=1
    )
    large = await seed_wave50a_hotspot(
        db, "sqllarge", room_count=8, seat_count=25, activity_count=40, invite_count=12
    )
    return {"small": small, "large": large}


@pytest.mark.asyncio
async def test_room_activity_feed_sql_count_is_constant_at_four(client, db):
    fixtures = await _small_large_fixtures(db)
    counts = {}
    response_facts = {}

    for label, fixture in fixtures.items():
        with capture_sql() as statements:
            response = await client.get(
                f"/api/v1/rooms/{fixture.primary.id}/activity",
                headers=_headers(fixture.owner),
            )
        assert response.status_code == 200, response.text
        counts[label] = len(statements)
        payload = response.json()
        response_facts[label] = (payload["count"], len(payload["checkpoints"]))
        raw = response.text
        assert "TASK_QUERY_SECRET_MUST_NOT_LEAK" not in raw
        assert "TASK_PAYLOAD_SECRET_MUST_NOT_LEAK" not in raw
        assert "APPROVAL_TITLE_SECRET_MUST_NOT_LEAK" not in raw
        assert "APPROVAL_DESCRIPTION_SECRET_MUST_NOT_LEAK" not in raw

    print(f"room-activity SQL query counts: small={counts['small']} large={counts['large']}")
    assert counts == {"small": 4, "large": 4}
    assert response_facts["large"][0] > response_facts["small"][0]
    assert response_facts["large"][1] == response_facts["small"][1] == 2


@pytest.mark.asyncio
async def test_create_room_invite_sql_count_is_constant_at_three(client, db):
    fixtures = await _small_large_fixtures(db)
    counts = {}

    for label, fixture in fixtures.items():
        with capture_sql() as statements:
            response = await client.post(
                f"/api/v1/rooms/{fixture.primary.id}/invites",
                headers=_headers(fixture.owner),
                json={
                    "proposed_scopes": ["calendar.read"],
                    "expires_hours": 24,
                    "max_uses": 4,
                    "requires_approval": True,
                    "role": "member",
                },
            )
        assert response.status_code == 200, response.text
        counts[label] = len(statements)
        invite = response.json()["invite"]
        assert invite["token"]
        assert invite["room_id"] == fixture.primary.id
        assert invite["max_uses"] == 4
        assert invite["use_count"] == 0
        assert invite["requires_approval"] is True
        assert invite["role"] == "member"
        assert invite["created_at"]

    print(f"create-invite SQL query counts: small={counts['small']} large={counts['large']}")
    assert counts == {"small": 3, "large": 3}


@pytest.mark.asyncio
async def test_room_seats_sql_count_is_constant_at_three(client, db):
    fixtures = await _small_large_fixtures(db)
    counts = {}
    lengths = {}

    for label, fixture in fixtures.items():
        with capture_sql() as statements:
            response = await client.get(
                f"/api/v1/rooms/{fixture.primary.id}/seats",
                headers=_headers(fixture.owner),
            )
        assert response.status_code == 200, response.text
        counts[label] = len(statements)
        rows = response.json()
        lengths[label] = len(rows)
        assert {row["seat_id"] for row in rows} == {seat.id for seat in fixture.seats}
        assert all(row["room_id"] == fixture.primary.id for row in rows)
        assert all(row["owner_user_id"] == fixture.owner.id for row in rows)

    print(f"room-seats SQL query counts: small={counts['small']} large={counts['large']}")
    assert counts == {"small": 3, "large": 3}
    assert lengths == {"small": 2, "large": 25}
