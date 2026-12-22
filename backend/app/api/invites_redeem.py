"""Human and XMTP-address invite redemption endpoints."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.permissions.service import get_room_permission
from app.core.database import get_db
from app.core.eip191 import (
    ACTION_INVITE_REDEEM,
    nonce_identifier_is_canonical,
    normalize_address,
    require_signed_nonce,
)
from app.core.security import bearer_scheme, get_current_user
from app.core.timestamps import as_utc
from app.helper.service_revocation import (
    active_revocation_for_room_user,
    latest_member_revocation,
    member_revocation_exists,
)
from app.models.room import Room
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.api.invites_support import (
    PENDING_REDEMPTION_TTL,
    RedeemInviteRequest,
    _ensure_invite_member_removal_clear,
    _ensure_member_permission,
    _expire_pending_redemption,
    _find_redemption,
    _find_redemption_by_address_or_user,
    _get_invite_or_404,
    _get_invite_room_redemption_or_404,
    _lock_active_room_for_invite_write,
    _optional_human_user,
    _pending_redemption_guard,
    _pending_redemption_is_due,
    _raise_invite_capacity_failure,
    _touch_legacy_redeem_fields,
)

async def _expire_due_pending_redemption(
    db: AsyncSession,
    redemption: RoomInviteRedemption,
    now: datetime,
) -> RoomInviteRedemption:
    if not _pending_redemption_is_due(redemption, now):
        return redemption
    if await _expire_pending_redemption(db, redemption.id, now):
        await db.commit()
        raise HTTPException(status_code=410, detail="加入申请已过期")
    return await db.get(RoomInviteRedemption, redemption.id, populate_existing=True) or redemption

async def accept_room_invite_with_invite(
    token: str,
    invite,
    db: AsyncSession,
    current_user: User,
) -> dict:
    """Grant authenticated user access using an already-loaded invite row."""
    now = datetime.now(timezone.utc)
    if as_utc(now) >= as_utc(invite.expires_at):
        raise HTTPException(status_code=410, detail="邀请链接已过期")
    if invite.revoked_at is not None:
        raise HTTPException(status_code=410, detail="邀请链接已停用")

    existing_perm = await get_room_permission(invite.room_id, current_user, db)
    if existing_perm is not None:
        room = await db.get(Room, invite.room_id)
        if room is None or not room.is_active:
            raise HTTPException(status_code=404, detail="房间不存在或已关闭")
        return {"room_id": invite.room_id, "role": existing_perm.role}

    if invite.requires_approval:
        existing_redemption = await _find_redemption(
            db, token, user_id=current_user.id
        )
        if existing_redemption is not None:
            existing_redemption = await _expire_due_pending_redemption(
                db, existing_redemption, now
            )
            if existing_redemption.status == "pending":
                return {"status": "pending", "redemption_id": existing_redemption.id}
            if existing_redemption.status in ("denied", "revoked"):
                raise HTTPException(status_code=409, detail="加入申请已被拒绝")
            if existing_redemption.status == "expired":
                raise HTTPException(status_code=410, detail="加入申请已过期")
            raise HTTPException(status_code=409, detail="加入申请已处理，请刷新后查看")
        await _lock_active_room_for_invite_write(db, invite.room_id)
        await _pending_redemption_guard(db, token)
        redemption = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=token,
            kind="human",
            status="pending",
            redeemer_user_id=current_user.id,
            expires_at=min(as_utc(invite.expires_at), now + PENDING_REDEMPTION_TTL),
        )
        await _ensure_invite_member_removal_clear(
            db, invite.room_id, current_user.id, invite.created_at
        )
        db.add(redemption)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            existing_redemption = await _find_redemption(
                db, token, user_id=current_user.id
            )
            if existing_redemption is not None:
                existing_redemption = await _expire_due_pending_redemption(
                    db, existing_redemption, now
                )
                if existing_redemption.status == "pending":
                    return {"status": "pending", "redemption_id": existing_redemption.id}
                if existing_redemption.status == "expired":
                    raise HTTPException(status_code=410, detail="加入申请已过期")
            raise HTTPException(status_code=409, detail="已经提交过加入申请") from None
        return {"status": "pending", "redemption_id": redemption.id}

    from app.api.invites import _consume_invite_use

    await _lock_active_room_for_invite_write(db, invite.room_id)
    if await active_revocation_for_room_user(db, invite.room_id, current_user.id) is not None:
        raise HTTPException(status_code=409, detail="该成员仍在撤权核对中，请等原房主确认后再邀请")
    latest_revocation = await latest_member_revocation(db, invite.room_id, current_user.id)
    if latest_revocation is not None and as_utc(invite.created_at) <= as_utc(latest_revocation.created_at):
        raise HTTPException(status_code=409, detail="该成员已被移出房间，请等房主重新邀请")
    if not await _consume_invite_use(db, token, room_id=invite.room_id):
        await _raise_invite_capacity_failure(db, token, now, "邀请链接已被使用")

    perm = RoomPermission(
        room_id=invite.room_id,
        user_id=current_user.id,
        role=invite.role if invite.role in ("member", "viewer") else "member",
        invited_by=invite.created_by,
    )
    db.add(perm)
    try:
        db.add(RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=token,
            kind="human",
            status="consumed",
            redeemer_user_id=current_user.id,
            redeemer_address=perm.xmtp_address,
            decided_at=now,
        ))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing_perm = await get_room_permission(invite.room_id, current_user, db)
        if existing_perm is None:
            raise HTTPException(status_code=409, detail="接受邀请时发生冲突，请刷新后重试") from None
        return {"room_id": invite.room_id, "role": existing_perm.role}

    return {"room_id": invite.room_id, "role": perm.role}


async def accept_room_invite(
    token: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Grant authenticated user access to the invited room.

    On a requires_approval invite this does NOT grant membership — it files a
    pending human redemption so the approval gate cannot be bypassed through
    /accept. Approval grants the invite's role (member|viewer).
    """
    if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    invite = await _get_invite_or_404(db, token)
    return await accept_room_invite_with_invite(
        token, invite, db=db, current_user=current_user
    )

