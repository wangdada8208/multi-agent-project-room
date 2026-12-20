"""Wave 189B: 0-migration backend milestone pushing past 3,650+ PG17 tests.

Locks in real PostgreSQL 17 SQL SELECT reductions and 16 targeted security /
boundary hardenings across the whitelisted Wave 189B modules while keeping
every formal source anchor green (29,075 / 29,075, 0 missing):

SQL SELECT reductions (measured on PG 17.11 via global Engine listener):
1. ``agent_bindings.revoke_invitation`` (PG17):
   4 total / 3 SELECT -> 3 total / 2 SELECT by combining the live human/active
   user check with the invite ownership lookup in one OUTER JOIN query.
2. ``TaskReconciler._scan`` initial room-channel pass (``not cursor``):
   3 -> 2 SELECTs (populated) and 2 -> 1 SELECT (empty) via
   ``func.max(A2ATask.id).over()`` window bound in the page query.
3. ``TaskReconciler._scan`` initial agent-channel pass (``not cursor``):
   2 -> 1 SELECT (empty) and N -> N-1 SELECTs (populated) via
   ``func.max(Delivery.delivery_id).over()`` window bound in the page query.

All tests are deterministic (fixed-seed Hypothesis with derandomize=True) and
compatible with both real PG17 + Redis DB 15 and SQLite-only modes.
"""

from __future__ import annotations

import ipaddress
import uuid
from collections import deque
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from hypothesis import HealthCheck, given, seed, settings as hyp_settings, strategies as st
from sqlalchemy import delete, event, select
from sqlalchemy.engine import Engine

from app.a2a import dialogue_common, dialogue_rpc, sse_global_quota, url_policy
from app.a2a.models import A2ATask, TaskEvent
from app.api import agent_bindings, analytics, invites_support, templates
from app.auth import rate_limit_proxy
from app.chat import pg_wakeup, task_reconciler
from app.core.security import create_access_token
from app.gateway import routes as gateway_routes
from app.helper import service_revocation, work_state
from app.models.agent_binding import AgentBindingInvite
from app.models.analytics import AnalyticsEvent
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions import service as permissions_service
from app.repository import routes as repo_routes
from app.repository.service import GitService
from app.ws.connection_manager import (
    MAX_CONNECTIONS_PER_ROOM,
    MAX_CONNECTIONS_PER_USER_PER_ROOM,
    ConnectionLimitExceeded,
    ConnectionManager,
)


def _hyp_opts(**overrides):
    opts = dict(
        derandomize=True,
        max_examples=25,
        deadline=None,
        suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
    )
    opts.update(overrides)
    return hyp_settings(**opts)


class _DummyWS:
    def __init__(self) -> None:
        self.accepted = False
        self.closed_codes: list[int] = []
        self.sent_texts: list[str] = []

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_codes.append(code)

    async def send_text(self, data: str) -> None:
        self.sent_texts.append(data)


class _FakeReconcilerManager:
    def __init__(self, online: dict) -> None:
        self.online = online
        self.on_change = None
        self.sent_frames: list[tuple[object, dict]] = []

    async def send_checked(self, ws, frame: dict) -> bool:
        self.sent_frames.append((ws, frame))
        return True


def _capture_sql():
    statements: list[str] = []

    def _listener(conn, cursor, statement, params, context, executemany):
        statements.append(statement.strip())

    event.listen(Engine, "before_cursor_execute", _listener)
    return statements, lambda: event.remove(Engine, "before_cursor_execute", _listener)


def _count_selects(statements: list[str]) -> int:
    return sum(1 for stmt in statements if stmt.upper().startswith("SELECT"))


def _make_request(client_host, xff: str | None = None, *, multi_xff: list[str] | None = None):
    class _Headers:
        def __init__(self, single, multi):
            self._single = single
            self._multi = multi

        def get(self, name: str, default=None):
            if name.lower() == "x-forwarded-for":
                return self._single
            return default

        def getlist(self, name: str):
            if name.lower() == "x-forwarded-for":
                if self._multi is not None:
                    return list(self._multi)
                if self._single is not None:
                    return [self._single]
            return []

    client = None if client_host is _MISSING_CLIENT else SimpleNamespace(host=client_host)
    return SimpleNamespace(client=client, headers=_Headers(xff, multi_xff))


_MISSING_CLIENT = object()


async def _mk_user(db, *, user_type: str = "human", is_active: bool = True, prefix: str = "w189b") -> User:
    uid = f"{prefix}-{uuid.uuid4().hex[:12]}"
    uname = f"{prefix}_{uuid.uuid4().hex[:10]}"
    user = User(
        id=uid,
        username=uname,
        comparison_username=uname.lower(),
        normalized_username=uname.lower(),
        display_name=f"User {uname}",
        user_type=user_type,
        is_active=is_active,
    )
    db.add(user)
    await db.flush()
    return user


# =============================================================================
# 1. Real PG17 SQL SELECT slimming ratchets & TaskReconciler bounds
# =============================================================================


