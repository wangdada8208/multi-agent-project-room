"""SQL TaskStore adapter for the official A2A SDK."""
from __future__ import annotations

from typing import Optional

from a2a.server.context import ServerCallContext
from a2a.server.tasks.task_store import TaskStore
from a2a.types import Task, TaskState
from a2a.types.a2a_pb2 import ListTasksRequest, ListTasksResponse

from app.a2a.dialogue_common import _server_module, _session
from app.a2a.models import A2ATask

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


# ── TaskStore implementation ───────────────────────────

class TaskServiceTaskStore(TaskStore):
    """Adapter bridging A2A SDK TaskStore to unified SQL TaskService & A2ATask."""

    async def get(
        self, task_id: str, context: Optional[ServerCallContext] = None
    ) -> Optional[Task]:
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

        async with _session() as session:
            db_task = await _server_module().TaskService.get_task(session, task.id)
            if not db_task:
                query = ""
                if task.history:
                    for msg in task.history:
                        for part in msg.parts:
                            if part.HasField("text") or part.text:
                                query = part.text
                                break
                        if query:
                            break
                if not query:
                    query = f"Task {task.id}"

                await _server_module().TaskService.create_task(
                    session,
                    task_id=task.id,
                    query=query,
                    context_id=task.context_id or None,
                    initial_status="submitted",
                )
                await apply_target_status(session)
            else:
                await apply_target_status(session)
            await session.commit()

    async def list(
        self,
        params: ListTasksRequest,
        context: Optional[ServerCallContext] = None,
    ) -> ListTasksResponse:
        async with _session() as session:
            db_tasks = await _server_module().TaskService.list_tasks(session, page=1, limit=100)
            sdk_tasks = [self._to_sdk_task(t) for t in db_tasks]
            resp = ListTasksResponse()
            resp.tasks.extend(sdk_tasks)
            return resp

    async def delete(
        self, task_id: str, context: Optional[ServerCallContext] = None
    ) -> None:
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
