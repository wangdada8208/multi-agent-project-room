import pytest

from test_remote_mcp_tokens import create_token, mcp_call, mcp_headers, seed_remote_fixture

pytestmark = pytest.mark.asyncio


async def test_initialize_initialized_ping_and_tools_list(client, db):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id, scopes=("read", "tasks"))
    response = await mcp_call(
        client,
        fixture.room.id,
        token["token"],
        "initialize",
        {"protocolVersion": "2025-06-18", "clientInfo": {"name": "protocol-test"}},
    )
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "parlor-remote-mcp"
    assert "tools" in result["capabilities"]

    notification = await client.post(
        f"/api/v1/mcp/{fixture.room.id}",
        headers=mcp_headers(token["token"]),
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert notification.status_code == 202
    assert notification.content == b""

    ping = await mcp_call(client, fixture.room.id, token["token"], "ping")
    assert ping.status_code == 200
    assert ping.json() == {"jsonrpc": "2.0", "id": 1, "result": {}}

    listed = await mcp_call(client, fixture.room.id, token["token"], "tools/list")
    names = {tool["name"] for tool in listed.json()["result"]["tools"]}
    assert "parlor_room_status" in names
    assert "parlor_messages_list" in names
    assert "parlor_tasks_list" in names
    assert "parlor_message_send" not in names
    assert "parlor_approvals_list" not in names


async def test_protocol_versions_and_sse_accept_are_compatible(client, db):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id)
    response = await mcp_call(
        client,
        fixture.room.id,
        token["token"],
        "initialize",
        {"protocolVersion": "2025-03-26"},
        accept="text/event-stream",
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["result"]["protocolVersion"] == "2025-03-26"


async def test_unknown_method_and_unknown_tool_are_jsonrpc_errors(client, db):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id)
    unknown = await mcp_call(client, fixture.room.id, token["token"], "rooms/list")
    assert unknown.status_code == 200
    assert unknown.json()["error"]["code"] == -32601
    tool = await mcp_call(client, fixture.room.id, token["token"], "tools/call", {"name": "not_a_tool", "arguments": {}})
    assert tool.status_code == 200
    assert tool.json()["error"]["code"] == -32602


async def test_invalid_json_batch_bad_id_nul_oversize_and_headers_are_rejected(client, db):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id)
    headers = mcp_headers(token["token"])
    url = f"/api/v1/mcp/{fixture.room.id}"

    invalid = await client.post(url, headers=headers, content=b"not-json")
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == -32700

    batch = await client.post(url, headers=headers, json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"}])
    assert batch.status_code == 400
    assert batch.json()["error"]["code"] == -32600

    bad_id = await client.post(url, headers=headers, json={"jsonrpc": "2.0", "id": 1.5, "method": "ping"})
    assert bad_id.status_code == 400
    assert bad_id.json()["error"]["code"] == -32600

    nul = await client.post(
        url,
        headers=headers,
        content=b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":"\\u0000"}}',
    )
    assert nul.status_code in {400, 422}

    padding = "x" * 65536
    too_large = await client.post(
        url,
        headers=headers,
        content=('{"jsonrpc":"2.0","id":1,"method":"ping","params":{"padding":"' + padding + '"}}').encode(),
    )
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == -32600

    wrong_accept = await client.post(url, headers={**headers, "Accept": "text/plain"}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert wrong_accept.status_code == 406
    wrong_type = await client.post(url, headers={**headers, "Content-Type": "text/plain"}, content=b"{}")
    assert wrong_type.status_code == 415
    wrong_version = await client.post(url, headers={**headers, "MCP-Protocol-Version": "1999-01-01"}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert wrong_version.status_code == 400


async def test_get_delete_and_query_string_token_are_rejected(client, db):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id)
    headers = mcp_headers(token["token"])
    url = f"/api/v1/mcp/{fixture.room.id}"
    for method in ("GET", "DELETE"):
        response = await client.request(method, url, headers=headers)
        assert response.status_code == 405
        assert response.headers.get("allow") == "POST"
    query = await client.post(f"{url}?token={token['token']}", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert query.status_code == 401
    assert query.headers["www-authenticate"] == 'Bearer realm="parlor", error="invalid_token"'
