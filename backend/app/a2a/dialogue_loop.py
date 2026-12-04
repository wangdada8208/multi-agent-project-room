"""Automatic agent-to-agent dialogue loop behind the legacy RPC surface."""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import HTTPException

from app.a2a.dialogue_common import (
    DIALOGUES,
    RUNNING_LOOPS,
    _normalize_participants,
    _now,
    _require_dialogue_room_role,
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

async def _send_to_agent(agent_name: str, prompt: str) -> str:
    """Send a prompt to a registered agent via its A2A task endpoint.

    Uses the standard client and its pinned-IP egress policy.
    """
    agents = await _server_module().AgentDiscovery.list_available()
    target = next(
        (a for a in agents if a["name"].lower() == agent_name.lower()), None
    )
    if not target or not target.get("url") or target["url"].startswith("local://"):
        return f"[{agent_name}] 未配置可调用的标准远端，尚未取得真实回复。"

    try:
        from app.a2a.client import A2AClient
        client = A2AClient(target["url"])
        try:
            result = await client.send_task(prompt, return_immediately=False)
        finally:
            await client.close()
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
                texts = [part.get("text") for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str)]
                if texts:
                    return "\n".join(texts)
                if parts and isinstance(parts[0], str):
                    return parts[0]  # Keep legacy caller-facing artifact compatibility.
        return f"[{agent_name}] 已处理任务（无文本返回）"
    except Exception:
        logger.warning("Failed to reach agent %s; unsafe or unavailable endpoint", agent_name)
        return f"[{agent_name}] 无法连接，尚未取得回复。"

async def _run_dialogue_loop(dialogue_id: str):
    """Background task that drives the dialogue loop until consensus or max turns."""

    dialogue = DIALOGUES.get(dialogue_id)
    if not dialogue or dialogue_id in RUNNING_LOOPS:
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

                # Send to agent and get response
                response_text = await _server_module()._send_to_agent(agent_name, context)

                # Owner may stop while the remote call is in flight.
                if dialogue["status"] != "active":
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
        RUNNING_LOOPS.discard(dialogue_id)
        _schedule_dialogue_cleanup(dialogue_id)
        await _server_module().connection_manager.broadcast(room_id, {
            "type": "agent_dialogue_ended",
            "dialogue": _serialize_dialogue(dialogue),
        })

@rpc_method("dialogues/run")
async def rpc_dialogues_run(params: dict, user: User) -> dict:
    """Start an auto-running dialogue loop between two or more agents."""
    room_id = str(params.get("room_id", "")).strip()
    initiator = str(params.get("initiator_agent", "")).strip() or "hub"
    participants = [str(p).strip() for p in params.get("participants", [])]
    topic = str(params.get("topic", "")).strip() or "请讨论以下话题并达成共识"
    max_turns = max(2, min(int(params.get("max_turns") or 6), 20))

    if not room_id:
        raise HTTPException(status_code=400, detail="room_id is required")
    if len(participants) < 1:
        raise HTTPException(status_code=400, detail="at least 1 participant required")
    if len(RUNNING_LOOPS) >= 5:
        raise HTTPException(status_code=429, detail="Too many concurrent dialogue loops (max 5)")
    async with _session() as db:
        await _require_dialogue_room_role(db, room_id, user.id)

    now = _now()
    dialogue_id = str(uuid.uuid4())
    all_participants = _normalize_participants(participants, initiator)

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
    DIALOGUES[dialogue_id] = dialogue

    # Launch background task
    import asyncio
    asyncio.create_task(_run_dialogue_loop(dialogue_id))

    return _serialize_dialogue(dialogue)
