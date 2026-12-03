"""Compatibility adapters and reservation release for the auth rate limiter.

The canonical module owns breaker state and admission-critical fallback logic.
These adapters resolve that module at call time so existing tests and callers
can keep monkeypatching the historical public seams.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from app.auth import redis_settings
from app.auth.rate_limit_state import (
    BLOCK_SECONDS,
    MAX_ATTEMPTS,
    WINDOW_SECONDS,
    _KEY_PREFIX,
)

LUA_RELEASE_RESERVATION = """
-- Remove one previously reserved attempt from every given attempts key.
local member = ARGV[1]
for i = 1, #KEYS do
    redis.call('ZREM', KEYS[i], member)
end
return 0
"""

def _canonical():
    from app.auth import rate_limit

    return rate_limit


def _flush_redis_state() -> None:
    """Drop test-scoped Redis-backed limiter keys."""
    rl = _canonical()
    client = rl._get_redis_sync()
    if client is None:
        return
    try:
        if not redis_settings.can_reset_redis():
            return
        keys = []
        for key in client.scan_iter(match=f"{_KEY_PREFIX}*", count=500):
            k_str = key.decode("utf-8", "replace") if isinstance(key, bytes) else str(key)
            if k_str.startswith(_KEY_PREFIX):
                keys.append(key)
        if keys:
            client.delete(*keys)
    except Exception:
        rl._trip_breaker()


def _get_redis_sync() -> Any:
    rl = _canonical()
    if not rl._breaker_allows_attempt(rl.time.time()):
        return None
    if rl._redis_sync_client is not None:
        return rl._redis_sync_client
    with rl._redis_sync_client_lock:
        if not rl._breaker_allows_attempt(rl.time.time()):
            return None
        if rl._redis_sync_client is None:
            try:
                import redis

                client = redis.Redis.from_url(
                    redis_settings.effective_redis_url(),
                    socket_timeout=rl._REDIS_TIMEOUT_SECONDS,
                    socket_connect_timeout=rl._REDIS_TIMEOUT_SECONDS,
                    decode_responses=True,
                )
                client.ping()
            except Exception:
                rl._trip_breaker()
                return None
            rl._redis_sync_client = client
            rl._set_redis_state(rl._STATE_CLOSED, "(Redis reachable)")
        return rl._redis_sync_client


class _Reservation:
    """Handle for the attempt reserved by :func:`check_rate_limit`."""

    __slots__ = ("keys", "now", "member", "in_redis")

    def __init__(self, keys: list[str], now: float, member: str, in_redis: bool) -> None:
        self.keys = keys
        self.now = now
        self.member = member
        self.in_redis = in_redis

    def _redis_attempts_keys(self) -> list[str]:
        return [f"{_KEY_PREFIX}attempts:{key}" for key in self.keys]

    async def release(self) -> None:
        rl = _canonical()
        redis_release_lost = False
        if self.in_redis:
            client = await rl._get_redis_async()
            if client is None:
                redis_release_lost = True
            else:
                try:
                    await client.eval(
                        LUA_RELEASE_RESERVATION,
                        len(self.keys),
                        *self._redis_attempts_keys(),
                        self.member,
                    )
                except Exception:
                    redis_release_lost = True
                    await rl._trip_breaker_async(client)
        rl._fallback_release(self.keys, self.member)
        if redis_release_lost:
            rl._record_pending_release(self.keys, self.member)


def _check_rate_limit_sync(request: Request, endpoint: str, identifier: str | None) -> _Reservation:
    rl = _canonical()
    ip = rl._client_ip(request)
    keys = rl._rate_limit_keys(endpoint, ip, identifier)
    now = rl.time.time()
    member = rl._unique_member(now)

    client = rl._get_redis_sync()
    if client is not None:
        try:
            with rl._inflight_reservation(keys):
                rl._sync_fallback_to_redis_sync(client, keys)
                result = client.eval(
                    rl.LUA_CHECK_AND_RESERVE,
                    len(keys) * 2,
                    *rl._redis_key_args(keys),
                    str(now),
                    str(WINDOW_SECONDS),
                    str(MAX_ATTEMPTS),
                    str(BLOCK_SECONDS),
                    member,
                )
                rl._raise_for_result(result)
                rl._fallback_record(keys, now, member)
                return _Reservation(keys, now, member, True)
        except HTTPException:
            raise
        except Exception:
            rl._trip_breaker()

    if rl._shared_rate_limit_required():
        rl._raise_shared_rate_limit_unavailable()
    rl._fallback_check_and_reserve(keys, now, member)
    return _Reservation(keys, now, member, False)


async def _record_attempt_async(request: Request, endpoint: str, identifier: str | None) -> None:
    rl = _canonical()
    ip = rl._client_ip(request)
    keys = rl._rate_limit_keys(endpoint, ip, identifier)
    now = rl.time.time()
    member = rl._unique_member(now)

    client = await rl._get_redis_async()
    if client is not None:
        try:
            with rl._inflight_reservation(keys):
                await rl._sync_fallback_to_redis_async(client, keys)
                await client.eval(
                    rl.LUA_CHECK_AND_RESERVE,
                    len(keys) * 2,
                    *rl._redis_key_args(keys),
                    str(now),
                    str(WINDOW_SECONDS),
                    str(MAX_ATTEMPTS),
                    str(BLOCK_SECONDS),
                    member,
                )
                rl._mirror_redis_reservation(keys, now, member)
                return
        except Exception:
            await rl._trip_breaker_async(client)

    if rl._shared_rate_limit_required():
        rl._raise_shared_rate_limit_unavailable()
    rl._fallback_record(keys, now, member)
    rl._mark_fallback_dirty(keys)


def _record_attempt_sync(request: Request, endpoint: str, identifier: str | None) -> None:
    rl = _canonical()
    ip = rl._client_ip(request)
    keys = rl._rate_limit_keys(endpoint, ip, identifier)
    now = rl.time.time()
    member = rl._unique_member(now)

    client = rl._get_redis_sync()
    if client is not None:
        try:
            with rl._inflight_reservation(keys):
                rl._sync_fallback_to_redis_sync(client, keys)
                client.eval(
                    rl.LUA_CHECK_AND_RESERVE,
                    len(keys) * 2,
                    *rl._redis_key_args(keys),
                    str(now),
                    str(WINDOW_SECONDS),
                    str(MAX_ATTEMPTS),
                    str(BLOCK_SECONDS),
                    member,
                )
                rl._mirror_redis_reservation(keys, now, member)
                return
        except Exception:
            rl._trip_breaker()

    if rl._shared_rate_limit_required():
        rl._raise_shared_rate_limit_unavailable()
    rl._fallback_record(keys, now, member)
    rl._mark_fallback_dirty(keys)


async def _clear_attempts_async(request: Request, endpoint: str, identifier: str | None) -> None:
    rl = _canonical()
    if identifier:
        keys = [f"{endpoint}:acc:{identifier.strip().casefold()}"]
    else:
        keys = [f"{endpoint}:ip:{rl._client_ip(request)}"]

    redis_clear_lost = False
    client = await rl._get_redis_async()
    if client is None:
        redis_clear_lost = True
    else:
        try:
            for key in keys:
                await client.delete(f"{_KEY_PREFIX}lockout:{key}", f"{_KEY_PREFIX}attempts:{key}")
        except Exception:
            redis_clear_lost = True
            await rl._trip_breaker_async(client)

    rl._fallback_clear(keys)
    if redis_clear_lost:
        rl._record_pending_clear(keys)


def _clear_attempts_sync(request: Request, endpoint: str, identifier: str | None) -> None:
    rl = _canonical()
    if identifier:
        keys = [f"{endpoint}:acc:{identifier.strip().casefold()}"]
    else:
        keys = [f"{endpoint}:ip:{rl._client_ip(request)}"]

    redis_clear_lost = False
    client = rl._get_redis_sync()
    if client is None:
        redis_clear_lost = True
    else:
        try:
            for key in keys:
                client.delete(f"{_KEY_PREFIX}lockout:{key}", f"{_KEY_PREFIX}attempts:{key}")
        except Exception:
            redis_clear_lost = True
            rl._trip_breaker()

    rl._fallback_clear(keys)
    if redis_clear_lost:
        rl._record_pending_clear(keys)
