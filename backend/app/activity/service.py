"""WP4/m2 activity service: safe-metadata ingest + signed checkpoint anchors.

Authorization model
-------------------
* helper token (``POST /helpers/me/activity*``): the helper's owner must hold
  owner/member role in every referenced room, and each event's ``actor_id``
  must be an identity the helper legitimately controls (its owner, itself,
  or one of its seats in that room).
* agent JWT (``POST /rooms/{id}/activity*``): the agent must hold membership
  or a live seat in the room and may only report actors that are its own
  identities.
* checkpoints additionally require an EIP-191 signature over the exact
  canonical ``MAPR1-LEDGER-CHECKPOINT`` payload the worker signs
  (workers/xmtp-member/src/activity.ts), and the recovered signer must be a
  room member's bound XMTP address or a live seat's XMTP address.

Monotonicity: per ``(room_id, stream_id)`` a lower ``head_seq`` than the
stored maximum is a rollback (409); the same ``head_seq`` with a different
``head_hash`` is a chain conflict (409); an identical head is an idempotent
duplicate (200).
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import DateTime, Integer, String, and_, case, func, literal, or_, select, true, tuple_, union_all
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.a2a.models import A2ATask, TaskEvent
from app.activity.models import ActivityCheckpoint, ActivityEvent
from app.activity.schemas import (
    ActivityFeed,
    ActivityItem,
    CheckpointView,
    SafeActivityEventIn,
    SignedCheckpointIn,
)
from app.permissions.service import ensure_room_role, get_room_access
from app.approval.models import Approval
from app.core.eip191 import normalize_address, recover_signer
from app.core.tagged_union import tagged_select, union_column_types
from app.core.timestamps import as_utc
from app.helper.models import AgentSeat, HelperDevice
from app.helper.service_common import (
    _check_owner_member_role_under_room_lock,
    _lock_helper_for_seat_lifecycle,
    _reject_helper,
)
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

CHECKPOINT_PREFIX = "MAPR1-LEDGER-CHECKPOINT "


def _now() -> datetime:
    return datetime.now(timezone.utc)


# SQLite has no row locks, so first-stream ownership claims need an in-process
# critical section keyed by (room_id, stream_id).  Entries are refcounted and
# dropped when the last holder releases, keeping the registry bounded by the
# number of streams actually being claimed.
_first_stream_locks: dict[tuple[str, str], asyncio.Lock] = {}
_first_stream_refs: dict[tuple[str, str], int] = {}
_first_stream_guard = asyncio.Lock()


async def _claim_first_stream_locks(
    db: AsyncSession, keys: Iterable[tuple[str, str]]
) -> list[tuple[tuple[str, str], asyncio.Lock]]:
    """Acquire per-stream locks on SQLite only; PG room locks already serialize."""
    if db.get_bind().dialect.name == "postgresql":
        return []
    acquired: list[tuple[tuple[str, str], asyncio.Lock]] = []
    for key in sorted(dict.fromkeys(keys)):
        async with _first_stream_guard:
            lock = _first_stream_locks.get(key)
            if lock is None:
                lock = asyncio.Lock()
                _first_stream_locks[key] = lock
            _first_stream_refs[key] = _first_stream_refs.get(key, 0) + 1
        await lock.acquire()
        acquired.append((key, lock))
    return acquired


async def _release_first_stream_locks(
    acquired: list[tuple[tuple[str, str], asyncio.Lock]],
) -> None:
    for key, lock in reversed(acquired):
        lock.release()
        async with _first_stream_guard:
            remaining = _first_stream_refs.get(key, 1) - 1
            if remaining <= 0:
                _first_stream_refs.pop(key, None)
                if _first_stream_locks.get(key) is lock:
                    _first_stream_locks.pop(key, None)
            else:
                _first_stream_refs[key] = remaining


async def _lock_helper_or_reject(db: AsyncSession, helper: HelperDevice) -> HelperDevice:
    locked_helper = await _lock_helper_for_seat_lifecycle(db, helper.id)
    if locked_helper is None or locked_helper.revoked_at is not None:
        _reject_helper()
    return locked_helper


def _iso(dt: Optional[datetime]) -> Optional[str]:
    dt = as_utc(dt)
    return dt.isoformat() if dt is not None else None


def checkpoint_message(cp: SignedCheckpointIn) -> str:
    """Rebuild the exact EIP-191 message signed by the worker.

    ``canonicalStringify`` in workers canonical.ts is ``JSON.stringify``
    with recursively sorted object keys; for this flat payload the Python
    equivalent is ``json.dumps(sort_keys=True, separators=(",", ":"),
    ensure_ascii=False)`` — compact separators, UTF-8 output like JS.
    """
    canonical = json.dumps(
        cp.signed_payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return CHECKPOINT_PREFIX + canonical


def verify_checkpoint_signature(cp: SignedCheckpointIn) -> str:
    """Return the normalized signer address; 422 when the proof is forged."""
    claimed = normalize_address(cp.signer)
    recovered = recover_signer(checkpoint_message(cp), cp.signature)
    if recovered != claimed:
        raise HTTPException(422, "Signature does not match the claimed signer")
    return claimed


# ── room & actor authorization ──────────────────────────────────────────

async def _active_room(db: AsyncSession, room_id: str) -> Room:
    room = await db.get(Room, room_id)
    if room is None or not room.is_active:
        raise HTTPException(404, "Room not found")
    return room


async def _helper_room_access(
    db: AsyncSession, helper: HelperDevice, room_id: str
) -> RoomPermission:
    """Helper may report only into rooms where its owner is owner/member."""
    statement = select(RoomPermission).where(
        RoomPermission.room_id == room_id,
        RoomPermission.user_id == helper.owner_user_id,
    )
    if db.get_bind().dialect.name == "postgresql":
        statement = statement.with_for_update()
    perm = (await db.execute(statement)).scalar_one_or_none()
    if perm is None or perm.role not in ("owner", "member"):
        raise HTTPException(403, "Helper owner is not a member of this room")
    await _active_room(db, room_id)
    return perm


async def _helper_actor_ids(
    db: AsyncSession,
    helper: HelperDevice,
    room_id: str,
    owner_xmtp_address: Optional[str],
) -> set[str]:
    """Identities a helper may legitimately report as actors in a room."""
    allowed = {helper.owner_user_id.lower(), helper.id.lower()}
    if owner_xmtp_address:
        allowed.add(owner_xmtp_address.lower())
    seats = (
        await db.execute(
            select(AgentSeat).where(
                AgentSeat.helper_id == helper.id, AgentSeat.room_id == room_id
            )
        )
    ).scalars().all()
    for seat in seats:
        for value in (seat.id, seat.agent_user_id, seat.agent_key, seat.xmtp_address):
            if value:
                allowed.add(value.lower())
    return allowed


def _pg_row_lock(db: AsyncSession, statement):
    if db.get_bind().dialect.name == "postgresql":
        return statement.with_for_update()
    return statement


async def _require_agent_owner_available(db: AsyncSession, agent: User, room_id: str) -> None:
    """Agent writes need a live human sponsor who is still owner/member."""
    owner_user_id = agent.owner_user_id
    if owner_user_id is None:
        raise HTTPException(403, "Agent owner unavailable")
    owner = await db.get(User, owner_user_id, populate_existing=True)
    if owner is None or owner.user_type != "human" or not owner.is_active:
        raise HTTPException(403, "Agent owner unavailable")
    await _check_owner_member_role_under_room_lock(db, room_id, owner_user_id)


async def _agent_room_access(
    db: AsyncSession, agent: User, room_id: str
) -> list[AgentSeat]:
    """Agent may report only where it has membership or a live seat."""
    await db.execute(_pg_row_lock(db, select(Room.id).where(Room.id == room_id)))
    perm = (await db.execute(_pg_row_lock(db, select(RoomPermission).where(
        RoomPermission.room_id == room_id,
        RoomPermission.user_id == agent.id,
    )))).scalar_one_or_none()
    seats = (await db.execute(select(AgentSeat).where(
        AgentSeat.room_id == room_id,
        AgentSeat.agent_user_id == agent.id,
        AgentSeat.removed_at.is_(None),
    ))).scalars().all()
    if perm is None and not seats:
        raise HTTPException(403, "Agent is not a member of this room")
    await _active_room(db, room_id)
    if seats and all(s.paused_at is not None for s in seats):
        raise HTTPException(403, "Agent seat is paused")
    await _require_agent_owner_available(db, agent, room_id)
    return seats


def _agent_actor_ids(agent: User, perm_address: Optional[str], seats: Iterable[AgentSeat]) -> set[str]:
    allowed = {agent.id.lower()}
    if agent.username:
        allowed.add(agent.username.lower())
    if perm_address:
        allowed.add(perm_address.lower())
    for seat in seats:
        for value in (seat.id, seat.agent_user_id, seat.agent_key, seat.xmtp_address):
            if value:
                allowed.add(value.lower())
    return allowed


def _actor_allowed(actor_kind: str, actor_id: str, allowed: set[str]) -> bool:
    if actor_kind == "system" and actor_id.lower() == "system":
        return True
    return actor_id.lower() in allowed


async def _helper_checkpoint_signers(
    db: AsyncSession,
    helper: HelperDevice,
    room_id: str,
    owner_xmtp_address: Optional[str],
) -> set[str]:
    """Allowed signer addresses for helper checkpoints in ``room_id``.

    Excludes paused/removed seats and viewer-role members so read-only members
    or foreign seats cannot forge or hijack checkpoint anchors.
    """
    signers: set[str] = set()
    seat_addrs = (
        await db.execute(
            select(AgentSeat.xmtp_address).where(
                AgentSeat.helper_id == helper.id,
                AgentSeat.room_id == room_id,
                AgentSeat.removed_at.is_(None),
                AgentSeat.paused_at.is_(None),
            )
        )
    ).scalars().all()
    for addr in seat_addrs:
        if addr:
            signers.add(addr.lower())
    if owner_xmtp_address:
        signers.add(owner_xmtp_address.lower())
    return signers


async def _agent_checkpoint_signers(
    db: AsyncSession, agent: User, room_id: str, seats: list[AgentSeat]
) -> set[str]:
    """Allowed signer addresses for agent checkpoints in ``room_id``."""
    signers: set[str] = set()
    active_seats = [s for s in seats if s.paused_at is None]
    for s in active_seats:
        if s.xmtp_address:
            signers.add(s.xmtp_address.lower())
    user_ids: set[str] = {agent.id}
    if agent.owner_user_id:
        user_ids.add(agent.owner_user_id)
    helper_ids = {s.helper_id for s in active_seats if s.helper_id}
    if helper_ids:
        helper_owners = (
            await db.execute(
                select(HelperDevice.owner_user_id).where(HelperDevice.id.in_(helper_ids))
            )
        ).scalars().all()
        for owner_id in helper_owners:
            if owner_id:
                user_ids.add(owner_id)
    perm_addrs = (
        await db.execute(
            select(RoomPermission.xmtp_address).where(
                RoomPermission.room_id == room_id,
                RoomPermission.user_id.in_(user_ids),
                RoomPermission.role.in_(("owner", "member")),
            )
        )
    ).scalars().all()
    for addr in perm_addrs:
        if addr:
            signers.add(addr.lower())
    return signers


# ── ingest: events ──────────────────────────────────────────────────────

def _event_from_wire(ev: SafeActivityEventIn, reported_by: str | None) -> ActivityEvent:
    return ActivityEvent(
        id=ev.id,
        room_id=ev.room_id,
        actor_kind=ev.actor_kind,
        actor_id=ev.actor_id,
        kind=ev.kind,
        app=ev.app,
        status=ev.status,
        subject_id=ev.subject_id,
        stream_seq=ev.stream_seq,
        reported_by=reported_by,
        created_at=as_utc(ev.created_at),
    )


async def _ingest_one_event(
    db: AsyncSession, ev: SafeActivityEventIn, reported_by: str, known: dict[str, ActivityEvent] | None = None
) -> bool:
    """Insert one event; returns False when it was an identical duplicate.

    The ``id`` column is the uploader-generated idempotency key: a repeat of
    the same row is a no-op, the same id with different content is a 409.
    Batch callers preload existing rows into ``known`` so this stays a dict
    lookup plus one flush; the direct ``db.get`` path remains for standalone
    callers without a preload.
    """
    candidate = _event_from_wire(ev, None)
    if known is not None and ev.id in known:
        if not known[ev.id].same_payload(_event_from_wire(ev, None)):
            raise HTTPException(409, "Event id already used with different content")
        return False
    existing = await db.get(ActivityEvent, ev.id) if known is None else None
    if existing is not None:
        if not existing.same_payload(_event_from_wire(ev, None)):
            raise HTTPException(409, "Event id already used with different content")
        return False
    if known is not None:
        known[ev.id] = candidate
    db.add(_event_from_wire(ev, reported_by))
    try:
        # Flush now so a duplicate id inside the same batch — or one another
        # transaction committed meanwhile — surfaces here, not at commit.
        await db.flush()
    except IntegrityError:
        # Batches are atomic: roll the whole thing back and let the caller
        # retry; the idempotent re-post then converges to duplicates.
        await db.rollback()
        raise HTTPException(
            409, "Concurrent activity write conflicted; retry the batch"
        ) from None
    return True


async def _preload_events(db: AsyncSession, events: list[SafeActivityEventIn]) -> dict[str, ActivityEvent]:
    """One IN query for existing rows (batch duplicate detection)."""
    if not events:
        return {}
    return {
        row.id: row
        for row in (await db.execute(
            select(ActivityEvent).where(ActivityEvent.id.in_([ev.id for ev in events]))
        )).scalars().all()
    }


async def ingest_events_for_helper(
    db: AsyncSession, helper: HelperDevice, events: list[SafeActivityEventIn]
) -> tuple[int, int]:
    """Batch-ingest helper-reported events; whole batch fails on first 4xx."""
    helper = await _lock_helper_or_reject(db, helper)
    await _lock_rooms_sorted(db, (ev.room_id for ev in events))
    # Preload actor-id allowlists per referenced room (bounded by MAX_BATCH).
    allowlists: dict[str, set[str]] = {}
    for ev in events:
        if ev.room_id not in allowlists:
            permission = await _helper_room_access(db, helper, ev.room_id)
            allowlists[ev.room_id] = await _helper_actor_ids(
                db, helper, ev.room_id, permission.xmtp_address
            )
    known = await _preload_events(db, events)
    accepted = duplicates = 0
    for ev in events:
        if not _actor_allowed(ev.actor_kind, ev.actor_id, allowlists[ev.room_id]):
            raise HTTPException(403, "actor_id does not belong to this helper")
        if await _ingest_one_event(db, ev, reported_by=helper.id, known=known):
            accepted += 1
        else:
            duplicates += 1
    await db.commit()
    return accepted, duplicates


async def ingest_events_for_agent(
    db: AsyncSession,
    agent: User,
    room_id: str,
    events: list[SafeActivityEventIn],
) -> tuple[int, int]:
    seats = await _agent_room_access(db, agent, room_id)
    perm = (
        await db.execute(
            select(RoomPermission.xmtp_address).where(
                RoomPermission.room_id == room_id,
                RoomPermission.user_id == agent.id,
            )
        )
    ).scalar_one_or_none()
    allowed = _agent_actor_ids(agent, perm, seats)
    known = await _preload_events(db, events)
    accepted = duplicates = 0
    for ev in events:
        if ev.room_id != room_id:
            raise HTTPException(403, "Event room_id does not match the request path")
        if not _actor_allowed(ev.actor_kind, ev.actor_id, allowed):
            raise HTTPException(403, "actor_id does not belong to this agent")
        if await _ingest_one_event(db, ev, reported_by=agent.id, known=known):
            accepted += 1
        else:
            duplicates += 1
    await db.commit()
    return accepted, duplicates


# ── ingest: signed ledger checkpoints ───────────────────────────────────

def _require_same_head_metadata(existing: ActivityCheckpoint, cp: SignedCheckpointIn) -> None:
    if (
        existing.entry_count != cp.entry_count
        or as_utc(existing.checkpoint_at) != as_utc(cp.checkpoint_at())
    ):
        raise HTTPException(
            409, "Conflicting signed metadata for the same ledger head"
        )


async def _ingest_one_checkpoint(
    db: AsyncSession,
    cp: SignedCheckpointIn,
    *,
    signer_address: str,
    reported_by: str,
    state: dict | None = None,
) -> bool:
    """Insert one verified checkpoint honoring stream ownership & monotonicity.

    Batch callers pass a preloaded ``state`` (one bounded query for all
    referenced ``(room, stream)`` pairs) so ownership/max/same-seq checks are
    dict lookups;
    standalone callers keep the original three reads.
    """
    if state is not None:
        existing_signer = state["signer"]
        latest_seq = state["max_seq"]
        same_seq = state["by_seq"].get(cp.head_seq)
    else:
        existing_signer = await db.scalar(
            select(ActivityCheckpoint.signer_address)
            .where(
                ActivityCheckpoint.room_id == cp.room_id,
                ActivityCheckpoint.stream_id == cp.stream_id,
            )
            .limit(1)
        )
        latest_seq = await db.scalar(
            select(func.max(ActivityCheckpoint.head_seq)).where(
                ActivityCheckpoint.room_id == cp.room_id,
                ActivityCheckpoint.stream_id == cp.stream_id,
            )
        )
        same_seq = (
            await db.execute(
                select(ActivityCheckpoint).where(
                    ActivityCheckpoint.room_id == cp.room_id,
                    ActivityCheckpoint.stream_id == cp.stream_id,
                    ActivityCheckpoint.head_seq == cp.head_seq,
                )
            )
        ).scalar_one_or_none()
    if existing_signer is not None and existing_signer.lower() != signer_address.lower():
        raise HTTPException(
            403,
            "Checkpoint stream is owned by a different signer",
        )
    if latest_seq is not None and cp.head_seq < latest_seq:
        raise HTTPException(
            409,
            "Checkpoint head_seq regresses the anchored ledger head",
        )
    if same_seq is not None:
        if same_seq.head_hash == cp.head_hash:
            _require_same_head_metadata(same_seq, cp)
            return False  # identical signed anchor — idempotent duplicate
        raise HTTPException(
            409, "Conflicting head_hash for the same stream sequence"
        )
    db.add(row := ActivityCheckpoint(
        id=str(uuid.uuid4()),
        room_id=cp.room_id,
        stream_id=cp.stream_id,
        signer_address=signer_address,
        head_seq=cp.head_seq,
        head_hash=cp.head_hash,
        entry_count=cp.entry_count,
        signature=cp.signature,
        reported_by=reported_by,
        checkpoint_at=cp.checkpoint_at(),
        created_at=_now(),
    ))
    if state is not None:
        if state["signer"] is None:
            state["signer"] = signer_address
        state["max_seq"] = cp.head_seq if state["max_seq"] is None else max(state["max_seq"], cp.head_seq)
        state["by_seq"][cp.head_seq] = row
    try:
        await db.flush()
    except IntegrityError:
        # A concurrent insert won the (room_id, stream_id, head_seq) slot.
        # The batch is atomic: roll back and report a conflict — the idempotent
        # retry converges (identical anchors dedupe, divergent ones 409 again).
        await db.rollback()
        raise HTTPException(
            409, "Concurrent checkpoint write conflicted; retry the batch"
        ) from None
    return True


async def _lock_checkpoint_rooms(db: AsyncSession, room_ids: Iterable[str]) -> None:
    """Room rows (sorted, deduped) before RoomPermission — canonical order."""
    if db.get_bind().dialect.name != "postgresql":
        return
    for room_id in sorted(dict.fromkeys(room_ids)):
        await db.execute(select(Room.id).where(Room.id == room_id).with_for_update())


async def _lock_rooms_sorted(db: AsyncSession, room_ids: Iterable[str]) -> None:
    await _lock_checkpoint_rooms(db, room_ids)


async def _preload_checkpoint_states(
    db: AsyncSession, checkpoints: list[SignedCheckpointIn]
) -> dict[tuple[str, str], dict]:
    """One bounded query for ownership/max/same-seq state across all streams."""
    keys = sorted({(cp.room_id, cp.stream_id) for cp in checkpoints})
    states: dict[tuple[str, str], dict] = {
        key: {"signer": None, "max_seq": None, "by_seq": {}}
        for key in keys
    }
    if not keys:
        return states

    triples = sorted({
        (cp.room_id, cp.stream_id, cp.head_seq)
        for cp in checkpoints
    })
    summary = (
        select(
            ActivityCheckpoint.room_id,
            ActivityCheckpoint.stream_id,
            func.max(ActivityCheckpoint.signer_address).label("signer"),
            func.max(ActivityCheckpoint.head_seq).label("max_seq"),
        )
        .where(tuple_(ActivityCheckpoint.room_id, ActivityCheckpoint.stream_id).in_(keys))
        .group_by(ActivityCheckpoint.room_id, ActivityCheckpoint.stream_id)
        .subquery("checkpoint_stream_summary")
    )
    candidate = aliased(ActivityCheckpoint)
    rows = (await db.execute(
        select(
            summary.c.room_id,
            summary.c.stream_id,
            summary.c.signer,
            summary.c.max_seq,
            candidate,
        )
        .select_from(summary)
        .outerjoin(
            candidate,
            and_(
                candidate.room_id == summary.c.room_id,
                candidate.stream_id == summary.c.stream_id,
                or_(
                    candidate.head_seq == summary.c.max_seq,
                    tuple_(
                        candidate.room_id,
                        candidate.stream_id,
                        candidate.head_seq,
                    ).in_(triples),
                ),
            ),
        )
    )).all()
    for room_id, stream_id, signer, _max_seq, same_seq in rows:
        state = states[(room_id, stream_id)]
        state["signer"] = signer
        if same_seq is not None and same_seq.id is not None:
            state["by_seq"][same_seq.head_seq] = same_seq
    for key, state in states.items():
        by_seq = state["by_seq"]
        states[key] = {
            "signer": state["signer"],
            "max_seq": max(by_seq) if by_seq else None,
            "by_seq": by_seq,
        }
    return states


async def ingest_checkpoints_for_helper(
    db: AsyncSession, helper: HelperDevice, checkpoints: list[SignedCheckpointIn]
) -> tuple[int, int]:
    helper = await _lock_helper_or_reject(db, helper)
    await _lock_checkpoint_rooms(db, (cp.room_id for cp in checkpoints))
    acquired = await _claim_first_stream_locks(
        db, {(cp.room_id, cp.stream_id) for cp in checkpoints}
    )
    try:
        signers_by_room: dict[str, set[str]] = {}
        verified: list[tuple[SignedCheckpointIn, str]] = []
        for cp in checkpoints:
            if cp.room_id not in signers_by_room:
                permission = await _helper_room_access(db, helper, cp.room_id)
                signers_by_room[cp.room_id] = await _helper_checkpoint_signers(
                    db, helper, cp.room_id, permission.xmtp_address
                )
            signer = verify_checkpoint_signature(cp)
            if signer not in signers_by_room[cp.room_id]:
                raise HTTPException(403, "Checkpoint signer is not authorized for this helper")
            verified.append((cp, signer))
        states = await _preload_checkpoint_states(db, checkpoints)
        accepted = duplicates = 0
        for cp, signer in verified:
            if await _ingest_one_checkpoint(
                db, cp, signer_address=signer, reported_by=helper.id,
                state=states[(cp.room_id, cp.stream_id)],
            ):
                accepted += 1
            else:
                duplicates += 1
        await db.commit()
        return accepted, duplicates
    finally:
        await _release_first_stream_locks(acquired)


async def ingest_checkpoints_for_agent(
    db: AsyncSession,
    agent: User,
    room_id: str,
    checkpoints: list[SignedCheckpointIn],
) -> tuple[int, int]:
    await _lock_checkpoint_rooms(db, (room_id,))
    acquired = await _claim_first_stream_locks(
        db, {(cp.room_id, cp.stream_id) for cp in checkpoints}
    )
    try:
        seats = await _agent_room_access(db, agent, room_id)
        allowed_signers = await _agent_checkpoint_signers(db, agent, room_id, seats)
        verified: list[tuple[SignedCheckpointIn, str]] = []
        for cp in checkpoints:
            if cp.room_id != room_id:
                raise HTTPException(403, "Checkpoint room_id does not match the request path")
            signer = verify_checkpoint_signature(cp)
            if signer not in allowed_signers:
                raise HTTPException(403, "Checkpoint signer is not authorized for this agent")
            verified.append((cp, signer))
        states = await _preload_checkpoint_states(db, checkpoints)
        accepted = duplicates = 0
        for cp, signer in verified:
            if await _ingest_one_checkpoint(
                db, cp, signer_address=signer, reported_by=agent.id,
                state=states[(cp.room_id, cp.stream_id)],
            ):
                accepted += 1
            else:
                duplicates += 1
        await db.commit()
        return accepted, duplicates
    finally:
        await _release_first_stream_locks(acquired)


# ── merged read ─────────────────────────────────────────────────────────

_BATCHED_ACTIVITY_COLUMNS = union_column_types(
    ("room_id", String(36)),
    ("item_id", String(36)),
    ("actor_kind", String(16)),
    ("actor_id", String(128)),
    ("kind", String(64)),
    ("app", String(32)),
    ("status", String(32)),
    ("subject_id", String(64)),
    ("stream_seq", Integer()),
    ("reported_by", String(64)),
    ("created_at", DateTime(timezone=True)),
    ("title", String(256)),
)


def _split_filter(value: Optional[str]) -> Optional[set[str]]:
    if value is None:
        return None
    parts = {v.strip() for v in value.split(",") if v.strip()}
    return parts or None


async def batched_activity_summaries(
    db: AsyncSession,
    room_transports: dict[str, str],
    *,
    limit: int = 5,
) -> dict[str, list[ActivityItem]]:
    """Return per-room merged activity tails in one constant SQL query.

    ``room_transports`` must already be restricted to active rooms the caller
    may read. The helper is metadata-only by construction: it never selects
    task queries/results, task-event payloads, approval descriptions or any
    message body. Approval titles are emitted only for rooms whose transport
    is not XMTP, matching ``merged_activity_feed`` exactly.
    """
    room_ids = list(dict.fromkeys(room_transports))
    if not room_ids or limit <= 0:
        return {room_id: [] for room_id in room_ids}
    limit = min(limit, 200)

    plaintext_room_ids = [
        room_id for room_id, transport in room_transports.items()
        if transport != "xmtp"
    ]
    activity_select = tagged_select(_BATCHED_ACTIVITY_COLUMNS, "activity", {
        "room_id": ActivityEvent.room_id,
        "item_id": ActivityEvent.id,
        "actor_kind": ActivityEvent.actor_kind,
        "actor_id": ActivityEvent.actor_id,
        "kind": ActivityEvent.kind,
        "app": ActivityEvent.app,
        "status": ActivityEvent.status,
        "subject_id": ActivityEvent.subject_id,
        "stream_seq": ActivityEvent.stream_seq,
        "reported_by": ActivityEvent.reported_by,
        "created_at": ActivityEvent.created_at,
    }).select_from(ActivityEvent)
    task_event_select = tagged_select(_BATCHED_ACTIVITY_COLUMNS, "task_event", {
        "room_id": A2ATask.room_id,
        "item_id": TaskEvent.id,
        "actor_kind": literal("agent"),
        "actor_id": A2ATask.source_agent,
        "kind": TaskEvent.event_type,
        "status": A2ATask.status,
        "subject_id": A2ATask.id,
        "stream_seq": TaskEvent.event_seq,
        "created_at": TaskEvent.created_at,
    }).select_from(TaskEvent).join(A2ATask, TaskEvent.task_id == A2ATask.id)
    approval_select = tagged_select(_BATCHED_ACTIVITY_COLUMNS, "approval", {
        "room_id": Approval.room_id,
        "item_id": Approval.id,
        "actor_kind": User.user_type,
        "actor_id": Approval.requestor_id,
        "kind": literal("approval"),
        "status": Approval.status,
        "subject_id": Approval.id,
        "reported_by": Approval.decided_by,
        "created_at": Approval.created_at,
        "title": case((Approval.room_id.in_(plaintext_room_ids), Approval.title), else_=None),
    }).select_from(Approval).outerjoin(User, Approval.requestor_id == User.id)

    if db.get_bind().dialect.name == "postgresql":
        activity_select = activity_select.where(ActivityEvent.room_id.in_(room_ids))
        approval_select = approval_select.where(Approval.room_id.in_(room_ids))
        task_rows = select(
            A2ATask.id.label("task_id"),
            A2ATask.room_id.label("task_room_id"),
            A2ATask.source_agent.label("task_source_agent"),
            A2ATask.status.label("task_status"),
        ).where(
            A2ATask.room_id.in_(room_ids)
        ).subquery("batched_task_rows")
        task_events = select(
            TaskEvent.id.label("item_id"),
            TaskEvent.event_type.label("event_type"),
            TaskEvent.event_seq.label("event_seq"),
            TaskEvent.created_at.label("created_at"),
        ).where(
            TaskEvent.task_id == task_rows.c.task_id
        ).order_by(
            TaskEvent.created_at.desc(), TaskEvent.id
        ).limit(limit).lateral("batched_task_events")
        task_event_select = tagged_select(_BATCHED_ACTIVITY_COLUMNS, "task_event", {
            "room_id": task_rows.c.task_room_id,
            "item_id": task_events.c.item_id,
            "actor_kind": literal("agent"),
            "actor_id": task_rows.c.task_source_agent,
            "kind": task_events.c.event_type,
            "status": task_rows.c.task_status,
            "subject_id": task_rows.c.task_id,
            "stream_seq": task_events.c.event_seq,
            "created_at": task_events.c.created_at,
        }).select_from(task_rows).join(task_events, true())
    else:
        activity_select = activity_select.where(ActivityEvent.room_id.in_(room_ids))
        task_event_select = task_event_select.where(A2ATask.room_id.in_(room_ids))
        approval_select = approval_select.where(Approval.room_id.in_(room_ids))

    combined = union_all(activity_select, task_event_select, approval_select).subquery("batched_activity_rows")
    ranked = select(
        *combined.c,
        func.row_number().over(
            partition_by=(combined.c.section, combined.c.room_id),
            order_by=(combined.c.created_at.desc(), combined.c.item_id.desc()),
        ).label("source_rank"),
    ).subquery("batched_activity_ranked")
    activity_rows = (await db.execute(
        select(ranked)
        .where(ranked.c.source_rank <= limit)
        .order_by(ranked.c.room_id, ranked.c.section, ranked.c.source_rank)
    )).mappings().all()

    grouped: dict[str, list[ActivityItem]] = {room_id: [] for room_id in room_ids}
    for row in activity_rows:
        if row["section"] == "activity":
            grouped[row["room_id"]].append(ActivityItem(
                id=f"evt:{row['item_id']}",
                source="activity",
                actor_kind=row["actor_kind"],
                actor_id=row["actor_id"],
                kind=row["kind"],
                app=row["app"],
                status=row["status"],
                subject_id=row["subject_id"],
                stream_seq=row["stream_seq"],
                reported_by=row["reported_by"],
                created_at=_iso(row["created_at"]),
            ))
        elif row["section"] == "task_event":
            grouped[row["room_id"]].append(ActivityItem(
                id=f"task_event:{row['item_id']}",
                source="task_event",
                actor_kind="agent",
                actor_id=row["actor_id"],
                kind=row["kind"],
                status=row["status"],
                subject_id=row["subject_id"],
                stream_seq=row["stream_seq"],
                created_at=_iso(row["created_at"]),
            ))
        else:
            plaintext_room = room_transports.get(row["room_id"]) != "xmtp"
            grouped[row["room_id"]].append(ActivityItem(
                id=f"approval:{row['item_id']}",
                source="approval",
                actor_kind=row["actor_kind"] or "agent",
                actor_id=row["actor_id"],
                kind="approval",
                status=row["status"],
                subject_id=row["item_id"],
                reported_by=row["reported_by"],
                created_at=_iso(row["created_at"]),
                title=row["title"] if plaintext_room else None,
            ))

    for room_id, items in grouped.items():
        items.sort(key=lambda item: (item.created_at or "", item.id), reverse=True)
        grouped[room_id] = items[:limit]
    return grouped


_MERGED_FEED_COLUMNS = union_column_types(
    ("feed_section", String()),
    ("room_id", String()),
    ("item_id", String()),
    ("actor_kind", String()),
    ("actor_id", String()),
    ("kind", String()),
    ("app", String()),
    ("status", String()),
    ("subject_id", String()),
    ("stream_seq", Integer()),
    ("reported_by", String()),
    ("title", String()),
    ("created_at", DateTime(timezone=True)),
    ("cp_id", ActivityCheckpoint.id.type),
    ("cp_stream_id", ActivityCheckpoint.stream_id.type),
    ("cp_signer_address", ActivityCheckpoint.signer_address.type),
    ("cp_head_seq", ActivityCheckpoint.head_seq.type),
    ("cp_head_hash", ActivityCheckpoint.head_hash.type),
    ("cp_entry_count", ActivityCheckpoint.entry_count.type),
    ("cp_signature", ActivityCheckpoint.signature.type),
    ("cp_reported_by", ActivityCheckpoint.reported_by.type),
    ("cp_checkpoint_at", ActivityCheckpoint.checkpoint_at.type),
    ("cp_created_at", ActivityCheckpoint.created_at.type),
)


def _merged_feed_statement(limited_activity, ranked_checkpoints, cp_filter=None):
    activity_part = tagged_select(_MERGED_FEED_COLUMNS, "activity_item", {
        "feed_section": limited_activity.c.section,
        "room_id": limited_activity.c.room_id,
        "item_id": limited_activity.c.item_id,
        "actor_kind": limited_activity.c.actor_kind,
        "actor_id": limited_activity.c.actor_id,
        "kind": limited_activity.c.kind,
        "app": limited_activity.c.app,
        "status": limited_activity.c.status,
        "subject_id": limited_activity.c.subject_id,
        "stream_seq": limited_activity.c.stream_seq,
        "reported_by": limited_activity.c.reported_by,
        "title": limited_activity.c.title,
        "created_at": limited_activity.c.created_at,
    }).select_from(limited_activity)
    checkpoint_part = tagged_select(_MERGED_FEED_COLUMNS, "checkpoint", {
        "cp_id": ranked_checkpoints.c.id,
        "cp_stream_id": ranked_checkpoints.c.stream_id,
        "cp_signer_address": ranked_checkpoints.c.signer_address,
        "cp_head_seq": ranked_checkpoints.c.head_seq,
        "cp_head_hash": ranked_checkpoints.c.head_hash,
        "cp_entry_count": ranked_checkpoints.c.entry_count,
        "cp_signature": ranked_checkpoints.c.signature,
        "cp_reported_by": ranked_checkpoints.c.reported_by,
        "cp_checkpoint_at": ranked_checkpoints.c.checkpoint_at,
        "cp_created_at": ranked_checkpoints.c.created_at,
    }).select_from(ranked_checkpoints).where(
        cp_filter if cp_filter is not None else ranked_checkpoints.c.stream_rank == 1
    )
    return union_all(activity_part, checkpoint_part)


def _activity_common_from_row(row) -> dict:
    prefix = {"activity": "evt:", "task_event": "task_event:", "approval": "approval:"}[row.feed_section]
    return {
        "id": prefix + row.item_id, "source": row.feed_section,
        "actor_kind": row.actor_kind or "agent", "actor_id": row.actor_id,
        "kind": row.kind, "app": row.app, "status": row.status,
        "subject_id": row.subject_id, "stream_seq": row.stream_seq,
        "reported_by": row.reported_by, "created_at": _iso(row.created_at),
    }


def _checkpoint_view_from_row(row) -> CheckpointView:
    return CheckpointView(
        id=row.cp_id,
        stream_id=row.cp_stream_id,
        signer_address=row.cp_signer_address,
        head_seq=row.cp_head_seq,
        head_hash=row.cp_head_hash,
        entry_count=row.cp_entry_count,
        signature=row.cp_signature,
        reported_by=row.cp_reported_by,
        checkpoint_at=_iso(row.cp_checkpoint_at) or "",
        created_at=_iso(row.cp_created_at) or "",
    )


async def merged_activity_feed(
    db: AsyncSession,
    user: User,
    room_id: str,
    *,
    actor: Optional[str] = None,
    app: Optional[str] = None,
    kinds: Optional[set[str]] = None,
    statuses: Optional[set[str]] = None,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
    limit: int = 100,
) -> ActivityFeed:
    """Merge m2 events + Hub task_events + approvals + latest checkpoints.

    XMTP rooms get strictly safe metadata: approval titles/descriptions,
    task queries/results and task-event payloads are NEVER emitted there —
    chat content must not leak into the Hub activity feed. Hub-cleartext
    rooms expose only the approval title (already visible via the approvals
    API to any member); description/query/payload stay out regardless.
    """
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    room, permission = await get_room_access(room_id, user, db)
    ensure_room_role(room, permission, min_role="viewer")
    plaintext_room = room.transport != "xmtp"
    since = as_utc(since)
    until = as_utc(until)

    activity_q = tagged_select(_BATCHED_ACTIVITY_COLUMNS, "activity", {
        "room_id": ActivityEvent.room_id,
        "item_id": ActivityEvent.id,
        "actor_kind": ActivityEvent.actor_kind,
        "actor_id": ActivityEvent.actor_id,
        "kind": ActivityEvent.kind,
        "app": ActivityEvent.app,
        "status": ActivityEvent.status,
        "subject_id": ActivityEvent.subject_id,
        "stream_seq": ActivityEvent.stream_seq,
        "reported_by": ActivityEvent.reported_by,
        "created_at": ActivityEvent.created_at,
    }).select_from(ActivityEvent).where(ActivityEvent.room_id == room_id)
    if since is not None:
        activity_q = activity_q.where(ActivityEvent.created_at >= since)
    if until is not None:
        activity_q = activity_q.where(ActivityEvent.created_at <= until)
    if actor:
        activity_q = activity_q.where(func.lower(ActivityEvent.actor_id) == actor.lower())
    if app:
        activity_q = activity_q.where(ActivityEvent.app == app)
    if kinds:
        activity_q = activity_q.where(ActivityEvent.kind.in_(kinds))
    if statuses:
        activity_q = activity_q.where(ActivityEvent.status.in_(statuses))
    branches = [activity_q]

    # Hub task audit events — payload JSON is never emitted.
    if not app:
        task_q = tagged_select(_BATCHED_ACTIVITY_COLUMNS, "task_event", {
            "room_id": A2ATask.room_id,
            "item_id": TaskEvent.id,
            "actor_kind": literal("agent"),
            "actor_id": A2ATask.source_agent,
            "kind": TaskEvent.event_type,
            "status": A2ATask.status,
            "subject_id": A2ATask.id,
            "stream_seq": TaskEvent.event_seq,
            "created_at": TaskEvent.created_at,
        }).select_from(TaskEvent).join(A2ATask, TaskEvent.task_id == A2ATask.id).where(
            A2ATask.room_id == room_id
        )
        if since is not None:
            task_q = task_q.where(TaskEvent.created_at >= since)
        if until is not None:
            task_q = task_q.where(TaskEvent.created_at <= until)
        if actor:
            task_q = task_q.where(func.lower(A2ATask.source_agent) == actor.lower())
        if kinds:
            task_q = task_q.where(TaskEvent.event_type.in_(kinds))
        if statuses:
            task_q = task_q.where(A2ATask.status.in_(statuses))
        branches.append(task_q)

    # Hub approvals — description is never emitted; title only for non-XMTP.
    include_approvals = not app and (kinds is None or "approval" in kinds)
    if include_approvals:
        approval_expressions = {
            "room_id": Approval.room_id, "item_id": Approval.id, "actor_kind": User.user_type,
            "actor_id": Approval.requestor_id, "kind": literal("approval"), "status": Approval.status,
            "subject_id": Approval.id, "reported_by": Approval.decided_by, "created_at": Approval.created_at,
        }
        if plaintext_room:
            approval_expressions["title"] = Approval.title
        approval_q = tagged_select(
            _BATCHED_ACTIVITY_COLUMNS, "approval", approval_expressions
        ).select_from(Approval).outerjoin(User, Approval.requestor_id == User.id).where(Approval.room_id == room_id)
        if since is not None: approval_q = approval_q.where(Approval.created_at >= since)
        if until is not None: approval_q = approval_q.where(Approval.created_at <= until)
        if actor:
            lowered = actor.lower()
            approval_q = approval_q.where(or_(func.lower(Approval.requestor_id) == lowered, func.lower(Approval.decided_by) == lowered))
        if statuses: approval_q = approval_q.where(Approval.status.in_(statuses))
        branches.append(approval_q)

    merged = branches[0] if len(branches) == 1 else union_all(*branches)
    combined = merged.subquery("merged_activity_rows")
    sort_id = case(
        (combined.c.section == "activity", literal("evt:") + combined.c.item_id),
        (combined.c.section == "task_event", literal("task_event:") + combined.c.item_id),
        else_=literal("approval:") + combined.c.item_id,
    )
    limited_activity = select(combined).order_by(combined.c.created_at.desc(), sort_id.desc()).limit(limit).subquery()
    ranked_checkpoints = select(
        ActivityCheckpoint,
        func.row_number().over(
            partition_by=ActivityCheckpoint.stream_id,
            order_by=(ActivityCheckpoint.head_seq.desc(), ActivityCheckpoint.created_at.desc(), ActivityCheckpoint.id.desc()),
        ).label("stream_rank"),
    ).where(ActivityCheckpoint.room_id == room_id).subquery()
    cp_latest = ranked_checkpoints.c.stream_rank == 1
    feed_rows = (await db.execute(_merged_feed_statement(limited_activity, ranked_checkpoints, cp_latest))).all()
    items: list[ActivityItem] = []
    checkpoints: list[CheckpointView] = []
    for row in feed_rows:
        if row.section == "checkpoint":
            checkpoints.append(_checkpoint_view_from_row(row))
            continue
        common = _activity_common_from_row(row)
        if row.feed_section == "approval":
            approval = row
            items.append(ActivityItem(**common, title=approval.title if plaintext_room else None,))
        else:
            items.append(ActivityItem(**common))
    items.sort(key=lambda i: (i.created_at or "", i.id), reverse=True)
    checkpoints.sort(key=lambda c: c.stream_id)
    return ActivityFeed(room_id=room_id, items=items, checkpoints=checkpoints, count=len(items))
