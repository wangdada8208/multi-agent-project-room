import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import pytest

from app.helper.models import AgentSeat
from app.models.room import Room
from test_helper_seats_linux import (
    _helper_headers,
    _paired_helper,
    _seat_via_local,
    headers,
    room_member,
    room_owner,
)

BASE = "/api/v1/helpers"


async def create_seat(client, helper_headers, room_id, key, address):
    response = await client.post(
        f"{BASE}/me/seats",
        headers=helper_headers,
        json=_seat_via_local(room_id, agent_key=key, address="0x" + address * 40),
    )
    assert response.status_code == 201, response.text
    return response.json()["seat_id"]


@pytest.mark.asyncio
async def test_hub_grants_local_mode_only_to_the_paired_seat_owner(client, room_owner, room_member):
    owner, room = room_owner
    paired = await _paired_helper(client, owner)
    helper_headers = _helper_headers(paired)
    seat_id = await create_seat(client, helper_headers, room.id, "codex", "a")
    instance = "A" * 43
    path = f"{BASE}/{paired['helper_id']}/local-session"
    payload = {"instance": instance, "seat_id": seat_id}
    denied = await client.post(path, headers=headers(room_member), json=payload)
    assert denied.status_code == 404
    response = await client.post(path, headers=headers(owner), json=payload)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    expires, salt, signature = response.json()["proof"].split(".")
    key = hashlib.sha256(f"{salt}:{paired['helper_token']}".encode()).digest()
    message = f"mapr-helper-mode-v1:{paired['helper_id']}:{instance}:{seat_id}:{expires}"
    assert hmac.compare_digest(signature, hmac.new(key, message.encode(), hashlib.sha256).hexdigest())

    for _ in range(2):
        assert (await client.delete(f"{BASE}/me", headers=helper_headers)).status_code == 204
    assert (await client.post(path, headers=headers(owner), json=payload)).status_code == 404
    heartbeat = await client.post(f"{BASE}/me/heartbeat", headers=helper_headers, json={})
    assert heartbeat.json()["revoked"] is True
    assert heartbeat.json()["seats_to_stop"] == [seat_id]


@pytest.mark.asyncio
async def test_helper_heartbeat_negotiates_settings_and_retains_unapplied_revocations(client, db, room_owner):
    owner, room = room_owner
    paired = await _paired_helper(client, owner)
    helper_headers = _helper_headers(paired)
    first_id = await create_seat(client, helper_headers, room.id, "codex-1", "a")
    second_id = await create_seat(client, helper_headers, room.id, "codex-2", "b")
    paused_id = await create_seat(client, helper_headers, room.id, "codex-3", "c")
    room = await db.get(Room, room.id)
    room.settings_version = 2
    room.settings_json = {"template_key": "review"}
    first = await db.get(AgentSeat, first_id)
    first.removed_at = datetime.now(timezone.utc)
    paused = await db.get(AgentSeat, paused_id)
    paused.paused_at = first.removed_at
    await db.commit()

    path = f"{BASE}/me/heartbeat"
    legacy = (await client.post(path, headers=helper_headers, json={})).json()
    assert legacy["seats_to_stop"] == [first_id]
    assert legacy["seats_to_pause"] == [paused_id]
    assert legacy["rooms"] == [{"id": room.id, "settings_version": 2, "settings_json": room.settings_json}]
    assert "revocation_cursor" not in legacy
    initial = (await client.post(path, headers=helper_headers, json={"settings_version": None})).json()
    assert initial == {**legacy, "revocation_cursor": first.removed_at.isoformat()}

    request = {"since_revocation_ts": initial["revocation_cursor"], "settings_version": {room.id: 2}}
    unchanged = (await client.post(path, headers=helper_headers, json=request)).json()
    assert unchanged["seats_to_stop"] == [] and unchanged["rooms"] == []
    assert unchanged["seats_to_pause"] == [paused_id]
    assert unchanged["revocation_cursor"] == initial["revocation_cursor"]

    second = await db.get(AgentSeat, second_id)
    second.removed_at = first.removed_at - timedelta(seconds=1)
    paused.paused_at = None
    room.settings_version = 3
    await db.commit()

    request["seats"] = [{"seat_id": second_id, "status": "running"}]
    updated = (await client.post(path, headers=helper_headers, json=request)).json()
    assert updated["seats_to_stop"] == [second_id]
    assert updated["seats_to_pause"] == []
    assert updated["rooms"] == [{"id": room.id, "settings_version": 3, "settings_json": room.settings_json}]
    assert updated["revocation_cursor"] == initial["revocation_cursor"]
