"""SQL TaskStore adapter for the official A2A SDK."""
from __future__ import annotations

import base64
import binascii
import json
from typing import Optional

from a2a.server.context import ServerCallContext
from a2a.server.tasks.task_store import TaskStore
from a2a.types import Task, TaskState
from a2a.types.a2a_pb2 import ListTasksRequest, ListTasksResponse
from sqlalchemy.exc import IntegrityError

from app.a2a.dialogue_common import _server_module, _session
from app.a2a.models import A2ATask
from app.core.text import metadata_text_is_clean

_STATUS_TO_TASK_STATE = {
    "submitted": TaskState.TASK_STATE_SUBMITTED,
    "queued": TaskState.TASK_STATE_SUBMITTED,
    "working": TaskState.TASK_STATE_WORKING,
    "completed": TaskState.TASK_STATE_COMPLETED,
    "failed": TaskState.TASK_STATE_FAILED,
    "canceled": TaskState.TASK_STATE_CANCELED,
    "input_required": TaskState.TASK_STATE_INPUT_REQUIRED,
}

_TASK_STATE_TO_STATUS = {
    TaskState.TASK_STATE_SUBMITTED: "submitted",
    TaskState.TASK_STATE_WORKING: "working",
    TaskState.TASK_STATE_COMPLETED: "completed",
    TaskState.TASK_STATE_FAILED: "failed",
    TaskState.TASK_STATE_CANCELED: "canceled",
    TaskState.TASK_STATE_INPUT_REQUIRED: "input_required",
}

# Internal statuses a list page token may legitimately carry back.
_VALID_TOKEN_STATUSES = frozenset(_TASK_STATE_TO_STATUS.values()) | {"queued"}


def _clean_context_filter(value: str | None) -> str | None:
    if value is not None and (not isinstance(value, str) or len(value) > 256 or not metadata_text_is_clean(value)):
        return None
    return value


def _decode_page_token(raw_token: str) -> tuple[int, str | None, str | None]:
    """Decode an opaque list cursor, resetting forged shapes to page one."""
    page, token_context, token_status = 1, None, None
    if isinstance(raw_token, str) and raw_token and len(raw_token) <= 2048:
        try:
            decoded = json.loads(
                base64.urlsafe_b64decode(raw_token.encode()).decode()
            )
            # The token is client-supplied JSON: only a dict with a real
            # int page and str/None filters is honored. Forged shapes
            # (float/str pages, int context/status, huge pages) reset to
            # page 1 instead of reaching SQL with wrong-typed binds.
            if not isinstance(decoded, dict):
                raise ValueError
            raw_page = decoded["page"]
            if type(raw_page) is not int or not 1 <= raw_page <= 1_000_000:
                raise ValueError
            page = raw_page
            token_context = decoded.get("context_id")
            token_status = decoded.get("status")
            if token_context is not None and type(token_context) is not str:
                raise ValueError
            if token_context is not None and (len(token_context) > 256 or not metadata_text_is_clean(token_context)):
                raise ValueError
            if token_status is not None and token_status not in _VALID_TOKEN_STATUSES:
                raise ValueError
        except (ValueError, KeyError, TypeError, binascii.Error, UnicodeDecodeError):
            page, token_context, token_status = 1, None, None
    return page, token_context, token_status


# ── TaskStore implementation ───────────────────────────

