"""Wave 165B regression/property gates for A2A dialogue and task hot paths.

The tests intentionally pin behavior that failed on the pre-fix implementation:
manual dialogue state was mutated concurrently, dialogue identifiers accepted
padding/invisible controls, dialogue persistence probed and could link a parent
message across rooms, and non-finite remote task results reached JSON storage.
The SQL ratchets run against the same real PostgreSQL + Redis harness as CI.
"""

from __future__ import annotations

import asyncio
import math
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import event, select, update
from sqlalchemy.engine import Engine

from conftest import engine as test_engine, test_session
from test_task_reconciliation_linux import worker
from test_ws_reliable_delivery_linux import setup_delivery

from app.a2a import client as a2a_client_module
from app.a2a import dialogue_rpc
from app.a2a.dialogue_common import (
    DIALOGUES,
    RUNNING_LOOPS,
    DialogueError,
    _bounded_text,
)
from app.a2a.dialogue_rpc import rpc_dialogues_create, rpc_dialogues_send
from app.a2a.models import A2ATask
from app.a2a.task_service import TaskService
from app.a2a import task_manager as tm
from app.chat import delivery_service as ds
from app.chat.models import Message
from app.chat.service import save_message
from app.core.text import metadata_text_is_clean
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


pytestmark = [
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 165B gates require real PostgreSQL",
    ),
]

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=32,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


@contextmanager
def _capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def _selects(statements: list[str]) -> list[str]:
    return [statement for statement in statements if statement.lstrip().upper().startswith("SELECT")]


def _table_reads(statements: list[str], table: str) -> list[str]:
    pattern = re.compile(rf"\bfrom\s+{re.escape(table)}\b", re.IGNORECASE)
    return [statement for statement in _selects(statements) if pattern.search(statement)]


@pytest.fixture(autouse=True)
def clear_dialogue_state():
    DIALOGUES.clear()
    RUNNING_LOOPS.clear()
    yield
    DIALOGUES.clear()
    RUNNING_LOOPS.clear()


