"""Pytest fixtures: test database + test client.

Compatible with pytest-asyncio >= 0.23 and Python 3.13.
"""

import asyncio
import ipaddress
import os
import socket
import sys
from pathlib import Path
from typing import AsyncGenerator
from urllib.parse import urlsplit

import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.a2a.sse_global_quota import LEASE_METADATA
from app.models import room_share as _room_share_models
from app.main import app
from app.core import database as core_database
from app.core import security as security_module
from app.core.database import Base, get_db
from app.a2a import task_manager as a2a_task_manager
from app.a2a import server as a2a_server
from app.a2a import discovery as a2a_discovery
from app.chat import ws_handler as chat_ws_handler
from app.ws.connection_manager import connection_manager
from app.auth import email_otp as email_otp_module
from app.auth import redis_settings as auth_redis_settings
from app.auth import google_oauth as google_oauth_module
from app.auth.rate_limit import _attempts, _blocked_until
from app.helper import work_state as work_state_module
from app.activity import workstream_storage as workstream_storage_module


def reset_session_state_for_tests() -> None:
    """Clear only process-local auth session state; Redis keys expire naturally."""
    with security_module._memory_lock:
        security_module._memory_revoked.clear()
        security_module._memory_revoked_before.clear()
        security_module._memory_session_index.clear()
        security_module._memory_ws_tickets.clear()
    with security_module._redis_lock:
        security_module._redis_down_until = 0.0
        security_module._close_redis_client()


async def flush_work_states_for_tests() -> None:
    """Drop only this module's keys, and only in a test/reset-approved Redis."""
    work_state_module._fallback.clear()
    client = await work_state_module._get_redis_async()
    if client is None or not can_reset_redis_for_tests():
        return
    keys = []
    try:
        async for raw_key in client.scan_iter(match=f"{work_state_module._KEY_PREFIX}*", count=500):
            key = decode_redis_key(raw_key)
            if key is not None and key.startswith(work_state_module._KEY_PREFIX):
                keys.append(key)
        if keys:
            await client.delete(*keys)
    except Exception:
        await work_state_module._trip_breaker_async(client)


def reset_work_state_circuit_for_tests() -> None:
    work_state_module._redis_async_client = None
    work_state_module._redis_async_loop = None
    work_state_module._clear_redis_async_clients()
    work_state_module._redis_opened_at = 0.0
    work_state_module._redis_state = work_state_module._STATE_CLOSED


def reset_email_otp_state() -> None:
    """Reset test-owned in-memory OTP state and test-scoped Redis OTP keys."""
    email_otp_module._fallback_codes.clear()
    email_otp_module._fallback_cooldowns.clear()
    email_otp_module.TEST_EMAIL_OUTBOX.clear()
    email_otp_module._redis_async_client = None
    email_otp_module._redis_async_loop = None
    email_otp_module._redis_sync_client = None
    email_otp_module._redis_open_until = 0.0

    if not can_reset_redis_for_tests():
        return
    try:
        import redis
        from app.config import get_settings

        client = redis.Redis.from_url(
            email_otp_module.redis_settings.effective_redis_url(get_settings()),
            socket_timeout=email_otp_module._REDIS_TIMEOUT_SECONDS,
            socket_connect_timeout=email_otp_module._REDIS_TIMEOUT_SECONDS,
            decode_responses=True,
        )
        client.ping()
        keys = [k for k in client.scan_iter(match=f"{email_otp_module._KEY_PREFIX}*", count=500)]
        if keys:
            client.delete(*keys)
        client.close()
    except Exception:
        pass


def can_reset_redis_for_tests() -> bool:
    return auth_redis_settings.is_test_environment() or bool(os.environ.get("MAPR_ALLOW_REDIS_FLUSH"))


def decode_redis_key(raw: object) -> str | None:
    if isinstance(raw, bytes):
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    return raw if isinstance(raw, str) else None