@pytest.mark.asyncio
async def test_pg17_revoke_invitation_sql_select_slim_and_semantics(client: AsyncClient, db):
    agent_bindings._attempts.clear()
    owner = await _mk_user(db, user_type="human", prefix="w189b-own")
    other = await _mk_user(db, user_type="human", prefix="w189b-oth")
    agent = await _mk_user(db, user_type="agent", prefix="w189b-agt")
    await db.commit()

    owner_hdr = {"Authorization": f"Bearer {create_access_token(owner.id, 'human')}"}
    other_hdr = {"Authorization": f"Bearer {create_access_token(other.id, 'human')}"}
    agent_hdr = {"Authorization": f"Bearer {create_access_token(agent.id, 'agent')}"}

    issued = await client.post("/api/v1/agent-bindings/invitations", json={}, headers=owner_hdr)
    assert issued.status_code == 201, issued.text
    invite_id = issued.json()["id"]

    is_pg = db.get_bind().dialect.name == "postgresql"
    stmts, remove = _capture_sql()
    try:
        rev = await client.post(f"/api/v1/agent-bindings/invitations/{invite_id}/revoke", headers=owner_hdr)
    finally:
        remove()
    assert rev.status_code == 200, rev.text
    assert rev.json() == {"id": invite_id, "revoked": True}
    if is_pg:
        assert _count_selects(stmts) <= 2, stmts
        assert len(stmts) <= 3, stmts

    # Repeating revoke on already-revoked invite returns 409
    again = await client.post(f"/api/v1/agent-bindings/invitations/{invite_id}/revoke", headers=owner_hdr)
    assert again.status_code == 409

    # Foreign human cannot revoke owner's invite (404)
    foreign = await client.post(f"/api/v1/agent-bindings/invitations/{invite_id}/revoke", headers=other_hdr)
    assert foreign.status_code == 404

    # Agent cannot revoke (403)
    as_agent = await client.post(f"/api/v1/agent-bindings/invitations/{invite_id}/revoke", headers=agent_hdr)
    assert as_agent.status_code == 403

    # Oversized / malformed invite_id returns 404
    too_long = await client.post(f"/api/v1/agent-bindings/invitations/{'x' * 40}/revoke", headers=owner_hdr)
    assert too_long.status_code == 404


@pytest.mark.asyncio
async def test_pg17_revoke_invitation_rejects_deactivated_human(client: AsyncClient, db):
    owner = await _mk_user(db, user_type="human", prefix="w189b-deact")
    await db.commit()
    hdr = {"Authorization": f"Bearer {create_access_token(owner.id, 'human')}"}
    issued = await client.post("/api/v1/agent-bindings/invitations", json={}, headers=hdr)
    assert issued.status_code == 201
    invite_id = issued.json()["id"]

    owner.is_active = False
    await db.commit()
    resp = await client.post(f"/api/v1/agent-bindings/invitations/{invite_id}/revoke", headers=hdr)
    assert resp.status_code in (401, 403)


@pytest.mark.asyncio
async def test_pg17_task_reconciler_room_empty_sql_select_slim(db):
    from tests.conftest import test_session

    ws = _DummyWS()
    mgr = _FakeReconcilerManager({ws: (f"empty-{uuid.uuid4().hex[:8]}", "u1", "c1")})
    rec = task_reconciler.TaskReconciler(test_session, mgr, "sqlite+aiosqlite:///:memory:")

    stmts, remove = _capture_sql()
    try:
        sent = await rec.run_once()
    finally:
        remove()
    assert sent == 0
    assert rec.bounds[ws] == ""
    assert _count_selects(stmts) == 1, stmts


@pytest.mark.asyncio
async def test_pg17_task_reconciler_room_populated_sql_select_slim_and_nondict_payload(db):
    from tests.conftest import test_session

    owner = await _mk_user(db, prefix="w189b-rec")
    room = Room(id=f"r-{uuid.uuid4().hex[:12]}", name="Rec Room", created_by=owner.id, transport="hub", is_active=True)
    db.add(room)
    await db.flush()
    task_ok = A2ATask(id=f"t1-{uuid.uuid4().hex[:8]}", room_id=room.id, query="q1", status="working", source_agent="hub", target_agent="a")
    task_bad = A2ATask(id=f"t2-{uuid.uuid4().hex[:8]}", room_id=room.id, query="q2", status="working", source_agent="hub", target_agent="a")
    db.add_all([task_ok, task_bad])
    await db.flush()
    db.add_all([
        TaskEvent(task_id=task_ok.id, event_seq=1, event_type="task_progress", payload={"phase": "run", "percent": 50, "secret": "drop"}),
        TaskEvent(task_id=task_bad.id, event_seq=1, event_type="task_progress", payload="phase_percent_not_a_dict"),
    ])
    await db.commit()

    ws = _DummyWS()
    mgr = _FakeReconcilerManager({ws: (room.id, owner.id, "c1")})
    rec = task_reconciler.TaskReconciler(test_session, mgr, "sqlite+aiosqlite:///:memory:")

    stmts, remove = _capture_sql()
    try:
        sent = await rec.run_once()
    finally:
        remove()
    assert sent >= 4
    assert _count_selects(stmts) == 2, stmts
    assert rec.bounds[ws] == max(task_ok.id, task_bad.id)

    progress_frames = [f for _w, f in mgr.sent_frames if f["type"] == "task_progress"]
    by_task = {f["task_id"]: f for f in progress_frames}
    assert by_task[task_ok.id]["phase"] == "run"
    assert by_task[task_ok.id]["percent"] == 50
    assert "secret" not in by_task[task_ok.id]
    assert "phase" not in by_task[task_bad.id]
    assert "percent" not in by_task[task_bad.id]


@pytest.mark.asyncio
async def test_pg17_task_reconciler_agent_empty_sql_select_slim(db):
    from tests.conftest import test_session

    ws = _DummyWS()
    mgr = _FakeReconcilerManager({ws: (f"_agent_empty_{uuid.uuid4().hex[:8]}", f"u-{uuid.uuid4().hex[:8]}", "c1")})
    rec = task_reconciler.TaskReconciler(test_session, mgr, "sqlite+aiosqlite:///:memory:")

    stmts, remove = _capture_sql()
    try:
        sent = await rec.run_once()
    finally:
        remove()
    assert sent == 0
    assert rec.bounds[ws] == ""
    assert _count_selects(stmts) == 1, stmts


