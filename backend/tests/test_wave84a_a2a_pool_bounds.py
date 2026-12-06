"""Wave 84A bounds regressions for A2A pools, dialogue state, and egress bodies."""

from __future__ import annotations

import asyncio
import socket
import uuid
from datetime import timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException

from app.a2a import dialogue_common, dialogue_loop, server, url_policy
from app.a2a.client import A2AClient, A2AClientPool
from app.a2a.models import A2ATask
from app.a2a.task_service import TaskService
from app.a2a.url_policy import SSRFValidationError, safe_agent_http_request, safe_probe_agent_url, validate_agent_card_url
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.core.security import create_access_token
from conftest import fake_agent_dns


class ChunkStream(httpx.AsyncByteStream):
    def __init__(self, chunks, delay: float = 0.0, infinite: bool = False):
        self.chunks = chunks
        self.delay = delay
        self.infinite = infinite

    async def __aiter__(self):
        if self.infinite:
            while True:
                if self.delay:
                    await asyncio.sleep(self.delay)
                yield b"x"
        for chunk in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield chunk

    async def aclose(self) -> None:
        return None


@pytest.fixture(autouse=True)
def clear_dialogue_state():
    server.DIALOGUES.clear()
    server.RUNNING_LOOPS.clear()
    yield
    server.DIALOGUES.clear()
    server.RUNNING_LOOPS.clear()


async def add_user(db, username: str, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()), username=username, display_name=username,
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def add_room(db, room_id: str, owner: User) -> Room:
    room = Room(id=room_id, name=room_id, created_by=owner.id, transport="hub")
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room_id, user_id=owner.id, role="owner"))
    await db.flush()
    return room


def dialogue_record(dialogue_id: str, room_id: str, owner_id: str, *, expired: bool = False) -> dict:
    now = dialogue_common._now()
    expires = now - timedelta(seconds=120) if expired else now + timedelta(minutes=5)
    return {
        "dialogue_id": dialogue_id,
        "room_id": room_id,
        "created_by_user_id": owner_id,
        "initiator_agent": "hub",
        "participants": ["hub", "agent"],
        "status": "active",
        "current_turn": 0,
        "max_turns": 2,
        "turns": [],
        "created_at": now - timedelta(minutes=3) if expired else now,
        "expires_at": expires,
        "ended_at": None,
        "reason": None,
    }


def install_streaming_transport(monkeypatch, stream, content_type: str = "application/json"):
    async def send(self, request):
        return httpx.Response(
            200,
            headers={"content-type": content_type},
            stream=stream,
            request=request,
        )

    monkeypatch.setattr(socket, "getaddrinfo", fake_agent_dns("93.184.215.14"))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", send)


@pytest.mark.asyncio
async def test_safe_agent_http_request_rejects_oversize_response_body(monkeypatch):
    monkeypatch.setattr(url_policy, "MAX_AGENT_RESPONSE_BYTES", 64, raising=False)
    install_streaming_transport(monkeypatch, ChunkStream([b'{"pad":"', b"x" * 80, b'"}']))

    with pytest.raises(SSRFValidationError, match="response body exceeded"):
        await safe_agent_http_request(
            "https://agent.example", "/.well-known/agent-card.json",
            connect_timeout=0.1, read_timeout=0.5,
        )


@pytest.mark.asyncio
async def test_safe_probe_agent_url_rejects_oversize_response_body(monkeypatch):
    monkeypatch.setattr(url_policy, "MAX_AGENT_RESPONSE_BYTES", 64, raising=False)
    install_streaming_transport(monkeypatch, ChunkStream([b"x" * 80]))
    target = validate_agent_card_url("https://agent.example")

    with pytest.raises(SSRFValidationError, match="response body exceeded"):
        await safe_probe_agent_url(target, "/health", timeout=0.5)


@pytest.mark.asyncio
async def test_safe_agent_http_request_has_total_deadline_for_trickling_body(monkeypatch):
    monkeypatch.setattr(url_policy, "MAX_AGENT_REQUEST_TOTAL_SECONDS", 0.2, raising=False)
    monkeypatch.setattr(url_policy, "MAX_AGENT_RESPONSE_BYTES", 1024 * 1024, raising=False)
    install_streaming_transport(monkeypatch, ChunkStream([], delay=0.01, infinite=True))

    with pytest.raises(SSRFValidationError, match="total time budget"):
        await asyncio.wait_for(
            safe_agent_http_request(
                "https://agent.example", "/a2a/rpc", method="POST", json_body={"jsonrpc": "2.0"},
                connect_timeout=0.1, read_timeout=0.5,
            ),
            timeout=1.0,
        )


