"""Wave 88B adversarial invariants for tasks, messages, approvals and websockets.

These tests are intentionally run only against real PostgreSQL.  Several gates
exist to prove transaction/lock ordering properties that SQLite cannot express.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid
from types import SimpleNamespace

import pytest
import redis.asyncio as redis
from sqlalchemy import func, select
from starlette.websockets import WebSocketDisconnect

from conftest import engine as test_engine, test_session

import app.approval.service as approval_service
from app.a2a import task_manager as tm
from app.a2a.task_service import TaskService
from app.api import permissions as permissions_api
import app.ws.connection_manager as connection_manager_module
from app.a2a.models import A2ATask, TaskEvent
from app.approval.models import Approval
from app.chat.models import Message
from app.chat.ws_handler import RoomAccessDeniedError, handle_chat, persist_incoming_message
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import ConnectionManager, connection_manager

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 88B gates require real PostgreSQL",
    ),
]


async def _wait_for(predicate, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for asynchronous state")


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _new_user(db, label: str, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=f"w88b-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"w88b {label}",
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def _seed_room(db, label: str, transport: str = "hub") -> SimpleNamespace:
    owner = await _new_user(db, f"{label}-owner")
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w88b room {label}",
        transport=transport,
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    token = create_access_token(owner.id, owner.user_type)
    return SimpleNamespace(owner=owner, room=room, token=token, headers=_headers(token))


async def _add_member(db, room: Room, label: str, role: str = "member") -> SimpleNamespace:
    user = await _new_user(db, label)
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role=role, invited_by=room.created_by))
    await db.commit()
    token = create_access_token(user.id, user.user_type)
    return SimpleNamespace(user=user, token=token, headers=_headers(token))


class QueuedWebSocket:
    def __init__(self) -> None:
        self.incoming: asyncio.Queue[object] = asyncio.Queue()
        self.sent_messages: list[dict] = []
        self.close_codes: list[int] = []
        self.accepted = False

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.close_codes.append(code)

    async def send_json(self, payload: dict) -> None:
        self.sent_messages.append(payload)

    async def receive_json(self):
        item = await self.incoming.get()
        if isinstance(item, BaseException):
            raise item
        return item


async def test_wave88b_infrastructure_is_real_postgresql_16_and_real_redis(db):
    assert test_engine.dialect.name == "postgresql"
    version = await db.scalar(select(func.version()))
    match = re.match(r"^PostgreSQL\s+(\d+)", version or "")
    assert match is not None, version
    assert int(match.group(1)) >= 16, version

    redis_url = os.environ.get("MAPR_TEST_REDIS_URL") or os.environ.get("MAPR_REDIS_URL")
    assert redis_url, "MAPR_TEST_REDIS_URL or MAPR_REDIS_URL must point at real Redis"
    client = redis.from_url(redis_url)
    try:
        assert await client.ping() is True
    finally:
        await client.aclose()


async def test_wave88b_xmtp_task_and_approval_reads_never_echo_plaintext(client, db):
    seeded = await _seed_room(db, "xmtp-read", transport="xmtp")
    owner = seeded.owner
    room = seeded.room
    query_secret = "xmtp task query plaintext must stay off hub"
    result_secret = "xmtp task result plaintext must stay off hub"
    event_secret = "xmtp task event plaintext must stay off hub"
    approval_title_secret = "xmtp approval title plaintext"
    approval_body_secret = "xmtp approval description plaintext"
    approval_meta_secret = "xmtp approval metadata plaintext"

    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=room.id,
        source_agent=owner.id,
        target_agent="agent-x",
        query=query_secret,
        status="completed",
        result={"text": result_secret},
    )
    db.add(task)
    await db.flush()
    db.add(TaskEvent(
        id=str(uuid.uuid4()),
        task_id=task.id,
        event_seq=1,
        event_type="task_completed",
        payload={"text": event_secret},
    ))
    db.add(Approval(
        id=str(uuid.uuid4()),
        room_id=room.id,
        requestor_id=owner.id,
        title=approval_title_secret,
        description=approval_body_secret,
        approval_meta={"note": approval_meta_secret},
        status="pending",
    ))
    await db.commit()

    paths = [
        f"/api/v1/rooms/{room.id}/tasks",
        f"/api/v1/tasks/{task.id}",
        f"/api/v1/tasks/{task.id}/events",
        f"/api/v1/rooms/{room.id}/approvals",
    ]
    secrets = (
        query_secret,
        result_secret,
        event_secret,
        approval_title_secret,
        approval_body_secret,
        approval_meta_secret,
    )
    for path in paths:
        response = await client.get(path, headers=seeded.headers)
        assert response.status_code == 200, (path, response.text)
        raw = json.dumps(response.json(), ensure_ascii=False)
        for secret in secrets:
            assert secret not in raw, (path, secret, raw)

    room_tasks = (await client.get(f"/api/v1/rooms/{room.id}/tasks", headers=seeded.headers)).json()["tasks"]
    approvals = (await client.get(f"/api/v1/rooms/{room.id}/approvals", headers=seeded.headers)).json()["approvals"]
    events = (await client.get(f"/api/v1/tasks/{task.id}/events", headers=seeded.headers)).json()["events"]
    assert len(room_tasks) == 1
    assert len(approvals) == 1
    assert len(events) == 1


async def test_wave88b_xmtp_websocket_task_events_never_echo_payload(client, db):
    seeded = await _seed_room(db, "xmtp-ws-events", transport="xmtp")
    room = seeded.room
    secret = "websocket task event plaintext must stay off hub"
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=room.id,
        source_agent=seeded.owner.id,
        target_agent="agent-x",
        query="metadata placeholder",
        status="working",
    )
    db.add(task)
    await db.flush()
    db.add(TaskEvent(
        id=str(uuid.uuid4()),
        task_id=task.id,
        event_seq=1,
        event_type="task_progress",
        payload={"text": secret},
    ))
    await db.commit()

    websocket = QueuedWebSocket()
    handler = asyncio.create_task(handle_chat(websocket, room.id, token=seeded.token))
    try:
        await _wait_for(lambda: websocket in connection_manager._connections.get(room.id, set()))
        websocket.incoming.put_nowait({"v": 1, "type": "task_events", "task_id": task.id, "after_seq": 0, "limit": 10})
        await _wait_for(lambda: any(m.get("type") == "task_events_result" for m in websocket.sent_messages))
        frame = next(m for m in websocket.sent_messages if m.get("type") == "task_events_result")
        assert frame["events"], frame
        assert secret not in json.dumps(frame, ensure_ascii=False)
    finally:
        websocket.incoming.put_nowait(WebSocketDisconnect(code=1000))
        await asyncio.wait_for(handler, 2)


async def test_wave88b_inactive_room_websocket_write_is_refused(db):
    seeded = await _seed_room(db, "inactive-write")
    room = seeded.room
    room.is_active = False
    await db.commit()

    with pytest.raises(RoomAccessDeniedError):
        await persist_incoming_message(
            room_id=room.id,
            sender_id=seeded.owner.id,
            sender_type="human",
            sender_name=seeded.owner.display_name,
            content="write after close must not persist",
            msg_type="text",
            parent_id=None,
            enforce_membership=True,
        )
    count = await db.scalar(select(func.count(Message.id)).where(Message.room_id == room.id))
    assert count == 0


async def test_wave88b_foreign_parent_message_reference_is_refused(db):
    seeded_a = await _seed_room(db, "parent-a")
    seeded_b = await _seed_room(db, "parent-b")
    foreign_parent = await persist_incoming_message(
        room_id=seeded_b.room.id,
        sender_id=seeded_b.owner.id,
        sender_type="human",
        sender_name=seeded_b.owner.display_name,
        content="foreign parent",
        msg_type="text",
        parent_id=None,
        enforce_membership=True,
    )
    assert foreign_parent is not None

    with pytest.raises(RoomAccessDeniedError):
        await persist_incoming_message(
            room_id=seeded_a.room.id,
            sender_id=seeded_a.owner.id,
            sender_type="human",
            sender_name=seeded_a.owner.display_name,
            content="must not silently attach across rooms",
            msg_type="text",
            parent_id=foreign_parent.id,
            enforce_membership=True,
        )
    count = await db.scalar(select(func.count(Message.id)).where(Message.room_id == seeded_a.room.id))
    assert count == 0


async def test_wave88b_removed_member_cannot_decide_approval_after_initial_read(client, db, monkeypatch):
    seeded = await _seed_room(db, "approval-race")
    member = await _add_member(db, seeded.room, "approval-decider")
    approval = Approval(
        id=str(uuid.uuid4()),
        room_id=seeded.room.id,
        requestor_id=seeded.owner.id,
        title="approve export",
        description="metadata only",
        status="pending",
    )
    db.add(approval)
    await db.commit()

    original_decide = approval_service.decide_approval
    entered = asyncio.Event()
    release = asyncio.Event()

    async def paused_decide(*args, **kwargs):
        entered.set()
        await release.wait()
        return await original_decide(*args, **kwargs)

    monkeypatch.setattr(approval_service, "decide_approval", paused_decide)
    request = asyncio.create_task(client.post(
        f"/api/v1/approvals/{approval.id}/approve",
        headers=member.headers,
        json={"decision": "approved"},
    ))
    await asyncio.wait_for(entered.wait(), 2)

    try:
        try:
            removed = await client.delete(
                f"/api/v1/rooms/{seeded.room.id}/members/{member.user.id}",
                headers=seeded.headers,
            )
            assert removed.status_code == 200, removed.text
        finally:
            release.set()
        response = await asyncio.wait_for(request, 3)
    finally:
        if not request.done():
            request.cancel()
            await asyncio.gather(request, return_exceptions=True)

    assert response.status_code == 403, response.text
    await db.refresh(approval)
    assert approval.status == "pending"


async def test_wave88b_decision_blocked_by_member_removal_never_uses_stale_permission(client, db, monkeypatch):
    seeded = await _seed_room(db, "approval-lock-wait")
    member = await _add_member(db, seeded.room, "approval-lock-decider")
    approval = Approval(
        id=str(uuid.uuid4()),
        room_id=seeded.room.id,
        requestor_id=seeded.owner.id,
        title="approve while removal is committing",
        description="metadata only",
        status="pending",
    )
    db.add(approval)
    await db.commit()
    approval_id = approval.id

    original_decide = approval_service.decide_approval
    entered = asyncio.Event()

    async def observed_decide(*args, **kwargs):
        entered.set()
        return await original_decide(*args, **kwargs)

    monkeypatch.setattr(approval_service, "decide_approval", observed_decide)
    async with test_session() as blocker:
        await blocker.execute(select(Room.id).where(Room.id == seeded.room.id).with_for_update())
        permission = (await blocker.execute(select(RoomPermission).where(
            RoomPermission.room_id == seeded.room.id,
            RoomPermission.user_id == member.user.id,
        ))).scalar_one()
        await blocker.delete(permission)
        await blocker.flush()

        request = asyncio.create_task(client.post(
            f"/api/v1/approvals/{approval.id}/approve",
            headers=member.headers,
            json={"decision": "approved"},
        ))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            await asyncio.sleep(0.15)
            assert not request.done(), "decision completed without waiting for the room lock"
            await blocker.commit()
            response = await asyncio.wait_for(request, 3)
        finally:
            if not request.done():
                request.cancel()
                await asyncio.gather(request, return_exceptions=True)
            if blocker.in_transaction():
                await blocker.rollback()

    assert response.status_code == 403, response.text
    db.expire_all()
    stored = await db.get(Approval, approval_id)
    assert stored.status == "pending"


async def test_wave88b_approval_free_text_and_metadata_are_bounded(client, db):
    seeded = await _seed_room(db, "approval-bounds")
    oversized = {
        "title": "bounded approval",
        "description": "d" * 4097,
        "requested_action": "a" * 300,
        "risk_summary": "r" * 1500,
        "metadata": {"blob": "m" * 5000},
    }
    response = await client.post(
        f"/api/v1/rooms/{seeded.room.id}/approvals",
        headers=seeded.headers,
        json=oversized,
    )
    assert response.status_code in {400, 422}, response.text
    count = await db.scalar(select(func.count(Approval.id)).where(Approval.room_id == seeded.room.id))
    assert count == 0


async def test_wave88b_websocket_room_and_per_user_connection_caps():
    manager = ConnectionManager()
    room_id = f"w88b-cap-room-{uuid.uuid4().hex[:8]}"
    monkeypatched_room_cap = 2
    monkeypatched_user_cap = 1
    original_room_cap = connection_manager_module.MAX_CONNECTIONS_PER_ROOM
    original_user_cap = connection_manager_module.MAX_CONNECTIONS_PER_USER_PER_ROOM
    connection_manager_module.MAX_CONNECTIONS_PER_ROOM = monkeypatched_room_cap
    connection_manager_module.MAX_CONNECTIONS_PER_USER_PER_ROOM = monkeypatched_user_cap
    try:
        first = QueuedWebSocket()
        second = QueuedWebSocket()
        third = QueuedWebSocket()
        await manager.connect(room_id, first, user_id="user-a")
        with pytest.raises(connection_manager_module.ConnectionLimitExceeded):
            await manager.connect(room_id, second, user_id="user-a")
        assert second.close_codes[-1] == 4029
        await manager.connect(room_id, second, user_id="user-b")
        with pytest.raises(connection_manager_module.ConnectionLimitExceeded):
            await manager.connect(room_id, third, user_id="user-c")
        assert third.close_codes[-1] == 4029
        assert len(manager._connections[room_id]) == 2
    finally:
        connection_manager_module.MAX_CONNECTIONS_PER_ROOM = original_room_cap
        connection_manager_module.MAX_CONNECTIONS_PER_USER_PER_ROOM = original_user_cap


async def test_wave88b_inactive_room_cannot_cancel_task_over_open_websocket(db):
    seeded = await _seed_room(db, "inactive-cancel")
    room = seeded.room
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=room.id,
        source_agent=seeded.owner.id,
        target_agent="agent-x",
        query="cancel race probe",
        status="working",
    )
    db.add(task)
    await db.commit()

    websocket = QueuedWebSocket()
    handler = asyncio.create_task(handle_chat(websocket, room.id, token=seeded.token))
    try:
        await _wait_for(lambda: websocket in connection_manager._connections.get(room.id, set()))
        fresh_room = await db.get(Room, room.id, populate_existing=True)
        fresh_room.is_active = False
        await db.commit()

        websocket.incoming.put_nowait({"v": 1, "type": "task_cancel", "task_id": task.id})
        await _wait_for(
            lambda: websocket not in connection_manager._connections.get(room.id, set()),
            timeout=2,
        )
        await db.refresh(task)
        assert task.status == "working"
    finally:
        websocket.incoming.put_nowait(WebSocketDisconnect(code=1000))
        try:
            await asyncio.wait_for(handler, 2)
        except (asyncio.TimeoutError, WebSocketDisconnect):
            pass


async def test_wave88b_cross_room_task_and_approval_reads_or_writes_are_denied(client, db):
    seeded_a = await _seed_room(db, "idor-a")
    seeded_b = await _seed_room(db, "idor-b")
    secret = "foreign room plaintext must not cross the boundary"
    foreign_task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=seeded_b.room.id,
        source_agent=seeded_b.owner.id,
        target_agent="agent-x",
        query=secret,
        status="working",
    )
    foreign_approval = Approval(
        id=str(uuid.uuid4()),
        room_id=seeded_b.room.id,
        requestor_id=seeded_b.owner.id,
        title=secret,
        status="pending",
    )
    db.add_all([foreign_task, foreign_approval])
    await db.commit()

    for path in (
        f"/api/v1/tasks/{foreign_task.id}",
        f"/api/v1/tasks/{foreign_task.id}/events",
    ):
        response = await client.get(path, headers=seeded_a.headers)
        assert response.status_code in {403, 404}, (path, response.status_code, response.text)
        assert secret not in response.text

    decided = await client.post(
        f"/api/v1/approvals/{foreign_approval.id}/approve",
        headers=seeded_a.headers,
        json={"decision": "approved"},
    )
    assert decided.status_code in {400, 403, 404}, decided.text
    assert secret not in decided.text
    await db.refresh(foreign_approval)
    assert foreign_approval.status == "pending"


async def test_wave88b_xmtp_task_update_broadcast_is_metadata_only(db):
    seeded = await _seed_room(db, "xmtp-task-broadcast", transport="xmtp")
    secret = "task update plaintext must stay off hub"
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=seeded.room.id,
        source_agent=seeded.owner.id,
        target_agent="agent-x",
        query=secret,
        status="completed",
        result={"text": secret},
    )
    db.add(task)
    await db.commit()

    websocket = QueuedWebSocket()
    await connection_manager.connect(seeded.room.id, websocket, user_id=seeded.owner.id)
    connection_manager.register(websocket, seeded.room.id, seeded.owner.id, str(uuid.uuid4()))
    await tm._broadcast_task_update(task)

    frame = next(m for m in websocket.sent_messages if m.get("type") == "task_update")
    assert secret not in json.dumps(frame, ensure_ascii=False)
    assert frame["task"]["query"] == ""
    assert frame["task"]["result"] is None


async def test_wave88b_xmtp_approval_broadcast_is_metadata_only(db):
    seeded = await _seed_room(db, "xmtp-approval-broadcast", transport="xmtp")
    secret = "approval broadcast plaintext must stay off hub"
    websocket = QueuedWebSocket()
    await connection_manager.connect(seeded.room.id, websocket, user_id=seeded.owner.id)
    connection_manager.register(websocket, seeded.room.id, seeded.owner.id, str(uuid.uuid4()))

    await approval_service.create_approval(
        db=db,
        room_id=seeded.room.id,
        requestor_id=seeded.owner.id,
        title=secret,
        description=secret,
        metadata={"note": secret},
    )

    frames = [m for m in websocket.sent_messages if m.get("type") in {"approval_update", "system"}]
    assert frames
    assert secret not in json.dumps(frames, ensure_ascii=False)


async def test_wave88b_a2a_cancel_holds_room_lock_against_member_removal(client, db, monkeypatch):
    seeded = await _seed_room(db, "a2a-cancel-race")
    member = await _add_member(db, seeded.room, "a2a-cancel-initiator")
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=seeded.room.id,
        source_agent=seeded.owner.id,
        target_agent="agent-x",
        query="cancel lock ordering probe",
        status="working",
    )
    db.add(task)
    await db.commit()

    original_cancel = TaskService.cancel_task
    entered = asyncio.Event()
    release = asyncio.Event()

    async def paused_cancel(session, task_id, reason="canceled"):
        entered.set()
        await release.wait()
        return await original_cancel(session, task_id, reason)

    monkeypatch.setattr(TaskService, "cancel_task", staticmethod(paused_cancel))

    original_lock = permissions_api._lock_room_for_owner_transition
    removal_started = asyncio.Event()

    async def observed_lock(db_session, room_id):
        removal_started.set()
        return await original_lock(db_session, room_id)

    monkeypatch.setattr(permissions_api, "_lock_room_for_owner_transition", observed_lock)

    owner_a2a_headers = {**seeded.headers, "A2A-Version": "1.0"}
    cancel_request = asyncio.create_task(client.post(
        f"/a2a/tasks/{task.id}:cancel",
        headers=owner_a2a_headers,
    ))
    await asyncio.wait_for(entered.wait(), 2)

    remove_request = asyncio.create_task(client.delete(
        f"/api/v1/rooms/{seeded.room.id}/members/{member.user.id}",
        headers=seeded.headers,
    ))
    await asyncio.wait_for(removal_started.wait(), 2)
    try:
        await asyncio.sleep(0.2)
        assert not remove_request.done(), "member removal committed while the cancel write transaction held the room lock"

        release.set()
        cancel_response = await asyncio.wait_for(cancel_request, 3)
        remove_response = await asyncio.wait_for(remove_request, 3)
    finally:
        release.set()
        for pending in (cancel_request, remove_request):
            if not pending.done():
                pending.cancel()
        await asyncio.gather(cancel_request, remove_request, return_exceptions=True)
    assert cancel_response.status_code == 200, cancel_response.text
    assert remove_response.status_code == 200, remove_response.text
    await db.refresh(task)
    assert task.status == "canceled"
