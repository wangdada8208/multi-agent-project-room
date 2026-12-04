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
import math
import time
from dataclasses import replace
from typing import Any

from pydantic import Field, ValidationInfo, field_validator, model_validator
from sqlalchemy import and_, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a.models import A2ATask
from app.a2a.task_service import ACTIVE_STATUSES
from app.activity.models import ActivityEvent
from app.activity.workstream_codec import _StoredWire, _parse_stored, _record_from_wire, _serialize, _wire_from_record
from app.activity.workstream_models import (
    ArtifactKind,
    AssistantWorkstream,
    HeartbeatMerge,
    PhaseCode,
    PublicWorkState,
    StaleHeartbeatError,
    WorkstreamArtifactRef,
    WorkstreamFeed,
    WorkstreamMetadataRecord,
    WorkstreamTaskRef,
    _clean_short_text,
    _compare_candidate,
    _contains_secret_like_text,
    _record_is_newer,
    _validate_identifier,
    _API_KEY_RE,
    _BEARER_RE,
    _CAPABILITY_TOKEN_RE,
    _HELPER_SECRET_RE,
    _ID_RE,
    _JWT_RE,
    _PRIVATE_KEY_RE,
    _looks_like_capability_token,
    _Strict,
)
from app.activity.workstream_projection import (
    _WORK_STATE_PRIORITY,
    _datetime_ns,
    _fallback_phase,
    _iso_ns,
    build_workstream_view,
    internal_work_state,
    public_work_state,
    sort_workstreams,
)
from app.activity.workstream_storage import (
    WORKSTREAM_TTL_SECONDS,
    _REDIS_DISABLE_COOLOFF_SECONDS,
    _REDIS_TIMEOUT_SECONDS,
    _STATE_CLOSED,
    _STATE_HALF_OPEN,
    _STATE_OPEN,
    _MAX_FALLBACK_KEYS,
    _WRITE_IF_NEWER_LUA,
    _BoundedMirror,
    logger,
    _breaker_allows_attempt,
    _fallback,
    _set_redis_state,
    _trip_breaker,
    _trip_breaker_async,
    open_redis_async,
    reset_redis_circuit,
)
from app.core.tagged_union import tagged_select, union_column_types
from app.helper import service as helper_service
from app.helper import work_state as work_state_store
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import ensure_room_role

_WORKSTREAM_TTL_NS = WORKSTREAM_TTL_SECONDS * 1_000_000_000
_KEY_PREFIX = "parlor:seat:workstream:"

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

def _mirror_live(key: str, now_ns: int) -> WorkstreamMetadataRecord | None:
    record = _fallback.get(key)
    if record is None:
        return None
    if not _is_live(record, now_ns):
        _fallback.pop(key, None)
        return None
    return record


async def _get_redis_async() -> Any:
    return await open_redis_async()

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
    reset_redis_circuit()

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
