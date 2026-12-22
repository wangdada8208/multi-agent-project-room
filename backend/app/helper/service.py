"""Local helper business rules.

Invariants every implementation must keep:
- Bearer secrets (pair code, join ticket, helper token) are stored only as salted sha256, like
  app/api/agent_bindings.py. Formats: `mpc_<id>.<secret>` (pair, 10 min), `mjt_<id>.<secret>`
  (join, 2 min), `mhp_<id>.<secret>` (helper, until revoked).
- Single use is enforced by one conditional UPDATE ... WHERE consumed_at IS NULL AND expires_at > now,
  checked by rowcount, never by a read-then-write.
- Owner identity always comes from the stored row (code.owner_user_id / helper.owner_user_id),
  never from the request body.
- A helper may only create seats in rooms where its owner has role owner or member (not viewer).
- Each (owner, agent_key) maps to exactly one agent User (user_type="agent", owner_user_id=owner),
  reused across rooms and helpers of the same owner. Creating it does not need
  MAPR_AGENT_ENROLLMENT_SECRET: the helper token is the owner's delegated authority.
- No message text ever passes through these functions.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timestamps import as_utc
from app.helper.models import AgentSeat, HelperDevice, RevocationIntent
from app.helper.schemas import SeatPeer, SeatView, trust_tier
from app.helper.service_common import (
    HELPER_TOKEN_PREFIX,
    JOIN_TICKET_PREFIX,
    JOIN_TICKET_TTL_SECONDS,
    PAIR_CODE_PREFIX,
    PAIR_CODE_TTL_SECONDS,
    _LAST_SEEN_UPDATE_SECONDS,
    _MAX_SECRET_LENGTH,
    _agent_username,
    _attempts,
    _digest,
    _find_code,
    _find_helper_by_token,
    _get_or_create_agent_user,
    _limit_attempt,
    _lock_helper_for_seat_lifecycle,
    _lock_room_for_seat_lifecycle,
    _mint,
    _now,
    _reject_helper,
    _reject_join,
    _reject_pair,
    _release_membership,
    _room_permission,
    _row_id_from,
)
from app.helper.service_pairing import (
    authenticate_helper,
    issue_join_ticket,
    issue_local_helper_session,
    issue_pairing_code,
    list_helper_rooms,
    list_helpers,
    pair_helper,
)
from app.helper.service_revocation import (
    _active_revocation,
    active_revocation_for_seat,
    insert_revocation_intent,
    next_revocation_generation,
)
from app.helper.service_seats import (
    _can_manage_seat,
    _fresh_seat_under_room_lock,
    _require_seat_agent_membership,
    _require_seat_sponsor_authority_under_room_lock,
    _seat_owner_user_id,
    create_seat,
    get_agent_seat_status,
    get_seat,
    heartbeat,
    mark_group_added,
    refresh_agent_seat_token,
    refresh_agent_token,
    set_seat_paused,
)
from app.helper.service_work_states import (
    _seat_in_room,
    _seat_work_state_view,
    count_seat_work_state_records,
    get_seat_work_states_batch,
    list_seat_work_states,
    seat_work_state_summary,
    set_seat_work_state_by_helper,
    set_seat_work_state_by_user,
)
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import PermissionDenied, _ids_ok, _is_storable_id, ensure_room_role, require_role


async def ensure_revocation_intent(
    db: AsyncSession,
    *,
    room_id: str,
    target_type: str,
    target_key: str,
    target_user_id: str | None,
    target_seat_id: str | None,
    target_xmtp_address: str | None,
    requested_by: str | None,
    reason: str,
) -> RevocationIntent | None:
    """Create or reuse the durable ``revoking`` intent for one encrypted-room target.

    Plain Hub rooms have no second XMTP membership domain, so they return None.
    Reusing an active target intent makes owner retries idempotent; a new intent
    gets the next generation only after the previous generation was confirmed.
    """
    if not _is_storable_id(room_id) or not _is_storable_id(target_key):
        return None
    room = await db.get(Room, room_id)
    if room is None or room.transport != "xmtp":
        return None
    existing = await _active_revocation(db, target_key)
    if existing is not None:
        return existing
    generation = await next_revocation_generation(db, target_key)
    row = RevocationIntent(
        room_id=room_id,
        target_type=target_type,
        target_key=target_key,
        target_user_id=target_user_id,
        target_seat_id=target_seat_id,
        target_xmtp_address=(target_xmtp_address or "").strip() or None,
        xmtp_group_id=room.xmtp_group_id,
        generation=generation,
        status="revoking",
        reason=reason,
        requested_by=requested_by,
    )
    return await insert_revocation_intent(db, row)


async def ensure_seat_revocation(
    db: AsyncSession,
    seat: AgentSeat,
    *,
    requested_by: str | None,
    reason: str,
) -> RevocationIntent | None:
    return await ensure_revocation_intent(
        db,
        room_id=seat.room_id,
        target_type="seat",
        target_key=f"seat:{seat.id}",
        target_user_id=seat.agent_user_id,
        target_seat_id=seat.id,
        target_xmtp_address=seat.xmtp_address,
        requested_by=requested_by,
        reason=reason,
    )


async def ensure_member_revocation(
    db: AsyncSession,
    *,
    room_id: str,
    user_id: str,
    xmtp_address: str | None,
    requested_by: str | None,
    reason: str,
) -> RevocationIntent | None:
    return await ensure_revocation_intent(
        db,
        room_id=room_id,
        target_type="member",
        target_key=f"member:{room_id}:{user_id}",
        target_user_id=user_id,
        target_seat_id=None,
        target_xmtp_address=xmtp_address,
        requested_by=requested_by,
        reason=reason,
    )


def _fresh_seat(db, seat):
    return db.get(AgentSeat, seat.id, populate_existing=True)


async def _retire_seat(db: AsyncSession, seat: AgentSeat, *, requested_by=None, reason="seat_removed") -> None:
    await _lock_room_for_seat_lifecycle(db, seat.room_id)
    seat = await _fresh_seat(db, seat) or seat
    await ensure_seat_revocation(db, seat, requested_by=requested_by, reason=reason)
    if seat.removed_at is not None: return
    now = _now(); seat.removed_at = now
    seat.group_status = "removed"
    await db.flush()
    await _release_membership(db, seat.agent_user_id, seat.room_id)


async def retire_seat_with_revocation(
    db: AsyncSession,
    seat: AgentSeat,
    *,
    requested_by: str | None,
    reason: str,
) -> None:
    """Public cross-API form of seat retirement used by room membership removal."""
    await _retire_seat(db, seat, requested_by=requested_by, reason=reason)


def _seat_view(seat: AgentSeat, owner_user_id: str, agent_display_name: str) -> SeatView:
    return SeatView(
        seat_id=seat.id,
        room_id=seat.room_id,
        agent_user_id=seat.agent_user_id,
        agent_display_name=agent_display_name,
        owner_user_id=owner_user_id,
        kind=seat.kind,
        trust_tier=trust_tier(seat.kind),
        xmtp_address=seat.xmtp_address,
        group_status="removed" if seat.removed_at is not None else seat.group_status,
        source=seat.source,
        paused_at=as_utc(seat.paused_at).isoformat() if seat.paused_at else None,
    )


async def _preload_seat_rooms(db: AsyncSession, live: list[AgentSeat]) -> list[Room]:
    """Batch-load and canonically lock all live seats' rooms in one SELECT."""
    room_ids = sorted({seat.room_id for seat in live if _is_storable_id(seat.room_id)})
    if not room_ids:
        return []
    stmt = select(Room).where(Room.id.in_(room_ids)).order_by(Room.id)
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    rooms = list((await db.execute(stmt.execution_options(populate_existing=True))).scalars().all())
    if db.get_bind().dialect.name == "postgresql":
        tx = db.sync_session.get_transaction()
        cache = db.info.get("_wave197b_locked_rooms")
        if cache is None or cache[0] is not tx:
            db.info["_wave197b_locked_rooms"] = (tx, set(room_ids))
        else:
            cache[1].update(room_ids)
    return rooms


