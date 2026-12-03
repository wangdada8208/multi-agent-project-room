"""Wave 62C regression gates for revocation fanout and monotone message order."""

import asyncio
import time
import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from app.chat.service import save_message
from app.chat.ws_handler import handle_chat
from app.core.security import create_access_token, decode_access_token, revoke_session
from app.ws.connection_manager import connection_manager
from conftest import engine, test_session
from test_a2a_protocol_v1_linux import actors

pytestmark = pytest.mark.asyncio


class QueuedWebSocket:
    def __init__(self):
        self.incoming = asyncio.Queue()
        self.sent_messages = []
        self.closed_code = None
        self.closed_reason = None
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=""):
        self.closed_code = code
        self.closed_reason = reason

    async def send_json(self, data):
        self.sent_messages.append(data)

    async def receive_json(self):
        item = await self.incoming.get()
        if isinstance(item, BaseException):
            raise item
        return item


async def wait_for(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for websocket handler state")


async def test_post_logout_direct_fanout_never_reaches_socket(actors):
    sid = "wave62c" + uuid.uuid4().hex[:24]
    token = create_access_token(actors.users["member"].id, "human", session_id=sid)
    ws = QueuedWebSocket()
    task = asyncio.create_task(handle_chat(ws, actors.room.id, token=token))
    try:
        await wait_for(lambda: ws in connection_manager.online)
        before = {"type": "typing", "sender_id": actors.users["owner"].id, "wave62c": "before"}
        await connection_manager.broadcast(actors.room.id, before)
        assert before in ws.sent_messages

        claims = decode_access_token(token, validate_session=False)
        assert revoke_session(sid, claims["exp"])
        after = {"type": "typing", "sender_id": actors.users["owner"].id, "wave62c": "after-logout"}
        await connection_manager.broadcast(actors.room.id, after)

        assert after not in ws.sent_messages
        assert ws not in connection_manager.online
        assert ws.closed_code == 1011
    finally:
        ws.incoming.put_nowait(WebSocketDisconnect(code=1000))
        await asyncio.wait_for(task, 5)


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="cross-session write concurrency requires PostgreSQL")
async def test_concurrent_commits_paginate_monotone_without_duplicates_or_loss(client, actors):
    count = 24

    async def write(index):
        async with test_session() as tx:
            return await save_message(
                tx,
                room_id=actors.room.id,
                sender_id=actors.users["owner"].id,
                sender_type="human",
                content=f"wave62c-concurrent-{index}",
            )

    rows = await asyncio.gather(*(write(index) for index in range(count)))
    assert sorted(row.room_seq for row in rows) == list(range(1, count + 1))
    assert len({row.id for row in rows}) == count

    cursor = 0
    pages = []
    while True:
        response = await client.get(
            f"/api/v1/rooms/{actors.room.id}/messages",
            params={"after_seq": cursor, "limit": 5},
            headers=actors.headers["member"],
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        pages.extend(payload["messages"])
        cursor = payload["next_cursor"]
        if not payload["has_more"]:
            break

    assert [row["room_seq"] for row in pages] == list(range(1, count + 1))
    assert len({row["id"] for row in pages}) == count
    assert {row["id"] for row in pages} == {row.id for row in rows}
