"""Shared state and helpers for the legacy dialogue JSON-RPC surface."""
from __future__ import annotations

import asyncio
import logging
import math
import re
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

from fastapi import HTTPException

from app.core.text import has_visually_blank_chars, is_invisible_unicode_modifier, metadata_text_is_clean

logger = logging.getLogger("app.a2a.server")

# ── Legacy dialogue RPC methods ────────────────────────

MAX_DIALOGUES = 128
MAX_DIALOGUE_PARTICIPANTS = 8
MAX_RUNNING_LOOPS = 5
DIALOGUE_RETENTION_SECONDS = 60
MAX_DIALOGUE_ID_CHARS = 128
MAX_DIALOGUE_ROOM_ID_CHARS = 36
MAX_DIALOGUE_AGENT_NAME_CHARS = 128
MAX_DIALOGUE_TOPIC_CHARS = 1024
MAX_DIALOGUE_REASON_CHARS = 256
MAX_DIALOGUE_CONTENT_CHARS = 8192
MAX_DIALOGUE_SENDER_CHARS = 128
_DIALOGUE_ROOM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,35}$")

def _validate_dialogue_room_id(room_id: str) -> str:
    if not isinstance(room_id, str):
        raise HTTPException(status_code=400, detail="room_id has an unsafe storage shape")
    if not _DIALOGUE_ROOM_ID_RE.fullmatch(room_id):
        raise HTTPException(status_code=400, detail="room_id has an unsafe storage shape")
    return room_id


DIALOGUES: dict[str, dict] = {}
RUNNING_LOOPS: set[str] = set()
_CLEANUP_TASKS: set[asyncio.Task] = set()


def _server_module():
    from app.a2a import server
    return server


def _session():
    return _server_module().async_session()


async def _require_dialogue_room_role(db, room_id: str, user_id: str, *, allow_viewer: bool = False):
    """Require an existing room and an explicit permission record for the user."""
    from sqlalchemy import select
    from sqlalchemy.orm import joinedload
    from app.models.room import Room
    from app.models.room_permission import RoomPermission

    # "Authorize before touching the room row" remains the trust order here:
    # SQLAlchemy fetches the room only as a joined column of the permission
    # probe, so a missing permission still performs no room lookup at all.
    # Permission rows are FK-backed in
    # production, so a missing permission yields the same 403 whether the room
    # exists or not; it never becomes an existence oracle.
    result = await db.execute(select(RoomPermission).where(
        RoomPermission.room_id == room_id,
        RoomPermission.user_id == user_id,
    ).options(
        joinedload(RoomPermission.room),
    ).execution_options(populate_existing=True))
    permission = result.scalar_one_or_none()
    allowed_roles = {"owner", "member", "viewer"} if allow_viewer else {"owner", "member"}
    if permission is None or permission.role not in allowed_roles:
        message = "Insufficient permission to read dialogue" if allow_viewer else "Requires member or owner role"
        raise HTTPException(status_code=403, detail=message)

    # The joined load has already populated this identity-map row, so the
    # compatibility db.get below normally costs no additional SELECT.
    room = await db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if not room.is_active or room.transport != "hub":
        raise HTTPException(status_code=403, detail="Dialogues require an active hub room")
    return room, permission


def _now() -> datetime:
    return datetime.now(timezone.utc)

def _aware_datetime(value) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _dialogue_cleanup_deadline(dialogue: dict) -> datetime:
    ended = _aware_datetime(dialogue.get("ended_at"))
    expires = _aware_datetime(dialogue.get("expires_at"))
    created = _aware_datetime(dialogue.get("created_at"))
    base = ended or expires or created
    if base is None:
        return _now()
    return base + timedelta(seconds=DIALOGUE_RETENTION_SECONDS)


def _dialogue_is_expired(dialogue: dict, now: datetime | None = None) -> bool:
    expires = _aware_datetime(dialogue.get("expires_at"))
    current = _aware_datetime(now) if now is not None else _now()
    return expires is not None and (current or _now()) >= expires