def _consumed_redeem_response(
    room: Room,
    room_id: str,
    proposed_scopes: List[str],
    redemption: RoomInviteRedemption,
    *,
    redeemed_at: Optional[str] = None,
) -> dict:
    if redeemed_at is None and redemption.decided_at is None and redemption.created_at is None:
        redeemed_at = datetime.now(timezone.utc).isoformat()
    return {
        "room_id": room_id,
        "xmtp_group_id": room.xmtp_group_id,
        "proposed_scopes": list(proposed_scopes or []),
        "redeemed_at": redeemed_at or as_utc(redemption.decided_at or redemption.created_at).isoformat(),
        "redemption_id": redemption.id,
        "status": "consumed",
    }

async def _ensure_replayed_member_permission(
    db: AsyncSession,
    room_id: str,
    user: User,
    invited_by: str | None,
    *,
    role: str,
    xmtp_address: str,
) -> RoomPermission:
    """Rebuild replayed membership only when it was never explicitly revoked.

    A consumed redemption proves that the user once paid invite capacity; it
    is not a permanent re-admission capability after the owner removes that
    member.  The caller holds the room lifecycle lock before this check.
    """
    existing = await get_room_permission(room_id, user, db)
    if existing is None and await member_revocation_exists(db, room_id, user.id):
        raise HTTPException(status_code=409, detail="该成员已被移出房间，请等房主重新邀请")
    return await _ensure_member_permission(
        db, room_id, user, invited_by, role=role, xmtp_address=xmtp_address,
    )


