"""Room content authorization and PostgreSQL query budgets."""
from datetime import datetime, timezone

import pytest
from hypothesis import given, seed, settings, strategies as st
from sqlalchemy import delete, func, select, update

from app.a2a.models import A2ATask, TaskEvent
from app.a2a.task_service import TaskService
from app.api import search
from app.chat import service as chat_service
from app.files import routes as files
from app.files.models import RoomFile
from app.knowledge.models import KnowledgeDoc
from app.knowledge.service import search_docs
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from conftest import engine, test_session as sessions
from test_wave143b_routines_approval_helper_slimming import _capture_sql, _headers, _seed_room

pytestmark = pytest.mark.asyncio
PG_ONLY = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="requires real PostgreSQL")


def _selects(statements):
    return [statement for statement in statements if statement.lstrip().upper().startswith("SELECT")]


async def _revoke(db, owner_id, room_id, change):
    if change == "account":
        await db.execute(update(User).where(User.id == owner_id).values(is_active=False))
    elif change == "membership":
        await db.execute(delete(RoomPermission).where(
            RoomPermission.room_id == room_id, RoomPermission.user_id == owner_id,
        ))
    elif change == "viewer":
        await db.execute(update(RoomPermission).where(
            RoomPermission.room_id == room_id, RoomPermission.user_id == owner_id,
        ).values(role="viewer"))
    elif change == "closed":
        await db.execute(update(Room).where(Room.id == room_id).values(is_active=False))
    elif change == "xmtp":
        await db.execute(update(Room).where(Room.id == room_id).values(transport="xmtp"))
    else:
        raise AssertionError(change)
    await db.commit()


@PG_ONLY
@pytest.mark.parametrize("bytes_sent", [1, 8193])
@pytest.mark.parametrize("change", ["account", "membership", "viewer", "closed", "xmtp"])
async def test_upload_revalidates_after_stream(client, db, monkeypatch, tmp_path, change, bytes_sent):
    owner, room = await _seed_room(db)
    monkeypatch.setattr(files, "UPLOAD_DIR", tmp_path)
    original = files.write_upload_temp

    async def write_then_revoke(*args, **kwargs):
        size = await original(*args, **kwargs)
        assert size == bytes_sent
        async with sessions() as other_db:
            await _revoke(other_db, owner.id, room.id, change)
        return size

    monkeypatch.setattr(files, "write_upload_temp", write_then_revoke)
    response = await client.post(
        f"/api/v1/rooms/{room.id}/files/upload",
        files={"file": ("note.txt", b"a" * bytes_sent, "text/plain")},
        headers=_headers(owner),
    )
    assert response.status_code == (409 if change == "xmtp" else 403), response.text
    assert await db.scalar(select(func.count()).select_from(RoomFile)) == 0
    assert list((tmp_path / room.id).iterdir()) == []


@PG_ONLY
@pytest.mark.parametrize("offset", [0, 1, 1000000])
@pytest.mark.parametrize("change", ["account", "membership", "closed", "xmtp"])
async def test_message_search_revalidates_when_querying_bodies(client, db, monkeypatch, change, offset):
    owner, room = await _seed_room(db)
    await chat_service.save_message(db, room.id, owner.id, content="private marker")
    original = search.ensure_room_role

    async def authorize_then_revoke(room_id, user, request_db):
        authorized_room, permission = await get_access(room_id, user, request_db)
        original(authorized_room, permission)
        async with sessions() as other_db:
            await _revoke(other_db, owner.id, room.id, change)
        return authorized_room, permission

    get_access = search.get_room_access
    monkeypatch.setattr(search, "get_room_access", authorize_then_revoke)
    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search",
        params={"q": "marker", "offset": offset},
        headers=_headers(owner),
    )
    assert response.status_code == 200, response.text
    assert response.json()["results"] == []
    assert response.json()["total"] == 0


@pytest.mark.parametrize("first,last", [
    ("match", "match"), ("match", "miss"), ("miss", "match"),
    (" ", "match"), ("match", " "), ("%", "_"),
])
async def test_doc_search_rejects_duplicate_query(client, db, first, last):
    owner, room = await _seed_room(db)
    response = await client.get(
        f"/api/v1/rooms/{room.id}/docs/search",
        params=[("q", first), ("q", last)],
        headers=_headers(owner),
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid search query"}


@PG_ONLY
@pytest.mark.parametrize("term", ["marker", "literal%", "literal_", "literal\\", "字", "🎉"])
@seed(179202605)
@settings(max_examples=5, deadline=None)
@given(suffix=st.text(alphabet="abcxyz012345", min_size=1, max_size=10))
async def test_doc_search_ties_have_stable_capped_order(term, suffix):
    async with sessions() as db:
        owner, room = await _seed_room(db)
        timestamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
        ids = [f"{room.id[:8]}-{i:02d}" for i in range(23)]
        db.add_all(KnowledgeDoc(
            id=doc_id, room_id=room.id, author_id=owner.id,
            title=f"{suffix} {term}", content="body", updated_at=timestamp,
        ) for doc_id in reversed(ids))
        await db.commit()
        with _capture_sql() as statements:
            hits = await search_docs(db, room.id, term)
    assert [hit["id"] for hit in hits] == ids[:20]
    order_by = _selects(statements)[0].split("ORDER BY", 1)[1]
    assert "knowledge_docs.id" in order_by


@PG_ONLY
@pytest.mark.parametrize("transport", ["hub", "xmtp"])
@pytest.mark.parametrize("with_tasks", [False, True])
async def test_task_list_exact_room_select_budget(client, db, transport, with_tasks):
    owner, room = await _seed_room(db, transport=transport)
    if with_tasks:
        db.add(A2ATask(room_id=room.id, query="private query", result={"body": "private result"}))
        await db.commit()

    with _capture_sql() as statements:
        response = await client.get(f"/api/v1/rooms/{room.id}/tasks", headers=_headers(owner))
    assert response.status_code == 200, response.text
    tasks = response.json()["tasks"]
    assert len(tasks) == int(with_tasks)
    if tasks:
        assert tasks[0]["query"] == ("" if transport == "xmtp" else "private query")
        assert tasks[0]["result"] == (None if transport == "xmtp" else {"body": "private result"})
    selects = _selects(statements)
    # Original path selected the room before loading room and grant together.
    assert len(selects) == 4, selects


@PG_ONLY
@pytest.mark.parametrize("initial_status", ["submitted", "queued", "working"])
@pytest.mark.parametrize("room_bound", [False, True])
async def test_pause_select_budget_and_audit_event(db, initial_status, room_bound):
    _, room = await _seed_room(db)
    task = A2ATask(room_id=room.id if room_bound else None, query="pause me", status=initial_status)
    db.add(task)
    await db.commit()

    # Use a fresh session so the task has not already been loaded.
    async with sessions() as worker_db:
        with _capture_sql() as statements:
            await TaskService.pause_task(worker_db, task.id, reason="review")
            await worker_db.commit()
    selects = _selects(statements)
    # Original room-bound path selected room_id and then called pg_notify.
    assert len(selects) == 1, selects
    assert ("pg_notify" in selects[0]) == room_bound

    assert await db.scalar(select(A2ATask.status).where(A2ATask.id == task.id)) == "input_required"
    event = await db.scalar(select(TaskEvent).where(TaskEvent.task_id == task.id))
    assert event.event_seq == 1
    assert event.payload == {"to_status": "input_required", "reason": "review"}
