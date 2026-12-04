"""A2A SDK executor bridging protocol requests into room tasks."""
from __future__ import annotations

import uuid

from a2a.server.agent_execution.agent_executor import AgentExecutor
from a2a.server.agent_execution.context import RequestContext
from a2a.server.events.event_queue import EventQueue
from a2a.types import Task, TaskState

from app.a2a.dialogue_common import _server_module, logger

# ── A2A v1.0 Agent Executor ────────────────────────────

class RoomAgentExecutor(AgentExecutor):
    """Bridges A2A protocol requests to the room/chat system."""

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        """Process an incoming A2A message and produce task results."""
        message = context.message
        text_parts = [
            part.text
            for part in (message.parts or [])
            if part.HasField("text") or part.text
        ]
        query = "\n".join(text_parts) or ""

        meta = getattr(message, 'metadata', None) or {}
        room_id = meta.get("room_id", "")
        source_agent = meta.get("source_agent", "remote-agent")
        target_agent = meta.get("target_agent", "")

        # Submit task through existing task manager
        try:
            task_data = await _server_module().tm.submit_task(
                query=query,
                target_agent=target_agent or None,
                source_agent=source_agent,
                room_id=room_id or None,
            )
        except Exception:
            logger.warning("task submission failed; details suppressed")
            task_data = {"id": str(uuid.uuid4()), "status": "failed", "result": [{"text": "Task submission failed"}]}

        # Build response Task
        task = Task()
        task.id = task_data.get("id", str(uuid.uuid4()))
        task.context_id = getattr(context, 'context_id', '') or str(uuid.uuid4())

        result_data = task_data.get("result") or []
        if isinstance(result_data, list) and result_data:
            first = result_data[0] if isinstance(result_data[0], dict) else {}
            response_text = first.get("text", str(task_data.get("status", "")))
        elif isinstance(result_data, dict):
            response_text = result_data.get("error", str(task_data.get("status", "")))
        else:
            response_text = str(task_data.get("status", ""))

        state_map = {
            "completed": TaskState.TASK_STATE_COMPLETED,
            "failed": TaskState.TASK_STATE_FAILED,
            "working": TaskState.TASK_STATE_WORKING,
            "submitted": TaskState.TASK_STATE_SUBMITTED,
        }
        task.status.state = state_map.get(
            task_data.get("status", "submitted"), TaskState.TASK_STATE_SUBMITTED
        )

        artifact = task.artifacts.add()
        part = artifact.parts.add()
        part.text = response_text

        await event_queue.enqueue_event(task)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        """Cancel a running task."""
        task_id = getattr(context, 'task_id', None)
        if task_id:
            await _server_module().tm.cancel_task(task_id)
