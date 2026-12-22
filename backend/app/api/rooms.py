"""Room API: create and list rooms, backed by PostgreSQL."""

from __future__ import annotations

import json
import re
from base64 import b64decode, urlsafe_b64encode
from datetime import datetime, timezone
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, case, delete, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.json_boundary import json_tree_has_nonfinite_number
from app.core.security import get_current_user
from app.core.text import (
    has_invisible_metadata_chars,
    metadata_text_is_clean,
    normalize_visible_name,
    validate_xmtp_group_id,
)
from app.models.room import Room
from app.models.user import User
from app.models.room_permission import RoomPermission
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.api.invites_support import _require_role_for_update
from app.permissions.service import _is_storable_id

def _rq(room_id: str) -> None:
    if not _is_storable_id(room_id) or len(room_id) > 120 or room_id != room_id.strip():
        raise HTTPException(status_code=403, detail="只有房主可以执行此操作")


def _cp(created_at, room_id) -> str:
    if not isinstance(created_at, str) or not isinstance(room_id, str) or room_id != room_id.strip():
        raise ValueError
    return created_at


router = APIRouter(prefix="/api/v1/rooms", tags=["rooms"])

ROOM_PAGE_SIZE = 100
RoomCursor = Annotated[str | None, Query(max_length=160)]


def encode_room_cursor(created_at: datetime, room_id: str) -> str:
    payload = json.dumps([created_at.isoformat(), room_id], separators=(",", ":"))
    return urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def room_page_after(cursor: str | None):
    if cursor is None:
        return True
    try:
        payload = b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
        values = json.loads(payload)
        if not isinstance(values, list) or len(values) != 2:
            raise ValueError
        created_at, room_id = values
        if not metadata_text_is_clean(room_id) or has_invisible_metadata_chars(room_id):
            raise ValueError
        created_at = datetime.fromisoformat(created_at)
        if created_at.tzinfo is None or created_at.utcoffset() is None:
            raise ValueError
        created_at = created_at.astimezone(timezone.utc)
        if not isinstance(room_id, str) or not 1 <= len(room_id) <= 36 or "\0" in room_id:
            raise ValueError
        _cp(created_at.isoformat(), room_id)
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(422, "Invalid room cursor") from None
    return or_(
        Room.created_at < created_at,
        and_(Room.created_at == created_at, Room.id > room_id),
    )

# settings_json size guard: metadata only, never a place for document bodies.
_MAX_SETTINGS_BYTES = 8 * 1024
_SAFE_SETTINGS_KEYS = frozenset({
    "template_key",
    "house_rules",
    "team_config_markdown",
    "default_max_rounds",
    "suggested_scopes",
    "routines",
})
_FORBIDDEN_PLAINTEXT_KEY_NAMES = frozenset({
    "content",
    "body",
    "text",
    "message",
    "messages",
    "payload",
    "plaintext",
    "secret",
    "private_key",
    "key",
    "transcript",
    "note",
    "notes",
})


class CreateRoomRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    transport: Literal["xmtp"] = "xmtp"

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = normalize_visible_name(value)
        if cleaned is None:
            raise ValueError("房间名称不能为空白或不可见字符")
        return cleaned

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str) -> str:
        if len(value) > 1024:
            raise ValueError("房间简介不能超过 1024 个字符")
        return normalize_visible_name(value) or ""


class RoomSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    settings: dict = Field(default_factory=dict)


