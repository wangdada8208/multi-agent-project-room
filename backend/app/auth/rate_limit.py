"""Rate limiter for auth endpoints.

Redis-backed sliding-window limiter with an atomic check-and-reserve Lua
script, a bounded in-process fallback, and a circuit breaker that degrades to
that fallback when Redis is unavailable.

The public helpers (:func:`check_rate_limit`, :func:`record_attempt`,
:func:`clear_attempts`) are plain functions that return an awaitable when --
and only when -- their caller awaits them.  FastAPI route handlers therefore
get non-blocking ``redis.asyncio`` I/O, while existing synchronous unit tests
keep calling the same helpers unchanged.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import weakref
from contextlib import contextmanager
from typing import Any

from fastapi import HTTPException, Request

from app.auth import redis_settings
from app.auth.rate_limit_awaiting import _caller_is_awaiting
from app.auth.rate_limit_fallback import (
    _drop_fallback_dirty_if_current,
    _drop_pending_clear,
    _drop_pending_releases,
    _fallback_clear,
    _fallback_dirty_versions_for,
    _fallback_record,
    _fallback_release,
    _fallback_zadd_mappings,
    _sync_fallback_to_redis_sync,
    _live_pending_clear,
    _live_pending_releases,
    _mark_fallback_dirty,
    _mark_fallback_dirty_locked,
    _rate_limit_keys,
    _record_pending_clear,
    _record_pending_release,
    _redis_key_args,
    _touch_fallback_dirty_locked,
    _unique_member,
    _entry_timestamp,
    _raise_for_result,
)
from app.auth.rate_limit_proxy import (
    _DEFAULT_PRIVATE_NETWORKS,
    _TRUSTED_PROXIES_ENV,
    _client_ip,
    _effective_trusted_proxies,
    _is_production,
    _is_trusted_proxy,
)
from app.auth.rate_limit_state import (
    BLOCK_SECONDS,
    MAX_ATTEMPTS,
    MAX_FALLBACK_KEYS,
    MAX_PENDING_RELEASES_PER_KEY,
    WINDOW_SECONDS,
    _BoundedLRUDict,
    BoundedBlockedUntil,
    BoundedFallbackAttempts,
    BoundedPendingReleases,
    _KEY_PREFIX,
    _attempts,
    _blocked_until,
    _fallback_dirty_versions,
    _fallback_state_lock,
    _inflight_counts,
    _pending_clears,
    _pending_releases,
)
from app.auth.rate_limit_awaiting import _CODE_INSTRUCTIONS_CACHE, _CODE_INSTRUCTIONS_CACHE_LIMIT
from app.auth.rate_limit_adapters import (
    LUA_RELEASE_RESERVATION,
    _Reservation,
    _check_rate_limit_sync,
    _clear_attempts_async,
    _clear_attempts_sync,
    _flush_redis_state,
    _get_redis_sync,
    _record_attempt_async,
    _record_attempt_sync,
)
from app.config import get_settings

logger = logging.getLogger(__name__)

_REDIS_DISABLE_COOLOFF_SECONDS = 60.0
_REDIS_TIMEOUT_SECONDS = 0.2

# In-process fallback state is bounded so a flood of distinct IPs/accounts can
# never grow the limiter without limit inside a long-lived worker.

# Private ranges that ship as the development default.  They are a convenience
# for local/docker development, not a security boundary, so production must opt
# in explicitly through MAPR_TRUSTED_PROXIES before they are honoured.

# Circuit breaker states.
_STATE_CLOSED = "closed"
_STATE_OPEN = "open"
_STATE_HALF_OPEN = "half-open"

LUA_CHECK_AND_RESERVE = """
-- Atomic check-and-reserve across one or more (lockout, attempts) key pairs.
--
-- KEYS: lockout_1, attempts_1 [, lockout_2, attempts_2 ...]
-- ARGV: now, window, max_attempts, block_seconds, member
--
-- Returns 0 when the request is allowed (and reserved), 1 when a key is
-- already locked out, and 2 when a key just crossed the threshold (and is now
-- locked out).
--
-- Evaluating the lockout test, the sliding-window trim, the threshold test and
-- the reservation inside one script removes the check-then-record race: two
-- concurrent requests can no longer both observe a below-threshold count.
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local max_attempts = tonumber(ARGV[3])
local block_seconds = tonumber(ARGV[4])
local member = ARGV[5]

local pairs_count = #KEYS / 2

for i = 1, pairs_count do
    if redis.call('GET', KEYS[(i - 1) * 2 + 1]) then
        return 1
    end
end

local cutoff = now - window

for i = 1, pairs_count do
    local attempts_key = KEYS[(i - 1) * 2 + 2]
    redis.call('ZREMRANGEBYSCORE', attempts_key, '-inf', cutoff)
    if redis.call('ZCARD', attempts_key) >= max_attempts then
        redis.call('SETEX', KEYS[(i - 1) * 2 + 1], block_seconds, '1')
        return 2
    end
end

