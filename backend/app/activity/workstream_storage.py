"""Redis circuit breaker and bounded in-process mirror for workstreams."""
from __future__ import annotations

import logging
import time
from collections import OrderedDict
from typing import Any

from app.activity.workstream_models import WorkstreamMetadataRecord
from app.auth import redis_settings
from app.helper import work_state as work_state_store

logger = logging.getLogger("app.activity.workstream")

WORKSTREAM_TTL_SECONDS = work_state_store.WORK_STATE_TTL_SECONDS
_WORKSTREAM_TTL_NS = WORKSTREAM_TTL_SECONDS * 1_000_000_000
_KEY_PREFIX = "parlor:seat:workstream:"
_MAX_FALLBACK_KEYS = 10000
_REDIS_DISABLE_COOLOFF_SECONDS = 60.0
_REDIS_TIMEOUT_SECONDS = 0.2
_STATE_CLOSED = "closed"
_STATE_OPEN = "open"
_STATE_HALF_OPEN = "half-open"

_WRITE_IF_NEWER_LUA = """
local function numstr_lt(left, right)
  if #left == #right then
    return left < right
  end
  return #left < #right
end

local current = redis.call('GET', KEYS[1])
if current then
  local remote_updated_at = string.match(current, '"updated_at":(%d+)')
  local remote_epoch = string.match(current, '"epoch":(%d+)')
  local remote_seq = string.match(current, '"seq":(%d+)')
  local remote_fingerprint = string.match(current, '"fingerprint":"([0-9a-f]+)"')
  local candidate_updated_at = ARGV[1]
  local candidate_epoch = ARGV[4]
  local candidate_seq = ARGV[5]
  local candidate_fingerprint = ARGV[6]
  if candidate_epoch ~= '' and candidate_seq ~= '' and remote_epoch and remote_seq then
    if numstr_lt(candidate_epoch, remote_epoch) then
      return 0
    end
    if candidate_epoch == remote_epoch then
      if numstr_lt(candidate_seq, remote_seq) then
        return 0
      end
      if candidate_seq == remote_seq then
        if remote_fingerprint == candidate_fingerprint then
          return 2
        end
        return 0
      end
    end
  elseif remote_updated_at then
    if numstr_lt(candidate_updated_at, remote_updated_at) then
      return 0
    end
  end
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', tonumber(ARGV[3]))
return 1
"""

class _BoundedMirror(OrderedDict[str, WorkstreamMetadataRecord]):
    def __setitem__(self, key: str, value: WorkstreamMetadataRecord) -> None:
        super().__setitem__(key, value)
        self.move_to_end(key)
        while len(self) > _MAX_FALLBACK_KEYS:
            self.popitem(last=False)

    def __getitem__(self, key: str) -> WorkstreamMetadataRecord:
        value = super().__getitem__(key)
        self.move_to_end(key)
        return value


_fallback: _BoundedMirror = _BoundedMirror()
_redis_async_client: Any = None
_redis_async_loop: Any = None
_redis_state: str = _STATE_CLOSED
_redis_opened_at = 0.0

def _set_redis_state(state: str, reason: str = "") -> None:
    global _redis_state
    if state != _redis_state:
        logger.warning("workstream Redis circuit breaker: %s -> %s %s", _redis_state, state, reason)
    _redis_state = state


def _trip_breaker() -> None:
    global _redis_async_client, _redis_async_loop, _redis_opened_at
    _redis_async_client = None
    _redis_async_loop = None
    _redis_opened_at = time.time()
    _set_redis_state(_STATE_OPEN, "(Redis unavailable, using in-process mirror)")


async def _trip_breaker_async(client: Any) -> None:
    closer = getattr(client, "aclose", None) or getattr(client, "close", None)
    if closer is not None:
        try:
            await closer()
        except Exception:
            pass
    _trip_breaker()


def _breaker_allows_attempt(now: float) -> bool:
    if _redis_state == _STATE_OPEN:
        if now - _redis_opened_at < _REDIS_DISABLE_COOLOFF_SECONDS:
            return False
        _set_redis_state(_STATE_HALF_OPEN, "(probing Redis)")
    return True


async def open_redis_async() -> Any:
    global _redis_async_client, _redis_async_loop
    if not _breaker_allows_attempt(time.time()):
        return None
    loop = __import__("asyncio").get_running_loop()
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


def reset_redis_circuit() -> None:
    global _redis_async_client, _redis_async_loop, _redis_opened_at, _redis_state
    _redis_async_client = None
    _redis_async_loop = None
    _redis_opened_at = 0.0
    _redis_state = _STATE_CLOSED
