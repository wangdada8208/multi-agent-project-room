"""Cloud-agent identity and seat provisioning helpers for invites."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.identity import comparison_identity
from app.core.text import normalize_visible_name
from app.helper.models import AgentSeat
from app.helper.service import active_revocation_for_seat
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.user import User

from app.api.invites_support import _ensure_member_permission

def normalize_agent_display_name(value: Optional[str]) -> Optional[str]:
    """Boundary cleanup for user-visible cloud-agent names.

    Blank/control-only input is not a name at all; callers decide whether the
    fallback applies. Printable whitespace is collapsed so a name cannot become
    an invisible or layout-breaking string in approval and seat lists.
    """
    return normalize_visible_name(value)

def _agent_username_for_address(address: str) -> str:
    # 11 + 42 = 53 chars, inside users.username's 64 and the account-name
    # charset ([\w.-]); comparison_identity folds '-' and '.' together, which
    # is safe here because the tail is pure hex.
    return f"agent-xmtp-{address}"

async def _get_or_create_xmtp_agent(
    db: AsyncSession, owner_id: str, address: str, display_name: Optional[str]
) -> tuple[User, bool]:
    """One cloud-agent account per verified XMTP address; invite.created_by is
    recorded as its owner_user_id so seat management has a human principal."""
    username = _agent_username_for_address(address)
    cleaned_display_name = normalize_agent_display_name(display_name)
    existing = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if existing is not None:
        if existing.user_type != "agent":
            raise HTTPException(409, "Agent identity conflict")
        if cleaned_display_name and existing.display_name != cleaned_display_name:
            existing.display_name = cleaned_display_name[:128]
            await db.flush()
        return existing, False
    agent = User(
        username=username,
        comparison_username=comparison_identity(username),
        display_name=(cleaned_display_name or "云端助手")[:128],
        user_type="agent",
        owner_user_id=owner_id,
        owner_bound_at=datetime.now(timezone.utc),
        password_hash=None,
        last_seen_at=datetime.now(timezone.utc),
    )
    db.add(agent)
    try:
        async with db.begin_nested():  # savepoint: a lost username race must
            await db.flush()         # not roll back the caller's capacity UPDATE
    except IntegrityError:
        existing = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if existing is None or existing.user_type != "agent":
            raise HTTPException(409, "Agent identity conflict") from None
        return existing, False
    return agent, True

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