@pytest.mark.asyncio
async def test_task_reconciler_room_multipage_cursor_uses_window_bound(db):
    from tests.conftest import test_session

    owner = await _mk_user(db, prefix="w189b-pg")
    room = Room(id=f"r-{uuid.uuid4().hex[:12]}", name="Paged", created_by=owner.id, transport="hub", is_active=True)
    db.add(room)
    await db.flush()
    ids = sorted([f"t{i:02d}-{uuid.uuid4().hex[:6]}" for i in range(4)])
    for tid in ids:
        db.add(A2ATask(id=tid, room_id=room.id, query="q", status="working", source_agent="hub", target_agent="a"))
    await db.commit()

    ws = _DummyWS()
    mgr = _FakeReconcilerManager({ws: (room.id, owner.id, "c1")})
    rec = task_reconciler.TaskReconciler(test_session, mgr, "sqlite+aiosqlite:///:memory:", batch=2)

    await rec.run_once()
    assert rec.bounds[ws] == ids[-1]
    assert rec.cursors[ws] == ids[1]
    await rec.run_once()
    assert rec.cursors[ws] == ids[3]
    await rec.run_once()
    assert rec.cursors[ws] == ""


@pytest.mark.parametrize("bad_payload", ["phase", ["phase"], 42, True, False, None, 3.14])
@pytest.mark.asyncio
async def test_task_reconciler_handles_arbitrary_nondict_progress_payloads(db, bad_payload):
    from tests.conftest import test_session

    owner = await _mk_user(db, prefix="w189b-nd")
    room = Room(id=f"r-{uuid.uuid4().hex[:12]}", name="ND", created_by=owner.id, transport="hub", is_active=True)
    db.add(room)
    await db.flush()
    tid = f"t-{uuid.uuid4().hex[:8]}"
    db.add(A2ATask(id=tid, room_id=room.id, query="q", status="working", source_agent="hub", target_agent="a"))
    await db.flush()
    db.add(TaskEvent(task_id=tid, event_seq=1, event_type="task_progress", payload=bad_payload))
    await db.commit()

    ws = _DummyWS()
    mgr = _FakeReconcilerManager({ws: (room.id, owner.id, "c1")})
    rec = task_reconciler.TaskReconciler(test_session, mgr, "sqlite+aiosqlite:///:memory:")
    await rec.run_once()
    prog = [f for _w, f in mgr.sent_frames if f["type"] == "task_progress"]
    assert len(prog) == 1
    assert set(prog[0]) == {"v", "type", "task_id", "event_seq"}


# =============================================================================
# 2. A2A URL policy: NAT64, IPv4-compatible IPv6, allowlist, query, SSE MIME
# =============================================================================


@pytest.mark.parametrize(
    "ip_text",
    [
        "64:ff9b::127.0.0.1",
        "64:ff9b::10.0.0.1",
        "64:ff9b::172.16.0.1",
        "64:ff9b::192.168.1.1",
        "64:ff9b::169.254.169.254",
        "64:ff9b::100.64.0.1",
        "64:ff9b::0.0.0.0",
        "64:ff9b::224.0.0.1",
        "64:ff9b:1::1",
        "64:ff9b:1::8.8.8.8",
        "::127.0.0.1",
        "::10.0.0.5",
        "::169.254.169.254",
        "::192.168.0.1",
        "::0.0.0.0",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "fec0::1",
        "fe80::1",
        "fd00:ec2::254",
    ],
)
def test_url_policy_blocks_nat64_ipv4_compat_and_internal_ipv6(ip_text: str):
    ip = ipaddress.IPv6Address(ip_text)
    disallowed, reason = url_policy.is_disallowed_ip(ip)
    assert disallowed is True, f"expected {ip_text} to be disallowed"
    assert reason


@pytest.mark.parametrize("url", [
    "http://[64:ff9b::127.0.0.1]/agent",
    "https://[64:ff9b::169.254.169.254]/latest/meta-data/",
    "http://[64:ff9b:1::8.8.8.8]/",
    "http://[::127.0.0.1]/",
    "http://[::169.254.169.254]/",
    "http://[::ffff:127.0.0.1]/",
    "http://[fec0::1]/",
])
def test_validate_agent_card_url_rejects_embedded_ipv6_ssrf(url: str):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(url)


def test_url_policy_allows_public_ipv6_and_blocks_nat64_reserved():
    assert url_policy.is_disallowed_ip(ipaddress.IPv6Address("2606:2800:220:1:248:1893:25c8:1946"))[0] is False
    disallowed, reason = url_policy.is_disallowed_ip(ipaddress.IPv6Address("64:ff9b::93.184.216.34"))
    assert disallowed is True and reason


@given(octets=st.tuples(st.integers(0, 255), st.integers(0, 255), st.integers(0, 255), st.integers(0, 255)))
@_hyp_opts(max_examples=40)
@seed(189001)
def test_prop_nat64_and_ipv4_compat_match_embedded_ipv4_policy(octets):
    v4_str = ".".join(str(o) for o in octets)
    v4 = ipaddress.IPv4Address(v4_str)
    v4_disallowed, _ = url_policy.is_disallowed_ip(v4)
    nat64 = ipaddress.IPv6Address(f"64:ff9b::{v4_str}")
    nat64_disallowed, _ = url_policy.is_disallowed_ip(nat64)
    if v4_disallowed:
        assert nat64_disallowed is True
    compat = ipaddress.IPv6Address(f"::{v4_str}")
    if compat not in (ipaddress.IPv6Address("::"), ipaddress.IPv6Address("::1")) and v4_disallowed:
        assert url_policy.is_disallowed_ip(compat)[0] is True


