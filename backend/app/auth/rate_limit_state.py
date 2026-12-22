"""Owned in-process fallback state for the auth rate limiter."""
from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any

MAX_FALLBACK_KEYS = 10000
MAX_PENDING_RELEASES_PER_KEY = 256
_KEY_PREFIX = "mapr:ratelimit:"
MAX_ATTEMPTS = 5
WINDOW_SECONDS = 300
BLOCK_SECONDS = 600

class _BoundedLRUDict(OrderedDict):
    """Insertion-ordered mapping that evicts the least recently used key."""

    def __init__(self, max_keys: int = MAX_FALLBACK_KEYS) -> None:
        super().__init__()
        if isinstance(max_keys, bool) or not isinstance(max_keys, int):
            raise ValueError("max_keys must be an integer")
        self._max_keys = max(1, max_keys)

    def __setitem__(self, key: Any, value: Any) -> None:
        super().__setitem__(key, value)
        self.move_to_end(key)
        self._evict()

    def __getitem__(self, key: Any) -> Any:
        value = super().__getitem__(key)
        self.move_to_end(key)
        return value

    def get(self, key: Any, default: Any = None) -> Any:
        if key in self:
            return self[key]
        return default

    def setdefault(self, key: Any, default: Any = None) -> Any:
        if key in self:
            return self[key]
        self[key] = default
        return default

    def _evict(self) -> None:
        while len(self) > self._max_keys:
            self.popitem(last=False)

    def clear(self) -> None:
        super().clear()


class BoundedFallbackAttempts(_BoundedLRUDict):
    """Sliding-window timestamps per key, bounded by ``MAX_FALLBACK_KEYS``."""

    def __missing__(self, key: Any) -> list[float]:
        value: list[float] = []
        self[key] = value
        return value


class BoundedBlockedUntil(_BoundedLRUDict):
    """Lockout deadline per key, bounded by ``MAX_FALLBACK_KEYS``."""


class BoundedPendingReleases(_BoundedLRUDict):
    """Reservation-release tombstones per key, bounded like the fallback."""

    def __missing__(self, key: Any) -> list[str]:
        value: list[str] = []
        self[key] = value
        return value


_attempts: BoundedFallbackAttempts = BoundedFallbackAttempts()
_blocked_until: BoundedBlockedUntil = BoundedBlockedUntil()
_pending_releases: BoundedPendingReleases = BoundedPendingReleases()
_pending_clears: _BoundedLRUDict = _BoundedLRUDict()
_inflight_counts: _BoundedLRUDict = _BoundedLRUDict()
_fallback_dirty_versions: _BoundedLRUDict = _BoundedLRUDict()
_fallback_state_lock = threading.RLock()
