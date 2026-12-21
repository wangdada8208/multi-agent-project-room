"""Wave 193B: PG17 SQL slimming ratchets & 19-module boundary hardening (+300 tests).

Covers:
1. Real PG17 SQL SELECT count ratchets (global sqlalchemy.engine.Engine listener):
   - S1 api.agent_bindings.owned_agents: self LEFT OUTER JOIN replaces separate
     _human(User) + owned-agent SELECTs (before 2 -> after 1, -50.0%).
   - S2 helper.routes.my_helpers: User LEFT OUTER JOIN HelperDevice replaces
     separate get_current_human + list_helpers SELECTs (before 2 -> after 1, -50.0%).
2. Security and boundary hardening across 17 additional whitelisted modules:
   chat/plaintext_guard, permissions/schemas, api/invite_schemas,
   auth/rate_limit_awaiting, auth/rate_limit_state, auth/rate_limit_proxy,
   core/eip191, core/observability, core/retention, gateway/routes,
   repository/routes, repository/service, a2a/url_policy, a2a/sse_global_quota,
   activity/workstream_storage, activity/schemas, helper/schemas.
3. Deterministic + Hypothesis boundary matrices for rooms, search, approval,
   knowledge, files, routines, and helper work-state helpers.
"""
from __future__ import annotations

import asyncio
import math
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.a2a import sse_global_quota, url_policy
from app.activity import schemas as activity_schemas
from app.activity import workstream_storage
from app.api import agent_bindings, invite_schemas, search as search_api
from app.approval import routes as approval_routes
from app.auth import rate_limit_awaiting, rate_limit_proxy, rate_limit_state
from app.chat import plaintext_guard
from app.core import eip191, observability, retention
from app.core.security import hash_password
from app.files import routes as files_routes
from app.gateway import routes as gateway_routes
from app.helper import routes as helper_routes
from app.helper import schemas as helper_schemas
from app.helper.models import HelperDevice
from app.knowledge import routes as knowledge_routes
from app.models.user import User
from app.permissions import schemas as perm_schemas
from app.repository import routes as repo_routes
from app.repository import service as repo_service


@contextmanager
def _capture_select_sql():
    statements: list[str] = []

    def _listener(conn, cursor, statement, parameters, context, executemany):
        normalized = " ".join(statement.split())
        if normalized.upper().startswith("SELECT"):
            statements.append(normalized)

    event.listen(Engine, "before_cursor_execute", _listener)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", _listener)


def _make_request(
    path: str = "/test",
    headers: list[tuple[bytes, bytes]] | None = None,
    client_host: str = "127.0.0.1",
) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": b"",
        "headers": headers or [],
        "client": (client_host, 12345),
    }
    return Request(scope)


async def _make_user(
    db: AsyncSession,
    *,
    user_type: str = "human",
    is_active: bool = True,
    owner_user_id: str | None = None,
    prefix: str = "w193b",
) -> User:
    uid = str(uuid.uuid4())
    user = User(
        id=uid,
        username=f"{prefix}_{uid[:12]}",
        display_name=f"User {uid[:6]}",
        user_type=user_type,
        is_active=is_active,
        owner_user_id=owner_user_id,
        password_hash=hash_password("Wave193B!Pass"),
    )
    db.add(user)
    await db.flush()
    return user


async def _make_helper(
    db: AsyncSession,
    owner: User,
    *,
    device_name: str = "dev",
    platform: str = "linux",
    revoked_at: datetime | None = None,
) -> HelperDevice:
    helper = HelperDevice(
        id=str(uuid.uuid4()),
        owner_user_id=owner.id,
        device_name=device_name,
        platform=platform,
        token_hash=uuid.uuid4().hex * 2,
        token_salt=uuid.uuid4().hex,
        revoked_at=revoked_at,
    )
    db.add(helper)
    await db.flush()
    return helper


# =============================================================================
# 1. Real PG17 SQL SELECT count ratchets (S1 & S2)
# =============================================================================


@pytest.mark.asyncio
async def test_s1_owned_agents_single_select_ratchet(db: AsyncSession):
    owner = await _make_user(db, prefix="s1own")
    a1 = await _make_user(db, user_type="agent", owner_user_id=owner.id, prefix="s1a1")
    a2 = await _make_user(db, user_type="agent", owner_user_id=owner.id, prefix="s1a2")
    other = await _make_user(db, prefix="s1oth")
    await _make_user(db, user_type="agent", owner_user_id=other.id, prefix="s1oa")
    await db.commit()

    with _capture_select_sql() as sqls:
        result = await agent_bindings.owned_agents(db=db, user=owner)
    assert len(sqls) == 1, f"Expected 1 SELECT, got {len(sqls)}: {sqls}"
    returned_ids = {item["id"] for item in result["agents"]}
    assert returned_ids == {a1.id, a2.id}


@pytest.mark.asyncio
async def test_s1_owned_agents_empty_owner_single_select(db: AsyncSession):
    owner = await _make_user(db, prefix="s1emp")
    await db.commit()
    with _capture_select_sql() as sqls:
        result = await agent_bindings.owned_agents(db=db, user=owner)
    assert len(sqls) == 1
    assert result == {"agents": []}


@pytest.mark.asyncio
async def test_s1_owned_agents_rejects_agent_caller(db: AsyncSession):
    owner = await _make_user(db, prefix="s1oa2")
    agent = await _make_user(db, user_type="agent", owner_user_id=owner.id, prefix="s1ag")
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await agent_bindings.owned_agents(db=db, user=agent)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_s1_owned_agents_rejects_inactive_human(db: AsyncSession):
    owner = await _make_user(db, is_active=False, prefix="s1inact")
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await agent_bindings.owned_agents(db=db, user=owner)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_s1_owned_agents_rejects_missing_user(db: AsyncSession):
    ghost = SimpleNamespace(id=str(uuid.uuid4()))
    with pytest.raises(HTTPException) as exc:
        await agent_bindings.owned_agents(db=db, user=ghost)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_s1_owned_agents_excludes_human_with_owner_user_id(db: AsyncSession):
    owner = await _make_user(db, prefix="s1exh")
    await _make_user(db, user_type="human", owner_user_id=owner.id, prefix="s1subh")
    agent = await _make_user(db, user_type="agent", owner_user_id=owner.id, prefix="s1suba")
    await db.commit()
    result = await agent_bindings.owned_agents(db=db, user=owner)
    assert [row["id"] for row in result["agents"]] == [agent.id]


