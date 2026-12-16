"""Wave 174B regression/property tests for knowledge, tasks, helper states, rooms, and notifications."""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import string
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine

from app.a2a import task_manager as tm
from app.a2a.models import A2ATask, TaskEvent
from app.a2a.task_service import TaskService
from app.core.security import create_access_token
from app.core.text import validate_xmtp_group_id
from app.helper import work_state as work_state_store
from app.helper.models import AgentSeat, HelperDevice
from app.helper.service_work_states import set_seat_work_state_by_user
from app.knowledge import service as knowledge_service
from app.knowledge.models import KnowledgeDoc
from app.knowledge.routes import CreateDocRequest
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import PermissionDenied
from app.ws.connection_manager import connection_manager
from conftest import engine as test_engine, test_session


HYP = {
    "derandomize": True,
    "database": None,
    "deadline": None,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}
POSTGRES_ONLY = pytest.mark.skipif(
    test_engine.dialect.name != "postgresql",
    reason="Wave 174B row-lock and exact SQL-count gates require real PostgreSQL",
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
    return [
        statement
        for statement in statements
        if statement.lstrip().upper().startswith("SELECT") and "PG_NOTIFY" not in statement.upper()
    ]


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, label: str, *, user_type: str = "human", active: bool = True) -> User:
    suffix = uuid.uuid4().hex[:10]
    user = User(
        id=str(uuid.uuid4()),
        username=f"w174-{label}-{suffix}"[:64],
        display_name=f"wave174 {label}",
        user_type=user_type,
        is_active=active,
    )
    db.add(user)
    await db.flush()
    return user


async def _room(db, owner: User, label: str, *, transport: str = "hub", role: str = "owner") -> Room:
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave174 {label} {uuid.uuid4().hex[:8]}",
        transport=transport,
        created_by=owner.id,
        is_active=True,
        settings_json={},
        settings_version=0,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role=role, invited_by=owner.id))
    await db.flush()
    return room


def _new_helper(owner: User, label: str) -> tuple[HelperDevice, str]:
    helper_id = str(uuid.uuid4())
    helper_secret = secrets.token_urlsafe(24)
    helper_token = f"mhp_{helper_id}.{helper_secret}"
    helper_salt = secrets.token_hex(16)
    helper = HelperDevice(
        id=helper_id,
        owner_user_id=owner.id,
        device_name=f"wave174-{label}"[:64],
        platform="linux",
        token_hash=hashlib.sha256((helper_salt + ":" + helper_token).encode()).hexdigest(),
        token_salt=helper_salt,
        last_seen_at=datetime.now(timezone.utc),
    )
    return helper, helper_token


async def _helper_seat(db, owner: User, room: Room, label: str) -> SimpleNamespace:
    helper, helper_token = _new_helper(owner, label)
    agent = await _user(db, f"{label}-agent", user_type="agent")
    agent.owner_user_id = owner.id
    db.add(helper)
    await db.flush()
    seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=helper.id,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key=f"codex-{uuid.uuid4().hex[:8]}",
        kind="codex",
        xmtp_address="0x" + uuid.uuid4().hex[:40].ljust(40, "0"),
        source="helper",
    )
    db.add(seat)
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id))
    await db.commit()
    return SimpleNamespace(helper=helper, helper_token=helper_token, agent=agent, seat=seat)


async def _seed_task(db, room: Room, *, secret: str = "wave174 task") -> A2ATask:
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=room.id,
        source_agent="hub",
        target_agent="codex",
        query=secret,
        result={"text": secret},
        status="submitted",
        event_seq=1,
        created_at=datetime.now(timezone.utc),
    )
    db.add(task)
    await db.flush()
    return task


async def _waited_race_response(lock_session, start_request, description: str):
    task = asyncio.create_task(start_request())
    observed_wait = False
    try:
        for _ in range(150):
            if task.done():
                response = task.result()
                raise AssertionError(
                    f"{description} completed before the serialization-point lock: "
                    f"HTTP {getattr(response, 'status_code', '?')} {getattr(response, 'text', '')}"
                )
            waiting = await lock_session.scalar(text(
                "SELECT count(*) FROM pg_locks l "
                "JOIN pg_stat_activity a ON a.pid = l.pid "
                "WHERE NOT l.granted AND a.datname = current_database()"
            ))
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError(f"{description} did not wait for the serialization-point row lock")
        await lock_session.commit()
        return await asyncio.wait_for(task, 4)
    finally:
        if lock_session.in_transaction():
            await lock_session.rollback()
        await lock_session.close()
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