async def revoke_helper(db: AsyncSession, owner_user_id: str, helper_id: str) -> None:
    if not _ids_ok(owner_user_id, helper_id): raise HTTPException(404, "Helper not found")
    helper = await _lock_helper_for_seat_lifecycle(db, helper_id)
    if helper is None or helper.owner_user_id != owner_user_id:
        raise HTTPException(404, "Helper not found")
    now = _now()
    if helper.revoked_at is None:
        helper.revoked_at = now
    live = (await db.execute(select(AgentSeat).where(
        AgentSeat.helper_id == helper.id, AgentSeat.removed_at.is_(None))
        .order_by(AgentSeat.room_id, AgentSeat.created_at, AgentSeat.id))).scalars().all()
    _rooms = await _preload_seat_rooms(db, live) if len(live) > 1 else []
    for seat in live:
        await _retire_seat(db, seat, requested_by=owner_user_id, reason="helper_revoked")
    await db.commit()


async def list_room_seats(db: AsyncSession, user: User, room_id: str) -> list[SeatView]:
    """Any room member may list. The room page auto-adds only seats whose owner_user_id is the viewer."""
    if not _is_storable_id(room_id):
        raise PermissionDenied("No access to this room")
    rows = (await db.execute(
        select(
            Room,
            RoomPermission,
            AgentSeat,
            func.coalesce(HelperDevice.owner_user_id, User.owner_user_id),
            User.display_name,
        )
        .select_from(Room)
        .join(RoomPermission, and_(
            RoomPermission.room_id == Room.id,
            RoomPermission.user_id == user.id,
        ))
        .outerjoin(AgentSeat, AgentSeat.room_id == Room.id)
        .outerjoin(HelperDevice, AgentSeat.helper_id == HelperDevice.id)
        .outerjoin(User, AgentSeat.agent_user_id == User.id)
        .where(Room.id == room_id, Room.is_active == True)  # noqa: E712
        .order_by(AgentSeat.created_at, AgentSeat.id))).all()
    if not rows:
        raise PermissionDenied("No access to this room")
    room, permission = rows[0][:2]
    ensure_room_role(room, permission, min_role="viewer")
    return [
        _seat_view(seat, owner_user_id, display_name)
        for _room, _permission, seat, owner_user_id, display_name in rows
        if seat is not None
    ]


