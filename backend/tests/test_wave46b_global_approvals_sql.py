"""Wave 46B cross-room approval-center SQL ratchets."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import Engine, event
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User


@contextmanager
def capture_sql():
    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def seed_approval_center_fixture(db, label: str, *, room_count: int, pending_per_room: int):
    now = datetime.now(timezone.utc)
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w46-{label}-owner-{uuid.uuid4().hex[:8]}",
        display_name=f"w46 {label} owner",
        user_type="human",
    )
    foreign_owner = User(
        id=str(uuid.uuid4()),
        username=f"w46-{label}-foreign-{uuid.uuid4().hex[:8]}",
        display_name=f"w46 {label} foreign",
        user_type="human",
    )
    db.add_all([owner, foreign_owner])
    await db.flush()

    rooms: list[Room] = []
    redemptions: list[RoomInviteRedemption] = []
    for room_index in range(room_count):
        room = Room(
            id=str(uuid.uuid4()),
            name=f"w46 {label} owned room {room_index}",
            description="approval center metadata",
            created_by=owner.id,
            is_active=True,
            transport="xmtp",
            created_at=now - timedelta(minutes=room_index),
        )
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
        rooms.append(room)

        for redemption_index in range(pending_per_room):
            applicant = User(
                id=str(uuid.uuid4()),
                username=f"w46-{label}-applicant-{room_index}-{redemption_index}-{uuid.uuid4().hex[:6]}",
                display_name=f"Applicant {label} {room_index}-{redemption_index}",
                user_type="human",
            )
            db.add(applicant)
            await db.flush()
            invite = RoomInvite(
                token=f"w46token{label[:4]}{room_index}{redemption_index}{uuid.uuid4().hex[:20]}",
                room_id=room.id,
                created_by=owner.id,
                proposed_scopes=[],
                expires_at=now + timedelta(days=1),
                max_uses=8,
                use_count=0,
                requires_approval=True,
                role="member",
            )
            db.add(invite)
            redemption = RoomInviteRedemption(
                id=str(uuid.uuid4()),
                token=invite.token,
                kind="human",
                status="pending",
                redeemer_user_id=applicant.id,
                expires_at=now + timedelta(hours=12),
                created_at=now - timedelta(seconds=redemption_index),
            )
            db.add(redemption)
            redemptions.append(redemption)

    empty_room = Room(
        id=str(uuid.uuid4()),
        name=f"w46 {label} owned room without pending approvals",
        created_by=owner.id,
        is_active=True,
        transport="xmtp",
    )
    inactive_room = Room(
        id=str(uuid.uuid4()),
        name=f"w46 {label} inactive owned room",
        created_by=owner.id,
        is_active=False,
        transport="xmtp",
    )
    db.add_all([empty_room, inactive_room])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=empty_room.id, user_id=owner.id, role="owner", invited_by=owner.id),
        RoomPermission(room_id=inactive_room.id, user_id=owner.id, role="owner", invited_by=owner.id),
    ])

    foreign_room = Room(
        id=str(uuid.uuid4()),
        name=f"w46 {label} foreign room",
        created_by=foreign_owner.id,
        is_active=True,
        transport="xmtp",
    )
    db.add(foreign_room)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=foreign_room.id, user_id=foreign_owner.id, role="owner", invited_by=foreign_owner.id),
        RoomPermission(room_id=foreign_room.id, user_id=owner.id, role="member", invited_by=foreign_owner.id),
    ])
    foreign_invite = RoomInvite(
        token=f"w46foreign{label[:4]}{uuid.uuid4().hex[:20]}",
        room_id=foreign_room.id,
        created_by=foreign_owner.id,
        proposed_scopes=[],
        expires_at=now + timedelta(days=1),
        max_uses=4,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add(foreign_invite)
    foreign_redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=foreign_invite.token,
        kind="human",
        status="pending",
        redeemer_user_id=foreign_owner.id,
        expires_at=now + timedelta(hours=12),
    )
    db.add(foreign_redemption)
    await db.commit()
    return SimpleNamespace(
        owner=owner,
        foreign_owner=foreign_owner,
        rooms=rooms,
        redemptions=redemptions,
        empty_room=empty_room,
        inactive_room=inactive_room,
        foreign_room=foreign_room,
        foreign_redemption=foreign_redemption,
    )


async def _legacy_fanout_sql_count(client, owner: User) -> int:
    total = 0
    with capture_sql() as rooms_statements:
        rooms_response = await client.get("/api/v1/rooms", headers=_headers(owner))
    assert rooms_response.status_code == 200, rooms_response.text
    total += len(rooms_statements)
    owned_room_ids = [
        room["id"]
        for room in rooms_response.json()["rooms"]
        if room["created_by"] == owner.id
    ]
    for room_id in owned_room_ids:
        with capture_sql() as statements:
            response = await client.get(
                f"/api/v1/rooms/{room_id}/redemptions?status=pending",
                headers=_headers(owner),
            )
        assert response.status_code == 200, response.text
        total += len(statements)
    return total


@pytest.mark.asyncio
async def test_global_pending_approvals_sql_count_is_constant_across_one_and_eight_owned_rooms(client, db):
    small = await seed_approval_center_fixture(db, "sqlsmall", room_count=1, pending_per_room=1)
    large = await seed_approval_center_fixture(db, "sqllarge", room_count=8, pending_per_room=3)

    counts = {}
    legacy_counts = {}
    lengths = {}
    for label, fixture in (("small", small), ("large", large)):
        legacy_counts[label] = await _legacy_fanout_sql_count(client, fixture.owner)
        with capture_sql() as statements:
            response = await client.get("/api/v1/approvals", headers=_headers(fixture.owner))
        assert response.status_code == 200, response.text
        counts[label] = len(statements)
        payload = response.json()
        lengths[label] = payload["count"]

        owned_pending_room_ids = {room.id for room in fixture.rooms}
        expected_visible_room_ids = owned_pending_room_ids | {fixture.empty_room.id, fixture.foreign_room.id}
        expected_redemption_ids = {redemption.id for redemption in fixture.redemptions}
        assert payload["count"] == len(expected_redemption_ids)
        assert {row["id"] for row in payload["redemptions"]} == expected_redemption_ids
        assert {row["redemption_id"] for row in payload["redemptions"]} == expected_redemption_ids
        assert {row["room_id"] for row in payload["redemptions"]} == owned_pending_room_ids
        assert {room["id"] for room in payload["rooms"]} == expected_visible_room_ids
        assert fixture.inactive_room.id not in {room["id"] for room in payload["rooms"]}
        assert all(row["status"] == "pending" for row in payload["redemptions"])
        assert all(row["token"] for row in payload["redemptions"])
        raw = json.dumps(payload, ensure_ascii=False)
        assert fixture.foreign_redemption.id not in raw

    print(
        "global-approvals SQL query counts: "
        f"legacy 1-room={legacy_counts['small']} legacy 8-room={legacy_counts['large']} "
        f"new 1-room={counts['small']} new 8-room={counts['large']}"
    )
    assert legacy_counts["large"] > legacy_counts["small"]
    assert counts == {"small": 3, "large": 3}
    assert lengths == {"small": 1, "large": 24}


@pytest.mark.asyncio
async def test_global_pending_approvals_keep_visible_rooms_without_leaking_owner_queue(client, db):
    fixture = await seed_approval_center_fixture(db, "roles", room_count=2, pending_per_room=2)
    member = User(id=str(uuid.uuid4()), username=f"w46-member-{uuid.uuid4().hex[:8]}", display_name="Member", user_type="human")
    viewer = User(id=str(uuid.uuid4()), username=f"w46-viewer-{uuid.uuid4().hex[:8]}", display_name="Viewer", user_type="human")
    outsider = User(id=str(uuid.uuid4()), username=f"w46-outsider-{uuid.uuid4().hex[:8]}", display_name="Outsider", user_type="human")
    db.add_all([member, viewer, outsider])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=fixture.rooms[0].id, user_id=member.id, role="member", invited_by=fixture.owner.id),
        RoomPermission(room_id=fixture.rooms[0].id, user_id=viewer.id, role="viewer", invited_by=fixture.owner.id),
    ])
    await db.commit()

    owner_response = await client.get("/api/v1/approvals", headers=_headers(fixture.owner))
    assert owner_response.status_code == 200, owner_response.text
    assert owner_response.json()["count"] == 4

    owner_payload = owner_response.json()
    assert {room["id"] for room in owner_payload["rooms"]} == {
        fixture.rooms[0].id,
        fixture.rooms[1].id,
        fixture.empty_room.id,
        fixture.foreign_room.id,
    }

    expected_visible_rooms = {
        fixture.foreign_owner: {fixture.foreign_room.id},
        member: {fixture.rooms[0].id},
        viewer: {fixture.rooms[0].id},
        outsider: set(),
    }
    for user in (fixture.foreign_owner, member, viewer, outsider):
        response = await client.get("/api/v1/approvals", headers=_headers(user))
        assert response.status_code == 200, response.text
        payload = response.json()
        owned_expected = 1 if user == fixture.foreign_owner else 0
        assert payload["count"] == owned_expected
        assert {room["id"] for room in payload["rooms"]} == expected_visible_rooms[user]
        if user == fixture.foreign_owner:
            assert {row["id"] for row in payload["redemptions"]} == {fixture.foreign_redemption.id}
        else:
            assert payload["redemptions"] == []
        raw = json.dumps(payload, ensure_ascii=False)
        assert all(redemption.id not in raw for redemption in fixture.redemptions)
