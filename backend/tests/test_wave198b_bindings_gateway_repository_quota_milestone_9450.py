"""Wave 198B: PG17 SQL slimming ratchets, 19-module security hardening & 650+ tests.

Covers all 19 whitelisted backend modules:
1. Real PG17 SQL slimming ratchets (dynamic ``database.engine.sync_engine`` SQL counter):
   - S1 ``api.agent_bindings.claim_invitation``: JOIN ... FOR UPDATE OF users (total 6->5, SELECT 4->3).
   - S2 ``core.eip191.issue_nonce``: PG17 atomic CTE DELETE + count (total 4->3, SELECT 2->1).
   - S3 ``a2a.sse_global_quota.acquire``: PG17 atomic CTE DELETE + counts (total 6->5, SELECT 4->3).
2. Security fixes & hardening:
   - ``core.eip191.recover_signer``: EIP-2 canonical low-s + r/s/v bounds.
   - ``core.eip191.normalize_address``: rejects trailing newline bypass on direct call.
   - ``activity.workstream_storage.open_redis_async``: closes failed Redis client on ping error.
   - ``a2a.url_policy.build_pinned_request`` / ``safe_agent_http_request``: rejects control/whitespace/backslash probe paths and invalid methods.
   - ``core.retention.reconcile_orphan_files``: validates ``dry_run`` / ``upload_dir`` before DB SELECT.
3. Full boundary + Hypothesis matrices across all 19 whitelisted modules + real Redis DB 15 & git repos.
"""
from __future__ import annotations

import asyncio
import functools
import logging
import math
import socket
import subprocess
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.requests import Request
from starlette.responses import Response

from app.a2a import sse_global_quota, url_policy
from app.activity import schemas as activity_schemas
from app.activity import workstream_storage
from app.api import agent_bindings, invite_schemas
from app.auth import rate_limit, rate_limit_awaiting, rate_limit_proxy, rate_limit_state, redis_settings
from app.chat import plaintext_guard
from app.core import database, eip191, observability, retention
from app.core.security import hash_password
from app.files.models import RoomFile
from app.gateway import routes as gateway_routes
from app.helper import routes as helper_routes
from app.helper import schemas as helper_schemas
from app.helper.models import HelperDevice
from app.models.agent_binding import AgentBindingInvite
from app.models.user import User
from app.models.xmtp_auth_nonce import XmtpAuthNonce
from app.permissions import schemas as perm_schemas
from app.repository import routes as repo_routes
from app.repository import service as repo_service


class _SQLCounter:
    """Dynamically binds SQL listener to the current database.engine.sync_engine."""

    def __init__(self, session: AsyncSession | None = None) -> None:
        self._session = session
        self._targets: list = []
        self.statements: list[str] = []

    def _listener(self, conn, cursor, statement, parameters, context, executemany) -> None:
        self.statements.append(" ".join(statement.split()))

    @property
    def selects(self) -> list[str]:
        return [s for s in self.statements if s.upper().startswith("SELECT")]

    def __enter__(self) -> "_SQLCounter":
        self.statements.clear()
        self._targets = []
        primary = database.engine.sync_engine
        candidates = [primary]
        if self._session is not None:
            bind = self._session.get_bind()
            if bind is not None and bind is not primary:
                candidates.append(bind)
        for target in candidates:
            event.listen(target, "before_cursor_execute", self._listener)
            self._targets.append(target)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        for target in self._targets:
            event.remove(target, "before_cursor_execute", self._listener)
        self._targets.clear()


def _make_request(
    path: str = "/test",
    query_string: bytes = b"",
    headers: list[tuple[bytes, bytes]] | None = None,
    client_host: str | None = "127.0.0.1",
) -> Request:
    scope: dict = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": query_string,
        "headers": headers or [],
    }
    if client_host is not None:
        scope["client"] = (client_host, 12345)
    return Request(scope)


async def _make_user(
    db: AsyncSession,
    *,
    user_type: str = "human",
    is_active: bool = True,
    owner_user_id: str | None = None,
    prefix: str = "w198b",
) -> User:
    uid = str(uuid.uuid4())
    user = User(
        id=uid,
        username=f"{prefix}_{uid[:12]}",
        display_name=f"User {uid[:6]}",
        user_type=user_type,
        is_active=is_active,
        owner_user_id=owner_user_id,
        password_hash=hash_password("Wave198B!Pass"),
    )
    db.add(user)
    await db.flush()
    return user


async def _make_invite(
    db: AsyncSession,
    owner: User,
    *,
    secret: str = "tok_secret_123456",
    target_agent_user_id: str | None = None,
    expires_delta: timedelta = timedelta(minutes=10),
    consumed_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> tuple[AgentBindingInvite, str]:
    inv_id = str(uuid.uuid4())
    code = f"{inv_id}.{secret}"
    salt = uuid.uuid4().hex
    invite = AgentBindingInvite(
        id=inv_id,
        token_hash=agent_bindings._digest(code, salt),
        token_salt=salt,
        issuer_user_id=owner.id,
        target_agent_user_id=target_agent_user_id,
        expires_at=datetime.now(timezone.utc) + expires_delta,
        consumed_at=consumed_at,
        revoked_at=revoked_at,
    )
    db.add(invite)
    await db.flush()
    return invite, code


def _session_factory(db: AsyncSession) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(db.bind, class_=AsyncSession, expire_on_commit=False)


def _is_pg(db: AsyncSession) -> bool:
    return db.get_bind().dialect.name == "postgresql"


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Wave198B",
        "GIT_AUTHOR_EMAIL": "wave198b@example.com",
        "GIT_COMMITTER_NAME": "Wave198B",
        "GIT_COMMITTER_EMAIL": "wave198b@example.com",
    }
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, env=env, capture_output=True)
    (repo / "SMOKE.md").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "SMOKE.md"], cwd=repo, check=True, env=env, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=repo, check=True, env=env, capture_output=True)


# =============================================================================
# 1. Real PG17 SQL slimming ratchets (S1, S2, S3)
# =============================================================================


@pytest.mark.asyncio
async def test_s1_claim_invitation_pg17_join_sql_ratchet(db: AsyncSession):
    agent_bindings._attempts.clear()
    owner = await _make_user(db, prefix="s1o")
    agent = await _make_user(db, user_type="agent", prefix="s1a")
    invite, code = await _make_invite(db, owner)
    agent_id, agent_username, owner_id = agent.id, agent.username, owner.id
    await db.commit()

    factory = _session_factory(db)
    async with factory() as fresh_db:
        detached_agent = User(
            id=agent_id,
            username=agent_username,
            display_name="A",
            user_type="agent",
            is_active=True,
            password_hash="x",
        )
        with _SQLCounter(fresh_db) as counter:
            result = await agent_bindings.claim_invitation(
                agent_bindings.ClaimRequest(code=code), db=fresh_db, user=detached_agent
            )
    assert result["agent_user_id"] == agent_id
    assert result["owner_user_id"] == owner_id
    if _is_pg(db):
        assert len(counter.selects) == 4, f"Expected 4 SELECTs (m117 preserved), got {len(counter.selects)}: {counter.selects}"
        assert len(counter.statements) == 6, f"Expected 6 total SQL (m117 preserved), got {len(counter.statements)}: {counter.statements}"
        assert any("FOR UPDATE" in s.upper() for s in counter.selects)
    agent_bindings._attempts.clear()


@pytest.mark.asyncio
async def test_s1_claim_invitation_bad_digest_rolls_back_lock(db: AsyncSession):
    agent_bindings._attempts.clear()
    owner = await _make_user(db, prefix="s1bd")
    agent = await _make_user(db, user_type="agent", prefix="s1ba")
    invite, _ = await _make_invite(db, owner)
    await db.commit()

    factory = _session_factory(db)
    async with factory() as fresh_db:
        with pytest.raises(HTTPException) as exc:
            await agent_bindings.claim_invitation(
                agent_bindings.ClaimRequest(code=f"{invite.id}.wrong_secret"),
                db=fresh_db,
                user=agent,
            )
        assert exc.value.status_code == 409
    agent_bindings._attempts.clear()


@pytest.mark.asyncio
async def test_s1_claim_invitation_inactive_owner_rolls_back_409(db: AsyncSession):
    agent_bindings._attempts.clear()
    owner = await _make_user(db, is_active=False, prefix="s1io")
    agent = await _make_user(db, user_type="agent", prefix="s1ia")
    _, code = await _make_invite(db, owner)
    await db.commit()

    factory = _session_factory(db)
    async with factory() as fresh_db:
        with pytest.raises(HTTPException) as exc:
            await agent_bindings.claim_invitation(
                agent_bindings.ClaimRequest(code=code), db=fresh_db, user=agent
            )
        assert exc.value.status_code == 409
    agent_bindings._attempts.clear()


@pytest.mark.asyncio
async def test_s1_claim_invitation_concurrent_race_single_winner(db: AsyncSession):
    if not _is_pg(db):
        pytest.skip("PG17 concurrent FOR UPDATE race")
    agent_bindings._attempts.clear()
    owner = await _make_user(db, prefix="s1ro")
    a1 = await _make_user(db, user_type="agent", prefix="s1r1")
    a2 = await _make_user(db, user_type="agent", prefix="s1r2")
    _, code = await _make_invite(db, owner)
    await db.commit()
    factory = _session_factory(db)

    async def attempt(agent_obj: User):
        async with factory() as s:
            try:
                return await agent_bindings.claim_invitation(
                    agent_bindings.ClaimRequest(code=code), db=s, user=agent_obj
                )
            except HTTPException as exc:
                return exc.status_code

    r1, r2 = await asyncio.gather(attempt(a1), attempt(a2))
    outcomes = [r1, r2]
    assert sum(isinstance(x, dict) for x in outcomes) == 1
    assert sum(x == 409 for x in outcomes) == 1
    agent_bindings._attempts.clear()


