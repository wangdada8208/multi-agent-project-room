"""Parlor — FastAPI application entrypoint.

A2A Protocol v1.0 via official a2a-sdk.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio
import json
import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.core.database import init_db, async_session
from app.core.retention import reconcile_orphan_files
from app.chat.delivery_sweeper import DeliverySweeper
from app.routines.runner import RoutineRunner
from app.routines.routes import router as routines_router
from app.chat.task_reconciler import TaskReconciler
from app.chat.room_synchronizer import RoomSynchronizer
from app.ws.connection_manager import connection_manager
from app.gateway.routes import router as gateway_router
from app.auth.routes import router as auth_router
from app.api.rooms import router as rooms_router
from app.chat.routes import router as chat_router
from app.a2a.server import legacy_router, mount_a2a
from app.a2a.routes import router as task_router
from app.approval.routes import router as approval_router
from app.agent.routes import router as agent_router
from app.knowledge.routes import router as knowledge_router
from app.repository.routes import router as repository_router
from app.files.routes import router as files_router
from app.api.search import router as search_router
from app.api.analytics import router as analytics_router
from app.api.permissions import router as permissions_router
from app.api.home_summary import router as home_summary_router
from app.api.room_bootstrap import router as room_bootstrap_router
from app.api.templates import router as templates_router
from app.api.agent_bindings import router as agent_bindings_router
from app.api.invites import router as invites_router
from app.activity.routes import router as activity_router
from app.activity.workstream_routes import router as workstream_router
from app.helper.routes import router as helper_router
from app.helper.work_state_routes import router as work_state_router
from app.remote_mcp.routes import router as remote_mcp_router
from app.permissions.service import PermissionDenied
from app.chat.ws_handler import handle_chat

from app.a2a.sse_sweeper import SSEQuotaSweeper
from app.core.observability import install_redacting_filter
from app.core.json_boundary import (
    MAX_HTTP_JSON_BODY_BYTES,
    json_depth_exceeded,
    json_text_has_forbidden_escape,
    json_text_has_nonfinite_number,
)

settings = get_settings()
logger = logging.getLogger(__name__)

# Ensure logging filters are installed immediately upon module import
install_redacting_filter()

async def _file_reconcile_loop() -> None:
    """Periodic orphan-file reconciliation (Wave 127B P0-3, wired).

    Failures are logged and swallowed: reconciliation must never block or
    break application startup. Each pass uses its own session; the grace
    window comes from settings (``file_orphan_grace_seconds``).
    """
    while True:
        try:
            async with async_session() as db:
                report = await reconcile_orphan_files(
                    db, grace_seconds=settings.file_orphan_grace_seconds
                )
            summary = report.to_dict()["counts"]
            if any(summary.values()):
                logger.info("file reconciliation completed: %s", summary)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("file reconciliation pass failed", exc_info=True)
        await asyncio.sleep(max(60, int(settings.file_reconcile_interval_seconds)))



async def _buffer_json_request_body(receive):
    """Buffer one bounded JSON body while preserving exact chunk replay order."""
    messages = []
    total_size = 0
    limit = MAX_HTTP_JSON_BODY_BYTES
    while True:
        message = await receive()
        messages.append(message)
        if message["type"] == "http.request":
            total_size += len(message.get("body", b""))
            if total_size > limit:
                return [], b"", True, False
        if message["type"] != "http.request" or not message.get("more_body"):
            break
    body = b"".join(message.get("body", b"") for message in messages)
    has_escaped_nul = b"\\u0000" in body
    return messages, body, total_size > limit, has_escaped_nul


class EmbeddedNulRejectionMiddleware:
    """Reject NUL text at the HTTP boundary before it reaches PostgreSQL parameters."""

    def __init__(self, app):
        self.app = app

    @staticmethod
    def _max_declared_content_length(headers) -> int | None:
        values = []
        for name, value in headers:
            if name.lower() == b"content-length":
                try:
                    parsed = int(value.decode("latin-1").strip())
                except (TypeError, ValueError, UnicodeDecodeError):
                    return None
                if parsed < 0:
                    return None
                values.append(parsed)
        return max(values) if values else None

    @staticmethod
    def _json_contains_nul(value) -> bool:
        stack = [value]
        while stack:
            item = stack.pop()
            if isinstance(item, str):
                if "\x00" in item:
                    return True
            elif isinstance(item, dict):
                stack.extend(item.keys())
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
        return False

    @staticmethod
    def _is_json_content_type(headers) -> bool:
        content_type = ""
        for name, value in headers:
            if name.lower() == b"content-type":
                content_type = value.decode("latin-1").split(";", 1)[0].strip().lower()
                break
        return content_type == "application/json" or content_type.endswith("+json")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        query_string = scope.get("query_string", b"")
        is_json = False
        transport_has_nul = (
            "\x00" in scope.get("path", "")
            or b"\x00" in query_string
            or b"%00" in query_string.lower()
        )
        rejected = transport_has_nul
        messages = []

        if not rejected and (is_json := self._is_json_content_type(scope.get("headers", []))):
            declared_length = self._max_declared_content_length(scope.get("headers", []))
            if declared_length is not None and declared_length > MAX_HTTP_JSON_BODY_BYTES:
                response = JSONResponse({"detail": "JSON body too large"}, status_code=413)
                await response(scope, receive, send)
                return
            messages, body, too_large, has_escaped_nul = await _buffer_json_request_body(receive)
            if too_large:
                response = JSONResponse({"detail": "JSON body too large"}, status_code=413)
                await response(scope, receive, send)
                return
            if messages and messages[-1]["type"] == "http.request":
                if body and has_escaped_nul:
                    try:
                        parsed = json.loads(body)
                    except (UnicodeDecodeError, ValueError, RecursionError):
                        parsed = None
                    if parsed is not None and self._json_contains_nul(parsed):
                        rejected = True
                if json_depth_exceeded(body):
                    response = JSONResponse({"detail": "Invalid JSON body"}, status_code=400)
                    await response(scope, receive, send)
                    return
                if not rejected and body and json_text_has_forbidden_escape(body):
                    response = JSONResponse({"detail": "JSON body contains invalid Unicode"}, status_code=422)
                    await response(scope, receive, send)
                    return

        if rejected:
            response = JSONResponse({"detail": "NUL characters are not accepted"}, status_code=422)
            await response(scope, receive, send)
            return

        if is_json and messages and body and json_text_has_nonfinite_number(body):
            response = JSONResponse({"detail": "JSON body contains a non-finite number"}, status_code=422)
            await response(scope, receive, send)
            return

        if messages:
            position = 0

            async def replay_receive():
                nonlocal position
                if position < len(messages):
                    message = messages[position]
                    position += 1
                    return message
                return await receive()

            await self.app(scope, replay_receive, send)
            return
        await self.app(scope, receive, send)


class SafeHTTPErrorBoundary:
    """Keep SQL parameters and private exception text out of server tracebacks."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        started = finished = False
        async def tracked_send(frame):
            nonlocal started, finished
            if frame['type'] == 'http.response.start':
                started = True
            elif frame['type'] == 'http.response.body' and not frame.get('more_body', False):
                finished = True
            await send(frame)
        try:
            await self.app(scope, receive, tracked_send)
        except Exception:
            logger.warning('HTTP request failed; exception details suppressed')
            if not started:
                await JSONResponse({'error': 'Internal server error'}, status_code=500)(scope, receive, send)
            elif not finished:
                await send({'type': 'http.response.body', 'body': b'', 'more_body': False})


_SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
)
_SECURITY_HEADER_NAMES = frozenset(name for name, _value in _SECURITY_HEADERS)


class SecurityHeadersMiddleware:
    """Set baseline browser protections on every HTTP response, including errors."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(frame):
            if frame['type'] == 'http.response.start':
                headers = [
                    (name, value)
                    for name, value in frame.get('headers', [])
                    if name.lower() not in _SECURITY_HEADER_NAMES
                ]
                headers.extend(_SECURITY_HEADERS)
                frame = {**frame, 'headers': headers}
            await send(frame)

        await self.app(scope, receive, send_with_security_headers)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifecycle: create tables on startup."""
    install_redacting_filter()
    await init_db()
    from app.api.templates import seed_system_templates
    async with async_session() as db:
        await seed_system_templates(db)
    # Lifespan runs in each worker, including servers that preload before fork.
    from app.a2a import http_protocol
    import uuid
    http_protocol.HUB_ID = str(uuid.uuid4())
    routine_runner = RoutineRunner(async_session, interval=30.0, pass_timeout=5.0)
    app.state.routine_runner = routine_runner
    routine_runner.start()
    quota_sweeper = SSEQuotaSweeper(async_session)
    app.state.sse_quota_sweeper = quota_sweeper
    quota_sweeper.start()
    sweeper = DeliverySweeper(async_session)
    app.state.delivery_sweeper = sweeper
    sweeper.start()
    room_sync = RoomSynchronizer(async_session, connection_manager)
    app.state.room_synchronizer = room_sync
    reconcile_task = asyncio.create_task(_file_reconcile_loop())
    app.state.file_reconcile_task = reconcile_task
    room_sync.start()
    reconciler = TaskReconciler(async_session, connection_manager, settings.database_url, room_sync=room_sync)
    app.state.task_reconciler = reconciler
    reconciler.start()
    try:
        yield
    finally:
        first_stop_error = None
        for stop in (reconciler.stop, room_sync.stop, sweeper.stop, quota_sweeper.stop):
            try: await stop()
            except Exception as exc:
                if first_stop_error is None: first_stop_error = exc
        try:
            reconcile_task.cancel(); await reconcile_task
        except asyncio.CancelledError: pass
        try: await routine_runner.stop()
        except Exception as exc:
            if first_stop_error is None: first_stop_error = exc
        if first_stop_error is not None:
            raise first_stop_error


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    lifespan=lifespan,
)

