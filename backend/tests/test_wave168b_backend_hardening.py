import asyncio
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from hypothesis import given, seed, settings, strategies as st
import pytest
from sqlalchemy import event, update

from app.a2a.task_service import TaskService
from app.chat import delivery_service as deliveries
from app.chat import room_synchronizer, routes
from app.chat.delivery_sweeper import DeliverySweeper
from app.chat.service import list_messages, save_message
from app.chat.task_reconciler import TaskReconciler
from app.chat.ws_handler import FrameRejected, _receive_frame, cancel_task_for_authorized_room, handle_chat
from app.core.eip191 import recover_signer
from app.core.text import message_text_is_clean
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.permissions.service import PermissionDenied, require_role
from app.ws.connection_manager import ConnectionManager, connection_manager
from conftest import engine, test_session as sessions
from test_delivery_sweeper_linux import expired
from test_ws_authz_linux import FakeWebSocket
from test_ws_reliable_delivery_linux import setup_delivery


@seed(16802)
@settings(max_examples=30, database=None, deadline=None)
@given(blank=st.sampled_from("\u115f\u1160\u2800\u3164\uffa0"),
       visible=st.text(alphabet="abc家🙂", max_size=20))
def test_message_rejects_visually_blank_codepoints(blank, visible):
    assert message_text_is_clean(visible)
    assert not message_text_is_clean(visible + blank + "🙂")
    assert message_text_is_clean("👩‍💻\n次")


@pytest.mark.asyncio
@seed(16802)
@settings(max_examples=15, database=None, deadline=None)
@given(encoding=st.sampled_from(("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")),
       number=st.sampled_from(("NaN", "-Infinity", "1e999")))
async def test_binary_frames_apply_json_checks_before_decoding(encoding, number):
    raw = ('{"type":"ping","value":' + number + '}').encode(encoding)
    ws = SimpleNamespace(receive=AsyncMock(return_value={"type": "websocket.receive", "bytes": raw}))
    with pytest.raises(FrameRejected, match="invalid_frame"):
        await _receive_frame(ws)
    ws.receive.return_value["bytes"] = b'{"type":"ping","value":"NaN"}'
    assert await _receive_frame(ws) == {"type": "ping", "value": "NaN"}


@pytest.mark.asyncio
async def test_http_json_rejects_non_utf8_body_before_parsing(client):
    response = await client.post("/api/v1/auth/login", content='{"number":1e999}'.encode("utf-16"),
                                 headers={"Content-Type": "application/json"})
    assert response.json() == {"detail": "JSON body contains invalid Unicode"}
    assert response.status_code == 422


def test_eip191_signature_format_precedes_recovery():
    key = bytes.fromhex("01" * 32)
    account = Account.from_key(key)
    signature = "0x" + account.sign_message(encode_defunct(text="test")).signature.hex()
    assert recover_signer("test", signature) == account.address.lower()
    with pytest.raises(HTTPException, match="Invalid signature format"):
        recover_signer("test", signature + "\n")


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["broadcast", "send_checked"])
async def test_old_websocket_authorization_cannot_send_after_reregistration(path):
    manager = ConnectionManager()
    socket = FakeWebSocket()
    room = "old"
    await manager.connect(room, socket)
    manager.register(socket, room, "user", "connection")
    entered, release = asyncio.Event(), asyncio.Event()

    async def authorize():
        entered.set()
        await release.wait()
        return True

    async def authorize_batch(targets):
        return {ws: await authorize() for ws in targets}

    manager.set_authorization_check(socket, authorize)
    manager.set_batch_authorization_check(room, authorize_batch)
    payload = {"type": "message", "content": "earlier registration"}
    pending = asyncio.create_task(
        manager.broadcast(room, payload) if path == "broadcast" else manager.send_checked(socket, payload)
    )
    try:
        await asyncio.wait_for(entered.wait(), 1)
        manager.disconnect(room, socket)
        await manager.connect(room, socket)
        manager.register(socket, room, "user", "connection")
    finally:
        release.set()
        await asyncio.wait_for(pending, 1)
    assert socket.sent_messages == []
    assert socket.closed_code is None
    manager.set_authorization_check(socket, AsyncMock(return_value=True))
    assert await manager.send_checked(socket, {"type": "pong"})
    assert socket.sent_messages == [{"type": "pong"}]