def flush_rate_limit_redis_state() -> None:
    """Drop test-scoped Redis-backed limiter keys."""
    from app.auth import rate_limit as rate_limit_module
    from app.auth import redis_settings
    from app.auth.rate_limit_state import _KEY_PREFIX

    client = rate_limit_module._get_redis_sync()
    if client is None:
        return
    try:
        if not can_reset_redis_for_tests():
            return
        keys = []
        for key in client.scan_iter(match=f"{_KEY_PREFIX}*", count=500):
            key_text = decode_redis_key(key)
            if key_text is not None and key_text.startswith(_KEY_PREFIX):
                keys.append(key)
        if keys:
            client.delete(*keys)
    except Exception:
        rate_limit_module._trip_breaker()


def reset_workstream_redis_circuit_for_tests() -> None:
    workstream_storage_module._redis_async_client = None
    workstream_storage_module._redis_async_loop = None
    workstream_storage_module._clear_redis_async_clients()
    workstream_storage_module._redis_opened_at = 0.0
    workstream_storage_module._redis_state = workstream_storage_module._STATE_CLOSED


def reset_google_jwks_cache() -> None:
    """Clear the cached Google JWKS keys (used between tests)."""
    google_oauth_module._jwks_cache["url"] = ""
    google_oauth_module._jwks_cache["keys_by_kid"] = {}
    google_oauth_module._jwks_cache["expires_at"] = 0.0
    google_oauth_module._jwks_cache["last_forced_refresh"] = 0.0


# ---------------------------------------------------------------------------
# Safe DNS faking for the SSRF suites
# ---------------------------------------------------------------------------
# The SSRF gates replace the *process-global* ``socket.getaddrinfo`` so that an
# outbound agent endpoint can be simulated with zero real network access.  Such
# a patch also captures every other name lookup performed while it is installed,
# including the test database and the test Redis connection.  CI addresses both
# as ``localhost`` (.github/workflows/deploy.yml), so the fake resolver answered
# for PostgreSQL too: asyncpg then tried to reach the synthetic agent IP and
# died with a 60s ``TimeoutError`` after ``asyncpg.connect``.  That is why the
# SSRF gates were green locally (127.0.0.1 is an IP literal, so no lookup
# happens) and red in CI.  Redis degraded the same way, tripping the rate-limiter
# circuit breaker into its in-process fallback for the next 60s.
#
# The helpers below keep the simulation honest: loopback names, IP literals and
# whatever host the test database / Redis are configured with always resolve
# through the *real* resolver; only the synthetic agent hostnames are faked.

REAL_GETADDRINFO = socket.getaddrinfo

