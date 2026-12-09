"""Wave 118B regression and property tests for search/SSE/WS/export boundaries."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st

from app.a2a.models import A2ATask
from app.core.security import create_access_token
from app.files import routes as file_routes
from app.files.models import RoomFile
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _owner_outsider_room(db, label: str):
    owner = User(username=f"w118-{label}-owner-{uuid.uuid4().hex[:8]}", display_name="Owner", user_type="human")
    outsider = User(username=f"w118-{label}-out-{uuid.uuid4().hex[:8]}", display_name="Outsider", user_type="human")
    db.add_all([owner, outsider])
    await db.flush()
    room = Room(name=f"w118 {label}", created_by=owner.id, transport="hub", is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return owner, outsider, room


def _stale_task(room: Room, owner: User) -> A2ATask:
    return A2ATask(
        id=str(uuid.uuid4()),
        room_id=room.id,
        source_agent=owner.id,
        target_agent="stale-agent",
        query="stale boundary probe",
        status="working",
        created_at=datetime.now(timezone.utc) - timedelta(hours=2),
    )


@pytest.mark.asyncio
async def test_task_read_cannot_expire_task_before_room_authorization(client, db):
    owner, outsider, room = await _owner_outsider_room(db, "lazy-expiry")
    task = _stale_task(room, owner)
    db.add(task)
    await db.commit()

    denied = await client.get(f"/api/v1/tasks/{task.id}", headers=_headers(outsider))

    assert denied.status_code == 403, denied.text
    await db.refresh(task)
    assert task.status == "working"

    allowed = await client.get(f"/api/v1/tasks/{task.id}", headers=_headers(owner))
    assert allowed.status_code == 200, allowed.text
    await db.refresh(task)
    assert task.status == "failed"


@pytest.mark.asyncio
@given(actor_kind=st.sampled_from(["outsider", "owner"]))
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_task_lazy_expiry_never_crosses_room_authorization_property(client, db, actor_kind):
    owner, outsider, room = await _owner_outsider_room(db, f"lazy-expiry-prop-{actor_kind}")
    task = _stale_task(room, owner)
    db.add(task)
    await db.commit()
    actor = outsider if actor_kind == "outsider" else owner

    response = await client.get(f"/api/v1/tasks/{task.id}", headers=_headers(actor))

    await db.refresh(task)
    if actor_kind == "outsider":
        assert response.status_code == 403, response.text
        assert task.status == "working"
    else:
        assert response.status_code == 200, response.text
        assert task.status == "failed"


@pytest.mark.asyncio
async def test_download_never_follows_symlinked_stored_file(client, db, tmp_path, monkeypatch):
    upload_root = tmp_path / "uploads"
    monkeypatch.setattr(file_routes, "UPLOAD_DIR", upload_root)
    owner, _outsider, room = await _owner_outsider_room(db, "download-symlink")
    room_dir = upload_root / room.id
    room_dir.mkdir(parents=True)
    outside = tmp_path / "outside-secret.txt"
    secret = "export boundary secret must stay outside the room download"
    outside.write_text(secret)
    stored_name = "abcdef123456_note.txt"
    (room_dir / stored_name).symlink_to(outside)
    record = RoomFile(
        room_id=room.id,
        filename="note.txt",
        stored_name=stored_name,
        size=len(secret),
        uploaded_by=owner.username,
    )
    db.add(record)
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{room.id}/files/{record.id}/download",
        headers=_headers(owner),
    )

    assert response.status_code == 404, response.text
    assert secret not in response.text


@pytest.mark.asyncio
async def test_download_rejects_symlinked_room_directory(client, db, tmp_path, monkeypatch):
    upload_root = tmp_path / "uploads"
    monkeypatch.setattr(file_routes, "UPLOAD_DIR", upload_root)
    owner, _outsider, room = await _owner_outsider_room(db, "download-room-symlink")
    real_room_dir = tmp_path / "real-room-dir"
    real_room_dir.mkdir()
    upload_root.mkdir()
    (upload_root / room.id).symlink_to(real_room_dir, target_is_directory=True)
    stored_name = "abcdef123456_note.txt"
    secret = "room directory symlink secret"
    (real_room_dir / stored_name).write_text(secret)
    record = RoomFile(
        room_id=room.id,
        filename="note.txt",
        stored_name=stored_name,
        size=len(secret),
        uploaded_by=owner.username,
    )
    db.add(record)
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{room.id}/files/{record.id}/download",
        headers=_headers(owner),
    )

    assert response.status_code == 404, response.text
    assert secret not in response.text

