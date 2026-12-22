"""Knowledge REST API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.permissions.service import _is_storable_id, require_role
from app.core.database import get_db
from app.core.pagination import canonical_integer_query_value
from app.core.security import get_current_user
from app.core.text import metadata_text_is_clean, normalize_visible_name
from app.knowledge import service as knowledge_service
from app.models.room import Room
from app.models.user import User

router = APIRouter(prefix="/api/v1/rooms/{room_id}/docs", tags=["knowledge"])


class CreateDocRequest(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    content: str = Field(min_length=1, max_length=65536)
    author_id: str | None = Field(default=None, max_length=36)

    @field_validator("title")
    @classmethod
    def _title_is_clean(cls, value: str) -> str:
        if not metadata_text_is_clean(value):
            raise ValueError("title contains invalid control characters")
        if normalize_visible_name(value) is None:
            raise ValueError("title must contain visible text")
        return value

    @field_validator("content")
    @classmethod
    def _content_is_clean(cls, value: str) -> str:
        if not metadata_text_is_clean(value, allow_newline=True):
            raise ValueError("content contains invalid control characters")
        return value


async def _reject_encrypted_room(db: AsyncSession, room_id: str) -> None:
    """Encrypted rooms keep document bodies off the Hub entirely."""
    room = await db.get(Room, room_id)
    if room is not None and room.transport == "xmtp":
        raise HTTPException(status_code=409, detail="body_not_on_hub")


def _reject_duplicate_doc_query(request: Request) -> None:
    if len(request.query_params.getlist("q")) != 1:
        raise HTTPException(status_code=422, detail="Invalid search query")


def _reject_unclean_doc_search_query(q: str) -> None:
    if not isinstance(q, str): raise HTTPException(422, "Invalid search query")
    if not q.strip() or not metadata_text_is_clean(q):
        raise HTTPException(status_code=422, detail="Invalid search query")


def _reject_noncanonical_doc_pagination(request: Request, limit: int, offset: int) -> None:
    if not (
        canonical_integer_query_value(request.query_params.getlist("limit"), limit)
        and canonical_integer_query_value(request.query_params.getlist("offset"), offset)
    ):
        raise HTTPException(status_code=422, detail="Invalid pagination")


@router.post("")
async def create_doc(
    room_id: str,
    payload: CreateDocRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _member_perm = await require_role(room_id, current_user, db, min_role="member")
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
    room_id: str, request: Request,
    limit: int = Query(default=100, ge=1, le=100), offset: int = Query(default=0, ge=0, le=1000000),
    db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user),
) -> dict:
    _reject_noncanonical_doc_pagination(request, limit, offset)
    _perm = await require_role(room_id, current_user, db)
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
    request: Request,
    q: str = Query(min_length=1, max_length=256),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _reject_duplicate_doc_query(request)
    _perm = await require_role(room_id, current_user, db)
    await _reject_encrypted_room(db, room_id)
    _reject_unclean_doc_search_query(q)
    return {"results": await knowledge_service.search_docs(db, room_id, q)}


def _require_storable_doc_id(doc_id: str) -> None:
    if not _is_storable_id(doc_id):
        raise HTTPException(status_code=404, detail="Document not found")


@router.get("/{doc_id}")
async def get_doc(
    room_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    _perm = await require_role(room_id, current_user, db)
    await _reject_encrypted_room(db, room_id)
    _require_storable_doc_id(doc_id)
    doc = await knowledge_service.get_doc(db, room_id, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"doc": doc.to_dict()}
