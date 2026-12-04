"""Properties for the zero-plaintext boundary of encrypted rooms.

Historical sources: 763bdd2, 39e807a, 76a325e, a7c077b, a9831f6, f217356 and
5bbe4c7 (XMTP bodies never persist on Hub, unknown rooms fail closed, share
links are unavailable, and validation errors must not echo the secret input).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from properties.db_utils import reset_database
from sqlalchemy import func, select
from starlette.websockets import WebSocketDisconnect

from app.a2a.models import A2ATask, TaskEvent
from app.activity.models import ActivityEvent
from app.approval.models import Approval
from app.chat.models import Message
from app.chat.plaintext_guard import PlaintextStorageForbidden
from app.chat.service import save_message
from app.chat.ws_handler import handle_chat, persist_incoming_message
from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

_SECRET_TEXT = st.text(
    alphabet=st.characters(categories=("L", "N", "P", "S", "Z"), include_characters="加密正文秘密"),
    min_size=8,
    max_size=80,
).filter(lambda value: value.strip() == value)


async def _make_user_and_room(db, transport):
    user = User(
        id=str(uuid.uuid4()),
        username=f"pbt-plain-{uuid.uuid4().hex[:10]}",
        display_name="Plaintext boundary tester",
        user_type="human",
    )
    db.add(user)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"pbt plaintext {uuid.uuid4().hex[:8]}",
        transport=transport,
        xmtp_group_id="pbt-group" if transport == "xmtp" else None,
        created_by=user.id,
    )
    db.add(room)
    await db.commit()
    return user, room


@pytest.mark.asyncio
@given(transport=st.sampled_from(("xmtp", "hub")), content=_SECRET_TEXT)
@settings(
    max_examples=12,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_encrypted_room_never_persists_arbitrary_body_but_hub_room_round_trips(
    db,
    transport,
    content,
):
    await reset_database(db)
    user, room = await _make_user_and_room(db, transport)
    if transport == "xmtp":
        with pytest.raises(PlaintextStorageForbidden):
            await save_message(
                db=db,
                room_id=room.id,
                sender_id=user.id,
                content=content,
            )
        await db.rollback()
        count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == room.id))
        assert count == 0
    else:
        saved = await save_message(
            db=db,
            room_id=room.id,
            sender_id=user.id,
            content=content,
        )
        assert saved.content == content
        count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == room.id))
        assert count == 1


@pytest.mark.asyncio
@given(content=_SECRET_TEXT)
@settings(
    max_examples=8,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_unknown_websocket_room_fails_closed_and_stores_no_body(db, content):
    await reset_database(db)
    sender = User(
        id=str(uuid.uuid4()),
        username=f"pbt-ws-{uuid.uuid4().hex[:10]}",
        display_name="WS sender",
        user_type="human",
    )
    db.add(sender)
    await db.commit()
    room_id = str(uuid.uuid4())

    result = await persist_incoming_message(
        room_id=room_id,
        sender_id=sender.id,
        sender_type="human",
        sender_name="WS sender",
        content=content,
        msg_type="text",
        parent_id=None,
    )
    assert result is None
    db.expire_all()
    room = await db.get(Room, room_id)
    assert room is not None
    assert room.transport == "xmtp"
    count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == room_id))
    assert count == 0


def _json_contains(value, needle):
    if isinstance(value, str):
        return needle in value
    if isinstance(value, list):
        return any(_json_contains(item, needle) for item in value)
    if isinstance(value, dict):
        return any(
            _json_contains(key, needle) or _json_contains(item, needle)
            for key, item in value.items()
        )
    return False


@pytest.mark.asyncio
@given(secret=_SECRET_TEXT, placement=st.sampled_from(("value", "key")))
@settings(
    max_examples=8,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_xmtp_binding_422_never_echoes_rejected_plaintext(client, db, secret, placement):
    await reset_database(db)
    owner = User(
        id=str(uuid.uuid4()),
        username=f"pbt-bind-owner-{uuid.uuid4().hex[:10]}",
        display_name="Binding owner",
        user_type="human",
    )
    db.add(owner)
    await db.commit()
    auth_headers = {"Authorization": f"Bearer {create_access_token(owner.id, owner.user_type)}"}
    created = await client.post(
        "/api/v1/rooms",
        headers=auth_headers,
        json={"name": f"pbt binding {uuid.uuid4().hex[:8]}", "description": ""},
    )
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]

    body = {"xmtp_group_id": f"group-{uuid.uuid4().hex[:8]}"}
    if placement == "value":
        body["content"] = secret
    else:
        body[secret] = "content"
    rejected = await client.post(
        f"/api/v1/rooms/{room_id}/xmtp-binding",
        headers=auth_headers,
        json=body,
    )
    assert rejected.status_code == 422, rejected.text
    assert not _json_contains(rejected.json(), secret)


class _FiniteWebSocket:
    def __init__(self, incoming):
        self.incoming = list(incoming)
        self.sent_messages = []
        self.closed_code = None

    async def accept(self):
        pass

    async def close(self, code=1000, reason=""):
        self.closed_code = code
        raise WebSocketDisconnect(code=code, reason=reason)

    async def send_json(self, data):
        self.sent_messages.append(data)

    async def receive_json(self):
        if not self.incoming:
            raise WebSocketDisconnect(code=1000)
        return self.incoming.pop(0)


@pytest.mark.asyncio
@given(secret=_SECRET_TEXT)
@settings(
    max_examples=4,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_xmtp_read_models_and_ws_frames_never_expose_free_text(client, db, secret):
    """Encrypted-room read models may carry metadata, never legacy free text."""
    await reset_database(db)
    owner, room = await _make_user_and_room(db, "xmtp")
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    now = datetime.now(timezone.utc)
    task = A2ATask(
        id=f"pbt-task-{uuid.uuid4().hex[:10]}",
        context_id=f"pbt-context-{uuid.uuid4().hex[:10]}",
        source_agent="hub",
        target_agent="pbt-agent",
        query=secret,
        result={"body": secret},
        status="completed",
        room_id=room.id,
        event_seq=1,
        created_at=now - timedelta(minutes=1),
    )
    db.add(task)
    db.add(TaskEvent(
        id=str(uuid.uuid4()),
        task_id=task.id,
        event_seq=1,
        event_type="task_completed",
        payload={"body": secret},
        created_at=now - timedelta(minutes=1),
    ))
    db.add(Approval(
        id=str(uuid.uuid4()),
        room_id=room.id,
        requestor_id=owner.id,
        title=f"approval {secret}",
        description=secret,
        status="pending",
        risk_level="low",
        created_at=now - timedelta(minutes=2),
    ))
    db.add(ActivityEvent(
        id=str(uuid.uuid4()),
        room_id=room.id,
        actor_kind="agent",
        actor_id="pbt-agent",
        kind="action_finished",
        app="shell",
        status="ok",
        subject_id=task.id,
        stream_seq=1,
        reported_by="pbt",
        created_at=now - timedelta(minutes=1),
    ))
    await db.commit()

    headers = {"Authorization": f"Bearer {create_access_token(owner.id, owner.user_type)}"}
    responses = {}
    for name, path in {
        "home-summary": "/api/v1/home-summary",
        "bootstrap": f"/api/v1/rooms/{room.id}/bootstrap",
        "approvals": "/api/v1/approvals",
        "rooms": "/api/v1/rooms",
    }.items():
        response = await client.get(path, headers=headers)
        assert response.status_code == 200, response.text
        responses[name] = response
        assert not _json_contains(response.json(), secret), name

    bootstrap_tasks = responses["bootstrap"].json()["tasks"]
    assert bootstrap_tasks
    assert all(item["query"] == "" for item in bootstrap_tasks)
    assert all(item["result"] is None for item in bootstrap_tasks)

    ws = _FiniteWebSocket([{"type": "message", "content": secret}])
    await handle_chat(ws, room.id, token=headers["Authorization"].split()[1])
    assert any(frame.get("type") == "error" and frame.get("code") == "body_not_on_hub" for frame in ws.sent_messages)
    assert not any(frame.get("type") == "message" for frame in ws.sent_messages)
    assert not _json_contains(ws.sent_messages, secret)
    count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == room.id))
    assert count == 0
