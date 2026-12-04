"""Wave 69C: approval, ActionGrant, and invite-boundary races on real infrastructure."""

from __future__ import annotations

import asyncio
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from _signing import new_wallet, signed_proof
from conftest import engine as isolated_engine, test_session as db_session
from app.api import invites as invites_api
from app.api import invites_redeem as invites_redeem_api
from app.approval.models import ActionGrant, Approval
from app.approval.service import compute_params_hash, verify_and_consume_grant
from app.auth.rate_limit_adapters import _get_redis_sync
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        isolated_engine.dialect.name != "postgresql",
        reason="Wave 69C race gates need real PostgreSQL conditional updates",
    ),
]

REPEAT_ROUNDS = 6
GRANT_SCOPE = "calendar:write"
GRANT_PARAMS = {"day": "Wed", "slot": "14:00"}


async def test_wave69c_infrastructure_uses_real_postgresql_and_redis():
    assert isolated_engine.dialect.name == "postgresql"
    client = _get_redis_sync()
    assert client is not None, "Wave 69C requires a real Redis client, not the fallback"
    assert client.ping() is True


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str, *, user_type: str = "human") -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w69c-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"w69c {label}",
        user_type=user_type,
    )


async def _seed_approval(db, label: str) -> SimpleNamespace:
    owner_a = _user(f"{label}-owner-a")
    owner_b = _user(f"{label}-owner-b")
    requestor = _user(f"{label}-requestor")
    db.add_all([owner_a, owner_b, requestor])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w69c approval {label}",
        transport="hub",
        created_by=owner_a.id,
    )
    db.add(room)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner_a.id, role="owner", invited_by=owner_a.id),
        RoomPermission(room_id=room.id, user_id=owner_b.id, role="owner", invited_by=owner_a.id),
        RoomPermission(room_id=room.id, user_id=requestor.id, role="member", invited_by=owner_a.id),
    ])
    approval = Approval(
        id=str(uuid.uuid4()),
        room_id=room.id,
        requestor_id=requestor.id,
        title=f"w69c approval {label}",
        status="pending",
        approval_meta={
            "scope": GRANT_SCOPE,
            "params": GRANT_PARAMS,
            "agent_name": "Codex",
        },
    )
    db.add(approval)
    await db.commit()
    return SimpleNamespace(
        owner_a=owner_a,
        owner_b=owner_b,
        requestor=requestor,
        room=room,
        approval=approval,
    )


async def _approval_status_and_grant_count(db, approval_id: str) -> tuple[str, int]:
    status = await db.scalar(select(Approval.status).where(Approval.id == approval_id))
    grant_count = await db.scalar(
        select(func.count()).select_from(ActionGrant).where(ActionGrant.approval_id == approval_id)
    )
    return status, grant_count or 0


async def test_concurrent_double_click_same_decision_is_idempotent(client, db):
    for round_index in range(REPEAT_ROUNDS):
        decision = "approved" if round_index % 2 == 0 else "rejected"
        fixture = await _seed_approval(db, f"same-{round_index}")
        responses = await asyncio.gather(*[
            client.post(
                f"/api/v1/approvals/{fixture.approval.id}/approve",
                headers=_headers(fixture.owner_a),
                json={"decision": decision},
            )
            for _ in range(2)
        ])

        assert sorted(response.status_code for response in responses) == [200, 200], [
            response.text for response in responses
        ]
        status, grant_count = await _approval_status_and_grant_count(db, fixture.approval.id)
        assert status == decision
        assert grant_count == (1 if decision == "approved" else 0)


async def test_concurrent_opposing_owner_decisions_have_exactly_one_terminal(client, db):
    for round_index in range(REPEAT_ROUNDS):
        fixture = await _seed_approval(db, f"opposing-{round_index}")
        first_decision, second_decision = (
            ("approved", "rejected") if round_index % 2 == 0 else ("rejected", "approved")
        )
        responses = await asyncio.gather(
            client.post(
                f"/api/v1/approvals/{fixture.approval.id}/approve",
                headers=_headers(fixture.owner_a),
                json={"decision": first_decision},
            ),
            client.post(
                f"/api/v1/approvals/{fixture.approval.id}/approve",
                headers=_headers(fixture.owner_b),
                json={"decision": second_decision},
            ),
        )

        assert sorted(response.status_code for response in responses) == [200, 409], [
            response.text for response in responses
        ]
        status, grant_count = await _approval_status_and_grant_count(db, fixture.approval.id)
        assert status in ("approved", "rejected")
        assert grant_count == (1 if status == "approved" else 0)