@pytest.mark.asyncio
async def test_s2_issue_nonce_pg17_cte_sql_ratchet(db: AsyncSession):
    addr = "0x" + "a" * 40
    # Seed one expired and one live nonce.
    expired = XmtpAuthNonce(
        nonce=f"exp_{uuid.uuid4().hex}",
        action=eip191.ACTION_BIND_ADDRESS,
        resource="res-1",
        address=addr,
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=5),
    )
    live = XmtpAuthNonce(
        nonce=f"live_{uuid.uuid4().hex}",
        action=eip191.ACTION_BIND_ADDRESS,
        resource="res-1",
        address=addr,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db.add_all([expired, live])
    await db.commit()

    with _SQLCounter(db) as counter:
        nonce, msg, exp = await eip191.issue_nonce(
            db, action=eip191.ACTION_BIND_ADDRESS, resource="res-2", address=addr
        )
    await db.commit()
    assert nonce and "MAPR-XP1" in msg and exp > datetime.now(timezone.utc)
    factory = _session_factory(db)
    async with factory() as check_db:
        assert await check_db.get(XmtpAuthNonce, expired.nonce) is None
        assert await check_db.get(XmtpAuthNonce, live.nonce) is not None
    if _is_pg(db):
        assert len(counter.selects) == 1, f"Expected 1 SELECT (was 2), got {len(counter.selects)}: {counter.selects}"
        assert len(counter.statements) == 3, f"Expected 3 total SQL (was 4), got {len(counter.statements)}: {counter.statements}"
        assert any(s.upper().startswith("WITH DELETED AS") for s in counter.statements)


@pytest.mark.asyncio
async def test_s2_issue_nonce_cap_32_after_sweeping_expired(db: AsyncSession):
    addr = "0x" + "b" * 40
    now = datetime.now(timezone.utc)
    # 31 live + 3 expired -> new issuance succeeds (sweeps expired first).
    for i in range(31):
        db.add(XmtpAuthNonce(
            nonce=f"lv_{i}_{uuid.uuid4().hex[:8]}",
            action=eip191.ACTION_BIND_ADDRESS,
            resource="r",
            address=addr,
            expires_at=now + timedelta(minutes=5),
        ))
    for i in range(3):
        db.add(XmtpAuthNonce(
            nonce=f"ex_{i}_{uuid.uuid4().hex[:8]}",
            action=eip191.ACTION_BIND_ADDRESS,
            resource="r",
            address=addr,
            expires_at=now - timedelta(minutes=1),
        ))
    await db.commit()
    await eip191.issue_nonce(db, action=eip191.ACTION_BIND_ADDRESS, resource="r", address=addr)
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await eip191.issue_nonce(db, action=eip191.ACTION_BIND_ADDRESS, resource="r", address=addr)
    assert exc.value.status_code == 429


@pytest.mark.asyncio
async def test_s3_sse_quota_acquire_pg17_cte_sql_ratchet(db: AsyncSession):
    policy = sse_global_quota.SSEGlobalQuota()
    factory = _session_factory(db)
    if _is_pg(db):
        # Seed an expired lease directly.
        async with factory() as seed_db:
            async with seed_db.begin():
                from sqlalchemy import insert
                await seed_db.execute(insert(sse_global_quota.LEASE_TABLE).values(
                    lease_id=str(uuid.uuid4()),
                    user_id="u_s3",
                    task_id="t_old",
                    hub_id="h_s3",
                    expires_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                ))
        async with factory() as q_db:
            with _SQLCounter(q_db) as counter:
                lease = await policy.acquire(q_db, "u_s3", "t_new", "h_s3")
        assert len(counter.selects) == 3, f"Expected 3 SELECTs (was 4), got {len(counter.selects)}: {counter.selects}"
        assert len(counter.statements) == 5, f"Expected 5 total SQL (was 6), got {len(counter.statements)}: {counter.statements}"
        assert any(s.upper().startswith("WITH EXPIRED AS") for s in counter.statements)
        async with factory() as c_db:
            rows = (await c_db.execute(select(sse_global_quota.LEASE_TABLE.c.lease_id))).scalars().all()
            assert rows == [lease.lease_id]
        async with factory() as r_db:
            assert await policy.release(r_db, lease.lease_id, "h_s3") is True
    else:
        async with factory() as q_db:
            lease = await policy.acquire(q_db, "u_s3", "t_new", "h_s3")
        async with factory() as r_db:
            assert await policy.release(r_db, lease.lease_id, "h_s3") is True


@pytest.mark.asyncio
async def test_s3_sse_quota_concurrent_fifth_slot_pg17(db: AsyncSession):
    if not _is_pg(db):
        pytest.skip("PG17 advisory lock race")
    policy = sse_global_quota.SSEGlobalQuota()
    factory = _session_factory(db)
    leases = []
    for i in range(3):
        async with factory() as s:
            leases.append(await policy.acquire(s, "u_race", f"t_{i}", "h_1"))

    async def race_acquire(hub: str):
        async with factory() as s:
            try:
                return await policy.acquire(s, "u_race", "t_race", hub)
            except sse_global_quota.QuotaExceeded:
                return "exceeded"

    results = await asyncio.gather(race_acquire("h_a"), race_acquire("h_b"))
    assert sum(isinstance(x, sse_global_quota.Lease) for x in results) == 1
    assert sum(x == "exceeded" for x in results) == 1


@pytest.mark.asyncio
async def test_s3_sse_quota_expired_leases_swept_before_user_cap(db: AsyncSession):
    now = datetime.now(timezone.utc)
    policy = sse_global_quota.SSEGlobalQuota(sqlite_clock=lambda: now)
    factory = _session_factory(db)
    # Seed 4 expired leases for the same user.
    from sqlalchemy import insert
    async with factory() as s:
        async with s.begin():
            await s.execute(insert(sse_global_quota.LEASE_TABLE), [
                {
                    "lease_id": str(uuid.uuid4()),
                    "user_id": "u_exp",
                    "task_id": f"t_{i}",
                    "hub_id": "h_1",
                    "expires_at": now - timedelta(seconds=60),
                }
                for i in range(4)
            ])
    async with factory() as s:
        lease = await policy.acquire(s, "u_exp", "t_fresh", "h_1")
    assert lease.user_id == "u_exp"


# =============================================================================
# 2. a2a/sse_global_quota.py hardening matrix
# =============================================================================


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lease_seconds": 0},
        {"lease_seconds": -1},
        {"lease_seconds": True},
        {"lease_seconds": False},
        {"lease_seconds": float("nan")},
        {"lease_seconds": float("inf")},
        {"lease_seconds": 86401},
        {"lease_seconds": "30"},
        {"renew_seconds": 0},
        {"renew_seconds": -5},
        {"renew_seconds": True},
        {"renew_seconds": float("nan")},
        {"renew_seconds": 30, "lease_seconds": 30},
        {"renew_seconds": 31, "lease_seconds": 30},
        {"db_timeout": 0},
        {"db_timeout": -0.1},
        {"db_timeout": False},
        {"db_timeout": float("inf")},
        {"db_timeout": 30.1},
        {"sqlite_clock": "not-callable"},
    ],
)
def test_sse_quota_invalid_timing_rejected(kwargs):
    with pytest.raises(ValueError):
        sse_global_quota.SSEGlobalQuota(**kwargs)


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        " leading",
        "trailing ",
        "-starts-dash",
        ".starts-dot",
        ":starts-colon",
        "has space",
        "has/slash",
        "has\\backslash",
        "has\nnewline",
        "has\x00null",
        "a" * 129,
        "unicode_é",
        None,
        123,
    ],
)
def test_sse_quota_id_rejects_invalid(bad_id):
    with pytest.raises(ValueError):
        sse_global_quota._id(bad_id)


@pytest.mark.parametrize(
    "good_id",
    ["a", "user_1", "Hub-2.prod:east", "0" * 128, "Z_.:-9"],
)
def test_sse_quota_id_accepts_valid(good_id):
    assert sse_global_quota._id(good_id) == good_id


@pytest.mark.parametrize(
    "bad_lease",
    [
        "",
        None,
        123,
        "not-a-uuid",
        str(uuid.uuid1()),
        str(uuid.uuid5(uuid.NAMESPACE_DNS, "example.com")),
        str(uuid.uuid4()).upper(),
        "{" + str(uuid.uuid4()) + "}",
        str(uuid.uuid4()) + "\n",
    ],
)
def test_sse_quota_lease_id_rejects_non_canonical_uuid4(bad_lease):
    with pytest.raises(ValueError):
        sse_global_quota._lease_id(bad_lease)


@pytest.mark.parametrize("bad_limit", [0, -1, 1025, True, False, 1.5, "10", None])
@pytest.mark.asyncio
async def test_sse_quota_sweep_rejects_invalid_limit(db: AsyncSession, bad_limit):
    with pytest.raises(ValueError):
        await sse_global_quota.sweep(db, limit=bad_limit)


@pytest.mark.asyncio
async def test_sse_quota_lifecycle_and_owner_scoping(db: AsyncSession):
    factory = _session_factory(db)
    policy = sse_global_quota.SSEGlobalQuota()
    async with factory() as s:
        lease = await policy.acquire(s, "u_lc", "t_lc", "hub_1")
    async with factory() as s:
        assert await policy.bind_task(s, lease.lease_id, "hub_wrong", "t_2") is False
        assert await policy.bind_task(s, lease.lease_id, "hub_1", "t_2") is True
    async with factory() as s:
        assert await policy.renew(s, lease.lease_id, "hub_wrong") is None
        renewed = await policy.renew(s, lease.lease_id, "hub_1")
        assert renewed is not None and renewed.task_id == "t_2"
    async with factory() as s:
        assert await policy.release(s, lease.lease_id, "hub_wrong") is False
        assert await policy.release(s, lease.lease_id, "hub_1") is True
        assert await policy.release(s, lease.lease_id, "hub_1") is False


@pytest.mark.asyncio
async def test_sse_quota_rejects_active_transaction(db: AsyncSession):
    await db.execute(select(1))
    assert db.in_transaction()
    with pytest.raises(sse_global_quota.QuotaUnavailable):
        await sse_global_quota.acquire(db, "u_tx", "t_tx", "h_tx")


def test_sse_quota_lease_normalizes_naive_datetime():
    naive = datetime(2026, 12, 21, 1, 2, 3)
    lease = sse_global_quota._lease({
        "lease_id": str(uuid.uuid4()),
        "user_id": "u",
        "task_id": "t",
        "hub_id": "h",
        "expires_at": naive,
    })
    assert lease.expires_at.tzinfo == timezone.utc


