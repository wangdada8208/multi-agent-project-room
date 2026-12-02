"""Invite/redemption idempotency and terminal-state monotonicity properties."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import func, select

from _signing import new_wallet, signed_proof
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from properties.db_utils import reset_database

TERMINAL = {"approved", "consumed", "denied", "revoked", "expired"}
CAPACITY_STATUSES = {"approved", "consumed"}
PBT_SETTINGS = {
    "deadline": None,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w54p-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"w54p {label}",
        user_type="human",
    )


async def _seed_invite(db, *, max_uses: int, kind: str, applicant_count: int):
    label = uuid.uuid4().hex[:10]
    owner = _user(f"owner-{label}")
    db.add(owner)
    await db.flush()
    room = Room(id=str(uuid.uuid4()), name=f"w54p room {label}", created_by=owner.id, transport="xmtp")
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    invite = RoomInvite(
        token=f"w54p-token-{label}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=["calendar.read"],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
        max_uses=max_uses,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add(invite)
    other_room = Room(id=str(uuid.uuid4()), name=f"w54p other {label}", created_by=owner.id, transport="xmtp")
    db.add(other_room)
    await db.flush()
    cross_invite = RoomInvite(
        token=f"w54p-cross-secret-{label}",
        room_id=other_room.id,
        created_by=owner.id,
        proposed_scopes=["calendar.read"],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
        max_uses=1,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add(cross_invite)
    applicants = []
    for index in range(applicant_count):
        applicant = _user(f"applicant-{label}-{index}")
        applicants.append(applicant)
        db.add(applicant)
    await db.commit()
    return SimpleNamespace(
        owner=owner,
        owner_headers=_headers(owner),
        room=room,
        room_id=room.id,
        invite=invite,
        invite_token=invite.token,
        max_uses=max_uses,
        cross_token=cross_invite.token,
        applicants=applicants,
        applicant_headers=[_headers(user) for user in applicants],
        wallets=[new_wallet() for _ in range(applicant_count)],
        kind=kind,
    )


async def _assert_invariants(db, fixture, responses, statuses):
    db.expire_all()
    invite = await db.get(RoomInvite, fixture.invite_token)
    assert invite is not None
    assert 0 <= invite.use_count <= fixture.max_uses
    rows = (await db.execute(
        select(RoomInviteRedemption).where(RoomInviteRedemption.token == fixture.invite_token)
    )).scalars().all()
    assert sum(row.status in CAPACITY_STATUSES for row in rows) <= fixture.max_uses
    for row in rows:
        old = statuses.get(row.id)
        if old in TERMINAL:
            assert row.status == old
        statuses[row.id] = row.status
    duplicate_permissions = (await db.execute(
        select(RoomPermission.room_id, RoomPermission.user_id, func.count())
        .group_by(RoomPermission.room_id, RoomPermission.user_id)
        .having(func.count() > 1)
    )).all()
    assert duplicate_permissions == []
    for response in responses:
        assert response.status_code < 500, response.text
        assert fixture.cross_token not in response.text
        assert "Traceback" not in response.text
        assert "sqlalchemy" not in response.text.lower()
    responses.clear()


@pytest.mark.asyncio
@given(
    max_uses=st.integers(min_value=1, max_value=3),
    applicant_count=st.integers(min_value=2, max_value=3),
    kind=st.sampled_from(("human", "agent")),
    operations=st.lists(
        st.tuples(
            st.sampled_from(("redeem", "approve", "deny", "redeem_race", "decide_race", "revoke")),
            st.integers(min_value=0, max_value=3),
        ),
        min_size=5,
        max_size=9,
    ),
)
@settings(max_examples=8, **PBT_SETTINGS)
async def test_random_invite_redemption_sequences_are_idempotent_and_monotonic(
    client, db, max_uses, applicant_count, kind, operations
):
    await reset_database(db)
    fixture = await _seed_invite(
        db, max_uses=max_uses, kind=kind, applicant_count=applicant_count
    )
    owner_headers = fixture.owner_headers
    redemption_ids: dict[int, str] = {}
    responses = []
    statuses: dict[str, str] = {}

    async def redeem(index: int):
        index %= applicant_count
        wallet = fixture.wallets[index]
        proof = await signed_proof(client, "invite-redeem", fixture.invite_token, wallet)
        headers = fixture.applicant_headers[index] if kind == "human" else {}
        response = await client.post(
            f"/api/v1/invites/{fixture.invite_token}/redeem",
            json={"xmtp_address": wallet.address, **proof},
            headers=headers,
        )
        responses.append(response)
        if response.status_code == 200 and response.json().get("redemption_id"):
            redemption_ids[index] = response.json()["redemption_id"]

    async def approve(index: int):
        redemption_id = redemption_ids.get(index % applicant_count)
        if not redemption_id:
            return
        responses.append(await client.post(
            f"/api/v1/rooms/{fixture.room_id}/redemptions/{redemption_id}/approve",
            headers=owner_headers,
            json={},
        ))

    async def deny(index: int):
        redemption_id = redemption_ids.get(index % applicant_count)
        if not redemption_id:
            return
        responses.append(await client.post(
            f"/api/v1/rooms/{fixture.room_id}/redemptions/{redemption_id}/deny",
            headers=owner_headers,
            json={"reason": "pbt"},
        ))

    for operation, raw_index in operations:
        index = raw_index % applicant_count
        if operation == "redeem":
            await redeem(index)
        elif operation == "approve":
            await approve(index)
        elif operation == "deny":
            await deny(index)
        elif operation == "redeem_race":
            await asyncio.gather(redeem(index), redeem((index + 1) % applicant_count))
        elif operation == "decide_race":
            await asyncio.gather(approve(index), deny(index))
        else:
            responses.append(await client.delete(
                f"/api/v1/rooms/{fixture.room_id}/invites/{fixture.invite_token}",
                headers=owner_headers,
            ))
        await _assert_invariants(db, fixture, responses, statuses)


@pytest.mark.asyncio
@given(
    decision=st.sampled_from(("approve", "deny")),
    shape=st.sampled_from(("bad_scope", "bad_type", "extra_key", "long_text")),
    noise=st.text(min_size=0, max_size=90),
)
@settings(max_examples=12, **PBT_SETTINGS)
async def test_decision_boundary_inputs_never_produce_500_or_cross_room_leak(
    client, db, decision, shape, noise
):
    await reset_database(db)
    fixture = await _seed_invite(db, max_uses=1, kind="agent", applicant_count=1)
    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=fixture.invite_token,
        kind="agent",
        status="pending",
        redeemer_address=fixture.wallets[0].address.lower(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(redemption)
    await db.commit()

    if shape == "bad_scope":
        body = {"approved_scopes": ["payment.send"]}
    elif shape == "bad_type":
        body = {"approved_scopes": [42]}
    elif shape == "extra_key":
        body = {"unexpected": noise}
    else:
        body = {"reason": noise} if decision == "deny" else {"display_name": noise[:128]}

    response = await client.post(
        f"/api/v1/rooms/{fixture.room_id}/redemptions/{redemption.id}/{decision}",
        headers=fixture.owner_headers,
        json=body,
    )
    assert response.status_code < 500, response.text
    assert fixture.cross_token not in response.text
    assert "Traceback" not in response.text
    assert "sqlalchemy" not in response.text.lower()
