from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a.models import A2ATask
from app.a2a.task_service import TaskService, VALID_STATUSES
from app.approval import service as approval_service
from app.approval.models import Approval
from app.approval.service import ApprovalDecisionConflict
from app.chat import service as chat_service
from app.chat.models import Message
from app.core.timestamps import as_utc
from app.helper.models import AgentSeat, HelperDevice
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.permissions.service import PermissionDenied, ensure_room_role
from app.remote_mcp.models import RemoteMcpToken
from app.remote_mcp.tokens import REMOTE_MCP_SCOPES
from app.ws.connection_manager import connection_manager

logger = logging.getLogger(__name__)
_HELPER_HEARTBEAT_WINDOW = timedelta(seconds=120)
_CLIENT_MESSAGE_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")


class ToolArgumentError(ValueError):
    pass


class UnknownToolError(ValueError):
    pass


class ToolScopeError(ValueError):
    def __init__(self, scope: str) -> None:
        super().__init__(scope)
        self.scope = scope


class ToolExecutionError(ValueError):
    def __init__(self, code: str, message: str, **structured: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.structured = structured


@dataclass(frozen=True)
class RemoteMcpTool:
    name: str
    scope: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[AsyncSession, RemoteMcpToken, Room, dict[str, Any]], Awaitable[dict[str, Any]]]
    requires_plaintext_hub: bool