def _settings_scope_strings(value, _depth: int = 0):
    """Yield every scope string under a '*scope*'-named key, list OR dict key."""
    if _depth > 6:
        raise HTTPException(status_code=422, detail="settings_json is too deeply nested")
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and "scope" in key.lower():
                if isinstance(item, (list, tuple)):
                    for entry in item:
                        if not isinstance(entry, str):
                            raise HTTPException(
                                status_code=422, detail="scope lists must contain strings"
                            )
                        yield entry
                elif isinstance(item, dict):
                    for k, v in item.items():
                        if not isinstance(k, str):
                            raise HTTPException(
                                status_code=422, detail="scope maps must have string keys"
                            )
                        if k.strip() != "*":
                            yield k
                        yield from _settings_scope_strings(v, _depth + 1)
                else:
                    yield from _settings_scope_strings(item, _depth + 1)
            else:
                yield from _settings_scope_strings(item, _depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _settings_scope_strings(item, _depth + 1)


def _walk_forbidden_settings_tokens(value, scope_is_forbidden, _depth: int = 0) -> None:
    """Unconditionally reject bare forbidden scope tokens in keys or values."""
    if _depth > 6:
        raise HTTPException(status_code=422, detail="settings_json is too deeply nested")
    if isinstance(value, str):
        if scope_is_forbidden(value):
            raise HTTPException(
                status_code=422, detail="settings contains a forbidden scope"
            )
    elif isinstance(value, dict):
        for k, item in value.items():
            if isinstance(k, str) and scope_is_forbidden(k):
                raise HTTPException(
                    status_code=422, detail="settings contains a forbidden scope"
                )
            _walk_forbidden_settings_tokens(item, scope_is_forbidden, _depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _walk_forbidden_settings_tokens(item, scope_is_forbidden, _depth + 1)


def _is_schema_settings_key(path: tuple[str, ...], key: str) -> bool:
    if not path:
        return key in _SAFE_SETTINGS_KEYS
    if path == ("house_rules",):
        return key in {"scopes", "notes", "corrections"}
    if path == ("house_rules", "corrections"):
        return key in {"title", "rule_text", "author_id", "source_approval_id", "doc_id", "created_at"}
    if path == ("routines",):
        return key in {
            "id", "name", "seat_ref", "preset_id", "prompt_template",
            "cadence", "mode", "enabled", "max_runs_per_day", "output_kind",
        }
    if path == ("routines", "cadence"):
        return key in {"kind", "hour", "weekday", "interval_hours"}
    return False


def _reject_plaintext_carrier_keys(value, _path: tuple[str, ...] = (), _depth: int = 0) -> None:
    if _depth > 6:
        raise HTTPException(status_code=422, detail="settings_json is too deeply nested")
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise HTTPException(status_code=422, detail="settings keys must be strings")
            normalized = key.strip().lower()
            if not _is_schema_settings_key(_path, normalized):
                parts = [part for part in re.split(r"[^a-z0-9]+", normalized) if part]
                if normalized in _FORBIDDEN_PLAINTEXT_KEY_NAMES or any(
                    part in _FORBIDDEN_PLAINTEXT_KEY_NAMES for part in parts
                ):
                    raise HTTPException(status_code=422, detail="settings contains a plaintext-carrying key")
            _reject_plaintext_carrier_keys(item, _path + (normalized,), _depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _reject_plaintext_carrier_keys(item, _path, _depth + 1)


def _validate_safe_settings_schema(settings: dict, validate_scope_list) -> None:
    from app.api.templates import (
        _MAX_DEFAULT_MAX_ROUNDS,
        _MAX_HOUSE_RULE_NOTE_CHARS,
        _MAX_HOUSE_RULE_NOTES,
        _MAX_TEAM_CONFIG_CHARS,
        _validate_house_rules,
    )

    if not isinstance(settings, dict):
        raise HTTPException(status_code=422, detail="settings must be an object")
    if any(not isinstance(key, str) or key not in _SAFE_SETTINGS_KEYS for key in settings):
        raise HTTPException(status_code=422, detail="settings contains unsupported keys")

    if "template_key" in settings:
        value = settings["template_key"]
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > 64
            or not metadata_text_is_clean(value)
            or has_invisible_metadata_chars(value)
        ):
            raise HTTPException(status_code=422, detail="template_key must be a bounded string")

    if "house_rules" in settings:
        value = settings["house_rules"]
        if isinstance(value, dict):
            _validate_house_rules(value)
        elif isinstance(value, list):
            if len(value) > _MAX_HOUSE_RULE_NOTES or any(
                not isinstance(note, str)
                or len(note) > _MAX_HOUSE_RULE_NOTE_CHARS
                or not metadata_text_is_clean(note, allow_newline=True)
                for note in value
            ):
                raise HTTPException(status_code=422, detail="house_rules notes are too large")
        else:
            raise HTTPException(status_code=422, detail="house_rules must be an object")

    if "team_config_markdown" in settings:
        value = settings["team_config_markdown"]
        if (
            not isinstance(value, str)
            or len(value) > _MAX_TEAM_CONFIG_CHARS
            or not metadata_text_is_clean(value, allow_newline=True)
        ):
            raise HTTPException(status_code=422, detail="team_config_markdown must be a bounded string")

    if "default_max_rounds" in settings:
        value = settings["default_max_rounds"]
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= _MAX_DEFAULT_MAX_ROUNDS:
            raise HTTPException(status_code=422, detail="default_max_rounds is out of range")

    if "suggested_scopes" in settings:
        value = settings["suggested_scopes"]
        if not isinstance(value, list):
            raise HTTPException(status_code=422, detail="suggested_scopes must be a list")
        validate_scope_list(value, field="settings suggested_scopes")

    if "routines" in settings:
        from app.routines.schemas import validate_routines

        validate_routines(settings["routines"])


def validate_room_settings_payload(settings: dict) -> dict:
    """Validate safe metadata + hard-forbidden scope rules for settings_json."""
    from app.api.invites_support import scope_is_forbidden, validate_scope_list

    _cf(settings)
    try:
        serialized = json.dumps(settings, ensure_ascii=False)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="settings must be JSON-serializable") from None
    if len(serialized.encode("utf-8")) > _MAX_SETTINGS_BYTES:
        raise HTTPException(status_code=422, detail="settings payload too large")

    _validate_safe_settings_schema(settings, validate_scope_list)
    _reject_plaintext_carrier_keys(settings)

    scoped = list(_settings_scope_strings(settings))
    if scoped:
        validate_scope_list(scoped, field="settings scopes")
    _walk_forbidden_settings_tokens(settings, scope_is_forbidden)
    return settings


@router.patch("/{room_id}/settings")
async def update_room_settings(
    room_id: str,
    payload: RoomSettingsRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Store safe room metadata (house-rules suggestions, template metadata).

    m1/WP9: settings_json may carry template keys, house_rules suggestions and
    scope *suggestions* — but never plaintext content, and any scope-shaped
    string or dict key must clear the same hard-forbidden list as invite
    proposed_scopes (Hub suggestions can tighten, never widen, member-side
    rules). Each write bumps settings_version so helpers detect the change via
    heartbeat.
    """
    room, _permission = await _require_role_for_update(db, room_id, current_user, min_role="owner")

    await _validate_routine_seats(db, room, payload.settings)
    validate_room_settings_payload(payload.settings)
    if room.settings_version >= 2**31 - 1:
        raise HTTPException(status_code=409, detail="房间设置版本已达上限，无法继续修改")
    room.settings_json = payload.settings
    room.settings_version += 1
    await db.commit()
    return {
        "room_id": room.id,
        "settings_version": room.settings_version,
        "settings_json": room.settings_json,
    }


async def _validate_routine_seats(db: AsyncSession, room: Room, settings) -> None:
    """Wave 128B: every routines[].seat_ref must resolve to a live seat of
    this room (no silent downgrade). Bounded pre-check for well-formed
    entries only — validate_room_settings_payload still rejects every
    malformed shape before the write, and this runs before any assignment
    so a rejection leaves settings_json/settings_version untouched.
    """
    routines = settings.get("routines") if isinstance(settings, dict) else None
    if not isinstance(routines, list) or not 1 <= len(routines) <= 4:
        return
    refs = [
        routine.get("seat_ref")
        for routine in routines
        if isinstance(routine, dict)
        and isinstance(routine.get("seat_ref"), str)
        and routine.get("seat_ref").strip()
    ]
    if not refs:
        return
    from app.routines.engine import resolve_room_seat, resolve_room_seats

    # One batched SELECT primes this transaction's seat resolution; the
    # per-ref checks below then answer from that snapshot instead of
    # issuing one SELECT per routine. The first unresolvable ref in
    # routine order still rejects the whole write.
    await resolve_room_seats(db, room.id, refs)
    for routine in routines:
        ref = routine.get("seat_ref") if isinstance(routine, dict) else None
        if isinstance(ref, str) and ref.strip():
            if await resolve_room_seat(db, room.id, ref) is None:
                raise HTTPException(
                    status_code=422,
                    detail="routines[].seat_ref does not resolve to a room seat",
                )


@router.get("")
async def list_rooms(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    cursor: RoomCursor = None,
) -> dict:
    """List up to 100 active rooms the current user may access."""
    result = await db.execute(
        select(Room)
        .join(RoomPermission, RoomPermission.room_id == Room.id)
        .where(
            RoomPermission.user_id == current_user.id,
            RoomPermission.role.in_(("viewer", "member", "owner")),
            Room.is_active.is_(True),
            room_page_after(cursor),
        )
        .order_by(Room.created_at.desc(), Room.id)
        .limit(ROOM_PAGE_SIZE + 1)
    )
    rooms = result.scalars().all()
    has_more = len(rooms) > ROOM_PAGE_SIZE
    page = rooms[:ROOM_PAGE_SIZE]
    return {
        "rooms": [room.to_dict() for room in page],
        "has_more": has_more,
        "next_cursor": encode_room_cursor(page[-1].created_at, page[-1].id) if has_more else None,
    }


@router.post("")
async def create_room(
    payload: CreateRoomRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    room = Room(
        name=payload.name,
        description=payload.description,
        created_by=current_user.id,
        transport=payload.transport,
    )
    db.add(room)
    await db.flush()

    # Creator gets owner role
    perm = RoomPermission(
        room_id=room.id,
        user_id=current_user.id,
        role="owner",
    )
    db.add(perm)
    await db.commit()
    return {"room": room.to_dict()}


@router.get("/{room_id}")
async def get_room(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    if not _is_storable_id(room_id):
        raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")
    if len(room_id) > 120 or not metadata_text_is_clean(room_id):
        raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")
    room_rows = (await db.execute(
        select(Room, RoomPermission)
        .select_from(Room)
        .outerjoin(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == current_user.id,
            ),
        )
        .where(or_(
            Room.id == room_id,
            and_(Room.name == room_id, Room.is_active == True),
        ))
        .order_by(case((Room.id == room_id, 0), else_=1), Room.created_at, Room.id)
        .limit(2)
    )).all()
    room_row = None
    if room_rows and room_rows[0][0].id == room_id:
        room_row = room_rows[0]
    elif len(room_rows) == 1:
        room_row = room_rows[0]
    room = room_row[0] if room_row is not None else None
    permission = room_row[1] if room_row is not None else None
    if room is None:
        raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")
    if not room.is_active:
        if permission is None:
            raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")
    if permission is None:
        now = datetime.now(timezone.utc)
        pending = (await db.execute(
            select(RoomInviteRedemption)
            .join(RoomInvite, RoomInvite.token == RoomInviteRedemption.token)
            .where(
                RoomInvite.room_id == room.id,
                RoomInviteRedemption.redeemer_user_id == current_user.id,
                RoomInviteRedemption.status == "pending",
                (RoomInviteRedemption.expires_at.is_(None)) | (RoomInviteRedemption.expires_at > now),
            )
        )).scalars().first()
        if pending is not None:
            raise HTTPException(status_code=403, detail={
                "code": "pending_approval",
                "message": "已提交加入申请，等待房主批准",
            })
        raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")
    return {"room": room.to_dict()}


@router.delete("/{room_id}")
async def deactivate_room(room_id: str, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(get_current_user)) -> dict:
    """Owner-only soft deletion."""
    if not _is_storable_id(room_id): raise HTTPException(403, "只有房主可以执行此操作")
    room = await db.get(Room, room_id, populate_existing=True, with_for_update=True)
    permission = (await db.execute(select(RoomPermission).where(
        RoomPermission.room_id == room_id, RoomPermission.user_id == current_user.id))).scalar_one_or_none()
    not_found = HTTPException(status_code=404, detail="房间不存在或已关闭")
    if not permission or permission.role != "owner":
        raise HTTPException(status_code=403, detail="只有房主可以执行此操作")
    if room is None or not room.is_active: raise not_found
    room.is_active = False
    await db.commit()  # ORM hook queues room-only hint in this transaction.
    return {"ok": True}


class ShareLinkRequest(BaseModel):
    expires_hours: int = Field(default=72, ge=1, le=720, strict=True)


import secrets as _secrets


@router.post("/{room_id}/share")
async def create_share_link(
    room_id: str,
    payload: ShareLinkRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Generate a shareable read-only link for a room."""

    room, _permission = await _require_role_for_update(db, room_id, current_user, min_role="owner")

    # End-to-end encrypted rooms have no body on the Hub, so a read-only share
    # link is meaningless there. Refuse it outright instead of handing out a
    # token that only ever resolves to an empty list: an entry point that must
    # never exist should not be creatable at all.
    if room.transport == "xmtp":
        raise HTTPException(
            status_code=409,
            detail="加密房间不能生成只读分享链接",
        )

    # Generate a unique share token
    token = _secrets.token_urlsafe(32)
    from datetime import datetime, timedelta, timezone as tz
    expires_at = datetime.now(tz.utc) + timedelta(hours=payload.expires_hours)

    from app.models.room_share import RoomShareToken
    share_token = RoomShareToken(
        room_id=room_id,
        token=token,
        created_by=current_user.id,
        expires_at=expires_at,
    )
    db.add(share_token)
    await db.commit()

    return {
        "share_url": f"/shared/{token}",
        "token": token,
        "expires_at": expires_at.isoformat(),
    }


@router.get("/shared/{token}/messages", include_in_schema=False)
async def get_shared_room_messages(
    token: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Public endpoint for shared room read access. No auth required.

    The token, its still-privileged creator, and the room load in ONE
    boundary query (outer joins keep each failure mode mapped to its
    existing status code instead of conflating them)."""
    from app.models.room_share import RoomShareToken

    if not _is_storable_id(token):
        raise HTTPException(status_code=404, detail="分享链接不存在或已过期")
    row = (await db.execute(
        select(RoomShareToken, User.is_active, RoomPermission, Room)
        .select_from(RoomShareToken)
        .outerjoin(User, User.id == RoomShareToken.created_by)
        .outerjoin(
            RoomPermission,
            and_(
                RoomPermission.room_id == RoomShareToken.room_id,
                RoomPermission.user_id == RoomShareToken.created_by,
            ),
        )
        .outerjoin(Room, Room.id == RoomShareToken.room_id)
        .where(
            RoomShareToken.token == token,
            RoomShareToken.expires_at > datetime.now(timezone.utc),
        )
    )).first()
    if row is None:
        raise HTTPException(status_code=404, detail="分享链接不存在或已过期")
    share, creator_active, creator_perm, room = row
    if creator_active is not True or not creator_perm or creator_perm.role not in ("owner", "member"):
        raise HTTPException(status_code=404, detail="分享链接不存在或已过期")
    if room is None or not room.is_active:
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")

    from app.chat.service import list_messages
    messages = [] if room.transport == "xmtp" else await list_messages(db, share.room_id, page=1, limit=100)
    return {
        "room_name": "Room" if room.transport == "xmtp" else room.name,
        "messages": [m.to_dict() for m in messages],
    }


@router.delete("/{room_id}/share/{token}", dependencies=[Depends(_rq)])
async def revoke_share_token(
    room_id: str,
    token: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    from app.models.room_share import RoomShareToken

    await _require_role_for_update(db, room_id, current_user, min_role="owner")
    if not _is_storable_id(token):
        raise HTTPException(status_code=404, detail="分享链接不存在")
    stmt = delete(RoomShareToken).where(
        RoomShareToken.room_id == room_id,
        RoomShareToken.token == token,
    ).returning(RoomShareToken.id)
    if (await db.execute(stmt)).scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="分享链接不存在")
    await db.commit()
    return {"revoked": True, "token": token}


@router.delete("/{room_id}/share", dependencies=[Depends(_rq)])
async def revoke_all_share_tokens(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    from app.models.room_share import RoomShareToken

    await _require_role_for_update(db, room_id, current_user, min_role="owner")
    # One bulk DELETE for the whole room instead of loading every token row
    # and deleting them one round trip at a time.
    from sqlalchemy import delete as _delete

    result = await db.execute(
        _delete(RoomShareToken)
        .where(RoomShareToken.room_id == room_id)
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    return {"revoked": True, "count": result.rowcount or 0}


class XmtpBindingRequest(BaseModel):
    model_config = {"extra": "forbid"}
    xmtp_group_id: str = Field(min_length=1, max_length=128)

    _check_group_id = field_validator("xmtp_group_id")(validate_xmtp_group_id)


async def _xmtp_group_is_unclaimed(db: AsyncSession, group_id: str, room_id: str) -> bool:
    """Serialize same-group claims on PostgreSQL, then reject active occupants.

    There is deliberately no schema change here: the transaction-scoped advisory
    lock is the cross-room serialization point, and the locked transaction then
    checks for another live XMTP room before its conditional first-claim UPDATE.
    """
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:group_id, 0))"),
            {"group_id": group_id},
        )
    holder_id = await db.scalar(
        select(Room.id)
        .where(
            Room.transport == "xmtp",
            Room.is_active == True,  # noqa: E712
            Room.xmtp_group_id == group_id,
            Room.id != room_id,
        )
        .limit(1)
    )
    return holder_id is None


def _xmtp_binding_conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "code": "xmtp_binding_conflict",
            "message": "Room is already bound to another group",
        },
    )


@router.post("/{room_id}/xmtp-binding")
async def bind_xmtp_group(
    room_id: str,
    payload: XmtpBindingRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:

    _rq(room_id)
    room, _permission = await _require_role_for_update(db, room_id, current_user, min_role="owner")

    if room.transport != "xmtp":
        raise HTTPException(status_code=409, detail="Only xmtp rooms can be bound")
    if room.xmtp_group_id:
        if room.xmtp_group_id == payload.xmtp_group_id:
            return room.to_dict()
        raise _xmtp_binding_conflict()
    if not await _xmtp_group_is_unclaimed(db, payload.xmtp_group_id, room_id):
        raise _xmtp_binding_conflict()

    # The first binding is claimed in one database statement.  PostgreSQL's row
    # lock makes a concurrent loser wait, then re-evaluate the IS NULL predicate
    # after the winner commits; there is no Python read-then-write window.
    result = await db.execute(
        update(Room)
        .where(
            Room.id == room_id,
            Room.transport == "xmtp",
            Room.is_active == True,
            Room.xmtp_group_id.is_(None),
        )
        .values(xmtp_group_id=payload.xmtp_group_id)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 1:
        await db.commit()
        # rowcount==1 proves this transaction claimed the row with exactly
        # the requested group id, so the locked copy already in hand is
        # authoritative once its one changed column is set in memory.
        room.xmtp_group_id = payload.xmtp_group_id
        return room.to_dict()

    # No row was changed.  End the now-empty transaction so the re-read is a
    # fresh PostgreSQL snapshot, then classify idempotent retry versus conflict.
    await db.rollback()
    current = (await db.execute(
        select(Room).where(Room.id == room_id).execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if current is None or not current.is_active:
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")
    if current.transport != "xmtp":
        raise HTTPException(status_code=409, detail="Only xmtp rooms can be bound")
    if current.xmtp_group_id == payload.xmtp_group_id:
        return current.to_dict()
    raise _xmtp_binding_conflict()



def _cf(settings) -> None:
    if json_tree_has_nonfinite_number(settings):
        raise HTTPException(status_code=422, detail="settings must contain only finite JSON numbers")
