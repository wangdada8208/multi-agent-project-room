"""Wave 71A production-shape read ratchets on real PostgreSQL.

The fixture intentionally uses hub-transport rooms because XMTP rooms must never
have Hub-side message rows.  The 1k-message history is table-scale evidence for
the read paths; the encrypted-room zero-plaintext properties live in
backend/tests/properties/test_zero_plaintext_props.py.
"""

from __future__ import annotations

import json
import os
import statistics
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import redis
from sqlalchemy import Engine, event, insert, select, update

from conftest import engine as test_engine

from app.a2a.models import A2ATask, TaskEvent
from app.activity.models import ActivityEvent
from app.approval.models import Approval
from app.chat.models import Message
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws import connection_manager as connection_manager_module
from app.ws.connection_manager import ConnectionManager

pytestmark = pytest.mark.skipif(
    test_engine.dialect.name != "postgresql",
    reason="Wave 71A production-shape perf ratchet requires real PostgreSQL",
)

_MESSAGE_SECRET = "W71A_CHAT_BODY_MUST_NOT_LEAK"
_APPROVAL_SECRET = "W71A_APPROVAL_DESCRIPTION_MUST_NOT_LEAK"
_TASK_PAYLOAD_SECRET = "W71A_TASK_EVENT_PAYLOAD_MUST_NOT_LEAK"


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


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _address(seed: int) -> str:
    return "0x" + f"{seed + 1:040x}"