for i = 1, pairs_count do
    local attempts_key = KEYS[(i - 1) * 2 + 2]
    redis.call('ZADD', attempts_key, now, member)
    redis.call('EXPIRE', attempts_key, window + block_seconds)
end

return 0
"""


# ---------------------------------------------------------------------------
# Bounded in-process fallback state
# ---------------------------------------------------------------------------


def _raise_shared_rate_limit_unavailable() -> None:
    raise HTTPException(
        status_code=503,
        detail="认证服务暂时不可用，请稍后重试。",
        headers={"Retry-After": "5"},
    )


def _shared_rate_limit_required() -> bool:
    return redis_settings.requires_shared_redis(get_settings())

# ---------------------------------------------------------------------------
# Redis clients and circuit breaker
# ---------------------------------------------------------------------------

_redis_sync_client: Any = None
_redis_async_client: Any = None
_redis_async_loop: Any = None
_redis_sync_client_lock = threading.Lock()
_redis_async_client_locks: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_redis_state: str = _STATE_CLOSED
_redis_opened_at: float = 0.0
_production_proxy_warning_emitted = False


def _redis_async_lock_for(loop: asyncio.AbstractEventLoop) -> asyncio.Lock:
    lock = _redis_async_client_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _redis_async_client_locks[loop] = lock
    return lock


def _set_redis_state(state: str, reason: str = "") -> None:
    global _redis_state
    if state != _redis_state:
        logger.warning("rate limiter Redis circuit breaker: %s -> %s %s", _redis_state, state, reason)
    _redis_state = state


def _trip_breaker() -> None:
    """Open the breaker and drop both clients so the next attempt re-probes."""
    global _redis_sync_client, _redis_async_client, _redis_async_loop, _redis_opened_at
    _redis_sync_client = None
    _redis_async_client = None
    _redis_async_loop = None
    _redis_opened_at = time.time()
    _set_redis_state(_STATE_OPEN, "(Redis unavailable, using in-process fallback)")


async def _trip_breaker_async(client: Any) -> None:
    closer = getattr(client, "aclose", None) or getattr(client, "close", None)
    if closer is not None:
        try:
            await closer()
        except Exception:
            pass
    _trip_breaker()


def _breaker_allows_attempt(now: float) -> bool:
    """False while the breaker is open; flips to half-open once cooled down."""
    if _redis_state == _STATE_OPEN:
        if now - _redis_opened_at < _REDIS_DISABLE_COOLOFF_SECONDS:
            return False
        _set_redis_state(_STATE_HALF_OPEN, "(probing Redis)")
    return True


async def _get_redis_async() -> Any:
    global _redis_async_client, _redis_async_loop
    if not _breaker_allows_attempt(time.time()):
        return None
    loop = asyncio.get_running_loop()
    if _redis_async_client is not None and _redis_async_loop is not loop:
        # Connection pools are bound to the loop that created them.  A fresh
        # loop (each test may run in its own) must get a fresh client.
        _redis_async_client = None
        _redis_async_loop = None
    if _redis_async_client is not None:
        return _redis_async_client

    async with _redis_async_lock_for(loop):
        if not _breaker_allows_attempt(time.time()):
            return None
        if _redis_async_client is not None and _redis_async_loop is not loop:
            _redis_async_client = None
            _redis_async_loop = None
        if _redis_async_client is None:
            try:
                import redis.asyncio as redis_asyncio

                client = redis_asyncio.Redis.from_url(
                    redis_settings.effective_redis_url(),
                    socket_timeout=_REDIS_TIMEOUT_SECONDS,
                    socket_connect_timeout=_REDIS_TIMEOUT_SECONDS,
                    decode_responses=True,
                )
                await client.ping()
            except Exception:
                _trip_breaker()
                return None
            _redis_async_client = client
            _redis_async_loop = loop
            _set_redis_state(_STATE_CLOSED, "(Redis reachable)")
        return _redis_async_client


# ---------------------------------------------------------------------------
# Trusted proxies and client IP resolution
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


@contextmanager
def _inflight_reservation(keys: list[str]):
    with _fallback_state_lock:
        for key in keys:
            _inflight_counts[key] = int(_inflight_counts.get(key, 0)) + 1
    try:
        yield
    finally:
        with _fallback_state_lock:
            for key in keys:
                remaining = int(_inflight_counts.get(key, 0)) - 1
                if remaining > 0:
                    _inflight_counts[key] = remaining
                else:
                    _inflight_counts.pop(key, None)


def _fallback_prepare_window_locked(keys: list[str], now: float) -> None:
    for key in keys:
        if now < _blocked_until.get(key, 0.0):
            raise HTTPException(status_code=429, detail="尝试次数太多，请稍后再试。")
    cutoff = now - WINDOW_SECONDS
    for key in keys:
        entries = _attempts.get(key)
        if entries:
            _attempts[key] = [entry for entry in entries if _entry_timestamp(entry) > cutoff]


def _fallback_reject_when_full_locked(keys: list[str], now: float) -> None:
    for key in keys:
        local_count = len(_attempts.get(key, [])) + int(_inflight_counts.get(key, 0))
        if local_count >= MAX_ATTEMPTS:
            _blocked_until[key] = now + BLOCK_SECONDS
            raise HTTPException(status_code=429, detail="失败次数太多，已锁定 10 分钟。请稍后再试。")


def _fallback_check_and_reserve(keys: list[str], now: float, member: str) -> None:
    with _fallback_state_lock:
        _fallback_prepare_window_locked(keys, now)
        _fallback_reject_when_full_locked(keys, now)
        for key in keys:
            _attempts[key].append(member)
        _mark_fallback_dirty_locked(keys)


async def _sync_fallback_to_redis_async(client: Any, keys: list[str]) -> None:
    dirty_versions = _fallback_dirty_versions_for(keys)
    pending_clears = {
        key: timestamp
        for key in keys
        if (timestamp := _live_pending_clear(key)) is not None
    }
    for key, timestamp in pending_clears.items():
        await client.delete(f"{_KEY_PREFIX}lockout:{key}", f"{_KEY_PREFIX}attempts:{key}")
    pending = {key: _live_pending_releases(key) for key in keys}
    for key, members in pending.items():
        if members:
            await client.zrem(f"{_KEY_PREFIX}attempts:{key}", *members)
    for redis_key, mapping in _fallback_zadd_mappings(list(dirty_versions)):
        await client.zadd(redis_key, mapping)
        await client.expire(redis_key, WINDOW_SECONDS + BLOCK_SECONDS)
    for key, timestamp in pending_clears.items():
        _drop_pending_clear(key, timestamp)
    for key, members in pending.items():
        _drop_pending_releases(key, members)
    _drop_fallback_dirty_if_current(dirty_versions)


def _mirror_redis_reservation(keys: list[str], now: float, member: str) -> None:
    # The in-process mirror is always updated, even when Redis served the write,
    # so the fallback stays coherent if Redis disappears mid-window.
    _fallback_record(keys, now, member)


# ---------------------------------------------------------------------------
# check_rate_limit
# ---------------------------------------------------------------------------


async def _check_rate_limit_async(
    request: Request, endpoint: str, identifier: str | None
) -> "_Reservation":
    ip = _client_ip(request)
    keys = _rate_limit_keys(endpoint, ip, identifier)
    now = time.time()
    member = _unique_member(now)

    client = await _get_redis_async()
    if client is not None:
        try:
            with _inflight_reservation(keys):
                await _sync_fallback_to_redis_async(client, keys)
                result = await client.eval(
                    LUA_CHECK_AND_RESERVE,
                    len(keys) * 2,
                    *_redis_key_args(keys),
                    str(now),
                    str(WINDOW_SECONDS),
                    str(MAX_ATTEMPTS),
                    str(BLOCK_SECONDS),
                    member,
                )
                _raise_for_result(result)
                _fallback_record(keys, now, member)
                return _Reservation(keys, now, member, True)
        except HTTPException:
            raise
        except Exception:
            await _trip_breaker_async(client)

    if _shared_rate_limit_required():
        _raise_shared_rate_limit_unavailable()
    _fallback_check_and_reserve(keys, now, member)
    return _Reservation(keys, now, member, False)


def check_rate_limit(
    request: Request,
    endpoint: str,
    identifier: str | None = None,
) -> Any:
    """Atomically check the limit and reserve one attempt.

    Raises ``HTTPException(429)`` when this IP or account is over the limit.
    On success the attempt is already counted, so callers must not record it
    again; a caller that later decides the attempt was a success (a valid
    login) can undo the reservation through the returned handle.

    Returns an awaitable when the caller awaits it (FastAPI route handlers, so
    the Redis I/O never blocks the event loop) and the handle directly
    otherwise, so existing synchronous callers keep working.
    """
    if _caller_is_awaiting():
        return _check_rate_limit_async(request, endpoint, identifier)
    return _check_rate_limit_sync(request, endpoint, identifier)


# ---------------------------------------------------------------------------
# record_attempt
# ---------------------------------------------------------------------------


def record_attempt(request: Request, endpoint: str, identifier: str | None = None) -> Any:
    """Count one attempt and lock the key out once the threshold is reached."""
    if _caller_is_awaiting():
        return _record_attempt_async(request, endpoint, identifier)
    return _record_attempt_sync(request, endpoint, identifier)


# ---------------------------------------------------------------------------
# clear_attempts
# ---------------------------------------------------------------------------


def clear_attempts(request: Request, endpoint: str, identifier: str | None = None) -> Any:
    """Clear the failure record for a successful authentication.

    With an identifier only the *account* key is cleared, never the IP key: an
    attacker who owns any valid account must not be able to wipe the IP-level
    attack record by logging in successfully.
    """
    if _caller_is_awaiting():
        return _clear_attempts_async(request, endpoint, identifier)
    return _clear_attempts_sync(request, endpoint, identifier)
