"""Wave 109B regression tests for backend task, delivery, and rate-limit boundaries."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import event, func, select
from sqlalchemy.engine import Engine

from app.a2a import task_manager as tm
from app.a2a.task_service import TaskService
from app.auth.rate_limit_proxy import _client_ip
from app.a2a.dialogue_rpc import rpc_dialogues_create
from app.chat import delivery_service as ds
from app.models.room import Room
from app.models.user import User
from test_ws_reliable_delivery_linux import setup_delivery


async def _register_user(client, username: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "password": "Password123!",
            "display_name": f"User {username}",
        },
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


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
@given(existing_first=st.booleans())
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_task_detail_missing_and_foreign_share_one_no_access_response(client, db, existing_first):
    suffix = uuid.uuid4().hex[:10]
    owner_headers = await _register_user(client, f"w109_owner_{suffix}")
    outsider_headers = await _register_user(client, f"w109_outsider_{suffix}")
    room_response = await client.post(
        "/api/v1/rooms",
        json={"name": f"wave109 task oracle {suffix}"},
        headers=owner_headers,
    )
    assert room_response.status_code == 200, room_response.text
    room_id = room_response.json()["room"]["id"]
    result = await tm.submit_task(
        query="confidential wave109 task",
        target_agent="Codex",
        source_agent="hub",
        room_id=room_id,
        route_remote=False,
    )
    foreign_path = f"/api/v1/tasks/{result['id']}"
    missing_path = f"/api/v1/tasks/{uuid.uuid4()}"
    ordered = [(missing_path, owner_headers), (foreign_path, outsider_headers)]
    if not existing_first:
        ordered.reverse()

    responses = []
    for path, headers in ordered:
        responses.append(await client.get(path, headers=headers))

    assert [response.status_code for response in responses] == [403, 403]
    assert [response.json() for response in responses] == [
        {"detail": "No access to task room"},
        {"detail": "No access to task room"},
    ]


@pytest.mark.asyncio
@given(extra_length=st.integers(min_value=1, max_value=92))
@hypothesis_settings(
    max_examples=8,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_dialogue_create_room_id_is_bounded_to_storage_shape_before_sql(db, extra_length):
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w109_dialogue_{uuid.uuid4().hex[:10]}",
        display_name="wave109 dialogue owner",
        user_type="human",
    )
    db.add(owner)
    await db.commit()
    room_id = "r" * (36 + extra_length)

    with _capture_sql() as statements:
        with pytest.raises(HTTPException) as exc:
            await rpc_dialogues_create({
                "room_id": room_id,
                "initiator_agent": "hub",
                "participants": ["Agent B"],
            }, owner)

    assert exc.value.status_code == 400
    assert not any(
        statement.lstrip().upper().startswith("INSERT") and "ROOMS" in statement.upper()
        for statement in statements
    )
    room_count = await db.scalar(select(func.count()).select_from(Room).where(Room.id == room_id))
    assert room_count == 0


@pytest.mark.asyncio
@given(status=st.sampled_from(["bogus", "completed", "failed", "canceled", "rejected", "submitted"]))
@hypothesis_settings(
    max_examples=6,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_link_approval_rejects_out_of_contract_status_before_mutation(db, status):
    task, _ = await TaskService.create_task(
        db,
        query=f"wave109 approval state {uuid.uuid4().hex[:8]}",
        target_agent="wave109-agent",
        source_agent="hub",
    )
    before_status = task.status

    with pytest.raises(ValueError, match="invalid approval-linked task status"):
        await TaskService.link_approval(db, task.id, f"approval-{uuid.uuid4().hex[:8]}", status=status)

    assert task.status == before_status
    assert task.approval_id is None


@given(value=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.:!@#$%^&*()-", min_size=65, max_size=512))
@hypothesis_settings(max_examples=30, derandomize=True, database=None, deadline=None)
def test_trusted_forwarded_client_bucket_key_is_bounded_and_stable(value):
    request = SimpleNamespace(
        client=SimpleNamespace(host="172.18.0.2"),
        headers={"X-Forwarded-For": value},
    )

    first = _client_ip(request)
    second = _client_ip(request)

    assert first == second
    assert len(first) <= 64
    assert value not in first


@pytest.mark.asyncio
async def test_delivery_control_locks_postgresql_task_row_without_dead_tuple_update(db):
    _, _, agent, _, _, task, delivery, raw = await setup_delivery(db)
    assert delivery.task_id == task.id

    with _capture_sql() as statements:
        result = await ds.control(db, agent.id, "wave109-lock-check", raw)
        await db.commit()

    assert result["accepted"] is True
    dead_tuple_writes = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("UPDATE")
        and "EVENT_SEQ=A2A_TASKS.EVENT_SEQ" in statement.upper().replace(" ", "")
    ]
    assert dead_tuple_writes == [], dead_tuple_writes
    if db.get_bind().dialect.name == "postgresql":
        task_reads = [
            statement for statement in statements
            if statement.lstrip().upper().startswith("SELECT") and "FROM A2A_TASKS" in statement.upper()
        ]
        assert any("FOR UPDATE" in statement.upper() for statement in task_reads), task_reads
