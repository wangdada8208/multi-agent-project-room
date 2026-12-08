"""Wave 102B regression tests for backend trust-boundary hardening."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import HTTPException
from hypothesis import given, settings as hypothesis_settings, strategies as st

from app.a2a import server
from app.a2a.dialogue_common import DialogueError
from app.a2a.dialogue_loop import _run_dialogue_loop
from app.a2a.url_policy import SSRFValidationError, validate_agent_card_url
from app.auth import google_oauth
from app.chat.delivery_sweeper import DeliverySweeper
from app.config import Settings
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from conftest import test_session as session_factory
from test_delivery_sweeper_linux import expired


@pytest.fixture(autouse=True)
def clear_dialogue_state():
    server.DIALOGUES.clear()
    server.RUNNING_LOOPS.clear()
    yield
    server.DIALOGUES.clear()
    server.RUNNING_LOOPS.clear()


async def add_user(db, username: str, *, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()), username=username, display_name=username,
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def add_room(db, room_id: str, owner: User, *, transport: str = "hub") -> Room:
    room = Room(id=room_id, name=room_id, created_by=owner.id, transport=transport)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room_id, user_id=owner.id, role="owner"))
    await db.flush()
    return room


def manual_dialogue(dialogue_id: str, room_id: str, *, participants=None, creator: str = "creator") -> dict:
    now = datetime.now(timezone.utc)
    return {
        "dialogue_id": dialogue_id,
        "room_id": room_id,
        "created_by_user_id": creator,
        "initiator_agent": "hub",
        "participants": participants or ["Agent A", "Agent B"],
        "topic": "synthetic topic",
        "status": "active",
        "current_turn": 0,
        "max_turns": 8,
        "turns": [],
        "created_at": now,
        "expires_at": now + timedelta(minutes=5),
        "ended_at": None,
        "reason": None,
        "auto_run": True,
    }


@given(port_suffix=st.text(alphabet="abcxyz!@", min_size=1, max_size=6))
@hypothesis_settings(max_examples=30, derandomize=True, database=None)
def test_malformed_url_port_is_a_policy_error_not_a_crash(port_suffix: str):
    url = f"https://agent.example:{port_suffix}/.well-known/agent.json"
    try:
        validate_agent_card_url(url)
    except SSRFValidationError:
        return
    except ValueError as exc:
        pytest.fail(f"raw URL parser exception escaped validation: {type(exc).__name__}")


@pytest.mark.asyncio
async def test_dialogues_send_rejects_oversized_content_before_mutating(db):
    owner = await add_user(db, "dialogue-owner")
    await add_room(db, "bounded-room", owner)
    await db.commit()
    server.DIALOGUES["bounded-dialogue"] = manual_dialogue(
        "bounded-dialogue", "bounded-room", participants=[owner.username, "Agent B"]
    )
    params = {
        "dialogue_id": "bounded-dialogue",
        "content": "x" * 8193,
        "sender_id": owner.id,
        "sender_name": owner.username,
    }

    with pytest.raises(HTTPException) as exc:
        await server.rpc_dialogues_send(params, owner)

    assert exc.value.status_code == 400
    assert server.DIALOGUES["bounded-dialogue"]["current_turn"] == 0


@pytest.mark.asyncio
async def test_dialogue_persistence_failure_never_broadcasts_plaintext(db, monkeypatch):
    owner = await add_user(db, "persist-owner")
    await add_room(db, "persist-room", owner)
    await db.commit()
    server.DIALOGUES["persist-dialogue"] = manual_dialogue(
        "persist-dialogue", "persist-room", participants=[owner.username, "Agent B"]
    )

    async def failed_persistence(**kwargs):
        return {
            "id": "phantom",
            "room_id": kwargs["room_id"],
            "sender_id": kwargs["sender_id"],
            "sender_type": "agent",
            "sender_name": kwargs["sender_name"],
            "content": kwargs["content"],
            "msg_type": "text",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "persistence": "failed",
        }

    frames = []
    async def broadcast(room_id, frame):
        frames.append((room_id, frame))

    import app.a2a.dialogue_rpc as dialogue_rpc
    monkeypatch.setattr(dialogue_rpc, "_save_room_message", failed_persistence)
    monkeypatch.setattr(server.connection_manager, "broadcast", broadcast)

    with pytest.raises(DialogueError):
        await server.rpc_dialogues_send({
            "dialogue_id": "persist-dialogue",
            "content": "must not fan out",
            "sender_id": owner.id,
            "sender_name": owner.username,
        }, owner)

    assert frames == []


@pytest.mark.asyncio
async def test_xmtp_room_cannot_start_or_create_hub_dialogue(db):
    owner = await add_user(db, "xmtp-owner")
    await add_room(db, "xmtp-room", owner, transport="xmtp")
    await db.commit()

    with pytest.raises(HTTPException) as create_exc:
        await server.rpc_dialogues_create({
            "room_id": "xmtp-room",
            "initiator_agent": "hub",
            "participants": ["Agent B"],
        }, owner)
    assert create_exc.value.status_code == 403

    with pytest.raises(HTTPException) as run_exc:
        await server.rpc_dialogues_run({
            "room_id": "xmtp-room",
            "initiator_agent": "hub",
            "participants": ["Agent B"],
        }, owner)
    assert run_exc.value.status_code == 403
    assert not server.DIALOGUES


@pytest.mark.asyncio
async def test_xmtp_auto_dialogue_never_egresses_prompt_to_remote_agent(db, monkeypatch):
    creator = await add_user(db, "xmtp-creator")
    agent = await add_user(db, "agent_a", user_type="agent")
    room = await add_room(db, "xmtp-auto-room", creator, transport="xmtp")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    await db.commit()
    server.DIALOGUES["xmtp-auto"] = manual_dialogue(
        "xmtp-auto", room.id, participants=["agent_a", "hub"], creator=creator.id
    )

    calls = []
    async def remote_send(agent_name, prompt):
        calls.append((agent_name, prompt))
        return "remote plaintext reply"

    monkeypatch.setattr(server, "_send_to_agent", remote_send)
    await _run_dialogue_loop("xmtp-auto")

    assert calls == []
    assert server.DIALOGUES["xmtp-auto"]["status"] in {"ended", "expired"}


@pytest.mark.asyncio
async def test_auto_dialogue_remote_call_is_capped_by_dialogue_deadline(db, monkeypatch):
    creator = await add_user(db, "deadline-creator")
    agent = await add_user(db, "deadline_agent", user_type="agent")
    room = await add_room(db, "deadline-room", creator, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    await db.commit()
    dialogue = manual_dialogue(
        "deadline-dialogue", room.id, participants=["deadline_agent", "hub"], creator=creator.id
    )
    dialogue["expires_at"] = datetime.now(timezone.utc) + timedelta(milliseconds=200)
    server.DIALOGUES["deadline-dialogue"] = dialogue

    async def slow_remote(agent_name, prompt):
        import asyncio
        await asyncio.sleep(5)
        return "too late"

    monkeypatch.setattr(server, "_send_to_agent", slow_remote)
    import asyncio
    import time
    started = time.monotonic()
    await asyncio.wait_for(_run_dialogue_loop("deadline-dialogue"), 2)
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert dialogue["status"] == "expired"


@pytest.mark.asyncio
async def test_missing_room_dialogue_does_not_oracle_room_existence(db):
    outsider = await add_user(db, "oracle-outsider")
    await db.commit()
    server.DIALOGUES["oracle-dialogue"] = manual_dialogue("oracle-dialogue", "missing-room")

    with pytest.raises(HTTPException) as exc:
        await server.rpc_dialogues_status({"dialogue_id": "oracle-dialogue"}, outsider)

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_dialogue_run_rejects_non_list_participants_and_boolean_turns(db):
    owner = await add_user(db, "types-owner")
    await add_room(db, "types-room", owner)
    await db.commit()

    with pytest.raises(HTTPException) as participants_exc:
        await server.rpc_dialogues_run({
            "room_id": "types-room",
            "initiator_agent": "hub",
            "participants": "Agent B",
        }, owner)
    assert participants_exc.value.status_code == 400

    with pytest.raises(HTTPException) as turns_exc:
        await server.rpc_dialogues_run({
            "room_id": "types-room",
            "initiator_agent": "hub",
            "participants": ["Agent B"],
            "max_turns": True,
        }, owner)
    assert turns_exc.value.status_code == 400
    assert not server.DIALOGUES


@pytest.mark.asyncio
async def test_sweeper_isolates_one_item_failure_and_still_fences_other_items(db, monkeypatch):
    first_values = await expired(db)
    first_delivery = first_values[6]
    agent = first_values[2]
    room = first_values[4]
    first_task = first_values[5]

    from datetime import timedelta
    from app.a2a.task_service import TaskService
    from app.chat import delivery_service as ds
    from app.models.agent_task_delivery import AgentTaskDelivery as Delivery
    second_task, _ = await TaskService.create_task(
        db, query="synthetic second", target_agent=agent.username,
        room_id=room.id, source_message_id=first_task.source_message_id,
        initial_status="working",
    )
    second_delivery = Delivery(
        task_id=second_task.id, message_id=first_task.source_message_id,
        agent_user_id=agent.id, target_room=room.id, state="acked", attempt=1,
        lease_owner="dead", ack_at=ds.now(), lease_until=ds.now() - timedelta(seconds=1),
    )
    db.add(second_delivery)
    await db.commit()
    assert first_delivery.delivery_id != second_delivery.delivery_id

    import app.chat.delivery_sweeper as sweeper_module
    real_expire = sweeper_module.expire_delivery

    async def fail_first_only(db_session, delivery_id, stamp=None):
        if delivery_id == first_delivery.delivery_id:
            raise RuntimeError("synthetic first-item failure")
        return await real_expire(db_session, delivery_id, stamp)

    monkeypatch.setattr(sweeper_module, "expire_delivery", fail_first_only)
    with pytest.raises(RuntimeError):
        await DeliverySweeper(session_factory).run_once()

    async with session_factory() as observer:
        assert (await observer.get(Delivery, first_delivery.delivery_id)).state == "acked"
        assert (await observer.get(Delivery, second_delivery.delivery_id)).state == "uncertain"


class _HugeJwksResponse:
    status_code = 200

    def json(self):
        return {"keys": [{"kid": "kid-1", "alg": "RS256", "use": "sig", "x": "x" * 300000}]}


class _FakeJwksClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url):
        return _HugeJwksResponse()


@pytest.mark.asyncio
async def test_google_jwks_response_has_a_hard_size_bound(monkeypatch):
    monkeypatch.setattr(httpx, "AsyncClient", _FakeJwksClient)
    cfg = Settings(
        environment="test",
        auth_secret_key="test-secret-key-with-plenty-of-entropy-123456",
        google_client_id="client-id",
        google_jwks_url="https://auth-relay.example/google-certs",
    )

    with pytest.raises(HTTPException) as exc:
        await google_oauth._fetch_google_jwks(cfg)

    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_reconciler_isolates_one_repair_failure_and_continues(db, monkeypatch):
    from datetime import timedelta
    from app.a2a.task_service import TaskService
    from app.chat import delivery_service as ds
    from app.chat.task_reconciler import TaskReconciler
    from app.models.agent_task_delivery import AgentTaskDelivery as Delivery
    from app.ws.connection_manager import ConnectionManager
    from test_ws_reliable_delivery_linux import setup_delivery

    _, _, agent, _, room, first_task, first, _ = await setup_delivery(db)
    first.delivery_id = "10000000-0000-4000-8000-000000000001"
    first.delivered_at = ds.now() - timedelta(seconds=61)
    second_task, _ = await TaskService.create_task(
        db, query="synthetic repair", target_agent=agent.username,
        room_id=room.id, source_message_id=first_task.source_message_id,
    )
    second = await ds.create_delivery(db, second_task, agent.id)
    second.delivery_id = "20000000-0000-4000-8000-000000000001"
    second.delivered_at = ds.now() - timedelta(seconds=61)
    await db.commit()

    class Socket:
        def __init__(self):
            self.frames = []
        async def send_json(self, frame):
            self.frames.append(frame)
        async def close(self, code):
            pass

    manager = ConnectionManager()
    ws = Socket()
    async def authorized():
        return True
    manager.set_authorization_check(ws, authorized)
    manager.register(ws, "_agent_delivery_bot", agent.id, "connection")
    recon = TaskReconciler(session_factory, manager, "sqlite+aiosqlite:///unused")
    real_repair = recon._repair_offer
    calls = []

    async def fail_first_repair(delivery_id, attempt):
        calls.append(delivery_id)
        if delivery_id == first.delivery_id:
            raise RuntimeError("synthetic repair failure")
        return await real_repair(delivery_id, attempt)

    monkeypatch.setattr(recon, "_repair_offer", fail_first_repair)
    await recon.run_once()

    assert calls == [first.delivery_id, second.delivery_id]
    assert any(frame.get("delivery_id") == second.delivery_id and frame.get("attempt") == 1 for frame in ws.frames)
