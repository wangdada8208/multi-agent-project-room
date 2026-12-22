"""Idempotent retention and crash-recovery contracts.

These functions are safe to rerun after a crash at any point.  Dry runs never
write to the database or filesystem and return the actions that a real run
would take.
"""
from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.timestamps import as_utc
from app.files.models import RoomFile
from app.files.storage import (
    UPLOAD_DIR,
    finalize_upload,
    safe_child_path,
    scan_upload_tree,
    stored_name_from_temp,
)

_DETAIL_LIMIT = 500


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
    if not isinstance(dry_run, bool):
        raise ValueError("dry_run must be a boolean")
    if not isinstance(upload_dir, Path):
        raise ValueError("upload_dir must be a Path")
    settings = get_settings()
    grace = settings.file_orphan_grace_seconds if grace_seconds is None else grace_seconds
    if isinstance(grace, bool) or not isinstance(grace, (int, float)) or not math.isfinite(grace):
        raise ValueError("grace_seconds must be non-negative")
    if grace < 0:
        raise ValueError("grace_seconds must be non-negative")
    if now is not None and not isinstance(now, datetime):
        raise ValueError("now must be a datetime")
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
        if file_path.parent == upload_dir:
            key = ("", file_path.name)
        else:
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
