"""In-process fallback accounting and Redis writeback helpers."""
from __future__ import annotations

import math
import uuid
from typing import Any

from fastapi import HTTPException


def _clock():
    from app.auth import rate_limit as canonical

    return canonical.time

from app.auth.rate_limit_state import (
    BLOCK_SECONDS,
    MAX_PENDING_RELEASES_PER_KEY,
    WINDOW_SECONDS,
    _KEY_PREFIX,
    _attempts,
    _blocked_until,
    _fallback_dirty_versions,
    _fallback_state_lock,
    _pending_clears,
    _pending_releases,
)


def _rate_limit_keys(endpoint: str, ip: str, identifier: str | None) -> list[str]:
    keys = [f"{endpoint}:ip:{ip}"]
    if isinstance(identifier, str) and identifier.strip():
        keys.append(f"{endpoint}:acc:{identifier.strip().casefold()}")
    return keys


def _redis_key_args(keys: list[str]) -> list[str]:
    """Flatten keys into the (lockout, attempts) pairs the Lua script expects."""
    args: list[str] = []
    for key in keys:
        args.append(f"{_KEY_PREFIX}lockout:{key}")
        args.append(f"{_KEY_PREFIX}attempts:{key}")
    return args


def _unique_member(now: float) -> str:
    """Build a ZSET member that stays unique under identical timestamps.

    Two requests can land in the same ``_clock().time()`` tick, and identical
    members would overwrite each other in the sorted set -- silently
    undercounting the window.  Monotonic nanoseconds plus random entropy keep
    every reservation distinct.
    """
    return f"{now}:{_clock().monotonic_ns()}:{uuid.uuid4().hex[:12]}"


def _raise_for_result(result: Any) -> None:
    if type(result) is not int:
        raise ValueError("Unexpected rate-limit admission result")
    if result == 0:
        return
    if result == 1:
        raise HTTPException(status_code=429, detail="尝试次数太多，请稍后再试。")
    if result == 2:
        raise HTTPException(status_code=429, detail="失败次数太多，已锁定 10 分钟。请稍后再试。")
    raise ValueError("Unexpected rate-limit admission result")


def _entry_timestamp(entry: object) -> float:
    if isinstance(entry, bool):
        return 0.0
    if isinstance(entry, (int, float)):
        value = float(entry)
        if value < 0.0:
            return 0.0
        return value if math.isfinite(value) else 0.0
    if isinstance(entry, str) and len(entry.split(":", 1)[0]) > 64:
        return 0.0
    if not isinstance(entry, str) and len(str(entry).split(":", 1)[0]) > 64:
        return 0.0
    try:
        value = float(str(entry).split(":", 1)[0])
        if value < 0.0:
            return 0.0
        return value if math.isfinite(value) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _mark_fallback_dirty_locked(keys: list[str]) -> None:
    version = _clock().monotonic_ns()
    for key in keys:
        _fallback_dirty_versions[key] = version


def _touch_fallback_dirty_locked(keys: list[str]) -> None:
    if any(key in _fallback_dirty_versions for key in keys):
        _mark_fallback_dirty_locked(keys)


def _fallback_dirty_versions_for(keys: list[str]) -> dict[str, int]:
    with _fallback_state_lock:
        return {
            key: version
            for key in keys
            if (version := _fallback_dirty_versions.get(key)) is not None
        }


def _drop_fallback_dirty_if_current(versions: dict[str, int]) -> None:
    with _fallback_state_lock:
        for key, version in versions.items():
            if _fallback_dirty_versions.get(key) == version:
                _fallback_dirty_versions.pop(key, None)

def _fallback_record(keys: list[str], now: float, member: str | None = None) -> None:
    member = member or _unique_member(now)
    with _fallback_state_lock:
        for key in keys:
            _attempts[key].append(member)


