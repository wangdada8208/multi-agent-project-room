"""Idempotent retention and crash-recovery contracts.

These functions are safe to rerun after a crash at any point.  Dry runs never
write to the database or filesystem and return the actions that a real run
would take.  Room soft-delete retention starts at the first reconciliation
run that observes ``is_active = false`` because the Room model has no reliable
deletion timestamp; this deliberately errs toward retaining data.
"""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import ActivityEvent
from app.config import get_settings
from app.core.database import Base
from app.core.timestamps import as_utc
from app.files.models import RoomFile
from app.files.storage import (
    UPLOAD_DIR,
    finalize_upload,
    safe_child_path,
    scan_upload_tree,
    stored_name_from_temp,
)
from app.models.analytics import AnalyticsEvent
from app.models.room import Room

ROOM_SOFT_DELETE_OBSERVED_KIND = "room_soft_delete_observed"
RETENTION_ACTOR_ID = "hub-retention"
_DETAIL_LIMIT = 500

_DIRECT_ROOM_TABLE_ORDER = (
    "revocation_intents",
    "action_grants",
    "a2a_tasks",
    "agent_seats",
    "approvals",
    "messages",
    "room_invites",
    "room_files",
    "activity_events",
    "activity_checkpoints",
    "analytics_events",
    "helper_codes",
    "knowledge_docs",
    "room_permissions",
    "room_presences",
)


@dataclass
class FileReconciliationReport:
    dry_run: bool
    grace_seconds: int
    completed_uploads: list[str] = field(default_factory=list)
    deleted_temp_files: list[str] = field(default_factory=list)
    deleted_orphan_files: list[str] = field(default_factory=list)
    kept_active_files: list[str] = field(default_factory=list)
    kept_within_grace: list[str] = field(default_factory=list)
    dangling_records: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "grace_seconds": self.grace_seconds,
            "counts": {
                "completed_uploads": len(self.completed_uploads),
                "deleted_temp_files": len(self.deleted_temp_files),
                "deleted_orphan_files": len(self.deleted_orphan_files),
                "kept_active_files": len(self.kept_active_files),
                "kept_within_grace": len(self.kept_within_grace),
                "dangling_records": len(self.dangling_records),
                "errors": len(self.errors),
            },
            "details": {
                "completed_uploads": self.completed_uploads[:_DETAIL_LIMIT],
                "deleted_temp_files": self.deleted_temp_files[:_DETAIL_LIMIT],
                "deleted_orphan_files": self.deleted_orphan_files[:_DETAIL_LIMIT],
                "kept_active_files": self.kept_active_files[:_DETAIL_LIMIT],
                "kept_within_grace": self.kept_within_grace[:_DETAIL_LIMIT],
                "dangling_records": self.dangling_records[:_DETAIL_LIMIT],
                "errors": self.errors[:_DETAIL_LIMIT],
            },
        }


@dataclass
class RoomPurgeReport:
    dry_run: bool
    retention_days: int
    pending_observation: list[str] = field(default_factory=list)
    candidate_rooms: list[str] = field(default_factory=list)
    purged_rooms: list[str] = field(default_factory=list)
    rows_deleted: dict[str, int] = field(default_factory=dict)
    files_deleted: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "retention_days": self.retention_days,
            "counts": {
                "pending_observation": len(self.pending_observation),
                "candidate_rooms": len(self.candidate_rooms),
                "purged_rooms": len(self.purged_rooms),
                "rows_deleted": sum(self.rows_deleted.values()),
                "files_deleted": len(self.files_deleted),
                "errors": len(self.errors),
            },
            "rows_deleted": dict(sorted(self.rows_deleted.items())),
            "details": {
                "pending_observation": self.pending_observation[:_DETAIL_LIMIT],
                "candidate_rooms": self.candidate_rooms[:_DETAIL_LIMIT],
                "purged_rooms": self.purged_rooms[:_DETAIL_LIMIT],
                "files_deleted": self.files_deleted[:_DETAIL_LIMIT],
                "errors": self.errors[:_DETAIL_LIMIT],
            },
        }


