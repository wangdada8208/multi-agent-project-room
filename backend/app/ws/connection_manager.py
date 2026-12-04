from __future__ import annotations

import asyncio
import json
from collections import OrderedDict, defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from fastapi import WebSocket


_FANOUT_CACHE_LIMIT = 128
_MISSING = object()
_MESSAGE_KEYS = {
    "id",
    "room_id",
    "room_seq",
    "sender_id",
    "sender_type",
    "sender_name",
    "content",
    "msg_type",
    "parent_id",
    "created_at",
}
_PRESENCE_PARTICIPANT_FIELDS = (
    "sender_id",
    "sender_name",
    "sender_type",
    "joined_at",
    "last_seen_at",
    "connection_count",
)
_CACHEABLE_FRAME_TYPES = {
    "message",
    "presence_snapshot",
    "user_online",
    "user_offline",
    "room_updated",
}


def _encode_payload(payload: dict) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def _freeze_json_value(value):
    if value is None:
        return ("null", None)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, str):
        return ("str", value)
    if isinstance(value, int):
        return ("int", value)
    if isinstance(value, float):
        return ("float", value)
    if isinstance(value, (list, tuple)):
        return ("array", tuple(_freeze_json_value(item) for item in value))
    if isinstance(value, dict):
        return ("object", tuple(
            (_freeze_json_value(key), _freeze_json_value(item)) for key, item in value.items()
        ))
    raise TypeError(type(value).__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self.room_sync = None
        self.on_change = None
        self.online = {}
        self.send_timeout = 2.0
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._participants: dict[str, dict[WebSocket, dict]] = defaultdict(dict)
        self._authorization_checks: dict[WebSocket, Callable[[], Awaitable[bool]]] = {}
        self._batch_authorization_checks: dict[
            str, Callable[[list[WebSocket]], Awaitable[dict[WebSocket, bool]]]
        ] = {}
        self._credential_contexts: dict[WebSocket, dict] = {}
        self._encoded_fanout_frames: OrderedDict[tuple, str] = OrderedDict()

    async def connect(self, room_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[room_id].add(websocket)

    def set_authorization_check(
        self,
        websocket: WebSocket,
        authorize: Callable[[], Awaitable[bool]],
        credential_context: dict | None = None,
    ) -> None:
        self._authorization_checks[websocket] = authorize
        if credential_context is not None:
            self._credential_contexts[websocket] = credential_context

    def credential_context(self, websocket: WebSocket) -> dict | None:
        return self._credential_contexts.get(websocket)

    def set_batch_authorization_check(
        self,
        room_id: str,
        authorize: Callable[[list[WebSocket]], Awaitable[dict[WebSocket, bool]]],
    ) -> None:
        self._batch_authorization_checks[room_id] = authorize

    def register(self, websocket, channel, user_id, connection_id):
        self.online[websocket] = (channel, user_id, connection_id)
        if self.on_change:
            self.on_change()
        if self.room_sync:
            self.room_sync.wake()

    def _fanout_cache_key(self, payload: dict) -> tuple | None:
        frame_type = payload.get("type")
        if frame_type not in _CACHEABLE_FRAME_TYPES:
            return None
        if frame_type == "message":
            message = payload.get("message")
            if (not isinstance(message, dict) or set(message) != _MESSAGE_KEYS
                    or not isinstance(message.get("id"), str) or not message["id"]
                    or not isinstance(message.get("content"), str)):
                return None
            parent_id = message.get("parent_id", _MISSING)
            if parent_id is not _MISSING and parent_id is not None and not isinstance(parent_id, str):
                return None
            room_seq = message.get("room_seq", _MISSING)
            if room_seq is not _MISSING and not isinstance(room_seq, int):
                return None
            return ("message", message["id"], parent_id, room_seq, len(message["content"]))
        if frame_type == "presence_snapshot":
            participants = payload.get("participants")
            online_count = payload.get("online_count")
            truncated = payload.get("truncated")
            if (set(payload) != {"type", "participants", "online_count", "truncated"}
                    or not isinstance(participants, list) or type(online_count) is not int
                    or type(truncated) is not bool):
                return None
            participant_keys = []
            for participant in participants:
                if not isinstance(participant, dict) or set(participant) != set(_PRESENCE_PARTICIPANT_FIELDS):
                    return None
                values = []
                for field in _PRESENCE_PARTICIPANT_FIELDS:
                    value = participant[field]
                    if field == "connection_count":
                        if type(value) is not int:
                            return None
                    elif not isinstance(value, str):
                        return None
                    values.append(value)
                participant_keys.append(tuple(values))
            return ("presence", online_count, truncated, tuple(participant_keys))
        try:
            return ("frame", _freeze_json_value(payload))
        except (TypeError, ValueError):
            return None

    def _encode_once(self, payload: dict) -> str:
        key = self._fanout_cache_key(payload)
        if key is not None:
            cached = self._encoded_fanout_frames.get(key)
            if cached is not None:
                self._encoded_fanout_frames.move_to_end(key)
                return cached
        encoded = _encode_payload(payload)
        if key is not None:
            self._encoded_fanout_frames[key] = encoded
            self._encoded_fanout_frames.move_to_end(key)
            while len(self._encoded_fanout_frames) > _FANOUT_CACHE_LIMIT:
                self._encoded_fanout_frames.popitem(last=False)
        return encoded

    async def send_checked(self, websocket, payload):
        entry = self.online.get(websocket)
        if not entry:
            return False
        try:
            encoded = self._encode_once(payload)
            async def send():
                check = self._authorization_checks.get(websocket)
                if check is None or not await check():
                    raise PermissionError()
                if not hasattr(websocket, "send_text"):
                    await websocket.send_json(payload)
                else:
                    await websocket.send_text(encoded)
            await asyncio.wait_for(send(), min(self.send_timeout, 3.0))
            return True
        except Exception:
            self.disconnect(entry[0], websocket)
            try:
                await asyncio.wait_for(websocket.close(code=1011), 1.0)
            except Exception:
                pass
            return False

    def disconnect(self, room_id: str, websocket: WebSocket) -> dict | None:
        self.online.pop(websocket, None)
        self._connections[room_id].discard(websocket)
        self._authorization_checks.pop(websocket, None)
        self._credential_contexts.pop(websocket, None)
        participant = self._participants[room_id].pop(websocket, None)
        if not self._connections[room_id]:
            self._connections.pop(room_id, None)
            self._participants.pop(room_id, None)
            self._batch_authorization_checks.pop(room_id, None)
        if self.room_sync:
            self.room_sync.wake()
        return participant

    async def identify(
        self,
        room_id: str,
        websocket: WebSocket,
        participant: dict,
    ) -> dict:
        existing = self._participants[room_id].get(websocket)
        normalized = {
            "sender_id": str(participant.get("sender_id") or "anonymous"),
            "sender_name": str(participant.get("sender_name") or participant.get("sender_id") or "Anonymous"),
            "sender_type": str(participant.get("sender_type") or "human"),
            "joined_at": existing.get("joined_at") if existing else datetime.now(timezone.utc).isoformat(),
            "last_seen_at": datetime.now(timezone.utc).isoformat(),
        }
        self._participants[room_id][websocket] = normalized
        return normalized

    def presence_snapshot(self, room_id: str) -> list[dict]:
        seen: dict[str, dict] = {}
        for participant in self._participants.get(room_id, {}).values():
            seen[participant["sender_id"]] = participant
        return list(seen.values())

    def get_online_agent_names(self, room_id: str | None = None) -> set[str]:
        """Return distinct agent names currently connected via WebSocket."""
        names: set[str] = set()
        rooms = [room_id] if room_id else list(self._participants.keys())
        for r in rooms:
            for p in self._participants.get(r, {}).values():
                if p.get("sender_type") == "agent" and p.get("sender_name"):
                    names.add(p["sender_name"])
        return names

    async def broadcast(self, room_id: str, payload: dict) -> None:
        if self.room_sync and not room_id.startswith("_agent_") and payload.get("type") in {"message", "presence_snapshot", "user_online", "user_offline"}:
            self.room_sync.wake()
            return
        targets = list(self._connections.get(room_id, set()).copy())

        async def close_failed(websocket):
            self.disconnect(room_id, websocket)
            try:
                await asyncio.wait_for(websocket.close(code=1011), timeout=min(self.send_timeout, 3.0))
            except Exception:
                pass

        try:
            encoded = _encode_payload(payload)
        except Exception:
            await asyncio.gather(*(close_failed(ws) for ws in targets))
            return
        batch_results: dict[WebSocket, bool] | None = None
        batch_authorize = self._batch_authorization_checks.get(room_id)
        if batch_authorize is not None and targets:
            try:
                # One authorization snapshot per outbound broadcast. The snapshot
                # is intentionally outside each per-socket send timeout.
                batch_results = await batch_authorize(targets)
            except Exception:
                batch_results = {websocket: False for websocket in targets}

        async def send_one(websocket):
            try:
                if batch_results is None:
                    authorize = self._authorization_checks.get(websocket)
                    if authorize is not None and not await authorize():
                        raise PermissionError()
                elif not batch_results.get(websocket, False):
                    raise PermissionError()
                if hasattr(websocket, "send_text"):
                    await asyncio.wait_for(websocket.send_text(encoded), timeout=min(self.send_timeout, 3.0))
                else:
                    await asyncio.wait_for(websocket.send_json(payload), timeout=min(self.send_timeout, 3.0))
            except Exception:
                # One stalled/broken client must not delay delivery to the others.
                await close_failed(websocket)

        await asyncio.gather(*(send_one(ws) for ws in targets))

    def reset(self) -> None:
        self.online.clear()
        self._connections.clear()
        self._participants.clear()
        self._authorization_checks.clear()
        self._credential_contexts.clear()
        self._batch_authorization_checks.clear()
        self._encoded_fanout_frames.clear()


connection_manager = ConnectionManager()
