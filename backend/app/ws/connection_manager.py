from __future__ import annotations

import asyncio
import json
import math
from collections import OrderedDict, defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from fastapi import WebSocket

from app.core.json_boundary import json_tree_has_nonfinite_number


_FANOUT_CACHE_LIMIT = 128
MAX_CONNECTIONS_PER_ROOM = 512
MAX_CONNECTIONS_PER_USER_PER_ROOM = 16
MAX_OUTBOUND_FRAME_BYTES = 65536


class ConnectionLimitExceeded(RuntimeError):
    """A room or per-user websocket connection bound was exceeded."""

_MESSAGE_FIELD_TYPES = {
    "id": (str,),
    "room_id": (str,),
    "room_seq": (int,),
    "sender_id": (str,),
    "sender_type": (str,),
    "sender_name": (str, type(None)),
    "content": (str,),
    "msg_type": (str,),
    "parent_id": (str, type(None)),
    "created_at": (str,),
}
_MESSAGE_KEYS = set(_MESSAGE_FIELD_TYPES)
_PRESENCE_PARTICIPANT_FIELDS = (
    "sender_id",
    "sender_name",
    "sender_type",
    "joined_at",
    "last_seen_at",
    "connection_count",
)
def _encode_payload(payload: dict) -> str:
    if json_tree_has_nonfinite_number(payload):
        raise ValueError("non-finite JSON number")
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def _enforce_outbound_frame_budget(encoded: str) -> None:
    if len(encoded.encode("utf-8")) > MAX_OUTBOUND_FRAME_BYTES:
        raise ValueError("outbound frame too large")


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
        return ("float", value) if math.isfinite(value) else (_raise_nf())
    if isinstance(value, (list, tuple)):
        return ("array", tuple(_freeze_json_value(item) for item in value))
    if isinstance(value, dict):
        return ("object", tuple(
            (_freeze_json_value(key), _freeze_json_value(item)) for key, item in value.items()
        ))
    raise TypeError(type(value).__name__)


