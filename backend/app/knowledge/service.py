"""Knowledge document service."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.invites_support import _require_role_for_update
from app.knowledge.models import KnowledgeDoc
from app.models.user import User
from app.permissions.service import PermissionDenied, _is_storable_id


def _snippet(content: str, query: str, size: int = 120) -> str:
    if not isinstance(content, str) or not isinstance(query, str) or type(size) is not int or size <= 0:
        return ""
    size = min(size, 4096)
    index = content.lower().find(query.lower())
    if index < 0:
        return content[:size]
    start = max(index - 40, 0)
    end = min(index + len(query) + 80, len(content))
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(content) else ""
    return f"{prefix}{content[start:end]}{suffix}"


async def _enforce_doc_write_boundaries(db: AsyncSession, room, author_id: str) -> None:
    """Close the write serialization gap after the room/member lock is held."""
    if room.transport == "xmtp":
        raise HTTPException(status_code=409, detail="body_not_on_hub")
    locked_author = await db.get(User, author_id, populate_existing=True, with_for_update=True)
    if locked_author is None or not locked_author.is_active:
        raise PermissionDenied("No access to this room")


def _validate_doc_text(title: object, content: object) -> None:
    for text_field in (title, content):
        if (
            not isinstance(text_field, str)
            or "\0" in text_field
            or any(0xD800 <= ord(ch) <= 0xDFFF for ch in text_field)
        ):
            raise ValueError("invalid knowledge document text")


async def create_doc(
    db: AsyncSession,
    room_id: str,
    title: str,
    content: str,
    author_id: str | None = None,
    *,
    commit: bool = True,
) -> KnowledgeDoc:
    if author_id is None:
        raise ValueError("knowledge documents require an authenticated author")
    _validate_doc_text(title, content)
    author = await db.get(User, author_id) if _is_storable_id(author_id) else None
    if author is None:
        raise ValueError("knowledge document author does not exist")
    room, _permission = await _require_role_for_update(db, room_id, author, min_role="member")
    await _enforce_doc_write_boundaries(db, room, author_id)
    doc = KnowledgeDoc(
        room_id=room_id,
        title=title,
        content=content,
        author_id=author_id,
    )
    db.add(doc)
    if commit:
        await db.commit()
        return doc
    await db.flush()
    return doc


async def list_docs(
    db: AsyncSession,
    room_id: str,
    *,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[KnowledgeDoc], bool]:
    if not _is_storable_id(room_id):
        return [], False
    if type(limit) is not int or limit < 1 or type(offset) is not int or offset < 0:
        raise ValueError("limit must be >= 1 and offset must be >= 0")
    if offset > 2**63 - 1:
        return [], False
    result = await db.execute(
        select(KnowledgeDoc)
        .where(KnowledgeDoc.room_id == room_id)
        .order_by(KnowledgeDoc.updated_at.desc(), KnowledgeDoc.id)
        .offset(offset)
        .limit(limit + 1)
    )
    docs = list(result.scalars().all())
    return docs[:limit], len(docs) > limit


async def get_doc(db: AsyncSession, room_id: str, doc_id: str) -> KnowledgeDoc | None:
    if not _is_storable_id(room_id) or not _is_storable_id(doc_id):
        return None
    result = await db.execute(
        select(KnowledgeDoc).where(
            KnowledgeDoc.room_id == room_id,
            KnowledgeDoc.id == doc_id,
        )
    )
    return result.scalars().first()


async def search_docs(db: AsyncSession, room_id: str, query: str) -> list[dict]:
    if not _is_storable_id(room_id) or not _is_storable_id(query):
        return []
    if len(query) > 256 or any(ord(ch) < 32 or ord(ch) == 127 for ch in query):
        return []
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    result = await db.execute(
        select(KnowledgeDoc)
        .where(
            KnowledgeDoc.room_id == room_id,
            or_(
                KnowledgeDoc.title.ilike(f"%{escaped}%", escape="\\"),
                KnowledgeDoc.content.ilike(f"%{escaped}%", escape="\\"),
            ),
        )
        .order_by(KnowledgeDoc.updated_at.desc())
        .order_by(KnowledgeDoc.id)
        .limit(20)
    )
    return [
        {
            "id": doc.id,
            "title": doc.title,
            "snippet": _snippet(doc.content, query),
            "updated_at": doc.updated_at.isoformat(),
        }
        for doc in result.scalars().all()
    ]
