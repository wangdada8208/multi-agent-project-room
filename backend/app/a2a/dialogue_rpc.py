"""Manual dialogue and agent-discovery JSON-RPC methods."""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import HTTPException

from app.a2a.dialogue_common import (
    DIALOGUES,
    MAX_DIALOGUE_AGENT_NAME_CHARS,
    MAX_DIALOGUE_CONTENT_CHARS,
    MAX_DIALOGUE_ID_CHARS,
    MAX_DIALOGUE_PARTICIPANTS,
    MAX_DIALOGUE_REASON_CHARS,
    MAX_DIALOGUE_ROOM_ID_CHARS,
    MAX_DIALOGUE_SENDER_CHARS,
    DialogueError,
    _aware_datetime,
    _bounded_int,
    _bounded_participants,
    _bounded_text,
    _normalize_participants,
    _require_dialogue_capacity,
    _dialogue_peer,
    _dialogue_state_lock,
    _now,
    _require_dialogue_room_role,
    _validate_dialogue_room_id,
    _save_room_message,
    _schedule_dialogue_cleanup,
    _serialize_dialogue,
    _session,
    _server_module,
    rpc_method,
)
from app.models.user import User

@rpc_method("dialogues/create")
async def rpc_dialogues_create(params: dict, user: User) -> dict:
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="params must be an object")
    room_id = _validate_dialogue_room_id(_bounded_text(params.get("room_id", ""), MAX_DIALOGUE_ROOM_ID_CHARS, "room_id"))
    if not room_id:
        raise HTTPException(status_code=400, detail="room_id is required")

    from app.models.room import Room
    from app.models.room_permission import RoomPermission
    async with _session() as db:
        room = await db.get(Room, room_id)
        if not room:
            # Dialogue traffic is hub-mediated plaintext; these rooms are not XMTP.
            room = Room(id=room_id, name=f"Room {room_id[:8]}", created_by=user.id, transport="hub")
            db.add(room)
            await db.flush()
            perm = RoomPermission(room_id=room_id, user_id=user.id, role="owner")
            db.add(perm)
            await db.commit()
        else:
            await _require_dialogue_room_role(db, room_id, user.id)

    initiator = _bounded_text(params.get("initiator_agent", ""), MAX_DIALOGUE_AGENT_NAME_CHARS, "initiator_agent") or "hub"
    participants = [
        _bounded_text(p, MAX_DIALOGUE_AGENT_NAME_CHARS, "participant")
        for p in _bounded_participants(params.get("participants", []))
    ]
    duration_seconds = _bounded_int(params.get("duration_seconds"), 30, 5, 300, "duration_seconds")
    max_turns = _bounded_int(params.get("max_turns"), 8, 1, 40, "max_turns")
    now = _now()
    dialogue_id = _bounded_text(params.get("dialogue_id") or str(uuid.uuid4()), MAX_DIALOGUE_ID_CHARS, "dialogue_id")
    if dialogue_id in DIALOGUES:
        raise DialogueError("dialogue_id already exists")
    dialogue = {
        "dialogue_id": dialogue_id,
        "room_id": room_id,
        "created_by_user_id": user.id,
        "initiator_agent": initiator,
        "participants": _normalize_participants(participants, initiator),
        "status": "active",
        "current_turn": 0,
        "max_turns": max_turns,
        "created_at": now,
        "expires_at": now + timedelta(seconds=duration_seconds),
        "ended_at": None,
        "reason": None,
    }
    if len(dialogue["participants"]) < 2:
        raise HTTPException(status_code=400, detail="dialogue requires at least two participants")
    if len(dialogue["participants"]) > MAX_DIALOGUE_PARTICIPANTS:
        raise HTTPException(status_code=400, detail="too many dialogue participants (max 8)")
    _require_dialogue_capacity()
    DIALOGUES[dialogue_id] = dialogue
    return _serialize_dialogue(dialogue)

@rpc_method("dialogues/start")
async def rpc_dialogues_start(params: dict, user: User) -> dict:
    """Backward-compatible alias for dialogues/create."""
    return await rpc_dialogues_create(params, user)