@dataclass
class AnalyticsPurgeReport:
    dry_run: bool
    retention_days: int
    candidate_count: int
    deleted_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "retention_days": self.retention_days,
            "candidate_count": self.candidate_count,
            "deleted_count": self.deleted_count,
        }


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _display_path(upload_dir: Path, path: Path) -> str:
    try:
        return str(path.relative_to(upload_dir))
    except ValueError:
        return str(path)


async def _unlink(path: Path) -> None:
    await asyncio.to_thread(path.unlink, True)


async def reconcile_orphan_files(
    db: AsyncSession,
    *,
    upload_dir: Path = UPLOAD_DIR,
    grace_seconds: int | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> FileReconciliationReport:
    """Converge upload temp/final files with committed ``room_files`` rows."""
    settings = get_settings()
    grace = settings.file_orphan_grace_seconds if grace_seconds is None else grace_seconds
    if grace < 0:
        raise ValueError("grace_seconds must be non-negative")
    current = as_utc(now) if now is not None else _utcnow()
    cutoff = current.timestamp() - grace
    report = FileReconciliationReport(dry_run=dry_run, grace_seconds=grace)

    rows = (await db.execute(select(RoomFile.room_id, RoomFile.stored_name, RoomFile.size))).all()
    active = {(room_id, stored_name): size for room_id, stored_name, size in rows}
    scan = scan_upload_tree(upload_dir)
    completed_keys: set[tuple[str, str]] = set()
    errored_keys: set[tuple[str, str]] = set()
    recoverable_temp_keys: set[tuple[str, str]] = set()

    for temp_path in scan.temporary_files:
        stored_name = stored_name_from_temp(temp_path.name)
        key = (temp_path.parent.name, stored_name or "")
        display = _display_path(upload_dir, temp_path)
        try:
            stat = temp_path.stat()
            stale = stat.st_mtime <= cutoff
            expected_size = active.get(key)
            final_path = safe_child_path(upload_dir, key[0], key[1]) if stored_name else None
            if stored_name is None or final_path is None:
                if stale:
                    if not dry_run:
                        await _unlink(temp_path)
                    report.deleted_temp_files.append(display)
                else:
                    report.kept_within_grace.append(display)
                continue

            if expected_size is not None:
                if final_path.exists():
                    if not dry_run:
                        await _unlink(temp_path)
                    report.deleted_temp_files.append(display)
                elif stat.st_size == expected_size:
                    recoverable_temp_keys.add(key)
                    if not dry_run:
                        await finalize_upload(temp_path, final_path, expected_size)
                    completed_keys.add(key)
                    report.completed_uploads.append(display)
                elif stale:
                    if not dry_run:
                        await _unlink(temp_path)
                    report.deleted_temp_files.append(display)
                else:
                    report.kept_within_grace.append(display)
            elif stale:
                if not dry_run:
                    await _unlink(temp_path)
                report.deleted_temp_files.append(display)
            else:
                report.kept_within_grace.append(display)
        except OSError as exc:
            errored_keys.add(key)
            report.errors.append(f"{display}: {exc}")

    for file_path in scan.regular_files:
        key = (file_path.parent.name, file_path.name)
        display = _display_path(upload_dir, file_path)
        try:
            stale = file_path.stat().st_mtime <= cutoff
            if key in active:
                report.kept_active_files.append(display)
            elif stale:
                if not dry_run:
                    await _unlink(file_path)
                report.deleted_orphan_files.append(display)
            else:
                report.kept_within_grace.append(display)
        except OSError as exc:
            errored_keys.add(key)
            report.errors.append(f"{display}: {exc}")

    for room_id, stored_name in sorted(active):
        key = (room_id, stored_name)
        final_path = safe_child_path(upload_dir, room_id, stored_name)
        if final_path is None:
            report.errors.append(f"{room_id}/{stored_name}: unsafe path")
            continue
        if final_path.exists() or key in completed_keys or key in errored_keys:
            continue
        if key not in recoverable_temp_keys:
            report.dangling_records.append(f"{room_id}/{stored_name}")

    return report


def _soft_delete_marker_id(room_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"parlor:room-soft-delete:{room_id}"))