async def list_seat_peers(db: AsyncSession, user: User, room_id: str) -> list[SeatPeer]:
    """席位互相认人的最小名单：名字、类型、信任分级、XMTP 地址。

    人类按房间成员身份放行（viewer 及以上）；Agent 账号须自己在本房有活跃席位。
    成员进程据此区分「发消息的是人还是 Agent」（连环护栏用），地址本就群成员互见。
    """
    if not _is_storable_id(room_id):
        if user.user_type == "agent":
            raise HTTPException(403, "Agent seat required in this room")
        raise PermissionDenied("No access to this room")
    if user.user_type == "agent":
        own = await db.scalar(select(func.count()).select_from(AgentSeat).where(
            AgentSeat.room_id == room_id,
            AgentSeat.agent_user_id == user.id,
            AgentSeat.removed_at.is_(None)))
        if not own:
            raise HTTPException(403, "Agent seat required in this room")
    else:
        await require_role(room_id, user, db, min_role="viewer")
    rows = (await db.execute(
        select(AgentSeat, User.display_name)
        .join(User, AgentSeat.agent_user_id == User.id)
        .where(AgentSeat.room_id == room_id, AgentSeat.removed_at.is_(None))
        .order_by(AgentSeat.created_at, AgentSeat.id))).all()
    return [SeatPeer(agent_display_name=display_name, kind=seat.kind,
                     trust_tier=trust_tier(seat.kind), xmtp_address=seat.xmtp_address,
                     source=seat.source,
                     paused_at=as_utc(seat.paused_at).isoformat() if seat.paused_at else None)
            for seat, display_name in rows]


async def require_seat_write_room(db: AsyncSession, room_id: str, user: User) -> None:
    """Authorize room writes."""
    await _lock_room_for_seat_lifecycle(db, room_id)
    permission = await _room_permission(db, room_id, user.id)
    if permission is None or permission.role not in ("owner", "member"):
        raise PermissionDenied("No access to this room")


async def remove_seat_by_human(db: AsyncSession, user: User, room_id: str, seat_id: str) -> None:
    if not _ids_ok(room_id, seat_id): raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, seat_id)
    if seat is None or seat.room_id != room_id:
        raise HTTPException(404, "Seat not found")
    if not await _can_manage_seat(db, seat, user):
        raise HTTPException(403, "Requires seat owner or room owner")
    await _retire_seat(db, seat, requested_by=user.id, reason="seat_removed")
    await db.commit()


async def delete_seat_by_helper(db: AsyncSession, helper: HelperDevice, seat_id: str) -> None:
    if not _is_storable_id(seat_id):
        raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, seat_id)
    if seat is None or seat.helper_id != helper.id:
        raise HTTPException(404, "Seat not found")
    await _retire_seat(db, seat, requested_by=helper.owner_user_id, reason="helper_left")
    await db.commit()