@pytest.mark.asyncio
async def test_a2a_client_pool_is_bounded_and_evicts_oldest_entries():
    pool = A2AClientPool()
    try:
        for index in range(130):
            pool.get(f"agent-{index}", "https://agent.example")
        assert len(pool._clients) <= 128
        assert "agent-0" not in pool._clients
        assert "agent-129" in pool._clients
    finally:
        await pool.close_all()


@pytest.mark.asyncio
async def test_dialogue_registry_rejects_new_entries_at_capacity(db):
    owner = await add_user(db, "wave84-cap-owner")
    await add_room(db, "wave84-cap-room", owner)
    await db.commit()
    for index in range(128):
        did = f"held-dialogue-{index}"
        server.DIALOGUES[did] = dialogue_record(did, "wave84-cap-room", owner.id)

    with pytest.raises(HTTPException) as exc:
        await server.rpc_dialogues_create({
            "room_id": "wave84-cap-room",
            "initiator_agent": "hub",
            "participants": ["agent"],
        }, owner)

    assert exc.value.status_code == 429
    assert len(server.DIALOGUES) == 128


@pytest.mark.asyncio
async def test_expired_dialogue_is_swept_lazily_after_retention(db):
    owner = await add_user(db, "wave84-expiry-owner")
    await add_room(db, "wave84-expiry-room", owner)
    await db.commit()
    server.DIALOGUES["expired-dialogue"] = dialogue_record(
        "expired-dialogue", "wave84-expiry-room", owner.id, expired=True,
    )

    with pytest.raises(HTTPException) as exc:
        await server.rpc_dialogues_status({"dialogue_id": "expired-dialogue"}, owner)

    assert exc.value.status_code == 404
    assert "expired-dialogue" not in server.DIALOGUES


@pytest.mark.asyncio
async def test_dialogue_participants_are_capped(db):
    owner = await add_user(db, "wave84-participants-owner")
    await add_room(db, "wave84-participants-room", owner)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await server.rpc_dialogues_create({
            "room_id": "wave84-participants-room",
            "initiator_agent": "hub",
            "participants": [f"agent-{index}" for index in range(8)],
        }, owner)

    assert exc.value.status_code == 400
    assert not server.DIALOGUES


@pytest.mark.asyncio
async def test_dialogue_run_slots_are_reserved_before_awaited_validation(db, monkeypatch):
    owner = await add_user(db, "wave84-run-owner")
    await add_room(db, "wave84-run-room", owner)
    await db.commit()
    original_create_task = asyncio.create_task

    def fake_create_task(coro, *args, **kwargs):
        if getattr(coro, "cr_code", None) is not None and coro.cr_code.co_name == "_run_dialogue_loop":
            coro.close()
            return None
        return original_create_task(coro, *args, **kwargs)

    monkeypatch.setattr(asyncio, "create_task", fake_create_task)
    params = {"room_id": "wave84-run-room", "participants": ["agent"]}

    results = await asyncio.gather(
        *(server.rpc_dialogues_run(dict(params), owner) for _ in range(6)),
        return_exceptions=True,
    )

    succeeded = [result for result in results if not isinstance(result, Exception)]
    rejected = [result for result in results if isinstance(result, HTTPException) and result.status_code == 429]
    assert len(succeeded) == 5
    assert len(rejected) == 1
    assert len(server.RUNNING_LOOPS) == 5


@pytest.mark.asyncio
async def test_auto_dialogue_loop_honors_expiration_before_remote_call(db, monkeypatch):
    owner = await add_user(db, "wave84-loop-owner")
    agent = await add_user(db, "wave84 agent", user_type="agent")
    room = await add_room(db, "wave84-loop-room", owner)
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    await db.commit()
    did = "wave84-expired-loop"
    dialogue = dialogue_record(did, room.id, owner.id, expired=True)
    dialogue["participants"] = [agent.username]
    server.DIALOGUES[did] = dialogue
    send = AsyncMock(return_value="[CONSENSUS] done")
    monkeypatch.setattr(server, "_send_to_agent", send)

    await dialogue_loop._run_dialogue_loop(did)

    send.assert_not_called()
    assert dialogue["status"] == "expired"
    assert did not in server.RUNNING_LOOPS