async def _seed_grant(db, label: str, *, expires_at: datetime) -> SimpleNamespace:
    fixture = await _seed_approval(db, f"grant-{label}")
    grant = ActionGrant(
        id=str(uuid.uuid4()),
        approval_id=fixture.approval.id,
        room_id=fixture.room.id,
        granted_to_agent="Codex",
        scope=GRANT_SCOPE,
        params_hash=compute_params_hash(GRANT_PARAMS),
        expires_at=expires_at,
    )
    db.add(grant)
    await db.commit()
    fixture.grant = grant
    return fixture


async def _consume_grant_once(grant_id: str) -> str:
    async with db_session() as session:
        try:
            await verify_and_consume_grant(
                db=session,
                grant_id=grant_id,
                scope=GRANT_SCOPE,
                params=GRANT_PARAMS,
                agent_name="Codex",
            )
        except ValueError as exc:
            return str(exc)
        return "executed"


async def test_concurrent_grant_consumption_and_replay_trigger_at_most_one_execution(db):
    for round_index in range(REPEAT_ROUNDS):
        fixture = await _seed_grant(
            db,
            f"race-{round_index}",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        results = await asyncio.gather(*[
            _consume_grant_once(fixture.grant.id)
            for _ in range(6)
        ])

        assert results.count("executed") == 1, results
        assert all("already" in result for result in results if result != "executed"), results

        replay_results = await asyncio.gather(*[
            _consume_grant_once(fixture.grant.id)
            for _ in range(3)
        ])
        assert replay_results.count("executed") == 0, replay_results
        assert all("already" in result for result in replay_results), replay_results

        consumed_at = await db.scalar(
            select(ActionGrant.consumed_at).where(ActionGrant.id == fixture.grant.id)
        )
        assert consumed_at is not None


async def test_expired_grant_never_executes_even_under_concurrent_replay(db):
    fixture = await _seed_grant(
        db,
        "expired",
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=2),
    )
    results = await asyncio.gather(*[
        _consume_grant_once(fixture.grant.id)
        for _ in range(4)
    ])

    assert results.count("executed") == 0, results
    assert all("expired" in result for result in results), results
    consumed_at = await db.scalar(
        select(ActionGrant.consumed_at).where(ActionGrant.id == fixture.grant.id)
    )
    assert consumed_at is None


@contextmanager
def _frozen_invite_clock(monkeypatch, fixed: datetime):
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return fixed.replace(tzinfo=None)
            return fixed.astimezone(tz)

    monkeypatch.setattr(invites_api, "datetime", FrozenDateTime)
    monkeypatch.setattr(invites_redeem_api, "datetime", FrozenDateTime)
    yield


async def _seed_invite(
    db,
    label: str,
    *,
    expires_at: datetime,
    requires_approval: bool,
    max_uses: int = 1,
) -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    applicant = _user(f"{label}-applicant")
    db.add_all([owner, applicant])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w69c invite {label}",
        transport="xmtp",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    invite = RoomInvite(
        token=f"w69c-token-{label}-{uuid.uuid4().hex[:12]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=["calendar.read"],
        expires_at=expires_at,
        max_uses=max_uses,
        use_count=0,
        requires_approval=requires_approval,
        role="member",
    )
    db.add(invite)
    await db.commit()
    return SimpleNamespace(
        owner=owner,
        applicant=applicant,
        room=room,
        invite=invite,
    )


