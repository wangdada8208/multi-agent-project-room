"""WebSocket chat handler with PostgreSQL persistence and auth.

Message flow:
  Client sends JSON → server persists to DB → server broadcasts to room

Cross-room @mention flow:
  User sends "@Claude ..." in Room A
    → backend saves + broadcasts to Room A
    → backend detects @Claude
    → backend forwards as agent_task to _agent_claude channel
    → adapter (on _agent_claude) receives, processes
    → adapter responds with target_room=Room A
    → backend routes response to Room A
"""

import json
import logging
import re
import time
import uuid

from app.chat import delivery_service as ds
from app.models.agent_task_delivery import AgentTaskDelivery
from app.a2a.task_service import TaskService

from fastapi import WebSocket, WebSocketDisconnect, Query
from sqlalchemy import and_, select, func

from app.core.database import async_session
from app.core.json_boundary import (
    json_depth_exceeded,
    json_text_has_forbidden_escape,
    json_text_has_nonfinite_number,
)
from app.core.pagination import is_canonical_integer_text
from app.core.text import message_text_is_clean
from app.config import get_settings
from app.core.security import (
    consume_ws_ticket,
    decode_access_token,
    is_session_revoked,
    revoked_session_ids,
    session_claims_revoked,
    ws_ticket_session_expired,
)
from app.agent.service import agent_card_account_is_live
from app.chat import service as chat_service
from app.a2a import task_manager as tm
from app.ws.connection_manager import (
    ConnectionLimitExceeded,
    MAX_OUTBOUND_FRAME_BYTES,
    connection_manager,
)
from app.models.room import Room
from app.models.agent_card import AgentCardRecord
from app.models.user import User
from app.models.room_permission import RoomPermission
from app.a2a.models import A2ATask
from app.chat.models import Message

logger = logging.getLogger(__name__)


def _clean_delivery_id(value):
    if value is None or not isinstance(value, str):
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        return None
    return value


MAX_FRAME_BYTES = 65536
MAX_FRAME_RATE_PER_SECOND = 10.0
MAX_FRAME_BURST = 240
MAX_FRAME_JSON_DEPTH = 32


class FrameRateLimiter:
    def __init__(self, rate_per_second: float, burst: int, clock=time.monotonic) -> None:
        self.rate_per_second = rate_per_second
        self.burst = float(burst)
        self.tokens = float(burst)
        self.stamp = clock()
        self.clock = clock

    def allow(self) -> bool:
        stamp = self.clock()
        elapsed = max(0.0, stamp - self.stamp)
        self.tokens = min(self.burst, self.tokens + elapsed * self.rate_per_second)
        self.stamp = stamp
        if self.tokens < 1.0:
            return False
        self.tokens -= 1.0
        return True


class RoomAccessDeniedError(Exception):
    """The sender lost room membership before the write transaction committed."""


class FrameRejected(ValueError):
    def __init__(self, code):
        self.code = code


def delivery_denied_frame(raw):
    if not isinstance(raw, dict): raw = {}
    frame = {"type": "error", "code": "delivery_denied", "delivery_id": raw.get("delivery_id")}
    frame["delivery_id"] = _clean_delivery_id(frame["delivery_id"])
    attempt = raw.get("attempt")
    if type(attempt) is int and 0 < attempt <= 2147483647:
        frame["attempt"] = attempt
    return frame


