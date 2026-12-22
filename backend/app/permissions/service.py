"""Room membership lookup and role policy."""

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


class PermissionDenied(Exception):
    """The current user cannot access a room or perform the requested action."""


_ROLE_HIERARCHY = {"viewer": 0, "member": 1, "owner": 2}


async def get_room_permission(
    room_id: str,
    user: User,
    db: AsyncSession,
) -> RoomPermission | None:
    if user is None: return None
    if not _ids_ok(room_id, user.id): return None
    stmt = select(RoomPermission).where(
        RoomPermission.room_id == room_id,
        RoomPermission.user_id == user.id,
    )
    result = await db.execute(stmt)
    return result.scalars().first()


async def get_room_access(
    room_id: str,
    user: User,
    db: AsyncSession,
) -> tuple[Room | None, RoomPermission | None]:
    if user is None: return None, None
    if not _ids_ok(room_id, user.id): return None, None
    row = (await db.execute(
        select(Room, RoomPermission)
        .select_from(Room)
        .outerjoin(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == user.id,
            ),
        )
        .where(Room.id == room_id)
        .execution_options(populate_existing=True)
    )).first()
    if row is None:
        return None, None
    return row


def ensure_room_role(
    room: Room | None,
    permission: RoomPermission | None,
    min_role: str = "viewer",
) -> RoomPermission:
    """Apply the role policy after the boundary row has been loaded.

    The transient room reference keeps the already loaded identity-map row
    reachable for callers that immediately perform a transport gate through
    the same session; it is never serialized or persisted separately.
    """
    if permission is None or permission.role not in _ROLE_HIERARCHY or not room or not room.is_active:
        raise PermissionDenied("No access to this room")
    if not isinstance(min_role, str) or min_role not in _ROLE_HIERARCHY:
        raise PermissionDenied(f"Requires {min_role} role")
    if _ROLE_HIERARCHY[permission.role] < _ROLE_HIERARCHY.get(min_role, 0):
        raise PermissionDenied(f"Requires {min_role} role")
    permission._access_room = room
    return permission


def roles_at_least(min_role: str) -> tuple[str, ...]:
    if not isinstance(min_role, str) or min_role not in _ROLE_HIERARCHY:
        return ()
    minimum = _ROLE_HIERARCHY[min_role]
    return tuple(role for role, rank in _ROLE_HIERARCHY.items() if rank >= minimum)


async def require_role(room_id: str, user: User, db: AsyncSession, min_role: str = "viewer") -> RoomPermission:
    """Require at least the specified role in a room. Raises PermissionDenied if insufficient."""
    room, permission = await get_room_access(room_id, user, db)
    return ensure_room_role(room, permission, min_role)


def _is_storable_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and "\0" not in value
        and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)
    )


def _ids_ok(room_id: object, user_id: object) -> bool:
    return _is_storable_id(room_id) and _is_storable_id(user_id)