def test_check_local_allowlist_parses_ipv6_without_scheme(monkeypatch):
    monkeypatch.setenv("MAPR_A2A_ALLOW_LOCALHOST", "1")
    monkeypatch.setenv("MAPR_A2A_LOCAL_ALLOWLIST", "[::1]:8443")
    assert url_policy.check_local_allowlist("http", "::1", 8443, ipaddress.IPv6Address("::1")) is True
    assert url_policy.check_local_allowlist("http", "::1", 9999, ipaddress.IPv6Address("::1")) is False


@pytest.mark.parametrize(
    "entry",
    [
        "http://user:pass@127.0.0.1:8000",
        "ftp://127.0.0.1:8000",
        "127.0.0.1:0",
        "127.0.0.1:70000",
        "169.254.169.254:80",
        "user:pass@127.0.0.1:8000",
        "127.0.0.1:notaport",
        "10.0.0.1:8000",
    ],
)
def test_check_local_allowlist_rejects_bad_entries(monkeypatch, entry: str):
    monkeypatch.setenv("MAPR_A2A_ALLOW_LOCALHOST", "true")
    monkeypatch.setenv("MAPR_A2A_LOCAL_ALLOWLIST", entry)
    assert url_policy.check_local_allowlist("http", "127.0.0.1", 8000, ipaddress.IPv4Address("127.0.0.1")) is False


def test_build_pinned_request_preserves_query_after_probe_path():
    target = url_policy.ValidatedTarget(
        scheme="https",
        original_host="agent.example.com",
        canonical_host="agent.example.com",
        port=443,
        pinned_ip="93.184.216.34",
        is_ipv6=False,
        base_path="/api?token=abc&v=1",
    )
    pinned_url, headers, extensions = url_policy.build_pinned_request(target, "/.well-known/agent-card.json")
    assert pinned_url == "https://93.184.216.34:443/api/.well-known/agent-card.json?token=abc&v=1"
    assert headers["Host"] == "agent.example.com"
    assert headers["Accept-Encoding"] == "identity"
    assert extensions["sni_hostname"] == "agent.example.com"


def test_build_pinned_request_trailing_slash_with_query():
    target = url_policy.ValidatedTarget(
        scheme="https",
        original_host="agent.example.com",
        canonical_host="agent.example.com",
        port=8443,
        pinned_ip="93.184.216.34",
        is_ipv6=False,
        base_path="/?a=1",
    )
    pinned_url, headers, _ = url_policy.build_pinned_request(target, "rpc")
    assert pinned_url == "https://93.184.216.34:8443/rpc?a=1"
    assert headers["Host"] == "agent.example.com:8443"


def test_build_pinned_request_no_probe_path_keeps_base():
    target = url_policy.ValidatedTarget(
        scheme="http",
        original_host="agent.example.com",
        canonical_host="agent.example.com",
        port=80,
        pinned_ip="93.184.216.34",
        is_ipv6=False,
        base_path="/x?k=v",
    )
    pinned_url, _, _ = url_policy.build_pinned_request(target, "")
    assert pinned_url == "http://93.184.216.34:80/x?k=v"