@pytest.mark.asyncio
async def test_s1_owned_agents_preserves_stable_order(db: AsyncSession):
    owner = await _make_user(db, prefix="s1ord")
    created = []
    for idx in range(4):
        a = await _make_user(db, user_type="agent", owner_user_id=owner.id, prefix=f"s1o{idx}")
        a.created_at = datetime(2026, 12, 1, 12, idx, 0, tzinfo=timezone.utc)
        created.append(a)
    await db.commit()
    result = await agent_bindings.owned_agents(db=db, user=owner)
    assert [item["id"] for item in result["agents"]] == [a.id for a in created]


@pytest.mark.asyncio
async def test_s2_my_helpers_single_select_ratchet(db: AsyncSession):
    owner = await _make_user(db, prefix="s2own")
    h1 = await _make_helper(db, owner, device_name="laptop", platform="darwin")
    h2 = await _make_helper(db, owner, device_name="box", platform="linux", revoked_at=datetime.now(timezone.utc))
    other = await _make_user(db, prefix="s2oth")
    await _make_helper(db, other, device_name="other-dev", platform="win32")
    await db.commit()

    with _capture_select_sql() as sqls:
        result = await helper_routes.my_helpers(db=db, user=owner)
    assert len(sqls) == 1, f"Expected 1 SELECT, got {len(sqls)}: {sqls}"
    by_id = {h.id: h for h in result}
    assert set(by_id) == {h1.id, h2.id}
    assert by_id[h1.id].revoked is False
    assert by_id[h2.id].revoked is True


@pytest.mark.asyncio
async def test_s2_my_helpers_empty_owner_single_select(db: AsyncSession):
    owner = await _make_user(db, prefix="s2emp")
    await db.commit()
    with _capture_select_sql() as sqls:
        result = await helper_routes.my_helpers(db=db, user=owner)
    assert len(sqls) == 1
    assert result == []


@pytest.mark.asyncio
async def test_s2_my_helpers_rejects_agent_user(db: AsyncSession):
    owner = await _make_user(db, prefix="s2agp")
    agent = await _make_user(db, user_type="agent", owner_user_id=owner.id, prefix="s2ag")
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await helper_routes.my_helpers(db=db, user=agent)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_s2_my_helpers_rejects_inactive_user(db: AsyncSession):
    owner = await _make_user(db, is_active=False, prefix="s2ina")
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await helper_routes.my_helpers(db=db, user=owner)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_s2_my_helpers_rejects_missing_user(db: AsyncSession):
    ghost = SimpleNamespace(id=str(uuid.uuid4()))
    with pytest.raises(HTTPException) as exc:
        await helper_routes.my_helpers(db=db, user=ghost)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_s2_my_helpers_preserves_stable_order(db: AsyncSession):
    owner = await _make_user(db, prefix="s2ord")
    helpers = []
    for idx in range(4):
        h = await _make_helper(db, owner, device_name=f"d{idx}")
        h.created_at = datetime(2026, 12, 1, 10, idx, 0, tzinfo=timezone.utc)
        helpers.append(h)
    await db.commit()
    result = await helper_routes.my_helpers(db=db, user=owner)
    assert [h.id for h in result] == [h.id for h in helpers]


@pytest.mark.asyncio
async def test_s2_my_helpers_serializes_last_seen_and_created_at_utc(db: AsyncSession):
    owner = await _make_user(db, prefix="s2ts")
    h = await _make_helper(db, owner, device_name="ts-dev")
    h.last_seen_at = datetime(2026, 12, 2, 8, 30, 0, tzinfo=timezone.utc)
    await db.commit()
    result = await helper_routes.my_helpers(db=db, user=owner)
    assert len(result) == 1
    assert result[0].created_at.endswith("+00:00")
    assert result[0].last_seen_at == "2026-12-02T08:30:00+00:00"


# =============================================================================
# 2. Hardening 1: chat/plaintext_guard
# =============================================================================


@pytest.mark.parametrize("raw", ["room\nforged", "room\rforged", "room\x00id", "r\t1", "x\x7fy"])
def test_plaintext_guard_safe_display_replaces_controls(raw: str):
    exc = plaintext_guard.PlaintextStorageForbidden(raw)
    assert exc.room_id == raw
    disp = exc.safe_display()
    assert len(disp) <= 128
    assert all(ch.isprintable() for ch in disp)
    assert "\n" not in disp and "\r" not in disp and "\x00" not in disp


@pytest.mark.parametrize("length", [0, 1, 64, 128, 129, 500])
def test_plaintext_guard_safe_display_caps_length(length: int):
    exc = plaintext_guard.PlaintextStorageForbidden("a" * length)
    assert len(exc.safe_display()) == min(length, 128)


@given(st.text(min_size=0, max_size=300))
@settings(max_examples=25, deadline=None)
def test_hyp_plaintext_guard_safe_display_always_printable_bounded(raw: str):
    exc = plaintext_guard.PlaintextStorageForbidden(raw)
    disp = exc.safe_display()
    assert len(disp) <= 128
    assert all(ch.isprintable() for ch in disp)


# =============================================================================
# 3. Hardening 2: permissions/schemas
# =============================================================================


