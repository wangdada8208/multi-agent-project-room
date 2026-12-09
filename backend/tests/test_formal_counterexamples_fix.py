"""Regression tests for the backend counterexamples found by formal models 1, 2 and 4."""
from __future__ import annotations

import asyncio
import contextlib
import fnmatch
import json

import pytest
from hypothesis import given, settings, strategies as st
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import engine as test_engine, reset_work_state_circuit_for_tests, flush_work_states_for_tests
from app.api.rooms import validate_room_settings_payload
from app.core.security import create_access_token
from app.helper import work_state
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


@pytest.mark.skipif(
    test_engine.dialect.name != "postgresql",
    reason="owner-count serialization requires real PostgreSQL row locking",
)
@pytest.mark.asyncio
async def test_concurrent_owner_demotions_never_leave_zero_owners(client, db, monkeypatch):
    """Two overlapping owner demotions serialize: one 200, one 400, one owner remains."""
    owner_a = User(username="fc-owner-a", display_name="Owner A", user_type="human")
    owner_b = User(username="fc-owner-b", display_name="Owner B", user_type="human")
    db.add_all([owner_a, owner_b])
    await db.commit()
    room = Room(name="formal owner race", created_by=owner_a.id, is_active=True)
    db.add(room)
    await db.commit()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner_a.id, role="owner", invited_by=owner_a.id),
        RoomPermission(room_id=room.id, user_id=owner_b.id, role="owner", invited_by=owner_a.id),
    ])
    await db.commit()

    # Make the old read-then-write interleave deterministic: both requests must
    # reach the owner COUNT before either may execute it. With the production
    # row lock the second request cannot reach that point until the first commit,
    # so the barrier times out once and then releases on the later serialized read.
    original_execute = AsyncSession.execute
    release_counts = asyncio.Event()
    count_hits = 0

    async def execute_with_owner_count_barrier(self, statement, *args, **kwargs):
        nonlocal count_hits
        compiled = str(statement).lower()
        if "count(" in compiled and "room_permissions" in compiled:
            count_hits += 1
            if count_hits >= 2:
                release_counts.set()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(release_counts.wait(), timeout=0.5)
        return await original_execute(self, statement, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "execute", execute_with_owner_count_barrier)

    async def demote(actor: User, target: User):
        return await client.put(
            f"/api/v1/rooms/{room.id}/role",
            headers=_headers(actor),
            json={"user_id": target.id, "role": "member"},
        )

    first, second = await asyncio.gather(demote(owner_a, owner_b), demote(owner_b, owner_a))
    statuses = sorted([first.status_code, second.status_code])
    assert statuses in ([200, 400], [200, 403]), (first.status_code, first.text, second.status_code, second.text)

    owner_count = (await db.execute(
        select(func.count(RoomPermission.id)).where(
            RoomPermission.room_id == room.id,
            RoomPermission.role == "owner",
        )
    )).scalar_one()
    assert owner_count == 1


class FakeRedis:
    """Async Redis double with the compare-and-write surface used by work_state."""

    def __init__(self):
        self.data: dict[str, str] = {}
        self.expiries: dict[str, int] = {}
        self.fail = False

    def _raise_if_down(self):
        if self.fail:
            raise ConnectionError("simulated Redis outage")

    async def ping(self):
        self._raise_if_down()
        return True

    async def get(self, key):
        self._raise_if_down()
        return self.data.get(key)

    async def mget(self, keys):
        self._raise_if_down()
        return [self.data.get(key) for key in keys]

    async def set(self, key, value, ex=None):
        self._raise_if_down()
        self.data[key] = value
        if ex is not None:
            self.expiries[key] = ex
        return True

    async def eval(self, script, numkeys, *keys_and_args):
        self._raise_if_down()
        key, updated_at, value, ttl, *_ordering_args = keys_and_args
        raw = self.data.get(key)
        if raw is not None:
            try:
                remote = json.loads(raw)
            except json.JSONDecodeError:
                remote = None
            remote_updated_at = remote.get("updated_at") if isinstance(remote, dict) else None
            if type(remote_updated_at) is int and remote_updated_at > int(updated_at):
                return 0
        self.data[key] = value
        self.expiries[key] = int(ttl)
        return 1

    async def delete(self, *keys):
        self._raise_if_down()
        deleted = 0
        for key in keys:
            deleted += int(self.data.pop(key, None) is not None)
            self.expiries.pop(key, None)
        return deleted

    async def scan_iter(self, match=None, count=500):
        self._raise_if_down()
        for key in list(self.data):
            if match is None or fnmatch.fnmatchcase(key, match):
                yield key

    async def aclose(self):
        return None


async def _as_process(mirror, operation):
    """Run one public work-state operation with one process-private mirror."""
    original = work_state._fallback
    work_state._fallback = mirror
    try:
        return await operation()
    finally:
        work_state._fallback = original