async def _receive_frame(websocket):
    # Read raw ASGI data and enforce bytes before allocating a parsed JSON object.
    # Lightweight legacy test doubles may expose only receive_json().
    if not hasattr(websocket, "receive"):
        return await websocket.receive_json()
    frame = await websocket.receive()
    if frame["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(code=frame.get("code", 1000))
    body = frame.get("text")
    if body is None:
        body = frame.get("bytes") or b""
    try:
        size = len(body.encode("utf-8")) if isinstance(body, str) else len(body)
    except UnicodeEncodeError:
        raise FrameRejected("invalid_frame") from None
    if size <= MAX_FRAME_BYTES and (
            json_depth_exceeded(body, MAX_FRAME_JSON_DEPTH) or json_text_has_forbidden_escape(body)
            or json_text_has_nonfinite_number(body)):
        raise FrameRejected("invalid_frame")
    if size > MAX_FRAME_BYTES:
        raise FrameRejected("frame_too_large")
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise FrameRejected("invalid_frame") from None


def _frame_type_is_valid(msg_type) -> bool:
    # Only non-empty string frame types may enter dispatch: unhashable values
    # (list/dict) crash set-membership tests with TypeError and tear the
    # socket down; other non-strings were silently swallowed.
    return isinstance(msg_type, str) and bool(msg_type)


def _protocol_version_is_exactly_one(value: object) -> bool:
    return type(value) is int and value == 1


async def _load_live_actor_state(db, room_id: str, user_id: str, user_type: str, is_agent_channel: bool, claims):
    if is_agent_channel:
        user, role = await db.get(User, user_id, populate_existing=True), None
    else:
        row = (await db.execute(
            select(User, RoomPermission)
            .select_from(User)
            .join(RoomPermission, (RoomPermission.room_id == room_id) & (RoomPermission.user_id == User.id))
            .where(User.id == user_id)
            .execution_options(populate_existing=True)
        )).first()
        user, role = (row[0], row[1].role) if row is not None else (None, None)
    valid = bool(user and getattr(user, "is_active", True) and user.user_type == user_type
        and claims.get("sub") == user_id and claims.get("typ") == user_type)
    return valid, role


def _json_payload_fits_outbound_frame(payload: dict) -> bool:
    try:
        encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        return False
    return len(encoded) <= MAX_OUTBOUND_FRAME_BYTES


def _chat_message_fits_outbound_frame(content: str, sender_name: str, msg_type: str, parent_id: str | None) -> bool:
    probe = {
        "type": "message",
        "message": {
            "id": "0" * 36,
            "room_seq": 2**63 - 1,
            "room_id": "0" * 36,
            "sender_id": "0" * 36,
            "sender_type": "0" * 16,
            "sender_name": sender_name,
            "content": content,
            "msg_type": msg_type,
            "parent_id": parent_id if parent_id is not None else "0" * 36,
            "created_at": "0" * 32,
        },
    }
    return _json_payload_fits_outbound_frame(probe)


def _completed_task_update_fits_outbound_frame(content: str, msg_type: str, task: A2ATask) -> bool:
    probe_task = task.to_dict()
    probe_task.update({
        "context_id": "0" * 36,
        "status": "completed",
        "result": [{"type": msg_type, "content": content}],
        "approval_id": "0" * 36,
        "event_seq": 2**31 - 1,
        "created_at": "0" * 32,
        "completed_at": "0" * 32,
    })
    return _json_payload_fits_outbound_frame({"type": "task_update", "task": probe_task})


async def _reject_oversized_message(
    websocket,
    content: str,
    sender_name: str,
    msg_type: str,
    parent_id: str | None,
    completed_task: A2ATask | None = None,
) -> bool:
    fits = _chat_message_fits_outbound_frame(content, sender_name, msg_type, parent_id)
    if fits and completed_task is not None:
        fits = _completed_task_update_fits_outbound_frame(content, msg_type, completed_task)
    if fits:
        return False
    await connection_manager.send_checked(websocket, {"type": "error", "code": "frame_too_large"})
    return True


def _agent_slug(value: str) -> str:
    """Normalize an account/Agent name for the private channel convention."""
    return re.sub(r"\s+", "_", value.strip().casefold())


def _find_mentioned_agents(content: str, agent_names: set[str]) -> list[str]:
    """Case-insensitive @mention detection with boundary guard."""
    content_lower = content.lower()
    mentioned = []
    sorted_names = sorted(agent_names, key=len, reverse=True)
    for name in sorted_names:
        escaped = re.escape(name.lower())
        pattern = rf"@{escaped}(?:(?=[^a-zA-Z0-9_-])|$)"
        if re.search(pattern, content_lower):
            mentioned.append(name)
    return mentioned


async def _get_active_agent_names(room_id: str | None = None) -> set[str]:
    """Query active agent names from both AgentCardRecord and WebSocket connections."""
    active_names = connection_manager.get_online_agent_names(room_id)
    async with async_session() as db:
        if connection_manager.room_sync and room_id:
            from app.models.room_presence import RoomPresence
            names = (await db.execute(select(User.username).join(RoomPresence, RoomPresence.user_id == User.id)
                .join(RoomPermission, (RoomPermission.room_id == RoomPresence.room_id)
                      & (RoomPermission.user_id == User.id))
                .where(RoomPresence.room_id == room_id, RoomPresence.lease_until > func.current_timestamp(),
                       User.user_type == "agent", RoomPermission.role.in_(("viewer", "member", "owner"))))).scalars()
            active_names.update(names)
        result = await db.execute(
            select(AgentCardRecord.agent_name).where(
                AgentCardRecord.is_active == True,
                agent_card_account_is_live(),
            )
        )
        for row in result.fetchall():
            if row[0]:
                active_names.add(row[0])
    return active_names


async def _check_mentions_and_forward(
    source_room_id: str,
    message,
    content: str,
) -> None:
    """Detect @mentions and forward agent_task messages to agent channels."""
    if "@" not in content:
        return
    agent_names = await _get_active_agent_names(source_room_id)
    mentioned = _find_mentioned_agents(content, agent_names)
    if not mentioned:
        return

    for agent_name in mentioned:
        async with async_session() as db:
            target_slug = _agent_slug(agent_name)
            target_clean = agent_name.strip().lower()
            stmt = select(User).where(
                User.user_type == "agent",
                (
                    (func.lower(User.username) == target_clean)
                    | (func.lower(func.replace(User.username, " ", "_")) == target_slug)
                    | (User.id == agent_name)
                ),
            )
            agents = list((await db.execute(stmt)).scalars())
            matches = [agent for agent in agents if _agent_slug(agent.username) == target_slug]
            if len(matches) != 1:
                continue
            agent = matches[0]
            # Do not create a task for an invalid/revoked source or an encrypted room.
            provisional = A2ATask(target_agent=agent.username, room_id=source_room_id,
                                  source_message_id=message.id)
            try:
                await ds.validate_task(db, provisional, agent.id)
            except ds.DeliveryDenied:
                continue
            task, _ = await TaskService.create_task(db, query=content, target_agent=agent.username,
                source_agent=message.sender_id, room_id=source_room_id, source_message_id=message.id)
            delivery = await ds.create_delivery(db, task, agent.id)
            channel = "_agent_" + _agent_slug(agent.username)
            if await db.get(Room, channel) is None:
                db.add(Room(id=channel, name=f"Agent Channel {agent.username}", transport="hub", is_active=False))
                await db.flush()
            # Keep the historical hidden task marker, containing IDs only, in the same transaction.
            db.add(Message(room_id=channel, sender_id=message.sender_id, sender_type="system",
                msg_type="task", parent_id=message.id, content=json.dumps({
                    "task_id": task.id, "delivery_id": delivery.delivery_id,
                    "original_id": message.id, "origin_room": source_room_id})))
            frame = await ds.offer(db, delivery)
            await db.commit()
        if frame:
            await connection_manager.broadcast("_agent_" + _agent_slug(agent.username), frame)


async def persist_incoming_message(
    room_id: str,
    sender_id: str,
    sender_type: str,
    sender_name: str | None,
    content: str,
    msg_type: str,
    parent_id: str | None,
    client_message_id: str | None = None,
    enforce_membership: bool = False,
):

    async with async_session() as db:
        if enforce_membership and db.get_bind().dialect.name == "postgresql":
            room = (await db.execute(
                select(Room).where(Room.id == room_id).with_for_update()
            )).scalar_one_or_none()
        else:
            room = await db.get(Room, room_id)
        if room is None:
            # An unknown room materializes as an encrypted (XMTP) room so that
            # inbound plaintext still has nowhere safe to land.
            room = await chat_service.get_or_create_room(
                db, room_id, name=f"Room {room_id[:8]}"
            )
        if not room.is_active:
            raise RoomAccessDeniedError()
        if room.transport == "xmtp":
            return None
        if enforce_membership:
            permission = (await db.execute(select(RoomPermission).where(
                RoomPermission.room_id == room_id,
                RoomPermission.user_id == sender_id,
            ))).scalar_one_or_none()
            if permission is None or permission.role not in {"owner", "member"}:
                raise RoomAccessDeniedError()
        if parent_id is not None:
            parent = await db.get(Message, parent_id)
            if parent is None or parent.room_id != room_id:
                raise RoomAccessDeniedError()
        return await chat_service.save_message(
            db=db,
            room_id=room_id,
            sender_id=sender_id,
            sender_type=sender_type,
            sender_name=sender_name,
            content=content,
            msg_type=msg_type,
            parent_id=parent_id,
            client_message_id=client_message_id,
            room_lock_held=enforce_membership and db.get_bind().dialect.name == "postgresql",
        )


async def _load_cancel_actor_and_task(db, room_id: str, actor_user_id: str, task_id: str):
    ar = (await db.execute(select(User, RoomPermission).outerjoin(RoomPermission, and_(RoomPermission.room_id == room_id, RoomPermission.user_id == User.id)).where(User.id == actor_user_id).execution_options(populate_existing=True))).first()
    tr = (await db.execute(select(A2ATask, Message).outerjoin(Message, Message.id == A2ATask.source_message_id).where(A2ATask.id == str(task_id)).execution_options(populate_existing=True))).first()
    actor, permission = ar if ar else (None, None)
    task, source = tr if tr else (None, None)
    return actor, permission, task, source


async def cancel_task_for_authorized_room(room_id: str, actor_user_id: str, task_id: str) -> dict:
    """Cancel after re-reading room, actor, permission and task in the write tx."""
    if not all(isinstance(v, str) and v and "\0" not in v and not any(0xD800 <= ord(c) <= 0xDFFF for c in v) for v in (room_id, actor_user_id, task_id)):
        raise ds.DeliveryDenied()
    cancel_frames = []
    async with async_session() as db:
        if db.get_bind().dialect.name == "postgresql":
            room = (await db.execute(select(Room).where(Room.id == room_id)
                .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
        else:
            room = await db.get(Room, room_id, populate_existing=True)
        actor, permission, task, source = await _load_cancel_actor_and_task(db, room_id, actor_user_id, task_id)
        if source is not None and source.room_id != room_id:
            source = None
        if not (room and room.is_active
                and actor and getattr(actor, "is_active", True) and actor.user_type == "human"
                and permission
                and (permission.role == "owner" or (permission.role == "member" and source and source.sender_id == actor.id))
                and task and task.room_id == room_id):
            raise ds.DeliveryDenied()

        db_task, _, res_code = await TaskService.cancel_task(db, task.id)
        if db_task and db_task.status == "canceled":
            cancel_frames = await ds.cancel_deliveries(db, task.id)
        await db.commit()

    for channel, frame in cancel_frames:
        await connection_manager.broadcast(channel, frame)
    if not db_task:
        raise ds.DeliveryDenied()
    if res_code in ("already_completed", "already_failed", "already_canceled"):
        return {"id": task.id, "status": db_task.status, "info": "Already finalized"}

    await tm._broadcast_task_update(db_task)
    if db_task.room_id:
        await connection_manager.broadcast(
            db_task.room_id,
            {
                "type": "task_canceled",
                "task_id": task.id,
                "room_id": db_task.room_id,
                "agent_id": db_task.target_agent or "",
            },
        )
    return {"id": task.id, "status": "canceled"}


async def handle_chat(websocket: WebSocket, room_id: str, token: str = Query(default=""), ticket: str = Query(default=""), message_cursor: str = "0") -> None:
    """WebSocket endpoint for a chat room.

    Requires ?token=<access_token> query parameter for authentication.
    """
    # Direct unit tests invoke the ASGI function without FastAPI's Query resolution.
    if not isinstance(ticket, str):
        ticket = ""
    if not isinstance(token, str):
        token = ""
    if not isinstance(message_cursor, str):
        message_cursor = "0"
    # ── Authenticate before accepting connection ──
    auth_mode = "ticket" if ticket else "bearer"
    if ticket:
        payload = consume_ws_ticket(ticket)
        if payload is None:
            await websocket.close(code=4001, reason="Invalid or consumed WebSocket ticket")
            return
    else:
        try:
            payload = decode_access_token(token)
        except Exception:
            await websocket.close(code=4001, reason="Authentication required")
            return

    authenticated_user_id = payload.get("sub", "")
    token_user_type = payload.get("typ")
    session_id = payload.get("sid")
    settings = get_settings()
    is_agent_channel = room_id.startswith("_agent_")
    legacy_allowed = bool(
        token_user_type == "agent"
        or is_agent_channel
        or settings.auth_ws_allow_legacy_bearer
        or settings.environment in {"development", "test"}
    )
    if auth_mode == "bearer" and token_user_type == "human" and not legacy_allowed:
        await websocket.close(code=4001, reason="WebSocket ticket required")
        return

    credential_context = {
        "mode": auth_mode,
        "token": token,
        "claims": dict(payload),
        "user_id": authenticated_user_id,
        "user_type": token_user_type,
        "sid": session_id,
    }

    def live_claims(context, validate_revocation=True):
        if context["mode"] == "ticket":
            if ws_ticket_session_expired(context["claims"]):
                raise ValueError("session expired")
            sid = context.get("sid")
            if sid and is_session_revoked(str(sid)):
                raise ValueError("session revoked")
            if session_claims_revoked(context["claims"]):
                raise ValueError("session revoked")
            return context["claims"]
        claims = decode_access_token(context["token"], validate_session=False)
        if session_claims_revoked(claims):
            raise ValueError("session revoked")
        sid = claims.get("sid")
        if validate_revocation and sid and is_session_revoked(str(sid)):
            raise ValueError("session revoked")
        return claims

    # Resolve identity and authorization before accepting or announcing presence.
    user = None
    role = None
    async with async_session() as db:
        if is_agent_channel:
            requested_slug = _agent_slug(room_id[len("_agent_"):])
            if not requested_slug or "\0" in authenticated_user_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in authenticated_user_id):
                await websocket.close(code=4003, reason="User identity is not authorized")
                return
            stmt = select(User).where(
                (func.lower(User.username) == requested_slug)
                | (func.lower(func.replace(User.username, " ", "_")) == requested_slug)
                | (User.id == authenticated_user_id)
            )
            matches = (await db.execute(stmt)).scalars().all()
            user = next((candidate for candidate in matches if candidate.id == authenticated_user_id), None)
            if user is None or token_user_type != user.user_type or not getattr(user, "is_active", True):
                await websocket.close(code=4003, reason="User identity is not authorized")
                return
            matching_users = [candidate for candidate in matches
                              if _agent_slug(candidate.username) == requested_slug]
            if (user.user_type != "agent" or not requested_slug
                    or len(matching_users) != 1 or matching_users[0].id != user.id):
                await websocket.close(code=4003, reason="Agent channel access denied")
                return
            # Agent channels are addressed by exact ID; a same-named room must not hijack them.
            resolved = await db.get(Room, room_id)
            if resolved:
                room_id = resolved.id
        else:
            user = await db.get(User, authenticated_user_id)
            if user is None or token_user_type != user.user_type or not getattr(user, "is_active", True):
                await websocket.close(code=4003, reason="User identity is not authorized")
                return
            resolved = await chat_service.resolve_room(db, room_id)
            if resolved is None or not resolved.is_active:
                await websocket.close(code=4003, reason="Room not found")
                return
            room_id = resolved.id
            permission = await db.execute(
                select(RoomPermission).where(
                    RoomPermission.room_id == room_id,
                    RoomPermission.user_id == user.id,
                )
            )
            permission = permission.scalar_one_or_none()
            if permission is None or permission.role not in {"viewer", "member", "owner"}:
                await websocket.close(code=4003, reason="Room access denied")
                return
            role = permission.role

    authenticated_transport = resolved.transport if not is_agent_channel else "hub"
    credential_context["transport"] = authenticated_transport
    authenticated_user_type = user.user_type
    authenticated_sender_id = user.id
    authenticated_sender_name = user.username if user.user_type == "agent" else user.display_name

    async def authorize_batch(websockets):
        """Authorize one outbound fanout with a single account/permission snapshot."""
        contexts = {ws: connection_manager.credential_context(ws) for ws in websockets}
        result = {ws: False for ws in websockets}
        claims_by_ws = {}
        sids = []
        try:
            for ws, context in contexts.items():
                if context is None:
                    continue
                if context["transport"] != authenticated_transport:
                    continue
                try:
                    claims = live_claims(context, validate_revocation=False)
                except Exception:
                    continue
                if claims.get("sub") != context.get("user_id") or claims.get("typ") != context.get("user_type"):
                    continue
                sid = claims.get("sid")
                if claims.get("typ") == "human":
                    if not sid:
                        continue
                    sids.append(str(sid))
                claims_by_ws[ws] = claims
            revoked = revoked_session_ids(sids)
            claims_by_ws = {
                ws: claims for ws, claims in claims_by_ws.items()
                if not claims.get("sid") or str(claims.get("sid")) not in revoked
            }
            user_ids = list({str(claims["sub"]) for claims in claims_by_ws.values()})
            if not user_ids:
                return result
            async with async_session() as db:
                if is_agent_channel:
                    requested_slug = room_id[len("_agent_"):]
                    user_id_set = set(user_ids)
                    stmt = select(User).where(
                        (func.lower(User.username) == requested_slug)
                        | (func.lower(func.replace(User.username, " ", "_")) == requested_slug)
                        | (User.id.in_(user_ids))
                    ).execution_options(populate_existing=True)
                    identities = (await db.execute(stmt)).scalars().all()
                    actors = {actor.id: actor for actor in identities if actor.id in user_id_set}
                    active_ws = {}
                    for ws, claims in claims_by_ws.items():
                        actor = actors.get(str(claims["sub"]))
                        if (actor and getattr(actor, "is_active", True)
                                and actor.user_type == claims.get("typ")):
                            active_ws[ws] = actor
                    matching = [item for item in identities if _agent_slug(item.username) == requested_slug]
                    for ws, actor in active_ws.items():
                        result[ws] = bool(
                            actor.user_type == "agent"
                            and requested_slug
                            and len(matching) == 1
                            and matching[0].id == actor.id
                            and room_id == "_agent_" + requested_slug
                        )
                    return result
                permissions = (await db.execute(select(RoomPermission)
                    .add_columns(User, Room)
                    .select_from(User)
                    .join(Room, Room.id == room_id)
                    .outerjoin(RoomPermission, and_(RoomPermission.room_id == room_id, RoomPermission.user_id == User.id))
                    .where(User.id.in_(user_ids))
                    .execution_options(populate_existing=True)
                )).all()
                actors = {actor.id: actor for permission, actor, _room in permissions}
                room = permissions[0][2] if permissions else None
                if not (room and room.is_active and room.transport == authenticated_transport):
                    return result
                active_ws = {}
                for ws, claims in claims_by_ws.items():
                    actor = actors.get(str(claims["sub"]))
                    if (actor and getattr(actor, "is_active", True)
                            and actor.user_type == claims.get("typ")):
                        active_ws[ws] = actor
                roles = {p.user_id: p.role for p, _actor, _room in permissions if p is not None}
                for ws, actor in active_ws.items():
                    result[ws] = roles.get(actor.id) in {"viewer", "member", "owner"}
                return result
        except Exception:
            logger.exception("batch websocket authorization failed room=%s", room_id[:8])
            return result

    async def authorize_outbound():
        # Idle sockets must lose subscriptions too, even without another inbound frame.
        # The one-item call intentionally shares the same fail-closed batch path.
        try:
            return bool((await authorize_batch([websocket])).get(websocket))
        except Exception:
            return False

    # Cursor is scoped to this authorized room, never UUID/time or another room.
    try:
        if not is_canonical_integer_text(message_cursor):
            raise ValueError()
        initial_cursor = int(message_cursor)
        if initial_cursor < 0 or initial_cursor > 2**63 - 1:
            raise ValueError()
        if initial_cursor > 0 and not is_agent_channel:
            async with async_session() as db:
                cursor_room = await db.get(Room, room_id)
                if not cursor_room or initial_cursor > cursor_room.message_seq:
                    raise ValueError()
    except (ValueError, TypeError):
        await websocket.close(code=4003, reason="Invalid message cursor")
        return
    try:
        connection_id = str(uuid.uuid4())
        await connection_manager.connect(room_id, websocket)
        logger.info("ws connected room=%s user=%s", room_id[:8], authenticated_user_id[:8])
        connection_manager.set_authorization_check(websocket, authorize_outbound, credential_context)
        connection_manager.set_batch_authorization_check(room_id, authorize_batch)
        connection_manager.register(websocket, room_id, authenticated_user_id, connection_id)
        if connection_manager.room_sync and not is_agent_channel:
            connection_manager.room_sync.set_cursor(websocket, initial_cursor)
        else:
            await connection_manager.send_checked(websocket, {
                "type": "presence_snapshot", "participants": connection_manager.presence_snapshot(room_id)})
        await connection_manager.broadcast(room_id, {"type": "system", "content": "A participant joined the room."})

        frame_rate = FrameRateLimiter(MAX_FRAME_RATE_PER_SECOND, MAX_FRAME_BURST)

        while True:
            frame_error = None
            try:
                raw = await _receive_frame(websocket)
            except FrameRejected as error:
                raw = None
                frame_error = error
            if not frame_rate.allow():
                await websocket.close(code=4029, reason="frame rate limit exceeded")
                raise WebSocketDisconnect(code=4029)
            if frame_error is not None:
                await connection_manager.send_checked(websocket, {"type": "error", "code": frame_error.code})
                continue
            if not isinstance(raw, dict):
                await connection_manager.send_checked(websocket, {"type": "error", "code": "invalid_frame"})
                continue
            # Test doubles bypass _receive_frame's byte check; keep a parsed-size bound.
            if len(json.dumps(raw).encode("utf-8")) > MAX_FRAME_BYTES:
                await connection_manager.send_checked(websocket, {"type": "error", "code": "frame_too_large"})
                continue
            msg_type = raw.get("type", "")
            # Apply the same live JWT/account check to control, message and cancel frames.
            try:
                live_claims_now = live_claims(credential_context)
                async with async_session() as db:
                    valid_identity, role = await _load_live_actor_state(
                        db, room_id, authenticated_user_id, authenticated_user_type, is_agent_channel, live_claims_now
                    )
                if not valid_identity:
                    raise ValueError()
            except Exception:
                await websocket.close(code=4003, reason="Authentication no longer valid")
                raise WebSocketDisconnect(code=4003)
            if not _frame_type_is_valid(msg_type):
                await connection_manager.send_checked(websocket, {"type": "error", "code": "invalid_frame"})
                continue
            if msg_type == "messages_resume":
                if not is_agent_channel and connection_manager.room_sync is None:
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "resume_unavailable"})
                    continue
                cursor = raw.get("after_seq", 0)
                valid = type(cursor) is int and 0 <= cursor <= 2**63 - 1
                if valid and not is_agent_channel and connection_manager.room_sync and await authorize_outbound():
                    async with async_session() as db:
                        current_room = await db.get(Room, room_id)
                        valid = bool(current_room and cursor <= current_room.message_seq)
                    if valid:
                        connection_manager.room_sync.set_cursor(websocket, cursor)
                        continue
                await connection_manager.send_checked(websocket, {"type": "error", "code": "invalid_message_cursor"})
                continue
            if msg_type == "task_events":
                try:
                    after_seq, limit = raw.get("after_seq", 0), raw.get("limit", 100)
                    if (is_agent_channel or type(raw.get("v", 1)) is not int or raw.get("v", 1) != 1
                            or type(after_seq) is not int or not 0 <= after_seq <= 2**31 - 1
                            or type(limit) is not int or not 1 <= limit <= 100):
                        raise ds.DeliveryDenied()
                    async with async_session() as db:
                        requested_task_id = str(raw.get("task_id", ""))
                        access_row = (await db.execute(
                            select(Room, RoomPermission, A2ATask)
                            .select_from(Room)
                            .outerjoin(
                                RoomPermission,
                                (RoomPermission.room_id == Room.id)
                                & (RoomPermission.user_id == authenticated_user_id),
                            )
                            .outerjoin(A2ATask, A2ATask.id == requested_task_id)
                            .where(Room.id == room_id)
                            .execution_options(populate_existing=True)
                        )).first()
                        room, permission, task = access_row if access_row is not None else (None, None, None)
                        if not (task and task.room_id == room_id and room and room.is_active
                                and permission and permission.role in {"viewer", "member", "owner"}):
                            raise ds.DeliveryDenied()
                        events = await TaskService.get_task_events(db, task.id, after_seq, limit)
                        response = {"v": 1, "type": "task_events_result", "task_id": task.id,
                            "events": [{"event_seq": e.event_seq, "event_type": e.event_type,
                                        "payload": e.payload if room.transport != "xmtp" else None,
                                        "created_at": ds.aware(e.created_at).isoformat()}
                                       for e in events],
                            "next_seq": events[-1].event_seq if events else after_seq}
                    await connection_manager.send_checked(websocket, response)
                except (ds.DeliveryDenied, TypeError, ValueError):
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "delivery_denied"})
                continue
            if msg_type in {"task_ack", "task_lease", "task_progress", "task_cancel_ack", "task_resume"}:
                try:
                    if not is_agent_channel or not _protocol_version_is_exactly_one(raw.get("v", 1)):
                        raise ds.DeliveryDenied()
                    try:
                        current_claims = decode_access_token(token)
                    except Exception:
                        raise ds.DeliveryDenied() from None
                    if current_claims.get("sub") != authenticated_user_id or current_claims.get("typ") != "agent":
                        raise ds.DeliveryDenied()
                    async with async_session() as db:
                        current = await db.get(User, authenticated_user_id, populate_existing=True)
                        if not current or not getattr(current, "is_active", True) or current.user_type != "agent" or "_agent_" + _agent_slug(current.username) != room_id:
                            raise ds.DeliveryDenied()
                        if msg_type == "task_resume":
                            frames, cursor = await ds.resume(db, current.id, raw.get("cursor", ""))
                            response = {"v": 1, "type": "task_resume_result", "cursor": cursor, "cursor_mode": "snapshot", "rescan_from": ""}
                        else:
                            response = await ds.control(db, current.id, connection_id, raw)
                            frames = []
                        progress = response.pop("progress", None)
                        progress_room = raw.get("target_room")
                        await db.commit()
                    for frame in frames:
                        await connection_manager.send_checked(websocket, frame)
                    await connection_manager.send_checked(websocket, response)
                    if progress:
                        await connection_manager.broadcast(progress_room, {"v": 1, "type": "task_progress", **progress})
                except (ds.DeliveryDenied, TypeError, ValueError):
                    await connection_manager.send_checked(websocket, delivery_denied_frame(raw))
                continue
            if msg_type == "task_cancel":
                try:
                    if is_agent_channel:
                        raise ds.DeliveryDenied()
                    result = await cancel_task_for_authorized_room(
                        room_id, authenticated_user_id, str(raw.get("task_id", ""))
                    )
                    await connection_manager.send_checked(websocket, {"v": 1, "type": "task_cancel_result", **result})
                except ds.DeliveryDenied:
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "delivery_denied"})
                continue

            # ── Heartbeat ──
            if msg_type == "ping":
                await connection_manager.send_checked(websocket, {"type": "pong"})
                continue

            # ── Presence identity (must match authenticated user) ──
            if msg_type == "identify":
                participant = await connection_manager.identify(room_id, websocket, {
                    "sender_id": authenticated_sender_id,
                    "sender_type": authenticated_user_type,
                    "sender_name": authenticated_sender_name,
                })
                await connection_manager.broadcast(
                    room_id,
                    {"type": "user_online", "participant": participant},
                )
                await connection_manager.broadcast(
                    room_id,
                    {
                        "type": "presence_snapshot",
                        "participants": connection_manager.presence_snapshot(room_id),
                    },
                )
                continue

            # ── Typing indicator ──
            if msg_type == "typing":
                if role != "owner" and role != "member":
                    continue
                await connection_manager.broadcast(
                    room_id,
                    {"type": "typing", "sender_id": authenticated_user_id},
                )
                continue

            # ── Chat message ──
            if msg_type == "message":
                if role not in {"owner", "member"} and not is_agent_channel:
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "read_only", "message": "Viewer access is read-only"})
                    continue
                participant = await connection_manager.identify(room_id, websocket, {
                    "sender_id": authenticated_sender_id,
                    "sender_type": authenticated_user_type,
                    "sender_name": authenticated_sender_name,
                })
                raw_content = raw.get("content", "")
                if not isinstance(raw_content, str) or "\x00" in raw_content:
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "invalid_content"})
                    continue
                content = raw_content.strip()
                if not message_text_is_clean(content):
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "invalid_content"})
                    continue
                if not content:
                    await connection_manager.send_checked(websocket,
                        {"type": "error", "message": "content is required"}
                    )
                    continue

                requested_target = raw.get("target_room")
                task_id = raw.get("task_id")
                if is_agent_channel:
                    if not task_id or not requested_target:
                        await connection_manager.send_checked(websocket, {"type": "error", "code": "task_required", "message": "Agent channel replies require a task and target room"})
                        continue
                    target_room = str(requested_target)
                    async with async_session() as db:
                        row = (await db.execute(
                            select(A2ATask, Room, Message, RoomPermission).select_from(A2ATask)
                            .outerjoin(Room, Room.id == target_room)
                            .outerjoin(Message, Message.id == A2ATask.source_message_id)
                            .outerjoin(RoomPermission, (RoomPermission.room_id == Message.room_id) & (RoomPermission.user_id == Message.sender_id))
                            .where(A2ATask.id == str(task_id)).execution_options(populate_existing=True)
                        )).first()
                        task, target, source_message, source_permission = row if row else (None, None, None, None)
                        if task is not None and target is None:
                            target = await chat_service.resolve_room(db, target_room)
                        valid_task = bool(
                            task
                            and task.status in tm.ACTIVE_TASK_STATUSES
                            and task.room_id == target_room
                            and target is not None
                            and target.is_active
                            and task.target_agent
                            and _agent_slug(task.target_agent) == _agent_slug(user.username)
                            and source_message is not None
                            and source_message.room_id == task.room_id
                            and source_message.sender_type == "human"
                            and source_permission is not None
                            and source_permission.role in {"owner", "member"}
                        )
                    if not valid_task:
                        await connection_manager.send_checked(websocket, {"type": "error", "code": "task_not_authorized", "message": "Task or target room is not authorized"})
                        continue
                else:
                    if requested_target is not None and str(requested_target) != room_id:
                        await connection_manager.send_checked(websocket, {"type": "error", "code": "cross_room_denied", "message": "Messages are limited to the connected room"})
                        continue
                    if task_id:
                        await connection_manager.send_checked(websocket, {"type": "error", "code": "task_not_authorized", "message": "Task completion is only accepted from the matching agent channel"})
                        continue
                    target_room = room_id

                message_kind = "text"
                if is_agent_channel:
                    message_kind = raw.get("msg_type")
                    if message_kind not in {"report", "text"}:
                        message_kind = "report"
                    if await _reject_oversized_message(websocket, content, authenticated_sender_name, message_kind, "0" * 36, task):
                        continue
                    async with async_session() as db:
                        delivery = (await db.execute(select(AgentTaskDelivery).where(
                            AgentTaskDelivery.task_id == str(task_id)
                        ))).scalar_one_or_none()
                        try:
                            if "v" in raw and not _protocol_version_is_exactly_one(raw.get("v")):
                                raise ds.DeliveryDenied()
                            if delivery is not None:
                                message = await ds.finish(db, authenticated_user_id, connection_id, raw, content, message_kind)
                            else:
                                if "v" in raw:
                                    raise ds.DeliveryDenied()
                                message = await ds.finish_legacy(db, authenticated_user_id, str(task_id), target_room, content, message_kind)
                            completed_task = await db.get(A2ATask, str(task_id), populate_existing=True)
                            await db.commit()
                        except ds.DeliveryDenied:
                            await db.rollback()
                            await connection_manager.send_checked(websocket, delivery_denied_frame(raw))
                            continue
                        await connection_manager.broadcast(target_room, {"type": "message", "message": message.to_dict()})
                        await tm._broadcast_task_update(completed_task)
                        if delivery:
                            await connection_manager.send_checked(websocket, {"v": 1, "type": "task_result_ack", "delivery_id": delivery.delivery_id})
                        continue
                client_key = raw.get("client_message_id")
                if client_key is not None and (not isinstance(client_key, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", client_key)):
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "invalid_message_key"})
                    continue
                if await _reject_oversized_message(websocket, content, authenticated_sender_name, message_kind, raw.get("parent_id")):
                    continue
                parent_id = raw.get("parent_id")
                if parent_id is not None and (not isinstance(parent_id, str) or not 1 <= len(parent_id) <= 128):
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "invalid_parent_id"})
                    continue
                try:
                    message = await persist_incoming_message(
                        room_id=target_room,
                        sender_id=authenticated_sender_id,
                        sender_type=authenticated_user_type,
                        sender_name=authenticated_sender_name,
                        content=content,
                        msg_type=message_kind,
                        parent_id=parent_id,
                        **({"client_message_id": client_key} if client_key is not None else {}),
                        enforce_membership=not is_agent_channel,
                    )
                except RoomAccessDeniedError:
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "room_access_denied"})
                    continue
                except ValueError:
                    await connection_manager.send_checked(websocket, {"type": "error", "code": "message_key_conflict"})
                    continue
                if message is None:
                    await connection_manager.send_checked(websocket,
                        {"type": "error", "code": "body_not_on_hub", "message": "加密房间的正文不经过 Hub"}
                    )
                    continue

                await connection_manager.broadcast(
                    target_room,
                    {"type": "message", "message": message.to_dict()},
                )

                if client_key is not None:
                    await connection_manager.send_checked(websocket, {"type": "message_ack",
                        "client_message_id": client_key, "id": message.id, "room_seq": message.room_seq})
                if not room_id.startswith("_agent_") and not getattr(message, "replayed", False):
                    await _check_mentions_and_forward(
                        target_room, message, content
                    )

    except ConnectionLimitExceeded:
        connection_manager.disconnect(room_id, websocket)
        try:
            await websocket.close(code=4029, reason="connection limit exceeded")
        except Exception:
            pass
    except WebSocketDisconnect:
        participant = connection_manager.disconnect(room_id, websocket)
        logger.info("ws disconnected room=%s", room_id[:8])
        if participant:
            await connection_manager.broadcast(
                room_id,
                {"type": "user_offline", "participant": participant},
            )
        await connection_manager.broadcast(
            room_id,
            {
                "type": "presence_snapshot",
                "participants": connection_manager.presence_snapshot(room_id),
            },
        )
        await connection_manager.broadcast(
            room_id,
            {"type": "system", "content": "A participant left the room."},
        )
    except Exception:
        participant = connection_manager.disconnect(room_id, websocket)
        logger.error("ws error room=%s; details suppressed", room_id[:8])
        if participant:
            await connection_manager.broadcast(
                room_id,
                {"type": "user_offline", "participant": participant},
            )
        await connection_manager.broadcast(
            room_id,
            {
                "type": "presence_snapshot",
                "participants": connection_manager.presence_snapshot(room_id),
            },
        )
        await connection_manager.broadcast(
            room_id,
            {"type": "system", "content": "Connection error"},
        )
    finally:
        connection_manager.disconnect(room_id, websocket)