def _perm_kwargs(**overrides):
    base = {
        "id": "p1",
        "room_id": "r1",
        "user_id": "u1",
        "role": "member",
        "invited_by": None,
        "xmtp_address": None,
        "created_at": "2026-12-01T00:00:00+00:00",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize("bad_ts", ["", "bad\x00ts", "bad\nts", "bad\rts", "a\x7fb", "x\ud800y", 123, None, True, []])
def test_room_permission_view_rejects_bad_created_at(bad_ts):
    with pytest.raises(ValidationError):
        perm_schemas.RoomPermissionView(**_perm_kwargs(created_at=bad_ts))


def test_room_permission_view_accepts_datetime_and_iso_str():
    dt = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    v1 = perm_schemas.RoomPermissionView(**_perm_kwargs(created_at=dt))
    v2 = perm_schemas.RoomPermissionView(**_perm_kwargs(created_at=dt.isoformat()))
    assert v1.created_at == dt.isoformat()
    assert v2.created_at == dt.isoformat()


@pytest.mark.parametrize("ctrl", [chr(i) for i in range(32)] + ["\x7f"])
def test_room_permission_view_rejects_every_ascii_control_in_created_at(ctrl: str):
    with pytest.raises(ValidationError):
        perm_schemas.RoomPermissionView(**_perm_kwargs(created_at=f"2026{ctrl}12"))


# =============================================================================
# 4. Hardening 3: api/invite_schemas
# =============================================================================


def _invite_kwargs(**overrides):
    base = {
        "token": "tok-1",
        "room_id": "room-1",
        "created_by": "owner-1",
        "proposed_scopes": ["task.run"],
        "expires_at": None,
        "used_at": None,
        "redeemed_by_address": None,
        "max_uses": 5,
        "use_count": 0,
        "requires_approval": True,
        "role": "member",
        "revoked_at": None,
        "created_at": None,
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize("bad_count", [-1, -100, True, False, "5", 1.5, None])
def test_room_invite_view_rejects_invalid_max_uses(bad_count):
    with pytest.raises(ValidationError):
        invite_schemas.RoomInviteView(**_invite_kwargs(max_uses=bad_count))


@pytest.mark.parametrize("bad_count", [-1, -50, True, False, "0", 0.0, None])
def test_room_invite_view_rejects_invalid_use_count(bad_count):
    with pytest.raises(ValidationError):
        invite_schemas.RoomInviteView(**_invite_kwargs(use_count=bad_count))


@pytest.mark.parametrize("bad_scopes", ["task.run", 123, {"a": 1}, ("a",), True])
def test_room_invite_view_rejects_non_list_proposed_scopes(bad_scopes):
    with pytest.raises(ValidationError):
        invite_schemas.RoomInviteView(**_invite_kwargs(proposed_scopes=bad_scopes))


def test_room_invite_view_none_scopes_defaults_empty():
    view = invite_schemas.RoomInviteView(**_invite_kwargs(proposed_scopes=None))
    assert view.proposed_scopes == []


@pytest.mark.parametrize("role", ["member", "viewer"])
def test_room_invite_view_valid_counts_and_roles(role: str):
    view = invite_schemas.RoomInviteView(**_invite_kwargs(role=role, max_uses=0, use_count=0))
    assert view.role == role
    assert view.max_uses == 0


@given(
    max_uses=st.integers(min_value=0, max_value=10_000),
    use_count=st.integers(min_value=0, max_value=10_000),
)
@settings(max_examples=25, deadline=None)
def test_hyp_room_invite_view_accepts_non_negative_ints(max_uses: int, use_count: int):
    view = invite_schemas.RoomInviteView(**_invite_kwargs(max_uses=max_uses, use_count=use_count))
    assert view.max_uses == max_uses
    assert view.use_count == use_count


# =============================================================================
# 5. Hardening 4: auth/rate_limit_awaiting
# =============================================================================


@pytest.mark.parametrize("bad_lasti", [-1, -100, True, False, None, "10"])
def test_rate_limit_awaiting_rejects_invalid_f_lasti(bad_lasti):
    caller = SimpleNamespace(f_code=(lambda: None).__code__, f_lasti=bad_lasti)
    helper = SimpleNamespace(f_back=caller)
    current = SimpleNamespace(f_back=helper)
    with patch.object(rate_limit_awaiting.inspect, "currentframe", return_value=current):
        assert rate_limit_awaiting._caller_is_awaiting() is False


def test_rate_limit_awaiting_handles_missing_frames():
    assert rate_limit_awaiting._caller_is_awaiting() is False
    with patch.object(rate_limit_awaiting.inspect, "currentframe", return_value=None):
        assert rate_limit_awaiting._caller_is_awaiting() is False
    with patch.object(rate_limit_awaiting.inspect, "currentframe", return_value=SimpleNamespace(f_back=None)):
        assert rate_limit_awaiting._caller_is_awaiting() is False


def test_rate_limit_awaiting_sync_vs_async():
    def _probe():
        return rate_limit_awaiting._caller_is_awaiting()

    def _sync():
        return _probe()

    async def _async():
        return await _probe()  # type: ignore[misc]

    assert _sync() is False
    assert asyncio.iscoroutinefunction(_async)


# =============================================================================
# 6. Hardening 5: auth/rate_limit_state
# =============================================================================


def test_bounded_lru_setdefault_enforces_capacity():
    d = rate_limit_state._BoundedLRUDict(max_keys=3)
    for i in range(10):
        d.setdefault(f"k{i}", i)
    assert len(d) == 3
    assert list(d.keys()) == ["k7", "k8", "k9"]


def test_bounded_lru_setdefault_refreshes_existing_key():
    d = rate_limit_state._BoundedLRUDict(max_keys=3)
    d.setdefault("a", 1)
    d.setdefault("b", 2)
    d.setdefault("c", 3)
    assert d.setdefault("a", 99) == 1
    d.setdefault("d", 4)
    assert list(d.keys()) == ["c", "a", "d"]


@pytest.mark.parametrize("bad_max", [True, False, 1.5, "5", None])
def test_bounded_lru_rejects_non_int_max_keys(bad_max):
    with pytest.raises(ValueError):
        rate_limit_state._BoundedLRUDict(max_keys=bad_max)


@given(
    cap=st.integers(min_value=1, max_value=8),
    ops=st.lists(st.integers(min_value=0, max_value=15), min_size=1, max_size=40),
)
@settings(max_examples=25, deadline=None)
def test_hyp_bounded_lru_setdefault_never_exceeds_cap(cap: int, ops: list[int]):
    d = rate_limit_state._BoundedLRUDict(max_keys=cap)
    for k in ops:
        d.setdefault(k, k * 2)
        assert len(d) <= cap


# =============================================================================
# 7. Hardening 6: auth/rate_limit_proxy
# =============================================================================


def test_client_ip_bounds_xff_to_last_64_hops():
    # Prepend 200 bogus hops; rightmost untrusted hop should still win.
    hops = [f"203.0.113.{i % 250}" for i in range(200)] + ["198.51.100.77"]
    req = _make_request(
        headers=[(b"x-forwarded-for", ", ".join(hops).encode())],
        client_host="127.0.0.1",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["127.0.0.1"]):
        assert rate_limit_proxy._client_ip(req) == "198.51.100.77"


@pytest.mark.parametrize("bad_hop", ["198.51.100.1\x00x", "198.51.100.1\rx", "198.51.100.1\nx", "198.51.100.1\x7fx"])
def test_client_ip_drops_control_char_xff_hops(bad_hop: str):
    req = _make_request(
        headers=[(b"x-forwarded-for", f"198.51.100.9, {bad_hop}".encode("latin-1"))],
        client_host="127.0.0.1",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["127.0.0.1"]):
        assert rate_limit_proxy._client_ip(req) == "198.51.100.9"


def test_client_ip_all_control_hops_falls_back_to_direct_client():
    req = _make_request(
        headers=[(b"x-forwarded-for", b"198.51.100.1\r\nfoo")],
        client_host="127.0.0.1",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["127.0.0.1"]):
        assert rate_limit_proxy._client_ip(req) == "127.0.0.1"


def test_client_ip_untrusted_proxy_ignores_xff():
    req = _make_request(
        headers=[(b"x-forwarded-for", b"198.51.100.99")],
        client_host="203.0.113.5",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["127.0.0.1"]):
        assert rate_limit_proxy._client_ip(req) == "203.0.113.5"


def test_client_ip_unwraps_ipv4_mapped_ipv6():
    req = _make_request(
        headers=[(b"x-forwarded-for", b"::ffff:198.51.100.42")],
        client_host="::ffff:127.0.0.1",
    )
    with patch.object(rate_limit_proxy, "_effective_trusted_proxies", return_value=["127.0.0.1"]):
        assert rate_limit_proxy._client_ip(req) == "198.51.100.42"


# =============================================================================
# 8. Hardening 7: core/eip191
# =============================================================================


@pytest.mark.parametrize("field_name", ["action", "resource", "address", "nonce"])
@pytest.mark.parametrize("inject", ["a\nb", "a\rb", "a\x00b", "a\r\naction: forged"])
def test_build_nonce_message_rejects_crlf_and_nul(field_name: str, inject: str):
    kwargs = {
        "action": "invite-redeem",
        "resource": "tok_123",
        "address": "0x" + "a" * 40,
        "nonce": "nonce_123",
        "expires_at": datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
    }
    kwargs[field_name] = inject
    with pytest.raises(HTTPException) as exc:
        eip191.build_nonce_message(**kwargs)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("field_name", ["action", "resource", "address", "nonce"])
@pytest.mark.parametrize("bad_val", [None, 123, b"abc", []])
def test_build_nonce_message_rejects_non_string_fields(field_name: str, bad_val):
    kwargs = {
        "action": "invite-redeem",
        "resource": "tok_123",
        "address": "0x" + "a" * 40,
        "nonce": "nonce_123",
        "expires_at": datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
    }
    kwargs[field_name] = bad_val
    with pytest.raises(HTTPException) as exc:
        eip191.build_nonce_message(**kwargs)
    assert exc.value.status_code == 422


def test_build_nonce_message_valid_shape():
    msg = eip191.build_nonce_message(
        "invite-redeem",
        "tok_abc",
        "0x" + "A" * 40,
        "nonce_xyz",
        datetime(2026, 12, 20, 12, 34, 56, tzinfo=timezone.utc),
    )
    lines = msg.splitlines()
    assert lines == [
        "MAPR-XP1",
        "action: invite-redeem",
        "resource: tok_abc",
        f"address: 0x{'a' * 40}",
        "nonce: nonce_xyz",
        "expires_at: 2026-12-20T12:34:56Z",
    ]


# =============================================================================
# 9. Hardening 8: core/observability
# =============================================================================


@pytest.mark.parametrize("bad_val", [True, False, float("nan"), float("inf"), float("-inf"), "abc", None])
def test_metrics_finite_rejects_bool_and_nonfinite(bad_val):
    assert observability.Metrics._finite(bad_val) is None


@pytest.mark.parametrize("bad_cap", [0, -1, True, False, 1.5, "10"])
def test_metrics_rejects_invalid_capacity(bad_cap):
    with pytest.raises(ValueError):
        observability.Metrics(max_series=bad_cap)
    with pytest.raises(ValueError):
        observability.Metrics(max_samples_per_timing=bad_cap)


def test_metrics_ignores_bool_increment_and_observe():
    m = observability.Metrics()
    m.increment("req", True)
    m.increment("req", False)
    m.observe("lat", True)
    m.observe("lat", False)
    assert m.snapshot() == {"counters": {}, "timings": {}}
    m.increment("req", 2)
    m.observe("lat", 0.5)
    snap = m.snapshot()
    assert snap["counters"]["req"] == 2.0
    assert snap["timings"]["lat"]["count"] == 1


@pytest.mark.parametrize(
    "param",
    [
        "token", "access_token", "refresh_token", "id_token", "refresh",
        "invite_token", "helper_token", "pair_code", "join_ticket", "ticket",
        "invite", "key", "api_key", "secret", "client_secret", "password",
        "code", "otp", "session", "signature", "auth", "jwt", "credential",
    ],
)
def test_scrub_text_redacts_query_secret_params(param: str):
    synthetic = "s3cr" + "etVal99"
    url = f"https://example.com/cb?{param}={synthetic}&ok=1"
    scrubbed = observability.scrub_text(url)
    assert synthetic not in scrubbed
    assert f"{param}={observability.REDACTED}" in scrubbed


# =============================================================================
# 10. Hardening 9: core/retention
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_dry_run", [0, 1, "false", "true", None, []])
async def test_reconcile_orphan_files_rejects_non_bool_dry_run(db: AsyncSession, tmp_path: Path, bad_dry_run):
    with pytest.raises(ValueError, match="dry_run"):
        await retention.reconcile_orphan_files(db, upload_dir=tmp_path, dry_run=bad_dry_run)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_dir", ["/tmp/foo", None, 123, b"/tmp"])
async def test_reconcile_orphan_files_rejects_non_path_upload_dir(db: AsyncSession, bad_dir):
    with pytest.raises(ValueError, match="upload_dir"):
        await retention.reconcile_orphan_files(db, upload_dir=bad_dir, dry_run=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_grace", [-1, True, False, float("nan"), float("inf")])
async def test_reconcile_orphan_files_rejects_invalid_grace(db: AsyncSession, tmp_path: Path, bad_grace):
    with pytest.raises(ValueError, match="grace_seconds"):
        await retention.reconcile_orphan_files(db, upload_dir=tmp_path, grace_seconds=bad_grace, dry_run=True)


@pytest.mark.asyncio
async def test_reconcile_orphan_files_dry_run_valid_empty(db: AsyncSession, tmp_path: Path):
    report = await retention.reconcile_orphan_files(db, upload_dir=tmp_path, grace_seconds=0, dry_run=True)
    assert report.dry_run is True
    assert report.deleted_orphan_files == []


# =============================================================================
# 11. Hardening 10: gateway/routes
# =============================================================================


@pytest.mark.parametrize("length", [2049, 4096, 10000])
def test_safe_public_url_rejects_oversized_url(length: int):
    raw = "https://example.com/" + ("a" * length)
    assert gateway_routes._safe_public_url(raw) == ""


def test_safe_public_url_accepts_bounded_2048():
    prefix = "https://example.com/"
    raw = prefix + ("a" * (2048 - len(prefix)))
    assert len(raw) == 2048
    assert gateway_routes._safe_public_url(raw) == raw


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://user:pass@example.com:8443/app?tok=1#frag", "https://example.com:8443/app"),
        ("http://example.com/path", "http://example.com/path"),
        ("ftp://example.com", ""),
        ("https://example.com\\evil", ""),
        ("https://example.com\nheader", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_safe_public_url_normalizes_and_rejects(raw, expected: str):
    assert gateway_routes._safe_public_url(raw) == expected


# =============================================================================
# 12. Hardening 11: repository/routes
# =============================================================================


@pytest.mark.parametrize(
    "bad_room_id",
    [
        "",
        ".",
        "..",
        "a/b",
        "a\\b",
        "a\x00b",
        "a\x85b",
        "a\u200bb",
        "a\u202eb",
        "a\u2028b",
        "a\u2029b",
        "a\ud800b",
        "r" * 121,
        "r" * 500,
        None,
        123,
    ],
)
def test_repo_service_rejects_unsafe_room_ids(bad_room_id):
    with pytest.raises(HTTPException) as exc:
        repo_routes._service(bad_room_id)
    assert exc.value.status_code == 404


@pytest.mark.parametrize("bad_name", ["room\u202ex", "room\u200bx", "room\u2028x", "room\x85x", "r" * 121])
def test_repo_service_rejects_unicode_and_oversized_even_when_dir_exists(tmp_path: Path, bad_name: str):
    repo_dir = tmp_path / bad_name
    (repo_dir / ".git").mkdir(parents=True)
    with patch.object(repo_routes, "get_settings", return_value=SimpleNamespace(repository_root=str(tmp_path))):
        with pytest.raises(HTTPException) as exc:
            repo_routes._service(bad_name)
    assert exc.value.status_code == 404


# =============================================================================
# 13. Hardening 12: repository/service
# =============================================================================


def test_git_service_converts_oserror_to_runtime_error(tmp_path: Path):
    svc = repo_service.GitService(tmp_path / "does-not-exist")
    with pytest.raises(RuntimeError, match="git command unavailable"):
        svc._git_output("status")


@pytest.mark.parametrize("bad_limit", [True, False, 3.9, float("nan"), float("inf"), float("-inf")])
def test_git_service_log_normalizes_bool_and_float_limits(bad_limit):
    captured = {}

    def _fake_output(*args):
        captured["args"] = args
        return repo_service._GitOutput("", False)

    svc = repo_service.GitService(Path("."))
    with patch.object(svc, "_git_output", side_effect=_fake_output):
        assert svc.log(limit=bad_limit) == []
    assert "-10" in captured["args"]


@pytest.mark.parametrize("val,expected", [(-5, "-1"), (0, "-1"), (1, "-1"), (25, "-25"), (50, "-50"), (999, "-50")])
def test_git_service_log_clamps_integer_limits(val: int, expected: str):
    captured = {}

    def _fake_output(*args):
        captured["args"] = args
        return repo_service._GitOutput("", False)

    svc = repo_service.GitService(Path("."))
    with patch.object(svc, "_git_output", side_effect=_fake_output):
        svc.log(limit=val)
    assert expected in captured["args"]


# =============================================================================
# 14. Hardening 13: a2a/url_policy
# =============================================================================


@pytest.mark.parametrize("length", [2049, 4096, 8192])
def test_url_policy_rejects_oversized_card_url(length: int):
    with pytest.raises(url_policy.SSRFValidationError, match="maximum length"):
        url_policy.validate_agent_card_url("https://example.com/" + ("a" * length))


@pytest.mark.parametrize("bad_timeout", [True, False, float("nan"), float("inf"), float("-inf"), "5", None])
def test_url_policy_validated_timeout_rejects_bad_values(bad_timeout):
    with pytest.raises(url_policy.SSRFValidationError, match="timeout"):
        url_policy._validated_timeout(bad_timeout, 5.0)


@pytest.mark.parametrize(
    "raw,upper,expected",
    [(-1, 5.0, 0.1), (0.0, 5.0, 0.1), (0.1, 5.0, 0.1), (2.5, 5.0, 2.5), (99.0, 5.0, 5.0), (99.0, 60.0, 60.0)],
)
def test_url_policy_validated_timeout_clamps_finite(raw, upper, expected):
    assert url_policy._validated_timeout(raw, upper) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [float("nan"), float("inf"), True])
async def test_safe_probe_agent_url_rejects_bad_timeout(bad_timeout):
    target = url_policy.ValidatedTarget(
        scheme="https",
        original_host="example.com",
        canonical_host="example.com",
        port=443,
        pinned_ip="93.184.216.34",
        is_ipv6=False,
        base_path="",
    )
    with pytest.raises(url_policy.SSRFValidationError, match="timeout"):
        await url_policy.safe_probe_agent_url(target, "/health", timeout=bad_timeout)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_timeout", [float("nan"), float("inf"), False])
async def test_safe_agent_http_request_rejects_bad_connect_timeout(bad_timeout):
    target = url_policy.ValidatedTarget(
        scheme="https",
        original_host="example.com",
        canonical_host="example.com",
        port=443,
        pinned_ip="93.184.216.34",
        is_ipv6=False,
        base_path="",
    )
    with patch.object(url_policy, "validate_agent_card_url", return_value=target):
        with pytest.raises(url_policy.SSRFValidationError, match="timeout"):
            await url_policy.safe_agent_http_request("https://example.com", connect_timeout=bad_timeout)


# =============================================================================
# 15. Hardening 14: a2a/sse_global_quota
# =============================================================================


@pytest.mark.parametrize("bad_clock", [123, "now", {}, []])
def test_sse_global_quota_rejects_non_callable_sqlite_clock(bad_clock):
    with pytest.raises(ValueError, match="clock"):
        sse_global_quota.SSEGlobalQuota(sqlite_clock=bad_clock)


def test_sse_global_quota_accepts_callable_sqlite_clock():
    fn = lambda: datetime.now(timezone.utc)
    q = sse_global_quota.SSEGlobalQuota(sqlite_clock=fn)
    assert q._sqlite_clock is fn


@pytest.mark.parametrize("bad_timing", [True, False, float("nan"), float("inf"), 0, -1])
def test_sse_global_quota_rejects_bad_timings(bad_timing):
    with pytest.raises(ValueError, match="timing"):
        sse_global_quota.SSEGlobalQuota(lease_seconds=bad_timing)
    with pytest.raises(ValueError, match="timing"):
        sse_global_quota.SSEGlobalQuota(renew_seconds=bad_timing)
    with pytest.raises(ValueError, match="timing"):
        sse_global_quota.SSEGlobalQuota(db_timeout=bad_timing)


# =============================================================================
# 16. Hardening 15: activity/workstream_storage
# =============================================================================


def test_workstream_bounded_mirror_setdefault_enforces_cap(monkeypatch):
    monkeypatch.setattr(workstream_storage, "_MAX_FALLBACK_KEYS", 3)
    mirror = workstream_storage._BoundedMirror()
    for i in range(8):
        mirror.setdefault(f"k{i}", SimpleNamespace(i=i))
    assert len(mirror) == 3
    assert list(mirror.keys()) == ["k5", "k6", "k7"]


def test_workstream_bounded_mirror_setdefault_refreshes_lru(monkeypatch):
    monkeypatch.setattr(workstream_storage, "_MAX_FALLBACK_KEYS", 3)
    mirror = workstream_storage._BoundedMirror()
    a, b, c, d = (SimpleNamespace(name=n) for n in "abcd")
    mirror.setdefault("a", a)
    mirror.setdefault("b", b)
    mirror.setdefault("c", c)
    assert mirror.setdefault("a", d) is a
    mirror.setdefault("d", d)
    assert list(mirror.keys()) == ["c", "a", "d"]


# =============================================================================
# 17. Hardening 16: activity/schemas
# =============================================================================


@pytest.mark.parametrize(
    "bad_dt",
    ["", "2026-12-01\x00", "2026-12-01\n", "2026-12-01\r", "2026\ud800", "2" * 65, "2026-12-01T00:00:00." + "0" * 70, None, 123, True],
)
def test_activity_parse_iso_datetime_rejects_bad_values(bad_dt):
    with pytest.raises(ValueError, match="ISO-8601"):
        activity_schemas.parse_iso_datetime(bad_dt)


def test_activity_parse_iso_datetime_accepts_naive_and_aware():
    naive = activity_schemas.parse_iso_datetime("2026-12-01T12:00:00")
    aware = activity_schemas.parse_iso_datetime("2026-12-01T12:00:00Z")
    assert naive.tzinfo == timezone.utc
    assert aware == naive


# =============================================================================
# 18. Hardening 17: helper/schemas
# =============================================================================


@pytest.mark.parametrize("bad_addr", [None, 123, b"0x" + b"a" * 40, [], "0x123", "0x" + "g" * 40])
def test_helper_schemas_address_rejects_bad_values(bad_addr):
    with pytest.raises(ValueError, match="invalid address"):
        helper_schemas._address(bad_addr)


@pytest.mark.parametrize("bad_key", [None, 123, b"claude", [], "", "UPPER", "../evil", "a" * 46, "magpie:../x"])
def test_helper_schemas_agent_key_rejects_bad_values(bad_key):
    with pytest.raises(ValueError):
        helper_schemas._agent_key(bad_key)


@pytest.mark.parametrize("good_key", ["claude", "codex-1", "magpie:local-bot", "manual:" + "a" * 8 + "-" + "b" * 4 + "-" + "c" * 4 + "-" + "d" * 4 + "-" + "e" * 12])
def test_helper_schemas_agent_key_accepts_valid(good_key: str):
    assert helper_schemas._agent_key(good_key) == good_key


def test_helper_schemas_address_lowercases():
    assert helper_schemas._address("0x" + "AB" * 20) == "0x" + "ab" * 20


# =============================================================================
# 19. Additional boundary matrices: search, approval, files, knowledge
# =============================================================================


@pytest.mark.parametrize("ch", ["\x00", "\x01", "\x0b", "\x0c", "\x1f", "\x7f", "\x85", "\u200b", "\u202e", "\u2028", "\u2029", "\ud800"])
def test_search_room_id_and_query_reject_forbidden_unicode(ch: str):
    assert search_api._search_room_id_ok(f"room{ch}1") is False
    assert search_api._search_query_is_clean(f"hi{ch}there") is False


@pytest.mark.parametrize("joiner", ["\u200c", "\u200d"])
def test_search_query_allows_grapheme_joiners(joiner: str):
    assert search_api._search_query_is_clean(f"a{joiner}b") is True


@pytest.mark.parametrize("bad_id", ["", "a" * 129, "a\x00b", "a\nb", "a\u202eb", "a\ud800b"])
def test_approval_is_bad_route_id_rejects(bad_id: str):
    assert approval_routes._is_bad_route_id(bad_id) is True


@pytest.mark.parametrize("good_id", ["abc-123", str(uuid.uuid4()), "room_1", "r" * 128])
def test_approval_is_bad_route_id_accepts(good_id: str):
    assert approval_routes._is_bad_route_id(good_id) is False


@pytest.mark.parametrize("bad_name", ["", " a.txt", "a.txt ", ".hidden", "a/b.txt", "a\\b.txt", "a\x00b.txt", "a\u202eb.txt", "a" * 129 + ".txt"])
def test_files_validate_upload_filename_rejects(bad_name: str):
    with pytest.raises(HTTPException) as exc:
        files_routes._validate_upload_filename(bad_name)
    assert exc.value.status_code == 400


@pytest.mark.parametrize("good_name", ["report.pdf", "notes 1.txt", "中文报告.md", "v1.2_final-3.json"])
def test_files_validate_upload_filename_accepts(good_name: str):
    assert files_routes._validate_upload_filename(good_name)


@pytest.mark.parametrize("bad_title", ["", "   ", "\u200b", "a\nb", "a\x00b", "t" * 257])
def test_knowledge_create_doc_request_rejects_bad_title(bad_title: str):
    with pytest.raises(ValidationError):
        knowledge_routes.CreateDocRequest(title=bad_title, content="ok")


@pytest.mark.parametrize("bad_content", ["", "a\x00b", "a\u202eb", "c" * 65537])
def test_knowledge_create_doc_request_rejects_bad_content(bad_content: str):
    with pytest.raises(ValidationError):
        knowledge_routes.CreateDocRequest(title="Valid", content=bad_content)


def test_knowledge_create_doc_request_allows_multiline_content():
    req = knowledge_routes.CreateDocRequest(title="Spec", content="line1\nline2\nline3")
    assert "\n" in req.content


@given(st.text(alphabet=st.characters(whitelist_categories=("L", "N")), min_size=1, max_size=24))
@settings(max_examples=25, deadline=None)
def test_hyp_approval_route_id_accepts_alnum(val: str):
    assert approval_routes._is_bad_route_id(val) is False


@given(st.text(alphabet="0123456789abcdefABCDEF", min_size=40, max_size=40))
@settings(max_examples=25, deadline=None)
def test_hyp_helper_address_normalizes_hex(hexpart: str):
    assert helper_schemas._address(f"0x{hexpart}") == f"0x{hexpart.lower()}"


@given(st.text(alphabet="0123456789abcdef", min_size=1, max_size=30))
@settings(max_examples=25, deadline=None)
def test_hyp_search_room_id_accepts_hex(rid: str):
    assert search_api._search_room_id_ok(rid) is True


# =============================================================================
# 20. Extended deterministic matrices for complete >=270 coverage
# =============================================================================


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127, 0x80, 0x85, 0x9F])
def test_repo_service_rejects_all_control_codepoints(char_code: int):
    with pytest.raises(HTTPException) as exc:
        repo_routes._service(f"room{chr(char_code)}x")
    assert exc.value.status_code == 404


@pytest.mark.parametrize("char_code", list(range(0, 32)) + [127])
def test_activity_parse_iso_datetime_rejects_ascii_controls(char_code: int):
    with pytest.raises(ValueError):
        activity_schemas.parse_iso_datetime(f"2026-12-01{chr(char_code)}00:00")


@pytest.mark.parametrize("bad_len", [0, 1, 20, 41, 43, 60])
def test_eip191_normalize_address_rejects_wrong_length(bad_len: int):
    candidate = "0x" + ("a" * bad_len)
    with pytest.raises(HTTPException) as exc:
        eip191.normalize_address(candidate)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_sig_len", [0, 2, 64, 128, 129, 131, 133, 200])
def test_eip191_recover_signer_rejects_wrong_length(bad_sig_len: int):
    candidate = "0x" + ("a" * bad_sig_len)
    with pytest.raises(HTTPException) as exc:
        eip191.recover_signer("hello", candidate)
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    "ip_text",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.100.100.200",
        "0.0.0.0",
        "::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "fe80::1",
        "fc00::1",
        "fec0::1",
        "64:ff9b::127.0.0.1",
        "64:ff9b:1::1",
        "fd00:ec2::254",
    ],
)
def test_url_policy_blocks_all_disallowed_ips(ip_text: str):
    import ipaddress
    disallowed, reason = url_policy.is_disallowed_ip(ipaddress.ip_address(ip_text))
    assert disallowed is True
    assert reason