class TaskServiceTaskStore(TaskStore):
    """Adapter bridging A2A SDK TaskStore to unified SQL TaskService & A2ATask."""

    async def get(
        self, task_id: str, context: Optional[ServerCallContext] = None
    ) -> Optional[Task]:
        if not isinstance(task_id, str) or not task_id or len(task_id) > 128 or not metadata_text_is_clean(task_id):
            return None
        async with _session() as session:
            db_task = await _server_module().TaskService.get_task(session, task_id)
            if not db_task:
                return None
            return self._to_sdk_task(db_task)

    async def save(
        self, task: Task, context: Optional[ServerCallContext] = None
    ) -> None:
        target_status = _TASK_STATE_TO_STATUS.get(
            task.status.state, "submitted"
        )
        result_data = None
        if task.artifacts:
            arts = []
            for art in task.artifacts:
                art_dict = {"parts": []}
                for part in art.parts:
                    if part.HasField("text") or part.text:
                        art_dict["parts"].append({"text": part.text})
                arts.append(art_dict)
            result_data = arts

        async def apply_target_status(session) -> None:
            if target_status == "working":
                await _server_module().TaskService.start_task(session, task.id)
            elif target_status == "completed":
                completed, _, code = await _server_module().TaskService.complete_task(session, task.id, result_data)
                if code == 'completed' and result_data:
                    from app.a2a.task_service import _append_event
                    for index in range(len(result_data)):
                        await _append_event(session, task.id, 'artifact_update', {'artifact_index': index})
            elif target_status == "failed":
                await _server_module().TaskService.fail_task(
                    session, task.id, str(result_data or "Task failed")
                )
            elif target_status == "canceled":
                await _server_module().TaskService.cancel_task(session, task.id)

        def query_from_history() -> str:
            query = ""
            if task.history:
                for msg in task.history:
                    for part in msg.parts:
                        if part.HasField("text") or part.text:
                            query = part.text
                            break
                    if query:
                        break
            return query or f"Task {task.id}"

        async with _session() as session:
            db_task = await _server_module().TaskService.get_task(session, task.id)
            if not db_task:
                await _server_module().TaskService.create_task(
                    session,
                    task_id=task.id,
                    query=query_from_history(),
                    context_id=task.context_id or None,
                    initial_status="submitted",
                )
                await apply_target_status(session)
            else:
                await apply_target_status(session)
            try:
                await session.commit()
            except IntegrityError:
                # Concurrent save created the same id first: roll back and
                # converge onto the winner row (its task_created event is
                # already durable; apply only the target transition).
                await session.rollback()
                winner = await _server_module().TaskService.get_task(session, task.id)
                if winner is None:
                    raise
                await apply_target_status(session)
                await session.commit()

    async def list(
        self,
        params: ListTasksRequest,
        context: Optional[ServerCallContext] = None,
    ) -> ListTasksResponse:
        # Real pagination: honor page_size / page_token / status / context_id
        # instead of a fixed first-100 window that silently dropped tasks.
        # page_token is an opaque base64 cursor over (page, context_id, status).
        raw_token = (params.page_token or "").strip()
        page, token_context, token_status = _decode_page_token(raw_token)
        limit = params.page_size or 100
        if limit < 1:
            limit = 100
        limit = min(limit, 1000)
        status_filter = None
        if params.status:
            status_filter = _TASK_STATE_TO_STATUS.get(params.status)
        if status_filter is None and token_status:
            status_filter = token_status
        context_filter = params.context_id or token_context or None
        async with _session() as session:
            # Fetch one row past the page in the same read: the extra row
            # proves has_more exactly, replacing the former second probe
            # query on every full page.
            fetched = await _server_module().TaskService.list_tasks(
                session, page=page, limit=limit + 1,
                status=status_filter, context_id=_clean_context_filter(context_filter),
                offset=(page - 1) * limit,
            )
            nxt = fetched[limit:]
            has_more = len(nxt) > 0
            page_tasks = fetched[:limit]
            sdk_tasks = [self._to_sdk_task(t) for t in page_tasks]
            resp = ListTasksResponse()
            resp.tasks.extend(sdk_tasks)
            if has_more:
                payload = json.dumps({
                    "page": page + 1,
                    "context_id": context_filter,
                    "status": status_filter,
                }, separators=(",", ":"))
                resp.next_page_token = base64.urlsafe_b64encode(
                    payload.encode()
                ).decode()
            return resp

    async def delete(
        self, task_id: str, context: Optional[ServerCallContext] = None
    ) -> None:
        if not isinstance(task_id, str) or not task_id or len(task_id) > 128 or not metadata_text_is_clean(task_id):
            return
        async with _session() as session:
            await _server_module().TaskService.cancel_task(
                session, task_id, reason="deleted_via_task_store"
            )
            await session.commit()

    @staticmethod
    def _to_sdk_task(db_task: A2ATask) -> Task:
        sdk_task = Task()
        sdk_task.id = db_task.id
        if db_task.context_id:
            sdk_task.context_id = db_task.context_id
        sdk_task.status.state = _STATUS_TO_TASK_STATE.get(
            db_task.status, TaskState.TASK_STATE_SUBMITTED
        )
        if db_task.completed_at or db_task.created_at:
            sdk_task.status.timestamp.FromDatetime(db_task.completed_at or db_task.created_at)
        if db_task.result:
            if isinstance(db_task.result, list):
                for index, item in enumerate(db_task.result):
                    art = sdk_task.artifacts.add()
                    art.artifact_id = f"{db_task.id}:{index}"
                    if isinstance(item, dict) and "parts" in item:
                        for p in item["parts"]:
                            part = art.parts.add()
                            if isinstance(p, dict):
                                part.text = str(p.get("text", ""))
                            else:
                                part.text = str(p)
                    elif isinstance(item, dict) and "text" in item:
                        part = art.parts.add()
                        part.text = str(item["text"])
                    elif isinstance(item, dict) and "content" in item:
                        part = art.parts.add()
                        part.text = str(item["content"])
                    else:
                        part = art.parts.add()
                        part.text = str(item)
            elif isinstance(db_task.result, dict):
                art = sdk_task.artifacts.add()
                art.artifact_id = f"{db_task.id}:0"
                part = art.parts.add()
                part.text = str(
                    db_task.result.get("text", db_task.result.get("error", ""))
                )
        return sdk_task