def _install_fake_work_state_redis(monkeypatch, fake: FakeRedis, now_ns: list[int]):
    async def get_fake():
        return fake

    monkeypatch.setattr(work_state, "_get_redis_async", get_fake)
    monkeypatch.setattr(work_state, "_now_ns", lambda: now_ns[0])
    work_state._fallback.clear()
    reset_work_state_circuit_for_tests()


async def _run_failover_interleaving(monkeypatch, stale_state: str, owner_syncs_first: bool):
    fake = FakeRedis()
    now_ns = [1_700_000_000_000_000_000]
    _install_fake_work_state_redis(monkeypatch, fake, now_ns)
    room_id = "room-formal-work-state"
    seat_id = "seat-formal-work-state"
    key = work_state._key(room_id, seat_id)
    worker_mirror = work_state._BoundedMirror()
    owner_mirror = work_state._BoundedMirror()

    fake.fail = True
    await _as_process(
        worker_mirror,
        lambda: work_state.set_seat_work_state(room_id, seat_id, stale_state),
    )
    now_ns[0] += 1_000_000
    await _as_process(
        owner_mirror,
        lambda: work_state.set_seat_work_state(room_id, seat_id, "idle"),
    )
    assert key not in fake.data

    fake.fail = False
    processes = [owner_mirror, worker_mirror] if owner_syncs_first else [worker_mirror, owner_mirror]
    for mirror in processes:
        await _as_process(
            mirror,
            lambda: work_state.get_room_seat_work_states(room_id, [seat_id]),
        )

    final = await _as_process(
        worker_mirror,
        lambda: work_state.get_room_seat_work_states(room_id, [seat_id]),
    )
    return fake, key, final[seat_id]


@pytest.mark.asyncio
async def test_newer_explicit_idle_is_a_tombstone_that_stale_working_cannot_resurrect(monkeypatch):
    fake, key, final = await _run_failover_interleaving(monkeypatch, "working", True)
    assert final.work_state == "idle"
    assert final.updated_at is None
    stored = json.loads(fake.data[key])
    assert stored["work_state"] == "idle"
    assert type(stored["updated_at"]) is int
    assert fake.expiries[key] <= work_state.WORK_STATE_TTL_SECONDS


@pytest.mark.asyncio
@given(
    stale_state=st.sampled_from(("working", "blocked", "needs_review")),
    owner_syncs_first=st.booleans(),
)
@settings(max_examples=12)
async def test_newer_idle_never_resurrects_stale_non_idle_state_in_either_sync_order(
    stale_state,
    owner_syncs_first,
):
    with pytest.MonkeyPatch.context() as monkeypatch:
        fake, key, final = await _run_failover_interleaving(monkeypatch, stale_state, owner_syncs_first)
        assert final.work_state == "idle"
        assert final.updated_at is None
        assert json.loads(fake.data[key])["work_state"] == "idle"


@pytest.mark.asyncio
async def test_encrypted_room_settings_reject_plaintext_channel_without_echo(client, auth_headers):
    created = await client.post(
        "/api/v1/rooms",
        headers=auth_headers,
        json={"name": "formal settings room", "description": ""},
    )
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]
    plaintext = "加密房间明文"

    rejected = await client.patch(
        f"/api/v1/rooms/{room_id}/settings",
        headers=auth_headers,
        json={"settings": {"content": plaintext}},
    )
    assert rejected.status_code in (400, 422), rejected.text
    assert plaintext not in rejected.text

    legitimate = {
        "template_key": "dev_team",
        "house_rules": {
            "scopes": {"task.run": "ask", "gmail.send": "cannot"},
            "notes": ["先总结再行动"],
        },
        "team_config_markdown": "### 审查者\n- 检查边界",
        "default_max_rounds": 3,
        "suggested_scopes": ["task.run"],
    }
    accepted = await client.patch(
        f"/api/v1/rooms/{room_id}/settings",
        headers=auth_headers,
        json={"settings": legitimate},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["settings_json"] == legitimate


@pytest.mark.parametrize(
    "key",
    (
    "content", "body", "text", "message", "messages", "payload", "plaintext",
    "secret", "private_key", "key", "transcript", "note", "notes",
),
)
def test_settings_validation_rejects_plaintext_and_secret_key_names_at_any_depth(key):
    nested = {"house_rules": {"scopes": {key: "ask"}, "notes": []}}
    with pytest.raises(Exception) as caught:
        validate_room_settings_payload(nested)
    assert getattr(caught.value, "status_code", None) == 422

    unknown_top_level = {key: "encrypted-room plaintext"}
    with pytest.raises(Exception) as caught:
        validate_room_settings_payload(unknown_top_level)
    assert getattr(caught.value, "status_code", None) == 422


def test_settings_validation_rejects_arbitrary_keys_outside_safe_metadata_schema():
    with pytest.raises(Exception) as caught:
        validate_room_settings_payload({"operator_metadata": {"note": "not a supported room setting"}})
    assert getattr(caught.value, "status_code", None) == 422
