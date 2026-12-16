"""Knowledge write, task failure, websocket fanout, and routine runner regressions."""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from hypothesis import given, seed, settings, strategies as st
from sqlalchemy import delete, select, update

from app.a2a import client as a2a_client
from app.a2a import task_manager
from app.a2a.models import A2ATask
from app.a2a.task_service import TaskService, sanitize_payload
from app.knowledge.models import KnowledgeDoc
from app.knowledge.service import create_doc
from app.models.agent_card import AgentCardRecord
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.permissions.service import PermissionDenied
from app.routines import runner
from app.routines.engine import RoutineOutcome
from app.ws.connection_manager import ConnectionManager, connection_manager
from conftest import engine, test_session as sessions
from test_wave143b_routines_approval_helper_slimming import _routine, _seed_room
from test_wave176b_backend_boundaries import selects

PG_ONLY = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="requires real PG17")
TICK = datetime(2026, 1, 5, 9, tzinfo=timezone.utc)
CREDENTIAL_ERRORS = [
    "Bearer {}",
    "api_key={}",
    "Authorization: Basic {}",
    "Proxy-Authorization: Custom {}",
    "Basic {}",
    "Digest {}",
    "Negotiate {}",
    "Cookie: id={}",
    "https://agent:{}@example.test",
    "remote failure {{'session_token': '{}'}}",
    "-----BEGIN PRIVATE KEY-----\n{}",
]


@pytest.mark.parametrize("template", CREDENTIAL_ERRORS)
@seed(17701)
@settings(max_examples=15)
@given(secret=st.text(alphabet="23456789ABCDEFGHJKLMNPQRSTUVWXYZ", min_size=12, max_size=24))
def test_task_audit_scrub_preserves_safe_context_without_raw_credential(template, secret):
    scrubbed = sanitize_payload({"reason": ["delivery failed", template.format(secret)]})
    assert scrubbed["reason"][0] == "delivery failed"
    assert secret not in scrubbed["reason"][1]
    assert "[REDACTED" in scrubbed["reason"][1]


@pytest.mark.asyncio
@pytest.mark.parametrize("template", CREDENTIAL_ERRORS)
async def test_task_failure_response_uses_persisted_scrubbed_value(db, monkeypatch, template):
    _, room = await _seed_room(db)
    task, _ = await TaskService.create_task(db, query="ping", room_id=room.id)
    await db.commit()
    broadcast = AsyncMock()
    monkeypatch.setattr(connection_manager, "broadcast", broadcast)

    secret = "private-credential-value"
    response = await task_manager.fail_task(task.id, template.format(secret))

    await db.refresh(task)
    assert task.status == response["status"] == "failed"
    assert response["error"] == task.result["error"]
    assert secret not in response["error"]
    assert broadcast.await_args.args[1]["task"]["result"] == task.result


@pytest.mark.asyncio
@pytest.mark.parametrize("result", [None, False, 7, [], "task", {}, {"task": {}},
                                   {"status": False}, {"status": ""}, {"task": None},
                                   {"task": {"id": "remote-without-state"}},
                                   {"task": {"id": "remote", "status": "bogus"}},
                                   {"task": {"id": "remote", "status": {"state": "TASK_STATE_UNSPECIFIED"}}},
                                   {"task": {"id": "remote", "status": {"state": "TASK_STATE_AUTH_REQUIRED"}}},
                                   {"id": "remote", "status": "completedjunk"},
                                   {"task": {"id": "remote", "status": "completed"}, "message": {"parts": []}}])
async def test_remote_malformed_task_is_a_closed_failure(monkeypatch, result):
    remote = AsyncMock(return_value=httpx.Response(
        200, json={"result": result}, request=httpx.Request("POST", "https://example.test"),
    ))
    monkeypatch.setattr(a2a_client, "safe_agent_http_request", remote)

    response = await a2a_client.A2AClient("https://example.test").send_task("ping", task_id="t")
    assert response["id"] == "t"
    assert response["status"] == "failed"
    remote.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["submitted", "working", "input_required", "completed", "failed", "canceled"])
async def test_remote_proto_task_preserves_valid_status(monkeypatch, status):
    remote = AsyncMock(return_value=httpx.Response(
        200, json={"result": {"task": {"id": "remote-id", "status": {"state": "TASK_STATE_" + status.upper()}}}},
        request=httpx.Request("POST", "https://example.test"),
    ))
    monkeypatch.setattr(a2a_client, "safe_agent_http_request", remote)

    response = await a2a_client.A2AClient("https://example.test").send_task("ping", task_id="t")
    assert response == {"id": "remote-id", "status": status}