async def _insert_soft_delete_marker(db: AsyncSession, room_id: str, now: datetime) -> None:
    values = {
        "id": _soft_delete_marker_id(room_id),
        "room_id": room_id,
        "actor_kind": "system",
        "actor_id": RETENTION_ACTOR_ID,
        "kind": ROOM_SOFT_DELETE_OBSERVED_KIND,
        "created_at": now,
    }
    bind = db.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name == "postgresql":
        stmt = postgresql_insert(ActivityEvent).values(**values).on_conflict_do_nothing()
    elif dialect_name == "sqlite":
        stmt = insert(ActivityEvent).prefix_with("OR IGNORE").values(**values)
    else:
        stmt = insert(ActivityEvent).values(**values)
    await db.execute(stmt)


async def _count_or_delete(
    db: AsyncSession,
    table: Any,
    predicate: Any,
    *,
    dry_run: bool,
    counts: dict[str, int],
) -> int:
    if dry_run:
        result = await db.execute(select(func.count()).select_from(table).where(predicate))
        count = int(result.scalar_one())
    else:
        result = await db.execute(delete(table).where(predicate))
        count = int(result.rowcount or 0)
    if count:
        counts[table.name] = counts.get(table.name, 0) + count
    return count


async def _delete_indirect_room_rows(
    db: AsyncSession,
    room_ids: list[str],
    *,
    dry_run: bool,
    counts: dict[str, int],
) -> None:
    tables = Base.metadata.tables
    tasks = tables.get("a2a_tasks")
    messages = tables.get("messages")
    invites = tables.get("room_invites")
    seats = tables.get("agent_seats")
    approvals = tables.get("approvals")
    redemptions = tables.get("room_invite_redemptions")
    deliveries = tables.get("agent_task_deliveries")
    task_events = tables.get("task_events")

    if tasks is not None:
        task_ids = select(tasks.c.id).where(tasks.c.room_id.in_(room_ids))
        if deliveries is not None:
            await _count_or_delete(db, deliveries, deliveries.c.task_id.in_(task_ids), dry_run=dry_run, counts=counts)
        if task_events is not None:
            await _count_or_delete(db, task_events, task_events.c.task_id.in_(task_ids), dry_run=dry_run, counts=counts)

    if messages is not None and tasks is not None and not dry_run:
        message_ids = select(messages.c.id).where(messages.c.room_id.in_(room_ids))
        await db.execute(update(tasks).where(tasks.c.source_message_id.in_(message_ids)).values(source_message_id=None))
        await db.execute(update(messages).where(messages.c.parent_id.in_(message_ids)).values(parent_id=None))

    if approvals is not None and tasks is not None and not dry_run:
        approval_ids = select(approvals.c.id).where(approvals.c.room_id.in_(room_ids))
        await db.execute(update(tasks).where(tasks.c.approval_id.in_(approval_ids)).values(approval_id=None))

    revocations = tables.get("revocation_intents")
    if revocations is not None and seats is not None and not dry_run:
        seat_ids = select(seats.c.id).where(seats.c.room_id.in_(room_ids))
        await db.execute(
            update(revocations)
            .where(revocations.c.target_seat_id.in_(seat_ids))
            .values(target_seat_id=None)
        )

    if redemptions is not None:
        predicates = []
        if invites is not None:
            invite_tokens = select(invites.c.token).where(invites.c.room_id.in_(room_ids))
            predicates.append(redemptions.c.token.in_(invite_tokens))
        if seats is not None:
            seat_ids = select(seats.c.id).where(seats.c.room_id.in_(room_ids))
            predicates.append(redemptions.c.seat_id.in_(seat_ids))
        if predicates:
            await _count_or_delete(db, redemptions, or_(*predicates), dry_run=dry_run, counts=counts)


def _direct_room_tables() -> dict[str, Any]:
    return {
        name: table
        for name, table in Base.metadata.tables.items()
        if name != "rooms" and "room_id" in table.c
    }


async def _delete_room_database_rows(
    db: AsyncSession,
    room_ids: list[str],
    *,
    dry_run: bool,
) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not room_ids:
        return counts
    await _delete_indirect_room_rows(db, room_ids, dry_run=dry_run, counts=counts)
    direct = _direct_room_tables()
    ordered_names = [name for name in _DIRECT_ROOM_TABLE_ORDER if name in direct]
    ordered_names.extend(sorted(set(direct) - set(ordered_names)))
    for name in ordered_names:
        table = direct[name]
        await _count_or_delete(db, table, table.c.room_id.in_(room_ids), dry_run=dry_run, counts=counts)
    rooms = Base.metadata.tables["rooms"]
    await _count_or_delete(db, rooms, rooms.c.id.in_(room_ids), dry_run=dry_run, counts=counts)
    return counts