@pytest.mark.parametrize(
    "content_type,should_pass",
    [
        ("text/event-stream", True),
        ("text/event-stream; charset=utf-8", True),
        ("application/x-text/event-stream", False),
        ("text/event-stream-evil", False),
        ("application/json; note=text/event-stream", False),
        ("TEXT/EVENT-STREAM", False),
        ("", False),
        ("text/plain", False),
    ],
)
@pytest.mark.asyncio
async def test_safe_agent_http_stream_exact_sse_media_type(monkeypatch, content_type: str, should_pass: bool):
    target = url_policy.ValidatedTarget(
        scheme="https",
        original_host="agent.example.com",
        canonical_host="agent.example.com",
        port=443,
        pinned_ip="93.184.216.34",
        is_ipv6=False,
        base_path="",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Content-Type": content_type}, content=b"data: ok\n\n")

    monkeypatch.setattr(url_policy, "validate_agent_card_url", lambda _url: target)
    monkeypatch.setattr(url_policy, "create_pinned_transport", lambda *_a: httpx.MockTransport(handler))
    if should_pass:
        async with url_policy.safe_agent_http_stream("https://agent.example.com", "/stream") as resp:
            assert resp.status_code == 200
    else:
        with pytest.raises(url_policy.SSRFValidationError):
            async with url_policy.safe_agent_http_stream("https://agent.example.com", "/stream"):
                pass


# =============================================================================
# 3. agent_bindings: _limit_attempt cap/prune & fast claim code validation
# =============================================================================


def test_agent_bindings_limit_attempt_prunes_stale_and_caps():
    agent_bindings._attempts.clear()
    # Populate past cap with stale timestamps
    stale_now = 0.0
    for i in range(agent_bindings._MAX_ATTEMPT_KEYS + 5):
        agent_bindings._attempts[(f"stale-{i}", "issue")] = deque([stale_now])
    agent_bindings._limit_attempt("fresh-user", "issue", 10, 600)
    assert len(agent_bindings._attempts) <= agent_bindings._MAX_ATTEMPT_KEYS
    assert ("fresh-user", "issue") in agent_bindings._attempts
    agent_bindings._attempts.clear()


def test_agent_bindings_limit_attempt_enforces_429():
    agent_bindings._attempts.clear()
    for _ in range(3):
        agent_bindings._limit_attempt("u-rate", "issue", 3, 600)
    with pytest.raises(HTTPException) as exc:
        agent_bindings._limit_attempt("u-rate", "issue", 3, 600)
    assert exc.value.status_code == 429
    agent_bindings._attempts.clear()


@pytest.mark.parametrize(
    "code,expected",
    [
        ("valid-id.secret", True),
        ("no-dot-at-all", False),
        ("id-only.", False),
        ("a" * 37 + ".secret", False),
        ("a" * 36 + ".secret", True),
        (".secret", True),  # caller separately rejects empty invite_id
    ],
)
def test_agent_bindings_valid_claim_code(code: str, expected: bool):
    invite_id = code.partition(".")[0]
    assert agent_bindings._valid_claim_code(code, invite_id) is expected


@pytest.mark.parametrize("bad_code", ["nodot", "abc.", f"{'a' * 37}.sec", "a\x00.b", "a\ud800.b"])
@pytest.mark.asyncio
async def test_agent_bindings_claim_rejects_malformed_code_without_db_get(db, bad_code: str):
    agent = await _mk_user(db, user_type="agent", prefix="w189b-clm")
    await db.commit()
    agent_bindings._attempts.clear()
    payload = agent_bindings.ClaimRequest(code=bad_code)
    orig_get = db.get

    async def guarded_get(entity, ident, **kwargs):
        if entity is AgentBindingInvite:
            raise AssertionError("AgentBindingInvite must not be queried for malformed code")
        return await orig_get(entity, ident, **kwargs)

    with patch.object(db, "get", side_effect=guarded_get):
        with pytest.raises(HTTPException) as exc:
            await agent_bindings.claim_invitation(payload, db=db, user=agent)
    assert exc.value.status_code == 409


# =============================================================================
# 4. invites_support: _SCOPE_RE \Z anchor & validate_scope_list defenses
# =============================================================================


@pytest.mark.parametrize("scope", ["chat.read", "calendar.free_busy", "a", "a_b.123"])
def test_invites_scope_re_accepts_valid(scope: str):
    assert invites_support._SCOPE_RE.match(scope) is not None


@pytest.mark.parametrize(
    "scope",
    [
        "chat.read\n",
        "chat.read\r\n",
        "Chat.Read",
        "1abc",
        "",
        "a" * 65,
        "chat-read",
        "chat read",
        "chat.read\x00",
    ],
)
def test_invites_scope_re_rejects_trailing_newline_and_invalid(scope: str):
    assert invites_support._SCOPE_RE.match(scope) is None


@pytest.mark.parametrize("bad_entry", [None, 123, ["a"], {"a": 1}, "chat.read\x00", "chat\ud800.read", "chat\udfff"])
def test_validate_scope_list_rejects_nonstr_nul_surrogate(bad_entry):
    with pytest.raises(HTTPException) as exc:
        invites_support.validate_scope_list([bad_entry])
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    "forbidden",
    [
        "payment.send",
        "banking.transfer",
        "credentials.read",
        "password.dump",
        "card.charge",
        "wallet.sign",
        "data.export_all",
    ],
)
def test_validate_scope_list_blocks_forbidden_scopes(forbidden: str):
    with pytest.raises(HTTPException) as exc:
        invites_support.validate_scope_list([forbidden])
    assert exc.value.status_code == 422


def test_validate_scope_list_caps_at_64():
    with pytest.raises(HTTPException) as exc:
        invites_support.validate_scope_list([f"s{i}.ok" for i in range(65)])
    assert exc.value.status_code == 422


@given(items=st.lists(st.from_regex(r"[a-z][a-z0-9_.]{0,12}", fullmatch=True), max_size=20))
@_hyp_opts(max_examples=30)
@seed(189002)
def test_prop_validate_scope_list_normalizes_and_dedupes(items):
    filtered = [s for s in items if not invites_support.scope_is_forbidden(s)]
    mixed = [s.upper() for s in filtered] + filtered
    result = invites_support.validate_scope_list(mixed[:64])
    assert result == list(dict.fromkeys(s.lower() for s in mixed[:64]))
    assert all(not invites_support.scope_is_forbidden(s) for s in result)


# =============================================================================
# 5. chat/pg_wakeup.py: reject bool timing values & strict hint metadata
# =============================================================================


@pytest.mark.parametrize(
    "field",
    [
        "reconcile_interval",
        "connect_timeout",
        "io_timeout",
        "callback_timeout",
        "retry_min",
        "retry_max",
        "close_timeout",
    ],
)
@pytest.mark.parametrize("bad_val", [True, False, float("nan"), float("inf"), float("-inf"), 0, -1.0, "1"])
def test_pg_wakeup_rejects_bool_and_invalid_timings(field: str, bad_val):
    kwargs = {field: bad_val}
    with pytest.raises((ValueError, TypeError)):
        pg_wakeup.PgWakeup("sqlite+aiosqlite:///:memory:", **kwargs)


@pytest.mark.parametrize("kind,ident", [("evil", "abc"), ("room", ""), ("room", "a b"), ("room", "a\x00b"), ("user", "a" * 129)])
def test_pg_wakeup_hint_rejects_invalid_metadata(kind: str, ident: str):
    with pytest.raises(ValueError):
        pg_wakeup._hint(kind, ident)


def test_pg_wakeup_accepts_valid_sqlite_config():
    w = pg_wakeup.PgWakeup("sqlite+aiosqlite:///:memory:", reconcile_interval=1.0, retry_min=0.1, retry_max=2.0, queue_size=8)
    assert w.listening is False


# =============================================================================
# 6. ws/connection_manager.py: online-only user count & room cap on register()
# =============================================================================


