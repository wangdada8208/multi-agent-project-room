"""Pairing, helper authentication, and join-ticket operations."""
from __future__ import annotations

import hashlib
import hmac
import shlex
import time
from urllib.parse import urlsplit
import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timestamps import as_utc
from app.helper.models import AgentSeat, HelperCode, HelperDevice
from app.helper.schemas import (
    HelperDeviceView,
    HubRoom,
    JoinTicketRequest,
    JoinTicketResponse,
    LocalHelperSessionRequest,
    PairingCodeResponse,
    PairResponse,
)
from app.helper.service_common import (
    HELPER_TOKEN_PREFIX,
    JOIN_TICKET_PREFIX,
    JOIN_TICKET_TTL_SECONDS,
    PAIR_CODE_PREFIX,
    PAIR_CODE_TTL_SECONDS,
    _LAST_SEEN_UPDATE_SECONDS,
    _find_code,
    _find_helper_by_token,
    _limit_attempt,
    _lock_helper_for_seat_lifecycle,
    _mint,
    _now,
    _reject_helper,
    _reject_pair,
    _require_owner_member_role_locked,
)
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import _is_storable_id, require_role


async def issue_pairing_code(db: AsyncSession, owner: User, hub_origin: str) -> PairingCodeResponse:
    """Human only. Rate limit 10 per 10 min. install_command embeds the code and hub_origin."""
    if (
        not isinstance(hub_origin, str)
        or len(hub_origin) > 512
        or not hub_origin.startswith(("http://", "https://"))
        or any(ord(ch) <= 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in hub_origin)
        or not urlsplit(hub_origin).netloc
    ):
        raise HTTPException(422, "Invalid hub_origin")
    _limit_attempt(owner.id, "issue-pairing-code", 10, 600)
    now = _now()
    # PostgreSQL row locks serialize issuance counts across workers without
    # writing a dead tuple into users on every pairing-code request.
    lock_statement = select(User.id).where(User.id == owner.id, User.user_type == "human")
    if db.get_bind().dialect.name == "postgresql":
        lock_statement = lock_statement.with_for_update()
    if (await db.execute(lock_statement)).scalar_one_or_none() is None:
        raise HTTPException(403, "Helper owner unavailable")
    count = await db.scalar(select(func.count()).select_from(HelperCode).where(
        HelperCode.owner_user_id == owner.id,
        HelperCode.kind == "pair",
        HelperCode.created_at > now - timedelta(seconds=PAIR_CODE_TTL_SECONDS)))
    if count >= 10:
        await db.rollback()
        raise HTTPException(429, "Too many pairing codes")
    expires = now + timedelta(seconds=PAIR_CODE_TTL_SECONDS)
    row_id = str(uuid.uuid4())
    code, code_hash, code_salt = _mint(PAIR_CODE_PREFIX, row_id)
    db.add(HelperCode(id=row_id, kind="pair", owner_user_id=owner.id,
                      code_hash=code_hash, code_salt=code_salt,
                      expires_at=expires, created_at=now))
    await db.commit()
    install_command = (
        f"curl -fsSL {shlex.quote(hub_origin + '/install.sh')} | "
        f"sh -s -- --pair {shlex.quote(code)} --hub {shlex.quote(hub_origin)}"
    )
    return PairingCodeResponse(code=code, expires_at=expires.isoformat(),
                               install_command=install_command)


async def list_helpers(db: AsyncSession, owner: User) -> list[HelperDeviceView]:
    rows = (await db.execute(select(HelperDevice).where(
        HelperDevice.owner_user_id == owner.id)
        .order_by(HelperDevice.created_at, HelperDevice.id))).scalars().all()
    return [HelperDeviceView(
        id=h.id,
        device_name=h.device_name,
        platform=h.platform,
        created_at=as_utc(h.created_at).isoformat(),
        last_seen_at=as_utc(h.last_seen_at).isoformat() if h.last_seen_at else None,
        revoked=h.revoked_at is not None) for h in rows]


async def issue_local_helper_session(
    db: AsyncSession, owner: User, helper_id: str, req: LocalHelperSessionRequest
) -> str:
    if not _is_storable_id(helper_id):
        raise HTTPException(404, "Helper not found")
    device = await _lock_helper_for_seat_lifecycle(db, helper_id)
    if device is None or device.owner_user_id != owner.id or device.revoked_at is not None:
        raise HTTPException(404, "Helper not found")
    if not _is_storable_id(req.seat_id):
        raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, req.seat_id)
    if seat is None or seat.helper_id != device.id or seat.removed_at is not None:
        raise HTTPException(404, "Seat not found")
    # Minting local control is a room write: the human must still be allowed
    # to bring agents into this room, and a paused seat must stay stopped.
    await require_role(seat.room_id, owner, db, min_role="member")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await _require_owner_member_role_locked(db, seat.room_id, owner.id)
    seat = await db.get(AgentSeat, req.seat_id, populate_existing=True)
    if seat is None or seat.helper_id != device.id or seat.removed_at is not None:
        raise HTTPException(404, "Seat not found")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    expires_at = int(time.time()) + 30
    message = f"mapr-helper-mode-v1:{device.id}:{req.instance}:{req.seat_id}:{expires_at}"
    signature = hmac.new(bytes.fromhex(device.token_hash), message.encode(), hashlib.sha256).hexdigest()
    return f"{expires_at}.{device.token_salt}.{signature}"


