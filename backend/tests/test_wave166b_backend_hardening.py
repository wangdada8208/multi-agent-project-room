"""Wave 166B regression/property gates for auth, invite, and member boundaries.

The pre-fix defects were reproduced on real PostgreSQL before implementation:

* Hangul filler characters (Unicode letters that render as blank glyphs) were
  accepted into usernames, including entirely invisible account names;
* the unauthenticated EIP-191 nonce endpoint minted durable challenge rows for
  resources that did not exist at all;
* owner invite listing and the owner redemption queue each made a separate
  authorization round trip before the data query (3 SELECTs through the API).

The SQL ratchets run only on the real PostgreSQL harness because SQLite does not
exercise the production join/locking dialect shape.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import Engine, event, func, select

from conftest import engine as test_engine
from app.auth.routes import EmailRegisterRequest, RegisterRequest
from app.core.eip191 import ACTION_AGENT_REGISTER, ACTION_BIND_ADDRESS, ACTION_INVITE_REDEEM
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.models.xmtp_auth_nonce import XmtpAuthNonce

PG_ONLY = pytest.mark.skipif(
    test_engine.dialect.name != "postgresql",
    reason="Wave 166B SQL ratchets require the real PostgreSQL harness",
)

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=32,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

BLANK_OR_INVISIBLE_CHARS = [
    "\u115f",  # Hangul Choseong filler: Letter category, blank glyph
    "\u1160",  # Hangul Jungseong filler
    "\u3164",  # Hangul filler
    "\uffa0",  # Halfwidth Hangul filler
    "\u2800",  # Braille pattern blank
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


def _user(label: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w166-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"wave166 {label}",
        user_type="human",
    )


async def _seed_room(db, label: str, *, member_count: int = 2, invite_count: int = 0) -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    members = [_user(f"{label}-member-{index}") for index in range(member_count)]
    db.add_all([owner, *members])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave166 {label}",
        transport="xmtp",
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    for member in members:
        db.add(RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id))
    invites = []
    base_time = datetime.now(timezone.utc)
    for index in range(invite_count):
        invite = RoomInvite(
            token=f"w166{index}{uuid.uuid4().hex[:24]}",
            room_id=room.id,
            created_by=owner.id,
            proposed_scopes=[],
            expires_at=base_time + timedelta(hours=4),
            max_uses=2,
            use_count=0,
            requires_approval=False,
            role="member",
            created_at=base_time + timedelta(seconds=index),
        )
        db.add(invite)
        invites.append(invite)
    await db.commit()
    return SimpleNamespace(owner=owner, members=members, room=room, invites=invites)


# ---------------------------------------------------------------------------
# Fixed-seed Hypothesis: account names cannot carry blank/invisible letters
# ---------------------------------------------------------------------------


@given(
    base=st.text(alphabet="abcxyzABCXYZ0123456789", min_size=3, max_size=12),
    invisible=st.sampled_from(BLANK_OR_INVISIBLE_CHARS),
    index=st.integers(min_value=0, max_value=12),
)
@hypothesis_settings(**HYP)
def test_wave166b_property_invisible_unicode_never_valid_username(base, invisible, index):
    """Inserting a blank Unicode letter anywhere must make the schema reject."""
    at = min(index, len(base))
    poisoned = base[:at] + invisible + base[at:]
    with pytest.raises(ValidationError):
        RegisterRequest(username=poisoned, password="password-123", display_name="Visible")
    with pytest.raises(ValidationError):
        EmailRegisterRequest(
            email="wave166@example.com",
            code="123456",
            password="password-123",
            username=poisoned,
        )


@given(base=st.text(alphabet="abcxyzABCXYZ0123456789_.-", min_size=3, max_size=24))
@hypothesis_settings(**HYP)
def test_wave166b_property_username_acceptance_requires_visible_alnum(base):
    """Over this safe alphabet, acceptance is exactly "at least one letter/digit"."""
    if any(ch.isalnum() for ch in base):
        parsed = RegisterRequest(username=base, password="password-123", display_name="Visible")
        assert parsed.username == base
    else:
        with pytest.raises(ValidationError):
            RegisterRequest(username=base, password="password-123", display_name="Visible")


@pytest.mark.parametrize(
    "username",
    [
        "\u3164\u3164\u3164",
        "ab\u3164",
        "\u115fvisible",
        "visi\u1160ble",
        "half\uffa0width",
    ],
)
@pytest.mark.asyncio
async def test_wave166b_register_rejects_blank_unicode_username(client, db, username):
    response = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "password-123", "display_name": "Visible"},
    )
    assert response.status_code == 422, response.text
    stored = await db.scalar(select(func.count()).select_from(User))
    assert stored == 0


# ---------------------------------------------------------------------------
# Signature nonce resources must exist before durable rows are minted
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("action", "resource"),
    [
        (ACTION_INVITE_REDEEM, "missing-invite-token"),
        (ACTION_AGENT_REGISTER, "missing-invite-token"),
        (ACTION_BIND_ADDRESS, "missing-room-id"),
    ],
)
@pytest.mark.asyncio
async def test_wave166b_nonce_is_not_minted_for_nonexistent_resource(client, db, action, resource):
    response = await client.post(
        "/api/v1/invites/nonce",
        json={"action": action, "resource": resource, "address": "0x" + "1" * 40},
    )
    assert response.status_code == 404, response.text
    assert resource not in response.text
    stored = await db.scalar(select(func.count()).select_from(XmtpAuthNonce))
    assert stored == 0


@pytest.mark.asyncio
async def test_wave166b_malformed_nonce_input_remains_422_before_existence(client, db):
    cases = [
        {"action": "unknown-action", "resource": "missing-resource", "address": "0x" + "1" * 40},
        {"action": ACTION_INVITE_REDEEM, "resource": "bad/resource", "address": "0x" + "1" * 40},
        {"action": ACTION_INVITE_REDEEM, "resource": "missing-resource", "address": "0x" + "g" * 40},
    ]
    for payload in cases:
        response = await client.post("/api/v1/invites/nonce", json=payload)
        assert response.status_code == 422, response.text
    stored = await db.scalar(select(func.count()).select_from(XmtpAuthNonce))
    assert stored == 0


@pytest.mark.asyncio
async def test_wave166b_nonce_still_mints_for_existing_invite_and_room(client, db):
    fixture = await _seed_room(db, "nonce-valid", invite_count=1)
    invite = fixture.invites[0]
    address = "0x" + "2" * 40
    for action, resource in (
        (ACTION_INVITE_REDEEM, invite.token),
        (ACTION_AGENT_REGISTER, invite.token),
        (ACTION_BIND_ADDRESS, fixture.room.id),
    ):
        response = await client.post(
            "/api/v1/invites/nonce",
            json={"action": action, "resource": resource, "address": address},
        )
        assert response.status_code == 201, response.text
        assert response.json()["message"].startswith("MAPR-XP1\n")


@pytest.mark.asyncio
async def test_wave166b_nonce_mints_for_existing_terminal_invite(client, db):
    """Expiry must not block polling an already-approved agent registration."""
    fixture = await _seed_room(db, "nonce-terminal", invite_count=1)
    invite = fixture.invites[0]
    invite.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await db.commit()
    response = await client.post(
        "/api/v1/invites/nonce",
        json={
            "action": ACTION_AGENT_REGISTER,
            "resource": invite.token,
            "address": "0x" + "3" * 40,
        },
    )
    assert response.status_code == 201, response.text


@pytest.mark.asyncio
async def test_wave166b_owner_empty_invite_list_and_outsider_denial_survive_join(client, db):
    fixture = await _seed_room(db, "invite-empty", invite_count=0)
    owner_response = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/invites",
        headers=_headers(fixture.owner),
    )
    assert owner_response.status_code == 200, owner_response.text
    assert owner_response.json() == {"invites": []}

    outsider = _user("invite-empty-outsider")
    db.add(outsider)
    await db.commit()
    outsider_response = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/invites",
        headers=_headers(outsider),
    )
    assert outsider_response.status_code == 403, outsider_response.text


# ---------------------------------------------------------------------------
# Real-PostgreSQL SQL ratchets: owner invite list and redemption queue
# ---------------------------------------------------------------------------


@PG_ONLY
@pytest.mark.asyncio
async def test_wave166b_owner_invite_list_uses_auth_plus_one_joined_read(client, db):
    fixture = await _seed_room(db, "invite-sql", invite_count=3)
    with capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{fixture.room.id}/invites",
            headers=_headers(fixture.owner),
        )
    assert response.status_code == 200, response.text
    assert [invite["token"] for invite in response.json()["invites"]] == [
        fixture.invites[2].token,
        fixture.invites[1].token,
        fixture.invites[0].token,
    ]
    # One SELECT is the bearer-token user load; the endpoint itself may perform
    # at most one joined authorization+data read. Pre-fix total: 3 SELECTs.
    assert len(statements) <= 2, statements


@PG_ONLY
@pytest.mark.asyncio
async def test_wave166b_redemption_queue_uses_auth_plus_one_joined_read(client, db):
    fixture = await _seed_room(db, "redemption-sql", member_count=1, invite_count=2)
    applicant = fixture.members[0]
    now = datetime.now(timezone.utc)
    first, second = fixture.invites
    db.add_all([
        RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=first.token,
            kind="human",
            status="pending",
            redeemer_user_id=applicant.id,
            expires_at=now + timedelta(hours=1),
            created_at=now,
        ),
        RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=second.token,
            kind="human",
            status="denied",
            redeemer_address="0x" + "4" * 40,
            expires_at=now + timedelta(hours=1),
            created_at=now + timedelta(seconds=1),
        ),
    ])
    await db.commit()

    with capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{fixture.room.id}/redemptions",
            headers=_headers(fixture.owner),
        )
    assert response.status_code == 200, response.text
    redemptions = response.json()["redemptions"]
    assert len(redemptions) == 2
    assert [row["status"] for row in redemptions] == ["denied", "pending"]
    assert redemptions[0]["redeemer_username"] is None
    assert redemptions[1]["redeemer_username"] == applicant.username
    # One SELECT is the bearer-token user load; the endpoint itself may perform
    # at most one joined authorization+queue read. Pre-fix total: 3 SELECTs.
    assert len(statements) <= 2, statements

    filtered = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/redemptions?status=pending",
        headers=_headers(fixture.owner),
    )
    assert filtered.status_code == 200, filtered.text
    assert [row["status"] for row in filtered.json()["redemptions"]] == ["pending"]

    empty_fixture = await _seed_room(db, "redemption-empty", invite_count=0)
    empty = await client.get(
        f"/api/v1/rooms/{empty_fixture.room.id}/redemptions",
        headers=_headers(empty_fixture.owner),
    )
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"redemptions": []}
