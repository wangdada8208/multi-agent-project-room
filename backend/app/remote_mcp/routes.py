from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rate_limit import check_rate_limit
from app.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.core.timestamps import as_utc
from app.models.room import Room
from app.models.user import User
from app.permissions.service import ensure_room_role, get_room_access
from app.remote_mcp.auth import RemoteMcpAuthContext, authenticate_remote_mcp
from app.remote_mcp.models import RemoteMcpToken
from app.remote_mcp.protocol import (
    DEFAULT_PROTOCOL_VERSION,
    SERVER_NAME,
    SERVER_VERSION,
    JsonRpcProtocolError,
    accept_header_allows_json,
    content_type_is_json,
    error_payload,
    negotiate_protocol_version,
    parse_jsonrpc_request,
    protocol_header_supported,
    result_payload,
)
from app.remote_mcp.schemas import RemoteMcpTokenCreateRequest
from app.remote_mcp.tokens import (
    clean_client_name,
    expires_at_for_days,
    generate_token,
    record_usage,
    token_hash,
    token_preview,
)
from app.remote_mcp.tools import (
    ToolArgumentError,
    ToolScopeError,
    UnknownToolError,
    execute_tool,
    list_tools_for_scopes,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["remote-mcp"])


def _iso(value: datetime | None) -> str | None:
    normalized = as_utc(value)
    return normalized.isoformat() if normalized is not None else None


def _public_mcp_url(request: Request, room_id: str) -> str:
    settings = get_settings()
    base = (settings.a2a_public_url or "").strip().rstrip("/")
    if not base:
        base = str(request.base_url).rstrip("/")
    return f"{base}/api/v1/mcp/{room_id}"


def _token_payload(row: RemoteMcpToken, request: Request, *, secret: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": row.id,
        "room_id": row.room_id,
        "owner_user_id": row.owner_user_id,
        "name": row.name,
        "token_preview": row.token_preview,
        "mcp_url": _public_mcp_url(request, row.room_id),
        "scopes": list(row.scopes),
        "created_at": _iso(row.created_at),
        "expires_at": _iso(row.expires_at),
        "revoked_at": _iso(row.revoked_at),
        "last_used_at": _iso(row.last_used_at),
        "last_client_name": row.last_client_name,
    }
    if secret is not None:
        return {
            "id": row.id,
            "room_id": row.room_id,
            "name": row.name,
            "token": secret,
            "token_preview": row.token_preview,
            "mcp_url": payload["mcp_url"],
            "expires_at": payload["expires_at"],
            "scopes": payload["scopes"],
        }
    return payload


def _remote_mcp_enabled() -> None:
    if not get_settings().remote_mcp_enabled:
        raise HTTPException(status_code=404, detail="Remote MCP is disabled")


async def _room_for_management(db: AsyncSession, room_id: str, user: User):
    room, permission = await get_room_access(room_id, user, db)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    permission = ensure_room_role(room, permission, min_role="member")
    return room, permission


