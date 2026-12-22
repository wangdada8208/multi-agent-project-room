"""Wave 172B auth, membership, repository and aggregate regressions."""

import asyncio
import json
import subprocess
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from hypothesis import given, settings as hypothesis_settings, strategies as st
from sqlalchemy import select, update

from app.api.rooms import encode_room_cursor
from app.auth import email_otp, google_oauth, routes as auth_routes
from app.chat.models import Message
from app.config import get_settings
from app.core import security
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.repository.service import GitService
from conftest import test_session as _test_session
from test_wave157b_home_bootstrap_search_slimming import _capture_sql, _headers, _seed_room, _user


@hypothesis_settings(derandomize=True, database=None, deadline=None)
@given(local=st.text(alphabet="abcXYZ012", min_size=1, max_size=12))
def test_email_preserves_visible_compatibility_normalization(local):
    fullwidth = "".join(chr(ord(char) + 0xFEE0) for char in local)
    assert email_otp.normalize_and_validate_email(f" {fullwidth}＠Example.COM ") == (
        f"{local}@Example.COM", f"{local.lower()}@example.com",
    )


@hypothesis_settings(derandomize=True, database=None, deadline=None)
@given(mark=st.sampled_from(["\u0085", "\u2028", "\u2029", "\u202e", "\u034f", "\u3164"]))
def test_email_rejects_invisible_characters_before_normalization(mark):
    with pytest.raises(HTTPException) as exc:
        email_otp.normalize_and_validate_email(f"{mark}Local@example.com")
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_redis_otp_consumes_once_and_leaves_no_expired_code():
    settings = get_settings()
    redis = await email_otp._get_redis_async(settings)
    if redis is None:
        pytest.skip("Requires real Redis")
    _, email = email_otp.normalize_and_validate_email(f"wave172-{uuid4().hex}@example.com")
    code = await email_otp.issue_email_otp(email, "register", settings)

    async def consume():
        try:
            await email_otp.verify_and_consume_email_otp(email, code, "register", settings)
        except HTTPException as exc:
            return exc.status_code
        return 200

    assert sorted(await asyncio.gather(consume(), consume())) == [200, 400]
    redis_key = email_otp._code_key("register", email)
    assert not await redis.exists(redis_key)

    code = await email_otp.issue_email_otp(email, "login", settings)
    redis_key = email_otp._code_key("login", email)
    assert await redis.ttl(redis_key) > 0
    assert await redis.pexpireat(redis_key, 1)
    with pytest.raises(HTTPException) as exc:
        await email_otp.verify_and_consume_email_otp(email, code, "login", settings)
    assert exc.value.status_code == 400
    assert not await redis.exists(redis_key)


@pytest.mark.asyncio
@pytest.mark.parametrize("kid", ["two words", "\u202ekey", "x" * 256])
async def test_google_rejects_invalid_key_id_before_jwks_lookup(monkeypatch, kid):
    settings = get_settings().model_copy(update={"google_client_id": "wave172-test"})
    monkeypatch.setattr(google_oauth.jwt, "get_unverified_header", lambda _: {"alg": "RS256", "kid": kid})

    async def unexpected_lookup(*args):
        pytest.fail("Invalid key ID reached Google key lookup")

    monkeypatch.setattr(google_oauth, "_get_jwk_for_kid", unexpected_lookup)
    with pytest.raises(HTTPException) as exc:
        await google_oauth.verify_google_id_token("synthetic-token", settings)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_password_change_checks_active_state_after_lock(client, db, monkeypatch):
    account = await _user(db, f"wave172-{uuid4().hex}")
    account.password_hash = security.hash_password("old-password")
    await db.commit()
    lock_user = auth_routes._lock_user_credential_row

    async def deactivate_before_lock(session, user):
        async with _test_session.begin() as other:
            await other.execute(update(User).where(User.id == user.id).values(is_active=False))
        return await lock_user(session, user)

    monkeypatch.setattr(auth_routes, "_lock_user_credential_row", deactivate_before_lock)
    response = await client.post("/api/v1/auth/change-password", headers=_headers(account), json={
        "current_password": "old-password", "new_password": "new-password",
    })
    assert response.status_code == 401
    await db.refresh(account)
    assert not account.is_active
    assert security.verify_password("old-password", account.password_hash)


def test_redis_revocation_mirrors_fractional_cutoff(monkeypatch):
    redis = security._get_redis_sync()
    if redis is None:
        pytest.skip("Requires real Redis")
    user_id = str(uuid4())
    keep_sid = uuid4().hex
    cutoff = int(security.time.time()) + 0.75
    monkeypatch.setattr(security.time, "time", lambda: cutoff)
    try:
        assert security.revoke_other_sessions(user_id, keep_sid)
        stored = json.loads(redis.get(security._revoked_before_key(user_id)))
        assert stored["cutoff"] == cutoff
        assert security._memory_revoked_before[user_id]["cutoff"] == cutoff
    finally:
        redis.delete(security._revoked_before_key(user_id))
        with security._memory_lock:
            security._memory_revoked_before.pop(user_id, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["PUT", "DELETE"])
async def test_last_active_owner_cannot_leave(client, db, method):
    owner, room = await _seed_room(db, prefix="w172-owner")
    inactive = await _user(db, f"wave172-inactive-{uuid4().hex}")
    inactive.is_active = False
    db.add(RoomPermission(room_id=room.id, user_id=inactive.id, role="owner", invited_by=owner.id))
    await db.commit()
    headers = _headers(owner)
    api = f"/api/v1/rooms/{room.id}"

    if method == "PUT":
        response = await client.put(f"{api}/role", headers=headers, json={"user_id": owner.id, "role": "member"})
    else:
        response = await client.delete(f"{api}/members/{owner.id}", headers=headers)
    assert response.status_code == 400
    assert await db.scalar(select(RoomPermission.role).where(
        RoomPermission.room_id == room.id, RoomPermission.user_id == owner.id,
    )) == "owner"
    assert (await client.delete(f"{api}/members/{inactive.id}", headers=headers)).status_code == 200


