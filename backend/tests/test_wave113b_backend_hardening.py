"""Wave 113B regression tests for permission, invite, helper and chat boundaries."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from app.chat.ws_handler import persist_incoming_message
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from _signing import new_wallet, redeem_signed


@contextmanager
def _capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, prefix: str, user_type: str = "human") -> User:
    suffix = uuid.uuid4().hex[:10]
    user = User(username=f"{prefix}-{suffix}", display_name=f"{prefix} {suffix}", user_type=user_type)
    db.add(user)
    await db.commit()
    return user


async def _room(client, db, owner: User) -> str:
    response = await client.post(
        "/api/v1/rooms",
        headers=_headers(owner),
        json={"name": f"wave113b {uuid.uuid4().hex[:8]}", "description": "", "transport": "xmtp"},
    )
    assert response.status_code == 200, response.text
    return response.json()["room"]["id"]


async def _permission(db, room_id: str, user_id: str) -> RoomPermission | None:
    return (await db.execute(select(RoomPermission).where(
        RoomPermission.room_id == room_id,
        RoomPermission.user_id == user_id,
    ))).scalar_one_or_none()


@pytest.mark.asyncio
async def test_active_member_revocation_blocks_direct_reinvite(client, db):
    owner = await _user(db, "w113-owner")
    member = await _user(db, "w113-member")
    room_id = await _room(client, db, owner)

    first = await client.post(
        f"/api/v1/rooms/{room_id}/invite",
        headers=_headers(owner),
        json={"username": member.username, "role": "member"},
    )
    assert first.status_code == 200, first.text
    removed = await client.delete(f"/api/v1/rooms/{room_id}/members/{member.id}", headers=_headers(owner))
    assert removed.status_code == 200, removed.text
    assert any(row["target_type"] == "member" for row in removed.json()["revocations"])
    assert await _permission(db, room_id, member.id) is None

    reinvite = await client.post(
        f"/api/v1/rooms/{room_id}/invite",
        headers=_headers(owner),
        json={"username": member.username, "role": "member"},
    )

    assert reinvite.status_code == 409, reinvite.text
    assert "撤权" in reinvite.json()["detail"]
    assert await _permission(db, room_id, member.id) is None


@pytest.mark.asyncio
async def test_consumed_redeem_replay_cannot_resurrect_removed_member(client, db):
    owner = await _user(db, "w113-owner")
    member = await _user(db, "w113-member")
    room_id = await _room(client, db, owner)
    invite = await client.post(
        f"/api/v1/rooms/{room_id}/invites",
        headers=_headers(owner),
        json={"proposed_scopes": [], "max_uses": 1, "requires_approval": False, "role": "member"},
    )
    assert invite.status_code == 200, invite.text
    token = invite.json()["invite"]["token"]
    wallet = new_wallet()

    first = await redeem_signed(client, token, wallet, _headers(member))
    assert first.status_code == 200, first.text
    assert await _permission(db, room_id, member.id) is not None
    removed = await client.delete(f"/api/v1/rooms/{room_id}/members/{member.id}", headers=_headers(owner))
    assert removed.status_code == 200, removed.text
    assert await _permission(db, room_id, member.id) is None
    member_revocation = next(row for row in removed.json()["revocations"] if row["target_type"] == "member")
    fresh_invite = await client.post(
        f"/api/v1/rooms/{room_id}/invites",
        headers=_headers(owner),
        json={"proposed_scopes": [], "max_uses": 1, "requires_approval": False, "role": "member"},
    )
    assert fresh_invite.status_code == 200, fresh_invite.text
    fresh_token = fresh_invite.json()["invite"]["token"]
    fresh_attempt = await redeem_signed(client, fresh_token, new_wallet(), _headers(member))
    assert fresh_attempt.status_code == 409, fresh_attempt.text
    assert "撤权" in fresh_attempt.json()["detail"]

    confirmed = await client.post(
        f"/api/v1/rooms/{room_id}/revocations/{member_revocation['id']}/confirm",
        headers=_headers(owner),
        json={
            "confirmed_absent": True,
            "generation": member_revocation["generation"],
            "xmtp_group_id": member_revocation["xmtp_group_id"],
            "target_xmtp_address": wallet.address.lower(),
        },
    )
    assert confirmed.status_code == 200, confirmed.text

    replay = await redeem_signed(client, token, wallet, _headers(member))

    assert replay.status_code == 409, replay.text
    assert "移出房间" in replay.json()["detail"]
    assert await _permission(db, room_id, member.id) is None


@pytest.mark.asyncio
async def test_active_seat_revocation_blocks_direct_agent_reinvite(client, db):
    owner = await _user(db, "w113-owner")
    room_id = await _room(client, db, owner)
    _paired, grant = await _helper_seat(client, owner, room_id)

    removed = await client.delete(
        f"/api/v1/rooms/{room_id}/members/{grant['agent_user_id']}", headers=_headers(owner)
    )
    assert removed.status_code == 200, removed.text
    assert any(row["target_type"] == "seat" for row in removed.json()["revocations"])

    reinvite = await client.post(
        f"/api/v1/rooms/{room_id}/invite",
        headers=_headers(owner),
        json={"username": grant["agent_username"], "role": "member"},
    )

    assert reinvite.status_code == 409, reinvite.text
    assert "撤权" in reinvite.json()["detail"]
    assert await _permission(db, room_id, grant["agent_user_id"]) is None


async def _paired_helper(client, owner: User) -> dict:
    code = await client.post("/api/v1/helpers/pairing-codes", headers=_headers(owner))
    assert code.status_code == 201, code.text
    paired = await client.post(
        "/api/v1/helpers/pair",
        json={"code": code.json()["code"], "device_name": "wave113b", "platform": "linux"},
    )
    assert paired.status_code == 200, paired.text
    return paired.json()


async def _helper_seat(client, member: User, room_id: str) -> tuple[dict, dict]:
    paired = await _paired_helper(client, member)
    ticket = await client.post(
        f"/api/v1/helpers/{paired['helper_id']}/join-tickets",
        headers=_headers(member),
        json={"room_id": room_id, "agent_key": "codex", "owner_xmtp_address": "0x" + "c" * 40},
    )
    assert ticket.status_code == 201, ticket.text
    seat = await client.post(
        "/api/v1/helpers/me/seats",
        headers={"Authorization": f"Bearer {paired['helper_token']}"},
        json={
            "via": "ticket",
            "ticket": ticket.json()["ticket"],
            "agent_key": "codex",
            "kind": "codex",
            "display_name": "Codex",
            "xmtp_address": "0x" + "a" * 40,
        },
    )
    assert seat.status_code == 201, seat.text
    return paired, seat.json()


@pytest.mark.asyncio
@given(boundary=st.sampled_from(["viewer", "inactive", "paused"]))
@hypothesis_settings(
    max_examples=3,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_local_helper_session_respects_current_room_and_seat_boundary(client, db, boundary):
    owner = await _user(db, "w113-owner")
    member = await _user(db, "w113-member")
    room_id = await _room(client, db, owner)
    invited = await client.post(
        f"/api/v1/rooms/{room_id}/invite",
        headers=_headers(owner),
        json={"username": member.username, "role": "member"},
    )
    assert invited.status_code == 200, invited.text
    paired, grant = await _helper_seat(client, member, room_id)

    expected_status = 403
    if boundary == "viewer":
        demoted = await client.put(
            f"/api/v1/rooms/{room_id}/role",
            headers=_headers(owner),
            json={"user_id": member.id, "role": "viewer"},
        )
        assert demoted.status_code == 200, demoted.text
    elif boundary == "inactive":
        room = await db.get(Room, room_id)
        room.is_active = False
        await db.commit()
    else:
        seat = await db.get(AgentSeat, grant["seat_id"])
        seat.paused_at = datetime.now(timezone.utc)
        await db.commit()
        expected_status = 409

    response = await client.post(
        f"/api/v1/helpers/{paired['helper_id']}/local-session",
        headers=_headers(member),
        json={"instance": "i" * 43, "seat_id": grant["seat_id"]},
    )

    assert response.status_code == expected_status, response.text


@pytest.mark.asyncio
async def test_idempotent_hub_message_write_takes_one_postgresql_room_lock(db):
    suffix = uuid.uuid4().hex[:10]
    owner = await _user(db, "w113-owner")
    room = Room(name=f"wave113b hub {suffix}", transport="hub", created_by=owner.id, is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    with _capture_sql() as statements:
        await persist_incoming_message(
            room.id,
            owner.id,
            "human",
            "Owner",
            "wave113b",
            "text",
            None,
            client_message_id=f"w113-{suffix}",
            enforce_membership=True,
        )

    if db.get_bind().dialect.name == "postgresql":
        lock_count = sum(
            1
            for statement in statements
            if statement.lstrip().upper().startswith("SELECT")
            and "FROM ROOMS" in statement.upper()
            and "FOR UPDATE" in statement.upper()
        )
        assert lock_count == 1, statements
