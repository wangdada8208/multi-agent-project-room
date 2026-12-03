"""High-value property tests for atomic upload publication and retention.

These tests drive the real FastAPI upload route, real SQLAlchemy rows and the
real filesystem.  Faults are injected only at the documented crash points:
stable storage fsync, database commit, and the final atomic rename.
"""

from __future__ import annotations

import hashlib
import os
import stat
import uuid
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import ActivityEvent
from app.core.database import Base
from app.core.retention import (
    RETENTION_ACTOR_ID,
    ROOM_SOFT_DELETE_OBSERVED_KIND,
    purge_expired_analytics,
    purge_expired_soft_deleted_rooms,
    reconcile_orphan_files,
)
from app.core.security import create_access_token
from app.files import routes as file_routes
from app.files.models import RoomFile
from app.files.storage import scan_upload_tree, temp_name_for
from app.models.analytics import AnalyticsEvent
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from properties.db_utils import reset_database

PBT_SETTINGS = {
    "deadline": None,
    "derandomize": True,
    "database": None,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}
FIXED_NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def _database_snapshot(db: AsyncSession) -> dict[str, list[tuple]]:
    snapshot: dict[str, list[tuple]] = {}
    for table in Base.metadata.sorted_tables:
        rows = (await db.execute(select(table))).all()
        snapshot[table.name] = sorted((tuple(row) for row in rows), key=repr)
    return snapshot


def _tree_snapshot(root: Path) -> list[tuple]:
    if not root.exists():
        return []
    entries: list[tuple] = []
    for current, dirs, files in os.walk(root):
        dirs.sort()
        files.sort()
        current_path = Path(current)
        for dirname in dirs:
            path = current_path / dirname
            info = path.stat()
            entries.append(
                (
                    str(path.relative_to(root)),
                    "dir",
                    stat.S_IMODE(info.st_mode),
                    info.st_mtime_ns,
                )
            )
        for filename in files:
            path = current_path / filename
            info = path.stat()
            entries.append(
                (
                    str(path.relative_to(root)),
                    "file",
                    stat.S_IMODE(info.st_mode),
                    info.st_mtime_ns,
                    path.read_bytes(),
                )
            )
    return entries


def _write_at_age(path: Path, payload: bytes, *, now: datetime, age_seconds: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    atime = mtime = now.timestamp() - age_seconds
    os.utime(path, (atime, mtime))


async def _seed_upload_principal(db: AsyncSession) -> tuple[User, Room]:
    user = User(
        id=str(uuid.uuid4()),
        username=f"w61b-u-{uuid.uuid4().hex[:12]}",
        display_name="wave61b uploader",
        user_type="human",
    )
    db.add(user)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name="wave61b upload room",
        transport="hub",
        created_by=user.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role="owner", invited_by=user.id))
    await db.commit()
    return user, room


def _disk_failure_patch(case_dir: Path):
    real_fsync = os.fsync

    def flaky_fsync(fd: int) -> None:
        try:
            target = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            target = ""
        if target.startswith(str(case_dir)) and os.path.basename(target).startswith(".tmp-"):
            raise OSError("injected stable-storage failure")
        return real_fsync(fd)

    return mock.patch("os.fsync", side_effect=flaky_fsync)


def _db_failure_patch():
    async def fail_commit(_session) -> None:
        raise RuntimeError("injected database commit failure")

    return mock.patch.object(AsyncSession, "commit", fail_commit)


def _replace_failure_patch(case_dir: Path):
    real_replace = os.replace

    def flaky_replace(src, dst, *args, **kwargs):
        if str(src).startswith(str(case_dir)):
            raise OSError("injected atomic rename failure")
        return real_replace(src, dst, *args, **kwargs)

    return mock.patch("os.replace", side_effect=flaky_replace)