async def seed_wave71a_shape(
    db,
    *,
    label: str,
    room_count: int,
    seats_per_room: int,
    messages_per_room: int,
):
    """Bulk-seed one account shape without tripping per-row ORM insertion cost."""
    base = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    unique = uuid.uuid4().hex[:8]
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w71a-{label}-owner-{unique}",
        display_name=f"w71a {label} owner",
        user_type="human",
    )
    member = User(
        id=str(uuid.uuid4()),
        username=f"w71a-{label}-member-{unique}",
        display_name=f"w71a {label} member",
        user_type="human",
    )
    db.add_all([owner, member])
    await db.flush()

    agents = []
    for seat_index in range(seats_per_room):
        agent = User(
            id=str(uuid.uuid4()),
            username=f"w71a-{label}-agent-{seat_index}-{unique}",
            display_name=f"w71a {label} agent {seat_index}",
            user_type="agent",
            owner_user_id=owner.id,
        )
        agents.append(agent)
    db.add_all(agents)
    await db.flush()

    rooms: list[Room] = []
    for room_index in range(room_count):
        room = Room(
            id=str(uuid.uuid4()),
            name=f"w71a {label} room {room_index}",
            description="production-shape metadata fixture",
            created_by=owner.id,
            is_active=True,
            transport="hub",
            created_at=base - timedelta(minutes=room_index),
        )
        db.add(room)
        await db.flush()
        db.add_all([
            RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id),
            RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id),
        ])
        rooms.append(room)
    await db.flush()

    seat_rows = []
    invite_rows = []
    redemption_rows = []
    approval_rows = []
    activity_rows = []
    task_rows = []
    task_event_rows = []
    for room_index, room in enumerate(rooms):
        for seat_index, agent in enumerate(agents):
            seat_rows.append({
                "id": str(uuid.uuid4()),
                "helper_id": None,
                "agent_user_id": agent.id,
                "room_id": room.id,
                "agent_key": f"manual:{label}:{room_index}:{seat_index}:{unique}",
                "kind": "cloud-agent",
                "xmtp_address": _address(room_index * 100 + seat_index),
                "group_status": "added" if seat_index % 2 else "pending",
                "source": "invite",
                "created_at": base - timedelta(seconds=seat_index),
            })

        invite_token = f"w71a{label}{room_index}{uuid.uuid4().hex[:20]}"
        invite_rows.append({
            "token": invite_token,
            "room_id": room.id,
            "created_by": owner.id,
            "proposed_scopes": ["calendar.read"],
            "expires_at": base + timedelta(days=2),
            "max_uses": 20,
            "use_count": 0,
            "requires_approval": True,
            "role": "member",
            "created_at": base - timedelta(seconds=room_index),
        })
        for redemption_index in range(3):
            redemption_rows.append({
                "id": str(uuid.uuid4()),
                "token": invite_token,
                "kind": "human",
                "status": "pending",
                "redeemer_address": _address(10_000 + room_index * 10 + redemption_index),
                "expires_at": base + timedelta(days=1),
                "created_at": base - timedelta(seconds=redemption_index),
            })

        for approval_index in range(3):
            approval_rows.append({
                "id": str(uuid.uuid4()),
                "room_id": room.id,
                "requestor_id": owner.id,
                "title": f"metadata approval {room_index}-{approval_index}",
                "description": _APPROVAL_SECRET,
                "status": "pending",
                "risk_level": "low",
                "created_at": base - timedelta(seconds=approval_index),
            })

        activity_count = max(3, min(100, messages_per_room // 10))
        for activity_index in range(activity_count):
            activity_rows.append({
                "id": str(uuid.uuid4()),
                "room_id": room.id,
                "actor_kind": "agent",
                "actor_id": agents[activity_index % len(agents)].id,
                "kind": "action_finished",
                "app": "shell",
                "status": "ok",
                "subject_id": f"w71a-{label}-{room_index}-{activity_index}",
                "stream_seq": activity_index,
                "reported_by": "wave71a",
                "created_at": base - timedelta(seconds=activity_index),
            })

        task_count = max(3, min(60, messages_per_room // 20))
        for task_index in range(task_count):
            task_id = f"w71a-{label}-task-{room_index}-{task_index}-{unique}"
            task_rows.append({
                "id": task_id,
                "context_id": f"w71a-{label}-ctx-{room_index}-{task_index}-{unique}",
                "source_agent": "hub",
                "target_agent": agents[task_index % len(agents)].id,
                "query": f"bounded metadata query {room_index}-{task_index}",
                "status": "completed",
                "result": {"summary": f"metadata result {task_index}"},
                "room_id": room.id,
                "event_seq": 1,
                "created_at": base - timedelta(minutes=1, seconds=task_index),
            })
            task_event_rows.append({
                "id": str(uuid.uuid4()),
                "task_id": task_id,
                "event_seq": 1,
                "event_type": "task_completed",
                "payload": {"secret": _TASK_PAYLOAD_SECRET},
                "created_at": base - timedelta(minutes=1, seconds=task_index),
            })

        message_rows = []
        for message_index in range(messages_per_room):
            sender = owner if message_index % 2 == 0 else member
            message_rows.append({
                "id": str(uuid.uuid4()),
                "room_id": room.id,
                "sender_id": sender.id,
                "sender_type": "human",
                "sender_name": sender.display_name,
                "content": f"{_MESSAGE_SECRET} {room_index}-{message_index} " + "x" * 80,
                "msg_type": "text",
                "room_seq": message_index + 1,
                "created_at": base - timedelta(seconds=messages_per_room - message_index),
            })
        if message_rows:
            await db.execute(insert(Message), message_rows)
            await db.execute(
                update(Room).where(Room.id == room.id).values(message_seq=messages_per_room)
            )

    if seat_rows:
        await db.execute(insert(AgentSeat), seat_rows)
    if invite_rows:
        await db.execute(insert(RoomInvite), invite_rows)
    if redemption_rows:
        await db.execute(insert(RoomInviteRedemption), redemption_rows)
    if approval_rows:
        await db.execute(insert(Approval), approval_rows)
    if activity_rows:
        await db.execute(insert(ActivityEvent), activity_rows)
    if task_rows:
        await db.execute(insert(A2ATask), task_rows)
    if task_event_rows:
        await db.execute(insert(TaskEvent), task_event_rows)
    await db.commit()
    return SimpleNamespace(owner=owner, member=member, agents=agents, rooms=rooms, primary=rooms[0])


async def _measure_get(client, path: str, headers: dict[str, str], *, repeat: int = 5):
    warm = await client.get(path, headers=headers)
    assert warm.status_code == 200, warm.text
    with capture_sql() as statements:
        counted = await client.get(path, headers=headers)
    assert counted.status_code == 200, counted.text
    durations = []
    sizes = []
    for _ in range(repeat):
        started = time.perf_counter_ns()
        response = await client.get(path, headers=headers)
        durations.append((time.perf_counter_ns() - started) / 1_000_000)
        assert response.status_code == 200, response.text
        sizes.append(len(response.content))
    return {
        "path": path,
        "sql": len(statements),
        "bytes": statistics.median(sizes),
        "median_ms": statistics.median(durations),
        "min_ms": min(durations),
        "max_ms": max(durations),
        "body": counted.text,
        "json": counted.json(),
    }


def _assert_no_fixture_plaintext(body: str) -> None:
    assert _MESSAGE_SECRET not in body
    assert _APPROVAL_SECRET not in body
    assert _TASK_PAYLOAD_SECRET not in body


@pytest.mark.asyncio
async def test_wave71a_prod_shape_sql_payload_and_latency_ratchets(client, db):
    redis_url = os.environ.get("MAPR_TEST_REDIS_URL", "")
    if redis_url:
        assert redis.Redis.from_url(redis_url).ping() is True

    shapes = {
        1: await seed_wave71a_shape(
            db, label="s1", room_count=1, seats_per_room=1, messages_per_room=20
        ),
        5: await seed_wave71a_shape(
            db, label="s5", room_count=5, seats_per_room=5, messages_per_room=200
        ),
        25: await seed_wave71a_shape(
            db, label="s25", room_count=25, seats_per_room=20, messages_per_room=1000
        ),
    }
    for fixture in shapes.values():
        room_ids = {room.id for room in fixture.rooms}
        seeded_messages = await db.scalar(
            select(Message.id).where(Message.room_id == fixture.primary.id).limit(1)
        )
        assert seeded_messages is not None
        assert len(room_ids) == len(fixture.rooms)

    measurements: dict[str, dict[int, dict]] = {
        "home-summary": {},
        "bootstrap": {},
        "approvals": {},
        "rooms": {},
    }
    for scale, fixture in shapes.items():
        headers = _headers(fixture.owner)
        endpoints = {
            "home-summary": "/api/v1/home-summary",
            "bootstrap": f"/api/v1/rooms/{fixture.primary.id}/bootstrap",
            "approvals": "/api/v1/approvals",
            "rooms": "/api/v1/rooms",
        }
        for name, path in endpoints.items():
            result = await _measure_get(client, path, headers)
            measurements[name][scale] = {
                key: value for key, value in result.items() if key not in {"body", "json", "path"}
            }
            _assert_no_fixture_plaintext(result["body"])

        home = measurements["home-summary"][scale]
        assert home["sql"] <= 6
        assert measurements["bootstrap"][scale]["sql"] <= 7
        assert measurements["approvals"][scale]["sql"] <= 4
        assert measurements["rooms"][scale]["sql"] <= 5

        home_payload = (await client.get("/api/v1/home-summary", headers=headers)).json()
        assert len(home_payload["rooms"]) == scale
        summary = home_payload["room_summaries"][fixture.primary.id]
        assert len(summary["seats"]) == len(fixture.agents)
        assert summary["seat_count"] == len(fixture.agents)

    for name, budget in (("home-summary", 6), ("bootstrap", 7), ("approvals", 4), ("rooms", 5)):
        counts = {scale: row["sql"] for scale, row in measurements[name].items()}
        assert len(set(counts.values())) == 1, f"{name} SQL count scales with rows: {counts}"
        assert counts[25] <= budget

    print("wave71a-prod-shape-measurements=" + json.dumps(measurements, sort_keys=True))


class _PerformanceSocket:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.json_payloads: list[dict] = []
        self.closed: list[int] = []

    async def accept(self) -> None:
        return None

    async def send_text(self, text: str) -> None:
        self.texts.append(text)

    async def send_json(self, payload: dict) -> None:
        self.json_payloads.append(payload)
        self.texts.append(connection_manager_module._encode_payload(payload))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed.append(code)


def _message_frame(content: str = "wave71a websocket fanout payload") -> dict:
    return {
        "type": "message",
        "message": {
            "id": "w71a-message-id",
            "room_id": "w71a-room-id",
            "room_seq": 998,
            "sender_id": "w71a-sender",
            "sender_type": "human",
            "sender_name": "Wave71A Sender",
            "content": content,
            "msg_type": "text",
            "parent_id": None,
            "created_at": "2026-12-05T00:00:00+00:00",
        },
    }


def _presence_frame() -> dict:
    return {
        "type": "presence_snapshot",
        "online_count": 2,
        "truncated": False,
        "participants": [
            {
                "sender_id": f"user-{index}",
                "sender_name": f"User {index}",
                "sender_type": "human",
                "joined_at": "2026-12-05T00:00:00+00:00",
                "last_seen_at": "2026-12-05T00:01:00+00:00",
                "connection_count": 1,
            }
            for index in range(2)
        ],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("subscriber_count", [20, 50])
async def test_wave71a_broadcast_encodes_one_frame_once(monkeypatch, subscriber_count):
    manager = ConnectionManager()
    sockets = [_PerformanceSocket() for _ in range(subscriber_count)]
    for index, websocket in enumerate(sockets):
        await manager.connect("w71a-room", websocket)
        manager.register(websocket, "w71a-room", f"user-{index}", f"conn-{index}")

    original_dumps = connection_manager_module.json.dumps
    calls = 0

    def counting_dumps(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original_dumps(*args, **kwargs)

    monkeypatch.setattr(connection_manager_module.json, "dumps", counting_dumps)
    samples = []
    frames = []
    for frame_index in range(20):
        frame = _message_frame(f"x{frame_index}" + "x" * 180)
        frames.append(frame)
        started = time.perf_counter_ns()
        await manager.broadcast("w71a-room", frame)
        samples.append((time.perf_counter_ns() - started) / 1_000_000)

    assert calls == 20
    expected_texts = [
        original_dumps(frame, separators=(",", ":"), ensure_ascii=False)
        for frame in frames
    ]
    assert all(websocket.texts == expected_texts for websocket in sockets)
    assert all(websocket.json_payloads == [] for websocket in sockets)
    print(
        "wave71a-ws-optimized="
        + json.dumps({
            "subscribers": subscriber_count,
            "frames": 20,
            "dumps_total": calls,
            "dumps_per_frame": calls / 20,
            "median_ms": statistics.median(samples),
            "bytes": len(expected_texts[0].encode()),
        }, sort_keys=True)
    )


@pytest.mark.asyncio
async def test_wave71a_checked_fanout_reuses_equal_message_frame_and_detects_mutation(monkeypatch):
    manager = ConnectionManager()
    first = _PerformanceSocket()
    second = _PerformanceSocket()
    async def authorized():
        return True

    for index, websocket in enumerate((first, second)):
        await manager.connect("w71a-room", websocket)
        manager.register(websocket, "w71a-room", f"user-{index}", f"conn-{index}")
        manager.set_authorization_check(websocket, authorized)

    original_dumps = connection_manager_module.json.dumps
    calls = 0

    def counting_dumps(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original_dumps(*args, **kwargs)

    monkeypatch.setattr(connection_manager_module.json, "dumps", counting_dumps)
    payload = _message_frame("stable body")
    independently_built_copy = _message_frame("stable body")
    assert payload is not independently_built_copy
    assert payload["message"] is not independently_built_copy["message"]

    assert await manager.send_checked(first, payload) is True
    assert await manager.send_checked(second, independently_built_copy) is True
    assert calls == 1
    assert first.texts == second.texts

    changed_message = _message_frame("changed body")
    changed_message["message"]["id"] = "w71a-other-message-id"
    assert await manager.send_checked(second, changed_message) is True
    assert calls == 2
    assert "changed body" in second.texts[-1]
    assert "stable body" not in second.texts[-1]

    parent_changed = _message_frame("stable body")
    parent_changed["message"]["parent_id"] = "w71a-parent-id"
    assert await manager.send_checked(second, parent_changed) is True
    assert calls == 3
    assert '"parent_id":"w71a-parent-id"' in second.texts[-1]

    missing_optional_field = _message_frame("stable body")
    del missing_optional_field["message"]["parent_id"]
    assert await manager.send_checked(second, missing_optional_field) is True
    assert calls == 4
    assert '"parent_id"' not in second.texts[-1]

    same_length_changed = _message_frame("stable body")
    same_length_changed["message"]["content"] = "b" * len("stable body")
    assert await manager.send_checked(second, same_length_changed) is True
    assert calls == 5
    assert json.loads(second.texts[-1])["message"]["content"] == "b" * len("stable body")

    with_client_request_id = _message_frame("stable body")
    with_client_request_id["client_request_id"] = "req-1"
    assert await manager.send_checked(second, with_client_request_id) is True
    assert calls == 6
    assert json.loads(second.texts[-1])["client_request_id"] == "req-1"


@pytest.mark.asyncio
async def test_wave71a_checked_fanout_reuses_equal_presence_frame(monkeypatch):
    manager = ConnectionManager()
    first = _PerformanceSocket()
    second = _PerformanceSocket()

    async def authorized():
        return True

    for index, websocket in enumerate((first, second)):
        await manager.connect("w71a-room", websocket)
        manager.register(websocket, "w71a-room", f"user-{index}", f"conn-{index}")
        manager.set_authorization_check(websocket, authorized)

    original_dumps = connection_manager_module.json.dumps
    calls = 0

    def counting_dumps(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original_dumps(*args, **kwargs)

    monkeypatch.setattr(connection_manager_module.json, "dumps", counting_dumps)
    assert await manager.send_checked(first, _presence_frame()) is True
    assert await manager.send_checked(second, _presence_frame()) is True
    assert calls == 1
    assert first.texts == second.texts

    changed = _presence_frame()
    changed["participants"][0]["last_seen_at"] = "2026-12-05T00:02:00+00:00"
    assert await manager.send_checked(second, changed) is True
    assert calls == 2
    assert "00:02:00" in second.texts[-1]