# ---------------------------------------------------------------------------
# Rooms/XMTP binding boundary
# ---------------------------------------------------------------------------


@given(st.text(alphabet=string.ascii_letters + string.digits + "._:/+=_-", min_size=1, max_size=128))
@hypothesis_settings(max_examples=24, **HYP)
def test_xmtp_group_id_accepts_only_the_protocol_charset_when_valid_property(value):
    if not value[0].isalnum() or not value[0].isascii():
        with pytest.raises(ValueError):
            validate_xmtp_group_id(value)
    else:
        assert validate_xmtp_group_id(value) == value


@given(
    prefix=st.text(alphabet=string.ascii_letters + string.digits, min_size=1, max_size=24),
    bad=st.sampled_from(["\x00", "\x1f", "\u200b", "\u202e", " ", "\n"]),
)
@hypothesis_settings(max_examples=24, **HYP)
def test_xmtp_group_id_rejects_control_invisible_and_space_chars_property(prefix, bad):
    with pytest.raises(ValueError):
        validate_xmtp_group_id(prefix + bad)


@pytest.mark.asyncio
async def test_xmtp_binding_same_group_second_room_conflicts(client, db):
    first_owner = await _user(db, "xmtp-first")
    second_owner = await _user(db, "xmtp-second")
    first_room = await _room(db, first_owner, "xmtp-first", transport="xmtp")
    second_room = await _room(db, second_owner, "xmtp-second", transport="xmtp")
    await db.commit()
    group_id = "wave174-shared-group"

    first = await client.post(
        f"/api/v1/rooms/{first_room.id}/xmtp-binding",
        headers=_headers(first_owner),
        json={"xmtp_group_id": group_id},
    )
    second = await client.post(
        f"/api/v1/rooms/{second_room.id}/xmtp-binding",
        headers=_headers(second_owner),
        json={"xmtp_group_id": group_id},
    )

    assert first.status_code == 200, first.text
    assert second.status_code == 409, second.text
    assert second.json()["detail"]["code"] == "xmtp_binding_conflict"
    await db.refresh(second_room)
    assert second_room.xmtp_group_id is None


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_xmtp_binding_same_group_concurrent_single_winner_pg(client, db):
    first_owner = await _user(db, "xmtp-race-first")
    second_owner = await _user(db, "xmtp-race-second")
    first_room = await _room(db, first_owner, "xmtp-race-first", transport="xmtp")
    second_room = await _room(db, second_owner, "xmtp-race-second", transport="xmtp")
    await db.commit()
    group_id = "wave174-concurrent-group"

    first, second = await asyncio.gather(
        client.post(
            f"/api/v1/rooms/{first_room.id}/xmtp-binding",
            headers=_headers(first_owner),
            json={"xmtp_group_id": group_id},
        ),
        client.post(
            f"/api/v1/rooms/{second_room.id}/xmtp-binding",
            headers=_headers(second_owner),
            json={"xmtp_group_id": group_id},
        ),
    )

    assert sorted([first.status_code, second.status_code]) == [200, 409], (first.text, second.text)
    async with test_session() as check:
        rows = (await check.execute(select(Room).where(Room.xmtp_group_id == group_id))).scalars().all()
    assert len(rows) == 1
    assert rows[0].id in {first_room.id, second_room.id}


@pytest.mark.asyncio
async def test_xmtp_binding_idempotent_retry_same_room(client, db):
    owner = await _user(db, "xmtp-retry")
    room = await _room(db, owner, "xmtp-retry", transport="xmtp")
    await db.commit()
    group_id = "wave174-retry-group"
    body = {"xmtp_group_id": group_id}

    first = await client.post(f"/api/v1/rooms/{room.id}/xmtp-binding", headers=_headers(owner), json=body)
    second = await client.post(f"/api/v1/rooms/{room.id}/xmtp-binding", headers=_headers(owner), json=body)

    assert first.status_code == second.status_code == 200
    assert first.json()["xmtp_group_id"] == second.json()["xmtp_group_id"] == group_id


