"""Wave 86B auth, room-permission and CRUD concurrency boundaries.

These gates run only against real PostgreSQL and real Redis.  They exercise
observable API behavior: account uniqueness, fail-closed room authorization,
owner preservation, deletion races, and session revocation boundaries.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from types import SimpleNamespace

import pytest
import redis
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from _signing import new_wallet, signed_proof
from conftest import engine as test_engine, test_session

from app.agent.identity import comparison_identity
from app.auth import routes as auth_routes
from app.config import Settings, get_settings
from app.core.security import create_access_token, verify_password
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 86B boundaries require real PostgreSQL",
    ),
]

PBT_SETTINGS = {
    "deadline": None,
    "derandomize": True,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}


def _forwarded_ip() -> str:
    value = uuid.uuid4().int
    return f"100.{1 + (value >> 8) % 250}.{1 + (value >> 16) % 250}.{1 + (value >> 24) % 250}"


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w86{label}{uuid.uuid4().hex[:10]}",
        display_name=f"wave86 {label}",
        user_type="human",
    )


async def _register(client, username: str, password: str = "wave86-secret-123"):
    return await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": password, "display_name": "Wave 86B"},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )


async def _seed_room_security_fixture(db) -> SimpleNamespace:
    actors = {
        name: _user(name)
        for name in ("owner", "ownerb", "viewer", "member", "outsider", "removed", "crossmember", "invitee")
    }
    db.add_all(actors.values())
    await db.flush()
    marker = f"w86-sensitive-{uuid.uuid4().hex[:12]}"
    room = Room(
        id=str(uuid.uuid4()),
        name=marker,
        description="wave86 cross-room boundary",
        transport="xmtp",
        created_by=actors["owner"].id,
    )
    other_room = Room(
        id=str(uuid.uuid4()),
        name=f"w86-other-{uuid.uuid4().hex[:12]}",
        transport="xmtp",
        created_by=actors["owner"].id,
    )
    db.add_all([room, other_room])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=actors["owner"].id, role="owner", invited_by=actors["owner"].id),
        RoomPermission(room_id=room.id, user_id=actors["ownerb"].id, role="owner", invited_by=actors["owner"].id),
        RoomPermission(room_id=room.id, user_id=actors["viewer"].id, role="viewer", invited_by=actors["owner"].id),
        RoomPermission(room_id=room.id, user_id=actors["member"].id, role="member", invited_by=actors["owner"].id),
        RoomPermission(room_id=room.id, user_id=actors["removed"].id, role="member", invited_by=actors["owner"].id),
        RoomPermission(room_id=other_room.id, user_id=actors["owner"].id, role="owner", invited_by=actors["owner"].id),
        RoomPermission(room_id=other_room.id, user_id=actors["crossmember"].id, role="member", invited_by=actors["owner"].id),
    ])
    await db.commit()
    return SimpleNamespace(actors=actors, room=room, other_room=other_room, marker=marker)


async def _room_state(room_id: str):
    async with test_session() as check:
        room = await check.get(Room, room_id)
        rows = (await check.execute(
            select(RoomPermission.user_id, RoomPermission.role, RoomPermission.xmtp_address)
            .where(RoomPermission.room_id == room_id)
            .order_by(RoomPermission.user_id)
        )).all()
        if room is None:
            return None
        return (
            room.is_active,
            room.settings_version,
            room.settings_json,
            room.xmtp_group_id,
            tuple((user_id, role, xmtp_address) for user_id, role, xmtp_address in rows),
        )


def _assert_no_leak(response, marker: str = "", allow_unavailable: bool = False) -> None:
    if not (allow_unavailable and response.status_code == 503):
        assert response.status_code < 500, response.text
    lowered = response.text.lower()
    assert "traceback" not in lowered
    assert "internal server error" not in lowered
    assert get_settings().auth_secret_key not in response.text
    assert "pbkdf2_sha256" not in lowered
    if marker:
        assert marker not in response.text


def _write_rows(fixture: SimpleNamespace, headers: dict[str, str], group_suffix: str = ""):
    room_id = fixture.room.id
    actors = fixture.actors
    return [
        (
            "settings",
            "PATCH",
            f"/api/v1/rooms/{room_id}/settings",
            {"headers": headers, "json": {"settings": {"template_key": "wave86b"}}},
        ),
        (
            "invite",
            "POST",
            f"/api/v1/rooms/{room_id}/invite",
            {"headers": headers, "json": {"username": actors["invitee"].username, "role": "viewer"}},
        ),
        (
            "role",
            "PUT",
            f"/api/v1/rooms/{room_id}/role",
            {"headers": headers, "json": {"user_id": actors["member"].id, "role": "viewer"}},
        ),
        (
            "remove",
            "DELETE",
            f"/api/v1/rooms/{room_id}/members/{actors['member'].id}",
            {"headers": headers},
        ),
        ("delete", "DELETE", f"/api/v1/rooms/{room_id}", {"headers": headers}),
        (
            "bind",
            "POST",
            f"/api/v1/rooms/{room_id}/xmtp-binding",
            {"headers": headers, "json": {"xmtp_group_id": f"w86-group-{group_suffix}{uuid.uuid4().hex[:8]}"}},
        ),
    ]


async def _run_rows(client, rows):
    responses = await asyncio.gather(*(
        client.request(method, path, **kwargs)
        for _name, method, path, kwargs in rows
    ))
    return [(row[0], response) for row, response in zip(rows, responses)]


async def test_wave86b_infrastructure_is_real_postgresql_at_least_16_and_real_redis():
    assert test_engine.dialect.name == "postgresql"
    async with test_engine.connect() as conn:
        version_num = await conn.scalar(text("SHOW server_version_num"))
    assert int(version_num) // 10000 >= 16

    redis_url = os.environ.get("MAPR_TEST_REDIS_URL")
    assert redis_url, "MAPR_TEST_REDIS_URL must select the dedicated test Redis database"
    client = redis.Redis.from_url(redis_url, socket_timeout=1, socket_connect_timeout=1)
    try:
        assert client.ping() is True
    finally:
        client.close()


async def test_concurrent_username_registration_variants_create_exactly_one_account(client):
    base = f"w86u{uuid.uuid4().hex[:8]}_x"
    names = [base, base.upper(), base.replace("_x", "-x")]

    responses = await asyncio.gather(*(_register(client, name) for name in names))
    codes = sorted(response.status_code for response in responses)

    assert codes == [200, 409, 409], [(response.status_code, response.text) for response in responses]
    async with test_session() as check:
        count = await check.scalar(
            select(func.count()).select_from(User).where(User.comparison_username == comparison_identity(base))
        )
    assert count == 1


async def test_concurrent_email_registration_consumes_one_otp_and_creates_one_account(client, monkeypatch):
    cfg = Settings(
        environment="test",
        auth_secret_key="test-secret-key-with-plenty-of-entropy-123456",
        email_provider="console",
        email_from_address="noreply@example.com",
        email_from_name="MAPR Test",
    )
    monkeypatch.setattr(auth_routes, "get_settings", lambda: cfg)
    local = f"w86mail{uuid.uuid4().hex[:10]}"
    email = f"{local}@example.com"
    sent = await client.post(
        "/api/v1/auth/email/send-code",
        json={"email": f"  {local}@Example.COM  ", "purpose": "register"},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert sent.status_code == 200, sent.text
    from app.auth.email_otp import TEST_EMAIL_OUTBOX
    code = TEST_EMAIL_OUTBOX[-1]["code"]

    async def register_email(variant: str):
        return await client.post(
            "/api/v1/auth/email/register",
            json={"email": variant, "code": code, "password": "wave86-email-secret"},
            headers={"X-Forwarded-For": _forwarded_ip()},
        )

    responses = await asyncio.gather(
        register_email(email),
        register_email(f" {local.upper()}@EXAMPLE.COM "),
    )
    codes = sorted(response.status_code for response in responses)
    assert codes[0] == 200, [(response.status_code, response.text) for response in responses]
    assert codes[1] in {400, 409}, [(response.status_code, response.text) for response in responses]
    assert all(response.status_code < 500 for response in responses)
    async with test_session() as check:
        count = await check.scalar(
            select(func.count()).select_from(User).where(User.normalized_email == email)
        )
    assert count == 1


async def test_login_rate_limit_cannot_be_bypassed_by_case_or_outer_whitespace(client):
    suffix = uuid.uuid4().hex[:8]
    username = f"W86Rate{suffix}"
    password = "wave86-rate-secret"
    registered = await _register(client, username, password)
    assert registered.status_code == 200, registered.text

    variants = [
        username.lower(),
        username.upper(),
        f" {username.lower()}",
        f"{username.upper()}\t",
        username.casefold(),
    ]
    for variant in variants:
        response = await client.post(
            "/api/v1/auth/login",
            json={"username": variant, "password": "wrong-password"},
            headers={"X-Forwarded-For": _forwarded_ip()},
        )
        assert response.status_code == 401, response.text

    blocked = await client.post(
        "/api/v1/auth/login",
        json={"username": f" {username.upper()} ", "password": password},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert blocked.status_code == 429, blocked.text
    _assert_no_leak(blocked)


async def test_cross_room_viewer_member_outsider_crossmember_and_removed_boundaries(client, db):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors

    for actor_name in ("viewer", "member", "outsider", "crossmember"):
        before = await _room_state(fixture.room.id)
        results = await _run_rows(client, _write_rows(fixture, _headers(actors[actor_name]), actor_name))
        for name, response in results:
            assert response.status_code in {403, 404}, (actor_name, name, response.status_code, response.text)
            _assert_no_leak(response, fixture.marker)
        assert await _room_state(fixture.room.id) == before

    for actor_name in ("viewer", "member"):
        read = await client.get(f"/api/v1/rooms/{fixture.room.id}", headers=_headers(actors[actor_name]))
        assert read.status_code == 200, (actor_name, read.text)
        perms = await client.get(f"/api/v1/rooms/{fixture.room.id}/permissions", headers=_headers(actors[actor_name]))
        assert perms.status_code == 200, (actor_name, perms.text)

    for actor_name in ("outsider", "crossmember"):
        read = await client.get(f"/api/v1/rooms/{fixture.room.id}", headers=_headers(actors[actor_name]))
        assert read.status_code == 403, (actor_name, read.text)
        _assert_no_leak(read, fixture.marker)
        perms = await client.get(f"/api/v1/rooms/{fixture.room.id}/permissions", headers=_headers(actors[actor_name]))
        assert perms.status_code == 403, (actor_name, perms.text)
        _assert_no_leak(perms, fixture.marker)

    crossmember_rooms = await client.get("/api/v1/rooms", headers=_headers(actors["crossmember"]))
    assert crossmember_rooms.status_code == 200, crossmember_rooms.text
    visible_ids = {row["id"] for row in crossmember_rooms.json()["rooms"]}
    assert fixture.other_room.id in visible_ids
    assert fixture.room.id not in visible_ids

    removed = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/members/{actors['removed'].id}",
        headers=_headers(actors["owner"]),
    )
    assert removed.status_code == 200, removed.text
    before = await _room_state(fixture.room.id)
    removed_results = await _run_rows(client, _write_rows(fixture, _headers(actors["removed"]), "removed"))
    for name, response in removed_results:
        assert response.status_code in {403, 404}, (name, response.status_code, response.text)
        _assert_no_leak(response, fixture.marker)
    assert await _room_state(fixture.room.id) == before
    removed_read = await client.get(f"/api/v1/rooms/{fixture.room.id}", headers=_headers(actors["removed"]))
    assert removed_read.status_code == 403, removed_read.text
    _assert_no_leak(removed_read, fixture.marker)


async def test_unique_owner_cannot_be_demoted_or_removed_and_concurrent_transitions_keep_one(client, db):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors

    first = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/role",
        headers=_headers(actors["owner"]),
        json={"user_id": actors["ownerb"].id, "role": "member"},
    )
    assert first.status_code == 200, first.text
    self_demote = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/role",
        headers=_headers(actors["owner"]),
        json={"user_id": actors["owner"].id, "role": "member"},
    )
    assert self_demote.status_code == 400, self_demote.text
    self_remove = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/members/{actors['owner'].id}",
        headers=_headers(actors["owner"]),
    )
    assert self_remove.status_code == 400, self_remove.text

    owner_count = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.role == "owner",
        )
    )
    assert owner_count == 1

    promote = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/role",
        headers=_headers(actors["owner"]),
        json={"user_id": actors["ownerb"].id, "role": "owner"},
    )
    assert promote.status_code == 200, promote.text
    first_demote, second_demote = await asyncio.gather(
        client.put(
            f"/api/v1/rooms/{fixture.room.id}/role",
            headers=_headers(actors["owner"]),
            json={"user_id": actors["ownerb"].id, "role": "member"},
        ),
        client.put(
            f"/api/v1/rooms/{fixture.room.id}/role",
            headers=_headers(actors["ownerb"]),
            json={"user_id": actors["owner"].id, "role": "member"},
        ),
    )
    assert sorted([first_demote.status_code, second_demote.status_code]) in ([200, 400], [200, 403]), (
        first_demote.text,
        second_demote.text,
    )
    owner_count = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.role == "owner",
        )
    )
    assert owner_count == 1


async def test_concurrent_owner_removals_keep_exactly_one_owner(client, db):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors
    first_remove, second_remove = await asyncio.gather(
        client.delete(
            f"/api/v1/rooms/{fixture.room.id}/members/{actors['ownerb'].id}",
            headers=_headers(actors["owner"]),
        ),
        client.delete(
            f"/api/v1/rooms/{fixture.room.id}/members/{actors['owner'].id}",
            headers=_headers(actors["ownerb"]),
        ),
    )
    assert sorted([first_remove.status_code, second_remove.status_code]) == [200, 403], (
        first_remove.text,
        second_remove.text,
    )
    owner_count = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.role == "owner",
        )
    )
    assert owner_count == 1


async def test_concurrent_duplicate_invite_has_one_winner_without_500(client, db):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors
    responses = await asyncio.gather(*[
        client.post(
            f"/api/v1/rooms/{fixture.room.id}/invite",
            headers=_headers(actors[actor_name]),
            json={"username": actors["invitee"].username, "role": "viewer"},
        )
        for actor_name in ("owner", "ownerb", "owner")
    ])
    assert sorted(response.status_code for response in responses) == [200, 409, 409], [
        (response.status_code, response.text) for response in responses
    ]
    count = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.user_id == actors["invitee"].id,
        )
    )
    assert count == 1


async def test_deleted_room_read_write_and_repeated_delete_fail_closed(client, db):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors
    deleted = await client.delete(f"/api/v1/rooms/{fixture.room.id}", headers=_headers(actors["owner"]))
    assert deleted.status_code == 200, deleted.text
    before = await _room_state(fixture.room.id)
    assert before[0] is False

    rows = [
        ("read", "GET", f"/api/v1/rooms/{fixture.room.id}", {"headers": _headers(actors["owner"])}),
        ("permissions", "GET", f"/api/v1/rooms/{fixture.room.id}/permissions", {"headers": _headers(actors["owner"])}),
        *_write_rows(fixture, _headers(actors["owner"]), "after-delete"),
    ]
    results = await _run_rows(client, rows)
    for name, response in results:
        assert response.status_code in {403, 404}, (name, response.status_code, response.text)
        _assert_no_leak(response, fixture.marker)
    assert await _room_state(fixture.room.id) == before


async def test_deleted_room_cannot_accept_member_address_binding(client, db):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors
    account = new_wallet()
    proof = await signed_proof(client, "bind-address", fixture.room.id, account)

    deleted = await client.delete(f"/api/v1/rooms/{fixture.room.id}", headers=_headers(actors["owner"]))
    assert deleted.status_code == 200, deleted.text
    response = await client.put(
        f"/api/v1/rooms/{fixture.room.id}/members/me/xmtp-address",
        headers=_headers(actors["member"]),
        json={"xmtp_address": account.address, **proof},
    )
    assert response.status_code in {403, 404}, response.text
    _assert_no_leak(response, fixture.marker)
    async with test_session() as check:
        bound = await check.scalar(
            select(RoomPermission.xmtp_address).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.user_id == actors["member"].id,
            )
        )
    assert bound is None


async def test_concurrent_delete_and_owner_loss_cannot_both_succeed(client, db, monkeypatch):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors
    original_get = AsyncSession.get
    original_commit = AsyncSession.commit
    delete_session = None
    entered_commit = asyncio.Event()
    release_commit = asyncio.Event()

    async def capture_room_session(session, entity, ident, **kwargs):
        nonlocal delete_session
        result = await original_get(session, entity, ident, **kwargs)
        if entity is Room and ident == fixture.room.id and delete_session is None:
            delete_session = session
        return result

    async def pause_delete_commit(session):
        if session is delete_session and not entered_commit.is_set():
            entered_commit.set()
            await release_commit.wait()
        return await original_commit(session)

    monkeypatch.setattr(AsyncSession, "get", capture_room_session)
    monkeypatch.setattr(AsyncSession, "commit", pause_delete_commit)

    delete_task = asyncio.create_task(client.delete(
        f"/api/v1/rooms/{fixture.room.id}",
        headers=_headers(actors["owner"]),
    ))
    await asyncio.wait_for(entered_commit.wait(), 3)
    demote_task = asyncio.create_task(client.put(
        f"/api/v1/rooms/{fixture.room.id}/role",
        headers=_headers(actors["ownerb"]),
        json={"user_id": actors["owner"].id, "role": "member"},
    ))
    try:
        await asyncio.wait_for(asyncio.shield(demote_task), 0.35)
    except asyncio.TimeoutError:
        pass
    release_commit.set()
    delete_response, demote_response = await asyncio.gather(delete_task, demote_task)

    assert delete_response.status_code < 500, delete_response.text
    assert demote_response.status_code < 500, demote_response.text
    assert not (delete_response.status_code == 200 and demote_response.status_code == 200), (
        "owner loss and deletion both succeeded; the delete used a stale authorization snapshot",
        delete_response.text,
        demote_response.text,
    )
    assert delete_response.status_code in {200, 400, 403, 404, 409}, delete_response.text
    assert demote_response.status_code in {200, 400, 403, 404, 409}, demote_response.text


async def test_concurrent_delete_with_room_writes_never_500_and_late_operations_close(client, db):
    for round_index in range(4):
        fixture = await _seed_room_security_fixture(db)
        actors = fixture.actors
        responses = await asyncio.gather(
            client.delete(f"/api/v1/rooms/{fixture.room.id}", headers=_headers(actors["owner"])),
            client.patch(
                f"/api/v1/rooms/{fixture.room.id}/settings",
                headers=_headers(actors["owner"]),
                json={"settings": {"template_key": f"wave86-race-{round_index}"}},
            ),
            client.post(
                f"/api/v1/rooms/{fixture.room.id}/invite",
                headers=_headers(actors["ownerb"]),
                json={"username": actors["invitee"].username, "role": "viewer"},
            ),
            client.put(
                f"/api/v1/rooms/{fixture.room.id}/role",
                headers=_headers(actors["ownerb"]),
                json={"user_id": actors["member"].id, "role": "viewer"},
            ),
        )
        assert all(response.status_code < 500 for response in responses), [
            (response.status_code, response.text) for response in responses
        ]
        async with test_session() as check:
            is_active = await check.scalar(select(Room.is_active).where(Room.id == fixture.room.id))
        assert is_active is False

        late_write = await client.patch(
            f"/api/v1/rooms/{fixture.room.id}/settings",
            headers=_headers(actors["owner"]),
            json={"settings": {"template_key": "wave86-too-late"}},
        )
        assert late_write.status_code in {403, 404}, late_write.text
        _assert_no_leak(late_write, fixture.marker)


async def test_revoke_other_sessions_blocks_old_room_writes_immediately(client):
    password = "wave86-session-secret"
    username = f"w86sess{uuid.uuid4().hex[:8]}"
    registered = await _register(client, username, password)
    assert registered.status_code == 200, registered.text
    old_headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    login = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert login.status_code == 200, login.text
    current_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    created = await client.post("/api/v1/rooms", headers=current_headers, json={"name": f"w86 session {uuid.uuid4().hex[:6]}"})
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]

    revoked = await client.post("/api/v1/auth/revoke-other-sessions", headers=current_headers)
    assert revoked.status_code == 200, revoked.text
    old_write = await client.patch(
        f"/api/v1/rooms/{room_id}/settings",
        headers=old_headers,
        json={"settings": {"template_key": "revoked-session"}},
    )
    assert old_write.status_code == 401, old_write.text
    _assert_no_leak(old_write)
    current_write = await client.patch(
        f"/api/v1/rooms/{room_id}/settings",
        headers=current_headers,
        json={"settings": {"template_key": "current-session"}},
    )
    assert current_write.status_code == 200, current_write.text


async def test_change_password_revokes_other_sessions_and_never_leaks_secret_material(client):
    old_password = "wave86-old-password"
    new_password = "wave86-new-password"
    username = f"w86pass{uuid.uuid4().hex[:8]}"
    registered = await _register(client, username, old_password)
    assert registered.status_code == 200, registered.text
    old_headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    login = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": old_password},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert login.status_code == 200, login.text
    current_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    created = await client.post("/api/v1/rooms", headers=current_headers, json={"name": f"w86 password {uuid.uuid4().hex[:6]}"})
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]

    wrong_current = await client.post(
        "/api/v1/auth/change-password",
        headers=current_headers,
        json={"current_password": "not-the-password", "new_password": new_password},
    )
    assert wrong_current.status_code in {400, 401, 403}, wrong_current.text
    _assert_no_leak(wrong_current)

    changed = await client.post(
        "/api/v1/auth/change-password",
        headers=current_headers,
        json={"current_password": old_password, "new_password": new_password},
    )
    assert changed.status_code == 200, changed.text
    _assert_no_leak(changed)

    old_write = await client.patch(
        f"/api/v1/rooms/{room_id}/settings",
        headers=old_headers,
        json={"settings": {"template_key": "password-old-session"}},
    )
    assert old_write.status_code == 401, old_write.text
    _assert_no_leak(old_write)
    current_still_valid = await client.get("/api/v1/auth/me", headers=current_headers)
    assert current_still_valid.status_code == 200, current_still_valid.text

    old_login = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": old_password},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert old_login.status_code == 401, old_login.text
    new_login = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": new_password},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert new_login.status_code == 200, new_login.text


async def test_change_password_does_not_mutate_when_revocation_store_is_unavailable(client, monkeypatch):
    old_password = "wave86-unavailable-old"
    new_password = "wave86-unavailable-new"
    username = f"w86unavail{uuid.uuid4().hex[:8]}"
    registered = await _register(client, username, old_password)
    assert registered.status_code == 200, registered.text
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    user_id = registered.json()["user"]["id"]

    monkeypatch.setattr(auth_routes, "revoke_other_sessions", lambda _user_id, _sid: False)
    changed = await client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"current_password": old_password, "new_password": new_password},
    )
    assert changed.status_code == 503, changed.text
    _assert_no_leak(changed, allow_unavailable=True)
    async with test_session() as check:
        user = await check.get(User, user_id)
    assert user is not None
    assert verify_password(old_password, user.password_hash)

    old_login = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": old_password},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert old_login.status_code == 200, old_login.text


@st.composite
def _unauthorized_write_sequence(draw):
    actors = st.sampled_from(("viewer", "member", "outsider", "crossmember", "removed"))
    operations = st.sampled_from(("settings", "invite", "role", "remove", "delete", "bind"))
    return draw(st.lists(st.tuples(actors, operations), min_size=1, max_size=4))


@pytest.mark.asyncio
@given(sequence=_unauthorized_write_sequence())
@hypothesis_settings(max_examples=8, **PBT_SETTINGS)
async def test_hypothesis_unauthorized_room_write_sequences_never_mutate_or_leak(client, db, sequence):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors
    removed = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/members/{actors['removed'].id}",
        headers=_headers(actors["owner"]),
    )
    assert removed.status_code == 200, removed.text
    before = await _room_state(fixture.room.id)

    row_by_operation = {row[0]: row for row in _write_rows(fixture, {}, "hyp")}
    for actor_name, operation in sequence:
        _name, method, path, kwargs = row_by_operation[operation]
        kwargs = {**kwargs, "headers": _headers(actors[actor_name])}
        response = await client.request(method, path, **kwargs)
        assert response.status_code in {403, 404}, (actor_name, operation, response.status_code, response.text)
        _assert_no_leak(response, fixture.marker)
        assert await _room_state(fixture.room.id) == before, (actor_name, operation, response.text)
