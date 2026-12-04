"""A2A Protocol v1.0 server — official a2a-sdk integration.

Protocol routes:
  GET  /.well-known/agent-card.json   — Agent Card discovery
  POST /a2a/rpc                       — JSON-RPC unified endpoint
"""
from __future__ import annotations

import pydantic
from fastapi import APIRouter, Depends, HTTPException

from a2a.server.routes.agent_card_routes import create_agent_card_routes

from app.a2a.agent_card import build_hub_card
from app.a2a.dialogue_common import (
    DIALOGUES,
    DIALOGUE_METHODS,
    RUNNING_LOOPS,
    DialogueError,
    _dialogue_peer,
    _normalize_participants,
    _now,
    _require_dialogue_room_role,
    _save_room_message,
    _schedule_dialogue_cleanup,
    _serialize_dialogue,
    logger,
    rpc_method,
)
from app.a2a.dialogue_loop import _run_dialogue_loop, _send_to_agent, rpc_dialogues_run
from app.a2a.dialogue_rpc import (
    rpc_agent_list,
    rpc_agent_register,
    rpc_dialogues_create,
    rpc_dialogues_end,
    rpc_dialogues_send,
    rpc_dialogues_start,
    rpc_dialogues_status,
)
from app.a2a.discovery import AgentDiscovery
from app.a2a.room_executor import RoomAgentExecutor
from app.a2a.task_store import _STATUS_TO_TASK_STATE, _TASK_STATE_TO_STATUS, TaskServiceTaskStore
from app.config import get_settings
from app.core.database import async_session
from app.core.security import get_current_user
from app.models.user import User

settings = get_settings()
router = APIRouter(prefix="/a2a", tags=["a2a-dialogue"])


class DialogueRequest(pydantic.BaseModel):
    jsonrpc: str = "2.0"
    method: str
    params: dict = {}
    id: str | int | None = None


@router.post("/dialogue-rpc")
async def handle_dialogue_jsonrpc(request: DialogueRequest, current_user: User = Depends(get_current_user)):
    """Dialogue-specific and agent-discovery JSON-RPC methods."""
    handler = DIALOGUE_METHODS.get(request.method)
    if not handler:
        raise HTTPException(status_code=404, detail=f"Method not found: {request.method}")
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
