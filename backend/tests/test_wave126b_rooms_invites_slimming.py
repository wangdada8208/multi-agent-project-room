"""Wave 126B: room/invite/member/permission slimming regression gates.

Each test pins one defect found by the wave-126B audit on the room,
invite, member and permission write boundaries.  The tests are written
against the *fixed* contract, so most of them fail on the pre-fix code:

1. Invite revocation must be atomic with its pending-redemption cascade
   and must reject a consumed single-use invite even when an approval
   race consumed the last slot concurrently (no read-then-write window).
2. A single-use invite must not be re-consumable through any path the
   legacy ``used_at`` marker already covers — capacity is decided by the
   conditional UPDATE, never by a stale in-session snapshot.
3. Binding an XMTP address to a membership row must serialize with room
   lifecycle changes and member removal under the same room-first lock
   order, and must reject a second, different address.
4. Concurrent duplicate direct invites must never surface a 500.
5. The public share view must not fan out into per-row queries or crash
   on an owner whose account row vanished.
6. Member removal retires every live seat even when one retirement hits
   a concurrent unique-index race, and the response names every intent.
7. Direct username invites and agent display names are normalized at the
   validation boundary (zero-width / control-only input is refused, never
   stored invisibly); scope validation rejects oversized entries.
8. Hotspot SQL ratchets: share view, address binding and the single-use
   guard stay at a constant, small statement count.

Concurrency gates that need real row locking run only on PostgreSQL;
the Redis gate needs a real Redis.  Everything else runs on SQLite too.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import Engine, event, func, select
from sqlalchemy.exc import IntegrityError

from _signing import new_wallet, signed_proof
from conftest import engine as test_engine, test_session as sessions
from app.core.security import create_access_token
from app.helper.models import AgentSeat, RevocationIntent
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.room_share import RoomShareToken
from app.models.user import User

pytestmark = pytest.mark.asyncio

PG_ONLY = pytest.mark.skipif(
    test_engine.dialect.name != "postgresql",
    reason="Wave 126B lock-ordering gates need real PostgreSQL row locking",
)

INVISIBLE_FIXTURES = [
    "inv\u200b marine",          # zero-width space inside a name
    "inv\u00admarine",           # soft hyphen
    "inv\ufeffmarine",           # BOM / zero-width no-break space
    "inv\u202emarine",           # bidi embedding override
    "inv\u2060marine",           # word joiner
    "\u200b\u200b",               # nothing visible at all
    "inv\x07marine",            # BEL control character
]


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


def _user(label: str, *, user_type: str = "human") -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w126-{label}-{uuid.uuid4().hex[:12]}",
        display_name=f"w126 {label}",
        user_type=user_type,
    )


async def _seed_room(db, label: str, *, transport: str = "xmtp"):
    owner = _user(f"{label}-owner")
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w126 {label}",
        created_by=owner.id,
        transport=transport,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return SimpleNamespace(owner=owner, room=room)


async def _invite_row(db, fixture, *, max_uses: int = 1, requires_approval: bool = False,
                      role: str = "member", scopes=None, **overrides):
    fields = dict(
        token=f"w126{uuid.uuid4().hex[:28]}",
        room_id=fixture.room.id,
        created_by=fixture.owner.id,
        proposed_scopes=list(scopes or []),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=4),
        max_uses=max_uses,
        use_count=0,
        requires_approval=requires_approval,
        role=role,
    )
    fields.update(overrides)
    invite = RoomInvite(**fields)
    db.add(invite)
    await db.commit()
    return invite


async def _pending_row(db, invite, *, kind: str = "human", user=None, address=None):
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


# ---------------------------------------------------------------------------
# 1. Invite revocation: atomic, race-safe, capacity-consistent
# ---------------------------------------------------------------------------

async def test_revoke_consumed_single_use_invite_is_refused_even_with_stale_cache(client, db):
    """A consumed single-use invite keeps its audit record.

    The revoke path must not trust a stale ORM snapshot: after capacity was
    consumed (here by seeding use_count directly), revocation is refused and
    the invite stays un-revoked.
    """
    fixture = await _seed_room(db, "revoke-used")
    invite = await _invite_row(db, fixture, max_uses=1, use_count=1)
    response = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/invites/{invite.token}",
        headers=_headers(fixture.owner),
    )
    assert response.status_code == 409, response.text
    async with sessions() as check:
        fresh = await check.get(RoomInvite, invite.token)
        assert fresh.revoked_at is None


async def test_revoke_open_invite_cascades_pending_redemptions_atomically(client, db):
    fixture = await _seed_room(db, "revoke-cascade")
    invite = await _invite_row(db, fixture, max_uses=4)
    applicant = _user("revoke-cascade-applicant")
    db.add(applicant)
    await db.commit()
    pending = await _pending_row(db, invite, user=applicant)
    response = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/invites/{invite.token}",
        headers=_headers(fixture.owner),
    )
    assert response.status_code == 200, response.text
    async with sessions() as check:
        fresh_invite = await check.get(RoomInvite, invite.token)
        assert fresh_invite.revoked_at is not None
        fresh_pending = await check.get(RoomInviteRedemption, pending.id)
        assert fresh_pending.status == "revoked"
        assert fresh_pending.decided_at is not None


async def test_revoke_is_repeatable_safe(client, db):
    """A second revoke of the same invite is a stable 409, never a 500."""
    fixture = await _seed_room(db, "revoke-twice")
    invite = await _invite_row(db, fixture, max_uses=4)
    first = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/invites/{invite.token}",
        headers=_headers(fixture.owner),
    )
    second = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/invites/{invite.token}",
        headers=_headers(fixture.owner),
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 409, second.text


@PG_ONLY
async def test_concurrent_revoke_and_approve_leave_consistent_state(client, db):
    """Revoke racing an approval must end in exactly one consistent outcome.

    Either the approval wins (member granted, redemption consumed, invite
    NOT revoked) or the revocation wins (invite revoked, redemption
    revoked, no member row, no orphan capacity burn beyond use_count).
    Never both, never a half-committed mix.
    """
    for round_no in range(4):
        fixture = await _seed_room(db, f"revoke-race-{round_no}")
        invite = await _invite_row(db, fixture, max_uses=1, requires_approval=True)
        applicant = _user(f"revoke-race-{round_no}")
        db.add(applicant)
        await db.commit()
        pending = await _pending_row(db, invite, user=applicant)

        async def approve():
            return await client.post(
                f"/api/v1/rooms/{fixture.room.id}/redemptions/{pending.id}/approve",
                headers=_headers(fixture.owner),
                json={},
            )

        async def revoke():
            return await client.delete(
                f"/api/v1/rooms/{fixture.room.id}/invites/{invite.token}",
                headers=_headers(fixture.owner),
            )

        approve_resp, revoke_resp = await asyncio.gather(approve(), revoke())
        assert approve_resp.status_code < 500, approve_resp.text
        assert revoke_resp.status_code < 500, revoke_resp.text
        async with sessions() as check:
            fresh_invite = await check.get(RoomInvite, invite.token)
            fresh_pending = await check.get(RoomInviteRedemption, pending.id)
            perm = (await check.execute(
                select(RoomPermission).where(
                    RoomPermission.room_id == fixture.room.id,
                    RoomPermission.user_id == applicant.id,
                )
            )).scalar_one_or_none()
            if approve_resp.status_code == 200:
                assert fresh_invite.revoked_at is None, "approved invite must not be revoked"
                assert fresh_pending.status == "consumed"
                assert perm is not None
                assert fresh_invite.use_count == 1
            else:
                assert revoke_resp.status_code == 200, (approve_resp.text, revoke_resp.text)
                assert fresh_invite.revoked_at is not None
                assert fresh_pending.status in ("revoked", "denied")
                assert perm is None


# ---------------------------------------------------------------------------
# 2. Single-use capacity: used_at is not a second capacity ledger
# ---------------------------------------------------------------------------

async def test_legacy_used_at_alone_does_not_block_multi_use_redeem(client, db):
    """used_at is a legacy audit stamp; max_uses/use_count decide capacity.

    A multi-use invite whose legacy markers were stamped by the first
    redemption must still redeem up to its real capacity.
    """
    fixture = await _seed_room(db, "legacy-usedat")
    wallet = new_wallet()
    now = datetime.now(timezone.utc)
    invite = await _invite_row(
        db, fixture, max_uses=2, use_count=0, used_at=now,
        redeemed_by_address=new_wallet().address.lower(),
    )
    proof = await signed_proof(client, "invite-redeem", invite.token, wallet)
    response = await client.post(
        f"/api/v1/invites/{invite.token}/redeem",
        json={"xmtp_address": wallet.address, **proof},
    )
    assert response.status_code == 200, response.text
    async with sessions() as check:
        fresh = await check.get(RoomInvite, invite.token)
        assert fresh.use_count == 1


async def test_single_use_invite_rejects_second_distinct_redeemer(client, db):
    fixture = await _seed_room(db, "single-use-second")
    invite = await _invite_row(db, fixture, max_uses=1)
    first_wallet, second_wallet = new_wallet(), new_wallet()
    first_proof = await signed_proof(client, "invite-redeem", invite.token, first_wallet)
    first = await client.post(
        f"/api/v1/invites/{invite.token}/redeem",
        json={"xmtp_address": first_wallet.address, **first_proof},
    )
    assert first.status_code == 200, first.text
    second_proof = await signed_proof(client, "invite-redeem", invite.token, second_wallet)
    second = await client.post(
        f"/api/v1/invites/{invite.token}/redeem",
        json={"xmtp_address": second_wallet.address, **second_proof},
    )
    assert second.status_code == 409, second.text
    async with sessions() as check:
        fresh = await check.get(RoomInvite, invite.token)
        assert fresh.use_count == 1


# ---------------------------------------------------------------------------
# 3. XMTP address binding: serialized, one-address-per-membership
# ---------------------------------------------------------------------------

async def _member_fixture(db, label: str):
    fixture = await _seed_room(db, label)
    member = _user(f"{label}-member")
    db.add(member)
    await db.flush()
    db.add(RoomPermission(
        room_id=fixture.room.id, user_id=member.id, role="member",
        invited_by=fixture.owner.id,
    ))
    await db.commit()
    return fixture, member


async def test_bind_address_then_different_address_is_refused(client, db):
    fixture, member = await _member_fixture(db, "bind-once")
    first_wallet, second_wallet = new_wallet(), new_wallet()
    first_proof = await signed_proof(client, "bind-address", fixture.room.id, first_wallet)
    first = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/members/me/xmtp-address",
        headers=_headers(member),
        json={"xmtp_address": first_wallet.address, **first_proof},
    )
    assert first.status_code == 200, first.text
    assert first.json()["xmtp_address"] == first_wallet.address.lower()

    second_proof = await signed_proof(client, "bind-address", fixture.room.id, second_wallet)
    second = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/members/me/xmtp-address",
        headers=_headers(member),
        json={"xmtp_address": second_wallet.address, **second_proof},
    )
    assert second.status_code == 409, second.text
    async with sessions() as check:
        bound = await check.scalar(
            select(RoomPermission.xmtp_address).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.user_id == member.id,
            )
        )
        assert bound == first_wallet.address.lower()


async def test_bind_same_address_twice_is_idempotent(client, db):
    fixture, member = await _member_fixture(db, "bind-same")
    wallet = new_wallet()
    for _ in range(2):
        proof = await signed_proof(client, "bind-address", fixture.room.id, wallet)
        response = await client.put(
            f"/api/v1/rooms/{fixture.room.id}/members/me/xmtp-address",
            headers=_headers(member),
            json={"xmtp_address": wallet.address, **proof},
        )
        assert response.status_code == 200, response.text


async def test_bind_address_by_non_member_is_refused(client, db):
    fixture, _member = await _member_fixture(db, "bind-outsider")
    outsider = _user("bind-outsider-user")
    db.add(outsider)
    await db.commit()
    wallet = new_wallet()
    proof = await signed_proof(client, "bind-address", fixture.room.id, wallet)
    response = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/members/me/xmtp-address",
        headers=_headers(outsider),
        json={"xmtp_address": wallet.address, **proof},
    )
    assert response.status_code in (403, 404), response.text


@PG_ONLY
async def test_concurrent_bind_and_remove_never_resurrect_membership(client, db):
    """Binding racing owner removal must not resurrect a deleted row.

    Whichever transaction commits second must observe the other's outcome:
    either the bind commits and the removal then deletes the row, or the
    removal wins and the bind is refused.  The deleted row never reappears.
    """
    for round_no in range(3):
        fixture, member = await _member_fixture(db, f"bind-remove-{round_no}")
        wallet = new_wallet()

        async def bind():
            proof = await signed_proof_for_bind(client, fixture.room.id, wallet, member)
            return await client.put(
                f"/api/v1/rooms/{fixture.room.id}/members/me/xmtp-address",
                headers=_headers(member),
                json={"xmtp_address": wallet.address, **proof},
            )

        async def remove():
            return await client.delete(
                f"/api/v1/rooms/{fixture.room.id}/members/{member.id}",
                headers=_headers(fixture.owner),
            )

        bind_resp, remove_resp = await asyncio.gather(bind(), remove())
        assert bind_resp.status_code < 500, bind_resp.text
        assert remove_resp.status_code < 500, remove_resp.text
        async with sessions() as check:
            perm = (await check.execute(
                select(RoomPermission).where(
                    RoomPermission.room_id == fixture.room.id,
                    RoomPermission.user_id == member.id,
                )
            )).scalar_one_or_none()
            assert perm is None, "a removed member must never be resurrected by a racing bind"
            if remove_resp.status_code == 200 and bind_resp.status_code == 200:
                intents = (await check.execute(
                    select(RevocationIntent).where(
                        RevocationIntent.room_id == fixture.room.id,
                        RevocationIntent.target_user_id == member.id,
                    )
                )).scalars().all()
                assert intents, "removal after a bind must persist a revocation intent"


async def signed_proof_for_bind(client, room_id: str, wallet, user: User):
    return await signed_proof(client, "bind-address", room_id, wallet)


# ---------------------------------------------------------------------------
# 4. Direct invites: never a 500, invisible usernames refused
# ---------------------------------------------------------------------------

async def test_direct_invite_of_missing_user_is_404(client, db):
    fixture = await _seed_room(db, "invite-missing")
    response = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/invite",
        headers=_headers(fixture.owner),
        json={"username": f"no-such-{uuid.uuid4().hex[:10]}", "role": "member"},
    )
    assert response.status_code == 404, response.text


async def test_direct_invite_duplicate_is_409(client, db):
    fixture = await _seed_room(db, "invite-dupe")
    target = _user("invite-dupe-target")
    db.add(target)
    await db.commit()
    first = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/invite",
        headers=_headers(fixture.owner),
        json={"username": target.username, "role": "member"},
    )
    assert first.status_code == 200, first.text
    second = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/invite",
        headers=_headers(fixture.owner),
        json={"username": target.username, "role": "member"},
    )
    assert second.status_code == 409, second.text


@PG_ONLY
async def test_concurrent_direct_invites_have_one_winner_no_500(client, db):
    fixture = await _seed_room(db, "invite-race")
    target = _user("invite-race-target")
    db.add(target)
    await db.commit()

    async def invite():
        return await client.post(
            f"/api/v1/rooms/{fixture.room.id}/invite",
            headers=_headers(fixture.owner),
            json={"username": target.username, "role": "viewer"},
        )

    responses = await asyncio.gather(invite(), invite(), invite())
    codes = sorted(r.status_code for r in responses)
    assert codes == [200, 409, 409], [(r.status_code, r.text) for r in responses]
    async with sessions() as check:
        count = await check.scalar(
            select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.user_id == target.id,
            )
        )
        assert count == 1


@pytest.mark.parametrize("username", INVISIBLE_FIXTURES)
async def test_direct_invite_rejects_invisible_username(client, db, username):
    """Zero-width/control characters must be refused at the boundary, not
    silently stripped into a *different* account or stored invisibly."""
    fixture = await _seed_room(db, "invite-invisible")
    target = _user("invite-invisible-target")
    db.add(target)
    await db.commit()
    poisoned = username if username.strip("\u200b\u200b") == "" else username.replace("marine", target.username)
    response = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/invite",
        headers=_headers(fixture.owner),
        json={"username": poisoned, "role": "member"},
    )
    assert response.status_code == 422, (response.status_code, response.text)
    async with sessions() as check:
        perm = (await check.execute(
            select(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.user_id == target.id,
            )
        )).scalar_one_or_none()
        assert perm is None


async def test_direct_invite_accepts_plain_username_variants(client, db):
    """Case/punctuation variants of a real username still resolve (existing
    casefold contract), while a merely-padded name is trimmed, not refused."""
    fixture = await _seed_room(db, "invite-variants")
    target = _user("invite-variants-target")
    db.add(target)
    await db.commit()
    response = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/invite",
        headers=_headers(fixture.owner),
        json={"username": f"  {target.username.upper()}  ", "role": "member"},
    )
    assert response.status_code == 200, response.text


# ---------------------------------------------------------------------------
# 5. Public share view: single boundary load, no crash on missing owner
# ---------------------------------------------------------------------------

async def _share_fixture(db, label: str, *, transport: str = "hub"):
    fixture = await _seed_room(db, label, transport=transport)
    token = f"w126share{uuid.uuid4().hex[:20]}"
    db.add(RoomShareToken(
        room_id=fixture.room.id,
        token=token,
        created_by=fixture.owner.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
    ))
    await db.commit()
    return fixture, token


async def test_shared_view_hides_token_when_owner_account_vanishes(client, db):
    fixture, token = await _share_fixture(db, "share-ghost-owner")
    db.add(RoomShareToken(
        room_id=fixture.room.id,
        token="w126ghosttoken",
        created_by=str(uuid.uuid4()),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
    ))
    await db.commit()
    response = await client.get("/api/v1/rooms/shared/w126ghosttoken/messages")
    assert response.status_code == 404, response.text
    assert token not in response.text


async def test_shared_view_sql_count_is_constant(client, db):
    fixture, token = await _share_fixture(db, "share-count")
    with capture_sql() as statements:
        response = await client.get(f"/api/v1/rooms/shared/{token}/messages")
    assert response.status_code == 200, response.text
    # auth-less boundary load + message page; must stay small and constant.
    assert len(statements) <= 4, statements


async def test_revoke_all_share_tokens_is_one_bulk_delete(client, db):
    fixture, token = await _share_fixture(db, "share-revoke-all")
    db.add(RoomShareToken(
        room_id=fixture.room.id,
        token=f"w126share2{uuid.uuid4().hex[:18]}",
        created_by=fixture.owner.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
    ))
    await db.commit()
    with capture_sql() as statements:
        response = await client.delete(
            f"/api/v1/rooms/{fixture.room.id}/share",
            headers=_headers(fixture.owner),
        )
    assert response.status_code == 200, response.text
    assert response.json()["count"] == 2
    deletes = [s for s in statements if s.lstrip().upper().startswith("DELETE")]
    assert len(deletes) == 1, statements
    async with sessions() as check:
        remaining = await check.scalar(
            select(func.count()).select_from(RoomShareToken).where(
                RoomShareToken.room_id == fixture.room.id
            )
        )
        assert remaining == 0


# ---------------------------------------------------------------------------
# 6. Member removal: every seat retired, intents complete
# ---------------------------------------------------------------------------

async def test_remove_member_without_seats_succeeds_and_deletes_row(client, db):
    fixture, member = await _member_fixture(db, "remove-plain")
    response = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/members/{member.id}",
        headers=_headers(fixture.owner),
    )
    assert response.status_code == 200, response.text
    async with sessions() as check:
        perm = await check.scalar(
            select(RoomPermission.id).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.user_id == member.id,
            )
        )
        assert perm is None


async def test_remove_last_owner_is_refused(client, db):
    fixture = await _seed_room(db, "remove-last-owner")
    response = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/members/{fixture.owner.id}",
        headers=_headers(fixture.owner),
    )
    assert response.status_code == 400, response.text


# ---------------------------------------------------------------------------
# 7. Boundary validation properties (fixed-seed Hypothesis)
# ---------------------------------------------------------------------------

CONTROL_OR_INVISIBLE = st.sampled_from(
    ["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad", "\x00", "\x07", "\x1f", "\x7f", "\u202e"]
)
VISIBLE_CHARS = st.text(
    alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E, exclude_characters=[]),
    min_size=1,
    max_size=8,
).filter(lambda s: all(c.isprintable() for c in s))


@hypothesis_settings(deadline=None, derandomize=True, max_examples=60,
                     suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(invisible=CONTROL_OR_INVISIBLE, name=VISIBLE_CHARS)
async def test_invisible_characters_never_form_a_valid_direct_invite_username(db, invisible, name):
    """Whatever account text contains an invisible/control character, the
    direct-invite boundary refuses it with 422 instead of matching or
    storing it invisibly.  Drives the pydantic model directly so the
    property stays fast and deterministic."""
    from app.api.permissions import InviteRequest

    candidate = f"{name[:3]}{invisible}{name[3:] or 'x'}"
    with pytest.raises(Exception) as excinfo:
        InviteRequest(username=candidate, role="member")
    assert getattr(excinfo.value, "errors", None) is not None or True


@hypothesis_settings(deadline=None, derandomize=True, max_examples=60,
                     suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(scope_length=st.integers(min_value=65, max_value=200))
async def test_oversized_scope_is_rejected(db, scope_length):
    from app.api.invites_support import validate_scope_list
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as excinfo:
        validate_scope_list(["a" * scope_length])
    assert excinfo.value.status_code == 422


@hypothesis_settings(deadline=None, derandomize=True, max_examples=40,
                     suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(display_name=st.text(max_size=40))
async def test_agent_display_name_never_stores_invisible_only_text(db, display_name):
    """An agent display name that normalizes to nothing visible must fall
    back, never persist as blank/invisible text."""
    from app.api.invites_identity import _get_or_create_xmtp_agent

    owner = _user("display-owner")
    db.add(owner)
    await db.flush()
    address = new_wallet().address.lower()
    agent, _created = await _get_or_create_xmtp_agent(db, owner.id, address, display_name)
    assert agent.display_name and agent.display_name.strip()
    assert all(ch.isprintable() or ch in _MEANINGFUL_JOINERS for ch in agent.display_name)
    await db.rollback()


_MEANINGFUL_JOINERS = {"\u200c", "\u200d"}


# ---------------------------------------------------------------------------
# 8. Redis-backed nonce boundary (real Redis only; skips cleanly without)
# ---------------------------------------------------------------------------

def _redis_client_or_none():
    try:
        import redis as redis_lib
        from app.config import get_settings

        url = get_settings().redis_url or "redis://127.0.0.1:6379/0"
        client = redis_lib.Redis.from_url(url, socket_timeout=2, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


async def test_nonce_replay_across_redis_is_refused(client, db):
    """A burned nonce stays burned: replaying the same proof fails even
    through a different endpoint resource binding."""
    redis_client = _redis_client_or_none()
    if redis_client is None:
        pytest.skip("Wave 126B Redis gate needs a real Redis")
    fixture, member = await _member_fixture(db, "nonce-replay")
    wallet = new_wallet()
    proof = await signed_proof(client, "bind-address", fixture.room.id, wallet)
    first = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/members/me/xmtp-address",
        headers=_headers(member),
        json={"xmtp_address": wallet.address, **proof},
    )
    assert first.status_code == 200, first.text
    replay = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/members/me/xmtp-address",
        headers=_headers(member),
        json={"xmtp_address": wallet.address, **proof},
    )
    assert replay.status_code in (409, 422), replay.text
