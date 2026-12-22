"""Wave 115B regression tests for task/event/approval hot-path boundaries."""

from __future__ import annotations

import re
import uuid
from contextlib import contextmanager

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import event, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import NoResultFound

from app.a2a.models import A2ATask, TaskEvent
from app.a2a.task_service import _append_event
from test_a2a_protocol_v1_linux import actors, send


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


@pytest.mark.asyncio
async def test_human_list_tasks_page_does_not_reread_room_and_permission_per_row(client, actors):
    """The SQL pre-filter is already authoritative for human list permission."""
    for _ in range(3):
        await send(client, actors)

    with _capture_sql() as statements:
        response = await client.post(
            "/a2a/rpc",
            headers=actors.headers["owner"],
            json={"jsonrpc": "2.0", "method": "ListTasks", "params": {"pageSize": 3}, "id": 1},
        )

    body = response.json()
    assert response.status_code == 200, response.text
    assert "error" not in body, body
    assert len(body["result"]["tasks"]) == 3
    room_rereads = [
        statement for statement in statements
        if re.match(r"\s*select\s+rooms\.", statement, re.IGNORECASE)
    ]
    permission_rereads = [
        statement for statement in statements
        if re.match(r"\s*select\s+room_permissions\.", statement, re.IGNORECASE)
    ]
    assert room_rereads == []
    assert permission_rereads == []


@pytest.mark.asyncio
async def test_create_approval_task_validation_does_not_run_expiry_scan(client, db, actors):
    """Approval creation validates the task in its own locked transaction."""
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=actors.room.id,
        source_agent=actors.users["owner"].id,
        target_agent=actors.users["agent"].username,
        query="approval validation probe",
        status="working",
    )
    db.add(task)
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{actors.room.id}/approvals",
            headers=actors.headers["owner"],
            json={"title": "approval link", "description": "metadata only", "task_id": task.id},
        )

    assert response.status_code == 200, response.text
    expiry_scans = [
        statement for statement in statements
        if "a2a_tasks" in statement.lower()
        and "created_at <" in statement.lower()
        and "status in" in statement.lower()
        and statement.lstrip().upper().startswith("SELECT")
    ]
    assert expiry_scans == []


@pytest.mark.asyncio
async def test_task_event_sequence_at_postgres_int4_max_fails_closed_before_overflow(db):
    """A full signed-int4 event sequence must not become a database overflow error."""
    task, _ = await _append_event_probe_task(db)
    task_id = task.id
    task.event_seq = 2**31 - 1
    await db.commit()
    before = await db.scalar(select(TaskEvent.event_seq).where(TaskEvent.task_id == task_id))

    with pytest.raises(NoResultFound):
        await _append_event(db, task_id, "overflow_probe")
    await db.rollback()

    after = await db.scalar(select(TaskEvent.event_seq).where(TaskEvent.task_id == task_id))
    assert after == before


async def _append_event_probe_task(db):
    from app.models.user import User
    user = User(username=f"w115-events-{uuid.uuid4().hex[:8]}", display_name="events", user_type="human")
    db.add(user)
    await db.flush()
    task = A2ATask(
        id=str(uuid.uuid4()),
        source_agent=user.id,
        target_agent="agent-x",
        query="event boundary probe",
        status="working",
    )
    db.add(task)
    await db.flush()
    await db.commit()
    return task, user


@pytest.mark.asyncio
@given(
    bad_seq=st.one_of(
        st.integers().filter(lambda value: value < 1 or value > 2**31 - 1),
        st.booleans(),
        st.floats(),
        st.text(),
    )
)
@hypothesis_settings(
    max_examples=8,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_task_event_explicit_sequence_shape_is_validated_before_sql(db, bad_seq):
    with pytest.raises(ValueError, match="event sequence"):
        await _append_event(db, f"missing-{uuid.uuid4()}", "boundary_probe", explicit_seq=bad_seq)
    await db.rollback()