def _fallback_release(keys: list[str], member: str) -> None:
    """Drop one exact reservation for each key."""
    if not isinstance(member, str) or not member:
        return
    with _fallback_state_lock:
        for key in keys:
            entries = _attempts.get(key)
            if not entries:
                continue
            for index in range(len(entries) - 1, -1, -1):
                if entries[index] == member:
                    del entries[index]
                    break
            if not entries:
                _attempts.pop(key, None)
        _touch_fallback_dirty_locked(keys)


def _fallback_zadd_mappings(keys: list[str]) -> list[tuple[str, dict[str, float]]]:
    mappings = []
    with _fallback_state_lock:
        for key in keys:
            entries = list(_attempts.get(key, []))
            mapping = {str(entry): _entry_timestamp(entry) for entry in entries}
            if mapping:
                mappings.append((f"{_KEY_PREFIX}attempts:{key}", mapping))
    return mappings


def _record_pending_release(keys: list[str], member: str) -> None:
    if not isinstance(member, str) or not member:
        return
    now = _clock().time()
    cutoff = now - (WINDOW_SECONDS + BLOCK_SECONDS)
    with _fallback_state_lock:
        for key in keys:
            entries = [entry for entry in _pending_releases[key] if _entry_timestamp(entry) > cutoff]
            if member not in entries:
                entries.append(member)
            _pending_releases[key] = entries[-MAX_PENDING_RELEASES_PER_KEY:]


def _live_pending_releases(key: str) -> list[str]:
    with _fallback_state_lock:
        entries = _pending_releases.get(key)
        if not entries:
            return []
        cutoff = _clock().time() - (WINDOW_SECONDS + BLOCK_SECONDS)
        live = [entry for entry in entries if _entry_timestamp(entry) > cutoff]
        if live:
            _pending_releases[key] = live
        else:
            _pending_releases.pop(key, None)
        return list(live)


def _drop_pending_releases(key: str, members: list[str]) -> None:
    if not members:
        return
    with _fallback_state_lock:
        released = set(members)
        entries = [entry for entry in _pending_releases.get(key, []) if entry not in released]
        if entries:
            _pending_releases[key] = entries
        else:
            _pending_releases.pop(key, None)


def _record_pending_clear(keys: list[str]) -> None:
    now = _clock().time()
    with _fallback_state_lock:
        for key in keys:
            _pending_clears[key] = now


def _live_pending_clear(key: str) -> float | None:
    with _fallback_state_lock:
        timestamp = _pending_clears.get(key)
        if timestamp is None:
            return None
        if timestamp + WINDOW_SECONDS + BLOCK_SECONDS <= _clock().time():
            _pending_clears.pop(key, None)
            return None
        return float(timestamp)


def _drop_pending_clear(key: str, timestamp: float) -> None:
    with _fallback_state_lock:
        if _pending_clears.get(key) == timestamp:
            _pending_clears.pop(key, None)


def _sync_fallback_to_redis_sync(client: Any, keys: list[str]) -> None:
    dirty_versions = _fallback_dirty_versions_for(keys)
    pending_clears = {
        key: timestamp
        for key in keys
        if (timestamp := _live_pending_clear(key)) is not None
    }
    for key, timestamp in pending_clears.items():
        client.delete(f"{_KEY_PREFIX}lockout:{key}", f"{_KEY_PREFIX}attempts:{key}")
    pending = {key: _live_pending_releases(key) for key in keys}
    for key, members in pending.items():
        if members:
            client.zrem(f"{_KEY_PREFIX}attempts:{key}", *members)
    for redis_key, mapping in _fallback_zadd_mappings(list(dirty_versions)):
        client.zadd(redis_key, mapping)
        client.expire(redis_key, WINDOW_SECONDS + BLOCK_SECONDS)
    for key, timestamp in pending_clears.items():
        _drop_pending_clear(key, timestamp)
    for key, members in pending.items():
        _drop_pending_releases(key, members)
    _drop_fallback_dirty_if_current(dirty_versions)


def _fallback_clear(keys: list[str]) -> None:
    with _fallback_state_lock:
        for key in keys:
            _attempts.pop(key, None)
            _blocked_until.pop(key, None)
            _pending_releases.pop(key, None)
        _touch_fallback_dirty_locked(keys)
