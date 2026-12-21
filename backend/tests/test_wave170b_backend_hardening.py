"""Wave 170B room/invite/template boundary regressions and SQL ratchets.

The fixed-seed properties pin machine-metadata Unicode boundaries.  The
PostgreSQL-only ratchets count every real read emitted by the HTTP hot path;
they are exact so an extra round trip cannot hide inside a loose upper bound.
"""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from hypothesis import given, seed, settings, strategies as st
from sqlalchemy import Engine, event, func, select

from app.api.rooms import validate_room_settings_payload
from app.api.templates import _validate_house_rules
from app.core.security import create_access_token
from app.knowledge.models import KnowledgeDoc
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.routines.schemas import validate_routines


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


def require_postgresql(db) -> None:
    if db.get_bind().dialect.name != "postgresql":
        pytest.skip("SQL shape ratchet requires real PostgreSQL")


def headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def make_user(label: str, *, is_active: bool = True, user_type: str = "human") -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w170-{label}-{uuid.uuid4().hex[:12]}",
        display_name=f"wave170 {label}",
        user_type=user_type,
        is_active=is_active,
    )


async def seed_room(db, label: str, *, transport: str = "xmtp"):
    owner = make_user(label)
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave170 {label} room {uuid.uuid4().hex[:8]}",
        description="wave170 boundary room",
        created_by=owner.id,
        is_active=True,
        transport=transport,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return owner, room


async def seed_invite(
    db,
    room: Room,
    owner: User,
    label: str,
    *,
    requires_approval: bool = True,
    max_uses: int = 4,
) -> RoomInvite:
    invite = RoomInvite(
        token=f"w170-{label}-{uuid.uuid4().hex[:20]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=[],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
        max_uses=max_uses,
        use_count=0,
        requires_approval=requires_approval,
        role="member",
    )
    db.add(invite)
    await db.commit()
    return invite


@pytest.mark.asyncio
@pytest.mark.parametrize("user_type", ["human", "agent"])
async def test_direct_invite_rejects_inactive_target_account(client, db, user_type):
    owner, room = await seed_room(db, f"inactive-{user_type}")
    target = make_user(f"inactive-target-{user_type}", is_active=False, user_type=user_type)
    db.add(target)
    await db.commit()

    response = await client.post(
        f"/api/v1/rooms/{room.id}/invite",
        headers=headers(owner),
        json={"username": target.username, "role": "member"},
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "该用户账号不可用"
    permission_count = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == room.id,
            RoomPermission.user_id == target.id,
        )
    )
    assert permission_count == 0


@pytest.mark.asyncio
async def test_expired_pending_requests_do_not_fill_live_invite_queue(client, db, monkeypatch):
    owner, room = await seed_room(db, "expired-pending-cap")
    invite = await seed_invite(db, room, owner, "expired-cap", requires_approval=True)
    expired_user = make_user("expired-user")
    live_user = make_user("live-user")
    applicant = make_user("new-applicant")
    db.add_all([expired_user, live_user, applicant])
    await db.flush()
    now = datetime.now(timezone.utc)
    db.add_all([
        RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=expired_user.id,
            expires_at=now - timedelta(microseconds=1),
        ),
        RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=live_user.id,
            expires_at=now + timedelta(hours=1),
        ),
    ])
    await db.commit()
    monkeypatch.setattr("app.api.invites_support.MAX_PENDING_REDEMPTIONS_PER_TOKEN", 2)

    response = await client.post(
        f"/api/v1/invites/{invite.token}/accept",
        headers=headers(applicant),
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "pending"
    pending_count = await db.scalar(
        select(func.count()).select_from(RoomInviteRedemption).where(
            RoomInviteRedemption.token == invite.token,
            RoomInviteRedemption.status == "pending",
        )
    )
    assert pending_count == 3


def _routine(routine_id: str) -> dict:
    return {
        "id": routine_id,
        "name": "daily review",
        "seat_ref": "seat-1",
        "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9},
        "mode": "execute",
        "enabled": True,
        "max_runs_per_day": 1,
        "output_kind": "conclusion",
    }


@seed(17021)
@settings(max_examples=24, database=None, deadline=None)
@given(
    invisible=st.sampled_from("\u034f\u180b\ufe0f\U000e0100"),
    prefix=st.text(alphabet="abc", min_size=1, max_size=8),
    suffix=st.text(alphabet="abc", max_size=8),
)
def test_machine_metadata_identifiers_reject_invisible_unicode_modifiers(
    invisible: str,
    prefix: str,
    suffix: str,
):
    identifier = prefix + invisible + suffix

    with pytest.raises(HTTPException):
        validate_routines([_routine(identifier)])

    correction = {
        "title": "valid title",
        "rule_text": "valid bounded rule",
        "author_id": identifier,
    }
    with pytest.raises(HTTPException):
        _validate_house_rules({"corrections": [correction]})

    with pytest.raises(HTTPException):
        validate_room_settings_payload({"template_key": identifier})


@pytest.mark.asyncio
async def test_knowledge_list_hot_path_uses_exactly_three_selects(client, db):
    require_postgresql(db)
    owner, room = await seed_room(db, "knowledge-sql", transport="hub")
    db.add(KnowledgeDoc(
        id=str(uuid.uuid4()),
        room_id=room.id,
        title="wave170 document",
        content="bounded content",
        author_id=owner.id,
    ))
    await db.commit()

    with capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/docs",
            headers=headers(owner),
        )

    assert response.status_code == 200, response.text
    reads = [sql for sql in statements if sql.lstrip().upper().startswith(("SELECT", "WITH"))]
    assert len(reads) == 3, reads


@pytest.mark.asyncio
async def test_accept_invite_pending_hot_path_uses_exactly_nine_selects(client, db):
    require_postgresql(db)
    owner, room = await seed_room(db, "accept-sql")
    invite = await seed_invite(db, room, owner, "accept-sql", requires_approval=True)
    applicant = make_user("accept-sql-applicant")
    db.add(applicant)
    await db.commit()

    with capture_sql() as statements:
        response = await client.post(
            f"/api/v1/invites/{invite.token}/accept",
            headers=headers(applicant),
        )

    assert response.status_code == 200, response.text
    reads = [sql for sql in statements if sql.lstrip().upper().startswith(("SELECT", "WITH"))]
    # Wave 194B merged _ensure_invite_member_removal_clear from 2 -> 1 SELECT (9 -> 8 total).
    assert len(reads) == 8, reads
    locked_invites = [sql for sql in reads if sql.lstrip().startswith("WITH pending_invite_write_lock")]
    assert len(locked_invites) == 1, reads
    assert "revoked_at" in locked_invites[0]
    assert "FOR UPDATE" in locked_invites[0]
