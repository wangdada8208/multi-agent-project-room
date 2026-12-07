"""Search API: full-text message search within a room."""
from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.permissions.service import require_role
from app.chat import service as chat_service
from app.core.database import get_db
from app.core.security import get_current_user
from app.chat.models import Message
from app.models.user import User

router = APIRouter(prefix="/api/v1/rooms", tags=["search"])


@router.get("/{room_id}/messages/search")
async def search_messages(
    room_id: str,
    q: str = Query(min_length=1, max_length=256),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1000000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Full-text search messages in a room."""
    room = await chat_service.resolve_room(db, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")

    await require_role(room.id, current_user, db, min_role="viewer")

    if room.transport == "xmtp":
        return {
            "results": [],
            "reason": "body_not_on_hub",
            "query": q,
            "total": 0,
        }

    # Escape LIKE metacharacters so user input is matched literally.
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    filters = [
        Message.room_id == room.id,
        or_(
            Message.content.ilike(pattern, escape="\\"),
            Message.sender_name.ilike(pattern, escape="\\"),
        ),
    ]
    total = await db.scalar(select(func.count()).select_from(Message).where(*filters)) or 0
    stmt = (
        select(Message)
        .where(*filters)
        .order_by(Message.created_at.desc(), Message.id)
        .offset(offset)
        .limit(limit)
    )
    result = await db.execute(stmt)
    messages = result.scalars().all()
    return {
        "results": [m.to_dict() for m in messages],
        "query": q,
        "total": int(total),
        "limit": limit,
        "offset": offset,
    }
