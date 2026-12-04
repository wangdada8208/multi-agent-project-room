"""Real PostgreSQL + Redis gates for A2A SSE wakeups and SQL budgets."""

import asyncio
import json
import statistics
import time
from contextlib import contextmanager, suppress

import pytest
import redis
from google.protobuf.json_format import MessageToDict
from sqlalchemy import Engine, event, select
from starlette.requests import Request

from a2a.types import a2a_pb2 as pb
from app.a2a import http_protocol as protocol
from app.a2a.models import A2ATask
from app.a2a.task_service import TaskService, _append_event
from app.auth import redis_settings
from app.core.security import create_access_token, decode_access_token, revoke_session
from conftest import engine as test_engine
from test_a2a_protocol_v1_linux import actors, isolated_sse_lifecycle, send

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(test_engine.dialect.name != "postgresql", reason="real PostgreSQL gate"),
]


@pytest.fixture(autouse=True)
def require_real_redis():
    url = redis_settings.effective_redis_url()
    assert url.rstrip("/").endswith("/15")
    client = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
    try:
        assert client.ping() is True
    finally:
        client.close()


SQL_STATEMENT_COUNT = 0


def count_sql_statement(conn, cursor, statement, parameters, context, executemany):
    global SQL_STATEMENT_COUNT
    SQL_STATEMENT_COUNT += 1


event.listen(Engine, "before_cursor_execute", count_sql_statement)


class SqlCount:
    def __init__(self):
        self.value = 0


@contextmanager
def capture_sql():
    start = SQL_STATEMENT_COUNT
    count = SqlCount()
    try:
        yield count
    finally:
        count.value = SQL_STATEMENT_COUNT - start


def sse_request(headers):
    encoded = [(key.lower().encode(), value.encode()) for key, value in headers.items()]
    async def receive():
        return {"type": "http.request"}
    return Request({
        "type": "http",
        "method": "GET",
        "path": "/a2a/tasks/task:subscribe",
        "headers": encoded,
        "query_string": b"",
    }, receive)


async def collect_frames(generator, frames):
    async for frame in generator:
        frames.append((time.monotonic(), frame))


async def wait_for_frame_count(frames, count, timeout=2.0):
    async with asyncio.timeout(timeout):
        while len(frames) < count:
            await asyncio.sleep(0.001)


async def stop_stream(consumer):
    consumer.cancel()
    with suppress(asyncio.CancelledError):
        await consumer


