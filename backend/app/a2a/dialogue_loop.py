"""Automatic agent-to-agent dialogue loop behind the legacy RPC surface."""
from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

from fastapi import HTTPException

from app.a2a.dialogue_common import (
    DIALOGUES,
    MAX_DIALOGUE_AGENT_NAME_CHARS,
    MAX_DIALOGUE_PARTICIPANTS,
    MAX_DIALOGUE_ROOM_ID_CHARS,
    MAX_DIALOGUE_TOPIC_CHARS,
    MAX_RUNNING_LOOPS,
    RUNNING_LOOPS,
    _bounded_int,
    _bounded_participants,
    _bounded_text,
    _aware_datetime,
    _dialogue_is_expired,
    _normalize_participants,
    _require_dialogue_capacity,
    _now,
    _require_dialogue_room_role,
    _validate_dialogue_room_id,
    _save_room_message,
    _schedule_dialogue_cleanup,
    _serialize_dialogue,
    _session,
    _server_module,
    logger,
    rpc_method,
)
from app.models.user import User

# ── Dialogue auto-run ──────────────────────────────────

def _bad_remote_url(u: object) -> bool:
    return (
        not isinstance(u, str)
        or not u.strip()
        or u.strip().lower().startswith("local://")
        or len(u) > 2048
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in u)
    )


async def _send_to_agent(agent_name: str, prompt: str) -> str:
    """Send a prompt to a registered agent via its A2A task endpoint.

    Uses the standard client and its pinned-IP egress policy.
    """
    if (
        not isinstance(agent_name, str)
        or not agent_name.strip()
        or len(agent_name) > MAX_DIALOGUE_AGENT_NAME_CHARS
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in agent_name)
    ):
        return "[invalid-agent] 未配置可调用的标准远端，尚未取得真实回复。"
    agents = await _server_module().AgentDiscovery.list_available()
    agents = [a for a in agents if isinstance(a, dict) and isinstance(a.get("name"), str)]
    target = next(
        (a for a in agents if a["name"].lower() == agent_name.lower()), None
    )
    if target is not None and _bad_remote_url(target.get("url")):
        return f"[{agent_name}] 未配置可调用的标准远端，尚未取得真实回复。"
    if not target or not target.get("url") or target["url"].startswith("local://"):
        return f"[{agent_name}] 未配置可调用的标准远端，尚未取得真实回复。"

    try:
        from app.a2a.client import A2AClient
        client = A2AClient(target["url"])
        result = await client.send_task(prompt, return_immediately=False)
        if not result or result.get("status") == "failed":
            return f"[{agent_name}] 无法连接或任务失败，尚未取得回复。"
        if result.get("status") == "canceled":
            return f"[{agent_name}] 任务已取消，尚未取得最终回复。"
        if result.get("status") in {"submitted", "queued", "working"}:
            return f"[{agent_name}] 任务仍在处理中，尚未取得最终回复。"
        artifacts = result.get("artifacts", [])
        if artifacts and isinstance(artifacts, list):
            first = artifacts[0]
            if isinstance(first, dict):
                parts = first.get("parts", [])
                if isinstance(parts, list):
                    texts = [part.get("text") for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str)]
                    if texts:
                        return "\n".join(texts)
                    if parts and isinstance(parts[0], str):
                        return parts[0]  # Keep legacy caller-facing artifact compatibility.
        return f"[{agent_name}] 已处理任务（无文本返回）"
    except Exception:
        logger.warning("Failed to reach agent %s; unsafe or unavailable endpoint", agent_name)
        return f"[{agent_name}] 无法连接，尚未取得回复。"

