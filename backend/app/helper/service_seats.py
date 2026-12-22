"""Seat lifecycle and heartbeat operations."""
from __future__ import annotations

import hmac

from fastapi import HTTPException
from sqlalchemy import and_, case, or_, select, update
from sqlalchemy.orm import aliased
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.core.timestamps import as_utc
from app.helper.models import AgentSeat, HelperCode, HelperDevice
from app.helper.schemas import (
    AgentSeatStatus,
    CreateSeatRequest,
    CreateSeatViaTicket,
    HeartbeatRequest,
    HeartbeatResponse,
    HeartbeatRoom,
    SeatGrant,
    SeatStatusResponse,
)
from app.helper.service_common import (
    JOIN_TICKET_PREFIX,
    _check_owner_member_role_under_room_lock,
    _digest,
    _find_code,
    _get_or_create_agent_user,
    _lock_helper_for_seat_lifecycle,
    _lock_room_for_seat_lifecycle,
    _now,
    _reject_helper,
    _reject_join,
    _room_permission,
)
from app.helper.service_revocation import active_revocation_for_seat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _is_storable_id(value: str) -> bool:
    if not isinstance(value, str):
        return False
    return bool(value) and "\0" not in value and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)


async def _room_seat_or_404(db: AsyncSession, room_id: str, seat_id: str) -> AgentSeat:
    if not (_is_storable_id(seat_id) and _is_storable_id(room_id)):
        raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, seat_id)
    if seat is None or seat.room_id != room_id:
        raise HTTPException(404, "Seat not found")
    return seat


async def _seat_owner_user_id(db: AsyncSession, seat: AgentSeat) -> str | None:
    """The human allowed to manage this seat on behalf of its owner.

    helper seats: the paired helper's owner. invite (cloud) seats: the inviting
    user stored as the agent account's owner_user_id.
    """
    if seat.helper_id is not None:
        helper = await db.get(HelperDevice, seat.helper_id)
        return helper.owner_user_id if helper is not None else None
    agent = await db.get(User, seat.agent_user_id)
    return agent.owner_user_id if agent is not None else None


async def _live_actor_room(db: AsyncSession, room_id: str, user_id: str) -> bool:
    """Revalidate the open room and live actor at the locked write point."""
    statement = (
        select(Room.is_active, User.is_active)
        .select_from(Room)
        .join(User, User.id == user_id)
        .where(Room.id == room_id)
        .with_for_update(of=(Room, User))
    )
    row = (await db.execute(statement)).first()
    return row is not None and bool(row[0]) and bool(row[1])


async def _can_manage_seat(db: AsyncSession, seat: AgentSeat, user: User) -> bool:
    """Room seat management gate."""
    await _lock_room_for_seat_lifecycle(db, seat.room_id)
    perm = await _room_permission(db, seat.room_id, user.id)
    if perm is not None and not await _live_actor_room(db, seat.room_id, user.id):
        return False
    if perm is not None and perm.role == "owner":
        return True
    return perm is not None and perm.role == "member" and (await _seat_owner_user_id(db, seat)) == user.id


async def _fresh_seat_under_room_lock(db: AsyncSession, seat_id: str) -> AgentSeat:
    seat = await db.get(AgentSeat, seat_id, populate_existing=True)
    if seat is None:
        raise HTTPException(404, "Seat not found")
    return seat


async def _require_seat_sponsor_authority_under_room_lock(db: AsyncSession, seat: AgentSeat) -> None:
    """Require the seat sponsor to remain active; caller holds the room lock."""
    # Single joined SELECT resolves both the sponsor binding and fresh owner User.
    if seat.helper_id is not None:
        owner_stmt = (
            select(User)
            .join(HelperDevice, HelperDevice.owner_user_id == User.id)
            .where(HelperDevice.id == seat.helper_id)
            .execution_options(populate_existing=True)
        )
    else:
        agent_user = aliased(User)
        owner_stmt = (
            select(User)
            .join(agent_user, agent_user.owner_user_id == User.id)
            .where(agent_user.id == seat.agent_user_id)
            .execution_options(populate_existing=True)
        )
    owner = (await db.execute(owner_stmt)).scalar_one_or_none()
    if owner is None or owner.user_type != "human" or not owner.is_active:
        raise HTTPException(403, "Seat owner unavailable")
    await _check_owner_member_role_under_room_lock(db, seat.room_id, owner.id)


