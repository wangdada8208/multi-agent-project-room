"""Wave 17C seat work states: zero plaintext, strict authz, TTL and Redis degradation."""
from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.core.security import create_access_token
from app.helper import work_state
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

BASE = "/api/v1/helpers"
ROOMS = "/api/v1/rooms"
SUMMARY = "/api/v1/seat-work-states/summary"
ADDR_SEAT = "0x" + "a" * 40
ADDR_OWNER = "0x" + "c" * 40


class FakeRedis:
    """Minimal async Redis double for the storage boundary used by work_state."""

    def __init__(self):
        self.data: dict[str, str] = {}
        self.fail = False
        self.closed = False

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
        return True

    async def delete(self, *keys):
        self._raise_if_down()
        deleted = 0
        for key in keys:
            deleted += int(self.data.pop(key, None) is not None)
        return deleted

    async def scan_iter(self, match=None, count=500):
        self._raise_if_down()
        for key in list(self.data):
            if match is None or fnmatch.fnmatchcase(key, match):
                yield key

    async def aclose(self):
        self.closed = True


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    work_state._fallback.clear()
    work_state.reset_work_state_circuit_for_tests()
    fake = FakeRedis()

    async def get_fake():
        return fake

    monkeypatch.setattr(work_state, "_get_redis_async", get_fake)
    yield fake
    work_state._fallback.clear()
    work_state.reset_work_state_circuit_for_tests()


def headers(user):
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def helper_headers(paired):
    return {"Authorization": f"Bearer {paired['helper_token']}"}


@dataclass
class RoomSetup:
    owner: User
    member: User
    viewer: User
    outsider: User
    room: Room


@pytest_asyncio.fixture
async def room_setup(db):
    owner = User(username="wsowner", display_name="Owner", user_type="human")
    member = User(username="wsmember", display_name="Member", user_type="human")
    viewer = User(username="wsviewer", display_name="Viewer", user_type="human")
    outsider = User(username="wsoutsider", display_name="Outsider", user_type="human")
    db.add_all([owner, member, viewer, outsider])
    await db.commit()
    room = Room(name="work state room", created_by=owner.id, is_active=True)
    db.add(room)
    await db.commit()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id),
        RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id),
        RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer", invited_by=owner.id),
    ])
    await db.commit()
    return RoomSetup(owner=owner, member=member, viewer=viewer, outsider=outsider, room=room)


async def paired_helper(client, owner, device="dev"):
    code = (await client.post(f"{BASE}/pairing-codes", headers=headers(owner))).json()["code"]
    resp = await client.post(
        f"{BASE}/pair",
        json={"code": code, "device_name": device, "platform": "linux"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def create_local_seat(client, paired, room_id, agent_key="codex", address=ADDR_SEAT):
    resp = await client.post(
        f"{BASE}/me/seats",
        headers=helper_headers(paired),
        json={
            "via": "local",
            "room_id": room_id,
            "agent_key": agent_key,
            "kind": "codex",
            "display_name": "Codex",
            "xmtp_address": address,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def member_seat(client, setup):
    paired = await paired_helper(client, setup.member)
    grant = await create_local_seat(client, paired, setup.room.id)
    return paired, grant


def write_path(room_id, seat_id):
    return f"{ROOMS}/{room_id}/seats/{seat_id}/work-state"


def read_path(room_id):
    return f"{ROOMS}/{room_id}/seat-work-states"


@pytest.mark.asyncio
async def test_four_states_roundtrip_and_idle_writes_a_tombstone(client, room_setup, fake_redis):
    paired = await paired_helper(client, room_setup.owner)
    grant = await create_local_seat(client, paired, room_setup.room.id)
    path = write_path(room_setup.room.id, grant["seat_id"])

    for state in ("working", "blocked", "needs_review"):
        resp = await client.post(path, headers=helper_headers(paired), json={"work_state": state})
        assert resp.status_code == 204, resp.text
        states = (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.member))).json()
        assert len(states) == 1
        assert states[0]["seat_id"] == grant["seat_id"]
        assert states[0]["work_state"] == state
        assert states[0]["updated_at"] is not None
        key = f"parlor:seat:work_state:{room_setup.room.id}:{grant['seat_id']}"
        stored = json.loads(fake_redis.data[key])
        assert set(stored) == {"work_state", "updated_at"}
        assert stored["work_state"] == state
        assert isinstance(stored["updated_at"], int)

    idle = await client.post(path, headers=helper_headers(paired), json={"work_state": "idle"})
    assert idle.status_code == 204
    states = (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.member))).json()
    assert states[0]["work_state"] == "idle"
    assert states[0]["updated_at"] is None
    stored = json.loads(fake_redis.data[key])
    assert stored["work_state"] == "idle"
    assert isinstance(stored["updated_at"], int)