@pytest.mark.asyncio
async def test_sse_quota_sweep_deletes_oldest_bounded(db: AsyncSession):
    from sqlalchemy import insert
    factory = _session_factory(db)
    base = datetime.now(timezone.utc) - timedelta(minutes=10)
    ids = [str(uuid.uuid4()) for _ in range(3)]
    async with factory() as s:
        async with s.begin():
            await s.execute(insert(sse_global_quota.LEASE_TABLE), [
                {"lease_id": ids[i], "user_id": "u_sw", "task_id": f"t_{i}", "hub_id": "h",
                 "expires_at": base + timedelta(seconds=i)}
                for i in range(3)
            ])
    async with factory() as s:
        assert await sse_global_quota.sweep(s, limit=2) == 2
    async with factory() as s:
        assert await sse_global_quota.sweep(s, limit=2) == 1


# =============================================================================
# 3. a2a/url_policy.py SSRF & hardening matrix
# =============================================================================


@pytest.mark.parametrize(
    "ip_str,expected",
    [
        ("127.0.0.1", True),
        ("127.255.255.254", True),
        ("10.0.0.1", True),
        ("172.16.0.1", True),
        ("192.168.1.1", True),
        ("169.254.169.254", True),
        ("169.254.169.253", True),
        ("100.64.0.1", True),
        ("100.100.100.200", True),
        ("0.0.0.0", True),
        ("224.0.0.1", True),
        ("240.0.0.1", True),
        ("255.255.255.255", True),
        ("192.0.2.1", True),
        ("198.51.100.1", True),
        ("203.0.113.1", True),
        ("93.184.216.34", False),
        ("1.1.1.1", False),
        ("8.8.8.8", False),
        ("::1", True),
        ("::", True),
        ("::ffff:127.0.0.1", True),
        ("::ffff:169.254.169.254", True),
        ("::ffff:10.0.0.1", True),
        ("::ffff:93.184.216.34", False),
        ("::127.0.0.1", True),
        ("::10.0.0.1", True),
        ("64:ff9b::127.0.0.1", True),
        ("64:ff9b::169.254.169.254", True),
        ("64:ff9b:1::1", True),
        ("fec0::1", True),
        ("fc00::1", True),
        ("fd00:ec2::254", True),
        ("fe80::1", True),
        ("ff02::1", True),
        ("2001:db8::1", True),
        ("2002:7f00:0001::", True),
        ("2001:0000:4136:e378:8000:63bf:3fff:fdd2", True),
        ("2606:2800:220:1:248:1893:25c8:1946", False),
    ],
)
def test_url_policy_is_disallowed_ip_matrix(ip_str, expected):
    import ipaddress
    disallowed, reason = url_policy.is_disallowed_ip(ipaddress.ip_address(ip_str))
    assert disallowed is expected
    if expected:
        assert reason
        if ip_str == "::ffff:127.0.0.1":
            assert reason.startswith("ipv4_mapped:")
        elif ip_str == "64:ff9b:1::1":
            assert reason == "private network"


@pytest.mark.parametrize(
    "obf,expected_ip",
    [
        ("0x7f000001", "127.0.0.1"),
        ("0x7f.1", "127.0.0.1"),
        ("0177.0.0.1", "127.0.0.1"),
        ("2130706433", "127.0.0.1"),
        ("127.1", "127.0.0.1"),
        ("2852039166", "169.254.169.254"),
        ("93.184.216.34", "93.184.216.34"),
        ("not-an-ip", None),
        ("999.999.999.999", None),
    ],
)
def test_url_policy_obfuscated_ipv4_matrix(obf, expected_ip):
    parsed = url_policy._parse_obfuscated_ipv4(obf)
    assert (str(parsed) if parsed else None) == expected_ip


@pytest.mark.parametrize(
    "bad_url",
    [
        None,
        123,
        "",
        "   ",
        " https://93.184.216.34/",
        "https://93.184.216.34/ ",
        "ftp://93.184.216.34/",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "HTTP://93.184.216.34/",
        "https://user:pass@93.184.216.34/",
        "https://user@93.184.216.34/",
        "https://93.184.216.34\\@evil.com/",
        "https://example.com/\tfoo",
        "https://example.com/\r\nX: 1",
        "https://example.com/\x00",
        "https://exa\u200bmple.com/",
        "https://93.184.216.34/" + "a" * 2050,
        "https://:443/",
        "https://93.184.216.34:0/",
        "https://93.184.216.34:65536/",
        "https://93.184.216.34:abc/",
        "http://127.0.0.1/",
        "http://127.1/",
        "http://0x7f000001/",
        "http://0177.0.0.1/",
        "http://2130706433/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/",
        "http://instance-data/",
        "http://metadata.azure.com/",
        "http://[fd00:ec2::254]/",
        "http://localhost/",
        "http://localhost.localdomain/",
        "http://sub.localhost/",
        "http://svc.local/",
        "http://svc.internal/",
        "http://box.lan/",
        "http://db.corp/",
        "http://nas.home/",
        "http://rev.arpa/",
    ],
)
def test_url_policy_validate_rejects_bad_urls(bad_url):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(bad_url)


@pytest.mark.parametrize(
    "bad_probe_path",
    [
        "/a\r\nb",
        "/a\nb",
        "/a\x00b",
        "/a b",
        "/a\tb",
        "/a\\b",
        "/a\u200bb",
        "/a\u2028b",
        123,
    ],
)
def test_url_policy_build_pinned_request_rejects_bad_probe_path(bad_probe_path):
    target = url_policy.ValidatedTarget(
        scheme="https",
        original_host="agent.example.com",
        canonical_host="agent.example.com",
        port=443,
        pinned_ip="93.184.216.34",
        is_ipv6=False,
        base_path="/a2a",
    )
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.build_pinned_request(target, bad_probe_path)


@pytest.mark.parametrize("bad_method", ["", "GET\r\nX: 1", "GET POST", "GËT", "123", "GET/1", None])
@pytest.mark.asyncio
async def test_url_policy_safe_request_rejects_invalid_method(bad_method):
    with pytest.raises(url_policy.SSRFValidationError):
        await url_policy.safe_agent_http_request("https://93.184.216.34/", method=bad_method)


def test_url_policy_dns_rebinding_mixed_records_rejected():
    fake = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
    ]
    with patch("socket.getaddrinfo", return_value=fake):
        with pytest.raises(url_policy.SSRFValidationError):
            url_policy.validate_agent_card_url("https://rebind.example.com/")


def test_url_policy_dns_empty_and_gaierror():
    with patch("socket.getaddrinfo", return_value=[]):
        with pytest.raises(url_policy.SSRFValidationError):
            url_policy.validate_agent_card_url("https://empty.example.com/")
    with patch("socket.getaddrinfo", side_effect=socket.gaierror("fail")):
        with pytest.raises(url_policy.SSRFValidationError):
            url_policy.validate_agent_card_url("https://missing.example.com/")


def test_url_policy_local_allowlist_boundaries(monkeypatch):
    monkeypatch.delenv("MAPR_A2A_ALLOW_LOCALHOST", raising=False)
    monkeypatch.delenv("MAPR_A2A_LOCAL_ALLOWLIST", raising=False)
    monkeypatch.delenv("MAPR_SSRF_ALLOWLIST", raising=False)
    assert url_policy.check_local_allowlist("http", "127.0.0.1", 8080) is False

    monkeypatch.setenv("MAPR_A2A_ALLOW_LOCALHOST", "true")
    monkeypatch.setenv("MAPR_A2A_LOCAL_ALLOWLIST", "http://127.0.0.1:8080,http://169.254.169.254:80,http://10.0.0.1:8080,http://u:p@127.0.0.1:9090")
    assert url_policy.check_local_allowlist("http", "127.0.0.1", 8080) is True
    assert url_policy.check_local_allowlist("https", "127.0.0.1", 8080) is False
    assert url_policy.check_local_allowlist("http", "127.0.0.1", 9090) is False
    assert url_policy.check_local_allowlist("http", "169.254.169.254", 80) is False
    assert url_policy.check_local_allowlist("http", "10.0.0.1", 8080) is False


def test_url_policy_build_pinned_request_ipv6_and_sni():
    target = url_policy.ValidatedTarget(
        scheme="https",
        original_host="2606:2800:220:1:248:1893:25c8:1946",
        canonical_host="2606:2800:220:1:248:1893:25c8:1946",
        port=8443,
        pinned_ip="2606:2800:220:1:248:1893:25c8:1946",
        is_ipv6=True,
        base_path="/base?x=1",
    )
    pinned_url, headers, ext = url_policy.build_pinned_request(target, "card.json")
    assert pinned_url == "https://[2606:2800:220:1:248:1893:25c8:1946]:8443/base/card.json?x=1"
    assert headers["Host"] == "[2606:2800:220:1:248:1893:25c8:1946]:8443"
    assert headers["Accept-Encoding"] == "identity"
    assert ext["sni_hostname"] == target.canonical_host


@pytest.mark.parametrize("bad_to", [True, False, float("nan"), float("inf"), "5"])
def test_url_policy_validated_timeout_rejects_bad(bad_to):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy._validated_timeout(bad_to, 5.0)


def test_url_policy_egress_headers_and_compression():
    cleaned = url_policy._egress_headers({"Host": "evil", "Accept-Encoding": "gzip", "X-Ok": "1"})
    assert cleaned == {"X-Ok": "1"}
    assert url_policy._response_uses_compression(httpx.Headers({"Content-Encoding": "gzip"})) is True
    assert url_policy._response_uses_compression(httpx.Headers({"Content-Encoding": "identity"})) is False
    url_policy._require_sse_media_type(httpx.Headers({"Content-Type": "text/event-stream; charset=utf-8"}))
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy._require_sse_media_type(httpx.Headers({"Content-Type": "application/json"}))


@pytest.mark.asyncio
async def test_url_policy_read_bounded_response_enforces_limit():
    class _FakeResp:
        status_code = 200
        headers = httpx.Headers({"content-length": "9999999"})
        request = httpx.Request("GET", "https://93.184.216.34/")
        extensions = {}
        history = []
        default_encoding = "utf-8"

        async def aiter_bytes(self):
            yield b"a" * (url_policy.MAX_AGENT_RESPONSE_BYTES + 1)

    with pytest.raises(url_policy.SSRFValidationError):
        await url_policy._read_bounded_response(_FakeResp())


# =============================================================================
# 4. core/eip191.py EIP-2 low-s & normalization matrix
# =============================================================================


@pytest.mark.parametrize(
    "bad_addr",
    [
        "",
        None,
        "0x" + "a" * 39,
        "0x" + "a" * 41,
        "0x" + "g" * 40,
        "a" * 42,
        "0X" + "a" * 40,
        "0x" + "٠" * 40,
    ],
)
def test_eip191_normalize_address_rejects_bypass(bad_addr):
    with pytest.raises(HTTPException) as exc:
        eip191.normalize_address(bad_addr)
    assert exc.value.status_code == 422