@router.post("/api/v1/remote-mcp/tokens")
async def create_remote_mcp_token(
    request: Request,
    payload: RemoteMcpTokenCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    _remote_mcp_enabled()
    await check_rate_limit(request, "remote-mcp-token-create", identifier=current_user.id)
    room, _permission = await _room_for_management(db, payload.room_id, current_user)
    settings = get_settings()
    max_days = min(settings.remote_mcp_token_max_ttl_days, 30)
    days = payload.expires_in_days if payload.expires_in_days is not None else settings.remote_mcp_token_default_ttl_days
    if days > max_days:
        raise HTTPException(status_code=422, detail="expires_in_days exceeds the configured maximum")

    secret = generate_token()
    row = RemoteMcpToken(
        owner_user_id=current_user.id,
        room_id=room.id,
        name=payload.name,
        token_hash=token_hash(secret, settings.auth_secret_key),
        token_preview=token_preview(secret),
        scopes=payload.scopes,
        expires_at=expires_at_for_days(days),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _token_payload(row, request, secret=secret)


@router.get("/api/v1/remote-mcp/tokens")
async def list_remote_mcp_tokens(
    request: Request,
    room_id: str = Query(min_length=1, max_length=64),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    _remote_mcp_enabled()
    await check_rate_limit(request, "remote-mcp-token-manage", identifier=current_user.id)
    room, permission = await _room_for_management(db, room_id, current_user)
    statement = select(RemoteMcpToken).where(RemoteMcpToken.room_id == room.id)
    if permission.role != "owner":
        statement = statement.where(RemoteMcpToken.owner_user_id == current_user.id)
    rows = list((await db.execute(
        statement.order_by(RemoteMcpToken.created_at.desc(), RemoteMcpToken.id)
    )).scalars())
    return [_token_payload(row, request) for row in rows]


@router.delete("/api/v1/remote-mcp/tokens/{token_id}")
async def revoke_remote_mcp_token(
    request: Request,
    token_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    _remote_mcp_enabled()
    await check_rate_limit(request, "remote-mcp-token-manage", identifier=current_user.id)
    row = await db.get(RemoteMcpToken, token_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Token not found")
    _room, permission = await _room_for_management(db, row.room_id, current_user)
    if permission.role != "owner" and row.owner_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Cannot revoke another member token")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        await db.commit()
    await db.refresh(row)
    return {"id": row.id, "revoked": True, "revoked_at": _iso(row.revoked_at)}


def _json_rpc_error(request_id: str | int | None, code: int, message: str, status_code: int = 200) -> JSONResponse:
    return JSONResponse(error_payload(request_id, code, message), status_code=status_code)


def _params_object(params: Any) -> dict[str, Any] | None:
    return params if isinstance(params, dict) else None


def _client_name_from_initialize(params: Any) -> str | None:
    if not isinstance(params, dict):
        return None
    client_info = params.get("clientInfo")
    if not isinstance(client_info, dict):
        return None
    return clean_client_name(client_info.get("name"))


async def _record_usage_commit(
    db: AsyncSession,
    context: RemoteMcpAuthContext,
    client_name: str | None,
) -> None:
    try:
        updated = await record_usage(
            db,
            context.token,
            client_name,
            get_settings().remote_mcp_usage_write_throttle_seconds,
        )
        if updated:
            await db.commit()
    except Exception:
        await db.rollback()
        logger.warning("remote MCP usage metadata write failed; exception details suppressed")


@router.post("/api/v1/mcp/{room_id}")
async def remote_mcp_post(
    room_id: str,
    request: Request,
    _current_agent: RemoteMcpAuthContext = Depends(authenticate_remote_mcp),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if not content_type_is_json(request.headers.get("content-type")):
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")
    if not accept_header_allows_json(request.headers.get("accept")):
        raise HTTPException(status_code=406, detail="Accept must allow application/json or text/event-stream")
    protocol_header = request.headers.get("mcp-protocol-version")
    if not protocol_header_supported(protocol_header):
        raise HTTPException(status_code=400, detail="Unsupported MCP protocol version")

    try:
        rpc = parse_jsonrpc_request(await request.body(), get_settings().remote_mcp_body_max_bytes)
    except JsonRpcProtocolError as exc:
        return _json_rpc_error(exc.request_id, exc.code, exc.message, exc.status_code)

    if rpc.method == "notifications/initialized":
        return Response(status_code=202)

    if rpc.method == "initialize":
        params = _params_object(rpc.params)
        if params is None:
            return _json_rpc_error(rpc.request_id, -32602, "Invalid initialize params")
        client_name = _client_name_from_initialize(params)
        await _record_usage_commit(db, _current_agent, client_name)
        return JSONResponse(result_payload(rpc.request_id, {
            "protocolVersion": negotiate_protocol_version(protocol_header, params),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }))

    if rpc.method == "ping":
        return JSONResponse(result_payload(rpc.request_id, {}))

    if rpc.method == "tools/list":
        return JSONResponse(result_payload(rpc.request_id, {
            "tools": list_tools_for_scopes(list(_current_agent.token.scopes)),
        }))

    if rpc.method == "tools/call":
        params = _params_object(rpc.params)
        if params is None:
            return _json_rpc_error(rpc.request_id, -32602, "Invalid tools/call params")
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not name or not isinstance(arguments, dict):
            return _json_rpc_error(rpc.request_id, -32602, "Invalid tools/call params")
        try:
            result = await execute_tool(db, _current_agent.token, _current_agent.room, name, arguments)
        except UnknownToolError:
            return _json_rpc_error(rpc.request_id, -32602, "Unknown tool")
        except ToolScopeError:
            return _json_rpc_error(rpc.request_id, -32003, "Insufficient token scope")
        except ToolArgumentError:
            return _json_rpc_error(rpc.request_id, -32602, "Invalid tool arguments")
        await _record_usage_commit(db, _current_agent, None)
        return JSONResponse(result_payload(rpc.request_id, result))

    return _json_rpc_error(rpc.request_id, -32601, "Method not found")


@router.get("/api/v1/mcp/{room_id}")
async def remote_mcp_get(
    room_id: str,
    _current_agent: RemoteMcpAuthContext = Depends(authenticate_remote_mcp),
) -> Response:
    raise HTTPException(status_code=405, detail="Method Not Allowed", headers={"Allow": "POST"})


@router.delete("/api/v1/mcp/{room_id}")
async def remote_mcp_delete(
    room_id: str,
    _current_agent: RemoteMcpAuthContext = Depends(authenticate_remote_mcp),
) -> Response:
    raise HTTPException(status_code=405, detail="Method Not Allowed", headers={"Allow": "POST"})
