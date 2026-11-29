"""Stateful invite/redemption properties driven through the real API.

Historical source: c574de6 (m1/WP6 capacity, approval, scope subset and
owner-only lifecycle fixes).  The oracle models the invitation state machine;
the database is then checked for the capacity and audit invariants.
"""

from __future__ import annotations

import uuid

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from properties.db_utils import reset_database
from _signing import agent_register_signed, new_wallet
from app.core.security import create_access_token
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.user import User

_VALID_SCOPE = st.from_regex(r"[a-z][a-z0-9_.]{0,18}", fullmatch=True)
_CAPACITY_STATUSES = {"approved", "consumed"}
_ALL_STATUSES = {"pending", "approved", "consumed", "denied", "revoked", "expired"}


async def _create_room(client, headers):
    created = await client.post(
        "/api/v1/rooms",
        headers=headers,
        json={"name": f"pbt invite room {uuid.uuid4().hex[:8]}"},
    )
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]
    bound = await client.post(
        f"/api/v1/rooms/{room_id}/xmtp-binding",
        headers=headers,
        json={"xmtp_group_id": f"pbt-group-{uuid.uuid4().hex[:8]}"},
    )
    assert bound.status_code == 200, bound.text
    return room_id


async def _register_outsider(db):
    username = f"pbt-outsider-{uuid.uuid4().hex[:12]}"
    user = User(username=username, display_name=username, user_type="human")
    db.add(user)
    await db.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, user.user_type)}"}


async def _assert_invite_invariants(db, token, max_uses, proposed_scopes):
    db.expire_all()
    invite = await db.get(RoomInvite, token)
    assert invite is not None
    assert 0 <= (invite.use_count or 0) <= max_uses
    rows = (await db.execute(
        select(RoomInviteRedemption).where(RoomInviteRedemption.token == token)
    )).scalars().all()
    assert all(row.status in _ALL_STATUSES for row in rows)
    capacity_rows = [row for row in rows if row.status in _CAPACITY_STATUSES]
    assert len(capacity_rows) == (invite.use_count or 0)
    assert all(not row.approved_scopes or set(row.approved_scopes) <= set(proposed_scopes) for row in rows)
    assert all(not row.approved_scopes or len(row.approved_scopes) == len(set(row.approved_scopes)) for row in rows)