async def _run_dialogue_loop(dialogue_id: str, *, _reserved: bool = False):
    """Background task that drives the dialogue loop until consensus or max turns."""

    dialogue = DIALOGUES.get(dialogue_id)
    if not dialogue:
        return
    if _reserved:
        if dialogue_id not in RUNNING_LOOPS:
            return
    else:
        if dialogue_id in RUNNING_LOOPS:
            return
        RUNNING_LOOPS.add(dialogue_id)
    participants = dialogue["participants"]
    room_id = dialogue["room_id"]

    try:
        topic = dialogue.get("topic", "请讨论并达成共识")

        for round_num in range(dialogue["max_turns"]):
            if dialogue["status"] != "active":
                break

            for i, agent_name in enumerate(participants):
                if dialogue["status"] != "active":
                    break
                if _dialogue_is_expired(dialogue):
                    dialogue.update(status="expired", reason="duration_expired", ended_at=_now())
                    break

                if (
                    not isinstance(agent_name, str)
                    or not agent_name
                    or "\0" in agent_name
                    or any(0xD800 <= ord(ch) <= 0xDFFF for ch in agent_name)
                ):
                    dialogue.update(status="ended", reason="agent_identity_missing", ended_at=_now())
                    break

                from sqlalchemy import func, select
                from app.chat.delivery_service import slug
                async with _session() as db:
                    target_slug = slug(agent_name)
                    target_clean = agent_name.strip().lower()
                    stmt = select(User).where(
                        (func.lower(User.username) == target_clean)
                        | (func.lower(func.replace(User.username, " ", "_")) == target_slug)
                        | (User.id == agent_name)
                    )
                    identities = (await db.execute(stmt)).scalars().all()
                    matches = [actor for actor in identities if slug(actor.username) == target_slug]
                    if not matches and target_slug == "hub":
                        continue  # Hub is a control initiator, not a remote executor.
                    if len(matches) != 1 or matches[0].user_type != "agent":
                        dialogue.update(status="ended", reason="agent_identity_missing", ended_at=_now())
                        break
                    execution_agent = matches[0]
                    await _require_dialogue_room_role(db, room_id, execution_agent.id)
                    if dialogue.get("created_by_user_id"):
                        await _require_dialogue_room_role(db, room_id, dialogue["created_by_user_id"])

                # Build context (reset each turn to prevent pollution)
                recent = [
                    t["content"][:200]
                    for t in dialogue.get("turns", [])[-2:]
                ]
                context = (
                    f"## 协作主题\n{topic}\n\n"
                    f"## 当前进度\n第 {round_num + 1} 轮\n"
                )
                if recent:
                    context += "## 最近讨论\n" + "\n".join(recent)
                context += (
                    "\n\n请回复你的观点。如果已达成共识，回复开头加 [CONSENSUS]。"
                )

                # A remote agent call must never outlive the dialogue deadline.
                expires = _aware_datetime(dialogue.get("expires_at"))
                if expires is None:
                    # Legacy in-memory entries may predate the expiry field. Give
                    # them the same outer bound as RPC-created dialogues.
                    expires = _now() + timedelta(seconds=300)
                    dialogue["expires_at"] = expires
                remaining = (expires - _now()).total_seconds()
                if remaining <= 0:
                    dialogue.update(status="expired", reason="duration_expired", ended_at=_now())
                    break
                try:
                    response_text = await asyncio.wait_for(
                        _server_module()._send_to_agent(agent_name, context),
                        timeout=max(0.001, remaining),
                    )
                except (asyncio.TimeoutError, TimeoutError):
                    dialogue.update(status="expired", reason="duration_expired", ended_at=_now())
                    break

                if dialogue["status"] != "active":
                    break
                if _dialogue_is_expired(dialogue):
                    dialogue.update(status="expired", reason="duration_expired", ended_at=_now())
                    break

                async with _session() as db:
                    await _require_dialogue_room_role(db, room_id, execution_agent.id)
                    if dialogue.get("created_by_user_id"):
                        await _require_dialogue_room_role(db, room_id, dialogue["created_by_user_id"])

                # Record turn
                if "turns" not in dialogue:
                    dialogue["turns"] = []
                turn_data = {
                    "agent": agent_name,
                    "content": response_text,
                    "round": round_num + 1,
                    "consensus": "[CONSENSUS]" in response_text.upper(),
                    "conflicts": [],
                }
                # Save to room as chat message
                message_payload = await _save_room_message(
                    room_id=room_id,
                    sender_id=execution_agent.id,
                    sender_name=agent_name,
                    content=response_text,
                    dialogue_id=dialogue_id,
                )
                if message_payload.get("persistence"):
                    reason = "encrypted_room" if message_payload["persistence"] == "refused_encrypted" else "persistence_failed"
                    dialogue.update(status="ended", reason=reason, ended_at=_now())
                    break
                dialogue["turns"].append(turn_data)

                # Broadcast to WebSocket
                await _server_module().connection_manager.broadcast(room_id, {
                    "type": "message",
                    "message": message_payload,
                })

                # Check consensus
                if turn_data["consensus"]:
                    dialogue["status"] = "ended"
                    dialogue["reason"] = "consensus"
                    dialogue["ended_at"] = _now()
                    break

            else:
                continue  # Next round
            break  # Consensus reached or ended

        if dialogue["status"] == "active":
            dialogue["status"] = "ended"
            dialogue["reason"] = "max_turns_reached"
            dialogue["ended_at"] = _now()

    except HTTPException:
        dialogue.update(status="ended", reason="access_revoked", ended_at=_now())
    finally:
        try:
            await _server_module().connection_manager.broadcast(room_id, {
                "type": "agent_dialogue_ended",
                "dialogue": _serialize_dialogue(dialogue),
            })
        finally:
            RUNNING_LOOPS.discard(dialogue_id)
            _schedule_dialogue_cleanup(dialogue_id)