async def issue_join_ticket(db: AsyncSession, owner: User, helper_id: str, req: JoinTicketRequest) -> JoinTicketResponse:
    """Human only; helper must belong to owner and not be revoked; owner must be owner/member of the room."""
    if not _is_storable_id(helper_id):
        raise HTTPException(404, "Helper not found")
    helper = await _lock_helper_for_seat_lifecycle(db, helper_id)
    if helper is None or helper.owner_user_id != owner.id:
        raise HTTPException(404, "Helper not found")
    if helper.revoked_at is not None:
        raise HTTPException(409, "Helper revoked")
    if not _is_storable_id(req.room_id):
        raise HTTPException(403, "Requires owner or member role")
    # Viewers cannot bring agents into a room (decision D4).
    await _require_owner_member_role_locked(db, req.room_id, owner.id)
    now = _now()
    expires = now + timedelta(seconds=JOIN_TICKET_TTL_SECONDS)
    row_id = str(uuid.uuid4())
    ticket, code_hash, code_salt = _mint(JOIN_TICKET_PREFIX, row_id)
    db.add(HelperCode(id=row_id, kind="join", owner_user_id=owner.id,
                      code_hash=code_hash, code_salt=code_salt,
                      helper_id=helper_id, room_id=req.room_id,
                      agent_key=req.agent_key, owner_xmtp_address=req.owner_xmtp_address,
                      expires_at=expires, created_at=now))
    await db.commit()
    return JoinTicketResponse(ticket=ticket, expires_at=expires.isoformat())


async def pair_helper(db: AsyncSession, code: str, device_name: str, platform: str) -> PairResponse:
    """Consumes a kind='pair' code, creates HelperDevice, returns the token once (Cache-Control: no-store)."""
    row = await _find_code(db, code, PAIR_CODE_PREFIX, "pair")
    if row is None:
        _reject_pair()
    owner = await db.get(User, row.owner_user_id, populate_existing=True)
    if owner is None or owner.user_type != "human" or not owner.is_active:
        _reject_pair()
    now = _now()
    consumed = await db.execute(update(HelperCode).where(
        HelperCode.id == row.id,
        HelperCode.kind == "pair",
        HelperCode.consumed_at.is_(None),
        HelperCode.expires_at > now,
    ).values(consumed_at=now).execution_options(synchronize_session=False))
    if consumed.rowcount != 1:
        await db.rollback()
        _reject_pair()
    helper_id = str(uuid.uuid4())
    token, token_hash, token_salt = _mint(HELPER_TOKEN_PREFIX, helper_id)
    db.add(HelperDevice(id=helper_id, owner_user_id=owner.id, device_name=device_name,
                        platform=platform, token_hash=token_hash, token_salt=token_salt,
                        last_seen_at=now))
    await db.commit()
    return PairResponse(helper_id=helper_id, helper_token=token,
                        owner_user_id=owner.id, owner_display_name=owner.display_name)


async def authenticate_helper(db: AsyncSession, bearer: str, *, allow_revoked: bool = False) -> HelperDevice:
    """401 on unknown/revoked token; also 401 if the owner is inactive. Updates last_seen_at
    at most once a minute. allow_revoked exists only for heartbeat: a revoked helper must
    still learn it was revoked (revoked=true) instead of seeing a bare 401."""
    if (
        not isinstance(bearer, str)
        or not bearer
        or len(bearer) > 512
        or any(ord(ch) <= 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in bearer)
    ):
        _reject_helper()
    helper = await _find_helper_by_token(db, bearer)
    if helper is None:
        _reject_helper()
    if helper.revoked_at is not None and not allow_revoked:
        _reject_helper()
    owner = await db.get(User, helper.owner_user_id, populate_existing=True)
    if owner is None or not owner.is_active:
        _reject_helper()
    now = _now()
    if helper.last_seen_at is None or as_utc(helper.last_seen_at) <= now - timedelta(seconds=_LAST_SEEN_UPDATE_SECONDS):
        helper.last_seen_at = now
        await db.commit()
    return helper


async def list_helper_rooms(db: AsyncSession, helper: HelperDevice) -> list[HubRoom]:
    locked_helper = await _lock_helper_for_seat_lifecycle(db, helper.id)
    if locked_helper is None or locked_helper.revoked_at is not None:
        _reject_helper()
    helper = locked_helper
    rows = (await db.execute(
        select(Room, RoomPermission)
        .join(RoomPermission, (RoomPermission.room_id == Room.id)
              & (RoomPermission.user_id == helper.owner_user_id))
        .where(Room.is_active == True)  # noqa: E712
        .order_by(Room.created_at, Room.id))).all()
    return [HubRoom(id=room.id, name=room.name, xmtp_group_id=room.xmtp_group_id, role=perm.role)
            for room, perm in rows]