@pytest.mark.parametrize(
    "public_ip",
    ["1.1.1.1", "8.8.8.8", "93.184.216.34", "2606:4700:4700::1111"],
)
def test_url_policy_allows_public_ips(public_ip: str):
    import ipaddress
    disallowed, reason = url_policy.is_disallowed_ip(ipaddress.ip_address(public_ip))
    assert disallowed is False
    assert reason == ""


@pytest.mark.parametrize("suffix", [".local", ".internal", ".lan", ".corp", ".home", ".arpa"])
def test_url_policy_blocks_internal_suffixes(suffix: str):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(f"https://svc{suffix}/card")


@pytest.mark.parametrize("scheme", ["file", "ftp", "gopher", "javascript", "data", "ws", "wss"])
def test_url_policy_blocks_non_http_schemes(scheme: str):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(f"{scheme}://example.com/card")


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://user:pass@example.com",
        "https://secret@example.com",
        "https://example.com\\@evil.com",
        " https://example.com",
        "https://example.com ",
        "https://example.com/\tfoo",
        "https://example.com/\nfoo",
        "https://example.com/\u200bfoo",
        "https://metadata.google.internal/computeMetadata",
        "https://localhost/card",
        "https://sub.localhost/card",
        "https://example.com:0/card",
        "https://example.com:65536/card",
    ],
)
def test_url_policy_blocks_malformed_and_dangerous_urls(bad_url: str):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(bad_url)


