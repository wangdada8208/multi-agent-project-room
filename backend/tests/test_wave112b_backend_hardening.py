"""Wave 112B regression tests for A2A, upload, room, and delivery boundaries."""

from __future__ import annotations

import uuid
from contextlib import contextmanager

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from fastapi import HTTPException
from sqlalchemy import event, func, insert, select
from sqlalchemy.engine import Engine

from app.a2a.dialogue_rpc import rpc_dialogues_create
from app.a2a.models import A2ATask
from app.chat.service import save_message
from app.chat.task_reconciler import TaskReconciler
from app.core.security import create_access_token
from app.files import routes as file_routes
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import ConnectionManager
from conftest import test_session as session_factory
from test_a2a_protocol_v1_linux import actors, message
from test_ws_reliable_delivery_linux import setup_delivery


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


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


@pytest.mark.asyncio
@given(room_id=st.sampled_from([".", "..", "a/b", "a\\b", "nul\x00id", "white space"]))
@hypothesis_settings(
    max_examples=6,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_dialogue_room_id_rejects_filesystem_unsafe_shape_before_sql(db, room_id):
    owner = User(username=f"w112-dialogue-{uuid.uuid4().hex[:10]}", display_name="Owner", user_type="human")
    db.add(owner)
    await db.commit()

    with _capture_sql() as statements:
        with pytest.raises(HTTPException) as exc:
            await rpc_dialogues_create(
                {"room_id": room_id, "initiator_agent": "hub", "participants": ["Agent B"]},
                owner,
            )

    assert exc.value.status_code == 400
    assert not any(
        statement.lstrip().upper().startswith("INSERT") and "ROOMS" in statement.upper()
        for statement in statements
    )


@pytest.mark.asyncio
async def test_legacy_dotdot_room_cannot_publish_upload_outside_upload_tree(client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(file_routes, "UPLOAD_DIR", tmp_path / "uploads")
    owner = User(username=f"w112-upload-{uuid.uuid4().hex[:10]}", display_name="Owner", user_type="human")
    db.add(owner)
    await db.flush()
    await db.execute(insert(Room).values(
        id="..", name="wave112 legacy unsafe room", transport="hub", created_by=owner.id, is_active=True
    ))
    await db.execute(insert(RoomPermission).values(room_id="..", user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    response = await client.post(
        "/api/v1/rooms/%2E%2E/files/upload",
        headers=_headers(owner),
        files={"file": ("note.txt", b"must stay inside the upload tree")},
    )

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "Invalid room storage path"
    assert [path for path in tmp_path.iterdir() if path.is_file()] == []


@pytest.mark.asyncio
@given(raw_key=st.sampled_from([0, 1.5, True, [], {}, ""]))
@hypothesis_settings(
    max_examples=6,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_a2a_client_idempotency_key_must_be_a_nonempty_string(client, db, actors, raw_key):
    data = message(actors)
    data["message"]["metadata"]["clientMessageId"] = raw_key

    response = await client.post(
        "/a2a/rpc",
        headers=actors.headers["owner"],
        json={"jsonrpc": "2.0", "method": "SendMessage", "params": data, "id": 1},
    )

    body = response.json()
    assert "result" not in body, body
    assert await db.scalar(select(func.count()).select_from(A2ATask)) == 0


@pytest.mark.asyncio
async def test_room_close_missing_and_foreign_share_one_denial_response(client, db):
    suffix = uuid.uuid4().hex[:10]
    owner = User(username=f"w112-owner-{suffix}", display_name="Owner", user_type="human")
    outsider = User(username=f"w112-outsider-{suffix}", display_name="Outsider", user_type="human")
    db.add_all([owner, outsider])
    await db.flush()
    room = Room(name=f"wave112 close oracle {suffix}", transport="hub", created_by=owner.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    missing = await client.delete(f"/api/v1/rooms/{uuid.uuid4()}", headers=_headers(outsider))
    foreign = await client.delete(f"/api/v1/rooms/{room.id}", headers=_headers(outsider))

    assert missing.status_code == foreign.status_code == 403
    assert missing.json() == foreign.json() == {"detail": "只有房主可以执行此操作"}
    await db.refresh(room)
    assert room.is_active is True


@pytest.mark.asyncio
async def test_message_idempotency_lock_has_no_postgresql_dead_tuple_update(db):
    suffix = uuid.uuid4().hex[:10]
    owner = User(username=f"w112-lock-{suffix}", display_name="Owner", user_type="human")
    db.add(owner)
    await db.flush()
    room = Room(name=f"wave112 lock {suffix}", transport="hub", created_by=owner.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    with _capture_sql() as statements:
        await save_message(
            db,
            room.id,
            owner.id,
            content="idempotent wave112 message",
            client_message_id=f"w112-{suffix}",
        )

    if db.get_bind().dialect.name == "postgresql":
        normalized = [statement.upper().replace(" ", "") for statement in statements]
        assert not any(
            statement.startswith("UPDATEROOMSSETMESSAGE_SEQ=ROOMS.MESSAGE_SEQWHERE")
            for statement in normalized
        ), statements
        assert any(
            statement.lstrip().upper().startswith("SELECT") and "FROM ROOMS" in statement.upper() and "FOR UPDATE" in statement.upper()
            for statement in statements
        ), statements


@pytest.mark.asyncio
async def test_reconciler_repair_lock_has_no_postgresql_dead_tuple_update(db):
    _, _, agent, _, _, task, delivery, _ = await setup_delivery(db)
    reconciler = TaskReconciler(session_factory, ConnectionManager(), "sqlite+aiosqlite:///unused")

    with _capture_sql() as statements:
        await reconciler._repair_offer(delivery.delivery_id, delivery.attempt)

    if db.get_bind().dialect.name == "postgresql":
        normalized = [statement.upper().replace(" ", "") for statement in statements]
        assert not any(
            statement.startswith("UPDATEA2A_TASKSSETEVENT_SEQ=A2A_TASKS.EVENT_SEQ")
            for statement in normalized
        ), statements
        assert any(
            statement.lstrip().upper().startswith("SELECT") and "FROM A2A_TASKS" in statement.upper() and "FOR UPDATE" in statement.upper()
            for statement in statements
        ), statements
    assert task.id == delivery.task_id
    assert agent.id == delivery.agent_user_id


@pytest.mark.asyncio
async def test_list_tasks_rejects_int64_overflow_page_token_before_sql(client, actors):
    with _capture_sql() as statements:
        response = await client.post(
            "/a2a/rpc",
            headers=actors.headers["owner"],
            json={
                "jsonrpc": "2.0",
                "method": "ListTasks",
                "params": {"pageSize": 1, "pageToken": str(2**63)},
                "id": 1,
            },
        )

    body = response.json()
    assert "result" not in body
    assert body["error"]["code"] == -32602
    assert not any("OFFSET" in statement.upper() for statement in statements)


@pytest.mark.asyncio
async def test_task_event_append_fails_closed_when_parent_task_is_missing(db):
    from sqlalchemy.exc import NoResultFound
    from app.a2a.task_service import _append_event

    with pytest.raises(NoResultFound):
        await _append_event(db, f"missing-{uuid.uuid4()}", "probe")

    assert await db.scalar(select(func.count()).select_from(A2ATask)) == 0
