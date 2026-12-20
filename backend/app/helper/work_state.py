"""Ephemeral seat work-state storage.

The Hub stores only a four-state enum and its update timestamp.  Redis is the
shared store; every write is also mirrored in a bounded in-process map so a
Redis outage degrades to local memory instead of turning reads into 500s.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
import time
import weakref
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.auth import redis_settings

logger = logging.getLogger(__name__)

WorkState = Literal["idle", "working", "blocked", "needs_review"]
WORK_STATE_TTL_SECONDS = 900
_WORK_STATE_TTL_NS = WORK_STATE_TTL_SECONDS * 1_000_000_000
_KEY_PREFIX = "parlor:seat:work_state:"
_MAX_FALLBACK_KEYS = 10000
_REDIS_DISABLE_COOLOFF_SECONDS = 60.0
_REDIS_TIMEOUT_SECONDS = 0.2
# Ordering values cross JavaScript/TypeScript clients; keep them inside the
# exactly representable positive integer range instead of accepting unbounded ints.
MAX_ORDERING_INTEGER = 2**53 - 1
_MAX_TIMESTAMP_NS = 2**63 - 1
_STATE_CLOSED = "closed"
_STATE_OPEN = "open"
_STATE_HALF_OPEN = "half-open"

# Compare integer strings lexicographically only after comparing length:
# time_ns exceeds Lua's exact integer range, while epoch/seq have no fixed width.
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
  local candidate_updated_at = ARGV[1]
  local candidate_epoch = ARGV[4]
  local candidate_seq = ARGV[5]
  if candidate_epoch ~= '' and candidate_seq ~= '' and remote_epoch and remote_seq then
    if numstr_lt(candidate_epoch, remote_epoch) then
      return 0
    end
    if candidate_epoch == remote_epoch and not numstr_lt(remote_seq, candidate_seq) then
      return 0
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


@dataclass(frozen=True)
class WorkStateOrdering:
    """Client-supplied monotone ordering for one reporter epoch and seat lane."""

    epoch: int
    seq: int

    def __post_init__(self) -> None:
        if type(self.epoch) is not int or self.epoch <= 0 or self.epoch > MAX_ORDERING_INTEGER:
            raise ValueError("invalid epoch")
        if type(self.seq) is not int or self.seq <= 0 or self.seq > MAX_ORDERING_INTEGER:
            raise ValueError("invalid seq")


class WorkStateUpdate(BaseModel):
    """Write payload. extra='forbid' is part of the zero-plaintext contract."""

    model_config = ConfigDict(extra="forbid")

    work_state: WorkState
    epoch: int | None = None
    seq: int | None = None

    @field_validator("epoch", "seq", mode="before")
    @classmethod
    def _positive_integer(cls, value: object) -> object:
        if type(value) is not int or value <= 0 or value > MAX_ORDERING_INTEGER:
            raise ValueError("invalid ordering integer")
        return value

    @model_validator(mode="after")
    def _ordering_is_paired(self) -> "WorkStateUpdate":
        if (self.epoch is None) != (self.seq is None):
            raise ValueError("epoch and seq must be supplied together")
        return self

    @property
    def ordering(self) -> WorkStateOrdering | None:
        if self.epoch is None or self.seq is None:
            return None
        return WorkStateOrdering(epoch=self.epoch, seq=self.seq)


class SeatWorkStateView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seat_id: str
    work_state: WorkState
    updated_at: str | None


class WorkStateSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    working: int = Field(ge=0)
    blocked: int = Field(ge=0)
    needs_review: int = Field(ge=0)


@dataclass(frozen=True)
class SeatWorkStateRecord:
    work_state: WorkState
    updated_at: int | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "work_state", _validate_work_state(self.work_state))
        if self.work_state == "idle":
            if self.updated_at is not None:
                raise ValueError("idle records do not carry updated_at")
        elif type(self.updated_at) is not int or self.updated_at <= 0:
            raise ValueError("invalid updated_at")


@dataclass(frozen=True)
class _StoredRecord:
    work_state: WorkState
    updated_at: int
    ordering: WorkStateOrdering | None = None
    # dirty means this process has not confirmed the write in Redis.  Clean
    # mirror entries are only an outage cache; they must never be written back
    # over Redis' authoritative absence after another process clears a state.
    dirty: bool = False


class _BoundedMirror(OrderedDict[str, _StoredRecord]):
    """Insertion-ordered mirror bounded like the auth rate-limit fallback."""

    def __setitem__(self, key: str, value: _StoredRecord) -> None:
        super().__setitem__(key, value)
        self.move_to_end(key)
        while len(self) > _MAX_FALLBACK_KEYS:
            self.popitem(last=False)

    def __getitem__(self, key: str) -> _StoredRecord:
        value = super().__getitem__(key)
        self.move_to_end(key)
        return value


_fallback: _BoundedMirror = _BoundedMirror()
_write_ordering_context: ContextVar[WorkStateOrdering | None] = ContextVar(
    "seat_work_state_write_ordering",
    default=None,
)
_redis_async_client: Any = None
_redis_async_loop: Any = None
_redis_async_client_locks: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_redis_async_clients: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_redis_async_registry_lock = threading.Lock()
_redis_state: str = _STATE_CLOSED
_redis_opened_at = 0.0


def _redis_async_lock_for(loop: asyncio.AbstractEventLoop) -> asyncio.Lock:
    with _redis_async_registry_lock:
        lock = _redis_async_client_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            _redis_async_client_locks[loop] = lock
        return lock


def _redis_async_client_for(loop: asyncio.AbstractEventLoop) -> Any:
    with _redis_async_registry_lock:
        return _redis_async_clients.get(loop)


def _remember_redis_async_client(loop: asyncio.AbstractEventLoop, client: Any) -> None:
    global _redis_async_client, _redis_async_loop
    with _redis_async_registry_lock:
        _redis_async_clients[loop] = client
    _redis_async_client = client
    _redis_async_loop = loop


def _clear_redis_async_clients() -> None:
    with _redis_async_registry_lock:
        _redis_async_clients.clear()


@contextmanager
def use_work_state_ordering(ordering: WorkStateOrdering | None):
    """Carry boundary-validated ordering through the unmodified authorization layer."""
    token = _write_ordering_context.set(ordering)
    try:
        yield
    finally:
        _write_ordering_context.reset(token)


def _validate_work_state(work_state: str) -> WorkState:
    if work_state not in ("idle", "working", "blocked", "needs_review"):
        raise ValueError("invalid work_state")
    return cast(WorkState, work_state)


def _key(room_id: str, seat_id: str) -> str:
    for part in (room_id, seat_id):
        if not isinstance(part, str) or not part or any(
            ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in part
        ):
            raise ValueError("invalid work_state key segment")
    return f"{_KEY_PREFIX}{room_id}:{seat_id}"


def _now_ns() -> int:
    return time.time_ns()


def _serialize(record: _StoredRecord) -> str:
    data: dict[str, int | str] = {"work_state": record.work_state, "updated_at": record.updated_at}
    if record.ordering is not None:
        data["epoch"] = record.ordering.epoch
        data["seq"] = record.ordering.seq
    return json.dumps(data, separators=(",", ":"))


def _parse_stored(raw: object) -> _StoredRecord | None:
    """Parse only the exact legacy or ordered stored shapes; anything else is ignored."""
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        if not isinstance(raw, str):
            return None
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None
        keys = set(data)
        if keys not in ({"work_state", "updated_at"}, {"work_state", "updated_at", "epoch", "seq"}):
            return None
        state = _validate_work_state(data["work_state"])
        updated_at = data["updated_at"]
        if type(updated_at) is not int or not 0 < updated_at <= _MAX_TIMESTAMP_NS:
            return None
        ordering = None
        if "epoch" in data:
            ordering = WorkStateOrdering(epoch=data["epoch"], seq=data["seq"])
        return _StoredRecord(state, updated_at, ordering=ordering)
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _is_live(record: _StoredRecord, now_ns: int) -> bool:
    if type(now_ns) is not int or now_ns <= 0:
        return False
    return record.updated_at + _WORK_STATE_TTL_NS >= now_ns


def _write_accepted(candidate: _StoredRecord, current: _StoredRecord) -> bool:
    """Return whether candidate may replace current under the ordering contract."""
    if candidate.ordering is not None and current.ordering is not None:
        if candidate.ordering.epoch != current.ordering.epoch:
            return candidate.ordering.epoch > current.ordering.epoch
        return candidate.ordering.seq > current.ordering.seq
    return candidate.updated_at >= current.updated_at


def _record_is_newer(candidate: _StoredRecord, current: _StoredRecord) -> bool:
    if candidate.ordering is not None and current.ordering is not None:
        candidate_key = (candidate.ordering.epoch, candidate.ordering.seq)
        current_key = (current.ordering.epoch, current.ordering.seq)
        return candidate_key > current_key
    return candidate.updated_at > current.updated_at


def _mirror_live(key: str, now_ns: int) -> _StoredRecord | None:
    record = _fallback.get(key)
    if record is None:
        return None
    if not _is_live(record, now_ns):
        _fallback.pop(key, None)
        return None
    return record


def _remaining_ttl_seconds(record: _StoredRecord, now_ns: int) -> int:
    remaining_ns = record.updated_at + _WORK_STATE_TTL_NS - now_ns
    return min(WORK_STATE_TTL_SECONDS, max(1, math.ceil(remaining_ns / 1_000_000_000)))


def _set_redis_state(state: str, reason: str = "") -> None:
    global _redis_state
    if state != _redis_state:
        logger.warning("seat work-state Redis circuit breaker: %s -> %s %s", _redis_state, state, reason)
    _redis_state = state


def _trip_breaker() -> None:
    global _redis_async_client, _redis_async_loop, _redis_opened_at
    _redis_async_client = None
    _redis_async_loop = None
    _clear_redis_async_clients()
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
    if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
        return False
    if _redis_state == _STATE_OPEN:
        if now - _redis_opened_at < _REDIS_DISABLE_COOLOFF_SECONDS:
            return False
        _set_redis_state(_STATE_HALF_OPEN, "(probing Redis)")
    return True


async def _get_redis_async() -> Any:
    if not _breaker_allows_attempt(time.time()):
        return None
    loop = asyncio.get_running_loop()
    if _redis_async_client is None:
        _clear_redis_async_clients()
    client = _redis_async_client_for(loop)
    if client is not None:
        return client

    async with _redis_async_lock_for(loop):
        if not _breaker_allows_attempt(time.time()):
            return None
        if _redis_async_client is None:
            _clear_redis_async_clients()
        client = _redis_async_client_for(loop)
        if client is None:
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
            _remember_redis_async_client(loop, client)
        _set_redis_state(_STATE_CLOSED, "(Redis reachable)")
        return client


_REMOTE_NOT_PROVIDED = object()


async def _write_entry_to_redis(
    client: Any,
    key: str,
    record: _StoredRecord,
    now_ns: int,
    remote_hint: object = _REMOTE_NOT_PROVIDED,
) -> bool:
    serialized = _serialize(record)
    ttl = _remaining_ttl_seconds(record, now_ns)
    eval_script = getattr(client, "eval", None)
    if callable(eval_script):
        ordering = record.ordering
        result = await eval_script(
            _WRITE_IF_NEWER_LUA,
            1,
            key,
            str(record.updated_at),
            serialized,
            ttl,
            str(ordering.epoch) if ordering is not None else "",
            str(ordering.seq) if ordering is not None else "",
        )
        return bool(result)

    if remote_hint is _REMOTE_NOT_PROVIDED:
        remote = _parse_stored(await client.get(key))
    else:
        remote = remote_hint
    if remote is not None and _is_live(remote, now_ns) and not _write_accepted(record, remote):
        return False
    await client.set(key, serialized, ex=ttl)
    return True


async def _sync_mirrored_keys(client: Any, keys: list[str], now_ns: int) -> None:
    """Best-effort writeback of unconfirmed states while Redis was unavailable.

    Only dirty mirror entries are written back.  Clean entries are an outage
    cache only: when Redis is reachable, Redis' presence or absence is
    authoritative, so a clean entry can never resurrect a state another
    process has already cleared.
    """
    for key in keys:
        mirrored = _mirror_live(key, now_ns)
        if mirrored is None or not mirrored.dirty:
            continue
        remote = _parse_stored(await client.get(key))
        current = _mirror_live(key, now_ns)
        if current != mirrored:
            continue
        if remote is not None and _is_live(remote, now_ns) and not _write_accepted(mirrored, remote):
            _fallback[key] = replace(remote, dirty=False)
            continue
        written = await _write_entry_to_redis(client, key, mirrored, now_ns, remote)
        current = _mirror_live(key, now_ns)
        if current == mirrored:
            if written:
                _fallback[key] = replace(mirrored, dirty=False)
                continue
            remote = _parse_stored(await client.get(key))
            if remote is not None and _is_live(remote, now_ns):
                _fallback[key] = replace(remote, dirty=False)


def _select_record(
    key: str,
    remote: _StoredRecord | None,
    now_ns: int,
    *,
    remote_authoritative: bool,
) -> SeatWorkStateRecord:
    mirrored = _mirror_live(key, now_ns)
    if remote is not None and not _is_live(remote, now_ns):
        remote = None

    if remote_authoritative and remote is None and mirrored is not None and not mirrored.dirty:
        _fallback.pop(key, None)
        mirrored = None

    latest = mirrored
    if remote is not None and (latest is None or _record_is_newer(remote, latest)):
        latest = remote
        _fallback[key] = replace(remote, dirty=False)
    if latest is None or latest.work_state == "idle":
        return SeatWorkStateRecord("idle", None)
    return SeatWorkStateRecord(latest.work_state, latest.updated_at)


async def set_seat_work_state(
    room_id: str,
    seat_id: str,
    work_state: WorkState,
    ordering: WorkStateOrdering | None = None,
) -> None:
    """Write one state; stale ordered writes are idempotently ignored."""
    state = _validate_work_state(work_state)
    if ordering is None:
        ordering = _write_ordering_context.get()
    now_ns = _now_ns()
    if now_ns <= 0: raise ValueError()
    key = _key(room_id, seat_id)
    record = _StoredRecord(state, now_ns, ordering=ordering, dirty=True)
    previous = _mirror_live(key, now_ns)
    if previous is not None and not _write_accepted(record, previous):
        return
    _fallback[key] = record

    client = await _get_redis_async()
    if client is None:
        return
    try:
        written = await _write_entry_to_redis(client, key, record, now_ns)
        if not written:
            remote = _parse_stored(await client.get(key))
            current = _mirror_live(key, _now_ns())
            if current == record:
                if remote is not None and _is_live(remote, now_ns):
                    _fallback[key] = replace(remote, dirty=False)
                elif previous is not None and _is_live(previous, now_ns):
                    _fallback[key] = previous
                else:
                    _fallback.pop(key, None)
            return
    except Exception:
        await _trip_breaker_async(client)
        return
    current = _mirror_live(key, _now_ns())
    if current == record:
        _fallback[key] = replace(record, dirty=False)


async def get_room_seat_work_states(room_id: str, seat_ids: list[str]) -> dict[str, SeatWorkStateRecord]:
    """Batch-read seat states; missing or expired entries are exactly ``idle``."""
    now_ns = _now_ns()
    keys = [_key(room_id, seat_id) for seat_id in seat_ids]
    remote_by_key: dict[str, _StoredRecord] = {}
    remote_authoritative = False

    client = await _get_redis_async()
    if client is not None and keys:
        try:
            await _sync_mirrored_keys(client, keys, now_ns)
            values = await client.mget(keys)
            for key, raw in zip(keys, values):
                parsed = _parse_stored(raw)
                if parsed is not None:
                    remote_by_key[key] = parsed
            remote_authoritative = True
        except Exception:
            await _trip_breaker_async(client)
            remote_by_key = {}

    return {
        seat_id: _select_record(
            key,
            remote_by_key.get(key),
            now_ns,
            remote_authoritative=remote_authoritative,
        )
        for seat_id, key in zip(seat_ids, keys)
    }
