from __future__ import annotations

import hmac
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rate_limit import check_rate_limit
from app.config import get_settings
from app.core.database import get_db
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.remote_mcp.models import RemoteMcpToken
from app.remote_mcp.tokens import token_hash, token_is_expired, valid_token_format

logger = logging.getLogger(__name__)
WWW_AUTHENTICATE_INVALID_TOKEN = 'Bearer realm="parlor", error="invalid_token"'
_QUERY_CREDENTIAL_NAMES = {"token", "access_token", "refresh_token", "api_key", "apikey", "authorization"}


@dataclass
class RemoteMcpAuthContext:
    token: RemoteMcpToken
    owner: User
    room: Room
    permission: RoomPermission


def _invalid_token() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Invalid remote MCP token",
        headers={"WWW-Authenticate": WWW_AUTHENTICATE_INVALID_TOKEN},
    )


def _method_not_allowed() -> HTTPException:
    return HTTPException(
        status_code=405,
        detail="Method Not Allowed",
        headers={"Allow": "POST"},
    )


def _reject_query_credentials(request: Request) -> None:
    names = {name.lower() for name in request.query_params.keys()}
    if names.intersection(_QUERY_CREDENTIAL_NAMES):
        raise _invalid_token()


def _extract_bearer_token(request: Request) -> str:
    _reject_query_credentials(request)
    value = request.headers.get("authorization")
    if value is None:
        raise _invalid_token()
    scheme, separator, credential = value.partition(" ")
    if not separator or scheme.lower() != "bearer" or not credential or any(ch.isspace() for ch in credential):
        raise _invalid_token()
    return credential


def _validate_origin(request: Request) -> None:
    origin = (request.headers.get("origin") or "").strip()
    if not origin:
        return
    invalid = len(origin) > 200 or any(ch.isspace() for ch in origin) or origin.lower() == "null"
    parsed = None
    if not invalid:
        try:
            parsed = urlsplit(origin)
            port = parsed.port
            invalid = (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or port is not None and not (1 <= port <= 65535)
                or parsed.path not in {"", "/"}
                or bool(parsed.query)
                or bool(parsed.fragment)
            )
        except ValueError:
            invalid = True
    if invalid or parsed is None:
        raise HTTPException(status_code=403, detail="Invalid Origin")
    logger.debug("remote MCP origin accepted scheme=%s host=%s", parsed.scheme, parsed.hostname)


async def authenticate_remote_mcp(
    request: Request,
    room_id: str,
    db: AsyncSession = Depends(get_db),
) -> RemoteMcpAuthContext:
    """Authenticate the room-scoped bearer credential on every MCP request.

    Revocation is deliberately database-backed rather than cache-backed: a
    revoked row must fail on the next request without waiting for a cache TTL.
    """
    if request.method != "POST":
        raise _method_not_allowed()
    settings = get_settings()
    if not settings.remote_mcp_enabled:
        raise HTTPException(status_code=404, detail="Remote MCP is disabled")
    _validate_origin(request)

    presented = _extract_bearer_token(request)
    digest = token_hash(presented, settings.auth_secret_key)
    reservation = await check_rate_limit(request, "remote-mcp-auth", identifier=digest[:16])
    if not valid_token_format(presented):
        raise _invalid_token()

    result = await db.execute(select(RemoteMcpToken).where(RemoteMcpToken.token_hash == digest))
    token_row = result.scalars().first()
    if token_row is None or not hmac.compare_digest(token_row.token_hash, digest):
        raise _invalid_token()
    if token_row.revoked_at is not None or token_is_expired(token_row, datetime.now(timezone.utc)):
        raise _invalid_token()
    if token_row.room_id != room_id:
        raise HTTPException(status_code=403, detail="Token is not valid for this room")

    owner = await db.get(User, token_row.owner_user_id)
    if owner is None or not getattr(owner, "is_active", True):
        raise _invalid_token()
    room = await db.get(Room, room_id)
    if room is None or not room.is_active:
        raise HTTPException(status_code=404, detail="Room not found")
    permission = (
        await db.execute(
            select(RoomPermission).where(
                RoomPermission.room_id == room_id,
                RoomPermission.user_id == owner.id,
            )
        )
    ).scalars().first()
    if permission is None or permission.role not in {"viewer", "member", "owner"}:
        raise HTTPException(status_code=403, detail="No access to this room")

    if reservation is not None:
        await reservation.release()
    return RemoteMcpAuthContext(token=token_row, owner=owner, room=room, permission=permission)
