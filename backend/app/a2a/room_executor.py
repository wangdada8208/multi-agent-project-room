"""A2A SDK executor bridging protocol requests into room tasks."""
from __future__ import annotations

import uuid

from a2a.server.agent_execution.agent_executor import AgentExecutor
from a2a.server.agent_execution.context import RequestContext
from a2a.server.events.event_queue import EventQueue
from a2a.types import Task, TaskState

from app.a2a.dialogue_common import _server_module, logger

# ── A2A v1.0 Agent Executor ────────────────────────────

def _safe_meta_str(meta, key: str, default: str = "") -> str:
    raw = meta.get(key, default) if hasattr(meta, "get") else default
    if not isinstance(raw, str):
        return default
    if "\0" in raw or any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw):
        return default
    if len(raw) > 512 or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return default
    return raw


def _clean_meta_triple(room_id, source_agent, target_agent):
    return (
        _safe_meta_str({"v": room_id}, "v", ""),
        _safe_meta_str({"v": source_agent}, "v", "remote-agent") or "remote-agent",
        _safe_meta_str({"v": target_agent}, "v", ""),
    )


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
        if not hasattr(meta, "get"):
            meta = {}
        room_id = meta.get("room_id", "")
        source_agent = meta.get("source_agent", "remote-agent")
        target_agent = meta.get("target_agent", "")
        room_id, source_agent, target_agent = _clean_meta_triple(room_id, source_agent, target_agent)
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
        raw_id = task_data.get("id")
        task.id = raw_id if isinstance(raw_id, str) and raw_id else str(uuid.uuid4())
        if not isinstance(getattr(context, 'context_id', ''), str):
            from types import SimpleNamespace
            context = SimpleNamespace(context_id="")
        raw_ctx = getattr(context, 'context_id', '')
        if "\0" in raw_ctx or any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw_ctx):
            from types import SimpleNamespace
            context = SimpleNamespace(context_id="")
        task.context_id = getattr(context, 'context_id', '') or str(uuid.uuid4())

        result_data = task_data.get("result") or []
        if isinstance(result_data, list) and result_data:
            first = result_data[0] if isinstance(result_data[0], dict) else {}
            raw_text = first.get("text", str(task_data.get("status", "")))
            response_text = raw_text if isinstance(raw_text, str) else str(raw_text)
        elif isinstance(result_data, dict):
            raw_err = result_data.get("error", str(task_data.get("status", "")))
            response_text = raw_err if isinstance(raw_err, str) else str(raw_err)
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

        response_text = "".join(ch for ch in response_text if ch != "\0" and not (0xD800 <= ord(ch) <= 0xDFFF))
        artifact = task.artifacts.add()
        part = artifact.parts.add()
        part.text = response_text

        await event_queue.enqueue_event(task)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        """Cancel a running task."""
        task_id = getattr(context, 'task_id', None)
        if task_id:
            if not _is_safe_tid(task_id): return
            await _server_module().tm.cancel_task(task_id)


def _is_safe_tid(t) -> bool:
    return isinstance(t, str) and "\0" not in t and not any(0xD800 <= ord(c) <= 0xDFFF for c in t)