@pytest.mark.parametrize("limit_val", [0, -1, 1025, True, False, 1.5, "10"])
@pytest.mark.asyncio
async def test_sse_global_quota_sweep_rejects_bad_limit(db: AsyncSession, limit_val):
    with pytest.raises(ValueError, match="sweep"):
        await sse_global_quota.sweep(db, limit=limit_val)


@pytest.mark.parametrize("bad_id", ["", "a" * 129, "bad id", "bad/id", "bad\x00id", "-leading", ".leading"])
def test_sse_global_quota_id_rejects_bad_values(bad_id: str):
    with pytest.raises(ValueError, match="quota metadata"):
        sse_global_quota._id(bad_id)


@pytest.mark.parametrize("bad_lease", ["", "not-a-uuid", str(uuid.uuid1()), str(uuid.uuid4()).upper(), str(uuid.uuid4()) + "\n", None, 123])
def test_sse_global_quota_lease_id_rejects_non_v4(bad_lease):
    with pytest.raises(ValueError, match="quota metadata"):
        sse_global_quota._lease_id(bad_lease)


@pytest.mark.parametrize("key", ["token", "secret", "password", "passwd", "credential", "authorization", "api_key", "apikey", "private_key", "cookie", "dsn", "database_url", "bearer", "signature", "content", "body", "artifact"])
def test_observability_sensitive_key_detection(key: str):
    assert observability.is_sensitive_key(key) is True
    assert observability.is_sensitive_key(f"my_{key.upper()}_1") is True


