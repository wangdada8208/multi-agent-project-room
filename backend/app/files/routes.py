"""Room file upload/download API with DB persistence."""

from __future__ import annotations

import asyncio
import re
import logging
import unicodedata
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import and_, inspect as sa_inspect, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.permissions.service import _is_storable_id, ensure_room_role, get_room_access, require_role, roles_at_least
from app.api.invites_support import _require_role_for_update
from app.files.storage import (
    MAX_FILE_SIZE,
    UPLOAD_DIR,
    UploadTooLargeError,
    finalize_upload,
    new_stored_name,
    temp_name_for,
    write_upload_temp,
)
from app.core.database import get_db
from app.core.pagination import canonical_integer_query_value
from app.core.text import has_visually_blank_chars, is_invisible_unicode_modifier
from app.core.security import get_current_user
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from .models import RoomFile
from .multipart import MultipartUploadStream

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/rooms/{room_id}/files", tags=["files"])
_HUB_READ_ROLES = roles_at_least("viewer")

MAX_FILENAME_BYTES = 128
_SAFE_ROOM_STORAGE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,35}$")


def _safe_room_upload_dir(room_id: str):
    if not isinstance(room_id, str): room_id = ""
    if not _SAFE_ROOM_STORAGE_ID_RE.fullmatch(room_id):
        raise HTTPException(status_code=400, detail="Invalid room storage path")
    return UPLOAD_DIR / room_id


_FILENAME_FORBIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Zl", "Zp"}
_FILENAME_SAFE_OUTPUT_RE = re.compile(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]")


def _validate_upload_filename(raw_filename: str) -> str:
    """Return the storage-safe display name or reject ambiguous metadata.

    Upload filenames are machine-controlled routing metadata before they are
    user-visible labels. Path separators, control/format Unicode, visually
    blank characters, variation selectors, non-ASCII whitespace, and padded
    edges fail closed instead of being silently rewritten into a different
    name. Ordinary interior spaces remain governed by the safe output
    substitution below.
    """
    if not isinstance(raw_filename, str) or not raw_filename or raw_filename != raw_filename.strip():
        raise HTTPException(status_code=400, detail="Invalid filename")
    if any(
        ch in "/\\"
        or unicodedata.category(ch) in _FILENAME_FORBIDDEN_CATEGORIES
        or (ch.isspace() and ch != " ")
        or is_invisible_unicode_modifier(ch)
        for ch in raw_filename
    ) or has_visually_blank_chars(raw_filename):
        raise HTTPException(status_code=400, detail="Invalid filename")

    clean_name = _FILENAME_SAFE_OUTPUT_RE.sub("_", raw_filename)
    if (
        not clean_name
        or clean_name.startswith(".")
        or len(clean_name.encode("utf-8")) > MAX_FILENAME_BYTES
    ):
        raise HTTPException(status_code=400, detail="Invalid filename")
    return clean_name


def _reject_noncanonical_file_pagination(request: Request, limit: int, offset: int) -> None:
    if not (
        canonical_integer_query_value(request.query_params.getlist("limit"), limit)
        and canonical_integer_query_value(request.query_params.getlist("offset"), offset)
    ):
        raise HTTPException(status_code=422, detail="Invalid pagination")


async def _reject_encrypted_room(db: AsyncSession, room_id: str) -> None:
    """Encrypted rooms keep file bytes off the Hub entirely."""
    room = await db.get(Room, room_id)
    if room is not None and room.transport == "xmtp":
        raise HTTPException(status_code=409, detail="body_not_on_hub")


def _ensure_hub_room_access(
    room: Room | None, permission: RoomPermission | None, min_role: str = "viewer"
) -> Room:
    """Apply role/active policy first, then the XMTP transport gate."""
    ensure_room_role(room, permission, min_role)
    if room.transport == "xmtp":
        raise HTTPException(status_code=409, detail="body_not_on_hub")
    return room