@pytest.mark.asyncio
@given(
    data=st.data(),
    max_uses=st.integers(min_value=1, max_value=4),
    requires_approval=st.booleans(),
    proposed_scopes=st.lists(_VALID_SCOPE, min_size=1, max_size=4, unique=True),
)
@settings(
    max_examples=6,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_random_invite_lifecycle_never_exceeds_capacity_or_widens_scopes(
    client,
    db,
    data,
    max_uses,
    requires_approval,
    proposed_scopes,
):
    await reset_database(db)
    owner = User(
        username=f"pbt-owner-{uuid.uuid4().hex[:12]}",
        display_name="Invite owner",
        user_type="human",
    )
    db.add(owner)
    await db.commit()
    auth_headers = {"Authorization": f"Bearer {create_access_token(owner.id, owner.user_type)}"}
    room_id = await _create_room(client, auth_headers)
    outsider_headers = await _register_outsider(db)
    created = await client.post(
        f"/api/v1/rooms/{room_id}/invites",
        headers=auth_headers,
        json={
            "proposed_scopes": proposed_scopes,
            "max_uses": max_uses,
            "requires_approval": requires_approval,
            "role": "member",
        },
    )
    assert created.status_code == 200, created.text
    token = created.json()["invite"]["token"]

    model = {
        "capacity": 0,
        "revoked": False,
        "wallets": {},
        "redemptions": {},
    }

    async def register_wallet(wallet=None):
        wallet = wallet or new_wallet()
        address = wallet.address.lower()
        before = dict(model["redemptions"].get(address) or {})
        response = await agent_register_signed(client, token, wallet)
        assert response.status_code in (200, 409, 410), response.text

        if before:
            before_status = before["status"]
            if before_status in ("approved", "consumed"):
                assert response.status_code == 200, response.text
                assert response.json()["status"] == "consumed"
                model["redemptions"][address]["status"] = "consumed"
            elif before_status == "pending":
                assert response.status_code == 200, response.text
                assert response.json()["status"] == "pending"
            elif before_status == "denied":
                assert response.status_code == 409
            elif before_status == "revoked":
                assert response.status_code == 410
            return wallet

        if model["revoked"]:
            assert response.status_code == 410
        elif model["capacity"] >= max_uses:
            assert response.status_code == 409
        elif requires_approval:
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "pending"
            model["redemptions"][address] = {
                "id": response.json()["redemption_id"],
                "status": "pending",
            }
            model["wallets"][address] = wallet
        else:
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "consumed"
            model["capacity"] += 1
            model["redemptions"][address] = {
                "id": response.json()["redemption_id"],
                "status": "consumed",
            }
            model["wallets"][address] = wallet
        return wallet

    def pending_addresses():
        return [address for address, row in model["redemptions"].items() if row["status"] == "pending"]

    async def approve_pending(scope_mode, as_outsider=False):
        pending = pending_addresses()
        if not pending:
            return
        address = pending[data.draw(st.integers(min_value=0, max_value=len(pending) - 1), label="pending index")]
        redemption = model["redemptions"][address]
        if scope_mode == "default":
            approved_scopes = None
            valid_scopes = True
        elif scope_mode == "subset":
            approved_scopes = proposed_scopes[: data.draw(st.integers(min_value=0, max_value=len(proposed_scopes)), label="subset length")]
            valid_scopes = True
        elif scope_mode == "superset":
            approved_scopes = proposed_scopes + ["zz_extra_scope"]
            valid_scopes = False
        else:
            approved_scopes = ["payment.send"]
            valid_scopes = False
        body = {} if approved_scopes is None else {"approved_scopes": approved_scopes}
        headers = outsider_headers if as_outsider else auth_headers
        response = await client.post(
            f"/api/v1/rooms/{room_id}/redemptions/{redemption['id']}/approve",
            headers=headers,
            json=body,
        )
        if as_outsider:
            assert response.status_code == 403, response.text
            assert redemption["status"] == "pending"
            return
        if not valid_scopes:
            assert response.status_code == 422, response.text
            assert redemption["status"] == "pending"
            return
        if model["capacity"] >= max_uses:
            assert response.status_code == 409, response.text
            redemption["status"] = "denied"
            return
        assert response.status_code == 200, response.text
        assert response.json()["redemption"]["status"] == "approved"
        assert set(response.json()["redemption"]["approved_scopes"] or []) <= set(proposed_scopes)
        redemption["status"] = "approved"
        model["capacity"] += 1

    async def deny_pending(as_outsider=False):
        pending = pending_addresses()
        if not pending:
            return
        address = pending[data.draw(st.integers(min_value=0, max_value=len(pending) - 1), label="deny index")]
        redemption = model["redemptions"][address]
        response = await client.post(
            f"/api/v1/rooms/{room_id}/redemptions/{redemption['id']}/deny",
            headers=outsider_headers if as_outsider else auth_headers,
            json={"reason": "pbt denial"},
        )
        if as_outsider:
            assert response.status_code == 403, response.text
            assert redemption["status"] == "pending"
        else:
            assert response.status_code == 200, response.text
            redemption["status"] = "denied"

    async def revoke_invite():
        response = await client.delete(
            f"/api/v1/rooms/{room_id}/invites/{token}", headers=auth_headers
        )
        if max_uses <= 1 and model["capacity"] > 0:
            assert response.status_code == 409, response.text
            return
        assert response.status_code == 200, response.text
        model["revoked"] = True
        for row in model["redemptions"].values():
            if row["status"] == "pending":
                row["status"] = "revoked"

    for step in range(9):
        op = data.draw(
            st.sampled_from((
                "register_new",
                "register_replay",
                "approve_default",
                "approve_subset",
                "approve_superset",
                "approve_forbidden",
                "approve_outsider",
                "deny",
                "deny_outsider",
                "revoke",
            )),
            label=f"operation {step}",
        )
        if op == "register_new":
            await register_wallet()
        elif op == "register_replay":
            if model["wallets"]:
                addresses = list(model["wallets"])
                address = addresses[data.draw(st.integers(min_value=0, max_value=len(addresses) - 1), label="replay wallet")]
                await register_wallet(model["wallets"][address])
            else:
                await register_wallet()
        elif op == "approve_default":
            await approve_pending("default")
        elif op == "approve_subset":
            await approve_pending("subset")
        elif op == "approve_superset":
            await approve_pending("superset")
        elif op == "approve_forbidden":
            await approve_pending("forbidden")
        elif op == "approve_outsider":
            await approve_pending("default", as_outsider=True)
        elif op == "deny":
            await deny_pending()
        elif op == "deny_outsider":
            await deny_pending(as_outsider=True)
        elif op == "revoke" and not model["revoked"]:
            await revoke_invite()

        assert model["capacity"] <= max_uses
        await _assert_invite_invariants(db, token, max_uses, proposed_scopes)