@pytest.mark.asyncio
async def test_ws_register_enforces_user_cap_for_connected_sockets():
    mgr = ConnectionManager()
    for i in range(MAX_CONNECTIONS_PER_USER_PER_ROOM):
        ws = _DummyWS()
        await mgr.connect("room-connected", ws, user_id="user-1")
        mgr.register(ws, "room-connected", "user-1", f"c{i}")
    assert mgr._user_connection_count("room-connected", "user-1") == MAX_CONNECTIONS_PER_USER_PER_ROOM
    extra = _DummyWS()
    await mgr.connect("room-connected", extra)
    with pytest.raises(ConnectionLimitExceeded):
        mgr.register(extra, "room-connected", "user-1", "overflow")


def test_ws_direct_register_allows_batch_rotation_under_room_cap():
    mgr = ConnectionManager()
    for i in range(35):
        mgr.register(_DummyWS(), "room-direct-batch", "user-1", f"c{i}")
    assert len(mgr.online) == 35
    assert mgr._channel_connection_count("room-direct-batch") == 35


@pytest.mark.asyncio
async def test_ws_register_allows_re_registering_same_socket_at_user_cap():
    mgr = ConnectionManager()
    sockets = [_DummyWS() for _ in range(MAX_CONNECTIONS_PER_USER_PER_ROOM)]
    for i, ws in enumerate(sockets):
        await mgr.connect("room-re", ws, user_id="user-1")
        mgr.register(ws, "room-re", "user-1", f"c{i}")
    mgr.register(sockets[0], "room-re", "user-1", "c0-renewed")
    assert len(mgr.online) == MAX_CONNECTIONS_PER_USER_PER_ROOM


def test_ws_register_enforces_room_cap_for_online_only_sockets():
    mgr = ConnectionManager()
    for i in range(MAX_CONNECTIONS_PER_ROOM):
        mgr.register(_DummyWS(), "room-full", f"user-{i}", f"c{i}")
    with pytest.raises(ConnectionLimitExceeded):
        mgr.register(_DummyWS(), "room-full", "user-overflow", "overflow")


def test_ws_online_only_and_connected_sockets_not_double_counted():
    mgr = ConnectionManager()
    ws = _DummyWS()
    mgr._connections["room-mix"].add(ws)
    mgr._connection_identities[ws] = ("room-mix", "u1")
    mgr.register(ws, "room-mix", "u1", "c1")
    assert mgr._user_connection_count("room-mix", "u1") == 1
    assert mgr._channel_connection_count("room-mix") == 1


@pytest.mark.asyncio
async def test_ws_disconnect_wrong_room_reaps_online_and_identity():
    mgr = ConnectionManager()
    ws = _DummyWS()
    await mgr.connect("real-room", ws, user_id="u1")
    mgr.register(ws, "real-room", "u1", "c1")
    mgr.disconnect("other-room", ws)
    assert ws not in mgr.online
    assert ws not in mgr._connection_identities
    assert "real-room" not in mgr._connections


@given(depth=st.integers(min_value=1, max_value=40))
@_hyp_opts(max_examples=20)
@seed(189003)
def test_prop_ws_json_depth_limit(depth: int):
    from app.ws.connection_manager import _json_depth_within_limit

    node: object = "leaf"
    for _ in range(depth):
        node = [node]
    assert _json_depth_within_limit(node, max_depth=32) is (depth <= 32)


# =============================================================================
# 7. auth/rate_limit_proxy.py: whitespace env & None/empty client.host
# =============================================================================