@pytest.mark.asyncio
async def test_ordered_writes_ignore_stale_seq_and_old_epoch_without_error(client, room_setup, fake_redis):
    paired = await paired_helper(client, room_setup.owner)
    grant = await create_local_seat(client, paired, room_setup.room.id)
    path = write_path(room_setup.room.id, grant["seat_id"])
    key = f"parlor:seat:work_state:{room_setup.room.id}:{grant['seat_id']}"

    async def write(state, epoch, seq):
        resp = await client.post(
            path,
            headers=helper_headers(paired),
            json={"work_state": state, "epoch": epoch, "seq": seq},
        )
        assert resp.status_code == 204, resp.text

    await write("working", 100, 1)
    await write("idle", 100, 2)
    await write("working", 100, 1)
    await write("blocked", 99, 99)
    states = (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.member))).json()
    assert states[0]["work_state"] == "idle"

    await write("needs_review", 101, 1)
    await write("working", 101, 1)
    states = (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.member))).json()
    assert states[0]["work_state"] == "needs_review"
    stored = json.loads(fake_redis.data[key])
    assert set(stored) == {"work_state", "updated_at", "epoch", "seq"}
    assert stored["epoch"] == 101
    assert stored["seq"] == 1

    legacy = await client.post(path, headers=helper_headers(paired), json={"work_state": "working"})
    assert legacy.status_code == 204, legacy.text
    states = (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.member))).json()
    assert states[0]["work_state"] == "working"
    assert set(json.loads(fake_redis.data[key])) == {"work_state", "updated_at"}


@pytest.mark.asyncio
async def test_write_rejects_unknown_state_free_text_and_extra_plaintext(client, room_setup, fake_redis):
    paired = await paired_helper(client, room_setup.owner)
    grant = await create_local_seat(client, paired, room_setup.room.id)
    path = write_path(room_setup.room.id, grant["seat_id"])
    plaintext = "请不要把这句自由文本存进 Hub"

    bad_payloads = [
        {"work_state": "helping with the migration"},
        {"work_state": "working", "note": plaintext},
        {"work_state": plaintext},
        {"work_state": "working", "epoch": 100},
        {"work_state": "working", "seq": 1},
        {"work_state": "working", "epoch": 0, "seq": 1},
        {"work_state": "working", "epoch": 100, "seq": "1"},
        {},
    ]
    for payload in bad_payloads:
        resp = await client.post(path, headers=helper_headers(paired), json=payload)
        assert resp.status_code == 422, resp.text
        assert plaintext not in resp.text

    assert not fake_redis.data
    states = (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.owner))).json()
    assert states[0]["work_state"] == "idle"

    with pytest.raises(ValueError):
        await work_state.set_seat_work_state(room_setup.room.id, grant["seat_id"], plaintext)
    assert not fake_redis.data


@pytest.mark.asyncio
async def test_write_and_read_permission_boundaries(client, db, room_setup):
    paired, grant = await member_seat(client, room_setup)
    path = write_path(room_setup.room.id, grant["seat_id"])

    # The bound helper, the seat's human owner, and the room owner may write.
    assert (await client.post(path, headers=helper_headers(paired), json={"work_state": "working"})).status_code == 204
    assert (await client.post(path, headers=headers(room_setup.member), json={"work_state": "blocked"})).status_code == 204
    assert (await client.post(path, headers=headers(room_setup.owner), json={"work_state": "needs_review"})).status_code == 204

    # A viewer, an outsider and another non-owner member may not write.
    other_member = User(username="wsothermember", display_name="Other", user_type="human")
    db.add(other_member)
    await db.commit()
    db.add(RoomPermission(room_id=room_setup.room.id, user_id=other_member.id,
                          role="member", invited_by=room_setup.owner.id))
    await db.commit()
    for user in (room_setup.viewer, room_setup.outsider, other_member):
        resp = await client.post(path, headers=headers(user), json={"work_state": "working"})
        assert resp.status_code in (403, 404), (user.username, resp.status_code, resp.text)

    # Member/owner can read; viewer and non-member cannot.
    assert (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.member))).status_code == 200
    assert (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.owner))).status_code == 200
    assert (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.viewer))).status_code == 403
    assert (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.outsider))).status_code == 403

    # Rights in another room do not authorize a cross-room seat path or read.
    other_room = Room(name="other room", created_by=room_setup.member.id, is_active=True)
    db.add(other_room)
    await db.commit()
    db.add(RoomPermission(room_id=other_room.id, user_id=room_setup.member.id,
                          role="owner", invited_by=room_setup.member.id))
    await db.commit()
    cross = await client.post(write_path(other_room.id, grant["seat_id"]),
                              headers=headers(room_setup.member), json={"work_state": "working"})
    assert cross.status_code == 404
    assert (await client.get(read_path(other_room.id), headers=headers(room_setup.outsider))).status_code == 403