@pytest.mark.asyncio
async def test_dialogue_cleanup_timer_is_strongly_referenced_and_releases_state():
    did = "wave84-cleanup-dialogue"
    server.DIALOGUES[did] = {
        "dialogue_id": did,
        "status": "ended",
        "created_at": dialogue_common._now(),
        "expires_at": dialogue_common._now(),
        "ended_at": dialogue_common._now(),
    }

    dialogue_common._schedule_dialogue_cleanup(did, delay_seconds=0)

    assert getattr(dialogue_common, "_CLEANUP_TASKS", set())
    await asyncio.sleep(0.05)
    assert did not in server.DIALOGUES
    assert not dialogue_common._CLEANUP_TASKS


@pytest.mark.asyncio
async def test_subscribe_task_sse_frames_remain_byte_bounded(monkeypatch):
    """Regression assertion for the already-bounded streaming client parser."""
    oversized_event = b"data: " + (b"x" * 65536) + b"\n\n"
    install_streaming_transport(monkeypatch, ChunkStream([oversized_event]), content_type="text/event-stream")

    with pytest.raises(ValueError, match="disallowed or unavailable"):
        async for _frame in A2AClient("https://agent.example").subscribe_task("task-1"):
            pass


@pytest.mark.asyncio
async def test_protocol_rpc_request_body_remains_byte_bounded(client, db):
    """Regression assertion for the already-bounded protocol ingress parser."""
    user = await add_user(db, "wave84-protocol-user")
    await db.commit()
    response = await client.post(
        "/a2a/rpc",
        headers={"Authorization": f"Bearer {create_access_token(user.id, user.user_type)}"},
        json={
            "jsonrpc": "2.0",
            "method": "GetTask",
            "params": {"id": "task-1", "padding": "x" * 70000},
            "id": "wave84-large-body",
        },
    )

    assert response.status_code == 413


@pytest.mark.asyncio
async def test_nonstream_redirect_response_is_fail_closed(monkeypatch):
    """A pinned response may not be reinterpreted as a successful redirect target."""
    async def send(self, request):
        return httpx.Response(
            302,
            headers={"location": "http://127.0.0.1/private"},
            content=b"",
            request=request,
        )

    monkeypatch.setattr(socket, "getaddrinfo", fake_agent_dns("93.184.215.14"))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", send)

    with pytest.raises(SSRFValidationError, match="redirect"):
        await safe_agent_http_request(
            "https://agent.example", "/.well-known/agent-card.json",
            connect_timeout=0.1, read_timeout=0.5,
        )


@pytest.mark.asyncio
async def test_legacy_dialogue_rpc_request_body_is_byte_bounded(client, db):
    user = await add_user(db, "wave84-legacy-body-user")
    await db.commit()
    response = await client.post(
        "/a2a/dialogue-rpc",
        headers={"Authorization": f"Bearer {create_access_token(user.id, user.user_type)}"},
        json={
            "jsonrpc": "2.0",
            "method": "dialogues/status",
            "params": {"dialogue_id": "missing", "padding": "x" * 70000},
            "id": "wave84-legacy-large-body",
        },
    )

    assert response.status_code == 413


@pytest.mark.asyncio
async def test_dialogue_retained_strings_are_length_bounded(db):
    owner = await add_user(db, "wave84-string-owner")
    await add_room(db, "wave84-string-room", owner)
    await db.commit()
    long_text = "x" * 1025

    with pytest.raises(HTTPException) as dialogue_id_error:
        await server.rpc_dialogues_create({
            "room_id": "wave84-string-room",
            "dialogue_id": long_text,
            "initiator_agent": "hub",
            "participants": ["agent"],
        }, owner)
    assert dialogue_id_error.value.status_code == 400

    with pytest.raises(HTTPException) as participant_error:
        await server.rpc_dialogues_create({
            "room_id": "wave84-string-room",
            "initiator_agent": "hub",
            "participants": [long_text],
        }, owner)
    assert participant_error.value.status_code == 400

    with pytest.raises(HTTPException) as topic_error:
        await server.rpc_dialogues_run({
            "room_id": "wave84-string-room",
            "participants": ["agent"],
            "topic": long_text,
        }, owner)
    assert topic_error.value.status_code == 400

    assert not server.DIALOGUES


@pytest.mark.asyncio
async def test_materialized_response_cancellation_closes_stream(monkeypatch):
    """Regression assertion for cancellation-safe outbound response cleanup."""
    class ClosingStream(ChunkStream):
        def __init__(self):
            super().__init__([], delay=0.01, infinite=True)
            self.started = asyncio.Event()
            self.closed = False

        async def __aiter__(self):
            self.started.set()
            async for chunk in super().__aiter__():
                yield chunk

        async def aclose(self):
            self.closed = True

    stream = ClosingStream()
    install_streaming_transport(monkeypatch, stream)
    request_task = asyncio.create_task(safe_agent_http_request(
        "https://agent.example", "/a2a/rpc", method="POST", json_body={"jsonrpc": "2.0"},
        connect_timeout=0.1, read_timeout=5.0,
    ))
    await asyncio.wait_for(stream.started.wait(), timeout=1.0)

    request_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request_task
    assert stream.closed


