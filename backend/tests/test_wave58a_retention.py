"""Wave 58A crash-recovery and retention contract tests."""

from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.a2a.models import A2ATask, TaskEvent
from app.activity.models import ActivityEvent
from app.approval.models import ActionGrant, Approval
from app.chat.models import Message
from app.core.retention import (
    ROOM_SOFT_DELETE_OBSERVED_KIND,
    purge_expired_analytics,
    purge_expired_soft_deleted_rooms,
    reconcile_orphan_files,
)
from app.files import routes as file_routes
from app.files.models import RoomFile
from app.files.storage import scan_upload_tree, temp_name_for
from app.models.analytics import AnalyticsEvent
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

async def _row_exists(db, model, row_id: str) -> bool:
    return (await db.execute(select(model.id).where(model.id == row_id))).scalar_one_or_none() is not None


def _write_file(path, content: bytes, *, stale: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if stale:
        old = time.time() - 7200
        os.utime(path, (old, old))


def _stored(label: str) -> str:
    return f"{uuid.uuid4().hex[:12]}_{label}.bin"


@pytest.mark.asyncio
async def test_upload_commit_publish_leaves_no_temp_and_downloads_exact_bytes(client, auth_headers, db, tmp_path, monkeypatch):
    user = (await db.execute(select(User).where(User.username == "tester"))).scalar_one()
    room = Room(id=str(uuid.uuid4()), name="hub upload", transport="hub", created_by=user.id, is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role="owner", invited_by=user.id))
    await db.commit()
    monkeypatch.setattr(file_routes, "UPLOAD_DIR", tmp_path)

    payload = b"exact upload bytes\x00\xff" * 128
    response = await client.post(
        f"/api/v1/rooms/{room.id}/files/upload",
        files={"file": ("note.bin", payload, "application/octet-stream")},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text

    record = (await db.execute(select(RoomFile).where(RoomFile.room_id == room.id))).scalar_one()
    final_path = tmp_path / room.id / record.stored_name
    assert final_path.read_bytes() == payload
    assert scan_upload_tree(tmp_path).temporary_files == ()

    download = await client.get(f"/api/v1/rooms/{room.id}/files/{record.id}/download", headers=auth_headers)
    assert download.status_code == 200, download.text
    assert download.content == payload


@pytest.mark.asyncio
async def test_reconcile_crash_matrix_converges_and_is_idempotent(db, tmp_path):
    room = Room(id=str(uuid.uuid4()), name="crash matrix", transport="hub", is_active=True)
    db.add(room)
    await db.flush()
    room_dir = tmp_path / room.id
    room_dir.mkdir(parents=True)

    committed_name = _stored("committed")
    active_name = _stored("active")
    partial_name = _stored("partial")
    committed_bytes = b"committed complete bytes"
    active_bytes = b"active bytes"
    db.add_all([
        RoomFile(room_id=room.id, filename="committed.bin", stored_name=committed_name, size=len(committed_bytes), uploaded_by="tester"),
        RoomFile(room_id=room.id, filename="active.bin", stored_name=active_name, size=len(active_bytes), uploaded_by="tester"),
        RoomFile(room_id=room.id, filename="partial.bin", stored_name=partial_name, size=20, uploaded_by="tester"),
    ])
    await db.commit()

    committed_temp = room_dir / temp_name_for(committed_name)
    _write_file(committed_temp, committed_bytes, stale=True)
    partial_temp = room_dir / temp_name_for(partial_name)
    _write_file(partial_temp, b"short", stale=True)
    orphan_temp_stale = room_dir / temp_name_for(_stored("orphan-temp"))
    _write_file(orphan_temp_stale, b"orphan temp", stale=True)
    orphan_temp_fresh = room_dir / temp_name_for(_stored("fresh-temp"))
    _write_file(orphan_temp_fresh, b"fresh temp", stale=False)
    orphan_final_stale = room_dir / _stored("orphan-final")
    _write_file(orphan_final_stale, b"orphan final", stale=True)
    orphan_final_fresh = room_dir / _stored("fresh-final")
    _write_file(orphan_final_fresh, b"fresh final", stale=False)
    active_final = room_dir / active_name
    _write_file(active_final, active_bytes, stale=True)

    dry = await reconcile_orphan_files(db, upload_dir=tmp_path, grace_seconds=3600, dry_run=True)
    assert len(dry.completed_uploads) == 1
    assert committed_temp.exists()
    assert orphan_final_stale.exists()

    report = await reconcile_orphan_files(db, upload_dir=tmp_path, grace_seconds=3600)
    assert not committed_temp.exists()
    assert (room_dir / committed_name).read_bytes() == committed_bytes
    assert not partial_temp.exists()
    assert not orphan_temp_stale.exists()
    assert orphan_temp_fresh.exists()
    assert not orphan_final_stale.exists()
    assert orphan_final_fresh.exists()
    assert active_final.read_bytes() == active_bytes
    assert report.errors == []
    assert report.dangling_records == [f"{room.id}/{partial_name}"]

    second = await reconcile_orphan_files(db, upload_dir=tmp_path, grace_seconds=3600)
    assert second.completed_uploads == []
    assert second.deleted_temp_files == []
    assert second.deleted_orphan_files == []
    assert second.dangling_records == [f"{room.id}/{partial_name}"]
    assert (room_dir / committed_name).read_bytes() == committed_bytes
    assert active_final.read_bytes() == active_bytes


@pytest.mark.asyncio
async def test_room_purge_observes_before_retention_then_deletes_rows_and_files_idempotently(db, tmp_path):
    now = datetime.now(timezone.utc)
    owner = User(id=str(uuid.uuid4()), username=f"owner-{uuid.uuid4().hex[:8]}", display_name="owner", user_type="human")
    db.add(owner)
    await db.flush()
    doomed = Room(id=str(uuid.uuid4()), name="doomed", transport="hub", created_by=owner.id, is_active=False)
    control = Room(id=str(uuid.uuid4()), name="control", transport="hub", created_by=owner.id, is_active=True)
    db.add_all([doomed, control])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=doomed.id, user_id=owner.id, role="owner", invited_by=owner.id),
        RoomPermission(room_id=control.id, user_id=owner.id, role="owner", invited_by=owner.id),
    ])
    invite = RoomInvite(
        token=f"t{uuid.uuid4().hex[:20]}",
        room_id=doomed.id,
        created_by=owner.id,
        proposed_scopes=["read"],
        expires_at=now + timedelta(days=1),
    )
    approval = Approval(room_id=doomed.id, requestor_id=owner.id, title="approval")
    message = Message(room_id=doomed.id, sender_id=owner.id, content="retention test", msg_type="text")
    db.add_all([invite, approval, message])
    await db.flush()
    task = A2ATask(room_id=doomed.id, source_agent="hub", target_agent="agent", query="q", approval_id=approval.id, source_message_id=message.id)
    db.add(task)
    await db.flush()
    db.add_all([
        RoomInviteRedemption(token=invite.token, kind="human", status="pending", redeemer_user_id=owner.id),
        ActionGrant(
            approval_id=approval.id,
            room_id=doomed.id,
            granted_to_agent="agent",
            scope="scope",
            params_hash="0" * 64,
            expires_at=now + timedelta(hours=1),
        ),
        TaskEvent(task_id=task.id, event_seq=1, event_type="submitted"),
        RoomFile(room_id=doomed.id, filename="old.bin", stored_name=_stored("old"), size=7, uploaded_by="owner"),
    ])
    file_record = (await db.execute(select(RoomFile).where(RoomFile.room_id == doomed.id))).scalar_one()
    room_dir = tmp_path / doomed.id
    _write_file(room_dir / file_record.stored_name, b"oldbyte", stale=True)
    _write_file(room_dir / temp_name_for(_stored("old-temp")), b"temp", stale=True)
    await db.commit()

    first = await purge_expired_soft_deleted_rooms(db, retention_days=30, upload_dir=tmp_path, now=now)
    assert first.pending_observation == [doomed.id]
    assert first.candidate_rooms == []
    assert await _row_exists(db, Room, doomed.id)

    marker = (
        await db.execute(
            select(ActivityEvent).where(
                ActivityEvent.room_id == doomed.id,
                ActivityEvent.kind == ROOM_SOFT_DELETE_OBSERVED_KIND,
            )
        )
    ).scalar_one()
    marker.created_at = now - timedelta(days=31)
    await db.commit()

    dry = await purge_expired_soft_deleted_rooms(db, retention_days=30, upload_dir=tmp_path, dry_run=True, now=now)
    assert dry.candidate_rooms == [doomed.id]
    assert dry.purged_rooms == []
    assert await _row_exists(db, Room, doomed.id)
    assert (room_dir / file_record.stored_name).exists()

    report = await purge_expired_soft_deleted_rooms(db, retention_days=30, upload_dir=tmp_path, now=now)
    assert report.candidate_rooms == [doomed.id]
    assert report.purged_rooms == [doomed.id]
    assert report.errors == []
    assert not await _row_exists(db, Room, doomed.id)
    assert await _row_exists(db, Room, control.id)
    assert await _row_exists(db, User, owner.id)
    assert (await db.execute(select(RoomPermission).where(RoomPermission.room_id == doomed.id))).scalars().all() == []
    assert (await db.execute(select(RoomInvite).where(RoomInvite.room_id == doomed.id))).scalars().all() == []
    assert (await db.execute(select(RoomInviteRedemption).where(RoomInviteRedemption.token == invite.token))).scalars().all() == []
    assert (await db.execute(select(A2ATask).where(A2ATask.room_id == doomed.id))).scalars().all() == []
    assert (await db.execute(select(Approval).where(Approval.room_id == doomed.id))).scalars().all() == []
    assert not room_dir.exists()

    second = await purge_expired_soft_deleted_rooms(db, retention_days=30, upload_dir=tmp_path, now=now)
    assert second.candidate_rooms == []
    assert second.purged_rooms == []


@pytest.mark.asyncio
async def test_analytics_retention_dry_run_execute_and_repeat(db):
    now = datetime.now(timezone.utc)
    old = AnalyticsEvent(event_type="old", created_at=now - timedelta(days=91))
    recent = AnalyticsEvent(event_type="recent", created_at=now - timedelta(days=2))
    db.add_all([old, recent])
    await db.commit()

    dry = await purge_expired_analytics(db, retention_days=90, dry_run=True, now=now)
    assert dry.candidate_count == 1
    assert dry.deleted_count == 0
    assert await _row_exists(db, AnalyticsEvent, old.id)

    report = await purge_expired_analytics(db, retention_days=90, now=now)
    assert report.candidate_count == 1
    assert report.deleted_count == 1
    assert not await _row_exists(db, AnalyticsEvent, old.id)
    assert await _row_exists(db, AnalyticsEvent, recent.id)

    second = await purge_expired_analytics(db, retention_days=90, now=now)
    assert second.candidate_count == 0
    assert second.deleted_count == 0
