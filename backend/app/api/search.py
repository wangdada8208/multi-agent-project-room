"""Search API: full-text message search within a room."""
from __future__ import annotations
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.permissions.service import PermissionDenied, _is_storable_id, ensure_room_role, get_room_access, require_role, roles_at_least
from app.chat import service as chat_service
from app.core.database import get_db
from app.core.pagination import canonical_integer_query_value
from app.core.security import get_current_user
from app.core.text import has_visible_text, has_visually_blank_chars
from app.chat.models import Message
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

router = APIRouter(prefix="/api/v1/rooms", tags=["search"])

# Zero-width joiners are meaningful inside emoji/script graphemes and may
# legitimately appear in a search term; every other Cc/Cf/Cs/Zl/Zp character
# can never match stored message text usefully and must not reach the ILIKE.
_SEARCH_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_SEARCH_ALLOWED_JOINERS = frozenset({"\u200c", "\u200d"})


def _search_query_is_clean(q: str) -> bool:
    if not isinstance(q, str) or len(q) > 256: return False
    if not q.strip():
        return False
    return has_visible_text(q) and not has_visually_blank_chars(q) and all(
        ch in _SEARCH_ALLOWED_JOINERS or unicodedata.category(ch) not in _SEARCH_FORBIDDEN_CATEGORIES
        for ch in q
    )


def _search_room_id_ok(room_id: str) -> bool:
    if not isinstance(room_id, str) or not room_id:
        return False
    return len(room_id) <= 120 and not any(unicodedata.category(ch) in _SEARCH_FORBIDDEN_CATEGORIES for ch in room_id)


def _query_integer_is_canonical(request: Request, name: str, value: int) -> bool:
    return canonical_integer_query_value(request.query_params.getlist(name), value)


@router.get("/{room_id}/messages/search")
async def search_messages(
    room_id: str,
    request: Request,
    q: str = Query(min_length=1, max_length=256),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1000000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Full-text search messages in a room."""
    if not _search_room_id_ok(room_id): raise PermissionDenied("No access to this room")
    if len(request.query_params.getlist("q")) != 1:
        raise HTTPException(status_code=422, detail="Invalid search query")
    if not (
        _query_integer_is_canonical(request, "limit", limit)
        and _query_integer_is_canonical(request, "offset", offset)
    ):
        raise HTTPException(status_code=422, detail="Invalid pagination")
    room, permission = await get_room_access(room_id, current_user, db)
    if room is None:
        if not _is_storable_id(room_id): ensure_room_role(None, None)
        room = await chat_service.resolve_room(db, room_id)
        if room is None:
            await require_role(room_id, current_user, db, min_role="viewer")
            raise HTTPException(status_code=404, detail="Room not found")
        await require_role(room.id, current_user, db, min_role="viewer")
    else:
        ensure_room_role(room, permission, min_role="viewer")

    if room.transport == "xmtp":
        return {
            "results": [],
            "reason": "body_not_on_hub",
            "query": q,
            "total": 0,
        }

    if not _search_query_is_clean(q):
        raise HTTPException(status_code=422, detail="Invalid search query")

    has_hub_access = (
        select(Room.id)
        .join(RoomPermission, RoomPermission.room_id == Room.id)
        .join(User, User.id == RoomPermission.user_id)
        .where(
            Room.id == room.id,
            Room.is_active.is_(True),
            Room.transport != "xmtp",
            User.id == current_user.id,
            User.is_active.is_(True),
            RoomPermission.role.in_(roles_at_least("viewer")),
        )
        .exists()
    )
    # Single-capture: capture the retention cutoff once so the window-count
    # total and the fallback COUNT below share one instant; rows crossing
    # the boundary between reads cannot make total disagree with the page.
    cutoff = chat_service.retention_cutoff()

    # Escape LIKE metacharacters so user input is matched literally.
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    filters = [
        has_hub_access,
        Message.room_id == room.id,
        or_(
            Message.content.ilike(pattern, escape="\\"),
            Message.sender_name.ilike(pattern, escape="\\"),
        ),
        Message.created_at >= chat_service.retention_cutoff(),
    ]
    filters[-1] = Message.created_at >= cutoff
    stmt = (
        select(Message, func.count().over().label("total_count"))
        .where(*filters)
        .order_by(Message.created_at.desc(), Message.id)
        .offset(offset)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    messages = [row[0] for row in rows]
    if rows:
        total = int(rows[0][1])
    elif offset == 0:
        total = 0
    else:
        total = await db.scalar(select(func.count()).select_from(Message).where(*filters)) or 0
    return {
        "results": [m.to_dict() for m in messages],
        "query": q,
        "total": int(total),
        "limit": limit,
        "offset": offset,
    }
