"""Wave 56C-2 regression gates for bounded fanout and single-use credentials."""
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import Engine, event

from app.a2a.task_service import TaskService
from app.chat import delivery_service as ds
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import ConnectionManager
from test_ws_reliable_delivery_linux import setup_delivery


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


class Socket:
    def __init__(self):
        self.sent = []
        self.closed = False
    async def accept(self):
        pass
    async def send_json(self, payload):
        self.sent.append(payload)
    async def close(self, code=1000):
        self.closed = True


@pytest.mark.asyncio
async def test_broadcast_uses_one_batch_authorization_snapshot_for_room_fanout():
    manager = ConnectionManager()
    sockets = [Socket() for _ in range(8)]
    calls = []
    async def authorize(targets):
        calls.append(list(targets))
        return {websocket: True for websocket in targets}
    for index, socket in enumerate(sockets):
        await manager.connect("room", socket)
        manager.register(socket, "room", f"u{index}", f"c{index}")
    manager.set_batch_authorization_check("room", authorize)
    await manager.broadcast("room", {"type": "system", "content": "x"})
    assert len(calls) == 1 and len(calls[0]) == 8
    assert all(len(socket.sent) == 1 for socket in sockets)


@pytest.mark.asyncio
async def test_delivery_resume_validation_reads_do_not_scale_linearly(db):
    _, _, agent, _, room, task, _, _ = await setup_delivery(db)
    agent_id, agent_username = agent.id, agent.username
    room_id, source_message_id = room.id, task.source_message_id

    async def measure():
        with capture_sql() as statements:
            frames, _ = await ds.resume(db, agent_id)
        await db.rollback()
        assert frames
        return sum(statement.lstrip().upper().startswith("SELECT") for statement in statements)

    first = await measure()
    for _ in range(4):
        extra, _ = await TaskService.create_task(
            db, query="batch", target_agent=agent_username,
            room_id=room_id, source_message_id=source_message_id,
        )
        await ds.create_delivery(db, extra, agent_id)
    await db.commit()
    second = await measure()
    # The remaining linear SELECTs are task-notification metadata reads. The
    # old validator alone added up to eight subject/room/permission reads per task.
    assert second - first <= 5


@pytest.mark.asyncio
async def test_home_summary_room_page_is_bounded(client, db):
    owner = User(id=str(uuid.uuid4()), username=f"cap-{uuid.uuid4().hex[:8]}", display_name="Cap", user_type="human")
    db.add(owner)
    await db.flush()
    for index in range(105):
        room = Room(name=f"cap {index}", transport="hub", created_by=owner.id)
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    seat_room = room
    for index in range(25):
        agent = User(id=str(uuid.uuid4()), username=f"cap-agent-{index}-{uuid.uuid4().hex[:6]}", display_name=f"Cap Agent {index}", user_type="agent", owner_user_id=owner.id)
        db.add(agent)
        await db.flush()
        db.add(AgentSeat(
            room_id=seat_room.id, agent_user_id=agent.id, agent_key=f"key-{index}",
            kind="cloud-agent", xmtp_address=f"0x{index:040x}", source="invite",
        ))
    invite = RoomInvite(
        token=f"cap-{uuid.uuid4().hex[:24]}",
        room_id=seat_room.id,
        created_by=owner.id,
        proposed_scopes=[],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        max_uses=30,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add(invite)
    for index in range(25):
        db.add(RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_address=f"0x{index + 1:040x}",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
    await db.commit()
    response = await client.get(
        "/api/v1/home-summary",
        headers={"Authorization": "Bearer " + create_access_token(owner.id, owner.user_type)},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert len(payload["rooms"]) == 100
    summary = payload["room_summaries"][seat_room.id]
    assert len(summary["seats"]) == 20
    assert summary["seat_count"] == 25
    assert summary["total_seat_count"] == 25
    assert len(summary["pending_redemptions"]) == 20
    assert summary["pending_redemption_count"] == 25
