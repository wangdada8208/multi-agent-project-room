"""Cloud-agent self-registration and registration-status endpoints."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.eip191 import (
    ACTION_AGENT_REGISTER,
    nonce_identifier_is_canonical,
    normalize_address,
    require_signed_nonce,
)
from app.core.security import create_access_token
from app.core.text import has_invisible_metadata_chars, metadata_text_is_clean
from app.core.timestamps import as_utc
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.user import User
from app.api.invites_identity import _grant_agent_seat
from app.api.invites_support import (
    AgentRegisterRequest,
    PENDING_REDEMPTION_TTL,
    _expire_pending_redemption,
    _find_redemption,
    _get_invite_room_redemption_or_404,
    _invite_state,
    _lock_active_room_for_invite_write,
    _pending_redemption_guard,
    _raise_invite_capacity_failure,
)

def _redemption_public(redemption: RoomInviteRedemption, *, agent_token: Optional[str] = None,
                       seat: Optional[AgentSeat] = None, room: Optional[Room] = None) -> dict:
    out = {
        "status": redemption.status,
        "redemption_id": redemption.id,
        "approved_scopes": redemption.approved_scopes,
    }
    if redemption.deny_reason:
        out["deny_reason"] = redemption.deny_reason
    if agent_token is not None:
        out["agent_token"] = agent_token
    if seat is not None:
        out["seat_id"] = seat.id
        out["room_id"] = seat.room_id
    if room is not None:
        out["room_id"] = room.id
        out["xmtp_group_id"] = room.xmtp_group_id
    if redemption.agent_user_id:
        out["agent_user_id"] = redemption.agent_user_id
    return out

async def _deliver_or_raise(
    db: AsyncSession, invite: RoomInvite, redemption: RoomInviteRedemption,
    room: Optional[Room] = None,
) -> dict:
    """Map an existing redemption to the agent-register response."""
    status = redemption.status
    if status == "pending":
        if redemption.expires_at and as_utc(redemption.expires_at) <= datetime.now(timezone.utc):
            now = datetime.now(timezone.utc)
            if await _expire_pending_redemption(db, redemption.id, now):
                await db.commit()
                raise HTTPException(status_code=410, detail="加入申请已过期")
            redemption = await db.get(
                RoomInviteRedemption, redemption.id, populate_existing=True
            )
            if redemption is None:
                raise HTTPException(status_code=404, detail="加入申请不存在")
            status = redemption.status
            if status == "pending":
                await db.commit()  # persist the consumed nonce
                return {"status": "pending", "redemption_id": redemption.id}
        else:
            await db.commit()  # persist the consumed nonce
            return {"status": "pending", "redemption_id": redemption.id}
    if status == "denied":
        raise HTTPException(status_code=409, detail="加入申请已被拒绝")
    if status == "revoked":
        raise HTTPException(status_code=410, detail="邀请链接已停用")
    if status == "expired":
        raise HTTPException(status_code=410, detail="加入申请已过期")
    if redemption.kind != "agent":
        raise HTTPException(status_code=409, detail="Invite redemption is not an agent registration")
    # approved | consumed → the agent identity and seat must still be live
    seat = None
    agent_user = None
    if redemption.seat_id:
        seat_row = (await db.execute(
            select(AgentSeat, User)
            .select_from(AgentSeat)
            .outerjoin(User, User.id == redemption.agent_user_id)
            .where(AgentSeat.id == redemption.seat_id)
        )).first()
        if seat_row is not None:
            seat, agent_user = seat_row
    if redemption.agent_user_id is None or seat is None:
        raise HTTPException(status_code=409, detail="Agent registration unavailable")
    if (
        agent_user is None
        or agent_user.id != redemption.agent_user_id
        or agent_user.user_type != "agent"
        or not getattr(agent_user, "is_active", True)
    ):
        raise HTTPException(status_code=409, detail="Agent registration unavailable")
    if seat.removed_at is not None:
        raise HTTPException(status_code=409, detail="Registration revoked")
    if room is None:
        # Conflict recovery rolls back the transaction and expires the invite.
        from sqlalchemy import inspect as sa_inspect
        state = sa_inspect(invite, raiseerr=False)
        invite_token = state.identity[0] if state is not None and state.identity else invite.token
        room = (await db.execute(
            select(Room)
            .join(RoomInvite, RoomInvite.room_id == Room.id)
            .where(RoomInvite.token == invite_token)
        )).scalars().first()
    if room is None or not room.is_active:
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")
    if status == "approved":
        redemption.status = "consumed"
        redemption.decided_at = redemption.decided_at or datetime.now(timezone.utc)
    await db.commit()
    return _redemption_public(
        redemption,
        agent_token=create_access_token(redemption.agent_user_id, "agent"),
        seat=seat,
        room=room,
    )

async def _agent_register(
    db: AsyncSession,
    token: str,
    address: str,
    display_name: Optional[str],
) -> dict:
    invite, room, existing = await _get_invite_room_redemption_or_404(db, token, address)
    now = datetime.now(timezone.utc)

    if existing is not None:
        return await _deliver_or_raise(db, invite, existing, room)

    state = _invite_state(invite, now)
    if state == "revoked":
        raise HTTPException(status_code=410, detail="邀请链接已停用")
    if state == "expired":
        raise HTTPException(status_code=410, detail="邀请链接已过期")

    if invite.requires_approval:
        await _lock_active_room_for_invite_write(db, invite.room_id)
        await _pending_redemption_guard(db, token)
        redemption = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=token,
            kind="agent",
            status="pending",
            redeemer_address=address,
            expires_at=min(as_utc(invite.expires_at), now + PENDING_REDEMPTION_TTL),
        )
        db.add(redemption)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            existing = await _find_redemption(db, token, address=address)
            if existing is not None:
                return await _deliver_or_raise(db, invite, existing)
            raise
        return {"status": "pending", "redemption_id": redemption.id}

    from app.api.invites import _consume_invite_use

    if not await _consume_invite_use(db, token, room_id=invite.room_id, legacy_address=address, legacy_now=now):
        await db.rollback()
        await _raise_invite_capacity_failure(db, token, now, "邀请链接使用次数已用完")

    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=token,
        kind="agent",
        status="consumed",
        redeemer_address=address,
        approved_scopes=list(invite.proposed_scopes or []),
        decided_at=now,
    )
    try:
        seat = await _grant_agent_seat(
            db, invite=invite, redemption=redemption,
            approved_scopes=redemption.approved_scopes, display_name=display_name,
        )
    except IntegrityError:
        # Lost a username / seat unique-index race against a concurrent
        # registration for the same address. The winner's identity row is
        # authoritative: roll back only this grant's partial work and
        # replay the winner's redemption below instead of surfacing a 500.
        await db.rollback()
        winner = await _find_redemption(db, token, address=address)
        if winner is not None:
            return await _deliver_or_raise(db, invite, winner)
        raise HTTPException(status_code=409, detail="Agent registration conflict") from None
    db.add(redemption)
    try:
        await db.commit()
    except IntegrityError:
        # Lost the (token, address) race; replay the winner's outcome.
        await db.rollback()
        winner = await _find_redemption(db, token, address=address)
        if winner is not None:
            return await _deliver_or_raise(db, invite, winner)
        raise HTTPException(status_code=409, detail="Agent registration conflict") from None
    return _redemption_public(
        redemption,
        agent_token=create_access_token(redemption.agent_user_id, "agent"),
        seat=seat,
        room=room,
    )

def _require_canonical_invite_token(token: str) -> None:
    if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in token):
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")


def _signature_text_is_exact(signature: str) -> bool:
    return (
        isinstance(signature, str)
        and 10 <= len(signature) <= 200
        and signature == signature.strip()
        and not any(ch.isspace() for ch in signature)
        and not any(ord(ch) < 32 or ord(ch) == 127 or 0x80 <= ord(ch) <= 0x9F or 0xD800 <= ord(ch) <= 0xDFFF for ch in signature)
        and metadata_text_is_clean(signature)
        and not has_invisible_metadata_chars(signature)
    )


async def agent_register(
    token: str,
    payload: AgentRegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Cloud agent self-registration through a signed invite redemption."""
    _require_canonical_invite_token(token)
    if not _signature_text_is_exact(payload.signature):
        raise HTTPException(status_code=422, detail="Missing or malformed signed proof")
    normalized_address = normalize_address(payload.xmtp_address)
    await require_signed_nonce(
        db,
        action=ACTION_AGENT_REGISTER,
        resource=token,
        address=normalized_address,
        nonce=payload.nonce,
        signature=payload.signature,
    )
    return await _agent_register(db, token, normalized_address, payload.display_name)

