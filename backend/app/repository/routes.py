"""Repository REST API."""

from __future__ import annotations

import asyncio
from pathlib import Path
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from sqlalchemy.ext.asyncio import AsyncSession
from app.permissions.service import require_role
from app.core.database import get_db
from app.core.pagination import canonical_integer_query_value
from app.core.security import get_current_user
from app.config import get_settings
from app.models.user import User
from app.repository.service import GitService

router = APIRouter(prefix="/api/v1/rooms/{room_id}/git", tags=["repository"])


def _reject_noncanonical_log_limit(request: Request, limit: int) -> None:
    if request.query_params.keys() - {"limit"}:
        raise HTTPException(status_code=422, detail="Invalid repository filter")
    if not canonical_integer_query_value(request.query_params.getlist("limit"), limit):
        raise HTTPException(status_code=422, detail="Invalid pagination")


def _service(room_id: str) -> GitService:
    if (
        not isinstance(room_id, str)
        or not room_id
        or len(room_id) > 120
        or room_id in {".", ".."}
        or room_id != room_id.strip()
        or any(ch in room_id for ch in ("\x00", "/", "\\"))
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in room_id)
        or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id)
        or any(unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for ch in room_id)
    ):
        raise HTTPException(status_code=404, detail="No repository attached to this room")
    root = Path(get_settings().repository_root).resolve()
    raw_target = root / room_id
    # The repository must be a direct child of the configured root. This
    # rejects both path traversal in room identifiers and symlinks that escape
    # the repository boundary.
    if raw_target.is_symlink():
        raise HTTPException(status_code=404, detail="No repository attached to this room")
    target = raw_target.resolve()
    if target.parent != root or target.name != room_id or not target.is_dir():
        raise HTTPException(status_code=404, detail="No repository attached to this room")
    git_metadata = target / ".git"
    if git_metadata.is_symlink() or not git_metadata.is_dir():
        raise HTTPException(status_code=404, detail="No repository attached to this room")
    return GitService(target)


@router.get("/status")
async def git_status(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await require_role(room_id, current_user, db)
    try:
        return await asyncio.to_thread(_service(room_id).status)
    except RuntimeError:
        raise HTTPException(status_code=500, detail="Repository operation unavailable") from None


@router.get("/branch")
async def git_branch(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await require_role(room_id, current_user, db)
    try:
        return await asyncio.to_thread(_service(room_id).branch)
    except RuntimeError:
        raise HTTPException(status_code=500, detail="Repository operation unavailable") from None


@router.get("/log")
async def git_log(
    room_id: str,
    request: Request,
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _reject_noncanonical_log_limit(request, limit)
    await require_role(room_id, current_user, db)
    try:
        return {"commits": await asyncio.to_thread(_service(room_id).log, limit=limit)}
    except RuntimeError:
        raise HTTPException(status_code=500, detail="Repository operation unavailable") from None


@router.get("/diff")
async def git_diff(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await require_role(room_id, current_user, db)
    try:
        return await asyncio.to_thread(_service(room_id).diff)
    except RuntimeError:
        raise HTTPException(status_code=500, detail="Repository operation unavailable") from None
