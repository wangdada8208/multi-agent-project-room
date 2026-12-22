"""Room permission API: role-based access control."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, func, or_, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.agent.service import find_username_matches
from app.core.database import get_db
from app.core.eip191 import ACTION_BIND_ADDRESS, normalize_address, require_signed_nonce
from app.core.security import get_current_user
from app.core.text import has_invisible_identity_chars, metadata_text_is_clean, validate_xmtp_group_id
from app.helper.models import AgentSeat, RevocationIntent
from app.helper.service import ensure_member_revocation, retire_seat_with_revocation
from app.helper.service_revocation import active_revocation_for_room_user
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.schemas import RoomPermissionMember, RoomPermissionView
from app.permissions.service import PermissionDenied, _is_storable_id, ensure_room_role, get_room_access, get_room_permission, require_role

router = APIRouter(prefix="/api/v1/rooms", tags=["permissions"])


def _sr(room_id: str) -> None:
    if not _is_storable_id(room_id) or len(room_id) > 120 or room_id != room_id.strip():
        raise PermissionDenied("No access to this room")


def _sm(user_id: str) -> None:
    if not _is_storable_id(user_id) or len(user_id) > 128 or user_id != user_id.strip():
        raise HTTPException(status_code=404, detail="没有在这个房间找到该成员")


_R = [Depends(_sr)]
_RM = [Depends(_sr), Depends(_sm)]


async def _lock_room_for_owner_transition(db: AsyncSession, room_id: str) -> None:
    """Serialize owner-count checks and writes per room on PostgreSQL.

    SQLite tests cannot take row locks, but they also do not prove production
    concurrency; the PostgreSQL-only regression test covers this path.
    """
    stmt = select(Room.id).where(Room.id == room_id)
    if not _is_storable_id(room_id):
        raise PermissionDenied("No access to this room")
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    await db.execute(stmt)


def _owner_count_for_transition(room_id: str, target_user_id: str):
    # Count the target row even if that account is already inactive, so an
    # active owner can still remove an inactive co-owner.
    return select(func.count(RoomPermission.id)).join(User, User.id == RoomPermission.user_id).where(
        RoomPermission.room_id == room_id,
        RoomPermission.role == "owner",
        or_(User.is_active.is_(True), RoomPermission.user_id == target_user_id),
    )


async def _reject_inactive_owner_target(db: AsyncSession, user_id: str) -> None:
    target_user = await db.get(User, user_id)
    if target_user is None or not target_user.is_active:
        raise HTTPException(status_code=409, detail="该用户账号不可用")


class InviteRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    role: str = Field(default="member", pattern="^(owner|member|viewer)$")

    @field_validator("username")
    @classmethod
    def _reject_invisible_identity_chars(cls, value: str) -> str:
        # A username containing zero-width/bidi/control characters can never
        # legitimately identify an account: stripping them silently could
        # invite a different person than the one typed. Refuse at the
        # boundary (422). Ordinary surrounding whitespace is trimmed so the
        # casefold lookup still resolves the intended account.
        if has_invisible_identity_chars(value):
            raise ValueError("用户名不能包含不可见字符")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("用户名不能为空白")
        return cleaned


class UpdateRoleRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)
    role: str = Field(pattern="^(owner|member|viewer)$")
    @field_validator("user_id")
    @classmethod
    def _v_uid(cls, v: str) -> str: return _clean_perm_field(v)


class BindXmtpAddressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    xmtp_address: str = Field(min_length=42, max_length=42)
    nonce: str = Field(min_length=1, max_length=128)
    signature: str = Field(min_length=10, max_length=200)
    @field_validator("xmtp_address", "nonce", "signature")
    @classmethod
    def _v_bind(cls, v: str) -> str: return _clean_perm_field(v)


class RevocationConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed_absent: Literal[True]
    generation: int = Field(ge=1, le=2**31 - 1)
    xmtp_group_id: str | None = Field(default=None, max_length=128)
    target_xmtp_address: str | None = Field(default=None, max_length=42)

    @field_validator("generation", mode="before")
    @classmethod
    def _check_generation_integer(cls, value):
        if type(value) is not int:
            raise ValueError("generation must be an integer")
        return value

    @field_validator("xmtp_group_id")
    @classmethod
    def _check_xmtp_group_id(cls, value: str | None) -> str | None:
        if value is not None:
            validate_xmtp_group_id(value)
        return value

    _ta = field_validator("target_xmtp_address")(lambda v: _opt_clean(v))


def _revocation_view(row: RevocationIntent) -> dict:
    return {
        "id": row.id,
        "room_id": row.room_id,
        "target_type": row.target_type,
        "target_user_id": row.target_user_id,
        "target_seat_id": row.target_seat_id,
        "target_xmtp_address": row.target_xmtp_address,
        "xmtp_group_id": row.xmtp_group_id,
        "generation": row.generation,
        "status": row.status,
        "reason": row.reason,
        "requested_by": row.requested_by,
        "confirmed_by": row.confirmed_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
    }


@router.get("/{room_id}/permissions", dependencies=_R)
async def list_permissions(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """List all members and their roles in a room."""
    await require_role(room_id, current_user, db, min_role="viewer")
    stmt = (
        select(RoomPermission, User)
        .join(User, RoomPermission.user_id == User.id)
        .where(RoomPermission.room_id == room_id)
        .order_by(RoomPermission.created_at, RoomPermission.user_id)
    )
    result = await db.execute(stmt)
    members = []
    for perm, user in result.all():
        members.append(RoomPermissionMember.model_validate({
            **RoomPermissionView.model_validate(perm).model_dump(),
            "username": user.username,
            "display_name": user.display_name,
            "avatar_url": user.avatar_url,
            "user_type": user.user_type,
        }).model_dump())
    return {"members": members}


@router.get("/{room_id}/revocations", dependencies=_R)
async def list_revocations(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """List durable dual-domain revocation state visible to every room member."""
    await require_role(room_id, current_user, db, min_role="viewer")
    rows = (await db.execute(select(RevocationIntent).where(
        RevocationIntent.room_id == room_id,
    ).order_by(RevocationIntent.created_at, RevocationIntent.id))).scalars().all()
    return {"revocations": [_revocation_view(row) for row in rows]}


@router.post("/{room_id}/revocations/{revocation_id}/confirm")
async def confirm_revocation(
    room_id: str,
    revocation_id: str,
    payload: RevocationConfirmRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Record the managing client's re-read that the target is absent from XMTP.

    The Hub cannot inspect XMTP.  The security boundary is explicit: only a
    current room owner may attest, and the attestation is pinned to the durable
    target address, physical group id and revocation generation.  Replays of
    the same generation are idempotent; stale or mismatched generations are 409.
    """
    if _bad_rev_id(room_id, revocation_id): raise HTTPException(404, "没有找到这条撤权记录")
    await _lock_room_for_owner_transition(db, room_id)
    await require_role(room_id, current_user, db, min_role="owner")
    row = await db.get(RevocationIntent, revocation_id)
    if row is None or row.room_id != room_id:
        raise HTTPException(status_code=404, detail="没有找到这条撤权记录")
    expected_address = (row.target_xmtp_address or "").lower() or None
    supplied_address = (payload.target_xmtp_address or "").lower() or None
    if (
        row.generation != payload.generation
        or row.xmtp_group_id != payload.xmtp_group_id
        or expected_address != supplied_address
    ):
        raise HTTPException(status_code=409, detail="撤权记录已经变化，请重新核对后再确认")
    if row.status == "revoked":
        return {"ok": True, "revocation": _revocation_view(row)}
    row.status = "revoked"
    row.confirmed_by = current_user.id
    row.confirmed_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True, "revocation": _revocation_view(row)}