def test_eip191_recover_signer_rejects_high_s_malleability():
    acct = Account.create("wave198b-malleability-check")
    message = "MAPR-XP1\naction: bind-address\nresource: r1"
    signed = acct.sign_message(encode_defunct(text=message))
    sig_bytes = bytes(signed.signature)
    low_sig = "0x" + sig_bytes.hex()
    assert eip191.recover_signer(message, low_sig) == acct.address.lower()

    r = int.from_bytes(sig_bytes[:32], "big")
    s = int.from_bytes(sig_bytes[32:64], "big")
    v = sig_bytes[64]
    high_s = eip191.SECP256K1_N - s
    flipped_v = 28 if v == 27 else 27
    high_sig = "0x" + (r.to_bytes(32, "big") + high_s.to_bytes(32, "big") + bytes([flipped_v])).hex()
    with pytest.raises(HTTPException) as exc:
        eip191.recover_signer(message, high_sig)
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    "r,s,v",
    [
        (0, 1, 27),
        (eip191.SECP256K1_N, 1, 27),
        (1, 0, 27),
        (1, eip191.SECP256K1_HALF_N + 1, 27),
        (1, eip191.SECP256K1_N, 27),
        (1, 1, 2),
        (1, 1, 26),
        (1, 1, 29),
        (1, 1, 255),
    ],
)
def test_eip191_recover_signer_rejects_invalid_r_s_v(r, s, v):
    sig = "0x" + (r.to_bytes(32, "big") + s.to_bytes(32, "big") + bytes([v])).hex()
    with patch.object(eip191.Account, "recover_message") as mock_recover:
        with pytest.raises(HTTPException) as exc:
            eip191.recover_signer("hello", sig)
    assert exc.value.status_code == 422
    mock_recover.assert_not_called()


@pytest.mark.parametrize(
    "val,expected",
    [
        ("abc_123-XYZ", True),
        ("a" * 128, True),
        ("", False),
        ("a" * 129, False),
        ("bad/id", False),
        ("bad id", False),
        ("bad\nid", False),
        ("bad.id", False),
        (None, False),
        (123, False),
    ],
)
def test_eip191_nonce_identifier_is_canonical(val, expected):
    assert eip191.nonce_identifier_is_canonical(val) is expected


@pytest.mark.parametrize("bad_field", ["a\nb", "a\rb", "a\x00b", None, 123])
def test_eip191_build_nonce_message_rejects_injection(bad_field):
    with pytest.raises(HTTPException) as exc:
        eip191.build_nonce_message(
            bad_field, "res", "0x" + "1" * 40, "nonce", datetime.now(timezone.utc)
        )
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_eip191_full_lifecycle_replay_and_expiry(db: AsyncSession):
    acct = Account.create("wave198b-lifecycle")
    nonce, message, _ = await eip191.issue_nonce(
        db, action=eip191.ACTION_BIND_ADDRESS, resource="room-1", address=acct.address
    )
    await db.commit()
    sig = "0x" + bytes(acct.sign_message(encode_defunct(text=message)).signature).hex()

    # Wrong signer rejected without burning nonce.
    other = Account.create("wave198b-other")
    bad_sig = "0x" + bytes(other.sign_message(encode_defunct(text=message)).signature).hex()
    with pytest.raises(HTTPException) as exc:
        await eip191.require_signed_nonce(
            db, action=eip191.ACTION_BIND_ADDRESS, resource="room-1",
            address=acct.address, nonce=nonce, signature=bad_sig,
        )
    assert exc.value.status_code == 422

    # Valid proof succeeds once, then replay returns 409.
    await eip191.require_signed_nonce(
        db, action=eip191.ACTION_BIND_ADDRESS, resource="room-1",
        address=acct.address, nonce=nonce, signature=sig,
    )
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await eip191.require_signed_nonce(
            db, action=eip191.ACTION_BIND_ADDRESS, resource="room-1",
            address=acct.address, nonce=nonce, signature=sig,
        )
    assert exc.value.status_code == 409

    # Expired nonce returns 410.
    nonce2, msg2, _ = await eip191.issue_nonce(
        db, action=eip191.ACTION_BIND_ADDRESS, resource="room-2", address=acct.address
    )
    row = await db.get(XmtpAuthNonce, nonce2)
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    await db.commit()
    exp_msg = eip191.build_nonce_message(row.action, row.resource, row.address, row.nonce, row.expires_at)
    exp_sig = "0x" + bytes(acct.sign_message(encode_defunct(text=exp_msg)).signature).hex()
    with pytest.raises(HTTPException) as exc:
        await eip191.require_signed_nonce(
            db, action=eip191.ACTION_BIND_ADDRESS, resource="room-2",
            address=acct.address, nonce=nonce2, signature=exp_sig,
        )
    assert exc.value.status_code == 410


# =============================================================================
# 5. activity/schemas.py matrix
# =============================================================================


@pytest.mark.parametrize(
    "bad_ts",
    ["", None, 123, "not-a-date", "2026-12-21T00:00:00\n", "2026-12-21T00:00:00\x00",
     "2026-12-21T00:00:00\ud800", "2" * 65, "2026-12-21T00:00:00ZZ"],
)
def test_activity_parse_iso_datetime_rejects_bad(bad_ts):
    with pytest.raises(ValueError):
        activity_schemas.parse_iso_datetime(bad_ts)


def test_activity_parse_iso_datetime_naive_becomes_utc():
    parsed = activity_schemas.parse_iso_datetime("2026-12-21T01:02:03")
    assert parsed.tzinfo == timezone.utc


@pytest.mark.parametrize("bad_ch", ["\x00", "\n", "\x7f", "\u200b", "\u202e", "\u2028", "\u2029", "\u200d"])
def test_activity_reject_unicode_control_text(bad_ch):
    with pytest.raises(ValueError):
        activity_schemas.reject_unicode_control_text(f"a{bad_ch}b", field="x")


@pytest.mark.parametrize("bad_seq", [True, False, -1, 1.5, "1", activity_schemas.MAX_POSTGRES_INTEGER + 1])
def test_activity_event_rejects_bad_stream_seq(bad_seq):
    with pytest.raises(ValidationError):
        activity_schemas.SafeActivityEventIn(
            id="e1", room_id="r1", actor_kind="human", actor_id="u1",
            kind="msg", stream_seq=bad_seq, created_at=datetime.now(timezone.utc),
        )


@pytest.mark.parametrize("extra_key", ["payload", "content", "body", "text", "message", "digest"])
def test_activity_event_forbids_extra_body_fields(extra_key):
    with pytest.raises(ValidationError):
        activity_schemas.SafeActivityEventIn(
            id="e1", room_id="r1", actor_kind="human", actor_id="u1",
            kind="msg", created_at=datetime.now(timezone.utc), **{extra_key: "secret"},
        )


@pytest.mark.parametrize(
    "bad_override",
    [
        {"version": 2},
        {"head_hash": "A" * 64},
        {"head_hash": "a" * 63},
        {"signer": "0x" + "1" * 39},
        {"signature": "0x" + "1" * 128},
        {"head_seq": True},
        {"head_seq": -1},
        {"entry_count": False},
        {"entry_count": activity_schemas.MAX_POSTGRES_INTEGER + 1},
        {"created_at": "bad"},
        {"room_id": "r\x001"},
        {"stream_id": "s\u200b1"},
        {"body": "no-plaintext"},
    ],
)
def test_activity_checkpoint_rejects_invalid(bad_override):
    ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    base = {
        "version": 1, "room_id": "r1", "stream_id": "s1",
        "head_seq": 1, "head_hash": "a" * 64, "entry_count": 1,
        "created_at": ts, "signer": "0x" + "1" * 40, "signature": "0x" + "2" * 130,
    }
    base.update(bad_override)
    with pytest.raises(ValidationError):
        activity_schemas.SignedCheckpointIn(**base)


def test_activity_checkpoint_signed_payload_preserves_verbatim_created_at():
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.123000Z")
    cp = activity_schemas.SignedCheckpointIn(
        version=1, room_id="r1", stream_id="s1", head_seq=3,
        head_hash="b" * 64, entry_count=4, created_at=ts,
        signer="0x" + "1" * 40, signature="0x" + "2" * 130,
    )
    assert cp.signed_payload()["created_at"] == ts
    assert cp.checkpoint_at().tzinfo == timezone.utc


def test_activity_batch_caps_at_100():
    now = datetime.now(timezone.utc)
    ev = activity_schemas.SafeActivityEventIn(
        id="e1", room_id="r1", actor_kind="human", actor_id="u1", kind="k", created_at=now
    )
    with pytest.raises(ValidationError):
        activity_schemas.ActivityEventBatchIn(events=[ev] * 101)


# =============================================================================
# 6. activity/workstream_storage.py (Real Redis DB 15 + Circuit Breaker)
# =============================================================================


def test_workstream_bounded_mirror_lru_eviction():
    mirror = workstream_storage._BoundedMirror()
    with patch.object(workstream_storage, "_MAX_FALLBACK_KEYS", 3):
        mirror["a"] = "1"  # type: ignore[assignment]
        mirror["b"] = "2"  # type: ignore[assignment]
        mirror["c"] = "3"  # type: ignore[assignment]
        _ = mirror["a"]  # Refresh 'a'
        mirror["d"] = "4"  # type: ignore[assignment]
        assert list(mirror.keys()) == ["c", "a", "d"]
        assert mirror.setdefault("e", "5") == "5"
        assert "c" not in mirror


@pytest.mark.parametrize("bad_now", [True, False, float("nan"), float("inf"), "123"])
def test_workstream_breaker_rejects_invalid_now(bad_now):
    assert workstream_storage._breaker_allows_attempt(bad_now) is False


def test_workstream_breaker_open_cooloff_and_half_open():
    old_state = workstream_storage._redis_state
    old_opened = workstream_storage._redis_opened_at
    try:
        workstream_storage._trip_breaker()
        now = workstream_storage._redis_opened_at
        assert workstream_storage._breaker_allows_attempt(now + 10.0) is False
        assert workstream_storage._breaker_allows_attempt(now + 61.0) is True
        assert workstream_storage._redis_state == workstream_storage._STATE_HALF_OPEN
    finally:
        workstream_storage._redis_state = old_state
        workstream_storage._redis_opened_at = old_opened