@pytest.mark.asyncio
async def test_broadcast_rejects_connections_missing_from_live_registry():
    manager, socket = ConnectionManager(), FakeWebSocket()
    await manager.connect("room", socket)
    manager.register(socket, "room", "user", "connection")
    manager.set_batch_authorization_check("room", AsyncMock(return_value={socket: True}))
    manager.online.pop(socket)
    await manager.broadcast("room", {"type": "system"})
    assert socket.sent_messages == []
    assert socket.closed_code == 1011


@pytest.mark.asyncio
async def test_broadcast_rechecks_the_recipient_transport(db):
    _, token, _, _, room, _, _, _ = await setup_delivery(db)
    entered, release = asyncio.Event(), asyncio.Event()

    class WaitingSocket(FakeWebSocket):
        async def receive_json(self):
            entered.set()
            await release.wait()
            return await super().receive_json()

    old_socket = WaitingSocket()
    old_session = asyncio.create_task(handle_chat(old_socket, room.id, token=token))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        room.transport = "xmtp"
        await db.commit()
        previous_frames = old_socket.sent_messages.copy()
        await handle_chat(FakeWebSocket(), room.id, token=token)
        assert old_socket.sent_messages == previous_frames
        assert old_socket.closed_code == 1011
    finally:
        release.set()
        await old_session


@pytest.mark.asyncio
async def test_delivery_control_rejects_mismatched_task_room(db):
    _, _, agent, _, _, _, delivery, raw = await setup_delivery(db)
    other = Room(name="Other room", transport="hub")
    db.add(other)
    await db.flush()
    delivery.target_room = other.id
    await db.commit()
    with pytest.raises(deliveries.DeliveryDenied):
        await deliveries.control(db, agent.id, "runner", {**raw, "target_room": other.id})


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["offer", "resume", "reconcile"])
async def test_delivery_discovery_rejects_mismatched_task_room(db, path):
    _, _, agent, _, _, task, delivery, _ = await setup_delivery(db)
    other = Room(name="Other room", transport="hub")
    db.add(other)
    await db.flush()
    delivery.target_room = other.id
    if path in {"resume", "reconcile"}:
        await TaskService.cancel_task(db, task.id)
    await db.commit()
    if path == "offer":
        assert await deliveries.offer(db, delivery) is None
    elif path == "resume":
        assert await deliveries.resume(db, agent.id) == ([], None)
    else:
        manager, socket = ConnectionManager(), FakeWebSocket()
        channel = "_agent_" + agent.username
        await manager.connect(channel, socket)
        manager.register(socket, channel, agent.id, "runner")
        manager.set_authorization_check(socket, AsyncMock(return_value=True))
        assert await TaskReconciler(sessions, manager, engine.url).run_once() == 0
        assert socket.sent_messages == []


@pytest.mark.asyncio
async def test_member_cancel_requires_source_in_task_room(db):
    owner, _, _, _, room, task, _, _ = await setup_delivery(db)
    member_permission = await require_role(room.id, owner, db)
    member_permission.role = "member"
    other = Room(name="Other room", transport="hub")
    db.add(other)
    await db.commit()
    foreign_message = await save_message(db, other.id, owner.id, content="other room")
    task.source_message_id = foreign_message.id
    await db.commit()
    with pytest.raises(deliveries.DeliveryDenied):
        await cancel_task_for_authorized_room(room.id, owner.id, task.id)


@pytest.mark.asyncio
async def test_history_service_checks_transport_in_the_read(db):
    _, _, _, _, room, _, _, _ = await setup_delivery(db)
    assert await list_messages(db, room.id)
    async with sessions() as other:
        await other.execute(update(Room).where(Room.id == room.id).values(transport="xmtp"))
        await other.commit()
    assert await list_messages(db, room.id) == []


