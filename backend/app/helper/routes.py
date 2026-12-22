"""Local helper HTTP API.

Human endpoints require a user_type='human' account (get_current_human).
Helper endpoints authenticate with `Authorization: Bearer mhp_<id>.<secret>`
via get_current_helper; heartbeat additionally accepts a revoked token so the
helper can learn it was revoked.
"""
from __future__ import annotations

from functools import wraps

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.auth.rate_limit import check_rate_limit
from app.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.core.timestamps import as_utc
from app.helper import service
from app.helper.models import AgentSeat, HelperDevice
from app.helper.schemas import (
    AgentSeatStatus,
    CreateSeatRequest,
    HeartbeatRequest,
    HeartbeatResponse,
    HelperDeviceView,
    HubRoom,
    JoinTicketRequest,
    JoinTicketResponse,
    LocalHelperSessionRequest,
    PairingCodeResponse,
    PairRequest,
    PairResponse,
    SeatGrant,
    SeatPeer,
    SeatStatusResponse,
    SeatView,
)
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import PermissionDenied, _is_storable_id, ensure_room_role

router = APIRouter(tags=["helpers"])
_bearer = HTTPBearer(auto_error=False)


async def get_current_human(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """get_current_user + user_type='human', re-read so a type change cannot ride a stale session."""
    stored = await db.get(User, user.id, populate_existing=True)
    if stored is None or stored.user_type != "human":
        raise HTTPException(403, "Human account required")
    return stored


async def get_current_helper(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> HelperDevice:
    if credentials is None or not credentials.credentials.startswith(service.HELPER_TOKEN_PREFIX):
        raise HTTPException(401, "Helper token required")
    return await service.authenticate_helper(db, credentials.credentials)


async def get_current_helper_for_heartbeat(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> HelperDevice:
    if credentials is None or not credentials.credentials.startswith(service.HELPER_TOKEN_PREFIX):
        raise HTTPException(401, "Helper token required")
    return await service.authenticate_helper(db, credentials.credentials, allow_revoked=True)


def _database_errors(handler):
    # Do not expose SQL parameter values (including hashes) through the global handler.
    @wraps(handler)
    async def guarded(*args, **kwargs):
        try:
            return await handler(*args, **kwargs)
        except SQLAlchemyError:
            try:
                await kwargs["db"].rollback()
            except SQLAlchemyError:
                pass
            raise HTTPException(503, "Helper storage temporarily unavailable") from None
    return guarded


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


async def _room_seats_single_select(room_id: str, db: AsyncSession, user: User) -> list[SeatView]:
    if not _is_storable_id(room_id):
        stored = (await db.execute(
            select(User.user_type, User.is_active)
            .where(User.id == user.id)
            .execution_options(populate_existing=True)
        )).first()
        if stored is None or stored[0] != "human":
            raise HTTPException(403, "Human account required")
        if not stored[1]:
            raise HTTPException(401, "Inactive account")
        raise PermissionDenied("No access to this room")
    agent_user = aliased(User)
    rows = (await db.execute(
        select(
            User.user_type,
            User.is_active,
            Room,
            RoomPermission,
            AgentSeat,
            func.coalesce(HelperDevice.owner_user_id, agent_user.owner_user_id),
            agent_user.display_name,
        )
        .select_from(User)
        .outerjoin(Room, and_(Room.id == room_id, Room.is_active == True))  # noqa: E712
        .outerjoin(RoomPermission, and_(
            RoomPermission.room_id == Room.id,
            RoomPermission.user_id == User.id,
        ))
        .outerjoin(AgentSeat, AgentSeat.room_id == Room.id)
        .outerjoin(HelperDevice, AgentSeat.helper_id == HelperDevice.id)
        .outerjoin(agent_user, AgentSeat.agent_user_id == agent_user.id)
        .where(User.id == user.id)
        .order_by(AgentSeat.created_at, AgentSeat.id)
        .execution_options(populate_existing=True)
    )).all()
    if not rows or rows[0][0] != "human":
        raise HTTPException(403, "Human account required")
    if not rows[0][1]:
        raise HTTPException(401, "Inactive account")
    room, permission = rows[0][2], rows[0][3]
    if room is None or permission is None:
        raise PermissionDenied("No access to this room")
    ensure_room_role(room, permission, min_role="viewer")
    return [
        service._seat_view(seat, owner_user_id, display_name)
        for _, _, _, _, seat, owner_user_id, display_name in rows
        if seat is not None
    ]


async def _seat_peers_single_select(room_id: str, db: AsyncSession, user: User) -> list[SeatPeer]:
    if not _is_storable_id(room_id):
        if user.user_type == "agent":
            raise HTTPException(403, "Agent seat required in this room")
        raise PermissionDenied("No access to this room")
    if user.user_type == "agent":
        rows = (await db.execute(
            select(AgentSeat, User.display_name)
            .join(User, AgentSeat.agent_user_id == User.id)
            .where(AgentSeat.room_id == room_id, AgentSeat.removed_at.is_(None))
            .order_by(AgentSeat.created_at, AgentSeat.id)
        )).all()
        if not any(seat.agent_user_id == user.id for seat, _ in rows):
            raise HTTPException(403, "Agent seat required in this room")
        return [
            SeatPeer(
                agent_display_name=display_name,
                kind=seat.kind,
                trust_tier=service.trust_tier(seat.kind),
                xmtp_address=seat.xmtp_address,
                source=seat.source,
                paused_at=as_utc(seat.paused_at).isoformat() if seat.paused_at else None,
            )
            for seat, display_name in rows
        ]
    rows = (await db.execute(
        select(Room, RoomPermission, AgentSeat, User.display_name)
        .select_from(Room)
        .join(RoomPermission, and_(
            RoomPermission.room_id == Room.id,
            RoomPermission.user_id == user.id,
        ))
        .outerjoin(AgentSeat, and_(
            AgentSeat.room_id == Room.id,
            AgentSeat.removed_at.is_(None),
        ))
        .outerjoin(User, AgentSeat.agent_user_id == User.id)
        .where(Room.id == room_id, Room.is_active == True)  # noqa: E712
        .order_by(AgentSeat.created_at, AgentSeat.id)
    )).all()
    if not rows:
        raise PermissionDenied("No access to this room")
    room, permission = rows[0][0], rows[0][1]
    ensure_room_role(room, permission, min_role="viewer")
    return [
        SeatPeer(
            agent_display_name=display_name,
            kind=seat.kind,
            trust_tier=service.trust_tier(seat.kind),
            xmtp_address=seat.xmtp_address,
            source=seat.source,
            paused_at=as_utc(seat.paused_at).isoformat() if seat.paused_at else None,
        )
        for _room, _permission, seat, display_name in rows
        if seat is not None
    ]


# ── human ──

@router.post("/api/v1/helpers/pairing-codes", response_model=PairingCodeResponse, status_code=201)
@_database_errors
async def create_pairing_code(request: Request, response: Response, db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_current_human)):
    hub_origin = get_settings().a2a_public_url.rstrip("/")
    result = await service.issue_pairing_code(db, user, hub_origin)
    _no_store(response)
    return result


@router.get("/api/v1/helpers", response_model=list[HelperDeviceView])
@_database_errors
async def my_helpers(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (await db.execute(
        select(User.user_type, User.is_active, HelperDevice)
        .select_from(User)
        .outerjoin(HelperDevice, HelperDevice.owner_user_id == User.id)
        .where(User.id == user.id)
        .order_by(HelperDevice.created_at, HelperDevice.id)
        .execution_options(populate_existing=True)
    )).all()
    if not rows or rows[0][0] != "human":
        raise HTTPException(403, "Human account required")
    if not rows[0][1]:
        raise HTTPException(401, "Inactive account")
    return [
        HelperDeviceView(
            id=h.id,
            device_name=h.device_name,
            platform=h.platform,
            created_at=as_utc(h.created_at).isoformat(),
            last_seen_at=as_utc(h.last_seen_at).isoformat() if h.last_seen_at else None,
            revoked=h.revoked_at is not None,
        )
        for _, _, h in rows
        if h is not None
    ]


@router.delete("/api/v1/helpers/me", status_code=204)
@_database_errors
async def revoke_current_helper(db: AsyncSession = Depends(get_db),
                                helper: HelperDevice = Depends(get_current_helper_for_heartbeat)):
    await service.revoke_helper(db, helper.owner_user_id, helper.id)


@router.delete("/api/v1/helpers/{helper_id}", status_code=204)
@_database_errors
async def revoke(helper_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_human)):
    await service.revoke_helper(db, user.id, helper_id)


@router.post("/api/v1/helpers/{helper_id}/local-session")
@_database_errors
async def create_local_session(helper_id: str, payload: LocalHelperSessionRequest, response: Response,
                               db: AsyncSession = Depends(get_db), user: User = Depends(get_current_human)):
    proof = await service.issue_local_helper_session(db, user, helper_id, payload)
    _no_store(response)
    return {"proof": proof}


@router.post("/api/v1/helpers/{helper_id}/join-tickets", response_model=JoinTicketResponse, status_code=201)
@_database_errors
async def create_join_ticket(helper_id: str, payload: JoinTicketRequest, response: Response,
                             db: AsyncSession = Depends(get_db), user: User = Depends(get_current_human)):
    result = await service.issue_join_ticket(db, user, helper_id, payload)
    _no_store(response)
    return result


@router.get("/api/v1/rooms/{room_id}/seats", response_model=list[SeatView])
@_database_errors
async def room_seats(room_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await _room_seats_single_select(room_id, db, user)


@router.get("/api/v1/rooms/{room_id}/seat-peers", response_model=list[SeatPeer])
@_database_errors
async def seat_peers(room_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """人类成员与本房席位 Agent 均可读的最小同伴名单（连环护栏用）。"""
    return await _seat_peers_single_select(room_id, db, user)


@router.post("/api/v1/rooms/{room_id}/seats/{seat_id}/group-added", status_code=204)
@_database_errors
async def seat_group_added(room_id: str, seat_id: str, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_human)):
    await service.require_seat_write_room(db, room_id, user)
    await service.mark_group_added(db, user, room_id, seat_id)


@router.delete("/api/v1/rooms/{room_id}/seats/{seat_id}", status_code=204)
@_database_errors
async def remove_room_seat(room_id: str, seat_id: str, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_human)):
    await service.require_seat_write_room(db, room_id, user)
    await service.remove_seat_by_human(db, user, room_id, seat_id)


@router.post("/api/v1/rooms/{room_id}/seats/{seat_id}/pause", status_code=204)
@_database_errors
async def pause_room_seat(room_id: str, seat_id: str, db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_current_human)):
    """暂停席位：只停本机进程，席位行与数据保留（绝不走 seats_to_stop 语义）。"""
    await service.require_seat_write_room(db, room_id, user)
    await service.set_seat_paused(db, user, room_id, seat_id, True)


@router.post("/api/v1/rooms/{room_id}/seats/{seat_id}/resume", status_code=204)
@_database_errors
async def resume_room_seat(room_id: str, seat_id: str, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_human)):
    """恢复被显式暂停的席位。"""
    await service.require_seat_write_room(db, room_id, user)
    await service.set_seat_paused(db, user, room_id, seat_id, False)


