"""Wave 103B regression tests for invite identity and permission boundaries."""
from __future__ import annotations

import uuid

import pytest
from hypothesis import given, settings as hypothesis_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import select

from _signing import agent_register_signed, new_wallet, redeem_signed
from app.api.permissions import RevocationConfirmRequest, UpdateRoleRequest
from app.helper.models import AgentSeat
from app.models.room_permission import RoomPermission
from app.models.user import User


async def _register_human(client, username: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "secret123", "display_name": username},
    )
    assert resp.status_code in (200, 201), resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _create_xmtp_room(client, auth_headers, name: str) -> str:
    created = await client.post("/api/v1/rooms", headers=auth_headers, json={"name": name})
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]
    bound = await client.post(
        f"/api/v1/rooms/{room_id}/xmtp-binding",
        headers=auth_headers,
        json={"xmtp_group_id": f"group-{room_id}"},
    )
    assert bound.status_code == 200, bound.text
    return room_id


async def _make_invite(client, auth_headers, room_id: str, **kwargs) -> str:
    resp = await client.post(
        f"/api/v1/rooms/{room_id}/invites", headers=auth_headers, json=kwargs
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["invite"]["token"]


@pytest.mark.asyncio
async def test_viewer_invite_does_not_escalate_cloud_agent_to_member(client, auth_headers, db):
    room_id = await _create_xmtp_room(client, auth_headers, "wave103b viewer invite")
    token = await _make_invite(client, auth_headers, room_id, role="viewer")

    wallet = new_wallet()
    resp = await agent_register_signed(client, token, wallet, display_name="Viewer Agent")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    permission = (await db.execute(select(RoomPermission).where(
        RoomPermission.room_id == room_id,
        RoomPermission.user_id == data["agent_user_id"],
    ))).scalar_one()
    assert permission.role == "viewer"

    seat = await db.get(AgentSeat, data["seat_id"])
    assert seat is not None and seat.agent_user_id == data["agent_user_id"]


@pytest.mark.asyncio
async def test_human_redemption_cannot_be_reused_as_agent_registration(client, auth_headers, db):
    room_id = await _create_xmtp_room(client, auth_headers, "wave103b redemption kind")
    token = await _make_invite(client, auth_headers, room_id)
    human_headers = await _register_human(client, f"w103-human-{uuid.uuid4().hex[:10]}")

    wallet = new_wallet()
    redeemed = await redeem_signed(client, token, wallet, headers=human_headers)
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["room_id"] == room_id

    replay_as_agent = await agent_register_signed(client, token, wallet, display_name="Wrong Kind")
    assert replay_as_agent.status_code == 409
    assert "agent_token" not in replay_as_agent.text

    agent_users = (await db.execute(select(User).where(
        User.username == f"agent-xmtp-{wallet.address.lower()}"
    ))).scalars().all()
    assert agent_users == []


@given(user_id=st.text(min_size=37, max_size=96))
@hypothesis_settings(max_examples=20, derandomize=True, database=None)
def test_role_change_user_id_is_bounded_before_database_lookup(user_id: str):
    with pytest.raises(ValidationError):
        UpdateRoleRequest(user_id=user_id, role="viewer")


@given(generation=st.one_of(
    st.integers(max_value=0),
    st.integers(min_value=2**31),
))
@hypothesis_settings(max_examples=20, derandomize=True, database=None)
def test_revocation_generation_is_bounded_to_postgres_integer(generation: int):
    with pytest.raises(ValidationError):
        RevocationConfirmRequest(confirmed_absent=True, generation=generation)