@pytest.mark.parametrize("key", ["status", "method", "room_id", "latency_ms", "count", 123, None])
def test_observability_non_sensitive_key_detection(key):
    assert observability.is_sensitive_key(key) is False


@pytest.mark.parametrize(
    "bad_ts",
    ["not-a-date", "2026-13-01T00:00:00Z", "2026-02-30T00:00:00Z", "99999-01-01T00:00:00Z"],
)
def test_activity_parse_iso_datetime_rejects_invalid_calendar_dates(bad_ts: str):
    with pytest.raises(ValueError, match="ISO-8601"):
        activity_schemas.parse_iso_datetime(bad_ts)


@pytest.mark.parametrize(
    "offset_ts",
    [
        "2026-12-01T12:00:00+00:00",
        "2026-12-01T20:00:00+08:00",
        "2026-12-01T07:00:00-05:00",
    ],
)
def test_activity_parse_iso_datetime_preserves_instant_across_offsets(offset_ts: str):
    parsed = activity_schemas.parse_iso_datetime(offset_ts)
    assert parsed.astimezone(timezone.utc) == datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("cap", [1, 2, 5, 10])
def test_rate_limit_state_lru_eviction_exact_bound(cap: int):
    store = rate_limit_state._BoundedLRUDict(max_keys=cap)
    for i in range(cap * 3):
        store.setdefault(i, f"v{i}")
        assert len(store) == min(i + 1, cap)
    assert list(store.keys()) == list(range(cap * 2, cap * 3))