async def redeem_room_invite(
    token: str,
    payload: RedeemInviteRequest,
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    """Redeem an invite for an XMTP address (EIP-191 proof required).

    Multi-use invites consume one slot per successful redemption; pending
    redemptions on a requires_approval invite consume nothing until the owner
    approves.
    """
    if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
    normalized_address = normalize_address(payload.xmtp_address)
    await require_signed_nonce(
        db,
        action=ACTION_INVITE_REDEEM,
        resource=token,
        address=normalized_address,
        nonce=payload.nonce,
        signature=payload.signature,
    )

    invite, room, existing = await _get_invite_room_redemption_or_404(
        db, token, normalized_address
    )
    now = datetime.now(timezone.utc)
    expires_at_utc = as_utc(invite.expires_at)
    room_id = invite.room_id
    proposed_scopes = list(invite.proposed_scopes or [])
    human_user = await _optional_human_user(credentials, db)
    kind = "human" if human_user is not None else "agent"

    if existing is not None:
        existing = await _expire_due_pending_redemption(db, existing, now)
        if existing.status == "consumed":
            room = await _lock_active_room_for_invite_write(db, room_id)
            if human_user is not None:
                try:
                    await _ensure_replayed_member_permission(
                        db, room_id, human_user, invite.created_by,
                        role=invite.role, xmtp_address=normalized_address,
                    )
                except IntegrityError:
                    await db.rollback()
            await db.commit()  # persist the consumed nonce on every success path
            return _consumed_redeem_response(room, room_id, proposed_scopes, existing)
        if existing.status == "pending":
            await db.commit()  # the consumed nonce above must survive
            return {"status": "pending", "redemption_id": existing.id}
        if existing.status == "approved":
            await db.commit()
            return {"status": "approved", "redemption_id": existing.id}
        if existing.status in ("denied", "revoked"):
            raise HTTPException(status_code=409, detail="加入申请已被拒绝")
        raise HTTPException(status_code=410, detail="加入申请已过期")

    # A human who already paid capacity through /accept only needs to bind the
    # verified address to their redemption — no second slot is consumed.
    human_prior = (
        await _find_redemption(db, token, user_id=human_user.id)
        if human_user is not None
        else None
    )
    if human_prior is not None:
        human_prior = await _expire_due_pending_redemption(db, human_prior, now)
    if human_prior is not None and human_prior.status == "consumed":
        room = await _lock_active_room_for_invite_write(db, room_id)
        if human_prior.redeemer_address is None:
            human_prior.redeemer_address = normalized_address
        await _ensure_replayed_member_permission(
            db, room_id, human_user, invite.created_by,
            role=invite.role, xmtp_address=normalized_address,
        )
        await _touch_legacy_redeem_fields(db, token, normalized_address, now)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(status_code=409, detail="这个地址已绑定到其他成员") from None
        return _consumed_redeem_response(room, room_id, proposed_scopes, human_prior)

    if invite.requires_approval:
        if invite.revoked_at is not None:
            raise HTTPException(status_code=410, detail="邀请链接已停用")
        if as_utc(now) >= expires_at_utc:
            raise HTTPException(status_code=410, detail="邀请链接已过期")
        if human_prior is not None and human_prior.status == "pending":
            if room is None or not room.is_active:
                raise HTTPException(status_code=404, detail="房间不存在或已关闭")
            # Attach the now-verified address to the pending request instead
            # of filing a duplicate keyed by address.
            if human_prior.redeemer_address is None:
                human_prior.redeemer_address = normalized_address
                try:
                    await db.commit()
                except IntegrityError:
                    await db.rollback()
                    raise HTTPException(status_code=409, detail="这个地址已绑定到其他成员") from None
            else:
                await db.commit()
            return {"status": "pending", "redemption_id": human_prior.id}
        await _lock_active_room_for_invite_write(db, invite.room_id)
        await _pending_redemption_guard(db, token)
        redemption = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=token,
            kind=kind,
            status="pending",
            redeemer_user_id=human_user.id if human_user else None,
            redeemer_address=normalized_address,
            expires_at=min(expires_at_utc, now + PENDING_REDEMPTION_TTL),
        )
        if human_user is not None:
            await _ensure_invite_member_removal_clear(
                db, invite.room_id, human_user.id, invite.created_at
            )
        db.add(redemption)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            existing_pending = await _find_redemption_by_address_or_user(
                db,
                token,
                address=normalized_address,
                user_id=human_user.id if human_user is not None else None,
            )
            if existing_pending is not None:
                existing_pending = await _expire_due_pending_redemption(db, existing_pending, now)
                if existing_pending.status == "pending":
                    return {"status": "pending", "redemption_id": existing_pending.id}
                if existing_pending.status == "expired":
                    raise HTTPException(status_code=410, detail="加入申请已过期")
            raise HTTPException(status_code=409, detail="处理加入申请时发生冲突，请刷新后重试") from None
        return {"status": "pending", "redemption_id": redemption.id}

    from app.api.invites import _consume_invite_use

    if not await _consume_invite_use(
        db, token, room_id=invite.room_id,
        legacy_address=normalized_address, legacy_now=now,
    ):
        await db.rollback()
        await _raise_invite_capacity_failure(db, token, now, "邀请链接已被使用")

    if room is None or not room.is_active:
        await db.rollback()
        raise HTTPException(status_code=404, detail="房间不存在或已关闭")

    redemption = RoomInviteRedemption(
        id=str(uuid.uuid4()),
        token=token,
        kind=kind,
        status="consumed",
        redeemer_user_id=human_user.id if human_user else None,
        redeemer_address=normalized_address,
        approved_scopes=proposed_scopes,
        decided_at=now,
    )
    db.add(redemption)
    if human_user is not None:
        await _ensure_member_permission(
            db, room_id, human_user, invite.created_by,
            role=invite.role, xmtp_address=normalized_address,
            invite_created_at=invite.created_at,
        )
    try:
        await db.commit()
    except IntegrityError:
        # Lost the (token, address) race to a concurrent redemption — answer
        # with whatever the winner recorded instead of a 500.
        await db.rollback()
        winner = await _find_redemption(db, token, address=normalized_address)
        if winner is not None and winner.status == "consumed":
            return _consumed_redeem_response(room, room_id, proposed_scopes, winner)
        raise HTTPException(status_code=409, detail="使用邀请时发生冲突，请重试") from None

    return _consumed_redeem_response(
        room, room_id, proposed_scopes, redemption, redeemed_at=now.isoformat()
    )
