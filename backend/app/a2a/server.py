"""A2A Protocol v1.0 server — official a2a-sdk integration.

Replaces the hand-written JSON-RPC implementation with the official SDK.
The RoomAgentExecutor bridges A2A protocol requests to our room/chat system.

Protocol routes:
  GET  /.well-known/agent-card.json   — Agent Card discovery
  POST /a2a/rpc                       — JSON-RPC unified endpoint
"""
from __future__ import annotations

import json
from typing import Literal

import pydantic
from fastapi import APIRouter, Depends, HTTPException, Request

from a2a.server.routes.agent_card_routes import create_agent_card_routes

from app.a2a.agent_card import build_hub_card
from app.a2a.dialogue_common import (
    DIALOGUES,
    DIALOGUE_METHODS,
    RUNNING_LOOPS,
    DialogueError,
    _now,
)
from app.a2a.dialogue_loop import _run_dialogue_loop, _send_to_agent, rpc_dialogues_run
from app.a2a.dialogue_rpc import (
    rpc_dialogues_create,
    rpc_dialogues_end,
    rpc_dialogues_send,
    rpc_dialogues_status,
)
from app.a2a import task_manager as tm
from app.a2a.discovery import AgentDiscovery
from app.a2a.task_service import TaskService
from app.a2a.room_executor import RoomAgentExecutor
from app.a2a.task_store import _STATUS_TO_TASK_STATE, _TASK_STATE_TO_STATUS, TaskServiceTaskStore
from app.config import get_settings
from app.chat import service as chat_service
from app.core.database import async_session
from app.core.json_boundary import json_depth_exceeded, json_text_has_forbidden_escape, json_text_has_nonfinite_number
from app.core.security import get_current_user
from app.models.user import User
from app.ws.connection_manager import connection_manager

settings = get_settings()
router = APIRouter(prefix="/a2a", tags=["a2a-dialogue"])
def _validate_rpc_method(v: str) -> str:
    if "\0" in v or any(0xD800 <= ord(c) <= 0xDFFF for c in v) or v != v.strip():
        raise ValueError("Invalid JSON-RPC method")
    if any(ord(c) < 32 or ord(c) == 127 or 0x80 <= ord(c) <= 0x9F or c.isspace() for c in v) or "\\" in v:
        raise ValueError("Invalid JSON-RPC method")
    return v


def _reject_bool_rpc_id(v):
    if isinstance(v, bool):
        raise ValueError("Invalid JSON-RPC id")
    if isinstance(v, float):
        raise ValueError("Invalid JSON-RPC id")
    if v is not None and not isinstance(v, (int, str)):
        raise ValueError("Invalid JSON-RPC id")
    if isinstance(v, int) and not (-(2**63) <= v <= 2**63 - 1):
        raise ValueError("Invalid JSON-RPC id")
    if isinstance(v, str) and (len(v) > 256 or "\0" in v or any(ord(c) < 32 or ord(c) == 127 or 0x80 <= ord(c) <= 0x9F or 0xD800 <= ord(c) <= 0xDFFF for c in v)):
        raise ValueError("Invalid JSON-RPC id")
    return v


class DialogueRequest(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    jsonrpc: Literal["2.0"] = "2.0"
    method: str = pydantic.Field(min_length=1, max_length=128)
    params: dict = {}
    id: str | int | None = None
    _m = pydantic.field_validator("method")(_validate_rpc_method)
    _i = pydantic.field_validator("id", mode="before")(_reject_bool_rpc_id)


DIALOGUE_RPC_MAX_BYTES = 65536
DIALOGUE_RPC_MAX_JSON_DEPTH = 32


@router.post("/dialogue-rpc")
async def handle_dialogue_jsonrpc(raw_request: Request, current_user: User = Depends(get_current_user)):
    chunks = bytearray()
    async for chunk in raw_request.stream():
        chunks.extend(chunk)
        if len(chunks) > DIALOGUE_RPC_MAX_BYTES:
            raise HTTPException(status_code=413, detail="Request too large")
    if json_text_has_nonfinite_number(bytes(chunks)):
        raise HTTPException(status_code=422, detail="JSON body contains a non-finite number")
    if json_depth_exceeded(bytes(chunks), DIALOGUE_RPC_MAX_JSON_DEPTH):
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    if json_text_has_forbidden_escape(bytes(chunks)):
        raise HTTPException(status_code=422, detail="JSON body contains invalid Unicode")
    try:
        payload = json.loads(bytes(chunks)) if chunks else {}
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise HTTPException(status_code=400, detail="Invalid JSON body") from None
    try:
        request = DialogueRequest.model_validate(payload)
    except pydantic.ValidationError:
        raise HTTPException(status_code=422, detail="Invalid JSON-RPC request") from None

    handler = DIALOGUE_METHODS.get(request.method)
    if not handler:
        raise HTTPException(status_code=404, detail="Method not found")
    try:
        import inspect
        sig = inspect.signature(handler)
        if "user" in sig.parameters:
            result = await handler(request.params, user=current_user)
        else:
            result = await handler(request.params)
        return {"jsonrpc": "2.0", "result": result, "id": request.id}
    except HTTPException:
        raise
    except DialogueError as exc:
        return {"jsonrpc": "2.0", "error": {"code": -32000, "message": str(exc)}, "id": request.id}
    except Exception:
        return {"jsonrpc": "2.0", "error": {"code": -32000, "message": "Dialogue unavailable"}, "id": request.id}


# ── Mount function ─────────────────────────────────

def mount_a2a(app) -> None:
    """Mount A2A v1.0 protocol routes on the FastAPI app."""
    hub_card = build_hub_card(settings.a2a_public_url)

    task_store = TaskServiceTaskStore()
    executor = RoomAgentExecutor()
    from app.a2a.http_protocol import SQLRequestHandler, protocol_routes
    handler = SQLRequestHandler(
        agent_executor=executor,
        task_store=task_store,
        agent_card=hub_card,
    )

    card_routes = create_agent_card_routes(hub_card)
    jsonrpc_routes = protocol_routes(handler)

    from a2a.server.routes.fastapi_routes import add_a2a_routes_to_fastapi
    add_a2a_routes_to_fastapi(
        app,
        agent_card_routes=card_routes,
        jsonrpc_routes=jsonrpc_routes,
    )


legacy_router = router
