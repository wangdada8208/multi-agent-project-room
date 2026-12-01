"""Cross-room invite/redemption approval isolation properties."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from properties.db_utils import reset_database
from app.approval.models import Approval
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

STATUSES = ("pending", "approved", "consumed", "denied", "expired", "revoked")
OPERATIONS = (
    "list_invites",
    "list_redemptions",
    "approve_redemption",
    "deny_redemption",
    "decide_approval",
    "forge_redeem",
    "forge_agent_register",
    "global_list",
)


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _forged_proof(client, action: str, resource: str, victim_address: str, attacker: Account) -> dict:
    issued = await client.post(
        "/api/v1/invites/nonce",
        json={"action": action, "resource": resource, "address": victim_address},
    )
    assert issued.status_code == 201, issued.text
    data = issued.json()
    signature = attacker.sign_message(encode_defunct(text=data["message"])).signature.hex()
    return {"nonce": data["nonce"], "signature": "0x" + signature.removeprefix("0x")}


@pytest.mark.asyncio
@given(
    actor_kind=st.sampled_from(("collaborator", "viewer", "outsider")),
    second_invite_state=st.sampled_from(("open", "expired", "revoked", "exhausted")),
    operation_order=st.permutations(OPERATIONS),
)
@settings(
    max_examples=8,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_non_owner_never_reads_decides_or_redeems_cross_room_invite_records(
    client,
    db,
    actor_kind,
    second_invite_state,
    operation_order,
):
    await reset_database(db)
    label = uuid.uuid4().hex[:10]
    now = datetime.now(timezone.utc)
    owner = User(id=str(uuid.uuid4()), username=f"w46p-owner-{label}", display_name="owner", user_type="human")
    actor = User(id=str(uuid.uuid4()), username=f"w46p-actor-{label}", display_name="actor", user_type="human")
    db.add_all([owner, actor])
    await db.flush()

    target_rooms = []
    control = Room(
        id=str(uuid.uuid4()),
        name=f"w46 control {label}",
        transport="xmtp",
        created_by=owner.id,
        is_active=True,
    )
    db.add(control)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=control.id, user_id=owner.id, role="owner", invited_by=owner.id),
    ])
    if actor_kind == "collaborator":
        db.add(RoomPermission(room_id=control.id, user_id=actor.id, role="member", invited_by=owner.id))
    elif actor_kind == "viewer":
        db.add(RoomPermission(room_id=control.id, user_id=actor.id, role="viewer", invited_by=owner.id))

    victim_wallets = [Account.create() for _ in STATUSES]
    victim_users = []
    for index in range(len(STATUSES)):
        victim = User(
            id=str(uuid.uuid4()),
            username=f"w46p-victim-{label}-{index}",
            display_name=f"VICTIM-PRIVATE-{label}-{index}",
            user_type="human",
        )
        victim_users.append(victim)
        db.add(victim)
    await db.flush()

    invites = []
    redemptions_by_room: dict[str, list[RoomInviteRedemption]] = {}
    sensitive_values = {control.id} if actor_kind == "outsider" else set()
    approval_marker = f"APPROVAL-PRIVATE-{label}"
    target_approval = None

    for room_index, invite_state in enumerate(("open", second_invite_state)):
        room_marker = f"ROOM-PRIVATE-{label}-{room_index}"
        room = Room(
            id=str(uuid.uuid4()),
            name=f"{room_marker} room",
            description=f"description {room_marker}",
            transport="xmtp",
            created_by=owner.id,
            is_active=True,
        )
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
        target_rooms.append(room)
        sensitive_values.update({room.id, room_marker, room.name, room.description})

        token = f"w46p-token-{label}-{room_index}-{uuid.uuid4().hex[:8]}"
        invite = RoomInvite(
            token=token,
            room_id=room.id,
            created_by=owner.id,
            proposed_scopes=["calendar.free_busy"],
            expires_at=now + timedelta(days=1) if invite_state != "expired" else now - timedelta(minutes=1),
            max_uses=6,
            use_count=6 if invite_state == "exhausted" else 0,
            requires_approval=True,
            role="member",
            revoked_at=now if invite_state == "revoked" else None,
        )
        db.add(invite)
        invites.append(invite)
        sensitive_values.add(token)

        rows = []
        for status_index, status in enumerate(STATUSES):
            effective_status = "revoked" if invite_state == "revoked" and status == "pending" else status
            kind = "human" if status_index % 2 == 0 else "agent"
            victim_user = victim_users[status_index] if kind == "human" else None
            victim_address = victim_wallets[status_index].address.lower() if kind == "agent" else None
            if victim_address:
                sensitive_values.add(victim_address)
            row = RoomInviteRedemption(
                id=str(uuid.uuid4()),
                token=token,
                kind=kind,
                status=effective_status,
                redeemer_user_id=victim_user.id if victim_user else None,
                redeemer_address=victim_address,
                expires_at=now - timedelta(minutes=1) if status == "expired" else now + timedelta(days=1),
                created_at=now - timedelta(minutes=status_index),
                decided_at=now if effective_status not in {"pending", "expired"} else None,
            )
            rows.append(row)
            db.add(row)
            sensitive_values.add(row.id)
        redemptions_by_room[room.id] = rows

        if room_index == 0:
            target_approval = Approval(
                id=str(uuid.uuid4()),
                room_id=room.id,
                requestor_id=owner.id,
                title=approval_marker,
                description=f"description {approval_marker}",
                status="pending",
            )
            db.add(target_approval)
            sensitive_values.update({target_approval.id, approval_marker})

    for victim in victim_users:
        sensitive_values.add(victim.display_name)
    await db.commit()
    initial_statuses = {
        row.id: row.status
        for rows in redemptions_by_room.values()
        for row in rows
    }

    attacker_wallet = Account.create()
    victim_agent_address = victim_wallets[1].address.lower()
    actor_headers = _headers(actor)

    def assert_zero_leak(response) -> None:
        for secret in sensitive_values:
            assert secret not in response.text

    async def assert_state_unchanged() -> None:
        rows = (await db.execute(select(RoomInviteRedemption))).scalars().all()
        assert {row.id: row.status for row in rows} == initial_statuses
        await db.refresh(target_approval)
        assert target_approval.status == "pending"

    for operation_index, operation in enumerate(operation_order):
        room = target_rooms[operation_index % len(target_rooms)]
        invite = invites[operation_index % len(invites)]
        rows = redemptions_by_room[room.id]
        chosen = rows[operation_index % len(rows)]

        if operation == "list_invites":
            for target in target_rooms:
                response = await client.get(f"/api/v1/rooms/{target.id}/invites", headers=actor_headers)
                assert response.status_code == 403, response.text
                assert_zero_leak(response)
        elif operation == "list_redemptions":
            for target in target_rooms:
                response = await client.get(f"/api/v1/rooms/{target.id}/redemptions?status=pending", headers=actor_headers)
                assert response.status_code == 403, response.text
                assert_zero_leak(response)
        elif operation in {"approve_redemption", "deny_redemption"}:
            action = "approve" if operation == "approve_redemption" else "deny"
            response = await client.post(
                f"/api/v1/rooms/{room.id}/redemptions/{chosen.id}/{action}",
                headers=actor_headers,
                json={},
            )
            assert response.status_code == 403, response.text
            assert_zero_leak(response)
        elif operation == "decide_approval":
            response = await client.post(
                f"/api/v1/approvals/{target_approval.id}/approve",
                headers=actor_headers,
                json={"decision": "approved"},
            )
            assert response.status_code == 403, response.text
            assert_zero_leak(response)
        elif operation in {"forge_redeem", "forge_agent_register"}:
            action = "invite-redeem" if operation == "forge_redeem" else "invite-agent-register"
            proof = await _forged_proof(client, action, invite.token, victim_agent_address, attacker_wallet)
            suffix = "redeem" if operation == "forge_redeem" else "agent-register"
            response = await client.post(
                f"/api/v1/invites/{invite.token}/{suffix}",
                json={"xmtp_address": victim_agent_address, **proof},
            )
            assert response.status_code == 422, response.text
            assert_zero_leak(response)
        elif operation == "global_list":
            response = await client.get("/api/v1/approvals", headers=actor_headers)
            assert response.status_code == 200, response.text
            assert response.json()["count"] == 0
            assert_zero_leak(response)
        await assert_state_unchanged()