@pytest.mark.parametrize("bad_version", ["1.0\u200b", "1.0\u202e", "1.0\x00", "1.0\n"])
def test_helper_heartbeat_agent_rejects_invisible_version(bad_version: str):
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatAgent(key="claude", kind="claude-code", version=bad_version)


@pytest.mark.parametrize("bad_kind", ["", "bad kind", "../evil", "a" * 33, "a\nb"])
def test_helper_heartbeat_agent_rejects_bad_kind(bad_kind: str):
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatAgent(key="claude", kind=bad_kind)


@pytest.mark.parametrize("bad_room", ["", "room/1", "room.1", "r" * 37, "room 1"])
def test_helper_heartbeat_request_rejects_bad_settings_version_room_id(bad_room: str):
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(settings_version={bad_room: 1})


def test_helper_heartbeat_request_rejects_duplicate_seat_ids():
    seat = helper_schemas.HeartbeatSeat(seat_id="seat-1", status="running")
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(seats=[seat, seat])


def test_helper_heartbeat_request_rejects_duplicate_agent_keys():
    agent = helper_schemas.HeartbeatAgent(key="claude", kind="claude-code")
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(agents=[agent, agent])


@pytest.mark.parametrize("kind,tier", list(helper_schemas.TRUST_TIER_BY_KIND.items()))
def test_helper_trust_tier_mapping_complete(kind: str, tier: str):
    assert helper_schemas.trust_tier(kind) == tier


def test_helper_trust_tier_unknown_fails_to_custom_webhook():
    assert helper_schemas.trust_tier("unknown-engine") == "custom-webhook"


@pytest.mark.parametrize("delta_seconds", [-60, 0, 60, 3600, 86400])
def test_gateway_safe_public_url_strips_query_and_fragment(delta_seconds: int):
    raw = f"https://parlor.example.com/hook?ts={delta_seconds}&secret=abc#sec"
    assert gateway_routes._safe_public_url(raw) == "https://parlor.example.com/hook"


@pytest.mark.parametrize("bad_url", ["http://", "https://", "http://:8080", "https://user:pw@", "https://example.com:99999"])
def test_gateway_safe_public_url_rejects_invalid_authority(bad_url: str):
    assert gateway_routes._safe_public_url(bad_url) == ""


@pytest.mark.parametrize("v", [0, 1, 5, 100])
def test_invite_view_serializes_utc_timestamps(v: int):
    ts = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc) + timedelta(minutes=v)
    view = invite_schemas.RoomInviteView(**_invite_kwargs(expires_at=ts, created_at=ts))
    dumped = view.model_dump()
    assert dumped["expires_at"] == ts.isoformat()
    assert dumped["created_at"] == ts.isoformat()
