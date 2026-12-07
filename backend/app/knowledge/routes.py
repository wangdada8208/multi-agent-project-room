"""Knowledge REST API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.permissions.service import require_role
from app.core.database import get_db
from app.core.security import get_current_user
from app.knowledge import service as knowledge_service
from app.models.room import Room
from app.models.user import User

router = APIRouter(prefix="/api/v1/rooms/{room_id}/docs", tags=["knowledge"])


class CreateDocRequest(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    content: str = Field(min_length=1, max_length=65536)
    author_id: str | None = None


async def _ensure_room(db: AsyncSession, room_id: str) -> None:
    if await db.get(Room, room_id) is None:
        raise HTTPException(status_code=404, detail="Room not found")


async def _reject_encrypted_room(db: AsyncSession, room_id: str) -> None:
    """Encrypted rooms keep document bodies off the Hub entirely."""
    room = await db.get(Room, room_id)
    if room is not None and room.transport == "xmtp":
        raise HTTPException(status_code=409, detail="body_not_on_hub")


@router.post("")
async def create_doc(
    room_id: str,
    payload: CreateDocRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_room(db, room_id)
    await require_role(room_id, current_user, db, min_role="member")
    await _reject_encrypted_room(db, room_id)
    if payload.author_id is not None and payload.author_id != current_user.id:
        raise HTTPException(status_code=403, detail="Cannot impersonate document author")
    doc = await knowledge_service.create_doc(
        db=db,
        room_id=room_id,
        title=payload.title,
        content=payload.content,
        author_id=current_user.id,
    )
    return {"doc": doc.to_dict()}


@router.get("")
async def list_docs(
    room_id: str,
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1000000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_room(db, room_id)
    await require_role(room_id, current_user, db)
    await _reject_encrypted_room(db, room_id)
    docs, has_more = await knowledge_service.list_docs(db, room_id, limit=limit, offset=offset)
    return {
        "docs": [doc.to_dict(include_content=False) for doc in docs],
        "limit": limit,
        "offset": offset,
        "has_more": has_more,
    }


@router.get("/search")
async def search_docs(
    room_id: str,
    q: str = Query(min_length=1, max_length=256),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_room(db, room_id)
    await require_role(room_id, current_user, db)
    await _reject_encrypted_room(db, room_id)
    return {"results": await knowledge_service.search_docs(db, room_id, q)}


@router.get("/{doc_id}")
async def get_doc(
    room_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _ensure_room(db, room_id)
    await require_role(room_id, current_user, db)
    await _reject_encrypted_room(db, room_id)
    doc = await knowledge_service.get_doc(db, room_id, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"doc": doc.to_dict()}
