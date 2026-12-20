"""Shared primitives for the local helper service."""
from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.identity import comparison_identity
from app.helper.models import AgentSeat, HelperCode, HelperDevice
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


PAIR_CODE_TTL_SECONDS = 600
JOIN_TICKET_TTL_SECONDS = 120
HELPER_TOKEN_PREFIX = "mhp_"
PAIR_CODE_PREFIX = "mpc_"
JOIN_TICKET_PREFIX = "mjt_"

# Bearer strings longer than this are rejected before any hashing or lookup.
_MAX_SECRET_LENGTH = 128
# Helper tokens refresh last_seen_at at most this often (heartbeat is 30s).
_LAST_SEEN_UPDATE_SECONDS = 60

_attempts: dict[tuple[str, str], deque] = defaultdict(deque)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_valid_helper_id(hid: object) -> bool:
    return isinstance(hid, str) and bool(hid) and "\0" not in hid and not any(0xD800 <= ord(c) <= 0xDFFF for c in hid)


async def _lock_helper_for_seat_lifecycle(db: AsyncSession, helper_id: str) -> HelperDevice | None:
    """Serialize helper revocation and seat creation before any room lifecycle lock."""
    if not _is_valid_helper_id(helper_id): return None
    statement = select(HelperDevice).where(HelperDevice.id == helper_id)
    if db.get_bind().dialect.name == "postgresql":
        statement = statement.with_for_update()
    return (await db.execute(statement.execution_options(populate_existing=True))).scalar_one_or_none()


def _room_locked_in_tx(db: AsyncSession, room_id: str) -> bool:
    c = db.info.get("_wave197b_locked_rooms")
    return c is not None and c[0] is db.sync_session.get_transaction() and room_id in c[1]


async def _lock_room_for_seat_lifecycle(db: AsyncSession, room_id: str) -> None:
    """Serialize seat/membership lifecycle transitions for one room on PostgreSQL."""
    if db.get_bind().dialect.name == "postgresql" and not _room_locked_in_tx(db, room_id):
        await db.execute(select(Room.id).where(Room.id == room_id).with_for_update())


def _digest(secret_text: str, salt: str) -> str:
    return hashlib.sha256((salt + ":" + secret_text).encode()).hexdigest()


def _mint(prefix: str, row_id: str) -> tuple[str, str, str]:
    """Return (presented_token, token_hash, token_salt); only the hash is stored."""
    presented = f"{prefix}{row_id}.{secrets.token_urlsafe(32)}"
    salt = secrets.token_hex(16)
    return presented, _digest(presented, salt), salt


def _row_id_from(presented: str, prefix: str) -> str | None:
    if not isinstance(presented, str): return None
    if not presented.startswith(prefix) or len(presented) > _MAX_SECRET_LENGTH:
        return None
    row_id = presented[len(prefix):].partition(".")[0]
    return _clean_row_id(row_id)


def _limit_attempt(user_id: str, action: str, limit: int, window: int):
    _check_limit_bounds(limit, window)
    now = time.monotonic()
    key = (user_id, action)
    attempts = _attempts[key]
    while attempts and attempts[0] <= now - window:
        attempts.popleft()
    if not attempts:
        del _attempts[key]
        attempts = _attempts[key]
    if len(attempts) >= limit:
        raise HTTPException(429, "Too many attempts")
    attempts.append(now)


def _reject_pair() -> None:
    raise HTTPException(409, "Pairing code unavailable")


def _reject_join() -> None:
    raise HTTPException(409, "Join ticket unavailable")


def _reject_helper() -> None:
    raise HTTPException(401, "Helper token invalid")


async def _find_code(db: AsyncSession, presented: str, prefix: str, kind: str) -> HelperCode | None:
    """Locate a HelperCode by the presented `<prefix><id>.<secret>` and verify its hash."""
    row_id = _row_id_from(presented, prefix)
    if row_id is None or any(0xD800 <= ord(c) <= 0xDFFF for c in presented):
        return None
    row = await db.get(HelperCode, row_id)
    if row is None or row.kind != kind:
        return None
    if not hmac.compare_digest(_digest(presented, row.code_salt), row.code_hash):
        return None
    return row