@pytest.mark.asyncio
@given(
    payload=st.binary(min_size=0, max_size=8192),
    fault=st.sampled_from(("none", "disk_write", "db_commit", "os_replace")),
)
@settings(max_examples=12, **PBT_SETTINGS)
async def test_atomic_upload_fault_matrix_never_publishes_partial_bytes(
    client, db, tmp_path, payload: bytes, fault: str
):
    """Random bytes either publish exactly and privately, or never become visible."""
    await reset_database(db)
    case_dir = tmp_path / uuid.uuid4().hex
    user, room = await _seed_upload_principal(db)
    headers = {"Authorization": f"Bearer {create_access_token(user.id, user.user_type)}"}

    with ExitStack() as stack:
        stack.enter_context(mock.patch.object(file_routes, "UPLOAD_DIR", case_dir))
        if fault == "disk_write":
            stack.enter_context(_disk_failure_patch(case_dir))
        elif fault == "db_commit":
            stack.enter_context(_db_failure_patch())
        elif fault == "os_replace":
            stack.enter_context(_replace_failure_patch(case_dir))

        response = None
        error = None
        try:
            response = await client.post(
                f"/api/v1/rooms/{room.id}/files/upload",
                files={"file": ("note.bin", payload, "application/octet-stream")},
                headers=headers,
            )
        except Exception as exc:  # ASGITransport exposes the injected crash directly.
            error = exc

    scan = scan_upload_tree(case_dir)
    row_count = int((await db.execute(select(func.count()).select_from(RoomFile))).scalar_one())

    if fault == "none":
        assert error is None
        assert response is not None
        assert response.status_code == 200, response.text
        record = (await db.execute(select(RoomFile).where(RoomFile.room_id == room.id))).scalar_one()
        final_path = case_dir / room.id / record.stored_name
        final_bytes = final_path.read_bytes()
        assert final_bytes == payload
        assert _sha256(final_bytes) == _sha256(payload)
        assert stat.S_IMODE(final_path.stat().st_mode) == 0o600
        assert scan.temporary_files == ()
        return

    if response is not None:
        assert response.status_code >= 500, response.text
    assert scan.regular_files == ()

    if fault in {"disk_write", "db_commit"}:
        assert scan.temporary_files == ()
        assert row_count == 0
        return

    assert fault == "os_replace"
    assert row_count == 1
    assert len(scan.temporary_files) == 1
    assert scan.temporary_files[0].read_bytes() == payload

    first = await reconcile_orphan_files(db, upload_dir=case_dir, grace_seconds=3600, now=FIXED_NOW)
    second = await reconcile_orphan_files(db, upload_dir=case_dir, grace_seconds=3600, now=FIXED_NOW)
    record = (await db.execute(select(RoomFile).where(RoomFile.room_id == room.id))).scalar_one()
    final_path = case_dir / room.id / record.stored_name
    assert first.errors == []
    assert len(first.completed_uploads) == 1
    assert final_path.read_bytes() == payload
    assert _sha256(final_path.read_bytes()) == _sha256(payload)
    assert stat.S_IMODE(final_path.stat().st_mode) == 0o600
    assert second.completed_uploads == []
    assert second.deleted_temp_files == []
    assert second.deleted_orphan_files == []


_FILE_ARTIFACT_KIND = st.sampled_from(
    (
        "active_final",
        "active_final_and_temp",
        "active_temp_exact",
        "active_temp_short",
        "orphan_final",
        "orphan_temp",
    )
)


