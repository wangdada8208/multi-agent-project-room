"""Wave 111B regression tests for workstream ordering and write boundaries."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from hypothesis import given, settings as hypothesis_settings, strategies as st
from pydantic import ValidationError

from app.activity import workstream
from app.activity.workstream_models import WorkstreamMetadataRecord
from app.helper import work_state as work_state_store
from app.core.security import create_access_token
from app.helper.models import AgentSeat, HelperDevice
from app.helper.service_work_states import set_seat_work_state_by_helper, set_seat_work_state_by_user
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _heartbeat_payload(**overrides):
    payload = {
        "seat_id": "seat-wave111b",
        "work_state": "working",
        "phase_code": "editing",
        "current_action": "检查边界",
        "next_step": "继续",
        "epoch": 1,
        "seq": 1,
    }
    payload.update(overrides)
    return payload


@given(
    field=st.sampled_from(("epoch", "seq")),
    value=st.integers(
        min_value=work_state_store.MAX_ORDERING_INTEGER + 1,
        max_value=work_state_store.MAX_ORDERING_INTEGER + 10000,
    ),
)
@hypothesis_settings(max_examples=12, derandomize=True, database=None, deadline=None)
def test_workstream_ordering_above_javascript_safe_integer_is_rejected_at_schema_boundary(field, value):
    with pytest.raises(ValidationError):
        workstream.WorkstreamHeartbeatIn.model_validate(_heartbeat_payload(**{field: value}))


@given(
    epoch=st.integers(min_value=1, max_value=work_state_store.MAX_ORDERING_INTEGER),
    seq=st.integers(min_value=1, max_value=work_state_store.MAX_ORDERING_INTEGER),
)
@hypothesis_settings(max_examples=20, derandomize=True, database=None, deadline=None)
def test_workstream_ordering_inside_javascript_safe_integer_remains_accepted(epoch, seq):
    parsed = workstream.WorkstreamHeartbeatIn.model_validate(_heartbeat_payload(epoch=epoch, seq=seq))

    assert parsed.ordering == work_state_store.WorkStateOrdering(epoch=epoch, seq=seq)


@pytest.mark.asyncio
async def test_inactive_room_message_history_fails_closed_through_shared_permission_boundary(client, db):
    suffix = uuid.uuid4().hex[:10]
    viewer = User(username=f"w111_viewer_{suffix}", display_name="Viewer", user_type="human")
    db.add(viewer)
    await db.flush()
    room = Room(name=f"wave111 inactive {suffix}", transport="hub", created_by=viewer.id, is_active=False)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer", invited_by=viewer.id))
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages",
        headers={"Authorization": "Bearer " + create_access_token(viewer.id, viewer.user_type)},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "No access to this room"


class _EvalOnlyRedis:
    def __init__(self):
        self.eval_calls = 0
        self.get_calls = 0
        self.store = {}

    async def eval(self, script, key_count, key, *args):
        self.eval_calls += 1
        self.store[key] = args[1]
        return 1

    async def get(self, key):
        self.get_calls += 1
        return self.store.get(key)


@pytest.mark.asyncio
async def test_dirty_workstream_writeback_uses_one_atomic_eval_without_read_ahead():
    now_ns = 1_800_000_000_000_000_000
    seat_id = f"seat-{uuid.uuid4().hex[:10]}"
    key = workstream._key("room-wave111b", seat_id)
    record = WorkstreamMetadataRecord(
        seat_id=seat_id,
        work_state="working",
        phase_code="editing",
        current_action="写回",
        next_step="验证",
        blocker_hint=None,
        artifact_ref=None,
        updated_at=now_ns,
        collapsed_heartbeats=1,
        ordering=None,
        fingerprint="a" * 64,
        dirty=True,
    )
    client = _EvalOnlyRedis()
    workstream._fallback[key] = record
    try:
        await workstream._sync_mirrored_keys(client, [key], now_ns)

        assert client.eval_calls == 1
        assert client.get_calls == 0
        assert workstream._fallback[key].dirty is False
    finally:
        workstream._fallback.pop(key, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("write_as_helper", [False, True])
async def test_paused_seat_cannot_write_work_state_through_human_or_helper_path(db, monkeypatch, write_as_helper):
    suffix = uuid.uuid4().hex[:10]
    owner = User(username=f"w111_owner_{suffix}", display_name="Owner", user_type="human")
    agent = User(username=f"w111_agent_{suffix}", display_name="Agent", user_type="agent")
    db.add_all([owner, agent])
    await db.flush()
    room = Room(name=f"wave111 paused {suffix}", transport="hub", created_by=owner.id)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="member", invited_by=owner.id))
    helper = HelperDevice(
        owner_user_id=owner.id,
        device_name="wave111",
        platform="linux",
        token_hash=hashlib.sha256(f"hash-{write_as_helper}".encode()).hexdigest(),
        token_salt=hashlib.sha256(f"salt-{write_as_helper}".encode()).hexdigest()[:32],
    )
    db.add(helper)
    await db.flush()
    seat = AgentSeat(
        helper_id=helper.id,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key="codex",
        kind="codex",
        xmtp_address="0x" + "1" * 40,
        paused_at=datetime.now(timezone.utc),
    )
    db.add(seat)
    await db.commit()

    writes = []

    async def forbidden_write(*args):
        writes.append(args)

    monkeypatch.setattr(work_state_store, "set_seat_work_state", forbidden_write)
    caller = (set_seat_work_state_by_helper, helper) if write_as_helper else (set_seat_work_state_by_user, owner)

    with pytest.raises(HTTPException) as exc:
        await caller[0](db, caller[1], room.id, seat.id, "working")

    assert exc.value.status_code == 409
    assert exc.value.detail == "Seat paused"
    assert writes == []