def _json_text(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def success_result(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": _json_text(data)}],
        "structuredContent": data,
        "isError": False,
    }


def error_result(code: str, message: str, **structured: Any) -> dict[str, Any]:
    content = {"code": code, **structured}
    return {
        "content": [{"type": "text", "text": message}],
        "isError": True,
        "structuredContent": content,
    }


def e2ee_required_result(room: Room) -> dict[str, Any]:
    return error_result(
        "E2EE_LOCAL_BRIDGE_REQUIRED",
        "This room is end-to-end encrypted. Use the local Parlor helper bridge; the cloud MCP endpoint cannot read or send room plaintext.",
        room_transport=room.transport,
        safe_next_step="install_or_pair_local_helper",
    )


def _arguments(arguments: dict[str, Any] | None) -> dict[str, Any]:
    if arguments is None:
        return {}
    if not isinstance(arguments, dict):
        raise ToolArgumentError("tool arguments must be an object")
    return arguments


def _reject_unknown(arguments: dict[str, Any], allowed: set[str]) -> None:
    if set(arguments) - allowed:
        raise ToolArgumentError("tool arguments contain an unsupported field")


def _limit(arguments: dict[str, Any], default: int = 50) -> int:
    value = arguments.get("limit", default)
    if type(value) is not int or not 1 <= value <= 100:
        raise ToolArgumentError("limit must be an integer from 1 to 100")
    return value


def _optional_string(arguments: dict[str, Any], key: str, max_length: int) -> str | None:
    value = arguments.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > max_length or "\x00" in value:
        raise ToolArgumentError(f"{key} is invalid")
    return value.strip()


def _required_string(arguments: dict[str, Any], key: str, max_length: int) -> str:
    value = _optional_string(arguments, key, max_length)
    if value is None:
        raise ToolArgumentError(f"{key} is required")
    return value


def _optional_nonnegative_int(arguments: dict[str, Any], key: str) -> int | None:
    value = arguments.get(key)
    if value is None:
        return None
    if type(value) is not int or value < 0 or value > 2**63 - 1:
        raise ToolArgumentError(f"{key} is invalid")
    return value


async def _permission(db: AsyncSession, token: RemoteMcpToken, room: Room) -> RoomPermission | None:
    return (
        await db.execute(
            select(RoomPermission).where(
                RoomPermission.room_id == room.id,
                RoomPermission.user_id == token.owner_user_id,
            )
        )
    ).scalars().first()


async def _ensure_role(db: AsyncSession, token: RemoteMcpToken, room: Room, min_role: str) -> RoomPermission:
    permission = await _permission(db, token, room)
    try:
        return ensure_room_role(room, permission, min_role=min_role)
    except PermissionDenied:
        raise ToolExecutionError(
            "FORBIDDEN",
            "The token owner does not have the required room role.",
            required_role=min_role,
        ) from None


async def parlor_room_status(db: AsyncSession, token: RemoteMcpToken, room: Room, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _arguments(arguments)
    _reject_unknown(args, set())
    permission = await _ensure_role(db, token, room, "viewer")
    member_count = await db.scalar(select(func.count()).select_from(RoomPermission).where(RoomPermission.room_id == room.id))
    seat_count = await db.scalar(
        select(func.count()).select_from(AgentSeat).where(
            AgentSeat.room_id == room.id,
            AgentSeat.removed_at.is_(None),
        )
    )
    task_count = 0
    if room.transport == "hub":
        task_count = await db.scalar(select(func.count()).select_from(A2ATask).where(A2ATask.room_id == room.id))
    heartbeat_cutoff = datetime.now(timezone.utc) - _HELPER_HEARTBEAT_WINDOW
    recent_helpers = await db.scalar(
        select(func.count()).select_from(AgentSeat).join(
            HelperDevice, AgentSeat.helper_id == HelperDevice.id
        ).where(
            AgentSeat.room_id == room.id,
            AgentSeat.removed_at.is_(None),
            HelperDevice.revoked_at.is_(None),
            HelperDevice.last_seen_at >= heartbeat_cutoff,
        )
    )
    result = {
        "room_id": room.id,
        "room_name": room.name,
        "transport": room.transport,
        "caller_role": permission.role,
        "member_count": int(member_count or 0),
        "seat_count": int(seat_count or 0),
        "local_helper_seen_recently": bool(recent_helpers),
        "token_scopes": list(token.scopes),
        "server_time": datetime.now(timezone.utc).isoformat(),
    }
    if room.transport == "hub":
        result["task_count"] = int(task_count or 0)
    return result


async def parlor_messages_list(db: AsyncSession, token: RemoteMcpToken, room: Room, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _arguments(arguments)
    _reject_unknown(args, {"limit", "after_seq"})
    await _ensure_role(db, token, room, "viewer")
    limit = _limit(args)
    after_seq = _optional_nonnegative_int(args, "after_seq")
    if after_seq is None:
        messages = await chat_service.list_messages(db, room.id, page=1, limit=limit)
    else:
        rows = list((await db.execute(
            select(Message).where(
                Message.room_id == room.id,
                Message.room_seq > after_seq,
                Message.created_at >= chat_service.retention_cutoff(),
            ).order_by(Message.room_seq).limit(limit)
        )).scalars())
        messages = rows
    return {"messages": [message.to_dict() for message in messages]}


async def parlor_message_send(db: AsyncSession, token: RemoteMcpToken, room: Room, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _arguments(arguments)
    _reject_unknown(args, {"content", "client_message_id"})
    await _ensure_role(db, token, room, "member")
    content = _required_string(args, "content", 20_000)
    client_message_id = _optional_string(args, "client_message_id", 128)
    if client_message_id is not None and not _CLIENT_MESSAGE_ID.fullmatch(client_message_id):
        raise ToolArgumentError("client_message_id is invalid")
    try:
        message = await chat_service.save_message(
            db,
            room_id=room.id,
            sender_id=token.owner_user_id,
            sender_type="human",
            content=content,
            msg_type="text",
            client_message_id=client_message_id,
        )
    except ValueError:
        raise ToolExecutionError("MESSAGE_REJECTED", "The message could not be accepted.") from None
    payload = message.to_dict()
    await connection_manager.broadcast(room.id, {"type": "message", "message": payload})
    return {"message": payload}


async def parlor_tasks_list(db: AsyncSession, token: RemoteMcpToken, room: Room, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _arguments(arguments)
    _reject_unknown(args, {"limit", "status"})
    await _ensure_role(db, token, room, "viewer")
    limit = _limit(args)
    status = _optional_string(args, "status", 32)
    if status is not None and status not in VALID_STATUSES:
        raise ToolArgumentError("status is invalid")
    tasks = await TaskService.list_room_tasks(db, room.id, page=1, limit=limit, status=status)
    return {"tasks": [task.to_dict() for task in tasks]}


async def parlor_task_create(db: AsyncSession, token: RemoteMcpToken, room: Room, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _arguments(arguments)
    _reject_unknown(args, {"query", "target_agent", "context_id"})
    await _ensure_role(db, token, room, "member")
    query = _required_string(args, "query", 4000)
    target_agent = _optional_string(args, "target_agent", 64)
    context_id = _optional_string(args, "context_id", 64)
    task, _event = await TaskService.create_task(
        db,
        query=query,
        target_agent=target_agent,
        source_agent="remote-mcp",
        room_id=room.id,
        context_id=context_id,
        initial_status="submitted",
    )
    await db.commit()
    await db.refresh(task)
    return {"task": task.to_dict()}


async def parlor_approvals_list(db: AsyncSession, token: RemoteMcpToken, room: Room, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _arguments(arguments)
    _reject_unknown(args, {"limit", "status"})
    await _ensure_role(db, token, room, "viewer")
    limit = _limit(args)
    status = _optional_string(args, "status", 16)
    if status is not None and status not in {"pending", "approved", "rejected"}:
        raise ToolArgumentError("status is invalid")
    approvals = await approval_service.list_approvals(db, room.id, status=status, page=1, limit=limit)
    return {"approvals": [approval.to_dict() for approval in approvals]}


async def parlor_approval_decide(db: AsyncSession, token: RemoteMcpToken, room: Room, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _arguments(arguments)
    _reject_unknown(args, {"approval_id", "decision"})
    permission = await _ensure_role(db, token, room, "member")
    approval_id = _required_string(args, "approval_id", 64)
    decision = _required_string(args, "decision", 16)
    if decision not in {"approved", "rejected"}:
        raise ToolArgumentError("decision is invalid")
    approval = await db.get(Approval, approval_id)
    if approval is None or approval.room_id != room.id:
        raise ToolExecutionError("NOT_FOUND", "The approval was not found in this room.")
    try:
        result = await approval_service.decide_approval(
            db=db,
            approval=approval,
            decider_id=token.owner_user_id,
            decision=decision,
            decider_permission=permission,
        )
    except ApprovalDecisionConflict:
        raise ToolExecutionError("APPROVAL_CONFLICT", "The approval already has a conflicting terminal decision.") from None
    except ValueError:
        raise ToolExecutionError("APPROVAL_REJECTED", "The approval decision could not be accepted.") from None
    if result is None:
        raise ToolExecutionError("NOT_FOUND", "The approval was not found in this room.")
    return {"approval": result.to_dict()}


async def parlor_bridge_instructions(db: AsyncSession, token: RemoteMcpToken, room: Room, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _arguments(arguments)
    _reject_unknown(args, set())
    await _ensure_role(db, token, room, "viewer")
    return {
        "summary": "Use the local Parlor helper bridge for end-to-end encrypted rooms.",
        "steps": [
            "Install the Parlor local helper on the computer that may access this room.",
            "Pair the helper with the room owner account.",
            "Enable the room seat and let the local helper bridge encrypted room traffic.",
            "Use this cloud remote MCP endpoint only for metadata or for plaintext Hub rooms.",
        ],
        "room_id": room.id,
        "room_transport": room.transport,
        "safe_next_step": "install_or_pair_local_helper",
    }


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


_LIMIT_SCHEMA = {"type": "integer", "minimum": 1, "maximum": 100, "default": 50}

TOOL_REGISTRY: dict[str, RemoteMcpTool] = {tool.name: tool for tool in (
    RemoteMcpTool(
        "parlor_room_status",
        "read",
        "Return safe room metadata without reading encrypted content.",
        _schema({}),
        parlor_room_status,
        False,
    ),
    RemoteMcpTool(
        "parlor_messages_list",
        "read",
        "List plaintext Hub room messages visible to the token owner.",
        _schema({"limit": _LIMIT_SCHEMA, "after_seq": {"type": "integer", "minimum": 0}}),
        parlor_messages_list,
        True,
    ),
    RemoteMcpTool(
        "parlor_message_send",
        "write",
        "Send a plaintext Hub room message as the token owner.",
        _schema({
            "content": {"type": "string", "minLength": 1, "maxLength": 20000},
            "client_message_id": {"type": "string", "maxLength": 128},
        }, ["content"]),
        parlor_message_send,
        True,
    ),
    RemoteMcpTool(
        "parlor_tasks_list",
        "tasks",
        "List plaintext Hub room tasks visible to the token owner.",
        _schema({"limit": _LIMIT_SCHEMA, "status": {"type": "string", "enum": list(VALID_STATUSES)}}),
        parlor_tasks_list,
        True,
    ),
    RemoteMcpTool(
        "parlor_task_create",
        "tasks",
        "Create a plaintext Hub room task.",
        _schema({
            "query": {"type": "string", "minLength": 1, "maxLength": 4000},
            "target_agent": {"type": "string", "maxLength": 64},
            "context_id": {"type": "string", "maxLength": 64},
        }, ["query"]),
        parlor_task_create,
        True,
    ),
    RemoteMcpTool(
        "parlor_approvals_list",
        "approvals",
        "List plaintext Hub room approvals visible to the token owner.",
        _schema({"limit": _LIMIT_SCHEMA, "status": {"type": "string", "enum": ["pending", "approved", "rejected"]}}),
        parlor_approvals_list,
        True,
    ),
    RemoteMcpTool(
        "parlor_approval_decide",
        "approvals",
        "Approve or reject a plaintext Hub room approval as the token owner.",
        _schema({
            "approval_id": {"type": "string", "minLength": 1, "maxLength": 64},
            "decision": {"type": "string", "enum": ["approved", "rejected"]},
        }, ["approval_id", "decision"]),
        parlor_approval_decide,
        True,
    ),
    RemoteMcpTool(
        "parlor_bridge_instructions",
        "read",
        "Return setup instructions for the local encrypted-room helper bridge.",
        _schema({}),
        parlor_bridge_instructions,
        False,
    ),
)}


def list_tools_for_scopes(scopes: list[str]) -> list[dict[str, Any]]:
    granted = set(scopes)
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "inputSchema": tool.input_schema,
        }
        for tool in TOOL_REGISTRY.values()
        if tool.scope in granted
    ]


async def execute_tool(
    db: AsyncSession,
    token: RemoteMcpToken,
    room: Room,
    name: str,
    arguments: dict[str, Any] | None,
) -> dict[str, Any]:
    tool = TOOL_REGISTRY.get(name)
    if tool is None:
        raise UnknownToolError(name)
    token_scopes = set(token.scopes or [])
    if tool.scope not in token_scopes or tool.scope not in REMOTE_MCP_SCOPES:
        raise ToolScopeError(tool.scope)
    if room.transport != "hub" and tool.requires_plaintext_hub:
        return e2ee_required_result(room)
    try:
        data = await tool.handler(db, token, room, arguments or {})
        return success_result(data)
    except ToolExecutionError as exc:
        return error_result(exc.code, exc.message, **exc.structured)
    except ToolArgumentError:
        raise
    except Exception:
        logger.warning("remote MCP tool execution failed; exception details suppressed")
        try:
            await db.rollback()
        except Exception:
            pass
        return error_result("INTERNAL_ERROR", "The tool is temporarily unavailable.")