# ── cloud agent self-service (agent JWT; no helper token) ──

@router.get("/api/v1/agent-seats/{seat_id}", response_model=AgentSeatStatus)
@_database_errors
async def agent_seat_status(seat_id: str, db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user)):
    """云端 Agent 查自己席位的生命周期；被撤后仍可读，供 fail-closed 自停。"""
    if user.user_type != "agent":
        raise HTTPException(403, "Agent account required")
    return await service.get_agent_seat_status(db, user, seat_id)


@router.post("/api/v1/agent-seats/{seat_id}/token")
@_database_errors
async def agent_seat_token(seat_id: str, response: Response, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_user)):
    """云端 Agent 续约 agent_token；已撤席位拒发（409），不会复活。"""
    if user.user_type != "agent":
        raise HTTPException(403, "Agent account required")
    token = await service.refresh_agent_seat_token(db, user, seat_id)
    _no_store(response)
    return {"agent_token": token}


# ── helper ──

@router.post("/api/v1/helpers/pair", response_model=PairResponse)
@_database_errors
async def pair(request: Request, payload: PairRequest, response: Response, db: AsyncSession = Depends(get_db)):
    # The pairing code is the only credential on this unauthenticated endpoint;
    # brute-forcing it is additionally bounded by the shared IP rate limiter.
    await check_rate_limit(request, "helpers-pair")
    result = await service.pair_helper(db, payload.code.get_secret_value(),
                                       payload.device_name, payload.platform)
    _no_store(response)
    return result


