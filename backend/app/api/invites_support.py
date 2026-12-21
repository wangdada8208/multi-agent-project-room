"""Shared scope validation, lookup helpers, and schemas for room invites."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import List, Literal, Optional

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, case, func, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.permissions.service import PermissionDenied, ensure_room_role
from app.core.eip191 import nonce_identifier_is_canonical
from app.core.security import decode_access_token
from app.core.text import normalize_visible_name
from app.core.timestamps import as_utc
from app.helper.models import RevocationIntent
from app.helper.service_revocation import active_revocation_for_room_user, latest_member_revocation
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

_SCOPE_RE = re.compile(r"^[a-z][a-z0-9_.]{0,63}\Z")

FORBIDDEN_SCOPE_PREFIXES = ("payment.", "banking.", "credentials.", "password.", "card.", "wallet.")
FORBIDDEN_SCOPES = frozenset({"data.export_all"})

MAX_PENDING_REDEMPTIONS_PER_TOKEN = 64
PENDING_REDEMPTION_TTL = timedelta(days=7)

def scope_is_forbidden(scope: str) -> bool:
    if not isinstance(scope, str): return True
    s = (scope or "").strip().lower()
    return s in FORBIDDEN_SCOPES or any(s.startswith(p) for p in FORBIDDEN_SCOPE_PREFIXES) or any((ord(c) < 32 and c not in "\n\r\t") or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in scope)

def _chk_sl(s, f):
    if not isinstance(s, list):
        raise HTTPException(status_code=422, detail=f"{f} must be a list")

def validate_scope_list(scopes: List[str], *, field: str = "proposed_scopes") -> List[str]:
    """Normalize and vet scopes."""
    _chk_sl(scopes, field)
    if len(scopes) > 64:
        raise HTTPException(status_code=422, detail=f"{field} is too large")
    cleaned: list[str] = []
    for raw in scopes:
        if not isinstance(raw, str) or "\x00" in raw or any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw):
            raise HTTPException(status_code=422, detail=f"{field} contains an invalid scope")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
            raise HTTPException(status_code=422, detail=f"{field} contains an invalid scope")
        s = (raw or "").strip().lower()
        if not _SCOPE_RE.match(s):
            raise HTTPException(status_code=422, detail=f"{field} contains an invalid scope")
        if scope_is_forbidden(s):
            raise HTTPException(status_code=422, detail=f"{field} contains a forbidden scope")
        if s not in cleaned:
            cleaned.append(s)
    return cleaned

def _scopes_within(approved: List[str], proposed: List[str]) -> None:
    """approved ⊆ proposed, no forbidden entries (defense in depth)."""
    cleaned = validate_scope_list(approved, field="approved_scopes")
    proposed_set = set(proposed or [])
    extra = [s for s in cleaned if s not in proposed_set]
    if extra:
        raise HTTPException(
            status_code=422, detail="approved_scopes must be a subset of proposed_scopes"
        )

def _join_active_room_writer(stmt, permission, *, lock: bool):
    if lock:
        active_user = (
            select(User.id)
            .where(User.id == permission.user_id, User.is_active.is_(True))
            .with_for_update()
            .lateral("active_user_write_lock")
        )
        return stmt.join(active_user, true())
    return stmt.join(User, User.id == permission.user_id).where(User.is_active.is_(True))


async def _optional_human_user(
    credentials: HTTPAuthorizationCredentials | None,
    db: AsyncSession,
) -> User | None:
    if credentials is None or not credentials.credentials:
        return None
    try:
        payload = decode_access_token(credentials.credentials)
    except HTTPException:
        return None
    if payload.get("typ") != "human":
        return None
    user = await db.get(User, payload["sub"])
    if user is None or user.user_type != "human" or not getattr(user, "is_active", True):
        return None
    return user

async def _ensure_member_revocation_clear(db: AsyncSession, room_id: str, user_id: str) -> None:
    if await active_revocation_for_room_user(db, room_id, user_id) is not None:
        raise HTTPException(status_code=409, detail="该成员仍在撤权核对中，请等原房主确认后再邀请")


def _raise_if_invite_predates_member_removal(
    latest_revocation: RevocationIntent | None,
    invite_created_at: datetime,
) -> None:
    if latest_revocation is not None and as_utc(invite_created_at) <= as_utc(latest_revocation.created_at):
        raise HTTPException(status_code=409, detail="该成员已被移出房间，请等房主重新邀请")


async def _ensure_invite_member_removal_clear(
    db: AsyncSession, room_id: str, user_id: str, invite_created_at: datetime,
) -> None:
    """Reject admission through an invite predating removal (1 SQL SELECT)."""
    await _check_invite_removal_one_query(db, room_id, user_id, invite_created_at)


async def _get_permission_and_latest_member_revocation(
    db: AsyncSession,
    room_id: str,
    user_id: str,
) -> tuple[RoomPermission | None, RevocationIntent | None]:
    """Read the at-most-one permission and latest revocation in one round trip."""
    target_key = f"member:{room_id}:{user_id}"
    revocation_side = (
        select(RevocationIntent)
        .where(RevocationIntent.target_key == target_key)
        .order_by(RevocationIntent.created_at.desc(), RevocationIntent.generation.desc())
        .limit(1)
        .subquery()
    )
    latest_revocation = aliased(RevocationIntent, revocation_side)
    seed = select(1).subquery("permission_revocation_seed")
    row = (await db.execute(
        select(RoomPermission, latest_revocation)
        .select_from(seed)
        .outerjoin(
            RoomPermission,
            and_(RoomPermission.room_id == room_id, RoomPermission.user_id == user_id),
        )
        .outerjoin(revocation_side, true())
    )).first()
    if row is None:
        return None, None
    return row


async def _ensure_member_permission(
    db: AsyncSession,
    room_id: str,
    user: User,
    invited_by: Optional[str],
    role: str = "member",
    xmtp_address: Optional[str] = None,
    expect_missing: bool = False,
    invite_created_at: Optional[datetime] = None,
) -> RoomPermission:
    existing = None
    latest_revocation = None
    active_exists: Optional[bool] = None
    if not expect_missing:
        existing, latest_revocation, active_exists = await _get_permission_revocation_snapshot(
            db, room_id, user.id
        )
    if existing is not None:
        if xmtp_address and not existing.xmtp_address:
            existing.xmtp_address = xmtp_address
            await db.flush()
        return existing
    if active_exists is not False: await _ensure_member_revocation_clear(db, room_id, user.id)
    perm = RoomPermission(
        room_id=room_id,
        user_id=user.id,
        role=role if role in ("member", "viewer") else "member",
        invited_by=invited_by,
        xmtp_address=xmtp_address,
    )
    if invite_created_at is not None:
        _raise_if_invite_predates_member_removal(latest_revocation, invite_created_at)
    db.add(perm)
    await db.flush()
    return perm

async def _get_invite_or_404(db: AsyncSession, token: str) -> RoomInvite:
    invite = await db.get(RoomInvite, token)
    if invite is None:
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    return invite

async def _lock_active_room_for_invite_write(db: AsyncSession, room_id: str) -> Room:
    """Serialize invite writes with room close/ownership changes, then re-check activity."""
    stmt = select(Room).where(Room.id == room_id)
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    room = (await db.execute(stmt)).scalars().first()
    if room is None or not room.is_active:
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")
    return room

def _locked_room_permission_source(room_id: str, user: User):
    room_side = (
        select(Room)
        .where(Room.id == room_id)
        .with_for_update()
        .subquery()
        .lateral("room_write_lock")
    )
    locked_room = aliased(Room, room_side)
    permission_side = (
        select(RoomPermission)
        .where(
            RoomPermission.room_id == locked_room.id,
            RoomPermission.user_id == user.id,
        )
        .with_for_update()
        .subquery()
        .lateral("permission_write_lock")
    )
    locked_permission = aliased(RoomPermission, permission_side)
    return room_side, locked_room, permission_side, locked_permission


async def _require_role_for_update(
    db: AsyncSession,
    room_id: str,
    user: User,
    min_role: str = "viewer",
    *,
    active_user: bool = False,
) -> tuple[Room, RoomPermission]:
    """Authorize a room write after locking room and role rows in lifecycle order."""
    postgresql = db.get_bind().dialect.name == "postgresql"
    if postgresql:
        room_side, room, permission_side, permission = _locked_room_permission_source(room_id, user)
        stmt = select(room, permission).select_from(room_side).join(permission_side, true())
    else:
        stmt = (
            select(Room, RoomPermission)
            .select_from(Room)
            .join(
                RoomPermission,
                and_(
                    RoomPermission.room_id == Room.id,
                    RoomPermission.user_id == user.id,
                ),
            )
            .where(Room.id == room_id)
        )
        permission = RoomPermission
    if active_user:
        stmt = _join_active_room_writer(stmt, permission, lock=postgresql)
    row = (await db.execute(stmt.execution_options(populate_existing=True))).first()
    if row is None:
        raise PermissionDenied("No access to this room")
    room, permission = row
    if postgresql:
        locked_rooms = db.info.setdefault("mapr_room_write_locks", {})
        locked_rooms[room_id] = (room, db.sync_session.get_transaction())
    return room, ensure_room_role(room, permission, min_role)

def _invite_state(invite: RoomInvite, now: datetime) -> str:
    """'open' | 'revoked' | 'expired' | 'exhausted'."""
    if invite.revoked_at is not None:
        return "revoked"
    if as_utc(now) >= as_utc(invite.expires_at):
        return "expired"
    if (invite.use_count or 0) >= (invite.max_uses or 1):
        return "exhausted"
    # Pre-m1 single-use legacy stamp (use_count untouched); multi-use
    # invites follow max_uses/use_count alone.
    if (invite.max_uses or 1) == 1 and invite.used_at is not None:
        return "exhausted"
    return "open"

async def _find_redemption(
    db: AsyncSession, token: str, address: Optional[str] = None, user_id: Optional[str] = None
) -> RoomInviteRedemption | None:
    if not _is_clean_rdm_args(token, address, user_id): return None
    stmt = select(RoomInviteRedemption).where(RoomInviteRedemption.token == token)
    if address is not None:
        stmt = stmt.where(RoomInviteRedemption.redeemer_address == address)
    elif user_id is not None:
        stmt = stmt.where(RoomInviteRedemption.redeemer_user_id == user_id)
    else:
        return None
    stmt = stmt.order_by(RoomInviteRedemption.created_at.desc())
    return (await db.execute(stmt)).scalars().first()

async def _get_invite_room_redemption_or_404(
    db: AsyncSession, token: str, address: str
) -> tuple[RoomInvite, Room | None, RoomInviteRedemption | None]:
    """Load the invite success path in one boundary query.

    The address half is at most one row because uq_redemption_token_address is
    unique for every non-NULL redeemer_address. Room stays an outer join so a
    missing parent row keeps the existing room-missing branch instead of being
    mistaken for a missing invite.
    """
    row = (await db.execute(
        select(RoomInvite, Room, RoomInviteRedemption)
        .select_from(RoomInvite)
        .outerjoin(Room, Room.id == RoomInvite.room_id)
        .outerjoin(
            RoomInviteRedemption,
            and_(
                RoomInviteRedemption.token == RoomInvite.token,
                RoomInviteRedemption.redeemer_address == address,
            ),
        )
        .where(RoomInvite.token == token)
    )).first()
    if row is None:
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    return row

async def _pending_redemption_guard(db: AsyncSession, token: str) -> None:
    """Bounded pending queue per invite (DoS guard); pending never consumes capacity."""
    invite_row = None
    if db.get_bind().dialect.name == "postgresql":
        invite_lock_select = select(RoomInvite.token).where(RoomInvite.token == token).with_for_update()
        invite_lock = invite_lock_select.with_only_columns(RoomInvite).cte("pending_invite_write_lock")
        invite_row = aliased(RoomInvite, invite_lock)
    pending_stmt = select(func.count()).select_from(RoomInviteRedemption)
    invite_stmt = select(RoomInvite).where(RoomInvite.token == token)
    if invite_row is not None:
        invite_stmt = select(invite_row)
    invite = (await db.execute(
        invite_stmt.execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if invite is None:
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    now = datetime.now(timezone.utc)
    if invite.revoked_at is not None:
        raise HTTPException(status_code=410, detail="邀请链接已停用")
    if as_utc(now) >= as_utc(invite.expires_at):
        raise HTTPException(status_code=410, detail="邀请链接已过期")
    pending_stmt = pending_stmt.where(
        RoomInviteRedemption.token == token,
        RoomInviteRedemption.status == "pending",
        (RoomInviteRedemption.expires_at.is_(None)) | (RoomInviteRedemption.expires_at > now),
    )
    pending = await db.scalar(pending_stmt)
    if (pending or 0) >= MAX_PENDING_REDEMPTIONS_PER_TOKEN:
        raise HTTPException(status_code=429, detail="等待审批的加入申请太多，请稍后再试")

def _pending_redemption_is_due(redemption: RoomInviteRedemption, now: datetime) -> bool:
    return (
        redemption.status == "pending"
        and redemption.expires_at is not None
        and as_utc(now) >= as_utc(redemption.expires_at)
    )

async def _expire_pending_redemption(
    db: AsyncSession, redemption_id: str, decided_at: datetime
) -> bool:
    result = await db.execute(
        update(RoomInviteRedemption)
        .where(
            RoomInviteRedemption.id == redemption_id,
            RoomInviteRedemption.status == "pending",
        )
        .values(status="expired", decided_at=decided_at)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1

async def _raise_invite_capacity_failure(
    db: AsyncSession, token: str, now: datetime, detail: str
) -> None:
    row = (await db.execute(
        select(RoomInvite, Room)
        .select_from(RoomInvite)
        .outerjoin(Room, Room.id == RoomInvite.room_id)
        .where(RoomInvite.token == token)
    )).first()
    if row is None:
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    fresh, room = row
    if room is None or not room.is_active:
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")
    if fresh.revoked_at is not None:
        raise HTTPException(status_code=410, detail="邀请链接已停用")
    if as_utc(now) >= as_utc(fresh.expires_at):
        raise HTTPException(status_code=410, detail="邀请链接已过期")
    raise HTTPException(status_code=409, detail=detail)

async def _touch_legacy_redeem_fields(
    db: AsyncSession, token: str, address: str, now: datetime
) -> None:
    """Keep used_at/redeemed_by_address populated for the legacy single-use
    group-sync path until the frontend moves to redemption rows."""
    await db.execute(
        update(RoomInvite)
        .where(RoomInvite.token == token, RoomInvite.used_at.is_(None))
        .values(used_at=now, redeemed_by_address=address)
        .execution_options(synchronize_session=False)
    )

class CreateInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposed_scopes: List[str] = Field(default_factory=list)
    expires_hours: int = Field(default=24, ge=1, le=720, strict=True)
    max_uses: int = Field(default=1, ge=1, le=32, strict=True)
    requires_approval: bool = False
    role: Literal["member", "viewer"] = "member"

def _validate_nonce_identifier(value: str) -> str:
    if not nonce_identifier_is_canonical(value):
        raise ValueError("invalid nonce identifier")
    return value


class SignedProof(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nonce: str = Field(min_length=1, max_length=128)
    signature: str = Field(min_length=10, max_length=200)

    _check_nonce = field_validator("nonce")(_validate_nonce_identifier)

class RedeemInviteRequest(SignedProof):
    xmtp_address: str = Field(min_length=42, max_length=42)

class AgentRegisterRequest(SignedProof):
    xmtp_address: str = Field(min_length=42, max_length=42)
    display_name: Optional[str] = Field(default=None, max_length=128)

class NonceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["invite-redeem", "invite-agent-register", "bind-address"]
    resource: str = Field(min_length=1, max_length=128)
    address: str = Field(min_length=42, max_length=42)

    _check_resource = field_validator("resource")(_validate_nonce_identifier)

class ApproveRedemptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved_scopes: Optional[List[str]] = None
    display_name: Optional[str] = Field(default=None, max_length=128)

async def _check_invite_removal_one_query(
    db: AsyncSession,
    room_id: str,
    user_id: str,
    invite_created_at: datetime,
) -> None:
    """Fetch active-revocation flag and latest member-revocation timestamp in 1 SELECT."""
    from app.permissions.service import _is_storable_id

    if not (_is_storable_id(room_id) and _is_storable_id(user_id)):
        return
    has_active = (
        select(1)
        .where(
            RevocationIntent.room_id == room_id,
            RevocationIntent.target_user_id == user_id,
            RevocationIntent.status == "revoking",
        )
        .exists()
    )
    latest_created_at = (
        select(RevocationIntent.created_at)
        .where(RevocationIntent.target_key == f"member:{room_id}:{user_id}")
        .order_by(RevocationIntent.created_at.desc(), RevocationIntent.generation.desc())
        .limit(1)
        .scalar_subquery()
    )
    row = (await db.execute(select(has_active, latest_created_at))).first()
    if row is None:
        return
    active_exists, latest_ts = row
    if active_exists:
        raise HTTPException(status_code=409, detail="该成员仍在撤权核对中，请等原房主确认后再邀请")
    if latest_ts is not None and as_utc(invite_created_at) <= as_utc(latest_ts):
        raise HTTPException(status_code=409, detail="该成员已被移出房间，请等房主重新邀请")


class DenyRedemptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Optional[str] = Field(default=None, max_length=64)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_visible_name(value)


def _is_clean_rdm_args(token, address, user_id) -> bool:
    if not isinstance(token, str) or not token or "\0" in token or any(0xD800 <= ord(ch) <= 0xDFFF for ch in token):
        return False
    if address is not None and (not isinstance(address, str) or "\0" in address or any(0xD800 <= ord(ch) <= 0xDFFF for ch in address)):
        return False
    if address is None and user_id is not None and (not isinstance(user_id, str) or "\0" in user_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in user_id)):
        return False
    return True


async def _get_permission_revocation_snapshot(
    db: AsyncSession,
    room_id: str,
    user_id: str,
) -> tuple[RoomPermission | None, RevocationIntent | None, bool]:
    """Read permission, latest member revocation, and active-revoking flag in 1 SELECT."""
    target_key = f"member:{room_id}:{user_id}"
    revocation_side = (
        select(RevocationIntent)
        .where(RevocationIntent.target_key == target_key)
        .order_by(RevocationIntent.created_at.desc(), RevocationIntent.generation.desc())
        .limit(1)
        .subquery()
    )
    latest_revocation = aliased(RevocationIntent, revocation_side)
    has_active = (
        select(1)
        .where(
            RevocationIntent.room_id == room_id,
            RevocationIntent.target_user_id == user_id,
            RevocationIntent.status == "revoking",
        )
        .exists()
    )
    seed = select(1).subquery("permission_revocation_snapshot_seed")
    row = (await db.execute(
        select(RoomPermission, latest_revocation, has_active)
        .select_from(seed)
        .outerjoin(
            RoomPermission,
            and_(RoomPermission.room_id == room_id, RoomPermission.user_id == user_id),
        )
        .outerjoin(revocation_side, true())
    )).first()
    if row is None:
        return None, None, False
    return row[0], row[1], bool(row[2])


async def _find_redemption_by_address_or_user(
    db: AsyncSession,
    token: str,
    *,
    address: Optional[str] = None,
    user_id: Optional[str] = None,
) -> RoomInviteRedemption | None:
    """Resolve address-first then user_id redemption in 1 SELECT."""
    if not isinstance(token, str) or not token or "\0" in token or any(0xD800 <= ord(ch) <= 0xDFFF for ch in token):
        return None
    clean_addr = (
        address
        if isinstance(address, str) and "\0" not in address and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in address)
        else None
    )
    clean_uid = (
        user_id
        if isinstance(user_id, str) and "\0" not in user_id and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in user_id)
        else None
    )
    if clean_addr is None and clean_uid is None:
        return None
    if clean_addr is not None and clean_uid is not None:
        stmt = (
            select(RoomInviteRedemption)
            .where(
                RoomInviteRedemption.token == token,
                or_(
                    RoomInviteRedemption.redeemer_address == clean_addr,
                    RoomInviteRedemption.redeemer_user_id == clean_uid,
                ),
            )
            .order_by(
                case((RoomInviteRedemption.redeemer_address == clean_addr, 0), else_=1),
                RoomInviteRedemption.created_at.desc(),
            )
        )
        return (await db.execute(stmt)).scalars().first()
    return await _find_redemption(db, token, address=clean_addr, user_id=clean_uid)