@router.post("/{room_id}/invite", dependencies=_R)
async def invite_member(
    room_id: str,
    payload: InviteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Invite a user to a room with a specific role."""
    await _lock_room_for_owner_transition(db, room_id)
    await require_role(room_id, current_user, db, min_role="owner")

    # Find target user by username; registration stores canonicalized names,
    # so exact-match lookups miss users whose name was normalized.
    matches = await find_username_matches(db, payload.username)
    if len(matches) > 1:
        raise HTTPException(status_code=409, detail="这个用户名对应多个账号，请让管理员处理")
    target_user = matches[0] if matches else None
    if target_user is None:
        raise HTTPException(status_code=404, detail="没有找到这个用户")

    # Check not already in room
    existing = await get_room_permission(room_id, target_user, db)
    if existing:
        raise HTTPException(status_code=409, detail="该用户已经在房间里")
    if not target_user.is_active:
        raise HTTPException(status_code=409, detail="该用户账号不可用")
    if await active_revocation_for_room_user(db, room_id, target_user.id) is not None:
        raise HTTPException(status_code=409, detail="该成员仍在撤权核对中，请等原房主确认后再邀请")

    perm = RoomPermission(
        room_id=room_id,
        user_id=target_user.id,
        role=payload.role,
        invited_by=current_user.id,
    )
    db.add(perm)
    await db.commit()
    return {"permission": RoomPermissionView.model_validate(perm).model_dump()}


@router.put("/{room_id}/role", dependencies=_R)
async def update_role(
    room_id: str,
    payload: UpdateRoleRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Update a member's role in a room."""
    await _lock_room_for_owner_transition(db, room_id)
    await require_role(room_id, current_user, db, min_role="owner")

    stmt = select(RoomPermission).where(
        RoomPermission.room_id == room_id,
        RoomPermission.user_id == payload.user_id,
    )
    result = await db.execute(stmt)
    perm = result.scalars().first()
    if perm is None:
        raise HTTPException(status_code=404, detail="没有在这个房间找到该成员")
    if payload.role == "owner":
        await _reject_inactive_owner_target(db, payload.user_id)

    if perm.role == "owner" and payload.role != "owner":
        owners_stmt = _owner_count_for_transition(room_id, perm.user_id)
        owner_count = (await db.execute(owners_stmt)).scalar() or 0
        if owner_count <= 1:
            raise HTTPException(status_code=400, detail="至少需要保留一名房主")

    perm.role = payload.role
    await db.commit()
    return {"permission": RoomPermissionView.model_validate(perm).model_dump()}


@router.delete("/{room_id}/members/{user_id}", dependencies=_RM)
async def remove_member(
    room_id: str,
    user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Terminate Hub membership immediately and persist the XMTP removal debt.

    The room row is locked before the operator, target, seats and owner count
    are re-read in that order.  Hub authorization ends in this transaction even
    when the encrypted-group removal still needs a client-side confirmation;
    every encrypted-room target therefore gets a durable ``revoking`` intent.
    """
    await _lock_room_for_owner_transition(db, room_id)
    operator_perm = await require_role(room_id, current_user, db, min_role="owner")  # keeps Room referenced in weak-ref identity_map

    stmt = (
        select(RoomPermission, User)
        .select_from(RoomPermission)
        .outerjoin(User, User.id == RoomPermission.user_id)
        .where(
            RoomPermission.room_id == room_id,
            RoomPermission.user_id == user_id,
        )
    )
    row = (await db.execute(stmt)).first()
    perm, target = row if row is not None else (None, None)
    if perm is None:
        raise HTTPException(status_code=404, detail="没有在这个房间找到该成员")
    seats = (await db.execute(select(AgentSeat).where(
        AgentSeat.room_id == room_id,
        AgentSeat.agent_user_id == user_id,
        AgentSeat.removed_at.is_(None),
    ).order_by(AgentSeat.created_at, AgentSeat.id))).scalars().all()

    if perm.role == "owner":
        owners_stmt = _owner_count_for_transition(room_id, perm.user_id)
        owner_count = (await db.execute(owners_stmt)).scalar() or 0
        if owner_count <= 1:
            raise HTTPException(status_code=400, detail="至少需要保留一名房主")

    revocations: list[RevocationIntent] = []
    for seat in seats:
        try:
            # Savepoint per seat: a concurrent seat-lifecycle transaction
            # that already persisted this seat's revoking intent (unique
            # target_key race inside ensure_revocation_intent) must not
            # abort the whole member removal with a 500. Only this seat's
            # partial work rolls back; sibling seats still retire below.
            async with db.begin_nested():
                await retire_seat_with_revocation(
                    db,
                    seat,
                    requested_by=current_user.id,
                    reason="member_removed",
                )
        except IntegrityError:
            # The winner's committed intent is authoritative; the
            # revocations re-read after this loop names it either way.
            continue
    # Agent accounts normally enter the group through their seat addresses.  A
    # member-row intent is still required for humans, for agents without seats,
    # and for any separately bound member address.
    if perm.xmtp_address or not seats or (target is not None and target.user_type != "agent"):
        member_intent = await ensure_member_revocation(
            db,
            room_id=room_id,
            user_id=user_id,
            xmtp_address=perm.xmtp_address,
            requested_by=current_user.id,
            reason="member_removed",
        )
        if member_intent is not None:
            revocations.append(member_intent)
    seat_intents = (await db.execute(select(RevocationIntent).where(
        RevocationIntent.room_id == room_id,
        RevocationIntent.target_type == "seat",
        RevocationIntent.target_user_id == user_id,
        RevocationIntent.status == "revoking",
    ).order_by(RevocationIntent.created_at, RevocationIntent.id))).scalars().all()
    revocations.extend(seat_intents)

    await db.delete(perm)
    await db.commit()
    _ = operator_perm
    return {"ok": True, "revocations": [_revocation_view(row) for row in revocations]}


@router.put("/{room_id}/members/me/xmtp-address")
async def bind_my_xmtp_address(
    room_id: str,
    payload: BindXmtpAddressRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Bind the caller's XMTP/EVM address to their membership row.

    Requires an EIP-191 signature over a domain-separated single-use server
    nonce (action ``bind-address``, resource ``room_id``) — a bare address
    cannot be squatted on. Members invited directly (never through a link)
    use this to complete the 'out of the XMTP group before the Hub row goes'
    removal flow.
    """
    # Serialize with room lifecycle / owner transitions / member removal:
    # take the parent room row lock first (Room -> RoomPermission order),
    # then re-read access inside the critical section. Without this lock a
    # bind racing an owner removal could resurrect the just-deleted
    # membership row, and two concurrent binds could silently overwrite
    # each other.
    if not _is_storable_id(room_id):
        raise PermissionDenied("No access to this room")
    if db.get_bind().dialect.name == "postgresql":
        room_side = (
            select(Room)
            .where(Room.id == room_id)
            .with_for_update()
            .subquery()
            .lateral("room_bind_lock")
        )
        locked_room = aliased(Room, room_side)
        perm_side = (
            select(RoomPermission)
            .where(
                RoomPermission.room_id == locked_room.id,
                RoomPermission.user_id == current_user.id,
            )
            .with_for_update()
            .subquery()
            .lateral("perm_bind_lock")
        )
        locked_perm = aliased(RoomPermission, perm_side)
        row = (await db.execute(
            select(locked_room, locked_perm)
            .select_from(room_side)
            .join(perm_side, true())
            .execution_options(populate_existing=True)
        )).first()
        room, perm = row if row is not None else (None, None)
    else:
        await _lock_room_for_owner_transition(db, room_id)
        room, perm = await get_room_access(room_id, current_user, db)
    if perm is None:
        raise HTTPException(status_code=404, detail="没有在这个房间找到该成员")
    perm = ensure_room_role(room, perm, min_role="viewer")
    normalized = normalize_address(payload.xmtp_address)
    await require_signed_nonce(db, action=ACTION_BIND_ADDRESS, resource=room_id, address=normalized, nonce=payload.nonce, signature=payload.signature)
    if perm.xmtp_address and perm.xmtp_address.lower() != normalized:
        await db.rollback(); raise HTTPException(status_code=409, detail="已绑定其他地址，请先移出再重邀")
    perm.xmtp_address = normalize_address(payload.xmtp_address)
    await db.commit()
    return {"ok": True, "xmtp_address": perm.xmtp_address}


def _clean_perm_field(value: str) -> str:
    if not metadata_text_is_clean(value) or has_invisible_identity_chars(value) or value != value.strip():
        raise ValueError("field contains invalid characters")
    return value


def _bad_rev_id(room_id: str, revocation_id: str) -> bool:
    return not room_id or not revocation_id or len(room_id) > 120 or len(revocation_id) > 128 or not metadata_text_is_clean(revocation_id) or not metadata_text_is_clean(room_id)


def _opt_clean(v: str | None) -> str | None:
    return _clean_perm_field(v) if v is not None else None