async def test_invite_exact_expiry_boundary_rejects_every_redemption_path(client, db, monkeypatch):
    for round_index in range(REPEAT_ROUNDS):
        fixed = datetime.now(timezone.utc) + timedelta(hours=1)

        approval_fixture = await _seed_invite(
            db,
            f"exact-accept-{round_index}",
            expires_at=fixed,
            requires_approval=True,
        )
        with _frozen_invite_clock(monkeypatch, fixed):
            accept_response = await client.post(
                f"/api/v1/invites/{approval_fixture.invite.token}/accept",
                headers=_headers(approval_fixture.applicant),
            )
        assert accept_response.status_code == 410, accept_response.text
        pending_count = await db.scalar(
            select(func.count()).select_from(RoomInviteRedemption).where(
                RoomInviteRedemption.token == approval_fixture.invite.token,
                RoomInviteRedemption.status == "pending",
            )
        )
        assert pending_count == 0

        open_fixture = await _seed_invite(
            db,
            f"exact-open-accept-{round_index}",
            expires_at=fixed,
            requires_approval=False,
        )
        with _frozen_invite_clock(monkeypatch, fixed):
            open_accept_response = await client.post(
                f"/api/v1/invites/{open_fixture.invite.token}/accept",
                headers=_headers(open_fixture.applicant),
            )
        assert open_accept_response.status_code == 410, open_accept_response.text
        open_use_count = await db.scalar(
            select(RoomInvite.use_count).where(RoomInvite.token == open_fixture.invite.token)
        )
        open_permission_count = await db.scalar(
            select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == open_fixture.room.id,
                RoomPermission.user_id == open_fixture.applicant.id,
            )
        )
        assert open_use_count == 0
        assert open_permission_count == 0

        direct_fixture = await _seed_invite(
            db,
            f"exact-direct-{round_index}",
            expires_at=fixed,
            requires_approval=False,
        )
        wallet = new_wallet()
        proof = await signed_proof(client, "invite-redeem", direct_fixture.invite.token, wallet)
        with _frozen_invite_clock(monkeypatch, fixed):
            redeem_response = await client.post(
                f"/api/v1/invites/{direct_fixture.invite.token}/redeem",
                json={"xmtp_address": wallet.address, **proof},
            )
        assert redeem_response.status_code == 410, redeem_response.text
        use_count = await db.scalar(
            select(RoomInvite.use_count).where(RoomInvite.token == direct_fixture.invite.token)
        )
        assert use_count == 0

        owner_fixture = await _seed_invite(
            db,
            f"exact-owner-{round_index}",
            expires_at=fixed,
            requires_approval=True,
        )
        redemption = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=owner_fixture.invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=owner_fixture.applicant.id,
            expires_at=fixed,
        )
        db.add(redemption)
        await db.commit()
        with _frozen_invite_clock(monkeypatch, fixed):
            approve_response = await client.post(
                f"/api/v1/rooms/{owner_fixture.room.id}/redemptions/{redemption.id}/approve",
                headers=_headers(owner_fixture.owner),
                json={},
            )
        assert approve_response.status_code == 410, approve_response.text
        final_status = await db.scalar(
            select(RoomInviteRedemption.status).where(RoomInviteRedemption.id == redemption.id)
        )
        assert final_status == "expired"
        owner_use_count = await db.scalar(
            select(RoomInvite.use_count).where(RoomInvite.token == owner_fixture.invite.token)
        )
        assert owner_use_count == 0


async def test_invite_capacity_race_has_exactly_one_winner_repeated(client, db):
    for round_index in range(REPEAT_ROUNDS):
        fixture = await _seed_invite(
            db,
            f"capacity-{round_index}",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            requires_approval=False,
            max_uses=1,
        )
        wallets = [new_wallet(), new_wallet()]
        proofs = [
            await signed_proof(client, "invite-redeem", fixture.invite.token, wallet)
            for wallet in wallets
        ]
        responses = await asyncio.gather(*[
            client.post(
                f"/api/v1/invites/{fixture.invite.token}/redeem",
                json={"xmtp_address": wallet.address, **proof},
            )
            for wallet, proof in zip(wallets, proofs)
        ])

        assert sorted(response.status_code for response in responses) == [200, 409], [
            response.text for response in responses
        ]
        use_count = await db.scalar(
            select(RoomInvite.use_count).where(RoomInvite.token == fixture.invite.token)
        )
        assert use_count == 1
        consumed_count = await db.scalar(
            select(func.count()).select_from(RoomInviteRedemption).where(
                RoomInviteRedemption.token == fixture.invite.token,
                RoomInviteRedemption.status == "consumed",
            )
        )
        assert consumed_count == 1