async def _require_seat_agent_membership(db: AsyncSession, seat: AgentSeat) -> None:
    permission = await _room_permission(db, seat.room_id, seat.agent_user_id)
    if permission is None or permission.role not in ("owner", "member"):
        raise HTTPException(403, "Requires owner or member role")


async def mark_group_added(db: AsyncSession, user: User, room_id: str, seat_id: str) -> None:
    """Seat owner or room owner may report pending → added (idempotent). Hub cannot
    verify XMTP state; this flag only stops repeated add attempts. Room-owner
    access exists so the owner's client can pull cloud (source='invite') seats
    into the group and record the result."""
    if not (_is_storable_id(seat_id) and _is_storable_id(room_id)): raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, seat_id)
    if seat is None or seat.room_id != room_id:
        raise HTTPException(404, "Seat not found")
    if not await _can_manage_seat(db, seat, user):
        raise HTTPException(403, "Requires seat owner or room owner")
    seat = await _fresh_seat_under_room_lock(db, seat_id)
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.group_status == "added":
        return
    now = _now()
    changed = await db.execute(update(AgentSeat).where(
        AgentSeat.id == seat_id,
        AgentSeat.group_status == "pending",
        AgentSeat.removed_at.is_(None),
    ).values(group_status="added", group_added_at=now).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        await db.rollback()
        fresh = await db.get(AgentSeat, seat_id)
        if fresh is not None and fresh.group_status == "added" and fresh.removed_at is None:
            return
        raise HTTPException(409, "Seat state changed")
    await db.commit()


async def set_seat_paused(db: AsyncSession, user: User, room_id: str, seat_id: str, paused: bool) -> None:
    """Owner-controlled pause/resume (WP5).

    Pause only stops the member process — the seat row, its identity and its
    audit trail stay (never conflated with removal). The helper learns about it
    through HeartbeatResponse.seats_to_pause; resume only revives seats that
    were explicitly paused. Idempotent.
    """
    if type(paused) is not bool:
        raise HTTPException(422, "Invalid paused flag")
    seat = await _room_seat_or_404(db, room_id, seat_id)
    if not await _can_manage_seat(db, seat, user):
        raise HTTPException(403, "Requires seat owner or room owner")
    seat = await _fresh_seat_under_room_lock(db, seat_id)
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    now = _now()
    if paused and seat.paused_at is None:
        seat.paused_at = now
    elif not paused and seat.paused_at is not None:
        seat.paused_at = None
    await db.commit()


# ── cloud agent self-service (WP5/WP6): the agent JWT, not a helper token ──

async def get_agent_seat_status(db: AsyncSession, user: User, seat_id: str) -> AgentSeatStatus:
    """Cloud agent reads its own seat lifecycle, including after removal.

    Deliberately does NOT require an active seat (unlike seat-peers): a removed
    agent must still learn removed_at so it can fail closed instead of
    believing it is still in the group.
    """
    if not _is_storable_id(seat_id): raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, seat_id)
    if seat is None or seat.agent_user_id != user.id:
        raise HTTPException(404, "Seat not found")
    return AgentSeatStatus(
        seat_id=seat.id,
        room_id=seat.room_id,
        source=seat.source,
        group_status="removed" if seat.removed_at is not None else seat.group_status,
        paused_at=as_utc(seat.paused_at).isoformat() if seat.paused_at else None,
        removed_at=as_utc(seat.removed_at).isoformat() if seat.removed_at else None,
    )


