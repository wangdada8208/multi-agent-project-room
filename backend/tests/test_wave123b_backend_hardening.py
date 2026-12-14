"""Wave 123B regression/property tests for room, invite, approval, and auth boundaries."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from _signing import new_wallet, signed_proof
from conftest import test_session as make_test_session
from properties.db_utils import reset_database

from app.auth import routes as auth_routes
from app.auth.google_oauth import GoogleIdentity
from app.config import Settings
from app.core import eip191
from app.core.security import create_access_token, decode_access_token
from app.helper.models import RevocationIntent
from app.models.oauth_account import UserOAuthAccount
from app.models.xmtp_auth_nonce import XmtpAuthNonce
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _seed_invite_fixture(db, label: str, *, requires_approval: bool = True) -> SimpleNamespace:
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w123-{label}-owner-{uuid.uuid4().hex[:8]}",
        display_name="wave123 owner",
        user_type="human",
    )
    applicant = User(
        id=str(uuid.uuid4()),
        username=f"w123-{label}-joiner-{uuid.uuid4().hex[:8]}",
        display_name="wave123 joiner",
        user_type="human",
    )
    db.add_all([owner, applicant])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave123 {label}",
        transport="xmtp",
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    now = datetime.now(timezone.utc)
    invite = RoomInvite(
        token=f"w123-token-{label}-{uuid.uuid4().hex[:12]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=[],
        expires_at=now + timedelta(hours=1),
        max_uses=2,
        use_count=0,
        requires_approval=requires_approval,
        role="member",
        created_at=now,
    )
    db.add(invite)
    await db.commit()
    return SimpleNamespace(
        owner=owner,
        owner_headers=_headers(owner),
        applicant=applicant,
        applicant_headers=_headers(applicant),
        room=room,
        invite=invite,
    )


@pytest.mark.asyncio
@given(flow=st.sampled_from(["accept", "redeem", "agent-register"]))
@hypothesis_settings(
    max_examples=3,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_pending_application_rechecks_invite_revocation_after_room_lock_property(client, db, flow):
    fixture = await _seed_invite_fixture(db, f"revoke-race-{flow}")
    wallet = new_wallet() if flow != "accept" else None
    if flow == "redeem":
        proof = await signed_proof(client, "invite-redeem", fixture.invite.token, wallet)
        start_request = lambda: client.post(
            f"/api/v1/invites/{fixture.invite.token}/redeem",
            headers=fixture.applicant_headers,
            json={"xmtp_address": wallet.address, **proof},
        )
    elif flow == "agent-register":
        proof = await signed_proof(client, "invite-agent-register", fixture.invite.token, wallet)
        start_request = lambda: client.post(
            f"/api/v1/invites/{fixture.invite.token}/agent-register",
            json={"xmtp_address": wallet.address, **proof},
        )
    else:
        start_request = lambda: client.post(
            f"/api/v1/invites/{fixture.invite.token}/accept",
            headers=fixture.applicant_headers,
        )

    lock_session = make_test_session()
    request_task = None
    try:
        await lock_session.begin()
        locked_room = await lock_session.get(Room, fixture.room.id, with_for_update=True)
        assert locked_room is not None
        locked_invite = await lock_session.get(RoomInvite, fixture.invite.token, with_for_update=True)
        assert locked_invite is not None
        locked_invite.revoked_at = datetime.now(timezone.utc)
        await lock_session.flush()

        request_task = asyncio.create_task(start_request())
        observed_wait = False
        for _ in range(150):
            if request_task.done():
                response = request_task.result()
                raise AssertionError(
                    "application completed before the room lifecycle lock: "
                    f"HTTP {response.status_code} {response.text}"
                )
            waiting = await lock_session.scalar(text("SELECT count(*) FROM pg_locks WHERE NOT granted"))
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError("application did not wait for the room lifecycle lock")

        await lock_session.commit()
        response = await asyncio.wait_for(request_task, 4)

        assert response.status_code == 410, response.text
        pending_count = await db.scalar(
            select(func.count()).select_from(RoomInviteRedemption).where(
                RoomInviteRedemption.token == fixture.invite.token
            )
        )
        assert pending_count == 0
    finally:
        if lock_session.in_transaction():
            await lock_session.rollback()
        await lock_session.close()
        if request_task is not None and not request_task.done():
            request_task.cancel()
            await asyncio.gather(request_task, return_exceptions=True)


@pytest.mark.asyncio
@given(action=st.sampled_from(["invite-redeem", "invite-agent-register", "bind-address"]))
@hypothesis_settings(
    max_examples=3,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_concurrent_nonce_issue_cannot_exceed_live_cap_property(client, db, action):
    await reset_database(db)
    fixture = await _seed_invite_fixture(db, f"nonce-cap-{action}")
    real_max_live = eip191.MAX_LIVE_NONCES_PER_ADDRESS
    real_scalar = AsyncSession.scalar
    count_gate = asyncio.Barrier(2)

    async def controlled_scalar(session, statement, *args, **kwargs):
        result = await real_scalar(session, statement, *args, **kwargs)
        compiled = str(statement).lower()
        if "count" in compiled and "xmtp_auth_nonces" in compiled:
            try:
                await asyncio.wait_for(count_gate.wait(), 0.25)
            except asyncio.TimeoutError:
                pass
        return result

    eip191.MAX_LIVE_NONCES_PER_ADDRESS = 1
    AsyncSession.scalar = controlled_scalar
    address = "0x" + "a" * 40
    resource = fixture.room.id if action == "bind-address" else fixture.invite.token
    payload = {"action": action, "resource": resource, "address": address}

    try:
        first, second = await asyncio.gather(
            client.post("/api/v1/invites/nonce", json=payload),
            client.post("/api/v1/invites/nonce", json=payload),
        )
    finally:
        AsyncSession.scalar = real_scalar
        eip191.MAX_LIVE_NONCES_PER_ADDRESS = real_max_live

    assert sorted([first.status_code, second.status_code]) == [201, 429], (first.text, second.text)
    live_count = await db.scalar(
        select(func.count()).select_from(XmtpAuthNonce).where(
            XmtpAuthNonce.action == action,
            XmtpAuthNonce.address == address,
            XmtpAuthNonce.consumed_at.is_(None),
        )
    )
    assert live_count == 1


async def _remove_and_confirm_member(client, db, fixture: SimpleNamespace) -> RevocationIntent:
    removed = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/members/{fixture.applicant.id}",
        headers=fixture.owner_headers,
    )
    assert removed.status_code == 200, removed.text
    member_revocation = next(
        row for row in removed.json()["revocations"] if row["target_type"] == "member"
    )
    confirmed = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/revocations/{member_revocation['id']}/confirm",
        headers=fixture.owner_headers,
        json={
            "confirmed_absent": True,
            "generation": member_revocation["generation"],
            "xmtp_group_id": member_revocation["xmtp_group_id"],
            "target_xmtp_address": member_revocation["target_xmtp_address"],
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    return await db.get(RevocationIntent, member_revocation["id"], populate_existing=True)


@pytest.mark.asyncio
@given(offset_seconds=st.integers(min_value=-2, max_value=2))
@hypothesis_settings(
    max_examples=5,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_requires_approval_invite_obeys_member_removal_cutoff_property(client, db, offset_seconds):
    fixture = await _seed_invite_fixture(db, f"cutoff-{offset_seconds}")
    db.add(RoomPermission(
        room_id=fixture.room.id,
        user_id=fixture.applicant.id,
        role="member",
        invited_by=fixture.owner.id,
    ))
    await db.commit()
    revocation = await _remove_and_confirm_member(client, db, fixture)
    assert revocation is not None

    fixture.invite.created_at = revocation.created_at + timedelta(seconds=offset_seconds)
    await db.commit()
    response = await client.post(
        f"/api/v1/invites/{fixture.invite.token}/accept",
        headers=fixture.applicant_headers,
    )

    if offset_seconds <= 0:
        assert response.status_code == 409, response.text
        assert (await db.scalar(
            select(func.count()).select_from(RoomInviteRedemption).where(
                RoomInviteRedemption.token == fixture.invite.token
            )
        )) == 0
    else:
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "pending"
        approved = await client.post(
            f"/api/v1/rooms/{fixture.room.id}/redemptions/{response.json()['redemption_id']}/approve",
            headers=fixture.owner_headers,
            json={},
        )
        assert approved.status_code == 200, approved.text
        assert (await db.scalar(
            select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.user_id == fixture.applicant.id,
            )
        )) == 1


@pytest.mark.asyncio
async def test_pending_application_from_before_removal_cannot_rejoin_after_confirmed_removal(client, db):
    fixture = await _seed_invite_fixture(db, "pending-before-removal")
    pending = await client.post(
        f"/api/v1/invites/{fixture.invite.token}/accept",
        headers=fixture.applicant_headers,
    )
    assert pending.status_code == 200, pending.text
    redemption_id = pending.json()["redemption_id"]

    db.add(RoomPermission(
        room_id=fixture.room.id,
        user_id=fixture.applicant.id,
        role="member",
        invited_by=fixture.owner.id,
    ))
    await db.commit()
    await _remove_and_confirm_member(client, db, fixture)

    approved = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/redemptions/{redemption_id}/approve",
        headers=fixture.owner_headers,
        json={},
    )

    assert approved.status_code == 409, approved.text
    assert (await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.user_id == fixture.applicant.id,
        )
    )) == 0
    status = await db.scalar(
        select(RoomInviteRedemption.status).where(RoomInviteRedemption.id == redemption_id)
    )
    assert status in {"pending", "denied"}


@pytest.mark.asyncio
@given(label=st.integers(min_value=0, max_value=20))
@hypothesis_settings(
    max_examples=2,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_concurrent_first_google_logins_converge_to_one_account_property(client, db, label):
    await reset_database(db)
    cfg = Settings(
        environment="test",
        auth_secret_key="wave123-test-secret-key-with-enough-entropy",
        google_client_id="wave123-google-client",
    )
    email = f"wave123.google{label}@example.com"
    identity = GoogleIdentity(
        sub=f"google-sub-{label}",
        email=email,
        normalized_email=email,
        name="Wave123 Google",
        picture=None,
    )

    async def verified_identity(credential, settings):
        return identity

    real_get_settings = auth_routes.get_settings
    real_verify = auth_routes.verify_google_id_token
    real_allocate = auth_routes._allocate_unique_username
    allocation_barrier = asyncio.Barrier(2)

    async def synchronized_allocate(session, seed):
        await allocation_barrier.wait()
        return await real_allocate(session, seed)

    auth_routes.get_settings = lambda: cfg
    auth_routes.verify_google_id_token = verified_identity
    auth_routes._allocate_unique_username = synchronized_allocate
    try:
        first, second = await asyncio.gather(
            client.post("/api/v1/auth/google", json={"credential": "first-credential"}),
            client.post("/api/v1/auth/google", json={"credential": "second-credential"}),
        )
    finally:
        auth_routes.get_settings = real_get_settings
        auth_routes.verify_google_id_token = real_verify
        auth_routes._allocate_unique_username = real_allocate

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["user"]["id"] == second.json()["user"]["id"]
    users = (await db.execute(select(User).where(User.normalized_email == email))).scalars().all()
    assert len(users) == 1
    links = (await db.execute(select(UserOAuthAccount).where(
        UserOAuthAccount.provider == "google",
        UserOAuthAccount.provider_subject == identity.sub,
    ))).scalars().all()
    assert len(links) == 1
    first_sid = decode_access_token(first.json()["access_token"])["sid"]
    second_sid = decode_access_token(second.json()["access_token"])["sid"]
    assert first_sid != second_sid