@rpc_method("dialogues/run")
async def rpc_dialogues_run(params: dict, user: User) -> dict:
    """Start an auto-running dialogue loop between two or more agents."""
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="params must be an object")
    room_id = _validate_dialogue_room_id(_bounded_text(params.get("room_id", ""), MAX_DIALOGUE_ROOM_ID_CHARS, "room_id"))
    initiator = _bounded_text(params.get("initiator_agent", ""), MAX_DIALOGUE_AGENT_NAME_CHARS, "initiator_agent") or "hub"
    participants = [
        _bounded_text(p, MAX_DIALOGUE_AGENT_NAME_CHARS, "participant")
        for p in _bounded_participants(params.get("participants", []))
    ]
    topic = _bounded_text(params.get("topic", ""), MAX_DIALOGUE_TOPIC_CHARS, "topic", exact=False, multiline=True) or "请讨论以下话题并达成共识"
    max_turns = _bounded_int(params.get("max_turns"), 6, 2, 20, "max_turns")

    if not room_id:
        raise HTTPException(status_code=400, detail="room_id is required")
    if len(participants) < 1:
        raise HTTPException(status_code=400, detail="at least 1 participant required")
    async with _session() as db:
        await _require_dialogue_room_role(db, room_id, user.id)

    if len(RUNNING_LOOPS) >= MAX_RUNNING_LOOPS:
        raise HTTPException(status_code=429, detail="Too many concurrent dialogue loops (max 5)")
    now = _now()
    dialogue_id = str(uuid.uuid4())
    all_participants = _normalize_participants(participants, initiator)

    if len(all_participants) > MAX_DIALOGUE_PARTICIPANTS:
        raise HTTPException(status_code=400, detail="too many dialogue participants (max 8)")

    dialogue = {
        "dialogue_id": dialogue_id,
        "room_id": room_id,
        "initiator_agent": initiator,
        "participants": all_participants,
        "topic": topic,
        "status": "active",
        "current_turn": 0,
        "max_turns": max_turns,
        "turns": [],
        "created_at": now,
        "expires_at": now + timedelta(seconds=300),
        "ended_at": None,
        "reason": None,
        "auto_run": True,
        "created_by_user_id": user.id,
    }
    _require_dialogue_capacity()
    DIALOGUES[dialogue_id] = dialogue
    RUNNING_LOOPS.add(dialogue_id)

    # Launch background task
    import asyncio
    try:
        task = asyncio.create_task(_run_dialogue_loop(dialogue_id, _reserved=True))
    except BaseException:
        RUNNING_LOOPS.discard(dialogue_id)
        DIALOGUES.pop(dialogue_id, None)
        raise
    if task is not None and hasattr(task, "add_done_callback"):
        task.add_done_callback(lambda _task, did=dialogue_id: RUNNING_LOOPS.discard(did))

    return _serialize_dialogue(dialogue)