def _room_files_on_disk(upload_dir: Path, room_id: str) -> tuple[Path | None, list[Path]]:
    room_dir = safe_child_path(upload_dir, room_id)
    if room_dir is None or not room_dir.is_dir() or room_dir.is_symlink():
        return room_dir, []
    files = [child for child in sorted(room_dir.iterdir(), key=lambda p: p.name) if child.is_file() or child.is_symlink()]
    return room_dir, files


async def purge_expired_soft_deleted_rooms(
    db: AsyncSession,
    *,
    retention_days: int | None = None,
    upload_dir: Path = UPLOAD_DIR,
    dry_run: bool = False,
    now: datetime | None = None,
) -> RoomPurgeReport:
    """Physically purge inactive rooms only after their observed retention expires."""
    settings = get_settings()
    days = settings.room_soft_delete_retention_days if retention_days is None else retention_days
    if days < 1:
        raise ValueError("retention_days must be at least 1")
    current = as_utc(now) if now is not None else _utcnow()
    cutoff = current - timedelta(days=days)
    report = RoomPurgeReport(dry_run=dry_run, retention_days=days)

    inactive_rooms = (await db.execute(select(Room.id).where(Room.is_active.is_(False)))).scalars().all()
    room_ids = list(inactive_rooms)
    if not room_ids:
        return report

    marker_rows = (
        await db.execute(
            select(ActivityEvent.room_id, ActivityEvent.created_at).where(
                ActivityEvent.room_id.in_(room_ids),
                ActivityEvent.kind == ROOM_SOFT_DELETE_OBSERVED_KIND,
            )
        )
    ).all()
    markers = {room_id: as_utc(created_at) for room_id, created_at in marker_rows}

    eligible: list[str] = []
    for room_id in sorted(room_ids):
        observed_at = markers.get(room_id)
        if observed_at is None:
            report.pending_observation.append(room_id)
            if not dry_run:
                await _insert_soft_delete_marker(db, room_id, current)
        elif observed_at <= cutoff:
            eligible.append(room_id)
            report.candidate_rooms.append(room_id)

    if not eligible:
        if not dry_run:
            await db.commit()
        return report

    room_dir_files = {room_id: _room_files_on_disk(upload_dir, room_id) for room_id in eligible}
    try:
        report.rows_deleted = await _delete_room_database_rows(db, eligible, dry_run=dry_run)
        if not dry_run:
            await db.commit()
    except Exception:
        if not dry_run:
            await db.rollback()
        raise

    for room_id in eligible:
        if not dry_run:
            report.purged_rooms.append(room_id)
        room_dir, files = room_dir_files[room_id]
        for path in files:
            display = _display_path(upload_dir, path)
            try:
                if not dry_run:
                    await _unlink(path)
                report.files_deleted.append(display)
            except OSError as exc:
                report.errors.append(f"{display}: {exc}")
        if not dry_run and room_dir is not None:
            try:
                await asyncio.to_thread(room_dir.rmdir)
            except OSError:
                pass
    return report


async def purge_expired_analytics(
    db: AsyncSession,
    *,
    retention_days: int | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> AnalyticsPurgeReport:
    """Delete analytics events older than the configured retention window."""
    settings = get_settings()
    days = settings.analytics_retention_days if retention_days is None else retention_days
    if days < 1:
        raise ValueError("retention_days must be at least 1")
    current = as_utc(now) if now is not None else _utcnow()
    cutoff = current - timedelta(days=days)
    count_result = await db.execute(
        select(func.count()).select_from(AnalyticsEvent).where(AnalyticsEvent.created_at < cutoff)
    )
    candidates = int(count_result.scalar_one())
    deleted = 0
    if candidates and not dry_run:
        try:
            result = await db.execute(delete(AnalyticsEvent).where(AnalyticsEvent.created_at < cutoff))
            deleted = int(result.rowcount or 0)
            await db.commit()
        except Exception:
            await db.rollback()
            raise
    return AnalyticsPurgeReport(dry_run=dry_run, retention_days=days, candidate_count=candidates, deleted_count=deleted)