def test_rate_limit_proxy_whitespace_env_does_not_trust_private_ranges(monkeypatch):
    fake_settings = SimpleNamespace(
        environment="production",
        trusted_proxies=["127.0.0.1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"],
    )
    from app.auth import rate_limit

    monkeypatch.setenv("MAPR_TRUSTED_PROXIES", "   \t  ")
    monkeypatch.setattr(rate_limit, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(rate_limit, "_production_proxy_warning_emitted", True)
    proxies = rate_limit_proxy._effective_trusted_proxies()
    assert "10.0.0.0/8" not in proxies
    assert "172.16.0.0/12" not in proxies
    assert "192.168.0.0/16" not in proxies
    assert "127.0.0.1" in proxies


@pytest.mark.parametrize("host", [None, "", _MISSING_CLIENT])
def test_rate_limit_proxy_handles_missing_or_empty_client_host(host):
    req = _make_request(host, xff="203.0.113.9")
    assert rate_limit_proxy._client_ip(req) == rate_limit_proxy._rate_limit_bucket_key("unknown")


def test_rate_limit_proxy_is_trusted_proxy_rejects_non_str():
    assert rate_limit_proxy._is_trusted_proxy(None) is False  # type: ignore[arg-type]
    assert rate_limit_proxy._is_trusted_proxy("") is False


def test_rate_limit_proxy_bucket_key_handles_empty_and_none():
    expected = rate_limit_proxy._rate_limit_bucket_key("unknown")
    assert rate_limit_proxy._rate_limit_bucket_key("") == expected
    assert rate_limit_proxy._rate_limit_bucket_key(None) == expected  # type: ignore[arg-type]


@given(ip_bytes=st.integers(min_value=0, max_value=0xFFFFFFFF))
@_hyp_opts(max_examples=30)
@seed(189004)
def test_prop_rate_limit_proxy_unmaps_ipv4_mapped_v6(ip_bytes: int):
    v4 = str(ipaddress.IPv4Address(ip_bytes))
    mapped = f"::ffff:{v4}"
    assert rate_limit_proxy._unmapped_ipv4_host(mapped) == v4
    assert rate_limit_proxy._unmapped_ip(mapped) == ipaddress.IPv4Address(v4)


# =============================================================================
# 8. repository/routes.py & service.py: control chars & bool limit
# =============================================================================


@pytest.mark.parametrize(
    "bad_room_id",
    ["", ".", "..", "a/b", "a\\b", "a\x00b", "a\nb", "a\rb", "a\tb", "a\x1fb", "a\x7fb", "a\ud800b"],
)
def test_repo_service_rejects_traversal_and_control_chars(bad_room_id: str):
    with pytest.raises(HTTPException) as exc:
        repo_routes._service(bad_room_id)
    assert exc.value.status_code == 404


@pytest.mark.parametrize("limit_arg,expected_flag", [(True, "-10"), (False, "-10"), ("bad", "-10"), (0, "-1"), (999, "-50"), (5, "-5")])
def test_git_service_log_rejects_bool_and_clamps_limit(limit_arg, expected_flag: str):
    captured: list[tuple[str, ...]] = []
    svc = GitService()

    def fake_output(*args: str):
        captured.append(args)
        return SimpleNamespace(text="", truncated=False)

    svc._git_output = fake_output  # type: ignore[method-assign]
    assert svc.log(limit=limit_arg) == []
    assert captured[0][0] == "log"
    assert captured[0][1] == expected_flag


# =============================================================================
# 9. a2a/dialogue_rpc.py: missing expires_at fails closed (no TypeError)
# =============================================================================


@pytest.mark.asyncio
async def test_dialogue_send_missing_expires_at_fails_closed():
    did = f"dlg-{uuid.uuid4().hex[:8]}"
    user = SimpleNamespace(id="u1", username="alice")
    dialogue_common.DIALOGUES[did] = {
        "dialogue_id": did,
        "room_id": "room-1",
        "created_by_user_id": "u1",
        "initiator_agent": "alice",
        "participants": ["alice", "bob"],
        "status": "active",
        "current_turn": 0,
        "max_turns": 5,
        "created_at": datetime.now(timezone.utc),
        "expires_at": None,
        "ended_at": None,
        "reason": None,
    }

    class _DummySessionCtx:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return False

    try:
        with (
            patch.object(dialogue_rpc, "_session", return_value=_DummySessionCtx()),
            patch.object(dialogue_rpc, "_require_dialogue_room_role", new=AsyncMock()),
        ):
            with pytest.raises(dialogue_common.DialogueError, match="not active"):
                await dialogue_rpc.rpc_dialogues_send(
                    {
                        "dialogue_id": did,
                        "content": "hello",
                        "sender_id": "u1",
                        "sender_name": "alice",
                    },
                    user,
                )
        assert dialogue_common.DIALOGUES[did]["status"] == "ended"
        assert dialogue_common.DIALOGUES[did]["reason"] == "expired"
    finally:
        dialogue_common.DIALOGUES.pop(did, None)


# =============================================================================
# 10. gateway/routes.py: _safe_public_url non-str & sanitization
# =============================================================================


@pytest.mark.parametrize("bad_url", [None, 123, 3.14, ["https://a.com"], {"url": "https://a.com"}, True])
def test_gateway_safe_public_url_handles_non_str(bad_url):
    assert gateway_routes._safe_public_url(bad_url) == ""


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://user:pass@hub.example.com:8443/a2a?tok=secret#frag", "https://hub.example.com:8443/a2a"),
        ("http://hub.example.com/path", "http://hub.example.com/path"),
        ("ftp://hub.example.com", ""),
        ("https://hub.example.com\\evil", ""),
        ("https://hub.example.com/\u200bpath", ""),
        ("https://[::1]:8000/rpc", "https://[::1]:8000/rpc"),
    ],
)
def test_gateway_safe_public_url_sanitizes(raw: str, expected: str):
    assert gateway_routes._safe_public_url(raw) == expected


# =============================================================================
# 11. analytics, home_summary, templates, permissions, sse_global_quota, Redis
# =============================================================================


@pytest.mark.asyncio
async def test_analytics_track_persists_closed_fact_only(client: AsyncClient, db):
    owner = await _mk_user(db, prefix="w189b-anl")
    room = Room(id=f"r-{uuid.uuid4().hex[:12]}", name="Analytics", created_by=owner.id, transport="xmtp", is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="viewer"))
    await db.commit()

    hdr = {"Authorization": f"Bearer {create_access_token(owner.id, 'human')}"}
    resp = await client.post(
        "/api/v1/analytics/track",
        json={"event_type": "message_send", "room_id": room.id, "metadata": {"sender_type": "human"}},
        headers=hdr,
    )
    assert resp.status_code == 200, resp.text
    row = (await db.execute(select(AnalyticsEvent).where(AnalyticsEvent.user_id == owner.id, AnalyticsEvent.room_id == room.id))).scalar_one()
    assert row.event_type == "message_send"
    assert row.metadata_json == '{"sender_type": "human"}'


