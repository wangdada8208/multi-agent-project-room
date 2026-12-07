"""Invite creation, listing, public info, and signature nonce endpoints."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.invite_schemas import RoomInviteView
from app.permissions.service import require_role
from app.core.database import get_db
from app.core.eip191 import (
    issue_nonce,
)
from app.core.security import get_current_user
from app.core.timestamps import as_utc
from app.models.room_invite import RoomInvite
from app.models.user import User
from app.api.invites_support import (
    CreateInviteRequest,
    NonceRequest,
    _get_invite_or_404,
    _require_role_for_update,
    validate_scope_list,
)

async def create_room_invite(
    room_id: str,
    payload: CreateInviteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Generate an invite token for an agent to join the room. Owner only."""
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
    await require_role(room_id, current_user, db, min_role="owner")

    stmt = select(RoomInvite).where(
        RoomInvite.room_id == room_id
    ).order_by(RoomInvite.created_at.desc())
    result = await db.execute(stmt)
    invites = result.scalars().all()
    return {"invites": [RoomInviteView.model_validate(invite).model_dump() for invite in invites]}

async def get_invite_info(
    token: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Public read endpoint to check invite status (multi-use semantics)."""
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
    nonce, message, expires_at = await issue_nonce(
        db, action=payload.action, resource=payload.resource, address=payload.address
    )
    await db.commit()
    return {"nonce": nonce, "message": message, "expires_at": expires_at.isoformat()}