async def legacy_persisted_events(request, task_id, after, rpc_id=None, rpc=False):
    deadline = time.monotonic() + protocol.STREAM_SECONDS
    heartbeat = time.monotonic()
    try:
        async with protocol.sse_session() as db:
            user = await protocol.authenticate(request, db)
            task, room = await protocol.check_task(db, task_id, user)
            snapshot = protocol.self_task(task)
            if room.transport == "xmtp" or task.status == "failed":
                snapshot.ClearField("artifacts")
            data = MessageToDict(pb.StreamResponse(task=snapshot))
    except (protocol.HTTPException, protocol.SQLAlchemyError, TimeoutError):
        yield protocol.subscription_error(rpc_id, rpc)
        return
    if rpc:
        data = {"jsonrpc": "2.0", "id": rpc_id, "result": data}
    yield {"data": json.dumps(protocol.sanitize_payload(data))}
    while time.monotonic() < deadline:
        if await request.is_disconnected():
            return
        try:
            batch = []
            async with protocol.sse_session() as db:
                user = await protocol.authenticate(request, db)
                task, room = await protocol.check_task(db, task_id, user)
                events = await TaskService.get_task_events(db, task_id, after_seq=after, limit=protocol.PAGE_SIZE)
                await db.refresh(task)
                terminal = task.status in protocol.TERMINAL_STATUSES + protocol.INTERRUPTED_STATUSES
                end_seq = task.event_seq
                for event_row in events:
                    from app.a2a.server import _STATUS_TO_TASK_STATE
                    payload = event_row.payload or {}
                    state = payload.get("status") or payload.get("to_status") or payload.get("current_status")
                    if not state:
                        state = {"delivery_created": "submitted", "delivery_acked": "working", "task_progress": "working",
                                 "delivery_cancel_ack": "canceled", "delivery_uncertain": "input_required"}.get(event_row.event_type)
                    index = payload.get("artifact_index")
                    artifacts = protocol.self_task(task).artifacts if room.transport != "xmtp" and task.status == "completed" else []
                    if event_row.event_type == "artifact_update" and type(index) is int and 0 <= index < len(artifacts):
                        artifact_update = pb.TaskArtifactUpdateEvent(task_id=task.id, context_id=task.context_id or "", artifact=artifacts[index], last_chunk=True)
                        data = MessageToDict(pb.StreamResponse(artifact_update=artifact_update))
                    elif event_row.event_type == "task_completed" and room.transport != "xmtp":
                        snapshot = protocol.self_task(task)
                        snapshot.status.state = pb.TASK_STATE_COMPLETED
                        data = MessageToDict(pb.StreamResponse(task=snapshot))
                    else:
                        update = pb.TaskStatusUpdateEvent(task_id=task.id, context_id=task.context_id or "")
                        update.status.state = _STATUS_TO_TASK_STATE.get(state, pb.TASK_STATE_UNSPECIFIED)
                        update.metadata.update({"eventType": event_row.event_type, "eventSeq": event_row.event_seq})
                        if event_row.event_type == "task_progress":
                            update.metadata.update({k: payload[k] for k in ("phase", "percent") if k in payload})
                        data = MessageToDict(pb.StreamResponse(status_update=update))
                    if rpc:
                        data = {"jsonrpc": "2.0", "id": rpc_id, "result": data}
                    batch.append({"id": str(event_row.event_seq), "data": json.dumps(protocol.sanitize_payload(data))})
            for frame in batch:
                yield frame
                after = int(frame["id"])
        except (protocol.HTTPException, protocol.SQLAlchemyError, TimeoutError):
            yield protocol.subscription_error(rpc_id, rpc)
            return
        if terminal and after >= end_seq:
            return
        if not events and time.monotonic() - heartbeat >= protocol.HEARTBEAT_SECONDS:
            heartbeat = time.monotonic()
            yield {"comment": "heartbeat"}
        await asyncio.sleep(protocol.POLL_SECONDS)


async def measure_idle_sql(factory, client, db, actors, seconds=3.0):
    task_id = await send(client, actors)
    task = await db.get(A2ATask, task_id)
    request = sse_request(actors.headers["owner"])
    frames = []
    generator = factory(request, task_id, task.event_seq)
    consumer = asyncio.create_task(collect_frames(generator, frames))
    try:
        await wait_for_frame_count(frames, 1)
        with capture_sql() as sql_count:
            await asyncio.sleep(seconds)
        assert all(frame.get("event") != "error" for _, frame in frames)
        return sql_count.value, []
    finally:
        await stop_stream(consumer)


async def measure_event_latency(factory, client, db, actors):
    task_id = await send(client, actors)
    task = await db.get(A2ATask, task_id)
    request = sse_request(actors.headers["owner"])
    frames = []
    generator = factory(request, task_id, task.event_seq)
    consumer = asyncio.create_task(collect_frames(generator, frames))
    try:
        await wait_for_frame_count(frames, 1)
        await asyncio.sleep(0.35)
        before = len(frames)
        await TaskService.complete_task(db, task_id, [{"text": "wake latency result"}])
        await db.commit()
        started = time.monotonic()
        await wait_for_frame_count(frames, before + 1, timeout=1.5)
        return time.monotonic() - started, frames[-1][1]
    finally:
        await stop_stream(consumer)


async def test_idle_sql_count_ab_reduction_real_postgres_redis(client, db, actors):
    legacy_counts = []
    current_counts = []
    samples = []
    for index in range(5):
        legacy_count, _ = await measure_idle_sql(legacy_persisted_events, client, db, actors)
        current_count, _ = await measure_idle_sql(protocol.persisted_events, client, db, actors)
        legacy_counts.append(legacy_count)
        current_counts.append(current_count)
        samples.append((legacy_count, current_count))
    legacy_median = statistics.median(legacy_counts)
    current_median = statistics.median(current_counts)
    reduction = 1 - (current_median / legacy_median) if legacy_median else -1
    print(
        "A2A SSE idle SQL A/B:",
        "samples=", samples,
        "legacy_median=", legacy_median,
        "current_median=", current_median,
        "reduction=", round(reduction, 4),
    )
    assert legacy_median >= 40
    assert current_median <= 10
    assert reduction >= 0.70