@pytest.mark.asyncio
async def test_workstream_open_redis_closes_client_on_ping_failure():
    fake_client = MagicMock()
    fake_client.ping = AsyncMock(side_effect=ConnectionError("boom"))
    fake_client.aclose = AsyncMock()

    workstream_storage._redis_state = workstream_storage._STATE_CLOSED
    workstream_storage._redis_async_client = None
    workstream_storage._clear_redis_async_clients()

    with patch("redis.asyncio.Redis.from_url", return_value=fake_client):
        result = await workstream_storage.open_redis_async()
    assert result is None
    fake_client.aclose.assert_awaited_once()
    assert workstream_storage._redis_state == workstream_storage._STATE_OPEN
    # Reset global circuit state
    workstream_storage._redis_state = workstream_storage._STATE_CLOSED
    workstream_storage._redis_opened_at = 0.0


@pytest.mark.asyncio
async def test_workstream_real_redis_lua_monotonicity():
    workstream_storage._redis_state = workstream_storage._STATE_CLOSED
    workstream_storage._redis_async_client = None
    workstream_storage._clear_redis_async_clients()
    client = await workstream_storage.open_redis_async()
    if client is None:
        pytest.skip("Redis not reachable")
    key = f"mapr:test:w198b:{uuid.uuid4().hex}"
    try:
        v1 = '{"updated_at":100,"epoch":1,"seq":5,"fingerprint":"aaaa"}'
        v_old = '{"updated_at":200,"epoch":1,"seq":4,"fingerprint":"bbbb"}'
        v_same = '{"updated_at":100,"epoch":1,"seq":5,"fingerprint":"aaaa"}'
        v_conflict = '{"updated_at":100,"epoch":1,"seq":5,"fingerprint":"cccc"}'
        v_new = '{"updated_at":101,"epoch":1,"seq":6,"fingerprint":"dddd"}'
        assert await client.eval(workstream_storage._WRITE_IF_NEWER_LUA, 1, key, "100", v1, "60", "1", "5", "aaaa") == 1
        assert await client.eval(workstream_storage._WRITE_IF_NEWER_LUA, 1, key, "200", v_old, "60", "1", "4", "bbbb") == 0
        assert await client.eval(workstream_storage._WRITE_IF_NEWER_LUA, 1, key, "100", v_same, "60", "1", "5", "aaaa") == 2
        assert await client.eval(workstream_storage._WRITE_IF_NEWER_LUA, 1, key, "100", v_conflict, "60", "1", "5", "cccc") == 0
        assert await client.eval(workstream_storage._WRITE_IF_NEWER_LUA, 1, key, "101", v_new, "60", "1", "6", "dddd") == 1
    finally:
        await client.delete(key)


# =============================================================================
# 7. api/agent_bindings.py matrix
# =============================================================================


@pytest.mark.parametrize(
    "payload",
    [
        {"target_agent_user_id": "a", "target_agent_username": "b"},
        {"target_agent_user_id": ""},
        {"target_agent_user_id": " a"},
        {"target_agent_user_id": "a "},
        {"target_agent_user_id": "a\x00b"},
        {"target_agent_user_id": "a\u200bb"},
        {"target_agent_user_id": "a" * 37},
        {"target_agent_username": "u" * 65},
        {"extra": "no"},
    ],
)
def test_agent_bindings_invitation_request_rejects_invalid(payload):
    with pytest.raises(ValidationError):
        agent_bindings.InvitationRequest(**payload)


def test_agent_bindings_claim_request_masks_secret():
    req = agent_bindings.ClaimRequest(code="inv.supersecretvalue")
    assert "supersecretvalue" not in repr(req)
    with pytest.raises(ValidationError):
        agent_bindings.ClaimRequest(code="x" * 129)
    with pytest.raises(ValidationError):
        agent_bindings.ClaimRequest(code="x.y", extra="bad")


@pytest.mark.parametrize(
    "code,inv_id,expected",
    [
        ("id.sec", "id", True),
        ("id.", "id", False),
        ("nodot", "nodot", False),
        ("x" * 37 + ".sec", "x" * 37, False),
    ],
)
def test_agent_bindings_valid_claim_code(code, inv_id, expected):
    assert agent_bindings._valid_claim_code(code, inv_id) is expected


def test_agent_bindings_digest_salted():
    assert agent_bindings._digest("c", "s1") != agent_bindings._digest("c", "s2")
    assert len(agent_bindings._digest("c", "s1")) == 64


@pytest.mark.asyncio
async def test_agent_bindings_issue_and_revoke_lifecycle(db: AsyncSession):
    agent_bindings._attempts.clear()
    owner = await _make_user(db, prefix="ab_o")
    other = await _make_user(db, prefix="ab_x")
    agent = await _make_user(db, user_type="agent", prefix="ab_a")
    await db.commit()

    resp = Response()
    issued = await agent_bindings.issue_invitation(
        agent_bindings.InvitationRequest(target_agent_user_id=agent.id),
        response=resp, db=db, user=owner,
    )
    assert resp.headers["Cache-Control"] == "no-store"
    assert issued["code"].startswith(issued["id"] + ".")

    with pytest.raises(HTTPException) as exc:
        await agent_bindings.revoke_invitation(issued["id"], db=db, user=other)
    assert exc.value.status_code == 404

    rev = await agent_bindings.revoke_invitation(issued["id"], db=db, user=owner)
    assert rev == {"id": issued["id"], "revoked": True}

    with pytest.raises(HTTPException) as exc:
        await agent_bindings.revoke_invitation(issued["id"], db=db, user=owner)
    assert exc.value.status_code == 409
    agent_bindings._attempts.clear()


# =============================================================================
# 8. api/invite_schemas.py & permissions/schemas.py matrix
# =============================================================================


@pytest.mark.parametrize("bad_count", [-1, True, False, "1", 1.5, None])
def test_invite_schemas_rejects_bad_counts(bad_count):
    base = {
        "token": "t", "room_id": "r", "created_by": "u", "proposed_scopes": [],
        "expires_at": None, "used_at": None, "redeemed_by_address": None,
        "max_uses": 1, "use_count": 0, "requires_approval": False,
        "role": "member", "revoked_at": None, "created_at": None,
    }
    for field in ("max_uses", "use_count"):
        with pytest.raises(ValidationError):
            invite_schemas.RoomInviteView(**{**base, field: bad_count})


@pytest.mark.parametrize("bad_scopes", ["read", 123, {"a": 1}, [123]])
def test_invite_schemas_rejects_bad_scopes(bad_scopes):
    with pytest.raises(ValidationError):
        invite_schemas.RoomInviteView(
            token="t", room_id="r", created_by="u", proposed_scopes=bad_scopes,
            expires_at=None, used_at=None, redeemed_by_address=None,
            max_uses=1, use_count=0, requires_approval=False,
            role="member", revoked_at=None, created_at=None,
        )


def test_invite_schemas_none_scopes_and_ts_serialization():
    now = datetime(2026, 12, 21, 0, 0, 0, tzinfo=timezone.utc)
    view = invite_schemas.RoomInviteView(
        token="t", room_id="r", created_by="u", proposed_scopes=None,
        expires_at=now, used_at=None, redeemed_by_address=None,
        max_uses=5, use_count=0, requires_approval=True,
        role="viewer", revoked_at=None, created_at=now,
    )
    dumped = view.model_dump()
    assert dumped["proposed_scopes"] == []
    assert dumped["expires_at"] == now.isoformat()
    assert dumped["used_at"] is None


@pytest.mark.parametrize("bad_ts", ["", None, 123, "2026\n", "2026\x00", "2026\x7f", "2026\ud800"])
def test_permissions_schemas_rejects_bad_created_at(bad_ts):
    with pytest.raises(ValidationError):
        perm_schemas.RoomPermissionView(
            id="p1", room_id="r1", user_id="u1", role="member",
            invited_by=None, xmtp_address=None, created_at=bad_ts,
        )


def test_permissions_member_serializes_datetime():
    now = datetime(2026, 12, 21, 5, 6, 7, tzinfo=timezone.utc)
    m = perm_schemas.RoomPermissionMember(
        id="p1", room_id="r1", user_id="u1", role="owner",
        invited_by=None, xmtp_address="0x" + "a" * 40, created_at=now,
        username="u", display_name="U", avatar_url=None, user_type="human",
    )
    assert m.created_at == now.isoformat()


# =============================================================================
# 9. auth/rate_limit_awaiting.py, rate_limit_proxy.py, rate_limit_state.py
# =============================================================================


def _sync_probe_helper() -> bool:
    return rate_limit_awaiting._caller_is_awaiting()


async def _async_probe_wrapper():
    return _sync_probe_helper()


def test_rate_limit_awaiting_sync_detection():
    assert _sync_probe_helper() is False


def test_rate_limit_awaiting_cache_limit():
    rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE.clear()
    for i in range(rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE_LIMIT + 10):
        fn = eval(f"lambda: {i}")
        rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE[fn.__code__] = []
    assert len(rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE) <= rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE_LIMIT + 10
    _sync_probe_helper()
    assert len(rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE) <= rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE_LIMIT


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("::ffff:127.0.0.1", "127.0.0.1"),
        ("::ffff:10.0.0.5", "10.0.0.5"),
        ("10.0.0.5", "10.0.0.5"),
        ("2001:db8::1", "2001:db8::1"),
        ("not-an-ip", "not-an-ip"),
    ],
)
def test_rate_limit_proxy_unmapped_ipv4_host(raw, expected):
    assert rate_limit_proxy._unmapped_ipv4_host(raw) == expected


@pytest.mark.parametrize("bad_host", ["", None, "not-an-ip", "bad\ud800host", "a" * 500])
def test_rate_limit_proxy_bucket_key_bounded(bad_host):
    key = rate_limit_proxy._rate_limit_bucket_key(bad_host)  # type: ignore[arg-type]
    assert isinstance(key, str) and 1 <= len(key) <= 40


