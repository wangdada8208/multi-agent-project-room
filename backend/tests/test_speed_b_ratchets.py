"""Speed-B query-count and round-trip ratchets.

These tests lock the home-summary fanout, cross-room work-state batching and
read-only message-history behavior. They use metadata fixtures only; the
secret-looking strings exist solely to prove that XMTP/task/approval payloads
never leave the Hub in summary responses.
"""
from __future__ import annotations

import json
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import event

from conftest import engine as test_engine, reset_work_state_circuit_for_tests, flush_work_states_for_tests
from app.activity.models import ActivityEvent
from app.a2a.models import A2ATask, TaskEvent
from app.agent import service as agent_service
from app.approval.models import Approval
from app.chat.models import Message
from app.core.security import create_access_token
from app.helper import service as helper_service
from app.helper import work_state
from app.helper.models import AgentSeat
from app.models.agent_card import AgentCardRecord
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User


class CountingFakeRedis:
    def __init__(self):
        self.data: dict[str, str] = {}
        self.mget_calls = 0
        self.get_calls = 0
        self.set_calls = 0
        self.delete_calls = 0

    async def ping(self):
        return True

    async def get(self, key):
        self.get_calls += 1
        return self.data.get(key)

    async def mget(self, keys):
        self.mget_calls += 1
        return [self.data.get(key) for key in keys]

    async def set(self, key, value, ex=None):
        self.set_calls += 1
        self.data[key] = value
        return True

    async def delete(self, *keys):
        self.delete_calls += 1
        deleted = 0
        for key in keys:
            deleted += int(self.data.pop(key, None) is not None)
        return deleted

    async def aclose(self):
        return None


@pytest.fixture(autouse=True)
def counting_work_state_redis(monkeypatch):
    work_state._fallback.clear()
    reset_work_state_circuit_for_tests()
    fake = CountingFakeRedis()

    async def get_fake():
        return fake

    monkeypatch.setattr(work_state, "_get_redis_async", get_fake)
    yield fake
    work_state._fallback.clear()
    reset_work_state_circuit_for_tests()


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


def auth_headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _address(index: int) -> str:
    return "0x" + f"{index + 1:040x}"


async def seed_speed_home(db, *, owner_name: str, room_count: int, include_activity: bool = True):
    """Seed one owner with rooms, seats, pending human redemptions and metadata activity."""
    now = datetime.now(timezone.utc)
    owner = User(
        id=str(uuid.uuid4()),
        username=f"{owner_name}-owner",
        display_name=f"{owner_name} owner",
        user_type="human",
    )
    applicant = User(
        id=str(uuid.uuid4()),
        username=f"{owner_name}-applicant",
        display_name=f"Real Applicant {owner_name}",
        user_type="human",
    )
    db.add_all([owner, applicant])
    await db.flush()
    rooms: list[Room] = []
    seats: list[AgentSeat] = []

    for index in range(room_count):
        transport = "hub" if index == 0 else "xmtp"
        room = Room(
            id=str(uuid.uuid4()),
            name=f"{owner_name} room {index}",
            description=f"room metadata {index}",
            created_by=owner.id,
            is_active=True,
            transport=transport,
            xmtp_group_id=None if transport == "hub" else f"group-{owner_name}-{index}",
            created_at=now - timedelta(minutes=index),
        )
        rooms.append(room)
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))

        agent = User(
            id=str(uuid.uuid4()),
            username=f"{owner_name}-agent-{index}",
            display_name=f"Speed Agent {owner_name} {index}",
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
            xmtp_address=_address(index),
            group_status="added" if index % 2 == 0 else "pending",
            source="invite",
            created_at=now - timedelta(minutes=index),
        )
        seats.append(seat)
        db.add(seat)

        invite = RoomInvite(
            token=f"{owner_name}-token-{index}-{uuid.uuid4().hex[:8]}",
            room_id=room.id,
            created_by=owner.id,
            proposed_scopes=[],
            expires_at=now + timedelta(days=2),
            max_uses=4,
            use_count=0,
            requires_approval=True,
            role="member",
        )
        db.add(invite)
        await db.flush()
        db.add(RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=applicant.id,
            expires_at=now + timedelta(days=1),
            created_at=now - timedelta(seconds=index),
        ))

        if include_activity:
            db.add(ActivityEvent(
                id=str(uuid.uuid4()),
                room_id=room.id,
                actor_kind="agent",
                actor_id=agent.id,
                kind="action_finished",
                status="ok",
                subject_id=f"subject-{index}",
                stream_seq=1,
                reported_by="speed-test",
                created_at=now - timedelta(seconds=index),
            ))
            task = A2ATask(
                id=f"{owner_name}-task-{index}",
                context_id=f"{owner_name}-context-{index}",
                source_agent="hub",
                target_agent="speed-agent",
                query="TASK_QUERY_SECRET_MUST_NOT_LEAK",
                status="completed",
                room_id=room.id,
                created_at=now - timedelta(seconds=index, minutes=1),
            )
            db.add(task)
            await db.flush()
            db.add(TaskEvent(
                id=f"{owner_name}-task-event-{index}",
                task_id=task.id,
                event_seq=1,
                event_type="task_completed",
                payload={"secret": "TASK_PAYLOAD_SECRET_MUST_NOT_LEAK"},
                created_at=now - timedelta(seconds=index, minutes=1),
            ))
            db.add(Approval(
                id=f"{owner_name}-approval-{index}",
                room_id=room.id,
                requestor_id=agent.id,
                title=(
                    "hub approval title"
                    if transport == "hub"
                    else "XMTP_APPROVAL_TITLE_SECRET_MUST_NOT_LEAK"
                ),
                description="APPROVAL_DESCRIPTION_SECRET_MUST_NOT_LEAK",
                status="pending",
                created_at=now - timedelta(seconds=index, minutes=2),
            ))

    await db.commit()
    return SimpleNamespace(owner=owner, applicant=applicant, rooms=rooms, seats=seats)


