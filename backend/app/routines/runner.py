"""Routine tick loop (Wave 128B), DeliverySweeper-shaped.

Each tick discovers rooms cheaply (id + settings_version only, capped),
reuses parsed definitions while the version is unchanged, and processes
each due room in its own transaction under the room-row lock (PostgreSQL)
or a per-room asyncio lock (SQLite). Frames are broadcast only after the
room transaction commits. Expired slots are skipped, never back-filled.
"""
from __future__ import annotations

import asyncio
import logging
import math
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.observability import metrics
from app.models.room import Room
from app.permissions.service import _is_storable_id
from app.routines.engine import GRACE, parse_routines, prev_slot, process_routine
from app.ws.connection_manager import connection_manager

logger = logging.getLogger(__name__)


class RoutineRunner:
    def __init__(self, session_factory, interval=30.0, pass_timeout=5.0, *, discovery_limit=500):
        if any(
            isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
            for value in (interval, pass_timeout)
        ):
            raise ValueError("Positive routine runner timings required")
        if interval <= 0 or pass_timeout <= 0:
            raise ValueError("Positive routine runner timings required")
        if type(discovery_limit) is not int or not 1 <= discovery_limit <= 10000:
            raise ValueError("Invalid routine runner discovery limit")
        self.session_factory = session_factory
        self.interval = interval
        self.pass_timeout = pass_timeout
        self.discovery_limit = discovery_limit
        self.task = None
        self._cache: dict[str, tuple[int, list[dict]]] = {}
        self._room_locks: dict[str, asyncio.Lock] = {}

    def _lock_for(self, room_id: str) -> asyncio.Lock:
        lock = self._room_locks.get(room_id)
        if lock is None:
            lock = asyncio.Lock()
            self._room_locks[room_id] = lock
        return lock

    async def run_once(self, now: datetime | None = None) -> dict:
        stamp = _normalize_stamp(now)
        summary = {"rooms": 0, "dispatched": 0, "quiet": 0, "capped": 0,
                   "skipped": 0, "duplicate": 0, "expired": 0, "errors": 0}
        async with self.session_factory() as db:
            rows = (await db.execute(
                select(Room.id, Room.settings_version)
                .where(Room.is_active.is_(True))
                .order_by(Room.id)
                .limit(self.discovery_limit)
            )).all()
        seen = {room_id for room_id, _v in rows}
        for stale in [rid for rid in self._cache if rid not in seen]:
            del self._cache[stale]
        for stale in [rid for rid in self._room_locks if rid not in seen and not self._room_locks[rid].locked()]:
            del self._room_locks[stale]

        for room_id, _version in rows:
            frames: list = []
            outcomes: dict[str, int] = {}
            try:
                async with self._lock_for(room_id):
                    async with self.session_factory() as db:
                        room = await self._load_room(db, room_id)
                        if room is None or not room.is_active:
                            continue
                        cached = self._cache.get(room_id)
                        if cached is not None and cached[0] == (room.settings_version or 0):
                            routines = cached[1]
                        else:
                            routines = parse_routines(room)
                        pending_cache = (room.settings_version or 0, routines)
                        due_any = False
                        for routine in routines:
                            if not routine.get("enabled", True):
                                continue
                            slot = prev_slot(routine["cadence"], stamp)
                            if stamp >= slot + GRACE:
                                summary["expired"] += 1
                                continue
                            due_any = True
                            outcome = await process_routine(
                                db, room, routine, now=stamp, slot=slot,
                            )
                            outcomes[outcome.status] = outcomes.get(outcome.status, 0) + 1
                            frames.extend(outcome.frames)
                        await db.commit()
                        for status, count in outcomes.items():
                            summary[status] = summary.get(status, 0) + count
                        self._cache[room_id] = pending_cache
                        if due_any:
                            summary["rooms"] += 1
            except asyncio.CancelledError:
                raise
            except Exception:
                summary["errors"] += 1
                metrics.increment("routine_runner.room_failures")
                logger.warning("Routine room pass failed; continuing tick")
                continue
            for channel, frame in frames:
                try:
                    await connection_manager.broadcast(channel, frame)
                except Exception:
                    logger.warning("Routine offer notification unavailable")
        metrics.increment("routine_runner.dispatched", value=summary["dispatched"])
        metrics.increment("routine_runner.quiet", value=summary["quiet"])
        metrics.increment("routine_runner.capped", value=summary["capped"])
        return summary

    async def _load_room(self, db: AsyncSession, room_id: str) -> Room | None:
        if not _is_storable_id(room_id):
            return None
        cached = self._cache.get(room_id)
        if db.get_bind().dialect.name == "postgresql":
            if cached is not None:
                version_row = (await db.execute(
                    select(Room.id, Room.settings_version).where(Room.id == room_id).with_for_update()
                )).first()
                if version_row is None:
                    return None
                if version_row[1] == cached[0]:
                    # Version unchanged: lock held, cached definitions stand.
                    return await db.get(Room, room_id, populate_existing=True)
            return (await db.execute(
                select(Room).where(Room.id == room_id).with_for_update()
            )).scalars().first()
        room = await db.get(Room, room_id, populate_existing=True)
        if room is not None and cached is not None and (room.settings_version or 0) == cached[0]:
            # SQLite: cached definitions are authoritative for this version;
            # the returned row is only used for name/transport/identity.
            return room
        return room

    def start(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._run(), name="room-routines")
        return self.task

    async def _run(self):
        while True:
            try:
                await asyncio.wait_for(self.run_once(), self.pass_timeout)
            except asyncio.CancelledError:
                raise
            except Exception:
                metrics.increment("routine_runner.failures")
                logger.warning("Routine tick failed or timed out; will retry")
            await asyncio.sleep(self.interval)

    async def stop(self):
        task, self.task = self.task, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def _normalize_stamp(now: datetime | None) -> datetime:
    if now is not None and not isinstance(now, datetime):
        raise ValueError("Invalid routine runner timestamp")
    stamp = now or datetime.now(timezone.utc)
    return stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
