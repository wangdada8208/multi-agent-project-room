"""Wave 100B regression tests for streaming uploads and helper trust boundaries."""
from __future__ import annotations

import uuid

import pytest
import starlette.formparsers as starlette_formparsers

from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _create_room(client, headers, name="wave100b") -> str:
    created = await client.post(
        "/api/v1/rooms",
        headers=headers,
        json={"name": name, "description": ""},
    )
    assert created.status_code == 200
    return created.json()["room"]["id"]


@pytest.mark.asyncio
async def test_xmtp_upload_rejects_before_framework_multipart_spool(client, auth_headers, monkeypatch):
    """Encrypted-room bytes must not even enter Starlette's multipart spool.

    Starlette rolls uploaded files to a temporary file after 1 MiB.  The spy is
    deliberately placed at that framework boundary: any write means plaintext
    was consumed before the route's transport guard.
    """
    real_spooled_file = starlette_formparsers.SpooledTemporaryFile
    written: list[int] = []

    class SpyingSpooledTemporaryFile(real_spooled_file):
        def write(self, data):
            written.append(len(data))
            return super().write(data)

    monkeypatch.setattr(starlette_formparsers, "SpooledTemporaryFile", SpyingSpooledTemporaryFile)
    room_id = await _create_room(client, auth_headers)
    payload = b"xmtp plaintext must stay client-side\n" * 40000

    response = await client.post(
        f"/api/v1/rooms/{room_id}/files/upload",
        headers=auth_headers,
        files={"file": ("secret.txt", payload)},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "body_not_on_hub"
    assert written == []


@pytest.mark.asyncio
async def test_invite_seat_owner_from_another_room_cannot_manage_this_room(client, db):
    """A reused cloud-agent identity must not carry management power across rooms."""
    owner_a = User(username="w100-owner-a", display_name="Owner A", user_type="human")
    owner_b = User(username="w100-owner-b", display_name="Owner B", user_type="human")
    db.add_all([owner_a, owner_b])
    await db.flush()
    agent = User(
        username="w100-cloud-agent",
        display_name="Cloud Agent",
        user_type="agent",
        owner_user_id=owner_a.id,
    )
    db.add(agent)
    room_b = Room(name="wave100b room b", created_by=owner_b.id, is_active=True)
    db.add(room_b)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room_b.id, user_id=owner_b.id, role="owner", invited_by=owner_b.id),
        RoomPermission(room_id=room_b.id, user_id=agent.id, role="member", invited_by=owner_b.id),
    ])
    await db.flush()
    seat = AgentSeat(
        helper_id=None,
        agent_user_id=agent.id,
        room_id=room_b.id,
        agent_key="cloud",
        kind="cloud-agent",
        xmtp_address="0x" + "b" * 40,
        source="invite",
    )
    db.add(seat)
    await db.commit()

    denied = await client.post(
        f"/api/v1/rooms/{room_b.id}/seats/{seat.id}/pause",
        headers=_headers(owner_a),
    )
    assert denied.status_code == 403
    await db.refresh(seat)
    assert seat.paused_at is None

    # Viewer access alone still does not confer seat lifecycle control.
    viewer_perm = RoomPermission(room_id=room_b.id, user_id=owner_a.id, role="viewer", invited_by=owner_b.id)
    db.add(viewer_perm)
    await db.commit()
    viewer_denied = await client.post(
        f"/api/v1/rooms/{room_b.id}/seats/{seat.id}/pause",
        headers=_headers(owner_a),
    )
    assert viewer_denied.status_code == 403

    # The positive control keeps the intended contract: once the same human is
    # actually a member of this room, managing the seat they own is allowed.
    viewer_perm.role = "member"
    await db.commit()
    allowed = await client.post(
        f"/api/v1/rooms/{room_b.id}/seats/{seat.id}/pause",
        headers=_headers(owner_a),
    )
    assert allowed.status_code == 204
    await db.refresh(seat)
    assert seat.paused_at is not None


async def _paired_helper(client, owner: User):
    code = (
        await client.post("/api/v1/helpers/pairing-codes", headers=_headers(owner))
    ).json()["code"]
    response = await client.post(
        "/api/v1/helpers/pair",
        json={"code": code, "device_name": "wave100b", "platform": "linux"},
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.asyncio
async def test_join_ticket_agent_key_never_exceeds_agent_username_storage(client, db):
    owner = User(username="w100-key-owner", display_name="Owner", user_type="human")
    db.add(owner)
    await db.commit()
    room = Room(name="wave100b key room", created_by=owner.id, is_active=True)
    db.add(room)
    await db.commit()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    paired = await _paired_helper(client, owner)

    boundary = await client.post(
        f"/api/v1/helpers/{paired['helper_id']}/join-tickets",
        headers=_headers(owner),
        json={
            "room_id": room.id,
            "agent_key": "a" * 45,
            "owner_xmtp_address": "0x" + "1" * 40,
        },
    )
    assert boundary.status_code == 201, boundary.text

    overlong = await client.post(
        f"/api/v1/helpers/{paired['helper_id']}/join-tickets",
        headers=_headers(owner),
        json={
            "room_id": room.id,
            "agent_key": "a" * 46,
            "owner_xmtp_address": "0x" + "1" * 40,
        },
    )
    assert overlong.status_code == 422


@pytest.mark.asyncio
async def test_pair_device_name_uses_visible_text_boundary(client, db):
    owner = User(username="w100-device-owner", display_name="Owner", user_type="human")
    db.add(owner)
    await db.commit()
    code = (
        await client.post("/api/v1/helpers/pairing-codes", headers=_headers(owner))
    ).json()["code"]

    invisible = await client.post(
        "/api/v1/helpers/pair",
        json={"code": code, "device_name": " \u200b\t ", "platform": "linux"},
    )
    assert invisible.status_code == 422