async def refresh_agent_seat_token(db: AsyncSession, user: User, seat_id: str) -> str:
    """Renew the agent JWT for a seat the caller itself occupies.

    A removed seat gets no new tokens (403/409 — never silently re-armed).
    """
    if not _is_storable_id(seat_id): raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, seat_id)
    if seat is None or seat.agent_user_id != user.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await _lock_room_for_seat_lifecycle(db, seat.room_id)
    seat = await _fresh_seat_under_room_lock(db, seat_id)
    if seat.agent_user_id != user.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await _require_seat_agent_membership(db, seat)
    await _require_seat_sponsor_authority_under_room_lock(db, seat)
    return create_access_token(seat.agent_user_id, "agent")


async def create_seat(db: AsyncSession, helper: HelperDevice, req: CreateSeatRequest) -> SeatGrant:
    """Create or replay a seat as one database transaction.

    Ticket validation/consumption, owner authorization, agent membership and the
    seat row now commit together.  A response lost after commit is replayed from
    the durable seat row; a different address for the same consumed ticket still
    receives 409.
    """
    helper_id = helper.id
    locked_helper = await _lock_helper_for_seat_lifecycle(db, helper_id)
    if locked_helper is None or locked_helper.revoked_at is not None:
        _reject_helper()
    helper_owner_id = locked_helper.owner_user_id
    presented = None
    code_id = None
    if isinstance(req, CreateSeatViaTicket):
        presented = req.ticket.get_secret_value()
        code_row = await _find_code(db, presented, JOIN_TICKET_PREFIX, "join")
        if code_row is None or code_row.helper_id != helper_id:
            _reject_join()
        code_id = code_row.id
        room_id = code_row.room_id
        agent_key = code_row.agent_key
        owner_id = code_row.owner_user_id
        owner_xmtp = code_row.owner_xmtp_address
        if agent_key != req.agent_key:
            _reject_join()
        # PostgreSQL serializes concurrent uses of the same bearer ticket before
        # the conditional consume below.  SQLite ignores the absence of a row lock
        # and relies on the same conditional UPDATE plus the seat uniqueness test.
        if db.get_bind().dialect.name == "postgresql":
            await db.execute(select(HelperCode.id).where(HelperCode.id == code_row.id).with_for_update())
            code_row = await db.get(HelperCode, code_row.id, populate_existing=True)
            if code_row is None or not hmac.compare_digest(_digest(presented, code_row.code_salt), code_row.code_hash):
                _reject_join()
    else:
        room_id = req.room_id
        agent_key = req.agent_key
        owner_id = helper_owner_id
        owner_xmtp = None

    await _lock_room_for_seat_lifecycle(db, room_id)
    owner = await db.get(User, owner_id, populate_existing=True)
    if owner is None or owner.user_type != "human" or not owner.is_active:
        raise HTTPException(403, "Seat owner unavailable")
    room = await db.get(Room, room_id)
    if room is None or not room.is_active:
        raise HTTPException(404, "Room not found")
    room_name = room.name
    room_group_id = room.xmtp_group_id
    owner_perm = await _room_permission(db, room_id, owner_id)
    if owner_perm is None or owner_perm.role not in ("owner", "member"):
        raise HTTPException(403, "Requires owner or member role")

    if code_id is not None:
        now = _now()
        consumed = await db.execute(update(HelperCode).where(
            HelperCode.id == code_id,
            HelperCode.kind == "join",
            HelperCode.consumed_at.is_(None),
            HelperCode.expires_at > now,
        ).values(consumed_at=now).execution_options(synchronize_session=False))
        if consumed.rowcount != 1:
            replay = (await db.execute(select(AgentSeat).where(
                AgentSeat.helper_id == helper_id,
                AgentSeat.agent_key == agent_key,
                AgentSeat.room_id == room_id,
            ))).scalar_one_or_none()
            if (
                replay is not None
                and replay.xmtp_address == req.xmtp_address
                and replay.kind == req.kind
                and replay.removed_at is None
            ):
                replay_agent = await db.get(User, replay.agent_user_id)
                if replay_agent is not None:
                    return SeatGrant(
                        seat_id=replay.id,
                        room_id=room_id,
                        room_name=room_name,
                        agent_user_id=replay_agent.id,
                        agent_username=replay_agent.username,
                        agent_token=create_access_token(replay_agent.id, "agent"),
                        xmtp_group_id=room_group_id,
                        allowed_senders=[owner_xmtp] if owner_xmtp else [],
                    )
            _reject_join()

    agent = await _get_or_create_agent_user(db, owner_id, agent_key, req.display_name)
    agent_user_id = agent.id
    agent_username = agent.username

    if (await _room_permission(db, room_id, agent_user_id)) is None:
        permission = RoomPermission(room_id=room_id, user_id=agent_user_id,
                                    role="member", invited_by=owner_id)
        try:
            async with db.begin_nested():
                db.add(permission)
                await db.flush()
        except IntegrityError:
            pass

    now = _now()
    seat = (await db.execute(select(AgentSeat).where(
        AgentSeat.helper_id == helper_id,
        AgentSeat.agent_key == agent_key,
        AgentSeat.room_id == room_id))).scalar_one_or_none()
    if seat is not None and seat.removed_at is not None:
        pending_revocation = await active_revocation_for_seat(db, seat)
        if pending_revocation is not None:
            raise HTTPException(409, "Seat revocation pending encrypted-group confirmation")
    if seat is None:
        seat = AgentSeat(helper_id=helper_id, agent_user_id=agent_user_id, room_id=room_id,
                         agent_key=agent_key, kind=req.kind, xmtp_address=req.xmtp_address,
                         group_status="pending", created_at=now)
        try:
            async with db.begin_nested():
                db.add(seat)
                await db.flush()
        except IntegrityError:
            seat = (await db.execute(select(AgentSeat).where(
                AgentSeat.helper_id == helper_id,
                AgentSeat.agent_key == agent_key,
                AgentSeat.room_id == room_id))).scalar_one_or_none()
            if seat is None:
                raise HTTPException(503, "Seat storage temporarily unavailable") from None
    if seat.removed_at is not None:
        pending_revocation = await active_revocation_for_seat(db, seat)
        if pending_revocation is not None:
            raise HTTPException(409, "Seat revocation pending encrypted-group confirmation")
    seat.agent_user_id = agent_user_id
    seat.kind = req.kind
    seat.xmtp_address = req.xmtp_address
    seat.group_status = "pending"
    seat.group_added_at = None
    seat.removed_at = None
    await db.commit()

    return SeatGrant(
        seat_id=seat.id, room_id=room_id, room_name=room_name,
        agent_user_id=agent_user_id, agent_username=agent_username,
        agent_token=create_access_token(agent_user_id, "agent"),
        xmtp_group_id=room_group_id,
        allowed_senders=[owner_xmtp] if owner_xmtp else [])


