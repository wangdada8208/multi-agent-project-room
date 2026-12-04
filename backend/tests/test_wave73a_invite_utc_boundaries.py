"""Wave 73A exact invite-expiry and workstream UTC parsing boundaries."""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from _signing import new_wallet, signed_proof
from conftest import engine as isolated_engine
from app.activity.workstream_models import AssistantWorkstream
from app.activity.workstream_projection import sort_workstreams
from app.api import invites as invites_api
from app.api import invites_agent as invites_agent_api
from app.api import invites_redeem as invites_redeem_api
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

requires_postgresql = pytest.mark.skipif(
    isolated_engine.dialect.name != "postgresql",
    reason="Wave 73A boundary races need real PostgreSQL conditional updates",
)


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w73a-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"w73a {label}",
        user_type="human",
    )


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
        name=f"w73a invite {label}",
        transport="xmtp",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    invite = RoomInvite(
        token=f"w73a-token-{label}-{uuid.uuid4().hex[:12]}",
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
    return SimpleNamespace(owner=owner, applicant=applicant, room=room, invite=invite)


@contextmanager
def _frozen_invite_clock(monkeypatch, fixed: datetime):
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return fixed.replace(tzinfo=None)
            return fixed.astimezone(tz)

    monkeypatch.setattr(invites_api, "datetime", FrozenDateTime)
    monkeypatch.setattr(invites_agent_api, "datetime", FrozenDateTime)
    monkeypatch.setattr(invites_redeem_api, "datetime", FrozenDateTime)
    yield


async def _redemption_counts(db, token: str) -> tuple[int, int]:
    pending = await db.scalar(
        select(func.count()).select_from(RoomInviteRedemption).where(
            RoomInviteRedemption.token == token,
            RoomInviteRedemption.status == "pending",
        )
    )
    consumed = await db.scalar(
        select(func.count()).select_from(RoomInviteRedemption).where(
            RoomInviteRedemption.token == token,
            RoomInviteRedemption.status == "consumed",
        )
    )
    return pending or 0, consumed or 0


async def _use_count(db, token: str) -> int:
    return await db.scalar(select(RoomInvite.use_count).where(RoomInvite.token == token)) or 0


async def _proof_for_entry(client, token: str, entry: str, wallet) -> dict:
    action = {
        "redeem": "invite-redeem",
        "agent-register": "invite-agent-register",
    }[entry]
    return await signed_proof(client, action, token, wallet)


async def _post_entry(client, fixture, entry: str, wallet, proof: dict | None):
    if entry == "accept":
        return await client.post(
            f"/api/v1/invites/{fixture.invite.token}/accept",
            headers=_headers(fixture.applicant),
        )
    assert proof is not None
    return await client.post(
        f"/api/v1/invites/{fixture.invite.token}/{entry}",
        json={"xmtp_address": wallet.address, **proof},
    )


@requires_postgresql
@pytest.mark.asyncio
@pytest.mark.parametrize("requires_approval", [False, True])
async def test_accept_implementation_itself_enforces_exact_expiry(client, db, monkeypatch, requires_approval):
    fixed = datetime.now(timezone.utc) + timedelta(hours=1)
    fixture = await _seed_invite(
        db,
        f"direct-{requires_approval}",
        expires_at=fixed,
        requires_approval=requires_approval,
    )

    with _frozen_invite_clock(monkeypatch, fixed):
        with pytest.raises(HTTPException) as excinfo:
            await invites_redeem_api.accept_room_invite(
                fixture.invite.token,
                db=db,
                current_user=fixture.applicant,
            )

    assert excinfo.value.status_code == 410
    assert await _use_count(db, fixture.invite.token) == 0
    assert await _redemption_counts(db, fixture.invite.token) == (0, 0)
    permission_count = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.user_id == fixture.applicant.id,
        )
    )
    assert permission_count == 0


