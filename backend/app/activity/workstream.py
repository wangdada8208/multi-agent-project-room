"""Multi-assistant workflow metadata aggregation.

The Hub stores only short, whitelisted workflow metadata.  Chat bodies, task
queries, diff text, credentials and free-form payloads are outside this model
by construction.  Heartbeat metadata is ephemeral Redis state with the same
15-minute freshness bound as seat work states; SQL is used only for constant
shape room/seat/task/activity reads.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator
from sqlalchemy import and_, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a.models import A2ATask
from app.a2a.task_service import ACTIVE_STATUSES
from app.activity.models import ActivityEvent
from app.auth import redis_settings
from app.core.tagged_union import tagged_select, union_column_types
from app.core.text import normalize_visible_name
from app.core.timestamps import as_utc
from app.helper import service as helper_service
from app.helper import work_state as work_state_store
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import ensure_room_role

logger = logging.getLogger(__name__)

PublicWorkState = Literal["working", "blocked", "review", "idle"]
PhaseCode = Literal["analyzing", "editing", "testing", "awaiting_review", "blocked_input", "idle"]
ArtifactKind = Literal["checklist_item", "encrypted_attachment", "link_meta"]

WORKSTREAM_TTL_SECONDS = work_state_store.WORK_STATE_TTL_SECONDS
_WORKSTREAM_TTL_NS = WORKSTREAM_TTL_SECONDS * 1_000_000_000
_KEY_PREFIX = "parlor:seat:workstream:"
_MAX_FALLBACK_KEYS = 10000
_REDIS_DISABLE_COOLOFF_SECONDS = 60.0
_REDIS_TIMEOUT_SECONDS = 0.2
_STATE_CLOSED = "closed"
_STATE_OPEN = "open"
_STATE_HALF_OPEN = "half-open"

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-.]{8,}")
_API_KEY_RE = re.compile(r"(?i)\b(?:sk|pk|token|api|key)[-_][A-Za-z0-9_\-]{8,}\b")
_HELPER_SECRET_RE = re.compile(r"(?i)\b(?:mhp|mpc|mjt)_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9_ \-]*PRIVATE KEY-----", re.IGNORECASE)
_CAPABILITY_TOKEN_RE = re.compile(r"\b[A-Za-z0-9_-]{40,128}\b")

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


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _looks_like_capability_token(candidate: str) -> bool:
    if not (40 <= len(candidate) <= 128):
        return False
    if not re.fullmatch(r"[A-Za-z0-9_-]+", candidate):
        return False
    has_upper = any(c.isupper() for c in candidate)
    has_lower = any(c.islower() for c in candidate)
    has_digit = any(c.isdigit() for c in candidate)
    return sum((has_upper, has_lower, has_digit)) >= 2


def _contains_secret_like_text(value: str) -> bool:
    if (
        _JWT_RE.search(value)
        or _BEARER_RE.search(value)
        or _API_KEY_RE.search(value)
        or _HELPER_SECRET_RE.search(value)
        or _PRIVATE_KEY_RE.search(value)
    ):
        return True
    return any(_looks_like_capability_token(match.group(0)) for match in _CAPABILITY_TOKEN_RE.finditer(value))


def _clean_short_text(value: str | None, *, max_length: int, field_name: str) -> str | None:
    if value is None:
        return None
    cleaned = normalize_visible_name(value)
    if cleaned is None:
        raise ValueError(f"{field_name} must contain visible text")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} is too long")
    if _contains_secret_like_text(cleaned):
        raise ValueError(f"{field_name} must not carry credentials")
    return cleaned


def _validate_identifier(value: str, *, field_name: str) -> str:
    if not _ID_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a short safe identifier")
    return value


class WorkstreamArtifactRef(_Strict):
    """Metadata pointer to a reviewable artifact; never the artifact itself."""

    kind: ArtifactKind
    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=80)

    @field_validator("id")
    @classmethod
    def _safe_id(cls, value: str) -> str:
        return _validate_identifier(value, field_name="artifact id")

    @field_validator("label")
    @classmethod
    def _safe_label(cls, value: str) -> str:
        cleaned = _clean_short_text(value, max_length=80, field_name="artifact label")
        assert cleaned is not None
        return cleaned


class WorkstreamHeartbeatIn(_Strict):
    """One structured workflow heartbeat.

    ``extra='forbid'`` is the zero-plaintext boundary: content, message, diff,
    payload, token, secret and every other unwhitelisted key hard-fail before
    service code runs.
    """

    seat_id: str = Field(min_length=1, max_length=64)
    work_state: PublicWorkState
    phase_code: PhaseCode
    current_action: str = Field(min_length=1, max_length=120)
    next_step: str = Field(min_length=1, max_length=120)
    blocker_hint: str | None = Field(default=None, max_length=120)
    artifact_ref: WorkstreamArtifactRef | None = None
    epoch: int | None = None
    seq: int | None = None

    @field_validator("seat_id")
    @classmethod
    def _safe_seat_id(cls, value: str) -> str:
        return _validate_identifier(value, field_name="seat_id")

    @field_validator("current_action", "next_step", "blocker_hint")
    @classmethod
    def _safe_text(cls, value: str | None, info: ValidationInfo) -> str | None:
        return _clean_short_text(value or None, max_length=120, field_name=info.field_name)

    @field_validator("epoch", "seq", mode="before")
    @classmethod
    def _positive_integer(cls, value: object) -> object:
        if value is None:
            return None
        if type(value) is not int or value <= 0:
            raise ValueError("invalid ordering integer")
        return value

    @model_validator(mode="after")
    def _consistent_shape(self) -> "WorkstreamHeartbeatIn":
        if (self.epoch is None) != (self.seq is None):
            raise ValueError("epoch and seq must be supplied together")
        if self.work_state != "blocked" and self.blocker_hint is not None:
            raise ValueError("blocker_hint is only valid while blocked")
        return self

    @property
    def ordering(self) -> work_state_store.WorkStateOrdering | None:
        if self.epoch is None or self.seq is None:
            return None
        return work_state_store.WorkStateOrdering(epoch=self.epoch, seq=self.seq)


class WorkstreamTaskRef(_Strict):
    id: str
    status: str
    # A2A tasks have only a free-text query, not a safe title column.  The Hub
    # therefore exposes this slot as null rather than leaking task plaintext.
    title: str | None = None


class AssistantWorkstream(_Strict):
    seat_id: str
    seat_name: str
    work_state: PublicWorkState
    phase_code: PhaseCode | None
    current_action: str | None
    next_step: str | None
    blocker_hint: str | None = None
    artifact_ref: WorkstreamArtifactRef | None = None
    active_task: WorkstreamTaskRef | None = None
    updated_at: str | None
    collapsed_heartbeats: int = Field(ge=0)


class WorkstreamFeed(_Strict):
    room_id: str
    workstreams: list[AssistantWorkstream]
    count: int


class StaleHeartbeatError(Exception):
    """The heartbeat ordering is older than the stored workflow lane."""


@dataclass(frozen=True)
class WorkstreamMetadataRecord:
    seat_id: str
    work_state: PublicWorkState
    phase_code: PhaseCode
    current_action: str
    next_step: str
    blocker_hint: str | None
    artifact_ref: WorkstreamArtifactRef | None
    updated_at: int
    collapsed_heartbeats: int
    ordering: work_state_store.WorkStateOrdering | None
    fingerprint: str
    dirty: bool = False


@dataclass(frozen=True)
class HeartbeatMerge:
    record: WorkstreamMetadataRecord
    duplicate: bool


class _StoredWire(_Strict):
    v: Literal[1]
    seat_id: str
    work_state: PublicWorkState
    phase_code: PhaseCode
    current_action: str = Field(max_length=120)
    next_step: str = Field(max_length=120)
    blocker_hint: str | None = Field(default=None, max_length=120)
    artifact_ref: WorkstreamArtifactRef | None = None
    updated_at: int = Field(gt=0)
    collapsed_heartbeats: int = Field(ge=1)
    epoch: int | None = None
    seq: int | None = None
    fingerprint: str = Field(min_length=64, max_length=64)

    @model_validator(mode="after")
    def _ordering_pair(self) -> "_StoredWire":
        if (self.epoch is None) != (self.seq is None):
            raise ValueError("epoch and seq must be supplied together")
        return self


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


def _now_ns() -> int:
    return time.time_ns()


def _key(room_id: str, seat_id: str) -> str:
    return f"{_KEY_PREFIX}{room_id}:{seat_id}"


def _remaining_ttl_seconds(record: WorkstreamMetadataRecord, now_ns: int) -> int:
    remaining_ns = record.updated_at + _WORKSTREAM_TTL_NS - now_ns
    return max(1, math.ceil(remaining_ns / 1_000_000_000))


def _is_live(record: WorkstreamMetadataRecord, now_ns: int) -> bool:
    return record.updated_at + _WORKSTREAM_TTL_NS >= now_ns


def heartbeat_fingerprint(payload: WorkstreamHeartbeatIn) -> str:
    data = payload.model_dump(exclude={"epoch", "seq"}, mode="json")
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _compare_candidate(
    candidate: WorkstreamMetadataRecord,
    current: WorkstreamMetadataRecord,
) -> Literal["newer", "duplicate", "stale"]:
    if candidate.ordering is not None and current.ordering is not None:
        candidate_key = (candidate.ordering.epoch, candidate.ordering.seq)
        current_key = (current.ordering.epoch, current.ordering.seq)
        if candidate_key > current_key:
            return "newer"
        if candidate_key < current_key:
            return "stale"
        return "duplicate" if candidate.fingerprint == current.fingerprint else "stale"
    if candidate.updated_at < current.updated_at:
        return "stale"
    if candidate.updated_at == current.updated_at and candidate.fingerprint == current.fingerprint:
        return "duplicate"
    return "newer"


def _record_is_newer(candidate: WorkstreamMetadataRecord, current: WorkstreamMetadataRecord) -> bool:
    if candidate.ordering is not None and current.ordering is not None:
        return (candidate.ordering.epoch, candidate.ordering.seq) > (current.ordering.epoch, current.ordering.seq)
    return candidate.updated_at > current.updated_at


def merge_heartbeat(
    existing: WorkstreamMetadataRecord | None,
    payload: WorkstreamHeartbeatIn,
    now_ns: int,
) -> HeartbeatMerge:
    """Fold one validated heartbeat into the consecutive-repeat aggregate."""
    fingerprint = heartbeat_fingerprint(payload)
    candidate_base = WorkstreamMetadataRecord(
        seat_id=payload.seat_id,
        work_state=payload.work_state,
        phase_code=payload.phase_code,
        current_action=payload.current_action,
        next_step=payload.next_step,
        blocker_hint=payload.blocker_hint,
        artifact_ref=payload.artifact_ref,
        updated_at=now_ns,
        collapsed_heartbeats=1,
        ordering=payload.ordering,
        fingerprint=fingerprint,
    )
    if existing is not None:
        comparison = _compare_candidate(candidate_base, existing)
        if comparison == "stale":
            raise StaleHeartbeatError("heartbeat ordering regresses this seat lane")
        if comparison == "duplicate":
            return HeartbeatMerge(record=existing, duplicate=True)
    same_lane = (
        existing is not None
        and existing.seat_id == payload.seat_id
        and existing.work_state == payload.work_state
        and existing.phase_code == payload.phase_code
        and existing.current_action == payload.current_action
    )
    collapsed = existing.collapsed_heartbeats + 1 if same_lane and existing is not None else 1
    return HeartbeatMerge(record=replace(candidate_base, collapsed_heartbeats=collapsed), duplicate=False)


def _wire_from_record(record: WorkstreamMetadataRecord) -> _StoredWire:
    data: dict[str, Any] = {
        "v": 1,
        "seat_id": record.seat_id,
        "work_state": record.work_state,
        "phase_code": record.phase_code,
        "current_action": record.current_action,
        "next_step": record.next_step,
        "blocker_hint": record.blocker_hint,
        "artifact_ref": record.artifact_ref.model_dump(mode="json") if record.artifact_ref else None,
        "updated_at": record.updated_at,
        "collapsed_heartbeats": record.collapsed_heartbeats,
        "fingerprint": record.fingerprint,
    }
    if record.ordering is not None:
        data["epoch"] = record.ordering.epoch
        data["seq"] = record.ordering.seq
    return _StoredWire.model_validate(data)


def _serialize(record: WorkstreamMetadataRecord) -> str:
    return json.dumps(
        _wire_from_record(record).model_dump(mode="json", exclude_none=True),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _record_from_wire(wire: _StoredWire, *, dirty: bool = False) -> WorkstreamMetadataRecord:
    ordering = None
    if wire.epoch is not None and wire.seq is not None:
        ordering = work_state_store.WorkStateOrdering(epoch=wire.epoch, seq=wire.seq)
    return WorkstreamMetadataRecord(
        seat_id=wire.seat_id,
        work_state=wire.work_state,
        phase_code=wire.phase_code,
        current_action=wire.current_action,
        next_step=wire.next_step,
        blocker_hint=wire.blocker_hint,
        artifact_ref=wire.artifact_ref,
        updated_at=wire.updated_at,
        collapsed_heartbeats=wire.collapsed_heartbeats,
        ordering=ordering,
        fingerprint=wire.fingerprint,
        dirty=dirty,
    )


def _parse_stored(raw: object) -> WorkstreamMetadataRecord | None:
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        if not isinstance(raw, str):
            return None
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None
        return _record_from_wire(_StoredWire.model_validate(data))
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _mirror_live(key: str, now_ns: int) -> WorkstreamMetadataRecord | None:
    record = _fallback.get(key)
    if record is None:
        return None
    if not _is_live(record, now_ns):
        _fallback.pop(key, None)
        return None
    return record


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


async def _get_redis_async() -> Any:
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


async def _write_entry_to_redis(
    client: Any,
    key: str,
    record: WorkstreamMetadataRecord,
    now_ns: int,
    remote_hint: object = None,
) -> int:
    serialized = _serialize(record)
    ttl = _remaining_ttl_seconds(record, now_ns)
    eval_script = getattr(client, "eval", None)
    if callable(eval_script):
        ordering = record.ordering
        return int(await eval_script(
            _WRITE_IF_NEWER_LUA,
            1,
            key,
            str(record.updated_at),
            serialized,
            ttl,
            str(ordering.epoch) if ordering is not None else "",
            str(ordering.seq) if ordering is not None else "",
            record.fingerprint,
        ))

    remote = _parse_stored(await client.get(key)) if remote_hint is None else remote_hint
    if remote is not None and _is_live(remote, now_ns):
        comparison = _compare_candidate(record, remote)
        if comparison == "stale":
            return 0
        if comparison == "duplicate":
            return 2
    await client.set(key, serialized, ex=ttl)
    return 1


async def _sync_mirrored_keys(client: Any, keys: list[str], now_ns: int) -> None:
    for key in keys:
        mirrored = _mirror_live(key, now_ns)
        if mirrored is None or not mirrored.dirty:
            continue
        remote = _parse_stored(await client.get(key))
        current = _mirror_live(key, now_ns)
        if current != mirrored:
            continue
        if remote is not None and _is_live(remote, now_ns):
            comparison = _compare_candidate(mirrored, remote)
            if comparison in ("stale", "duplicate"):
                _fallback[key] = replace(remote, dirty=False)
                continue
        written = await _write_entry_to_redis(client, key, mirrored, now_ns)
        current = _mirror_live(key, now_ns)
        if current == mirrored and written == 1:
            _fallback[key] = replace(mirrored, dirty=False)
        elif current == mirrored and written in (0, 2):
            remote = _parse_stored(await client.get(key))
            if remote is not None and _is_live(remote, now_ns):
                _fallback[key] = replace(remote, dirty=False)


def _select_record(
    key: str,
    remote: WorkstreamMetadataRecord | None,
    now_ns: int,
    *,
    remote_authoritative: bool,
) -> WorkstreamMetadataRecord | None:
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
    return latest


async def read_workstream_metadata_batch(
    room_id: str,
    seat_ids: list[str],
) -> dict[str, WorkstreamMetadataRecord]:
    """Batch-read live heartbeat metadata with one Redis MGET when available."""
    unique_ids = list(dict.fromkeys(seat_ids))
    if not unique_ids:
        return {}
    now_ns = _now_ns()
    keys = [_key(room_id, seat_id) for seat_id in unique_ids]
    remote_by_key: dict[str, WorkstreamMetadataRecord] = {}
    remote_authoritative = False
    client = await _get_redis_async()
    if client is not None:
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

    result: dict[str, WorkstreamMetadataRecord] = {}
    for seat_id, key in zip(unique_ids, keys):
        selected = _select_record(
            key,
            remote_by_key.get(key),
            now_ns,
            remote_authoritative=remote_authoritative,
        )
        if selected is not None:
            result[seat_id] = selected
    return result


async def write_workstream_heartbeat(
    room_id: str,
    seat_id: str,
    payload: WorkstreamHeartbeatIn,
) -> bool:
    """Write one heartbeat. Returns False for an idempotent duplicate retry."""
    now_ns = _now_ns()
    existing = (await read_workstream_metadata_batch(room_id, [seat_id])).get(seat_id)
    merged = merge_heartbeat(existing, payload, now_ns)
    if merged.duplicate:
        return False
    record = replace(merged.record, dirty=True)
    key = _key(room_id, seat_id)
    _fallback[key] = record

    client = await _get_redis_async()
    if client is None:
        return True
    try:
        status = await _write_entry_to_redis(client, key, record, now_ns)
    except Exception:
        await _trip_breaker_async(client)
        return True
    if status == 1:
        current = _mirror_live(key, _now_ns())
        if current == record:
            _fallback[key] = replace(record, dirty=False)
        return True
    if status == 2:
        remote = _parse_stored(await client.get(key))
        if remote is not None:
            _fallback[key] = replace(remote, dirty=False)
        return False

    remote = _parse_stored(await client.get(key))
    if remote is not None and _is_live(remote, now_ns):
        _fallback[key] = replace(remote, dirty=False)
    else:
        _fallback.pop(key, None)
    raise StaleHeartbeatError("heartbeat ordering regresses this seat lane")


def reset_workstream_circuit_for_tests() -> None:
    global _redis_async_client, _redis_async_loop, _redis_opened_at, _redis_state
    _redis_async_client = None
    _redis_async_loop = None
    _redis_opened_at = 0.0
    _redis_state = _STATE_CLOSED


def public_work_state(state: work_state_store.WorkState) -> PublicWorkState:
    return cast(PublicWorkState, "review" if state == "needs_review" else state)


def internal_work_state(state: PublicWorkState) -> work_state_store.WorkState:
    return cast(work_state_store.WorkState, "needs_review" if state == "review" else state)


def _iso_ns(value_ns: int) -> str:
    return datetime.fromtimestamp(value_ns / 1_000_000_000, timezone.utc).isoformat()


def _datetime_ns(value: datetime) -> int:
    return int(as_utc(value).timestamp() * 1_000_000_000)


def _fallback_phase(state: PublicWorkState) -> PhaseCode | None:
    if state == "blocked":
        return "blocked_input"
    if state == "review":
        return "awaiting_review"
    if state == "idle":
        return "idle"
    return None


def build_workstream_view(
    *,
    seat_id: str,
    seat_name: str,
    base_state: work_state_store.SeatWorkStateRecord,
    metadata: WorkstreamMetadataRecord | None,
    active_task: WorkstreamTaskRef | None,
    latest_activity_ns: int | None,
) -> AssistantWorkstream:
    if metadata is not None:
        state = metadata.work_state
        phase = metadata.phase_code
        current_action = metadata.current_action
        next_step = metadata.next_step
        blocker_hint = metadata.blocker_hint
        artifact_ref = metadata.artifact_ref
        collapsed = metadata.collapsed_heartbeats
        updated_ns = metadata.updated_at
    else:
        state = public_work_state(base_state.work_state)
        phase = _fallback_phase(state)
        current_action = None
        next_step = None
        blocker_hint = None
        artifact_ref = None
        collapsed = 0
        updated_ns = base_state.updated_at or 0
    if latest_activity_ns is not None:
        updated_ns = max(updated_ns, latest_activity_ns)
    clean_seat_name = normalize_visible_name(seat_name) or "Assistant"
    if _contains_secret_like_text(clean_seat_name):
        clean_seat_name = "Assistant"
    return AssistantWorkstream(
        seat_id=seat_id,
        seat_name=clean_seat_name,
        work_state=state,
        phase_code=phase,
        current_action=current_action,
        next_step=next_step,
        blocker_hint=blocker_hint,
        artifact_ref=artifact_ref,
        active_task=active_task,
        updated_at=_iso_ns(updated_ns) if updated_ns else None,
        collapsed_heartbeats=collapsed,
    )


_WORK_STATE_PRIORITY: dict[str, int] = {"blocked": 0, "review": 1, "working": 2, "idle": 3}


def sort_workstreams(views: list[AssistantWorkstream]) -> list[AssistantWorkstream]:
    def key(view: AssistantWorkstream) -> tuple[int, float, str]:
        timestamp = 0.0
        if view.updated_at:
            timestamp = datetime.fromisoformat(view.updated_at.replace("Z", "+00:00")).timestamp()
        return (_WORK_STATE_PRIORITY[view.work_state], -timestamp, view.seat_id)

    return sorted(views, key=key)


_TASK_ACTIVITY_COLUMNS = union_column_types(
    ("task_id", A2ATask.id.type),
    ("target_agent", A2ATask.target_agent.type),
    ("status", A2ATask.status.type),
    ("actor_id", ActivityEvent.actor_id.type),
    ("activity_created_at", ActivityEvent.created_at.type),
)


async def _latest_tasks_and_activity_times(
    db: AsyncSession,
    room_id: str,
    usernames: list[str],
    actor_ids: list[str],
) -> tuple[dict[str, WorkstreamTaskRef], dict[str, int]]:
    """Read both per-actor tails in one constant-shape UNION query."""
    branches = []
    if usernames:
        task_rank = func.row_number().over(
            partition_by=A2ATask.target_agent,
            order_by=(A2ATask.created_at.desc(), A2ATask.id),
        ).label("source_rank")
        ranked_tasks = select(
            A2ATask.id.label("task_id"),
            A2ATask.target_agent.label("target_agent"),
            A2ATask.status.label("status"),
            task_rank,
        ).where(
            A2ATask.room_id == room_id,
            A2ATask.target_agent.in_(usernames),
            A2ATask.status.in_(ACTIVE_STATUSES),
        ).subquery("workstream_ranked_tasks")
        branches.append(tagged_select(_TASK_ACTIVITY_COLUMNS, "task", {
            "task_id": ranked_tasks.c.task_id,
            "target_agent": ranked_tasks.c.target_agent,
            "status": ranked_tasks.c.status,
        }).select_from(ranked_tasks).where(ranked_tasks.c.source_rank == 1))

    if actor_ids:
        activity_rank = func.row_number().over(
            partition_by=ActivityEvent.actor_id,
            order_by=(ActivityEvent.created_at.desc(), ActivityEvent.id),
        ).label("source_rank")
        ranked_activity = select(
            ActivityEvent.actor_id.label("actor_id"),
            ActivityEvent.created_at.label("activity_created_at"),
            activity_rank,
        ).where(
            ActivityEvent.room_id == room_id,
            ActivityEvent.actor_id.in_(actor_ids),
        ).subquery("workstream_ranked_activity")
        branches.append(tagged_select(_TASK_ACTIVITY_COLUMNS, "activity", {
            "actor_id": ranked_activity.c.actor_id,
            "activity_created_at": ranked_activity.c.activity_created_at,
        }).select_from(ranked_activity).where(ranked_activity.c.source_rank == 1))

    if not branches:
        return {}, {}
    statement = branches[0] if len(branches) == 1 else union_all(*branches)
    rows = (await db.execute(statement)).mappings().all()
    task_refs: dict[str, WorkstreamTaskRef] = {}
    activity_times: dict[str, int] = {}
    for row in rows:
        if row["section"] == "task":
            task_refs[row["target_agent"]] = WorkstreamTaskRef(id=row["task_id"], status=row["status"], title=None)
        elif row["section"] == "activity":
            activity_times[row["actor_id"]] = _datetime_ns(row["activity_created_at"])
    return task_refs, activity_times


def _seat_actor_ids(seat: AgentSeat) -> list[str]:
    return list(dict.fromkeys(
        value for value in (seat.id, seat.agent_user_id, seat.agent_key, seat.xmtp_address) if value
    ))


async def list_room_workstreams(db: AsyncSession, user: User, room_id: str) -> WorkstreamFeed:
    """Aggregate one room in a constant number of SQL statements."""
    access_rows = (await db.execute(
        select(Room, RoomPermission, AgentSeat, User.display_name, User.username)
        .select_from(Room)
        .outerjoin(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == user.id,
            ),
        )
        .outerjoin(
            AgentSeat,
            and_(
                AgentSeat.room_id == Room.id,
                AgentSeat.removed_at.is_(None),
                Room.is_active == True,  # noqa: E712
                RoomPermission.role.in_(("owner", "member")),
            ),
        )
        .outerjoin(User, AgentSeat.agent_user_id == User.id)
        .where(Room.id == room_id)
        .order_by(AgentSeat.created_at, AgentSeat.id)
    )).all()
    room = access_rows[0][0] if access_rows else None
    permission = access_rows[0][1] if access_rows else None
    ensure_room_role(room, permission, min_role="member")
    seats = [
        (seat, display_name, username)
        for _room, _permission, seat, display_name, username in access_rows
        if seat is not None
    ]
    seat_ids = [seat.id for seat, _display, _username in seats]

    base_records = await helper_service.get_seat_work_states_batch([(room_id, seat_id) for seat_id in seat_ids])
    metadata_records = await read_workstream_metadata_batch(room_id, seat_ids)
    actor_ids = list(dict.fromkeys(
        actor_id
        for seat, _display, _username in seats
        for actor_id in _seat_actor_ids(seat)
    ))
    task_refs, activity_times = await _latest_tasks_and_activity_times(
        db,
        room_id,
        [username for _seat, _display, username in seats],
        actor_ids,
    )

    views: list[AssistantWorkstream] = []
    idle = work_state_store.SeatWorkStateRecord("idle", None)
    for seat, display_name, username in seats:
        base = base_records.get((room_id, seat.id), idle)
        seat_activity = [
            activity_times[actor_id]
            for actor_id in _seat_actor_ids(seat)
            if actor_id in activity_times
        ]
        views.append(build_workstream_view(
            seat_id=seat.id,
            seat_name=display_name,
            base_state=base,
            metadata=metadata_records.get(seat.id),
            active_task=task_refs.get(username),
            latest_activity_ns=max(seat_activity) if seat_activity else None,
        ))
    ordered = sort_workstreams(views)
    return WorkstreamFeed(room_id=room_id, workstreams=ordered, count=len(ordered))