async def get_seat(db: AsyncSession, helper: HelperDevice, seat_id: str) -> SeatStatusResponse:
    locked_helper = await _lock_helper_for_seat_lifecycle(db, helper.id)
    if locked_helper is None or locked_helper.revoked_at is not None:
        _reject_helper()
    if not _is_storable_id(seat_id): raise HTTPException(404, "Seat not found")
    row = (await db.execute(
        select(AgentSeat, Room)
        .outerjoin(Room, Room.id == AgentSeat.room_id)
        .where(AgentSeat.id == seat_id)
        .execution_options(populate_existing=True)
    )).first()
    if row is None:
        raise HTTPException(404, "Seat not found")
    seat, room = row
    if seat.helper_id != helper.id:
        raise HTTPException(404, "Seat not found")
    return SeatStatusResponse(
        xmtp_group_id=room.xmtp_group_id if room is not None else None,
        group_status="removed" if seat.removed_at is not None else seat.group_status)


async def refresh_agent_token(db: AsyncSession, helper: HelperDevice, seat_id: str) -> str:
    locked_helper = await _lock_helper_for_seat_lifecycle(db, helper.id)
    if locked_helper is None or locked_helper.revoked_at is not None:
        _reject_helper()
    if not _is_storable_id(seat_id): raise HTTPException(404, "Seat not found")
    seat = await db.get(AgentSeat, seat_id)
    if seat is None or seat.helper_id != locked_helper.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await _lock_room_for_seat_lifecycle(db, seat.room_id)
    seat = await _fresh_seat_under_room_lock(db, seat_id)
    if seat.helper_id != locked_helper.id:
        raise HTTPException(404, "Seat not found")
    if seat.removed_at is not None:
        raise HTTPException(409, "Seat removed")
    if seat.paused_at is not None:
        raise HTTPException(409, "Seat paused")
    await _check_owner_member_role_under_room_lock(db, seat.room_id, locked_helper.owner_user_id)
    return create_access_token(seat.agent_user_id, "agent")


