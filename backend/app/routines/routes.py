"""Room Routines endpoints (Wave 128B): state derivation, manual test run,
and the Devin-style correction -> house-rule channel.

All state is derived from ``settings_json.routines`` definitions plus
``activity_events`` routine_run rows — no new tables, no new columns.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import ActivityEvent
from app.api.invites_support import _require_role_for_update
from app.api.rooms import validate_room_settings_payload
from app.approval.models import Approval
from app.core.database import get_db
from app.core.security import get_current_user
from app.core.text import metadata_text_is_clean, normalize_visible_name
from app.core.timestamps import as_utc
from app.knowledge import service as knowledge_service
from app.models.room import Room
from app.models.user import User
from app.permissions.service import _is_storable_id, require_role
from app.routines.engine import next_slot, parse_routines, process_routine
from app.ws.connection_manager import connection_manager

router = APIRouter(prefix="/api/v1/rooms/{room_id}", tags=["routines"])


async def _lock_room(db: AsyncSession, room_id: str) -> Room | None:
    if not _is_storable_id(room_id):
        return None
    if db.get_bind().dialect.name == "postgresql":
        lock_record = (db.info.get("mapr_room_write_locks") or {}).get(room_id)
        if lock_record is not None:
            locked_room, lock_transaction = lock_record
            if lock_transaction is not None and lock_transaction is db.sync_session.get_transaction():
                return locked_room
        return (await db.execute(
            select(Room).where(Room.id == room_id).with_for_update()
        )).scalars().first()
    return await db.get(Room, room_id, populate_existing=True)


@router.get("/routines/state")
async def routine_state(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Definitions + derived last/next run and today's count (read-only)."""
    permission = await require_role(room_id, current_user, db, min_role="viewer")
    room = getattr(permission, "_access_room", None)
    if room is None or not room.is_active:
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")
    now = datetime.now(timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    routines = parse_routines(room)
    # Fetch the latest event and today's count together for all routines.
    # Both values use the same statement snapshot during a concurrent run.
    latest_by_id: dict[str, tuple[object, datetime]] = {}
    runs_by_id: dict[str, int] = {}
    if routines:
        routine_ids = [routine["id"] for routine in routines]
        ranked = (
            select(
                ActivityEvent.subject_id,
                ActivityEvent.status,
                ActivityEvent.created_at,
                func.row_number().over(
                    partition_by=ActivityEvent.subject_id,
                    order_by=(
                        ActivityEvent.created_at.desc(),
                        ActivityEvent.id.desc(),
                    ),
                ).label("rn"),
            )
            .where(
                ActivityEvent.room_id == room.id,
                ActivityEvent.kind == "routine_run",
                ActivityEvent.subject_id.in_(routine_ids),
            )
            .subquery()
        )
        latest_rows = (
            select(ranked.c.subject_id, ranked.c.status, ranked.c.created_at)
            .where(ranked.c.rn == 1)
            .subquery("routine_latest_rows")
        )
        today_counts = (
            select(ActivityEvent.subject_id, func.count())
            .where(
                ActivityEvent.room_id == room.id,
                ActivityEvent.kind == "routine_run",
                ActivityEvent.subject_id.in_(routine_ids),
                ActivityEvent.created_at >= day_start,
                ActivityEvent.created_at < day_start + timedelta(days=1),
            )
            .group_by(ActivityEvent.subject_id)
            .subquery("routine_today_counts")
        )
        for subject_id, status, created_at, runs_today in (await db.execute(
            select(
                latest_rows.c.subject_id,
                latest_rows.c.status,
                latest_rows.c.created_at,
                func.coalesce(today_counts.c.count, 0),
            )
            .select_from(latest_rows)
            .outerjoin(today_counts, today_counts.c.subject_id == latest_rows.c.subject_id)
        )).all():
            latest_by_id[subject_id] = (status, created_at)
            runs_by_id[subject_id] = int(runs_today or 0)
    items = []
    for routine in routines:
        latest_status, latest_created_at = latest_by_id.get(
            routine["id"], (None, None),
        )
        runs_today = runs_by_id.get(routine["id"], 0)
        items.append({
            **routine,
            "enabled": routine.get("enabled", True),
            "max_runs_per_day": routine.get("max_runs_per_day", 3),
            "output_kind": routine.get("output_kind", "conclusion"),
            "last_run_at": as_utc(latest_created_at).isoformat() if latest_created_at else None,
            "last_status": latest_status,
            "next_run_at": (
                next_slot(routine["cadence"], now).isoformat()
                if routine.get("enabled", True) else None
            ),
            "runs_today": runs_today,
        })
    return {"room_id": room.id, "routines": items}


@router.post("/routines/{routine_id}/run-now")
async def run_routine_now(
    room_id: str,
    routine_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Explicit test run (owner). Manual slot never pollutes scheduled ids."""
    room, _perm = await _require_role_for_update(db, room_id, current_user, min_role="owner")
    if not _is_storable_id(routine_id):
        raise HTTPException(status_code=404, detail="例行不存在")
    routine = next((r for r in parse_routines(room) if r["id"] == routine_id), None)
    if routine is None:
        raise HTTPException(status_code=404, detail="例行不存在")
    now = datetime.now(timezone.utc)
    locked = await _lock_room(db, room_id) or room
    outcome = await process_routine(
        db, locked, routine, now=now, slot=now, manual=True, actor_id=current_user.id,
    )
    await db.commit()
    for channel, frame in outcome.frames:
        try:
            await connection_manager.broadcast(channel, frame)
        except Exception:
            pass
    return {
        "routine_id": routine_id,
        "status": outcome.status,
        "task_id": outcome.task_id,
    }


# ---------------------------------------------------------------------------
# Correction -> house rule (Devin loop)
# ---------------------------------------------------------------------------

class FromCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    rule_text: str = Field(min_length=1, max_length=500)
    source_approval_id: str | None = Field(default=None, max_length=36)

    @field_validator("title", "rule_text")
    @classmethod
    def _clean_short_text(cls, value: str, info: ValidationInfo) -> str:
        cleaned = value.strip()
        if not cleaned or not metadata_text_is_clean(cleaned, allow_newline=info.field_name == "rule_text"):
            raise ValueError("text must be non-empty and free of control characters")
        if normalize_visible_name(cleaned) is None:
            raise ValueError("text must contain visible text")
        return cleaned


def _correctionsOf(settings: dict) -> list:
    house = settings.get("house_rules") if isinstance(settings, dict) else None
    if isinstance(house, dict) and isinstance(house.get("corrections"), list):
        return house["corrections"]
    return []


@router.post("/rules/from-correction")
async def rule_from_correction(
    room_id: str,
    payload: FromCorrectionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Persist a user-confirmed correction as a room rule suggestion.

    Non-XMTP rooms also get a knowledge doc (author = current user, never
    impersonated). XMTP rooms only append the settings suggestion — the
    rule text is a short confirmed rule travelling the settings channel,
    and no knowledge row is created (body_not_on_hub guard untouched).
    Idempotent on (room_id, source_approval_id) when an approval is given:
    a retry returns the existing entry instead of duplicating it.
    """
    room, _perm = await _require_role_for_update(db, room_id, current_user, min_role="member")

    if payload.source_approval_id is not None:
        if not _is_storable_id(payload.source_approval_id):
            raise HTTPException(status_code=422, detail="source_approval_id does not belong to this room")
        approval = await db.get(Approval, payload.source_approval_id, populate_existing=True)
        if approval is None or approval.room_id != room_id:
            raise HTTPException(status_code=422, detail="source_approval_id does not belong to this room")

    settings = copy.deepcopy(room.settings_json or {})
    existing = None
    if payload.source_approval_id is not None:
        for entry in _correctionsOf(settings):
            if isinstance(entry, dict) and entry.get("source_approval_id") == payload.source_approval_id:
                existing = entry
                break
    if existing is not None:
        return {"entry": existing, "doc_id": existing.get("doc_id"), "reused": True}

    if (room.settings_version or 0) >= 2**31 - 1:
        raise HTTPException(status_code=409, detail="房间设置版本已达上限，无法继续修改")

    doc_id = None
    if room.transport != "xmtp":
        doc = await knowledge_service.create_doc(
            db=db, room_id=room_id, title=payload.title,
            content=payload.rule_text, author_id=current_user.id, commit=False,
        )
        doc_id = doc.id

    house = settings.get("house_rules")
    if isinstance(house, dict):
        new_house = {
            "scopes": dict(house.get("scopes") or {}),
            "notes": list(house.get("notes") or []),
            "corrections": list(house.get("corrections") or []),
        }
    elif isinstance(house, list):
        new_house = {"scopes": {}, "notes": list(house), "corrections": []}
    else:
        new_house = {"scopes": {}, "notes": [], "corrections": []}
    entry = {
        "title": payload.title,
        "rule_text": payload.rule_text,
        "author_id": current_user.id,
        "source_approval_id": payload.source_approval_id,
        "doc_id": doc_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    new_house["corrections"].append(entry)
    settings["house_rules"] = new_house
    validate_room_settings_payload(settings)
    room.settings_json = settings
    room.settings_version = (room.settings_version or 0) + 1
    await db.commit()
    return {"entry": entry, "doc_id": doc_id, "reused": False}
