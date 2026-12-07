"""Wave 95B SSE lifecycle, bounded backpressure, and encrypted-room invariants."""
import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import select
from starlette.requests import Request

from app.a2a import http_protocol as protocol
from app.a2a.models import A2ATask, TaskEvent
from app.core.security import create_access_token, decode_access_token, revoke_session
from app.models.room import Room
from app.models.room_permission import RoomPermission
from conftest import engine as test_engine
from test_a2a_protocol_v1_linux import actors, isolated_sse_lifecycle, send

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(test_engine.dialect.name != "postgresql", reason="real PostgreSQL SSE lifecycle gate"),
]


def sse_request(headers):
    encoded = [(key.lower().encode(), value.encode()) for key, value in headers.items()]
    async def receive():
        return {"type": "http.request"}
    return Request({
        "type": "http", "method": "GET", "path": "/a2a/tasks/task:subscribe",
        "headers": encoded, "query_string": b"",
    }, receive)


async def test_slow_idle_ping_send_is_bounded_and_releases_stream(isolated_sse_lifecycle):
    """A silently stalled client must not pin a lease through unbounded ping writes."""
    closed, released = [], []

    async def events():
        try:
            yield {"data": "snapshot"}
            await asyncio.Future()
        finally:
            closed.append(True)

    async def receive():
        return await asyncio.Future()

    async def emit(frame):
        body = frame.get("body", b"")
        if frame.get("type") == "http.response.body" and body.startswith(b":"):
            await asyncio.Future()  # a stalled kernel/client write: no disconnect event

    response = protocol.QuotaEventSourceResponse(
        events(), release_slot=lambda: released.append(True), ping=.01, send_timeout=.03
    )
    task = asyncio.create_task(response({"type": "http"}, receive, emit))
    done, pending = await asyncio.wait({task}, timeout=.35)
    try:
        assert not pending, "idle SSE ping write remained unbounded"
        assert closed == [True]
        assert released == [True]
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except BaseException:
                pass


async def test_sse_session_close_has_a_hard_bounded_cleanup_budget(monkeypatch):
    """A hung connection close cannot keep quota/pool cleanup blocked forever."""
    close_started = asyncio.Event()

    @asynccontextmanager
    async def hanging_session():
        try:
            yield object()
        finally:
            close_started.set()
            await asyncio.Future()

    monkeypatch.setattr(protocol, "sessions", hanging_session)
    monkeypatch.setattr(protocol, "SSE_DB_SECONDS", .01)
    monkeypatch.setattr(protocol, "SSE_DB_CLOSE_SECONDS", .03)

    async def use_session():
        async with protocol.sse_session():
            pass

    task = asyncio.create_task(use_session())
    done, pending = await asyncio.wait({task}, timeout=.3)
    try:
        assert close_started.is_set()
        assert not pending, "SSE database session close remained unbounded"
        assert isinstance(task.exception(), TimeoutError)
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except BaseException:
                pass


async def test_xmtp_sse_never_emits_task_plaintext(client, db, actors):
    room = actors.room
    room.transport = "xmtp"
    query_secret = "wave95b query plaintext must never appear"
    result_secret = "wave95b result plaintext must never appear"
    event_secret = "wave95b event plaintext must never appear"
    task = A2ATask(
        id=str(uuid.uuid4()), room_id=room.id, source_agent=actors.users["owner"].id,
        target_agent=actors.users["agent"].id, query=query_secret, status="completed",
        result={"text": result_secret}, event_seq=1,
    )
    db.add(task)
    await db.flush()
    db.add(TaskEvent(
        id=str(uuid.uuid4()), task_id=task.id, event_seq=1, event_type="task_completed",
        payload={"status": "completed", "text": event_secret},
    ))
    await db.commit()

    request = sse_request(actors.headers["owner"])
    async with asyncio.timeout(3):
        frames = [frame async for frame in protocol.persisted_events(request, task.id, 0)]
    raw = json.dumps(frames, ensure_ascii=False)
    assert frames and frames[0].get("data")
    assert query_secret not in raw
    assert result_secret not in raw
    assert event_secret not in raw
    payloads = [json.loads(frame["data"]) for frame in frames if frame.get("data")]

    def keys(item):
        if isinstance(item, dict):
            for key, value in item.items():
                yield key
                yield from keys(value)
        elif isinstance(item, list):
            for value in item:
                yield from keys(value)

    assert not {"artifacts", "query", "result"} & {key for payload in payloads for key in keys(payload)}


@pytest.mark.parametrize("mode", ["member_removed", "room_closed", "session_revoked"])
async def test_sse_fail_closed_stream_ends_promptly_on_access_loss(client, db, actors, mode):
    task_id = await send(client, actors)
    member = actors.users["member"]
    stream_token = create_access_token(member.id, "human")
    headers = {"Authorization": "Bearer " + stream_token, "A2A-Version": "1.0"}
    request = sse_request(headers)
    frames = []

    async def collect():
        async for frame in protocol.persisted_events(request, task_id, 0):
            frames.append(frame)

    consumer = asyncio.create_task(collect())
    try:
        async with asyncio.timeout(2):
            while not any("data" in frame for frame in frames):
                await asyncio.sleep(.005)
        started = time.monotonic()
        if mode == "member_removed":
            permission = (await db.execute(select(RoomPermission).where(
                RoomPermission.room_id == actors.room.id,
                RoomPermission.user_id == member.id,
            ))).scalar_one()
            await db.delete(permission)
            await db.commit()
        elif mode == "room_closed":
            actors.room.is_active = False
            await db.commit()
        else:
            claims = decode_access_token(stream_token)
            assert revoke_session(str(claims["sid"]), int(claims["exp"]))

        done, pending = await asyncio.wait({consumer}, timeout=2.8)
        assert not pending, f"SSE stayed open after {mode}"
        assert any(frame.get("event") == "error" for frame in frames)
        realtime_limit = 2.8 if mode == "session_revoked" else 1.2
        assert time.monotonic() - started <= realtime_limit
        count_after_close = len(frames)
        await asyncio.sleep(.15)
        assert len(frames) == count_after_close
    finally:
        if not consumer.done():
            consumer.cancel()
            try:
                await consumer
            except BaseException:
                pass

    denied = await client.get(f"/a2a/tasks/{task_id}:subscribe", headers=headers)
    assert denied.status_code in {401, 403}