def _validate_heartbeat_ids(req: HeartbeatRequest) -> None:
    if any(not _is_storable_id(seat.seat_id) for seat in req.seats):
        raise HTTPException(422, "Invalid seat id")
    if req.settings_version and any(not _is_storable_id(rid) for rid in req.settings_version):
        raise HTTPException(422, "Invalid room id")


async def heartbeat(db: AsyncSession, helper: HelperDevice, req: HeartbeatRequest) -> HeartbeatResponse:
    """seats_to_stop = seats of this helper with removed_at set.

    seats_to_pause is a SEPARATE list (paused_at set, not removed): the helper
    must stop the member process but keep all local seat data — reusing
    seats_to_stop would trigger local cleanup. rooms carries the owner's room
    metadata versions so workers can re-pull settings_json on change.
    """
    locked_helper = await _lock_helper_for_seat_lifecycle(db, helper.id)
    if locked_helper is None:
        _reject_helper()
    helper = locked_helper
    since = req.since_revocation_ts
    _validate_heartbeat_ids(req)
    removed_relevant = AgentSeat.removed_at.is_not(None)
    if since is not None:
        # Include revoked seats still reported by the client, including writes
        # that acquired an earlier timestamp but committed after the last heartbeat.
        removed_relevant = and_(
            removed_relevant,
            or_(
                AgentSeat.removed_at > since,
                AgentSeat.id.in_([seat.seat_id for seat in req.seats]),
            ),
        )
    lifecycle_predicates = [removed_relevant]
    if helper.revoked_at is None:
        lifecycle_predicates.append(and_(
            AgentSeat.paused_at.isnot(None),
            AgentSeat.removed_at.is_(None),
        ))
    lifecycle_rows = (await db.execute(
        select(AgentSeat.id, AgentSeat.removed_at, AgentSeat.paused_at)
        .where(
            AgentSeat.helper_id == helper.id,
            or_(*lifecycle_predicates),
        )
        .order_by(AgentSeat.id)
    )).all()
    rows = [(seat_id, removed_at) for seat_id, removed_at, _paused_at in lifecycle_rows
            if removed_at is not None]
    dates = [as_utc(removed_at) for _, removed_at in rows]
    if since is not None:
        dates.append(as_utc(since))
    cursor = max(dates, default=None)
    paused = [] if helper.revoked_at is not None else [
        seat_id for seat_id, removed_at, paused_at in lifecycle_rows
        if removed_at is None and paused_at is not None
    ]
    room_query = (
        select(Room.id, Room.settings_version, Room.settings_json)
        .join(RoomPermission, (RoomPermission.room_id == Room.id)
              & (RoomPermission.user_id == helper.owner_user_id))
        .where(Room.is_active == True)  # noqa: E712
        .order_by(Room.created_at, Room.id)
    )
    versions = req.settings_version
    if versions:
        room_query = room_query.where(
            Room.id.in_(versions),
            Room.settings_version != case(versions, value=Room.id),
        )
    room_rows = [] if helper.revoked_at is not None else (
        (await db.execute(room_query)).all() if versions != {} else []
    )
    response = HeartbeatResponse(
        revoked=helper.revoked_at is not None,
        seats_to_stop=[seat_id for seat_id, _ in rows],
        seats_to_pause=list(paused),
        rooms=[HeartbeatRoom(id=room_id, settings_version=version, settings_json=settings)
               for room_id, version, settings in room_rows],
    )
    if req.model_fields_set & {"since_revocation_ts", "settings_version"}:
        response.revocation_cursor = cursor.isoformat() if cursor else None
    return response