@pytest.mark.asyncio
async def test_home_summary_constant_sql_for_5_and_25_rooms_and_zero_xmtp_plaintext(client, db):
    small = await seed_speed_home(db, owner_name="speedsmall", room_count=5)
    large = await seed_speed_home(db, owner_name="speedlarge", room_count=25)

    query_counts = {}
    bodies = {}
    for label, fixture in (("small", small), ("large", large)):
        with capture_sql() as statements:
            response = await client.get("/api/v1/home-summary", headers=auth_headers(fixture.owner))
        assert response.status_code == 200, response.text
        query_counts[label] = len(statements)
        bodies[label] = response.json()

    assert query_counts["small"] <= 4
    assert query_counts["large"] <= 4
    assert query_counts["small"] == query_counts["large"]

    body = bodies["large"]
    room_ids = {room.id for room in large.rooms}
    assert {room["id"] for room in body["rooms"]} == room_ids
    assert set(body["room_summaries"]) == room_ids
    assert body["work_state_summary"] == {"working": 0, "blocked": 0, "needs_review": 0}

    sample = body["room_summaries"][large.rooms[1].id]
    assert sample["human_member_count"] == 1
    assert sample["seat_count"] == 1
    assert sample["total_seat_count"] == 1
    assert sample["seat_status_counts"]["pending"] == 1
    assert sample["pending_redemption_count"] == 1
    assert sample["pending_redemptions"][0]["redeemer_display_name"] == "Real Applicant speedlarge"
    assert sample["activity_summary"]["count"] >= 1
    assert sample["work_state_summary"] == {"working": 0, "blocked": 0, "needs_review": 0}
    assert sample["work_states"] == [{
        "seat_id": large.seats[1].id,
        "work_state": "idle",
        "updated_at": None,
    }]
    for summary in body["room_summaries"].values():
        for seat_state in summary["work_states"]:
            assert set(seat_state) == {"seat_id", "work_state", "updated_at"}
            assert seat_state["work_state"] in {"idle", "working", "blocked", "needs_review"}

    # The batched summary is a faithful tail of the existing per-room merged feed
    # for both a hub-cleartext room and an XMTP room.
    for room in (large.rooms[0], large.rooms[1]):
        feed = await client.get(f"/api/v1/rooms/{room.id}/activity?limit=5", headers=auth_headers(large.owner))
        assert feed.status_code == 200, feed.text
        assert body["room_summaries"][room.id]["activity_summary"]["items"] == feed.json()["items"]

    raw = json.dumps(body, ensure_ascii=False)
    for secret in (
        "XMTP_APPROVAL_TITLE_SECRET_MUST_NOT_LEAK",
        "APPROVAL_DESCRIPTION_SECRET_MUST_NOT_LEAK",
        "TASK_QUERY_SECRET_MUST_NOT_LEAK",
        "TASK_PAYLOAD_SECRET_MUST_NOT_LEAK",
    ):
        assert secret not in raw


