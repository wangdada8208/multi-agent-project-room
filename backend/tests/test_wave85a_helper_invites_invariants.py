"""Wave 85A helper, invite, and approval boundary invariants on real PostgreSQL."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import func, select, text

from _signing import new_wallet, signed_proof
from conftest import engine as test_engine

from app.api import invites as invites_api
from app.api import invites_agent as invites_agent_api
from app.approval.models import ActionGrant, Approval
from app.core.security import create_access_token
from app.helper.models import AgentSeat, HelperDevice
from app.helper.service_common import HELPER_TOKEN_PREFIX, _mint
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 85A concurrency gates require real PostgreSQL",
    ),
]


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _helper_headers(helper) -> dict[str, str]:
    return {"Authorization": f"Bearer {helper.token}"}


def _user(label: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w85a-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"w85a {label}",
        user_type="human",
    )


async def _seed_room(db, label: str) -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w85a room {label}",
        transport="hub",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return SimpleNamespace(owner=owner, room=room)


async def _seed_helper(db, owner: User, label: str) -> SimpleNamespace:
    helper_id = str(uuid.uuid4())
    token, token_hash, token_salt = _mint(HELPER_TOKEN_PREFIX, helper_id)
    helper = HelperDevice(
        id=helper_id,
        owner_user_id=owner.id,
        device_name=f"w85a {label}",
        platform="linux",
        token_hash=token_hash,
        token_salt=token_salt,
        last_seen_at=datetime.now(timezone.utc),
    )
    db.add(helper)
    await db.commit()
    return SimpleNamespace(id=helper_id, token=token, row=helper)


def _seat_payload(room_id: str, address: str, *, agent_key: str = "codex") -> dict:
    return {
        "via": "local",
        "room_id": room_id,
        "agent_key": agent_key,
        "kind": "codex",
        "display_name": "Wave85A Codex",
        "xmtp_address": address,
    }


async def test_parallel_retirement_of_shared_agent_seats_releases_room_membership(client, db):
    """Two helpers can share one agent account; parallel seat removal must not strand its membership."""
    for round_index in range(10):
        fixture = await _seed_room(db, f"retire-{round_index}")
        helpers = [
            await _seed_helper(db, fixture.owner, f"retire-{round_index}-{index}")
            for index in range(2)
        ]
        grants = []
        for index, helper in enumerate(helpers):
            response = await client.post(
                "/api/v1/helpers/me/seats",
                headers=_helper_headers(helper),
                json=_seat_payload(
                    fixture.room.id,
                    "0x" + ("a" if index == 0 else "b") * 40,
                ),
            )
            assert response.status_code == 201, response.text
            grants.append(response.json())
        assert grants[0]["agent_user_id"] == grants[1]["agent_user_id"]
        agent_user_id = grants[0]["agent_user_id"]

        first, second = await asyncio.gather(
            client.delete(
                f"/api/v1/helpers/me/seats/{grants[0]['seat_id']}",
                headers=_helper_headers(helpers[0]),
            ),
            client.delete(
                f"/api/v1/helpers/me/seats/{grants[1]['seat_id']}",
                headers=_helper_headers(helpers[1]),
            ),
        )
        assert first.status_code == 204, first.text
        assert second.status_code == 204, second.text

        remaining_permission = await db.scalar(
            select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.user_id == agent_user_id,
            )
        )
        assert remaining_permission == 0, (
            f"round {round_index}: concurrent seat removal stranded the agent RoomPermission"
        )


async def _wait_for_redemption_lock_waiters(db, count: int) -> None:
    for _ in range(150):
        waiting = await db.scalar(text(
            "select count(*) from pg_locks where not granted"
        ))
        if (waiting or 0) >= count:
            return
        await asyncio.sleep(0.02)
    raise AssertionError(f"expected {count} redemption lock waiters, got {waiting}")


async def _seed_invites(db, label: str, count: int) -> SimpleNamespace:
    fixture = await _seed_room(db, label)
    invites = []
    for index in range(count):
        invite = RoomInvite(
            token=f"w85a-invite-{label}-{index}-{uuid.uuid4().hex[:10]}",
            room_id=fixture.room.id,
            created_by=fixture.owner.id,
            proposed_scopes=["calendar.read"],
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            max_uses=1,
            use_count=0,
            requires_approval=False,
            role="member",
        )
        db.add(invite)
        invites.append(invite)
    await db.commit()
    fixture.invites = invites
    return fixture


async def test_parallel_cross_invite_registration_reuses_one_cloud_agent_seat(client, db):
    """Concurrent first registration of one wallet through sibling invites must not 500 or duplicate the seat."""
    fixture = await _seed_invites(db, "cross-invite", 6)
    wallet = new_wallet()
    proofs = [
        await signed_proof(client, "invite-agent-register", invite.token, wallet)
        for invite in fixture.invites
    ]
    responses = await asyncio.gather(*(
        client.post(
            f"/api/v1/invites/{invite.token}/agent-register",
            json={"xmtp_address": wallet.address, **proof},
        )
        for invite, proof in zip(fixture.invites, proofs)
    ))

    assert [response.status_code for response in responses] == [200] * len(responses), [
        response.text for response in responses
    ]
    seats = (await db.execute(
        select(AgentSeat).where(
            AgentSeat.room_id == fixture.room.id,
            AgentSeat.helper_id.is_(None),
        )
    )).scalars().all()
    assert len(seats) == 1
    assert {response.json()["seat_id"] for response in responses} == {seats[0].id}


async def test_revoked_helper_heartbeat_discloses_revocation_without_room_metadata(client, db):
    """A revoked device may learn revoked=true, but it must receive no fresh room metadata."""
    fixture = await _seed_room(db, "revoked-heartbeat")
    helper = await _seed_helper(db, fixture.owner, "revoked-heartbeat")
    created = await client.post(
        "/api/v1/helpers/me/seats",
        headers=_helper_headers(helper),
        json=_seat_payload(fixture.room.id, "0x" + "d" * 40),
    )
    assert created.status_code == 201, created.text
    seat_id = created.json()["seat_id"]
    revoked = await client.delete(
        f"/api/v1/helpers/{helper.id}",
        headers=_headers(fixture.owner),
    )
    assert revoked.status_code == 204, revoked.text

    strict_responses = await asyncio.gather(
        client.get("/api/v1/helpers/me/rooms", headers=_helper_headers(helper)),
        client.get(f"/api/v1/helpers/me/seats/{seat_id}", headers=_helper_headers(helper)),
        client.post(f"/api/v1/helpers/me/seats/{seat_id}/token", headers=_helper_headers(helper)),
    )
    assert [response.status_code for response in strict_responses] == [401, 401, 401]

    heartbeat = await client.post(
        "/api/v1/helpers/me/heartbeat",
        headers=_helper_headers(helper),
        json={"agents": [], "seats": [{"seat_id": seat_id, "status": "running"}]},
    )
    assert heartbeat.status_code == 200, heartbeat.text
    body = heartbeat.json()
    assert body["revoked"] is True
    assert seat_id in body["seats_to_stop"]
    assert body["seats_to_pause"] == []
    assert body["rooms"] == [], "revoked helper received fresh room metadata"
    assert fixture.room.id not in str(body["rooms"])


async def test_pairing_code_and_join_ticket_each_have_exactly_one_concurrent_winner(client, db, caplog):
    """Single-use helper secrets must lose safely under concurrent replay without echoing themselves."""
    fixture = await _seed_room(db, "single-use")
    issued = await client.post("/api/v1/helpers/pairing-codes", headers=_headers(fixture.owner))
    assert issued.status_code == 201, issued.text
    pairing_code = issued.json()["code"]
    pair_responses = await asyncio.gather(*(
        client.post(
            "/api/v1/helpers/pair",
            json={"code": pairing_code, "device_name": f"w85a-{index}", "platform": "linux"},
        )
        for index in range(8)
    ))
    assert sorted(response.status_code for response in pair_responses).count(200) == 1, [
        response.text for response in pair_responses
    ]
    assert all(response.status_code in {200, 409, 429} for response in pair_responses)
    assert all(pairing_code not in response.text for response in pair_responses if response.status_code != 200)
    paired_devices = (await db.execute(
        select(HelperDevice).where(HelperDevice.owner_user_id == fixture.owner.id)
    )).scalars().all()
    assert len(paired_devices) == 1

    helper_token = next(response.json()["helper_token"] for response in pair_responses if response.status_code == 200)
    ticket_response = await client.post(
        f"/api/v1/helpers/{paired_devices[0].id}/join-tickets",
        headers=_headers(fixture.owner),
        json={
            "room_id": fixture.room.id,
            "agent_key": "codex",
            "owner_xmtp_address": "0x" + "1" * 40,
        },
    )
    assert ticket_response.status_code == 201, ticket_response.text
    ticket = ticket_response.json()["ticket"]
    helper_headers = {"Authorization": f"Bearer {helper_token}"}
    seat_responses = await asyncio.gather(*(
        client.post(
            "/api/v1/helpers/me/seats",
            headers=helper_headers,
            json={
                "via": "ticket",
                "ticket": ticket,
                "agent_key": "codex",
                "kind": "codex",
                "display_name": "Wave85A Codex",
                "xmtp_address": "0x" + f"{index:x}" * 40,
            },
        )
        for index in range(1, 7)
    ))
    assert [response.status_code for response in seat_responses].count(201) == 1, [
        response.text for response in seat_responses
    ]
    assert all(response.status_code in {201, 409} for response in seat_responses)
    assert all(ticket not in response.text for response in seat_responses if response.status_code != 201)
    seats = (await db.execute(select(AgentSeat).where(AgentSeat.room_id == fixture.room.id))).scalars().all()
    assert len(seats) == 1
    assert pairing_code not in caplog.text
    assert ticket not in caplog.text
    assert helper_token not in caplog.text


async def test_concurrent_idempotent_local_seat_creation_keeps_one_row(client, db):
    """Exact replay of a local seat creation is idempotent rather than a uniqueness 500."""
    fixture = await _seed_room(db, "seat-replay")
    helper = await _seed_helper(db, fixture.owner, "seat-replay")
    payload = _seat_payload(fixture.room.id, "0x" + "e" * 40)
    responses = await asyncio.gather(*(
        client.post("/api/v1/helpers/me/seats", headers=_helper_headers(helper), json=payload)
        for _ in range(8)
    ))
    assert [response.status_code for response in responses] == [201] * 8, [
        response.text for response in responses
    ]
    assert len({response.json()["seat_id"] for response in responses}) == 1
    seat_count = await db.scalar(select(func.count()).select_from(AgentSeat).where(
        AgentSeat.room_id == fixture.room.id,
        AgentSeat.helper_id == helper.id,
    ))
    assert seat_count == 1


async def _seed_approval_conflict(db, label: str, *, transport: str = "hub") -> SimpleNamespace:
    fixture = await _seed_room(db, label)
    fixture.room.transport = transport
    requestor = _user(f"{label}-requestor")
    db.add(requestor)
    await db.flush()
    db.add(RoomPermission(room_id=fixture.room.id, user_id=requestor.id, role="member", invited_by=fixture.owner.id))
    approval = Approval(
        id=str(uuid.uuid4()),
        room_id=fixture.room.id,
        requestor_id=requestor.id,
        title=f"w85a approval {label}",
        description="secret approval body",
        status="pending",
        approval_meta={"scope": "calendar.read", "params": {"day": "Wed"}, "agent_name": "Codex"},
    )
    db.add(approval)
    await db.commit()
    fixture.requestor = requestor
    fixture.approval = approval
    return fixture


async def test_concurrent_opposing_approval_decisions_have_one_terminal_and_one_grant_bound(client, db):
    """Approval double-decision races must leave exactly one terminal state and at most one grant."""
    for round_index in range(6):
        fixture = await _seed_approval_conflict(db, f"approval-{round_index}")
        approval_id = fixture.approval.id
        approve = client.post(
            f"/api/v1/approvals/{approval_id}/approve",
            headers=_headers(fixture.owner),
            json={"decision": "approved"},
        )
        reject = client.post(
            f"/api/v1/approvals/{approval_id}/approve",
            headers=_headers(fixture.owner),
            json={"decision": "rejected"},
        )
        first, second = await asyncio.gather(approve, reject)
        assert sorted([first.status_code, second.status_code]) == [200, 409], [first.text, second.text]
        db.expire_all()
        stored = await db.get(Approval, approval_id)
        assert stored.status in {"approved", "rejected"}
        grant_count = await db.scalar(
            select(func.count()).select_from(ActionGrant).where(ActionGrant.approval_id == approval_id)
        )
        assert grant_count == (1 if stored.status == "approved" else 0)


async def test_xmtp_approval_routes_fail_closed_before_mutating_or_disclosing_body(client, db):
    """XMTP-room approvals cannot be created or decided through Hub REST, even for a directly seeded row."""
    fixture = await _seed_approval_conflict(db, "xmtp-approval", transport="xmtp")
    approval_id = fixture.approval.id
    secret_title = fixture.approval.title
    created = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/approvals",
        headers=_headers(fixture.requestor),
        json={"title": secret_title, "description": "do not expose", "risk_level": "low"},
    )
    decided = await client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=_headers(fixture.owner),
        json={"decision": "approved"},
    )
    assert created.status_code == 409, created.text
    assert decided.status_code == 409, decided.text
    assert created.json()["detail"] == "body_not_on_hub"
    assert decided.json()["detail"] == "body_not_on_hub"
    assert secret_title not in created.text + decided.text
    db.expire_all()
    stored = await db.get(Approval, approval_id)
    assert stored.status == "pending"
    assert stored.decided_by is None


_SECRET_ALPHABET = st.characters(min_codepoint=32, max_codepoint=126)


@pytest.mark.asyncio
@given(
    prefix=st.sampled_from(["", "mpc_", "mjt_", "mhp_", "mcp_"]),
    suffix=st.text(alphabet=_SECRET_ALPHABET, min_size=0, max_size=90),
)
@settings(
    max_examples=24,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_helper_secret_fuzz_inputs_fail_closed_without_echo_or_500(client, prefix, suffix):
    """Malformed and adversarial helper secrets must never be reflected or turn into server errors."""
    secret = prefix + suffix
    pair = await client.post(
        "/api/v1/helpers/pair",
        json={"code": secret, "device_name": "w85a fuzz", "platform": "linux"},
    )
    heartbeat = await client.post(
        "/api/v1/helpers/me/heartbeat",
        headers={"Authorization": f"Bearer {secret}"},
        json={"agents": [], "seats": []},
    )
    assert pair.status_code in {401, 409, 422, 429}, pair.text
    assert heartbeat.status_code in {401, 422}, heartbeat.text
    if len(secret) >= 8:
        assert secret not in pair.text
        assert secret not in heartbeat.text


async def test_expired_registration_poll_cannot_overwrite_a_concurrent_owner_approval(client, db, monkeypatch):
    """A stale pending-row read must not turn an already approved redemption back into expired."""
    started = datetime.now(timezone.utc)

    class ControlledDateTime(datetime):
        current = started

        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return cls.current.replace(tzinfo=None)
            return cls.current.astimezone(tz)

    monkeypatch.setattr(invites_api, "datetime", ControlledDateTime)
    monkeypatch.setattr(invites_agent_api, "datetime", ControlledDateTime)

    for round_index in range(4):
        ControlledDateTime.current = started
        fixture = await _seed_invites(db, f"expiry-race-{round_index}", 1)
        invite = fixture.invites[0]
        invite.requires_approval = True
        await db.commit()
        invite_token = invite.token
        wallet = new_wallet()
        proof = await signed_proof(client, "invite-agent-register", invite_token, wallet)
        created = await client.post(
            f"/api/v1/invites/{invite_token}/agent-register",
            json={"xmtp_address": wallet.address, **proof},
        )
        assert created.status_code == 200, created.text
        assert created.json()["status"] == "pending"
        redemption_id = created.json()["redemption_id"]

        redemption = await db.get(RoomInviteRedemption, redemption_id)
        redemption.expires_at = started + timedelta(hours=1)
        await db.commit()

        await db.execute(
            select(RoomInviteRedemption.id)
            .where(RoomInviteRedemption.id == redemption_id)
            .with_for_update()
        )
        approve_task = asyncio.create_task(client.post(
            f"/api/v1/rooms/{fixture.room.id}/redemptions/{redemption_id}/approve",
            headers=_headers(fixture.owner),
            json={},
        ))
        await _wait_for_redemption_lock_waiters(db, 1)
        ControlledDateTime.current = started + timedelta(hours=2)
        poll_proof = await signed_proof(client, "invite-agent-register", invite_token, wallet)
        poll_task = asyncio.create_task(client.get(
            f"/api/v1/invites/{invite_token}/agent-register",
            params={"address": wallet.address, **poll_proof},
        ))
        await _wait_for_redemption_lock_waiters(db, 2)
        await db.rollback()
        approved, polled = await asyncio.gather(approve_task, poll_task)

        assert approved.status_code == 200, approved.text
        assert polled.status_code == 200, polled.text
        db.expire_all()
        final_status = await db.scalar(
            select(RoomInviteRedemption.status).where(RoomInviteRedemption.id == redemption_id)
        )
        assert final_status in {"approved", "consumed"}, (
            f"round {round_index}: expiry overwrote owner approval; final={final_status}"
        )


async def test_removed_seat_renewal_and_cross_room_peer_access_fail_closed(client, db):
    """A removed seat cannot mint another agent token or use its old token across room boundaries."""
    fixture = await _seed_room(db, "seat-isolation-a")
    other_room = Room(
        id=str(uuid.uuid4()),
        name="w85a room seat-isolation-b",
        transport="hub",
        created_by=fixture.owner.id,
    )
    db.add(other_room)
    await db.flush()
    db.add(RoomPermission(
        room_id=other_room.id,
        user_id=fixture.owner.id,
        role="owner",
        invited_by=fixture.owner.id,
    ))
    await db.commit()
    helper = await _seed_helper(db, fixture.owner, "seat-isolation")
    created = await client.post(
        "/api/v1/helpers/me/seats",
        headers=_helper_headers(helper),
        json=_seat_payload(fixture.room.id, "0x" + "f" * 40),
    )
    assert created.status_code == 201, created.text
    grant = created.json()
    seat_id = grant["seat_id"]
    agent_headers = {"Authorization": f"Bearer {grant['agent_token']}"}

    cross_room_before = await client.get(f"/api/v1/rooms/{other_room.id}/seat-peers", headers=agent_headers)
    assert cross_room_before.status_code == 403, cross_room_before.text
    removed = await client.delete(f"/api/v1/helpers/me/seats/{seat_id}", headers=_helper_headers(helper))
    assert removed.status_code == 204, removed.text

    helper_renewal, agent_renewal, own_room_peers, cross_room_after = await asyncio.gather(
        client.post(f"/api/v1/helpers/me/seats/{seat_id}/token", headers=_helper_headers(helper)),
        client.post(f"/api/v1/agent-seats/{seat_id}/token", headers=agent_headers),
        client.get(f"/api/v1/rooms/{fixture.room.id}/seat-peers", headers=agent_headers),
        client.get(f"/api/v1/rooms/{other_room.id}/seat-peers", headers=agent_headers),
    )
    assert helper_renewal.status_code == 409, helper_renewal.text
    assert agent_renewal.status_code == 409, agent_renewal.text
    assert own_room_peers.status_code == 403, own_room_peers.text
    assert cross_room_after.status_code == 403, cross_room_after.text
    status = await client.get(f"/api/v1/agent-seats/{seat_id}", headers=agent_headers)
    assert status.status_code == 200, status.text
    assert status.json()["removed_at"] is not None