@rpc_method("dialogues/send")
async def rpc_dialogues_send(params: dict, user: User) -> dict:
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="params must be an object")
    dialogue_id = _bounded_text(params.get("dialogue_id", ""), MAX_DIALOGUE_ID_CHARS, "dialogue_id")
    content = _bounded_text(params.get("content", ""), MAX_DIALOGUE_CONTENT_CHARS, "content", exact=False, multiline=True)
    sender_id = _bounded_text(params.get("sender_id", ""), MAX_DIALOGUE_SENDER_CHARS, "sender_id")
    sender_name = _bounded_text(params.get("sender_name", ""), MAX_DIALOGUE_SENDER_CHARS, "sender_name")
    if not dialogue_id or not content or not sender_id or not sender_name:
        raise HTTPException(status_code=400, detail="dialogue_id, content, sender_id, and sender_name are required")

    dialogue = DIALOGUES.get(dialogue_id)
    if not dialogue:
        raise HTTPException(status_code=404, detail="Dialogue not found")
    async with _dialogue_state_lock(dialogue):
        if DIALOGUES.get(dialogue_id) is not dialogue:
            raise HTTPException(status_code=404, detail="Dialogue not found")

        async with _session() as db:
            await _require_dialogue_room_role(db, dialogue["room_id"], user.id)

        # Sender identity is bound to the authenticated caller. The composite id
        # (agent_<slug>) derives only from the unique account username; display_name
        # is a non-unique free-text label and must never grant an identity.
        caller_name = user.username.casefold()
        composite_id = f"agent_{caller_name.replace(' ', '_')}"
        if sender_id != user.id and sender_id.casefold() != composite_id:
            raise HTTPException(status_code=403, detail="Impersonation of another user is prohibited")
        if sender_name.casefold() != caller_name:
            raise HTTPException(status_code=403, detail="Impersonation of another user is prohibited")
        if not dialogue or dialogue["status"] != "active":
            raise DialogueError("Dialogue is not active")
        expires_at = _aware_datetime(dialogue.get("expires_at"))
        if expires_at is not None:
            dialogue["expires_at"] = expires_at
        if dialogue.get("expires_at") is None: dialogue["expires_at"] = _now()
        if _now() >= dialogue["expires_at"]:
            dialogue["status"] = "ended"
            dialogue["ended_at"] = _now()
            dialogue["reason"] = "expired"
            raise DialogueError("Dialogue is not active")
        if dialogue["current_turn"] >= dialogue["max_turns"]:
            dialogue["status"] = "ended"
            dialogue["ended_at"] = _now()
            dialogue["reason"] = "max_turns_reached"
            raise DialogueError("Dialogue is not active")
        if sender_name.lower() not in {p.lower() for p in dialogue["participants"]}:
            raise DialogueError("Sender is not a dialogue participant")

        target_agent_raw = params.get("target_agent")
        if target_agent_raw is not None:
            target_agent_raw = _bounded_text(target_agent_raw, MAX_DIALOGUE_AGENT_NAME_CHARS, "target_agent")
        target_agent = _dialogue_peer(dialogue, sender_name, target_agent_raw)
        if target_agent.lower() not in {p.lower() for p in dialogue["participants"]}:
            raise DialogueError("target_agent is not a dialogue participant")

        message_payload = await _save_room_message(
            room_id=dialogue["room_id"],
            sender_id=sender_id,
            sender_name=sender_name,
            content=content,
            dialogue_id=dialogue_id,
        )
        persistence = message_payload.get("persistence")
        if persistence == "refused_encrypted":
            raise DialogueError("加密房间的对话消息不经过 Hub")
        if persistence:
            raise DialogueError("对话消息未能持久化，未广播正文")

        dialogue["current_turn"] += 1
        if dialogue["current_turn"] >= dialogue["max_turns"]:
            dialogue["status"] = "ending"
        message_payload["dialogue_id"] = dialogue_id
        message_payload["target_agent"] = target_agent

        await _server_module().connection_manager.broadcast(
            dialogue["room_id"],
            {"type": "message", "message": message_payload},
        )
        await _server_module().connection_manager.broadcast(
            dialogue["room_id"],
            {
                "type": "agent_dialogue_message",
                "dialogue": _serialize_dialogue(dialogue),
                "message": message_payload,
            },
        )
        return {
            "status": "sent",
            "dialogue_id": dialogue_id,
            "message_id": message_payload["id"],
            "target_agent": target_agent,
            "current_turn": dialogue["current_turn"],
            "dialogue_status": dialogue["status"],
        }