@pytest.mark.asyncio
@given(
    grace_seconds=st.integers(min_value=0, max_value=1800),
    artifacts=st.lists(
        st.tuples(
            _FILE_ARTIFACT_KIND,
            st.binary(min_size=1, max_size=96),
            st.integers(min_value=0, max_value=3600),
            st.integers(min_value=0, max_value=2),
        ),
        min_size=0,
        max_size=10,
    ),
)
@settings(max_examples=12, **PBT_SETTINGS)
async def test_reconcile_random_file_graph_dry_run_is_inert_and_real_run_is_idempotent(
    db, tmp_path, grace_seconds: int, artifacts
):
    """Random ownership/mtime graphs never lose live or unexpired bytes."""
    await reset_database(db)
    case_dir = tmp_path / uuid.uuid4().hex
    rooms = [
        Room(id=str(uuid.uuid4()), name=f"w61b reconcile {index}", transport="hub", is_active=True)
        for index in range(3)
    ]
    db.add_all(rooms)
    await db.flush()

    expectations = []
    for index, (kind, payload, age_seconds, room_slot) in enumerate(artifacts):
        room = rooms[room_slot % len(rooms)]
        room_dir = case_dir / room.id
        stored_name = f"{index:02x}{uuid.uuid4().hex[:10]}_{kind}.bin"
        final_path = room_dir / stored_name
        temp_path = room_dir / temp_name_for(stored_name)

        if kind in {"active_final", "active_final_and_temp", "active_temp_exact"}:
            expected_size = len(payload)
        elif kind == "active_temp_short":
            expected_size = len(payload) + 1
        else:
            expected_size = None
        if expected_size is not None:
            db.add(
                RoomFile(
                    room_id=room.id,
                    filename=f"{kind}.bin",
                    stored_name=stored_name,
                    size=expected_size,
                    uploaded_by="wave61b-property",
                )
            )

        if kind in {"active_final", "active_final_and_temp", "orphan_final"}:
            _write_at_age(final_path, payload, now=FIXED_NOW, age_seconds=age_seconds)
        if kind in {"active_final_and_temp", "active_temp_exact", "active_temp_short", "orphan_temp"}:
            _write_at_age(temp_path, payload, now=FIXED_NOW, age_seconds=age_seconds)
        expectations.append((kind, room.id, stored_name, final_path, temp_path, payload, age_seconds))
    await db.commit()

    before_db = await _database_snapshot(db)
    before_disk = _tree_snapshot(case_dir)
    dry = await reconcile_orphan_files(
        db,
        upload_dir=case_dir,
        grace_seconds=grace_seconds,
        dry_run=True,
        now=FIXED_NOW,
    )
    assert dry.dry_run is True
    assert await _database_snapshot(db) == before_db
    assert _tree_snapshot(case_dir) == before_disk

    first = await reconcile_orphan_files(
        db,
        upload_dir=case_dir,
        grace_seconds=grace_seconds,
        now=FIXED_NOW,
    )
    second = await reconcile_orphan_files(
        db,
        upload_dir=case_dir,
        grace_seconds=grace_seconds,
        now=FIXED_NOW,
    )

    assert first.errors == []
    assert second.errors == []
    assert second.completed_uploads == []
    assert second.deleted_temp_files == []
    assert second.deleted_orphan_files == []

    expected_dangling = set()
    for kind, room_id, stored_name, final_path, temp_path, payload, age_seconds in expectations:
        expired = age_seconds >= grace_seconds
        if kind == "active_final":
            assert final_path.exists()
            assert final_path.read_bytes() == payload
        elif kind == "active_final_and_temp":
            assert final_path.exists()
            assert final_path.read_bytes() == payload
            assert not temp_path.exists()
        elif kind == "active_temp_exact":
            assert final_path.exists()
            assert final_path.read_bytes() == payload
            assert not temp_path.exists()
        elif kind == "active_temp_short":
            expected_dangling.add(f"{room_id}/{stored_name}")
            assert not final_path.exists()
            if expired:
                assert not temp_path.exists()
            else:
                assert temp_path.exists()
                assert temp_path.read_bytes() == payload
        elif kind == "orphan_final":
            if expired:
                assert not final_path.exists()
            else:
                assert final_path.exists()
                assert final_path.read_bytes() == payload
        else:
            assert kind == "orphan_temp"
            if expired:
                assert not temp_path.exists()
            else:
                assert temp_path.exists()
                assert temp_path.read_bytes() == payload

    assert set(first.dangling_records) == expected_dangling
    assert set(second.dangling_records) == expected_dangling


