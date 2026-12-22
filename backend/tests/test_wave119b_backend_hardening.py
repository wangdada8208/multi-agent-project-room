"""Wave 119B regression and property tests for invite/auth/WS/A2A boundaries."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select

from app.chat.ws_handler import FrameRejected, _receive_frame
from app.core.security import create_access_token
from app.core.text import normalize_visible_name
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _owner_member_xmtp_invite(db, label: str, *, role: str = "member"):
    owner = User(username=f"w119-{label}-owner-{uuid.uuid4().hex[:8]}", display_name="Owner", user_type="human")
    member = User(username=f"w119-{label}-member-{uuid.uuid4().hex[:8]}", display_name="Member", user_type="human")
    db.add_all([owner, member])
    await db.flush()
    room = Room(name=f"w119 {label}", created_by=owner.id, transport="xmtp", is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    invite = RoomInvite(
        token=f"w119-token-{label}-{uuid.uuid4().hex[:12]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=[],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        max_uses=2,
        use_count=0,
        requires_approval=False,
        role=role,
    )
    db.add(invite)
    await db.commit()
    return owner, member, room, invite


@pytest.mark.asyncio
@given(role=st.sampled_from(["member", "viewer"]))
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_removed_member_cannot_self_service_rejoin_through_open_invite_property(client, db, role):
    owner, member, room, invite = await _owner_member_xmtp_invite(db, f"rejoin-{role}", role=role)

    first = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(member))
    assert first.status_code == 200, first.text

    removed = await client.delete(f"/api/v1/rooms/{room.id}/members/{member.id}", headers=_headers(owner))
    assert removed.status_code == 200, removed.text

    replay = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(member))

    assert replay.status_code == 409, replay.text
    permission_count = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == room.id,
            RoomPermission.user_id == member.id,
        )
    )
    assert permission_count == 0


@pytest.mark.asyncio
async def test_confirmed_removal_blocks_stale_invite_but_allows_fresh_owner_invite(client, db):
    owner, member, room, invite = await _owner_member_xmtp_invite(db, "fresh-reinvite", role="member")
    first = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(member))
    assert first.status_code == 200, first.text
    removed = await client.delete(f"/api/v1/rooms/{room.id}/members/{member.id}", headers=_headers(owner))
    assert removed.status_code == 200, removed.text
    revocation = next(row for row in removed.json()["revocations"] if row["target_type"] == "member")

    confirmed = await client.post(
        f"/api/v1/rooms/{room.id}/revocations/{revocation['id']}/confirm",
        headers=_headers(owner),
        json={
            "confirmed_absent": True,
            "generation": revocation["generation"],
            "xmtp_group_id": revocation["xmtp_group_id"],
            "target_xmtp_address": revocation["target_xmtp_address"],
        },
    )
    assert confirmed.status_code == 200, confirmed.text

    stale = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(member))
    assert stale.status_code == 409, stale.text

    fresh = await client.post(
        f"/api/v1/rooms/{room.id}/invites",
        headers=_headers(owner),
        json={"proposed_scopes": [], "max_uses": 1, "requires_approval": False, "role": "member"},
    )
    assert fresh.status_code == 200, fresh.text
    accepted = await client.post(
        f"/api/v1/invites/{fresh.json()['invite']['token']}/accept",
        headers=_headers(member),
    )

    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["room_id"] == room.id


@pytest.mark.asyncio
async def test_registration_rejects_visually_blank_unicode_display_name(client):
    username = f"w119blank{uuid.uuid4().hex[:10]}"
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "password": "secret123",
            "display_name": "\u115f\u1160\u3164\uffa0\u2800",
        },
    )

    assert response.status_code == 422, response.text


@pytest.mark.asyncio
@given(ch=st.sampled_from(["\u115f", "\u1160", "\u3164", "\uffa0", "\u2800"]))
@hypothesis_settings(max_examples=5, derandomize=True, database=None, deadline=None)
async def test_visible_name_blank_unicode_never_counts_as_visible_property(ch):
    assert normalize_visible_name(ch) is None
    assert normalize_visible_name(f" {ch} ") is None


class _ScriptedWebSocket:
    def __init__(self, body: str):
        self.body = body

    async def receive(self):
        return {"type": "websocket.receive", "text": self.body}


@pytest.mark.asyncio
@given(depth=st.sampled_from([16, 32, 33, 96]))
@hypothesis_settings(max_examples=4, derandomize=True, database=None, deadline=None)
async def test_ws_frame_depth_is_bounded_before_json_parser_property(depth):
    body = "[" * depth + "0" + "]" * depth
    websocket = _ScriptedWebSocket(body)

    if depth > 32:
        with pytest.raises(FrameRejected) as excinfo:
            await _receive_frame(websocket)
        assert excinfo.value.code == "invalid_frame"
    else:
        parsed = await _receive_frame(websocket)
        assert isinstance(parsed, list)


@pytest.mark.asyncio
async def test_ws_frame_rejects_lone_surrogate_escape():
    websocket = _ScriptedWebSocket('{"type":"message","content":"\\ud800"}')

    with pytest.raises(FrameRejected) as excinfo:
        await _receive_frame(websocket)
    assert excinfo.value.code == "invalid_frame"


@pytest.mark.asyncio
async def test_ws_frame_allows_literal_unicode_escape_text_and_valid_surrogate_pair():
    literal_escape = _ScriptedWebSocket('{"type":"message","content":"\\\\u0000"}')
    assert (await _receive_frame(literal_escape))["content"] == "\\u0000"
    emoji = _ScriptedWebSocket('{"type":"message","content":"\\ud83d\\ude00"}')
    assert (await _receive_frame(emoji))["content"] == "😀"


@pytest.mark.asyncio
async def test_dialogue_rpc_deep_json_is_a_client_error_not_a_500(client, db):
    user = User(username=f"w119-rpc-{uuid.uuid4().hex[:10]}", display_name="RPC", user_type="human")
    db.add(user)
    await db.commit()
    depth = 10000
    params = "[" * depth + "0" + "]" * depth
    body = '{"jsonrpc":"2.0","method":"dialogues/status","params":{"dialogue_id":' + params + '},"id":1}'

    response = await client.post("/a2a/dialogue-rpc", content=body.encode(), headers={
        **_headers(user),
        "content-type": "application/json",
    })

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "Invalid JSON body"


@pytest.mark.asyncio
async def test_dialogue_rpc_rejects_lone_surrogate_before_persistence(client, db):
    user = User(username=f"w119sur{uuid.uuid4().hex[:10]}", display_name="RPC", user_type="human")
    db.add(user)
    await db.commit()
    headers = {**_headers(user), "content-type": "application/json"}
    room_id = "w119" + uuid.uuid4().hex[:20]
    created_body = {
        "jsonrpc": "2.0",
        "method": "dialogues/create",
        "params": {
            "room_id": room_id,
            "dialogue_id": "d" + uuid.uuid4().hex[:12],
            "initiator_agent": user.username,
            "participants": [user.username, "peer"],
        },
        "id": 1,
    }
    created = await client.post("/a2a/dialogue-rpc", json=created_body, headers=headers)
    assert created.status_code == 200, created.text
    dialogue_id = created_body["params"]["dialogue_id"]
    body = (
        '{"jsonrpc":"2.0","method":"dialogues/send","params":{'
        f'"dialogue_id":"{dialogue_id}","content":"\\ud800",'
        f'"sender_id":"{user.id}","sender_name":"{user.username}"'
        '},"id":2}'
    )

    response = await client.post("/a2a/dialogue-rpc", content=body.encode(), headers=headers)

    assert response.status_code == 422, response.text
    assert response.json()["detail"] == "JSON body contains invalid Unicode"


@pytest.mark.asyncio
async def test_http_json_boundary_caps_oversized_bodies(client):
    body = b'{"username":"' + (b"x" * (1024 * 1024)) + b'","password":"secret123","display_name":"x"}'

    response = await client.post("/api/v1/auth/register", content=body, headers={"content-type": "application/json"})

    assert response.status_code == 413, response.text
    assert response.json()["detail"] == "JSON body too large"