@rpc_method("dialogues/end")
async def rpc_dialogues_end(params: dict, user: User) -> dict:
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="params must be an object")
    dialogue_id = _bounded_text(params.get("dialogue_id", ""), MAX_DIALOGUE_ID_CHARS, "dialogue_id")
    if not dialogue_id:
        raise HTTPException(status_code=400, detail="dialogue_id is required")
    dialogue = DIALOGUES.get(dialogue_id)
    if not dialogue:
        raise DialogueError("Dialogue not found")
    async with _dialogue_state_lock(dialogue):
        if DIALOGUES.get(dialogue_id) is not dialogue:
            raise DialogueError("Dialogue not found")

        async with _session() as db:
            await _require_dialogue_room_role(db, dialogue["room_id"], user.id)
        reason = _bounded_text(params.get("reason") or "ended", MAX_DIALOGUE_REASON_CHARS, "reason", exact=False) or "ended"
        dialogue["status"] = "ended"
        dialogue["ended_at"] = _now()
        dialogue["reason"] = reason
        await _server_module().connection_manager.broadcast(
            dialogue["room_id"],
            {"type": "agent_dialogue_ended", "dialogue": _serialize_dialogue(dialogue)},
        )
        # Cleanup: remove ended dialogue after 60 seconds to prevent memory leak
        _schedule_dialogue_cleanup(dialogue_id)
        return _serialize_dialogue(dialogue)

@rpc_method("dialogues/status")
async def rpc_dialogues_status(params: dict, user: User) -> dict:
    """Get the current status of a dialogue loop."""
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="params must be an object")
    dialogue_id = _bounded_text(params.get("dialogue_id", ""), MAX_DIALOGUE_ID_CHARS, "dialogue_id")
    if not dialogue_id:
        raise HTTPException(status_code=400, detail="dialogue_id is required")
    dialogue = DIALOGUES.get(dialogue_id)
    if not dialogue:
        raise HTTPException(status_code=404, detail="Dialogue not found")
    async with _session() as db:
        await _require_dialogue_room_role(
            db, dialogue["room_id"], user.id, allow_viewer=True,
        )
    return _serialize_dialogue(dialogue)

@rpc_method("agent/list")
async def rpc_agent_list(params: dict) -> dict:
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="params must be an object")
    capability = params.get("capability")
    if capability is not None and not isinstance(capability, str):
        raise HTTPException(status_code=400, detail="capability must be a string")
    if capability is not None and (
        len(capability) > 128
        or "\0" in capability
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in capability)
    ):
        raise HTTPException(status_code=400, detail="capability must be a string")
    agents = await _server_module().AgentDiscovery.list_available(capability=capability)
    return {"agents": agents}

@rpc_method("agent/register")
async def rpc_agent_register(params: dict, user: User) -> dict:
    from app.agent.service import authorize_agent_registration

    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="params must be an object")
    name = params.get("name", "")
    url = params.get("url", "")
    if not isinstance(name, str) or not isinstance(url, str) or not name or not url:
        raise HTTPException(status_code=400, detail="name and url are required")
    if (
        name != name.strip()
        or url != url.strip()
        or len(name) > 128
        or len(url) > 2048
        or any(ord(ch) < 32 or ord(ch) == 127 or 0x80 <= ord(ch) <= 0x9F or 0xD800 <= ord(ch) <= 0xDFFF for ch in name)
        or any(ord(ch) < 32 or ord(ch) == 127 or 0x80 <= ord(ch) <= 0x9F or 0xD800 <= ord(ch) <= 0xDFFF for ch in url)
        or "\\" in url
    ):
        raise HTTPException(status_code=400, detail="name and url are required")
    async with _session() as db:
        name = await authorize_agent_registration(db, user, name)
    return await _server_module().AgentDiscovery.register(name, url, agent_user_id=user.id)