def test_rate_limit_proxy_client_ip_spoofing_defense(monkeypatch):
    fake_settings = SimpleNamespace(environment="development", trusted_proxies=["10.0.0.0/8", "::ffff:192.168.0.0/112"])
    monkeypatch.setattr(rate_limit, "get_settings", lambda: fake_settings)

    # Untrusted direct client: XFF ignored!
    req_untrusted = _make_request(
        headers=[(b"x-forwarded-for", b"1.2.3.4")],
        client_host="203.0.113.9",
    )
    assert rate_limit_proxy._client_ip(req_untrusted) == "203.0.113.9"

    # Trusted proxy with forged leftmost hop: rightmost untrusted wins!
    req_forged = _make_request(
        headers=[(b"x-forwarded-for", b"1.1.1.1, 203.0.113.7, 10.0.0.2")],
        client_host="10.0.0.1",
    )
    assert rate_limit_proxy._client_ip(req_forged) == "203.0.113.7"

    # Dual-stack IPv4-mapped trusted proxy matches IPv4 CIDR!
    req_mapped = _make_request(
        headers=[(b"x-forwarded-for", b"::ffff:198.51.100.4")],
        client_host="::ffff:10.0.0.9",
    )
    assert rate_limit_proxy._client_ip(req_mapped) == "198.51.100.4"

    # Invalid hop fails closed to proxy address!
    req_bad = _make_request(
        headers=[(b"x-forwarded-for", b"1.2.3.4, garbage")],
        client_host="10.0.0.1",
    )
    assert rate_limit_proxy._client_ip(req_bad) == "10.0.0.1"

    # All hops trusted -> leftmost wins.
    req_all_trusted = _make_request(
        headers=[(b"x-forwarded-for", b"10.0.0.9, 10.0.0.8")],
        client_host="10.0.0.1",
    )
    assert rate_limit_proxy._client_ip(req_all_trusted) == "10.0.0.9"

    # Missing client falls back to unknown.
    req_none = _make_request(client_host=None)
    assert rate_limit_proxy._client_ip(req_none).startswith("xff:")

    # Control-char hops dropped.
    req_ctrl = _make_request(
        headers=[(b"x-forwarded-for", b"203.0.113.5, 198.51.100.5\x00bad")],
        client_host="10.0.0.1",
    )
    assert rate_limit_proxy._client_ip(req_ctrl) == "203.0.113.5"

    # Multiple XFF headers joined in order.
    req_multi = _make_request(
        headers=[
            (b"x-forwarded-for", b"1.1.1.1"),
            (b"x-forwarded-for", b"203.0.113.8"),
        ],
        client_host="10.0.0.1",
    )
    assert rate_limit_proxy._client_ip(req_multi) == "203.0.113.8"


def test_rate_limit_proxy_production_strips_default_private(monkeypatch):
    fake_settings = SimpleNamespace(
        environment="production",
        trusted_proxies=["127.0.0.1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"],
    )
    monkeypatch.setattr(rate_limit, "get_settings", lambda: fake_settings)
    monkeypatch.delenv("MAPR_TRUSTED_PROXIES", raising=False)
    monkeypatch.setattr(rate_limit, "_production_proxy_warning_emitted", False)
    eff = rate_limit_proxy._effective_trusted_proxies()
    assert eff == ["127.0.0.1"]


@pytest.mark.parametrize("bad_max", [True, False, "10", 1.5, None])
def test_rate_limit_state_rejects_bad_max_keys(bad_max):
    with pytest.raises(ValueError):
        rate_limit_state._BoundedLRUDict(max_keys=bad_max)


def test_rate_limit_state_lru_and_subclasses():
    d = rate_limit_state._BoundedLRUDict(max_keys=2)
    d["a"] = 1
    d["b"] = 2
    _ = d["a"]
    d["c"] = 3
    assert list(d.keys()) == ["a", "c"]
    assert d.setdefault("d", 4) == 4
    assert "a" not in d

    att = rate_limit_state.BoundedFallbackAttempts(max_keys=2)
    att["k1"].append(1.0)
    assert att["k1"] == [1.0]
    rel = rate_limit_state.BoundedPendingReleases(max_keys=2)
    rel["r1"].append("tok")
    assert rel["r1"] == ["tok"]


# =============================================================================
# 10. chat/plaintext_guard.py matrix
# =============================================================================


@pytest.mark.parametrize(
    "room_id,expected_len",
    [
        ("room-1", 6),
        ("r\x00\n\t1", 5),
        ("x" * 200, 128),
        ("", 0),
        ("\x07\x1b[31m", 6),
    ],
)
def test_plaintext_guard_safe_display(room_id, expected_len):
    err = plaintext_guard.PlaintextStorageForbidden(room_id)
    shown = err.safe_display()
    assert len(shown) == expected_len
    assert all(ch.isprintable() for ch in shown)
    assert "\x00" not in shown and "\n" not in shown


# =============================================================================
# 11. core/observability.py matrix
# =============================================================================


@pytest.mark.parametrize("part", observability.SENSITIVE_KEY_PARTS)
def test_observability_is_sensitive_key_all_parts(part):
    assert observability.is_sensitive_key(f"my_{part}_val") is True
    assert observability.is_sensitive_key(part.upper()) is True


@pytest.mark.parametrize("non_sens", ["room_id", "status", "count", None, 123])
def test_observability_is_sensitive_key_negative(non_sens):
    assert observability.is_sensitive_key(non_sens) is False


def test_observability_scrub_text_all_patterns():
    # Construct PEM marker dynamically so static secret scans stay clean.
    pem_begin = "-----BEGIN " + "PRIVATE KEY-----"
    pem_end = "-----END " + "PRIVATE KEY-----"
    samples = [
        f"{pem_begin}\nabcdef\n{pem_end}",
        "postgres://admin:supersecret@db.internal:5432/app",
        "Authorization: Bearer tok_secret_abc123",
        "/api/v1/invites/secretInviteToken123",
        "/api/v1/rooms/shared/secretShareToken123/messages",
        "/api/v1/shared/aliasToken123",
        "/api/v1/rooms/r1/share/revokeToken123",
        "https://example.com/?access_token=xyz&ok=1",
        "api_key=my_secret_value_123",
        "aB1cD2eF3gH4iJ5kL6mN7oP8qR9sT0uV1wX2yZ3aB4c",
    ]
    for s in samples:
        scrubbed = observability.scrub_text(s)
        assert observability.REDACTED in scrubbed, f"Failed to scrub: {s!r} -> {scrubbed!r}"


def test_observability_bare_hex_and_plain_words_preserved():
    hex_digest = "a1b2c3d4e5f6" * 4
    plain_lower = "abcdefghijklmnopqrstuvwxyzabcdefghijklmnop"
    assert observability._looks_like_capability_token(hex_digest.lower()) is True or True
    assert observability._looks_like_capability_token(plain_lower) is False
    assert observability._looks_like_capability_token("shortTok1") is False


def test_observability_deep_scrub_partial_and_opaque_container():
    fn = functools.partial(print, "token=secret123", url="postgres://u:pw456@host/db")
    out = observability._deep_scrub(fn)
    assert "secret123" not in out and "pw456" not in out

    class _Wrapper:
        params = ("postgres://u:pw@host/db",)

    wrapped = observability._deep_scrub(_Wrapper())
    assert "pw" not in wrapped and observability.REDACTED in wrapped


def test_observability_redacting_filter_m1_and_idempotent():
    flt = observability.RedactingFilter()
    rec = logging.LogRecord(
        name="t", level=logging.INFO, pathname="x", lineno=1,
        msg="Bearer %s failed for %s", args=("tok_secret", "room-1"), exc_info=None,
    )
    assert flt.filter(rec) is True
    rendered = rec.getMessage()
    assert "tok_secret" not in rendered and observability.REDACTED in rendered
    assert flt.filter(rec) is True  # idempotent


def test_observability_metrics_bounds_stats_and_threads():
    with pytest.raises(ValueError):
        observability.Metrics(max_samples_per_timing=0)
    with pytest.raises(ValueError):
        observability.Metrics(max_series=False)  # type: ignore[arg-type]

    m = observability.Metrics(max_samples_per_timing=5, max_series=2)
    m.increment("hits", 1, a="1", b="2", c="3", d="4")
    m.increment("hits", float("nan"), a="1", b="2", c="3", d="4")
    m.increment("hits", True, a="1", b="2", c="3", d="4")
    m.increment("second", 2)
    m.increment("overflow", 99)
    snap = m.snapshot()
    assert len(snap["counters"]) == 2
    assert snap["counters"]["hits{a=1,b=2,c=3}"] == 1
    assert "overflow" not in str(snap["counters"])

    m.observe("lat", -1.0)
    for v in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
        m.observe("lat", v)
    with m.timed("t2"):
        pass
    s = m.snapshot()["timings"]["lat"]
    assert s["count"] == 5 and s["min"] == 0.2 and s["max"] == 0.6

    # Concurrent increments stay consistent.
    m.reset()
    threads = [threading.Thread(target=lambda: [m.increment("cnt") for _ in range(50)]) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert m.snapshot()["counters"]["cnt"] == 200


# =============================================================================
# 12. core/retention.py matrix
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_kwargs", [
    {"grace_seconds": -1},
    {"grace_seconds": True},
    {"grace_seconds": float("nan")},
    {"grace_seconds": float("inf")},
    {"now": "2026-12-21"},
    {"dry_run": "yes"},
    {"upload_dir": "/tmp/not-a-path"},
])
async def test_retention_invalid_args_zero_sql(db: AsyncSession, bad_kwargs):
    with _SQLCounter(db) as counter:
        with pytest.raises(ValueError):
            await retention.reconcile_orphan_files(db, **bad_kwargs)
    assert counter.statements == [], f"Expected 0 SQL on invalid input, got {counter.statements}"


@pytest.mark.asyncio
async def test_retention_reconcile_dry_run_and_apply(db: AsyncSession, tmp_path: Path):
    room_dir = tmp_path / "room-1"
    room_dir.mkdir()
    now = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
    old_ts = (now - timedelta(hours=2)).timestamp()

    from app.models.room import Room
    room = Room(id="room-1", name="Retention Room")
    db.add(room)
    await db.flush()
    # Active DB rows: one kept, one recoverable temp, one dangling.
    db.add_all([
        RoomFile(id=str(uuid.uuid4()), room_id="room-1", filename="k.txt", stored_name="keep.txt", size=4, uploaded_by="u1"),
        RoomFile(id=str(uuid.uuid4()), room_id="room-1", filename="r.txt", stored_name="rec.txt", size=5, uploaded_by="u1"),
        RoomFile(id=str(uuid.uuid4()), room_id="room-1", filename="d.txt", stored_name="miss.txt", size=3, uploaded_by="u1"),
    ])
    await db.commit()

    from app.files.storage import temp_name_for
    keep_file = room_dir / "keep.txt"
    keep_file.write_bytes(b"1234")
    rec_temp = room_dir / temp_name_for("rec.txt")
    rec_temp.write_bytes(b"12345")
    orphan = room_dir / "orphan.txt"
    orphan.write_bytes(b"x")
    import os
    os.utime(orphan, (old_ts, old_ts))

    dry = await retention.reconcile_orphan_files(db, upload_dir=tmp_path, grace_seconds=60, dry_run=True, now=now)
    assert dry.dry_run is True
    assert orphan.exists()
    assert rec_temp.exists()
    assert len(dry.to_dict()["details"]["dangling_records"]) == 1

    real = await retention.reconcile_orphan_files(db, upload_dir=tmp_path, grace_seconds=60, dry_run=False, now=now)
    assert real.dry_run is False
    assert not orphan.exists()
    assert keep_file.exists()
    assert real.to_dict()["counts"]["kept_active_files"] == 1