@pytest.mark.asyncio
async def test_home_summary_enforces_room_work_state_and_redemption_boundaries(client, db):
    fixture = await seed_speed_home(db, owner_name="speedauthz", room_count=3, include_activity=False)
    viewer = User(id=str(uuid.uuid4()), username="speedauthz-viewer", display_name="Viewer", user_type="human")
    member = User(id=str(uuid.uuid4()), username="speedauthz-member", display_name="Member", user_type="human")
    outsider = User(id=str(uuid.uuid4()), username="speedauthz-outsider", display_name="Outsider", user_type="human")
    db.add_all([viewer, member, outsider])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=fixture.rooms[0].id, user_id=viewer.id, role="viewer", invited_by=fixture.owner.id),
        RoomPermission(room_id=fixture.rooms[1].id, user_id=member.id, role="member", invited_by=fixture.owner.id),
    ])
    await db.commit()

    states = ("working", "blocked", "needs_review")
    for index, seat in enumerate(fixture.seats):
        await work_state.set_seat_work_state(fixture.rooms[index].id, seat.id, states[index])

    viewer_response = await client.get("/api/v1/home-summary", headers=auth_headers(viewer))
    assert viewer_response.status_code == 200, viewer_response.text
    viewer_body = viewer_response.json()
    assert [room["id"] for room in viewer_body["rooms"]] == [fixture.rooms[0].id]
    assert viewer_body["work_state_summary"] == {"working": 0, "blocked": 0, "needs_review": 0}
    viewer_summary = viewer_body["room_summaries"][fixture.rooms[0].id]
    assert viewer_summary["work_state_summary"] is None
    assert viewer_summary["work_states"] is None
    assert viewer_summary["pending_redemption_count"] == 0
    assert viewer_summary["pending_redemptions"] == []
    assert viewer_summary["seat_count"] == 1
    assert viewer_summary["human_member_count"] == 2

    member_response = await client.get("/api/v1/home-summary", headers=auth_headers(member))
    assert member_response.status_code == 200, member_response.text
    member_body = member_response.json()
    assert [room["id"] for room in member_body["rooms"]] == [fixture.rooms[1].id]
    assert member_body["work_state_summary"] == {"working": 0, "blocked": 1, "needs_review": 0}
    assert member_body["room_summaries"][fixture.rooms[1].id]["work_state_summary"] == {
        "working": 0, "blocked": 1, "needs_review": 0
    }
    member_states = member_body["room_summaries"][fixture.rooms[1].id]["work_states"]
    assert len(member_states) == 1
    assert member_states[0]["seat_id"] == fixture.seats[1].id
    assert member_states[0]["work_state"] == "blocked"
    assert isinstance(member_states[0]["updated_at"], str)
    assert member_body["room_summaries"][fixture.rooms[1].id]["human_member_count"] == 2

    owner_response = await client.get("/api/v1/home-summary", headers=auth_headers(fixture.owner))
    assert owner_response.status_code == 200, owner_response.text
    owner_body = owner_response.json()
    assert owner_body["work_state_summary"] == {"working": 1, "blocked": 1, "needs_review": 1}
    assert [
        owner_body["room_summaries"][room.id]["work_states"][0]["work_state"]
        for room in fixture.rooms
    ] == ["working", "blocked", "needs_review"]

    outsider_response = await client.get("/api/v1/home-summary", headers=auth_headers(outsider))
    assert outsider_response.status_code == 200, outsider_response.text
    assert outsider_response.json() == {
        "rooms": [],
        "room_summaries": {},
        "work_state_summary": {"working": 0, "blocked": 0, "needs_review": 0},
    }