def _read_count(statements):
    return sum(sql.lstrip().upper().startswith(("SELECT", "WITH")) for sql in statements)


def _require_postgresql(db):
    if db.get_bind().dialect.name != "postgresql":
        pytest.skip("Exact read counts require real PostgreSQL")


@pytest.mark.asyncio
async def test_search_exact_room_id_reads_room_and_permission_together(client, db):
    _require_postgresql(db)
    owner, room = await _seed_room(db, prefix="w172-search")
    message = Message(room_id=room.id, sender_id=owner.id, content="wave172 example")
    db.add(message)
    await db.commit()

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/messages/search", params={"q": "example"}, headers=_headers(owner),
        )
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["results"]] == [message.id]
    assert response.json()["total"] == 1
    assert _read_count(statements) == 3, statements  # ff16618: 4


@pytest.mark.asyncio
@pytest.mark.parametrize("params", [[("q", "first"), ("q", "second")], [("q", "\u200d\ufe0f")]])
async def test_search_rejects_ambiguous_or_invisible_query(client, db, params):
    owner, room = await _seed_room(db, prefix="w172-search-filter")
    with _capture_sql() as statements:
        response = await client.get(f"/api/v1/rooms/{room.id}/messages/search", params=params, headers=_headers(owner))
    assert response.status_code == 422
    assert "messages" not in " ".join(statements).lower()


async def _pending_redemption(db, owner, room, redeemer, *, expires_at=None):
    invite = RoomInvite(room_id=room.id, created_by=owner.id, expires_at=datetime.now(timezone.utc) + timedelta(days=1))
    db.add(invite)
    await db.flush()
    row = RoomInviteRedemption(token=invite.token, kind="human", redeemer_user_id=redeemer.id, expires_at=expires_at)
    db.add(row)
    await db.commit()
    return row


@pytest.mark.asyncio
async def test_home_owner_without_pending_requests_skips_redemption_read(client, db):
    _require_postgresql(db)
    owner, room = await _seed_room(db, prefix="w172-home", transport="xmtp")
    applicant = await _user(db, f"wave172-applicant-{uuid4().hex}")
    headers = _headers(owner)

    with _capture_sql() as statements:
        response = await client.get("/api/v1/home-summary", headers=headers)
    assert response.status_code == 200
    assert response.json()["room_summaries"][room.id]["pending_redemption_count"] == 0
    assert _read_count(statements) == 3, statements  # ff16618: 4

    redemption = await _pending_redemption(db, owner, room, applicant)
    with _capture_sql() as statements:
        response = await client.get("/api/v1/home-summary", headers=headers)
    assert response.status_code == 200
    summary = response.json()["room_summaries"][room.id]
    assert summary["pending_redemption_count"] == 1
    assert [item["id"] for item in summary["pending_redemptions"]] == [redemption.id]
    assert "token" not in summary["pending_redemptions"][0]
    assert _read_count(statements) == 4, statements


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["duplicate", "overlong", "invalid_room_id"])
async def test_home_rejects_invalid_cursor_before_room_read(client, db, case):
    owner, room = await _seed_room(db, prefix="w172-cursor")
    cursor = encode_room_cursor(room.created_at, room.id)
    if case == "duplicate":
        params = [("cursor", cursor), ("cursor", cursor)]
    elif case == "overlong":
        params = {"cursor": "A" * 161}
    else:
        params = {"cursor": encode_room_cursor(room.created_at, "room\u2028name")}
    with _capture_sql() as statements:
        response = await client.get("/api/v1/home-summary", params=params, headers=_headers(owner))
    assert response.status_code == 422
    assert "home_accessible_room_candidates" not in " ".join(statements)


@pytest.mark.asyncio
@pytest.mark.parametrize("expired", [False, True])
async def test_bootstrap_denial_reads_pending_approval_with_room_access(client, db, expired):
    _require_postgresql(db)
    owner, room = await _seed_room(db, prefix="w172-bootstrap", transport="xmtp")
    applicant = await _user(db, f"wave172-bootstrap-{uuid4().hex}")
    expiration = datetime.now(timezone.utc) - timedelta(minutes=1) if expired else None
    await _pending_redemption(db, owner, room, applicant, expires_at=expiration)

    with _capture_sql() as statements:
        response = await client.get(f"/api/v1/rooms/{room.id}/bootstrap", headers=_headers(applicant))
    assert response.status_code == 403
    detail = response.json()["detail"]
    if expired:
        assert isinstance(detail, str)
    else:
        assert detail["code"] == "pending_approval"
    assert _read_count(statements) == 2, statements  # ff16618: 3


@pytest.mark.asyncio
async def test_repository_log_rejects_unsupported_filter(client, db):
    owner, room = await _seed_room(db, prefix="w172-git")
    response = await client.get(
        f"/api/v1/rooms/{room.id}/git/log", params={"ref": "main\u2028"}, headers=_headers(owner),
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Invalid repository filter"


def test_repository_read_uses_configured_worktree(tmp_path, monkeypatch):
    attached = tmp_path / "attached"
    other = tmp_path / "unattached"
    subprocess.run(["git", "init", "-q", "-b", "attached", str(attached)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "unattached", str(other)], check=True)
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    assert GitService(attached).branch() == {"branch": "attached"}