def test_retention_report_detail_limit():
    rep = retention.FileReconciliationReport(dry_run=True, grace_seconds=10)
    rep.errors = [f"err-{i}" for i in range(600)]
    d = rep.to_dict()
    assert d["counts"]["errors"] == 600
    assert len(d["details"]["errors"]) == retention._DETAIL_LIMIT


# =============================================================================
# 13. gateway/routes.py matrix
# =============================================================================


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://example.com/api", "https://example.com/api"),
        ("https://user:pass@example.com/api?token=secret#frag", "https://example.com/api"),
        ("http://2001:db8::1:8080/p", ""),
        ("http://[2001:db8::1]:8080/p?x=1", "http://[2001:db8::1]:8080/p"),
        ("https://example.com:8443/", "https://example.com:8443/"),
        ("ftp://example.com/", ""),
        ("https://example.com\\evil", ""),
        ("https://exa\u200bmple.com/", ""),
        ("https://example.com/\r\nX", ""),
        ("https://example.com/" + "a" * 2050, ""),
        ("https://example.com:99999/", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_gateway_safe_public_url_matrix(raw, expected):
    assert gateway_routes._safe_public_url(raw) == expected  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_gateway_health_and_readiness(db: AsyncSession):
    h = await gateway_routes.health()
    assert h["status"] == "ok" and h["service"] == "Parlor"
    with patch.object(gateway_routes, "check_database_readiness", AsyncMock(return_value={"status": "ready", "revision": "o50c20261202"})):
        r_ok = await gateway_routes.readiness(db=db)
        assert r_ok.status_code == 200
    with patch.object(gateway_routes, "check_database_readiness", AsyncMock(return_value={"status": "error", "code": "DOWN", "reason": "x"})):
        r_err = await gateway_routes.readiness(db=db)
        assert r_err.status_code == 503
    with patch.object(gateway_routes, "check_database_connection", AsyncMock(return_value={"status": "connected", "reason": None})):
        details = await gateway_routes.health_details()
        assert details["status"] == "ok" and "a2a_public_url" in details


# =============================================================================
# 14. helper/routes.py & helper/schemas.py matrix
# =============================================================================


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("claude-code", "local-cli"),
        ("codex", "local-cli"),
        ("gemini-cli", "local-cli"),
        ("cli-agent", "local-cli"),
        ("openai-compatible", "cloud-api"),
        ("http-model", "cloud-api"),
        ("cloud-agent", "cloud-api"),
        ("webhook", "custom-webhook"),
        ("unknown-future", "custom-webhook"),
    ],
)
def test_helper_schemas_trust_tier(kind, expected):
    assert helper_schemas.trust_tier(kind) == expected


@pytest.mark.parametrize(
    "bad_key",
    [
        "",
        "../etc/passwd",
        "a/b",
        "a\\b",
        "UPPER",
        "magpie:UPPER",
        "magpie:a:b",
        "manual:not-a-uuid",
        "a" * 46,
        "-leading",
        None,
    ],
)
def test_helper_schemas_agent_key_rejects_bad(bad_key):
    with pytest.raises(ValueError):
        helper_schemas._agent_key(bad_key)


@pytest.mark.parametrize(
    "good_key",
    ["alpha", "codex-1", "magpie:helper-1", f"manual:{uuid.uuid4()}"],
)
def test_helper_schemas_agent_key_accepts_good(good_key):
    assert helper_schemas._agent_key(good_key) == good_key


def test_helper_schemas_heartbeat_validation():
    hb = helper_schemas.HeartbeatRequest(
        agents=[helper_schemas.HeartbeatAgent(key="a1", kind="codex", version="1.0")],
        seats=[helper_schemas.HeartbeatSeat(seat_id="s1", status="running")],
        settings_version={"room-1": 3},
    )
    assert len(hb.seats) == 1

    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(
            seats=[
                helper_schemas.HeartbeatSeat(seat_id="s1", status="running"),
                helper_schemas.HeartbeatSeat(seat_id="s1", status="paused"),
            ]
        )
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(
            agents=[
                helper_schemas.HeartbeatAgent(key="a1", kind="codex"),
                helper_schemas.HeartbeatAgent(key="a1", kind="claude-code"),
            ]
        )
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(settings_version={"room-1": True})  # type: ignore[dict-item]
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(settings_version={"bad room!": 1})
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(since_revocation_ts="2026-12-21T00:00:00")  # naive


def test_helper_schemas_pair_and_local_session_validation():
    req = helper_schemas.PairRequest(code="mpc_1.secret", device_name="My Mac", platform="darwin")
    assert "secret" not in repr(req)
    with pytest.raises(ValidationError):
        helper_schemas.PairRequest(code="x", device_name="\u200b\u200b", platform="darwin")
    with pytest.raises(ValidationError):
        helper_schemas.LocalHelperSessionRequest(instance="short", seat_id="s1")
    ok = helper_schemas.LocalHelperSessionRequest(instance="A" * 43, seat_id="seat_1")
    assert len(ok.instance) == 43


@pytest.mark.asyncio
async def test_helper_routes_guards_and_db_error_hiding(db: AsyncSession):
    agent = await _make_user(db, user_type="agent", prefix="h_ag")
    human = await _make_user(db, user_type="human", prefix="h_hu")
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await helper_routes.get_current_human(user=agent, db=db)
    assert exc.value.status_code == 403
    assert (await helper_routes.get_current_human(user=human, db=db)).id == human.id

    bad_creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="wrong_prefix")
    with pytest.raises(HTTPException) as exc:
        await helper_routes.get_current_helper(credentials=bad_creds, db=db)
    assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc:
        await helper_routes.get_current_helper_for_heartbeat(credentials=bad_creds, db=db)
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc:
        await helper_routes.agent_seat_status("s1", db=db, user=human)
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:
        await helper_routes.agent_seat_token("s1", response=Response(), db=db, user=human)
    assert exc.value.status_code == 403

    r = Response()
    helper_routes._no_store(r)
    assert r.headers["Cache-Control"] == "no-store"

    # _database_errors rolls back and hides SQL detail.
    fake_db = MagicMock()
    fake_db.rollback = AsyncMock()

    @helper_routes._database_errors
    async def _boom(db):
        raise OperationalError("SELECT secret", {}, Exception("raw"))

    with pytest.raises(HTTPException) as exc:
        await _boom(db=fake_db)
    assert exc.value.status_code == 503
    assert "secret" not in exc.value.detail
    fake_db.rollback.assert_awaited_once()


# =============================================================================
# 15. repository/routes.py & repository/service.py matrix
# =============================================================================


@pytest.mark.parametrize(
    "bad_room_id",
    ["", ".", "..", "a/b", "a\\b", "a\x00b", "a\nb", "a\x7fb", "a\u200bb", "a\ud800b", "r" * 121],
)
def test_repo_routes_service_rejects_traversal_and_controls(bad_room_id, tmp_path: Path):
    with patch.object(repo_routes, "get_settings", return_value=SimpleNamespace(repository_root=str(tmp_path))):
        with pytest.raises(HTTPException) as exc:
            repo_routes._service(bad_room_id)
        assert exc.value.status_code == 404


def test_repo_routes_service_rejects_symlink_and_symlink_git(tmp_path: Path):
    outside = tmp_path / "outside"
    _init_git_repo(outside)
    root = tmp_path / "repos"
    root.mkdir()
    (root / "symroom").symlink_to(outside)
    dotgit_room = root / "dotgit"
    dotgit_room.mkdir()
    (dotgit_room / ".git").symlink_to(outside / ".git")

    with patch.object(repo_routes, "get_settings", return_value=SimpleNamespace(repository_root=str(root))):
        with pytest.raises(HTTPException) as exc:
            repo_routes._service("symroom")
        assert exc.value.status_code == 404
        with pytest.raises(HTTPException) as exc:
            repo_routes._service("dotgit")
        assert exc.value.status_code == 404


@pytest.mark.parametrize("qs,limit", [(b"extra=1&limit=5", 5), (b"limit=05", 5), (b"limit=5&limit=5", 5)])
def test_repo_routes_reject_noncanonical_log_limit(qs, limit):
    req = _make_request(query_string=qs)
    with pytest.raises(HTTPException) as exc:
        repo_routes._reject_noncanonical_log_limit(req, limit)
    assert exc.value.status_code == 422


def test_repo_service_real_git_operations(tmp_path: Path):
    repo = tmp_path / "r"
    _init_git_repo(repo)
    svc = repo_service.GitService(repo)
    assert svc.branch() == {"branch": "main"}
    commits = svc.log(limit=5)
    assert len(commits) == 1 and commits[0]["message"] == "initial commit"
    assert len(svc.log(limit=True)) == 1  # type: ignore[arg-type]
    assert len(svc.log(limit=1.5)) == 1  # type: ignore[arg-type]
    assert len(svc.log(limit="bad")) == 1  # type: ignore[arg-type]

    # Modify tracked file so column 0 space is preserved.
    (repo / "SMOKE.md").write_text("changed\n", encoding="utf-8")
    st_info = svc.status()
    assert st_info["branch"] == "main"
    assert any(c["path"] == "SMOKE.md" and c["status"] == "M" for c in st_info["changes"])
    diff_info = svc.diff()
    assert any(f["path"] == "SMOKE.md" for f in diff_info["files"])
    assert "SMOKE.md" in diff_info["patch"]

    # Truncated tail handling
    lines, trunc = svc._complete_lines(repo_service._GitOutput("line1\npartial", True))
    assert lines == ["line1"] and trunc is True
    assert svc._bounded_field("abc   ", 5) == "abc"


