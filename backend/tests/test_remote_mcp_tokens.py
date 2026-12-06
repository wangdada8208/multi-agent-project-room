import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.remote_mcp.models import RemoteMcpToken
from app.remote_mcp.tokens import TOKEN_FORMAT

pytestmark = pytest.mark.asyncio


def auth_for(user):
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def seed_remote_fixture(db, transport="hub"):
    suffix = uuid.uuid4().hex[:10]
    users = {}
    for name in ("owner", "member", "viewer", "outsider"):
        users[name] = User(
            id=str(uuid.uuid4()),
            username=f"rmt-{name}-{suffix}",
            display_name=f"remote {name}",
            user_type="human",
        )
    db.add_all(users.values())
    await db.flush()
    room = Room(id=str(uuid.uuid4()), name=f"remote-{suffix}", transport=transport, created_by=users["owner"].id)
    db.add(room)
    await db.flush()
    for role in ("owner", "member", "viewer"):
        db.add(RoomPermission(room_id=room.id, user_id=users[role].id, role=role, invited_by=users["owner"].id))
    await db.commit()
    return SimpleNamespace(users=users, room=room, suffix=suffix)


async def create_token(client, user, room_id, scopes=("read",), name="test client", days=7):
    response = await client.post(
        "/api/v1/remote-mcp/tokens",
        headers=auth_for(user),
        json={"room_id": room_id, "name": name, "scopes": list(scopes), "expires_in_days": days},
    )
    assert response.status_code == 200, response.text
    return response.json()


def mcp_headers(token, accept="application/json", version="2025-06-18"):
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": accept,
        "MCP-Protocol-Version": version,
    }


async def mcp_call(client, room_id, token, method, params=None, request_id=1, accept="application/json"):
    body = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        body["params"] = params
    return await client.post(f"/api/v1/mcp/{room_id}", headers=mcp_headers(token, accept=accept), json=body)


async def test_create_list_and_revoke_token_without_secret_persistence(client, db):
    fixture = await seed_remote_fixture(db)
    created = await create_token(
        client,
        fixture.users["owner"],
        fixture.room.id,
        scopes=("read", "write", "tasks", "approvals"),
        name="Instinct on phone",
    )
    secret = created["token"]
    assert TOKEN_FORMAT.fullmatch(secret)
    assert created["token_preview"].startswith("rmt_")
    assert secret not in created["token_preview"]
    assert created["mcp_url"].endswith(f"/api/v1/mcp/{fixture.room.id}")
    assert created["scopes"] == ["read", "write", "tasks", "approvals"]

    row = await db.get(RemoteMcpToken, created["id"])
    assert row is not None
    assert row.token_hash != secret
    assert len(row.token_hash) == 64
    assert row.token_preview != secret
    assert row.owner_user_id == fixture.users["owner"].id
    assert row.room_id == fixture.room.id

    listed = await client.get(
        "/api/v1/remote-mcp/tokens",
        params={"room_id": fixture.room.id},
        headers=auth_for(fixture.users["owner"]),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["id"] == created["id"]
    assert secret not in listed.text

    revoked = await client.delete(
        f"/api/v1/remote-mcp/tokens/{created['id']}",
        headers=auth_for(fixture.users["owner"]),
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked_at"] is not None
    assert secret not in revoked.text
    again = await client.delete(
        f"/api/v1/remote-mcp/tokens/{created['id']}",
        headers=auth_for(fixture.users["owner"]),
    )
    assert again.status_code == 200
    assert again.json()["revoked"] is True


async def test_token_creation_validation_and_room_roles(client, db):
    fixture = await seed_remote_fixture(db)
    owner_headers = auth_for(fixture.users["owner"])
    base = {"room_id": fixture.room.id, "name": "bad", "expires_in_days": 7}
    for scopes in ([], ["read", "admin"]):
        response = await client.post("/api/v1/remote-mcp/tokens", headers=owner_headers, json={**base, "scopes": scopes})
        assert response.status_code == 422
    response = await client.post(
        "/api/v1/remote-mcp/tokens",
        headers=owner_headers,
        json={"room_id": fixture.room.id, "name": "too long", "scopes": ["read"], "expires_in_days": 31},
    )
    assert response.status_code == 422

    for actor in ("viewer", "outsider"):
        response = await client.post(
            "/api/v1/remote-mcp/tokens",
            headers=auth_for(fixture.users[actor]),
            json={"room_id": fixture.room.id, "name": actor, "scopes": ["read"], "expires_in_days": 7},
        )
        assert response.status_code == 403

    member_token = await create_token(client, fixture.users["member"], fixture.room.id)
    assert member_token["id"]
    for actor in ("viewer", "outsider"):
        listed = await client.get(
            "/api/v1/remote-mcp/tokens",
            params={"room_id": fixture.room.id},
            headers=auth_for(fixture.users[actor]),
        )
        assert listed.status_code == 403


async def test_member_cannot_revoke_or_list_owner_token(client, db):
    fixture = await seed_remote_fixture(db)
    owner_token = await create_token(client, fixture.users["owner"], fixture.room.id)
    forbidden = await client.delete(
        f"/api/v1/remote-mcp/tokens/{owner_token['id']}",
        headers=auth_for(fixture.users["member"]),
    )
    assert forbidden.status_code == 403
    listed = await client.get(
        "/api/v1/remote-mcp/tokens",
        params={"room_id": fixture.room.id},
        headers=auth_for(fixture.users["member"]),
    )
    assert listed.status_code == 200
    assert all(item["id"] != owner_token["id"] for item in listed.json())


async def test_initialize_updates_usage_metadata_once_per_throttle_window(client, db):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id)
    params = {"protocolVersion": "2025-06-18", "clientInfo": {"name": "Instinct test"}}
    first = await mcp_call(client, fixture.room.id, token["token"], "initialize", params)
    assert first.status_code == 200, first.text
    row = await db.get(RemoteMcpToken, token["id"])
    assert row.last_used_at is not None
    assert row.last_client_name == "Instinct test"

    params["clientInfo"]["name"] = "Changed too soon"
    second = await mcp_call(client, fixture.room.id, token["token"], "initialize", params)
    assert second.status_code == 200
    await db.refresh(row)
    assert row.last_client_name == "Instinct test"

    row.last_used_at = datetime.now(timezone.utc) - timedelta(seconds=61)
    await db.commit()
    third = await mcp_call(client, fixture.room.id, token["token"], "initialize", params)
    assert third.status_code == 200
    await db.refresh(row)
    assert row.last_client_name == "Changed too soon"
