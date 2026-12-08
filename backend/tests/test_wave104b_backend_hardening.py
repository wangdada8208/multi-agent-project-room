"""Wave 104B regression and property tests for chat/room backend boundaries."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import Engine, event, update

from app.a2a.task_service import TaskService, _append_event
from app.chat.models import Message
from app.chat.room_synchronizer import RoomSynchronizer
from app.chat.service import save_message
from app.chat.task_reconciler import TaskReconciler
from app.config import get_settings
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.room_presence import RoomPresence
from app.models.user import User
from app.ws.connection_manager import ConnectionManager
from conftest import test_session as session_factory
from test_ws_reliable_delivery_linux import setup_delivery


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, prefix: str, *, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=f"{prefix}-{uuid.uuid4().hex[:10]}",
        display_name=f"{prefix} user",
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def _room(db, owner: User, *, name: str | None = None, transport: str = "hub") -> Room:
    room = Room(
        id=str(uuid.uuid4()),
        name=name or f"wave104b {uuid.uuid4().hex[:10]}",
        transport=transport,
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.flush()
    return room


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
async def test_rest_message_page_cannot_overflow_postgres_bigint_offset(client, db):
    owner = await _user(db, "w104-page-owner")
    room = await _room(db, owner)
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages",
        params={"page": 2**63, "limit": 200},
        headers=_headers(owner),
    )

    assert response.status_code == 422, response.text


@pytest.mark.asyncio
@given(page=st.integers(min_value=(2**63 - 1) // 200 + 2, max_value=2**63 + 8))
@hypothesis_settings(max_examples=4, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_rest_message_page_boundary_values_never_reach_database(client, db, page):
    owner = await _user(db, "w104-page-prop")
    room = await _room(db, owner)
    await db.commit()

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/messages",
            params={"page": page, "limit": 200},
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    assert not any("OFFSET" in statement.upper() for statement in statements)


@pytest.mark.asyncio
@given(age_days=st.integers(min_value=1, max_value=30))
@hypothesis_settings(max_examples=8, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_search_observes_the_same_retention_boundary_as_message_history(client, db, age_days):
    owner = await _user(db, "w104-retention-owner")
    room = await _room(db, owner)
    needle = f"needle-{uuid.uuid4().hex[:12]}"
    message = await save_message(db, room.id, owner.id, content=needle)
    await db.execute(
        update(Message)
        .where(Message.id == message.id)
        .values(created_at=datetime.now(timezone.utc) - timedelta(days=age_days))
    )
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search",
        params={"q": needle, "limit": 20},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    expired = age_days >= get_settings().message_retention_days
    assert (len(response.json()["results"]) == 0) == expired
    assert (response.json()["total"] == 0) == expired


@pytest.mark.asyncio
@given(insert_owned_first=st.booleans())
@hypothesis_settings(max_examples=4, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_ambiguous_room_name_never_resolves_across_rooms(client, db, insert_owned_first):
    owner = await _user(db, "w104-ambiguous-owner")
    other = await _user(db, "w104-ambiguous-other")
    shared_name = f"wave104b shared {uuid.uuid4().hex[:10]}"
    owned = Room(id=str(uuid.uuid4()), name=shared_name, transport="hub", created_by=owner.id, is_active=True)
    foreign = Room(id=str(uuid.uuid4()), name=shared_name, transport="hub", created_by=other.id, is_active=True)
    rooms = [owned, foreign] if insert_owned_first else [foreign, owned]
    db.add_all(rooms)
    await db.flush()
    db.add(RoomPermission(room_id=owned.id, user_id=owner.id, role="owner", invited_by=owner.id))
    db.add(RoomPermission(room_id=foreign.id, user_id=other.id, role="owner", invited_by=other.id))
    await db.commit()

    response = await client.get(f"/api/v1/rooms/{shared_name}", headers=_headers(owner))
    bootstrap = await client.get(f"/api/v1/rooms/{shared_name}/bootstrap", headers=_headers(owner))
    exact = await client.get(f"/api/v1/rooms/{owned.id}", headers=_headers(owner))
    exact_bootstrap = await client.get(f"/api/v1/rooms/{owned.id}/bootstrap", headers=_headers(owner))

    assert response.status_code == 404, response.text
    assert bootstrap.status_code == 404, bootstrap.text
    assert exact.status_code == 200, exact.text
    assert exact_bootstrap.status_code == 200, exact_bootstrap.text


class _Socket:
    def __init__(self):
        self.frames = []
        self.closed = False

    async def send_json(self, frame):
        self.frames.append(frame)

    async def close(self, code=1000):
        self.closed = True


@pytest.mark.asyncio
async def test_room_task_progress_reconciliation_uses_constant_shape_for_page(db):
    owner, _, _, _, room, task, _, _ = await setup_delivery(db)
    await _append_event(db, task.id, "task_progress", {"phase": "running", "percent": 10})
    await db.commit()

    def make_worker():
        manager = ConnectionManager()
        ws = _Socket()

        async def authorize():
            return True

        manager.set_authorization_check(ws, authorize)
        manager.register(ws, room.id, owner.id, "connection")
        return TaskReconciler(session_factory, manager, "sqlite+aiosqlite:///unused"), ws

    first_recon, _ = make_worker()
    with _capture_sql() as first_statements:
        await first_recon.run_once()
    first_selects = sum(statement.lstrip().upper().startswith("SELECT") for statement in first_statements)

    for index in range(4):
        extra, _ = await TaskService.create_task(
            db,
            query=f"wave104b batch {index}",
            target_agent="delivery_bot",
            room_id=room.id,
            source_message_id=task.source_message_id,
        )
        await _append_event(db, extra.id, "task_progress", {"phase": "running", "percent": 20 + index})
    await db.commit()

    second_recon, _ = make_worker()
    with _capture_sql() as second_statements:
        await second_recon.run_once()
    second_selects = sum(statement.lstrip().upper().startswith("SELECT") for statement in second_statements)

    assert second_selects - first_selects <= 1


@pytest.mark.asyncio
async def test_presence_snapshot_reads_participants_and_total_in_one_statement(db):
    owner = await _user(db, "w104-presence-owner")
    room = await _room(db, owner)
    stamp = datetime.now(timezone.utc)
    db.add(RoomPresence(
        connection_id="wave104-connection",
        room_id=room.id,
        user_id=owner.id,
        hub_id="wave104-hub",
        joined_at=stamp,
        last_seen_at=stamp,
        lease_until=stamp + timedelta(seconds=30),
    ))
    await db.commit()

    with _capture_sql() as statements:
        snapshot = await RoomSynchronizer.snapshot(db, room.id)

    assert snapshot["online_count"] == 1
    assert len(snapshot["participants"]) == 1
    select_count = sum(statement.lstrip().upper().startswith("SELECT") for statement in statements)
    assert select_count == 1


@pytest.mark.asyncio
async def test_save_message_does_not_pay_post_commit_refresh_roundtrip(db):
    owner = await _user(db, "w104-save-owner")
    room = await _room(db, owner)
    await db.commit()

    with _capture_sql() as statements:
        message = await save_message(db, room.id, owner.id, content="wave104b write path")

    assert message.room_seq >= 1
    assert message.created_at is not None
    assert not any(
        statement.lstrip().upper().startswith("SELECT") and "FROM MESSAGES" in statement.upper()
        for statement in statements
    ), statements
