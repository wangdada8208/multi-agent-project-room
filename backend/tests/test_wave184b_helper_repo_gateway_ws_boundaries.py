"""Wave 184B: helper/repo/gateway/permissions/ws/email_otp/invites_identity/core boundaries.

0-migration suite pinning two real-PG17 SQL SELECT reductions with exact counts
plus one spurious dirty-UPDATE elimination:
1. ``a2a.discovery.AgentDiscovery.register`` (unowned):
   - new card: 3 -> 2 SELECTs (drops redundant post-commit ``db.refresh(record)``)
   - update card: 2 -> 1 SELECT (drops redundant post-commit ``db.refresh(record)``)
2. ``chat.delivery_service.authorize``:
   - ``task_cancel_ack``: 3 -> 2 SELECTs (single OUTER JOIN loading ``Delivery`` + ``A2ATask``)
   - ``task_ack`` (active): joined single read for ``Delivery`` + ``A2ATask`` + rejects unstorable IDs
3. ``api.invites_identity._get_or_create_xmtp_agent``:
   - returning cloud agent with identical >128-char display name: 0 UPDATEs (compares bounded [:128])

Plus fixed-seed Hypothesis properties and real PG17/SQLite integration tests
covering multi-header X-Forwarded-For rate-limit bypass, backslash URL confusion,
raw unpaired UTF-16/CESU-8 surrogates, WS over-cap empty-room leak & deep-frame
recursion guard, email OTP header CR/LF/control rejection, non-finite session
revocation, unencodable WS tickets, non-string JWT claims, and repo path guards.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import math
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from hypothesis import HealthCheck, assume, given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event, select
from starlette.requests import Request

from app.a2a import discovery
from app.a2a.models import A2ATask
from app.agent.identity import comparison_identity
from app.api import invites_identity
from app.auth import email_otp, rate_limit, rate_limit_fallback, rate_limit_proxy
from app.chat import delivery_service as ds
from app.chat.models import Message
from app.config import Settings
from app.core import eip191, json_boundary, pagination, security, text
from app.gateway import routes as gateway_routes
from app.helper import schemas as helper_schemas
from app.helper import service as helper_service
from app.helper import service_revocation, work_state as ws_store
from app.helper.models import AgentSeat, HelperCode, HelperDevice, RevocationIntent
from app.models.agent_card import AgentCardRecord
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions import service as permissions_service
from app.repository import routes as repo_routes
from app.repository.service import GitService, _GitOutput
from app.ws import connection_manager as ws_mod
from conftest import engine, test_session as sessions

IS_PG = engine.dialect.name == "postgresql"
PG_ONLY = pytest.mark.skipif(not IS_PG, reason="requires real PostgreSQL")
HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=40,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
_SEED = 20261220

_UNSTORABLE_IDS = [
    "",
    "bad\x00id",
    "\x00",
    "bad\ud800id",
    "tail\udfff",
]


def _selects(statements: list[str]) -> list[str]:
    return [s for s in statements if s.lstrip().upper().startswith(("SELECT", "WITH"))]


def _updates(statements: list[str]) -> list[str]:
    return [s for s in statements if s.lstrip().upper().startswith("UPDATE")]


class _SQLCounter:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def _hook(self, conn, cursor, statement, parameters, context, executemany):
        self.statements.append(statement)

    def __enter__(self) -> "_SQLCounter":
        self.statements.clear()
        event.listen(engine.sync_engine, "before_cursor_execute", self._hook)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        event.remove(engine.sync_engine, "before_cursor_execute", self._hook)

    @property
    def selects(self) -> list[str]:
        return _selects(self.statements)

    @property
    def updates(self) -> list[str]:
        return _updates(self.statements)


def _req(headers: list[tuple[bytes, bytes]] | None = None, client_host: str = "127.0.0.1") -> Request:
    return Request({
        "type": "http",
        "method": "GET",
        "path": "/test",
        "query_string": b"",
        "headers": headers or [],
        "client": (client_host, 12345),
    })


async def _make_user(db, *, user_type="human", is_active=True, owner_user_id=None, prefix="w184u"):
    uid = str(uuid.uuid4())
    name = f"{prefix}-{uid[:8]}"
    user = User(
        id=uid,
        username=name,
        comparison_username=comparison_identity(name),
        display_name=f"W184 {name}",
        user_type=user_type,
        is_active=is_active,
        owner_user_id=owner_user_id,
    )
    db.add(user)
    await db.flush()
    return user


async def _make_room(db, owner: User, *, transport="hub", is_active=True, prefix="w184r"):
    rid = str(uuid.uuid4())
    room = Room(
        id=rid,
        name=f"{prefix}-{rid[:8]}",
        created_by=owner.id,
        transport=transport,
        xmtp_group_id=f"grp_{rid[:12]}" if transport == "xmtp" else None,
        is_active=is_active,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=rid, user_id=owner.id, role="owner"))
    await db.flush()
    return room


class _FakeWS:
    def __init__(self) -> None:
        self.accepted = False
        self.closed_codes: list[int] = []
        self.sent: list[str] = []

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_codes.append(code)

    async def send_text(self, text_frame: str) -> None:
        self.sent.append(text_frame)


class _NotFoundResp:
    status_code = 404

    def json(self):
        return {}


async def _fake_probe(*args, **kwargs):
    return _NotFoundResp()


# ===========================================================================
# 1. PG17 SQL SELECT & UPDATE reductions (exact count assertions)
# ===========================================================================


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_discovery_register_new_exact_two_selects():
    """AgentDiscovery.register (new, unowned) dropped from 3 -> 2 SELECTs."""
    name = f"w184-new-{uuid.uuid4().hex[:8]}"
    url = f"https://example.com/{name}"
    with (
        patch.object(discovery, "async_session", sessions),
        patch.object(discovery, "validate_agent_card_url", return_value="https://example.com"),
        patch.object(discovery, "safe_probe_agent_url", side_effect=_fake_probe),
    ):
        with _SQLCounter() as sql:
            result = await discovery.AgentDiscovery.register(name, url, ["chat"])
    assert result["status"] == "registered"
    assert isinstance(result["id"], str) and len(result["id"]) > 0
    assert len(sql.selects) == 2, f"expected 2 SELECTs, got {len(sql.selects)}: {sql.selects}"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_discovery_register_update_exact_one_select():
    """AgentDiscovery.register (update, unowned) dropped from 2 -> 1 SELECT."""
    name = f"w184-upd-{uuid.uuid4().hex[:8]}"
    url = f"https://example.com/{name}"
    with (
        patch.object(discovery, "async_session", sessions),
        patch.object(discovery, "validate_agent_card_url", return_value="https://example.com"),
        patch.object(discovery, "safe_probe_agent_url", side_effect=_fake_probe),
    ):
        created = await discovery.AgentDiscovery.register(name, url, ["chat"])
        with _SQLCounter() as sql:
            updated = await discovery.AgentDiscovery.register(name, url, ["chat", "tools"])
    assert updated["status"] == "updated"
    assert updated["id"] == created["id"]
    assert len(sql.selects) == 1, f"expected 1 SELECT, got {len(sql.selects)}: {sql.selects}"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_delivery_authorize_cancel_ack_exact_two_selects():
    """delivery_service.authorize (task_cancel_ack) dropped from 3 -> 2 SELECTs."""
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        room = await _make_room(db, owner)
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
        msg = Message(room_id=room.id, room_seq=1, sender_id=owner.id, sender_type="human", content="hi")
        db.add(msg)
        await db.flush()
        task = A2ATask(room_id=room.id, source_message_id=msg.id, target_agent=agent.username, query="q", status="canceled")
        db.add(task)
        await db.flush()
        delivery = ds.Delivery(
            task_id=task.id,
            message_id=msg.id,
            agent_user_id=agent.id,
            target_room=room.id,
            state="canceled",
            attempt=1,
        )
        db.add(delivery)
        await db.commit()
        did, tid, rid, aid = delivery.delivery_id, task.id, room.id, agent.id

    async with sessions() as db:
        with _SQLCounter() as sql:
            d, t = await ds.authorize(db, aid, {
                "type": "task_cancel_ack",
                "delivery_id": did,
                "task_id": tid,
                "target_room": rid,
                "attempt": 1,
            })
    assert d.delivery_id == did and t.id == tid
    assert len(sql.selects) == 2, f"expected 2 SELECTs, got {len(sql.selects)}: {sql.selects}"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_delivery_authorize_joins_delivery_and_task():
    """delivery_service.authorize issues a single OUTER JOIN query for Delivery + A2ATask."""
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        room = await _make_room(db, owner)
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
        msg = Message(room_id=room.id, room_seq=1, sender_id=owner.id, sender_type="human", content="hi")
        db.add(msg)
        await db.flush()
        task = A2ATask(room_id=room.id, source_message_id=msg.id, target_agent=agent.username, query="q", status="canceled")
        db.add(task)
        await db.flush()
        delivery = ds.Delivery(
            task_id=task.id,
            message_id=msg.id,
            agent_user_id=agent.id,
            target_room=room.id,
            state="canceled",
            attempt=2,
        )
        db.add(delivery)
        await db.commit()
        did, tid, rid, aid = delivery.delivery_id, task.id, room.id, agent.id

    async with sessions() as db:
        with _SQLCounter() as sql:
            await ds.authorize(db, aid, {
                "type": "task_cancel_ack",
                "delivery_id": did,
                "task_id": tid,
                "target_room": rid,
                "attempt": 2,
            })
    assert "LEFT OUTER JOIN" in sql.selects[0].upper()
    assert "a2a_tasks" in sql.selects[0].lower()


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_invites_identity_no_spurious_update_for_long_display_name():
    """Returning cloud agent submitting the same >128-char display name triggers 0 UPDATEs."""
    addr = "0x" + uuid.uuid4().hex[:40].ljust(40, "c")
    long_name = "W" * 175
    async with sessions() as db:
        owner = await _make_user(db)
        await invites_identity._get_or_create_xmtp_agent(db, owner.id, addr, long_name)
        await db.commit()
        owner_id = owner.id

    async with sessions() as db:
        flush_calls = 0
        orig_flush = db.flush

        async def _count_flush(*args, **kwargs):
            nonlocal flush_calls
            flush_calls += 1
            return await orig_flush(*args, **kwargs)

        db.flush = _count_flush  # type: ignore[method-assign]
        with _SQLCounter() as sql:
            agent, created = await invites_identity._get_or_create_xmtp_agent(db, owner_id, addr, long_name)
            await db.commit()
    assert created is False
    assert agent.display_name == long_name[:128]
    assert flush_calls == 0, f"expected 0 flushes for unchanged >128-char display name, got {flush_calls}"
    assert len(sql.updates) == 0, f"expected 0 UPDATEs, got {sql.updates}"


# ===========================================================================
# 2. gateway/routes._safe_public_url hardening
# ===========================================================================


def test_gateway_safe_public_url_rejects_backslash_authority_confusion():
    assert gateway_routes._safe_public_url("https://evil.com\\@good.com") == ""
    assert gateway_routes._safe_public_url("https://good.com\\path") == ""


def test_gateway_safe_public_url_strips_creds_query_and_fragment():
    assert gateway_routes._safe_public_url("https://u:p@example.com:8443/api?tok=1#frag") == "https://example.com:8443/api"


def test_gateway_safe_public_url_brackets_ipv6():
    assert gateway_routes._safe_public_url("https://[::1]:9000/hub") == "https://[::1]:9000/hub"


@pytest.mark.parametrize("bad", ["", "   ", "ftp://example.com", "javascript:alert(1)", "https://ex\u200bample.com", "https://ex\nample.com", "https://a b.com"])
def test_gateway_safe_public_url_rejects_unsafe_inputs(bad):
    assert gateway_routes._safe_public_url(bad) == ""


@seed(_SEED)
@hyp_settings(**HYP)
@given(prefix=st.text(alphabet=st.characters(whitelist_categories=("L", "N")), min_size=1, max_size=8))
def test_prop_gateway_safe_public_url_never_allows_backslash(prefix):
    assert gateway_routes._safe_public_url(f"https://{prefix}.com\\@other.com") == ""


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    host=st.from_regex(r"[a-z]{2,10}\.example", fullmatch=True),
    q=st.text(alphabet=st.characters(whitelist_categories=("L", "N")), min_size=1, max_size=12),
    frag=st.text(alphabet=st.characters(whitelist_categories=("L", "N")), min_size=1, max_size=12),
)
def test_prop_gateway_safe_public_url_never_leaks_query_or_fragment(host, q, frag):
    out = gateway_routes._safe_public_url(f"https://user:secret@{host}/p?k={q}#{frag}")
    assert out == f"https://{host}/p"
    assert "?" not in out and "#" not in out and "@" not in out


def test_gateway_health_endpoint_shape():
    res = asyncio.run(gateway_routes.health())
    assert res == {"status": "ok", "service": "Parlor"}


# ===========================================================================
# 3. repository/routes._service & GitService hardening
# ===========================================================================


@pytest.mark.parametrize("bad_id", ["", ".", "..", "a/b", "a\\b", "bad\x00id", "sur\ud800rog"])
def test_repository_service_rejects_bad_room_ids_with_404(bad_id, tmp_path):
    fake_settings = SimpleNamespace(repository_root=str(tmp_path))
    with patch.object(repo_routes, "get_settings", return_value=fake_settings):
        with pytest.raises(HTTPException) as exc:
            repo_routes._service(bad_id)
    assert exc.value.status_code == 404


def test_repository_service_rejects_symlink_room_dir(tmp_path):
    real = tmp_path / "real"
    (real / ".git").mkdir(parents=True)
    link = tmp_path / "room-link"
    link.symlink_to(real)
    fake_settings = SimpleNamespace(repository_root=str(tmp_path))
    with patch.object(repo_routes, "get_settings", return_value=fake_settings):
        with pytest.raises(HTTPException) as exc:
            repo_routes._service("room-link")
    assert exc.value.status_code == 404


def test_repository_service_rejects_symlink_git_dir(tmp_path):
    outside = tmp_path / "outside_git"
    outside.mkdir()
    room = tmp_path / "room-ok"
    room.mkdir()
    (room / ".git").symlink_to(outside)
    fake_settings = SimpleNamespace(repository_root=str(tmp_path))
    with patch.object(repo_routes, "get_settings", return_value=fake_settings):
        with pytest.raises(HTTPException) as exc:
            repo_routes._service("room-ok")
    assert exc.value.status_code == 404


def test_repository_service_accepts_direct_child_repo(tmp_path):
    room = tmp_path / "room-valid"
    (room / ".git").mkdir(parents=True)
    fake_settings = SimpleNamespace(repository_root=str(tmp_path))
    with patch.object(repo_routes, "get_settings", return_value=fake_settings):
        svc = repo_routes._service("room-valid")
    assert isinstance(svc, GitService)
    assert svc.repo_path == room.resolve()


@seed(_SEED)
@hyp_settings(**HYP)
@given(bad=st.sampled_from(["\x00", "/", "\\", "\ud800", "\udfff"]))
def test_prop_repository_service_rejects_forbidden_chars(bad):
    room_id = f"r{bad}1"
    with pytest.raises(HTTPException) as exc:
        repo_routes._service(room_id)
    assert exc.value.status_code == 404


@seed(_SEED)
@hyp_settings(**HYP)
@given(limit=st.integers(min_value=-1000, max_value=1000))
def test_prop_git_service_log_clamps_limit(limit, tmp_path):
    svc = GitService(tmp_path)
    seen = []

    def fake_output(*args):
        seen.append(args)
        return _GitOutput("", False)

    svc._git_output = fake_output  # type: ignore[method-assign]
    assert svc.log(limit) == []
    expected = max(1, min(50, limit))
    assert seen[0][1] == f"-{expected}"


def test_git_service_complete_lines_drops_truncated_tail():
    lines, truncated = GitService._complete_lines(_GitOutput("a\nb\npartial", True))
    assert lines == ["a", "b"]
    assert truncated is True


def test_git_service_bounded_field_trims_right_spaces():
    assert GitService._bounded_field("hello     ", 4) == "hell"


# ===========================================================================
# 4. auth/rate_limit_proxy multi-header XFF bypass fix & fallback helpers
# ===========================================================================


def test_rate_limit_proxy_walks_all_xff_header_lines():
    """Attacker prepends forged first XFF header; proxy appends real IP in second header."""
    req = _req(
        headers=[
            (b"x-forwarded-for", b"1.2.3.4"),
            (b"x-forwarded-for", b"203.0.113.9"),
        ],
        client_host="10.0.0.5",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["10.0.0.0/8"]):
        assert rate_limit_proxy._client_ip(req) == "203.0.113.9"


def test_rate_limit_proxy_multi_xff_with_trailing_trusted_hop():
    req = _req(
        headers=[
            (b"x-forwarded-for", b"1.2.3.4"),
            (b"x-forwarded-for", b"198.51.100.7, 10.0.0.9"),
        ],
        client_host="10.0.0.5",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["10.0.0.0/8"]):
        assert rate_limit_proxy._client_ip(req) == "198.51.100.7"


def test_rate_limit_proxy_untrusted_direct_ignores_multiple_xff():
    req = _req(
        headers=[
            (b"x-forwarded-for", b"1.2.3.4"),
            (b"x-forwarded-for", b"203.0.113.9"),
        ],
        client_host="198.51.100.2",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["10.0.0.0/8"]):
        assert rate_limit_proxy._client_ip(req) == "198.51.100.2"


def test_rate_limit_proxy_fallback_without_getlist():
    req = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.5"),
        headers={"X-Forwarded-For": "203.0.113.42"},
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["10.0.0.0/8"]):
        assert rate_limit_proxy._client_ip(req) == "203.0.113.42"


def test_rate_limit_proxy_magicmock_headers_falls_back_to_get():
    from unittest.mock import MagicMock

    req = MagicMock()
    req.client.host = "172.18.0.2"
    req.headers.get.return_value = "203.0.113.50, 10.0.0.1"
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["10.0.0.0/8", "172.16.0.0/12"]):
        assert rate_limit_proxy._client_ip(req) == "203.0.113.50"


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    spoofed=st.ip_addresses(v=4).map(str),
    real=st.ip_addresses(v=4).map(str),
)
def test_prop_rate_limit_proxy_ignores_spoofed_earlier_xff_header(spoofed, real):
    assume(not real.startswith("10."))
    req = _req(
        headers=[
            (b"x-forwarded-for", spoofed.encode()),
            (b"x-forwarded-for", real.encode()),
        ],
        client_host="10.0.0.1",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["10.0.0.0/8"]):
        assert rate_limit_proxy._client_ip(req) == real


def test_rate_limit_proxy_unwraps_ipv4_mapped_ipv6():
    assert rate_limit_proxy._unmapped_ipv4_host("::ffff:127.0.0.1") == "127.0.0.1"
    assert rate_limit_proxy._unmapped_ipv4_host("2001:db8::1") == "2001:db8::1"


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    endpoint=st.text(alphabet="abcdefghijklmnopqrstuvwxyz_-", min_size=1, max_size=12),
    ip=st.ip_addresses(v=4).map(str),
    ident=st.text(min_size=1, max_size=20),
)
def test_prop_rate_limit_fallback_keys_and_pairs(endpoint, ip, ident):
    keys = rate_limit_fallback._rate_limit_keys(endpoint, ip, ident)
    assert keys[0] == f"{endpoint}:ip:{ip}"
    if ident:
        assert keys[1] == f"{endpoint}:acc:{ident.strip().casefold()}"
    redis_args = rate_limit_fallback._redis_key_args(keys)
    assert len(redis_args) == 2 * len(keys)


def test_rate_limit_fallback_entry_timestamp_parses_invalid_to_zero():
    assert rate_limit_fallback._entry_timestamp("not-a-number:abc") == 0.0
    assert rate_limit_fallback._entry_timestamp("123.5:mono:rand") == 123.5


# ===========================================================================
# 5. auth/email_otp header-injection & validation hardening
# ===========================================================================


@pytest.mark.parametrize("bad_name", ["Parlor\r\nBcc: evil@example.com", "Parlor\x00", "Parlor\u202e"])
def test_email_otp_rejects_dirty_from_name(bad_name):
    settings = Settings(email_provider="console", environment="test", email_from_name=bad_name)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(email_otp.send_verification_email("user@example.com", "123456", "login", settings))
    assert exc.value.status_code == 503


@pytest.mark.parametrize("bad_from", ["a@example.com\r\nX-Evil: 1", "a@example.com\n"])
def test_email_otp_rejects_dirty_from_address(bad_from):
    settings = Settings(email_provider="console", environment="test", email_from_address=bad_from)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(email_otp.send_verification_email("user@example.com", "123456", "login", settings))
    assert exc.value.status_code == 503


@pytest.mark.parametrize("bad_to", ["user@example.com\r\nBcc: evil@example.com", "user\x00@example.com"])
def test_email_otp_rejects_dirty_to_email(bad_to):
    settings = Settings(email_provider="console", environment="test")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(email_otp.send_verification_email(bad_to, "123456", "login", settings))
    assert exc.value.status_code == 422


def test_email_otp_console_delivery_appends_outbox_cleanly():
    email_otp.TEST_EMAIL_OUTBOX.clear()
    settings = Settings(email_provider="console", environment="test", email_from_name="Parlor")
    asyncio.run(email_otp.send_verification_email("alice@example.com", "654321", "register", settings))
    assert len(email_otp.TEST_EMAIL_OUTBOX) == 1
    assert email_otp.TEST_EMAIL_OUTBOX[0]["to"] == "alice@example.com"
    email_otp.TEST_EMAIL_OUTBOX.clear()


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    local=st.from_regex(r"[a-z][a-z0-9]{1,12}", fullmatch=True),
    domain=st.from_regex(r"[a-z]{2,10}\.(?:com|org|net|io)", fullmatch=True),
)
def test_prop_email_otp_normalize_idempotent(local, domain):
    cleaned, normalized = email_otp.normalize_and_validate_email(f"  {local.upper()}@{domain.upper()}  ")
    assert normalized == f"{local}@{domain}"
    cleaned2, normalized2 = email_otp.normalize_and_validate_email(cleaned)
    assert cleaned2 == cleaned and normalized2 == normalized


@seed(_SEED)
@hyp_settings(**HYP)
@given(code=st.text(min_size=0, max_size=10))
def test_prop_email_otp_code_canonical_ascii_digits_only(code):
    expected = len(code) == 6 and all("0" <= c <= "9" for c in code)
    assert email_otp._otp_code_is_canonical(code) is expected


def test_email_otp_rejects_fullwidth_digits():
    assert email_otp._otp_code_is_canonical("１２３４５６") is False


def test_email_otp_rejects_control_chars_and_double_dots():
    for bad in ["a..b@example.com", ".a@example.com", "a@example..com", "a\x00@example.com", "a\u200b@example.com"]:
        with pytest.raises(HTTPException) as exc:
            email_otp.normalize_and_validate_email(bad)
        assert exc.value.status_code == 422


# ===========================================================================
# 6. core/json_boundary raw surrogate & CESU-8 hardening
# ===========================================================================


@pytest.mark.parametrize("bad", ["\ud800", "\udbff", "\udc00", "\udfff", '{"k":"\ud800"}', '{"k":"\udc01"}'])
def test_json_boundary_rejects_raw_unpaired_surrogates(bad):
    assert json_boundary.json_text_has_forbidden_escape(bad) is True


@pytest.mark.parametrize("bad_bytes", [b"\xed\xa0\x80", b"\xed\xbf\xbf", b'{"a":"\xed\xb0\x80"}'])
def test_json_boundary_rejects_raw_cesu8_surrogate_bytes(bad_bytes):
    assert json_boundary.json_text_has_forbidden_escape(bad_bytes) is True


def test_json_boundary_accepts_valid_surrogate_pair_escape_and_emoji():
    assert json_boundary.json_text_has_forbidden_escape('{"e":"\\uD83D\\uDE00"}') is False
    assert json_boundary.json_text_has_forbidden_escape('{"e":"😀"}') is False


def test_json_boundary_rejects_escaped_nul_and_raw_nul():
    assert json_boundary.json_text_has_forbidden_escape('{"a":"\\u0000"}') is True
    assert json_boundary.json_text_has_forbidden_escape(b'{"a":"\x00"}') is True


@seed(_SEED)
@hyp_settings(**HYP)
@given(cp=st.integers(min_value=0xD800, max_value=0xDFFF))
def test_prop_json_boundary_rejects_every_surrogate_codepoint(cp):
    assert json_boundary.json_text_has_forbidden_escape(chr(cp)) is True


@seed(_SEED)
@hyp_settings(**HYP)
@given(depth=st.integers(min_value=1, max_value=50))
def test_prop_json_depth_exceeded_matches_threshold(depth):
    src = "[" * depth + "]" * depth
    assert json_boundary.json_depth_exceeded(src, max_depth=32) is (depth > 32)


def test_json_tree_has_nonfinite_number_handles_cycles():
    node: list = []
    node.append(node)
    assert json_boundary.json_tree_has_nonfinite_number(node) is False
    node.append(float("inf"))
    assert json_boundary.json_tree_has_nonfinite_number(node) is True


# ===========================================================================
# 7. core/security hardening
# ===========================================================================


@pytest.mark.parametrize("bad_exp", [float("nan"), float("inf"), float("-inf"), True, False, "123", None])
def test_security_revoke_session_rejects_nonfinite_or_bool_expiry(bad_exp):
    assert security.revoke_session("sid1234567890abcd", bad_exp) is False


@pytest.mark.parametrize("bad_ticket", [None, 123, "", "x" * 257, "bad\ud800ticket", "tail\udfff"])
def test_security_consume_ws_ticket_rejects_invalid_or_surrogate(bad_ticket):
    assert security.consume_ws_ticket(bad_ticket) is None


def _sign_raw_token(payload: dict) -> str:
    settings = security.get_settings()
    body = security._b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(settings.auth_secret_key.encode(), body.encode(), hashlib.sha256)
    return f"{body}.{security._b64(sig.digest())}"


@pytest.mark.parametrize("bad_sub", [123, ["a"], {"a": 1}, True])
def test_security_decode_access_token_rejects_non_string_sub(bad_sub):
    token = _sign_raw_token({"sub": bad_sub, "typ": "agent", "exp": int(time.time()) + 600})
    with pytest.raises(HTTPException) as exc:
        security.decode_access_token(token, validate_session=False)
    assert exc.value.status_code == 401


@pytest.mark.parametrize("bad_typ", [123, ["agent"], True])
def test_security_decode_access_token_rejects_non_string_typ(bad_typ):
    token = _sign_raw_token({"sub": "u1", "typ": bad_typ, "exp": int(time.time()) + 600})
    with pytest.raises(HTTPException) as exc:
        security.decode_access_token(token, validate_session=False)
    assert exc.value.status_code == 401


def test_security_coerce_revoked_before_rejects_malformed():
    assert security._coerce_revoked_before(None) is None
    assert security._coerce_revoked_before("{bad") == {"malformed": True}
    assert security._coerce_revoked_before({"cutoff": float("nan"), "keep_sid": "s"}) == {"malformed": True}
    assert security._coerce_revoked_before({"cutoff": 10.0, "keep_sid": ""}) == {"malformed": True}
    assert security._coerce_revoked_before({"cutoff": 10.0, "keep_sid": "s1"}) == {"cutoff": 10.0, "keep_sid": "s1"}


def test_security_ws_ticket_session_expired():
    assert security.ws_ticket_session_expired({}, now=100.0) is True
    assert security.ws_ticket_session_expired({"session_exp": 99.0}, now=100.0) is True
    assert security.ws_ticket_session_expired({"session_exp": 100.0}, now=100.0) is True
    assert security.ws_ticket_session_expired({"session_exp": 101.0}, now=100.0) is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(val=st.floats(allow_nan=True, allow_infinity=True))
def test_prop_security_finite_number_matches_math_isfinite(val):
    res = security._finite_number(val)
    if math.isfinite(val):
        assert res == val
    else:
        assert res is None


# ===========================================================================
# 8. ws/connection_manager over-cap cleanup & deep-frame recursion guard
# ===========================================================================


@pytest.mark.asyncio
async def test_ws_connect_over_user_cap_does_not_leak_empty_room_bucket():
    mgr = ws_mod.ConnectionManager()
    # Force an immediate over-cap rejection on an empty room to prove cleanup runs.
    ws = _FakeWS()
    with patch.object(ws_mod, "MAX_CONNECTIONS_PER_ROOM", 0):
        with pytest.raises(ws_mod.ConnectionLimitExceeded):
            await mgr.connect("empty-room-cap", ws, user_id="u1")
    assert "empty-room-cap" not in mgr._connections
    assert ws.closed_codes == [4029]


def test_ws_fanout_cache_key_handles_deeply_nested_payload_without_recursion_error():
    mgr = ws_mod.ConnectionManager()
    nested: dict = {"leaf": 1}
    for _ in range(1500):
        nested = {"n": nested}
    payload = {"type": "room_updated", "data": nested}
    assert mgr._fanout_cache_key(payload) is None


def test_ws_json_depth_within_limit_boundary():
    ok = [1]
    for _ in range(30):
        ok = [ok]
    assert ws_mod._json_depth_within_limit(ok, max_depth=32) is True
    too_deep = [ok]
    too_deep = [too_deep]
    assert ws_mod._json_depth_within_limit(too_deep, max_depth=32) is False


@pytest.mark.asyncio
async def test_ws_disconnect_wrong_room_cleans_real_room():
    mgr = ws_mod.ConnectionManager()
    ws = _FakeWS()
    await mgr.connect("room-a", ws, user_id="u1")
    mgr.register(ws, "room-a", "u1", "c1")
    await mgr.identify("room-a", ws, {"sender_id": "u1", "sender_name": "U1", "sender_type": "human"})
    removed = mgr.disconnect("wrong-room", ws)
    assert removed is not None and removed["sender_id"] == "u1"
    assert "room-a" not in mgr._connections
    assert ws not in mgr.online


def test_ws_presence_snapshot_returns_isolated_copies():
    mgr = ws_mod.ConnectionManager()
    ws = _FakeWS()
    asyncio.run(mgr.identify("r1", ws, {"sender_id": "u1", "sender_name": "Alice", "sender_type": "human"}))
    snap = mgr.presence_snapshot("r1")
    snap[0]["sender_name"] = "MUTATED"
    assert mgr.presence_snapshot("r1")[0]["sender_name"] == "Alice"


def test_ws_encode_once_rejects_nonfinite_json():
    mgr = ws_mod.ConnectionManager()
    with pytest.raises(ValueError, match="non-finite"):
        mgr._encode_once({"type": "room_updated", "x": float("nan")})


# ===========================================================================
# 9. core/pagination, core/text, core/eip191 Hypothesis properties
# ===========================================================================


@seed(_SEED)
@hyp_settings(**HYP)
@given(n=st.integers(min_value=-10**9, max_value=10**9))
def test_prop_pagination_canonical_integer_roundtrip(n):
    s = str(n)
    assert pagination.is_canonical_integer_text(s) is True
    assert pagination.canonical_integer_boundary(s) == n
    assert pagination.canonical_integer_query_value([s], n) is True
    assert pagination.canonical_integer_query_value([s, s], n) is False


@pytest.mark.parametrize("bad", ["+1", "01", "-0", " 1", "1 ", "1.0", True, False])
def test_pagination_rejects_noncanonical_integers(bad):
    if isinstance(bad, str):
        assert pagination.is_canonical_integer_text(bad) is False
    with pytest.raises(ValueError):
        pagination.canonical_integer_boundary(bad)


@seed(_SEED)
@hyp_settings(**HYP)
@given(blank=st.sampled_from(["\u115f", "\u1160", "\u2800", "\u3164", "\uffa0", "\u200b", "\u202e"]))
def test_prop_text_visually_blank_names_normalize_to_none(blank):
    assert text.normalize_visible_name(blank * 3) is None
    assert text.has_invisible_metadata_chars(f"a{blank}b") is True


def test_text_machine_id_and_xmtp_group_id_boundaries():
    assert text.machine_id_text_is_exact("room-123") is True
    assert text.machine_id_text_is_exact(" room-123") is False
    assert text.machine_id_text_is_exact("room\u200b") is False
    assert text.validate_xmtp_group_id("grp_abc123") == "grp_abc123"
    with pytest.raises(ValueError):
        text.validate_xmtp_group_id("grp bad")


def test_eip191_address_and_nonce_identifier_boundaries():
    addr = "0x" + "Ab" * 20
    assert eip191.normalize_address(addr) == addr.lower()
    with pytest.raises(HTTPException) as exc:
        eip191.normalize_address("0x1234")
    assert exc.value.status_code == 422
    assert eip191.nonce_identifier_is_canonical("abc_123-XYZ") is True
    assert eip191.nonce_identifier_is_canonical("bad/id") is False
    with pytest.raises(HTTPException) as exc2:
        eip191.recover_signer("msg", "0x" + "1" * 10)
    assert exc2.value.status_code == 422


# ===========================================================================
# 10. helper/schemas, helper/work_state, permissions/service properties
# ===========================================================================


@seed(_SEED)
@hyp_settings(**HYP)
@given(kind=st.text(min_size=1, max_size=24))
def test_prop_helper_trust_tier_always_valid(kind):
    assert helper_schemas.trust_tier(kind) in ("local-cli", "cloud-api", "custom-webhook")


def test_helper_heartbeat_rejects_duplicate_seat_ids():
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(seats=[
            {"seat_id": "s1", "status": "running"},
            {"seat_id": "s1", "status": "stopped"},
        ])


def test_helper_pair_request_rejects_invisible_device_name():
    with pytest.raises(ValidationError):
        helper_schemas.PairRequest(code="mpc_a.b", device_name="\u200b\u3164", platform="darwin")


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    e1=st.integers(min_value=1, max_value=5),
    s1=st.integers(min_value=1, max_value=5),
    e2=st.integers(min_value=1, max_value=5),
    s2=st.integers(min_value=1, max_value=5),
)
def test_prop_work_state_write_accepted_matches_lex_order(e1, s1, e2, s2):
    cur = ws_store._StoredRecord("working", 100, ordering=ws_store.WorkStateOrdering(e1, s1))
    cand = ws_store._StoredRecord("blocked", 50, ordering=ws_store.WorkStateOrdering(e2, s2))
    assert ws_store._write_accepted(cand, cur) is ((e2, s2) > (e1, s1))


def test_work_state_update_requires_paired_epoch_seq():
    with pytest.raises(ValidationError):
        ws_store.WorkStateUpdate(work_state="working", epoch=1)
    with pytest.raises(ValidationError):
        ws_store.WorkStateUpdate(work_state="working", seq=1)
    with pytest.raises(ValidationError):
        ws_store.WorkStateUpdate(work_state="working", epoch=True, seq=1)


def test_work_state_parse_stored_rejects_extra_keys():
    assert ws_store._parse_stored(json.dumps({"work_state": "working", "updated_at": 10, "extra": "leak"})) is None
    parsed = ws_store._parse_stored(json.dumps({"work_state": "working", "updated_at": 10}))
    assert parsed is not None and parsed.work_state == "working"


def test_permissions_role_hierarchy_monotonic():
    assert permissions_service.roles_at_least("viewer") == ("viewer", "member", "owner")
    assert permissions_service.roles_at_least("member") == ("member", "owner")
    assert permissions_service.roles_at_least("owner") == ("owner",)


@pytest.mark.parametrize("role,min_role,allowed", [
    ("viewer", "viewer", True),
    ("viewer", "member", False),
    ("member", "member", True),
    ("member", "owner", False),
    ("owner", "owner", True),
    ("unknown", "viewer", False),
])
def test_permissions_ensure_room_role_matrix(role, min_role, allowed):
    room = SimpleNamespace(is_active=True)
    perm = SimpleNamespace(role=role)
    if allowed:
        assert permissions_service.ensure_room_role(room, perm, min_role) is perm
    else:
        with pytest.raises(permissions_service.PermissionDenied):
            permissions_service.ensure_room_role(room, perm, min_role)


# ===========================================================================
# 11. Real DB integration tests (delivery_service, helper, discovery, eip191, invites_identity)
# ===========================================================================


@pytest.mark.parametrize("bad_did", _UNSTORABLE_IDS)
@pytest.mark.asyncio
async def test_delivery_authorize_rejects_unstorable_delivery_ids(bad_did):
    async with sessions() as db:
        with pytest.raises(ds.DeliveryDenied):
            await ds.authorize(db, "agent-1", {
                "type": "task_cancel_ack",
                "delivery_id": bad_did,
                "task_id": "t1",
                "target_room": "r1",
                "attempt": 1,
            })


@pytest.mark.asyncio
async def test_delivery_authorize_rejects_bool_attempt_and_mismatched_fields():
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        room = await _make_room(db, owner)
        msg = Message(room_id=room.id, room_seq=1, sender_id=owner.id, sender_type="human", content="hi")
        db.add(msg)
        await db.flush()
        task = A2ATask(room_id=room.id, source_message_id=msg.id, target_agent=agent.username, query="q", status="canceled")
        db.add(task)
        await db.flush()
        delivery = ds.Delivery(
            task_id=task.id, message_id=msg.id, agent_user_id=agent.id,
            target_room=room.id, state="canceled", attempt=1,
        )
        db.add(delivery)
        await db.commit()
        did, tid, rid, aid = delivery.delivery_id, task.id, room.id, agent.id

    async with sessions() as db:
        for bad_raw in [
            {"type": "task_cancel_ack", "delivery_id": did, "task_id": tid, "target_room": rid, "attempt": True},
            {"type": "task_cancel_ack", "delivery_id": did, "task_id": tid, "target_room": "other", "attempt": 1},
            {"type": "task_cancel_ack", "delivery_id": did, "task_id": "other", "target_room": rid, "attempt": 1},
        ]:
            with pytest.raises(ds.DeliveryDenied):
                await ds.authorize(db, aid, bad_raw)


@pytest.mark.asyncio
async def test_discovery_register_deactivates_old_url_for_same_name():
    name = f"w184-swap-{uuid.uuid4().hex[:8]}"
    u1 = f"https://example.com/{name}/v1"
    u2 = f"https://example.com/{name}/v2"
    with (
        patch.object(discovery, "async_session", sessions),
        patch.object(discovery, "validate_agent_card_url", return_value="https://example.com"),
        patch.object(discovery, "safe_probe_agent_url", side_effect=_fake_probe),
    ):
        r1 = await discovery.AgentDiscovery.register(name, u1, ["chat"])
        r2 = await discovery.AgentDiscovery.register(name, u2, ["chat"])
    assert r1["status"] == "registered" and r2["status"] == "registered"
    assert r1["id"] != r2["id"]
    async with sessions() as db:
        rec1 = await db.get(AgentCardRecord, r1["id"])
        rec2 = await db.get(AgentCardRecord, r2["id"])
        assert rec1 is not None and rec1.is_active is False
        assert rec2 is not None and rec2.is_active is True


@pytest.mark.asyncio
async def test_invites_identity_conflict_for_non_agent_username():
    addr = "0x" + uuid.uuid4().hex[:40].ljust(40, "d")
    async with sessions() as db:
        owner = await _make_user(db)
        uname = invites_identity._agent_username_for_address(addr)
        db.add(User(
            username=uname,
            comparison_username=comparison_identity(uname),
            display_name="Human Squat",
            user_type="human",
            is_active=True,
        ))
        await db.flush()
        with pytest.raises(HTTPException) as exc:
            await invites_identity._get_or_create_xmtp_agent(db, owner.id, addr, "Bot")
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_eip191_nonce_issue_verify_replay_and_wrong_signer():
    acct = Account.create()
    other = Account.create()
    resource = f"res_{uuid.uuid4().hex[:12]}"
    async with sessions() as db:
        nonce, message, _expires = await eip191.issue_nonce(
            db, action=eip191.ACTION_BIND_ADDRESS, resource=resource, address=acct.address,
        )
        await db.commit()

    wrong_sig = "0x" + other.sign_message(encode_defunct(text=message)).signature.hex().removeprefix("0x")
    async with sessions() as db:
        with pytest.raises(HTTPException) as exc:
            await eip191.require_signed_nonce(
                db, action=eip191.ACTION_BIND_ADDRESS, resource=resource,
                address=acct.address, nonce=nonce, signature=wrong_sig,
            )
    assert exc.value.status_code == 422

    good_sig = "0x" + acct.sign_message(encode_defunct(text=message)).signature.hex().removeprefix("0x")
    async with sessions() as db:
        await eip191.require_signed_nonce(
            db, action=eip191.ACTION_BIND_ADDRESS, resource=resource,
            address=acct.address, nonce=nonce, signature=good_sig,
        )
        await db.commit()

    async with sessions() as db:
        with pytest.raises(HTTPException) as exc2:
            await eip191.require_signed_nonce(
                db, action=eip191.ACTION_BIND_ADDRESS, resource=resource,
                address=acct.address, nonce=nonce, signature=good_sig,
            )
    assert exc2.value.status_code == 409


@pytest.mark.asyncio
async def test_helper_ensure_revocation_intent_idempotent_and_hub_returns_none():
    async with sessions() as db:
        owner = await _make_user(db)
        hub_room = await _make_room(db, owner, transport="hub")
        xmtp_room = await _make_room(db, owner, transport="xmtp")
        res_hub = await helper_service.ensure_revocation_intent(
            db, room_id=hub_room.id, target_type="member", target_key=f"member:{hub_room.id}:{owner.id}",
            target_user_id=owner.id, target_seat_id=None, target_xmtp_address=None,
            requested_by=owner.id, reason="owner_removed",
        )
        assert res_hub is None
        r1 = await helper_service.ensure_revocation_intent(
            db, room_id=xmtp_room.id, target_type="member", target_key=f"member:{xmtp_room.id}:{owner.id}",
            target_user_id=owner.id, target_seat_id=None, target_xmtp_address=None,
            requested_by=owner.id, reason="owner_removed",
        )
        r2 = await helper_service.ensure_revocation_intent(
            db, room_id=xmtp_room.id, target_type="member", target_key=f"member:{xmtp_room.id}:{owner.id}",
            target_user_id=owner.id, target_seat_id=None, target_xmtp_address=None,
            requested_by=owner.id, reason="owner_removed",
        )
        assert r1 is not None and r2 is not None and r1.id == r2.id
        assert r1.generation == 1 and r1.status == "revoking"


@pytest.mark.asyncio
async def test_helper_revoke_retires_live_seats_and_releases_membership():
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        room = await _make_room(db, owner, transport="xmtp")
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
        helper = HelperDevice(
            owner_user_id=owner.id, device_name="Laptop", platform="darwin",
            token_hash=uuid.uuid4().hex + uuid.uuid4().hex, token_salt="b" * 32,
        )
        db.add(helper)
        await db.flush()
        seat = AgentSeat(
            helper_id=helper.id, agent_user_id=agent.id, room_id=room.id,
            agent_key="codex-main", kind="codex", xmtp_address="0x" + "5" * 40, source="helper",
        )
        db.add(seat)
        await db.commit()
        owner_id, helper_id, seat_id, room_id, agent_id = owner.id, helper.id, seat.id, room.id, agent.id

    async with sessions() as db:
        await helper_service.revoke_helper(db, owner_id, helper_id)

    async with sessions() as db:
        refreshed_helper = await db.get(HelperDevice, helper_id)
        refreshed_seat = await db.get(AgentSeat, seat_id)
        perm = (await db.execute(select(RoomPermission).where(
            RoomPermission.room_id == room_id, RoomPermission.user_id == agent_id,
        ))).scalar_one_or_none()
        intent = await service_revocation.active_revocation_for_seat(db, refreshed_seat)
    assert refreshed_helper is not None and refreshed_helper.revoked_at is not None
    assert refreshed_seat is not None and refreshed_seat.removed_at is not None
    assert perm is None
    assert intent is not None and intent.status == "revoking"


@pytest.mark.asyncio
async def test_permissions_get_room_access_inactive_room_denied():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, is_active=False)
        with pytest.raises(permissions_service.PermissionDenied):
            await permissions_service.require_role(room.id, owner, db, min_role="viewer")
        loaded_room, loaded_perm = await permissions_service.get_room_access(room.id, owner, db)
    assert loaded_room is not None and loaded_room.is_active is False
    assert loaded_perm is not None and loaded_perm.role == "owner"