_CACHEABLE_FRAME_TYPES = {
    "message",
    "presence_snapshot",
    "user_online",
    "user_offline",
    "room_updated",
}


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
        self._connection_identities: dict[WebSocket, tuple[str, str]] = {}
        self._encoded_fanout_frames: OrderedDict[tuple, str] = OrderedDict()

    def _gone(self, room_id: str, websocket: WebSocket) -> bool:
        entry = self.online.get(websocket)
        return (websocket not in self._connections.get(room_id, set())
                or (entry is not None and entry[0] != room_id)
                or (entry is None and websocket in self._connection_identities))

    def _user_connection_count(self, room_id: str, user_id: str, exclude=None) -> int:
        count = 0
        for existing in self._connections.get(room_id, set()):
            if existing is exclude:
                continue
            identity = self._connection_identities.get(existing)
            online = self.online.get(existing)
            if (identity and identity[0] == room_id and identity[1] == user_id) or (
                online and online[0] == room_id and online[1] == user_id
            ):
                count += 1
        return count

    async def _close_connection_limit(self, websocket: WebSocket) -> None:
        try:
            await asyncio.wait_for(
                websocket.close(code=4029, reason="connection limit exceeded"),
                timeout=1.0,
            )
        except Exception:
            pass

    async def connect(self, room_id: str, websocket: WebSocket, user_id: str | None = None) -> None:
        await websocket.accept()
        over_room_cap = len(self._connections[room_id]) >= MAX_CONNECTIONS_PER_ROOM
        over_user_cap = bool(
            user_id is not None
            and self._user_connection_count(room_id, user_id) >= MAX_CONNECTIONS_PER_USER_PER_ROOM
        )
        if over_room_cap or over_user_cap:
            await self._close_connection_limit(websocket)
            if not self._connections[room_id]:
                self._connections.pop(room_id, None)
            raise ConnectionLimitExceeded("websocket connection limit exceeded")
        self._connections[room_id].add(websocket)
        if user_id is not None:
            self._connection_identities[websocket] = (room_id, user_id)

    def set_authorization_check(
        self,
        websocket: WebSocket,
        authorize: Callable[[], Awaitable[bool]],
        credential_context: dict | None = None,
    ) -> None:
        async def checked() -> bool:
            before = self.online.get(websocket)
            if not await authorize():
                return False
            if self.online.get(websocket) is not before:
                return False
            return before is not None and self.online.get(websocket) == before

        self._authorization_checks[websocket] = checked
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
        if self._cc(channel, websocket) >= MAX_CONNECTIONS_PER_ROOM: raise ConnectionLimitExceeded("room cap")
        if self._user_connection_count(channel, user_id, exclude=websocket) >= MAX_CONNECTIONS_PER_USER_PER_ROOM:
            raise ConnectionLimitExceeded("websocket per-user connection limit exceeded")
        self.online[websocket] = (channel, user_id, connection_id)
        self._connection_identities[websocket] = (channel, user_id)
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
            if (set(payload) != {"type", "message"}
                    or not isinstance(message, dict) or set(message) != _MESSAGE_KEYS):
                return None
            for field, expected_types in _MESSAGE_FIELD_TYPES.items():
                if type(message[field]) not in expected_types:
                    return None
            if not message["id"]:
                return None
            return ("message", _freeze_json_value(payload))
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
        if not _json_depth_within_limit(payload):
            return None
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
        _enforce_outbound_frame_budget(encoded)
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
        if _bt(self, entry[0], websocket): return False
        try:
            encoded = self._encode_once(payload)
            async def send():
                if self.online.get(websocket) is not entry:
                    return False
                check = self._authorization_checks.get(websocket)
                if check is None or not await check():
                    raise PermissionError()
                if not hasattr(websocket, "send_text"):
                    await websocket.send_json(payload)
                else:
                    await websocket.send_text(encoded)
                return True
            return await asyncio.wait_for(send(), min(self.send_timeout, 3.0))
        except Exception:
            if self.online.get(websocket, entry) is not entry:
                return False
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
        self._connection_identities.pop(websocket, None)
        participant = self._participants[room_id].pop(websocket, None)
        if not self._connections[room_id]:
            self._connections.pop(room_id, None)
            self._participants.pop(room_id, None)
            self._batch_authorization_checks.pop(room_id, None)
        # A disconnect naming the wrong room must still reap the socket from
        # the room it was actually registered in; otherwise the stale entry
        # keeps counting toward the room cap and lingers in presence forever.
        for other_room_id in list(self._connections):
            if other_room_id == room_id or websocket not in self._connections[other_room_id]:
                continue
            self._connections[other_room_id].discard(websocket)
            other_participant = self._participants[other_room_id].pop(websocket, None)
            if participant is None:
                participant = other_participant
            if not self._connections[other_room_id]:
                self._connections.pop(other_room_id, None)
                self._participants.pop(other_room_id, None)
                self._batch_authorization_checks.pop(other_room_id, None)
        if self.room_sync:
            self.room_sync.wake()
        return participant

    async def identify(
        self,
        room_id: str,
        websocket: WebSocket,
        participant: dict,
    ) -> dict:
        if not isinstance(participant, dict):
            raise ValueError("participant must be a dict")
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
            # Hand out copies: callers must not mutate live presence state.
            seen[participant["sender_id"]] = dict(participant)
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
        if not targets:
            # Nobody to deliver to: skip payload encoding and authorization.
            return
        entries = {websocket: self.online.get(websocket) for websocket in targets}

        if _effective_timeout_value(self.send_timeout) == 0.0 and self.send_timeout != 0:
            await asyncio.gather(*(_close_invalid_timeout_on(self, room_id, ws, entries[ws]) for ws in targets))
            return
        async def close_failed(websocket):
            if self.online.get(websocket, entries[websocket]) is not entries[websocket]:
                return
            self.disconnect(room_id, websocket)
            try:
                await asyncio.wait_for(websocket.close(code=1011), timeout=min(self.send_timeout, 3.0))
            except Exception:
                pass

        try:
            encoded = _encode_payload(payload)
            _enforce_outbound_frame_budget(encoded)
        except Exception:
            await asyncio.gather(*(close_failed(ws) for ws in targets))
            return
        batch_results: dict[WebSocket, bool] | None = None
        batch_authorize = self._batch_authorization_checks.get(room_id)
        if batch_authorize is not None and targets:
            try:
                # Authorize the batch once with its own timeout.
                async with asyncio.timeout(min(self.send_timeout, 3.0)):
                    batch_results = await batch_authorize(targets)
            except Exception:
                batch_results = {websocket: False for websocket in targets}

        async def send_one(websocket):
            try:
                if self.online.get(websocket) is not entries[websocket]:
                    return
                if batch_results is None:
                    authorize = self._authorization_checks.get(websocket)
                    async with asyncio.timeout(min(self.send_timeout, 3.0)):
                        if authorize is not None and not await authorize():
                            raise PermissionError()
                elif not batch_results.get(websocket, False):
                    raise PermissionError()
                if self.online.get(websocket) is not entries[websocket]:
                    return
                if self._gone(room_id, websocket):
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
        self._connection_identities.clear()
        self._batch_authorization_checks.clear()
        self._encoded_fanout_frames.clear()

    def _channel_connection_count(self, channel: str, exclude=None) -> int:
        room_sockets = set(self._connections.get(channel, set()))
        for ws, entry in self.online.items():
            if entry[0] == channel:
                room_sockets.add(ws)
        room_sockets.discard(exclude)
        return len(room_sockets)

    _cc = _channel_connection_count


connection_manager = ConnectionManager()


def _json_depth_within_limit(value: object, max_depth: int = 32) -> bool:
    if type(max_depth) is not int or max_depth < 0:
        raise ValueError("max_depth must be a non-negative integer")
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > max_depth:
            return False
        if isinstance(node, (list, tuple)):
            stack.extend((item, depth + 1) for item in node)
        elif isinstance(node, dict):
            for key, item in node.items():
                stack.append((key, depth + 1))
                stack.append((item, depth + 1))
    return True


def _effective_timeout_value(raw) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw) or raw < 0:
        return 0.0
    return min(float(raw), 3.0)


async def _close_invalid_timeout_on(manager: ConnectionManager, room_id: str, websocket: WebSocket, entry) -> None:
    if manager.online.get(websocket, entry) is not entry:
        return
    manager.disconnect(room_id, websocket)
    try:
        await asyncio.wait_for(websocket.close(code=1011), timeout=1.0)
    except Exception:
        pass


def _raise_nf():
    raise ValueError("non-finite JSON number")


def _bt(manager: ConnectionManager, room_id: str, websocket: WebSocket) -> bool:
    if _effective_timeout_value(manager.send_timeout) == 0.0 and manager.send_timeout != 0:
        manager.disconnect(room_id, websocket)
        return True
    return False
