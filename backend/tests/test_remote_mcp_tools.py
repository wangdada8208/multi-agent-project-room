import uuid

import pytest
from sqlalchemy import select

from app.a2a.models import A2ATask
from app.approval import service as approval_service
from app.approval.models import Approval
from app.models.room_permission import RoomPermission
from test_remote_mcp_tokens import auth_for, create_token, mcp_call, seed_remote_fixture

pytestmark = pytest.mark.asyncio
ALL_SCOPES = ("read", "write", "tasks", "approvals")


async def call_tool(client, room_id, token, name, arguments=None, request_id=20):
    response = await mcp_call(
        client,
        room_id,
        token,
        "tools/call",
        {"name": name, "arguments": arguments or {}},
        request_id=request_id,
    )
    assert response.status_code == 200, response.text
    assert "result" in response.json(), response.text
    return response.json()["result"], response


async def test_hub_tools_exercise_message_task_approval_and_metadata_paths(client, db):
    fixture = await seed_remote_fixture(db, transport="hub")
    token = await create_token(client, fixture.users["owner"], fixture.room.id, scopes=ALL_SCOPES)

    status_result, _ = await call_tool(client, fixture.room.id, token["token"], "parlor_room_status")
    assert status_result["isError"] is False
    status = status_result["structuredContent"]
    assert status["room_id"] == fixture.room.id
    assert status["room_name"] == fixture.room.name
    assert status["transport"] == "hub"
    assert status["caller_role"] == "owner"
    assert status["member_count"] == 3
    assert status["token_scopes"] == list(ALL_SCOPES)
    assert "server_time" in status

    sent, _ = await call_tool(
        client,
        fixture.room.id,
        token["token"],
        "parlor_message_send",
        {"content": "hello from remote mcp", "client_message_id": "remote-1"},
    )
    assert sent["isError"] is False, sent
    assert sent["structuredContent"]["message"]["content"] == "hello from remote mcp"
    messages, _ = await call_tool(client, fixture.room.id, token["token"], "parlor_messages_list", {"limit": 10})
    assert any(item["content"] == "hello from remote mcp" for item in messages["structuredContent"]["messages"])

    created_task, _ = await call_tool(
        client,
        fixture.room.id,
        token["token"],
        "parlor_task_create",
        {"query": "summarize the room", "target_agent": "helper"},
    )
    assert created_task["isError"] is False, created_task
    task_id = created_task["structuredContent"]["task"]["id"]
    assert created_task["structuredContent"]["task"]["room_id"] == fixture.room.id
    tasks, _ = await call_tool(client, fixture.room.id, token["token"], "parlor_tasks_list")
    assert any(item["id"] == task_id for item in tasks["structuredContent"]["tasks"])

    approval = await approval_service.create_approval(
        db,
        room_id=fixture.room.id,
        requestor_id=fixture.users["owner"].id,
        title="Allow export",
        description="Export one report",
        risk_level="low",
    )
    approvals, _ = await call_tool(client, fixture.room.id, token["token"], "parlor_approvals_list")
    assert any(item["id"] == approval.id for item in approvals["structuredContent"]["approvals"])
    decided, _ = await call_tool(
        client,
        fixture.room.id,
        token["token"],
        "parlor_approval_decide",
        {"approval_id": approval.id, "decision": "approved"},
    )
    assert decided["isError"] is False, decided
    assert decided["structuredContent"]["approval"]["status"] == "approved"

    bridge, _ = await call_tool(client, fixture.room.id, token["token"], "parlor_bridge_instructions")
    assert bridge["isError"] is False
    assert bridge["structuredContent"]["safe_next_step"] == "install_or_pair_local_helper"


async def test_tool_scopes_filtering_and_demoted_viewer_cannot_write(client, db):
    fixture = await seed_remote_fixture(db, transport="hub")
    token = await create_token(client, fixture.users["member"], fixture.room.id, scopes=("read",))
    listed = await mcp_call(client, fixture.room.id, token["token"], "tools/list")
    names = {item["name"] for item in listed.json()["result"]["tools"]}
    assert names == {"parlor_room_status", "parlor_messages_list", "parlor_bridge_instructions"}

    denied = await mcp_call(
        client,
        fixture.room.id,
        token["token"],
        "tools/call",
        {"name": "parlor_message_send", "arguments": {"content": "no"}},
    )
    assert denied.json()["error"]["code"] == -32003

    write_token = await create_token(client, fixture.users["member"], fixture.room.id, scopes=("write",))
    member_permission = (
        await db.execute(
            select(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.user_id == fixture.users["member"].id,
            )
        )
    ).scalars().one()
    member_permission.role = "viewer"
    await db.commit()
    result, response = await call_tool(
        client,
        fixture.room.id,
        write_token["token"],
        "parlor_message_send",
        {"content": "viewer write must fail"},
    )
    assert result["isError"] is True
    assert result["structuredContent"]["code"] == "FORBIDDEN"
    assert "viewer write must fail" not in response.text


async def test_xmtp_room_content_task_and_approval_tools_fail_closed(client, db):
    fixture = await seed_remote_fixture(db, transport="xmtp")
    token = await create_token(client, fixture.users["owner"], fixture.room.id, scopes=ALL_SCOPES)
    task_secret = "PRIVATE-XMTP-TASK-QUERY"
    approval_secret = "PRIVATE-XMTP-APPROVAL-BODY"
    db.add(A2ATask(id=str(uuid.uuid4()), query=task_secret, target_agent="helper", room_id=fixture.room.id, status="submitted"))
    db.add(Approval(
        id=str(uuid.uuid4()),
        room_id=fixture.room.id,
        requestor_id=fixture.users["owner"].id,
        title="private title",
        description=approval_secret,
        status="pending",
    ))
    await db.commit()

    calls = [
        ("parlor_messages_list", {}),
        ("parlor_message_send", {"content": "plaintext must never be stored"}),
        ("parlor_tasks_list", {}),
        ("parlor_task_create", {"query": task_secret}),
        ("parlor_approvals_list", {}),
        ("parlor_approval_decide", {"approval_id": "missing", "decision": "approved"}),
    ]
    combined = ""
    for index, (name, arguments) in enumerate(calls):
        result, response = await call_tool(client, fixture.room.id, token["token"], name, arguments, request_id=index + 1)
        combined += response.text
        assert result["isError"] is True
        assert result["structuredContent"]["code"] == "E2EE_LOCAL_BRIDGE_REQUIRED"
        assert result["structuredContent"]["room_transport"] == "xmtp"
        assert result["structuredContent"]["safe_next_step"] == "install_or_pair_local_helper"
    assert task_secret not in combined
    assert approval_secret not in combined
    assert "plaintext must never be stored" not in combined

    status, status_response = await call_tool(client, fixture.room.id, token["token"], "parlor_room_status")
    assert status["isError"] is False
    assert status["structuredContent"]["transport"] == "xmtp"
    assert "task_count" not in status["structuredContent"]
    assert task_secret not in status_response.text
    bridge, _ = await call_tool(client, fixture.room.id, token["token"], "parlor_bridge_instructions")
    assert bridge["isError"] is False