def _hub_file_read_access_exists(room_id: str, current_user: User):
    return (
        select(Room.id)
        .select_from(Room)
        .join(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == current_user.id,
            ),
        )
        .where(
            Room.id == room_id,
            Room.is_active.is_(True),
            Room.transport != "xmtp",
            RoomPermission.role.in_(_HUB_READ_ROLES),
        )
        .exists()
    )


async def _require_hub_room_access(
    db: AsyncSession, room_id: str, current_user: User, min_role: str = "viewer"
) -> Room:
    """One boundary query for room+permission, then the XMTP transport gate."""
    room, permission = await get_room_access(room_id, current_user, db)
    ensure_room_role(room, permission, min_role)
    if room.transport == "xmtp":
        raise HTTPException(status_code=409, detail="body_not_on_hub")
    return room


def _file_record_needs_refresh(record: RoomFile) -> bool:
    return sa_inspect(record).expired or record.id is None or record.uploaded_at is None


async def _recheck_upload_membership(
    db: AsyncSession,
    room_id: str,
    current_user: User,
    temp_path: Path,
) -> None:
    try:
        room, _permission = await _require_role_for_update(
            db, room_id, current_user, min_role="member", active_user=True
        )
        if room.transport == "xmtp":
            raise HTTPException(status_code=409, detail="body_not_on_hub")
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    except asyncio.CancelledError:
        temp_path.unlink(missing_ok=True)
        raise


def _ensure_safe_upload_target(room_upload_dir: Path, resolved: str) -> None:
    if Path(resolved).is_symlink():
        raise HTTPException(status_code=400, detail="Path traversal detected")
    if room_upload_dir.is_symlink() or Path(resolved).parent != room_upload_dir.resolve():
        raise HTTPException(status_code=400, detail="Path traversal detected")


@router.get("")
async def list_files(
    room_id: str,
    request: Request,
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1000000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    file_page = aliased(
        RoomFile,
        (
            select(RoomFile)
            .where(RoomFile.room_id == room_id)
            .where(_hub_file_read_access_exists(room_id, current_user))
            .order_by(RoomFile.uploaded_at.desc(), RoomFile.id)
            .offset(offset).limit(limit + 1)
        ).subquery(),
    )

    def page_records(page_rows):
        records = [row[2] for row in page_rows if row[2] is not None]
        has_more = len(records) > limit
        records = records[:limit]
        return records, has_more

    stmt = (
        select(Room, RoomPermission, file_page)
        .select_from(Room)
        .outerjoin(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == current_user.id,
            ),
        )
        .outerjoin(file_page, file_page.room_id == Room.id)
        .where(Room.id == room_id)
        .order_by(file_page.uploaded_at.desc(), file_page.id)
    )
    _reject_noncanonical_file_pagination(request, limit, offset)
    if not _is_storable_id(room_id):
        _ensure_hub_room_access(None, None)
    rows = (await db.execute(stmt)).all()
    records, has_more = page_records(rows)
    if rows:
        room, permission, _first_file = rows[0]
        _ensure_hub_room_access(room, permission)
    else:
        # Missing room has no joined row at all; fail closed without a second SELECT.
        _ensure_hub_room_access(None, None)

    return {
        "files": [r.to_dict() for r in records],
        "limit": limit,
        "offset": offset,
        "has_more": has_more,
    }


