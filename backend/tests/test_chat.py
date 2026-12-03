"""Test room API and message service."""

import asyncio
import pytest
import uuid
from datetime import datetime, timedelta, timezone
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import test_session as sessions
from app.chat.models import Message
from app.models.room import Room
from app.models.user import User
from app.chat.service import save_message, list_messages


@pytest.mark.asyncio
async def test_create_and_list_rooms(client: AsyncClient, auth_headers: dict[str, str]):
    """Create a room then list it."""
    resp = await client.get("/api/v1/rooms", headers=auth_headers)
    assert resp.status_code == 200
    assert len(resp.json()["rooms"]) == 0

    resp = await client.post(
        "/api/v1/rooms",
        json={"name": "Test Room", "description": "A test room"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    room = resp.json()["room"]
    assert room["name"] == "Test Room"
    room_id = room["id"]

    resp = await client.get("/api/v1/rooms", headers=auth_headers)
    assert len(resp.json()["rooms"]) == 1

    resp = await client.get(f"/api/v1/rooms/{room_id}", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["room"]["name"] == "Test Room"


@pytest.mark.asyncio
async def test_room_not_found(client: AsyncClient, auth_headers: dict[str, str]):
    """Getting a non-existent room returns 404."""
    resp = await client.get("/api/v1/rooms/non-existent", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_rooms_require_auth(client: AsyncClient):
    resp = await client.get("/api/v1/rooms")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_message_service(db: AsyncSession):
    """Test chat service functions directly."""
    user = User(id=str(uuid.uuid4()), username="testuser", display_name="Test")
    room = Room(name="Service Test", transport="hub")
    db.add(user)
    db.add(room)
    await db.commit()

    msg = await save_message(
        db=db,
        room_id=room.id,
        sender_id=user.id,
        sender_type="human",
        content="Service layer test",
        msg_type="task",
    )
    assert msg.content == "Service layer test"
    assert msg.msg_type == "task"

    msgs = await list_messages(db=db, room_id=room.id)
    assert len(msgs) == 1
    assert msgs[0].id == msg.id


@pytest.mark.asyncio
async def test_message_types(db: AsyncSession):
    """All message types should be saveable."""
    import uuid
    user = User(id=str(uuid.uuid4()), username="msgtester", display_name="MsgTester")
    room = Room(name="Msg Types", transport="hub")
    db.add(user)
    db.add(room)
    await db.commit()

    for msg_type in ["text", "system", "task", "proposal", "report", "approval_request"]:
        msg = await save_message(
            db=db, room_id=room.id, sender_id=user.id,
            sender_type="human", content=f"Type: {msg_type}", msg_type=msg_type,
        )
        assert msg.msg_type == msg_type


@pytest.mark.asyncio
async def test_message_retention_read_filters_without_physical_delete(db: AsyncSession):
    """Reads hide expired rows while the explicit janitor owns physical deletion."""
    user = User(id=str(uuid.uuid4()), username="retention", display_name="Retention")
    room = Room(name="Retention", transport="hub")
    db.add(user)
    db.add(room)
    await db.commit()

    old_msg = Message(
        room_id=room.id,
        sender_id=user.id,
        sender_type="human",
        content="expired",
        msg_type="text",
        created_at=datetime.now(timezone.utc) - timedelta(days=16),
    )
    fresh_msg = Message(
        room_id=room.id,
        sender_id=user.id,
        sender_type="human",
        content="fresh",
        msg_type="text",
        created_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db.add_all([old_msg, fresh_msg])
    await db.commit()

    messages = await list_messages(db=db, room_id=room.id)
    assert [message.content for message in messages] == ["fresh"]

    # The read path is retention-filtered but write-free: the expired row is
    # still physically present until the explicit cleanup/janitor pass runs.
    result = await db.execute(select(Message).where(Message.id == old_msg.id))
    assert result.scalars().first() is not None

    from app.chat.service import cleanup_expired_messages
    assert await cleanup_expired_messages() == 1
    result = await db.execute(select(Message).where(Message.id == old_msg.id))
    assert result.scalars().first() is None
    result = await db.execute(select(Message).where(Message.id == fresh_msg.id))
    assert result.scalars().first() is not None
    assert await cleanup_expired_messages() == 0


@pytest.mark.asyncio
async def test_message_history_returns_latest_page_oldest_first(db: AsyncSession):
    """Refresh history should show the newest retained messages, oldest to newest."""
    user = User(id=str(uuid.uuid4()), username="latest", display_name="Latest")
    room = Room(name="Latest", transport="hub")
    db.add(user)
    db.add(room)
    await db.commit()

    now = datetime.now(timezone.utc)
    db.add_all(
        [
            Message(
                room_id=room.id,
                sender_id=user.id,
                sender_type="human",
                content=f"message-{index}",
                msg_type="text",
                created_at=now + timedelta(minutes=index),
            )
            for index in range(5)
        ]
    )
    await db.commit()

    messages = await list_messages(db=db, room_id=room.id, page=1, limit=3)
    assert [message.content for message in messages] == [
        "message-2",
        "message-3",
        "message-4",
    ]


@pytest.mark.asyncio
async def test_message_retention_with_task_and_reply_references(db: AsyncSession):
    """Cleanup safely nullifies A2ATask and reply foreign keys before deleting expired messages."""
    from app.a2a.models import A2ATask
    from app.chat.service import cleanup_expired_messages

    user = User(id=str(uuid.uuid4()), username="safe_clean", display_name="SafeClean")
    room = Room(name="SafeCleanRoom", transport="hub")
    db.add_all([user, room])
    await db.commit()

    expired_parent = Message(
        room_id=room.id,
        sender_id=user.id,
        sender_type="human",
        content="expired-parent",
        msg_type="text",
        created_at=datetime.now(timezone.utc) - timedelta(days=20),
    )
    db.add(expired_parent)
    await db.commit()

    # Create task referencing expired message
    task = A2ATask(
        source_agent="hub",
        target_agent="Codex",
        query="test query",
        status="completed",
        room_id=room.id,
        source_message_id=expired_parent.id,
    )
    # Create reply message referencing expired parent
    reply = Message(
        room_id=room.id,
        sender_id=user.id,
        sender_type="human",
        content="child-reply",
        msg_type="text",
        parent_id=expired_parent.id,
        created_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db.add_all([task, reply])
    await db.commit()

    pending = User(id=str(uuid.uuid4()), username="pending", display_name="Pending")
    db.add(pending)

    deleted_count = await cleanup_expired_messages()
    assert deleted_count >= 1
    async with sessions() as other:
        assert await other.get(User, pending.id) is None
    assert pending in db.new

    # Verify expired parent is deleted
    parent_check = await db.execute(select(Message).where(Message.id == expired_parent.id))
    assert parent_check.scalar_one_or_none() is None

    # Verify task.source_message_id was nullified
    await db.refresh(task)
    assert task.source_message_id is None

    # Verify reply.parent_id was nullified and reply is kept
    await db.refresh(reply)
    assert reply.parent_id is None
    assert reply.content == "child-reply"


@pytest.mark.asyncio
async def test_message_history_uses_room_stream_order_when_created_at_inverts(db: AsyncSession):
    """History pagination follows the per-room commit stream, not wall-clock timestamps."""
    user = User(id=str(uuid.uuid4()), username="streamorder", display_name="StreamOrder")
    room = Room(name="StreamOrder", transport="hub")
    db.add_all([user, room])
    await db.commit()

    now = datetime.now(timezone.utc)
    first = Message(
        room_id=room.id,
        sender_id=user.id,
        sender_type="human",
        content="stream-first",
        msg_type="text",
        created_at=now + timedelta(minutes=5),
    )
    db.add(first)
    await db.flush()
    second = Message(
        room_id=room.id,
        sender_id=user.id,
        sender_type="human",
        content="stream-second",
        msg_type="text",
        created_at=now,
    )
    db.add(second)
    await db.flush()
    await db.commit()

    assert first.room_seq == 1
    assert second.room_seq == 2
    messages = await list_messages(db=db, room_id=room.id, page=1, limit=2)
    assert [message.id for message in messages] == [first.id, second.id]


@pytest.mark.asyncio
async def test_concurrent_same_client_message_id_persists_one_row():
    """Concurrent identical retries race on the room lock and resolve to one row."""
    user = User(id=str(uuid.uuid4()), username="raceuser", display_name="RaceUser")
    room = Room(name="ClientKeyRace", transport="hub")
    async with sessions() as seed:
        seed.add_all([user, room])
        await seed.commit()

    async def write_once():
        async with sessions() as write_db:
            return await save_message(
                write_db,
                room.id,
                user.id,
                sender_type="human",
                content="same retried write",
                client_message_id="race-key",
            )

    first, second = await asyncio.gather(write_once(), write_once())
    assert first.id == second.id

    async with sessions() as check:
        rows = (await check.execute(select(Message).where(
            Message.room_id == room.id,
            Message.sender_id == user.id,
            Message.client_message_id == "race-key",
        ))).scalars().all()
        count = (await check.execute(select(func.count()).select_from(Message))).scalar_one()
    assert len(rows) == 1
    assert rows[0].room_seq == 1
    assert count == 1


@pytest.mark.asyncio
async def test_resolve_room_by_id_and_name(db: AsyncSession):
    """Room resolution works by exact UUID or human-friendly name."""
    from app.chat.service import resolve_room

    test_room = Room(name="TestRoom2222")
    db.add(test_room)
    await db.commit()

    # 1. Resolve by exact ID
    found_by_id = await resolve_room(db, test_room.id)
    assert found_by_id is not None
    assert found_by_id.id == test_room.id

    # 2. Resolve by room name
    found_by_name = await resolve_room(db, "TestRoom2222")
    assert found_by_name is not None
    assert found_by_name.id == test_room.id

    # 3. Non-existent returns None
    assert await resolve_room(db, "non-existent-room-name-xyz") is None