@pytest.mark.asyncio
async def test_demoted_viewer_cannot_write_by_user_token_or_bound_helper(client, db, room_setup):
    paired, grant = await member_seat(client, room_setup)
    path = write_path(room_setup.room.id, grant["seat_id"])
    assert (await client.post(path, headers=helper_headers(paired), json={"work_state": "working"})).status_code == 204

    perm = (await db.execute(select(RoomPermission).where(
        RoomPermission.room_id == room_setup.room.id,
        RoomPermission.user_id == room_setup.member.id,
    ))).scalar_one()
    perm.role = "viewer"
    await db.commit()

    assert (await client.post(path, headers=headers(room_setup.member),
                              json={"work_state": "blocked"})).status_code == 403
    assert (await client.post(path, headers=helper_headers(paired),
                              json={"work_state": "blocked"})).status_code == 403


@pytest.mark.asyncio
async def test_helper_cannot_write_foreign_seat_even_for_same_owner(client, room_setup):
    paired = await paired_helper(client, room_setup.owner, "dev-a")
    other_helper = await paired_helper(client, room_setup.owner, "dev-b")
    grant = await create_local_seat(client, paired, room_setup.room.id)
    resp = await client.post(
        write_path(room_setup.room.id, grant["seat_id"]),
        headers=helper_headers(other_helper),
        json={"work_state": "working"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_removed_seat_rejects_late_work_state_write(client, room_setup):
    paired = await paired_helper(client, room_setup.owner)
    grant = await create_local_seat(client, paired, room_setup.room.id)
    assert (await client.post(write_path(room_setup.room.id, grant["seat_id"]),
                              headers=helper_headers(paired), json={"work_state": "working"})).status_code == 204
    assert (await client.delete(f"{BASE}/me/seats/{grant['seat_id']}", headers=helper_headers(paired))).status_code == 204
    resp = await client.post(
        write_path(room_setup.room.id, grant["seat_id"]),
        headers=helper_headers(paired),
        json={"work_state": "working"},
    )
    assert resp.status_code == 409

    states = (await client.get(read_path(room_setup.room.id), headers=headers(room_setup.owner))).json()
    assert states[0]["work_state"] == "idle"
    summary = (await client.get(SUMMARY, headers=headers(room_setup.owner))).json()
    assert summary == {"working": 0, "blocked": 0, "needs_review": 0}


@pytest.mark.asyncio
async def test_batch_reads_ttl_expiry_and_summary_counts(fake_redis, monkeypatch):
    current_ns = [1_800_000_000_000_000_000]
    monkeypatch.setattr(work_state, "_now_ns", lambda: current_ns[0])

    await work_state.set_seat_work_state("room-a", "seat-working", "working")
    await work_state.set_seat_work_state("room-a", "seat-blocked", "blocked")
    await work_state.set_seat_work_state("room-b", "seat-review", "needs_review")

    states = await work_state.get_room_seat_work_states(
        "room-a", ["seat-working", "seat-blocked", "seat-missing"]
    )
    assert states["seat-working"].work_state == "working"
    assert states["seat-blocked"].work_state == "blocked"
    assert states["seat-missing"].work_state == "idle"
    assert states["seat-missing"].updated_at is None
    assert await work_state.get_rooms_work_state_summary(["room-a", "room-b"]) == {
        "working": 1,
        "blocked": 1,
        "needs_review": 1,
    }

    current_ns[0] += (work_state.WORK_STATE_TTL_SECONDS + 1) * 1_000_000_000
    expired = await work_state.get_room_seat_work_states("room-a", ["seat-working", "seat-blocked"])
    assert expired["seat-working"].work_state == "idle"
    assert expired["seat-blocked"].work_state == "idle"
    assert await work_state.get_rooms_work_state_summary(["room-a", "room-b"]) == {
        "working": 0,
        "blocked": 0,
        "needs_review": 0,
    }


@pytest.mark.asyncio
async def test_redis_outage_uses_memory_and_recovers_without_resurrecting_idle(fake_redis):
    key = "parlor:seat:work_state:room-r:seat-r"

    await work_state.set_seat_work_state("room-r", "seat-r", "working")
    assert key in fake_redis.data

    fake_redis.fail = True
    await work_state.set_seat_work_state("room-r", "seat-r", "blocked")
    degraded = await work_state.get_room_seat_work_states("room-r", ["seat-r"])
    assert degraded["seat-r"].work_state == "blocked"

    # Writing idle while Redis is down must suppress the older Redis value after recovery.
    await work_state.set_seat_work_state("room-r", "seat-r", "idle")
    fake_redis.fail = False
    recovered_idle = await work_state.get_room_seat_work_states("room-r", ["seat-r"])
    assert recovered_idle["seat-r"].work_state == "idle"
    assert json.loads(fake_redis.data[key])["work_state"] == "idle"

    # A write made only to memory during an outage is written back after recovery.
    fake_redis.fail = True
    await work_state.set_seat_work_state("room-r", "seat-r", "needs_review")
    assert json.loads(fake_redis.data[key])["work_state"] == "idle"
    fake_redis.fail = False
    recovered = await work_state.get_room_seat_work_states("room-r", ["seat-r"])
    assert recovered["seat-r"].work_state == "needs_review"
    assert json.loads(fake_redis.data[key])["work_state"] == "needs_review"


@pytest.mark.asyncio
async def test_redis_authoritative_delete_is_not_resurrected_from_clean_mirror(fake_redis):
    key = "parlor:seat:work_state:room-clean:seat-clean"
    await work_state.set_seat_work_state("room-clean", "seat-clean", "working")
    assert key in fake_redis.data

    # Another Hub process cleared the state while this process still had only
    # a clean outage cache.  A read must not write the stale value back.
    fake_redis.data.pop(key)
    states = await work_state.get_room_seat_work_states("room-clean", ["seat-clean"])
    assert states["seat-clean"].work_state == "idle"
    assert key not in fake_redis.data


@pytest.mark.asyncio
async def test_summary_counts_only_member_or_owner_rooms_and_has_no_room_leak(client, db, room_setup):
    paired, grant = await member_seat(client, room_setup)
    assert (await client.post(write_path(room_setup.room.id, grant["seat_id"]),
                              headers=helper_headers(paired), json={"work_state": "blocked"})).status_code == 204

    # The same user is only a viewer in this second room, so its state is excluded.
    second_owner = User(username="wssecondowner", display_name="Second", user_type="human")
    db.add(second_owner)
    await db.commit()
    second_room = Room(name="viewer only room", created_by=second_owner.id, is_active=True)
    db.add(second_room)
    await db.commit()
    db.add_all([
        RoomPermission(room_id=second_room.id, user_id=second_owner.id, role="owner", invited_by=second_owner.id),
        RoomPermission(room_id=second_room.id, user_id=room_setup.member.id, role="viewer", invited_by=second_owner.id),
    ])
    await db.commit()
    second_pair = await paired_helper(client, second_owner)
    second_grant = await create_local_seat(client, second_pair, second_room.id, agent_key="codex-two",
                                           address="0x" + "d" * 40)
    assert (await client.post(write_path(second_room.id, second_grant["seat_id"]),
                              headers=helper_headers(second_pair), json={"work_state": "working"})).status_code == 204

    summary = await client.get(SUMMARY, headers=headers(room_setup.member))
    assert summary.status_code == 200, summary.text
    assert summary.json() == {"working": 0, "blocked": 1, "needs_review": 0}

    owner_summary = (await client.get(SUMMARY, headers=headers(second_owner))).json()
    assert owner_summary == {"working": 1, "blocked": 0, "needs_review": 0}
