"""Shared state and helpers for the legacy dialogue JSON-RPC surface."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException

from app.chat.models import Message as ChatMessage

logger = logging.getLogger("app.a2a.server")

# ── Legacy dialogue RPC methods ────────────────────────

DIALOGUES: dict[str, dict] = {}
RUNNING_LOOPS: set[str] = set()
DIALOGUE_METHODS: dict[str, callable] = {}


def _server_module():
    from app.a2a import server
    return server


def _session():
    return _server_module().async_session()

async def _require_dialogue_room_role(db, room_id: str, user_id: str, *, allow_viewer: bool = False):
    """Require an existing room and an explicit permission record for the user."""
    from sqlalchemy import select
    from app.models.room import Room
    from app.models.room_permission import RoomPermission

    room = await db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")

    result = await db.execute(select(RoomPermission).where(
        RoomPermission.room_id == room_id,
        RoomPermission.user_id == user_id,
    ))
    permission = result.scalar_one_or_none()
    allowed_roles = {"owner", "member", "viewer"} if allow_viewer else {"owner", "member"}
    if permission is None or permission.role not in allowed_roles:
        message = "Insufficient permission to read dialogue" if allow_viewer else "Requires member or owner role"
        raise HTTPException(status_code=403, detail=message)
    return room, permission

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _serialize_dialogue(dialogue: dict) -> dict:
    data = dialogue.copy()
    for key in ("created_at", "expires_at", "ended_at"):
        value = data.get(key)
        if isinstance(value, datetime):
            data[key] = value.isoformat()
    return data


def _normalize_participants(participants: list[str], initiator: str) -> list[str]:
    seen: set[str] = set()
    normalized: list[str] = []
    for name in [initiator, *participants]:
        clean = str(name).strip()
        if not clean or clean.lower() in seen:
            continue
        seen.add(clean.lower())
        normalized.append(clean)
    return normalized


def _dialogue_peer(dialogue: dict, sender_name: str, target_agent: str | None) -> str:
    if target_agent:
        return target_agent
    for participant in dialogue["participants"]:
        if participant.lower() != sender_name.lower():
            return participant
    raise DialogueError("target_agent is required for single-participant dialogues")


async def _save_room_message(
    room_id: str,
    sender_id: str,
    sender_name: str,
    content: str,
    dialogue_id: str,
) -> dict:
    from app.chat.plaintext_guard import PlaintextStorageForbidden

    try:
        async with _session() as db:
            await _server_module().chat_service.get_or_create_room(
                db, room_id, name=f"Room {room_id[:8]}"
            )
            message = await _server_module().chat_service.save_message(
                db=db,
                room_id=room_id,
                sender_id=sender_id,
                sender_type="agent",
                sender_name=sender_name,
                content=content,
                msg_type="text",
                # Dialogue IDs are not message foreign keys.
                parent_id=dialogue_id if await db.get(ChatMessage, dialogue_id) else None,
            )
            payload = message.to_dict()
            payload["dialogue_id"] = dialogue_id
            return payload
    except PlaintextStorageForbidden:
        # Encrypted room text must never reach hub storage or broadcasts.
        return {
            "id": str(uuid.uuid4()),
            "room_id": room_id,
            "sender_id": sender_id,
            "sender_type": "agent",
            "sender_name": sender_name,
            "content": None,
            "msg_type": "text",
            "parent_id": dialogue_id,
            "created_at": _now().isoformat(),
            "persistence": "refused_encrypted",
        }
    except Exception:
        logger.warning("dialogue message persistence failed")
        return {
            "id": str(uuid.uuid4()),
            "room_id": room_id,
            "sender_id": sender_id,
            "sender_type": "agent",
            "sender_name": sender_name,
            "content": content,
            "msg_type": "text",
            "parent_id": dialogue_id,
            "created_at": _now().isoformat(),
            "persistence": "failed",
        }

class DialogueError(ValueError):
    """Public dialogue validation messages; never wrap underlying exceptions."""


DIALOGUE_METHODS: dict[str, callable] = {}


def rpc_method(name: str):
    def wrapper(fn):
        DIALOGUE_METHODS[name] = fn
        return fn
    return wrapper



def _schedule_dialogue_cleanup(dialogue_id: str, delay_seconds: int = 60) -> None:
    import asyncio

    async def _delayed_cleanup(did=dialogue_id):
        await asyncio.sleep(delay_seconds)
        DIALOGUES.pop(did, None)
        RUNNING_LOOPS.discard(did)

    asyncio.create_task(_delayed_cleanup())