_LOOPBACK_HOSTNAMES = frozenset(
    {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
)


def _configured_infrastructure_hostnames() -> frozenset[str]:
    """Loopback names plus the hosts the test database / Redis point at."""
    hosts = set(_LOOPBACK_HOSTNAMES)
    for env_name in (
        "MAPR_TEST_DATABASE_URL",
        "MAPR_DATABASE_URL",
        "MAPR_TEST_REDIS_URL",
        "MAPR_REDIS_URL",
    ):
        raw = (os.environ.get(env_name) or "").strip()
        if not raw:
            continue
        try:
            host = urlsplit(raw).hostname
        except ValueError:
            host = None
        if host:
            hosts.add(host.strip("[]").lower())
    return frozenset(hosts)


INFRASTRUCTURE_HOSTNAMES = _configured_infrastructure_hostnames()


def is_infrastructure_host(host: object) -> bool:
    """True when ``host`` belongs to the test infrastructure, not to the fake agent.

    IP literals are treated as infrastructure as well: resolving them never needs
    DNS, and faking them would silently redirect a database connection.
    """
    if not isinstance(host, str) or not host:
        return True
    candidate = host.strip("[]").lower()
    if candidate in INFRASTRUCTURE_HOSTNAMES:
        return True
    try:
        ipaddress.ip_address(candidate)
    except ValueError:
        return False
    return True


def fake_agent_dns(fake_ips, *, default_port: int | None = None, record=None):
    """Build a ``socket.getaddrinfo`` stand-in for an SSRF test.

    ``fake_ips`` is one address, a sequence of addresses, or a callable returning
    either (so a test can flip the simulated answer mid-test).  A sequence entry
    may be ``"1.2.3.4"`` or ``(address_family, "address")``.  ``record`` is called
    with each hostname that actually got faked, so tests can still assert on the
    simulated lookups without counting the database resolving ``localhost``.
    """
    def resolve(host, port, *args, **kwargs):
        if is_infrastructure_host(host):
            return REAL_GETADDRINFO(host, port, *args, **kwargs)
        if record is not None:
            record(host)
        answers = fake_ips() if callable(fake_ips) else fake_ips
        if isinstance(answers, str):
            answers = [answers]
        resolved_port = port or default_port
        records = []
        for answer in answers:
            if isinstance(answer, str):
                family, address = socket.AF_INET, answer
            else:
                family, address = answer
            records.append(
                (family, socket.SOCK_STREAM, 6, "", (address, resolved_port))
            )
        return records
    return resolve


def protect_infrastructure_hosts(fake_getaddrinfo):
    """Wrap an existing ``getaddrinfo`` stand-in so infrastructure hosts stay real.

    Use this when a test already has its own fake resolver and only needs to stop
    it from answering for the test database / Redis::

        with patch("socket.getaddrinfo",
                   side_effect=protect_infrastructure_hosts(fake_getaddrinfo)):
            ...

    The wrapped resolver's answers are unchanged for every other host, so the
    simulated SSRF behaviour under test is not weakened.
    """
    def resolve(host, port, *args, **kwargs):
        if is_infrastructure_host(host):
            return REAL_GETADDRINFO(host, port, *args, **kwargs)
        return fake_getaddrinfo(host, port, *args, **kwargs)
    return resolve



# Use SQLite for tests (fast, no external deps)
TEST_DATABASE_URL = os.environ.get("MAPR_TEST_DATABASE_URL", "sqlite+aiosqlite:///./test.db")
# This fixture drops tables: never use the application/production database URL.
if not make_url(TEST_DATABASE_URL).drivername.startswith("sqlite"):
    database_name = make_url(TEST_DATABASE_URL).database or ""
    if not database_name.endswith("_test"):
        raise RuntimeError("MAPR_TEST_DATABASE_URL must point to a dedicated *_test database")

engine = create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)
test_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

core_database.async_session = test_session
a2a_task_manager.async_session = test_session
a2a_server.async_session = test_session
a2a_discovery.async_session = test_session
chat_ws_handler.async_session = test_session


async def _cancel_orphaned_room_reconciliation_tasks() -> None:
    """Never let a leaked per-test reaper consume rows in the shared database."""
    current = asyncio.current_task()
    leaked = [
        task for task in asyncio.all_tasks()
        if task is not current and not task.done() and task.get_name() == "room-reconciliation"
    ]
    for task in leaked:
        task.cancel()
    if leaked:
        await asyncio.gather(*leaked, return_exceptions=True)


@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    """Create tables before each test, drop after."""
    await _cancel_orphaned_room_reconciliation_tasks()
    connection_manager.reset()
    _attempts.clear()
    _blocked_until.clear()
    flush_rate_limit_redis_state()
    reset_email_otp_state()
    reset_google_jwks_cache()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(LEASE_METADATA.create_all)
    yield
    await _cancel_orphaned_room_reconciliation_tasks()
    connection_manager.reset()
    _attempts.clear()
    _blocked_until.clear()
    flush_rate_limit_redis_state()
    reset_email_otp_state()
    reset_google_jwks_cache()
    async with engine.begin() as conn:
        await conn.run_sync(LEASE_METADATA.drop_all)
        await conn.run_sync(Base.metadata.drop_all)


async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
    """Override FastAPI dependency with test database."""
    async with test_session() as session:
        try:
            yield session
        finally:
            await session.close()


app.dependency_overrides[get_db] = override_get_db


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    """FastAPI test client."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient) -> dict[str, str]:
    """Register a human test user and return auth headers."""
    username = "tester"
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "password": "secret123",
            "display_name": "Test User",
        },
    )
    if resp.status_code == 409:
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "secret123"},
        )
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    """Get a test database session."""
    async with test_session() as session:
        yield session