@requires_postgresql
@pytest.mark.asyncio
@pytest.mark.parametrize("requires_approval", [False, True])
@pytest.mark.parametrize("entry", ["accept", "redeem", "agent-register"])
async def test_invite_exact_expiry_fail_closed_on_every_redemption_entry(
    client, db, monkeypatch, requires_approval, entry
):
    fixed = datetime.now(timezone.utc) + timedelta(hours=1)
    fixture = await _seed_invite(
        db,
        f"exact-{entry}-{requires_approval}",
        expires_at=fixed,
        requires_approval=requires_approval,
    )
    wallet = new_wallet()
    proof = None if entry == "accept" else await _proof_for_entry(client, fixture.invite.token, entry, wallet)

    with _frozen_invite_clock(monkeypatch, fixed):
        response = await _post_entry(client, fixture, entry, wallet, proof)

    assert response.status_code == 410, response.text
    assert response.json()["detail"] == "邀请链接已过期"
    assert await _use_count(db, fixture.invite.token) == 0
    assert await _redemption_counts(db, fixture.invite.token) == (0, 0)


@requires_postgresql
@pytest.mark.asyncio
@pytest.mark.parametrize("requires_approval", [False, True])
@pytest.mark.parametrize("entry", ["accept", "redeem", "agent-register"])
async def test_invite_one_microsecond_before_expiry_still_redeems(
    client, db, monkeypatch, requires_approval, entry
):
    fixed = datetime.now(timezone.utc) + timedelta(hours=1)
    fixture = await _seed_invite(
        db,
        f"before-{entry}-{requires_approval}",
        expires_at=fixed,
        requires_approval=requires_approval,
    )
    wallet = new_wallet()
    proof = None if entry == "accept" else await _proof_for_entry(client, fixture.invite.token, entry, wallet)

    with _frozen_invite_clock(monkeypatch, fixed - timedelta(microseconds=1)):
        response = await _post_entry(client, fixture, entry, wallet, proof)

    assert response.status_code == 200, response.text
    pending, consumed = await _redemption_counts(db, fixture.invite.token)
    if requires_approval:
        assert (pending, consumed) == (1, 0)
        assert await _use_count(db, fixture.invite.token) == 0
    else:
        assert (pending, consumed) == (0, 1)
        assert await _use_count(db, fixture.invite.token) == 1


@requires_postgresql
@pytest.mark.asyncio
@pytest.mark.parametrize("entry", ["accept", "redeem", "agent-register"])
async def test_existing_pending_redemption_exact_ttl_is_expired_on_every_entry(
    client, db, monkeypatch, entry
):
    fixed = datetime.now(timezone.utc) + timedelta(hours=1)
    fixture = await _seed_invite(
        db,
        f"pending-{entry}",
        expires_at=fixed + timedelta(hours=1),
        requires_approval=True,
    )
    wallet = new_wallet()
    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=fixture.invite.token,
        kind="human",
        status="pending",
        redeemer_user_id=fixture.applicant.id,
        redeemer_address=wallet.address.lower(),
        expires_at=fixed,
    )
    db.add(redemption)
    await db.commit()
    proof = None if entry == "accept" else await _proof_for_entry(client, fixture.invite.token, entry, wallet)

    with _frozen_invite_clock(monkeypatch, fixed):
        response = await _post_entry(client, fixture, entry, wallet, proof)

    assert response.status_code == 410, response.text
    assert response.json()["detail"] == "加入申请已过期"
    final_status = await db.scalar(
        select(RoomInviteRedemption.status).where(RoomInviteRedemption.id == redemption.id)
    )
    assert final_status == "expired"