@pytest.mark.asyncio
async def test_cursor_history_checks_transport_in_the_read(client, db, monkeypatch):
    _, token, _, _, room, _, _, _ = await setup_delivery(db)

    async def change_transport_after_authorization(*args, **kwargs):
        permission = await require_role(*args, **kwargs)
        async with sessions() as other:
            await other.execute(update(Room).where(Room.id == room.id).values(transport="xmtp"))
            await other.commit()
        return permission

    monkeypatch.setattr(routes, "require_role", change_transport_after_authorization)
    response = await client.get(f"/api/v1/rooms/{room.id}/messages?after_seq=0",
                                headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["messages"] == []


@pytest.mark.asyncio
@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="Requires read-committed snapshots")
async def test_sync_checks_transport_in_the_replay_read(db, monkeypatch):
    owner, _, _, _, room, _, _, _ = await setup_delivery(db)
    manager, socket = ConnectionManager(), FakeWebSocket()
    await manager.connect(room.id, socket)
    manager.register(socket, room.id, owner.id, "connection")
    manager.set_authorization_check(socket, AsyncMock(return_value=True))
    original_signal = room_synchronizer.signal_in_transaction

    async def change_transport_after_room_lookup(*args):
        async with sessions() as other:
            await other.execute(update(Room).where(Room.id == room.id).values(transport="xmtp"))
            await other.commit()
        return await original_signal(*args)

    monkeypatch.setattr(room_synchronizer, "signal_in_transaction", change_transport_after_room_lookup)
    sync = room_synchronizer.RoomSynchronizer(sessions, manager)
    assert await sync.run_once() == 0
    assert not any(frame["type"] == "message" for frame in socket.sent_messages)


@pytest.mark.asyncio
async def test_permission_check_refreshes_cached_role(db):
    owner, _, _, _, room, _, _, _ = await setup_delivery(db)
    cached_role = await require_role(room.id, owner, db, min_role="owner")
    async with sessions() as other:
        await other.execute(update(RoomPermission).where(
            RoomPermission.room_id == room.id, RoomPermission.user_id == owner.id,
        ).values(role="viewer"))
        await other.commit()
    with pytest.raises(PermissionDenied, match="Requires owner role"):
        await require_role(room.id, owner, db, min_role="owner")
    assert cached_role.role == "viewer"


@pytest.mark.asyncio
@pytest.mark.parametrize(("params", "status"), [
    ({"page": "01"}, 422),
    ({"after": "0001-01-01T00:00:00+01:00"}, 400),
    ({"after": "2024-01-01T00:00:00Z"}, 200),
])
async def test_history_query_boundaries(client, db, params, status):
    _, token, _, _, room, _, _, _ = await setup_delivery(db)
    response = await client.get(f"/api/v1/rooms/{room.id}/messages", params=params,
                                headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == status, response.text


@contextmanager
def count_selects():
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT "):
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)


@pytest.mark.asyncio
@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="PostgreSQL SELECT budget")
async def test_delivery_lock_and_validate_select_budget(db):
    _, _, agent, _, _, task, _, _ = await setup_delivery(db)
    async with sessions() as checkout:
        with count_selects() as statements:
            validated = await deliveries.validate_task(checkout, task, agent.id, lock_rooms=True)
        assert validated[0].id == agent.id
    assert len(statements) == 5, statements
    assert sum("FOR UPDATE" in sql for sql in statements) == 1


@pytest.mark.asyncio
@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="PostgreSQL SELECT budget")
async def test_delivery_sweep_select_budget(db, monkeypatch):
    _, _, agent, _, _, _, delivery, _ = await expired(db)
    notify = AsyncMock()
    monkeypatch.setattr(connection_manager, "broadcast", notify)
    with count_selects() as statements:
        assert await DeliverySweeper(sessions).run_once() == 1
    channel, payload = notify.await_args.args
    assert channel == "_agent_" + agent.username
    assert payload["delivery_id"] == delivery.delivery_id
    # Wave 188B: DeliverySweeper.run_once outerjoins users in the candidate query (6 -> 5 SELECTs).
    assert len(statements) == 5, statements
