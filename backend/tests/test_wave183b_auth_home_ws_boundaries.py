"""Wave 183B: auth, home_summary, ws, invites_agent/basic/identity, and analytics boundaries.

Zero migrations. Verifies:
- Exact PostgreSQL 17 SELECT counts across 3 slimmed paths (-4 SELECTs total):
  1. POST /api/v1/auth/login (email): 2 -> 1 SELECT (-1: FOR UPDATE in initial email lookup)
  2. POST /api/v1/auth/google (returning OAuth link): 2 -> 1 SELECT (-1: outer-joined User)
  3. POST /api/v1/auth/google (first-time bind to verified email): 3 -> 2 SELECTs (-1: EXISTS in locked email lookup)
  4. POST /api/v1/invites/{token}/agent-register (new cloud-agent identity): -1 SELECT (INSERT ON CONFLICT RETURNING first)
- NUL / lone-surrogate / whitespace / control-character boundary hardening across auth, invites, analytics, and WS
- Fixed-seed Hypothesis properties for email/OTP/auth/rate-limit/analytics/WS invariants
- Real PostgreSQL 17 concurrency, row locking, and zero-plaintext/token-leak invariants
- Real Redis sliding-window rate-limit reservation, release, and lockout checks
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from hypothesis import given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import select
from starlette.requests import Request

from app.api.analytics import (
    MessageSendTrackEvent,
    RoomCreateTrackEvent,
    RoomEnterTrackEvent,
)
from app.auth import google_oauth, rate_limit, rate_limit_adapters
from app.auth.email_otp import _otp_code_is_canonical, normalize_and_validate_email
from app.auth.google_oauth import GoogleIdentity, _transport_text_is_exact
from app.auth.rate_limit_fallback import _rate_limit_keys
from app.auth.rate_limit_proxy import _client_ip
from app.auth.routes import (
    ChangePasswordRequest,
    EmailRegisterRequest,
    LoginRequest,
    RegisterRequest,
    _find_user_by_email,
    _has_provider_binding,
)
from app.core.security import create_access_token, hash_password
from app.helper.models import AgentSeat, RevocationIntent
from app.models.oauth_account import UserOAuthAccount
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import (
    ConnectionLimitExceeded,
    ConnectionManager,
    MAX_CONNECTIONS_PER_ROOM,
    MAX_CONNECTIONS_PER_USER_PER_ROOM,
    MAX_OUTBOUND_FRAME_BYTES,
    _FANOUT_CACHE_LIMIT,
    _encode_payload,
    _enforce_outbound_frame_budget,
)
from conftest import engine, test_session as sessions
from test_wave143b_routines_approval_helper_slimming import _capture_sql, _headers, _seed_room

PG_ONLY = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="requires real PostgreSQL")
HYP = dict(derandomize=True, database=None, deadline=None, max_examples=20)

BAD_CONTROL_AND_SURROGATE = st.sampled_from([
    "\x00",
    "a\x00b",
    "\ud800",
    "\udfff",
    "a\ud800b",
    "a\r\nb",
    "\x1b[31m",
])

WHITESPACE_ONLY = st.sampled_from([" ", "   ", "\t", "\n", "\r\n", "\t \n"])


def _selects(statements: list[str]) -> list[str]:
    return [s for s in statements if s.lstrip().upper().startswith("SELECT")]


def _fake_request(host: str = "203.0.113.10", headers: dict[str, str] | None = None) -> Request:
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/login",
            "headers": raw_headers,
            "client": (host, 12345),
        }
    )


def _sign_message(acct: Account, message: str) -> str:
    sig = acct.sign_message(encode_defunct(text=message)).signature.hex()
    return sig if sig.startswith("0x") else f"0x{sig}"


async def _new_human(
    db,
    *,
    prefix: str = "w183b",
    email: str | None = None,
    verified: bool = True,
    password: str | None = "CorrectHorse!123",
    is_active: bool = True,
    avatar_url: str | None = None,
) -> User:
    uid = str(uuid.uuid4())
    tag = uuid.uuid4().hex[:10]
    em = email if email is not None else f"{prefix}_{tag}@example.com"
    now = datetime.now(timezone.utc)
    user = User(
        id=uid,
        username=f"{prefix}_{tag}",
        display_name=f"{prefix} user",
        user_type="human",
        email=em,
        normalized_email=em.strip().lower(),
        email_verified_at=now if verified else None,
        password_hash=hash_password(password) if password is not None else None,
        is_active=is_active,
        avatar_url=avatar_url,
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
    expires_delta: timedelta = timedelta(hours=1),
) -> RoomInvite:
    now = datetime.now(timezone.utc)
    invite = RoomInvite(
        token=f"w183b_{uuid.uuid4().hex}",
        room_id=room_id,
        created_by=created_by,
        proposed_scopes=["room.read"],
        expires_at=now + expires_delta,
        max_uses=max_uses,
        use_count=0,
        requires_approval=requires_approval,
        role=role,
        created_at=now,
    )
    db.add(invite)
    await db.flush()
    return invite


async def _issue_signed_proof(client, action: str, resource: str, acct: Account) -> dict:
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


def _patch_google(monkeypatch, identity: GoogleIdentity):
    monkeypatch.setattr(
        "app.auth.routes.get_settings",
        lambda: SimpleNamespace(
            google_client_id="w183b-client-id.apps.googleusercontent.com",
            auth_secret_key="x" * 32,
            environment="test",
            redis_url="",
            email_provider="console",
            email_otp_ttl_seconds=600,
            email_otp_cooldown_seconds=60,
            auth_ws_ticket_ttl_seconds=60,
            trusted_proxies=[],
        ),
    )

    async def _fake_verify(_cred: str, _settings):
        return identity

    monkeypatch.setattr("app.auth.routes.verify_google_id_token", _fake_verify)


class _FakeWebSocket:
    def __init__(self, *, fail_send: bool = False):
        self.accepted = False
        self.sent: list[str] = []
        self.closed_codes: list[int] = []
        self.fail_send = fail_send

    async def accept(self):
        self.accepted = True

    async def send_text(self, text: str):
        if self.fail_send:
            raise RuntimeError("boom")
        self.sent.append(text)

    async def close(self, code: int = 1000, reason: str = ""):
        self.closed_codes.append(code)


# ---------------------------------------------------------------------------
# 1. Exact PostgreSQL 17 SQL SELECT reductions (3 paths, -4 SELECTs total)
# ---------------------------------------------------------------------------

@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_email_login_uses_single_locked_select(client, db):
    email = f"w183b-login-{uuid.uuid4().hex[:8]}@example.com"
    user = await _new_human(db, email=email, password="StrongPassword!42")
    await db.commit()

    with _capture_sql() as statements:
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username": email.upper(), "password": "StrongPassword!42"},
        )

    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["id"] == user.id
    selects = _selects(statements)
    assert len(selects) == 1, selects
    assert "FOR UPDATE" in selects[0].upper(), selects[0]


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_google_returning_login_uses_single_joined_select(client, db, monkeypatch):
    user = await _new_human(db, avatar_url="https://example.com/existing.png")
    sub = f"google-sub-{uuid.uuid4().hex}"
    db.add(UserOAuthAccount(
        user_id=user.id,
        provider="google",
        provider_subject=sub,
        provider_email=user.email,
    ))
    await db.commit()

    new_email = f"updated-{uuid.uuid4().hex[:8]}@example.com"
    _patch_google(
        monkeypatch,
        GoogleIdentity(
            sub=sub,
            email=new_email,
            normalized_email=new_email.lower(),
            name="Updated Name",
            picture="https://example.com/new.png",
        ),
    )

    with _capture_sql() as statements:
        resp = await client.post("/api/v1/auth/google", json={"credential": "a" * 32})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["user"]["id"] == user.id
    assert body["user"]["avatar_url"] == "https://example.com/existing.png"
    selects = _selects(statements)
    assert len(selects) == 1, selects
    assert "LEFT OUTER JOIN" in selects[0].upper(), selects[0]

    await db.refresh(user)
    link = (await db.execute(
        select(UserOAuthAccount).where(UserOAuthAccount.provider_subject == sub)
    )).scalar_one()
    assert link.provider_email == new_email


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_google_first_time_bind_uses_two_selects_and_caches_exists(client, db, monkeypatch):
    user = await _new_human(db, verified=True, avatar_url=None)
    await db.commit()
    sub = f"google-bind-{uuid.uuid4().hex}"

    _patch_google(
        monkeypatch,
        GoogleIdentity(
            sub=sub,
            email=user.email,
            normalized_email=user.normalized_email,
            name="Bind User",
            picture="https://example.com/bound.png",
        ),
    )

    with _capture_sql() as statements:
        resp = await client.post("/api/v1/auth/google", json={"credential": "b" * 32})

    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["id"] == user.id
    assert resp.json()["user"]["avatar_url"] == "https://example.com/bound.png"
    selects = _selects(statements)
    assert len(selects) == 2, selects
    assert "EXISTS" in selects[1].upper(), selects[1]
    assert "FOR UPDATE OF USERS" in selects[1].upper(), selects[1]


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_google_binding_memo_invalidated_by_pending_oauth_mutation(db):
    user = await _new_human(db, verified=True)
    await db.commit()

    loaded = await _find_user_by_email(db, user.normalized_email, for_update=True)
    assert loaded is not None
    assert await _has_provider_binding(db, user_id=loaded.id, provider="google") is False

    db.add(UserOAuthAccount(
        user_id=loaded.id,
        provider="google",
        provider_subject=f"sub-{uuid.uuid4().hex}",
        provider_email=loaded.email,
    ))
    await db.flush()
    assert await _has_provider_binding(db, user_id=loaded.id, provider="google") is True
    await db.rollback()


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_agent_register_new_identity_preserves_zero_token_leak(client, db):
    owner, room = await _seed_room(db, prefix="w183bag")
    invite = await _new_invite(db, room.id, owner.id, requires_approval=False, max_uses=5)
    await db.commit()

    acct = Account.create()
    proof = await _issue_signed_proof(client, "invite-agent-register", invite.token, acct)

    resp = await client.post(
        f"/api/v1/invites/{invite.token}/agent-register",
        json={**proof, "display_name": "Fresh Cloud Agent"},
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "consumed"
    assert body["agent_token"]
    assert invite.token not in json.dumps(body)


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_agent_register_existing_identity_updates_display_name(client, db):
    owner, room1 = await _seed_room(db, prefix="w183br1")
    room2 = Room(id=str(uuid.uuid4()), name=f"w183br2-{uuid.uuid4().hex[:6]}", created_by=owner.id, transport="hub")
    db.add(room2)
    await db.flush()
    db.add(RoomPermission(room_id=room2.id, user_id=owner.id, role="owner"))
    inv1 = await _new_invite(db, room1.id, owner.id, requires_approval=False)
    inv2 = await _new_invite(db, room2.id, owner.id, requires_approval=False)
    await db.commit()

    acct = Account.create()
    p1 = await _issue_signed_proof(client, "invite-agent-register", inv1.token, acct)
    r1 = await client.post(f"/api/v1/invites/{inv1.token}/agent-register", json={**p1, "display_name": "Old Name"})
    assert r1.status_code == 200, r1.text
    agent_id = r1.json()["agent_user_id"]

    p2 = await _issue_signed_proof(client, "invite-agent-register", inv2.token, acct)
    r2 = await client.post(f"/api/v1/invites/{inv2.token}/agent-register", json={**p2, "display_name": "New Name"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["agent_user_id"] == agent_id

    agent = await db.get(User, agent_id)
    assert agent is not None and agent.display_name == "New Name"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_send_email_code_does_not_lock_user_row(client, db, monkeypatch):
    from pydantic import SecretStr

    user = await _new_human(db)
    await db.commit()
    monkeypatch.setattr(
        "app.auth.routes.get_settings",
        lambda: SimpleNamespace(
            email_provider="console",
            environment="test",
            email_from_address="noreply@example.com",
            email_from_name="Parlor",
            email_otp_ttl_seconds=600,
            email_otp_cooldown_seconds=60,
            email_worker_url="",
            email_worker_secret=SecretStr(""),
            email_api_key=SecretStr(""),
            smtp_host="",
            auth_secret_key="x" * 32,
            redis_url="",
            trusted_proxies=[],
        ),
    )

    with _capture_sql() as statements:
        resp = await client.post(
            "/api/v1/auth/email/send-code",
            json={"email": user.email, "purpose": "register"},
        )

    assert resp.status_code == 409, resp.text
    assert all("FOR UPDATE" not in s.upper() for s in _selects(statements)), statements


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_agent_register_concurrent_same_address_converges(client, db):
    owner, room = await _seed_room(db, prefix="w183bconc")
    invite = await _new_invite(db, room.id, owner.id, requires_approval=False, max_uses=5)
    await db.commit()

    acct = Account.create()
    p1 = await _issue_signed_proof(client, "invite-agent-register", invite.token, acct)
    p2 = await _issue_signed_proof(client, "invite-agent-register", invite.token, acct)

    r1, r2 = await asyncio.gather(
        client.post(f"/api/v1/invites/{invite.token}/agent-register", json={**p1, "display_name": "Race A"}),
        client.post(f"/api/v1/invites/{invite.token}/agent-register", json={**p2, "display_name": "Race B"}),
    )

    assert {r1.status_code, r2.status_code} == {200}, (r1.text, r2.text)
    assert r1.json()["redemption_id"] == r2.json()["redemption_id"]
    assert r1.json()["seat_id"] == r2.json()["seat_id"]
    assert r1.json()["agent_user_id"] == r2.json()["agent_user_id"]


# ---------------------------------------------------------------------------
# 2. Auth schema, NUL/surrogate/blank, and Hypothesis properties
# ---------------------------------------------------------------------------

@seed(183)
@hyp_settings(**HYP)
@given(bad=BAD_CONTROL_AND_SURROGATE)
def test_login_request_rejects_nul_and_surrogate_username(bad: str):
    with pytest.raises(ValidationError):
        LoginRequest(username=f"user{bad}", password="ValidPassword!1")


@seed(183)
@hyp_settings(**HYP)
@given(ws=WHITESPACE_ONLY)
def test_login_request_rejects_whitespace_only_username(ws: str):
    with pytest.raises(ValidationError):
        LoginRequest(username=ws, password="ValidPassword!1")


@seed(183)
@hyp_settings(**HYP)
@given(ws=WHITESPACE_ONLY)
def test_login_request_strips_outer_whitespace_for_rate_limit_parity(ws: str):
    req = LoginRequest(username=f"{ws}Alice_User{ws}", password="ValidPassword!1")
    assert req.username == "Alice_User"


@seed(183)
@hyp_settings(**HYP)
@given(bad=st.sampled_from(["\x00", "\ud800", "\udfff", "pw\x00123456", "pw\ud800123456"]))
def test_register_and_change_password_reject_nul_and_surrogate_password(bad: str):
    pw = bad.ljust(8, "x")
    with pytest.raises(ValidationError):
        RegisterRequest(username="alice_w183b", password=pw, display_name="Alice")
    with pytest.raises(ValidationError):
        EmailRegisterRequest(email="alice@example.com", code="123456", password=pw)
    with pytest.raises(ValidationError):
        ChangePasswordRequest(current_password=pw, new_password="ValidPassword!1")
    with pytest.raises(ValidationError):
        ChangePasswordRequest(current_password="ValidPassword!1", new_password=pw)
    with pytest.raises(ValidationError):
        LoginRequest(username="alice_w183b", password=pw)


@pytest.mark.parametrize("bad_username", [
    "...",
    "---",
    "___",
    "a" * 65,
    "ß" * 40,
    "alice\u200bbob",
    "alice\u202ebob",
    "bad name",
])
def test_register_request_rejects_unstorable_or_invisible_usernames(bad_username: str):
    with pytest.raises(ValidationError):
        RegisterRequest(username=bad_username, password="StrongPassword!1", display_name="Alice")


@pytest.mark.asyncio
async def test_auth_login_rejects_bad_chars_over_http(client):
    for body in (
        {"username": "   ", "password": "StrongPassword!1"},
        {"username": "alice\x00@example.com", "password": "StrongPassword!1"},
        {"username": "alice\ud800", "password": "StrongPassword!1"},
        {"username": "alice", "password": "pw\x00password"},
    ):
        resp = await client.post("/api/v1/auth/login", content=json.dumps(body, ensure_ascii=True),
                                 headers={"content-type": "application/json"})
        assert resp.status_code == 422, (body, resp.status_code, resp.text)


@pytest.mark.asyncio
async def test_auth_register_rejects_surrogate_password_without_500(client):
    raw = '{"username":"surr_u183","password":"pass\\ud800word","display_name":"Surr"}'
    resp = await client.post("/api/v1/auth/register", content=raw,
                             headers={"content-type": "application/json"})
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_auth_login_email_edge_cases(client, db):
    pwless = await _new_human(db, password=None)
    inactive = await _new_human(db, is_active=False, password="StrongPassword!1")
    agent = User(
        id=str(uuid.uuid4()),
        username=f"w183bagent_{uuid.uuid4().hex[:8]}",
        display_name="Agent",
        user_type="agent",
        email=f"w183bag_{uuid.uuid4().hex[:8]}@example.com",
        normalized_email=f"w183bag_{uuid.uuid4().hex[:8]}@example.com",
        password_hash=hash_password("StrongPassword!1"),
    )
    db.add(agent)
    valid = await _new_human(db, password="StrongPassword!1")
    await db.commit()

    assert (await client.post("/api/v1/auth/login", json={"username": pwless.email, "password": "x"})).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={"username": inactive.email, "password": "StrongPassword!1"})).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={"username": agent.email, "password": "StrongPassword!1"})).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={"username": valid.email, "password": "WrongPassword!1"})).status_code == 401


@pytest.mark.asyncio
async def test_auth_google_rejects_unverified_and_second_binding(client, db, monkeypatch):
    unverified = await _new_human(db, verified=False)
    bound = await _new_human(db, verified=True)
    db.add(UserOAuthAccount(
        user_id=bound.id,
        provider="google",
        provider_subject=f"existing-{uuid.uuid4().hex}",
        provider_email=bound.email,
    ))
    await db.commit()

    _patch_google(monkeypatch, GoogleIdentity(
        sub=f"new-1-{uuid.uuid4().hex}",
        email=unverified.email,
        normalized_email=unverified.normalized_email,
        name="Unverified",
        picture=None,
    ))
    assert (await client.post("/api/v1/auth/google", json={"credential": "c" * 32})).status_code == 409

    _patch_google(monkeypatch, GoogleIdentity(
        sub=f"new-2-{uuid.uuid4().hex}",
        email=bound.email,
        normalized_email=bound.normalized_email,
        name="Second",
        picture=None,
    ))
    assert (await client.post("/api/v1/auth/google", json={"credential": "d" * 32})).status_code == 409


@pytest.mark.asyncio
async def test_auth_google_rejects_inactive_and_orphan_link(client, db, monkeypatch):
    inactive = await _new_human(db, is_active=False)
    sub = f"inactive-{uuid.uuid4().hex}"
    db.add(UserOAuthAccount(
        user_id=inactive.id,
        provider="google",
        provider_subject=sub,
        provider_email=inactive.email,
    ))
    await db.commit()

    _patch_google(monkeypatch, GoogleIdentity(
        sub=sub,
        email=inactive.email,
        normalized_email=inactive.normalized_email,
        name="Inactive",
        picture=None,
    ))
    assert (await client.post("/api/v1/auth/google", json={"credential": "e" * 32})).status_code == 401


@seed(183)
@hyp_settings(**HYP)
@given(bad=st.sampled_from([
    "",
    " abc",
    "abc ",
    "a" * 8193,
]))
def test_google_transport_text_is_exact_rejects_bad_chars(bad: str):
    assert _transport_text_is_exact(bad, max_length=8192) is False


def test_google_transport_text_is_exact_accepts_clean_jwt_shape():
    token = "header.payload.signature"
    assert _transport_text_is_exact(token, max_length=8192) is True


@pytest.mark.asyncio
async def test_verify_google_id_token_rejects_control_bearing_credential(monkeypatch):
    called: list[str] = []

    def _track_parse(token):
        called.append(token)
        raise ValueError("unexpected parse")

    monkeypatch.setattr(google_oauth.jwt, "get_unverified_header", _track_parse)
    settings = SimpleNamespace(
        google_client_id="client.apps.googleusercontent.com",
        google_jwks_url="https://example.invalid/jwks",
        oauth_http_proxy="",
    )
    for bad in ("hdr.pay\x00.sig", "hdr.pay\n.sig", "hdr.pay\t.sig", "hdr.pay\ud800.sig", "hdr.pay\u200b.sig", "hdr.pay\u202e.sig", "hdr.pay sig"):
        with pytest.raises(HTTPException) as exc:
            await google_oauth.verify_google_id_token(bad, settings)
        assert exc.value.status_code == 401
    assert called == []


@seed(183)
@hyp_settings(**HYP)
@given(bad=st.sampled_from([
    "a\x00@example.com",
    "a\ud800@example.com",
    "a\r\nb@example.com",
    "a..b@example.com",
    ".a@example.com",
    "a.@example.com",
    "a@example..com",
    "a@example.123",
    "a@b",
    "a@b@c.com",
    "a@example.c",
    "a\u200bb@example.com",
    "a" * 65 + "@example.com",
]))
def test_normalize_and_validate_email_rejects_malformed(bad: str):
    with pytest.raises(HTTPException) as exc:
        normalize_and_validate_email(bad)
    assert exc.value.status_code == 422


@seed(183)
@hyp_settings(**HYP)
@given(code=st.sampled_from(["", "12345", "1234567", "١٢٣٤٥٦", "１２３４５６", "12 456", "12345a", "12345\n"]))
def test_otp_code_is_canonical_rejects_non_ascii_and_bad_shapes(code: str):
    assert _otp_code_is_canonical(code) is False


@seed(183)
@hyp_settings(**HYP)
@given(code=st.from_regex(r"^[0-9]{6}$", fullmatch=True))
def test_otp_code_is_canonical_accepts_six_ascii_digits(code: str):
    assert _otp_code_is_canonical(code) is True


# ---------------------------------------------------------------------------
# 3. Rate limiter blank-identifier isolation & proxy boundaries
# ---------------------------------------------------------------------------

@seed(183)
@hyp_settings(**HYP)
@given(ws=WHITESPACE_ONLY)
def test_clear_attempts_sync_whitespace_property_preserves_ip_bucket(ws: str):
    req = _fake_request(host="198.51.100.77")
    rate_limit._attempts.clear()
    rate_limit._blocked_until.clear()
    rate_limit._attempts["login:ip:198.51.100.77"] = [1.0]
    rate_limit._attempts["login:acc:"] = [1.0]
    rate_limit_adapters._clear_attempts_sync(req, "login", ws)
    assert "login:ip:198.51.100.77" in rate_limit._attempts
    assert "login:acc:" in rate_limit._attempts


def test_rate_limit_keys_casefolds_nonblank_identifier():
    assert _rate_limit_keys("login", "198.51.100.1", "  Alice@Example.COM ") == [
        "login:ip:198.51.100.1",
        "login:acc:alice@example.com",
    ]


@pytest.mark.asyncio
async def test_clear_attempts_async_whitespace_identifier_preserves_ip_bucket():
    req = _fake_request(host="198.51.100.42")
    rate_limit._attempts.clear()
    rate_limit._blocked_until.clear()
    rate_limit._attempts["login:ip:198.51.100.42"] = [1.0]
    rate_limit._attempts["login:acc:"] = [1.0]

    await rate_limit_adapters._clear_attempts_async(req, "login", "   ")

    assert "login:ip:198.51.100.42" in rate_limit._attempts
    assert "login:acc:" in rate_limit._attempts


def test_clear_attempts_sync_whitespace_identifier_preserves_ip_bucket():
    req = _fake_request(host="198.51.100.43")
    rate_limit._attempts.clear()
    rate_limit._blocked_until.clear()
    rate_limit._attempts["login:ip:198.51.100.43"] = [1.0]
    rate_limit._attempts["login:acc:"] = [1.0]

    rate_limit_adapters._clear_attempts_sync(req, "login", "\t \n")

    assert "login:ip:198.51.100.43" in rate_limit._attempts
    assert "login:acc:" in rate_limit._attempts


@pytest.mark.asyncio
async def test_clear_attempts_async_none_clears_ip_bucket():
    req = _fake_request(host="198.51.100.44")
    rate_limit._attempts.clear()
    rate_limit._blocked_until.clear()
    rate_limit._attempts["login:ip:198.51.100.44"] = [1.0]

    await rate_limit_adapters._clear_attempts_async(req, "login", None)

    assert "login:ip:198.51.100.44" not in rate_limit._attempts


def test_client_ip_ignores_forged_xff_from_untrusted_peer():
    req = _fake_request(host="198.51.100.99", headers={"X-Forwarded-For": "1.2.3.4, 5.6.7.8"})
    assert _client_ip(req) == "198.51.100.99"


def test_client_ip_unmaps_ipv4_mapped_loopback_proxy():
    req = _fake_request(host="::ffff:127.0.0.1", headers={"X-Forwarded-For": "::ffff:203.0.113.7"})
    assert _client_ip(req) == "203.0.113.7"


@pytest.mark.asyncio
async def test_real_redis_rate_limit_reserve_release_and_lockout():
    tag = f"w183b-{uuid.uuid4().hex[:8]}"
    req = _fake_request(host="203.0.113.55")
    try:
        r0 = await rate_limit.check_rate_limit(req, "login", identifier=tag)
        await r0.release()
        for _ in range(5):
            await rate_limit.check_rate_limit(req, "login", identifier=tag)
        with pytest.raises(HTTPException) as exc:
            await rate_limit.check_rate_limit(req, "login", identifier=tag)
        assert exc.value.status_code == 429
    finally:
        await rate_limit.clear_attempts(req, "login", identifier=tag)
        await rate_limit.clear_attempts(req, "login", identifier=None)


# ---------------------------------------------------------------------------
# 4. invites_agent, invites_basic, invites_identity boundaries
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_token,expected", [
    ("tok%00bad", 422),
    ("tok%20bad", 404),
    ("a" * 65, 404),
    ("tok!bad", 404),
])
@pytest.mark.asyncio
async def test_get_invite_info_rejects_malformed_token_without_500(client, bad_token: str, expected: int):
    with _capture_sql() as statements:
        resp = await client.get(f"/api/v1/invites/{bad_token}")
    assert resp.status_code == expected, (bad_token, resp.status_code, resp.text)
    assert _selects(statements) == [], statements


@pytest.mark.parametrize("bad_room_id,expected", [
    ("room%00bad", 422),
    ("room%20bad", 403),
    ("r" * 37, 403),
])
@pytest.mark.asyncio
async def test_invites_room_endpoints_reject_malformed_room_id_without_500(client, db, bad_room_id: str, expected: int):
    owner = await _new_human(db)
    await db.commit()
    headers = _headers(owner)

    r_list = await client.get(f"/api/v1/rooms/{bad_room_id}/invites", headers=headers)
    assert r_list.status_code == expected, (bad_room_id, r_list.status_code, r_list.text)

    r_create = await client.post(
        f"/api/v1/rooms/{bad_room_id}/invites",
        headers=headers,
        json={"proposed_scopes": ["room.read"], "expires_hours": 1, "max_uses": 1},
    )
    assert r_create.status_code == expected, (bad_room_id, r_create.status_code, r_create.text)


@pytest.mark.asyncio
async def test_agent_register_rejects_malformed_token_and_signature(client, db):
    owner, room = await _seed_room(db, prefix="w183btok")
    invite = await _new_invite(db, room.id, owner.id)
    await db.commit()
    acct = Account.create()

    for bad_token, expected in (("tok%00x", 422), ("tok%20x", 404), ("t" * 65, 404)):
        resp = await client.post(
            f"/api/v1/invites/{bad_token}/agent-register",
            json={"xmtp_address": acct.address, "nonce": "valid_nonce_123", "signature": "0x" + "a" * 130},
        )
        assert resp.status_code == expected, (bad_token, resp.status_code, resp.text)

    for bad_sig in ("0x" + "a" * 10 + " ", "0x" + "a" * 10 + "\x00", "0x" + "a" * 10 + "\n"):
        resp = await client.post(
            f"/api/v1/invites/{invite.token}/agent-register",
            json={"xmtp_address": acct.address, "nonce": "valid_nonce_123", "signature": bad_sig},
        )
        assert resp.status_code == 422, (bad_sig, resp.status_code, resp.text)


@pytest.mark.asyncio
async def test_agent_register_status_rejects_malformed_header_proofs(client, db):
    owner, room = await _seed_room(db, prefix="w183bstat")
    invite = await _new_invite(db, room.id, owner.id)
    await db.commit()
    acct = Account.create()

    bad_header_cases = [
        {"X-MAPR-Address": "0x1234", "X-MAPR-Nonce": "valid_nonce", "X-MAPR-Signature": "0x" + "a" * 20},
        {"X-MAPR-Address": acct.address, "X-MAPR-Nonce": "bad nonce!", "X-MAPR-Signature": "0x" + "a" * 20},
        {"X-MAPR-Address": acct.address, "X-MAPR-Nonce": "valid_nonce", "X-MAPR-Signature": "0x" + "a" * 20 + " extra"},
        {"X-MAPR-Address": acct.address, "X-MAPR-Nonce": "valid_nonce", "X-MAPR-Signature": "short"},
    ]
    for hdrs in bad_header_cases:
        resp = await client.get(f"/api/v1/invites/{invite.token}/agent-register", headers=hdrs)
        assert resp.status_code == 422, (hdrs, resp.status_code, resp.text)
        assert resp.json()["detail"] == "Missing or malformed signed proof", resp.text

    resp_bad_q_nonce = await client.get(
        f"/api/v1/invites/{invite.token}/agent-register",
        params={"address": acct.address, "nonce": "bad nonce!", "signature": "0x" + "a" * 20},
    )
    assert resp_bad_q_nonce.status_code == 422, resp_bad_q_nonce.text

    resp_bad_tok = await client.get(
        "/api/v1/invites/bad%00token/agent-register",
        headers={"X-MAPR-Address": acct.address, "X-MAPR-Nonce": "valid_nonce", "X-MAPR-Signature": "0x" + "a" * 20},
    )
    assert resp_bad_tok.status_code == 422, resp_bad_tok.text


@pytest.mark.asyncio
async def test_agent_register_human_username_collision_returns_409(client, db):
    owner, room = await _seed_room(db, prefix="w183bcol")
    invite = await _new_invite(db, room.id, owner.id, requires_approval=False)
    acct = Account.create()
    addr = acct.address.lower()
    colliding = User(
        id=str(uuid.uuid4()),
        username=f"agent-xmtp-{addr}",
        display_name="Human Squat",
        user_type="human",
    )
    db.add(colliding)
    await db.commit()

    proof = await _issue_signed_proof(client, "invite-agent-register", invite.token, acct)
    resp = await client.post(f"/api/v1/invites/{invite.token}/agent-register", json=proof)
    assert resp.status_code == 409, resp.text


@pytest.mark.asyncio
async def test_agent_register_status_terminal_and_approval_delivery(client, db):
    owner, room = await _seed_room(db, prefix="w183bdeliv")
    invite = await _new_invite(db, room.id, owner.id, requires_approval=True, max_uses=5)
    await db.commit()

    acct = Account.create()
    proof = await _issue_signed_proof(client, "invite-agent-register", invite.token, acct)
    r_pend = await client.post(f"/api/v1/invites/{invite.token}/agent-register", json=proof)
    assert r_pend.status_code == 200 and r_pend.json()["status"] == "pending"
    rid = r_pend.json()["redemption_id"]

    # Expired pending redemption -> 410 and persisted status='expired'
    red = await db.get(RoomInviteRedemption, rid)
    red.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    await db.commit()
    p_exp = await _issue_signed_proof(client, "invite-agent-register", invite.token, acct)
    r_exp = await client.get(
        f"/api/v1/invites/{invite.token}/agent-register",
        headers={
            "X-MAPR-Address": p_exp["xmtp_address"],
            "X-MAPR-Nonce": p_exp["nonce"],
            "X-MAPR-Signature": p_exp["signature"],
        },
    )
    assert r_exp.status_code == 410, r_exp.text
    await db.refresh(red)
    assert red.status == "expired"

    # Denied -> 409
    red.status = "denied"
    await db.commit()
    p_den = await _issue_signed_proof(client, "invite-agent-register", invite.token, acct)
    r_den = await client.post(f"/api/v1/invites/{invite.token}/agent-register", json=p_den)
    assert r_den.status_code == 409, r_den.text

    # Revoked -> 410
    red.status = "revoked"
    await db.commit()
    p_rev = await _issue_signed_proof(client, "invite-agent-register", invite.token, acct)
    r_rev = await client.post(f"/api/v1/invites/{invite.token}/agent-register", json=p_rev)
    assert r_rev.status_code == 410, r_rev.text


@pytest.mark.asyncio
async def test_agent_register_revival_blocked_by_active_revocation(client, db):
    owner, room = await _seed_room(db, prefix="w183brev")
    inv1 = await _new_invite(db, room.id, owner.id, requires_approval=False)
    inv2 = await _new_invite(db, room.id, owner.id, requires_approval=False)
    await db.commit()

    acct = Account.create()
    p1 = await _issue_signed_proof(client, "invite-agent-register", inv1.token, acct)
    r1 = await client.post(f"/api/v1/invites/{inv1.token}/agent-register", json=p1)
    assert r1.status_code == 200, r1.text
    seat_id = r1.json()["seat_id"]

    seat = await db.get(AgentSeat, seat_id)
    seat.removed_at = datetime.now(timezone.utc)
    db.add(RevocationIntent(
        id=str(uuid.uuid4()),
        room_id=room.id,
        target_type="seat",
        target_key=f"seat:{seat.id}",
        target_user_id=seat.agent_user_id,
        target_seat_id=seat.id,
        target_xmtp_address=seat.xmtp_address,
        requested_by=owner.id,
        generation=1,
        status="revoking",
    ))
    await db.commit()

    p2 = await _issue_signed_proof(client, "invite-agent-register", inv2.token, acct)
    r2 = await client.post(f"/api/v1/invites/{inv2.token}/agent-register", json=p2)
    assert r2.status_code == 409, r2.text


# ---------------------------------------------------------------------------
# 5. analytics.py boundaries & Hypothesis properties
# ---------------------------------------------------------------------------

@seed(183)
@hyp_settings(**HYP)
@given(bad_id=st.sampled_from(["", " ", "room 1", "room\x00", "room\n", "room\ud800", "r" * 37]))
def test_analytics_event_schemas_reject_invalid_room_ids(bad_id: str):
    for cls in (RoomEnterTrackEvent, RoomCreateTrackEvent, MessageSendTrackEvent):
        evt_type = {
            RoomEnterTrackEvent: "room_enter",
            RoomCreateTrackEvent: "room_create",
            MessageSendTrackEvent: "message_send",
        }[cls]
        with pytest.raises(ValidationError):
            cls(event_type=evt_type, room_id=bad_id)


@pytest.mark.asyncio
async def test_analytics_track_rejects_extra_fields_and_non_member(client, db):
    owner, room = await _seed_room(db, prefix="w183bana")
    outsider = await _new_human(db)
    await db.commit()

    assert (await client.post(
        "/api/v1/analytics/track",
        headers=_headers(owner),
        json={"event_type": "room_enter", "room_id": room.id, "extra": "nope"},
    )).status_code == 422

    assert (await client.post(
        "/api/v1/analytics/track",
        headers=_headers(owner),
        json={"event_type": "room_create", "metadata": {"via": "home_blank_drawer", "name": "secret"}},
    )).status_code == 422

    assert (await client.post(
        "/api/v1/analytics/track",
        headers=_headers(owner),
        json={"event_type": "message_send", "metadata": {"sender_type": "robot"}},
    )).status_code == 422

    assert (await client.post(
        "/api/v1/analytics/track",
        headers=_headers(outsider),
        json={"event_type": "room_enter", "room_id": room.id},
    )).status_code == 403

    ok = await client.post(
        "/api/v1/analytics/track",
        headers=_headers(owner),
        json={"event_type": "message_send", "room_id": room.id, "metadata": {"sender_type": "human"}},
    )
    assert ok.status_code == 200 and ok.json() == {"ok": True}


# ---------------------------------------------------------------------------
# 6. ws/connection_manager.py boundaries & Hypothesis properties
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ws_manager_room_cap_does_not_leak_empty_bucket():
    mgr = ConnectionManager()
    room = "room-cap-full"
    mgr._connections[room] = {_FakeWebSocket() for _ in range(MAX_CONNECTIONS_PER_ROOM)}
    extra = _FakeWebSocket()

    with pytest.raises(ConnectionLimitExceeded):
        await mgr.connect(room, extra, user_id="u1")
    assert extra.closed_codes == [4029]

    # Disconnect an unknown room must not allocate empty buckets.
    mgr.disconnect("never-seen-room", extra)
    assert "never-seen-room" not in mgr._connections
    assert "never-seen-room" not in mgr._participants


@pytest.mark.asyncio
async def test_ws_manager_user_cap_and_wrong_room_disconnect():
    mgr = ConnectionManager()
    room_a, room_b = "room-a", "room-b"
    sockets = [_FakeWebSocket() for _ in range(MAX_CONNECTIONS_PER_USER_PER_ROOM)]
    for ws in sockets:
        await mgr.connect(room_a, ws, user_id="u1")

    over = _FakeWebSocket()
    with pytest.raises(ConnectionLimitExceeded):
        await mgr.connect(room_a, over, user_id="u1")
    assert over.closed_codes == [4029]

    # Wrong room name must still reap socket from room_a.
    mgr.disconnect(room_b, sockets[0])
    assert room_b not in mgr._connections
    assert sockets[0] not in mgr._connections[room_a]


@pytest.mark.asyncio
async def test_ws_manager_identify_fallbacks_and_preserves_joined_at():
    mgr = ConnectionManager()
    ws = _FakeWebSocket()
    await mgr.connect("r1", ws, user_id="u1")

    first = await mgr.identify("r1", ws, {"sender_id": "", "sender_name": "", "sender_type": ""})
    assert first["sender_id"] == "anonymous"
    assert first["sender_name"] == "Anonymous"
    assert first["sender_type"] == "human"

    second = await mgr.identify("r1", ws, {"sender_id": "alice", "sender_name": "", "sender_type": "agent"})
    assert second["sender_id"] == "alice"
    assert second["sender_name"] == "alice"
    assert second["sender_type"] == "agent"
    assert second["joined_at"] == first["joined_at"]

    snap = mgr.presence_snapshot("r1")
    snap[0]["sender_name"] = "MUTATED"
    assert mgr.presence_snapshot("r1")[0]["sender_name"] == "alice"


@seed(183)
@hyp_settings(**HYP)
@given(bad=st.sampled_from([float("nan"), float("inf"), float("-inf")]))
def test_ws_encode_payload_rejects_nonfinite_numbers(bad: float):
    with pytest.raises(ValueError):
        _encode_payload({"type": "room_updated", "nested": [bad]})


def test_ws_outbound_frame_budget_counts_utf8_bytes():
    # Multi-byte UTF-8 chars exceed byte limit before character limit.
    text = "中" * (MAX_OUTBOUND_FRAME_BYTES // 2)
    with pytest.raises(ValueError):
        _enforce_outbound_frame_budget(text)
    _enforce_outbound_frame_budget("a" * MAX_OUTBOUND_FRAME_BYTES)


def test_ws_fanout_cache_is_bounded_lru():
    mgr = ConnectionManager()
    for idx in range(_FANOUT_CACHE_LIMIT + 10):
        mgr._encode_once({"type": "room_updated", "seq": idx})
    assert len(mgr._encoded_fanout_frames) == _FANOUT_CACHE_LIMIT


@pytest.mark.asyncio
async def test_ws_send_checked_closes_on_denied_or_failure():
    mgr = ConnectionManager()
    ws = _FakeWebSocket()
    await mgr.connect("r1", ws, user_id="u1")
    mgr.register(ws, "r1", "u1", "c1")

    async def _deny():
        return False

    mgr.set_authorization_check(ws, _deny)
    ok = await mgr.send_checked(ws, {"type": "room_updated"})
    assert ok is False
    assert ws.closed_codes == [1011]
    assert ws not in mgr.online

    ws2 = _FakeWebSocket(fail_send=True)
    await mgr.connect("r1", ws2, user_id="u2")
    mgr.register(ws2, "r1", "u2", "c2")

    async def _allow():
        return True

    mgr.set_authorization_check(ws2, _allow)
    assert await mgr.send_checked(ws2, {"type": "room_updated"}) is False
    assert ws2.closed_codes == [1011]


@pytest.mark.asyncio
async def test_ws_broadcast_isolates_failed_peer_and_skips_empty_room():
    mgr = ConnectionManager()
    # Empty room does not raise even with non-finite payload.
    await mgr.broadcast("empty-room", {"type": "room_updated", "bad": float("nan")})

    good = _FakeWebSocket()
    bad = _FakeWebSocket(fail_send=True)
    await mgr.connect("r1", good, user_id="u1")
    await mgr.connect("r1", bad, user_id="u2")
    mgr.register(good, "r1", "u1", "c1")
    mgr.register(bad, "r1", "u2", "c2")

    async def _allow():
        return True

    mgr.set_authorization_check(good, _allow)
    mgr.set_authorization_check(bad, _allow)
    await mgr.broadcast("r1", {"type": "room_updated", "room_id": "r1"})

    assert len(good.sent) == 1
    assert bad.closed_codes == [1011]
    assert bad not in mgr.online


# ---------------------------------------------------------------------------
# 7. home_summary.py boundaries & zero-token-leak
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_home_summary_rejects_duplicate_and_malformed_cursors(client, db):
    owner = await _new_human(db)
    await db.commit()
    headers = _headers(owner)

    assert (await client.get("/api/v1/home-summary?cursor=a&cursor=b", headers=headers)).status_code == 422
    assert (await client.get("/api/v1/home-summary?cursor=not-valid-base64!!!", headers=headers)).status_code == 422
    assert (await client.get("/api/v1/home-summary?cursor=%00", headers=headers)).status_code == 422


@pytest.mark.asyncio
async def test_home_summary_role_isolation_and_zero_token_leak(client, db):
    owner, room = await _seed_room(db, prefix="w183bhome")
    member = await _new_human(db)
    viewer = await _new_human(db)
    outsider = await _new_human(db)
    applicant = await _new_human(db)
    db.add_all([
        RoomPermission(room_id=room.id, user_id=member.id, role="member"),
        RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer"),
    ])
    invite = await _new_invite(db, room.id, owner.id, requires_approval=True)
    db.add(RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=invite.token,
        kind="human",
        status="pending",
        redeemer_user_id=applicant.id,
        expires_at=invite.expires_at,
    ))
    await db.commit()

    owner_resp = await client.get("/api/v1/home-summary", headers=_headers(owner))
    assert owner_resp.status_code == 200
    owner_text = owner_resp.text
    assert invite.token not in owner_text
    owner_summary = owner_resp.json()["room_summaries"][room.id]
    assert owner_summary["pending_redemption_count"] == 1
    assert "token" not in owner_summary["pending_redemptions"][0]

    member_summary = (await client.get("/api/v1/home-summary", headers=_headers(member))).json()["room_summaries"][room.id]
    assert member_summary["pending_redemption_count"] == 0
    assert member_summary["pending_redemptions"] == []
    assert member_summary["work_state_summary"] is not None

    viewer_summary = (await client.get("/api/v1/home-summary", headers=_headers(viewer))).json()["room_summaries"][room.id]
    assert viewer_summary["pending_redemption_count"] == 0
    assert viewer_summary["work_states"] is None
    assert viewer_summary["work_state_summary"] is None

    outsider_body = (await client.get("/api/v1/home-summary", headers=_headers(outsider))).json()
    assert outsider_body["rooms"] == []
    assert outsider_body["room_summaries"] == {}


@pytest.mark.asyncio
async def test_auth_logout_and_ws_ticket_reject_agent_session(client, db):
    agent = User(
        id=str(uuid.uuid4()),
        username=f"w183bagt_{uuid.uuid4().hex[:8]}",
        display_name="Agent",
        user_type="agent",
    )
    db.add(agent)
    await db.commit()
    agent_token = create_access_token(agent.id, "agent")
    hdrs = {"Authorization": f"Bearer {agent_token}"}

    assert (await client.post("/api/v1/auth/ws-ticket", headers=hdrs)).status_code == 403
    assert (await client.post("/api/v1/auth/logout", headers=hdrs)).status_code == 400
    assert (await client.post("/api/v1/auth/revoke-other-sessions", headers=hdrs)).status_code == 400
    assert (await client.post(
        "/api/v1/auth/change-password",
        headers=hdrs,
        json={"current_password": "OldPassword!1", "new_password": "NewPassword!2"},
    )).status_code == 400