@pytest.mark.asyncio
async def test_dialogue_run_reservation_releases_if_task_cancelled_before_start(db, monkeypatch):
    owner = await add_user(db, "wave84-cancel-owner")
    await add_room(db, "wave84-cancel-room", owner)
    await db.commit()
    original_create_task = asyncio.create_task

    def canceling_create_task(coro, *args, **kwargs):
        if getattr(coro, "cr_code", None) is not None and coro.cr_code.co_name == "_run_dialogue_loop":
            task = original_create_task(coro, *args, **kwargs)
            task.cancel()
            return task
        return original_create_task(coro, *args, **kwargs)

    monkeypatch.setattr(asyncio, "create_task", canceling_create_task)
    result = await server.rpc_dialogues_run({"room_id": "wave84-cancel-room", "participants": ["agent"]}, owner)
    did = result["dialogue_id"]
    assert did in server.RUNNING_LOOPS

    for _ in range(5):
        await asyncio.sleep(0)
    assert did not in server.RUNNING_LOOPS


@pytest.mark.asyncio
async def test_dialogue_loop_slot_is_held_until_final_broadcast_finishes(db, monkeypatch):
    owner = await add_user(db, "wave84-final-owner")
    room = await add_room(db, "wave84-final-room", owner)
    await db.commit()
    did = "wave84-final-broadcast-loop"
    now = dialogue_common._now()
    server.DIALOGUES[did] = {
        "dialogue_id": did,
        "room_id": room.id,
        "created_by_user_id": owner.id,
        "initiator_agent": "hub",
        "participants": ["hub"],
        "topic": "final broadcast",
        "status": "active",
        "current_turn": 0,
        "max_turns": 1,
        "turns": [],
        "created_at": now,
        "expires_at": now + timedelta(minutes=5),
        "ended_at": None,
        "reason": None,
        "auto_run": True,
    }
    broadcast_started = asyncio.Event()
    finish_broadcast = asyncio.Event()

    async def slow_broadcast(room_id, payload):
        broadcast_started.set()
        await finish_broadcast.wait()

    monkeypatch.setattr(server.connection_manager, "broadcast", slow_broadcast)
    loop_task = asyncio.create_task(dialogue_loop._run_dialogue_loop(did))
    await asyncio.wait_for(broadcast_started.wait(), timeout=1.0)

    assert not loop_task.done()
    assert did in server.RUNNING_LOOPS

    loop_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await loop_task
    assert did not in server.RUNNING_LOOPS


@pytest.mark.asyncio
async def test_dialogue_end_rejects_long_reason_before_mutating_state(db):
    owner = await add_user(db, "wave84-reason-owner")
    room = await add_room(db, "wave84-reason-room", owner)
    await db.commit()
    did = "wave84-long-reason-dialogue"
    server.DIALOGUES[did] = dialogue_record(did, room.id, owner.id)

    with pytest.raises(HTTPException) as exc:
        await server.rpc_dialogues_end({"dialogue_id": did, "reason": "x" * 1025}, owner)

    assert exc.value.status_code == 400
    assert server.DIALOGUES[did]["status"] == "active"
    assert server.DIALOGUES[did]["ended_at"] is None


@pytest.mark.asyncio
async def test_stale_task_expiry_is_batched_and_eventually_drains(db):
    """A large timeout backlog must not be materialized in one unbounded query."""
    from sqlalchemy import select

    cutoff = dialogue_common._now() - timedelta(seconds=120)
    for index in range(205):
        db.add(A2ATask(
            id=f"wave84-stale-{index}",
            query="stale",
            source_agent="tester",
            target_agent="agent",
            status="working",
            created_at=cutoff,
        ))
    await db.commit()

    first = await TaskService.expire_stale_tasks(db, 60)
    assert len(first) == 200
    second = await TaskService.expire_stale_tasks(db, 60)
    assert len(second) == 5
    remaining = (await db.execute(
        select(A2ATask).where(A2ATask.id.like("wave84-stale-%"), A2ATask.status.in_(("submitted", "working")))
    )).scalars().all()
    assert remaining == []