@router.get("/api/v1/helpers/me/rooms", response_model=list[HubRoom])
@_database_errors
async def helper_rooms(db: AsyncSession = Depends(get_db), helper: HelperDevice = Depends(get_current_helper)):
    return await service.list_helper_rooms(db, helper)


@router.post("/api/v1/helpers/me/seats", response_model=SeatGrant, status_code=201)
@_database_errors
async def helper_create_seat(payload: CreateSeatRequest, response: Response, db: AsyncSession = Depends(get_db),
                             helper: HelperDevice = Depends(get_current_helper)):
    result = await service.create_seat(db, helper, payload)
    _no_store(response)
    return result


@router.get("/api/v1/helpers/me/seats/{seat_id}", response_model=SeatStatusResponse)
@_database_errors
async def helper_get_seat(seat_id: str, db: AsyncSession = Depends(get_db),
                          helper: HelperDevice = Depends(get_current_helper)):
    return await service.get_seat(db, helper, seat_id)


@router.post("/api/v1/helpers/me/seats/{seat_id}/token")
@_database_errors
async def helper_seat_token(seat_id: str, response: Response, db: AsyncSession = Depends(get_db),
                            helper: HelperDevice = Depends(get_current_helper)):
    token = await service.refresh_agent_token(db, helper, seat_id)
    _no_store(response)
    return {"agent_token": token}


@router.delete("/api/v1/helpers/me/seats/{seat_id}", status_code=204)
@_database_errors
async def helper_delete_seat(seat_id: str, db: AsyncSession = Depends(get_db),
                             helper: HelperDevice = Depends(get_current_helper)):
    await service.delete_seat_by_helper(db, helper, seat_id)


@router.post("/api/v1/helpers/me/heartbeat", response_model=HeartbeatResponse,
             response_model_exclude_unset=True)
@_database_errors
async def helper_heartbeat(payload: HeartbeatRequest, db: AsyncSession = Depends(get_db),
                           helper: HelperDevice = Depends(get_current_helper_for_heartbeat)):
    return await service.heartbeat(db, helper, payload)
