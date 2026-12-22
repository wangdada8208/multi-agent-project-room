"""Cloud-agent identity and seat provisioning helpers for invites."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.identity import comparison_identity, normalize_unicode_casefold
from app.core.text import normalize_visible_name
from app.helper.models import AgentSeat
from app.helper.service import active_revocation_for_seat
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.user import User
from app.permissions.service import _is_storable_id

from app.api.invites_support import _ensure_member_permission

def _agent_username_for_address(address: str) -> str:
    if not _is_storable_id(address) or address != address.strip() or any(ch.isspace() for ch in address):
        raise ValueError("invalid agent address")
    _chk_addr(address)
    return f"agent-xmtp-{address}"

async def _get_or_create_xmtp_agent(
    db: AsyncSession, owner_id: str, address: str, display_name: Optional[str]
) -> tuple[User, bool]:
    """One cloud-agent account per verified XMTP address; invite.created_by is
    recorded as its owner_user_id so seat management has a human principal."""
    if not _is_storable_id(owner_id):
        raise HTTPException(409, "Agent identity conflict")
    username = _agent_username_for_address(address)
    # Boundary cleanup for user-visible cloud-agent names: blank/control-only
    # input is not a name at all, so the fallback below applies instead of
    # persisting an invisible string in approval and seat lists.
    cleaned_display_name = normalize_visible_name(display_name)
    existing = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if existing is not None:
        if existing.user_type != "agent":
            raise HTTPException(409, "Agent identity conflict")
        if cleaned_display_name:
            bounded_display_name = cleaned_display_name[:128]
            if existing.display_name != bounded_display_name:
                existing.display_name = bounded_display_name
                await db.flush()
        return existing, False
    values = dict(
        username=username,
        comparison_username=comparison_identity(username),
        display_name=(cleaned_display_name or "云端助手")[:128],
        user_type="agent",
        owner_user_id=owner_id,
        owner_bound_at=datetime.now(timezone.utc),
        password_hash=None,
        last_seen_at=datetime.now(timezone.utc),
    )
    dialect = db.get_bind().dialect.name
    if dialect in ("postgresql", "sqlite"):
        insert = postgres_insert if dialect == "postgresql" else sqlite_insert
        created = (await db.scalars(
            insert(User)
            .values(**values, normalized_username=normalize_unicode_casefold(username))
            .on_conflict_do_nothing()
            .returning(User)
        )).one_or_none()
        if created is not None:
            return created, True
    else:
        # Preserve the caller's transaction when the backend lacks conflict-safe INSERT.
        agent = User(**values)
        try:
            async with db.begin_nested():
                db.add(agent)
                await db.flush()
        except IntegrityError:
            pass
        else:
            return agent, True
    existing = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if existing is None or existing.user_type != "agent":
        raise HTTPException(409, "Agent identity conflict")
    return existing, False

async def _upsert_invite_seat(
    db: AsyncSession, *, room_id: str, agent_user_id: str, address: str, redemption_id: str,
    expect_missing: bool = False,
) -> AgentSeat:
    """Create or revive the cloud seat. The partial unique index
    uq_agent_seat_invite guarantees at most one invite seat per (room, agent)."""
    seat = None
    if not expect_missing:
        seat = (await db.execute(select(AgentSeat).where(
            AgentSeat.room_id == room_id,
            AgentSeat.agent_user_id == agent_user_id,
            AgentSeat.helper_id.is_(None),
        ))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if seat is None:
        seat = AgentSeat(
            helper_id=None,
            agent_user_id=agent_user_id,
            room_id=room_id,
            agent_key=f"ext:{redemption_id}",
            kind="cloud-agent",
            xmtp_address=address,
            group_status="pending",
            source="invite",
            created_at=now,
        )
        db.add(seat)
        await db.flush()
        return seat
    if seat.removed_at is not None and await active_revocation_for_seat(db, seat) is not None:
        raise HTTPException(status_code=409, detail="这个席位仍在撤权核对中，请等原房主确认后再邀请")
    seat.agent_key = f"ext:{redemption_id}"
    seat.kind = "cloud-agent"
    seat.xmtp_address = address
    seat.source = "invite"
    seat.group_status = "pending"
    seat.group_added_at = None
    seat.paused_at = None
    seat.removed_at = None
    await db.flush()
    return seat

async def _grant_agent_seat(
    db: AsyncSession,
    *,
    invite: RoomInvite,
    redemption: RoomInviteRedemption,
    approved_scopes: List[str],
    display_name: Optional[str],
) -> AgentSeat:
    """Create the agent account, permission row and invite seat in the caller's
    transaction. Caller must have consumed invite capacity already."""
    address = redemption.redeemer_address
    agent, agent_created = await _get_or_create_xmtp_agent(
        db, invite.created_by, address, display_name
    )
    if not agent.is_active:
        raise HTTPException(status_code=409, detail="Agent registration unavailable")
    await _ensure_member_permission(
        db, invite.room_id, agent, invite.created_by, role=invite.role, xmtp_address=address,
        expect_missing=agent_created, invite_created_at=invite.created_at,
    )
    seat = await _upsert_invite_seat(
        db, room_id=invite.room_id, agent_user_id=agent.id, address=address,
        redemption_id=redemption.id, expect_missing=agent_created,
    )
    redemption.agent_user_id = agent.id
    redemption.seat_id = seat.id
    redemption.approved_scopes = list(approved_scopes)
    await db.flush()
    return seat


def _chk_addr(a: str) -> None:
    if len(a) > 128 or any(ord(c) < 32 or ord(c) == 127 or 0x80 <= ord(c) <= 0x9F or c in "/\\:" for c in a):
        raise ValueError("invalid agent address")
