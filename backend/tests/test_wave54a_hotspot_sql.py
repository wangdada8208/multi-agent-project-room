"""Wave 54A SQL-count ratchets for the remaining invite write hotspots."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import Engine, event, select

from conftest import engine as test_engine, test_session as sessions
from _signing import new_wallet, signed_proof
from app.core.security import create_access_token
from app.chat.service import save_message
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User


@contextmanager
def capture_sql():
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


def _user(label: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w54-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"w54 {label}",
        user_type="human",
    )


async def _seed_room(db, label: str):
    owner = _user(f"{label}-owner")
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w54 {label}",
        created_by=owner.id,
        transport="xmtp",
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return SimpleNamespace(owner=owner, room=room)


async def _invite(db, fixture, label: str, *, requires_approval: bool, max_uses: int = 4):
    invite = RoomInvite(
        token=f"w54{label}{uuid.uuid4().hex[:24]}",
        room_id=fixture.room.id,
        created_by=fixture.owner.id,
        proposed_scopes=["calendar.read"],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=4),
        max_uses=max_uses,
        use_count=0,
        requires_approval=requires_approval,
        role="member",
    )
    db.add(invite)
    await db.commit()
    return invite


async def _pending(db, invite: RoomInvite, *, kind: str, user: User | None = None, address: str | None = None):
    row = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=invite.token,
        kind=kind,
        status="pending",
        redeemer_user_id=user.id if user else None,
        redeemer_address=address,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(row)
    await db.commit()
    return row


async def _message_write_fixture(label: str):
    sender = _user(label)
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w54 {label}",
        created_by=sender.id,
        transport="hub",
    )
    async with sessions() as seed:
        seed.add(sender)
        await seed.flush()
        seed.add(room)
        await seed.commit()
    return sender, room


async def _save_message_statements(sender: User, room: Room, *, client_key: str | None = None):
    async with sessions() as write_db:
        with capture_sql() as statements:
            kwargs = {"client_message_id": client_key} if client_key is not None else {}
            message = await save_message(
                write_db,
                room.id,
                sender.id,
                sender_type="human",
                content="wave63a write path",
                **kwargs,
            )
    assert message.id
    return statements


@pytest.mark.asyncio
async def test_save_message_sql_count_excludes_retention_cleanup_tax():
    sender, room = await _message_write_fixture("message-sql")

    plain = await _save_message_statements(sender, room)
    keyed = await _save_message_statements(sender, room, client_key="wave63a-sql-key")

    notify = 1 if test_engine.dialect.name == "postgresql" else 0
    assert len(plain) == 4 + notify
    assert len(keyed) == 6 + notify
    for statements in (plain, keyed):
        assert not any(statement.lstrip().upper().startswith("DELETE FROM messages") for statement in statements)
        assert not any(statement.lstrip().upper().startswith("UPDATE a2a_tasks") for statement in statements)
        assert not any(statement.lstrip().upper().startswith("UPDATE messages SET parent_id") for statement in statements)


@pytest.mark.asyncio
async def test_open_redeem_sql_count_is_exactly_five(client, db):
    fixture = await _seed_room(db, "redeem-sql")
    invite = await _invite(db, fixture, "redeem", requires_approval=False)
    wallet = new_wallet()
    proof = await signed_proof(client, "invite-redeem", invite.token, wallet)

    with capture_sql() as statements:
        response = await client.post(
            f"/api/v1/invites/{invite.token}/redeem",
            json={"xmtp_address": wallet.address, **proof},
        )

    assert response.status_code == 200, response.text
    assert len(statements) == 5
    payload = response.json()
    assert payload["status"] == "consumed"
    assert payload["room_id"] == fixture.room.id
    await db.refresh(invite)
    assert invite.use_count == 1
    assert invite.redeemed_by_address == wallet.address.lower()
    assert invite.used_at is not None


@pytest.mark.asyncio
async def test_open_agent_register_sql_count_is_exactly_eleven(client, db):
    fixture = await _seed_room(db, "register-sql")
    invite = await _invite(db, fixture, "register", requires_approval=False)
    wallet = new_wallet()
    proof = await signed_proof(client, "invite-agent-register", invite.token, wallet)

    with capture_sql() as statements:
        response = await client.post(
            f"/api/v1/invites/{invite.token}/agent-register",
            json={"xmtp_address": wallet.address, **proof},
        )

    assert response.status_code == 200, response.text
    assert len(statements) == 11
    payload = response.json()
    assert payload["status"] == "consumed"
    assert payload["room_id"] == fixture.room.id
    assert payload["agent_token"]
    assert payload["seat_id"]
    redemption = await db.get(RoomInviteRedemption, payload["redemption_id"])
    seat = await db.get(AgentSeat, payload["seat_id"])
    assert redemption is not None
    assert redemption.agent_user_id == payload["agent_user_id"]
    assert redemption.seat_id == payload["seat_id"]
    assert seat is not None and seat.agent_user_id == payload["agent_user_id"]
    await db.refresh(invite)
    assert invite.use_count == 1
    assert invite.redeemed_by_address == wallet.address.lower()


@pytest.mark.asyncio
async def test_redemption_approval_sql_counts_are_exact_for_human_and_agent(client, db):
    human_fixture = await _seed_room(db, "approve-human-sql")
    human_invite = await _invite(db, human_fixture, "ah", requires_approval=True)
    applicant = _user("approve-human-sql")
    db.add(applicant)
    await db.commit()
    human_pending = await _pending(db, human_invite, kind="human", user=applicant)

    with capture_sql() as human_statements:
        human_response = await client.post(
            f"/api/v1/rooms/{human_fixture.room.id}/redemptions/{human_pending.id}/approve",
            headers=_headers(human_fixture.owner),
            json={},
        )

    assert human_response.status_code == 200, human_response.text
    # Wave 200B merged _ensure_member_permission active-revocation check into 1 SELECT (8 -> 7).
    assert len(human_statements) == 7
    assert human_response.json()["redemption"]["status"] == "consumed"
    permission = (await db.execute(select(RoomPermission).where(
        RoomPermission.room_id == human_fixture.room.id,
        RoomPermission.user_id == applicant.id,
    ))).scalar_one_or_none()
    assert permission is not None and permission.role == "member"

    agent_fixture = await _seed_room(db, "approve-agent-sql")
    agent_invite = await _invite(db, agent_fixture, "aa", requires_approval=True)
    address = new_wallet().address.lower()
    agent_pending = await _pending(db, agent_invite, kind="agent", address=address)

    with capture_sql() as agent_statements:
        agent_response = await client.post(
            f"/api/v1/rooms/{agent_fixture.room.id}/redemptions/{agent_pending.id}/approve",
            headers=_headers(agent_fixture.owner),
            json={},
        )

    assert agent_response.status_code == 200, agent_response.text
    assert len(agent_statements) == 11
    payload = agent_response.json()["redemption"]
    assert payload["status"] == "approved"
    assert payload["agent_user_id"]
    assert payload["seat_id"]
    await db.refresh(agent_invite)
    assert agent_invite.use_count == 1
    assert agent_invite.redeemed_by_address == address