@router.post("/upload")
async def upload_file(
    room_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _upload_permission = await require_role(room_id, current_user, db, min_role="member")
    await _reject_encrypted_room(db, room_id)
    room_upload_dir = _safe_room_upload_dir(room_id)

    upload_stream = MultipartUploadStream(request, max_file_bytes=MAX_FILE_SIZE)
    network_chunks = upload_stream.chunks()
    try:
        first_chunk = await anext(network_chunks)
    except StopAsyncIteration:
        raise HTTPException(status_code=422, detail="No file provided") from None
    if upload_stream.filename is None:
        raise HTTPException(status_code=422, detail="No file provided")
    if not upload_stream.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    async def upload_chunks():
        yield first_chunk
        async for chunk in network_chunks:
            yield chunk

    # Validate before the first filesystem write; forbidden metadata fails
    # closed rather than being silently rewritten into another filename. The
    # compatibility sanitizer below is still the single canonical output form.
    _validate_upload_filename(upload_stream.filename)
    clean_name = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]", "_", upload_stream.filename)
    if (
        not clean_name
        or clean_name.startswith(".")
        or len(clean_name.encode("utf-8")) > MAX_FILENAME_BYTES
    ):
        raise HTTPException(status_code=400, detail="Invalid filename")

    stored_name = new_stored_name(clean_name)
    room_upload_dir.mkdir(parents=True, exist_ok=True)

    file_path = room_upload_dir / stored_name
    resolved = str(file_path.resolve())
    if not resolved.startswith(str(room_upload_dir.resolve())):
        raise HTTPException(status_code=400, detail="Path traversal detected")
    _ensure_safe_upload_target(room_upload_dir, resolved)

    temp_path = room_upload_dir / temp_name_for(stored_name)
    try:
        total_size = await write_upload_temp(temp_path, upload_chunks(), max_bytes=MAX_FILE_SIZE)
    except UploadTooLargeError:
        raise HTTPException(status_code=413, detail="File too large (max 50MB)")

    await _recheck_upload_membership(db, room_id, current_user, temp_path)

    record = RoomFile(
        room_id=room_id,
        filename=clean_name,
        stored_name=stored_name,
        size=total_size,
        uploaded_by=current_user.username,
    )
    db.add(record)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        temp_path.unlink(missing_ok=True)
        raise
    if _file_record_needs_refresh(record):
        await db.refresh(record)

    await finalize_upload(temp_path, file_path, total_size)

    logger.info("File uploaded: %s (%d bytes) to room %s", clean_name, total_size, room_id[:8])
    return {"file": record.to_dict()}


@router.get("/{file_id}/download")
async def download_file(
    room_id: str,
    file_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not _is_storable_id(room_id):
        _ensure_hub_room_access(None, None)
    if not _is_storable_id(file_id):
        await _require_hub_room_access(db, room_id, current_user)
        raise HTTPException(status_code=404, detail="File not found")
    stmt = (
        select(Room, RoomPermission, RoomFile)
        .select_from(Room)
        .outerjoin(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == current_user.id,
            ),
        )
        .outerjoin(
            RoomFile,
            and_(
                RoomFile.room_id == Room.id,
                RoomFile.id == file_id,
                Room.is_active.is_(True),
                Room.transport != "xmtp",
                RoomPermission.role.in_(_HUB_READ_ROLES),
            ),
        )
        .where(Room.id == room_id)
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        room, permission, joined_record = None, None, None
    else:
        room, permission, joined_record = row
    _ensure_hub_room_access(room, permission)
    record = None
    if joined_record is not None:
        record = await db.get(RoomFile, file_id)
    if not record or record.room_id != room_id:
        raise HTTPException(status_code=404, detail="File not found")

    room_upload_dir = _safe_room_upload_dir(room_id)
    file_path = _safe_room_upload_dir(room_id) / record.stored_name
    try:
        resolved_room_dir = room_upload_dir.resolve(strict=True)
        resolved_file_path = file_path.resolve(strict=True)
    except (OSError, RuntimeError):
        raise HTTPException(status_code=404, detail="File data missing on disk") from None
    if (room_upload_dir.is_symlink() or file_path.is_symlink()
            or resolved_file_path.parent != resolved_room_dir or not resolved_file_path.is_file()):
        raise HTTPException(status_code=404, detail="File data missing on disk")

    return FileResponse(resolved_file_path, filename=record.filename)
