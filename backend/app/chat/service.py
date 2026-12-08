from __future__ import annotations
"""Chat service: message persistence and retrieval."""

from datetime import datetime, timedelta, timezone
from typing import Literal

import logging
from sqlalchemy import select, delete, update
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

from app.chat.models import Message
from app.chat.plaintext_guard import PlaintextStorageForbidden
from app.config import get_settings
from app.agent.identity import comparison_identity
from app.models.room import Room
from app.models.user import User

settings = get_settings()

MessageType = Literal[
    "text", "system", "task", "proposal", "report", "approval_request"
]


def retention_cutoff() -> datetime:
    """Messages older than this UTC timestamp are expired."""
    return datetime.now(timezone.utc) - timedelta(days=settings.message_retention_days)


async def cleanup_expired_messages() -> int:
    """Delete messages older than the configured retention period with safe FK nullification.

    Runs on its own session: a rollback here must never discard the caller's
    uncommitted work, and its commit must never flush the caller's transaction
    early.
    """
    from app.core.database import async_session

    try:
        async with async_session() as db:
            cutoff = retention_cutoff()
            expired_subquery = select(Message.id).where(Message.created_at < cutoff)

            # 1. Nullify tasks referencing expired messages
            from app.a2a.models import A2ATask
            await db.execute(
                update(A2ATask)
                .where(A2ATask.source_message_id.in_(expired_subquery))
                .values(source_message_id=None)
            )

            # 2. Nullify replies referencing expired parent messages
            await db.execute(
                update(Message)
                .where(Message.parent_id.in_(expired_subquery))
                .values(parent_id=None)
            )

            stmt = (
                delete(Message)
                .where(Message.created_at < cutoff)
                .execution_options(synchronize_session=False)
            )
            result = await db.execute(stmt)
            await db.commit()
            return result.rowcount or 0
    except Exception:
        logger.warning("Failed to cleanup expired messages; details suppressed")
        return 0


async def save_message(
    db: AsyncSession,
    room_id: str,
    sender_id: str,
    sender_type: str = "human",
    sender_name: str | None = None,
    content: str = "",
    msg_type: MessageType = "text",
    parent_id: str | None = None,
    client_message_id: str | None = None,
) -> Message:
    """Persist a message and return it."""
    room = await db.get(Room, room_id)
    if room is not None and room.transport == "xmtp":
        raise PlaintextStorageForbidden(room_id)

    if client_message_id is not None:
        import re
        if not isinstance(client_message_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", client_message_id):
            raise ValueError("Invalid message idempotency key")
        # Same lock as counter allocation: concurrent retry cannot pass this
        # existence check before the original writer commits or rolls back.
        await db.execute(update(Room).where(Room.id == room_id).values(message_seq=Room.message_seq))
        previous = (await db.execute(select(Message).where(Message.room_id == room_id,
            Message.sender_id == sender_id, Message.client_message_id == client_message_id))).scalar_one_or_none()
        if previous is not None:
            if (previous.content, previous.msg_type, previous.parent_id, previous.sender_type) != (content, msg_type, parent_id, sender_type):
                raise ValueError("Message idempotency conflict")
            previous.replayed = True
            await db.commit()
            return previous
    user = await db.get(User, sender_id)
    if user is None:
        display_name = sender_name or sender_id[:128]
        # Only other place besides registration that constructs a User row.
        # comparison_username is written here too so the UNIQUE index added by
        # migration i90c20261017 stays consistent with the registration path.
        legacy_username = sender_id[:64]
        db.add(
            User(
                id=sender_id,
                username=legacy_username,
                comparison_username=comparison_identity(legacy_username),
                display_name=display_name[:128],
                user_type=sender_type if sender_type in {"human", "agent"} else "human",
            )
        )
    elif sender_name:
        # Update display_name if provided
        user.display_name = sender_name[:128]

    await db.flush()

    message = Message(
        room_id=room_id,
        sender_id=sender_id,
        sender_type=sender_type,
        sender_name=sender_name,
        content=content,
        msg_type=msg_type,
        parent_id=parent_id,
        client_message_id=client_message_id,
    )
    db.add(message)
    await db.commit()
    return message


async def list_messages(
    db: AsyncSession,
    room_id: str,
    page: int = 1,
    limit: int = 50,
) -> list[Message]:
    """Get retained messages for a room.

    Page 1 returns the newest retained messages, ordered oldest → newest for
    chat display. Older pages walk backward through history.
    """
    stmt = (
        select(Message)
        .where(
            Message.room_id == room_id,
            Message.created_at >= retention_cutoff(),
        )
        .order_by(Message.room_seq.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(reversed(result.scalars().all()))


async def resolve_room(db: AsyncSession, identifier: str) -> Room | None:
    """Resolve a room by exact ID first, or fallback to exact name match."""
    room = await db.get(Room, identifier)
    if room:
        return room
    stmt = select(Room).where(Room.name == identifier, Room.is_active == True).limit(2)
    result = await db.execute(stmt)
    matches = result.scalars().all()
    # Name lookup is a legacy convenience, never an arbiter between same-named
    # rooms. Exact ids remain unambiguous; ambiguous names fail closed.
    return matches[0] if len(matches) == 1 else None


async def get_or_create_room(
    db: AsyncSession,
    room_id: str,
    name: str = "Default Room",
    description: str = "",
) -> Room:
    """Get room by id or name, or create if not exists (for bootstrapping)."""
    room = await resolve_room(db, room_id)
    if room:
        return room
    # Agent channels are hidden from room listings
    is_agent_channel = room_id.startswith("_agent_")
    room = Room(
        id=room_id,
        name=name,
        description=description,
        is_active=not is_agent_channel,
        transport="hub" if is_agent_channel else "xmtp",
    )
    db.add(room)
    await db.commit()
    return room