@pytest.mark.asyncio
async def test_submit_remote_invalid_state_fails_closed(db, monkeypatch):
    name = "w177-invalid-remote"
    db.add(AgentCardRecord(
        agent_name=name, agent_card_url="http://8.8.8.8/invalid",
        capabilities=["x"], is_active=True, last_seen_at=datetime.now(timezone.utc),
    ))
    await db.commit()

    class InvalidRemoteClient:
        async def send_task(self, query, task_id=None, *, return_immediately=True):
            return {"id": task_id, "status": "not-a-local-state", "artifacts": []}

    monkeypatch.setattr(task_manager.client_pool, "get", lambda agent_name, url: InvalidRemoteClient())
    result = await task_manager.submit_task("route this", target_agent=name, route_remote=True)

    assert result["status"] == "failed"
    assert result["error"] == "Agent endpoint returned an invalid task"
    async with sessions() as check:
        persisted = await check.get(A2ATask, result["id"])
        assert persisted.status == "failed"
        assert persisted.result == {"error": "Agent endpoint returned an invalid task"}


@pytest.mark.asyncio
@pytest.mark.parametrize("batch", [False, True], ids=["individual", "batch"])
async def test_ws_stalled_authorization_is_cancelled_and_socket_reaped(batch):
    manager = ConnectionManager()
    manager.send_timeout = 0
    socket = AsyncMock()
    await manager.connect("room", socket, "user")
    manager.register(socket, "room", "user", "connection")
    cancelled = asyncio.Event()

    async def stalled(*args):
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    if batch:
        manager.set_batch_authorization_check("room", stalled)
    else:
        manager.set_authorization_check(socket, stalled)
    await asyncio.wait_for(manager.broadcast("room", {"type": "task_update"}), 1)

    assert cancelled.is_set()
    assert not manager.online
    assert manager._user_connection_count("room", "user") == 0
    socket.send_text.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["inactive", "demoted", "removed", "xmtp"])
async def test_doc_write_revalidates_room_and_role_with_existing_identity_map(db, change):
    owner, room = await _seed_room(db)
    permission = await db.scalar(select(RoomPermission).where(
        RoomPermission.room_id == room.id, RoomPermission.user_id == owner.id,
    ))
    async with sessions() as other:
        if change in {"inactive", "xmtp"}:
            values = {"is_active": False} if change == "inactive" else {"transport": "xmtp"}
            await other.execute(update(Room).where(Room.id == room.id).values(**values))
        elif change == "demoted":
            await other.execute(update(RoomPermission).where(
                RoomPermission.id == permission.id,
            ).values(role="viewer"))
        else:
            await other.execute(delete(RoomPermission).where(RoomPermission.id == permission.id))
        await other.commit()

    if change == "xmtp":
        with pytest.raises(HTTPException) as error:
            await create_doc(db, room.id, "title", "private body", owner.id)
        assert error.value.status_code == 409
    else:
        with pytest.raises(PermissionDenied):
            await create_doc(db, room.id, "title", "private body", owner.id)
    assert await db.scalar(select(KnowledgeDoc.id).where(KnowledgeDoc.room_id == room.id)) is None


@PG_ONLY
@pytest.mark.asyncio
@pytest.mark.parametrize("loaded", [False, True], ids=["cold-session", "loaded-task"])
async def test_task_start_returns_updated_row_without_data_select(db, selects, loaded):
    _, room = await _seed_room(db)
    task, _ = await TaskService.create_task(db, query="ping", room_id=room.id)
    await db.commit()
    async with sessions() as session:
        existing = await session.get(A2ATask, task.id) if loaded else None
        selects.clear()
        started, audit, result = await TaskService.start_task(session, task.id)
        assert started.status == result == "working"
        assert started.room_id == room.id
        assert started.event_seq == audit.event_seq == 2
        if loaded:
            assert started is existing
        assert not [statement for statement in selects if "PG_NOTIFY" not in statement.upper()]


@pytest.mark.asyncio
async def test_task_failure_reports_persisted_state_when_cas_rejects(db, monkeypatch):
    _, room = await _seed_room(db)
    task, _ = await TaskService.create_task(db, query="ping", room_id=room.id)
    task.status = "rejected"
    await db.commit()
    broadcast = AsyncMock()
    monkeypatch.setattr(connection_manager, "broadcast", broadcast)
    result = await task_manager.fail_task(task.id, "private diagnostic")
    assert result["status"] == "rejected"
    assert "private diagnostic" not in str(result)
    broadcast.assert_not_awaited()


@pytest.mark.asyncio
async def test_routine_tick_counts_only_committed_room_outcomes(db, monkeypatch):
    _, broken = await _seed_room(db)
    _, healthy = await _seed_room(db)
    broken.settings_json = {"routines": [_routine("first"), _routine("second")]}
    healthy.settings_json = {"routines": [_routine("healthy")]}
    await db.commit()
    broadcast = AsyncMock()
    monkeypatch.setattr(connection_manager, "broadcast", broadcast)

    async def dispatch(db, room, routine, **kwargs):
        if routine["id"] == "second":
            raise RuntimeError("isolated room failure")
        return RoutineOutcome("dispatched", routine["id"], [(room.id, {"type": "offer"})])

    monkeypatch.setattr(runner, "process_routine", dispatch)
    result = await runner.RoutineRunner(sessions).run_once(TICK)
    assert result["errors"] == result["rooms"] == result["dispatched"] == 1
    broadcast.assert_awaited_once_with(healthy.id, {"type": "offer"})
