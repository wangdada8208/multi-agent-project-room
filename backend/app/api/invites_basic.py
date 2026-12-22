"""Invite creation, listing, public info, and signature nonce endpoints."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.invite_schemas import RoomInviteView
from app.permissions.service import PermissionDenied, _is_storable_id, ensure_room_role
from app.core.database import get_db
from app.core.eip191 import (
    ACTION_AGENT_REGISTER,
    ACTION_INVITE_REDEEM,
    issue_nonce,
    nonce_identifier_is_canonical,
    normalize_address,
)
from app.core.security import get_current_user
from app.core.timestamps import as_utc
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.api.invites_support import (
    CreateInviteRequest,
    NonceRequest,
    _get_invite_or_404,
    _require_role_for_update,
    validate_scope_list,
)

def _g(room_id: str) -> None:
    if not _is_storable_id(room_id):
        raise PermissionDenied("No access to this room")
    if room_id != room_id.strip():
        raise PermissionDenied("No access to this room")


async def create_room_invite(
    room_id: str,
    payload: CreateInviteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Generate an invite token for an agent to join the room. Owner only."""
    _g(room_id)
    await _require_role_for_update(db, room_id, current_user, min_role="owner")

    scopes = validate_scope_list(payload.proposed_scopes)

    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=payload.expires_hours)

    invite = RoomInvite(
        token=token,
        room_id=room_id,
        created_by=current_user.id,
        proposed_scopes=scopes,
        expires_at=expires_at,
        max_uses=payload.max_uses,
        requires_approval=payload.requires_approval,
        role=payload.role,
        created_at=now,
    )
    db.add(invite)
    await db.commit()

    return {"invite": RoomInviteView.model_validate(invite).model_dump()}

async def list_room_invites(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """List all invite tokens for a room. Owner only."""
    stmt = (
        select(RoomInvite, RoomPermission, Room)
        .select_from(RoomPermission)
        .join(Room, Room.id == RoomPermission.room_id)
        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)
        .where(
            RoomPermission.room_id == room_id,
            RoomPermission.user_id == current_user.id,
        )
        .order_by(RoomInvite.created_at.desc())
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        raise PermissionDenied("No access to this room")
    _, permission, room = rows[0]
    ensure_room_role(room, permission, min_role="owner")
    invites = [invite for invite, _, _ in rows if invite is not None]
    return {"invites": [RoomInviteView.model_validate(invite).model_dump() for invite in invites]}

async def get_invite_info(
    token: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Public read endpoint to check invite status (multi-use semantics)."""
    if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    if token != token.strip():
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    invite = await _get_invite_or_404(db, token)

    now = datetime.now(timezone.utc)
    if invite.revoked_at is not None:
        raise HTTPException(status_code=410, detail="邀请链接已停用")
    if as_utc(invite.expires_at) <= now:
        raise HTTPException(status_code=410, detail="邀请链接已过期")

    max_uses = invite.max_uses or 1
    use_count = invite.use_count or 0
    if max_uses == 1 and invite.used_at is not None and use_count == 0:
        use_count = 1
    return {
        "token": invite.token,
        "room_id": invite.room_id,
        "proposed_scopes": invite.proposed_scopes or [],
        "expires_at": invite.expires_at.isoformat(),
        "max_uses": max_uses,
        "use_count": use_count,
        "remaining_uses": max(max_uses - use_count, 0),
        "requires_approval": bool(invite.requires_approval),
        "role": invite.role,
        "revoked_at": invite.revoked_at.isoformat() if invite.revoked_at else None,
    }

async def issue_signature_nonce(
    payload: NonceRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Issue a single-use EIP-191 challenge bound to action+resource+address.

    The returned ``message`` is the exact text the wallet must sign; the
    protected endpoint rebuilds it from the stored row at verify time.
    Abuse is bounded per (action, address) inside ``issue_nonce`` — the
    global auth rate limiter is deliberately not reused: its 5-per-5-min
    quota would lock out legitimate concurrent redemptions.
    """
    normalized_address = normalize_address(payload.address)

    if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):
        resource_exists = (await db.get(RoomInvite, payload.resource)) is not None
    else:
        resource_exists = (await db.get(Room, payload.resource)) is not None
    if not resource_exists:
        raise HTTPException(status_code=404, detail="签名目标不存在")

    nonce, message, expires_at = await issue_nonce(
        db, action=payload.action, resource=payload.resource, address=normalized_address
    )
    await db.commit()
    return {"nonce": nonce, "message": message, "expires_at": expires_at.isoformat()}