async def _user(db, label: str, *, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=f"w165-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"wave165 {label}",
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def _room(db, owner: User, label: str, *, room_id: str | None = None, transport: str = "hub") -> Room:
    room = Room(
        id=room_id or str(uuid.uuid4()),
        name=f"wave165 {label}",
        transport=transport,
        created_by=owner.id,
        is_active=True,
        settings_json={},
        settings_version=0,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.flush()
    return room


def _manual_dialogue(dialogue_id: str, room_id: str, username: str, *, max_turns: int = 1) -> dict:
    now = datetime.now(timezone.utc)
    return {
        "dialogue_id": dialogue_id,
        "room_id": room_id,
        "created_by_user_id": "creator",
        "initiator_agent": username,
        "participants": [username, "Agent B"],
        "status": "active",
        "current_turn": 0,
        "max_turns": max_turns,
        "created_at": now,
        "expires_at": now + timedelta(minutes=5),
        "ended_at": None,
        "reason": None,
    }


def _send_params(dialogue_id: str, user: User, content: str) -> dict:
    return {
        "dialogue_id": dialogue_id,
        "content": content,
        "sender_id": user.id,
        "sender_name": user.username,
        "target_agent": "Agent B",
    }


# Fixed-seed properties
# ---------------------------------------------------------------------------


@given(value=st.text(max_size=96))
@hypothesis_settings(**HYP)
def test_wave165b_property_dialogue_machine_text_is_exact_and_clean(value):
    """Machine-facing dialogue fields never silently trim or carry controls."""
    expected = len(value) <= 96 and value == value.strip() and metadata_text_is_clean(value)
    try:
        result = _bounded_text(value, 96, "field")
    except HTTPException:
        assert not expected
    else:
        assert expected
        assert result == value
        assert result == result.strip()
        assert metadata_text_is_clean(result)


@pytest.mark.asyncio
@given(number=st.floats(allow_nan=True, allow_infinity=True, width=64))
@hypothesis_settings(**HYP)
async def test_wave165b_property_task_completion_result_finite_boundary(db, number):
    """Only finite JSON numbers may cross the task-result storage boundary."""
    task = A2ATask(
        id=str(uuid.uuid4()),
        source_agent="owner",
        target_agent="agent",
        query="finite boundary probe",
        status="working",
    )
    db.add(task)
    await db.flush()
    payload = {"nested": [number]}
    if math.isfinite(number):
        completed, _, code = await TaskService.complete_task(db, task.id, payload)
        assert code == "completed"
        assert completed is not None
    else:
        with pytest.raises(ValueError, match="finite"):
            await TaskService.complete_task(db, task.id, payload)
    await db.rollback()


# Dialogue input and persistence boundaries
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_wave165b_dialogue_create_rejects_trailing_newline_room_id_before_insert(db):
    owner = await _user(db, "room-padding")
    await db.commit()
    base_room_id = f"w165pad{uuid.uuid4().hex[:10]}"

    with pytest.raises(HTTPException) as exc:
        await rpc_dialogues_create(
            {
                "room_id": base_room_id + "\n",
                "initiator_agent": "Agent A",
                "participants": ["Agent B"],
            },
            owner,
        )

    assert exc.value.status_code == 400
    assert await db.get(Room, base_room_id) is None
    assert not DIALOGUES


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_name", ["Agent\u200bB", "Agent\x07B"])
async def test_wave165b_dialogue_create_rejects_invisible_control_participant(db, bad_name):
    owner = await _user(db, "participant-control")
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await rpc_dialogues_create(
            {
                "room_id": f"w165ctl{uuid.uuid4().hex[:10]}",
                "initiator_agent": "Agent A",
                "participants": [bad_name],
            },
            owner,
        )

    assert exc.value.status_code == 400
    assert not DIALOGUES


@pytest.mark.asyncio
async def test_wave165b_dialogue_send_never_parents_cross_room_message(db):
    owner = await _user(db, "cross-parent")
    room = await _room(db, owner, "dialogue room")
    other_room = await _room(db, owner, "other room")
    await db.commit()
    parent = await save_message(
        db,
        other_room.id,
        owner.id,
        "human",
        content="message in another room",
        msg_type="text",
    )
    dialogue_id = parent.id
    DIALOGUES[dialogue_id] = _manual_dialogue(dialogue_id, room.id, owner.username)
    content = f"cross-room probe {uuid.uuid4().hex[:8]}"

    result = await rpc_dialogues_send(_send_params(dialogue_id, owner, content), owner)

    assert result["status"] == "sent"
    stored = (await db.execute(
        select(Message).where(Message.room_id == room.id, Message.content == content)
    )).scalar_one()
    assert stored.parent_id is None


@pytest.mark.asyncio
async def test_wave165b_dialogue_send_has_no_parent_probe_sql(db):
    owner = await _user(db, "parent-probe")
    room = await _room(db, owner, "dialogue room")
    await db.commit()
    dialogue_id = f"dlg-{uuid.uuid4().hex[:16]}"
    DIALOGUES[dialogue_id] = _manual_dialogue(dialogue_id, room.id, owner.username)

    with _capture_sql() as statements:
        result = await rpc_dialogues_send(
            _send_params(dialogue_id, owner, f"probe {uuid.uuid4().hex[:8]}"),
            owner,
        )

    assert result["status"] == "sent"
    # Pre-fix emitted-SQL baseline: one useless SELECT from messages per send.
    assert _table_reads(statements, "messages") == []


@pytest.mark.asyncio
async def test_wave165b_concurrent_dialogue_sends_cannot_exceed_max_turns(db, monkeypatch):
    owner = await _user(db, "turn-race")
    room = await _room(db, owner, "race room")
    await db.commit()
    dialogue_id = f"race-{uuid.uuid4().hex[:12]}"
    DIALOGUES[dialogue_id] = _manual_dialogue(dialogue_id, room.id, owner.username, max_turns=1)

    original_save = dialogue_rpc._save_room_message
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def controlled_save(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            entered.set()
            await release.wait()
        return await original_save(**kwargs)

    monkeypatch.setattr(dialogue_rpc, "_save_room_message", controlled_save)
    params = _send_params(dialogue_id, owner, "concurrent turn")
    first = asyncio.create_task(rpc_dialogues_send(dict(params), owner))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        second = asyncio.create_task(rpc_dialogues_send(dict(params), owner))
        await asyncio.sleep(0.05)
    finally:
        release.set()
    results = await asyncio.gather(first, second, return_exceptions=True)

    successes = [item for item in results if isinstance(item, dict) and item.get("status") == "sent"]
    failures = [item for item in results if isinstance(item, DialogueError)]
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert DIALOGUES[dialogue_id]["current_turn"] == 1


# Task result and reconciliation boundaries
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
async def test_wave165b_remote_client_nonfinite_response_fails_closed(monkeypatch, bad):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "jsonrpc": "2.0",
                "result": {
                    "id": "remote-task",
                    "status": "completed",
                    "artifacts": [{"parts": [{"text": "remote ok"}], "score": bad}],
                },
            }

    async def fake_request(*args, **kwargs):
        return FakeResponse()

    monkeypatch.setattr(a2a_client_module, "safe_agent_http_request", fake_request)
    result = await a2a_client_module.A2AClient("https://agent.example").send_task(
        "remote probe", task_id="remote-task"
    )

    assert result["status"] == "failed"
    assert result["error"] == "Agent endpoint returned invalid JSON numbers"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
async def test_wave165b_remote_nonfinite_result_is_rejected_before_task_write(db, bad):
    task = A2ATask(
        id=str(uuid.uuid4()),
        source_agent="owner",
        target_agent="remote-agent",
        query="remote result probe",
        status="working",
    )
    db.add(task)
    await db.commit()

    with pytest.raises(ValueError, match="finite"):
        await TaskService.complete_task(db, task.id, {"artifacts": [{"score": bad}]})
    await db.rollback()

    async with test_session() as probe:
        fresh = await probe.get(A2ATask, task.id)
        assert fresh.status == "working"
        assert fresh.result is None


@pytest.mark.asyncio
async def test_wave165b_reconciler_agent_validation_is_batched_per_page(db):
    owner, _, agent, _, room, initial, _, _ = await setup_delivery(db)
    for index in range(2):
        source = await save_message(
            db,
            room.id,
            owner.id,
            "human",
            content=f"@{agent.username} batch probe {index}",
            msg_type="text",
        )
        task, _ = await TaskService.create_task(
            db,
            query=source.content,
            target_agent=agent.username,
            room_id=room.id,
            source_message_id=source.id,
        )
        row = await ds.create_delivery(db, task, agent.id)
        await ds.offer(db, row)
    await db.commit()

    recon, _, ws = worker(agent, batch=10)
    with _capture_sql() as statements:
        sent = await recon.run_once()

    assert sent == 3
    assert len([frame for frame in ws.frames if frame["type"] == "agent_task"]) == 3
    # Pre-fix emitted-SQL baseline for three rows: 9 user reads, 3 message reads,
    # 3 room reads, and 3 permission reads.  The page now validates in one set.
    read_counts = (
        len(_table_reads(statements, "users")),
        len(_table_reads(statements, "messages")),
        len(_table_reads(statements, "rooms")),
        len(_table_reads(statements, "room_permissions")),
    )
    assert read_counts == (3, 1, 1, 0)
    assert sum(
        "JOIN room_permissions" in statement for statement in _table_reads(statements, "users")
    ) == 1


@pytest.mark.asyncio
async def test_wave165b_expiry_transport_lookup_is_batched_and_redaction_preserved(db, monkeypatch):
    owner = await _user(db, "expiry-transport")
    hub_room = await _room(db, owner, "expiry hub")
    xmtp_room = await _room(db, owner, "expiry encrypted", transport="xmtp")
    tasks = []
    for index in range(2):
        task, _ = await TaskService.create_task(
            db,
            query=f"expiry hub probe {index}",
            target_agent="agent",
            room_id=hub_room.id,
        )
        tasks.append(task)
    task, _ = await TaskService.create_task(
        db,
        query="expiry encrypted probe",
        target_agent="agent",
        room_id=xmtp_room.id,
    )
    tasks.append(task)
    task_ids = [item.id for item in tasks]
    await db.commit()
    await db.execute(update(A2ATask).where(A2ATask.id.in_(task_ids)).values(
        created_at=datetime.now(timezone.utc) - timedelta(seconds=30)
    ))
    await db.commit()

    frames = []

    async def broadcast(room_id, payload):
        frames.append((room_id, payload))

    monkeypatch.setattr(tm.connection_manager, "broadcast", broadcast)
    with _capture_sql() as statements:
        result = await tm.expire_stale_tasks(timeout_seconds=1)

    assert result["count"] == 3
    room_reads = _table_reads(statements, "rooms")
    # Pre-fix emitted-SQL baseline: one scalar transport SELECT per expired task
    # (three here); expiry batches can fan out to 200 rows.  One IN read now
    # covers the page while missing/failed lookups remain metadata-only.
    assert len(room_reads) == 1
    assert " in " in room_reads[0].lower()
    hub_payloads = [frame["task"] for room_id, frame in frames if room_id == hub_room.id]
    xmtp_payloads = [frame["task"] for room_id, frame in frames if room_id == xmtp_room.id]
    assert len(hub_payloads) == 2
    assert {payload["query"] for payload in hub_payloads} == {"expiry hub probe 0", "expiry hub probe 1"}
    assert len(xmtp_payloads) == 1
    assert xmtp_payloads[0]["query"] == ""
    assert xmtp_payloads[0]["result"] is None