# ── Middleware ─────────────────────────────────────────
app.add_middleware(EmbeddedNulRejectionMiddleware)
app.add_middleware(SafeHTTPErrorBoundary)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityHeadersMiddleware)


# ── Global exception handler ───────────────────────────
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return validation locations without reflecting attacker-controlled input.

    FastAPI/Pydantic's default 422 payload includes the offending ``input``.
    On zero-plaintext endpoints an extra field can itself be the private body,
    so the error boundary must keep locations and machine-readable types while
    dropping every submitted value.
    """
    sanitized = []
    for error in exc.errors():
        item = dict(error)
        item.pop("input", None)
        item.pop("ctx", None)
        if item.get("type") == "union_tag_invalid":
            # Pydantic embeds the submitted discriminator in this message.
            # Keep the machine-readable type/location but never the raw value.
            item["msg"] = "Invalid discriminator value"
        if item.get("type") == "extra_forbidden":
            loc = item.get("loc")
            if isinstance(loc, (list, tuple)) and loc:
                item["loc"] = list(loc[:1])
        sanitized.append(item)
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(sanitized)})


@app.exception_handler(PermissionDenied)
async def permission_denied_handler(request: Request, exc: PermissionDenied) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error"},
    )


# ── Routes ────────────────────────────────────────────
app.include_router(gateway_router)    # GET /health
app.include_router(auth_router)       # /api/v1/auth
app.include_router(rooms_router)      # /api/v1/rooms
app.include_router(invites_router)    # /api/v1/rooms/{id}/invites & /api/v1/invites
app.include_router(chat_router)       # /api/v1/rooms/{id}/messages
app.include_router(task_router)       # /api/v1/tasks
app.include_router(approval_router)   # /api/v1/approvals
app.include_router(agent_bindings_router)
app.include_router(agent_router)      # /api/v1/agents
app.include_router(knowledge_router)  # /api/v1/rooms/{id}/docs
app.include_router(repository_router) # /api/v1/rooms/{id}/git
app.include_router(files_router)     # /api/v1/rooms/{id}/files
app.include_router(search_router)    # /api/v1/rooms/{id}/messages/search
app.include_router(analytics_router) # /api/v1/analytics
app.include_router(permissions_router)  # /api/v1/rooms/{id}/permissions
app.include_router(home_summary_router)  # /api/v1/home-summary
app.include_router(room_bootstrap_router)  # /api/v1/rooms/{id}/bootstrap
app.include_router(templates_router)   # /api/v1/templates
app.include_router(helper_router)      # /api/v1/helpers & /api/v1/rooms/{id}/seats
app.include_router(work_state_router)  # /api/v1/rooms/{id}/seat-work-states
app.include_router(activity_router)    # /api/v1/helpers/me/activity & /api/v1/rooms/{id}/activity
app.include_router(workstream_router)  # /api/v1/rooms/{id}/workstreams
app.include_router(remote_mcp_router)  # /api/v1/remote-mcp & /api/v1/mcp
app.include_router(routines_router)     # /api/v1/rooms/{id}/routines & /rules/from-correction

# A2A v1.0 — official SDK protocol routes (Agent Card + JSON-RPC)
mount_a2a(app)

# A2A legacy — dialogue system + agent discovery RPC
app.include_router(legacy_router)     # /a2a/rpc (dialogue methods)

# ── WebSocket ──────────────────────────────────────────
app.add_api_websocket_route("/ws/chat/{room_id}", handle_chat)