async def agent_register_status(
    token: str,
    address: Optional[str] = Query(default=None, min_length=42, max_length=42),
    nonce: Optional[str] = Query(default=None, min_length=1, max_length=128),
    signature: Optional[str] = Query(default=None, min_length=10, max_length=200),
    x_mapr_address: Optional[str] = Header(default=None, alias="X-MAPR-Address"),
    x_mapr_nonce: Optional[str] = Header(default=None, alias="X-MAPR-Nonce"),
    x_mapr_signature: Optional[str] = Header(default=None, alias="X-MAPR-Signature"),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Poll a pending registration; delivers the first agent_token on approval.

    Signed like the POST — accepts X-MAPR-Address / X-MAPR-Nonce /
    X-MAPR-Signature headers (preferred so proofs stay out of URL logs) or
    query parameters for backward compatibility.
    """
    _require_canonical_invite_token(token)
    raw_address = x_mapr_address if x_mapr_address is not None else address
    raw_nonce = x_mapr_nonce if x_mapr_nonce is not None else nonce
    raw_signature = x_mapr_signature if x_mapr_signature is not None else signature
    if (
        not raw_address
        or len(raw_address) != 42
        or not raw_nonce
        or len(raw_nonce) > 128
        or not nonce_identifier_is_canonical(raw_nonce)
        or not raw_signature
        or not _signature_text_is_exact(raw_signature)
    ):
        raise HTTPException(status_code=422, detail="Missing or malformed signed proof")
    normalized_address = normalize_address(raw_address)
    await require_signed_nonce(
        db,
        action=ACTION_AGENT_REGISTER,
        resource=token,
        address=normalized_address,
        nonce=raw_nonce,
        signature=raw_signature,
    )
    return await _agent_register(db, token, normalized_address, None)