async def test_event_driven_latency_is_not_worse_than_legacy(client, db, actors):
    legacy_latencies = []
    current_latencies = []
    for _ in range(5):
        legacy_latency, legacy_frame = await measure_event_latency(legacy_persisted_events, client, db, actors)
        current_latency, current_frame = await measure_event_latency(protocol.persisted_events, client, db, actors)
        legacy_latencies.append(legacy_latency)
        current_latencies.append(current_latency)
        assert "wake latency result" in legacy_frame["data"]
        assert "wake latency result" in current_frame["data"]
    legacy_median = statistics.median(legacy_latencies)
    current_median = statistics.median(current_latencies)
    print(
        "A2A SSE event latency A/B seconds:",
        "legacy=", legacy_latencies,
        "current=", current_latencies,
        "legacy_median=", legacy_median,
        "current_median=", current_median,
    )
    assert current_median <= 0.25
    assert current_median <= legacy_median + 0.05


async def test_wakeup_burst_events_are_complete_ordered_unique_and_terminal(client, db, actors):
    task_id = await send(client, actors)
    task = await db.get(A2ATask, task_id)
    after = task.event_seq
    request = sse_request(actors.headers["owner"])
    frames = []
    generator = protocol.persisted_events(request, task_id, after)
    consumer = asyncio.create_task(collect_frames(generator, frames))
    try:
        await wait_for_frame_count(frames, 1)
        for percent in (10, 20, 30):
            await _append_event(db, task_id, "task_progress", {"phase": "running", "percent": percent})
            await db.commit()
        await TaskService.cancel_task(db, task_id)
        await db.commit()
        terminal_started = time.monotonic()
        task = await db.get(A2ATask, task_id)
        await db.refresh(task)
        expected_ids = list(range(after + 1, task.event_seq + 1))
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            ids = [int(frame["id"]) for _, frame in frames if frame.get("id")]
            if ids and ids[-1] >= expected_ids[-1]:
                break
            await asyncio.sleep(0.001)
        ids = [int(frame["id"]) for _, frame in frames if frame.get("id")]
        assert ids == expected_ids
        assert len(ids) == len(set(ids))
        assert ids == sorted(ids)
        terminal_latency = time.monotonic() - terminal_started
        assert terminal_latency <= 0.25
        terminal_data = next(frame["data"] for _, frame in frames if frame.get("id") == str(expected_ids[-1]))
        assert "TASK_STATE_CANCELED" in terminal_data
    finally:
        await stop_stream(consumer)


@pytest.mark.parametrize("mode", ["revoked-sid", "revoked-before"])
async def test_session_revocation_closes_sse_without_later_events(client, db, actors, mode):
    task_id = await send(client, actors)
    owner = actors.users["owner"]
    stream_token = create_access_token(owner.id, "human")
    headers = {"Authorization": "Bearer " + stream_token, "A2A-Version": "1.0"}
    request = sse_request(headers)
    frames = []
    generator = protocol.persisted_events(request, task_id, 0)
    consumer = asyncio.create_task(collect_frames(generator, frames))
    try:
        await wait_for_frame_count(frames, 1)
        started = time.monotonic()
        if mode == "revoked-sid":
            claims = decode_access_token(stream_token)
            assert revoke_session(str(claims["sid"]), int(claims["exp"]))
        else:
            response = await client.post("/api/v1/auth/revoke-other-sessions", headers=actors.headers["owner"])
            assert response.status_code == 200, response.text
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not any(frame.get("event") == "error" for _, frame in frames):
            await asyncio.sleep(0.002)
        error_frames = [frame for _, frame in frames if frame.get("event") == "error"]
        assert error_frames, "revoked SSE did not fail closed"
        assert time.monotonic() - started <= 2.8
        ids_before_error = [frame.get("id") for _, frame in frames]
        await _append_event(db, task_id, "task_progress", {"phase": "running", "percent": 99})
        await db.commit()
        await asyncio.sleep(0.35)
        assert [frame.get("id") for _, frame in frames] == ids_before_error
        assert "task_progress" not in error_frames[-1]["data"]
    finally:
        await stop_stream(consumer)
