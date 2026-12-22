"""Room invite API: reusable invite links, per-redemption approval, cloud agents.

m1/WP6 contract (plan distant-timber-bull §3 + plan-4ec92a5b revisions):

- Invites carry max_uses/use_count/requires_approval/role/revoked_at. Role is
  restricted to member|viewer — a link can never mint an owner.
- ``redeem`` and ``agent-register`` require an EIP-191 signature over a
  domain-separated single-use server nonce (``POST /api/v1/invites/nonce``).
  Address-only squatting is rejected.
- Capacity is consumed by ONE conditional UPDATE
  ``use_count < max_uses AND revoked_at IS NULL AND expires_at > now`` checked
  by rowcount, inside the same transaction as the redemption/seat rows.
  Pending (awaiting-approval) redemptions never consume capacity; approval
  performs the same conditional UPDATE.
- Revocation sets revoked_at (no physical delete) and cascades pending
  redemptions to 'revoked' in the same transaction.
- approved_scopes is always a subset of proposed_scopes and never crosses the
  hard-forbidden scope list, enforced at create, redeem and approve time.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Integer, and_, func, or_, select, true, union_all, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.permissions.service import PermissionDenied, _is_storable_id, ensure_room_role, require_role
from app.core.database import get_db
from app.core.eip191 import nonce_identifier_is_canonical
from app.core.security import get_current_user
from app.core.tagged_union import tagged_select, union_column_types
from app.core.timestamps import as_utc
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

from app.api.invites_identity import _grant_agent_seat
from app.api.invites_support import (
    ApproveRedemptionRequest,
    DenyRedemptionRequest,
    NonceRequest,
    _ensure_member_permission,
    _expire_pending_redemption,
    _get_invite_or_404,
    _pending_redemption_is_due,
    _require_role_for_update,
    _locked_room_permission_source,
    _scopes_within,
    validate_scope_list,
)

router = APIRouter(tags=["invites"])

async def _consume_invite_use(
    db: AsyncSession,
    token: str,
    *,
    room_id: Optional[str] = None,
    legacy_address: Optional[str] = None,
    legacy_now: Optional[datetime] = None,
) -> bool:
    """The ONE capacity check: conditional UPDATE judged by rowcount."""
    if not isinstance(token, str) or not _is_storable_id(token):
        return False
    now = datetime.now(timezone.utc)
    values = {"use_count": RoomInvite.use_count + 1}
    if legacy_address is not None:
        first_used_at = legacy_now or now
        values["used_at"] = func.coalesce(RoomInvite.used_at, first_used_at)
        values["redeemed_by_address"] = func.coalesce(
            RoomInvite.redeemed_by_address, legacy_address
        )
    # Capacity is use_count < max_uses. The single-use ``used_at`` guard is
    # kept only for the pre-m1 counter-less shape (use_count still 0): it
    # must never shrink a multi-use invite whose legacy markers were stamped
    # by an earlier redemption — that row would look exhausted to one path
    # and open to another.
    conditions = [
        RoomInvite.token == token,
        RoomInvite.use_count < RoomInvite.max_uses,
        or_(
            RoomInvite.max_uses > 1,
            RoomInvite.use_count > 0,
            RoomInvite.used_at.is_(None),
        ),
        RoomInvite.revoked_at.is_(None),
        RoomInvite.expires_at > now,
    ]
    statement = update(RoomInvite).where(*conditions).values(**values)
    if room_id is not None and db.get_bind().dialect.name == "postgresql":
        room_lock = (
            select(Room.id)
            .where(Room.id == room_id, Room.is_active.is_(True))
            .with_for_update()
            .cte("room_seat_lifecycle_lock")
        )
        statement = statement.where(select(1).select_from(room_lock).exists())
    result = await db.execute(
        statement.execution_options(synchronize_session=False)
    )
    return result.rowcount == 1

def _ck(room_id: str, token: str) -> None:
    if not (_is_storable_id(room_id) and _is_storable_id(token)):
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")


async def revoke_room_invite(
    room_id: str,
    token: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Revoke an invite link. Owner only.

    Revocation sets ``revoked_at`` — the row and its redemption audit trail
    are never physically deleted. Pending redemptions cascade to 'revoked' in
    the same transaction. A single-use invite that was already consumed keeps
    its audit record and returns 409.
    """
    _ck(room_id, token)
    await _require_role_for_update(db, room_id, current_user, min_role="owner")

    # Lock the invite row first (Room -> RoomPermission already held above;
    # RoomInvite follows), then judge the consumed-single-use guard on the
    # locked fresh row — never on a stale identity-map snapshot. A
    # concurrent approval that consumed the last slot commits only after
    # this lock is released, so the guard below always sees its effect.
    stmt = select(RoomInvite).where(RoomInvite.token == token)
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    invite = (await db.execute(
        stmt.execution_options(populate_existing=True)
    )).scalars().one_or_none()
    if invite is None or invite.room_id != room_id:
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")

    if invite.revoked_at is not None:
        raise HTTPException(status_code=409, detail="邀请链接已停用")

    # Preserve the pre-m1 audit semantic: a consumed single-use invite may not
    # be revoked (the redemption is the record of use). Multi-use invites with
    # remaining capacity CAN be revoked — that is their point.
    if invite.max_uses <= 1 and ((invite.use_count or 0) > 0 or invite.used_at is not None):
        raise HTTPException(status_code=409, detail="邀请链接已被使用")

    now = datetime.now(timezone.utc)
    invite.revoked_at = now
    await db.execute(
        update(RoomInviteRedemption)
        .where(
            RoomInviteRedemption.token == token,
            RoomInviteRedemption.status == "pending",
        )
        .values(status="revoked", decided_at=now, deny_reason="invite_revoked")
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    return {"ok": True, "revoked_at": now.isoformat()}

_ALLOWED_REDEMPTION_STATUSES = frozenset({
    "pending", "approved", "consumed", "denied", "revoked", "expired",
})

_GLOBAL_APPROVALS_COLUMNS = union_column_types(
    ("sort_created_at", Room.created_at.type),
    ("sort_id", Room.id.type),
    ("room_id", Room.id.type),
    ("room_message_seq", Room.message_seq.type),
    ("room_name", Room.name.type),
    ("room_description", Room.description.type),
    ("room_created_by", Room.created_by.type),
    ("room_is_active", Room.is_active.type),
    ("room_transport", Room.transport.type),
    ("room_xmtp_group_id", Room.xmtp_group_id.type),
    ("room_settings_version", Room.settings_version.type),
    ("room_created_at", Room.created_at.type),
    ("redemption_id", RoomInviteRedemption.id.type),
    ("redemption_token", RoomInviteRedemption.token.type),
    ("redemption_kind", RoomInviteRedemption.kind.type),
    ("redemption_status", RoomInviteRedemption.status.type),
    ("redeemer_user_id", RoomInviteRedemption.redeemer_user_id.type),
    ("redeemer_address", RoomInviteRedemption.redeemer_address.type),
    ("agent_user_id", RoomInviteRedemption.agent_user_id.type),
    ("seat_id", RoomInviteRedemption.seat_id.type),
    ("approved_scopes", RoomInviteRedemption.approved_scopes.type),
    ("decided_by", RoomInviteRedemption.decided_by.type),
    ("decided_at", RoomInviteRedemption.decided_at.type),
    ("deny_reason", RoomInviteRedemption.deny_reason.type),
    ("expires_at", RoomInviteRedemption.expires_at.type),
    ("redemption_created_at", RoomInviteRedemption.created_at.type),
    ("redeemer_display_name", User.display_name.type),
    ("redeemer_username", User.username.type),
)


async def list_global_pending_approvals(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """List visible rooms and pending redemptions owned by the current user in one SQL SELECT."""
    rooms_branch = (
        tagged_select(_GLOBAL_APPROVALS_COLUMNS, "room", {
            "sort_created_at": Room.created_at,
            "sort_id": Room.id,
            "room_id": Room.id,
            "room_message_seq": Room.message_seq,
            "room_name": Room.name,
            "room_description": Room.description,
            "room_created_by": Room.created_by,
            "room_is_active": Room.is_active,
            "room_transport": Room.transport,
            "room_xmtp_group_id": Room.xmtp_group_id,
            "room_settings_version": Room.settings_version,
            "room_created_at": Room.created_at,
        })
        .select_from(Room)
        .join(RoomPermission, RoomPermission.room_id == Room.id)
        .where(
            RoomPermission.user_id == current_user.id,
            RoomPermission.role.in_(("viewer", "member", "owner")),
            Room.is_active == True,  # noqa: E712
        )
    )
    redemptions_branch = (
        tagged_select(_GLOBAL_APPROVALS_COLUMNS, "redemption", {
            "sort_created_at": RoomInviteRedemption.created_at,
            "sort_id": RoomInviteRedemption.id,
            "room_id": Room.id,
            "redemption_id": RoomInviteRedemption.id,
            "redemption_token": RoomInviteRedemption.token,
            "redemption_kind": RoomInviteRedemption.kind,
            "redemption_status": RoomInviteRedemption.status,
            "redeemer_user_id": RoomInviteRedemption.redeemer_user_id,
            "redeemer_address": RoomInviteRedemption.redeemer_address,
            "agent_user_id": RoomInviteRedemption.agent_user_id,
            "seat_id": RoomInviteRedemption.seat_id,
            "approved_scopes": RoomInviteRedemption.approved_scopes,
            "decided_by": RoomInviteRedemption.decided_by,
            "decided_at": RoomInviteRedemption.decided_at,
            "deny_reason": RoomInviteRedemption.deny_reason,
            "expires_at": RoomInviteRedemption.expires_at,
            "redemption_created_at": RoomInviteRedemption.created_at,
            "redeemer_display_name": User.display_name,
            "redeemer_username": User.username,
        })
        .select_from(RoomInviteRedemption)
        .join(RoomInvite, RoomInviteRedemption.token == RoomInvite.token)
        .join(Room, RoomInvite.room_id == Room.id)
        .join(
            RoomPermission,
            and_(
                RoomPermission.room_id == Room.id,
                RoomPermission.user_id == current_user.id,
                RoomPermission.role == "owner",
            ),
        )
        .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)
        .where(
            RoomInviteRedemption.status == "pending",
            Room.is_active == True,  # noqa: E712
        )
    )
    combined_rows = (await db.execute(
        union_all(rooms_branch, redemptions_branch)
    )).mappings().all()

    room_rows = sorted(
        (row for row in combined_rows if row["section"] == "room"),
        key=lambda row: (
            -(as_utc(row["sort_created_at"]).timestamp()) if row["sort_created_at"] else 0.0,
            row["sort_id"] or "",
        ),
    )
    redemption_rows = sorted(
        (row for row in combined_rows if row["section"] == "redemption"),
        key=lambda row: (
            -(as_utc(row["sort_created_at"]).timestamp()) if row["sort_created_at"] else 0.0,
            row["sort_id"] or "",
        ),
    )
    visible_rooms = [
        Room(
            id=row["room_id"],
            message_seq=row["room_message_seq"],
            name=row["room_name"],
            description=row["room_description"],
            created_by=row["room_created_by"],
            is_active=row["room_is_active"],
            transport=row["room_transport"],
            xmtp_group_id=row["room_xmtp_group_id"],
            settings_version=row["room_settings_version"],
            created_at=row["room_created_at"],
        ).to_dict()
        for row in room_rows
    ]
    redemptions = []
    for row in redemption_rows:
        item = RoomInviteRedemption(
            id=row["redemption_id"],
            token=row["redemption_token"],
            kind=row["redemption_kind"],
            status=row["redemption_status"],
            redeemer_user_id=row["redeemer_user_id"],
            redeemer_address=row["redeemer_address"],
            agent_user_id=row["agent_user_id"],
            seat_id=row["seat_id"],
            approved_scopes=row["approved_scopes"],
            decided_by=row["decided_by"],
            decided_at=row["decided_at"],
            deny_reason=row["deny_reason"],
            expires_at=row["expires_at"],
            created_at=row["redemption_created_at"],
        ).to_dict()
        item["room_id"] = row["room_id"]
        item["redeemer_display_name"] = row["redeemer_display_name"]
        item["redeemer_username"] = row["redeemer_username"]
        redemptions.append(item)
    return {
        "rooms": visible_rooms,
        "redemptions": redemptions,
        "count": len(redemptions),
    }

async def list_redemptions(
    room_id: str,
    status: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Owner views the redemption queue (default all; ?status=pending etc.)."""
    redemption_join = [RoomInviteRedemption.token == RoomInvite.token]
    if status:
        redemption_join.append(RoomInviteRedemption.status == status)
    stmt = (
        select(RoomPermission, Room, RoomInviteRedemption, User.display_name, User.username)
        .select_from(RoomPermission)
        .join(Room, RoomPermission.room_id == Room.id)
        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)
        .outerjoin(RoomInviteRedemption, and_(*redemption_join))
        .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)
        .where(
            RoomPermission.room_id == room_id,
            RoomPermission.user_id == current_user.id,
        )
        .order_by(RoomInviteRedemption.created_at.desc(), RoomInviteRedemption.id)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        raise PermissionDenied("No access to this room")
    permission, room = rows[0][0], rows[0][1]
    ensure_room_role(room, permission, min_role="owner")
    serialized = []
    for _permission, _room, redemption, display_name, username in rows:
        if redemption is None:
            continue
        item = redemption.to_dict()
        item["redeemer_display_name"] = display_name
        item["redeemer_username"] = username
        serialized.append(item)
    return {"redemptions": serialized}

async def _check_decision_ids(db: AsyncSession, room_id: str, redemption_id: str, current_user: User) -> None:
    if not _is_storable_id(room_id):
        raise PermissionDenied("No access to this room")
    if not _is_storable_id(redemption_id):
        await require_role(room_id, current_user, db, min_role="owner")
        raise HTTPException(status_code=404, detail="加入申请不存在")


async def _load_pending_redemption_for_decision(
    db: AsyncSession,
    room_id: str,
    redemption_id: str,
    current_user: User,
) -> tuple[RoomInviteRedemption, RoomInvite, datetime, User | None]:
    await _check_decision_ids(db, room_id, redemption_id, current_user)
    if db.get_bind().dialect.name == "postgresql":
        room_side, room_entity, permission_side, permission_entity = _locked_room_permission_source(
            room_id, current_user
        )
        stmt = (
            select(room_entity, permission_entity, RoomInviteRedemption, RoomInvite, User)
            .select_from(room_side)
            .join(permission_side, true())
            .join(RoomInvite, RoomInvite.room_id == room_entity.id)
            .join(
                RoomInviteRedemption,
                and_(
                    RoomInviteRedemption.token == RoomInvite.token,
                    RoomInviteRedemption.id == redemption_id,
                ),
            )
            .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)
            .where(RoomInvite.room_id == room_id)
        )
    else:
        stmt = (
            select(Room, RoomPermission, RoomInviteRedemption, RoomInvite, User)
            .select_from(RoomInviteRedemption)
            .join(RoomInvite, RoomInviteRedemption.token == RoomInvite.token)
            .join(Room, RoomInvite.room_id == Room.id)
            .join(
                RoomPermission,
                and_(
                    RoomPermission.room_id == Room.id,
                    RoomPermission.user_id == current_user.id,
                ),
            )
            .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)
            .where(
                RoomInviteRedemption.id == redemption_id,
                RoomInvite.room_id == room_id,
            )
        )
    row = (await db.execute(stmt)).first()
    if row is None:
        await require_role(room_id, current_user, db, min_role="owner")
        raise HTTPException(status_code=404, detail="加入申请不存在")

    room, permission, redemption, invite, human_grantee = row
    ensure_room_role(room, permission, min_role="owner")
    if redemption.status != "pending":
        raise HTTPException(status_code=409, detail="加入申请已处理，请刷新后查看")
    return redemption, invite, datetime.now(timezone.utc), human_grantee

async def _deny_pending_redemption(
    db: AsyncSession,
    redemption_id: str,
    reason: str,
    decided_by: str,
    decided_at: datetime,
) -> None:
    denied = await db.execute(
        update(RoomInviteRedemption)
        .where(
            RoomInviteRedemption.id == redemption_id,
            RoomInviteRedemption.status == "pending",
        )
        .values(
            status="denied",
            deny_reason=reason,
            decided_by=decided_by,
            decided_at=decided_at,
        )
        .execution_options(synchronize_session="evaluate")
    )
    if denied.rowcount != 1:
        await db.rollback()
        raise HTTPException(status_code=409, detail="加入申请已处理，请刷新后查看")
    await db.commit()

async def approve_redemption(
    room_id: str,
    redemption_id: str,
    payload: ApproveRedemptionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Approve one pending redemption.

    Consumes invite capacity atomically and flips redemption status via a
    conditional UPDATE (WHERE status='pending' AND unexpired) so concurrent
    approve/deny/revoke races can neither burn orphan slots nor overwrite a
    terminal decision.
    """
    redemption, invite, now, human_grantee = await _load_pending_redemption_for_decision(
        db, room_id, redemption_id, current_user
    )
    if _pending_redemption_is_due(redemption, now):
        await _expire_pending_redemption(db, redemption_id, now)
        await db.commit()
        raise HTTPException(status_code=410, detail="加入申请已过期")

    scopes = (
        list(invite.proposed_scopes or [])
        if payload.approved_scopes is None
        else validate_scope_list(payload.approved_scopes, field="approved_scopes")
    )
    _scopes_within(scopes, invite.proposed_scopes or [])
    invite_token = invite.token

    # For human redemptions, a dead redeemer should not burn a capacity slot —
    # conditionally flip pending -> denied before touching invite capacity.
    if redemption.kind == "human":
        if human_grantee is None or not human_grantee.is_active:
            await _deny_pending_redemption(
                db, redemption_id, "redeemer_unavailable", current_user.id, now
            )
            raise HTTPException(status_code=409, detail="申请人账号不可用")

    # Lock room_invites BEFORE room_invite_redemptions (matches revoke order).
    if not await _consume_invite_use(
        db, invite_token, room_id=invite.room_id,
        legacy_address=redemption.redeemer_address, legacy_now=now,
    ):
        await _deny_pending_redemption(
            db, redemption_id, "invite_closed", current_user.id, now
        )
        raise HTTPException(status_code=409, detail="邀请链接使用次数已用完")

    target_status = "consumed" if redemption.kind == "human" else "approved"
    claimed = await db.execute(
        update(RoomInviteRedemption)
        .where(
            RoomInviteRedemption.id == redemption_id,
            RoomInviteRedemption.status == "pending",
            or_(
                RoomInviteRedemption.expires_at.is_(None),
                RoomInviteRedemption.expires_at > now,
            ),
        )
        .values(
            status=target_status,
            decided_by=current_user.id,
            decided_at=now,
            approved_scopes=scopes,
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        # Roll back the capacity consumption above atomically.
        await db.rollback()
        fresh = await db.get(RoomInviteRedemption, redemption_id, populate_existing=True)
        if fresh is not None and _pending_redemption_is_due(fresh, now):
            await _expire_pending_redemption(db, redemption_id, now)
            await db.commit()
            raise HTTPException(status_code=410, detail="加入申请已过期")
        raise HTTPException(status_code=409, detail="加入申请已处理，请刷新后查看")

    if redemption.kind == "human":
        await _ensure_member_permission(
            db, invite.room_id, human_grantee, invite.created_by,
            role=invite.role, xmtp_address=redemption.redeemer_address,
            invite_created_at=invite.created_at,
        )
    else:
        await _grant_agent_seat(
            db, invite=invite, redemption=redemption,
            approved_scopes=scopes, display_name=payload.display_name,
        )
    await db.commit()
    response = redemption.to_dict()
    response.update({
        "status": target_status,
        "decided_by": current_user.id,
        "decided_at": now.isoformat(),
        "approved_scopes": list(scopes),
    })
    return {"redemption": response}

async def deny_redemption(
    room_id: str,
    redemption_id: str,
    payload: DenyRedemptionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Deny one pending redemption; the requester sees the denial on its next poll."""
    redemption, invite, now, _human_grantee = await _load_pending_redemption_for_decision(
        db, room_id, redemption_id, current_user
    )
    if _pending_redemption_is_due(redemption, now):
        await _expire_pending_redemption(db, redemption_id, now)
        await db.commit()
        raise HTTPException(status_code=410, detail="加入申请已过期")
    await _deny_pending_redemption(
        db, redemption_id, payload.reason or "denied", current_user.id, now
    )
    return {"redemption": redemption.to_dict()}


from app.api.invites_agent import agent_register, agent_register_status
from app.api.invites_basic import create_room_invite, get_invite_info, issue_signature_nonce, list_room_invites
from app.api.invites_redeem import (
    accept_room_invite as _accept_room_invite_impl,
    accept_room_invite_with_invite,
    redeem_room_invite,
)


def _check_canonical_tok(token: str) -> None:
    if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):
        raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")


async def accept_room_invite_exact_expiry_guard(
    token: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Apply the invite expiry boundary before entering the accept redemption path."""
    _check_canonical_tok(token)
    invite = await _get_invite_or_404(db, token)
    if as_utc(invite.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="邀请链接已过期")
    return await accept_room_invite_with_invite(
        token, invite, db=db, current_user=current_user
    )


async def list_room_invites_guarded(
    room_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Validate room_id before querying invite rows."""
    if not _is_storable_id(room_id):
        raise PermissionDenied("No access to this room")
    return await list_room_invites(room_id, db=db, current_user=current_user)


async def list_redemptions_guarded(
    room_id: str,
    status: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Validate room_id and closed status enum before querying redemption rows."""
    if not _is_storable_id(room_id):
        raise PermissionDenied("No access to this room")
    if status is not None and (not isinstance(status, str) or status not in _ALLOWED_REDEMPTION_STATUSES):
        raise HTTPException(status_code=422, detail="Invalid redemption status filter")
    return await list_redemptions(room_id, status=status, db=db, current_user=current_user)


def _require_storable_nonce_resource(payload: NonceRequest) -> None:
    """Reject unstorable or whitespace-padded resource IDs before DB lookup."""
    if not _is_storable_id(payload.resource) or payload.resource != payload.resource.strip():
        raise HTTPException(status_code=404, detail="签名目标不存在")


router.post("/api/v1/rooms/{room_id}/invites")(create_room_invite)
router.get("/api/v1/rooms/{room_id}/invites")(list_room_invites_guarded)
router.delete("/api/v1/rooms/{room_id}/invites/{token}")(revoke_room_invite)
router.get("/api/v1/invites/{token}")(get_invite_info)
router.post(
    "/api/v1/invites/nonce",
    status_code=201,
    dependencies=[Depends(_require_storable_nonce_resource)],
)(issue_signature_nonce)
router.post("/api/v1/invites/{token}/accept")(accept_room_invite_exact_expiry_guard)
router.post("/api/v1/invites/{token}/redeem")(redeem_room_invite)
router.post("/api/v1/invites/{token}/agent-register")(agent_register)
router.get("/api/v1/invites/{token}/agent-register")(agent_register_status)
router.get("/api/v1/approvals")(list_global_pending_approvals)
router.get("/api/v1/rooms/{room_id}/redemptions")(list_redemptions_guarded)
router.post("/api/v1/rooms/{room_id}/redemptions/{redemption_id}/approve")(approve_redemption)
router.post("/api/v1/rooms/{room_id}/redemptions/{redemption_id}/deny")(deny_redemption)