def _sweep_dialogues(now: datetime | None = None) -> int:
    """Remove retained terminal/expired entries during registry access."""
    current = (_aware_datetime(now) if now is not None else None) or _now()
    removed = 0
    for dialogue_id, dialogue in list(DIALOGUES.items()):
        if dialogue_id in RUNNING_LOOPS:
            continue
        if _dialogue_cleanup_deadline(dialogue) <= current:
            DIALOGUES.pop(dialogue_id, None)
            removed += 1
    return removed


def _require_dialogue_capacity() -> None:
    _sweep_dialogues()
    if len(DIALOGUES) >= MAX_DIALOGUES:
        raise HTTPException(status_code=429, detail="Too many dialogues; retry after retention cleanup")


_MACHINE_IDENTITY_FIELDS = frozenset({
    "room_id",
    "initiator_agent",
    "participant",
    "dialogue_id",
    "sender_id",
    "sender_name",
    "target_agent",
})


def _reject_invisible_machine_text(clean: str, field: str) -> None:
    if any(
        unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        or is_invisible_unicode_modifier(ch)
        for ch in clean
    ) or has_visually_blank_chars(clean):
        raise HTTPException(status_code=400, detail=f"{field} contains forbidden control characters")


def _bounded_text(
    value,
    max_chars: int,
    field: str,
    *,
    exact: bool = True,
    multiline: bool = False,
) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail=f"{field} must be a string")
    if exact and value != value.strip():
        raise HTTPException(status_code=400, detail=f"{field} must not have leading or trailing whitespace")
    clean = value if exact else value.strip()
    if len(clean) > max_chars:
        raise HTTPException(status_code=400, detail=f"{field} is too long")
    if not metadata_text_is_clean(clean, allow_newline=multiline):
        raise HTTPException(status_code=400, detail=f"{field} contains forbidden control characters")
    if field in _MACHINE_IDENTITY_FIELDS:
        _reject_invisible_machine_text(clean, field)
    return clean


def _bounded_int(value, default: int, minimum: int, maximum: int, field: str) -> int:
    if value is None or value == "":
        raw = default
    elif type(value) is not int:
        raise HTTPException(status_code=400, detail=f"{field} must be an integer")
    else:
        raw = value
    return max(minimum, min(raw, maximum))


def _bounded_participants(value) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        raise HTTPException(status_code=400, detail="participants must be a list")
    if len(value) > MAX_DIALOGUE_PARTICIPANTS:
        raise HTTPException(status_code=400, detail="too many dialogue participants (max 8)")
    return value



def _dialogue_state_lock(dialogue: dict) -> asyncio.Lock:
    lock = dialogue.get("_state_lock")
    if not isinstance(lock, asyncio.Lock):
        lock = asyncio.Lock()
        dialogue["_state_lock"] = lock
    return lock


def _serialize_dialogue(dialogue: dict) -> dict:
    data = dialogue.copy()
    data.pop("_state_lock", None)
    for key in ("created_at", "expires_at", "ended_at"):
        value = data.get(key)
        if isinstance(value, datetime):
            data[key] = value.isoformat()
    return data


def _normalize_participants(participants: list[str], initiator: str) -> list[str]:
    seen: set[str] = set()
    normalized: list[str] = []
    for name in [initiator, *participants]:
        if not isinstance(name, str):
            continue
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
                parent_id=None,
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
            "content": None,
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
        @wraps(fn)
        async def bounded_rpc(*args, **kwargs):
            _sweep_dialogues()
            return await fn(*args, **kwargs)

        DIALOGUE_METHODS[name] = bounded_rpc
        return bounded_rpc
    return wrapper


def _schedule_dialogue_cleanup(dialogue_id: str, delay_seconds: int = 60) -> None:
    if (
        isinstance(delay_seconds, bool)
        or not isinstance(delay_seconds, (int, float))
        or not math.isfinite(delay_seconds)
        or delay_seconds < 0
    ):
        raise ValueError("delay_seconds must be non-negative")
    async def _delayed_cleanup(did=dialogue_id):
        await asyncio.sleep(delay_seconds)
        DIALOGUES.pop(did, None)

    task = asyncio.create_task(_delayed_cleanup())
    if task is not None:
        _CLEANUP_TASKS.add(task)
        task.add_done_callback(_CLEANUP_TASKS.discard)