@pytest.mark.asyncio
async def test_xmtp_binding_conflict_shape_does_not_identify_the_holder(client, db):
    first_owner = await _user(db, "xmtp-shape-first")
    second_owner = await _user(db, "xmtp-shape-second")
    first_room = await _room(db, first_owner, "xmtp-shape-first", transport="xmtp")
    second_room = await _room(db, second_owner, "xmtp-shape-second", transport="xmtp")
    await db.commit()
    group_id = "wave174-shape-group"
    first = await client.post(
        f"/api/v1/rooms/{first_room.id}/xmtp-binding",
        headers=_headers(first_owner),
        json={"xmtp_group_id": group_id},
    )
    assert first.status_code == 200, first.text

    conflict = await client.post(
        f"/api/v1/rooms/{second_room.id}/xmtp-binding",
        headers=_headers(second_owner),
        json={"xmtp_group_id": group_id},
    )

    assert conflict.status_code == 409
    assert conflict.json() == {
        "detail": {
            "code": "xmtp_binding_conflict",
            "message": "Room is already bound to another group",
        }
    }
    assert first_room.id not in conflict.text


# ---------------------------------------------------------------------------
# Knowledge write boundary and hot path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_knowledge_create_serialization_path_uses_exactly_four_selects_pg(client, db):
    owner = await _user(db, "knowledge-sql")
    room = await _room(db, owner, "knowledge-sql")
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/docs",
            headers=_headers(owner),
            json={"title": "wave174 sql", "content": "knowledge body"},
        )

    assert response.status_code == 200, response.text
    selects = _selects(statements)
    assert len(selects) == 4, selects
    assert sum("FROM USERS" in statement.upper() for statement in selects) >= 2
    assert sum("room_write_lock" in statement for statement in selects) == 1


