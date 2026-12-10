"""Wave 106B regression and property tests for approvals/workstreams/WS boundaries."""

from __future__ import annotations

import uuid
from contextlib import contextmanager

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import Engine, event
from starlette.websockets import WebSocketDisconnect

from app.activity.workstream_models import WorkstreamArtifactRef
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.chat.ws_handler import handle_chat
from app.chat import delivery_service as ds
from test_ws_reliable_delivery_linux import setup_delivery


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, prefix: str, *, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=f"{prefix}-{uuid.uuid4().hex[:10]}",
        display_name=f"{prefix} user",
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def _room(db, owner: User, *, transport: str = "hub") -> Room:
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave106b {uuid.uuid4().hex[:10]}",
        transport=transport,
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.flush()
    return room


def _heartbeat(seat_id: str) -> dict:
    return {
        "seat_id": seat_id,
        "work_state": "working",
        "phase_code": "editing",
        "current_action": "整理实现",
        "next_step": "运行测试",
        "epoch": 7,
        "seq": 1,
    }


@pytest.mark.asyncio
@given(existing_first=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_room_approval_missing_and_foreign_rooms_share_one_no_access_response(client, db, existing_first):
    owner = await _user(db, "w106-approval-owner")
    outsider = await _user(db, "w106-approval-outsider")
    room = await _room(db, owner)
    await db.commit()

    cases = [room.id, str(uuid.uuid4())]
    if not existing_first:
        cases.reverse()
    for method in ("GET", "POST"):
        responses = []
        for target in cases:
            if method == "GET":
                responses.append(await client.get(f"/api/v1/rooms/{target}/approvals", headers=_headers(outsider)))
            else:
                responses.append(await client.post(
                    f"/api/v1/rooms/{target}/approvals",
                    json={"title": "boundary probe"},
                    headers=_headers(outsider),
                ))
        assert [response.status_code for response in responses] == [403, 403]
        assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@given(existing_first=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_room_task_list_missing_and_foreign_rooms_share_one_no_access_response(client, db, existing_first):
    owner = await _user(db, "w106-task-owner")
    outsider = await _user(db, "w106-task-outsider")
    room = await _room(db, owner)
    await db.commit()

    cases = [room.id, str(uuid.uuid4())]
    if not existing_first:
        cases.reverse()
    responses = []
    for target in cases:
        responses.append(await client.get(f"/api/v1/rooms/{target}/tasks", headers=_headers(outsider)))

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@given(valid_seat_first=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_workstream_write_does_not_oracle_seat_existence_before_permission(client, db, valid_seat_first):
    owner = await _user(db, "w106-ws-owner")
    outsider = await _user(db, "w106-ws-outsider")
    agent = await _user(db, "w106-ws-agent", user_type="agent")
    room = await _room(db, owner)
    seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=None,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key="codex",
        kind="codex",
        xmtp_address="0x" + "a" * 40,
        source="invite",
    )
    db.add(seat)
    await db.commit()

    seat_ids = [seat.id, str(uuid.uuid4())]
    if not valid_seat_first:
        seat_ids.reverse()
    responses = []
    for seat_id in seat_ids:
        responses.append(await client.post(
            f"/api/v1/rooms/{room.id}/workstreams/heartbeat",
            json=_heartbeat(seat_id),
            headers=_headers(outsider),
        ))

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
async def test_revoked_agent_membership_cannot_write_workstream_state(client, db):
    owner = await _user(db, "w106-agent-owner")
    agent = await _user(db, "w106-agent-writer", user_type="agent")
    # Wave 125B: cloud-agent writes also require a live human sponsor; the
    # room owner sponsors this seat so the membership-revocation probe below
    # stays the only reason the second heartbeat is refused.
    agent.owner_user_id = owner.id
    await db.flush()
    room = await _room(db, owner)
    seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=None,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key="codex",
        kind="codex",
        xmtp_address="0x" + "b" * 40,
        source="invite",
    )
    permission = RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id)
    db.add_all([seat, permission])
    await db.commit()

    allowed = await client.post(
        f"/api/v1/rooms/{room.id}/workstreams/heartbeat",
        json=_heartbeat(seat.id),
        headers=_headers(agent),
    )
    assert allowed.status_code == 204, allowed.text

    await db.delete(permission)
    await db.commit()
    revoked = await client.post(
        f"/api/v1/rooms/{room.id}/workstreams/heartbeat",
        json={**_heartbeat(seat.id), "seq": 2},
        headers=_headers(agent),
    )
    assert revoked.status_code == 403
    assert seat.id not in revoked.text


@given(label=st.text(min_size=1, max_size=80))
@hypothesis_settings(max_examples=30, deadline=None, derandomize=True, database=None)
def test_workstream_artifact_label_is_fixed_metadata_not_caller_text(label: str):
    if label == "链接信息":
        assert WorkstreamArtifactRef(kind="link_meta", id="link-1", label=label).label == "链接信息"
        return
    with pytest.raises(ValueError):
        WorkstreamArtifactRef(kind="link_meta", id="link-1", label=label)


@contextmanager
def _capture_sql():
    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


@pytest.mark.asyncio
async def test_delivery_lease_renewal_does_not_read_back_the_row_it_just_wrote(db):
    _, _, agent, _, _, _, _, raw = await setup_delivery(db)
    await ds.control(db, agent.id, "wave106-connection", raw)
    await db.commit()
    raw["type"] = "task_lease"

    with _capture_sql() as statements:
        result = await ds.control(db, agent.id, "wave106-connection", raw)

    delivery_reads = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("SELECT") and "FROM agent_task_deliveries" in statement
    ]
    assert result["accepted"] is True
    assert len(delivery_reads) == 1


class _ScriptedSocket:
    def __init__(self, incoming: list[dict]):
        self.incoming = list(incoming)
        self.sent_messages: list[dict] = []
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=""):
        raise WebSocketDisconnect(code=code, reason=reason)

    async def send_json(self, payload: dict):
        self.sent_messages.append(payload)

    async def receive_json(self):
        if not self.incoming:
            raise WebSocketDisconnect(code=1000)
        return self.incoming.pop(0)


@pytest.mark.asyncio
async def test_ws_message_parent_id_is_validated_before_database_lookup(client, db):
    owner = await _user(db, "w106-ws-parent")
    room = await _room(db, owner)
    await db.commit()
    socket = _ScriptedSocket([
        {"type": "message", "content": "boundary probe", "parent_id": {"not": "a string"}},
    ])

    await handle_chat(socket, room.id, token=create_access_token(owner.id, owner.user_type))

    errors = [frame for frame in socket.sent_messages if frame.get("type") == "error"]
    assert errors and errors[-1]["code"] == "invalid_parent_id"
