"""Room Routines engine (Wave 128B): pure scheduling + same-transaction dispatch.

0-migration ledger: one ``activity_events`` row per slot with the
deterministic id ``sha256(f"{room_id}:{routine_id}:{slot_iso}")[:36]``.
Inserting that row and creating the task/delivery in ONE transaction makes
the run atomic (no "ran but no task" / "task but no ledger"); a retry of the
same slot finds the existing row (``same_payload``) and dispatches nothing.
Expired slots (missed grace window) are skipped, never back-filled.
Monitor mode derives its baseline from the previous ``routine_run`` event
time — counts are pure metadata reconstructions, never stored bodies.
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.activity.models import ActivityEvent
from app.approval.models import Approval
from app.chat import delivery_service as ds
from app.core.timestamps import as_utc
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import _is_storable_id
from app.routines.schemas import (
    CADENCE_KINDS,
    DEFAULT_MAX_RUNS_PER_DAY,
    MONITOR_PROMPT_TEMPLATE,
    effective_prompt_template,
    render_prompt,
    validate_routines,
)

GRACE = timedelta(minutes=10)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
ACTOR_ID = "routine-engine"


@dataclass
class RoutineOutcome:
    status: str  # dispatched | quiet | capped | skipped | duplicate
    routine_id: str
    frames: list = field(default_factory=list)  # (channel, frame) post-commit broadcasts
    task_id: str | None = None


def _aware(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError("value must be a datetime")
    return as_utc(value) if value.tzinfo is None else value.astimezone(timezone.utc)


def _trunc_minute(value: datetime) -> datetime:
    return _aware(value).replace(second=0, microsecond=0)


def slot_iso(slot: datetime) -> str:
    """Canonical minute-precision slot label (UTC), the idempotency input."""
    return _trunc_minute(slot).strftime("%Y-%m-%dT%H:%M:%SZ")


def routine_event_id(room_id: str, routine_id: str, slot_label: str) -> str:
    if not all(isinstance(x, str) for x in (room_id, routine_id, slot_label)):
        raise ValueError("routine_event_id inputs must be strings")
    return hashlib.sha256(f"{room_id}:{routine_id}:{slot_label}".encode()).hexdigest()[:36]


# ---------------------------------------------------------------------------
# Pure scheduling (UTC-anchored; no timezone dependency, server time rules)
# ---------------------------------------------------------------------------

def _cadence_parts(cadence: dict) -> tuple[str, int | None, int | None, int | None]:
    """Validate a cadence shape; malformed shapes raise ``ValueError`` only.

    Stored definitions are revalidated before use, but these pure helpers are
    also called from state derivation — a corrupt shape must surface as one
    predictable error, never ``KeyError``/``TypeError`` on unhashable kinds.
    """
    if not isinstance(cadence, dict):
        raise ValueError("cadence must be an object")
    kind = cadence.get("kind")
    if not isinstance(kind, str) or kind not in CADENCE_KINDS:
        raise ValueError("cadence kind is invalid")
    if kind == "interval_hours":
        interval = cadence.get("interval_hours")
        if type(interval) is not int or not 1 <= interval <= 168:
            raise ValueError("cadence interval_hours must be 1-168")
        return kind, None, None, interval
    hour = cadence.get("hour")
    if type(hour) is not int or not 0 <= hour <= 23:
        raise ValueError("cadence hour must be 0-23")
    weekday = cadence.get("weekday")
    if kind == "weekly":
        if type(weekday) is not int or not 0 <= weekday <= 6:
            raise ValueError("cadence weekday must be 0-6")
    else:
        weekday = None
    return kind, hour, weekday, None


def next_slot(cadence: dict, after: datetime) -> datetime:
    """Smallest slot strictly after ``after`` (minute-precision, UTC)."""
    after = _trunc_minute(after)
    # Candidates are compared at minute precision: a slot in the same minute
    # as `after` (once seconds are truncated) is not strictly after it.
    kind, hour, weekday, interval = _cadence_parts(cadence)
    if kind == "interval_hours":
        step = timedelta(hours=interval)
        k = (after - _EPOCH) // step
        candidate = _EPOCH + k * step
        if candidate <= after:
            candidate += step
        return candidate
    if kind == "daily":
        candidate = after.replace(hour=hour, minute=0)
        return candidate if candidate > after else candidate + timedelta(days=1)
    if kind == "weekdays":
        for delta in range(8):
            day = (after + timedelta(days=delta)).date()
            candidate = datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)
            if candidate > after and candidate.weekday() < 5:
                return candidate
        raise ValueError("weekdays cadence has no next slot")  # pragma: no cover
    # weekly
    delta = (weekday - after.weekday()) % 7
    day = (after + timedelta(days=delta)).date()
    candidate = datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)
    return candidate if candidate > after else candidate + timedelta(days=7)


def prev_slot(cadence: dict, now: datetime) -> datetime:
    """Largest slot at or before ``now`` (minute-precision, UTC)."""
    now = _trunc_minute(now)
    kind, hour, weekday, interval = _cadence_parts(cadence)
    if kind == "interval_hours":
        step = timedelta(hours=interval)
        k = (now - _EPOCH) // step
        return _EPOCH + k * step
    if kind == "daily":
        candidate = now.replace(hour=hour, minute=0)
        return candidate if candidate <= now else candidate - timedelta(days=1)
    if kind == "weekdays":
        for delta in range(8):
            day = (now - timedelta(days=delta)).date()
            candidate = datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)
            if candidate <= now and candidate.weekday() < 5:
                return candidate
        raise ValueError("weekdays cadence has no previous slot")  # pragma: no cover
    delta = (now.weekday() - weekday) % 7
    day = (now - timedelta(days=delta)).date()
    candidate = datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)
    return candidate if candidate <= now else candidate - timedelta(days=7)


def parse_routines(room: Room) -> list[dict]:
    """Defensively decode stored definitions; invalid stored data never runs."""
    settings = getattr(room, "settings_json", None) or {}
    raw = settings.get("routines") if isinstance(settings, dict) else None
    if raw is None:
        return []
    try:
        validate_routines(raw)
    except (HTTPException, TypeError, ValueError):
        return []
    return list(raw)


# ---------------------------------------------------------------------------
# Seat / sender resolution
# ---------------------------------------------------------------------------

async def resolve_room_seats(
    db: AsyncSession, room_id: str, seat_refs,
) -> dict[str, AgentSeat | None]:
    """Batched ``resolve_room_seat``: one SELECT for every ref.

    A ref resolves iff exactly one live seat of the room carries it as its
    id, agent_key or agent_user_id (the same ambiguity rule as the single
    resolver); unknown or ambiguous refs map to ``None``. An empty ref
    list issues no statement at all.
    """
    refs = list(dict.fromkeys(seat_refs))
    if not refs:
        return {}
    query_refs = [ref for ref in refs if _is_storable_id(ref)]
    if not _is_storable_id(room_id) or not query_refs:
        resolved = {ref: None for ref in refs}
        _prime_seat_resolution(db, room_id, resolved)
        return resolved
    seats = (await db.execute(
        select(AgentSeat).where(
            AgentSeat.room_id == room_id,
            AgentSeat.removed_at.is_(None),
            or_(
                AgentSeat.id.in_(query_refs),
                AgentSeat.agent_key.in_(query_refs),
                AgentSeat.agent_user_id.in_(query_refs),
            ),
        ).execution_options(populate_existing=True)
    )).scalars().all()
    matches: dict[str, dict[str, AgentSeat]] = {ref: {} for ref in refs}
    for seat in seats:
        for ref in (seat.id, seat.agent_key, seat.agent_user_id):
            found = matches.get(ref)  # type: ignore[arg-type]
            if found is not None:
                found[seat.id] = seat
    resolved = {
        ref: next(iter(found.values())) if len(found) == 1 else None
        for ref, found in matches.items()
    }
    _prime_seat_resolution(db, room_id, resolved)
    return resolved


# Transaction-scoped snapshot of batched seat resolutions. Priming lets a
# caller that already resolved a set of refs (the settings pre-check)
# answer its per-ref questions without another SELECT per ref; entries
# live only for the priming transaction, so post-commit resolutions
# always re-query. Unprimed refs fall through to a fresh batched query.
_SEAT_RESOLUTION_CACHE = "mapr_room_seat_resolution"


def _primed_seat_resolution(db: AsyncSession, room_id: str) -> dict | None:
    cache = db.info.get(_SEAT_RESOLUTION_CACHE)
    if cache is None:
        return None
    transaction, rooms = cache
    if transaction is not db.sync_session.get_transaction():
        return None
    return rooms.get(room_id)


def _prime_seat_resolution(db: AsyncSession, room_id: str, resolved: dict) -> None:
    transaction = db.sync_session.get_transaction()
    cache = db.info.get(_SEAT_RESOLUTION_CACHE)
    if cache is None or cache[0] is not transaction:
        db.info[_SEAT_RESOLUTION_CACHE] = (transaction, {room_id: dict(resolved)})
        return
    cache[1].setdefault(room_id, {}).update(resolved)


async def resolve_room_seat(db: AsyncSession, room_id: str, seat_ref: str) -> AgentSeat | None:
    """Resolve seat_ref (seat id | agent_key | agent_user_id) to exactly one live seat."""
    primed = _primed_seat_resolution(db, room_id)
    if primed is not None and seat_ref in primed:
        return primed[seat_ref]
    return (await resolve_room_seats(db, room_id, [seat_ref]))[seat_ref]


async def _resolve_room_seat_agent(
    db: AsyncSession, room_id: str, seat_ref: str,
) -> tuple[AgentSeat | None, User | None]:
    if not _is_storable_id(room_id) or not _is_storable_id(seat_ref):
        return None, None
    agent_member_exists = select(RoomPermission.id).where(
        RoomPermission.room_id == AgentSeat.room_id,
        RoomPermission.user_id == AgentSeat.agent_user_id,
        RoomPermission.role.in_(("owner", "member")),
    ).correlate(AgentSeat).exists()
    sponsor = aliased(User)
    sponsor_member_exists = select(RoomPermission.id).join(
        sponsor, sponsor.id == RoomPermission.user_id,
    ).where(
        RoomPermission.room_id == AgentSeat.room_id,
        RoomPermission.user_id == User.owner_user_id,
        RoomPermission.role.in_(("owner", "member")),
        sponsor.user_type == "human",
        sponsor.is_active.is_(True),
    ).correlate(AgentSeat, User).exists()
    agent_member_exists = agent_member_exists & (User.owner_user_id.is_(None) | sponsor_member_exists)
    rows = (await db.execute(
        select(AgentSeat, User)
        .outerjoin(User, User.id == AgentSeat.agent_user_id)
        .add_columns(agent_member_exists)
        .where(
            AgentSeat.room_id == room_id,
            AgentSeat.removed_at.is_(None),
            or_(
                AgentSeat.id == seat_ref,
                AgentSeat.agent_key == seat_ref,
                AgentSeat.agent_user_id == seat_ref,
            ),
        ).execution_options(populate_existing=True)
    )).all()
    matches = [
        (seat, agent, is_room_member) for seat, agent, is_room_member in rows
        if seat_ref in (seat.id, seat.agent_key, seat.agent_user_id)
    ]
    if len(matches) != 1:
        return None, None
    seat, agent, is_room_member = matches[0]
    if seat.paused_at is not None or not is_room_member:
        return None, None
    return seat, agent


async def _eligible_human_sender(
    db: AsyncSession, room: Room, preferred_id: str | None,
) -> User | None:
    """Human with owner/member permission who can author the source message."""
    special_ids: list[str] = []
    for user_id in (preferred_id, room.created_by):
        if user_id and user_id not in special_ids:
            special_ids.append(user_id)
    eligible_identity = RoomPermission.role == "owner"
    if special_ids:
        eligible_identity = or_(eligible_identity, User.id.in_(special_ids))
    # One joined query replaces the per-candidate user+permission round
    # trips. Priority order is preserved in SQL: preferred actor first,
    # then the room creator, then owners by ascending user id.
    priority_whens = []
    if preferred_id:
        priority_whens.append((User.id == preferred_id, 0))
    if room.created_by:
        priority_whens.append((User.id == room.created_by, 1))
    order_clauses = [User.id]
    if priority_whens:
        order_clauses.insert(0, case(*priority_whens, else_=2))
    rows = (await db.execute(
        select(User)
        .join(RoomPermission, RoomPermission.user_id == User.id)
        .where(
            RoomPermission.room_id == room.id,
            RoomPermission.role.in_(("owner", "member")),
            eligible_identity,
            User.user_type == "human",
            User.is_active.is_(True),
        )
        .order_by(*order_clauses)
        .execution_options(populate_existing=True)
    )).scalars().all()
    for user in rows:
        if user.user_type != "human" or not getattr(user, "is_active", True):
            continue
        return user
    return None


# ---------------------------------------------------------------------------
# Monitor counts (metadata only; reconstructable as-at any past instant)
# ---------------------------------------------------------------------------

async def monitor_counts(db: AsyncSession, room_id: str, at: datetime) -> dict:
    at = _aware(at)
    pending_approvals_query = select(func.count()).select_from(Approval).where(
        Approval.room_id == room_id,
        Approval.created_at <= at,
        (Approval.decided_at.is_(None)) | (Approval.decided_at > at),
    ).scalar_subquery()
    pending_applications_query = select(func.count()).select_from(RoomInviteRedemption).join(
        RoomInvite, RoomInvite.token == RoomInviteRedemption.token,
    ).where(
        RoomInvite.room_id == room_id,
        RoomInviteRedemption.created_at <= at,
        (RoomInviteRedemption.decided_at.is_(None)) | (RoomInviteRedemption.decided_at > at),
        (RoomInviteRedemption.expires_at.is_(None)) | (RoomInviteRedemption.expires_at > at),
    ).scalar_subquery()
    activity_count_query = select(func.count()).select_from(ActivityEvent).where(
        ActivityEvent.room_id == room_id,
        ActivityEvent.created_at <= at,
        ActivityEvent.kind != "routine_run",
    ).scalar_subquery()
    row = (await db.execute(select(
        pending_approvals_query,
        pending_applications_query,
        activity_count_query,
    ))).one()
    return {
        "pending_approvals": int(row[0] or 0),
        "pending_applications": int(row[1] or 0),
        "activity_count": int(row[2] or 0),
    }


async def _latest_baseline_event(
    db: AsyncSession, room_id: str, routine_id: str,
) -> ActivityEvent | None:
    if not _is_storable_id(room_id) or not _is_storable_id(routine_id):
        return None
    return (await db.execute(
        select(ActivityEvent).where(
            ActivityEvent.room_id == room_id,
            ActivityEvent.kind == "routine_run",
            ActivityEvent.subject_id == routine_id,
            ActivityEvent.status.in_(("dispatched", "quiet")),
        ).order_by(ActivityEvent.created_at.desc(), ActivityEvent.id).limit(1)
    )).scalars().first()


async def _runs_today(db: AsyncSession, room_id: str, routine_id: str, day_start: datetime) -> int:
    if not _is_storable_id(room_id) or not _is_storable_id(routine_id):
        return 0
    return int(await db.scalar(
        select(func.count()).select_from(ActivityEvent).where(
            ActivityEvent.room_id == room_id,
            ActivityEvent.kind == "routine_run",
            ActivityEvent.subject_id == routine_id,
            ActivityEvent.created_at >= day_start,
            ActivityEvent.created_at < day_start + timedelta(days=1),
        )
    ) or 0)


def _new_event(room: Room, routine_id: str, status: str, event_id: str, created_at: datetime) -> ActivityEvent:
    return ActivityEvent(
        id=event_id,
        room_id=room.id,
        actor_kind="system",
        actor_id=ACTOR_ID,
        kind="routine_run",
        app=None,
        status=status,
        subject_id=routine_id,
        stream_seq=None,
        reported_by=None,
        created_at=created_at,
    )


# ---------------------------------------------------------------------------
# One routine slot inside the caller's transaction (room row already locked)
# ---------------------------------------------------------------------------

async def process_routine(
    db: AsyncSession,
    room: Room,
    routine: dict,
    *,
    now: datetime,
    slot: datetime,
    manual: bool = False,
    actor_id: str | None = None,
) -> RoutineOutcome:
    """Run one due slot. Caller owns the transaction (and the room lock)."""
    from app.a2a.task_service import TaskService
    from app.chat.delivery_service import slug
    from app.chat.models import Message

    now = _aware(now)
    slot = _trunc_minute(slot)
    if not isinstance(routine, dict):
        return RoutineOutcome(status="skipped", routine_id="")
    routine_id = routine.get("id")
    if not _is_storable_id(routine_id):
        return RoutineOutcome(status="skipped", routine_id="")
    label = f"manual:{_aware(now).isoformat(timespec='seconds')}:{uuid.uuid4().hex[:8]}" if manual else slot_iso(slot)
    event_id = routine_event_id(room.id, routine_id, label)
    event_created_at = now if manual else slot

    # Idempotency short-circuit: same deterministic id + same payload = ran.
    existing = await db.get(ActivityEvent, event_id, populate_existing=True)
    if existing is not None:
        candidate = _new_event(room, routine_id, existing.status or "", event_id, event_created_at)
        if existing.same_payload(candidate):
            return RoutineOutcome(status="duplicate", routine_id=routine_id)
        return RoutineOutcome(status="duplicate", routine_id=routine_id)

    # Daily cap (scheduled runs only; manual test runs are explicit actions
    # but their events still count toward later scheduled caps).
    if not manual:
        day_start = slot.replace(hour=0, minute=0)
        raw_cap = routine.get("max_runs_per_day", DEFAULT_MAX_RUNS_PER_DAY)
        cap = raw_cap if type(raw_cap) is int and raw_cap >= 1 else 0
        if await _runs_today(db, room.id, routine_id, day_start) >= cap:
            db.add(_new_event(room, routine_id, "capped", event_id, event_created_at))
            await db.flush()
            return RoutineOutcome(status="capped", routine_id=routine_id)

    metadata_counts: dict | None = None
    if routine.get("mode") == "monitor":
        counts_now = await monitor_counts(db, room.id, now)
        baseline = await _latest_baseline_event(db, room.id, routine_id)
        if baseline is None:
            db.add(_new_event(room, routine_id, "quiet", event_id, event_created_at))
            await db.flush()
            return RoutineOutcome(status="quiet", routine_id=routine_id)
        baseline_counts = await monitor_counts(db, room.id, _aware(baseline.created_at))
        if counts_now == baseline_counts:
            db.add(_new_event(room, routine_id, "quiet", event_id, event_created_at))
            await db.flush()
            return RoutineOutcome(status="quiet", routine_id=routine_id)
        metadata_counts = counts_now
        prompt = MONITOR_PROMPT_TEMPLATE.format(**counts_now)
    else:
        prompt = render_prompt(
            effective_prompt_template(routine),
            room_name=room.name or "",
            slot_date=slot.date().isoformat(),
        )

    # Seat must still resolve at dispatch time; a vanished seat is a skipped
    # run with a ledger row, never a silent second channel.
    seat, agent = await _resolve_room_seat_agent(db, room.id, routine["seat_ref"])
    if seat is None or agent is None or agent.user_type != "agent" or not getattr(agent, "is_active", True):
        db.add(_new_event(room, routine_id, "skipped", event_id, event_created_at))
        await db.flush()
        return RoutineOutcome(status="skipped", routine_id=routine_id)

    sender = None
    if room.transport != "xmtp":
        sender = await _eligible_human_sender(db, room, actor_id)
        if sender is None:
            db.add(_new_event(room, routine_id, "skipped", event_id, event_created_at))
            await db.flush()
            return RoutineOutcome(status="skipped", routine_id=routine_id)

    metadata = {"routine_id": routine_id, "routine_slot": label, "mode": routine.get("mode")}
    if metadata_counts is not None:
        metadata["monitor_counts"] = metadata_counts

    event = _new_event(room, routine_id, "dispatched", event_id, event_created_at)
    db.add(event)
    await db.flush()

    frames: list = []
    task_id: str | None = None
    try:
        async with db.begin_nested():
            if room.transport == "xmtp":
                # Body never lands on the Hub: the task row carries an empty
                # query (same blanking the read paths apply) and no delivery
                # row, because delivery validation is hub-transport only.
                # The run payload travels the existing XMTP dispatch channel.
                task, _evt = await TaskService.create_task(
                    db, query="", target_agent=agent.username, source_agent="hub",
                    room_id=room.id, metadata=metadata,
                )
                task_id = task.id
            else:
                source = Message(
                    room_id=room.id, sender_id=sender.id, sender_type="human",
                    sender_name=sender.username, content=prompt, msg_type="text",
                )
                db.add(source)
                await db.flush()
                task, _evt = await TaskService.create_task(
                    db, query=prompt, target_agent=agent.username, source_agent="hub",
                    room_id=room.id, source_message_id=source.id, metadata=metadata,
                )
                task_id = task.id
                delivery = await ds.create_delivery(db, task, agent.id)
                frame = await ds.offer(db, delivery)
                if frame:
                    frames.append(("_agent_" + slug(agent.username), frame))
    except ds.DeliveryDenied:
        event.status = "skipped"
        await db.flush()
        return RoutineOutcome(status="skipped", routine_id=routine_id, frames=[])

    return RoutineOutcome(status="dispatched", routine_id=routine_id, frames=frames, task_id=task_id)