@pytest.mark.asyncio
async def test_knowledge_create_route_still_rejects_xmtp_without_row(client, db):
    owner = await _user(db, "knowledge-xmtp-route")
    room = await _room(db, owner, "knowledge-xmtp-route", transport="xmtp")
    await db.commit()

    response = await client.post(
        f"/api/v1/rooms/{room.id}/docs",
        headers=_headers(owner),
        json={"title": "secret title", "content": "secret body"},
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "body_not_on_hub"
    assert await db.scalar(select(func.count()).select_from(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id)) == 0


@pytest.mark.asyncio
async def test_knowledge_create_service_rejects_xmtp_without_route(db):
    owner = await _user(db, "knowledge-xmtp-service")
    room = await _room(db, owner, "knowledge-xmtp-service", transport="xmtp")
    await db.commit()

    with pytest.raises(HTTPException) as caught:
        await knowledge_service.create_doc(
            db=db,
            room_id=room.id,
            title="service bypass probe",
            content="body",
            author_id=owner.id,
        )

    assert caught.value.status_code == 409
    assert caught.value.detail == "body_not_on_hub"
    assert await db.scalar(select(func.count()).select_from(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id)) == 0


@pytest.mark.asyncio
async def test_inactive_author_cannot_create_knowledge_doc_at_service_boundary(db):
    owner = await _user(db, "knowledge-inactive", active=False)
    room = await _room(db, owner, "knowledge-inactive")
    await db.commit()

    with pytest.raises(PermissionDenied):
        await knowledge_service.create_doc(
            db=db,
            room_id=room.id,
            title="inactive author",
            content="body",
            author_id=owner.id,
        )
    assert await db.scalar(select(func.count()).select_from(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id)) == 0


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_knowledge_create_waits_for_author_deactivation_lock_pg(client, db):
    owner = await _user(db, "knowledge-race")
    room = await _room(db, owner, "knowledge-race")
    await db.commit()

    lock_session = test_session()
    await lock_session.begin()
    locked_owner = await lock_session.get(User, owner.id, with_for_update=True)
    assert locked_owner is not None
    locked_owner.is_active = False
    await lock_session.flush()

    async def create():
        return await client.post(
            f"/api/v1/rooms/{room.id}/docs",
            headers=_headers(owner),
            json={"title": "race title", "content": "race body"},
        )

    response = await _waited_race_response(lock_session, create, "knowledge create")

    assert response.status_code == 403, response.text
    async with test_session() as check:
        count = await check.scalar(select(func.count()).select_from(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id))
    assert count == 0


@given(st.sampled_from(["\x00", "\x08", "\x0b", "\x0c", "\u200b", "\u202e"]))
@hypothesis_settings(max_examples=12, **HYP)
def test_knowledge_create_schema_rejects_control_or_invisible_title_property(bad):
    with pytest.raises(ValueError):
        CreateDocRequest.model_validate({"title": "visible" + bad + "title", "content": "body"})


@pytest.mark.asyncio
@given(wildcard=st.sampled_from(["%", "_", "\\"]))
@hypothesis_settings(max_examples=6, **HYP)
async def test_knowledge_search_treats_like_wildcards_as_literal_property(client, db, wildcard):
    owner = await _user(db, "knowledge-search")
    room = await _room(db, owner, "knowledge-search")
    marker = f"literal{wildcard}marker{uuid.uuid4().hex[:6]}"
    misleading = f"literalXmarker{uuid.uuid4().hex[:6]}"
    db.add_all([
        KnowledgeDoc(room_id=room.id, title="exact", content=marker, author_id=owner.id),
        KnowledgeDoc(room_id=room.id, title="misleading", content=misleading, author_id=owner.id),
    ])
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{room.id}/docs/search",
        params={"q": marker},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert len(results) == 1
    assert results[0]["title"] == "exact"


# ---------------------------------------------------------------------------
# Task read boundary and SQL ratchets
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_complete_task_cas_hot_path_uses_exactly_two_data_selects_pg(db, monkeypatch):
    owner = await _user(db, "task-complete-sql")
    room = await _room(db, owner, "task-complete-sql")
    task = await _seed_task(db, room)
    await db.commit()

    async def capture_broadcast(room_id, payload):
        return None

    monkeypatch.setattr(connection_manager, "broadcast", capture_broadcast)
    with _capture_sql() as statements:
        result = await tm.complete_task(task.id, {"text": "done"})

    assert result["status"] == "completed", result
    selects = _selects(statements)
    assert len(selects) == 2, selects
    assert sum("FROM A2A_TASKS" in statement.upper() for statement in selects) == 1
    assert sum("FROM ROOMS" in statement.upper() for statement in selects) == 1


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_fail_task_cas_hot_path_uses_exactly_two_data_selects_pg(db, monkeypatch):
    owner = await _user(db, "task-fail-sql")
    room = await _room(db, owner, "task-fail-sql")
    task = await _seed_task(db, room)
    await db.commit()

    async def capture_broadcast(room_id, payload):
        return None

    monkeypatch.setattr(connection_manager, "broadcast", capture_broadcast)
    with _capture_sql() as statements:
        result = await tm.fail_task(task.id, "wave174 controlled failure")

    assert result["status"] == "failed", result
    selects = _selects(statements)
    assert len(selects) == 2, selects
    assert sum("FROM A2A_TASKS" in statement.upper() for statement in selects) == 1
    assert sum("FROM ROOMS" in statement.upper() for statement in selects) == 1


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_cancel_task_cas_hot_path_uses_exactly_three_data_selects_pg(db, monkeypatch):
    owner = await _user(db, "task-cancel-sql")
    room = await _room(db, owner, "task-cancel-sql")
    task = await _seed_task(db, room)
    task.target_agent = None
    await db.commit()

    async def capture_broadcast(room_id, payload):
        return None

    monkeypatch.setattr(connection_manager, "broadcast", capture_broadcast)
    with _capture_sql() as statements:
        result = await tm.cancel_task(task.id)

    assert result["status"] == "canceled", result
    selects = _selects(statements)
    assert len(selects) == 3, selects
    assert sum("FROM A2A_TASKS" in statement.upper() for statement in selects) == 1
    assert sum("FROM AGENT_TASK_DELIVERIES" in statement.upper() for statement in selects) == 1
    assert sum("FROM ROOMS" in statement.upper() for statement in selects) == 1


@pytest.mark.asyncio
async def test_room_task_list_legacy_exact_name_resolution_still_works(client, db):
    owner = await _user(db, "task-name")
    room = await _room(db, owner, "task-name")
    await _seed_task(db, room)
    await db.commit()

    response = await client.get(f"/api/v1/rooms/{room.name}/tasks", headers=_headers(owner))

    assert response.status_code == 200, response.text
    assert [item["room_id"] for item in response.json()["tasks"]] == [room.id]


@pytest.mark.asyncio
@given(secret=st.text(alphabet=string.ascii_letters + string.digits, min_size=8, max_size=32))
@hypothesis_settings(max_examples=4, **HYP)
async def test_xmtp_task_reads_never_reflect_query_or_result_property(client, db, secret):
    owner = await _user(db, "task-redact")
    room = await _room(db, owner, "task-redact", transport="xmtp")
    task = await _seed_task(db, room, secret=secret)
    await db.commit()

    for path in (f"/api/v1/rooms/{room.id}/tasks", f"/api/v1/tasks/{task.id}"):
        response = await client.get(path, headers=_headers(owner))
        assert response.status_code == 200, response.text
        assert secret not in response.text
        assert '"query":""' in response.text or '"query": ""' in response.text


@pytest.mark.asyncio
async def test_xmtp_task_events_redact_payloads(client, db):
    owner = await _user(db, "task-events-redact")
    room = await _room(db, owner, "task-events-redact", transport="xmtp")
    secret = f"event-secret-{uuid.uuid4().hex}"
    task = await _seed_task(db, room, secret=secret)
    db.add(TaskEvent(
        id=str(uuid.uuid4()),
        task_id=task.id,
        event_seq=2,
        event_type="status_changed",
        payload={"body": secret},
        created_at=datetime.now(timezone.utc),
    ))
    await db.commit()

    response = await client.get(f"/api/v1/tasks/{task.id}/events", headers=_headers(owner))

    assert response.status_code == 200, response.text
    assert secret not in response.text
    assert all(event["payload"] is None for event in response.json()["events"])


# ---------------------------------------------------------------------------
# Helper/work-state write serialization and SQL ratchets
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_user_work_state_waits_for_account_deactivation_lock_pg(client, db):
    owner = await _user(db, "workstate-user-race")
    room = await _room(db, owner, "workstate-user-race")
    fixture = await _helper_seat(db, owner, room, "workstate-user-race")

    lock_session = test_session()
    await lock_session.begin()
    locked_owner = await lock_session.get(User, owner.id, with_for_update=True)
    assert locked_owner is not None
    locked_owner.is_active = False
    await lock_session.flush()

    async def write():
        return await client.post(
            f"/api/v1/rooms/{room.id}/seats/{fixture.seat.id}/work-state",
            headers=_headers(owner),
            json={"work_state": "working"},
        )

    response = await _waited_race_response(lock_session, write, "user work-state write")

    assert response.status_code == 403, response.text
    records = await work_state_store.get_room_seat_work_states(room.id, [fixture.seat.id])
    assert records[fixture.seat.id].work_state == "idle"


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_helper_work_state_waits_for_owner_deactivation_lock_pg(client, db):
    owner = await _user(db, "workstate-helper-race")
    room = await _room(db, owner, "workstate-helper-race")
    fixture = await _helper_seat(db, owner, room, "workstate-helper-race")

    lock_session = test_session()
    await lock_session.begin()
    locked_owner = await lock_session.get(User, owner.id, with_for_update=True)
    assert locked_owner is not None
    locked_owner.is_active = False
    await lock_session.flush()

    async def write():
        return await client.post(
            f"/api/v1/rooms/{room.id}/seats/{fixture.seat.id}/work-state",
            headers={"Authorization": f"Bearer {fixture.helper_token}"},
            json={"work_state": "working"},
        )

    response = await _waited_race_response(lock_session, write, "helper work-state write")

    assert response.status_code in {401, 403}, response.text
    records = await work_state_store.get_room_seat_work_states(room.id, [fixture.seat.id])
    assert records[fixture.seat.id].work_state == "idle"


@pytest.mark.asyncio
@POSTGRES_ONLY
async def test_user_work_state_room_close_race_fails_closed_pg(client, db):
    owner = await _user(db, "workstate-close-race")
    room = await _room(db, owner, "workstate-close-race")
    fixture = await _helper_seat(db, owner, room, "workstate-close-race")

    lock_session = test_session()
    await lock_session.begin()
    locked_room = await lock_session.get(Room, room.id, with_for_update=True)
    assert locked_room is not None
    locked_room.is_active = False
    await lock_session.flush()

    async def write():
        return await client.post(
            f"/api/v1/rooms/{room.id}/seats/{fixture.seat.id}/work-state",
            headers=_headers(owner),
            json={"work_state": "working"},
        )

    response = await _waited_race_response(lock_session, write, "room-close work-state write")

    assert response.status_code == 403, response.text
    records = await work_state_store.get_room_seat_work_states(room.id, [fixture.seat.id])
    assert records[fixture.seat.id].work_state == "idle"


@pytest.mark.asyncio
@given(
    role=st.sampled_from(["owner", "member", "viewer"]),
    actor_is_sponsor=st.booleans(),
)
@hypothesis_settings(max_examples=6, **HYP)
async def test_work_state_user_role_matrix_is_exact_property(db, role, actor_is_sponsor):
    room_owner = await _user(db, "workstate-matrix-room-owner")
    sponsor = await _user(db, "workstate-matrix-sponsor")
    actor = sponsor if actor_is_sponsor else await _user(db, "workstate-matrix-actor")
    room = await _room(db, room_owner, "workstate-matrix", role="owner")
    db.add(RoomPermission(
        room_id=room.id,
        user_id=sponsor.id,
        role=role if actor_is_sponsor else "member",
        invited_by=room_owner.id,
    ))
    if actor is not sponsor:
        db.add(RoomPermission(room_id=room.id, user_id=actor.id, role=role, invited_by=room_owner.id))
    fixture = await _helper_seat(db, sponsor, room, "workstate-matrix")
    expected = role == "owner" or (role == "member" and actor_is_sponsor)

    try:
        await set_seat_work_state_by_user(db, actor, room.id, fixture.seat.id, "working")
    except (HTTPException, PermissionDenied) as error:
        assert not expected, error
    else:
        assert expected


@pytest.mark.asyncio
async def test_helper_cannot_write_a_seat_bound_to_another_helper(client, db):
    owner = await _user(db, "workstate-foreign-helper")
    room = await _room(db, owner, "workstate-foreign-helper")
    first = await _helper_seat(db, owner, room, "workstate-first-helper")
    second_helper, second_token = _new_helper(owner, "workstate-second-helper")
    db.add(second_helper)
    await db.commit()

    response = await client.post(
        f"/api/v1/rooms/{room.id}/seats/{first.seat.id}/work-state",
        headers={"Authorization": f"Bearer {second_token}"},
        json={"work_state": "working"},
    )

    assert response.status_code == 404, response.text
    records = await work_state_store.get_room_seat_work_states(room.id, [first.seat.id])
    assert records[first.seat.id].work_state == "idle"


# ---------------------------------------------------------------------------
# Notification/task fanout redaction boundary
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_task_update_broadcast_redacts_xmtp_payload(db, monkeypatch):
    owner = await _user(db, "notify-xmtp")
    room = await _room(db, owner, "notify-xmtp", transport="xmtp")
    secret = f"notify-secret-{uuid.uuid4().hex}"
    task = await _seed_task(db, room, secret=secret)
    await db.commit()
    sent = []

    async def capture(room_id, payload):
        sent.append((room_id, payload))

    monkeypatch.setattr(connection_manager, "broadcast", capture)
    await tm._broadcast_task_update(task)

    assert len(sent) == 1
    rendered = str(sent[0][1])
    assert secret not in rendered
    assert sent[0][1]["task"]["query"] == ""
    assert sent[0][1]["task"]["result"] is None


@pytest.mark.asyncio
async def test_task_update_broadcast_fails_closed_when_transport_lookup_misses(db, monkeypatch):
    secret = f"orphan-secret-{uuid.uuid4().hex}"
    task = A2ATask(
        id=str(uuid.uuid4()),
        room_id=str(uuid.uuid4()),
        source_agent="hub",
        target_agent="codex",
        query=secret,
        result={"text": secret},
        status="working",
        event_seq=1,
        created_at=datetime.now(timezone.utc),
    )
    sent = []

    async def capture(room_id, payload):
        sent.append((room_id, payload))

    monkeypatch.setattr(connection_manager, "broadcast", capture)
    await tm._broadcast_task_update(task)

    assert len(sent) == 1
    assert secret not in str(sent[0][1])
    assert sent[0][1]["task"]["query"] == ""
    assert sent[0][1]["task"]["result"] is None


@pytest.mark.asyncio
async def test_task_update_broadcast_preserves_hub_payload(db, monkeypatch):
    owner = await _user(db, "notify-hub")
    room = await _room(db, owner, "notify-hub", transport="hub")
    body = f"hub-body-{uuid.uuid4().hex}"
    task = await _seed_task(db, room, secret=body)
    await db.commit()
    sent = []

    async def capture(room_id, payload):
        sent.append((room_id, payload))

    monkeypatch.setattr(connection_manager, "broadcast", capture)
    await tm._broadcast_task_update(task)

    assert len(sent) == 1
    assert sent[0][1]["task"]["query"] == body
    assert sent[0][1]["task"]["result"] == {"text": body}


@given(secret=st.text(alphabet=string.ascii_letters + string.digits, min_size=8, max_size=48))
@hypothesis_settings(max_examples=16, **HYP)
def test_metadata_only_task_dict_never_leaks_secret_property(secret):
    task = A2ATask(
        id=str(uuid.uuid4()),
        query=secret,
        result={"text": secret},
        status="completed",
        event_seq=1,
    )

    redacted = tm._metadata_only_task_dict(task)

    assert redacted["query"] == ""
    assert redacted["result"] is None
    assert secret not in str(redacted)
