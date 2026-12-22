"""Wave 92B auth, permission, search, bootstrap, and binding invariants."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select, text

from conftest import engine as test_engine, test_session

from app.chat.models import Message
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import ensure_room_role


pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(test_engine.dialect.name != "postgresql", reason="Wave 92B requires real PostgreSQL"),
]

PBT_SETTINGS = {
    "deadline": None,
    "derandomize": True,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str, *, user_type: str = "human") -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w92{label}{uuid.uuid4().hex[:10]}",
        display_name=f"wave92 {label}",
        user_type=user_type,
    )


async def _seed_room(db, *, transport="hub") -> SimpleNamespace:
    owner = _user("owner")
    member = _user("member")
    outsider = _user("outsider")
    db.add_all([owner, member, outsider])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w92-room-{uuid.uuid4().hex[:10]}",
        transport=transport,
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id),
        RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id),
    ])
    await db.commit()
    return SimpleNamespace(owner=owner, member=member, outsider=outsider, room=room)


async def test_wave92b_infrastructure_is_real_pg16plus_and_real_redis():
    assert test_engine.dialect.name == "postgresql"
    async with test_engine.connect() as conn:
        version_num = await conn.scalar(text("SHOW server_version_num"))
    assert int(version_num) // 10000 >= 16

    import os
    import redis
    redis_url = os.environ.get("MAPR_TEST_REDIS_URL")
    assert redis_url, "MAPR_TEST_REDIS_URL must select the dedicated test Redis database"
    client = redis.Redis.from_url(redis_url, socket_timeout=1, socket_connect_timeout=1)
    try:
        assert client.ping() is True
        info = client.info("server")
        assert int(str(info["redis_version"]).split(".", 1)[0]) >= 7
    finally:
        client.close()


async def test_search_pagination_offset_and_total_count_are_real(client, db):
    fixture = await _seed_room(db)
    for index in range(3):
        db.add(Message(
            room_id=fixture.room.id,
            sender_id=fixture.owner.id,
            sender_type="human",
            sender_name="owner",
            content=f"needle exact {index}",
        ))
    await db.commit()

    first = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/messages/search",
        headers=_headers(fixture.owner),
        params={"q": "needle exact", "limit": 2, "offset": 0},
    )
    second = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/messages/search",
        headers=_headers(fixture.owner),
        params={"q": "needle exact", "limit": 2, "offset": 2},
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["total"] == 3
    assert second.json()["total"] == 3
    first_ids = [row["id"] for row in first.json()["results"]]
    second_ids = [row["id"] for row in second.json()["results"]]
    assert len(first_ids) == 2
    assert len(second_ids) == 1
    assert set(first_ids).isdisjoint(second_ids)


async def test_bootstrap_pending_redemptions_are_bounded_to_newest_50(client, db):
    fixture = await _seed_room(db, transport="xmtp")
    invite = RoomInvite(
        token=f"w92invite{uuid.uuid4().hex[:12]}",
        room_id=fixture.room.id,
        created_by=fixture.owner.id,
        proposed_scopes=[],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        max_uses=100,
        requires_approval=True,
        role="member",
    )
    db.add(invite)
    base = datetime.now(timezone.utc)
    redemptions = []
    for index in range(60):
        applicant = _user(f"applicant{index}")
        db.add(applicant)
        await db.flush()
        row = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=applicant.id,
            expires_at=invite.expires_at,
            created_at=base - timedelta(seconds=index),
        )
        redemptions.append(row)
        db.add(row)
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/bootstrap",
        headers=_headers(fixture.owner),
    )
    assert response.status_code == 200, response.text
    pending = response.json()["pending_redemptions"]
    assert len(pending) == 50
    assert [row["id"] for row in pending] == [row.id for row in redemptions[:50]]


async def test_agent_binding_input_shape_is_validated_at_the_boundary(client, db):
    owner = _user("bindingowner")
    agent = _user("bindingagent", user_type="agent")
    db.add_all([owner, agent])
    await db.commit()
    owner_headers = _headers(owner)
    agent_headers = _headers(agent)

    invalid_invitations = [
        {"target_agent_username": "x" * 1025},
        {"target_agent_username": "agent\x01name"},
        {"target_agent_user_id": "x" * 1025},
    ]
    for payload in invalid_invitations:
        response = await client.post("/api/v1/agent-bindings/invitations", headers=owner_headers, json=payload)
        assert response.status_code == 422, (payload, response.status_code, response.text)

    overlong_code = await client.post(
        "/api/v1/agent-bindings/claim",
        headers=agent_headers,
        json={"code": "x" * 129},
    )
    assert overlong_code.status_code == 422, overlong_code.text


async def test_removed_member_loses_search_and_bootstrap_immediately(client, db):
    fixture = await _seed_room(db)
    removed = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/members/{fixture.member.id}",
        headers=_headers(fixture.owner),
    )
    assert removed.status_code == 200, removed.text
    member_headers = _headers(fixture.member)
    search = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/messages/search",
        headers=member_headers,
        params={"q": "anything"},
    )
    bootstrap = await client.get(f"/api/v1/rooms/{fixture.room.id}/bootstrap", headers=member_headers)
    assert search.status_code == 403, search.text
    assert bootstrap.status_code == 403, bootstrap.text


async def test_concurrent_owner_demotions_never_leave_orphan_room(client, db):
    fixture = await _seed_room(db, transport="xmtp")
    second = _user("ownersecond")
    db.add(second)
    await db.flush()
    db.add(RoomPermission(room_id=fixture.room.id, user_id=second.id, role="owner", invited_by=fixture.owner.id))
    await db.commit()

    first, second_response = await asyncio.gather(
        client.put(
            f"/api/v1/rooms/{fixture.room.id}/role",
            headers=_headers(fixture.owner),
            json={"user_id": second.id, "role": "member"},
        ),
        client.put(
            f"/api/v1/rooms/{fixture.room.id}/role",
            headers=_headers(second),
            json={"user_id": fixture.owner.id, "role": "member"},
        ),
    )
    assert first.status_code < 500 and second_response.status_code < 500
    async with test_session() as check:
        owners = await check.scalar(
            select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.role == "owner",
            )
        )
    assert owners == 1


@st.composite
def _wildcard_text(draw):
    return draw(st.text(alphabet=st.sampled_from("abXYZ%_\\"), min_size=1, max_size=18))


@pytest.mark.asyncio
@given(query=_wildcard_text())
@hypothesis_settings(max_examples=20, **PBT_SETTINGS)
async def test_hypothesis_search_treats_like_wildcards_as_literal_text(client, db, query):
    fixture = await _seed_room(db)
    exact = f"prefix{query}suffix"
    noise = "prefix" + query.replace("%", "X").replace("_", "Y").replace("\\", "Z") + "suffix"
    if noise == exact:
        noise += "noise"
    db.add_all([
        Message(room_id=fixture.room.id, sender_id=fixture.owner.id, sender_type="human", sender_name="owner", content=exact),
        Message(room_id=fixture.room.id, sender_id=fixture.owner.id, sender_type="human", sender_name="owner", content=noise),
    ])
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{fixture.room.id}/messages/search",
        headers=_headers(fixture.owner),
        params={"q": query, "limit": 100},
    )
    assert response.status_code == 200, response.text
    rows = response.json()["results"]
    folded = query.casefold()
    assert any(row["content"] == exact for row in rows)
    assert all(folded in (row["content"] or "").casefold() or folded in (row["sender_name"] or "").casefold() for row in rows)


@pytest.mark.asyncio
@given(
    actor_role=st.sampled_from(("viewer", "member", "owner")),
    required_role=st.sampled_from(("viewer", "member", "owner")),
)
@hypothesis_settings(max_examples=9, **PBT_SETTINGS)
async def test_hypothesis_permission_role_order_is_total_and_exact(actor_role, required_role):
    room = SimpleNamespace(is_active=True)
    permission = SimpleNamespace(role=actor_role)
    rank = {"viewer": 0, "member": 1, "owner": 2}
    if rank[actor_role] >= rank[required_role]:
        assert ensure_room_role(room, permission, required_role) is permission
    else:
        with pytest.raises(Exception):
            ensure_room_role(room, permission, required_role)


@pytest.mark.asyncio
@given(
    email_len=st.integers(min_value=255, max_value=300),
    password_len=st.integers(min_value=129, max_value=160),
)
@hypothesis_settings(max_examples=4, **PBT_SETTINGS)
async def test_hypothesis_overlong_auth_inputs_are_clean_client_errors(client, email_len, password_len):
    email = "a" * (email_len - 12) + "@example.com"
    responses = await asyncio.gather(
        client.post("/api/v1/auth/email/send-code", json={"email": email, "purpose": "register"}),
        client.post("/api/v1/auth/register", json={
            "username": f"w92long{uuid.uuid4().hex[:8]}",
            "password": "p" * password_len,
            "display_name": "Wave92",
        }),
    )
    assert all(400 <= response.status_code < 500 for response in responses), [
        (response.status_code, response.text) for response in responses
    ]
