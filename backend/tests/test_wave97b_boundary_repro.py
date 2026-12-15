"""Wave 97B reproduction tests for backend boundary defects.

These tests intentionally exercise the real PostgreSQL types used in CI: room
cursors, task-event cursors and activity integer metadata must fail at the
HTTP boundary instead of reaching asyncpg as storage errors.
"""
from __future__ import annotations

import json
import uuid
from base64 import urlsafe_b64encode
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from sqlalchemy import Engine, event

from app.a2a import task_manager as tm
from app.approval.models import Approval
from app.approval.service import list_approvals
from app.chat.service import save_message
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _room_cursor(created_at: str, room_id: str = "00000000-0000-0000-0000-000000000000") -> str:
    payload = json.dumps([created_at, room_id], separators=(",", ":"))
    return urlsafe_b64encode(payload.encode()).decode().rstrip("=")


@contextmanager
def capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


@pytest.mark.asyncio
async def test_room_list_rejects_naive_cursor_before_database(client, auth_headers):
    cursor = _room_cursor("2026-01-01T00:00:00")
    response = await client.get(f"/api/v1/rooms?cursor={cursor}", headers=auth_headers)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_home_summary_rejects_naive_cursor_before_database(client, auth_headers):
    cursor = _room_cursor("2026-01-01T00:00:00")
    response = await client.get(f"/api/v1/home-summary?cursor={cursor}", headers=auth_headers)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_task_events_reject_integer_cursor_above_storage_range(client, auth_headers):
    room_response = await client.post("/api/v1/rooms", json={"name": "cursor task room"}, headers=auth_headers)
    assert room_response.status_code == 200, room_response.text
    room_id = room_response.json()["room"]["id"]
    submitted = await tm.submit_task(query="cursor boundary", room_id=room_id, route_remote=False)

    response = await client.get(
        f"/api/v1/tasks/{submitted['id']}/events",
        params={"after_seq": 2**31},
        headers=auth_headers,
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_activity_event_rejects_stream_seq_above_postgres_integer(client, db):
    agent = User(
        id=str(uuid.uuid4()),
        username=f"wave97-agent-{uuid.uuid4().hex[:8]}",
        display_name="Wave97 Agent",
        user_type="agent",
    )
    room = Room(id=str(uuid.uuid4()), name="wave97 activity", transport="hub", is_active=True)
    db.add_all([agent, room])
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    await db.commit()

    response = await client.post(
        f"/api/v1/rooms/{room.id}/activity",
        headers={"Authorization": "Bearer " + create_access_token(agent.id, agent.user_type)},
        json={"events": [{
            "id": str(uuid.uuid4()),
            "room_id": room.id,
            "actor_kind": "agent",
            "actor_id": agent.id,
            "kind": "action_finished",
            "status": "ok",
            "stream_seq": 2**31,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }]},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_room_search_uses_one_search_statement_for_count_and_page(client, db):
    owner = User(
        id=str(uuid.uuid4()),
        username=f"wave97-search-{uuid.uuid4().hex[:8]}",
        display_name="Wave97 Search",
        user_type="human",
    )
    room = Room(id=str(uuid.uuid4()), name="wave97 search", transport="hub", is_active=True)
    db.add_all([owner, room])
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()
    await save_message(db, room.id, owner.id, content="bounded search needle")
    await save_message(db, room.id, owner.id, content="another needle")

    with capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/messages/search",
            params={"q": "needle", "limit": 20},
            headers={"Authorization": "Bearer " + create_access_token(owner.id, owner.user_type)},
        )

    assert response.status_code == 200, response.text
    assert response.json()["total"] == 2
    assert len(response.json()["results"]) == 2
    assert len(statements) == 3
    assert sum("FROM messages" in statement for statement in statements) == 1


@pytest.mark.asyncio
async def test_approval_offset_pages_have_deterministic_tie_breaker(db):
    owner = User(
        id=str(uuid.uuid4()),
        username=f"wave97-approval-{uuid.uuid4().hex[:8]}",
        display_name="Wave97 Approval",
        user_type="human",
    )
    room = Room(id=str(uuid.uuid4()), name="wave97 approvals", transport="hub", is_active=True)
    db.add_all([owner, room])
    await db.flush()
    same_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    ids = [str(uuid.uuid4()) for _ in range(3)]
    for approval_id in ids:
        db.add(Approval(
            id=approval_id,
            room_id=room.id,
            requestor_id=owner.id,
            title="same timestamp",
            created_at=same_time,
        ))
    await db.commit()

    pages = [
        await list_approvals(db, room.id, page=page, limit=1)
        for page in (1, 2, 3)
    ]
    page_ids = [page[0].id for page in pages]
    assert sorted(page_ids) == sorted(ids)
    assert len(set(page_ids)) == 3
    assert page_ids == sorted(ids, reverse=True)