async def _find_helper_by_token(db: AsyncSession, bearer: str) -> HelperDevice | None:
    helper_id = _row_id_from(bearer, HELPER_TOKEN_PREFIX)
    if helper_id is None or any(0xD800 <= ord(c) <= 0xDFFF for c in bearer):
        return None
    helper = await db.get(HelperDevice, helper_id)
    if helper is None:
        return None
    if not hmac.compare_digest(_digest(bearer, helper.token_salt), helper.token_hash):
        return None
    return helper


async def _room_permission(db: AsyncSession, room_id: str, user_id: str) -> RoomPermission | None:
    statement = select(RoomPermission).where(
        RoomPermission.room_id == room_id, RoomPermission.user_id == user_id)
    if db.get_bind().dialect.name == "postgresql":
        statement = statement.with_for_update()
    return (await db.execute(statement)).scalar_one_or_none()


async def _check_owner_member_role_under_room_lock(db: AsyncSession, room_id: str, user_id: str) -> None:
    statement = (
        select(RoomPermission)
        .join(Room, Room.id == RoomPermission.room_id)
        .where(
            RoomPermission.room_id == room_id,
            RoomPermission.user_id == user_id,
            Room.is_active.is_(True),
        )
        .execution_options(populate_existing=True)
    )
    if db.get_bind().dialect.name == "postgresql":
        statement = statement.with_for_update(of=RoomPermission)
    permission = (await db.execute(statement)).scalar_one_or_none()
    if permission is None or permission.role not in ("owner", "member"):
        raise HTTPException(403, "Requires owner or member role")


async def _require_owner_member_role_locked(db: AsyncSession, room_id: str, user_id: str) -> None:
    """Re-check owner/member authority while holding the room lifecycle lock."""
    await _lock_room_for_seat_lifecycle(db, room_id)
    await _check_owner_member_role_under_room_lock(db, room_id, user_id)


def _agent_username(owner_id: str, agent_key: str) -> str:
    """Deterministic agent account name; unique index doubles as the create race guard.

    `manual:<uuid>` keys become `manual-<uuid>` so the name stays inside the
    account-name charset (`[\\w.-]`). Bound by schemas._AGENT_KEY (<= 43 chars),
    so the result never exceeds users.username's 64 characters.
    """
    return f"agent-{owner_id[:12]}-{agent_key.replace(':', '-')}"


async def _get_or_create_agent_user(db: AsyncSession, owner_id: str, agent_key: str,
                                    display_name: str) -> User:
    """One agent account per (owner, agent_key), user_type='agent', owner_user_id=owner.

    The deterministic username's unique index serializes concurrent first creation:
    the loser's INSERT raises IntegrityError, the session is rolled back (nothing
    else may be pending at this point) and the winner's row is re-read.
    """
    username = _agent_username(owner_id, agent_key)
    existing = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if existing is not None:
        if existing.user_type != "agent" or existing.owner_user_id != owner_id:
            raise HTTPException(409, "Agent identity conflict")
        if existing.display_name != display_name:
            existing.display_name = display_name
            await db.flush()
        return existing
    agent = User(
        username=username,
        comparison_username=comparison_identity(username),
        display_name=display_name,
        user_type="agent",
        owner_user_id=owner_id,
        owner_bound_at=_now(),
        password_hash=None,
        last_seen_at=_now(),
    )
    try:
        async with db.begin_nested():
            db.add(agent)
            await db.flush()
    except IntegrityError:
        existing = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if existing is None or existing.user_type != "agent" or existing.owner_user_id != owner_id:
            raise HTTPException(409, "Agent identity conflict") from None
        if existing.display_name != display_name:
            existing.display_name = display_name
            await db.flush()
        return existing
    return agent


async def _release_membership(db: AsyncSession, agent_user_id: str, room_id: str) -> None:
    """Drop the agent's RoomPermission once no live seat uses it in this room."""
    remaining = await db.scalar(select(func.count()).select_from(AgentSeat).where(
        AgentSeat.agent_user_id == agent_user_id,
        AgentSeat.room_id == room_id,
        AgentSeat.removed_at.is_(None)))
    if remaining:
        return
    await db.execute(delete(RoomPermission).where(
        RoomPermission.room_id == room_id, RoomPermission.user_id == agent_user_id))


def _clean_row_id(row_id: str) -> str | None:
    if not row_id or any(c.isspace() or ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in row_id):
        return None
    return row_id


def _check_limit_bounds(limit: int, window: int) -> None:
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer")
    if isinstance(window, bool) or not isinstance(window, (int, float)) or not math.isfinite(window) or window <= 0:
        raise ValueError("window must be positive")