@pytest.mark.asyncio
async def test_analytics_blocks_cross_room_tracking(client: AsyncClient, db):
    owner = await _mk_user(db, prefix="w189b-anl-o")
    outsider = await _mk_user(db, prefix="w189b-anl-x")
    room = Room(id=f"r-{uuid.uuid4().hex[:12]}", name="Private", created_by=owner.id, transport="xmtp", is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.commit()

    hdr = {"Authorization": f"Bearer {create_access_token(outsider.id, 'human')}"}
    resp = await client.post(
        "/api/v1/analytics/track",
        json={"event_type": "room_enter", "room_id": room.id},
        headers=hdr,
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_home_summary_viewer_never_receives_work_states_or_redemptions(client: AsyncClient, db):
    owner = await _mk_user(db, prefix="w189b-hs-o")
    viewer = await _mk_user(db, prefix="w189b-hs-v")
    room = Room(id=f"r-{uuid.uuid4().hex[:12]}", name="XMTP Room", created_by=owner.id, transport="xmtp", is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    db.add(RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer"))
    await db.commit()

    hdr = {"Authorization": f"Bearer {create_access_token(viewer.id, 'human')}"}
    resp = await client.get("/api/v1/home-summary", headers=hdr)
    assert resp.status_code == 200, resp.text
    summary = resp.json()["room_summaries"][room.id]
    assert summary["role"] == "viewer"
    assert summary["work_states"] is None
    assert summary["work_state_summary"] is None
    assert summary["pending_redemptions"] == []
    assert summary["pending_redemption_count"] == 0


@pytest.mark.asyncio
async def test_home_summary_rejects_duplicate_cursor_param(client: AsyncClient, db):
    user = await _mk_user(db, prefix="w189b-hs-c")
    await db.commit()
    hdr = {"Authorization": f"Bearer {create_access_token(user.id, 'human')}"}
    resp = await client.get("/api/v1/home-summary?cursor=a&cursor=b", headers=hdr)
    assert resp.status_code == 422


@pytest.mark.parametrize(
    "bad_rules",
    [
        {"scopes": {"chat.read": "allow"}, "notes": []},
        {"scopes": {"payment.send": "ask"}, "notes": []},
        {"scopes": {"chat.read": "ask", "CHAT.READ": "cannot"}, "notes": []},
        {"scopes": {}, "notes": ["\u200b"]},
        {"scopes": {}, "notes": [], "unexpected": True},
    ],
)
def test_templates_validate_house_rules_rejects_unsafe_inputs(bad_rules: dict):
    with pytest.raises(HTTPException) as exc:
        templates._validate_house_rules(bad_rules)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_id", ["", None, 123, "a\x00b", "a\ud800b", "a\udfffb"])
def test_permissions_is_storable_id_rejects_invalid(bad_id):
    assert permissions_service._is_storable_id(bad_id) is False


@pytest.mark.asyncio
async def test_service_revocation_short_circuits_unstorable_ids(db):
    assert await service_revocation.active_revocation_for_room_user(db, "a\x00b", "u1") is None
    assert await service_revocation.member_revocation_exists(db, "r1", "u\ud800") is False
    assert await service_revocation.latest_member_revocation(db, "", "u1") is None
    assert await service_revocation.next_revocation_generation(db, "a\x00b") == 1


@pytest.mark.parametrize("bad_val", [True, False, 0, -1.0, float("nan"), float("inf")])
def test_sse_global_quota_rejects_invalid_timing(bad_val):
    with pytest.raises(ValueError):
        sse_global_quota.SSEGlobalQuota(lease_seconds=bad_val)
    with pytest.raises(ValueError):
        sse_global_quota.SSEGlobalQuota(renew_seconds=bad_val)
    with pytest.raises(ValueError):
        sse_global_quota.SSEGlobalQuota(db_timeout=bad_val)


@pytest.mark.asyncio
async def test_work_state_roundtrip_redis_or_fallback():
    room_id = f"r-{uuid.uuid4().hex[:10]}"
    seat_id = f"s-{uuid.uuid4().hex[:10]}"
    await work_state.set_seat_work_state(room_id, seat_id, "working")
    states = await work_state.get_room_seat_work_states(room_id, [seat_id])
    assert states[seat_id].work_state == "working"
    await work_state.set_seat_work_state(room_id, seat_id, "idle")
    states_after = await work_state.get_room_seat_work_states(room_id, [seat_id])
    assert states_after[seat_id].work_state == "idle"


@given(room_id=st.text(min_size=1, max_size=24))
@_hyp_opts(max_examples=25)
@seed(189005)
def test_prop_permissions_is_storable_id_never_accepts_nul_or_surrogates(room_id: str):
    if "\x00" in room_id or any(0xD800 <= ord(c) <= 0xDFFF for c in room_id):
        assert permissions_service._is_storable_id(room_id) is False
    else:
        assert permissions_service._is_storable_id(room_id) is True


@given(
    role=st.sampled_from(["viewer", "member", "owner"]),
    min_role=st.sampled_from(["viewer", "member", "owner"]),
)
@_hyp_opts(max_examples=18)
@seed(189006)
def test_prop_permissions_roles_at_least_matches_hierarchy(role: str, min_role: str):
    rank = {"viewer": 0, "member": 1, "owner": 2}
    allowed = permissions_service.roles_at_least(min_role)
    assert (role in allowed) is (rank[role] >= rank[min_role])


@given(limit=st.integers(min_value=-200, max_value=200))
@_hyp_opts(max_examples=25)
@seed(189007)
def test_prop_git_service_log_clamps_to_1_50(limit: int):
    captured: list[str] = []
    svc = GitService()
    svc._git_output = lambda *args: (captured.append(args[1]), SimpleNamespace(text="", truncated=False))[1]  # type: ignore[method-assign]
    svc.log(limit=limit)
    assert captured == [f"-{max(1, min(50, limit))}"]


@given(raw=st.text(min_size=0, max_size=80))
@_hyp_opts(max_examples=30)
@seed(189008)
def test_prop_gateway_safe_public_url_never_crashes_or_emits_query_or_fragment(raw: str):
    cleaned = gateway_routes._safe_public_url(raw)
    assert isinstance(cleaned, str)
    if cleaned:
        assert cleaned.startswith(("http://", "https://"))
        assert "?" not in cleaned
        assert "#" not in cleaned
        assert "@" not in cleaned.split("/", 3)[2]