@pytest.mark.asyncio
@given(
    retention_days=st.integers(min_value=5, max_value=14),
    room_specs=st.lists(
        st.tuples(
            st.booleans(),
            st.one_of(st.none(), st.integers(min_value=0, max_value=30)),
            st.binary(min_size=1, max_size=72),
        ),
        min_size=0,
        max_size=4,
    ),
)
@settings(max_examples=10, **PBT_SETTINGS)
async def test_soft_deleted_room_purge_random_observation_times_are_safe_and_idempotent(
    db, tmp_path, retention_days: int, room_specs
):
    """Only inactive rooms with expired observation markers are purged."""
    await reset_database(db)
    case_dir = tmp_path / uuid.uuid4().hex
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w61b-owner-{uuid.uuid4().hex[:10]}",
        display_name="wave61b owner",
        user_type="human",
    )
    db.add(owner)
    await db.flush()

    deterministic_specs = [
        (True, retention_days + 5, b"active-control"),
        (False, None, b"unmarked-control"),
        (False, retention_days + 5, b"expired-control"),
    ]
    expectations = []
    for index, (is_active, marker_age_days, payload) in enumerate([*room_specs, *deterministic_specs]):
        room = Room(
            id=str(uuid.uuid4()),
            name=f"w61b purge {index}",
            transport="hub",
            created_by=owner.id,
            is_active=is_active,
        )
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
        stored_name = f"{index:02x}{uuid.uuid4().hex[:10]}_room.bin"
        db.add(
            RoomFile(
                room_id=room.id,
                filename="room.bin",
                stored_name=stored_name,
                size=len(payload),
                uploaded_by="wave61b-property",
            )
        )
        file_path = case_dir / room.id / stored_name
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(payload)
        if marker_age_days is not None:
            db.add(
                ActivityEvent(
                    id=str(uuid.uuid4()),
                    room_id=room.id,
                    actor_kind="system",
                    actor_id=RETENTION_ACTOR_ID,
                    kind=ROOM_SOFT_DELETE_OBSERVED_KIND,
                    created_at=FIXED_NOW - timedelta(days=marker_age_days),
                )
            )
        should_purge = not is_active and marker_age_days is not None and marker_age_days >= retention_days
        expectations.append((room.id, file_path, payload, should_purge))
    await db.commit()

    before_db = await _database_snapshot(db)
    before_disk = _tree_snapshot(case_dir)
    dry = await purge_expired_soft_deleted_rooms(
        db,
        retention_days=retention_days,
        upload_dir=case_dir,
        dry_run=True,
        now=FIXED_NOW,
    )
    assert dry.dry_run is True
    assert dry.purged_rooms == []
    assert await _database_snapshot(db) == before_db
    assert _tree_snapshot(case_dir) == before_disk

    first = await purge_expired_soft_deleted_rooms(
        db,
        retention_days=retention_days,
        upload_dir=case_dir,
        now=FIXED_NOW,
    )
    second = await purge_expired_soft_deleted_rooms(
        db,
        retention_days=retention_days,
        upload_dir=case_dir,
        now=FIXED_NOW,
    )

    assert first.errors == []
    for room_id, file_path, payload, should_purge in expectations:
        room_exists = (
            await db.execute(select(Room.id).where(Room.id == room_id))
        ).scalar_one_or_none() is not None
        if should_purge:
            assert not room_exists
            assert not file_path.exists()
            assert not file_path.parent.exists()
        else:
            assert room_exists
            assert file_path.exists()
            assert file_path.read_bytes() == payload
    assert second.candidate_rooms == []
    assert second.purged_rooms == []
    assert second.files_deleted == []
    assert sum(second.rows_deleted.values()) == 0


@pytest.mark.asyncio
@given(
    retention_days=st.integers(min_value=5, max_value=14),
    ages_hours=st.lists(st.integers(min_value=0, max_value=30 * 24), min_size=0, max_size=10),
)
@settings(max_examples=12, **PBT_SETTINGS)
async def test_analytics_retention_random_timestamps_dry_run_is_inert_and_repeat_is_zero(
    db, retention_days: int, ages_hours
):
    """Analytics rows are deleted exactly after the strict cutoff."""
    await reset_database(db)
    events = []
    for index, age_hours in enumerate(ages_hours):
        event = AnalyticsEvent(
            event_type=f"w61b-{index}",
            created_at=FIXED_NOW - timedelta(hours=age_hours),
        )
        db.add(event)
        events.append((event, age_hours))
    await db.commit()
    for event, _age in events:
        await db.refresh(event)

    before_db = await _database_snapshot(db)
    dry = await purge_expired_analytics(db, retention_days=retention_days, dry_run=True, now=FIXED_NOW)
    assert dry.dry_run is True
    assert dry.deleted_count == 0
    assert await _database_snapshot(db) == before_db

    first = await purge_expired_analytics(db, retention_days=retention_days, now=FIXED_NOW)
    second = await purge_expired_analytics(db, retention_days=retention_days, now=FIXED_NOW)
    cutoff = FIXED_NOW - timedelta(days=retention_days)
    expected_expired = {event.id for event, _age in events if event.created_at < cutoff}
    expected_kept = {event.id for event, _age in events if event.created_at >= cutoff}

    assert first.candidate_count == len(expected_expired)
    assert first.deleted_count == len(expected_expired)
    remaining = set((await db.execute(select(AnalyticsEvent.id))).scalars().all())
    assert remaining == expected_kept
    assert expected_expired.isdisjoint(remaining)
    assert second.candidate_count == 0
    assert second.deleted_count == 0
