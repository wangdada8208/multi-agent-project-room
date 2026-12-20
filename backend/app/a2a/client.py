from __future__ import annotations
"""A2A HTTP client — calls remote agents via JSON-RPC."""

import uuid
from collections import OrderedDict
from app.a2a.url_policy import safe_agent_http_request
from app.core.json_boundary import json_tree_has_nonfinite_number


REMOTE_TASK_STATUSES = frozenset({
    "submitted", "working", "input_required", "completed", "failed", "canceled",
})


class A2AClient:
    """JSON-RPC client for a remote A2A agent."""

    def __init__(self, base_url: str, *, token: str | None = None, room_id: str | None = None, target_agent: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.headers = {"A2A-Version": "1.0", **({"Authorization": f"Bearer {token}"} if token else {})}
        self.metadata = {k:v for k,v in {"roomId":room_id,"targetAgent":target_agent}.items() if v}

    @property
    def rpc_suffix(self):
        return "" if self.base_url.endswith("/rpc") else ("/rpc" if self.base_url.endswith("/a2a") else "/a2a/rpc")

    @staticmethod
    def _legacy_task(value, fallback_id=None):
        """Retain caller-facing status strings while the wire uses proto enums."""
        if not isinstance(value, dict):
            return None
        if "message" in value:
            if "task" in value:
                return None
            message = value["message"]
            if not isinstance(message, dict):
                return None
            if not isinstance(message.get("parts", []), list):
                return None
            return {"id": message.get("taskId") or fallback_id,
                    "status":"completed", "artifacts":[{"parts":message.get("parts", [])}]}
        try:
            task = dict(value.get("task", value))
        except (TypeError, ValueError):
            return None
        if isinstance(task.get("status"), dict):
            task["status"] = task["status"].get("state", "TASK_STATE_UNSPECIFIED").removeprefix("TASK_STATE_").lower()
        return task

    async def send_task(
        self, query: str, task_id: str | None = None, *, return_immediately: bool = True
    ) -> dict:
        """Send a task to the remote agent via JSON-RPC."""
        tid = task_id or str(uuid.uuid4())
        payload = {
            "jsonrpc": "2.0",
            "method": "SendMessage",
            "params": {"message": {"messageId": tid, "role": "ROLE_USER",
                "parts": [{"text": query}], "metadata": self.metadata},
                "configuration": {"returnImmediately": return_immediately}},
            "id": tid,
        }
        try:
            resp = await safe_agent_http_request(
                self.base_url, self.rpc_suffix, method="POST", json_body=payload, headers=self.headers,
                connect_timeout=5.0, read_timeout=60.0,
            )
            resp.raise_for_status()
            result = resp.json()
            if json_tree_has_nonfinite_number(result):
                return {"id": tid, "status": "failed", "error": "Agent endpoint returned invalid JSON numbers"}
            if not isinstance(result, dict):
                return {"id": tid, "status": "failed", "error": "Agent endpoint returned an invalid task"}
            value = result.get("result", {"id": tid, "status": "failed"})
            task = self._legacy_task(value, tid)
            if task and task.get("status") in REMOTE_TASK_STATUSES:
                return task
            return {"id": tid, "status": "failed", "error": "Agent endpoint returned an invalid task"}
        except Exception:
            return {"id": tid, "status": "failed", "error": "Agent endpoint is disallowed or unavailable"}

    async def close(self):
        """Shared safe helper owns and closes each request's HTTP client."""
        return None


MAX_POOLED_AGENTS = 128


def _validate_pool_key(name: str, url: str) -> None:
    if (
        not isinstance(name, str) or not name or len(name) > 128
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in name)
    ):
        raise ValueError("Invalid agent name")
    if (
        not isinstance(url, str) or not url or len(url) > 2048
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in url)
    ):
        raise ValueError("Invalid agent URL")


class A2AClientPool:
    """Small LRU pool of stateless A2A clients, cached by agent name."""

    def __init__(self, max_entries: int = MAX_POOLED_AGENTS):
        if isinstance(max_entries, bool) or not isinstance(max_entries, int):
            raise ValueError("max_entries must be between 1 and 1024")
        if max_entries < 1 or max_entries > 1024:
            raise ValueError("max_entries must be between 1 and 1024")
        self._max_entries = max_entries
        self._clients: OrderedDict[str, A2AClient] = OrderedDict()

    def get(self, name: str, url: str) -> A2AClient:
        _validate_pool_key(name, url)
        clean_url = url.rstrip("/")
        existing = self._clients.get(name)
        if existing is not None and existing.base_url == clean_url:
            self._clients.move_to_end(name)
            return existing
        client = A2AClient(url)
        self._clients[name] = client
        self._clients.move_to_end(name)
        while len(self._clients) > self._max_entries:
            self._clients.popitem(last=False)
        return client
