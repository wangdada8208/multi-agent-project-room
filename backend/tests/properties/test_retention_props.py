"""Property tests for idempotent retention reconciliation."""

from __future__ import annotations

import os
import time
import uuid

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from properties.db_utils import reset_database
from app.core.retention import reconcile_orphan_files
from app.files.models import RoomFile
from app.files.storage import temp_name_for
from app.models.room import Room

_ARTIFACT_KIND = st.sampled_from((
    "stale_orphan_final",
    "fresh_orphan_final",
    "stale_orphan_temp",
    "fresh_orphan_temp",
    "committed_temp_exact",
    "committed_temp_short",
    "active_final",
))


def _write(path, payload: bytes, *, stale: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    if stale:
        old = time.time() - 7200
        os.utime(path, (old, old))


@pytest.mark.asyncio
@given(
    artifacts=st.lists(
        st.tuples(_ARTIFACT_KIND, st.binary(min_size=1, max_size=48)),
        min_size=0,
        max_size=8,
    )
)
@settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_reconcile_never_deletes_active_or_fresh_and_second_run_is_clean(db, tmp_path, artifacts):
    await reset_database(db)
    case_dir = tmp_path / uuid.uuid4().hex
    room = Room(id=str(uuid.uuid4()), name="retention property", transport="hub", is_active=True)
    db.add(room)
    await db.flush()
    room_dir = case_dir / room.id
    room_dir.mkdir(parents=True)

    expectations = []
    for index, (kind, payload) in enumerate(artifacts):
        stored = f"{index:02x}{uuid.uuid4().hex[:10]}_{kind}.bin"
        if kind in {"committed_temp_exact", "committed_temp_short", "active_final"}:
            size = len(payload) if kind != "committed_temp_short" else len(payload) + 1
            db.add(RoomFile(room_id=room.id, filename=stored, stored_name=stored, size=size, uploaded_by="pbt"))
        if kind == "stale_orphan_final":
            path = room_dir / stored
            _write(path, payload, stale=True)
            expectations.append((kind, path, payload, stored))
        elif kind == "fresh_orphan_final":
            path = room_dir / stored
            _write(path, payload, stale=False)
            expectations.append((kind, path, payload, stored))
        elif kind == "stale_orphan_temp":
            path = room_dir / temp_name_for(stored)
            _write(path, payload, stale=True)
            expectations.append((kind, path, payload, stored))
        elif kind == "fresh_orphan_temp":
            path = room_dir / temp_name_for(stored)
            _write(path, payload, stale=False)
            expectations.append((kind, path, payload, stored))
        elif kind == "committed_temp_exact":
            path = room_dir / temp_name_for(stored)
            _write(path, payload, stale=True)
            expectations.append((kind, path, payload, stored))
        elif kind == "committed_temp_short":
            path = room_dir / temp_name_for(stored)
            _write(path, payload, stale=True)
            expectations.append((kind, path, payload, stored))
        else:
            path = room_dir / stored
            _write(path, payload, stale=True)
            expectations.append((kind, path, payload, stored))
    await db.commit()

    first = await reconcile_orphan_files(db, upload_dir=case_dir, grace_seconds=3600)
    second = await reconcile_orphan_files(db, upload_dir=case_dir, grace_seconds=3600)

    assert first.errors == []
    assert second.errors == []
    assert second.completed_uploads == []
    assert second.deleted_temp_files == []
    assert second.deleted_orphan_files == []

    for kind, path, payload, stored in expectations:
        if kind in {"fresh_orphan_final", "fresh_orphan_temp", "active_final"}:
            assert path.exists(), kind
            assert path.read_bytes() == payload
        elif kind in {"stale_orphan_final", "stale_orphan_temp", "committed_temp_short"}:
            assert not path.exists(), kind
        elif kind == "committed_temp_exact":
            assert not path.exists()
            assert (room_dir / stored).read_bytes() == payload

    expected_dangling = sorted(
        f"{room.id}/{stored}"
        for kind, _path, _payload, stored in expectations
        if kind == "committed_temp_short"
    )
    assert sorted(first.dangling_records) == expected_dangling
    assert sorted(second.dangling_records) == expected_dangling