@requires_postgresql
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "before_by, expected_status, expected_final",
    [
        (timedelta(0), 410, "expired"),
        (timedelta(microseconds=1), 200, "pending"),
    ],
)
async def test_human_prior_pending_ttl_boundary_before_binding_address(
    client, db, monkeypatch, before_by, expected_status, expected_final
):
    fixed = datetime.now(timezone.utc) + timedelta(hours=1)
    fixture = await _seed_invite(
        db,
        "human-prior-pending",
        expires_at=fixed + timedelta(hours=1),
        requires_approval=True,
    )
    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=fixture.invite.token,
        kind="human",
        status="pending",
        redeemer_user_id=fixture.applicant.id,
        expires_at=fixed,
    )
    db.add(redemption)
    await db.commit()
    wallet = new_wallet()
    proof = await signed_proof(client, "invite-redeem", fixture.invite.token, wallet)

    with _frozen_invite_clock(monkeypatch, fixed - before_by):
        response = await client.post(
            f"/api/v1/invites/{fixture.invite.token}/redeem",
            json={"xmtp_address": wallet.address, **proof},
            headers=_headers(fixture.applicant),
        )

    assert response.status_code == expected_status, response.text
    if expected_status == 410:
        assert response.json()["detail"] == "加入申请已过期"
    else:
        assert response.json()["status"] == "pending"
    final_status, bound_address = (await db.execute(
        select(RoomInviteRedemption.status, RoomInviteRedemption.redeemer_address).where(
            RoomInviteRedemption.id == redemption.id
        )
    )).one()
    assert final_status == expected_final
    assert bound_address == (wallet.address.lower() if expected_status == 200 else None)


@requires_postgresql
@pytest.mark.asyncio
async def test_redeem_expiry_boundary_is_fail_closed_under_postgresql_concurrency(client, db, monkeypatch):
    cases = [
        ("exact", timedelta(0), 410, 0),
        ("one-microsecond-before", timedelta(microseconds=1), 200, 3),
    ]
    for label, before_by, expected_status, expected_uses in cases:
        fixed = datetime.now(timezone.utc) + timedelta(hours=1)
        fixture = await _seed_invite(
            db,
            f"race-{label}",
            expires_at=fixed,
            requires_approval=False,
            max_uses=3,
        )
        wallets = [new_wallet() for _ in range(3)]
        proofs = [
            await signed_proof(client, "invite-redeem", fixture.invite.token, wallet)
            for wallet in wallets
        ]

        with _frozen_invite_clock(monkeypatch, fixed - before_by):
            responses = await asyncio.gather(*[
                client.post(
                    f"/api/v1/invites/{fixture.invite.token}/redeem",
                    json={"xmtp_address": wallet.address, **proof},
                )
                for wallet, proof in zip(wallets, proofs)
            ])

        assert [response.status_code for response in responses] == [expected_status] * 3, [
            response.text for response in responses
        ]
        assert await _use_count(db, fixture.invite.token) == expected_uses
        _pending, consumed = await _redemption_counts(db, fixture.invite.token)
        assert consumed == expected_uses


def _workstream_view(seat_id: str, updated_at: str) -> AssistantWorkstream:
    return AssistantWorkstream(
        seat_id=seat_id,
        seat_name=seat_id,
        work_state="working",
        phase_code=None,
        current_action=None,
        next_step=None,
        updated_at=updated_at,
        collapsed_heartbeats=0,
    )


@contextmanager
def _local_timezone(name: str):
    previous = os.environ.get("TZ")
    os.environ["TZ"] = name
    time.tzset()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = previous
        time.tzset()


def test_sort_workstreams_iso_offsets_and_naive_input_use_utc():
    views = [
        _workstream_view("zulu", "2026-01-01T00:00:01Z"),
        _workstream_view("plus-eight", "2026-01-01T08:00:02+08:00"),
        _workstream_view("utc", "2026-01-01T00:00:03+00:00"),
        _workstream_view("naive", "2026-01-01T00:00:04"),
    ]

    with _local_timezone("Asia/Shanghai"):
        ordered = sort_workstreams(views)

    assert [view.seat_id for view in ordered] == ["naive", "utc", "plus-eight", "zulu"]


def test_sort_workstreams_rejects_invalid_iso_input():
    with pytest.raises(ValueError):
        sort_workstreams([_workstream_view("invalid", "not-a-time")])
