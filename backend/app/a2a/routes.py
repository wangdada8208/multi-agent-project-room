from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a import task_manager as tm
from app.permissions.service import PermissionDenied, _is_storable_id, ensure_room_role, get_room_access, require_role
from app.chat import service as chat_service
from app.core.database import get_db
from app.core.pagination import MAX_PAGE_AT_LIMIT_200
from app.core.security import get_current_user
from app.models.user import User

router = APIRouter(prefix="/api/v1", tags=["tasks"])


def _metadata_only_task(task: dict) -> dict:
    redacted = dict(task)
    redacted["query"] = ""
    redacted["result"] = None
    return redacted


def _metadata_only_event(event: dict) -> dict:
    redacted = dict(event)
    redacted["payload"] = None
    return redacted


async def _direct_room_access(room_id: str | None, user: User, db: AsyncSession):
    return await get_room_access(room_id, user, db) if room_id else (None, None)


async def _get_accessible_task(
    task_id: str,
    db: AsyncSession,
    current_user: User,
) -> tuple[dict, object]:
    if not isinstance(task_id, str):
        raise HTTPException(status_code=403, detail="No access to task room")
    if not _is_storable_id(task_id):
        raise HTTPException(status_code=403, detail="No access to task room")
    task = await tm.get_task(task_id, expire=False)
    if task is not None and not isinstance(task, dict):
        raise HTTPException(status_code=403, detail="No access to task room")
    task_room_id = task.get("room_id") if task else None
    room, perm = await _direct_room_access(task_room_id, current_user, db)
    if room is None:
        room = await chat_service.resolve_room(db, task_room_id) if task_room_id else None
        if room is None:
            raise HTTPException(status_code=403, detail="No access to task room")
        try:
            await require_role(room.id, current_user, db, min_role="viewer")
        except PermissionDenied:
            raise HTTPException(status_code=403, detail="No access to task room") from None
    else:
        try:
            ensure_room_role(room, perm, min_role="viewer")
        except PermissionDenied:
            raise HTTPException(status_code=403, detail="No access to task room") from None
    expired = await tm.expire_stale_tasks(room_id=room.id)
    # The first read is reused unless this sweep actually expired the task;
    # refetching unconditionally cost one SELECT on every task/event read.
    if task_id in expired.get("task_ids", []):
        task = await tm.get_task(task_id, expire=False)
    return task, room


@router.get("/rooms/{room_id}/tasks")
async def list_room_tasks(
    room_id: str,
    status: str | None = Query(None, pattern="^(submitted|working|completed|failed|canceled|input_required)$"),
    page: int = Query(1, ge=1, le=MAX_PAGE_AT_LIMIT_200),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    if not isinstance(room_id, str) or not _is_storable_id(room_id):
        raise HTTPException(status_code=403, detail="No access to room")
    room, permission = await get_room_access(room_id, current_user, db)
    if room is not None:
        ensure_room_role(room, permission, min_role="viewer")
    else:
        room = await chat_service.resolve_room(db, room_id)
        if room is None:
            await require_role(room_id, current_user, db, min_role="viewer")
            raise HTTPException(status_code=404, detail="Room not found")
        await require_role(room.id, current_user, db, min_role="viewer")

    await tm.expire_stale_tasks(room_id=room.id)
    tasks = await tm.list_room_tasks(room_id=room.id, status=status, page=page, limit=limit, expire=False)
    if room.transport == "xmtp":
        tasks = [_metadata_only_task(task) for task in tasks]
    return {"tasks": tasks}


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    task, room = await _get_accessible_task(task_id, db, current_user)
    if room.transport == "xmtp":
        task = _metadata_only_task(task)
    return {"task": task}


@router.get("/tasks/{task_id}/events")
async def get_task_events(
    task_id: str,
    after_seq: int = Query(0, ge=0, le=2**31 - 1),
    limit: int = Query(100, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    if isinstance(after_seq, bool) or not isinstance(after_seq, int) or not (0 <= after_seq <= 2**31 - 1):
        raise HTTPException(status_code=422, detail="Invalid after_seq")
    if isinstance(limit, bool) or not isinstance(limit, int) or not (1 <= limit <= 100):
        raise HTTPException(status_code=422, detail="Invalid limit")
    _, room = await _get_accessible_task(task_id, db, current_user)
    events = await tm.get_task_events(task_id, after_seq=after_seq, limit=limit)
    if room.transport == "xmtp":
        events = [_metadata_only_event(event) for event in events]
    return {"task_id": task_id, "events": events}
