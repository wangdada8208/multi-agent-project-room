"""Wave 181B: invites, templates, permissions/members, auth & presence boundaries.

Zero migrations. Verifies:
- Exact PostgreSQL 17 SELECT budgets across 2 slimmed write endpoints (-3 SELECTs total):
  1. DELETE /api/v1/rooms/{room_id}/members/{user_id}:
     - xmtp: 11 -> 9 SELECTs (-2: outer-joined target User + retained Room ref)
     - hub:   9 -> 7 SELECTs (-2: outer-joined target User + retained Room ref)
  2. PUT /api/v1/rooms/{room_id}/members/me/xmtp-address:
     - 5 -> 4 SELECTs (-1: single PG17 LATERAL Room->RoomPermission FOR UPDATE)
- Expired pending redemption deny -> 410 and transitions status to 'expired'
- Closed-room fail-fast on redeem(human_prior pending) and accept
- house_rules validation: duplicate normalized scope keys, falsy wrong-typed
  containers, empty optional correction identifiers
- Real PG17 concurrency races, Redis session/WS-ticket revocation, email OTP
  canonicalization, and ConnectionManager presence/cap boundaries
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from hypothesis import given, seed, settings as hyp_settings, strategies as st
from sqlalchemy import select

from app.api.templates import _validate_house_rules, seed_system_templates
from app.auth.email_otp import _otp_code_is_canonical, normalize_and_validate_email
from app.core.security import (
    consume_ws_ticket,
    create_access_token,
    decode_access_token,
    issue_ws_ticket,
    revoke_other_sessions,
    revoke_session,
)
from app.helper.models import RevocationIntent
from app.main import app
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.models.xmtp_auth_nonce import XmtpAuthNonce
from app.ws.connection_manager import (
    ConnectionLimitExceeded,
    ConnectionManager,
    MAX_CONNECTIONS_PER_USER_PER_ROOM,
)
from conftest import engine, test_session as sessions
from test_wave143b_routines_approval_helper_slimming import _capture_sql, _headers, _seed_room

PG_ONLY = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="requires real PostgreSQL")
HYP = dict(derandomize=True, database=None, deadline=None, max_examples=20)


def _selects(statements: list[str]) -> list[str]:
    return [s for s in statements if s.lstrip().upper().startswith("SELECT")]


def _sign_message(acct: Account, message: str) -> str:
    sig = acct.sign_message(encode_defunct(text=message)).signature.hex()
    return sig if sig.startswith("0x") else f"0x{sig}"


async def _new_user(db, prefix: str = "w181b") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=f"{prefix}_{uuid.uuid4().hex[:10]}",
        display_name=f"{prefix} user",
        user_type="human",
    )
    db.add(user)
    await db.flush()
    return user


async def _new_invite(
    db,
    room_id: str,
    created_by: str,
    *,
    role: str = "member",
    max_uses: int = 5,
    requires_approval: bool = False,
    created_at: datetime | None = None,
    expires_delta: timedelta = timedelta(hours=1),
) -> RoomInvite:
    now = datetime.now(timezone.utc)
    invite = RoomInvite(
        token=f"w181b_{uuid.uuid4().hex}",
        room_id=room_id,
        created_by=created_by,
        proposed_scopes=[],
        expires_at=now + expires_delta,
        max_uses=max_uses,
        use_count=0,
        requires_approval=requires_approval,
        role=role,
        created_at=created_at or now,
    )
    db.add(invite)
    await db.flush()
    return invite


async def _issue_signed_proof(client: AsyncClient, action: str, resource: str, acct: Account) -> dict:
    resp = await client.post(
        "/api/v1/invites/nonce",
        json={"action": action, "resource": resource, "address": acct.address},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {
        "xmtp_address": acct.address,
        "nonce": data["nonce"],
        "signature": _sign_message(acct, data["message"]),
    }


# ---------------------------------------------------------------------------
# 1. Templates / house_rules boundary hardening
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scopes", [
    {"gmail.send": "cannot", "GMAIL.SEND": "ask"},
    {"gmail.send": "cannot", " gmail.send ": "ask"},
    {"calendar.read": "ask", "Calendar.Read": "ask"},
    {"*": "cannot", " * ": "ask"},
])
def test_house_rules_rejects_duplicate_normalized_scope_keys(scopes):
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules({"scopes": scopes, "notes": []})
    assert exc.value.status_code == 422
    assert "duplicate" in str(exc.value.detail).lower()


@pytest.mark.parametrize("payload", [
    {"scopes": False},
    {"scopes": 0},
    {"scopes": []},
    {"notes": 0},
    {"notes": ""},
    {"corrections": ""},
])
def test_house_rules_rejects_falsy_wrong_typed_containers(payload):
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules(payload)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("field", ["source_approval_id", "doc_id"])
def test_house_rules_rejects_empty_optional_correction_ids(field):
    entry = {"title": "Rule title", "rule_text": "Rule body", "author_id": "u1", field: ""}
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules({"corrections": [entry]})
    assert exc.value.status_code == 422


def test_house_rules_allows_none_containers_and_none_optional_ids():
    out = _validate_house_rules({
        "scopes": None,
        "notes": None,
        "corrections": [{
            "title": "Rule title",
            "rule_text": "Rule body",
            "author_id": "u1",
            "source_approval_id": None,
            "doc_id": None,
        }],
    })
    assert out["scopes"] == {}
    assert out["notes"] == []
    assert out["corrections"][0]["source_approval_id"] is None
    assert out["corrections"][0]["doc_id"] is None


@seed(181202601)
@hyp_settings(**HYP)
@given(
    scope=st.sampled_from(["gmail.send", "calendar.free_busy", "email.receipt", "task.run"]),
    first=st.sampled_from(["cannot", "ask"]),
    second=st.sampled_from(["cannot", "ask"]),
    pad=st.sampled_from(["", " ", "  "]),
)
def test_house_rules_property_duplicate_scope_never_silently_overwrites(scope, first, second, pad):
    variant = f"{pad}{scope.upper()}{pad}"
    with pytest.raises(HTTPException) as exc:
        _validate_house_rules({"scopes": {scope: first, variant: second}})
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_create_room_from_template_rejects_duplicate_scope_case_collision(client, db):
    owner, _ = await _seed_room(db)
    await seed_system_templates(db)
    resp = await client.post(
        "/api/v1/templates/create-room",
        headers=_headers(owner),
        json={
            "template_key": "code_review",
            "name": "Duplicate scope room",
            "house_rules": {"scopes": {"gmail.send": "cannot", "GMAIL.SEND": "ask"}, "notes": []},
        },
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_create_room_from_template_rejects_falsy_scopes_container(client, db):
    owner, _ = await _seed_room(db)
    await seed_system_templates(db)
    resp = await client.post(
        "/api/v1/templates/create-room",
        headers=_headers(owner),
        json={
            "template_key": "code_review",
            "name": "Falsy scopes room",
            "house_rules": {"scopes": False, "notes": []},
        },
    )
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# 2. Invites: exact PG17 SELECT budgets & closed-room / revocation boundaries
# ---------------------------------------------------------------------------


@PG_ONLY
@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["viewer", "member", "owner"])
async def test_accept_invite_already_member_exact_pg_select_budget(client, db, role):
    owner, room = await _seed_room(db)
    member = owner if role == "owner" else await _new_user(db, f"mem_{role}")
    if role != "owner":
        db.add(RoomPermission(room_id=room.id, user_id=member.id, role=role, invited_by=owner.id))
    invite = await _new_invite(db, room.id, owner.id, role="member")
    await db.commit()

    with _capture_sql() as statements:
        resp = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(member))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"room_id": room.id, "role": role}
    selects = _selects(statements)
    assert len(selects) == 4, selects


@PG_ONLY
@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["member", "viewer"])
async def test_accept_invite_direct_join_exact_pg_select_budget(client, db, role):
    owner, room = await _seed_room(db)
    joiner = await _new_user(db, f"join_{role}")
    invite = await _new_invite(db, room.id, owner.id, role=role)
    await db.commit()

    with _capture_sql() as statements:
        resp = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(joiner))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"room_id": room.id, "role": role}
    selects = _selects(statements)
    assert len(selects) == 7, selects


@pytest.mark.asyncio
@pytest.mark.parametrize("requires_approval", [False, True])
async def test_accept_invite_closed_room_fails_fast_without_consuming_slot(client, db, requires_approval):
    owner, room = await _seed_room(db)
    joiner = await _new_user(db, "closed")
    invite = await _new_invite(db, room.id, owner.id, requires_approval=requires_approval)
    room.is_active = False
    await db.commit()

    resp = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(joiner))
    assert resp.status_code == 404, resp.text
    refreshed = await db.get(RoomInvite, invite.token, populate_existing=True)
    assert refreshed.use_count == 0


@PG_ONLY
@pytest.mark.asyncio
async def test_accept_invite_blocked_by_active_revocation_debt(client, db):
    owner, room = await _seed_room(db)
    target = await _new_user(db, "revoking")
    now = datetime.now(timezone.utc)
    db.add(RevocationIntent(
        room_id=room.id,
        target_type="member",
        target_key=f"member:{room.id}:{target.id}",
        target_user_id=target.id,
        generation=1,
        status="revoking",
        reason="member_removed",
        requested_by=owner.id,
        created_at=now - timedelta(minutes=10),
    ))
    invite = await _new_invite(db, room.id, owner.id, created_at=now)
    await db.commit()

    resp = await client.post(f"/api/v1/invites/{invite.token}/accept", headers=_headers(target))
    assert resp.status_code == 409, resp.text
    assert (await db.get(RoomInvite, invite.token, populate_existing=True)).use_count == 0


@PG_ONLY
@pytest.mark.asyncio
async def test_accept_invite_blocked_by_older_invite_after_confirmed_removal(client, db):
    owner, room = await _seed_room(db)
    target = await _new_user(db, "staleinv")
    now = datetime.now(timezone.utc)
    old_invite = await _new_invite(db, room.id, owner.id, created_at=now - timedelta(minutes=10))
    db.add(RevocationIntent(
        room_id=room.id,
        target_type="member",
        target_key=f"member:{room.id}:{target.id}",
        target_user_id=target.id,
        generation=1,
        status="revoked",
        reason="member_removed",
        requested_by=owner.id,
        confirmed_by=owner.id,
        confirmed_at=now - timedelta(minutes=1),
        created_at=now - timedelta(minutes=2),
    ))
    await db.commit()

    resp = await client.post(f"/api/v1/invites/{old_invite.token}/accept", headers=_headers(target))
    assert resp.status_code == 409, resp.text
    assert (await db.get(RoomInvite, old_invite.token, populate_existing=True)).use_count == 0


@PG_ONLY
@pytest.mark.asyncio
async def test_accept_invite_allowed_by_newer_invite_after_confirmed_removal(client, db):
    owner, room = await _seed_room(db)
    target = await _new_user(db, "reinv")
    now = datetime.now(timezone.utc)
    db.add(RevocationIntent(
        room_id=room.id,
        target_type="member",
        target_key=f"member:{room.id}:{target.id}",
        target_user_id=target.id,
        generation=1,
        status="revoked",
        reason="member_removed",
        requested_by=owner.id,
        confirmed_by=owner.id,
        confirmed_at=now - timedelta(minutes=2),
        created_at=now - timedelta(minutes=5),
    ))
    new_invite = await _new_invite(db, room.id, owner.id, created_at=now)
    await db.commit()

    with _capture_sql() as statements:
        resp = await client.post(f"/api/v1/invites/{new_invite.token}/accept", headers=_headers(target))
    assert resp.status_code == 200, resp.text
    assert (await db.get(RoomInvite, new_invite.token, populate_existing=True)).use_count == 1
    assert len(_selects(statements)) == 7


@PG_ONLY
@pytest.mark.asyncio
async def test_remove_member_blocks_removing_last_active_owner_with_inactive_coowner(client, db):
    owner, room = await _seed_room(db)
    inactive_owner = await _new_user(db, "inactowner")
    inactive_owner.is_active = False
    db.add(RoomPermission(room_id=room.id, user_id=inactive_owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    resp = await client.delete(f"/api/v1/rooms/{room.id}/members/{owner.id}", headers=_headers(owner))
    assert resp.status_code == 400, resp.text


@PG_ONLY
@pytest.mark.asyncio
async def test_remove_member_allows_removing_inactive_coowner(client, db):
    owner, room = await _seed_room(db)
    inactive_owner = await _new_user(db, "rm_inact")
    inactive_owner.is_active = False
    db.add(RoomPermission(room_id=room.id, user_id=inactive_owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    resp = await client.delete(f"/api/v1/rooms/{room.id}/members/{inactive_owner.id}", headers=_headers(owner))
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_revoke_invite_already_revoked_returns_409(client, db):
    owner, room = await _seed_room(db)
    invite = await _new_invite(db, room.id, owner.id, max_uses=5)
    await db.commit()

    r1 = await client.delete(f"/api/v1/rooms/{room.id}/invites/{invite.token}", headers=_headers(owner))
    assert r1.status_code == 200, r1.text
    r2 = await client.delete(f"/api/v1/rooms/{room.id}/invites/{invite.token}", headers=_headers(owner))
    assert r2.status_code == 409, r2.text


@pytest.mark.asyncio
async def test_revoke_invite_wrong_room_returns_404(client, db):
    owner, room1 = await _seed_room(db)
    _, room2 = await _seed_room(db)
    db.add(RoomPermission(room_id=room2.id, user_id=owner.id, role="owner", invited_by=owner.id))
    invite = await _new_invite(db, room1.id, owner.id, max_uses=5)
    await db.commit()

    resp = await client.delete(f"/api/v1/rooms/{room2.id}/invites/{invite.token}", headers=_headers(owner))
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_redeem_invite_closed_room_with_prior_pending_returns_404_without_mutating_address(client, db):
    owner, room = await _seed_room(db)
    applicant = await _new_user(db, "pendclose")
    invite = await _new_invite(db, room.id, owner.id, requires_approval=True)
    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=invite.token,
        kind="human",
        status="pending",
        redeemer_user_id=applicant.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(redemption)
    room.is_active = False
    await db.commit()

    acct = Account.create()
    proof = await _issue_signed_proof(client, "invite-redeem", invite.token, acct)
    resp = await client.post(
        f"/api/v1/invites/{invite.token}/redeem",
        headers=_headers(applicant),
        json=proof,
    )
    assert resp.status_code == 404, resp.text
    refreshed = await db.get(RoomInviteRedemption, redemption.id, populate_existing=True)
    assert refreshed.redeemer_address is None


# ---------------------------------------------------------------------------
# 3. Invites: deny_redemption expiry & PG17 race
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["human", "agent"])
async def test_deny_expired_pending_redemption_expires_with_410(client, db, kind):
    owner, room = await _seed_room(db)
    applicant = await _new_user(db, f"exp_{kind}") if kind == "human" else None
    invite = await _new_invite(db, room.id, owner.id, requires_approval=True)
    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=invite.token,
        kind=kind,
        status="pending",
        redeemer_user_id=applicant.id if applicant else None,
        redeemer_address=Account.create().address.lower() if kind == "agent" else None,
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
    )
    db.add(redemption)
    await db.commit()

    resp = await client.post(
        f"/api/v1/rooms/{room.id}/redemptions/{redemption.id}/deny",
        headers=_headers(owner),
        json={"reason": "late"},
    )
    assert resp.status_code == 410, resp.text
    refreshed = await db.get(RoomInviteRedemption, redemption.id, populate_existing=True)
    assert refreshed.status == "expired"


@pytest.mark.asyncio
async def test_deny_valid_pending_redemption_records_denied(client, db):
    owner, room = await _seed_room(db)
    applicant = await _new_user(db, "denyok")
    invite = await _new_invite(db, room.id, owner.id, requires_approval=True)
    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=invite.token,
        kind="human",
        status="pending",
        redeemer_user_id=applicant.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(redemption)
    await db.commit()

    resp = await client.post(
        f"/api/v1/rooms/{room.id}/redemptions/{redemption.id}/deny",
        headers=_headers(owner),
        json={"reason": "not now"},
    )
    assert resp.status_code == 200, resp.text
    refreshed = await db.get(RoomInviteRedemption, redemption.id, populate_existing=True)
    assert refreshed.status == "denied"
    assert refreshed.deny_reason == "not now"


@pytest.mark.asyncio
@pytest.mark.parametrize("offset_seconds,expected_status", [(-1, 410), (60, 200)])
async def test_deny_expired_redemption_with_skewed_offset_boundary(client, db, offset_seconds, expected_status):
    owner, room = await _seed_room(db)
    applicant = await _new_user(db, "denyskew")
    invite = await _new_invite(db, room.id, owner.id, requires_approval=True)
    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=invite.token,
        kind="human",
        status="pending",
        redeemer_user_id=applicant.id,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=offset_seconds),
    )
    db.add(redemption)
    await db.commit()

    resp = await client.post(
        f"/api/v1/rooms/{room.id}/redemptions/{redemption.id}/deny",
        headers=_headers(owner),
        json={"reason": "boundary"},
    )
    assert resp.status_code == expected_status, resp.text


@PG_ONLY
@pytest.mark.asyncio
async def test_deny_redemption_race_with_approve_has_single_winner(db):
    owner, room = await _seed_room(db)
    applicant = await _new_user(db, "race")
    invite = await _new_invite(db, room.id, owner.id, max_uses=1, requires_approval=True)
    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=invite.token,
        kind="human",
        status="pending",
        redeemer_user_id=applicant.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(redemption)
    await db.commit()
    headers = _headers(owner)

    async def hit(action: str):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            body = {} if action == "approve" else {"reason": "race"}
            return await c.post(
                f"/api/v1/rooms/{room.id}/redemptions/{redemption.id}/{action}",
                headers=headers,
                json=body,
            )

    r_approve, r_deny = await asyncio.gather(hit("approve"), hit("deny"))
    statuses = sorted([r_approve.status_code, r_deny.status_code])
    assert statuses == [200, 409], (r_approve.text, r_deny.text)
    inv_after = await db.get(RoomInvite, invite.token, populate_existing=True)
    red_after = await db.get(RoomInviteRedemption, redemption.id, populate_existing=True)
    if r_approve.status_code == 200:
        assert inv_after.use_count == 1
        assert red_after.status == "consumed"
    else:
        assert inv_after.use_count == 0
        assert red_after.status == "denied"


# ---------------------------------------------------------------------------
# 4. Permissions / members: exact PG17 SELECT budgets & bind-address bounds
# ---------------------------------------------------------------------------


@PG_ONLY
@pytest.mark.asyncio
@pytest.mark.parametrize("transport,expected_selects", [("xmtp", 9), ("hub", 7)])
async def test_remove_member_exact_pg_select_budget_and_xmtp_intent(client, db, transport, expected_selects):
    owner, room = await _seed_room(db, transport=transport)
    target = await _new_user(db, f"rem_{transport}")
    db.add(RoomPermission(room_id=room.id, user_id=target.id, role="member", invited_by=owner.id))
    await db.commit()

    with _capture_sql() as statements:
        resp = await client.delete(f"/api/v1/rooms/{room.id}/members/{target.id}", headers=_headers(owner))
    assert resp.status_code == 200, resp.text
    selects = _selects(statements)
    # Previously 11 SELECTs on xmtp and 9 on hub (separate db.get(User) + GC'd Room re-read).
    assert len(selects) == expected_selects, selects
    intents = (await db.execute(
        select(RevocationIntent).where(
            RevocationIntent.room_id == room.id,
            RevocationIntent.target_user_id == target.id,
        )
    )).scalars().all()
    assert len(intents) == (1 if transport == "xmtp" else 0)


@PG_ONLY
@pytest.mark.asyncio
async def test_remove_member_concurrent_double_remove_single_winner(db):
    owner, room = await _seed_room(db)
    target = await _new_user(db, "dblrem")
    db.add(RoomPermission(room_id=room.id, user_id=target.id, role="member", invited_by=owner.id))
    await db.commit()
    headers = _headers(owner)

    async def remove_once():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            return await c.delete(f"/api/v1/rooms/{room.id}/members/{target.id}", headers=headers)

    r1, r2 = await asyncio.gather(remove_once(), remove_once())
    assert sorted([r1.status_code, r2.status_code]) == [200, 404]


@PG_ONLY
@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["viewer", "member", "owner"])
async def test_bind_my_xmtp_address_exact_pg_select_budget(client, db, role):
    owner, room = await _seed_room(db)
    member = owner if role == "owner" else await _new_user(db, f"bind_{role}")
    if role != "owner":
        db.add(RoomPermission(room_id=room.id, user_id=member.id, role=role, invited_by=owner.id))
    await db.commit()

    acct = Account.create()
    proof = await _issue_signed_proof(client, "bind-address", room.id, acct)
    with _capture_sql() as statements:
        resp = await client.put(
            f"/api/v1/rooms/{room.id}/members/me/xmtp-address",
            headers=_headers(member),
            json=proof,
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["xmtp_address"] == acct.address.lower()
    selects = _selects(statements)
    # Previously 5 SELECTs: separate _lock_room_for_owner_transition + get_room_access.
    assert len(selects) == 4, selects


@PG_ONLY
@pytest.mark.asyncio
async def test_bind_my_xmtp_address_non_member_returns_404_without_burning_nonce(client, db):
    _, room = await _seed_room(db)
    outsider = await _new_user(db, "outsider")
    await db.commit()

    acct = Account.create()
    proof = await _issue_signed_proof(client, "bind-address", room.id, acct)
    resp = await client.put(
        f"/api/v1/rooms/{room.id}/members/me/xmtp-address",
        headers=_headers(outsider),
        json=proof,
    )
    assert resp.status_code == 404, resp.text
    nonce_row = await db.get(XmtpAuthNonce, proof["nonce"], populate_existing=True)
    assert nonce_row.consumed_at is None


@PG_ONLY
@pytest.mark.asyncio
async def test_bind_my_xmtp_address_inactive_room_returns_403(client, db):
    owner, room = await _seed_room(db)
    room.is_active = False
    await db.commit()

    acct = Account.create()
    proof = await _issue_signed_proof(client, "bind-address", room.id, acct)
    resp = await client.put(
        f"/api/v1/rooms/{room.id}/members/me/xmtp-address",
        headers=_headers(owner),
        json=proof,
    )
    assert resp.status_code == 403, resp.text
    nonce_row = await db.get(XmtpAuthNonce, proof["nonce"], populate_existing=True)
    assert nonce_row.consumed_at is None


@PG_ONLY
@pytest.mark.asyncio
async def test_bind_my_xmtp_address_mismatch_returns_409_without_overwriting(client, db):
    owner, room = await _seed_room(db)
    acct1, acct2 = Account.create(), Account.create()
    proof1 = await _issue_signed_proof(client, "bind-address", room.id, acct1)
    r1 = await client.put(
        f"/api/v1/rooms/{room.id}/members/me/xmtp-address",
        headers=_headers(owner),
        json=proof1,
    )
    assert r1.status_code == 200, r1.text

    proof2 = await _issue_signed_proof(client, "bind-address", room.id, acct2)
    r2 = await client.put(
        f"/api/v1/rooms/{room.id}/members/me/xmtp-address",
        headers=_headers(owner),
        json=proof2,
    )
    assert r2.status_code == 409, r2.text
    perm = (await db.execute(
        select(RoomPermission).where(RoomPermission.room_id == room.id, RoomPermission.user_id == owner.id)
    )).scalar_one()
    assert perm.xmtp_address == acct1.address.lower()


@PG_ONLY
@pytest.mark.asyncio
async def test_bind_my_xmtp_address_idempotent_same_address_case_insensitive(client, db):
    owner, room = await _seed_room(db)
    acct = Account.create()
    proof1 = await _issue_signed_proof(client, "bind-address", room.id, acct)
    r1 = await client.put(
        f"/api/v1/rooms/{room.id}/members/me/xmtp-address",
        headers=_headers(owner),
        json=proof1,
    )
    assert r1.status_code == 200, r1.text

    proof2 = await _issue_signed_proof(client, "bind-address", room.id, acct)
    proof2["xmtp_address"] = acct.address.upper().replace("0X", "0x")
    r2 = await client.put(
        f"/api/v1/rooms/{room.id}/members/me/xmtp-address",
        headers=_headers(owner),
        json=proof2,
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["xmtp_address"] == acct.address.lower()


# ---------------------------------------------------------------------------
# 5. Auth / Email OTP / Redis sessions / WS tickets / Presence boundaries
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_email", [
    "plainaddress",
    "a@b@example.com",
    ".leading@example.com",
    "user@bad-.example.com",
    "user@example.123",
])
def test_auth_email_otp_normalization_rejects_invalid_shapes(bad_email):
    with pytest.raises(HTTPException) as exc:
        normalize_and_validate_email(bad_email)
    assert exc.value.status_code == 422


@seed(181202602)
@hyp_settings(**HYP)
@given(text=st.text(alphabet="0123456789\uff10\uff11 +-abc", min_size=0, max_size=10))
def test_auth_email_otp_canonical_code_property(text):
    expected = len(text) == 6 and all("0" <= ch <= "9" for ch in text)
    assert _otp_code_is_canonical(text) is expected


@pytest.mark.asyncio
@pytest.mark.parametrize("identifier", ["alice\x00@example.com", "alice\x00bob"])
async def test_auth_login_rejects_nul_byte_identifiers(client, identifier):
    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": identifier, "password": "password123"},
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_ws_ticket_single_use_and_revoked_session_rejected():
    user_id = str(uuid.uuid4())
    token = create_access_token(user_id, "human")
    claims = decode_access_token(token)

    ticket = issue_ws_ticket(
        user_id,
        "human",
        claims["sid"],
        session_issued_at=claims["iat"],
        session_expires_at=claims["exp"],
    )
    assert ticket is not None
    first = consume_ws_ticket(ticket)
    assert first is not None and first["sub"] == user_id
    assert consume_ws_ticket(ticket) is None

    ticket2 = issue_ws_ticket(
        user_id,
        "human",
        claims["sid"],
        session_issued_at=claims["iat"],
        session_expires_at=claims["exp"],
    )
    assert revoke_session(claims["sid"], claims["exp"]) is True
    assert consume_ws_ticket(ticket2) is None


@pytest.mark.asyncio
async def test_auth_session_revoke_other_keeps_only_current_sid():
    user_id = str(uuid.uuid4())
    t1 = create_access_token(user_id, "human")
    c1 = decode_access_token(t1)
    t2 = create_access_token(user_id, "human")
    c2 = decode_access_token(t2)
    assert c1["sid"] != c2["sid"]

    assert revoke_other_sessions(user_id, c2["sid"]) is True
    with pytest.raises(HTTPException) as exc:
        decode_access_token(t1)
    assert exc.value.status_code == 401
    assert decode_access_token(t2)["sid"] == c2["sid"]


class _DummyWS:
    def __init__(self):
        self.accepted = False
        self.closed_codes: list[int] = []

    async def accept(self):
        self.accepted = True

    async def close(self, code: int = 1000, reason: str = ""):
        self.closed_codes.append(code)


@pytest.mark.asyncio
async def test_connection_manager_presence_snapshot_is_defensive_copy():
    mgr = ConnectionManager()
    ws = _DummyWS()
    await mgr.connect("room-1", ws, user_id="u1")
    await mgr.identify("room-1", ws, {"sender_id": "u1", "sender_name": "Alice", "sender_type": "human"})
    snap = mgr.presence_snapshot("room-1")
    assert len(snap) == 1
    snap[0]["sender_name"] = "TAMPERED"
    assert mgr.presence_snapshot("room-1")[0]["sender_name"] == "Alice"


@pytest.mark.asyncio
async def test_connection_manager_disconnect_wrong_room_reaps_presence_and_cap():
    mgr = ConnectionManager()
    ws = _DummyWS()
    await mgr.connect("room-real", ws, user_id="u1")
    mgr.register(ws, "room-real", "u1", "conn-1")
    await mgr.identify("room-real", ws, {"sender_id": "u1", "sender_name": "Alice", "sender_type": "human"})
    reaped = mgr.disconnect("room-wrong", ws)
    assert reaped is not None and reaped["sender_id"] == "u1"
    assert mgr.presence_snapshot("room-real") == []
    assert mgr._user_connection_count("room-real", "u1") == 0


@pytest.mark.parametrize("payload", [
    {"type": "presence_snapshot", "participants": [], "online_count": True, "truncated": False},
    {"type": "presence_snapshot", "participants": [{"sender_id": "u1", "sender_name": "a", "sender_type": "human", "joined_at": "t", "last_seen_at": "t", "connection_count": True}], "online_count": 1, "truncated": False},
    {"type": "message", "message": {"id": ""}},
])
def test_connection_manager_fanout_cache_rejects_bool_counts_and_invalid_frames(payload):
    mgr = ConnectionManager()
    assert mgr._fanout_cache_key(payload) is None


@pytest.mark.asyncio
async def test_connection_manager_user_cap_enforced_at_exact_boundary():
    mgr = ConnectionManager()
    sockets = [_DummyWS() for _ in range(MAX_CONNECTIONS_PER_USER_PER_ROOM + 1)]
    for ws in sockets[:-1]:
        await mgr.connect("room-cap", ws, user_id="u-cap")
    with pytest.raises(ConnectionLimitExceeded):
        await mgr.connect("room-cap", sockets[-1], user_id="u-cap")
    assert sockets[-1].closed_codes == [4029]