@pytest.mark.asyncio
async def test_cross_room_batch_preserves_dirty_mirror_writeback(db, monkeypatch, counting_work_state_redis):
    fixture = await seed_speed_home(db, owner_name="speedmirror", room_count=2, include_activity=False)

    async def no_redis():
        return None

    monkeypatch.setattr(work_state, "_get_redis_async", no_redis)
    refs = []
    for index, state in enumerate(("working", "blocked")):
        room = fixture.rooms[index]
        seat = fixture.seats[index]
        refs.append((room.id, seat.id))
        await work_state.set_seat_work_state(room.id, seat.id, state)

    async def restore_fake():
        return counting_work_state_redis

    monkeypatch.setattr(work_state, "_get_redis_async", restore_fake)
    counting_work_state_redis.mget_calls = 0
    counting_work_state_redis.get_calls = 0
    counting_work_state_redis.set_calls = 0

    records = await helper_service.get_seat_work_states_batch(refs)

    assert [records[ref].work_state for ref in refs] == ["working", "blocked"]
    assert counting_work_state_redis.mget_calls == 1
    assert counting_work_state_redis.get_calls == 2
    assert counting_work_state_redis.set_calls == 2


@pytest.mark.asyncio
async def test_cross_room_work_state_summary_uses_one_redis_mget(client, db, counting_work_state_redis):
    fixture = await seed_speed_home(db, owner_name="speedwork", room_count=15, include_activity=False)
    states = ("working", "blocked", "needs_review")
    for index, seat in enumerate(fixture.seats):
        await work_state.set_seat_work_state(fixture.rooms[index].id, seat.id, states[index % 3])

    counting_work_state_redis.mget_calls = 0
    counting_work_state_redis.get_calls = 0
    response = await client.get("/api/v1/seat-work-states/summary", headers=auth_headers(fixture.owner))

    assert response.status_code == 200, response.text
    assert response.json() == {"working": 5, "blocked": 5, "needs_review": 5}
    assert counting_work_state_redis.mget_calls == 1
    assert counting_work_state_redis.get_calls == 0


@pytest.mark.asyncio
async def test_legacy_message_read_executes_no_update_or_delete(client, db):
    owner = User(id=str(uuid.uuid4()), username="speed-message-owner", display_name="Messages", user_type="human")
    room = Room(id=str(uuid.uuid4()), name="speed legacy", created_by=owner.id, is_active=True, transport="hub")
    db.add(owner)
    await db.flush()
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    now = datetime.now(timezone.utc)
    for index in range(200):
        db.add(Message(
            room_id=room.id,
            sender_id=owner.id,
            sender_type="human",
            content=f"ratchet message {index}",
            msg_type="text",
            created_at=now - timedelta(minutes=200 - index),
        ))
    await db.commit()

    with capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/messages?limit=200",
            headers=auth_headers(owner),
        )

    assert response.status_code == 200, response.text
    assert len(response.json()["messages"]) == 200
    writes = [
        statement for statement in statements
        if re.match(r"^\s*(UPDATE|DELETE)\b", statement, flags=re.IGNORECASE)
    ]
    assert writes == []


@pytest.mark.asyncio
async def test_agent_listing_deduplicates_with_one_sql_statement(db):
    now = datetime.now(timezone.utc)
    db.add_all([
        AgentCardRecord(
            id=str(uuid.uuid4()),
            agent_name="SpeedBot",
            agent_card_url="local://speedbot-old",
            capabilities=[],
            skills=[],
            is_active=False,
            last_seen_at=now,
            created_at=now,
        ),
        AgentCardRecord(
            id=str(uuid.uuid4()),
            agent_name="speedbot",
            agent_card_url="local://speedbot",
            capabilities=[],
            skills=[],
            is_active=True,
            last_seen_at=now - timedelta(minutes=1),
            created_at=now - timedelta(minutes=1),
        ),
    ])
    await db.commit()

    with capture_sql() as statements:
        agents = await agent_service.list_agents(db)

    assert len(agents) == 1
    assert agents[0]["name"] == "speedbot"
    assert agents[0]["status"] == "online"
    assert len(statements) == 1
    assert statements[0].lstrip().upper().startswith("SELECT")