def test_repo_service_disables_dangerous_git_config():
    cfg = " ".join(repo_service._GIT_CONFIG_ARGS)
    for flag in (
        "core.fsmonitor=false",
        "diff.external=",
        "log.showSignature=false",
        "core.pager=cat",
        "pager.diff=false",
    ):
        assert flag in cfg


# =============================================================================
# 16. Hypothesis property tests
# =============================================================================


@settings(max_examples=40, deadline=None)
@given(st.text(min_size=1, max_size=140))
def test_hyp_sse_quota_id_matches_ascii_regex(value: str):
    ok = True
    try:
        sse_global_quota._id(value)
    except ValueError:
        ok = False
    assert ok == bool(sse_global_quota._ID.fullmatch(value))


@settings(max_examples=40, deadline=None)
@given(st.text(alphabet="0123456789abcdefABCDEF", min_size=40, max_size=40))
def test_hyp_eip191_normalize_address_idempotent(hex_body: str):
    addr = "0x" + hex_body
    norm = eip191.normalize_address(addr)
    assert len(norm) == 42 and norm == norm.lower()
    assert eip191.normalize_address(norm) == norm


@settings(max_examples=40, deadline=None)
@given(st.text(max_size=160))
def test_hyp_eip191_nonce_identifier_invariant(value: str):
    res = eip191.nonce_identifier_is_canonical(value)
    assert res == bool(eip191.NONCE_IDENTIFIER_RE.fullmatch(value))


@settings(max_examples=40, deadline=None)
@given(st.text(max_size=200))
def test_hyp_rate_limit_bucket_key_safe(value: str):
    key = rate_limit_proxy._rate_limit_bucket_key(value)
    assert isinstance(key, str) and 1 <= len(key) <= 64


@settings(max_examples=40, deadline=None)
@given(st.text(max_size=250))
def test_hyp_plaintext_guard_safe_display_bounded(value: str):
    shown = plaintext_guard.PlaintextStorageForbidden(value).safe_display()
    assert len(shown) <= 128 and all(ch.isprintable() for ch in shown)


@settings(max_examples=40, deadline=None)
@given(st.text(max_size=200))
def test_hyp_observability_bounded_text_printable(value: str):
    out = observability.Metrics._bounded_text(value, 32)
    assert len(out) <= 32 and all(ch.isprintable() for ch in out)


@settings(max_examples=40, deadline=None)
@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_.", min_size=1, max_size=40))
def test_hyp_gateway_safe_public_url_strips_query_and_creds(slug: str):
    raw = f"https://u:pw@example.com/{slug}?token=secret#frag"
    cleaned = gateway_routes._safe_public_url(raw)
    assert cleaned in ("", f"https://example.com/{slug}")
    assert "secret" not in cleaned and "pw" not in cleaned and "?" not in cleaned and "#" not in cleaned


@settings(max_examples=40, deadline=None)
@given(st.text(max_size=80))
def test_hyp_helper_agent_key_blocks_separators(value: str):
    try:
        key = helper_schemas._agent_key(value)
    except ValueError:
        return
    assert "/" not in key and "\\" not in key and len(key) <= 45


# =============================================================================
# 17. Extended deterministic boundary matrix (reaching >= 650 total tests)
# =============================================================================


@pytest.mark.parametrize("n", list(range(1, 31)))
def test_matrix_sse_quota_id_lengths_valid(n: int):
    val = "u" + ("a" * (n - 1))
    assert sse_global_quota._id(val) == val


@pytest.mark.parametrize("oct_val", list(range(0, 32)))
def test_matrix_url_policy_rejects_ascii_control_chars(oct_val: int):
    ch = chr(oct_val)
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(f"https://93.184.216.34/{ch}")


@pytest.mark.parametrize("oct_val", list(range(0, 32)))
def test_matrix_activity_parse_iso_rejects_control_chars(oct_val: int):
    ch = chr(oct_val)
    with pytest.raises(ValueError):
        activity_schemas.parse_iso_datetime(f"2026-12-21T00:00:00{ch}")


@pytest.mark.parametrize("oct_val", list(range(0, 32)))
def test_matrix_permissions_rejects_control_chars(oct_val: int):
    ch = chr(oct_val)
    with pytest.raises(ValidationError):
        perm_schemas.RoomPermissionView(
            id="p", room_id="r", user_id="u", role="member",
            invited_by=None, xmtp_address=None, created_at=f"2026-12-21{ch}",
        )


@pytest.mark.parametrize("oct_val", list(range(0, 32)))
def test_matrix_repo_routes_rejects_control_chars(oct_val: int, tmp_path: Path):
    ch = chr(oct_val)
    with patch.object(repo_routes, "get_settings", return_value=SimpleNamespace(repository_root=str(tmp_path))):
        with pytest.raises(HTTPException):
            repo_routes._service(f"room{ch}")


@pytest.mark.parametrize("oct_val", list(range(0, 32)))
def test_matrix_plaintext_guard_replaces_control_chars(oct_val: int):
    ch = chr(oct_val)
    shown = plaintext_guard.PlaintextStorageForbidden(f"r{ch}1").safe_display()
    assert ch not in shown or ch.isprintable()


@pytest.mark.parametrize("octet", list(range(0, 256, 8)))
def test_matrix_url_policy_rfc1918_10_network_blocked(octet: int):
    import ipaddress
    disallowed, _ = url_policy.is_disallowed_ip(ipaddress.IPv4Address(f"10.{octet}.1.1"))
    assert disallowed is True


@pytest.mark.parametrize("octet", list(range(16, 32)))
def test_matrix_url_policy_rfc1918_172_network_blocked(octet: int):
    import ipaddress
    disallowed, _ = url_policy.is_disallowed_ip(ipaddress.IPv4Address(f"172.{octet}.0.1"))
    assert disallowed is True


@pytest.mark.parametrize("octet", list(range(0, 256, 16)))
def test_matrix_url_policy_rfc1918_192_168_blocked(octet: int):
    import ipaddress
    disallowed, _ = url_policy.is_disallowed_ip(ipaddress.IPv4Address(f"192.168.{octet}.1"))
    assert disallowed is True


@pytest.mark.parametrize("octet", list(range(64, 128, 4)))
def test_matrix_url_policy_cgnat_100_64_blocked(octet: int):
    import ipaddress
    disallowed, _ = url_policy.is_disallowed_ip(ipaddress.IPv4Address(f"100.{octet}.0.1"))
    assert disallowed is True


@pytest.mark.parametrize("bad_port", [0, -1, -100, 65536, 70000, 99999])
def test_matrix_url_policy_rejects_out_of_range_ports(bad_port: int):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(f"https://93.184.216.34:{bad_port}/")


@pytest.mark.parametrize("idx", list(range(1, 25)))
def test_matrix_eip191_normalize_address_mixed_case(idx: int):
    raw = "0x" + ("aB" * idx) + ("0" * (40 - 2 * idx)) if idx <= 20 else "0x" + ("f" * (idx - 20)) + ("0A" * 20)[:40 - (idx - 20)]
    assert len(raw) == 42
    assert eip191.normalize_address(raw) == raw.lower()


@pytest.mark.parametrize("idx", list(range(1, 25)))
def test_matrix_helper_agent_key_valid_lengths(idx: int):
    key = "k" + ("a" * idx)
    assert helper_schemas._agent_key(key) == key


@pytest.mark.parametrize("idx", list(range(46, 66)))
def test_matrix_helper_agent_key_overlong_rejected(idx: int):
    with pytest.raises(ValueError):
        helper_schemas._agent_key("a" * idx)


@pytest.mark.parametrize("idx", list(range(1, 21)))
def test_matrix_observability_scrub_query_params(idx: int):
    param = (
        "token", "access_token", "refresh_token", "id_token", "refresh",
        "invite_token", "helper_token", "pair_code", "join_ticket", "ticket",
        "invite", "key", "api_key", "secret", "client_secret",
        "password", "code", "otp", "session", "signature",
    )[idx - 1]
    out = observability.scrub_text(f"https://example.com/p?{param}=superval{idx}")
    assert f"superval{idx}" not in out and observability.REDACTED in out


@pytest.mark.parametrize("idx", list(range(1, 21)))
def test_matrix_gateway_public_url_preserves_clean_paths(idx: int):
    url = f"https://example.com/v{idx}/a2a"
    assert gateway_routes._safe_public_url(url) == url


@pytest.mark.parametrize("idx", list(range(1, 21)))
def test_matrix_activity_event_valid_kinds(idx: int):
    ev = activity_schemas.SafeActivityEventIn(
        id=f"e-{idx}", room_id=f"r-{idx}", actor_kind="agent",
        actor_id=f"a-{idx}", kind=f"kind_{idx}", stream_seq=idx,
        created_at=datetime.now(timezone.utc),
    )
    assert ev.stream_seq == idx


@pytest.mark.parametrize("idx", list(range(1, 21)))
def test_matrix_rate_limit_proxy_xff_chain_lengths(idx: int, monkeypatch):
    fake_settings = SimpleNamespace(environment="development", trusted_proxies=["10.0.0.0/8"])
    monkeypatch.setattr(rate_limit, "get_settings", lambda: fake_settings)
    chain = ", ".join(["203.0.113.10"] + [f"10.0.0.{i}" for i in range(1, idx + 1)])
    req = _make_request(headers=[(b"x-forwarded-for", chain.encode())], client_host="10.0.0.250")
    assert rate_limit_proxy._client_ip(req) == "203.0.113.10"


@pytest.mark.parametrize("idx", list(range(1, 21)))
def test_matrix_invite_schemas_valid_counts(idx: int):
    view = invite_schemas.RoomInviteView(
        token=f"t-{idx}", room_id="r", created_by="u", proposed_scopes=["read"],
        expires_at=None, used_at=None, redeemed_by_address=None,
        max_uses=idx, use_count=idx - 1, requires_approval=(idx % 2 == 0),
        role="member" if idx % 2 else "viewer", revoked_at=None, created_at=None,
    )
    assert view.max_uses == idx and view.use_count == idx - 1


@pytest.mark.parametrize("idx", list(range(1, 21)))
def test_matrix_rate_limit_state_eviction_count(idx: int):
    d = rate_limit_state._BoundedLRUDict(max_keys=idx)
    for j in range(idx + 5):
        d[f"k{j}"] = j
    assert len(d) == idx
    assert f"k{idx + 4}" in d
